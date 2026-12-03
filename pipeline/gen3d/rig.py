"""Universal Visual Rig Compiler for Roblox Forge (runs headless in Blender).

Usage:
  Blender -b -P rig.py -- <mesh.glb|fbx|obj> <joints.json|unirig.glb> <out.fbx|glb>
                         [--weights auto|heat|unirig|distance]
                         [--arm-spread 20] [--no-lower-arms]
                         [--smooth 2] [--preview rig.png]

Supports full Roblox Forge visual rig specs in joints.json:
  - joints:     { BoneName: { parent, pivot: [x, y, z] } }  (R15 humanoid OR custom creature!)
  - parts:      optional { BoneName: { center: [x, y, z] } }
  - chains:     [ { id, name, parent, kind, points: [[x,y,z]...], radius, isolate, mirrorLR } ]
  - rigidZones: [ { id, name, bone, center: [x, y, z], radius } ]
  - options:    { weights, armSpread, lowerArms, smoothRepeats, mirrorLR, unirigGlb }
  - tail:       legacy tail-cut support preserved for backwards compatibility

All coordinates in joints.json are in Roblox space (+X right, +Y up, +Z back) relative to bottom-center.
Exports a single Roblox-ready skinned FBX with all Bone tails oriented straight up (+Z, roll=0),
<= 4 weights/vert, normalized, and textures embedded.
"""
import json
import math
import os
import shutil
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.kdtree import KDTree

argv = sys.argv[sys.argv.index("--") + 1:]
src, jpath, dst = argv[0], argv[1], argv[2]
opt = {}
i = 3
while i < len(argv):
	tok = argv[i]
	if tok.startswith("--"):
		if i + 1 < len(argv) and not argv[i + 1].startswith("--"):
			opt[tok] = argv[i + 1]
			i += 2
		else:
			opt[tok] = "true"
			i += 1
	else:
		i += 1

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
unirig = None
data = {}
if jpath.lower().endswith(".glb"):
	import unirig_r15
	J, P, unirig = unirig_r15.load(jpath)
else:
	data = json.load(open(jpath, "r", encoding="utf-8"))
	J = data.get("joints") or {}
	P = data.get("parts") or {}
	# Optional linked UniRig weights file for neural skinning on user-edited joints!
	ur_rel = (data.get("options") or {}).get("unirigGlb") or opt.get("--unirig")
	if ur_rel:
		ur_path = ur_rel if os.path.isabs(ur_rel) else os.path.join(os.path.dirname(jpath), ur_rel)
		if os.path.exists(ur_path):
			import unirig_r15
			_, _, unirig = unirig_r15.load(ur_path)

rig_opts = data.get("options") or {}
weights_mode = opt.get("--weights") or rig_opts.get("weights") or ("unirig" if unirig else "heat")
arm_spread = float(opt.get("--arm-spread", rig_opts.get("armSpread", 20.0)))
lower_arms = (opt.get("--no-lower-arms") != "true") and bool(rig_opts.get("lowerArms", True))
smooth_repeats = int(opt.get("--smooth", rig_opts.get("smoothRepeats", 2)))
mirror_lr = bool(rig_opts.get("mirrorLR", False))

if mirror_lr and J:
	root_x = 0.0
	if "LowerTorso" in J:
		root_x = J["LowerTorso"]["pivot"][0]
	for table, key in ((J, "pivot"), (P, "center")):
		for k in list(table):
			if k.startswith("Left") and "Right" + k[4:] in table:
				a, b = table[k][key], table["Right" + k[4:]][key]
				dx = (abs(a[0] - root_x) + abs(b[0] - root_x)) / 2.0
				y, z = (a[1] + b[1]) / 2.0, (a[2] + b[2]) / 2.0
				table[k][key] = [root_x - dx if a[0] < root_x else root_x + dx, y, z]
				table["Right" + k[4:]][key] = [root_x - dx if b[0] < root_x else root_x + dx, y, z]


def bl(v):
	"""Roblox (+X right, +Y up, +Z back) -> Blender (-X right, +Y back, +Z up)."""
	return Vector((-float(v[0]), float(v[2]), float(v[1])))


def seg_dist(p, a, b):
	ab = b - a
	l2 = ab.dot(ab)
	if l2 < 1e-8:
		return (p - a).length, 0.0
	t = max(0.0, min(1.0, (p - a).dot(ab) / l2))
	return (a + ab * t - p).length, t


