# Make a generated mesh Roblox-ready. Runs inside Blender:
#   Blender -b -P fit.py -- in.glb out.(glb|fbx) [--tris N] [--height STUDS] [--preview out.png]
# Joins parts, welds, decimates to the triangle budget, smooth-shades by angle; with --height
# scales so the model is that many studs tall (1 Blender unit = 1 stud, like blender/props.py)
# and puts the pivot at bottom centre. FBX export embeds any baked texture.
import argparse
import math
import os
import sys

import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
ap = argparse.ArgumentParser()
ap.add_argument("src")
ap.add_argument("dst")
ap.add_argument("--tris", type=int, default=0)
ap.add_argument("--height", type=float, default=0.0)
ap.add_argument("--texsize", type=int, default=0)
ap.add_argument("--preview", default=None)
ap.add_argument("--bake-from", dest="bake_from", default=None)
ap.add_argument("--protect-joints", action="store_true")
args = ap.parse_args(argv)
src, dst = args.src, args.dst
protect_joints = args.protect_joints
tris = args.tris
height = args.height
preview = args.preview
bake_from = args.bake_from
texsize = args.texsize

bpy.ops.wm.read_factory_settings(use_empty=True)
if src.lower().endswith(".obj"):  # Colab Hunyuan 2.1 output (MTL with map_Kd/map_Pm/map_Pr)
	bpy.ops.wm.obj_import(filepath=src)
elif src.lower().endswith(".fbx"):
	bpy.ops.import_scene.fbx(filepath=src, use_anim=False)
else:
	bpy.ops.import_scene.gltf(filepath=src, bone_heuristic="TEMPERANCE")
meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
for o in bpy.context.scene.objects:
	o.select_set(o.type == "MESH")
bpy.context.view_layer.objects.active = meshes[0]
if len(meshes) > 1:
	bpy.ops.object.join()
obj = bpy.context.view_layer.objects.active
# drop empties/armature parents the glTF importer adds, keeping the world transform
mw = obj.matrix_world.copy()
obj.parent = None
obj.matrix_world = mw
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
for o in list(bpy.context.scene.objects):
	if o is not obj:
		bpy.data.objects.remove(o)

def tri_count():
	return sum(len(p.vertices) - 2 for p in obj.data.polygons)

before = tri_count()
if tris and before > tris:
	bpy.ops.object.mode_set(mode="EDIT")
	bpy.ops.mesh.select_all(action="SELECT")
	bpy.ops.mesh.remove_doubles(threshold=1e-5)
	bpy.ops.object.mode_set(mode="OBJECT")
	mod = obj.modifiers.new("dec", "DECIMATE")
	mod.ratio = tris / tri_count()
	mod.use_collapse_triangulate = True
	if protect_joints:
		# Protect limbs & bending joints (arms, shoulders, elbows, hips, knees, neck) so high-poly
		# heads/hair/shells take the reduction instead of starving arms down to 45 verts!
		co = [obj.matrix_world @ v.co for v in obj.data.vertices]
		lo_x = min(c.x for c in co); hi_x = max(c.x for c in co)
		lo_z = min(c.z for c in co); hi_z = max(c.z for c in co)
		cx = (lo_x + hi_x) * 0.5
		w = max(hi_x - lo_x, 1e-4)
		h = max(hi_z - lo_z, 1e-4)
		vg = obj.vertex_groups.new(name="_decimate_reduce")
		for v in obj.data.vertices:
			c = obj.matrix_world @ v.co
			nx = abs(c.x - cx) / (w * 0.5)
			nz = (c.z - lo_z) / h
			# Lower weight = MORE protected during decimation
			if nx > 0.30 and 0.20 <= nz <= 0.86:
				w_red = 0.20  # arms, shoulders, elbows, hands
			elif 0.04 <= nz <= 0.56:
				w_red = 0.35  # hips, knees, ankles, skirt hem
			elif nz > 0.80:
				w_red = 1.00  # head / hair / crown (usually over-tessellated by AI!)
			else:
				w_red = 0.65  # torso / neck
			vg.add([v.index], w_red, "REPLACE")
		mod.vertex_group = vg.name
		mod.vertex_group_factor = 1.0
	bpy.ops.object.modifier_apply(modifier=mod.name)
	if "_decimate_reduce" in obj.vertex_groups:
		obj.vertex_groups.remove(obj.vertex_groups["_decimate_reduce"])
	# ponytail: one pass can land a few % over budget; a second tiny pass fixes it
	if tri_count() > tris:
		mod = obj.modifiers.new("dec", "DECIMATE")
		mod.ratio = tris / tri_count() * 0.99
		mod.use_collapse_triangulate = True
		bpy.ops.object.modifier_apply(modifier=mod.name)
bpy.ops.object.shade_smooth_by_angle(angle=math.radians(40))

