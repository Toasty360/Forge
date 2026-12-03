"""Unified Pipeline Job Queue — runs Mac local tools, 3DGenStudio Mesh Tools, and Hybrid Colab GPU jobs."""
from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .colab_runner import ColabOrchestrator, DEFAULT_SESSION
from .meshtools import (
	auto_retopo_file,
	auto_uv_file,
	bake_maps_file,
	convert_glb_to_fbx_file,
	extract_shape_skeleton_to_joints,
	flatten_pbr_file,
	generate_collision_file,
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

MAX_LOG_LINES = 500
MAX_HISTORY = 80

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


@dataclass
class Job:
	id: str
	stage: str
	asset_name: str
	label: str
	cmd: list[str]
	cwd: str
	params: dict[str, Any] = field(default_factory=dict)
	status: str = "queued"
	progress: int = 0
	output_model: str | None = None
	created_at: float = field(default_factory=time.time)
	started_at: float | None = None
	finished_at: float | None = None
	return_code: int | None = None
	logs: list[str] = field(default_factory=list)
	error: str | None = None
	_runner: Callable[["Job", threading.Event], None] | None = field(default=None, repr=False)

	def to_summary(self) -> dict[str, Any]:
		now = time.time()
		elapsed = None
		if self.started_at is not None:
			elapsed = round((self.finished_at or now) - self.started_at, 1)
		return {
			"id": self.id,
			"stage": self.stage,
			"assetName": self.asset_name,
			"label": self.label,
			"status": self.status,
			"progress": self.progress,
			"outputModel": self.output_model,
			"createdAt": self.created_at,
			"startedAt": self.started_at,
			"finishedAt": self.finished_at,
			"elapsedSec": elapsed,
			"returnCode": self.return_code,
			"error": self.error,
			"logTail": self.logs[-14:],
			"logCount": len(self.logs),
		}

	def to_detail(self) -> dict[str, Any]:
		d = self.to_summary()
		d["cmd"] = self.cmd
		d["params"] = self.params
		d["logs"] = self.logs
		return d


class JobManager:
	def __init__(
		self,
		ws: WorkspaceManager,
		data_dir: Path,
		on_update: Callable[[], None] | None = None,
		colab: ColabOrchestrator | None = None,
	):
		self.ws = ws
		self.colab = colab or ColabOrchestrator()
		self.jobs_file = data_dir / "jobs.json"
		self._on_update = on_update
		self._lock = threading.Lock()
		self._jobs: dict[str, Job] = {}
		self._order: list[str] = []
		self._queue: queue.Queue[str] = queue.Queue()
		self._active_proc: subprocess.Popen[str] | None = None
		self._active_cancel: threading.Event | None = None
		self._active_job_id: str | None = None
		self._load_history()
		self._worker = threading.Thread(target=self._run_loop, name="roblox-forge-worker", daemon=True)
		self._worker.start()

	def _notify(self) -> None:
		if self._on_update:
			try:
				self._on_update()
			except Exception:
				pass

	def _append_log(self, job: Job, line: str, progress: int | None = None) -> None:
		with self._lock:
			job.logs.append(line)
			if len(job.logs) > MAX_LOG_LINES:
				job.logs = job.logs[-MAX_LOG_LINES:]
			if progress is not None:
				job.progress = max(0, min(100, int(progress)))
		self._notify()

	def _load_history(self) -> None:
		if not self.jobs_file.exists():
			return
		try:
			raw = json.loads(self.jobs_file.read_text(encoding="utf-8"))
			for item in raw[-MAX_HISTORY:]:
				status = item.get("status", "failed")
				if status in ("queued", "running"):
					status = "cancelled"
				j = Job(
					id=item["id"],
					stage=item["stage"],
					asset_name=item["assetName"],
					label=item["label"],
					cmd=item.get("cmd", []),
					cwd=item.get("cwd", str(self.ws.workspace)),
					params=item.get("params", {}),
					status=status,
					progress=int(item.get("progress", 100 if status == "done" else 0)),
					output_model=item.get("outputModel"),
					created_at=item.get("createdAt", time.time()),
					started_at=item.get("startedAt"),
					finished_at=item.get("finishedAt"),
					return_code=item.get("returnCode"),
					logs=item.get("logs", [])[-100:],
					error=item.get("error"),
				)
				self._jobs[j.id] = j
				self._order.append(j.id)
		except Exception:
			pass

	def _persist(self) -> None:
		try:
			data = []
			for jid in self._order[-MAX_HISTORY:]:
				j = self._jobs[jid]
				data.append({
					"id": j.id,
					"stage": j.stage,
					"assetName": j.asset_name,
					"label": j.label,
					"cmd": j.cmd,
					"cwd": j.cwd,
					"params": j.params,
					"status": j.status,
					"progress": j.progress,
					"outputModel": j.output_model,
					"createdAt": j.created_at,
					"startedAt": j.started_at,
					"finishedAt": j.finished_at,
					"returnCode": j.return_code,
					"logs": j.logs[-100:],
					"error": j.error,
				})
			self.jobs_file.write_text(json.dumps(data, indent=2), encoding="utf-8")
		except Exception:
			pass

	def _find_image(self, asset_dir: Path, rel: str | None = None) -> Path:
		if rel:
			p = (asset_dir / rel).resolve()
			if p.exists():
				return p
		for cand in ("cut.png", "apose.png", "prompt.png", "ref.png", "ref.jpg", "ref.webp"):
			p = next(asset_dir.rglob(cand), None)
			if p:
				return p
		raise FileNotFoundError(f"No input image found in {asset_dir}")

	def _resolve_src_mesh(self, asset_dir: Path, asset_name: str, src_rel: str | None = None) -> Path:
		if src_rel:
			p = (asset_dir / src_rel).resolve()
			if p.exists():
				return p
		return self.ws.resolve_raw_model_path(asset_name, None)

	def _build_native_job(
		self,
		stage: str,
		asset_name: str,
		params: dict[str, Any],
	) -> tuple[str, Callable[[Job, threading.Event], None]] | None:
		ws = self.ws.workspace
		asset_dir = ws / "assets" / "generated" / asset_name

		# ── 3DGENSTUDIO LOCAL MESH TOOLS ──

		if stage == "mesh_repair":
			src = self._resolve_src_mesh(asset_dir, asset_name, params.get("src"))
			dst = src.parent / str(params.get("out") or "repaired.glb")
			opts = {
				"method": str(params.get("method") or "remove"),
				"preserve_uv": bool(params.get("preserveUv", True)),
				"close_holes": bool(params.get("closeHoles", True)),
				"max_hole_size": int(params.get("maxHoleSize", 30)),
			}

			def run(job: Job, _cancel: threading.Event) -> None:
				res = repair_mesh_file(
					src, dst, options=opts,
					progress=lambda s, f, m: self._append_log(job, f"[repair:{s}] {m}", int(f * 100)),
				)
				after = res["stats"]["after"]
				before = res["stats"]["before"]
				self._append_log(
					job,
					f"[repair] Non-manifold: {before['non_manifold_edges']} -> {after['non_manifold_edges']}, "
					f"Open edges: {before['boundary_edges']} -> {after['boundary_edges']}, "
					f"UV preserved: {res['stats'].get('uv_preserved')}",
					100,
				)
				job.output_model = str(dst.relative_to(asset_dir))

			return (f"Mesh Repair: {asset_name}", run)

		if stage == "mesh_retopo":
			src = self._resolve_src_mesh(asset_dir, asset_name, params.get("src"))
			target_faces = min(int(params.get("targetFaces", 12000)), 20000)
			watertight = bool(params.get("watertight", True))
			shell_res = int(params.get("shellResolution", 220))
			mirror = str(params.get("mirror") or "off")
			preserve_features = bool(params.get("preserveFeatures", False))
			chain_uv_bake = bool(params.get("chainUvBake", True))
			dst = src.parent / str(params.get("out") or ("retopo_baked.glb" if chain_uv_bake else "retopo.glb"))

			def run(job: Job, _cancel: threading.Event) -> None:
				retopo_path = src.parent / "retopo.glb"
				res = auto_retopo_file(
					src, retopo_path,
					options={
						"target_faces": target_faces,
						"watertight": watertight,
						"shell_resolution": shell_res,
						"mirror": mirror,
						"preserve_features": preserve_features,
					},
					progress=lambda s, f, m: self._append_log(job, f"[retopo:{s}] {m}", int(f * (50 if chain_uv_bake else 100))),
				)
				self._append_log(job, f"[retopo] Clean mesh: {res['faces']:,} faces, {res['vertices']:,} verts")
				final_p = retopo_path
				if chain_uv_bake:
					uv_path = src.parent / "retopo_uv.glb"
					auto_uv_file(
						retopo_path, uv_path,
						options={"resolution": 1024},
						progress=lambda s, f, m: self._append_log(job, f"[autouv:{s}] {m}", 50 + int(f * 25)),
					)
					bake_maps_file(
						uv_path, src, src.parent / "baked_maps", out_glb=dst,
						options={"maps": ["normal", "ao", "base_color", "roughness", "metallic"], "resolution": 1024, "samples": 8},
						progress=lambda s, f, m: self._append_log(job, f"[bake:{s}] {m}", 75 + int(f * 25)),
					)
					final_p = dst
					self._append_log(job, f"[retopo] Auto-UV + High-to-Low PBR bake -> {dst.name}", 100)
				job.output_model = str(final_p.relative_to(asset_dir))

			return (f"Auto Retopo ({target_faces:,} tris): {asset_name}", run)

		if stage == "mesh_autouv":
			src = self._resolve_src_mesh(asset_dir, asset_name, params.get("src"))
			dst = src.parent / str(params.get("out") or f"{src.stem}_uv.glb")
			use_seg = bool(params.get("useSegmentation", False))
			part_count = int(params.get("partCount", 8))
			res_px = int(params.get("resolution", 1024))

			def run(job: Job, _cancel: threading.Event) -> None:
				res = auto_uv_file(
					src, dst,
					options={"resolution": res_px, "hide_seams": True},
					use_segmentation=use_seg,
					part_count=part_count,
					progress=lambda s, f, m: self._append_log(job, f"[autouv:{s}] {m}", int(f * 100)),
				)
				st = res.get("stats", {})
				self._append_log(
					job,
					f"[autouv] {st.get('n_charts', '?')} islands, coverage={st.get('uv_coverage', 0):.1%}, output={dst.name}",
					100,
				)
				job.output_model = str(dst.relative_to(asset_dir))

			return (f"Auto UV ({'SmartSeg' if use_seg else 'Standard'}): {asset_name}", run)

		if stage == "mesh_bake":
			low = self._resolve_src_mesh(asset_dir, asset_name, params.get("src"))
			high_rel = params.get("highSrc")
			if high_rel:
				high = (asset_dir / high_rel).resolve()
			else:
				high = next((asset_dir / n for n in ("paint.obj", "paint_hq.glb", "paint.glb", "shape.glb") if (asset_dir / n).exists() and (asset_dir / n).resolve() != low), None)
			if not high or not high.exists():
				raise FileNotFoundError(f"No high-poly source mesh found to bake from in {asset_dir}")
			dst = low.parent / str(params.get("out") or f"{low.stem}_baked.glb")
			res_px = int(params.get("resolution", 1024))
			samples = int(params.get("samples", 8))
			maps = list(params.get("maps") or ["normal", "ao", "base_color", "roughness", "metallic"])

			def run(job: Job, _cancel: threading.Event) -> None:
				res = bake_maps_file(
					low, high, low.parent / "baked_maps", out_glb=dst,
					options={"maps": maps, "resolution": res_px, "samples": samples},
					progress=lambda s, f, m: self._append_log(job, f"[bake:{s}] {m}", int(f * 100)),
				)
				self._append_log(job, f"[bake] Baked {list(res['maps'].keys())} -> {dst.name}", 100)
				job.output_model = str(dst.relative_to(asset_dir))

			return (f"Bake PBR ({res_px}px): {asset_name}", run)

		if stage == "mesh_flatten":
			src = self._resolve_src_mesh(asset_dir, asset_name, params.get("src"))
			dst = src.parent / str(params.get("out") or "fitted_flat.glb")
			res_px = int(params.get("resolution", 1024))
			samples = int(params.get("samples", 32))
			lighting = str(params.get("lighting") or "studio")

			def run(job: Job, _cancel: threading.Event) -> None:
				flatten_pbr_file(
					src, dst, resolution=res_px, samples=samples, lighting=lighting,
					progress=lambda s, f, m: self._append_log(job, f"[flatten:{s}] {m}", int(f * 100)),
				)
				self._append_log(job, f"[flatten] Single mobile albedo GLB -> {dst.name}", 100)
				job.output_model = str(dst.relative_to(asset_dir))

			return (f"Flatten PBR -> Albedo: {asset_name}", run)

		if stage == "mesh_collision":
			src = self._resolve_src_mesh(asset_dir, asset_name, params.get("src"))
			dst = src.parent / str(params.get("out") or f"{asset_name}_collision.glb")
			method = str(params.get("method") or "decomposition")
			max_hulls = int(params.get("maxHulls", 12))

			def run(job: Job, _cancel: threading.Event) -> None:
				res = generate_collision_file(
					src, dst, options={"method": method, "max_hulls": max_hulls},
					progress=lambda s, f, m: self._append_log(job, f"[collision:{s}] {m}", int(f * 100)),
				)
				st = res["stats"]
				self._append_log(job, f"[collision] Generated {st['parts']} hull(s), {st['faces']} faces -> {dst.name}", 100)
				job.output_model = str(dst.relative_to(asset_dir))

			return (f"Collision Hulls ({method}): {asset_name}", run)

		if stage == "mesh_skeleton":
			src = self._resolve_src_mesh(asset_dir, asset_name, params.get("src"))
			resolution = int(params.get("resolution", 96))

			def run(job: Job, _cancel: threading.Event) -> None:
				res = extract_shape_skeleton_to_joints(
					src, resolution=resolution,
					progress=lambda s, f, m: self._append_log(job, f"[skeleton:{s}] {m}", int(f * 100)),
				)
				saved = self.ws.save_joints(asset_name, res["joints"], mirror_lr=False)
				n_j = saved["jointCount"]
				n_ch = len(res["joints"].get("chains") or [])
				self._append_log(job, f"[skeleton] Extracted {n_j} joints + {n_ch} limb chains -> joints.json", 100)

			return (f"Auto Curve-Skeleton: {asset_name}", run)

		if stage == "mesh_export_fbx":
			src = self._resolve_src_mesh(asset_dir, asset_name, params.get("src"))
			dst = src.parent / str(params.get("out") or f"{asset_name}.fbx")
			preset = str(params.get("preset") or "generic")

			def run(job: Job, _cancel: threading.Event) -> None:
				res = convert_glb_to_fbx_file(
					src, dst, preset=preset,
					progress=lambda s, f, m: self._append_log(job, f"[fbx:{s}] {m}", int(f * 100)),
				)
				self._append_log(job, f"[fbx] Validated FBX export -> {dst.name} ({res['stats'].get('bones', 0)} bones)", 100)
				job.output_model = str(dst.relative_to(asset_dir))

			return (f"Validated FBX Export: {asset_name}", run)

		# ── HYBRID COLAB GPU STAGES ──

		if stage == "colab_hy21":
			asset_dir.mkdir(parents=True, exist_ok=True)
			src_img = self._find_image(asset_dir, params.get("image"))
			gpu = str(params.get("gpu") or "L4")
			run_shape = bool(params.get("shape", True))
			run_paint = bool(params.get("paint", True))
			hq = bool(params.get("hq", False))
			faces = min(int(params.get("faces", 19000)), 20000)
			auto_stop = bool(params.get("autoStop", True))
			seed = int(params.get("seed", 1234))

			def run(job: Job, cancel_ev: threading.Event) -> None:
				self.colab.run_hunyuan_batch(
					[{"assetName": asset_name, "imagePath": src_img, "assetDir": asset_dir}],
					run_shape=run_shape,
					run_paint=run_paint,
					gpu=gpu,
					faces=faces,
					views=9 if hq else 6,
					view_res=768 if hq else 512,
					seed=seed,
					session=DEFAULT_SESSION,
					auto_stop=auto_stop,
					log_cb=lambda m: self._append_log(job, m),
					cancel_cb=cancel_ev.is_set,
				)
				if (asset_dir / "paint.obj").exists():
					job.output_model = "paint.obj"
				elif (asset_dir / "shape.glb").exists():
					job.output_model = "shape.glb"
				job.progress = 100

			return (f"Colab {gpu} Hunyuan3D 2.1 ({'HQ' if hq else 'Fast'}): {asset_name}", run)

		if stage == "colab_unirig":
			src = self._resolve_src_mesh(asset_dir, asset_name, params.get("src"))
			gpu = str(params.get("gpu") or "L4")
			auto_stop = bool(params.get("autoStop", True))

			def run(job: Job, cancel_ev: threading.Event) -> None:
				self.colab.run_unirig_batch(
					[{"assetName": asset_name, "meshPath": src, "assetDir": asset_dir}],
					gpu=gpu,
					session=DEFAULT_SESSION,
					auto_stop=auto_stop,
					log_cb=lambda m: self._append_log(job, m),
					cancel_cb=cancel_ev.is_set,
				)
				job.output_model = "rigged.glb"
				job.progress = 100

			return (f"Colab {gpu} UniRig Neural Skeleton: {asset_name}", run)

		return None

	def _build_command(self, stage: str, asset_name: str, params: dict[str, Any]) -> tuple[str, list[str]]:
		ws = self.ws.workspace
		gen3d_dir = PIPELINE_ROOT / "gen3d"
		art_dir = PIPELINE_ROOT / "art"
		anim_dir = PIPELINE_ROOT / "anim"
		blender_dir = PIPELINE_ROOT / "blender"
		asset_dir = ws / "assets" / "generated" / asset_name
		hy3d_bin = str(Path(HY3D_HOME) / ".build" / "release" / "hy3d")

		# ── 2D IMAGE STAGES ──

		if stage == "image_gen":
			prompt = str(params.get("prompt", "")).strip()
			if not prompt:
				raise ValueError("image_gen requires 'prompt'")
			asset_dir.mkdir(parents=True, exist_ok=True)
			out_file = asset_dir / str(params.get("out", "prompt.png"))
			wrapped = FRAME_PROMPT.format(prompt) if params.get("wrapFrame", True) else prompt
			cmd = [
				MFLUX_BIN,
				"--model", "mflux-community/z-image-turbo-mflux-q4",
				"--base-model", "z-image-turbo",
				"--steps", str(params.get("steps", 9)),
				"--width", str(params.get("width", 1024)),
				"--height", str(params.get("height", 1024)),
				"--prompt", wrapped,
				"--output", str(out_file),
			]
			if params.get("seed") not in (None, ""):
				cmd += ["--seed", str(params["seed"])]
			return (f"2D image (Z-Image Turbo): {asset_name}", cmd)

		if stage == "apose":
			asset_dir.mkdir(parents=True, exist_ok=True)
			src_img = self._find_image(asset_dir, params.get("image"))
			out_file = asset_dir / "apose.png"
			cmd = [
				MFLUX_EDIT_BIN,
				"-m", "flux2-klein-4b", "-q", "8",
				"--steps", str(params.get("steps", 4)),
				"--width", "1024", "--height", "1024",
				"--image-paths", str(src_img),
				"--prompt", str(params.get("prompt") or APOSE_PROMPT),
				"--output", str(out_file),
			]
			if params.get("seed") not in (None, ""):
				cmd += ["--seed", str(params["seed"])]
			return (f"2D A-pose redraw: {asset_name}", cmd)

		if stage == "cutout":
			asset_dir.mkdir(parents=True, exist_ok=True)
			src_img = self._find_image(asset_dir, params.get("image"))
			out_file = asset_dir / "cut.png"
			model = str(params.get("model", "isnet-general-use"))
			cmd = ["uvx", "--from", "rembg[cpu,cli]", "rembg", "i", "-m", model, str(src_img), str(out_file)]
			return (f"2D cutout ({model}): {asset_name}", cmd)

		if stage == "compose_icons":
			script = art_dir / "compose.py"
			return ("2D compose store & HUD icons", ["python3", str(script)])

		if stage == "wings_icons":
			script = art_dir / "wings_icons.py"
			return ("2D render wings icons (Blender)", [BLENDER_BIN, "-b", "-P", str(script)])

		if stage == "brand_art":
			script = art_dir / "brand.py"
			return ("2D build brand artwork", ["python3", str(script)])

		# ── 3D SHAPE & PAINT STAGES (Local MLX) ──

		if stage == "shape":
			asset_dir.mkdir(parents=True, exist_ok=True)
			src_img = self._find_image(asset_dir, params.get("image"))
			out_file = asset_dir / "shape.glb"
			cmd = [
				hy3d_bin, "shape", str(src_img), "-o", str(out_file),
				"--weights", str(Path(HY3D_HOME) / "weights" / "shape-large"),
				"--steps", str(params.get("steps", 8)),
				"--octree", str(params.get("octree", 384)),
			]
			if params.get("seed") not in (None, ""):
				cmd += ["--seed", str(params["seed"])]
			return (f"3D shape (Hunyuan3D MLX): {asset_name}", cmd)

		if stage == "paint":
			asset_dir.mkdir(parents=True, exist_ok=True)
			src_img = self._find_image(asset_dir, params.get("image"))
			src_mesh_rel = params.get("src")
			if src_mesh_rel:
				src_mesh = (asset_dir / src_mesh_rel).resolve()
			else:
				src_mesh = next(asset_dir.rglob("low.glb"), None) or next(asset_dir.rglob("low.obj"), None) or next(asset_dir.rglob("shape.glb"), None)
			if not src_mesh or not src_mesh.exists():
				raise FileNotFoundError(f"No mesh to paint in {asset_dir}")
			out_file = src_mesh.parent / ("paint_hq.glb" if params.get("hq") else "paint.glb")
			tex = int(params.get("tex", 2048))
			cmd = [
				hy3d_bin, "paint", str(src_mesh), str(src_img), "-o", str(out_file),
				"--weights", str(Path(HY3D_HOME) / "weights" / "paint-root"),
				"--model", "pbr", "--tex", str(tex),
			]
			if not params.get("hq"):
				cmd += ["--steps", "12", "--res", "512", "--no-superres"]
			return (f"3D PBR paint ({'HQ' if params.get('hq') else 'Fast'}): {asset_name}", cmd)

		if stage == "gen3d":
			script = gen3d_dir / "gen3d.py"
			cmd = ["python3", str(script)]
			if params.get("image"):
				img_p = Path(str(params["image"]))
				if not img_p.is_absolute():
					img_p = asset_dir / img_p
				cmd.append(str(img_p))
			elif params.get("prompt"):
				cmd += ["--prompt", str(params["prompt"])]
			else:
				raise ValueError("gen3d requires either 'prompt' or 'image'")
			cmd += ["--name", asset_name]
			if params.get("height"):
				cmd += ["--height", str(params["height"])]
			if params.get("tris"):
				cmd += ["--tris", str(min(int(params["tris"]), 20000))]
			if params.get("paint"):
				cmd.append("--paint")
			if params.get("hq"):
				cmd.append("--hq")
			if params.get("apose"):
				cmd.append("--apose")
			if params.get("noCutout"):
				cmd.append("--no-cutout")
			if params.get("cutout"):
				cmd += ["--cutout", str(params["cutout"])]
			if params.get("steps"):
				cmd += ["--steps", str(params["steps"])]
			if params.get("octree"):
				cmd += ["--octree", str(params["octree"])]
			if params.get("texsize"):
				cmd += ["--texsize", str(params["texsize"])]
			if params.get("seed") not in (None, ""):
				cmd += ["--seed", str(params["seed"])]
			mode = "PBR" if params.get("paint") else "Shape"
			return (f"gen3d ({mode}): {asset_name}", cmd)

		if stage == "fit":
			script = gen3d_dir / "fit.py"
			src_rel = params.get("src")
			if not src_rel:
				for cand in ("paint.obj", "repaired.glb", "paint_hq.glb", "paint.glb", "shape.glb", "low.obj"):
					p = next(asset_dir.rglob(cand), None)
					if p:
						src_rel = str(p.relative_to(asset_dir))
						break
			if not src_rel:
				raise FileNotFoundError(f"No source mesh found in {asset_dir}")
			src = (asset_dir / src_rel).resolve()
			out_name = params.get("out") or "fitted_hq.glb"
			dst = (src.parent / out_name).resolve()
			tris = min(int(params.get("tris", 19000)), 20000)
			height = float(params.get("height", 8))
			texsize = int(params.get("texsize", 1024))
			cmd = [
				BLENDER_BIN, "-b", "-P", str(script), "--",
				str(src), str(dst),
				"--tris", str(tris),
				"--height", str(height),
				"--texsize", str(texsize),
				"--preview", str(src.parent / "preview.png"),
			]
			if params.get("protectJoints"):
				cmd.append("--protect-joints")
			if params.get("bakeNormals", True):
				hi = src.parent / "shape.glb"
				if hi.exists() and hi != src:
					cmd += ["--bake-from", str(hi)]
			return (f"fit ({tris} tris, {height} studs): {asset_name}", cmd)

		if stage == "rig":
			script = gen3d_dir / "rig.py"
			src_rel = params.get("src")
			if not src_rel:
				for cand in ("fitted_hq.glb", "fitted_flat.glb", "fitted.glb", "painted.glb", f"{asset_name}.glb"):
					p = next(asset_dir.rglob(cand), None)
					if p:
						src_rel = str(p.relative_to(asset_dir))
						break
			if not src_rel:
				any_m = next((p for p in sorted(asset_dir.rglob("*")) if p.suffix.lower() in (".glb", ".fbx", ".obj") and not p.name.endswith("_skinned.fbx")), None)
				if any_m:
					src_rel = str(any_m.relative_to(asset_dir))
			if not src_rel:
				raise FileNotFoundError(f"No source mesh found in {asset_dir}")
			src = (asset_dir / src_rel).resolve()
			joints_rel = params.get("joints")
			if joints_rel:
				joints = (asset_dir / joints_rel).resolve()
			else:
				joints = next(asset_dir.rglob("joints.json"), None) or next((p for p in asset_dir.rglob("*.glb") if "rigged" in p.name.lower()), None)
			if not joints or not joints.exists():
				raise FileNotFoundError(f"No joints.json or UniRig GLB found in {asset_dir}. Initialize a rig template or run Curve-Skeleton first.")
			out_name = params.get("out") or f"{asset_name}_skinned.fbx"
			dst = (src.parent / out_name).resolve()
			cmd = [
				BLENDER_BIN, "-b", "-P", str(script), "--",
				str(src), str(joints), str(dst),
				"--preview", str(src.parent / "rig.png"),
			]
			if params.get("weights"):
				cmd += ["--weights", str(params["weights"])]
			if params.get("armSpread") is not None:
				cmd += ["--arm-spread", str(params["armSpread"])]
			if params.get("lowerArms") is False:
				cmd += ["--no-lower-arms"]
			if params.get("smoothRepeats") is not None:
				cmd += ["--smooth", str(params["smoothRepeats"])]
			return (f"rig (Blender): {asset_name}", cmd)

		if stage == "wings":
			script = gen3d_dir / "wings.py"
			src_rel = params.get("src") or "paint.obj"
			src = (asset_dir / src_rel).resolve()
			if not src.exists():
				found = next(asset_dir.rglob("paint.obj"), None)
				if not found:
					raise FileNotFoundError(f"Wing paint.obj not found in {asset_dir}")
				src = found
			span = float(params.get("span", 4.5))
			tris = min(int(params.get("tris", 9000)), 10000)
			dst = src.parent / f"{asset_name}_pair.glb"
			cmd = [
				BLENDER_BIN, "-b", "-P", str(script), "--",
				str(src), str(dst),
				"--span", str(span),
				"--tris", str(tris),
				"--preview", str(src.parent / "preview.png"),
			]
			return (f"wings mirror (span {span}): {asset_name}", cmd)

		if stage == "preview_shape":
			script = gen3d_dir / "preview_shape.py"
			src_rel = params.get("src") or "low.obj"
			src = (asset_dir / src_rel).resolve()
			if not src.exists():
				found = next(asset_dir.rglob("low.obj"), None) or next(asset_dir.rglob("shape.glb"), None)
				if not found:
					raise FileNotFoundError(f"No shape mesh found in {asset_dir}")
				src = found
			cmd = [BLENDER_BIN, "-b", "-P", str(script), "--", str(src), str(src.parent / "shape_preview.png")]
			return (f"preview shape: {asset_name}", cmd)

		if stage == "blender_props":
			script_name = str(params.get("script", "props.py"))
			script = blender_dir / script_name
			if not script.exists():
				raise FileNotFoundError(f"Blender prop script not found: {script}")
			return (f"blender script: {script.name}", [BLENDER_BIN, "-b", "-P", str(script)])

		# ── ANIMATION STAGES ──

		if stage == "anim_to_rbxmx":
			script = anim_dir / "to_rbxmx.py"
			clip_rel = str(params.get("clip", "")).strip()
			if not clip_rel:
				raise ValueError("anim_to_rbxmx requires 'clip' (relative path inside assets/anims/)")
			src_json = (ws / "assets" / "anims" / clip_rel).resolve()
			if not src_json.exists():
				raise FileNotFoundError(f"Animation JSON not found: {src_json}")
			dst_rbxmx = src_json.with_suffix(".rbxmx")
			return (f"anim -> RBXMX: {src_json.name}", ["python3", str(script), str(src_json), str(dst_rbxmx)])

		raise ValueError(f"Unknown pipeline stage: {stage}")

	def enqueue(self, stage: str, asset_name: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
		params = params or {}
		native = self._build_native_job(stage, asset_name, params)
		if native is not None:
			label, runner = native
			job = Job(
				id=uuid.uuid4().hex[:8],
				stage=stage,
				asset_name=asset_name,
				label=label,
				cmd=[f"<native:{stage}>"],
				cwd=str(self.ws.workspace),
				params=params,
				_runner=runner,
			)
		else:
			label, cmd = self._build_command(stage, asset_name, params)
			job = Job(
				id=uuid.uuid4().hex[:8],
				stage=stage,
				asset_name=asset_name,
				label=label,
				cmd=cmd,
				cwd=str(self.ws.workspace),
				params=params,
			)
		with self._lock:
			self._jobs[job.id] = job
			self._order.append(job.id)
			self._persist()
		self._queue.put(job.id)
		self._notify()
		return job.to_summary()

	def enqueue_batch(self, stage: str, asset_names: list[str], params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
		results = []
		for name in asset_names:
			try:
				results.append(self.enqueue(stage, name, params))
			except Exception as exc:
				results.append({"assetName": name, "stage": stage, "error": str(exc), "status": "failed"})
		return results

	def list_jobs(self) -> list[dict[str, Any]]:
		with self._lock:
			return [self._jobs[jid].to_summary() for jid in reversed(self._order[-MAX_HISTORY:])]

	def get_job(self, job_id: str) -> dict[str, Any]:
		with self._lock:
			job = self._jobs.get(job_id)
			if not job:
				raise KeyError(f"Unknown job id: {job_id}")
			return job.to_detail()

	def cancel(self, job_id: str) -> dict[str, Any]:
		with self._lock:
			job = self._jobs.get(job_id)
			if not job:
				raise KeyError(f"Unknown job id: {job_id}")
			if job.status == "queued":
				job.status = "cancelled"
				job.finished_at = time.time()
				job.logs.append("[forge] Cancelled before start.")
				self._persist()
			elif job.status == "running" and self._active_job_id == job_id:
				job.status = "cancelled"
				job.logs.append("[forge] Stopping task…")
				if self._active_cancel:
					self._active_cancel.set()
				if self._active_proc:
					try:
						self._active_proc.terminate()
					except Exception:
						pass
				self._persist()
			res = job.to_summary()
		self._notify()
		return res

	def _run_loop(self) -> None:
		while True:
			job_id = self._queue.get()
			with self._lock:
				job = self._jobs.get(job_id)
				if not job or job.status == "cancelled":
					self._queue.task_done()
					continue
				job.status = "running"
				job.started_at = time.time()
				job.progress = 5
				cancel_ev = threading.Event()
				self._active_cancel = cancel_ev
				self._active_job_id = job.id
				if not job._runner:
					job.logs.append(f"$ {' '.join(job.cmd)}")
				self._persist()
			self._notify()

			try:
				if job._runner is not None:
					job._runner(job, cancel_ev)
					with self._lock:
						job.finished_at = time.time()
						if job.status != "cancelled":
							job.status = "done"
							job.progress = 100
							job.return_code = 0
						self._active_proc = None
						self._active_cancel = None
						self._active_job_id = None
						self._persist()
				else:
					env = os.environ.copy()
					env["PYTHONUNBUFFERED"] = "1"
					env["ROBLOX_PROJECT_ROOT"] = job.cwd
					env["HY3D_HOME"] = HY3D_HOME
					env["BLENDER"] = BLENDER_BIN
					extra_paths = [
						os.path.expanduser("~/.local/bin"),
						"/opt/homebrew/bin",
						"/usr/local/bin",
					]
					env["PATH"] = ":".join(extra_paths + [env.get("PATH", "")])

					proc = subprocess.Popen(
						job.cmd,
						cwd=job.cwd,
						env=env,
						stdout=subprocess.PIPE,
						stderr=subprocess.STDOUT,
						text=True,
						bufsize=1,
					)
					with self._lock:
						self._active_proc = proc

					assert proc.stdout is not None
					last_push = 0.0
					for line in proc.stdout:
						clean = line.rstrip("\r\n")
						if not clean:
							continue
						with self._lock:
							job.logs.append(clean)
							if len(job.logs) > MAX_LOG_LINES:
								job.logs = job.logs[-MAX_LOG_LINES:]
						now = time.time()
						if now - last_push > 0.35:
							last_push = now
							self._notify()

					rc = proc.wait()
					with self._lock:
						job.return_code = rc
						job.finished_at = time.time()
						if job.status != "cancelled":
							if rc == 0:
								job.status = "done"
								job.progress = 100
								if job.stage == "rig":
									self._auto_stage_rig_output(job)
									job.output_model = f"{job.asset_name}_skinned.fbx"
								elif job.stage == "fit":
									job.output_model = str(job.params.get("out") or "fitted_hq.glb")
								elif job.stage == "shape":
									job.output_model = "shape.glb"
								elif job.stage == "paint":
									job.output_model = "paint_hq.glb" if job.params.get("hq") else "paint.glb"
							else:
								job.status = "failed"
								job.error = f"Exited with code {rc}"
						self._active_proc = None
						self._active_cancel = None
						self._active_job_id = None
						self._persist()
			except Exception as exc:
				with self._lock:
					if job.status != "cancelled":
						job.status = "failed"
						job.error = str(exc)
					job.finished_at = time.time()
					job.logs.append(f"[forge] Error: {exc}")
					self._active_proc = None
					self._active_cancel = None
					self._active_job_id = None
					self._persist()
			finally:
				self._notify()
				self._queue.task_done()

	def _auto_stage_rig_output(self, job: Job) -> None:
		try:
			asset_dir = Path(job.cwd) / "assets" / "generated" / job.asset_name
			fbx = next(asset_dir.rglob("*_skinned.fbx"), None)
			if fbx and fbx.exists():
				imp = Path(job.cwd) / "assets" / "import"
				imp.mkdir(parents=True, exist_ok=True)
				shutil.copy2(fbx, imp / fbx.name)
				job.logs.append(f"[forge] Copied {fbx.name} -> assets/import/")
		except Exception:
			pass