def ensure_group(mesh, name):
	return mesh.vertex_groups.get(name) or mesh.vertex_groups.new(name=name)


def set_vert_weights(mesh, v_idx, wmap):
	for g in list(mesh.data.vertices[v_idx].groups):
		mesh.vertex_groups[g.group].remove([v_idx])
	tot = sum(w for w in wmap.values() if w > 1e-5)
	if tot <= 1e-5:
		return
	for n, w in wmap.items():
		if w > 1e-5:
			ensure_group(mesh, n).add([v_idx], w / tot, "REPLACE")


# ── Load Source Mesh (GLB / FBX / OBJ) ──
bpy.ops.wm.read_factory_settings(use_empty=True)
ext = os.path.splitext(src)[1].lower()
if ext in (".glb", ".gltf"):
	bpy.ops.import_scene.gltf(filepath=src, bone_heuristic="TEMPERANCE")
elif ext == ".fbx":
	bpy.ops.import_scene.fbx(filepath=src, use_anim=False)
elif ext == ".obj":
	bpy.ops.wm.obj_import(filepath=src)
else:
	raise ValueError(f"Unsupported mesh format: {src}")

meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
if not meshes:
	raise RuntimeError(f"No mesh found in {src}")
mesh = max(meshes, key=lambda o: len(o.data.vertices))
mw = mesh.matrix_world.copy()
mesh.parent = None
mesh.matrix_world = mw
for o in list(bpy.context.scene.objects):
	if o is not mesh:
		bpy.data.objects.remove(o, do_unlink=True)
for m in list(mesh.modifiers):
	mesh.modifiers.remove(m)
mesh.vertex_groups.clear()

bpy.context.view_layer.objects.active = mesh
mesh.select_set(True)
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.mesh.remove_doubles(threshold=1e-4)
bpy.ops.object.mode_set(mode="OBJECT")
bpy.ops.object.shade_smooth_by_angle(angle=math.radians(40))

# Legacy tail-cut support
T = data.get("tail")
tail_points = []
if T and isinstance(T, dict) and T.get("path"):
	path = [bl(p) for p in T["path"]]
	cum = [0.0]
	for a, b in zip(path, path[1:]):
		cum.append(cum[-1] + (b - a).length)
	keep = float(T.get("keep", cum[-1]))
	bones_n = int(T.get("bones", 4))

	def point_at(s):
		for idx in range(len(path) - 1):
			if cum[idx + 1] >= s:
				denom = max(cum[idx + 1] - cum[idx], 1e-6)
				return path[idx].lerp(path[idx + 1], (s - cum[idx]) / denom)
		return path[-1]

	tail_points = [point_at(keep * idx / max(bones_n, 1)) for idx in range(bones_n + 1)]

# ── Build Armature (Primary Joints + Custom Chains) ──
children = {}
for name, j in J.items():
	children.setdefault(j.get("parent", "HumanoidRootPart"), []).append(name)
TAIL_CHILD = {"LowerTorso": "UpperTorso", "UpperTorso": "Head", "Body": "LanternTop"}


def bone_tail(name):
	kids = children.get(name, [])
	pick = TAIL_CHILD.get(name) if TAIL_CHILD.get(name) in kids else (kids[0] if kids else None)
	head = bl(J[name]["pivot"])
	if pick and pick in J:
		t = bl(J[pick]["pivot"])
		if (t - head).length > 0.05:
			return t
	if name in P and "center" in P[name]:
		c = bl(P[name]["center"])
		if (c - head).length > 0.05:
			return head + (c - head) * 1.8
	# Sensible default direction if leaf bone has no part center
	if "Foot" in name or "Hand" in name or "Leg" in name or "Arm" in name:
		return head + Vector((0, 0, -0.55))
	return head + Vector((0, 0, 0.65))


arm_data = bpy.data.armatures.new("Armature")
arm = bpy.data.objects.new("Armature", arm_data)
bpy.context.scene.collection.objects.link(arm)
bpy.context.view_layer.objects.active = arm
bpy.ops.object.mode_set(mode="EDIT")
eb = arm_data.edit_bones

