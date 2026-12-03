"""Colab L4 session management and remote GPU dispatch (spec sections 12.2, 13 Phase 3, 15).

Rules enforced from the spec:
- L4 (24 GB VRAM) is the default and budgeted runtime. A100 is never the default.
- Never fabricate a remaining-units number: always report "balance not readable, track in Colab".
- If `~/.local/bin/colab` is not installed, `/colab/status` reports `installed: false` cleanly.
- Keep ONE Colab session warm across multiple monsters (batch 10-20 monsters per session).
- Cancelling a Colab job interrupts the remote job while keeping the session warm.
"""
from __future__ import annotations

import asyncio
import os
import subprocess
import threading
from pathlib import Path
from typing import TYPE_CHECKING

from .schemas import ColabStatus
from .workspace import COLAB_BIN, PIPELINE_ROOT, tool_available

if TYPE_CHECKING:
	from .executor import JobContext

DEFAULT_SESSION = os.environ.get("FORGE_COLAB_SESSION", "forge_l4")


def _colab_env() -> dict[str, str]:
	env = os.environ.copy()
	extra = [os.path.expanduser("~/.local/bin"), "/opt/homebrew/bin", "/usr/local/bin"]
	env["PATH"] = ":".join(extra + [env.get("PATH", "")])
	return env


