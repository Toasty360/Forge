# Shop / dashboard art for the wings: the game's own wing models (tools/gen3d/wings.py pairs), posed spread
# in a V as in flight and lit like the rest of the icon set (warm key from the front, cold rim from behind).
# Runs inside Blender; writes a transparent PNG that tools/art/compose.py frames:
#   Blender -b -P tools/art/wings_icons.py -- pair.glb out.png [--glow 0..3] [--rim R,G,B]
# (Image models always add a bird's body between the wings; the real model also shows exactly what you buy.)
import math
import sys

import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:]
src, dst = argv[0], argv[1]
opt = dict(zip(argv[2::2], argv[3::2]))
glow = float(opt.get("--glow", 0))
rim = tuple(float(c) for c in opt.get("--rim", "0.55,0.7,1").split(","))

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
wings = {o.name: o for o in bpy.context.scene.objects if o.type == "MESH"}
# As exported: both wings hinge at the origin, span along X, up +Z, the painted back of the wing toward -Y
# (the view from behind the wearer). Spread them like the hover pose, a steeper V to fill a square: swung
# back 25 degrees, raised 24, roots overlapping so the cut edges hide behind each other.
for name, o in wings.items():
	side = 1 if name.startswith("Right") else -1
	o.rotation_mode = "XYZ"
	o.rotation_euler = (0, -side * math.radians(24), -side * math.radians(25))  # raise the tip, then swing it back toward the camera
	o.location = (-side * 0.35, (0.02 if side > 0 else 0), 0)
	if glow:  # the fire pair glows: its own colours as light
		for slot in o.material_slots:
			nodes = slot.material.node_tree.nodes
			bsdf = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
			tex = bsdf.inputs["Base Color"].links[0].from_node if bsdf.inputs["Base Color"].links else None
			if tex:
				slot.material.node_tree.links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
				bsdf.inputs["Emission Strength"].default_value = glow

scene = bpy.context.scene
engines = [e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]
scene.render.engine = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in engines else "BLENDER_EEVEE"
scene.render.resolution_x = scene.render.resolution_y = 1024
scene.render.film_transparent = True
scene.view_settings.view_transform = "AgX" if "AgX" in [v.identifier for v in bpy.types.ColorManagedViewSettings.bl_rna.properties["view_transform"].enum_items] else "Filmic"
scene.view_settings.look = "None"
world = bpy.data.worlds.new("w")
world.use_nodes = True
world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.05, 0.06, 0.1, 1)
world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.25
scene.world = world


def light(name, kind, energy, color, loc, size=4):
	data = bpy.data.lights.new(name, kind)
	data.energy, data.color = energy, color
	if kind == "AREA":
		data.size = size
	o = bpy.data.objects.new(name, data)
	o.location = loc
	o.rotation_euler = (Vector((0, 0, 0)) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
	bpy.context.collection.objects.link(o)


# the camera is behind the wearer (-Y): key warm from the camera's upper left, rim cold from beyond the wings
light("key", "AREA", 700, (1, 0.84, 0.68), (-5, -7, 5), 5)
light("fill", "AREA", 120, (0.7, 0.78, 1), (6, -6, -1), 6)
light("rim", "AREA", 5000, rim, (0, 6, 4), 6)
light("rim2", "AREA", 2500, rim, (-6, 4, -1), 4)
light("rim3", "AREA", 2500, rim, (6, 4, -1), 4)

pts = [o.matrix_world @ Vector(c) for o in wings.values() for c in o.bound_box]
lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
mid, size = (lo + hi) / 2, max(hi.x - lo.x, hi.z - lo.z)
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
bpy.context.collection.objects.link(cam)
cam.data.lens = 85
d = size / (2 * math.tan(cam.data.angle / 2)) * 1.08
cam.location = mid + Vector((0, -d * 0.97, d * 0.24))  # a little above, looking down onto the back
cam.rotation_euler = (mid - cam.location).to_track_quat("-Z", "Y").to_euler()
scene.camera = cam
scene.render.filepath = dst
bpy.ops.render.render(write_still=True)
print("ICON_OK", dst)