# Determine root pivot
first_root_name = "LowerTorso" if "LowerTorso" in J else ("Body" if "Body" in J else next(iter(J), None))
root_pivot = bl(J[first_root_name]["pivot"]) if first_root_name else Vector((0, 0, 2.0))
root = eb.new("HumanoidRootPart")
root.head = root_pivot - Vector((0, 0, 0.8))
root.tail = root.head + Vector((0, 0, 0.5))
root.use_deform = False

for name in J:
	if name == "HumanoidRootPart":
		continue
	b = eb.new(name)
	b.head = bl(J[name]["pivot"])
	b.tail = bone_tail(name)
for name, j in J.items():
	if name == "HumanoidRootPart":
		continue
	pname = j.get("parent") or "HumanoidRootPart"
	eb[name].parent = eb.get(pname) or root

# Legacy tail chain
if tail_points:
	parent_b = eb.get("LowerTorso") or root
	for idx in range(len(tail_points) - 1):
		b = eb.new(f"Tail{idx + 1}")
		b.head, b.tail = tail_points[idx], tail_points[idx + 1]
		b.parent = parent_b
		parent_b = b

# Visual Forge Custom Chains!
# Each chain: { name, parent, kind, points: [[x,y,z]...], radius, isolate, mirrorLR }
built_chains = []  # (chain_bone_names, bl_points, parent_name, radius, isolate)
for ch in data.get("chains") or []:
	raw_pts = ch.get("points") or []
	if len(raw_pts) < 2:
		continue
	base_name = str(ch.get("name") or "Chain").strip()
	parent_name = str(ch.get("parent") or first_root_name or "HumanoidRootPart")
	radius = float(ch.get("radius", 1.1))
	isolate = bool(ch.get("isolate", True))
	ch_mirror = bool(ch.get("mirrorLR", False))

	variants = [(base_name, [bl(p) for p in raw_pts], parent_name)]
	if ch_mirror:
		# Create L and R symmetric twins if points lie off-center
		mir_pts = [bl([-p[0], p[1], p[2]]) for p in raw_pts]
		lname = base_name + ("L" if not base_name.endswith(("L", "R")) else "")
		rname = (base_name[:-1] + "R") if base_name.endswith("L") else (base_name + "R")
		rparent = parent_name.replace("Left", "Right") if parent_name.startswith("Left") else (
			parent_name.replace("Right", "Left") if parent_name.startswith("Right") else parent_name
		)
		variants = [
			(lname, [bl(p) for p in raw_pts], parent_name),
			(rname, mir_pts, rparent if rparent in eb else parent_name),
		]

	for vname, pts, pname in variants:
		par_bone = eb.get(pname) or eb.get(first_root_name) or root
		bnames = []
		for idx in range(len(pts) - 1):
			bn = f"{vname}{idx + 1}"
			while bn in eb:
				bn += "_"
			b = eb.new(bn)
			b.head = pts[idx]
			b.tail = pts[idx + 1] if (pts[idx + 1] - pts[idx]).length > 0.05 else pts[idx] + Vector((0, 0, 0.4))
			b.parent = par_bone
			par_bone = b
			bnames.append(bn)
		built_chains.append((bnames, pts, pname if pname in eb else first_root_name, radius, isolate))

bpy.ops.object.mode_set(mode="OBJECT")
print(f"RIG skeleton built: {len(arm.data.bones)} bones ({len(built_chains)} custom chain instances)")

# ── Compute Base Weights ──
bpy.ops.object.select_all(action="DESELECT")
mesh.select_set(True)
arm.select_set(True)
bpy.context.view_layer.objects.active = arm

if unirig and weights_mode in ("unirig", "auto"):
	bpy.ops.object.parent_set(type="ARMATURE_NAME")
	kd = KDTree(len(unirig))
	for idx, (pos, _) in enumerate(unirig):
		kd.insert(pos, idx)
	kd.balance()
	valid_bones = {b.name for b in arm.data.bones if b.use_deform}
	for v in mesh.data.vertices:
		_, idx, _ = kd.find(v.co)
		wmap = {k: val for k, val in unirig[idx][1].items() if k in valid_bones}
		set_vert_weights(mesh, v.index, wmap)
	print("RIG base weights copied from UniRig neural skinning")