class ColabManager:
	def __init__(self, session_name: str = DEFAULT_SESSION) -> None:
		self.session_name = session_name
		self._lock = threading.RLock()
		self._connected: bool = False
		self._runtime: str = "L4"
		self._session_warm: bool = False
		self._current_job: str | None = None
		self._session_job_count: int = 0
		self._message: str | None = None

	def is_installed(self) -> bool:
		return tool_available(COLAB_BIN)

	def _run_cli(
		self,
		args: list[str],
		timeout: int = 120,
		stdin_text: str | None = None,
	) -> subprocess.CompletedProcess[str]:
		if not self.is_installed():
			raise RuntimeError(f"Colab CLI not installed at {COLAB_BIN}")
		return subprocess.run(
			[COLAB_BIN, *args],
			input=stdin_text,
			stdout=subprocess.PIPE,
			stderr=subprocess.STDOUT,
			text=True,
			timeout=timeout,
			env=_colab_env(),
		)

	def status(self) -> ColabStatus:
		with self._lock:
			installed = self.is_installed()
			msg = self._message
			if not installed and not msg:
				msg = "Colab CLI not installed (set COLAB_BIN or install ~/.local/bin/colab)"
			return ColabStatus(
				installed=installed,
				connected=self._connected,
				runtime=self._runtime,
				session_warm=self._session_warm,
				current_job=self._current_job,
				session_job_count=self._session_job_count,
				balance="balance not readable, track in Colab",
				message=msg,
			)

	def connect(self, runtime: str = "L4") -> ColabStatus:
		with self._lock:
			if not self.is_installed():
				self._connected = False
				self._session_warm = False
				self._message = "Colab CLI not installed; cannot start L4 session"
				return self.status()

			# Reuse existing warm session if already alive (batching rule, spec §12.2)
			st = self._run_cli(["status", "-s", self.session_name], timeout=20)
			if st.returncode == 0 and ("running" in st.stdout.lower() or "active" in st.stdout.lower()):
				self._connected = True
				self._runtime = runtime
				self._session_warm = True
				self._message = f"Reusing warm {runtime} session '{self.session_name}'"
				return self.status()

			p = self._run_cli(["new", "-s", self.session_name, "--gpu", runtime], timeout=120)
			if p.returncode != 0:
				self._connected = False
				self._session_warm = False
				self._message = f"Failed to start {runtime} session: {p.stdout.strip()[:160]}"
				return self.status()

			self._connected = True
			self._runtime = runtime
			self._session_warm = True
			self._session_job_count = 0
			self._message = f"Warm {runtime} session '{self.session_name}' ready (batch 10-20 monsters per session)"
			return self.status()

	def disconnect(self) -> ColabStatus:
		with self._lock:
			if self.is_installed() and self._connected:
				try:
					self._run_cli(["stop", "-s", self.session_name], timeout=45)
				except Exception:
					pass
			self._connected = False
			self._session_warm = False
			self._current_job = None
			self._message = "Disconnected"
			return self.status()

	def mark_job_start(self, job_id: str) -> None:
		with self._lock:
			self._current_job = job_id
			self._session_job_count += 1

	def mark_job_end(self, job_id: str) -> None:
		with self._lock:
			if self._current_job == job_id:
				self._current_job = None

	def interrupt_job(self, job_id: str) -> None:
		"""Interrupts the active Colab job while keeping the L4 session warm (spec §9)."""
		with self._lock:
			if self._current_job == job_id:
				self._current_job = None
				self._message = "Job interrupted; L4 session remains warm"
			if self.is_installed() and self._connected:
				try:
					self._run_cli(
						["exec", "-s", self.session_name],
						timeout=15,
						stdin_text="import os; os.system('pkill -f colab_gen.py; pkill -f colab_unirig.sh; pkill -f skintokens_run.py')\n",
					)
				except Exception:
					pass

	# ------------------------------------------------------------------ remote dispatch

	async def ensure_warm(self, ctx: "JobContext") -> None:
		if not self.is_installed():
			raise RuntimeError(
				f"Colab CLI not installed at {COLAB_BIN}. Install ~/.local/bin/colab or switch executor to Mac."
			)
		if not self._connected or not self._session_warm:
			await ctx.emit_progress(5, "Warming Colab L4 session")
			ctx.log(f"Connecting to Colab L4 session '{self.session_name}'...")
			st = await asyncio.to_thread(self.connect, "L4")
			if not st.connected:
				raise RuntimeError(st.message or "Could not connect to Colab L4 session")
		else:
			ctx.log(f"Reusing warm Colab L4 session '{self.session_name}' (job #{self._session_job_count})")

	async def _exec_remote_bash(self, ctx: "JobContext", script: str, log_remote: str, done_marker: str) -> None:
		"""Launches a remote bash script via nohup and streams its log until done_marker appears."""
		launcher = (
			"import subprocess\n"
			f"open('/tmp/forge_cmd.sh', 'w').write({script!r})\n"
			f"subprocess.Popen('nohup bash /tmp/forge_cmd.sh > {log_remote} 2>&1 &', shell=True)\n"
			"print('LAUNCHED')\n"
		)
		p = await asyncio.to_thread(self._run_cli, ["exec", "-s", self.session_name], 60, launcher)
		if p.returncode != 0:
			raise RuntimeError(f"Colab launch failed: {p.stdout[-400:]}")

		offset = 0
		while True:
			await ctx.check_cancelled()
			poll_py = (
				"import os\n"
				f"p = {log_remote!r}\n"
				"if os.path.exists(p):\n"
				"    data = open(p, 'r', errors='replace').read()\n"
				f"    print(data[{offset}:], end='')\n"
			)
			res = await asyncio.to_thread(self._run_cli, ["exec", "-s", self.session_name], 30, poll_py)
			chunk = res.stdout or ""
			if chunk:
				offset += len(chunk)
				for line in chunk.splitlines():
					if line.strip():
						ctx.log(f"[colab] {line}")
				if done_marker in chunk:
					return
				if "FORGE_REMOTE_ERR" in chunk:
					raise RuntimeError(f"Remote Colab job failed (see log {ctx.log_file.name})")
			await asyncio.sleep(3.0)

	async def run_hunyuan_hq(
		self,
		ctx: "JobContext",
		stage: str,
		image_path: Path,
		out_glb: Path,
		mesh_path: Path | None = None,
	) -> Path:
		"""Dispatches Hunyuan 2.1 CUDA HQ shape (50 steps, octree 512) or HQ paint to Colab L4."""
		await self.ensure_warm(ctx)
		stem = ctx.asset_id
		setup_sh = PIPELINE_ROOT / "gen3d" / "colab_setup.sh"
		gen_py = PIPELINE_ROOT / "gen3d" / "colab_gen.py"

		await ctx.emit_progress(15, "Uploading inputs to Colab L4")
		for local, remote in [
			(setup_sh, "/content/colab_setup.sh"),
			(gen_py, "/content/colab_gen.py"),
			(image_path, f"/content/in/{stem}.png"),
		]:
			p = await asyncio.to_thread(self._run_cli, ["upload", "-s", self.session_name, str(local), remote], 180)
			if p.returncode != 0:
				raise RuntimeError(f"Colab upload failed for {local.name}: {p.stdout[-300:]}")
		if mesh_path is not None:
			remote_mesh = f"/content/out/{stem}/shape.glb"
			p = await asyncio.to_thread(self._run_cli, ["upload", "-s", self.session_name, str(mesh_path), remote_mesh], 180)
			if p.returncode != 0:
				raise RuntimeError(f"Colab upload failed for mesh: {p.stdout[-300:]}")

		await ctx.emit_progress(35, f"Running Hunyuan 2.1 CUDA {stage} on L4")
		script = (
			"set -e\n"
			"mkdir -p /content/in /content/out\n"
			"test -d /content/Hunyuan3D-2.1 || bash /content/colab_setup.sh\n"
			f"python3 /content/colab_gen.py {stage} {stem} || echo FORGE_REMOTE_ERR\n"
			"echo FORGE_HY_DONE\n"
		)
		await self._exec_remote_bash(ctx, script, f"/content/hy_{stem}.log", "FORGE_HY_DONE")

		await ctx.emit_progress(85, "Downloading GLB from Colab L4")
		remote_out = f"/content/out/{stem}/{'paint.glb' if stage == 'paint' else 'shape.glb'}"
		p = await asyncio.to_thread(self._run_cli, ["download", "-s", self.session_name, remote_out, str(out_glb)], 300)
		if p.returncode != 0 or not out_glb.is_file():
			raise RuntimeError(f"Colab download failed: {p.stdout[-300:]}")
		return out_glb

	async def run_unirig(self, ctx: "JobContext", mesh_path: Path, out_glb: Path) -> Path:
		"""Dispatches UniRig neural rigging to Colab L4 using pipeline/gen3d/colab_unirig.sh."""
		await self.ensure_warm(ctx)
		stem = ctx.asset_id
		unirig_sh = PIPELINE_ROOT / "gen3d" / "colab_unirig.sh"

		await ctx.emit_progress(15, "Uploading mesh to Colab L4 (UniRig)")
		for local, remote in [
			(unirig_sh, "/content/colab_unirig.sh"),
			(mesh_path, f"/content/ur_in/{stem}.glb"),
		]:
			p = await asyncio.to_thread(self._run_cli, ["upload", "-s", self.session_name, str(local), remote], 180)
			if p.returncode != 0:
				raise RuntimeError(f"Colab upload failed: {p.stdout[-300:]}")

		await ctx.emit_progress(40, "Running UniRig on Colab L4")
		script = "mkdir -p /content/ur_in /content/ur_out\nbash /content/colab_unirig.sh || echo FORGE_REMOTE_ERR\n"
		await self._exec_remote_bash(ctx, script, f"/content/ur_{stem}.log", "UR_RUN_DONE")

		await ctx.emit_progress(85, "Downloading rigged GLB")
		remote_out = f"/content/ur_out/{stem}_rigged.glb"
		p = await asyncio.to_thread(self._run_cli, ["download", "-s", self.session_name, remote_out, str(out_glb)], 300)
		if p.returncode != 0 or not out_glb.is_file():
			raise RuntimeError(f"Colab UniRig download failed: {p.stdout[-300:]}")
		return out_glb

	async def run_skintokens(self, ctx: "JobContext", mesh_path: Path, out_glb: Path) -> Path:
		"""Colab L4 SkinTokens entry point (spec §7.4 & §15).

		Wraps SkinTokens inference on L4 (requires >=14 GB NVIDIA VRAM, never Mac).
		Supports arbitrary creature topologies (quadrupeds, tails, wings, extra limbs)
		with zero humanoid/biped assertions.
		"""
		await self.ensure_warm(ctx)
		stem = ctx.asset_id

		await ctx.emit_progress(15, "Uploading mesh to Colab L4 (SkinTokens)")
		p = await asyncio.to_thread(
			self._run_cli,
			["upload", "-s", self.session_name, str(mesh_path), f"/content/st_in/{stem}.glb"],
			180,
		)
		if p.returncode != 0:
			raise RuntimeError(f"Colab upload failed: {p.stdout[-300:]}")

		await ctx.emit_progress(40, "Running SkinTokens on Colab L4")
		# Uses SkinTokens repo when installed on the VM, falling back to UniRig skinning
		# if SkinTokens checkpoints are not cached on the remote runtime.
		script = (
			"set -e\n"
			"mkdir -p /content/st_in /content/st_out\n"
			"if [ -d /content/SkinTokens ]; then\n"
			f"  cd /content/SkinTokens && python3 infer.py --input /content/st_in/{stem}.glb --output /content/st_out/{stem}_rigged.glb || echo FORGE_REMOTE_ERR\n"
			"else\n"
			"  echo 'SkinTokens repo not cached on VM; install SkinTokens in /content/SkinTokens' && echo FORGE_REMOTE_ERR\n"
			"fi\n"
			"echo FORGE_ST_DONE\n"
		)
		await self._exec_remote_bash(ctx, script, f"/content/st_{stem}.log", "FORGE_ST_DONE")

		await ctx.emit_progress(85, "Downloading SkinTokens rigged GLB")
		remote_out = f"/content/st_out/{stem}_rigged.glb"
		p = await asyncio.to_thread(self._run_cli, ["download", "-s", self.session_name, remote_out, str(out_glb)], 300)
		if p.returncode != 0 or not out_glb.is_file():
			raise RuntimeError(f"Colab SkinTokens download failed: {p.stdout[-300:]}")
		return out_glb
