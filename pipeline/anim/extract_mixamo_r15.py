#!/usr/bin/env python3
"""Extract a Mixamo FBX or ReadyPlayerMe GLB animation clip into compact Roblox R15 JSON
compatible with both Roblox Forge live 3D playback and pipeline/anim/to_rbxmx.py!

Usage:
	blender -b --python extract_mixamo_r15.py -- <input.fbx|glb> <out.json> [--name ClipName] [--fps 30] [--in-place]
"""
import json
import math
import os
import sys
import bpy
from mathutils import Matrix, Quaternion, Vector

R15_BONES = [
	"LowerTorso", "UpperTorso", "Head",
	"LeftUpperArm", "LeftLowerArm", "LeftHand",
	"RightUpperArm", "RightLowerArm", "RightHand",
	"LeftUpperLeg", "LeftLowerLeg", "LeftFoot",
	"RightUpperLeg", "RightLowerLeg", "RightFoot",
]

# R15 parent hierarchy
R15_PARENT = {
	"LowerTorso": None,
	"UpperTorso": "LowerTorso",
	"Head": "UpperTorso",
	"LeftUpperArm": "UpperTorso",
	"LeftLowerArm": "LeftUpperArm",
	"LeftHand": "LeftLowerArm",
	"RightUpperArm": "UpperTorso",
	"RightLowerArm": "RightUpperArm",
	"RightHand": "RightLowerArm",
	"LeftUpperLeg": "LowerTorso",
	"LeftLowerLeg": "LeftUpperLeg",
	"LeftFoot": "LeftLowerLeg",
	"RightUpperLeg": "LowerTorso",
	"RightLowerLeg": "RightUpperLeg",
	"RightFoot": "RightLowerLeg",
}

# Candidate Mixamo / RPM / Unity / Roblox bone names for each R15 bone (ordered by preference)
SOURCE_CANDIDATES = {
	"LowerTorso": ["Hips", "LowerTorso", "Pelvis", "Root"],
	"UpperTorso": ["Spine2", "Chest", "Spine1", "UpperTorso", "Spine"],
	"Head": ["Head"],
	"LeftUpperArm": ["LeftArm", "LeftUpperArm", "Arm_L", "UpperArm_L"],
	"LeftLowerArm": ["LeftForeArm", "LeftLowerArm", "ForeArm_L", "LowerArm_L"],
	"LeftHand": ["LeftHand", "Hand_L"],
	"RightUpperArm": ["RightArm", "RightUpperArm", "Arm_R", "UpperArm_R"],
	"RightLowerArm": ["RightForeArm", "RightLowerArm", "ForeArm_R", "LowerArm_R"],
	"RightHand": ["RightHand", "Hand_R"],
	"LeftUpperLeg": ["LeftUpLeg", "LeftUpperLeg", "UpLeg_L", "Thigh_L"],
	"LeftLowerLeg": ["LeftLeg", "LeftLowerLeg", "Leg_L", "Shin_L", "Calf_L"],
	"LeftFoot": ["LeftFoot", "Foot_L"],
	"RightUpperLeg": ["RightUpLeg", "RightUpperLeg", "UpLeg_R", "Thigh_R"],
	"RightLowerLeg": ["RightLeg", "RightLowerLeg", "Leg_R", "Shin_R", "Calf_R"],
	"RightFoot": ["RightFoot", "Foot_R"],
}

# Blender world (+X=Left, +Z=Up, -Y=Front) -> Three.js / Roblox-rig-local basis columns:
# col0 = (1, 0, 0), col1 = (0, 0, 1), col2 = (0, -1, 0)
B_BASIS = Matrix((
	(1.0, 0.0, 0.0),
	(0.0, 0.0, -1.0),
	(0.0, 1.0, 0.0),
))
B_BASIS_T = B_BASIS.transposed()


def strip_ns(name: str) -> str:
	if ":" in name:
		return name.split(":")[-1]
	return name


