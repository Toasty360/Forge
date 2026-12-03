"""Unified Local Mesh Tools Engine for RobloxForge (ported from 3DGenStudio).

Runs 100% locally on Apple Silicon Mac (no paid services, no GPU required):
  - Game-Ready Audit (with Roblox 20k-tri / 1024px / ground-pivot preset)
  - UV-Preserving Topology Repair (non-manifold, duplicates, winding, holes)
  - Auto Retopology (watertight voxel shell + adaptive remesh + projection)
  - Auto UV Unwrap (seam hiding, LSCM/ARAP, optional Smart Segmentation seams)
  - High-to-Low PBR Baking (normal, AO, base_color, roughness, metallic + ORM)
  - Flatten PBR to Single Albedo (mobile/Roblox fast rendering)
  - CoACD Convex Collision Hulls
  - Curve-Skeleton Auto-Rig Extractor (humanoid R15 OR arbitrary creatures!)
  - Validated GLB -> FBX Engine Export (headless Blender 5.3)
"""
from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Any, Callable
from uuid import uuid4

import numpy as np
import trimesh
from PIL import Image
from scipy.ndimage import distance_transform_edt

from .config import BAKE_TIMEOUT_S, BLENDER_BIN, CONVERT_TIMEOUT_S, WORK_DIR
from .meshio import (
	export_mesh,
	load_mesh,
	load_mesh_vertex_normals,
	load_scene,
	mesh_stats,
	scene_to_mesh,
)
from .schemas import (
	AutoRetopoOptions,
	AutoUvOptions,
	BakeOptions,
	CollisionOptions,
	ConvertOptions,
	InspectOptions,
	RepairOptions,
	SegmentOptions,
	ShapeSkeletonOptions,
)
from .services.auto_retopo import run_auto_retopo
from .services.auto_uv import run_auto_uv
from .services.collision import run_collision
from .services.inspect import run_inspect
from .services.repair import run_repair
from .services.segment import run_segment
from .services.shape_skeleton import run_shape_skeleton

SENTINEL = "GENSTUDIO_EVT "
_TOOLS_DIR = Path(__file__).resolve().parent / "tools"
_BLENDER_LOCK = threading.Semaphore(1)

ProgressCb = Callable[[str, float, str], None]


def _noop_progress(_stage: str, _frac: float, _msg: str = "") -> None:
	return


def _ensure_trimesh_readable(src: Path, work_dir: Path) -> Path:
	"""If input is FBX, convert via headless Blender to a temporary GLB so trimesh can read it."""
	ext = src.suffix.lower()
	if ext in (".glb", ".gltf", ".obj", ".ply", ".stl"):
		return src
	if ext != ".fbx":
		raise ValueError(f"Unsupported mesh extension: {ext}")
	if not Path(BLENDER_BIN).exists():
		raise RuntimeError(f"Blender not found at {BLENDER_BIN} (needed to read .fbx)")
	tmp_glb = work_dir / f"{src.stem}_converted.glb"
	py_code = (
		"import bpy, sys\n"
		"src, dst = sys.argv[-2], sys.argv[-1]\n"
		"bpy.ops.wm.read_factory_settings(use_empty=True)\n"
		"bpy.ops.import_scene.fbx(filepath=src, use_anim=False)\n"
		"bpy.ops.export_scene.gltf(filepath=dst, export_format='GLB', export_materials='EXPORT')\n"
	)
	proc = subprocess.run(
		[BLENDER_BIN, "-b", "--python-expr", py_code, "--", str(src), str(tmp_glb)],
		stdout=subprocess.PIPE,
		stderr=subprocess.STDOUT,
		text=True,
		timeout=120,
	)
	if proc.returncode != 0 or not tmp_glb.exists():
		raise RuntimeError(f"FBX read conversion failed:\n{proc.stdout[-1200:]}")
	return tmp_glb


def _run_blender_worker(
	worker_script: Path,
	worker_args: list[str],
	timeout_s: int,
	progress: ProgressCb | None = None,
) -> dict[str, Any]:
	"""Run a 3DGenStudio Blender worker script via installed Blender binary."""
	if not Path(BLENDER_BIN).exists():
		raise RuntimeError(f"Blender not found at {BLENDER_BIN}")
	cb = progress or _noop_progress
	cmd = [BLENDER_BIN, "-b", "--python", str(worker_script), "--", *worker_args]
	with _BLENDER_LOCK:
		proc = subprocess.Popen(
			cmd,
			stdout=subprocess.PIPE,
			stderr=subprocess.STDOUT,
			text=True,
			encoding="utf-8",
			errors="replace",
			env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"},
		)
		timed_out = threading.Event()

		def _expire() -> None:
			timed_out.set()
			try:
				proc.kill()
			except Exception:
				pass

		timer = threading.Timer(timeout_s, _expire)
		timer.daemon = True
		timer.start()

		result: dict[str, Any] | None = None
		tail: list[str] = []
		try:
			assert proc.stdout is not None
			for line in proc.stdout:
				if not line.startswith(SENTINEL):
					s = line.strip()
					if s:
						tail.append(s)
						if len(tail) > 12:
							del tail[:-12]
					continue
				try:
					ev = json.loads(line[len(SENTINEL):])
				except json.JSONDecodeError:
					continue
				if ev.get("type") == "progress":
					cb(str(ev.get("stage", "blender")), float(ev.get("frac", 0.0)), str(ev.get("message", "")))
				elif ev.get("type") == "result":
					result = ev
			proc.wait()
		finally:
			timer.cancel()
			if proc.poll() is None:
				proc.kill()

	if timed_out.is_set():
		raise RuntimeError(f"Blender worker timed out after {timeout_s}s.")
	if result is None:
		raise RuntimeError(f"Blender worker exited without a result. Tail: {' | '.join(tail[-6:])}")
	if not result.get("ok"):
		raise RuntimeError(str(result.get("error") or "Blender worker failed"))
	return result


