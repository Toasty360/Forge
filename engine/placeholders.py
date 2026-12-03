"""Phase 1 placeholder handlers.

Each runnable node produces a real, viewable file (PNG, 4-view PNG set, textured
GLB mesh, or export copy) after a brief delay so the canvas, viewer modes 1-4,
compare view, history, batch skip-done, and cancellation can all be exercised end
to end before Phase 2 wires the kept Python pipeline stages.
"""
from __future__ import annotations

import asyncio
import hashlib
import math
import shutil
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import trimesh
from PIL import Image, ImageDraw

from .store import AssetDraft

if TYPE_CHECKING:
	from .executor import JobContext


def _seed_colour(seed_text: str) -> tuple[int, int, int]:
	h = hashlib.sha256(seed_text.encode("utf-8")).digest()
	return (80 + (h[0] % 140), 80 + (h[1] % 140), 90 + (h[2] % 140))


def _make_placeholder_image(
	dst: Path,
	title: str,
	subtitle: str,
	colour: tuple[int, int, int],
	alpha: bool = False,
	size: tuple[int, int] = (512, 512),
) -> None:
	w, h = size
	bg = (0, 0, 0, 0) if alpha else (28, 28, 32, 255)
	im = Image.new("RGBA", (w, h), bg)
	draw = ImageDraw.Draw(im)

	# Stylized silhouette (horned creature / prop placeholder) so cutouts and views look distinct
	r, g, b = colour
	cx, cy = w // 2, h // 2
	if not alpha:
		for y in range(h):
			t = y / max(1, h - 1)
			c = (int(22 + r * 0.14 * (1 - t)), int(22 + g * 0.14 * (1 - t)), int(26 + b * 0.18 * (1 - t)), 255)
			draw.line([(0, y), (w, y)], fill=c)

	# Body oval + head + horns
	draw.ellipse([cx - 110, cy - 60, cx + 110, cy + 150], fill=(r, g, b, 255), outline=(245, 245, 247, 220), width=4)
	draw.ellipse([cx - 72, cy - 155, cx + 72, cy - 15], fill=(min(255, r + 24), min(255, g + 24), min(255, b + 24), 255),
		outline=(245, 245, 247, 220), width=4)
	draw.polygon([(cx - 58, cy - 130), (cx - 105, cy - 205), (cx - 24, cy - 150)], fill=(255, 159, 10, 255))
	draw.polygon([(cx + 58, cy - 130), (cx + 105, cy - 205), (cx + 24, cy - 150)], fill=(255, 159, 10, 255))
	# Eyes
	draw.ellipse([cx - 32, cy - 102, cx - 12, cy - 82], fill=(20, 20, 22, 255))
	draw.ellipse([cx + 12, cy - 102, cx + 32, cy - 82], fill=(20, 20, 22, 255))

	# Label banner
	draw.rectangle([16, h - 68, w - 16, h - 16], fill=(20, 20, 24, 210), outline=(58, 58, 60, 255), width=2)
	draw.text((28, h - 58), title[:36], fill=(245, 245, 247, 255))
	draw.text((28, h - 38), subtitle[:44], fill=(161, 161, 166, 255))
	im.save(dst, "PNG")


