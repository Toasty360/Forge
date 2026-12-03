# Crawler game version: built from art/crawler/crawler_master.blend (made by blender/crawler.py).
# Run:  /Applications/Blender.app/Contents/MacOS/Blender -b -P blender/crawler_game.py
# Steps: freeze the master into one high-poly mesh -> decimate a copy to ~7k triangles -> UV unwrap ->
#        bake colour + normal maps from high to low -> auto skeleton from the master's skin graph ->
#        skin weights by nearest bones -> export FBX for the Studio 3D Importer.
# Out:  assets/monsters/crawler.fbx, crawler_color.png, crawler_normal.png, assets/previews/crawler_game.png
import os

import bpy
from mathutils import Vector
from mathutils.geometry import intersect_point_line

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "assets", "monsters")
os.makedirs(OUT, exist_ok=True)
TARGET_TRIS = 7000
TEX = 1024

bpy.ops.wm.open_mainfile(filepath=os.path.join(ROOT, "art", "crawler", "crawler_master.blend"))
scene = bpy.context.scene
body = bpy.data.objects["CrawlerBody"]
parts = [o for o in bpy.data.objects if o.parent == body]
for o in list(bpy.data.objects):
    if o.type in {"LIGHT", "CAMERA", "EMPTY"} or o.name == "Plane":
        bpy.data.objects.remove(o)


def select_only(*objs, active=None):
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = active or objs[0]


# ---------------------------------------------------------------- 1. skeleton from the skin graph
select_only(body)
bpy.ops.object.skin_armature_create(modifier="Skin")
arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
arm.name = arm.data.name = "CrawlerRig"

# ---------------------------------------------------------------- 2. freeze everything into real meshes (rest pose)
for m in list(body.modifiers):
    if m.type == "ARMATURE":
        body.modifiers.remove(m)
depsgraph = bpy.context.evaluated_depsgraph_get()


def frozen(o, name):
    me = bpy.data.meshes.new_from_object(o.evaluated_get(depsgraph))
    me.transform(o.matrix_world)
    new = bpy.data.objects.new(name, me)
    scene.collection.objects.link(new)
    return new


eye_parts, solid_parts = [], []
for o in [body] + parts:
    f = frozen(o, o.name + "_frozen")
    (eye_parts if o.active_material and o.active_material.name == "Eye" else solid_parts).append(f)
for o in [body] + parts:
    bpy.data.objects.remove(o)

select_only(*solid_parts)
bpy.ops.object.join()
high = bpy.context.object
high.name = "CrawlerHigh"
select_only(*eye_parts)
bpy.ops.object.join()
eyes = bpy.context.object
eyes.name = eyes.data.name = "Eyes"  # becomes a glowing Neon part in game

# ---------------------------------------------------------------- 3. low-poly copy
low = high.copy()
low.data = high.data.copy()
low.name = low.data.name = "Crawler"
scene.collection.objects.link(low)
high_tris = sum(len(p.vertices) - 2 for p in high.data.polygons)
dec = low.modifiers.new("Decimate", "DECIMATE")
dec.ratio = min(1.0, TARGET_TRIS / high_tris)
select_only(low)
bpy.ops.object.modifier_apply(modifier=dec.name)
low.data.materials.clear()
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.uv.smart_project(angle_limit=1.15, island_margin=0.01)
bpy.ops.object.mode_set(mode="OBJECT")
for p in low.data.polygons:
    p.use_smooth = True

# ---------------------------------------------------------------- 4. bake colour + normal from high to low
prefs = bpy.context.preferences.addons["cycles"].preferences
prefs.compute_device_type = "METAL"
prefs.get_devices()
for d in prefs.devices:
    d.use = True
scene.render.engine = "CYCLES"
scene.cycles.device = "GPU"
scene.cycles.samples = 16

baked = bpy.data.materials.new("CrawlerBaked")
baked.use_nodes = True
nt = baked.node_tree
bsdf = nt.nodes["Principled BSDF"]
color_img = bpy.data.images.new("crawler_color", TEX, TEX)
normal_img = bpy.data.images.new("crawler_normal", TEX, TEX)
normal_img.colorspace_settings.name = "Non-Color"
color_node = nt.nodes.new("ShaderNodeTexImage")
color_node.image = color_img
normal_node = nt.nodes.new("ShaderNodeTexImage")
normal_node.image = normal_img
low.data.materials.append(baked)