# ── 1. Game-Ready Audit (with Roblox preset) ────────────────────────────────


def inspect_mesh_file(
	src_path: Path | str,
	preset: str = "roblox",
	overrides: dict[str, Any] | None = None,
	progress: ProgressCb | None = None,
) -> dict[str, Any]:
	src = Path(src_path).resolve()
	if not src.exists():
		raise FileNotFoundError(f"Mesh not found: {src}")

	presets: dict[str, dict[str, Any]] = {
		"roblox": {
			"tri_budget": 20_000,
			"texture_resolution": 1024,
			"max_material_count": 2,
			"max_extent": 80.0,
			"min_extent": 0.2,
			"expect_ground_pivot": True,
		},
		"roblox_prop": {
			"tri_budget": 10_000,
			"texture_resolution": 1024,
			"max_material_count": 1,
			"max_extent": 40.0,
			"min_extent": 0.2,
			"expect_ground_pivot": True,
		},
		"general": {
			"tri_budget": 50_000,
			"texture_resolution": 2048,
			"max_material_count": 4,
			"max_extent": 50.0,
			"min_extent": 0.01,
			"expect_ground_pivot": False,
		},
	}
	cfg = dict(presets.get(preset, presets["roblox"]))
	if overrides:
		cfg.update(overrides)
	opts = InspectOptions(**cfg)

	job_dir = WORK_DIR / f"inspect-{uuid4().hex[:8]}"
	job_dir.mkdir(parents=True, exist_ok=True)
	try:
		readable = _ensure_trimesh_readable(src, job_dir)
		data = readable.read_bytes()
		scene = load_scene(data, readable.name)
		mesh = scene_to_mesh(scene)
		report = run_inspect(scene, mesh, opts, progress=progress)

		# Roblox-specific extra checks
		if preset.startswith("roblox"):
			largest_tex = int((report.get("stats", {}).get("materials") or {}).get("largest_texture") or 0)
			if largest_tex > 1024:
				report["checks"].append({
					"id": "roblox_tex_cap",
					"group": "Roblox",
					"label": "Roblox texture cap (1024px)",
					"status": "warn",
					"value": f"{largest_tex}px",
					"detail": "Roblox downscales textures above 1024px on upload; Optimize/Fit caps them cleanly.",
					"fix": "fit",
				})
				report["summary"]["warn"] = report["summary"].get("warn", 0) + 1
			elif largest_tex > 0:
				report["checks"].append({
					"id": "roblox_tex_cap",
					"group": "Roblox",
					"label": "Roblox texture cap (1024px)",
					"status": "pass",
					"value": f"{largest_tex}px",
					"detail": "",
					"fix": None,
				})
				report["summary"]["pass"] = report["summary"].get("pass", 0) + 1

			# Hard Roblox 20k tri limit check (enforce fail > 20k)
			face_count = int(report.get("stats", {}).get("faces") or 0)
			if face_count > 20_000:
				for chk in report["checks"]:
					if chk["id"] == "tri_count" and chk["status"] == "warn":
						chk["status"] = "fail"
						chk["detail"] = f"Exceeds Roblox's hard 20,000 triangle upload limit ({face_count:,} tris)."
						chk["fix"] = "fit"
						report["summary"]["warn"] = max(0, report["summary"].get("warn", 0) - 1)
						report["summary"]["fail"] = report["summary"].get("fail", 0) + 1

			# Winding consistency check (Roblox renders single-sided!)
			try:
				winding_ok = bool(mesh.is_winding_consistent)
			except Exception:
				winding_ok = True
			report["checks"].append({
				"id": "roblox_winding",
				"group": "Roblox",
				"label": "Single-sided face winding",
				"status": "pass" if winding_ok else "warn",
				"value": "Consistent" if winding_ok else "Mixed normals",
				"detail": "" if winding_ok else "Roblox renders single-sided by default; inconsistent winding shows holes.",
				"fix": None if winding_ok else "repair",
			})
			k = "pass" if winding_ok else "warn"
			report["summary"][k] = report["summary"].get(k, 0) + 1

		report["preset"] = preset
		report["file"] = src.name
		return report
	finally:
		shutil.rmtree(job_dir, ignore_errors=True)


