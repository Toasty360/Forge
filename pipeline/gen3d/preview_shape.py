# Quick look at a grey shape (Colab low.obj) before paying for paint. Runs inside Blender:
#   Blender -b -P preview_shape.py -- low.obj out.png
# Writes out_0.png (front, as the picture was seen) and out_1.png (side), and prints its bounds.
import math
import sys

import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.wm.obj_import(filepath=argv[0])
o = [x for x in bpy.context.scene.objects if x.type == "MESH"][0]
vs = [v.co for v in o.data.vertices]
lo = Vector((min(v.x for v in vs), min(v.y for v in vs), min(v.z for v in vs)))
hi = Vector((max(v.x for v in vs), max(v.y for v in vs), max(v.z for v in vs)))
c, size = (lo + hi) / 2, max(hi - lo)
print("BOUNDS", tuple(round(a, 3) for a in lo), tuple(round(a, 3) for a in hi))
sc = bpy.context.scene
sc.render.engine = "BLENDER_WORKBENCH"
sc.render.resolution_x, sc.render.resolution_y = 900, 600
sc.display.shading.light = "STUDIO"
views = [((c.x, c.y - size * 3, c.z), (math.radians(90), 0, 0)), ((c.x + size * 3, c.y, c.z), (math.radians(90), 0, math.radians(90)))]
for i, (loc, rot) in enumerate(views):
	cam = bpy.data.objects.new(f"c{i}", bpy.data.cameras.new(f"c{i}"))
	bpy.context.collection.objects.link(cam)
	cam.data.type, cam.data.ortho_scale = "ORTHO", size * 1.2
	cam.location, cam.rotation_euler = loc, rot
	sc.camera = cam
	sc.render.filepath = argv[1].replace(".png", f"_{i}.png")
	bpy.ops.render.render(write_still=True)