if bake_from and obj.data.materials and obj.data.uv_layers:
	bpy.ops.import_scene.gltf(filepath=bake_from, bone_heuristic="TEMPERANCE")
	hi_meshes = [o for o in bpy.context.scene.objects if o.type == "MESH" and o is not obj]
	mat = obj.data.materials[0]
	nt = mat.node_tree if mat and mat.use_nodes else None
	bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None) if nt else None
	if hi_meshes and nt and bsdf:
		bpy.ops.object.select_all(action="DESELECT")
		for o in hi_meshes:
			o.select_set(True)
		bpy.context.view_layer.objects.active = hi_meshes[0]
		if len(hi_meshes) > 1:
			bpy.ops.object.join()
		hi = bpy.context.view_layer.objects.active
		mw = hi.matrix_world.copy()
		hi.parent = None
		hi.matrix_world = mw
		bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

		norm_res = texsize or 1024
		norm_img = bpy.data.images.new("NormalMap", norm_res, norm_res)
		norm_img.colorspace_settings.name = "Non-Color"
		tex_node = nt.nodes.new("ShaderNodeTexImage")
		tex_node.image = norm_img
		nt.nodes.active = tex_node

		scene = bpy.context.scene
		scene.render.engine = "CYCLES"
		scene.cycles.device = "CPU"
		scene.cycles.samples = 1
		scene.render.bake.use_selected_to_active = True
		scene.render.bake.cage_extrusion = 0.05
		scene.render.bake.max_ray_distance = 0.1

		bpy.ops.object.select_all(action="DESELECT")
		hi.select_set(True)
		obj.select_set(True)
		bpy.context.view_layer.objects.active = obj
		bpy.ops.object.bake(type="NORMAL")

		norm_img.pack()
		nmap = nt.nodes.new("ShaderNodeNormalMap")
		nt.links.new(tex_node.outputs["Color"], nmap.inputs["Color"])
		nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
		# the bake left the normal map as the active texture; the preview shows the active one, so put the colour back
		base = bsdf.inputs["Base Color"].links
		if base:
			nt.nodes.active = base[0].from_node

		for o in list(bpy.context.scene.objects):
			if o is not obj:
				bpy.data.objects.remove(o)

if height:
	co = [obj.matrix_world @ v.co for v in obj.data.vertices]
	lo = Vector((min(c.x for c in co), min(c.y for c in co), min(c.z for c in co)))
	hi = Vector((max(c.x for c in co), max(c.y for c in co), max(c.z for c in co)))
	s = height / (hi.z - lo.z)
	obj.location = -Vector(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, lo.z)) * s
	obj.scale = (s, s, s)
	bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

# Roblox caps textures at 1024 on upload; smaller keeps the file and phone memory down
for im in bpy.data.images:
	if texsize and im.size[0] > 0 and max(im.size[0], im.size[1]) > texsize:
		scale_f = texsize / float(max(im.size[0], im.size[1]))
		im.scale(max(1, int(im.size[0] * scale_f)), max(1, int(im.size[1] * scale_f)))
		try:
			im.pack()
		except Exception:
			pass

obj.name = obj.data.name = bpy.path.display_name_from_filepath(dst)
if dst.endswith(".fbx"):
	bpy.ops.export_scene.fbx(filepath=dst, use_selection=True, apply_scale_options="FBX_SCALE_ALL",
	                         object_types={"MESH"}, path_mode="COPY", embed_textures=True)
else:
	bpy.ops.export_scene.gltf(filepath=dst, use_selection=True, export_format="GLB")

dims = obj.dimensions
print(f"FIT {before} -> {tri_count()} tris, size {dims.x:.2f} x {dims.y:.2f} x {dims.z:.2f} -> {dst}")

if preview:
	# front and 3/4 views side by side, orthographic, transparent background
	scene = bpy.context.scene
	r = max(dims) * 0.75
	c = Vector((0, 0, dims.z / 2)) if height else obj.matrix_world @ (sum((Vector(b) for b in obj.bound_box), Vector()) / 8)
	scene.render.engine = "BLENDER_WORKBENCH"
	scene.display.shading.light = "STUDIO"
	scene.display.shading.color_type = "TEXTURE" if obj.data.materials and obj.data.uv_layers else "SINGLE"
	scene.display.shading.show_cavity = True
	scene.render.film_transparent = True
	scene.render.resolution_x = scene.render.resolution_y = 640
	cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
	scene.collection.objects.link(cam)
	cam.data.type = "ORTHO"
	cam.data.ortho_scale = max(dims) * 1.2
	scene.camera = cam
	import os
	shots = []
	for i, yaw in enumerate((0, 45, 90)):
		a = math.radians(yaw)
		cam.location = c + Vector((math.sin(a) * r * 4, -math.cos(a) * r * 4, r * 0.8))
		cam.rotation_euler = (c - cam.location).to_track_quat("-Z", "Y").to_euler()
		scene.render.filepath = f"{preview}.{i}.png"
		bpy.ops.render.render(write_still=True)
		shots.append(bpy.data.images.load(scene.render.filepath))
	# stitch the three shots into one strip
	w = scene.render.resolution_x
	strip = bpy.data.images.new("strip", w * len(shots), w, alpha=True)
	import numpy as np
	px = np.zeros((w, w * len(shots), 4), dtype=np.float32)
	for i, im in enumerate(shots):
		px[:, i * w:(i + 1) * w] = np.array(im.pixels[:], dtype=np.float32).reshape(w, w, 4)
		os.remove(im.filepath)
	strip.pixels = px.ravel()
	strip.filepath_raw = preview
	strip.file_format = "PNG"
	strip.save()
