"""Workspace discovery, asset/animation inspection, joints I/O, and model/image loading."""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent
PIPELINE_ROOT = REPO_ROOT / "pipeline"

DEFAULT_WORKSPACE = os.environ.get(
	"ROBLOX_FORGE_WORKSPACE",
	os.path.expanduser("~/Desktop/Projects/Roblox"),
)
BLENDER_BIN = os.environ.get(
	"BLENDER",
	"/Applications/Blender.app/Contents/MacOS/Blender",
)
HY3D_HOME = os.environ.get(
	"HY3D_HOME",
	os.path.expanduser("~/Desktop/Projects/Hunyuan3D-Swift"),
)
MFLUX_BIN = os.environ.get(
	"MFLUX",
	os.path.expanduser("~/.local/bin/mflux-generate-z-image-turbo"),
)
MFLUX_EDIT_BIN = os.environ.get(
	"MFLUX_EDIT",
	os.path.expanduser("~/.local/bin/mflux-generate-flux2-edit"),
)
AGY_BIN = os.environ.get(
	"AGY_BIN",
	os.path.expanduser("~/.local/bin/agy"),
)

MODEL_EXTS = {".glb", ".gltf", ".fbx", ".obj"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}

MODEL_PRIORITY = (
	"fitted_hq.glb",
	"fitted_flat.glb",
	"fitted.glb",
	"retopo_baked.glb",
	"repaired.glb",
	"paint_hq.glb",
	"paint.glb",
	"retopo_uv.glb",
	"retopo.glb",
	"rigged.glb",
	"low.glb",
	"shape.glb",
)

IMAGE_PRIORITY = (
	"preview.png",
	"rig.png",
	"compare.png",
	"shape_preview.png",
	"cut.png",
	"apose.png",
	"prompt.png",
	"ref.png",
)


