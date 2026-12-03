"""Hybrid Mac + Google Colab GPU Orchestrator for RobloxForge.

Drives the user's authenticated `~/.local/bin/colab` CLI to offload heavy GPU work
(Hunyuan3D 2.1 50-step/512-octree Shape, HQ 9-view/768px PBR Paint, UniRig Neural Rigging)
to Google Colab L4/A100/T4 GPUs while keeping 2D generation, mesh tools (Repair, AutoRetopo,
AutoUV, Bake, Collision, Game-Ready Audit), Blender rigging, and Mixamo animations 100% free
on the Apple Silicon Mac.

Safety guarantees:
  - Always executes remote GPU scripts via `nohup` so transient CLI disconnects never kill a run.
  - Batches multiple assets onto ONE warm VM so model weights load only once.
  - Always stops the Colab VM in a `finally` guard when `auto_stop=True` so compute units
    are never accidentally leaked.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
import zipfile
from pathlib import Path
from typing import Any, Callable

from .workspace import PIPELINE_ROOT

COLAB_BIN = os.environ.get("COLAB_BIN", os.path.expanduser("~/.local/bin/colab"))
DEFAULT_SESSION = os.environ.get("ROBLOX_FORGE_COLAB_SESSION", "forge_gpu")

LogCb = Callable[[str], None]
CancelCb = Callable[[], bool]


def _extra_env() -> dict[str, str]:
	env = os.environ.copy()
	extra = [os.path.expanduser("~/.local/bin"), "/opt/homebrew/bin", "/usr/local/bin"]
	env["PATH"] = ":".join(extra + [env.get("PATH", "")])
	return env


class ColabOrchestrator:
	def __init__(self) -> None:
		self._lock = threading.Lock()
		self._status_cache: dict[str, Any] | None = None
		self._status_ts: float = 0.0

	def is_available(self) -> bool:
		return Path(COLAB_BIN).exists()

	def _run_colab(self, args: list[str], timeout: int = 120, stdin_text: str | None = None) -> subprocess.CompletedProcess[str]:
		if not self.is_available():
			raise RuntimeError(f"colab CLI not found at {COLAB_BIN}")
		return subprocess.run(
			[COLAB_BIN, *args],
			input=stdin_text,
			stdout=subprocess.PIPE,
			stderr=subprocess.STDOUT,
			text=True,
			timeout=timeout,
			env=_extra_env(),
		)

	def get_status(self, force: bool = False) -> dict[str, Any]:
		now = time.time()
		if not force and self._status_cache and (now - self._status_ts) < 25.0:
			return self._status_cache

		if not self.is_available():
			info = {
				"available": False,
				"cliPath": COLAB_BIN,
				"sessions": [],
				"computeUnits": None,
				"usageText": "colab CLI not installed",
			}
			self._status_cache = info
			self._status_ts = now
			return info

		sessions_raw = ""
		usage_raw = ""
		try:
			p1 = self._run_colab(["sessions"], timeout=15)
			sessions_raw = p1.stdout.strip()
		except Exception as exc:
			sessions_raw = f"error: {exc}"

		try:
			p2 = self._run_colab(["usage"], timeout=15)
			usage_raw = p2.stdout.strip()
		except Exception as exc:
			usage_raw = f"error: {exc}"

		sessions: list[str] = []
		if "No active sessions" not in sessions_raw and not sessions_raw.startswith("error:"):
			for line in sessions_raw.splitlines():
				s = line.strip()
				if s and not s.startswith(("[colab]", "─", "╭", "╰", "Name", "Session")):
					sessions.append(s)

		units: float | None = None
		m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*(?:compute\s+units?|CU|balance)", usage_raw, re.IGNORECASE)
		if not m:
			m = re.search(r"balance[^0-9]*([0-9]+(?:\.[0-9]+)?)", usage_raw, re.IGNORECASE)
		if m:
			try:
				units = float(m.group(1))
			except ValueError:
				units = None

		info = {
			"available": True,
			"cliPath": COLAB_BIN,
			"sessions": sessions,
			"sessionsRaw": sessions_raw,
			"computeUnits": units,
			"usageText": usage_raw,
		}
		self._status_cache = info
		self._status_ts = now
		return info

	def exec_shell(self, session: str, shell_cmd: str, timeout: int = 120) -> str:
		py = (
			"import subprocess\n"
			f"r = subprocess.run({json.dumps(shell_cmd)}, shell=True, capture_output=True, text=True)\n"
			"print(r.stdout + r.stderr)\n"
		)
		proc = self._run_colab(["exec", "-s", session], timeout=timeout, stdin_text=py)
		return proc.stdout

	def ensure_session(
		self,
		session: str = DEFAULT_SESSION,
		gpu: str = "L4",
		log_cb: LogCb | None = None,
	) -> tuple[str, bool]:
		"""Ensure a Colab GPU session is active. Returns (session_name, created_new)."""
		log = log_cb or (lambda _m: None)
		status = self._run_colab(["status", "-s", session], timeout=20)
		if status.returncode == 0 and ("running" in status.stdout.lower() or "connected" in status.stdout.lower()):
			log(f"[colab] Reusing warm session '{session}'")
			return session, False

		# Try requested GPU, then sensible fallbacks (avoid burning A100 unless requested)
		candidates = [gpu]
		if gpu.upper() == "L4":
			candidates.append("T4")
		elif gpu.upper() == "A100":
			candidates.extend(["L4", "T4"])

		last_err = ""
		for g in candidates:
			log(f"[colab] Launching session '{session}' on {g} GPU…")
			p = self._run_colab(["new", "-s", session, "--gpu", g], timeout=120)
			if p.returncode == 0:
				log(f"[colab] Session '{session}' ready ({g} GPU)")
				self._status_ts = 0.0
				return session, True
			last_err = p.stdout.strip()
			log(f"[colab] {g} unavailable ({last_err[:140]}), trying fallback…")

		raise RuntimeError(f"Could not start Colab GPU session '{session}': {last_err[-400:]}")

	def stop_session(self, session: str = DEFAULT_SESSION, log_cb: LogCb | None = None) -> dict[str, Any]:
		log = log_cb or (lambda _m: None)
		log(f"[colab] Stopping session '{session}' to preserve compute units…")
		p = self._run_colab(["stop", "-s", session], timeout=45)
		self._status_ts = 0.0
		ok = p.returncode == 0
		if ok:
			log(f"[colab] Session '{session}' stopped cleanly.")
		else:
			log(f"[colab] Stop note: {p.stdout.strip()[:200]}")
		return {"ok": ok, "session": session, "output": p.stdout.strip()}

	def upload_file(self, session: str, local_path: Path, remote_path: str) -> None:
		p = self._run_colab(["upload", "-s", session, str(local_path), remote_path], timeout=180)
		if p.returncode != 0:
			raise RuntimeError(f"Colab upload failed ({local_path.name} -> {remote_path}): {p.stdout[-400:]}")

	def download_file(self, session: str, remote_path: str, local_path: Path) -> None:
		local_path.parent.mkdir(parents=True, exist_ok=True)
		p = self._run_colab(["download", "-s", session, remote_path, str(local_path)], timeout=300)
		if p.returncode != 0 or not local_path.exists():
			raise RuntimeError(f"Colab download failed ({remote_path}): {p.stdout[-400:]}")

	def _upload_pipeline_scripts(self, session: str, log_cb: LogCb) -> None:
		gen3d = PIPELINE_ROOT / "gen3d"
		for fname in ("colab_setup.sh", "colab_cache.sh", "colab_gen.py", "colab_unirig.sh"):
			src = gen3d / fname
			if src.exists():
				self.upload_file(session, src, f"/content/{fname}")
		log_cb("[colab] Uploaded pipeline scripts to /content/")

	def _poll_background_log(
		self,
		session: str,
		log_path: str,
		done_marker: str,
		log_cb: LogCb,
		cancel_cb: CancelCb | None = None,
		timeout_s: int = 3600,
		poll_interval: float = 12.0,
	) -> None:
		start = time.time()
		seen_lines = 0
		while True:
			if cancel_cb and cancel_cb():
				raise RuntimeError("Colab task cancelled by user.")
			if time.time() - start > timeout_s:
				raise RuntimeError(f"Colab background run timed out after {timeout_s}s.")
			time.sleep(poll_interval)
			try:
				out = self.exec_shell(session, f"tail -n +{seen_lines + 1} {log_path} 2>/dev/null | head -n 60", timeout=60)
			except Exception as exc:
				log_cb(f"[colab] Poll retry ({exc})")
				continue

			lines = [ln for ln in out.splitlines() if ln.strip() and not ln.startswith("[colab]")]
			for ln in lines:
				seen_lines += 1
				log_cb(f"[colab-vm] {ln}")
				if done_marker in ln:
					return
				if "FORGE_COLAB_FAIL" in ln or "CUDA out of memory" in ln or "No space left on device" in ln:
					raise RuntimeError(f"Colab remote failure: {ln}")

	def run_hunyuan_batch(
		self,
		items: list[dict[str, Any]],
		*,
		run_shape: bool = True,
		run_paint: bool = True,
		gpu: str = "L4",
		faces: int = 19000,
		views: int = 6,
		view_res: int = 512,
		seed: int = 1234,
		session: str = DEFAULT_SESSION,
		auto_stop: bool = True,
		log_cb: LogCb | None = None,
		cancel_cb: CancelCb | None = None,
	) -> dict[str, Any]:
		"""Batch Hunyuan3D 2.1 Shape & PBR Paint on Colab for 1..N assets in ONE session.

		Each item in `items`: {"assetName": str, "imagePath": Path, "assetDir": Path}
		"""
		log = log_cb or (lambda _m: None)
		if not items:
			return {"ok": True, "assets": []}

		with self._lock:
			sess, _ = self.ensure_session(session=session, gpu=gpu, log_cb=log)
			try:
				self._upload_pipeline_scripts(sess, log)
				self.exec_shell(sess, "mkdir -p /content/in /content/out")
				names: list[str] = []
				for item in items:
					aname = str(item["assetName"])
					img_p = Path(item["imagePath"]).resolve()
					if not img_p.exists():
						raise FileNotFoundError(f"Missing cutout image for {aname}: {img_p}")
					self.upload_file(sess, img_p, f"/content/in/{aname}.png")
					names.append(aname)
				log(f"[colab] Uploaded {len(names)} cutout image(s): {', '.join(names)}")

				names_arg = " ".join(names)
				stage_cmds = []
				if run_shape:
					stage_cmds.append(f"FACES={int(faces)} SEED={int(seed)} python -u /content/colab_gen.py shape {names_arg}")
				if run_paint:
					stage_cmds.append(
						f"FACES={int(faces)} VIEWS={int(views)} VIEW_RES={int(view_res)} python -u /content/colab_gen.py paint {names_arg}"
					)
				joined_stages = " && ".join(stage_cmds)
				remote_script = (
					"cd /content && rm -f /content/forge_hy21.log && nohup bash -c '"
					"set -e; "
					"(test -d /content/drive/MyDrive/towerclimb_colab_cache && bash /content/colab_cache.sh restore || true); "
					"bash /content/colab_setup.sh; "
					f"{joined_stages}; "
					"echo FORGE_HY21_COMPLETE"
					"' > /content/forge_hy21.log 2>&1 &"
				)
				log("[colab] Starting Hunyuan3D 2.1 background job on VM…")
				self.exec_shell(sess, remote_script, timeout=60)
				self._poll_background_log(
					sess,
					"/content/forge_hy21.log",
					"FORGE_HY21_COMPLETE",
					log,
					cancel_cb=cancel_cb,
					timeout_s=5400,
				)

				downloaded: list[dict[str, Any]] = []
				for item in items:
					aname = str(item["assetName"])
					asset_dir = Path(item["assetDir"]).resolve()
					asset_dir.mkdir(parents=True, exist_ok=True)
					zip_local = asset_dir / f"{aname}_colab.zip"
					log(f"[colab] Downloading {aname}_colab.zip…")
					self.download_file(sess, f"/content/{aname}_colab.zip", zip_local)
					with zipfile.ZipFile(zip_local, "r") as zf:
						zf.extractall(asset_dir)
					try:
						zip_local.unlink()
					except OSError:
						pass
					downloaded.append({"assetName": aname, "assetDir": str(asset_dir)})
					log(f"[colab] Extracted Hunyuan 2.1 outputs into {asset_dir.name}/")
				return {"ok": True, "session": sess, "assets": downloaded}
			finally:
				if auto_stop:
					self.stop_session(sess, log_cb=log)

	def run_unirig_batch(
		self,
		items: list[dict[str, Any]],
		*,
		gpu: str = "L4",
		session: str = DEFAULT_SESSION,
		auto_stop: bool = True,
		log_cb: LogCb | None = None,
		cancel_cb: CancelCb | None = None,
	) -> dict[str, Any]:
		"""Batch UniRig Neural Skeleton + Skinning on Colab for 1..N fitted GLBs.

		Each item in `items`: {"assetName": str, "meshPath": Path, "assetDir": Path}
		"""
		log = log_cb or (lambda _m: None)
		if not items:
			return {"ok": True, "assets": []}

		with self._lock:
			sess, _ = self.ensure_session(session=session, gpu=gpu, log_cb=log)
			try:
				self._upload_pipeline_scripts(sess, log)
				self.exec_shell(sess, "rm -rf /content/ur_in /content/ur_out && mkdir -p /content/ur_in /content/ur_out")
				for item in items:
					aname = str(item["assetName"])
					mesh_p = Path(item["meshPath"]).resolve()
					if not mesh_p.exists():
						raise FileNotFoundError(f"Missing fitted GLB for UniRig ({aname}): {mesh_p}")
					self.upload_file(sess, mesh_p, f"/content/ur_in/{aname}.glb")
				log(f"[colab] Uploaded {len(items)} mesh(es) for UniRig neural rigging")

				remote_script = (
					"cd /content && rm -f /content/forge_unirig.log && nohup bash -c '"
					"set -e; "
					"(test -d /content/drive/MyDrive/towerclimb_colab_cache && bash /content/colab_cache.sh restore || true); "
					"bash /content/colab_unirig.sh; "
					"echo FORGE_UNIRIG_COMPLETE"
					"' > /content/forge_unirig.log 2>&1 &"
				)
				log("[colab] Running UniRig on Colab GPU…")
				self.exec_shell(sess, remote_script, timeout=60)
				self._poll_background_log(
					sess,
					"/content/forge_unirig.log",
					"FORGE_UNIRIG_COMPLETE",
					log,
					cancel_cb=cancel_cb,
					timeout_s=3600,
				)

				results: list[dict[str, Any]] = []
				for item in items:
					aname = str(item["assetName"])
					asset_dir = Path(item["assetDir"]).resolve()
					dst = asset_dir / "rigged.glb"
					log(f"[colab] Downloading {aname}_rigged.glb -> {dst.name}…")
					self.download_file(sess, f"/content/ur_out/{aname}_rigged.glb", dst)
					results.append({"assetName": aname, "riggedGlb": str(dst)})
				return {"ok": True, "session": sess, "assets": results}
			finally:
				if auto_stop:
					self.stop_session(sess, log_cb=log)
