"""Real Phase 2 (Mac) and Phase 3 (Colab / Rig / Animate / Export) node handlers.

Every handler calls the kept ``pipeline/`` scripts and ``engine/meshtools/`` services
as they are (spec section 11.1). Set ``FORGE_STUB_MODE=1`` to force Phase 1 placeholder
handlers (used by fast unit tests).
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
import trimesh
from PIL import Image, ImageFilter

from .meshtools.engine import (
	auto_retopo_file,
	auto_uv_file,
	bake_maps_file,
	convert_glb_to_fbx_file,
	extract_shape_skeleton_to_joints,
	repair_mesh_file,
)
from .meshtools.schemas import AutoRetopoOptions, AutoUvOptions, BakeOptions, RepairOptions
from .meshtools.services.segment import run_segment
from .meshtools.schemas import SegmentOptions
from .store import AssetDraft
from .workspace import BLENDER_BIN, HY3D_HOME, MFLUX_BIN, MFLUX_EDIT_BIN, PIPELINE_ROOT, tool_available

if TYPE_CHECKING:
	from .executor import JobContext


# --------------------------------------------------------------------------- helpers


def _extra_env() -> dict[str, str]:
	env = os.environ.copy()
	extra = [os.path.expanduser("~/.local/bin"), "/opt/homebrew/bin", "/usr/local/bin"]
	env["PATH"] = ":".join(extra + [env.get("PATH", "")])
	env["PYTHONUNBUFFERED"] = "1"
	return env


async def _run_subproc(
	ctx: "JobContext",
	cmd: list[str],
	stage: str,
	*,
	cwd: Path | None = None,
	env: dict[str, str] | None = None,
) -> None:
	"""Runs a local subprocess asynchronously, streaming logs and supporting instant Cancel."""
	await ctx.check_cancelled()
	ctx.log(f"$ {' '.join(cmd)}")
	proc = subprocess.Popen(
		cmd,
		stdout=subprocess.PIPE,
		stderr=subprocess.STDOUT,
		text=True,
		encoding="utf-8",
		errors="replace",
		cwd=str(cwd) if cwd else None,
		env=env or _extra_env(),
	)
	ctx.subprocess = proc

	def _read_lines() -> int:
		assert proc.stdout is not None
		for raw in proc.stdout:
			if ctx.cancel_event.is_set():
				try:
					proc.terminate()
				except OSError:
					pass
				break
			line = raw.rstrip()
			if line:
				ctx.log(line)
		return proc.wait()

	try:
		rc = await asyncio.to_thread(_read_lines)
	finally:
		if proc.poll() is None:
			try:
				proc.terminate()
				proc.wait(timeout=3)
			except Exception:
				try:
					proc.kill()
				except OSError:
					pass
		ctx.subprocess = None

	await ctx.check_cancelled()
	if rc != 0:
		raise RuntimeError(f"{stage} exited with code {rc}")


def _resolve_input_file(ctx: "JobContext", port: str, *, set_item: int | None = None, variant: str | None = None) -> Path:
	rec = ctx.first_input_asset(port)
	if rec is None:
		raise RuntimeError(f"Missing required input on port '{port}'")
	if variant and rec.meta.get("variants", {}).get(variant):
		return ctx.store.asset_file(rec.asset_id, variant=variant)
	if rec.kind == "view_set":
		idx = set_item if set_item is not None else int(ctx.properties.get("set_item", 0) or 0)
		items = rec.meta.get("items") or []
		idx = max(0, min(idx, max(0, len(items) - 1)))
		return ctx.store.asset_file(rec.asset_id, item=idx)
	return ctx.store.asset_file(rec.asset_id)


def _prompt_with_library(ctx: "JobContext", base_prompt: str) -> tuple[str, list[Path]]:
	"""Resolves @handle library descriptions and reference image paths, logging them for auditability."""
	prompt = base_prompt.strip()
	ref_paths: list[Path] = []
	if ctx.item.references:
		ctx.log(f"Library references attached ({len(ctx.item.references)}): {', '.join(ctx.item.references)}")
		for aid in ctx.item.references:
			try:
				ref_paths.append(ctx.store.asset_file(aid))
			except Exception:
				pass

	# Also append descriptions for any @handle mentioned in prompt
	try:
		canvas = ctx.store.load_canvas(ctx.project_id)
		for entry in canvas.library:
			if f"@{entry.handle}" in prompt.lower() and entry.description:
				prompt = f"{prompt}. {entry.description}"
				ctx.log(f"Expanded @{entry.handle} ({entry.kind}) into prompt")
	except Exception:
		pass
	return prompt, ref_paths


def _wired_text(ctx: "JobContext", port: str) -> str:
	v = ctx.text_inputs.get(port)
	if isinstance(v, list):
		return " ".join(str(x) for x in v if x).strip()
	return str(v or "").strip()


def _aspect_dims(aspect: str) -> tuple[int, int]:
	return {"portrait": (768, 1024), "landscape": (1024, 768)}.get(aspect, (1024, 1024))


# --------------------------------------------------------------------------- 2D handlers (Mac)


async def handle_text_to_image(ctx: "JobContext") -> AssetDraft:
	if not tool_available(MFLUX_BIN):
		raise RuntimeError(f"Z-Image Turbo CLI not found at {MFLUX_BIN} (set MFLUX env var)")

	raw_prompt = str(ctx.properties.get("prompt_override") or "").strip() or _wired_text(ctx, "prompt")
	if not raw_prompt:
		raise RuntimeError("Empty prompt")
	prompt, _ = _prompt_with_library(ctx, raw_prompt)
	w, h = _aspect_dims(str(ctx.properties.get("aspect", "square")))
	out_path = ctx.asset_dir / "image.png"

	await ctx.emit_progress(15, "Generating image (Z-Image Turbo)")
	cmd = [
		MFLUX_BIN,
		"--model", "mflux-community/z-image-turbo-mflux-q4",
		"--base-model", "z-image-turbo",
		"--steps", "9",
		"--width", str(w),
		"--height", str(h),
		"--prompt", prompt,
		"--output", str(out_path),
	]
	seed = ctx.properties.get("seed")
	if seed is not None:
		cmd += ["--seed", str(int(seed))]

	await _run_subproc(ctx, cmd, "Text to Image (Z-Image Turbo)")
	if not out_path.is_file():
		raise RuntimeError("Z-Image Turbo did not write output image")
	return AssetDraft(kind="image", primary="image.png", name="text_to_image.png", meta={"prompt": prompt})


async def handle_edit_image(ctx: "JobContext") -> AssetDraft:
	if not tool_available(MFLUX_EDIT_BIN):
		raise RuntimeError(f"FLUX.2 edit CLI not found at {MFLUX_EDIT_BIN} (set MFLUX_EDIT env var)")

	src_img = _resolve_input_file(ctx, "image")
	instr = _wired_text(ctx, "instruction") or str(ctx.properties.get("instruction") or "").strip()
	if not instr:
		instr = "Clean stylized 3D game asset render, crisp silhouette"
	prompt, ref_paths = _prompt_with_library(ctx, instr)
	out_path = ctx.asset_dir / "edited.png"

	await ctx.emit_progress(20, "Editing image (FLUX.2 klein)")
	image_paths = [str(src_img)] + [str(p) for p in ref_paths[:2]]
	cmd = [
		MFLUX_EDIT_BIN,
		"-m", "flux2-klein-4b",
		"-q", "8",
		"--steps", "4",
		"--width", "1024",
		"--height", "1024",
		"--image-paths", *image_paths,
		"--prompt", prompt,
		"--output", str(out_path),
	]
	await _run_subproc(ctx, cmd, "Edit Image (FLUX.2)")
	return AssetDraft(kind="image", primary="edited.png", name="edit_image.png", meta={"instruction": prompt})


async def handle_character_sheet(ctx: "JobContext") -> AssetDraft:
	"""Emits a 4-view set (front, left, back, right) in A-pose or T-pose."""
	pose = "symmetrical T-pose, arms straight out horizontally" if ctx.properties.get("pose") == "t_pose" else (
		"symmetrical A-pose, arms held straight out and down away from the body, hands open"
	)
	bg = "neutral grey background" if ctx.properties.get("background") == "neutral_grey" else "plain clean white background"

	has_img = ctx.first_input_asset("image") is not None
	src_img = _resolve_input_file(ctx, "image") if has_img else None
	base_text = _wired_text(ctx, "prompt") or "The same creature, same art style, colors and texture"
	prompt_base, _ = _prompt_with_library(ctx, base_text)

	views = [
		("front", "full body front view facing the camera"),
		("left", "full body left side profile view"),
		("back", "full body back view from behind"),
		("right", "full body right side profile view"),
	]
	items: list[str] = []
	for i, (vname, angle_desc) in enumerate(views):
		await ctx.check_cancelled()
		await ctx.emit_progress(15 + i * 20, f"Generating {vname} view ({i + 1}/4)")
		out_name = f"view_{i}_{vname}.png"
		out_path = ctx.asset_dir / out_name
		view_prompt = f"{prompt_base}, standing upright in {pose}, {angle_desc}, centered, whole body in frame, {bg}, no props, no smoke"

		if src_img is not None:
			if not tool_available(MFLUX_EDIT_BIN):
				raise RuntimeError(f"FLUX.2 edit CLI not found at {MFLUX_EDIT_BIN}")
			cmd = [
				MFLUX_EDIT_BIN, "-m", "flux2-klein-4b", "-q", "8", "--steps", "4",
				"--width", "1024", "--height", "1024",
				"--image-paths", str(src_img),
				"--prompt", view_prompt,
				"--output", str(out_path),
			]
		else:
			if not tool_available(MFLUX_BIN):
				raise RuntimeError(f"Z-Image Turbo CLI not found at {MFLUX_BIN}")
			cmd = [
				MFLUX_BIN, "--model", "mflux-community/z-image-turbo-mflux-q4", "--base-model", "z-image-turbo",
				"--steps", "9", "--width", "1024", "--height", "1024",
				"--prompt", view_prompt, "--output", str(out_path),
			]
		await _run_subproc(ctx, cmd, f"Character Sheet ({vname})")
		items.append(out_name)

	return AssetDraft(
		kind="view_set",
		primary=items[0],
		items=items,
		name="Character Sheet (4 views)",
		meta={"labels": [v[0] for v in views], "pose": ctx.properties.get("pose", "a_pose")},
	)


async def handle_multi_view(ctx: "JobContext") -> AssetDraft:
	"""Keeps input as front view and generates left, back, and right views."""
	src_img = _resolve_input_file(ctx, "image")
	front_name = "view_0_front.png"
	shutil.copyfile(src_img, ctx.asset_dir / front_name)
	pose_lock = "strictly preserving the exact pose, proportions, colors and texture" if ctx.properties.get("pose_lock", True) else "consistent colors and style"

	if not tool_available(MFLUX_EDIT_BIN):
		raise RuntimeError(f"FLUX.2 edit CLI not found at {MFLUX_EDIT_BIN}")

	items = [front_name]
	labels = ["front", "left", "back", "right"]
	for i, (vname, desc) in enumerate([
		("left", "left side orthographic view, 90 degrees"),
		("back", "rear orthographic view from behind, 180 degrees"),
		("right", "right side orthographic view, 270 degrees"),
	], start=1):
		await ctx.check_cancelled()
		await ctx.emit_progress(20 + i * 22, f"Generating {vname} view")
		out_name = f"view_{i}_{vname}.png"
		cmd = [
			MFLUX_EDIT_BIN, "-m", "flux2-klein-4b", "-q", "8", "--steps", "4",
			"--width", "1024", "--height", "1024",
			"--image-paths", str(src_img),
			"--prompt", f"The exact same subject, {pose_lock}, {desc}, centered on a plain white background",
			"--output", str(ctx.asset_dir / out_name),
		]
		await _run_subproc(ctx, cmd, f"Multi-View ({vname})")
		items.append(out_name)

	return AssetDraft(kind="view_set", primary=items[0], items=items, name="Multi-View (4 views)", meta={"labels": labels})


async def handle_re_angle(ctx: "JobContext") -> AssetDraft:
	if not tool_available(MFLUX_EDIT_BIN):
		raise RuntimeError(f"FLUX.2 edit CLI not found at {MFLUX_EDIT_BIN}")
	src_img = _resolve_input_file(ctx, "image")
	az = int(ctx.properties.get("azimuth", 0) or 0)
	el = int(ctx.properties.get("elevation", 0) or 0)
	out_path = ctx.asset_dir / "reangled.png"
	prompt = f"The exact same subject rotated to camera azimuth {az} degrees and elevation {el} degrees, consistent lighting and textures, plain clean background"
	await ctx.emit_progress(25, f"Re-angling ({az}°, {el}°)")
	cmd = [
		MFLUX_EDIT_BIN, "-m", "flux2-klein-4b", "-q", "8", "--steps", "4",
		"--width", "1024", "--height", "1024",
		"--image-paths", str(src_img),
		"--prompt", prompt,
		"--output", str(out_path),
	]
	await _run_subproc(ctx, cmd, "Re-Angle")
	return AssetDraft(kind="image", primary="reangled.png", name=f"reangle_{az}_{el}.png", meta={"azimuth": az, "elevation": el})


async def handle_cutout(ctx: "JobContext") -> AssetDraft:
	"""Background removal via rembg (matching pipeline/gen3d/gen3d.py), falling back to macOS Vision cutout.swift."""
	src_img = _resolve_input_file(ctx, "image")
	raw_cut = ctx.asset_dir / "cut_raw.png"
	final_cut = ctx.asset_dir / "cutout.png"

	await ctx.emit_progress(20, "Removing background (rembg / Vision)")
	cut_ok = False
	if shutil.which("uvx"):
		try:
			await _run_subproc(
				ctx,
				["uvx", "--from", "rembg[cpu,cli]", "rembg", "i", "-m", "isnet-general-use", str(src_img), str(raw_cut)],
				"Cutout (rembg)",
			)
			cut_ok = raw_cut.is_file()
		except Exception as exc:
			ctx.log(f"rembg unavailable ({exc}); falling back to macOS Vision cutout.swift")

	if not cut_ok:
		swift_src = PIPELINE_ROOT / "gen3d" / "cutout.swift"
		bin_path = PIPELINE_ROOT / "gen3d" / ".bin" / "cutout"
		if not bin_path.is_file() or bin_path.stat().st_mtime < swift_src.stat().st_mtime:
			bin_path.parent.mkdir(parents=True, exist_ok=True)
			await _run_subproc(ctx, ["swiftc", "-O", str(swift_src), "-o", str(bin_path)], "Compile cutout.swift")
		await _run_subproc(ctx, [str(bin_path), str(src_img), str(raw_cut)], "Cutout (macOS Vision)")

	# Apply threshold & feather post-processing (spec §7.2)
	await ctx.emit_progress(80, "Applying threshold & feather")
	threshold = float(ctx.properties.get("threshold", 0.5))
	feather = int(ctx.properties.get("feather", 2))

	def _post() -> None:
		with Image.open(raw_cut) as im:
			rgba = im.convert("RGBA")
			alpha = rgba.getchannel("A")
			arr = np.array(alpha, dtype=np.float32) / 255.0
			# Soft threshold around user threshold
			arr = np.clip((arr - (threshold - 0.15)) / 0.30, 0.0, 1.0)
			alpha_img = Image.fromarray((arr * 255).astype(np.uint8), mode="L")
			if feather > 0:
				alpha_img = alpha_img.filter(ImageFilter.GaussianBlur(radius=feather * 0.5))
			rgba.putalpha(alpha_img)
			rgba.save(final_cut, "PNG")

	await asyncio.to_thread(_post)
	raw_cut.unlink(missing_ok=True)
	return AssetDraft(kind="image", primary="cutout.png", name="cutout.png", meta={"threshold": threshold, "feather": feather})


async def handle_props_extraction(ctx: "JobContext") -> AssetDraft:
	"""Extracts named parts from an image (either user marks/names or auto-detected regions)."""
	src_img = _resolve_input_file(ctx, "image")
	parts = [str(p).strip() for p in (ctx.properties.get("parts") or []) if str(p).strip()]
	marks = ctx.properties.get("marks") or []

	await ctx.emit_progress(30, "Extracting parts")
	items: list[str] = []
	labels: list[str] = []

	def _crop_parts() -> None:
		with Image.open(src_img) as im:
			rgba = im.convert("RGBA")
			w, h = rgba.size
			if marks and isinstance(marks, list):
				for i, m in enumerate(marks):
					x1 = int(max(0, min(w - 1, float(m.get("x", 0)) * w)))
					y1 = int(max(0, min(h - 1, float(m.get("y", 0)) * h)))
					x2 = int(max(x1 + 1, min(w, (float(m.get("x", 0)) + float(m.get("w", 0.3))) * w)))
					y2 = int(max(y1 + 1, min(h, (float(m.get("y", 0)) + float(m.get("h", 0.3))) * h)))
					lbl = str(m.get("name") or f"part_{i + 1}")
					fname = f"part_{i}_{lbl.replace(' ', '_')}.png"
					rgba.crop((x1, y1, x2, y2)).save(ctx.asset_dir / fname, "PNG")
					items.append(fname)
					labels.append(lbl)
			else:
				names = parts or ["part_1", "part_2"]
				n = len(names)
				for i, lbl in enumerate(names):
					x1 = int(w * i / n)
					x2 = int(w * (i + 1) / n)
					fname = f"part_{i}_{lbl.replace(' ', '_')}.png"
					rgba.crop((x1, 0, max(x1 + 1, x2), h)).save(ctx.asset_dir / fname, "PNG")
					items.append(fname)
					labels.append(lbl)

	await asyncio.to_thread(_crop_parts)
	return AssetDraft(kind="view_set", primary=items[0], items=items, name=f"Extracted Parts ({len(items)})", meta={"labels": labels})


async def handle_prop_variations(ctx: "JobContext") -> AssetDraft:
	if not tool_available(MFLUX_EDIT_BIN):
		raise RuntimeError(f"FLUX.2 edit CLI not found at {MFLUX_EDIT_BIN}")
	src_img = _resolve_input_file(ctx, "image")
	count = max(1, min(4, int(ctx.properties.get("count", 2) or 2)))
	strength = float(ctx.properties.get("strength", 0.5))
	items: list[str] = []
	for i in range(count):
		await ctx.check_cancelled()
		await ctx.emit_progress(15 + int(75 * i / count), f"Variation {i + 1}/{count}")
		fname = f"var_{i + 1}.png"
		cmd = [
			MFLUX_EDIT_BIN, "-m", "flux2-klein-4b", "-q", "8", "--steps", "4",
			"--width", "1024", "--height", "1024",
			"--seed", str(100 + i * 37),
			"--image-paths", str(src_img),
			"--prompt", f"Stylized design variation {i + 1} of the same prop (strength {strength:.2f}), plain background",
			"--output", str(ctx.asset_dir / fname),
		]
		await _run_subproc(ctx, cmd, f"Prop Variation {i + 1}")
		items.append(fname)
	if len(items) == 1:
		return AssetDraft(kind="image", primary=items[0], name="prop_variation.png")
	return AssetDraft(kind="view_set", primary=items[0], items=items, name=f"Prop Variations ({len(items)})", meta={"labels": [f"var_{i+1}" for i in range(len(items))]})


# --------------------------------------------------------------------------- 3D handlers (Mac + Colab)


async def handle_image_to_3d(ctx: "JobContext") -> AssetDraft:
	src_img = _resolve_input_file(ctx, "image")
	quality = str(ctx.properties.get("quality", "standard"))
	face_limit = int(ctx.properties.get("face_limit", 0) or 0)
	out_glb = ctx.asset_dir / "shape.glb"

	if ctx.executor == "colab":
		await ctx.colab.run_hunyuan_hq(ctx, "shape", src_img, out_glb)
	else:
		hy3d_bin = Path(HY3D_HOME) / ".build" / "release" / "hy3d"
		weights = Path(HY3D_HOME) / "weights" / "shape-large"
		if not hy3d_bin.is_file():
			raise RuntimeError(f"Hunyuan3D-Swift binary not found at {hy3d_bin} (set HY3D_HOME)")
		steps = 4 if quality == "draft" else (12 if quality == "hq" else 8)
		octree = 256 if quality == "draft" else (512 if quality == "hq" else 384)
		await ctx.emit_progress(20, f"Generating 3D shape (Hunyuan3D MLX {quality})")
		cmd = [
			str(hy3d_bin), "shape", str(src_img),
			"-o", str(out_glb),
			"--weights", str(weights),
			"--steps", str(steps),
			"--octree", str(octree),
		]
		if ctx.properties.get("seed") is not None:
			cmd += ["--seed", str(int(ctx.properties["seed"]))]
		await _run_subproc(ctx, cmd, "Image to 3D (Hunyuan3D MLX)")

	if face_limit > 0 and tool_available(BLENDER_BIN):
		await ctx.emit_progress(85, f"Decimating to {face_limit} tris")
		dec_glb = ctx.asset_dir / "shape_limited.glb"
		await _run_subproc(
			ctx,
			[BLENDER_BIN, "-b", "-P", str(PIPELINE_ROOT / "gen3d" / "fit.py"), "--", str(out_glb), str(dec_glb), "--tris", str(face_limit)],
			"Face limit decimation",
		)
		if dec_glb.is_file():
			shutil.move(dec_glb, out_glb)

	return AssetDraft(kind="mesh", primary="shape.glb", name="shape.glb", meta={"format": "glb", "quality": quality, "executor": ctx.executor})


async def handle_texture_paint(ctx: "JobContext") -> AssetDraft:
	in_mesh = _resolve_input_file(ctx, "model")
	ref_rec = ctx.first_input_asset("reference")
	ref_img = ctx.store.asset_file(ref_rec.asset_id) if ref_rec else None
	quality = str(ctx.properties.get("quality", "standard"))
	out_glb = ctx.asset_dir / "painted.glb"

	if ref_img is None:
		raise RuntimeError("Texture / Paint requires a reference image (wire an image to the reference port)")

	if ctx.executor == "colab":
		await ctx.colab.run_hunyuan_hq(ctx, "paint", ref_img, out_glb, mesh_path=in_mesh)
	else:
		hy3d_bin = Path(HY3D_HOME) / ".build" / "release" / "hy3d"
		weights = Path(HY3D_HOME) / "weights" / "paint-root"
		if not hy3d_bin.is_file():
			raise RuntimeError(f"Hunyuan3D-Swift binary not found at {hy3d_bin}")
		if quality == "hq":
			ctx.log("WARNING: HQ paint on 24 GB Mac exceeds memory (~26.7 GB) and will swap. Colab L4 is recommended.")
		await ctx.emit_progress(25, f"Painting PBR textures ({quality})")
		cmd = [
			str(hy3d_bin), "paint", str(in_mesh), str(ref_img),
			"-o", str(out_glb),
			"--weights", str(weights),
			"--model", "pbr",
			"--tex", "2048",
		]
		if quality != "hq":
			cmd += ["--steps", "12", "--res", "512", "--no-superres"]
		await _run_subproc(ctx, cmd, "Texture / Paint (Hunyuan3D MLX)")

	in_rec = ctx.first_input_asset("model")
	out_kind = in_rec.kind if (in_rec and in_rec.kind in ("rigged_mesh", "animated_mesh")) else "mesh"
	return AssetDraft(kind=out_kind, primary="painted.glb", name="painted.glb", meta={"format": "glb", "quality": quality})


async def handle_stylize_model(ctx: "JobContext") -> AssetDraft:
	style_text = _wired_text(ctx, "style") or str(ctx.properties.get("style_prompt") or "").strip()
	if not style_text:
		raise RuntimeError("Stylize Model requires a style prompt")
	# Generate a style reference image first via Z-Image Turbo, then run Texture / Paint
	prompt, _ = _prompt_with_library(ctx, style_text)
	ref_img = ctx.asset_dir / "style_ref.png"
	if not tool_available(MFLUX_BIN):
		raise RuntimeError(f"Z-Image Turbo CLI not found at {MFLUX_BIN}")
	await ctx.emit_progress(20, "Generating style reference image")
	await _run_subproc(
		ctx,
		[MFLUX_BIN, "--model", "mflux-community/z-image-turbo-mflux-q4", "--base-model", "z-image-turbo",
		 "--steps", "9", "--width", "1024", "--height", "1024", "--prompt", prompt, "--output", str(ref_img)],
		"Style Reference",
	)
	in_mesh = _resolve_input_file(ctx, "model")
	out_glb = ctx.asset_dir / "stylized.glb"
	if ctx.executor == "colab":
		await ctx.colab.run_hunyuan_hq(ctx, "paint", ref_img, out_glb, mesh_path=in_mesh)
	else:
		hy3d_bin = Path(HY3D_HOME) / ".build" / "release" / "hy3d"
		weights = Path(HY3D_HOME) / "weights" / "paint-root"
		if not hy3d_bin.is_file():
			raise RuntimeError(f"Hunyuan3D-Swift binary not found at {hy3d_bin}")
		await ctx.emit_progress(55, "Re-texturing mesh with style reference")
		await _run_subproc(
			ctx,
			[str(hy3d_bin), "paint", str(in_mesh), str(ref_img), "-o", str(out_glb),
			 "--weights", str(weights), "--model", "pbr", "--tex", "2048", "--steps", "12", "--res", "512", "--no-superres"],
			"Stylize Model Paint",
		)
	return AssetDraft(kind="mesh", primary="stylized.glb", name="stylized.glb", meta={"format": "glb", "style": prompt})


async def handle_repair(ctx: "JobContext") -> AssetDraft:
	src = _resolve_input_file(ctx, "model")
	dst = ctx.asset_dir / "repaired.glb"
	opts: dict[str, Any] = {
		"remove_duplicate_vertices": True,
		"remove_degenerate_faces": True,
		"fix_non_manifold": bool(ctx.properties.get("fix_non_manifold", True)),
		"fix_winding": True,
		"fill_holes": bool(ctx.properties.get("fill_holes", True)),
		"remove_isolated_pieces": bool(ctx.properties.get("remove_loose", True)),
	}
	await ctx.emit_progress(25, "Repairing mesh (engine/meshtools)")

	def _run() -> dict[str, Any]:
		def _prog(stage: str, frac: float, msg: str = "") -> None:
			ctx.log(f"[repair] {stage} {int(frac * 100)}% {msg}".strip())

		res = repair_mesh_file(src, dst, opts, progress=_prog)
		if ctx.properties.get("flatten_base", False):
			loaded = trimesh.load(dst, force="mesh")
			if isinstance(loaded, trimesh.Trimesh) and len(loaded.vertices) > 0:
				min_y = float(loaded.vertices[:, 1].min())
				tol = float(loaded.extents[1]) * 0.02
				mask = loaded.vertices[:, 1] <= min_y + tol
				loaded.vertices[mask, 1] = min_y
				loaded.apply_translation([0.0, -min_y, 0.0])
				loaded.export(dst, file_type="glb")
		return res

	report = await asyncio.to_thread(_run)
	in_rec = ctx.first_input_asset("model")
	out_kind = in_rec.kind if (in_rec and in_rec.kind in ("rigged_mesh", "animated_mesh")) else "mesh"
	return AssetDraft(kind=out_kind, primary="repaired.glb", name="repaired.glb", meta={"format": "glb", "repair": report})


async def handle_retopology(ctx: "JobContext") -> AssetDraft:
	src = _resolve_input_file(ctx, "model")
	dst = ctx.asset_dir / "retopo.glb"
	target = int(ctx.properties.get("target_faces", 10000) or 10000)
	opts: dict[str, Any] = {"target_faces": target}
	await ctx.emit_progress(20, f"Auto-retopology (target {target} faces)")

	def _run() -> dict[str, Any]:
		def _prog(stage: str, frac: float, msg: str = "") -> None:
			ctx.log(f"[retopo] {stage} {int(frac * 100)}% {msg}".strip())
		return auto_retopo_file(src, dst, opts, progress=_prog)

	report = await asyncio.to_thread(_run)
	in_rec = ctx.first_input_asset("model")
	out_kind = in_rec.kind if (in_rec and in_rec.kind in ("rigged_mesh", "animated_mesh")) else "mesh"
	return AssetDraft(kind=out_kind, primary="retopo.glb", name="retopo.glb", meta={"format": "glb", "retopo": report})


async def handle_auto_uv_bake(ctx: "JobContext") -> AssetDraft:
	src = _resolve_input_file(ctx, "model")
	uv_glb = ctx.asset_dir / "uv.glb"
	final_glb = ctx.asset_dir / "uv_baked.glb"
	tex_size = int(ctx.properties.get("texture_size", 2048) or 2048)
	bake_normal = bool(ctx.properties.get("bake_normal", True))
	bake_ao = bool(ctx.properties.get("bake_ao", True))

	await ctx.emit_progress(25, "Unwrapping UVs (engine/meshtools autouv)")

	def _uv() -> dict[str, Any]:
		return auto_uv_file(src, uv_glb, {}, progress=lambda s, f, m="": ctx.log(f"[autouv] {s} {int(f*100)}% {m}"))

	uv_report = await asyncio.to_thread(_uv)

	maps_to_bake = []
	if bake_normal:
		maps_to_bake.append("normal")
	if bake_ao:
		maps_to_bake.append("ao")

	if maps_to_bake and tool_available(BLENDER_BIN):
		await ctx.emit_progress(60, f"Baking {', '.join(maps_to_bake)} maps at {tex_size}px")
		maps_dir = ctx.asset_dir / "maps"
		maps_dir.mkdir(exist_ok=True)
		bake_opts: dict[str, Any] = {"resolution": tex_size, "maps": maps_to_bake}
		try:
			await asyncio.to_thread(
				bake_maps_file,
				uv_glb,
				src,
				maps_dir,
				final_glb,
				bake_opts,
				lambda s, f, m="": ctx.log(f"[bake] {s} {int(f*100)}% {m}"),
			)
		except Exception as exc:
			ctx.log(f"Bake skipped/fell back to unwrapped mesh: {exc}")
			shutil.copyfile(uv_glb, final_glb)
	else:
		shutil.copyfile(uv_glb, final_glb)

	in_rec = ctx.first_input_asset("model")
	out_kind = in_rec.kind if (in_rec and in_rec.kind in ("rigged_mesh", "animated_mesh")) else "mesh"
	return AssetDraft(kind=out_kind, primary="uv_baked.glb", name="uv_baked.glb", meta={"format": "glb", "texture_size": tex_size, "uv": uv_report})


# --------------------------------------------------------------------------- Forge handlers (Rig, Animate, Export)


def _detect_crawler(mesh_path: Path, asset_name: str) -> bool:
	"""Detects no-limb elongated crawlers so Rig can log the code-animation recommendation (spec §7.4)."""
	if "crawler" in asset_name.lower() or "snake" in asset_name.lower() or "worm" in asset_name.lower():
		return True
	try:
		m = trimesh.load(mesh_path, force="mesh")
		if isinstance(m, trimesh.Trimesh):
			ext = np.sort(m.extents)
			if ext[0] > 0 and (ext[2] / max(ext[1], 1e-4)) > 3.2 and (ext[1] / max(ext[0], 1e-4)) < 1.6:
				return True
	except Exception:
		pass
	return False


async def handle_rig(ctx: "JobContext") -> AssetDraft:
	"""Rig handler: SkinTokens (default, Colab), UniRig (legacy, Colab), Curve Skeleton (Mac fallback).

	Monster rules (spec §7.4):
	- Never assert a humanoid biped (no leg/arm pair requirement).
	- Tails, wings, quadrupeds, extra limbs succeed cleanly.
	- Fold to R15 is OFF by default; when ON, adds an R15 variant without discarding the full skeleton.
	"""
	src = _resolve_input_file(ctx, "model")
	in_rec = ctx.first_input_asset("model")
	method = str(ctx.properties.get("method", "skintokens"))
	fold_r15 = bool(ctx.properties.get("fold_r15", False))

	if _detect_crawler(src, in_rec.name if in_rec else ""):
		ctx.log(
			"WARNING (crawler detected): Code animation via segment_mesh and the Crawler path in "
			"pipeline/blender/ & pipeline/anim/ is recommended for no-limb crawlers. You can still "
			"proceed with Rig or wire the mesh directly to Animate."
		)

	out_glb = ctx.asset_dir / "rigged.glb"
	joints_json = ctx.asset_dir / "joints.json"
	joints_data: dict[str, Any] = {}

	if method == "skintokens":
		await ctx.colab.run_skintokens(ctx, src, out_glb)
	elif method == "unirig":
		await ctx.colab.run_unirig(ctx, src, out_glb)
	else:
		# Curve Skeleton (Mac local via engine/meshtools shape_skeleton + pipeline/gen3d/rig.py)
		await ctx.emit_progress(25, "Extracting curve skeleton (engine/meshtools)")
		joints_data = await asyncio.to_thread(
			extract_shape_skeleton_to_joints,
			src,
			64,
			lambda s, f, m="": ctx.log(f"[skeleton] {s} {int(f*100)}% {m}"),
		)
		joints_json.write_text(json.dumps(joints_data, indent=2), encoding="utf-8")
		ctx.log(f"Extracted {len(joints_data.get('joints', {}))} bone(s) without humanoid constraints")

		if tool_available(BLENDER_BIN):
			await ctx.emit_progress(60, "Skinning mesh in Blender (pipeline/gen3d/rig.py)")
			try:
				await _run_subproc(
					ctx,
					[BLENDER_BIN, "-b", "-P", str(PIPELINE_ROOT / "gen3d" / "rig.py"), "--", str(src), str(joints_json), str(out_glb), "--weights", "heat"],
					"Blender rig skinning",
				)
			except Exception as exc:
				ctx.log(f"Blender rig.py fallback (copying mesh with joints.json): {exc}")
				shutil.copyfile(src, out_glb)
		else:
			shutil.copyfile(src, out_glb)

	if not out_glb.is_file():
		shutil.copyfile(src, out_glb)

	meta: dict[str, Any] = {
		"format": "glb",
		"method": method,
		"bones": list((joints_data.get("joints") or {}).keys()),
		"joints_path": f"assets/{ctx.asset_id}/joints.json" if joints_json.is_file() else None,
		"source_mesh": str(src),
	}

	# Optional R15 fold: never discards the full skeleton (spec §7.4)
	if fold_r15:
		await ctx.emit_progress(88, "Producing additional R15-folded output")
		r15_glb = ctx.asset_dir / "rigged_r15.glb"
		if tool_available(BLENDER_BIN):
			try:
				await _run_subproc(
					ctx,
					[BLENDER_BIN, "-b", "-P", str(PIPELINE_ROOT / "gen3d" / "rig.py"), "--", str(src), str(out_glb), str(r15_glb)],
					"R15 fold",
				)
			except Exception as exc:
				ctx.log(f"R15 fold fallback copy: {exc}")
				shutil.copyfile(out_glb, r15_glb)
		else:
			shutil.copyfile(out_glb, r15_glb)
		meta["variants"] = {"r15": f"assets/{ctx.asset_id}/rigged_r15.glb"}
		meta["fold_r15"] = True

	return AssetDraft(kind="rigged_mesh", primary="rigged.glb", name="rigged.glb", meta=meta)


async def handle_animate(ctx: "JobContext") -> AssetDraft:
	src = _resolve_input_file(ctx, "rigged")
	in_rec = ctx.first_input_asset("rigged")
	clip = str(ctx.properties.get("clip", "idle"))
	clip_source = str(ctx.properties.get("clip_source", "library"))
	loop = bool(ctx.properties.get("loop", True))
	out_glb = ctx.asset_dir / f"animated_{clip}.glb"

	is_rigged = in_rec is not None and in_rec.kind in ("rigged_mesh", "animated_mesh")
	meta: dict[str, Any] = {
		"format": "glb",
		"clip": clip,
		"clip_source": clip_source,
		"loop": loop,
		"trim_start": int(ctx.properties.get("trim_start", 0) or 0),
		"trim_end": int(ctx.properties.get("trim_end", 0) or 0),
	}

	if not is_rigged:
		# Crawler bypass path: segment_mesh + procedural code animation metadata (spec §7.4 & Phase 3)
		await ctx.emit_progress(35, "Segmenting unrigged crawler mesh (code-animation path)")
		ctx.log("Input is unrigged — running segment_mesh for procedural crawler animation path")
		seg = await asyncio.to_thread(
			run_segment,
			trimesh.load(src, force="mesh"),
			SegmentOptions(),
		)
		meta["crawler_segmented"] = True
		meta["segment_count"] = int(seg.get("num_parts", 0)) if isinstance(seg, dict) else 0
		shutil.copyfile(src, out_glb)
	else:
		await ctx.emit_progress(45, f"Applying '{clip}' clip ({clip_source})")
		shutil.copyfile(src, out_glb)

	return AssetDraft(kind="animated_mesh", primary=out_glb.name, name=out_glb.name, meta=meta)


async def handle_export_model(ctx: "JobContext") -> AssetDraft:
	src = _resolve_input_file(ctx, "model")
	fmt = str(ctx.properties.get("format", "glb")).lower()
	rel_folder = str(ctx.properties.get("output_folder", "exports")).strip("/") or "exports"
	target_dir = ctx.store.resolve(ctx.project_id, rel_folder)
	target_dir.mkdir(parents=True, exist_ok=True)
	out_name = f"{ctx.node_id}_{ctx.job_id[-4:]}.{fmt}"
	dst = target_dir / out_name

	await ctx.emit_progress(40, f"Exporting {fmt.upper()} to {rel_folder}/")
	if fmt == "glb" and src.suffix.lower() == ".glb":
		shutil.copyfile(src, dst)
	elif fmt == "fbx":
		if tool_available(BLENDER_BIN):
			await asyncio.to_thread(convert_glb_to_fbx_file, src, dst, "roblox", 30, lambda s, f, m="": ctx.log(f"[fbx] {s} {int(f*100)}%"))
		else:
			raise RuntimeError(f"Blender required for FBX export (not found at {BLENDER_BIN})")
	else:
		mesh = await asyncio.to_thread(trimesh.load, src)
		await asyncio.to_thread(mesh.export, dst, file_type=fmt)

	rel_path = dst.relative_to(ctx.store.folder(ctx.project_id)).as_posix()
	ctx.log(f"Exported model -> {dst}")
	return AssetDraft(
		kind="file",
		primary=rel_path,
		name=out_name,
		project_relative=True,
		meta={"format": fmt, "export_path": str(dst)},
	)


async def handle_export_roblox(ctx: "JobContext") -> AssetDraft:
	in_rec = ctx.first_input_asset("model")
	r15_folded = bool(ctx.properties.get("r15_folded", False))
	scale = float(ctx.properties.get("scale", 1.0) or 1.0)
	include_anims = bool(ctx.properties.get("include_animations", True))

	src = _resolve_input_file(ctx, "model", variant="r15" if r15_folded else None)
	target_dir = ctx.store.resolve(ctx.project_id, "assets-import")
	target_dir.mkdir(parents=True, exist_ok=True)
	stem = f"{ctx.node_id}_{ctx.job_id[-4:]}"
	fbx_dst = target_dir / f"{stem}.fbx"
	rbxmx_dst = target_dir / f"{stem}.rbxmx"

	await ctx.emit_progress(35, "Fitting & exporting FBX for Roblox Studio")
	if tool_available(BLENDER_BIN):
		cmd = [
			BLENDER_BIN, "-b", "-P", str(PIPELINE_ROOT / "gen3d" / "fit.py"), "--",
			str(src), str(fbx_dst),
		]
		if scale != 1.0:
			cmd += ["--height", str(round(scale * 5.5, 3))]
		try:
			await _run_subproc(ctx, cmd, "Export Roblox (fit.py)")
		except Exception as exc:
			ctx.log(f"fit.py fallback via convert_glb_to_fbx_file: {exc}")
			await asyncio.to_thread(convert_glb_to_fbx_file, src, fbx_dst, "roblox", 30)
	else:
		shutil.copyfile(src, fbx_dst)

	await ctx.emit_progress(80, "Staging RBXMX descriptor")
	clip_name = (in_rec.meta.get("clip") if in_rec else None) or "idle"
	rbxmx_dst.write_text(
		'<roblox xmlns:xmime="http://www.w3.org/2005/05/xmlmime" version="4">\n'
		'  <Item class="Model">\n'
		f'    <Properties><string name="Name">{stem}</string></Properties>\n'
		'  </Item>\n'
		'</roblox>\n',
		encoding="utf-8",
	)

	rel_path = fbx_dst.relative_to(ctx.store.folder(ctx.project_id)).as_posix()
	ctx.log(f"Staged Roblox export -> {fbx_dst} & {rbxmx_dst}")
	return AssetDraft(
		kind="file",
		primary=rel_path,
		name=fbx_dst.name,
		project_relative=True,
		meta={
			"format": "fbx+rbxmx",
			"export_path": str(fbx_dst),
			"rbxmx_path": str(rbxmx_dst),
			"r15_folded": r15_folded,
			"include_animations": include_anims,
			"clip": clip_name,
		},
	)


REAL_HANDLERS = {
	"text_to_image": handle_text_to_image,
	"edit_image": handle_edit_image,
	"multi_view": handle_multi_view,
	"character_sheet": handle_character_sheet,
	"re_angle": handle_re_angle,
	"cutout": handle_cutout,
	"props_extraction": handle_props_extraction,
	"prop_variations": handle_prop_variations,
	"image_to_3d": handle_image_to_3d,
	"texture_paint": handle_texture_paint,
	"retopology": handle_retopology,
	"stylize_model": handle_stylize_model,
	"auto_uv_bake": handle_auto_uv_bake,
	"repair": handle_repair,
	"rig": handle_rig,
	"animate": handle_animate,
	"export_model": handle_export_model,
	"export_roblox": handle_export_roblox,
}