def find_source_bones(arm) -> dict[str, str]:
	by_clean: dict[str, str] = {}
	by_lower: dict[str, str] = {}
	for b in arm.data.bones:
		c = strip_ns(b.name)
		by_clean[c] = b.name
		by_lower[c.lower()] = b.name

	mapping: dict[str, str] = {}
	for r15, cands in SOURCE_CANDIDATES.items():
		for c in cands:
			if c in by_clean:
				mapping[r15] = by_clean[c]
				break
			if c.lower() in by_lower:
				mapping[r15] = by_lower[c.lower()]
				break
	return mapping


def get_action_frame_range(arm) -> tuple[int, int]:
	scene = bpy.context.scene
	if arm.animation_data and arm.animation_data.action:
		act = arm.animation_data.action
		fr = act.frame_range
		f0 = int(math.floor(fr[0]))
		f1 = int(math.ceil(fr[1]))
		if f1 > f0:
			return f0, f1
	return int(scene.frame_start), int(scene.frame_end)


def main():
	argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
	if len(argv) < 2:
		raise SystemExit("Usage: extract_mixamo_r15.py -- <input.fbx|glb> <out.json> [--name X] [--fps 30] [--in-place]")

	src = os.path.abspath(argv[0])
	dst = os.path.abspath(argv[1])
	clip_name = os.path.splitext(os.path.basename(src))[0]
	target_fps = 30
	in_place = True

	i = 2
	while i < len(argv):
		if argv[i] == "--name" and i + 1 < len(argv):
			clip_name = argv[i + 1]
			i += 2
		elif argv[i] == "--fps" and i + 1 < len(argv):
			target_fps = max(10, min(60, int(argv[i + 1])))
			i += 2
		elif argv[i] == "--root-motion":
			in_place = False
			i += 1
		elif argv[i] == "--in-place":
			in_place = True
			i += 1
		else:
			i += 1

	bpy.ops.wm.read_factory_settings(use_empty=True)
	ext = os.path.splitext(src)[1].lower()
	if ext == ".fbx":
		bpy.ops.import_scene.fbx(filepath=src, use_anim=True, automatic_bone_orientation=False)
	elif ext in (".glb", ".gltf"):
		bpy.ops.import_scene.gltf(filepath=src)
	else:
		raise SystemExit(f"Unsupported animation format: {ext}")

	arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
	if not arms:
		raise SystemExit("No armature found in animation clip.")
	arm = arms[0]
	mapping = find_source_bones(arm)
	if not mapping:
		raise SystemExit("Could not map any bones to R15.")

	# Measure character height/scale in world meters so hip bob converts cleanly to Roblox studs (~5.5 studs per 1.7m)
	mw_arm = arm.matrix_world.copy()
	mw_rot = mw_arm.to_3x3().normalized()

	# Record world rest orientations R_world_rest(b) and rest hip position
	rest_world_rot: dict[str, Matrix] = {}
	rest_hip_pos = Vector((0.0, 0.0, 1.0))
	for r15, src_name in mapping.items():
		b = arm.data.bones[src_name]
		bm_world = (mw_arm @ b.matrix_local).to_3x3().normalized()
		rest_world_rot[r15] = bm_world
		if r15 == "LowerTorso":
			rest_hip_pos = mw_arm @ b.head_local

	# Estimate Mixamo rest arm droop (T-pose = 0 deg) and height
	rest_head_z = rest_hip_pos.z * 1.65
	if "Head" in mapping:
		rest_head_z = (mw_arm @ arm.data.bones[mapping["Head"]].head_local).z
	char_h = max(abs(rest_head_z), 0.5)
	# Scale factor from source meters to ~6.0 Roblox studs (roughly standard R15)
	pos_scale = 5.5 / max(char_h, 0.5)

	f0, f1 = get_action_frame_range(arm)
	src_fps = max(1, int(round(bpy.context.scene.render.fps / max(bpy.context.scene.render.fps_base, 1e-4))))
	total_frames = max(1, f1 - f0 + 1)
	# Keep clips compact (max ~180 frames at 30fps, step if very long)
	step = 1
	if total_frames > 220:
		step = 2
	out_fps = round(src_fps / step, 2)

	# First pass: collect raw hip world positions so we can remove straight-line horizontal drift if in_place
	hip_positions: list[Vector] = []
	frame_indices = list(range(f0, f1 + 1, step))
	if not frame_indices:
		frame_indices = [f0]

	raw_world_deltas: list[dict[str, Matrix]] = []
	for fr in frame_indices:
		bpy.context.scene.frame_set(fr)
		bpy.context.view_layer.update()
		deltas: dict[str, Matrix] = {}
		for r15, src_name in mapping.items():
			pb = arm.pose.bones[src_name]
			cur_world = (mw_arm @ pb.matrix).to_3x3().normalized()
			# Pure world-space rotation delta applied to bone from rest -> posed
			deltas[r15] = cur_world @ rest_world_rot[r15].inverted()
		raw_world_deltas.append(deltas)

		if "LowerTorso" in mapping:
			pb_hip = arm.pose.bones[mapping["LowerTorso"]]
			hip_positions.append(mw_arm @ pb_hip.matrix.translation)
		else:
			hip_positions.append(rest_hip_pos.copy())

	p_start = hip_positions[0]
	p_end = hip_positions[-1]
	n_frames = len(frame_indices)

	r3 = lambda x: round(float(x), 4)
	out_frames = []

	for idx, deltas in enumerate(raw_world_deltas):
		row = []
		u = idx / max(n_frames - 1, 1)
		drift = p_start.lerp(p_end, u) if in_place else rest_hip_pos

		for bone in R15_BONES:
			dw = deltas.get(bone)
			if dw is None:
				if bone == "LowerTorso":
					row.append([0, 0, 0, 0, 0, 0, 1])
				else:
					row.append([0, 0, 0, 1])
				continue

			parent_r15 = R15_PARENT[bone]
			dw_parent = deltas.get(parent_r15) if parent_r15 else None
			if dw_parent is not None:
				dw_rel = dw_parent.inverted() @ dw
			else:
				dw_rel = dw

			# Convert world-space Blender rotation delta -> Three.js bone-local basis
			m_three = B_BASIS_T @ dw_rel @ B_BASIS
			q_three = m_three.to_quaternion().normalized()
			# Conjugate by R_Y(180 deg) to Roblox CFrame convention: (-qx, +qy, -qz, +qw)
			qx, qy, qz, qw = -q_three.x, q_three.y, -q_three.z, q_three.w
			if qw < 0:
				qx, qy, qz, qw = -qx, -qy, -qz, -qw

			if bone == "LowerTorso":
				hp = hip_positions[idx]
				if in_place:
					# Keep vertical bob relative to rest height; remove horizontal linear drift
					dx_bl = hp.x - drift.x
					dy_bl = hp.y - drift.y
					dz_bl = hp.z - rest_hip_pos.z
				else:
					dx_bl = hp.x - rest_hip_pos.x
					dy_bl = hp.y - rest_hip_pos.y
					dz_bl = hp.z - rest_hip_pos.z
				# Blender (+X left, +Z up, -Y front) -> Roblox (+X right, +Y up, -Z front)
				px_rb = -dx_bl * pos_scale
				py_rb = dz_bl * pos_scale
				pz_rb = dy_bl * pos_scale
				row.append([r3(px_rb), r3(py_rb), r3(pz_rb), r3(qx), r3(qy), r3(qz), r3(qw)])
			else:
				row.append([r3(qx), r3(qy), r3(qz), r3(qw)])

		out_frames.append(row)

	payload = {
		"name": clip_name,
		"source": os.path.basename(src),
		"fps": out_fps,
		"frameCount": len(out_frames),
		"duration": round(len(out_frames) / max(out_fps, 1), 3),
		"restPose": "tpose",
		"bones": R15_BONES,
		"mappedBones": sorted(mapping.keys()),
		"frames": out_frames,
	}
	os.makedirs(os.path.dirname(dst), exist_ok=True)
	with open(dst, "w", encoding="utf-8") as f:
		json.dump(payload, f)
	print(f"EXTRACTED_OK: {clip_name} ({len(out_frames)} frames @ {out_fps} fps, {len(mapping)} bones)")


if __name__ == "__main__":
	main()
