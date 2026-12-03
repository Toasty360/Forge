# Low-poly hanging lantern for the walkway posts. 1 Blender unit = 1 stud.
# Run:  /Applications/Blender.app/Contents/MacOS/Blender -b -P blender/lantern.py
# Out:  assets/props/lantern.fbx (two meshes: LanternFrame = iron, LanternGlass = glow) + assets/previews/lantern.png
# In Studio: 3D Importer, then colour the meshes in code (frame = iron, glass = Neon lantern colour).
import math
import os

import bpy

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "assets", "props")
os.makedirs(OUT, exist_ok=True)
os.makedirs(os.path.join(ROOT, "assets", "previews"), exist_ok=True)

bpy.ops.wm.read_factory_settings(use_empty=True)


def mat(name, rgb, emit=0.0):
    m = bpy.data.materials.new(name)
    m.diffuse_color = (*rgb, 1)  # what the Workbench preview shows
    return m


IRON = mat("Iron", (0.12, 0.11, 0.11))
GLASS = mat("Glass", (1.0, 0.75, 0.4))


def finish(obj, material):
    obj.data.materials.append(material)
    return obj


frame_parts = []

# base and roof: 6-sided, slightly flared
bpy.ops.mesh.primitive_cylinder_add(vertices=6, radius=0.42, depth=0.12, location=(0, 0, 0.06))
frame_parts.append(bpy.context.object)
bpy.ops.mesh.primitive_cone_add(vertices=6, radius1=0.5, radius2=0.12, depth=0.35, location=(0, 0, 1.02))
frame_parts.append(bpy.context.object)
# six corner bars
for i in range(6):
    a = i / 6 * math.tau
    bpy.ops.mesh.primitive_cube_add(size=1, location=(math.cos(a) * 0.36, math.sin(a) * 0.36, 0.5))
    bar = bpy.context.object
    bar.scale = (0.05, 0.05, 0.8)
    bar.rotation_euler[2] = a
    frame_parts.append(bar)
# hanging ring
bpy.ops.mesh.primitive_torus_add(major_radius=0.14, minor_radius=0.035, major_segments=10, minor_segments=4,
                                 location=(0, 0, 1.32), rotation=(math.pi / 2, 0, 0))
frame_parts.append(bpy.context.object)

for o in frame_parts:
    o.select_set(True)
bpy.context.view_layer.objects.active = frame_parts[0]
bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
bpy.ops.object.join()
frame = finish(bpy.context.object, IRON)
frame.name = frame.data.name = "LanternFrame"

# glowing core
bpy.ops.mesh.primitive_cylinder_add(vertices=6, radius=0.3, depth=0.75, location=(0, 0, 0.5))
glass = finish(bpy.context.object, GLASS)
glass.name = glass.data.name = "LanternGlass"

for o in (frame, glass):
    o.select_set(True)
bpy.ops.export_scene.fbx(filepath=os.path.join(OUT, "lantern.fbx"), use_selection=True,
                         apply_scale_options="FBX_SCALE_ALL", object_types={"MESH"})

# preview render
bpy.ops.object.empty_add(location=(0, 0, 0.65))
target = bpy.context.object
bpy.ops.object.camera_add(location=(2.0, -2.0, 1.5))
cam = bpy.context.object
track = cam.constraints.new("TRACK_TO")
track.target = target
bpy.context.scene.camera = cam
scene = bpy.context.scene
scene.render.engine = "BLENDER_WORKBENCH"
scene.display.shading.color_type = "MATERIAL"
scene.display.shading.light = "STUDIO"
scene.render.resolution_x = scene.render.resolution_y = 512
scene.render.film_transparent = True
scene.render.filepath = os.path.join(ROOT, "assets", "previews", "lantern.png")
bpy.ops.render.render(write_still=True)

tris = sum(len(p.vertices) - 2 for o in (frame, glass) for p in o.data.polygons)
print(f"LANTERN OK: {tris} triangles")
