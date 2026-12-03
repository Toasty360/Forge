"""Backend-Owned Hybrid Mac + Colab Autopilot & Batch Pipeline Engine.

Inspired by 3DGenStudio's resumable backend batch runner (batch/runner.js),
tailored for RobloxForge's Hybrid Mac (Apple Silicon) + Google Colab (L4/T4/A100) workflow:

  1. 2D Concept Gen (Mac: mflux Z-Image Turbo) [if prompt given]
  2. A-Pose Redraw (Mac: mflux FLUX.2 Klein 4B) [if character & apose=True]
  3. Background Cutout (Mac: rembg isnet-general-use)
  4. 3D Shape + PBR Paint:
       - Hybrid/Colab: Batch ALL items in ONE warm Colab GPU session (Hunyuan3D 2.1)
       - Local: Apple Silicon Hunyuan3D-Swift MLX (0 Colab units)
  5. Mesh Polish (Mac: 3DGenStudio Mesh Tools + Blender 5.3):
       - Optional Auto-Retopo + Auto-UV + High-to-Low PBR Bake
       - UV-Preserving Topology Repair (fixes non-manifold edges/winding/holes)
       - Roblox Fit (<=20k tris, exact stud height, bottom-center pivot, 1024px textures)
       - Optional Flatten PBR -> Single Albedo, Optional CoACD Collision Hulls
  6. Auto-Rigging (if character / autoRig):
       - Hybrid/Colab: Batch UniRig on the STILL-WARM Colab session, then IMMEDIATELY stop VM!
       - Local: 3DGenStudio Curve-Skeleton extractor (works on humanoids & creatures) or R15 template
       - Blender `rig.py` compiles Roblox-ready `<name>_skinned.fbx`
  7. Game-Ready Roblox Audit (3DGenStudio `inspect` + Roblox rules) & auto-stage to `assets/import/`
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable

from .colab_runner import ColabOrchestrator, DEFAULT_SESSION
from .meshtools import (
	auto_retopo_file,
	auto_uv_file,
	bake_maps_file,
	extract_shape_skeleton_to_joints,
	flatten_pbr_file,
	generate_collision_file,
	inspect_mesh_file,
	repair_mesh_file,
)
from .workspace import (
	BLENDER_BIN,
	HY3D_HOME,
	MFLUX_BIN,
	MFLUX_EDIT_BIN,
	PIPELINE_ROOT,
	WorkspaceManager,
)

FRAME_PROMPT = (
	"{}, single object, three-quarter view, entire object in frame, centered, "
	"isolated on a plain white background, flat even diffuse studio lighting, "
	"no harsh shadows, matte PBR 3D game asset concept render"
)

APOSE_PROMPT = (
	"The same character, same art style, colors and texture, now standing upright in a symmetrical A-pose, "
	"full body front view: arms held straight out and down away from the body, both hands open with fingers "
	"spread apart, not touching anything, empty hands, legs straight and apart. Centered, whole body in frame, "
	"plain white background, no smoke, no particles, no props."
)


def _safe_name(raw: str) -> str:
	clean = re.sub(r"[^a-zA-Z0-9_-]+", "_", (raw or "").strip()).strip("_")
	return clean or f"asset_{uuid.uuid4().hex[:6]}"


def _extra_env(cwd: Path) -> dict[str, str]:
	env = os.environ.copy()
	env["PYTHONUNBUFFERED"] = "1"
	env["ROBLOX_PROJECT_ROOT"] = str(cwd)
	env["HY3D_HOME"] = HY3D_HOME
	env["BLENDER"] = BLENDER_BIN
	extra = [os.path.expanduser("~/.local/bin"), "/opt/homebrew/bin", "/usr/local/bin"]
	env["PATH"] = ":".join(extra + [env.get("PATH", "")])
	return env


class AutopilotRunner:
	def __init__(
		self,
		ws: WorkspaceManager,
		colab: ColabOrchestrator,
		data_dir: Path,
		on_update: Callable[[dict[str, Any]], None] | None = None,
	) -> None:
		self.ws = ws
		self.colab = colab
		self.state_file = data_dir / "autopilot_runs.json"
		self._on_update = on_update
		self._lock = threading.Lock()
		self._runs: dict[str, dict[str, Any]] = {}
		self._order: list[str] = []
		self._cancel_flags: dict[str, threading.Event] = {}
		self._active_run_id: str | None = None
		self._load()

	def _load(self) -> None:
		if not self.state_file.exists():
			return
		try:
			raw = json.loads(self.state_file.read_text(encoding="utf-8"))
			for run in raw[-25:]:
				if run.get("status") in ("running", "queued"):
					run["status"] = "cancelled"
				self._runs[run["id"]] = run
				self._order.append(run["id"])
		except Exception:
			pass

	def _persist(self) -> None:
		try:
			items = [self._runs[rid] for rid in self._order[-25:]]
			self.state_file.write_text(json.dumps(items, indent=2), encoding="utf-8")
		except Exception:
			pass

	def _emit(self, run: dict[str, Any]) -> None:
		self._persist()
		if self._on_update:
			try:
				self._on_update(json.loads(json.dumps(run)))
			except Exception:
				pass

	def list_runs(self) -> list[dict[str, Any]]:
		with self._lock:
			return [json.loads(json.dumps(self._runs[rid])) for rid in reversed(self._order[-25:])]

	def get_run(self, run_id: str) -> dict[str, Any]:
		with self._lock:
			if run_id not in self._runs:
				raise KeyError(f"Unknown autopilot run: {run_id}")
			return json.loads(json.dumps(self._runs[run_id]))

	def cancel(self, run_id: str) -> dict[str, Any]:
		with self._lock:
			ev = self._cancel_flags.get(run_id)
			if ev:
				ev.set()
			run = self._runs.get(run_id)
			if not run:
				raise KeyError(f"Unknown autopilot run: {run_id}")
			if run["status"] == "running":
				run["status"] = "cancelling"
				run["logs"].append("[autopilot] Cancellation requested…")
			snap = json.loads(json.dumps(run))
		self._emit(snap)
		return snap

	def start(self, config: dict[str, Any]) -> dict[str, Any]:
		"""Start a single-asset or multi-asset automated Hybrid Mac+Colab pipeline run."""
		raw_items = config.get("items") or []
		if not raw_items and (config.get("name") or config.get("prompt") or config.get("assetName")):
			raw_items = [{
				"name": config.get("name") or config.get("assetName") or "new_asset",
				"prompt": config.get("prompt") or "",
				"image": config.get("image") or "",
				"kind": config.get("kind") or "character",
				"height": config.get("height") or (9 if (config.get("kind") or "character") == "character" else 5),
			}]
		if not raw_items:
			raise ValueError("Provide at least one asset (name + prompt or existing image) to run Autopilot.")

		with self._lock:
			if self._active_run_id and self._runs.get(self._active_run_id, {}).get("status") == "running":
				raise RuntimeError("An Autopilot run is already active. Cancel it or wait for completion.")

			compute_mode = str(config.get("computeMode") or "hybrid")  # hybrid | local | colab
			if compute_mode in ("hybrid", "colab") and not self.colab.is_available():
				compute_mode = "local"

			run_id = f"auto_{uuid.uuid4().hex[:8]}"
			items_state = []
			for idx, it in enumerate(raw_items):
				aname = _safe_name(str(it.get("name") or f"asset_{idx + 1}"))
				kind = str(it.get("kind") or config.get("kind") or "character")
				items_state.append({
					"name": aname,
					"prompt": str(it.get("prompt") or "").strip(),
					"image": str(it.get("image") or "").strip(),
					"kind": kind,
					"height": float(it.get("height") or (9.0 if kind == "character" else 5.0)),
					"tris": min(int(it.get("tris") or config.get("tris") or (19000 if kind == "character" else 10000)), 20000),
					"status": "queued",
					"stage": "queued",
					"progress": 0,
					"outputModel": None,
					"audit": None,
					"error": None,
				})

			run = {
				"id": run_id,
				"status": "running",
				"computeMode": compute_mode,
				"gpu": str(config.get("gpu") or "L4"),
				"autoStopColab": bool(config.get("autoStopColab", True)),
				"paint": bool(config.get("paint", True)),
				"paintHq": bool(config.get("paintHq", False)),
				"apose": bool(config.get("apose", True)),
				"repair": bool(config.get("repair", True)),
				"retopo": bool(config.get("retopo", False)),
				"flattenAlbedo": bool(config.get("flattenAlbedo", False)),
				"generateCollision": bool(config.get("generateCollision", False)),
				"autoRig": bool(config.get("autoRig", True)),
				"rigMethod": str(config.get("rigMethod") or ("unirig" if compute_mode != "local" else "shape_skeleton")),
				"stageForImport": bool(config.get("stageForImport", True)),
				"seed": int(config.get("seed") or 1234),
				"workspace": str(self.ws.workspace),
				"createdAt": time.time(),
				"finishedAt": None,
				"currentStage": "Initializing Autopilot…",
				"items": items_state,
				"logs": [f"[autopilot] Starting run {run_id} ({len(items_state)} asset(s), mode={compute_mode})"],
			}
			self._runs[run_id] = run
			self._order.append(run_id)
			self._cancel_flags[run_id] = threading.Event()
			self._active_run_id = run_id
			snap = json.loads(json.dumps(run))

		self._emit(snap)
		t = threading.Thread(target=self._execute_run, args=(run_id,), name=f"autopilot-{run_id}", daemon=True)
		t.start()
		return snap

	def _log(self, run_id: str, msg: str) -> None:
		with self._lock:
			run = self._runs[run_id]
			run["logs"].append(msg)
			if len(run["logs"]) > 400:
				run["logs"] = run["logs"][-400:]
			snap = json.loads(json.dumps(run))
		self._emit(snap)

	def _update_item(self, run_id: str, idx: int, **fields: Any) -> None:
		with self._lock:
			run = self._runs[run_id]
			run["items"][idx].update(fields)
			snap = json.loads(json.dumps(run))
		self._emit(snap)

	def _set_stage(self, run_id: str, label: str) -> None:
		with self._lock:
			run = self._runs[run_id]
			run["currentStage"] = label
			snap = json.loads(json.dumps(run))
		self._emit(snap)

	def _run_subproc(self, run_id: str, cmd: list[str], cwd: Path, label: str) -> None:
		cancel_ev = self._cancel_flags[run_id]
		self._log(run_id, f"[{label}] $ {' '.join(cmd)}")
		proc = subprocess.Popen(
			cmd,
			cwd=str(cwd),
			env=_extra_env(cwd),
			stdout=subprocess.PIPE,
			stderr=subprocess.STDOUT,
			text=True,
			bufsize=1,
		)
		assert proc.stdout is not None
		last_emit = time.time()
		tail: list[str] = []
		for raw in proc.stdout:
			if cancel_ev.is_set():
				proc.terminate()
				raise RuntimeError("Cancelled by user")
			line = raw.rstrip("\r\n")
			if not line:
				continue
			tail.append(line)
			if len(tail) > 25:
				tail = tail[-25:]
			if time.time() - last_emit > 1.2 or any(k in line for k in ("FIT ", "RIG ", "Error", "Traceback", "done")):
				last_emit = time.time()
				self._log(run_id, f"[{label}] {line}")
		rc = proc.wait()
		if rc != 0:
			raise RuntimeError(f"{label} failed (exit {rc}): {' | '.join(tail[-5:])}")

	def _find_asset_image(self, asset_dir: Path, explicit: str = "") -> Path | None:
		if explicit:
			p = Path(explicit)
			if not p.is_absolute():
				p = asset_dir / explicit
			if p.exists():
				return p.resolve()
		for cand in ("cut.png", "apose.png", "prompt.png", "ref.png", "ref.jpg", "ref.webp"):
			p = asset_dir / cand
			if p.exists():
				return p.resolve()
		return None

	def _execute_run(self, run_id: str) -> None:
		cancel_ev = self._cancel_flags[run_id]
		with self._lock:
			run = self._runs[run_id]
			ws = Path(run["workspace"])
			compute_mode = run["computeMode"]
			gpu = run["gpu"]
			auto_stop = run["autoStopColab"]
			do_paint = run["paint"]
			paint_hq = run["paintHq"]
			do_apose = run["apose"]
			do_repair = run["repair"]
			do_retopo = run["retopo"]
			do_flatten = run["flattenAlbedo"]
			do_collision = run["generateCollision"]
			do_rig = run["autoRig"]
			rig_method = run["rigMethod"]
			do_stage = run["stageForImport"]
			seed = run["seed"]
			items_count = len(run["items"])

		colab_session_started: str | None = None
		try:
			# ── PHASE 1: Mac Local 2D Prep (Prompt -> A-Pose -> Cutout) ──
			self._set_stage(run_id, "Phase 1/4: Local Mac 2D Concept, A-Pose & Cutout")
			ready_for_3d: list[tuple[int, dict[str, Any], Path, Path]] = []

			for idx in range(items_count):
				if cancel_ev.is_set():
					raise RuntimeError("Cancelled by user")
				with self._lock:
					it = dict(self._runs[run_id]["items"][idx])
				aname = it["name"]
				asset_dir = ws / "assets" / "generated" / aname
				asset_dir.mkdir(parents=True, exist_ok=True)
				self._update_item(run_id, idx, status="running", stage="2d_prep", progress=10)

				try:
					src_img = self._find_asset_image(asset_dir, it["image"])
					if not src_img and it["prompt"]:
						if not Path(MFLUX_BIN).exists():
							raise RuntimeError(f"mflux not found at {MFLUX_BIN}")
						out_png = asset_dir / "prompt.png"
						self._run_subproc(
							run_id,
							[
								MFLUX_BIN,
								"--model", "mflux-community/z-image-turbo-mflux-q4",
								"--base-model", "z-image-turbo",
								"--steps", "9", "--width", "1024", "--height", "1024",
								"--seed", str(seed + idx),
								"--prompt", FRAME_PROMPT.format(it["prompt"]),
								"--output", str(out_png),
							],
							ws,
							f"2D:{aname}",
						)
						src_img = out_png

					if not src_img:
						raise FileNotFoundError(f"No prompt or reference image for {aname}")

					# A-pose redraw for characters when requested
					if do_apose and it["kind"] == "character" and src_img.name not in ("apose.png", "cut.png") and Path(MFLUX_EDIT_BIN).exists():
						self._update_item(run_id, idx, stage="apose", progress=18)
						apose_png = asset_dir / "apose.png"
						self._run_subproc(
							run_id,
							[
								MFLUX_EDIT_BIN,
								"-m", "flux2-klein-4b", "-q", "8",
								"--steps", "4", "--width", "1024", "--height", "1024",
								"--seed", str(seed + idx),
								"--image-paths", str(src_img),
								"--prompt", APOSE_PROMPT,
								"--output", str(apose_png),
							],
							ws,
							f"APose:{aname}",
						)
						src_img = apose_png

					# Background cutout
					cut_png = asset_dir / "cut.png"
					if src_img != cut_png:
						self._update_item(run_id, idx, stage="cutout", progress=26)
						self._run_subproc(
							run_id,
							["uvx", "--from", "rembg[cpu,cli]", "rembg", "i", "-m", "isnet-general-use", str(src_img), str(cut_png)],
							ws,
							f"Cutout:{aname}",
						)
					ready_for_3d.append((idx, it, asset_dir, cut_png))
					self._update_item(run_id, idx, stage="ready_3d", progress=32)
				except Exception as exc:
					self._log(run_id, f"[autopilot] {aname} failed in 2D prep: {exc}")
					self._update_item(run_id, idx, status="failed", error=str(exc))

			# ── PHASE 2: 3D Shape + PBR Paint (Colab Batch OR Local MLX) ──
			use_colab_3d = compute_mode in ("hybrid", "colab") and len(ready_for_3d) > 0
			use_colab_unirig = compute_mode in ("hybrid", "colab") and do_rig and rig_method == "unirig"
			ready_for_polish: list[tuple[int, dict[str, Any], Path]] = []

			if use_colab_3d:
				self._set_stage(run_id, f"Phase 2/4: Colab {gpu} Batch Hunyuan3D 2.1 ({len(ready_for_3d)} asset(s))")
				colab_items = [
					{"assetName": it["name"], "imagePath": cut_png, "assetDir": asset_dir}
					for _, it, asset_dir, cut_png in ready_for_3d
				]
				for idx, _, _, _ in ready_for_3d:
					self._update_item(run_id, idx, stage="colab_3d", progress=40)

				colab_session_started = DEFAULT_SESSION
				# Keep session warm if we'll immediately run UniRig in Phase 4!
				keep_warm = use_colab_unirig and any(it["kind"] == "character" for _, it, _, _ in ready_for_3d)
				self.colab.run_hunyuan_batch(
					colab_items,
					run_shape=True,
					run_paint=do_paint,
					gpu=gpu,
					faces=max(it["tris"] for _, it, _, _ in ready_for_3d),
					views=9 if paint_hq else 6,
					view_res=768 if paint_hq else 512,
					seed=seed,
					session=DEFAULT_SESSION,
					auto_stop=not keep_warm and auto_stop,
					log_cb=lambda m: self._log(run_id, m),
					cancel_cb=cancel_ev.is_set,
				)
				if not keep_warm and auto_stop:
					colab_session_started = None
				for idx, it, asset_dir, _ in ready_for_3d:
					self._update_item(run_id, idx, stage="3d_done", progress=60)
					ready_for_polish.append((idx, it, asset_dir))
			else:
				self._set_stage(run_id, "Phase 2/4: Local Apple Silicon MLX Hunyuan3D")
				hy3d_bin = str(Path(HY3D_HOME) / ".build" / "release" / "hy3d")
				for idx, it, asset_dir, cut_png in ready_for_3d:
					if cancel_ev.is_set():
						raise RuntimeError("Cancelled by user")
					aname = it["name"]
					try:
						self._update_item(run_id, idx, stage="local_shape", progress=40)
						shape_glb = asset_dir / "shape.glb"
						self._run_subproc(
							run_id,
							[
								hy3d_bin, "shape", str(cut_png), "-o", str(shape_glb),
								"--weights", str(Path(HY3D_HOME) / "weights" / "shape-large"),
								"--steps", "8", "--octree", "384", "--seed", str(seed + idx),
							],
							ws,
							f"Shape:{aname}",
						)
						if do_paint:
							self._update_item(run_id, idx, stage="local_paint", progress=52)
							low_glb = asset_dir / "low.glb"
							self._run_subproc(
								run_id,
								[BLENDER_BIN, "-b", "-P", str(PIPELINE_ROOT / "gen3d" / "fit.py"), "--", str(shape_glb), str(low_glb), "--tris", str(it["tris"])],
								ws,
								f"Decimate:{aname}",
							)
							paint_glb = asset_dir / "paint.glb"
							pcmd = [
								hy3d_bin, "paint", str(low_glb), str(cut_png), "-o", str(paint_glb),
								"--weights", str(Path(HY3D_HOME) / "weights" / "paint-root"),
								"--model", "pbr", "--tex", "2048",
							]
							if not paint_hq:
								pcmd += ["--steps", "12", "--res", "512", "--no-superres"]
							self._run_subproc(run_id, pcmd, ws, f"Paint:{aname}")
						ready_for_polish.append((idx, it, asset_dir))
						self._update_item(run_id, idx, stage="3d_done", progress=60)
					except Exception as exc:
						self._log(run_id, f"[autopilot] {aname} failed in local 3D: {exc}")
						self._update_item(run_id, idx, status="failed", error=str(exc))

			# ── PHASE 3: Mac Local Mesh Tools (Repair / Retopo / UV / Bake / Fit / Collision) ──
			self._set_stage(run_id, "Phase 3/4: Local Mesh Repair, Optimize & Roblox Fit")
			fitted_items: list[tuple[int, dict[str, Any], Path, Path]] = []

			for idx, it, asset_dir in ready_for_polish:
				if cancel_ev.is_set():
					raise RuntimeError("Cancelled by user")
				aname = it["name"]
				try:
					src_mesh = (
						next((asset_dir / n for n in ("paint.obj", "paint_hq.glb", "paint.glb", "shape.glb") if (asset_dir / n).exists()), None)
					)
					if not src_mesh:
						raise FileNotFoundError(f"No 3D mesh produced for {aname}")

					working_mesh = src_mesh
					if do_retopo:
						self._update_item(run_id, idx, stage="retopo", progress=65)
						self._log(run_id, f"[{aname}] Running 3DGenStudio Auto Retopo ({it['tris']} faces)…")
						retopo_glb = asset_dir / "retopo.glb"
						auto_retopo_file(
							working_mesh,
							retopo_glb,
							options={"target_faces": min(it["tris"], 16000), "watertight": True, "shell_resolution": 200},
						)
						self._log(run_id, f"[{aname}] Running 3DGenStudio Auto UV…")
						uv_glb = asset_dir / "retopo_uv.glb"
						auto_uv_file(retopo_glb, uv_glb, options={"resolution": 1024})
						self._log(run_id, f"[{aname}] Baking high-to-low PBR maps onto retopo mesh…")
						baked_glb = asset_dir / "retopo_baked.glb"
						bake_maps_file(
							uv_glb,
							src_mesh,
							asset_dir / "baked_maps",
							out_glb=baked_glb,
							options={"maps": ["normal", "ao", "base_color", "roughness", "metallic"], "resolution": 1024, "samples": 8},
						)
						working_mesh = baked_glb
					elif do_repair and working_mesh.suffix.lower() in (".glb", ".gltf", ".obj"):
						self._update_item(run_id, idx, stage="repair", progress=66)
						self._log(run_id, f"[{aname}] Running UV-preserving topology repair…")
						rep_glb = asset_dir / "repaired.glb"
						rep = repair_mesh_file(working_mesh, rep_glb, options={"preserve_uv": True, "close_holes": True})
						after = rep["stats"]["after"]
						self._log(
							run_id,
							f"[{aname}] Repair done: {after['non_manifold_edges']} non-manifold, {after['boundary_edges']} open edges",
						)
						working_mesh = rep_glb

					# Fit for Roblox (exact height, bottom-center pivot, <=20k tris, 1024px tex, normal bake)
					self._update_item(run_id, idx, stage="fit", progress=74)
					fitted_glb = asset_dir / "fitted_hq.glb"
					fit_cmd = [
						BLENDER_BIN, "-b", "-P", str(PIPELINE_ROOT / "gen3d" / "fit.py"), "--",
						str(working_mesh), str(fitted_glb),
						"--tris", str(it["tris"]),
						"--height", str(it["height"]),
						"--texsize", "1024",
						"--preview", str(asset_dir / "preview.png"),
					]
					if it["kind"] == "character":
						fit_cmd.append("--protect-joints")
					hi_shape = asset_dir / "shape.glb"
					if hi_shape.exists() and hi_shape != working_mesh and not do_retopo:
						fit_cmd += ["--bake-from", str(hi_shape)]
					self._run_subproc(run_id, fit_cmd, ws, f"Fit:{aname}")

					final_mesh = fitted_glb
					if do_flatten:
						self._update_item(run_id, idx, stage="flatten", progress=78)
						flat_glb = asset_dir / "fitted_flat.glb"
						self._log(run_id, f"[{aname}] Flattening PBR -> single Roblox mobile albedo…")
						flatten_pbr_file(fitted_glb, flat_glb, resolution=1024, samples=32, lighting="studio")
						final_mesh = flat_glb

					if do_collision:
						self._log(run_id, f"[{aname}] Generating CoACD convex collision hulls…")
						generate_collision_file(final_mesh, asset_dir / f"{aname}_collision.glb")

					fitted_items.append((idx, it, asset_dir, final_mesh))
				except Exception as exc:
					self._log(run_id, f"[autopilot] {aname} failed in polish/fit: {exc}")
					self._update_item(run_id, idx, status="failed", error=str(exc))

			# ── PHASE 4: Rigging (Colab UniRig Batch OR Local Curve-Skeleton) + Audit + Stage ──
			chars_to_rig = [(idx, it, adir, mesh_p) for idx, it, adir, mesh_p in fitted_items if do_rig and it["kind"] == "character"]

			if chars_to_rig and use_colab_unirig:
				self._set_stage(run_id, f"Phase 4/4: Colab UniRig Neural Rigging ({len(chars_to_rig)} character(s))")
				ur_items = [
					{"assetName": it["name"], "meshPath": mesh_p, "assetDir": adir}
					for _, it, adir, mesh_p in chars_to_rig
				]
				for idx, _, _, _ in chars_to_rig:
					self._update_item(run_id, idx, stage="colab_unirig", progress=84)
				colab_session_started = DEFAULT_SESSION
				self.colab.run_unirig_batch(
					ur_items,
					gpu=gpu,
					session=DEFAULT_SESSION,
					auto_stop=auto_stop,
					log_cb=lambda m: self._log(run_id, m),
					cancel_cb=cancel_ev.is_set,
				)
				if auto_stop:
					colab_session_started = None

			self._set_stage(run_id, "Phase 4/4: Compiling Rigs, Game-Ready Audit & Staging")
			for idx, it, asset_dir, final_mesh in fitted_items:
				if cancel_ev.is_set():
					raise RuntimeError("Cancelled by user")
				aname = it["name"]
				deliverable = final_mesh
				try:
					if do_rig and it["kind"] == "character":
						self._update_item(run_id, idx, stage="rig_compile", progress=90)
						unirig_glb = asset_dir / "rigged.glb"
						joints_source: Path
						if unirig_glb.exists():
							joints_source = unirig_glb
						else:
							self._log(run_id, f"[{aname}] Extracting local 3D Curve Skeleton -> joints.json…")
							skel_res = extract_shape_skeleton_to_joints(final_mesh, resolution=96)
							joints_source = asset_dir / "joints.json"
							joints_source.write_text(json.dumps(skel_res["joints"], indent=2), encoding="utf-8")

						skinned_fbx = asset_dir / f"{aname}_skinned.fbx"
						weights_flag = "heat" if joints_source.suffix.lower() == ".glb" else "auto"
						self._run_subproc(
							run_id,
							[
								BLENDER_BIN, "-b", "-P", str(PIPELINE_ROOT / "gen3d" / "rig.py"), "--",
								str(final_mesh), str(joints_source), str(skinned_fbx),
								"--weights", weights_flag,
								"--preview", str(asset_dir / "rig.png"),
							],
							ws,
							f"Rig:{aname}",
						)
						deliverable = skinned_fbx

					# Game-Ready Roblox Audit
					self._update_item(run_id, idx, stage="audit", progress=96)
					audit = inspect_mesh_file(final_mesh, preset="roblox")
					self._log(
						run_id,
						f"[{aname}] Roblox Audit: {audit['summary']['pass']} pass, "
						f"{audit['summary']['warn']} warn, {audit['summary']['fail']} fail",
					)

					if do_stage and deliverable.exists():
						imp = ws / "assets" / "import"
						imp.mkdir(parents=True, exist_ok=True)
						shutil.copy2(deliverable, imp / deliverable.name)
						self._log(run_id, f"[{aname}] Staged {deliverable.name} -> assets/import/")

					self._update_item(
						run_id,
						idx,
						status="done",
						stage="done",
						progress=100,
						outputModel=str(deliverable.relative_to(asset_dir)),
						audit=audit["summary"],
					)
				except Exception as exc:
					self._log(run_id, f"[autopilot] {aname} failed in rig/audit: {exc}")
					self._update_item(run_id, idx, status="failed", error=str(exc))

			with self._lock:
				r = self._runs[run_id]
				any_failed = any(i["status"] == "failed" for i in r["items"])
				all_failed = all(i["status"] == "failed" for i in r["items"])
				r["status"] = "failed" if all_failed else ("done_with_errors" if any_failed else "done")
				r["currentStage"] = "Complete"
				r["finishedAt"] = time.time()
				r["logs"].append(f"[autopilot] Run {run_id} finished ({r['status']})")
				snap = json.loads(json.dumps(r))
			self._emit(snap)
		except Exception as exc:
			with self._lock:
				r = self._runs[run_id]
				r["status"] = "cancelled" if cancel_ev.is_set() else "failed"
				r["currentStage"] = f"Stopped: {exc}"
				r["finishedAt"] = time.time()
				r["logs"].append(f"[autopilot] Aborted: {exc}")
				snap = json.loads(json.dumps(r))
			self._emit(snap)
		finally:
			# CRITICAL: Never leave a Colab GPU VM running after Autopilot finishes or crashes!
			if colab_session_started and auto_stop:
				try:
					self.colab.stop_session(colab_session_started, log_cb=lambda m: self._log(run_id, m))
				except Exception:
					pass
			with self._lock:
				if self._active_run_id == run_id:
					self._active_run_id = None
				self._cancel_flags.pop(run_id, None)