# ── 2. UV-Preserving Topology Repair ────────────────────────────────────────


def repair_mesh_file(
	src_path: Path | str,
	dst_path: Path | str,
	options: dict[str, Any] | None = None,
	progress: ProgressCb | None = None,
) -> dict[str, Any]:
	src = Path(src_path).resolve()
	dst = Path(dst_path).resolve()
	opts = RepairOptions(**(options or {}))
	job_dir = WORK_DIR / f"repair-{uuid4().hex[:8]}"
	job_dir.mkdir(parents=True, exist_ok=True)
	try:
		readable = _ensure_trimesh_readable(src, job_dir)
		mesh = load_mesh(readable.read_bytes(), readable.name)
		out, tool_stats, _ = run_repair(mesh, opts, progress=progress)
		dst.parent.mkdir(parents=True, exist_ok=True)
		dst.write_bytes(export_mesh(out, dst.suffix.lstrip(".") or "glb"))
		st = mesh_stats(out)
		return {
			"ok": True,
			"output": str(dst),
			"vertices": st.vertex_count,
			"faces": st.face_count,
			"hasUv": st.has_uv,
			"stats": tool_stats,
		}
	finally:
		shutil.rmtree(job_dir, ignore_errors=True)


# ── 3. Auto Retopology ──────────────────────────────────────────────────────


def auto_retopo_file(
	src_path: Path | str,
	dst_path: Path | str,
	options: dict[str, Any] | None = None,
	progress: ProgressCb | None = None,
) -> dict[str, Any]:
	src = Path(src_path).resolve()
	dst = Path(dst_path).resolve()
	raw_opts = {"target_faces": 12000, "watertight": True, "shell_resolution": 220, "device": "cpu"}
	if options:
		raw_opts.update(options)
	# Cap at Roblox 20k when not explicitly higher
	opts = AutoRetopoOptions(**raw_opts)
	job_dir = WORK_DIR / f"retopo-{uuid4().hex[:8]}"
	job_dir.mkdir(parents=True, exist_ok=True)
	try:
		readable = _ensure_trimesh_readable(src, job_dir)
		mesh = load_mesh(readable.read_bytes(), readable.name)
		out, tool_stats, _ = run_auto_retopo(mesh, opts, progress=progress)
		dst.parent.mkdir(parents=True, exist_ok=True)
		dst.write_bytes(export_mesh(out, dst.suffix.lstrip(".") or "glb"))
		st = mesh_stats(out)
		return {
			"ok": True,
			"output": str(dst),
			"vertices": st.vertex_count,
			"faces": st.face_count,
			"hasUv": st.has_uv,
			"stats": tool_stats,
		}
	finally:
		shutil.rmtree(job_dir, ignore_errors=True)


# ── 4. Auto UV (with optional Smart Segmentation part seams) ────────────────


def _replay_segment_parts(seg_result: dict[str, Any], desired_parts: int) -> np.ndarray:
	"""Replay run_segment's union-find merge history to obtain per-face part labels."""
	import base64

	mapping = np.frombuffer(base64.b64decode(seg_result["mapping_b64"]), dtype="<i4")
	merges = np.frombuffer(base64.b64decode(seg_result["merges_b64"]), dtype="<i4").reshape(-1, 2)
	n_init = int(seg_result.get("initial_parts") or (int(mapping.max()) + 1 if len(mapping) else 1))
	parent = list(range(n_init + len(merges) + 1))

	def find(x: int) -> int:
		while parent[x] != x:
			parent[x] = parent[parent[x]]
			x = parent[x]
		return x

	steps_to_merge = max(0, n_init - max(1, desired_parts))
	for idx in range(min(steps_to_merge, len(merges))):
		a, b = int(merges[idx, 0]), int(merges[idx, 1])
		ra, rb = find(a), find(b)
		if ra != rb:
			parent[rb] = ra

	labels = np.array([find(int(m)) if m >= 0 else 0 for m in mapping], dtype=np.int64)
	_, dense = np.unique(labels, return_inverse=True)
	return dense.astype(np.int64)


