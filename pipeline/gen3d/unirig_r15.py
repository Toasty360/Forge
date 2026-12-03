# Fold a UniRig rig (generic bone_N names, ~70 bones with fingers and toes) into R15's 15 parts so rig.py
# can use its joints and skin weights. Used by rig.py when the joints argument is UniRig's rigged.glb.
# Humanoids only: finds the spine from the root, the leg pair (a lateral branch that goes down) and the
# arm pair (a lateral branch higher up), then splits each limb chain at the joint nearest its middle.
import bpy
from mathutils import Vector


def rb(v):  # Blender (x, y, z up) -> Roblox (x, y up, z back): inverse of rig.py's bl()
	return [-v.x, v.z, v.y]


def load(path):
	"""Returns (J, P, weights): rig.py's joints/parts tables in Roblox coords, and a list of
	(Blender position, {R15 part: weight}) per UniRig vertex for rig.py to copy onto its mesh."""
	bpy.ops.wm.read_factory_settings(use_empty=True)
	bpy.ops.import_scene.gltf(filepath=path)
	arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
	mesh = max((o for o in bpy.data.objects if o.type == "MESH"), key=lambda o: len(o.data.vertices))
	bones = arm.data.bones
	head = {b.name: arm.matrix_world @ b.head_local for b in bones}
	kids = {b.name: [c.name for c in b.children] for b in bones}
	root = next(b.name for b in bones if b.parent is None)

	def subtree(n):
		out = [n]
		for c in kids[n]:
			out += subtree(c)
		return out

	def chain(n):  # follow limb down to the hand/foot (skipping side flaps like hanging kimono sleeves at the elbow)
		out = [n]
		while kids[n]:
			cs = kids[n]
			if len(cs) == 1:
				n = cs[0]
				out.append(n)
			else:
				branching = [c for c in cs if len(kids[c]) >= 2]
				if len(branching) == 1:
					n = branching[0]
					out.append(n)
				else:
					break
		return out

	part = {}
	spine, legs, arms = [], None, None
	n = root
	while True:
		spine.append(n)
		cs = kids[n]
		if not cs:
			break
		# Measure each child subtree's signed mean lateral offset from the current spine node.
		# The spine's subtree is symmetric (left+right cancel -> mean_x ~ 0), while a limb's subtree
		# (even if it starts at a clavicle near X=0!) lies entirely to the +X or -X side!
		def mean_x(c):
			sub = subtree(c)
			return sum(head[s].x - head[n].x for s in sub) / len(sub)

		reaches = {c: mean_x(c) for c in cs}
		up_cs = [c for c in cs if max(head[s].z for s in subtree(c)) > head[n].z + 0.1]
		mid = min(up_cs or cs, key=lambda c: abs(reaches[c]))
		side = [c for c in cs if c != mid and (abs(reaches[c]) > 0.20 or abs(head[c].x - head[n].x) > 0.25)]
		if len(side) >= 2:
			pair = [min(side, key=lambda c: reaches[c] + (head[c].x - head[n].x)),
			        max(side, key=lambda c: reaches[c] + (head[c].x - head[n].x))]
			goes_down = all(min(head[s].z for s in subtree(c)) < head[n].z - 1.0 for c in pair)
			if goes_down and legs is None:
				legs = (n, pair)
			elif arms is None:
				arms = (n, pair)
		n = mid
	assert legs and arms, "no leg/arm pair found: not a humanoid UniRig skeleton"
	hips, chest = legs[0], arms[0]
	hi, ci = spine.index(hips), spine.index(chest)
	# waist: the spine joint nearest halfway between hips and chest
	waist_z = (head[hips].z + head[chest].z) / 2
	wi = min(range(hi + 1, ci + 1), key=lambda i: abs(head[spine[i]].z - waist_z))
	for i, b in enumerate(spine):
		part[b] = "LowerTorso" if i < wi else "UpperTorso" if i <= ci else "Head"
	head_bone = spine[ci + 1] if ci + 1 < len(spine) else spine[ci]
	pivot = {"LowerTorso": head[hips], "UpperTorso": head[spine[wi]], "Head": head[head_bone]}

	def limb(start, names, is_arm=False):  # names: (upper, lower, end) e.g. RightUpperArm, RightLowerArm, RightHand
		c = chain(start)
		# Leg chains without branched toes end as [hip, knee, ankle, toe]: put Foot at ankle (c[-2]), not toe tip!
		if not is_arm and len(c) >= 4 and not kids[c[-1]]:
			end, body = c[-2], c[:-2]
		else:
			end, body = c[-1], c[:-1] or c  # the chain's last joint starts the hand/foot (fingers/toes below it)
		# A clavicle starts near the spine before the real shoulder: fold it into UpperTorso so UpperArm pivots
		# at the actual shoulder! (Arm chain [clavicle, shoulder, elbow, wrist] gives len(body) == 3.)
		length = (head[end] - head[c[0]]).length
		if is_arm and len(body) >= 3:
			seg0 = (head[body[1]] - head[body[0]]).length
			near_spine = abs(head[body[0]].x - head[chest].x) < 0.6 * abs(head[body[1]].x - head[chest].x)
			if seg0 < 0.35 * length or near_spine:
				part[body[0]] = "UpperTorso"
				body = body[1:]
		start_p, end_p = head[body[0]], head[end]
		mid_p = (start_p + end_p) / 2
		k = min(range(1, len(body)), key=lambda i: (head[body[i]] - mid_p).length) if len(body) > 1 else None
		for i, b in enumerate(body):
			part[b] = names[0] if k is None or i < k else names[1]
		for b in subtree(end):
			part[b] = names[2]
		pivot[names[0]] = start_p
		pivot[names[1]] = head[body[k]] if k else (start_p + end_p) / 2
		pivot[names[2]] = end_p

	for start in legs[1]:
		# Use hip joint X relative to hips (hips never cross midline even on mid-stride meshes; Roblox right is Blender -X)
		s = "Right" if (head[start].x - head[hips].x) < 0 else "Left"
		limb(start, (s + "UpperLeg", s + "LowerLeg", s + "Foot"), is_arm=False)
	for start in arms[1]:
		lr = max((head[s].x - head[chest].x for s in subtree(start)), key=abs)
		s = "Right" if lr < 0 else "Left"
		limb(start, (s + "UpperArm", s + "LowerArm", s + "Hand"), is_arm=True)
	for b in bones:  # anything left (extra branches): give it its parent's part
		if b.name not in part:
			p = b.parent
			while p and p.name not in part:
				p = p.parent
			part[b.name] = part[p.name] if p else "LowerTorso"

	parent = {"LowerTorso": "HumanoidRootPart", "UpperTorso": "LowerTorso", "Head": "UpperTorso"}
	for s in ("Left", "Right"):
		parent |= {s + "UpperArm": "UpperTorso", s + "LowerArm": s + "UpperArm", s + "Hand": s + "LowerArm",
		           s + "UpperLeg": "LowerTorso", s + "LowerLeg": s + "UpperLeg", s + "Foot": s + "LowerLeg"}
	J = {n: {"parent": parent[n], "pivot": rb(pivot[n])} for n in parent}

	gname = {g.index: g.name for g in mesh.vertex_groups}
	mw = mesh.matrix_world
	weights, sums = [], {n: [Vector(), 0.0] for n in parent}
	for v in mesh.data.vertices:
		w = {}
		for g in v.groups:
			p = part.get(gname[g.group])
			if p and g.weight > 0:
				w[p] = w.get(p, 0) + g.weight
		pos = mw @ v.co
		weights.append((pos, w))
		if w:
			top = max(w, key=w.get)
			sums[top][0] += pos
			sums[top][1] += 1
	P = {n: {"center": rb(s / c if c else pivot[n])} for n, (s, c) in sums.items()}
	print("UNIRIG", {n: sorted((b for b in part if part[b] == n), key=lambda b: int(b.split("_")[-1]) if b.split("_")[-1].isdigit() else 0) for n in parent})
	return J, P, weights