class WorkspaceManager:
	def __init__(self, data_dir: Path):
		self.data_dir = data_dir
		self.data_dir.mkdir(parents=True, exist_ok=True)
		self.state_file = self.data_dir / "state.json"
		self.cache_dir = self.data_dir / "preview_cache"
		self.cache_dir.mkdir(parents=True, exist_ok=True)
		self.captures_dir = self.data_dir / "captures"
		self.captures_dir.mkdir(parents=True, exist_ok=True)
		self._state = self._load_state()

	def _load_state(self) -> dict[str, Any]:
		if self.state_file.exists():
			try:
				return json.loads(self.state_file.read_text(encoding="utf-8"))
			except Exception:
				pass
		return {"workspace": DEFAULT_WORKSPACE}

	def _save_state(self) -> None:
		self.state_file.write_text(json.dumps(self._state, indent=2), encoding="utf-8")

	@property
	def workspace(self) -> Path:
		return Path(self._state.get("workspace", DEFAULT_WORKSPACE)).expanduser().resolve()

	def set_workspace(self, path: str) -> dict[str, Any]:
		p = Path(path).expanduser().resolve()
		if not p.exists() or not p.is_dir():
			raise ValueError(f"Workspace directory not found: {p}")
		self._state["workspace"] = str(p)
		self._save_state()
		return self.environment_info()

	def environment_info(self) -> dict[str, Any]:
		ws = self.workspace
		hy3d_bin = Path(HY3D_HOME) / ".build" / "release" / "hy3d"
		colab_bin = Path(os.environ.get("COLAB_BIN", os.path.expanduser("~/.local/bin/colab")))
		return {
			"workspace": str(ws),
			"workspaceName": ws.name,
			"pipelineRoot": str(PIPELINE_ROOT),
			"hasBlender": Path(BLENDER_BIN).exists(),
			"blenderPath": BLENDER_BIN,
			"hasGen3d": (PIPELINE_ROOT / "gen3d" / "gen3d.py").exists(),
			"hasFit": (PIPELINE_ROOT / "gen3d" / "fit.py").exists(),
			"hasRig": (PIPELINE_ROOT / "gen3d" / "rig.py").exists(),
			"hasWings": (PIPELINE_ROOT / "gen3d" / "wings.py").exists(),
			"hasHy3d": hy3d_bin.exists(),
			"hasMflux": Path(MFLUX_BIN).exists(),
			"hasMfluxEdit": Path(MFLUX_EDIT_BIN).exists(),
			"hasAgy": Path(AGY_BIN).exists(),
			"hasColab": colab_bin.exists(),
			"hasMeshTools": True,
			"importCount": len(self.list_import_files()),
		}

	def _resolve_asset_dir(self, asset_id: str) -> Path:
		ws = self.workspace
		if asset_id == "__props__":
			return ws / "assets" / "props"
		if asset_id == "__import__":
			return ws / "assets" / "import"
		if asset_id == "__refs__":
			return ws / "art" / "refs"
		if asset_id == "__mixamo__":
			return ws / "assets" / "mixamo"
		clean = Path(asset_id)
		if clean.is_absolute() or ".." in clean.parts:
			raise ValueError(f"Invalid asset id: {asset_id}")
		target = (ws / "assets" / "generated" / clean).resolve()
		base = (ws / "assets" / "generated").resolve()
		if not str(target).startswith(str(base)):
			raise ValueError(f"Asset path escapes workspace: {asset_id}")
		return target

	def list_import_files(self) -> list[dict[str, Any]]:
		imp = self.workspace / "assets" / "import"
		if not imp.exists():
			return []
		items = []
		for f in sorted(imp.iterdir()):
			if f.is_file() and not f.name.startswith("."):
				items.append({
					"name": f.name,
					"sizeBytes": f.stat().st_size,
					"mtime": int(f.stat().st_mtime),
				})
		return items

	def list_animations(self) -> dict[str, Any]:
		"""List JSON/RBXMX clips in assets/anims/ and FBX clips in assets/mixamo/."""
		ws = self.workspace
		anims_dir = ws / "assets" / "anims"
		mixamo_dir = ws / "assets" / "mixamo"
		json_clips: list[dict[str, Any]] = []
		mixamo_clips: list[dict[str, Any]] = []

		if anims_dir.exists():
			for p in sorted(anims_dir.rglob("*")):
				if p.is_file() and p.suffix.lower() in (".json", ".rbxmx"):
					json_clips.append({
						"relPath": str(p.relative_to(anims_dir)),
						"name": p.name,
						"ext": p.suffix.lower().lstrip("."),
						"sizeBytes": p.stat().st_size,
						"mtime": int(p.stat().st_mtime),
					})

		if mixamo_dir.exists():
			for p in sorted(mixamo_dir.rglob("*.fbx")):
				if p.is_file():
					mixamo_clips.append({
						"relPath": str(p.relative_to(mixamo_dir)),
						"name": p.name,
						"folder": p.parent.name,
						"sizeBytes": p.stat().st_size,
						"mtime": int(p.stat().st_mtime),
					})

		return {"anims": json_clips, "mixamo": mixamo_clips}

	def _collect_asset_files(self, folder: Path) -> tuple[list[Path], list[Path], Path | None]:
		models: list[Path] = []
		images: list[Path] = []
		joints: Path | None = None
		if not folder.exists():
			return models, images, joints
		for p in sorted(folder.rglob("*")):
			if not p.is_file() or p.name.startswith("."):
				continue
			rel_parts = p.relative_to(folder).parts
			if any(part.startswith(".") for part in rel_parts):
				continue
			ext = p.suffix.lower()
			if ext in MODEL_EXTS:
				models.append(p)
			elif ext in IMAGE_EXTS:
				images.append(p)
			elif p.name == "joints.json":
				if joints is None or len(p.parts) < len(joints.parts):
					joints = p
		return models, images, joints

	def _sort_models(self, folder: Path, files: list[Path]) -> list[dict[str, Any]]:
		folder_stem = folder.name.lower().split("_")[0]

		def rank(p: Path) -> tuple[int, int, str]:
			name = p.name.lower()
			stem = p.stem.lower()
			ext = p.suffix.lower()
			# Rigged Roblox-ready FBX files ALWAYS open first so bones + animations work immediately!
			if name.endswith("_rigged.fbx"):
				return (0, 0, name)
			if name.endswith("_skinned.fbx"):
				return (0, 1, name)
			if ext == ".fbx" and (stem == folder.name.lower() or stem == folder_stem):
				return (0, 2, name)
			if name in MODEL_PRIORITY:
				return (1, MODEL_PRIORITY.index(name), name)
			if name in ("painted.glb", "painted.fbx") or name.endswith("_fitted.glb"):
				return (1, 10, name)
			if "rigged" in name and ext == ".glb":
				return (2, 0, name)
			if ext == ".fbx":
				return (2, 1, name)
			if ext == ".glb":
				return (3, 0, name)
			return (4, 0, name)

		out = []
		for p in sorted(files, key=rank):
			rel = str(p.relative_to(folder))
			out.append({
				"relPath": rel,
				"name": p.name,
				"ext": p.suffix.lower().lstrip("."),
				"sizeBytes": p.stat().st_size,
				"mtime": int(p.stat().st_mtime),
			})
		return out

	def _sort_images(self, folder: Path, files: list[Path]) -> list[dict[str, Any]]:
		def rank(p: Path) -> tuple[int, int, str]:
			name = p.name.lower()
			if name in IMAGE_PRIORITY:
				return (0, IMAGE_PRIORITY.index(name), name)
			return (1, 0, name)

		out = []
		for p in sorted(files, key=rank):
			rel = str(p.relative_to(folder))
			out.append({
				"relPath": rel,
				"name": p.name,
				"sizeBytes": p.stat().st_size,
			})
		return out

	def list_assets(self) -> list[dict[str, Any]]:
		ws = self.workspace
		gen_root = ws / "assets" / "generated"
		import_names = {f["name"].lower() for f in self.list_import_files()}
		assets: list[dict[str, Any]] = []

		if gen_root.exists():
			for entry in sorted(gen_root.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
				if not entry.is_dir() or entry.name.startswith(".") or entry.name == "art":
					continue
				models, images, joints = self._collect_asset_files(entry)
				if not models and not images and not joints:
					continue
				names_lower = {p.name.lower() for p in models + images}
				sorted_models = self._sort_models(entry, models)
				sorted_images = self._sort_images(entry, images)
				stages = {
					"image": any(n in names_lower for n in ("ref.png", "prompt.png", "apose.png", "cut.png")),
					"shape": any("shape" in n or n == "low.obj" or n == "low.glb" for n in names_lower),
					"paint": any("paint" in n for n in names_lower),
					"fitted": any("fitted" in n or n == f"{entry.name.lower()}.glb" for n in names_lower),
					"joints": joints is not None or any("rigged.glb" in n for n in names_lower),
					"rigged": any(
						"skinned" in n or n.endswith("_rigged.fbx") or "rig.png" in n
						for n in names_lower
					),
					"staged": any(m["name"].lower() in import_names for m in sorted_models),
				}
				latest_mtime = max([int(entry.stat().st_mtime)] + [m["mtime"] for m in sorted_models])
				assets.append({
					"id": entry.name,
					"name": entry.name,
					"category": "generated",
					"modelCount": len(sorted_models),
					"imageCount": len(sorted_images),
					"defaultModel": sorted_models[0]["relPath"] if sorted_models else None,
					"defaultImage": sorted_images[0]["relPath"] if sorted_images else None,
					"hasJoints": joints is not None,
					"stages": stages,
					"mtime": latest_mtime,
				})

		props_dir = ws / "assets" / "props"
		if props_dir.exists():
			models, images, _ = self._collect_asset_files(props_dir)
			if models:
				sorted_models = self._sort_models(props_dir, models)
				assets.append({
					"id": "__props__",
					"name": "Blender Props",
					"category": "props",
					"modelCount": len(sorted_models),
					"imageCount": len(images),
					"defaultModel": sorted_models[0]["relPath"],
					"defaultImage": None,
					"hasJoints": False,
					"stages": {
						"image": False,
						"shape": True,
						"paint": False,
						"fitted": True,
						"joints": False,
						"rigged": False,
						"staged": False,
					},
					"mtime": int(props_dir.stat().st_mtime),
				})

		mixamo_dir = ws / "assets" / "mixamo"
		if mixamo_dir.exists():
			models, images, _ = self._collect_asset_files(mixamo_dir)
			if models:
				sorted_models = self._sort_models(mixamo_dir, models)
				assets.append({
					"id": "__mixamo__",
					"name": "Mixamo Clips",
					"category": "props",
					"modelCount": len(sorted_models),
					"imageCount": len(images),
					"defaultModel": sorted_models[0]["relPath"],
					"defaultImage": None,
					"hasJoints": False,
					"stages": {
						"image": False,
						"shape": True,
						"paint": False,
						"fitted": True,
						"joints": True,
						"rigged": True,
						"staged": False,
					},
					"mtime": int(mixamo_dir.stat().st_mtime),
				})

		return assets

	def get_asset_details(self, asset_id: str) -> dict[str, Any]:
		folder = self._resolve_asset_dir(asset_id)
		if not folder.exists():
			raise FileNotFoundError(f"Asset folder not found: {asset_id}")
		models, images, joints_path = self._collect_asset_files(folder)
		sorted_models = self._sort_models(folder, models)
		sorted_images = self._sort_images(folder, images)
		joints_data = None
		joints_rel = None
		if joints_path and joints_path.exists():
			try:
				joints_data = json.loads(joints_path.read_text(encoding="utf-8"))
				joints_rel = str(joints_path.relative_to(folder))
			except Exception:
				joints_data = None

		unirig_glb = next((m["relPath"] for m in sorted_models if m["name"].lower() == "rigged.glb"), None)
		display_name = {"__props__": "Blender Props", "__mixamo__": "Mixamo Clips"}.get(asset_id, asset_id)
		return {
			"id": asset_id,
			"name": display_name,
			"path": str(folder),
			"models": sorted_models,
			"images": sorted_images,
			"jointsPath": joints_rel,
			"joints": joints_data,
			"unirigGlb": unirig_glb,
			"importFiles": self.list_import_files(),
		}

	def _convert_to_glb(self, src: Path) -> Path:
		"""Convert FBX or OBJ (+ MTL/textures + skeletal animations) to a cached GLB via headless Blender."""
		stat = src.stat()
		key_raw = f"v2:{src}:{stat.st_mtime_ns}:{stat.st_size}"
		key = hashlib.sha256(key_raw.encode()).hexdigest()[:16]
		cached = self.cache_dir / f"{src.stem}_{key}.glb"
		if cached.exists() and cached.stat().st_size > 0:
			return cached

		if not Path(BLENDER_BIN).exists():
			raise RuntimeError(f"Blender not found at {BLENDER_BIN} (needed to preview {src.suffix})")

		ext = src.suffix.lower()
		py_snippet = (
			"import bpy, sys\n"
			"src, dst = sys.argv[-2], sys.argv[-1]\n"
			"bpy.ops.wm.read_factory_settings(use_empty=True)\n"
			+ (
				"bpy.ops.import_scene.fbx(filepath=src, use_anim=True)\n"
				if ext == ".fbx"
				else "bpy.ops.wm.obj_import(filepath=src)\n"
			)
			+ "bpy.ops.export_scene.gltf(filepath=dst, export_format='GLB', export_materials='EXPORT', export_animations=True, export_skins=True)\n"
		)
		proc = subprocess.run(
			[BLENDER_BIN, "-b", "--python-expr", py_snippet, "--", str(src), str(cached)],
			stdout=subprocess.PIPE,
			stderr=subprocess.STDOUT,
			text=True,
			timeout=120,
		)
		if proc.returncode != 0 or not cached.exists():
			raise RuntimeError(f"Blender preview conversion failed:\n{proc.stdout[-1500:]}")
		return cached

	def resolve_raw_model_path(self, asset_id: str, rel_path: str | None = None) -> Path:
		folder = self._resolve_asset_dir(asset_id)
		if rel_path:
			src = (folder / rel_path).resolve()
			if str(src).startswith(str(folder.resolve())) and src.exists():
				return src
			raise FileNotFoundError(f"Model not found: {asset_id}/{rel_path}")
		models, _, _ = self._collect_asset_files(folder)
		sorted_m = self._sort_models(folder, models)
		if not sorted_m:
			raise FileNotFoundError(f"No 3D model found in {asset_id}")
		return (folder / sorted_m[0]["relPath"]).resolve()

	def resolve_glb_path(self, asset_id: str, rel_path: str) -> tuple[Path, str | None]:
		folder = self._resolve_asset_dir(asset_id)
		src = (folder / rel_path).resolve()
		if not str(src).startswith(str(folder.resolve())) or not src.exists():
			raise FileNotFoundError(f"Model not found: {asset_id}/{rel_path}")
		if src.suffix.lower() in (".fbx", ".obj"):
			return self._convert_to_glb(src), src.suffix.lower().lstrip(".")
		return src, None

	def load_model_glb_base64(self, asset_id: str, rel_path: str) -> dict[str, Any]:
		target, converted = self.resolve_glb_path(asset_id, rel_path)
		size = target.stat().st_size
		if size > 32 * 1024 * 1024:
			raise ValueError(
				f"Model is {size / (1024 * 1024):.1f} MB (too large for inline viewer; fit/decimate it first)."
			)
		b64 = base64.b64encode(target.read_bytes()).decode("ascii")
		return {
			"assetId": asset_id,
			"relPath": rel_path,
			"format": "glb",
			"convertedFrom": converted,
			"sizeBytes": size,
			"base64": b64,
		}

	def load_image_data_url(self, asset_id: str, rel_path: str, max_dim: int = 1024) -> dict[str, Any]:
		folder = self._resolve_asset_dir(asset_id)
		src = (folder / rel_path).resolve()
		if not str(src).startswith(str(folder.resolve())) or not src.exists():
			raise FileNotFoundError(f"Image not found: {asset_id}/{rel_path}")

		with Image.open(src) as img:
			w, h = img.size
			if max(w, h) > max_dim:
				img.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
			buf = io.BytesIO()
			has_alpha = img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info)
			if has_alpha:
				img.save(buf, format="PNG", optimize=True)
				mime = "image/png"
			else:
				img.convert("RGB").save(buf, format="WEBP", quality=88)
				mime = "image/webp"
			b64 = base64.b64encode(buf.getvalue()).decode("ascii")
			return {
				"assetId": asset_id,
				"relPath": rel_path,
				"width": w,
				"height": h,
				"dataUrl": f"data:{mime};base64,{b64}",
			}

	def save_uploaded_ref(self, asset_name: str, filename: str, raw_bytes: bytes) -> dict[str, Any]:
		safe_name = "".join(c if (c.isalnum() or c in "-_") else "_" for c in asset_name.strip()) or "new_asset"
		folder = self._resolve_asset_dir(safe_name)
		folder.mkdir(parents=True, exist_ok=True)
		ext = Path(filename).suffix.lower()
		if ext not in IMAGE_EXTS:
			ext = ".png"
		dst = folder / f"ref{ext}"
		dst.write_bytes(raw_bytes)
		return {"assetId": safe_name, "relPath": dst.name, "path": str(dst)}

	def save_joints(self, asset_id: str, joints_data: dict[str, Any], mirror_lr: bool = False) -> dict[str, Any]:
		folder = self._resolve_asset_dir(asset_id)
		if not folder.exists():
			raise FileNotFoundError(f"Asset folder not found: {asset_id}")
		if "joints" not in joints_data or not isinstance(joints_data["joints"], dict):
			raise ValueError("joints_data must include a 'joints' dict")

		if mirror_lr:
			for table_key, vec_key in (("joints", "pivot"), ("parts", "center")):
				table = joints_data.get(table_key)
				if not isinstance(table, dict):
					continue
				for k in list(table.keys()):
					if k.startswith("Left"):
						rk = "Right" + k[4:]
						if rk in table and vec_key in table[k] and vec_key in table[rk]:
							a = table[k][vec_key]
							b = table[rk][vec_key]
							x = (abs(a[0]) + abs(b[0])) / 2.0
							y = (a[1] + b[1]) / 2.0
							z = (a[2] + b[2]) / 2.0
							table[k][vec_key] = [round(-x if a[0] < 0 else x, 4), round(y, 4), round(z, 4)]
							table[rk][vec_key] = [round(-x if b[0] < 0 else x, 4), round(y, 4), round(z, 4)]

		existing = next(folder.rglob("joints.json"), None)
		target = existing or (folder / "joints.json")
		target.write_text(json.dumps(joints_data, indent=2), encoding="utf-8")
		return {
			"saved": True,
			"path": str(target),
			"jointCount": len(joints_data["joints"]),
			"joints": joints_data,
		}

	def init_rig_template(self, asset_id: str, template: str = "r15", rel_path: str | None = None) -> dict[str, Any]:
		"""Auto-create joints.json from either an existing rigged/UniRig model ('from_model')
		or a bounding-box-fitted template ('r15' | 'floater' | 'hopper' | 'custom')."""
		folder = self._resolve_asset_dir(asset_id)
		if not folder.exists():
			raise FileNotFoundError(f"Asset folder not found: {asset_id}")

		# Find best model to measure or extract bones from
		src_model: Path | None = None
		if rel_path:
			cand = (folder / rel_path).resolve()
			if cand.exists():
				src_model = cand
		if not src_model:
			models, _, _ = self._collect_asset_files(folder)
			sorted_m = self._sort_models(folder, models)
			if sorted_m:
				src_model = (folder / sorted_m[0]["relPath"]).resolve()

		if template == "from_model":
			if not src_model or not src_model.exists():
				raise FileNotFoundError(f"No 3D model found in {asset_id} to extract bones from.")
			# Search folder for any rigged FBX/GLB in case the currently selected file is an unrigged mesh (e.g. painted.glb)
			models_all, _, _ = self._collect_asset_files(folder)
			sorted_all = self._sort_models(folder, models_all)
			rigged_fbx_cand = next(
				(
					(folder / m["relPath"]).resolve()
					for m in sorted_all
					if m["ext"] == "fbx" and (folder / m["relPath"]).resolve() != src_model
				),
				None,
			)
			unirig_cand = next(
				(p for p in folder.rglob("*.glb") if "rigged" in p.name.lower()),
				None,
			)
			py_extract = (
				"import bpy, json, os, sys\n"
				"from mathutils import Vector\n"
				"src, alt_fbx, ur_path, pipe_dir = sys.argv[-4], sys.argv[-3], sys.argv[-2], sys.argv[-1]\n"
				"def rb(v): return [round(-float(v.x), 4), round(float(v.z), 4), round(float(v.y), 4)]\n"
				"def load_file(p):\n"
				"  bpy.ops.wm.read_factory_settings(use_empty=True)\n"
				"  if p.lower().endswith('.fbx'): bpy.ops.import_scene.fbx(filepath=p, use_anim=False)\n"
				"  elif p.lower().endswith(('.glb','.gltf')): bpy.ops.import_scene.gltf(filepath=p, bone_heuristic='TEMPERANCE')\n"
				"  else: bpy.ops.wm.obj_import(filepath=p)\n"
				"load_file(src)\n"
				"arms = [o for o in bpy.data.objects if o.type == 'ARMATURE']\n"
				"if not arms and alt_fbx and os.path.exists(alt_fbx):\n"
				"  load_file(alt_fbx)\n"
				"  arms = [o for o in bpy.data.objects if o.type == 'ARMATURE']\n"
				"if not arms and ur_path and os.path.exists(ur_path):\n"
				"  sys.path.insert(0, pipe_dir)\n"
				"  import unirig_r15\n"
				"  J, P, _ = unirig_r15.load(ur_path)\n"
				"  print('FORGE_JOINTS_JSON:' + json.dumps({'joints': J, 'parts': P, 'chains': [], 'rigidZones': [], 'options': {'weights': 'unirig', 'armSpread': 20, 'lowerArms': True, 'smoothRepeats': 2}}))\n"
				"  sys.exit(0)\n"
				"if not arms:\n"
				"  print('FORGE_NO_ARMATURE')\n"
				"  sys.exit(0)\n"
				"arm = arms[0]\n"
				"meshes = [o for o in bpy.data.objects if o.type == 'MESH']\n"
				"co = [m.matrix_world @ v.co for m in meshes for v in m.data.vertices]\n"
				"lo_x = min(c.x for c in co); hi_x = max(c.x for c in co)\n"
				"lo_y = min(c.y for c in co); hi_y = max(c.y for c in co)\n"
				"lo_z = min(c.z for c in co)\n"
				"cx, cy = (lo_x + hi_x) / 2.0, (lo_y + hi_y) / 2.0\n"
				"J = {}\n"
				"mw = arm.matrix_world\n"
				"for b in arm.data.bones:\n"
				"  if b.name == 'HumanoidRootPart': continue\n"
				"  h = mw @ b.head_local\n"
				"  rel = Vector((h.x - cx, h.y - cy, h.z - lo_z))\n"
				"  par = b.parent.name if b.parent else 'HumanoidRootPart'\n"
				"  J[b.name] = {'parent': par, 'pivot': rb(rel)}\n"
				"print('FORGE_JOINTS_JSON:' + json.dumps({'joints': J, 'parts': {}, 'chains': [], 'rigidZones': [], 'options': {'weights': 'heat', 'armSpread': 20, 'lowerArms': False, 'smoothRepeats': 2}}))\n"
			)
			proc = subprocess.run(
				[
					BLENDER_BIN, "-b", "--python-expr", py_extract, "--",
					str(src_model), str(rigged_fbx_cand or ""), str(unirig_cand or ""), str(PIPELINE_ROOT / "gen3d"),
				],
				stdout=subprocess.PIPE,
				stderr=subprocess.STDOUT,
				text=True,
				timeout=60,
			)
			for line in proc.stdout.splitlines():
				if line.startswith("FORGE_JOINTS_JSON:"):
					jdata = json.loads(line[len("FORGE_JOINTS_JSON:"):])
					return self.save_joints(asset_id, jdata, mirror_lr=False)
			raise ValueError(
				"This asset has no rigged skeleton yet — choose a starter template (Humanoid R15, One-Leg Hopper, Floater, Spider, or Blank Custom)."
			)

		# Measure model bounds for smart template scaling (defaults to 9.0 studs tall)
		w_m, h_m, d_m = 4.5, 9.0, 3.0
		if src_model and src_model.exists():
			py_bounds = (
				"import bpy, json, sys\n"
				"p = sys.argv[-1]\n"
				"bpy.ops.wm.read_factory_settings(use_empty=True)\n"
				"if p.lower().endswith('.fbx'): bpy.ops.import_scene.fbx(filepath=p, use_anim=False)\n"
				"elif p.lower().endswith(('.glb','.gltf')): bpy.ops.import_scene.gltf(filepath=p)\n"
				"else: bpy.ops.wm.obj_import(filepath=p)\n"
				"ms = [o for o in bpy.data.objects if o.type == 'MESH']\n"
				"co = [m.matrix_world @ v.co for m in ms for v in m.data.vertices]\n"
				"if co:\n"
				"  w = max(c.x for c in co) - min(c.x for c in co)\n"
				"  d = max(c.y for c in co) - min(c.y for c in co)\n"
				"  h = max(c.z for c in co) - min(c.z for c in co)\n"
				"  print('FORGE_BOUNDS:' + json.dumps([round(w,3), round(h,3), round(d,3)]))\n"
			)
			proc = subprocess.run(
				[BLENDER_BIN, "-b", "--python-expr", py_bounds, "--", str(src_model)],
				stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=45,
			)
			for line in proc.stdout.splitlines():
				if line.startswith("FORGE_BOUNDS:"):
					w_m, h_m, d_m = json.loads(line[len("FORGE_BOUNDS:"):])
					break

		h = max(h_m, 2.0)
		hw = max(min(w_m * 0.5, h * 0.45), 1.0)
		r = lambda x: round(float(x), 3)

		if template == "floater":
			jdata = {
				"joints": {
					"Body": {"parent": "HumanoidRootPart", "pivot": [0, r(h * 0.56), 0]},
					"LanternTop": {"parent": "Body", "pivot": [0, r(h * 0.82), 0]},
				},
				"parts": {},
				"chains": [
					{
						"id": "tongue",
						"name": "Tongue",
						"parent": "Body",
						"kind": "tongue",
						"points": [[0, r(h * 0.54), r(-d_m * 0.25)], [0, r(h * 0.44), r(-d_m * 0.36)], [0, r(h * 0.35), r(-d_m * 0.45)]],
						"radius": r(h * 0.10),
						"isolate": True,
						"mirrorLR": False,
					},
					{
						"id": "roots",
						"name": "Roots",
						"parent": "Body",
						"kind": "tendril",
						"points": [[0, r(h * 0.40), 0], [0, r(h * 0.26), 0], [0, r(h * 0.14), 0], [0, r(h * 0.03), 0]],
						"radius": r(hw * 0.85),
						"isolate": True,
						"mirrorLR": False,
					},
				],
				"rigidZones": [],
				"options": {"weights": "distance", "armSpread": 20, "lowerArms": False, "smoothRepeats": 3},
			}
		elif template == "hopper":
			jdata = {
				"joints": {
					"LowerTorso": {"parent": "HumanoidRootPart", "pivot": [0, r(h * 0.40), 0]},
					"UpperTorso": {"parent": "LowerTorso", "pivot": [0, r(h * 0.56), 0]},
					"LeftUpperArm": {"parent": "UpperTorso", "pivot": [r(-hw * 0.52), r(h * 0.60), 0]},
					"LeftLowerArm": {"parent": "LeftUpperArm", "pivot": [r(-hw * 0.72), r(h * 0.44), 0]},
					"LeftHand": {"parent": "LeftLowerArm", "pivot": [r(-hw * 0.86), r(h * 0.30), 0]},
					"RightUpperArm": {"parent": "UpperTorso", "pivot": [r(hw * 0.52), r(h * 0.60), 0]},
					"RightLowerArm": {"parent": "RightUpperArm", "pivot": [r(hw * 0.72), r(h * 0.44), 0]},
					"RightHand": {"parent": "RightLowerArm", "pivot": [r(hw * 0.86), r(h * 0.30), 0]},
					"LegUpper": {"parent": "LowerTorso", "pivot": [0, r(h * 0.39), 0]},
					"LegLower": {"parent": "LegUpper", "pivot": [0, r(h * 0.25), r(-d_m * 0.08)]},
					"Foot": {"parent": "LegLower", "pivot": [0, r(h * 0.10), 0]},
				},
				"parts": {},
				"chains": [
					{
						"id": "tongue",
						"name": "Tongue",
						"parent": "UpperTorso",
						"kind": "tongue",
						"points": [[0, r(h * 0.53), r(-d_m * 0.22)], [0, r(h * 0.43), r(-d_m * 0.38)]],
						"radius": r(h * 0.09),
						"isolate": True,
						"mirrorLR": False,
					}
				],
				"rigidZones": [],
				"options": {"weights": "distance", "armSpread": 20, "lowerArms": False, "smoothRepeats": 3},
			}
		elif template == "spider":
			sh_x = r(min(hw * 0.35, h * 0.12))
			el_x = r(min(hw * 0.52, h * 0.20))
			hd_x = r(min(hw * 0.65, h * 0.27))
			jdata = {
				"joints": {
					"LowerTorso": {"parent": "HumanoidRootPart", "pivot": [0, r(h * 0.42), 0]},
					"UpperTorso": {"parent": "LowerTorso", "pivot": [0, r(h * 0.60), 0]},
					"Head": {"parent": "UpperTorso", "pivot": [0, r(h * 0.80), 0]},
					"LeftUpperArm": {"parent": "UpperTorso", "pivot": [-sh_x, r(h * 0.72), 0]},
					"LeftLowerArm": {"parent": "LeftUpperArm", "pivot": [-el_x, r(h * 0.60), 0]},
					"LeftHand": {"parent": "LeftLowerArm", "pivot": [-hd_x, r(h * 0.50), 0]},
					"RightUpperArm": {"parent": "UpperTorso", "pivot": [sh_x, r(h * 0.72), 0]},
					"RightLowerArm": {"parent": "RightUpperArm", "pivot": [el_x, r(h * 0.60), 0]},
					"RightHand": {"parent": "RightLowerArm", "pivot": [hd_x, r(h * 0.50), 0]},
				},
				"parts": {},
				"chains": [
					{
						"id": "spider1",
						"name": "Spider1",
						"parent": "LowerTorso",
						"kind": "spider",
						"points": [[r(-hw * 0.35), r(h * 0.42), r(-d_m * 0.12)], [r(-hw * 0.78), r(h * 0.50), r(-d_m * 0.22)], [r(-hw * 0.95), r(h * 0.06), r(-d_m * 0.28)]],
						"radius": r(h * 0.08),
						"isolate": True,
						"mirrorLR": True,
					},
					{
						"id": "spider2",
						"name": "Spider2",
						"parent": "LowerTorso",
						"kind": "spider",
						"points": [[r(-hw * 0.38), r(h * 0.40), 0], [r(-hw * 0.85), r(h * 0.48), 0], [r(-hw * 0.98), r(h * 0.05), 0]],
						"radius": r(h * 0.08),
						"isolate": True,
						"mirrorLR": True,
					},
					{
						"id": "spider3",
						"name": "Spider3",
						"parent": "LowerTorso",
						"kind": "spider",
						"points": [[r(-hw * 0.35), r(h * 0.38), r(d_m * 0.14)], [r(-hw * 0.78), r(h * 0.45), r(d_m * 0.26)], [r(-hw * 0.92), r(h * 0.05), r(d_m * 0.34)]],
						"radius": r(h * 0.08),
						"isolate": True,
						"mirrorLR": True,
					},
				],
				"rigidZones": [],
				"options": {"weights": "distance", "armSpread": 20, "lowerArms": False, "smoothRepeats": 2},
			}
		elif template == "custom":
			jdata = {
				"joints": {
					"LowerTorso": {"parent": "HumanoidRootPart", "pivot": [0, r(h * 0.5), 0]},
				},
				"parts": {},
				"chains": [],
				"rigidZones": [],
				"options": {"weights": "distance", "armSpread": 20, "lowerArms": False, "smoothRepeats": 2},
			}
		else:
			# Default: clean bounding-box-proportioned Humanoid R15
			sh_x = r(min(hw * 0.42, h * 0.13))
			el_x = r(min(hw * 0.68, h * 0.22))
			hd_x = r(min(hw * 0.88, h * 0.30))
			hip_x = r(min(hw * 0.26, h * 0.08))
			jdata = {
				"joints": {
					"LowerTorso": {"parent": "HumanoidRootPart", "pivot": [0, r(h * 0.49), 0]},
					"UpperTorso": {"parent": "LowerTorso", "pivot": [0, r(h * 0.61), 0]},
					"Head": {"parent": "UpperTorso", "pivot": [0, r(h * 0.78), 0]},
					"LeftUpperArm": {"parent": "UpperTorso", "pivot": [-sh_x, r(h * 0.72), 0]},
					"LeftLowerArm": {"parent": "LeftUpperArm", "pivot": [-el_x, r(h * 0.60), 0]},
					"LeftHand": {"parent": "LeftLowerArm", "pivot": [-hd_x, r(h * 0.48), 0]},
					"RightUpperArm": {"parent": "UpperTorso", "pivot": [sh_x, r(h * 0.72), 0]},
					"RightLowerArm": {"parent": "RightUpperArm", "pivot": [el_x, r(h * 0.60), 0]},
					"RightHand": {"parent": "RightLowerArm", "pivot": [hd_x, r(h * 0.48), 0]},
					"LeftUpperLeg": {"parent": "LowerTorso", "pivot": [-hip_x, r(h * 0.46), 0]},
					"LeftLowerLeg": {"parent": "LeftUpperLeg", "pivot": [-hip_x, r(h * 0.26), 0]},
					"LeftFoot": {"parent": "LeftLowerLeg", "pivot": [-hip_x, r(h * 0.08), 0]},
					"RightUpperLeg": {"parent": "LowerTorso", "pivot": [hip_x, r(h * 0.46), 0]},
					"RightLowerLeg": {"parent": "RightUpperLeg", "pivot": [hip_x, r(h * 0.26), 0]},
					"RightFoot": {"parent": "RightLowerLeg", "pivot": [hip_x, r(h * 0.08), 0]},
				},
				"parts": {},
				"chains": [],
				"rigidZones": [],
				"options": {"weights": "heat", "armSpread": 20, "lowerArms": True, "smoothRepeats": 2},
			}
		return self.save_joints(asset_id, jdata, mirror_lr=False)

	def export_custom_anim(
		self,
		clip_name: str,
		keyframes: list[dict[str, Any]],
		bone_parents: dict[str, str] | None = None,
		priority: str = "Movement",
		looped: bool = True,
	) -> dict[str, Any]:
		"""Save keyframes authored in Forge's Pose Mode directly to assets/anims/<clip>.json & .rbxmx!"""
		import math
		from xml.sax.saxutils import escape

		if not keyframes:
			raise ValueError("Add at least one keyframe before exporting.")
		safe = "".join(c if (c.isalnum() or c in "-_") else "_" for c in clip_name.strip()) or "custom_anim"
		anims_dir = self.workspace / "assets" / "anims"
		anims_dir.mkdir(parents=True, exist_ok=True)

		# Save human-readable JSON
		json_path = anims_dir / f"{safe}.json"
		json_path.write_text(
			json.dumps({"name": safe, "priority": priority, "looped": looped, "boneParents": bone_parents or {}, "keyframes": keyframes}, indent=2),
			encoding="utf-8",
		)

		# Build universal Roblox KeyframeSequence .rbxmx (works for R15 AND any custom creature bone tree!)
		tree: dict[str, list[str]] = {}
		all_bones = set()
		for kf in keyframes:
			all_bones.update((kf.get("poses") or {}).keys())
		parents_map = dict(bone_parents or {})
		for b in all_bones:
			if b != "HumanoidRootPart":
				p = parents_map.get(b, "HumanoidRootPart")
				tree.setdefault(p, [])
				if b not in tree[p]:
					tree[p].append(b)
		for b, p in parents_map.items():
			if b != "HumanoidRootPart":
				tree.setdefault(p, [])
				if b not in tree[p]:
					tree[p].append(b)

		def euler_xyz_to_matrix(rx_deg: float, ry_deg: float, rz_deg: float) -> list[float]:
			rx, ry, rz = math.radians(rx_deg), math.radians(ry_deg), math.radians(rz_deg)
			cx, sx = math.cos(rx), math.sin(rx)
			cy, sy = math.cos(ry), math.sin(ry)
			cz, sz = math.cos(rz), math.sin(rz)
			# Standard XYZ rotation matrix
			return [
				cy * cz, -cy * sz, sy,
				sx * sy * cz + cx * sz, -sx * sy * sz + cx * cz, -sx * cy,
				-cx * sy * cz + sx * sz, cx * sy * sz + sx * cz, cx * cy,
			]

		def cframe_xml(rot_deg: list[float]) -> str:
			m = euler_xyz_to_matrix(rot_deg[0], rot_deg[1], rot_deg[2])
			names = ["R00", "R01", "R02", "R10", "R11", "R12", "R20", "R21", "R22"]
			rot = "".join(f"<{k}>{v:.6f}</{k}>" for k, v in zip(names, m))
			return f'<CoordinateFrame name="CFrame"><X>0</X><Y>0</Y><Z>0</Z>{rot}</CoordinateFrame>'

		def pose_xml(name: str, poses: dict[str, list[float]], indent: int) -> str:
			pad = " " * indent
			kids = "".join(pose_xml(c, poses, indent + 1) for c in tree.get(name, []))
			deg = poses.get(name, [0.0, 0.0, 0.0])
			weight = 1.0 if (name in poses or kids) else 0.0
			return (
				f'{pad}<Item class="Pose"><Properties><string name="Name">{escape(name)}</string>'
				f'{cframe_xml(deg)}<token name="EasingDirection">0</token><token name="EasingStyle">0</token>'
				f'<float name="Weight">{weight}</float></Properties>\n{kids}{pad}</Item>\n'
			)

		prio_map = {"Idle": 0, "Movement": 1, "Action": 2, "Core": 1000}
		sorted_kfs = sorted(keyframes, key=lambda k: float(k.get("time", 0.0)))
		kf_xml = []
		for kf in sorted_kfs:
			t = float(kf.get("time", 0.0))
			poses = kf.get("poses") or {}
			kf_xml.append(
				f'<Item class="Keyframe"><Properties><string name="Name">Keyframe</string>'
				f'<float name="Time">{t:.5f}</float></Properties>\n'
				f'{pose_xml("HumanoidRootPart", poses, 1)}</Item>\n'
			)

		rbxmx_str = (
			'<roblox xmlns:xmime="http://www.w3.org/2005/05/xmlmime" version="4">\n'
			'<Item class="KeyframeSequence"><Properties>'
			f'<string name="Name">{escape(safe)}</string>'
			f'<bool name="Loop">{"true" if looped else "false"}</bool>'
			f'<token name="Priority">{prio_map.get(priority, 1)}</token></Properties>\n'
			+ "".join(kf_xml)
			+ "</Item>\n</roblox>\n"
		)
		rbxmx_path = anims_dir / f"{safe}.rbxmx"
		rbxmx_path.write_text(rbxmx_str, encoding="utf-8")
		return {
			"saved": True,
			"name": safe,
			"jsonPath": str(json_path),
			"rbxmxPath": str(rbxmx_path),
			"keyframeCount": len(sorted_kfs),
		}

	def stage_for_import(self, asset_id: str, rel_path: str) -> dict[str, Any]:
		folder = self._resolve_asset_dir(asset_id)
		src = (folder / rel_path).resolve()
		if not str(src).startswith(str(folder.resolve())) or not src.exists():
			raise FileNotFoundError(f"Model not found: {asset_id}/{rel_path}")
		imp = self.workspace / "assets" / "import"
		imp.mkdir(parents=True, exist_ok=True)
		dst = imp / src.name
		shutil.copy2(src, dst)
		return {
			"staged": str(dst),
			"fileName": dst.name,
			"importFiles": self.list_import_files(),
		}

	def clear_import_folder(self) -> dict[str, Any]:
		imp = self.workspace / "assets" / "import"
		removed = []
		if imp.exists():
			for f in imp.iterdir():
				if f.is_file() and not f.name.startswith("."):
					f.unlink()
					removed.append(f.name)
		return {"removed": removed, "importFiles": self.list_import_files()}