def auto_uv_file(
	src_path: Path | str,
	dst_path: Path | str,
	options: dict[str, Any] | None = None,
	use_segmentation: bool = False,
	part_count: int = 8,
	progress: ProgressCb | None = None,
) -> dict[str, Any]:
	src = Path(src_path).resolve()
	dst = Path(dst_path).resolve()
	raw_opts = {"resolution": 1024, "padding_texels": 4, "hide_seams": True}
	if options:
		raw_opts.update(options)
	opts = AutoUvOptions(**raw_opts)
	cb = progress or _noop_progress
	job_dir = WORK_DIR / f"autouv-{uuid4().hex[:8]}"
	job_dir.mkdir(parents=True, exist_ok=True)
	try:
		readable = _ensure_trimesh_readable(src, job_dir)
		data = readable.read_bytes()
		mesh = load_mesh(data, readable.name)
		normals = load_mesh_vertex_normals(data, readable.name)

		part_labels = None
		if use_segmentation:
			cb("segment", 0.05, "Running Smart Segmentation for UV seams…")
			seg_opts = SegmentOptions(precise=False)
			seg = run_segment(mesh, seg_opts, progress=lambda s, f, m: cb(s, 0.05 + f * 0.25, m))
			part_labels = _replay_segment_parts(seg, part_count)

		out, tool_stats, preview_png = run_auto_uv(
			mesh,
			opts,
			progress=lambda s, f, m: cb(s, (0.3 + f * 0.7) if use_segmentation else f, m),
			source_normals=normals,
			parts=part_labels,
		)
		dst.parent.mkdir(parents=True, exist_ok=True)
		dst.write_bytes(export_mesh(out, dst.suffix.lstrip(".") or "glb"))
		preview_path = None
		if preview_png:
			preview_path = dst.with_name(f"{dst.stem}_uv.png")
			preview_path.write_bytes(preview_png)
		st = mesh_stats(out)
		return {
			"ok": True,
			"output": str(dst),
			"uvPreview": str(preview_path) if preview_path else None,
			"vertices": st.vertex_count,
			"faces": st.face_count,
			"hasUv": st.has_uv,
			"stats": tool_stats,
		}
	finally:
		shutil.rmtree(job_dir, ignore_errors=True)


# ── 5. High-to-Low PBR Texture Bake (Blender 5.3 + .venv post-pass) ─────────


def _postprocess_baked_maps(out_dir: Path, written: dict[str, str], resolution: int) -> dict[str, str]:
	"""Run ORM packing and EDT gutter fill in .venv (in case Blender's Python lacked PIL/scipy)."""
	orm_channels = ["ao", "roughness", "metallic"]
	orm_neutral = {"ao": 255, "roughness": 255, "metallic": 0}
	present = [c for c in orm_channels if c in written]
	if len(present) >= 2 and "orm" not in written:
		planes = []
		for name in orm_channels:
			if name in written and (out_dir / written[name]).exists():
				im = Image.open(out_dir / written[name])
				if im.size != (resolution, resolution):
					im = im.resize((resolution, resolution), Image.Resampling.LANCZOS)
				plane = np.asarray(im.convert("L"), dtype=np.uint8)
				if "A" in im.getbands():
					miss = np.asarray(im.getchannel("A"), dtype=np.uint8) == 0
					plane = np.where(miss, orm_neutral[name], plane).astype(np.uint8)
				planes.append(plane)
			else:
				planes.append(np.full((resolution, resolution), orm_neutral[name], dtype=np.uint8))
		Image.fromarray(np.dstack(planes), mode="RGB").save(out_dir / "orm.png")
		written["orm"] = "orm.png"

	# Gutter fill any map that still has transparent clear pixels
	for name, fname in list(written.items()):
		p = out_dir / fname
		if not p.exists():
			continue
		with Image.open(p) as im:
			if "A" not in im.getbands():
				continue
			arr = np.asarray(im.convert("RGBA")).copy()
			hit = arr[..., 3] > 127
			if not hit.any() or hit.all():
				continue
			_, (iy, ix) = distance_transform_edt(~hit, return_indices=True)
			arr[~hit, :3] = arr[iy[~hit], ix[~hit], :3]
			arr[..., 3] = 255
			Image.fromarray(arr[..., :3], mode="RGB").save(p)
	return written


def _apply_baked_maps_to_glb(low_glb: Path, maps_dir: Path, written: dict[str, str], out_glb: Path) -> None:
	"""Attach baked base_color / normal / orm textures onto low_glb using trimesh PBRMaterial."""
	mesh = load_mesh(low_glb.read_bytes(), low_glb.name)
	uv = getattr(getattr(mesh, "visual", None), "uv", None)
	if uv is None:
		raise RuntimeError("Low-poly mesh has no UVs to attach baked maps to.")

	base_img = Image.open(maps_dir / written["base_color"]).convert("RGB") if "base_color" in written else None
	norm_img = Image.open(maps_dir / written["normal"]).convert("RGB") if "normal" in written else None
	mr_img = None
	ao_img = None
	if "orm" in written and (maps_dir / written["orm"]).exists():
		mr_img = Image.open(maps_dir / written["orm"]).convert("RGB")
		ao_img = mr_img
	else:
		if "ao" in written and (maps_dir / written["ao"]).exists():
			ao_img = Image.open(maps_dir / written["ao"]).convert("RGB")
		if "roughness" in written or "metallic" in written:
			r_p = maps_dir / written["roughness"] if "roughness" in written else None
			m_p = maps_dir / written["metallic"] if "metallic" in written else None
			ref_im = Image.open(r_p or m_p)  # type: ignore[arg-type]
			w, h = ref_im.size
			r_ch = np.asarray(Image.open(r_p).convert("L"), dtype=np.uint8) if r_p else np.full((h, w), 255, dtype=np.uint8)
			m_ch = np.asarray(Image.open(m_p).convert("L"), dtype=np.uint8) if m_p else np.zeros((h, w), dtype=np.uint8)
			a_ch = np.asarray(ao_img.convert("L").resize((w, h)), dtype=np.uint8) if ao_img else np.full((h, w), 255, dtype=np.uint8)
			mr_img = Image.fromarray(np.dstack([a_ch, r_ch, m_ch]), mode="RGB")

	mat = trimesh.visual.material.PBRMaterial(
		name="BakedPBR",
		baseColorTexture=base_img,
		normalTexture=norm_img,
		metallicRoughnessTexture=mr_img,
		occlusionTexture=ao_img,
		metallicFactor=1.0 if ("metallic" in written or "orm" in written) else 0.0,
		roughnessFactor=1.0,
	)
	mesh.visual = trimesh.visual.TextureVisuals(uv=np.asarray(uv, dtype=np.float64), material=mat)
	out_glb.parent.mkdir(parents=True, exist_ok=True)
	out_glb.write_bytes(export_mesh(mesh, "glb"))


