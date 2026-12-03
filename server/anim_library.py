"""Searchable Mixamo + Local Animation Library & Live R15 Retargeter for Roblox Forge.

Integrates:
1. Hugging Face `tanish434/Mixamo-Animations-Characters` (2,446 real Mixamo FBX clips, zero-auth!)
2. Local workspace `assets/mixamo/**/*.fbx` and `assets/anims/*.json`
3. Fast (~1s) cached Blender R15 extraction (`pipeline/anim/extract_mixamo_r15.py`)
4. 1-click `.rbxmx` KeyframeSequence export (`pipeline/anim/to_rbxmx.py`) ready for Roblox Studio.
"""
from __future__ import annotations

import json
import math
import re
import subprocess
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from .workspace import BLENDER_BIN, PIPELINE_ROOT

HF_DATASET_BASE = "https://huggingface.co/datasets/tanish434/Mixamo-Animations-Characters/resolve/main"
HF_INDEX_URL = f"{HF_DATASET_BASE}/animation_frames.json"

HORROR_KEYWORDS = (
	"zombie", "mutant", "scary", "creep", "crawl", "agony", "agoniz", "roar",
	"bite", "biting", "scream", "thriller", "claw", "slash", "stalk", "lurk",
	"monster", "ghost", "float", "dying", "death", "limp", "stagger", "drunk",
	"hurt", "injured", "possess", "terror", "sneak", "crouch",
)


def _pretty_name(filename: str) -> str:
	stem = Path(filename).stem
	return re.sub(r"[_\-]+", " ", stem).strip()


def _classify(name_lower: str) -> str:
	if any(k in name_lower for k in ("zombie", "mutant", "scary", "agony", "roar", "bite", "biting", "scream", "thriller")):
		return "horror"
	if any(k in name_lower for k in ("crawl", "crouch", "sneak", "prone")):
		return "crawl"
	if any(k in name_lower for k in ("attack", "slash", "swipe", "punch", "kick", "strike", "stab", "bite", "throw", "cast", "magic", "spell")):
		return "attack"
	if any(k in name_lower for k in ("dying", "death", "fall", "falling", "knock", "hit", "react", "impact")):
		return "death"
	if any(k in name_lower for k in ("run", "sprint", "jog", "dash", "charge")):
		return "run"
	if any(k in name_lower for k in ("walk", "stride", "march", "limp", "stagger", "pace", "strut")):
		return "walk"
	if any(k in name_lower for k in ("jump", "hop", "leap", "flip", "vault", "float", "fly")):
		return "jump"
	if any(k in name_lower for k in ("idle", "stand", "breath", "look", "wait", "pose")):
		return "idle"
	if any(k in name_lower for k in ("dance", "hip_hop", "salsa", "samba", "twist", "macarena")):
		return "dance"
	return "other"


def _quat_mul(a: list[float], b: list[float]) -> list[float]:
	ax, ay, az, aw = a
	bx, by, bz, bw = b
	return [
		aw * bx + ax * bw + ay * bz - az * by,
		aw * by - ax * bz + ay * bw + az * bx,
		aw * bz + ax * by - ay * bx + az * bw,
		aw * bw - ax * bx - ay * by - az * bz,
	]


def _z_rot_quat(deg: float) -> list[float]:
	rad = math.radians(deg) * 0.5
	return [0.0, 0.0, math.sin(rad), math.cos(rad)]


