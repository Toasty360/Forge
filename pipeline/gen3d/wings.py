# One painted wing (Hunyuan 2.1 on Colab, from a picture of a left wing seen from behind) -> a GLB pair for
# Roblox: LeftWing and its mirror image RightWing, sized and joined at the shoulder. Runs inside Blender:
#   Blender -b -P wings.py -- paint.obj out.glb --span STUDS [--tris N] [--preview out.png]
# --span is one wing's length, shoulder to tip. The wing's root (the straight cut edge, where it meets the
# body) becomes both wings' origin, so in Studio they hinge at the same point either side of the spine.
import math
import sys

import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:]
src, dst = argv[0], argv[1]
opt = dict(zip(argv[2::2], argv[3::2]))
span = float(opt.get("--span", 4))
tris = int(opt.get("--tris", 9000))
preview = opt.get("--preview")

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.wm.obj_import(filepath=src)
meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
for o in bpy.context.scene.objects:
	o.select_set(o.type == "MESH")
bpy.context.view_layer.objects.active = meshes[0]
if len(meshes) > 1:
	bpy.ops.object.join()
wing = bpy.context.view_layer.objects.active
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
# Hunyuan lays the picture out on some vertical plane: along Y for one wing, diagonally for another. Find the
# wing's long horizontal axis (principal axis of the vertices seen from above) and turn the wing so it runs
# along X. The picture's right (the cut root) has always come out toward +X+Y, so that end goes to +X.
import numpy as np
pts = np.array([(v.co.x, v.co.y) for v in wing.data.vertices])
pts -= pts.mean(0)
d = np.linalg.eigh(pts.T @ pts)[1][:, 1]
if d[0] + d[1] < 0:
	d = -d
wing.rotation_euler = (0, 0, -math.atan2(d[1], d[0]))
bpy.ops.object.transform_apply(rotation=True)

# budget: two wings share Roblox's 20k-per-mesh cap comfortably at 9k each
if tris and sum(len(p.vertices) - 2 for p in wing.data.polygons) > tris:
	mod = wing.modifiers.new("dec", "DECIMATE")
	mod.ratio = tris / sum(len(p.vertices) - 2 for p in wing.data.polygons)
	mod.use_collapse_triangulate = True
	bpy.ops.object.modifier_apply(modifier=mod.name)
bpy.ops.object.shade_smooth_by_angle(angle=math.radians(40))

# The picture had the tip on the left and the cut root on the right (+X here), up is +Z.
xs = [v.co.x for v in wing.data.vertices]
k = span / (max(xs) - min(xs))
wing.scale = (k, k, k)
bpy.ops.object.transform_apply(scale=True)
vs = [v.co.copy() for v in wing.data.vertices]
root_x = max(v.x for v in vs)
edge = [v for v in vs if v.x > root_x - 0.08 * span]  # the cut edge
zs = sorted(v.z for v in edge)
root = Vector((root_x, sum(v.y for v in edge) / len(edge), zs[int(len(zs) * 0.75)]))  # high on the edge: the shoulder
# the crop left a scrap of the bird's body hanging under the shoulder: drop what sits low by the cut edge
import bmesh
bm = bmesh.new()
bm.from_mesh(wing.data)
low = [v for v in bm.verts if v.co.x > root_x - 0.3 * span and v.co.z < root.z - 0.14 * span]
bmesh.ops.delete(bm, geom=low, context="VERTS")
bm.to_mesh(wing.data)
bm.free()
bpy.context.scene.cursor.location = root
bpy.ops.object.origin_set(type="ORIGIN_CURSOR")
wing.location = (0, 0, 0)
wing.name = wing.data.name = "LeftWing"

right = wing.copy()
right.data = wing.data.copy()
right.name = right.data.name = "RightWing"
bpy.context.collection.objects.link(right)
right.scale = (-1, 1, 1)
for o in bpy.context.scene.objects:
	o.select_set(o is right)
bpy.context.view_layer.objects.active = right
bpy.ops.object.transform_apply(scale=True)  # applying the negative scale also flips the winding: an exact mirror
# no normals_make_consistent here: on this open mesh it flipped a third of the faces, which Roblox then culls

for o in bpy.context.scene.objects:
	o.select_set(True)
bpy.ops.export_scene.gltf(filepath=dst, export_format="GLB", use_selection=True)
print(f"WINGS_OK span {span} root {tuple(round(c, 3) for c in root)} tris {sum(len(p.vertices) - 2 for p in wing.data.polygons)} each")

if preview:
	scene = bpy.context.scene
	scene.render.engine = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in [e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items] else "BLENDER_EEVEE"
	scene.render.resolution_x, scene.render.resolution_y = 1200, 700
	scene.render.film_transparent = False
	world = bpy.data.worlds.new("w")
	world.color = (0.12, 0.12, 0.14)
	scene.world = world
	sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
	sun.data.energy = 3
	sun.rotation_euler = (math.radians(50), 0, math.radians(20))
	bpy.context.collection.objects.link(sun)
	cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
	bpy.context.collection.objects.link(cam)
	cam.data.type = "ORTHO"
	cam.data.ortho_scale = span * 2.6
	cam.location = (0, -span * 4, root.z * 0 - span * 0.2)
	cam.rotation_euler = (math.radians(90), 0, 0)
	scene.camera = cam
	scene.render.filepath = preview
	bpy.ops.render.render(write_still=True)