bake = scene.render.bake
bake.use_selected_to_active = True
bake.cage_extrusion = 0.08
bake.max_ray_distance = 0.3
bake.margin = 8
select_only(high, low, active=low)

nt.nodes.active = color_node
bpy.ops.object.bake(type="DIFFUSE", pass_filter={"COLOR"})
color_img.filepath_raw = os.path.join(OUT, "crawler_color.png")
color_img.file_format = "PNG"
color_img.save()

nt.nodes.active = normal_node
bpy.ops.object.bake(type="NORMAL", normal_space="TANGENT")
normal_img.filepath_raw = os.path.join(OUT, "crawler_normal.png")
normal_img.file_format = "PNG"
normal_img.save()

# hook the baked maps up so the preview (and the FBX) show them
nt.links.new(color_node.outputs["Color"], bsdf.inputs["Base Color"])
nmap = nt.nodes.new("ShaderNodeNormalMap")
nt.links.new(normal_node.outputs["Color"], nmap.inputs["Color"])
nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
bsdf.inputs["Roughness"].default_value = 0.6
bpy.data.objects.remove(high)

eye_mat = bpy.data.materials.new("EyeGlow")
eye_mat.diffuse_color = (1, 0.05, 0.02, 1)
eyes.data.materials.clear()
eyes.data.materials.append(eye_mat)

# ---------------------------------------------------------------- 5. skin weights: two nearest bones per vertex
bones = [(b.name, arm.matrix_world @ b.head_local, arm.matrix_world @ b.tail_local) for b in arm.data.bones]


def weigh(obj):
    groups = {name: obj.vertex_groups.new(name=name) for name, _, _ in bones}
    for v in obj.data.vertices:
        p = obj.matrix_world @ v.co
        dists = []
        for name, h, t in bones:
            q, f = intersect_point_line(p, h, t)
            q = h if f < 0 else t if f > 1 else q
            dists.append(((p - q).length, name))
        dists.sort()
        (d0, n0), (d1, n1) = dists[0], dists[1]
        w0, w1 = 1 / (d0 + 1e-4) ** 2, 1 / (d1 + 1e-4) ** 2
        if d1 > d0 * 2:  # clearly closer to one bone: rigid
            groups[n0].add([v.index], 1.0, "REPLACE")
        else:
            groups[n0].add([v.index], w0 / (w0 + w1), "REPLACE")
            groups[n1].add([v.index], w1 / (w0 + w1), "REPLACE")
    mod = obj.modifiers.new("Rig", "ARMATURE")
    mod.object = arm
    obj.parent = arm


weigh(low)
weigh(eyes)

# ---------------------------------------------------------------- 6. export + preview
low_tris = sum(len(p.vertices) - 2 for p in low.data.polygons)
eye_tris = sum(len(p.vertices) - 2 for p in eyes.data.polygons)
select_only(arm, low, eyes, active=arm)
bpy.ops.export_scene.fbx(filepath=os.path.join(OUT, "crawler.fbx"), use_selection=True,
                         object_types={"ARMATURE", "MESH"}, add_leaf_bones=False, bake_anim=False,
                         apply_scale_options="FBX_SCALE_ALL", path_mode="COPY", embed_textures=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(ROOT, "art", "crawler", "crawler_game.blend"))

scene.cycles.samples = 64
world = scene.world or bpy.data.worlds.new("W")
scene.world = world
world.use_nodes = True
world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.35, 0.35, 0.38, 1)
cam = bpy.data.objects.new("PreviewCam", bpy.data.cameras.new("PreviewCam"))
scene.collection.objects.link(cam)
cam.location = (5.2, -9.5, 3.6)
target = bpy.data.objects.new("PreviewTarget", None)
scene.collection.objects.link(target)
target.location = (0, -0.4, 1.7)
cam.constraints.new("TRACK_TO").target = target
scene.camera = cam
scene.render.resolution_x, scene.render.resolution_y = 1200, 750
scene.render.filepath = os.path.join(ROOT, "assets", "previews", "crawler_game.png")
bpy.ops.render.render(write_still=True)
print(f"CRAWLER GAME OK: body {low_tris} tris, eyes {eye_tris} tris, {len(bones)} bones")