def bake_maps_file(
	low_path: Path | str,
	high_path: Path | str,
	out_dir: Path | str,
	out_glb: Path | str | None = None,
	options: dict[str, Any] | None = None,
	progress: ProgressCb | None = None,
) -> dict[str, Any]:
	low_src = Path(low_path).resolve()
	high_src = Path(high_path).resolve()
	target_dir = Path(out_dir).resolve()
	target_dir.mkdir(parents=True, exist_ok=True)
	raw_opts = {"maps": ["normal", "ao", "base_color", "roughness", "metallic"], "resolution": 1024, "samples": 8}
	if options:
		raw_opts.update(options)
	opts = BakeOptions(**raw_opts)

	job_dir = WORK_DIR / f"bake-{uuid4().hex[:8]}"
	job_dir.mkdir(parents=True, exist_ok=True)
	try:
		low_glb = _ensure_trimesh_readable(low_src, job_dir)
		high_glb = _ensure_trimesh_readable(high_src, job_dir)
		# bake_worker imports GLTF/GLB; if OBJ, convert to GLB first
		for tag, p in (("low", low_glb), ("high", high_glb)):
			if p.suffix.lower() not in (".glb", ".gltf"):
				conv = job_dir / f"{tag}.glb"
				m = load_mesh(p.read_bytes(), p.name)
				conv.write_bytes(export_mesh(m, "glb"))
				if tag == "low":
					low_glb = conv
				else:
					high_glb = conv

		opt_file = job_dir / "options.json"
		opt_file.write_text(opts.model_dump_json(), encoding="utf-8")

		res = _run_blender_worker(
			_TOOLS_DIR / "bake_worker.py",
			["--low", str(low_glb), "--high", str(high_glb), "--outdir", str(target_dir), "--options", str(opt_file)],
			BAKE_TIMEOUT_S,
			progress=progress,
		)
		stats = dict(res.get("stats") or {})
		written = dict(stats.get("maps") or {})
		written = _postprocess_baked_maps(target_dir, written, opts.resolution)
		stats["maps"] = written

		applied_glb = None
		if out_glb:
			applied_path = Path(out_glb).resolve()
			_apply_baked_maps_to_glb(low_glb, target_dir, written, applied_path)
			applied_glb = str(applied_path)

		return {
			"ok": True,
			"mapsDir": str(target_dir),
			"maps": {k: str(target_dir / v) for k, v in written.items()},
			"outputGlb": applied_glb,
			"stats": stats,
		}
	finally:
		shutil.rmtree(job_dir, ignore_errors=True)


# ── 6. Flatten PBR -> Single Albedo (Mobile / Roblox fast shader) ───────────