elif weights_mode == "distance":
	bpy.ops.object.parent_set(type="ARMATURE_NAME")
	segs = [(b.name, b.head_local.copy(), b.tail_local.copy()) for b in arm.data.bones if b.use_deform]
	for v in mesh.data.vertices:
		ds = sorted((seg_dist(v.co, a, b)[0], n) for n, a, b in segs)
		near = {n: 1.0 / (max(d, 0.08) ** 3.2) for d, n in ds[:3]}
		set_vert_weights(mesh, v.index, near)
	print("RIG base weights computed via smooth segment distance")
else:
	bpy.ops.object.parent_set(type="ARMATURE_AUTO")
	unw = sum(1 for v in mesh.data.vertices if not v.groups)
	print(f"RIG heat weighted ({unw}/{len(mesh.data.vertices)} unweighted)")
	if unw > len(mesh.data.vertices) * 0.45:
		segs = [(b.name, b.head_local.copy(), b.tail_local.copy()) for b in arm.data.bones if b.use_deform]
		for v in mesh.data.vertices:
			ds = sorted((seg_dist(v.co, a, b)[0], n) for n, a, b in segs)
			near = {n: 1.0 / (max(d, 0.08) ** 3.2) for d, n in ds[:3]}
			set_vert_weights(mesh, v.index, near)
		print("RIG heat weights failed (>45% unweighted); fell back to smooth distance weights")

# ── Apply Custom Chain Isolation Weights ──
for bnames, pts, pname, radius, isolate in built_chains:
	if not isolate:
		continue
	segs = [(bnames[idx], pts[idx], pts[idx + 1]) for idx in range(len(bnames))]
	root_p = pts[0]
	blend_r = min(radius * 0.75, 0.85)
	count = 0
	for v in mesh.data.vertices:
		co = v.co
		ds = sorted((seg_dist(co, a, b)[0], n) for n, a, b in segs)
		if ds[0][0] <= radius:
			wmap = {n: 1.0 / (max(d, 0.08) ** 3.0) for d, n in ds[:2]}
			if pname and pname != "HumanoidRootPart":
				d_root = (co - root_p).length
				if d_root < blend_r:
					f = max(0.0, 1.0 - d_root / max(blend_r, 1e-4))
					tot = sum(wmap.values())
					for k in list(wmap):
						wmap[k] *= (1.0 - f * 0.75) / max(tot, 1e-6)
					wmap[pname] = wmap.get(pname, 0.0) + f * 0.75
			set_vert_weights(mesh, v.index, wmap)
			count += 1
	print(f"RIG isolated chain {bnames[0]}.. ({count} verts, r={radius:.2f})")

# ── Apply Rigid Pin Zones (protect shells, masks, hats, armor from limb bleed!) ──
for rz in data.get("rigidZones") or []:
	target_bone = str(rz.get("bone") or first_root_name or "UpperTorso")
	if target_bone not in arm.data.bones:
		continue
	center = bl(rz.get("center") or [0, 0, 0])
	radius = float(rz.get("radius", 1.2))
	feather = radius * 0.25
	pinned = 0
	for v in mesh.data.vertices:
		d = (v.co - center).length
		if d <= radius:
			set_vert_weights(mesh, v.index, {target_bone: 1.0})
			pinned += 1
		elif d < radius + feather:
			f = 1.0 - (d - radius) / max(feather, 1e-4)
			cur = {mesh.vertex_groups[g.group].name: g.weight for g in v.groups}
			for k in list(cur):
				cur[k] *= (1.0 - f)
			cur[target_bone] = cur.get(target_bone, 0.0) + f
			set_vert_weights(mesh, v.index, cur)
			pinned += 1
	print(f"RIG rigid zone '{rz.get('name', target_bone)}' -> {target_bone} ({pinned} verts, r={radius:.2f})")

# ── Smooth, Limit 4, Normalize & Pin Stragglers ──
bpy.ops.object.select_all(action="DESELECT")
mesh.select_set(True)
bpy.context.view_layer.objects.active = mesh
if smooth_repeats > 0:
	bpy.ops.object.mode_set(mode="WEIGHT_PAINT")
	bpy.ops.object.vertex_group_smooth(group_select_mode="ALL", factor=0.45, repeat=smooth_repeats)
	bpy.ops.object.mode_set(mode="OBJECT")

segs_all = {b.name: (b.head_local.copy(), b.tail_local.copy()) for b in arm.data.bones if b.use_deform}


def nearest_bone(p):
	return min(segs_all, key=lambda n: seg_dist(p, segs_all[n][0], segs_all[n][1])[0])