def _make_uv_texture(colour: tuple[int, int, int], label: str) -> Image.Image:
	size = 256
	im = Image.new("RGBA", (size, size), (colour[0], colour[1], colour[2], 255))
	draw = ImageDraw.Draw(im)
	# Checker + stripes so Texture mode (1) is unmistakably different from Mesh (2), Normals (3), Wireframe (4)
	r, g, b = colour
	alt = (max(20, r - 45), max(20, g - 45), max(20, b - 45), 255)
	hi = (min(255, r + 55), min(255, g + 45), min(255, b + 35), 255)
	step = 32
	for y in range(0, size, step):
		for x in range(0, size, step):
			if ((x // step) + (y // step)) % 2 == 0:
				draw.rectangle([x, y, x + step - 1, y + step - 1], fill=alt)
	draw.rectangle([0, size // 2 - 14, size, size // 2 + 14], fill=(255, 107, 53, 255))
	draw.rectangle([0, size // 4 - 4, size, size // 4 + 4], fill=hi)
	draw.text((12, size // 2 - 6), label[:20], fill=(245, 245, 247, 255))
	return im


def _spherical_uvs(vertices: np.ndarray) -> np.ndarray:
	v = vertices - vertices.mean(axis=0)
	norms = np.linalg.norm(v, axis=1, keepdims=True)
	norms = np.where(norms < 1e-8, 1.0, norms)
	n = v / norms
	u = 0.5 + np.arctan2(n[:, 2], n[:, 0]) / (2.0 * math.pi)
	w = 0.5 - np.arcsin(np.clip(n[:, 1], -1.0, 1.0)) / math.pi
	return np.column_stack([u, w]).astype(np.float32)


def _make_placeholder_glb(dst: Path, colour: tuple[int, int, int], label: str, variant: int = 0) -> None:
	# Composite creature-like mesh (body + head + horns + tail) with UVs + PBR texture
	parts: list[trimesh.Trimesh] = []

	body = trimesh.creation.icosphere(subdivisions=2, radius=0.55)
	body.apply_scale([0.95, 1.25, 0.8])
	body.apply_translation([0.0, 0.75, 0.0])
	parts.append(body)

	head = trimesh.creation.icosphere(subdivisions=2, radius=0.36)
	head.apply_translation([0.0, 1.65, 0.08])
	parts.append(head)

	for side in (-1.0, 1.0):
		horn = trimesh.creation.cone(radius=0.1, height=0.45, sections=10)
		horn.apply_transform(trimesh.transformations.rotation_matrix(side * 0.45, [0, 0, 1]))
		horn.apply_translation([side * 0.28, 1.98, 0.05])
		parts.append(horn)

		arm = trimesh.creation.capsule(height=0.55, radius=0.13, count=[8, 8])
		arm.apply_transform(trimesh.transformations.rotation_matrix(side * 0.75, [0, 0, 1]))
		arm.apply_translation([side * 0.68, 1.05, 0.0])
		parts.append(arm)

		leg = trimesh.creation.capsule(height=0.5, radius=0.15, count=[8, 8])
		leg.apply_translation([side * 0.26, 0.25, 0.0])
		parts.append(leg)

	tail = trimesh.creation.cone(radius=0.14, height=0.75, sections=10)
	tail.apply_transform(trimesh.transformations.rotation_matrix(-1.25, [1, 0, 0]))
	tail.apply_translation([0.0, 0.45, -0.58])
	parts.append(tail)

	mesh = trimesh.util.concatenate(parts)
	if variant % 2 == 1:
		mesh.apply_transform(trimesh.transformations.rotation_matrix(0.35, [0, 1, 0]))
	uv = _spherical_uvs(mesh.vertices)
	tex = _make_uv_texture(colour, label)
	mat = trimesh.visual.material.PBRMaterial(
		baseColorTexture=tex,
		metallicFactor=0.15,
		roughnessFactor=0.55,
	)
	mesh.visual = trimesh.visual.TextureVisuals(uv=uv, material=mat)
	mesh.export(dst, file_type="glb")


async def placeholder_handler(ctx: "JobContext") -> AssetDraft:
	"""Simulates a node run with progress events and writes a real placeholder asset."""
	spec = ctx.spec
	props = ctx.properties
	ctx.log(f"[stub] starting {spec.title} ({spec.type}) on {ctx.executor}")
	if ctx.item.references:
		ctx.log(f"[stub] library references attached: {', '.join(ctx.item.references)}")
	for k, v in ctx.inputs.items():
		ctx.log(f"[stub] input {k} = {v}")

	# Brief staged progress so JobDock, progress bars, and Cancel can be tested live.
	steps = [(20, "Preparing inputs"), (55, f"Running {spec.title}"), (90, "Writing output")]
	for pct, stage in steps:
		await ctx.check_cancelled()
		await ctx.emit_progress(pct, stage)
		await asyncio.sleep(0.18)
	await ctx.check_cancelled()

	seed_key = f"{ctx.node_id}:{spec.type}:{ctx.job_id}:{props}"
	colour = _seed_colour(seed_key)
	variant = sum(ord(c) for c in ctx.job_id) % 4
	out_kind = spec.output_kind

	# Handle passthrough_mesh: preserve rigged/animated kind if upstream was rigged
	if out_kind == "passthrough_mesh":
		in_rec = ctx.first_input_asset("model")
		out_kind = in_rec.kind if (in_rec and in_rec.kind in ("rigged_mesh", "animated_mesh")) else "mesh"

	if out_kind == "image":
		alpha = spec.type == "cutout"
		fname = f"{spec.type}.png"
		aspect = props.get("aspect", "square")
		size = {"portrait": (448, 576), "landscape": (576, 448)}.get(aspect, (512, 512))
		_make_placeholder_image(
			ctx.asset_dir / fname,
			spec.title,
			f"{ctx.executor} · stub {ctx.job_id[-4:]}",
			colour,
			alpha=alpha,
			size=size,
		)
		return AssetDraft(kind="image", primary=fname, name=f"{spec.title}.png", meta={"stub": True})

	if out_kind == "view_set":
		labels = ["front", "left", "back", "right"]
		if spec.type == "props_extraction":
			user_parts = props.get("parts") or []
			labels = [str(p) for p in user_parts[:4]] or ["body", "horns", "wings", "tail"]
		items: list[str] = []
		for i, lbl in enumerate(labels):
			fname = f"view_{i}_{lbl.replace(' ', '_')}.png"
			c = ((colour[0] + i * 28) % 255, (colour[1] + i * 18) % 255, (colour[2] + i * 36) % 255)
			_make_placeholder_image(
				ctx.asset_dir / fname,
				f"{spec.title} — {lbl}",
				f"{ctx.executor} · view {i + 1}/{len(labels)}",
				c,
				alpha=(spec.type == "props_extraction"),
			)
			items.append(fname)
		return AssetDraft(
			kind="view_set",
			primary=items[0],
			items=items,
			name=f"{spec.title} ({len(items)} views)",
			meta={"stub": True, "labels": labels},
		)

	if out_kind in ("mesh", "rigged_mesh", "animated_mesh"):
		fname = f"{spec.type}.glb"
		_make_placeholder_glb(ctx.asset_dir / fname, colour, spec.title, variant=variant)
		meta: dict = {"stub": True, "format": "glb"}
		if out_kind == "rigged_mesh":
			meta["method"] = props.get("method", "skintokens")
			meta["bones"] = ["Root", "Spine", "Chest", "Head", "Tail_01", "Tail_02", "Wing_L", "Wing_R"]
			if props.get("fold_r15"):
				r15_name = f"{spec.type}_r15.glb"
				shutil.copyfile(ctx.asset_dir / fname, ctx.asset_dir / r15_name)
				meta["variants"] = {"r15": f"assets/{ctx.asset_id}/{r15_name}"}
		elif out_kind == "animated_mesh":
			meta["clip"] = props.get("clip", "idle")
			meta["loop"] = bool(props.get("loop", True))
		return AssetDraft(kind=out_kind, primary=fname, name=f"{spec.title}.glb", meta=meta)

	if out_kind == "file":
		if spec.type == "export_model":
			fmt = str(props.get("format", "glb")).lower()
			rel_folder = str(props.get("output_folder", "exports")).strip("/") or "exports"
			target_dir = ctx.store.resolve(ctx.project_id, rel_folder)
			target_dir.mkdir(parents=True, exist_ok=True)
			out_name = f"{ctx.node_id}_{ctx.job_id[-4:]}.{fmt}"
			dst = target_dir / out_name
			in_asset = ctx.first_input_asset("model")
			if in_asset and fmt == "glb":
				shutil.copyfile(ctx.store.asset_file(in_asset.asset_id), dst)
			else:
				_make_placeholder_glb(dst, colour, spec.title)
			rel_path = dst.relative_to(ctx.store.folder(ctx.project_id)).as_posix()
			ctx.log(f"[stub] exported model to {rel_path}")
			return AssetDraft(
				kind="file",
				primary=rel_path,
				name=out_name,
				project_relative=True,
				meta={"stub": True, "format": fmt, "export_path": str(dst)},
			)
		else:
			# export_roblox -> assets-import/
			target_dir = ctx.store.resolve(ctx.project_id, "assets-import")
			target_dir.mkdir(parents=True, exist_ok=True)
			stem = f"{ctx.node_id}_{ctx.job_id[-4:]}"
			fbx_dst = target_dir / f"{stem}.fbx"
			rbxmx_dst = target_dir / f"{stem}.rbxmx"
			in_asset = ctx.first_input_asset("model")
			if in_asset:
				shutil.copyfile(ctx.store.asset_file(in_asset.asset_id), fbx_dst)
			else:
				_make_placeholder_glb(fbx_dst, colour, spec.title)
			rbxmx_dst.write_text(
				'<roblox version="4"><Item class="Model"><Properties>'
				f'<string name="Name">{stem}</string></Properties></Item></roblox>\n',
				encoding="utf-8",
			)
			rel_path = fbx_dst.relative_to(ctx.store.folder(ctx.project_id)).as_posix()
			ctx.log(f"[stub] staged Roblox export to {rel_path} and {rbxmx_dst.name}")
			return AssetDraft(
				kind="file",
				primary=rel_path,
				name=fbx_dst.name,
				project_relative=True,
				meta={
					"stub": True,
					"format": "fbx+rbxmx",
					"export_path": str(fbx_dst),
					"rbxmx_path": str(rbxmx_dst),
					"r15_folded": bool(props.get("r15_folded", False)),
				},
			)

	raise RuntimeError(f"unsupported output kind {out_kind!r} for {spec.type}")