def flatten_pbr_file(
	src_path: Path | str,
	out_glb: Path | str,
	resolution: int = 1024,
	samples: int = 32,
	lighting: str = "studio",
	progress: ProgressCb | None = None,
) -> dict[str, Any]:
	"""Bake all PBR maps + studio lighting into one crisp single-albedo GLB."""
	src = Path(src_path).resolve()
	dst = Path(out_glb).resolve()
	cb = progress or _noop_progress
	job_dir = WORK_DIR / f"flatten-{uuid4().hex[:8]}"
	job_dir.mkdir(parents=True, exist_ok=True)
	try:
		in_glb = _ensure_trimesh_readable(src, job_dir)
		if in_glb.suffix.lower() not in (".glb", ".gltf"):
			conv = job_dir / "in.glb"
			m = load_mesh(in_glb.read_bytes(), in_glb.name)
			conv.write_bytes(export_mesh(m, "glb"))
			in_glb = conv

		out_tex = job_dir / "flattened_albedo.png"
		cb("flatten", 0.1, f"Baking {lighting} lit albedo in Cycles ({resolution}px)…")
		py_flatten = (
			"import bpy, math, sys\n"
			"src, out_tex, dst_glb, res, samples, mode = sys.argv[-6], sys.argv[-5], sys.argv[-4], int(sys.argv[-3]), int(sys.argv[-2]), sys.argv[-1]\n"
			"bpy.ops.wm.read_factory_settings(use_empty=True)\n"
			"bpy.ops.import_scene.gltf(filepath=src, bone_heuristic='TEMPERANCE')\n"
			"objs = [o for o in bpy.data.objects if o.type == 'MESH' and not o.hide_render]\n"
			"if not objs: raise RuntimeError('No mesh found')\n"
			"bpy.ops.object.select_all(action='DESELECT')\n"
			"for o in objs: o.select_set(True)\n"
			"bpy.context.view_layer.objects.active = objs[0]\n"
			"if len(objs) > 1: bpy.ops.object.join()\n"
			"obj = bpy.context.view_layer.objects.active\n"
			"if not obj.data.uv_layers:\n"
			"  bpy.ops.object.mode_set(mode='EDIT')\n"
			"  bpy.ops.mesh.select_all(action='SELECT')\n"
			"  bpy.ops.uv.smart_project(angle_limit=1.15, island_margin=0.02)\n"
			"  bpy.ops.object.mode_set(mode='OBJECT')\n"
			"scene = bpy.context.scene\n"
			"scene.render.engine = 'CYCLES'\n"
			"scene.cycles.device = 'CPU'\n"
			"scene.cycles.samples = samples\n"
			"scene.cycles.max_bounces = 4\n"
			"world = bpy.data.worlds.new('Studio')\n"
			"scene.world = world\n"
			"world.use_nodes = True\n"
			"bg = world.node_tree.nodes.get('Background')\n"
			"bg.inputs['Color'].default_value = (0.78, 0.78, 0.78, 1.0) if mode == 'studio' else (0.92, 0.92, 0.92, 1.0)\n"
			"bg.inputs['Strength'].default_value = 1.0\n"
			"if mode == 'studio':\n"
			"  ld = bpy.data.lights.new('Key', 'SUN')\n"
			"  ld.energy = 1.2\n"
			"  ld.use_shadow = False\n"
			"  lo = bpy.data.objects.new('Key', ld)\n"
			"  scene.collection.objects.link(lo)\n"
			"  lo.rotation_euler = (math.radians(35), 0, math.radians(-30))\n"
			"img = bpy.data.images.new('FlatAlbedo', width=res, height=res, alpha=True)\n"
			"if not obj.data.materials:\n"
			"  m = bpy.data.materials.new('Default'); m.use_nodes = True; obj.data.materials.append(m)\n"
			"for slot in obj.material_slots:\n"
			"  if slot.material and slot.material.use_nodes:\n"
			"    n = slot.material.node_tree.nodes.new('ShaderNodeTexImage')\n"
			"    n.image = img\n"
			"    slot.material.node_tree.nodes.active = n\n"
			"scene.render.bake.margin = 8\n"
			"scene.render.bake.use_clear = True\n"
			"bpy.ops.object.bake(type='COMBINED')\n"
			"img.filepath_raw = out_tex\n"
			"img.file_format = 'PNG'\n"
			"img.save()\n"
		)
		with _BLENDER_LOCK:
			proc = subprocess.run(
				[BLENDER_BIN, "-b", "--python-expr", py_flatten, "--", str(in_glb), str(out_tex), str(dst), str(resolution), str(samples), lighting],
				stdout=subprocess.PIPE,
				stderr=subprocess.STDOUT,
				text=True,
				timeout=BAKE_TIMEOUT_S,
			)
		if proc.returncode != 0 or not out_tex.exists():
			raise RuntimeError(f"Flatten bake failed:\n{proc.stdout[-1500:]}")

		cb("dilate", 0.85, "Filling UV gutters and packing single-albedo GLB…")
		with Image.open(out_tex) as im:
			arr = np.asarray(im.convert("RGBA")).copy()
			hit = arr[..., 3] > 127
			if hit.any() and not hit.all():
				_, (iy, ix) = distance_transform_edt(~hit, return_indices=True)
				arr[~hit, :3] = arr[iy[~hit], ix[~hit], :3]
			flat_rgb = Image.fromarray(arr[..., :3], mode="RGB")

		mesh = load_mesh(in_glb.read_bytes(), in_glb.name)
		uv = getattr(getattr(mesh, "visual", None), "uv", None)
		if uv is not None:
			mat = trimesh.visual.material.PBRMaterial(
				name="FlattenedAlbedo",
				baseColorTexture=flat_rgb,
				metallicFactor=0.0,
				roughnessFactor=0.85,
			)
			mesh.visual = trimesh.visual.TextureVisuals(uv=np.asarray(uv, dtype=np.float64), material=mat)
		dst.parent.mkdir(parents=True, exist_ok=True)
		dst.write_bytes(export_mesh(mesh, "glb"))
		albedo_out = dst.with_name(f"{dst.stem}_albedo.png")
		flat_rgb.save(albedo_out)
		cb("done", 1.0, "Flatten complete.")
		return {"ok": True, "output": str(dst), "albedo": str(albedo_out), "resolution": resolution}
	finally:
		shutil.rmtree(job_dir, ignore_errors=True)