bm = bmesh.new()
bm.from_mesh(mesh.data)
bm.verts.ensure_lookup_table()
seen_v, islands = set(), []
for v in bm.verts:
	if v.index in seen_v:
		continue
	stack, isl = [v], []
	seen_v.add(v.index)
	while stack:
		x = stack.pop()
		isl.append(x.index)
		for e in x.link_edges:
			o = e.other_vert(x)
			if o.index not in seen_v:
				seen_v.add(o.index)
				stack.append(o)
	islands.append(isl)
bm.free()

total_v = len(mesh.data.vertices)
filled = 0
for isl in islands:
	if len(isl) < total_v * 0.02 and any(not mesh.data.vertices[idx].groups for idx in isl):
		ctr = sum((mesh.data.vertices[idx].co for idx in isl), Vector()) / len(isl)
		tb = nearest_bone(ctr)
		for idx in isl:
			set_vert_weights(mesh, idx, {tb: 1.0})
			filled += 1
	else:
		for idx in isl:
			if not mesh.data.vertices[idx].groups:
				set_vert_weights(mesh, idx, {nearest_bone(mesh.data.vertices[idx].co): 1.0})
				filled += 1

bpy.ops.object.mode_set(mode="WEIGHT_PAINT")
bpy.ops.object.vertex_group_limit_total(limit=4)
bpy.ops.object.vertex_group_normalize_all(lock_active=False)
bpy.ops.object.mode_set(mode="OBJECT")
print(f"RIG finalized weights (filled {filled} unweighted verts)")

# ── Gently Lower A-Pose Arms for R15 Humanoid Rest Pose ──
has_r15_arms = all(n in arm.pose.bones for n in ("LeftUpperArm", "RightUpperArm"))
if lower_arms and has_r15_arms:
	bpy.context.view_layer.objects.active = arm
	bpy.ops.object.mode_set(mode="POSE")
	for side in ("Left", "Right"):
		for part in ("UpperArm", "LowerArm"):
			pb = arm.pose.bones.get(side + part)
			if not pb:
				continue
			bpy.context.view_layer.update()
			head = pb.head.copy()
			d = (pb.tail - pb.head).normalized()
			out = 1.0 if side == "Left" else -1.0
			ang = math.radians(arm_spread)
			fwd = min(0.0, d.y) * 0.4
			want = Vector((out * math.sin(ang), fwd, -math.cos(ang))).normalized()
			turn = d.rotation_difference(want).to_matrix().to_4x4()
			pb.matrix = Matrix.Translation(head) @ turn @ Matrix.Translation(-head) @ pb.matrix
	bpy.context.view_layer.update()
	bpy.ops.object.mode_set(mode="OBJECT")
	bpy.ops.object.select_all(action="DESELECT")
	mesh.select_set(True)
	bpy.context.view_layer.objects.active = mesh
	for m in list(mesh.modifiers):
		if m.type == "ARMATURE":
			bpy.ops.object.modifier_apply(modifier=m.name)
	bpy.context.view_layer.objects.active = arm
	arm.select_set(True)
	bpy.ops.object.mode_set(mode="POSE")
	bpy.ops.pose.armature_apply()
	bpy.ops.object.mode_set(mode="OBJECT")
	mesh.modifiers.new("Armature", "ARMATURE").object = arm
	print(f"RIG arms lowered gently to {arm_spread:.0f} deg from vertical")

# ── Align All Bone Tails Straight Up (+Z, roll=0) for Roblox Bone.Transform ──
bpy.context.view_layer.objects.active = arm
bpy.ops.object.mode_set(mode="EDIT")
for b in arm_data.edit_bones:
	b.tail = b.head + Vector((0, 0, 0.5))
	b.roll = 0.0
bpy.ops.object.mode_set(mode="OBJECT")