class AnimationLibrary:
	def __init__(self, data_dir: Path, workspace_getter):
		self.data_dir = data_dir
		self.get_workspace = workspace_getter
		self.cache_root = data_dir / "mixamo_cache"
		self.fbx_cache = self.cache_root / "fbx"
		self.r15_cache = self.cache_root / "r15"
		self.index_file = self.cache_root / "hf_index.json"
		self.fbx_cache.mkdir(parents=True, exist_ok=True)
		self.r15_cache.mkdir(parents=True, exist_ok=True)
		self._hf_entries: list[dict[str, Any]] | None = None

	def _load_hf_index(self, force_refresh: bool = False) -> list[dict[str, Any]]:
		if self._hf_entries is not None and not force_refresh:
			return self._hf_entries

		raw_map: dict[str, int] = {}
		if self.index_file.exists() and not force_refresh:
			try:
				raw_map = json.loads(self.index_file.read_text(encoding="utf-8"))
			except Exception:
				raw_map = {}

		if not raw_map:
			try:
				req = urllib.request.Request(HF_INDEX_URL, headers={"User-Agent": "RobloxForge/1.0"})
				with urllib.request.urlopen(req, timeout=15) as resp:
					raw_map = json.loads(resp.read().decode("utf-8"))
				self.index_file.write_text(json.dumps(raw_map), encoding="utf-8")
			except Exception:
				raw_map = {}

		entries: list[dict[str, Any]] = []
		for fname, frames in raw_map.items():
			if not fname.lower().endswith(".fbx"):
				continue
			pretty = _pretty_name(fname)
			low = fname.lower()
			cat = _classify(low)
			is_horror = any(k in low for k in HORROR_KEYWORDS)
			cached = (self.r15_cache / f"hf_{Path(fname).stem}.json").exists()
			entries.append({
				"id": f"hf:{fname}",
				"name": pretty,
				"file": fname,
				"source": "mixamo",
				"category": cat,
				"horror": is_horror,
				"frames": int(frames) if isinstance(frames, (int, float)) else 60,
				"cached": cached,
			})

		# Sort with horror/monster favorites first when browsing unfiltered, then alphabetical
		entries.sort(key=lambda e: (0 if e["horror"] else 1, e["name"].lower()))
		self._hf_entries = entries
		return entries

	def _list_local_entries(self) -> list[dict[str, Any]]:
		ws: Path = self.get_workspace()
		entries: list[dict[str, Any]] = []
		anims_dir = ws / "assets" / "anims"
		mixamo_dir = ws / "assets" / "mixamo"

		if mixamo_dir.exists():
			for p in sorted(mixamo_dir.rglob("*.fbx")):
				rel = str(p.relative_to(mixamo_dir))
				pretty = f"{p.parent.name} / {_pretty_name(p.name)}" if p.parent != mixamo_dir else _pretty_name(p.name)
				entries.append({
					"id": f"local_fbx:{rel}",
					"name": pretty,
					"file": rel,
					"source": "local",
					"category": _classify(p.name.lower()),
					"horror": True,
					"frames": 0,
					"cached": True,
				})

		if anims_dir.exists():
			for p in sorted(anims_dir.glob("*.json")):
				entries.append({
					"id": f"local_json:{p.name}",
					"name": _pretty_name(p.name),
					"file": p.name,
					"source": "local",
					"category": _classify(p.name.lower()),
					"horror": True,
					"frames": 0,
					"cached": True,
				})
		return entries

	def search(
		self,
		query: str = "",
		category: str = "all",
		limit: int = 80,
		offset: int = 0,
	) -> dict[str, Any]:
		local_items = self._list_local_entries()
		hf_items = self._load_hf_index()

		q = query.strip().lower()
		q_tokens = [t for t in re.split(r"\s+", q) if t]

		if category == "local":
			pool = local_items
		elif category == "horror":
			pool = local_items + [e for e in hf_items if e["horror"] or e["category"] == "horror"]
		elif category and category != "all":
			pool = [e for e in (local_items + hf_items) if e["category"] == category]
		else:
			pool = local_items + hf_items

		if q_tokens:
			filtered = []
			for e in pool:
				hay = f"{e['name']} {e['file']} {e['category']}".lower()
				if all(tok in hay for tok in q_tokens):
					filtered.append(e)
			pool = filtered

		total = len(pool)
		page = pool[offset : offset + max(1, min(limit, 200))]
		return {
			"total": total,
			"hfTotal": len(hf_items),
			"localTotal": len(local_items),
			"items": page,
		}

	def _extract_fbx_to_r15(self, fbx_path: Path, out_json: Path, clip_name: str) -> dict[str, Any]:
		script = PIPELINE_ROOT / "anim" / "extract_mixamo_r15.py"
		if not script.exists():
			raise FileNotFoundError(f"Extractor script missing: {script}")
		proc = subprocess.run(
			[
				BLENDER_BIN, "-b", "--python", str(script), "--",
				str(fbx_path), str(out_json), "--name", clip_name, "--in-place",
			],
			stdout=subprocess.PIPE,
			stderr=subprocess.STDOUT,
			text=True,
			timeout=90,
		)
		if proc.returncode != 0 or not out_json.exists():
			tail = "\n".join(proc.stdout.splitlines()[-12:])
			raise RuntimeError(f"Mixamo extraction failed:\n{tail}")
		return json.loads(out_json.read_text(encoding="utf-8"))

	def _convert_raw_or_keyframes_json(self, data: dict[str, Any], fallback_name: str) -> dict[str, Any]:
		"""Normalize local assets/anims/*.json (either standard frames[], raw keys[], or pose keyframes[]) into standard R15 playback JSON."""
		if "bones" in data and "frames" in data:
			return data

		# Pose-mode custom keyframes JSON (from export_custom_anim)
		if "keyframes" in data and isinstance(data["keyframes"], list):
			kfs = sorted(data["keyframes"], key=lambda k: float(k.get("time", 0.0)))
			bones_set: list[str] = []
			for kf in kfs:
				for b in (kf.get("poses") or {}).keys():
					if b not in bones_set:
						bones_set.append(b)
			if not bones_set:
				bones_set = ["UpperTorso"]
			fps = 30.0
			duration = max(float(kfs[-1].get("time", 1.0)) if kfs else 1.0, 0.25)
			n_frames = max(2, int(round(duration * fps)))

			def euler_deg_to_quat(rx: float, ry: float, rz: float) -> list[float]:
				x, y, z = math.radians(rx) * 0.5, math.radians(ry) * 0.5, math.radians(rz) * 0.5
				cx, sx = math.cos(x), math.sin(x)
				cy, sy = math.cos(y), math.sin(y)
				cz, sz = math.cos(z), math.sin(z)
				# XYZ intrinsic -> quaternion
				qx = sx * cy * cz + cx * sy * sz
				qy = cx * sy * cz - sx * cy * sz
				qz = cx * cy * sz + sx * sy * cz
				qw = cx * cy * cz - sx * sy * sz
				return [round(-qx, 4), round(qy, 4), round(-qz, 4), round(qw, 4)]

			frames = []
			for i in range(n_frames):
				t = (i / n_frames) * duration
				k0, k1 = kfs[0], kfs[-1]
				alpha = 0.0
				for j in range(len(kfs) - 1):
					t0 = float(kfs[j].get("time", 0))
					t1 = float(kfs[j + 1].get("time", 0))
					if t0 <= t <= t1:
						k0, k1 = kfs[j], kfs[j + 1]
						alpha = (t - t0) / max(t1 - t0, 1e-4)
						break
				row = []
				for b in bones_set:
					p0 = (k0.get("poses") or {}).get(b, [0, 0, 0])
					p1 = (k1.get("poses") or {}).get(b, [0, 0, 0])
					deg = [p0[k] + (p1[k] - p0[k]) * alpha for k in range(3)]
					row.append(euler_deg_to_quat(deg[0], deg[1], deg[2]))
				frames.append(row)
			return {
				"name": data.get("name", fallback_name),
				"fps": fps,
				"duration": round(duration, 3),
				"restPose": "apose",
				"bones": bones_set,
				"frames": frames,
			}

		# Raw dumped KeyframeSequence JSON ("raw": true, "keys": [[time, [pose_trees]]])
		if data.get("raw") and isinstance(data.get("keys"), list) and data["keys"]:
			def mat_to_quat(m: list[float]) -> list[float]:
				# m is [X, Y, Z, R00, R01, R02, R10, R11, R12, R20, R21, R22]
				r00, r01, r02, r10, r11, r12, r20, r21, r22 = m[3:12]
				tr = r00 + r11 + r22
				if tr > 0:
					s = math.sqrt(tr + 1.0) * 2.0
					qw = 0.25 * s
					qx = (r21 - r12) / s
					qy = (r02 - r20) / s
					qz = (r10 - r01) / s
				elif r00 > r11 and r00 > r22:
					s = math.sqrt(1.0 + r00 - r11 - r22) * 2.0
					qw = (r21 - r12) / s
					qx = 0.25 * s
					qy = (r01 + r10) / s
					qz = (r02 + r20) / s
				elif r11 > r22:
					s = math.sqrt(1.0 + r11 - r00 - r22) * 2.0
					qw = (r02 - r20) / s
					qx = (r01 + r10) / s
					qy = 0.25 * s
					qz = (r12 + r21) / s
				else:
					s = math.sqrt(1.0 + r22 - r00 - r11) * 2.0
					qw = (r10 - r01) / s
					qx = (r02 + r20) / s
					qy = (r12 + r21) / s
					qz = 0.25 * s
				return [round(qx, 4), round(qy, 4), round(qz, 4), round(qw, 4)]

			bone_order: list[str] = []
			parsed_keys: list[tuple[float, dict[str, list[float]]]] = []

			def walk(node: list[Any], out: dict[str, list[float]]):
				bname, cf, kids = node[0], node[1], node[2]
				if bname != "HumanoidRootPart":
					if bname not in bone_order:
						bone_order.append(bname)
					q = mat_to_quat(cf)
					if bname == "LowerTorso":
						out[bname] = [round(cf[0], 4), round(cf[1], 4), round(cf[2], 4), *q]
					else:
						out[bname] = q
				for k in kids:
					walk(k, out)

			for t_val, roots in data["keys"]:
				pmap: dict[str, list[float]] = {}
				for rt in roots:
					walk(rt, pmap)
				parsed_keys.append((float(t_val), pmap))

			dur = max(parsed_keys[-1][0] - parsed_keys[0][0], 0.1) if len(parsed_keys) > 1 else 1.0
			fps = round(max(1.0, (len(parsed_keys) - 1) / dur), 2)
			frames = []
			for _, pmap in parsed_keys:
				row = []
				for b in bone_order:
					v = pmap.get(b)
					if v is None:
						row.append([0, 0, 0, 0, 0, 0, 1] if b == "LowerTorso" else [0, 0, 0, 1])
					else:
						row.append(v)
				frames.append(row)
			return {
				"name": data.get("name", fallback_name),
				"fps": fps,
				"duration": round(dur, 3),
				"restPose": "apose",
				"bones": bone_order,
				"frames": frames,
			}

		raise ValueError(f"Unrecognized local animation JSON format: {fallback_name}")

	def load_clip(self, clip_id: str) -> dict[str, Any]:
		"""Fetch (if remote), extract to compact R15 JSON (cached), and return the playable clip."""
		ws: Path = self.get_workspace()

		if clip_id.startswith("hf:"):
			fname = clip_id[3:]
			if "/" in fname or "\\" in fname or ".." in fname:
				raise ValueError(f"Invalid clip filename: {fname}")
			stem = Path(fname).stem
			cached_json = self.r15_cache / f"hf_{stem}.json"
			if cached_json.exists():
				clip = json.loads(cached_json.read_text(encoding="utf-8"))
				clip["clipId"] = clip_id
				return clip

			fbx_path = self.fbx_cache / fname
			if not fbx_path.exists():
				url = f"{HF_DATASET_BASE}/animation/{urllib.parse.quote(fname)}"
				req = urllib.request.Request(url, headers={"User-Agent": "RobloxForge/1.0"})
				with urllib.request.urlopen(req, timeout=35) as resp:
					fbx_path.write_bytes(resp.read())

			clip = self._extract_fbx_to_r15(fbx_path, cached_json, stem)
			clip["clipId"] = clip_id
			# Mark cached in memory index
			if self._hf_entries:
				for e in self._hf_entries:
					if e["id"] == clip_id:
						e["cached"] = True
						break
			return clip

		if clip_id.startswith("local_fbx:"):
			rel = clip_id[len("local_fbx:"):]
			fbx_path = (ws / "assets" / "mixamo" / rel).resolve()
			if not fbx_path.exists():
				raise FileNotFoundError(f"Local Mixamo FBX not found: {rel}")
			safe_key = re.sub(r"[^A-Za-z0-9_\-]+", "_", rel)
			cached_json = self.r15_cache / f"loc_{safe_key}.json"
			if cached_json.exists() and cached_json.stat().st_mtime >= fbx_path.stat().st_mtime:
				clip = json.loads(cached_json.read_text(encoding="utf-8"))
				clip["clipId"] = clip_id
				return clip
			clip = self._extract_fbx_to_r15(fbx_path, cached_json, fbx_path.stem)
			clip["clipId"] = clip_id
			return clip

		if clip_id.startswith("local_json:"):
			fname = clip_id[len("local_json:"):]
			p = (ws / "assets" / "anims" / fname).resolve()
			if not p.exists():
				raise FileNotFoundError(f"Local anim JSON not found: {fname}")
			raw = json.loads(p.read_text(encoding="utf-8"))
			clip = self._convert_raw_or_keyframes_json(raw, p.stem)
			clip["clipId"] = clip_id
			return clip

		raise ValueError(f"Unknown clip id: {clip_id}")

	def export_to_rbxmx(
		self,
		clip_id: str,
		out_name: str = "",
		priority: str = "Movement",
		arm_offset_deg: float = 0.0,
	) -> dict[str, Any]:
		"""Export any Mixamo / Local library clip straight to workspace assets/anims/<name>.rbxmx!"""
		clip = self.load_clip(clip_id)
		raw_name = out_name.strip() or str(clip.get("name") or "mixamo_clip")
		safe = re.sub(r"[^A-Za-z0-9_\-]+", "_", raw_name).strip("_") or "mixamo_clip"

		# Optional T-pose -> A-pose arm compensation baked into LeftUpperArm / RightUpperArm
		export_clip = {
			"name": safe,
			"fps": clip["fps"],
			"bones": list(clip["bones"]),
			"frames": [list(row) for row in clip["frames"]],
		}
		if abs(arm_offset_deg) > 0.5:
			q_l = _z_rot_quat(-arm_offset_deg)
			q_r = _z_rot_quat(arm_offset_deg)
			bones = export_clip["bones"]
			li = bones.index("LeftUpperArm") if "LeftUpperArm" in bones else -1
			ri = bones.index("RightUpperArm") if "RightUpperArm" in bones else -1
			new_frames = []
			for row in export_clip["frames"]:
				nr = list(row)
				if li >= 0 and len(nr[li]) == 4:
					nr[li] = [round(v, 4) for v in _quat_mul(q_l, nr[li])]
				if ri >= 0 and len(nr[ri]) == 4:
					nr[ri] = [round(v, 4) for v in _quat_mul(q_r, nr[ri])]
				new_frames.append(nr)
			export_clip["frames"] = new_frames

		ws: Path = self.get_workspace()
		anims_dir = ws / "assets" / "anims"
		anims_dir.mkdir(parents=True, exist_ok=True)
		json_path = anims_dir / f"{safe}.json"
		rbxmx_path = anims_dir / f"{safe}.rbxmx"
		json_path.write_text(json.dumps(export_clip), encoding="utf-8")

		to_rbxmx = PIPELINE_ROOT / "anim" / "to_rbxmx.py"
		proc = subprocess.run(
			["python3", str(to_rbxmx), str(json_path), str(rbxmx_path), "--priority", priority],
			stdout=subprocess.PIPE,
			stderr=subprocess.STDOUT,
			text=True,
			timeout=30,
		)
		if proc.returncode != 0 or not rbxmx_path.exists():
			raise RuntimeError(f"to_rbxmx failed:\n{proc.stdout}")

		return {
			"saved": True,
			"name": safe,
			"jsonPath": str(json_path),
			"rbxmxPath": str(rbxmx_path),
			"frames": len(export_clip["frames"]),
			"fps": export_clip["fps"],
		}