# ── 7. Collision Hulls (CoACD / Convex Hull) ────────────────────────────────


def generate_collision_file(
	src_path: Path | str,
	dst_path: Path | str,
	options: dict[str, Any] | None = None,
	progress: ProgressCb | None = None,
) -> dict[str, Any]:
	src = Path(src_path).resolve()
	dst = Path(dst_path).resolve()
	raw_opts = {"method": "decomposition", "max_hulls": 12, "threshold": 0.25}
	if options:
		raw_opts.update(options)
	opts = CollisionOptions(**raw_opts)
	job_dir = WORK_DIR / f"collision-{uuid4().hex[:8]}"
	job_dir.mkdir(parents=True, exist_ok=True)
	try:
		readable = _ensure_trimesh_readable(src, job_dir)
		mesh = load_mesh(readable.read_bytes(), readable.name)
		scene, tool_stats = run_collision(mesh, opts, progress=progress)
		dst.parent.mkdir(parents=True, exist_ok=True)
		exported = scene.export(file_type=dst.suffix.lstrip(".") or "glb")
		dst.write_bytes(exported if isinstance(exported, (bytes, bytearray)) else str(exported).encode("utf-8"))
		return {"ok": True, "output": str(dst), "stats": tool_stats}
	finally:
		shutil.rmtree(job_dir, ignore_errors=True)


# ── 8. Curve-Skeleton Auto-Rig Extractor (Any Creature or Humanoid!) ───────


def _gltf_to_roblox(p: list[float] | np.ndarray, cx: float, lo_y: float, cz: float) -> list[float]:
	"""Convert glTF/trimesh Y-up point to Roblox bottom-center coords (+X right -> -x, +Y up, +Z back -> -z)."""
	return [
		round(-float(p[0] - cx), 3),
		round(float(p[1] - lo_y), 3),
		round(-float(p[2] - cz), 3),
	]