# ── Optional Preview Pose Render & Stretch Audit ──
preview = opt.get("--preview")
if preview:
	bpy.context.view_layer.objects.active = arm
	bpy.ops.object.mode_set(mode="POSE")
	test_pose = {
		"RightUpperLeg": (-30, 0, 0), "RightLowerLeg": (36, 0, 0), "LeftUpperLeg": (26, 0, 0),
		"RightUpperArm": (30, 0, 0), "LeftUpperArm": (-30, 0, 0), "LeftLowerArm": (-40, 0, 0),
		"Head": (0, 0, 20), "LegUpper": (-24, 0, 0), "LegLower": (38, 0, 0),
	}
	for n, (rx, ry, rz) in test_pose.items():
		pb = arm.pose.bones.get(n)
		if pb:
			pb.rotation_mode = "XYZ"
			pb.rotation_euler = (math.radians(rx), math.radians(ry), math.radians(rz))
	bpy.context.view_layer.update()
	bpy.ops.object.mode_set(mode="OBJECT")

	posed = mesh.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh()
	ratios = []
	for e in mesh.data.edges:
		a, b = e.vertices
		rest = (mesh.data.vertices[a].co - mesh.data.vertices[b].co).length
		if rest > 1e-6:
			ratios.append((posed.vertices[a].co - posed.vertices[b].co).length / rest)
	if ratios:
		bad25 = 100.0 * sum(1 for r in ratios if abs(r - 1.0) > 0.25) / len(ratios)
		bad50 = 100.0 * sum(1 for r in ratios if abs(r - 1.0) > 0.50) / len(ratios)
		worst = max(max(ratios), 1.0 / max(min(ratios), 1e-4))
		print(f"RIG stretch in test pose: {bad25:.2f}% >25%, {bad50:.2f}% >50%, worst x{worst:.1f}")

	scene = bpy.context.scene
	scene.render.engine = "BLENDER_WORKBENCH"
	scene.display.shading.light = "STUDIO"
	scene.display.shading.color_type = "TEXTURE"
	scene.render.film_transparent = True
	scene.render.resolution_x, scene.render.resolution_y = 640, 860
	dims = mesh.dimensions
	cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
	scene.collection.objects.link(cam)
	cam.data.type = "ORTHO"
	cam.data.ortho_scale = max(dims.z, dims.x * 0.85, dims.y * 0.85) * 1.15
	scene.camera = cam
	shots = []
	for idx, yaw in enumerate((0, 90)):
		a = math.radians(yaw)
		c = Vector((0, 0, dims.z / 2.0))
		cam.location = c + Vector((math.sin(a) * 40, -math.cos(a) * 40, 0))
		cam.rotation_euler = (c - cam.location).to_track_quat("-Z", "Y").to_euler()
		scene.render.filepath = f"{preview}.{idx}.png"
		bpy.ops.render.render(write_still=True)
		shots.append(bpy.data.images.load(scene.render.filepath))
	w, h = scene.render.resolution_x, scene.render.resolution_y
	px = np.zeros((h, w * 2, 4), dtype=np.float32)
	for idx, im in enumerate(shots):
		px[:, idx * w:(idx + 1) * w] = np.array(im.pixels[:], dtype=np.float32).reshape(h, w, 4)
		os.remove(im.filepath)
	strip = bpy.data.images.new("strip", w * 2, h, alpha=True)
	strip.pixels = px.ravel()
	strip.filepath_raw = preview
	strip.file_format = "PNG"
	strip.save()
	for pb in arm.pose.bones:
		pb.rotation_euler = (0, 0, 0)

# ── Export Skinned FBX / GLB ──
mesh.name = mesh.data.name = bpy.path.display_name_from_filepath(dst)
bpy.ops.object.select_all(action="DESELECT")
mesh.select_set(True)
arm.select_set(True)
if dst.lower().endswith(".glb"):
	bpy.ops.export_scene.gltf(
		filepath=dst, use_selection=True, export_format="GLB",
		export_skins=True, export_all_influences=False,
	)
else:
	bpy.ops.export_scene.fbx(
		filepath=dst, use_selection=True, apply_scale_options="FBX_SCALE_ALL",
		object_types={"MESH", "ARMATURE"}, add_leaf_bones=False, bake_anim=False,
		primary_bone_axis="Y", secondary_bone_axis="X", path_mode="COPY", embed_textures=True,
	)
print(f"RIG exported {dst}")

# Stage copy in workspace assets/import/
proj_root = os.environ.get("ROBLOX_PROJECT_ROOT") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
inbox = os.path.join(proj_root, "assets", "import")
if os.path.isdir(os.path.join(proj_root, "assets")):
	os.makedirs(inbox, exist_ok=True)
	shutil.copy(dst, inbox)
	print(f"RIG staged copy in {inbox}")