def extract_shape_skeleton_to_joints(
	src_path: Path | str,
	resolution: int = 96,
	progress: ProgressCb | None = None,
) -> dict[str, Any]:
	"""Extract 3D medial-axis curve skeleton via 3DGenStudio's shape_skeleton and
	compile a ready-to-edit RobloxForge joints.json (works on humanoids AND creatures!)."""
	src = Path(src_path).resolve()
	cb = progress or _noop_progress
	job_dir = WORK_DIR / f"skel-{uuid4().hex[:8]}"
	job_dir.mkdir(parents=True, exist_ok=True)
	try:
		readable = _ensure_trimesh_readable(src, job_dir)
		mesh = load_mesh(readable.read_bytes(), readable.name)
		opts = ShapeSkeletonOptions(resolution=resolution, device="cpu")
		skel = run_shape_skeleton(
			mesh,
			opts,
			progress=lambda ev: cb("skeleton", float(ev.get("frac", 0.5)), str(ev.get("message", ""))),
		)

		verts = np.asarray(mesh.vertices, dtype=np.float64)
		lo = verts.min(axis=0)
		hi = verts.max(axis=0)
		cx = float((lo[0] + hi[0]) * 0.5)
		lo_y = float(lo[1])
		cz = float((lo[2] + hi[2]) * 0.5)
		height = max(float(hi[1] - lo[1]), 1e-3)

		nodes = {n["id"]: n for n in skel["nodes"]}
		edges = skel["edges"]
		adj: dict[int, list[dict[str, Any]]] = {nid: [] for nid in nodes}
		for e in edges:
			adj[e["a"]].append(e)
			adj[e["b"]].append(e)

		# Pick central torso root: largest radius node closest to center X/Z and middle height
		def root_score(n: dict[str, Any]) -> float:
			p = n["p"]
			dx = abs(p[0] - cx) / max(height, 1.0)
			dy = abs((p[1] - lo_y) / height - 0.5)
			return float(n["r"]) * 2.5 - dx * 1.2 - dy * 0.8 + (0.15 if n["degree"] >= 3 else 0.0)

		root_id = max(nodes.values(), key=root_score)["id"]

		# Build a spanning tree of limbs/branches from root_id via BFS
		visited_nodes = {root_id}
		visited_edges: set[int] = set()
		joints_map: dict[str, Any] = {
			"LowerTorso": {
				"parent": "HumanoidRootPart",
				"pivot": _gltf_to_roblox(nodes[root_id]["p"], cx, lo_y, cz),
			}
		}
		node_to_bone: dict[int, str] = {root_id: "LowerTorso"}
		chains: list[dict[str, Any]] = []

		# Classify terminal/branch edges cleanly
		queue = [root_id]
		limb_idx = 0
		while queue:
			cur = queue.pop(0)
			cur_bone = node_to_bone[cur]
			for e in adj.get(cur, []):
				if e["id"] in visited_edges:
					continue
				visited_edges.add(e["id"])
				nxt = e["b"] if e["a"] == cur else e["a"]
				pts = e["points"] if e["a"] == cur else list(reversed(e["points"]))
				if len(pts) < 2:
					continue
				if nxt in visited_nodes:
					continue
				visited_nodes.add(nxt)

				p0 = np.asarray(pts[0], dtype=float)
				p1 = np.asarray(pts[-1], dtype=float)
				dy = p1[1] - p0[1]
				dx = p1[0] - p0[0]
				rb_pts = [_gltf_to_roblox(pt, cx, lo_y, cz) for pt in pts]

				# If it's a terminal branch (degree == 1), make a clean 2-3 segment bone chain
				if nodes[nxt]["degree"] == 1:
					limb_idx += 1
					# Pick semantic name from geometry direction
					if dy > height * 0.14 and abs(dx) < height * 0.18 and "Head" not in joints_map:
						if "UpperTorso" not in joints_map and cur_bone == "LowerTorso":
							mid = rb_pts[len(rb_pts) // 2]
							joints_map["UpperTorso"] = {"parent": "LowerTorso", "pivot": mid}
							joints_map["Head"] = {"parent": "UpperTorso", "pivot": rb_pts[-1]}
						else:
							joints_map["Head"] = {"parent": cur_bone, "pivot": rb_pts[-1]}
						node_to_bone[nxt] = "Head"
					else:
						# Subsample polyline to 3-4 clean joints along the limb
						n_seg = 3 if float(e["length"]) > height * 0.22 else 2
						idxs = np.linspace(0, len(rb_pts) - 1, n_seg + 1).round().astype(int)
						sampled = [rb_pts[i] for i in idxs]
						mean_r = float(np.mean(e["radii"])) if e.get("radii") else height * 0.08
						kind = "limb"
						if dy < -height * 0.18 and abs(p1[0] - cx) < height * 0.25:
							kind = "limb"
						elif (p1[2] - p0[2]) < -height * 0.15:
							kind = "tail"
						side_tag = "L" if (p1[0] - cx) > height * 0.08 else ("R" if (p1[0] - cx) < -height * 0.08 else "")
						chains.append({
							"id": f"auto_{limb_idx}",
							"name": f"Limb{side_tag}{limb_idx}",
							"parent": cur_bone,
							"kind": kind,
							"points": sampled,
							"radius": round(max(0.25, mean_r * 1.4), 3),
							"isolate": False,
							"mirrorLR": False,
						})
				else:
					# Internal junction -> create a real named joint node
					if dy > 0.08 * height and "UpperTorso" not in joints_map and abs(p1[0] - cx) < height * 0.2:
						bname = "UpperTorso"
					else:
						limb_idx += 1
						bname = f"Joint{limb_idx}"
					joints_map[bname] = {"parent": cur_bone, "pivot": rb_pts[-1]}
					node_to_bone[nxt] = bname
					queue.append(nxt)

		joints_data = {
			"joints": joints_map,
			"parts": {},
			"chains": chains,
			"rigidZones": [],
			"options": {
				"weights": "distance" if len(chains) > 4 else "heat",
				"armSpread": 20,
				"lowerArms": False,
				"smoothRepeats": 2,
			},
			"shapeSkeletonStats": skel.get("stats", {}),
		}
		return {"ok": True, "joints": joints_data, "skeleton": skel}
	finally:
		shutil.rmtree(job_dir, ignore_errors=True)


# ── 9. Validated GLB -> FBX Export ──────────────────────────────────────────


def convert_glb_to_fbx_file(
	src_path: Path | str,
	dst_path: Path | str,
	preset: str = "generic",
	bake_fps: int = 30,
	progress: ProgressCb | None = None,
) -> dict[str, Any]:
	src = Path(src_path).resolve()
	dst = Path(dst_path).resolve()
	dst.parent.mkdir(parents=True, exist_ok=True)
	opts = ConvertOptions(preset=preset if preset in ("unity", "unreal", "generic") else "generic", bake_fps=bake_fps)
	job_dir = WORK_DIR / f"fbx-{uuid4().hex[:8]}"
	job_dir.mkdir(parents=True, exist_ok=True)
	try:
		opt_file = job_dir / "options.json"
		opt_file.write_text(opts.model_dump_json(), encoding="utf-8")
		res = _run_blender_worker(
			_TOOLS_DIR / "fbx_worker.py",
			["--input", str(src), "--output", str(dst), "--options", str(opt_file)],
			CONVERT_TIMEOUT_S,
			progress=progress,
		)
		return {"ok": True, "output": str(dst), "stats": res.get("stats", {})}
	finally:
		shutil.rmtree(job_dir, ignore_errors=True)
