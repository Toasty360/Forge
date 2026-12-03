# Low-poly props for the tower walkway. 1 Blender unit = 1 stud.
# Run:  /Applications/Blender.app/Contents/MacOS/Blender -b -P blender/props.py
# Out:  assets/props/<name>.fbx (one per prop, each mesh named after its material so the game can colour it)
#       assets/previews/props.png (lineup of everything)
import math
import os
import random

import bmesh
import bpy

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "assets", "props")
PREVIEW = os.path.join(ROOT, "assets", "previews", "props.png")
os.makedirs(OUT, exist_ok=True)
os.makedirs(os.path.dirname(PREVIEW), exist_ok=True)
random.seed(7)

bpy.ops.wm.read_factory_settings(use_empty=True)

COLORS = {
    "Wood": (0.32, 0.21, 0.13),
    "DarkWood": (0.18, 0.12, 0.08),
    "Iron": (0.11, 0.10, 0.10),
    "Stone": (0.33, 0.31, 0.30),
    "Rope": (0.55, 0.43, 0.27),
    "Glow": (0.35, 1.0, 0.55),
    "Paint": (0.55, 0.08, 0.06),
}
MATS = {}
for name, rgb in COLORS.items():
    m = bpy.data.materials.new(name)
    m.diffuse_color = (*rgb, 1)
    MATS[name] = m


# ---------- helpers ----------
def last():
    return bpy.context.object


def cube(size, loc=(0, 0, 0), rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc, rotation=rot)
    o = last()
    o.scale = size
    return o


def cyl(r, depth, loc=(0, 0, 0), verts=8, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cylinder_add(vertices=verts, radius=r, depth=depth, location=loc, rotation=rot)
    return last()


def torus(R, r, loc=(0, 0, 0), rot=(0, 0, 0), seg=10):
    bpy.ops.mesh.primitive_torus_add(major_radius=R, minor_radius=r, major_segments=seg, minor_segments=4, location=loc, rotation=rot)
    return last()


def bevel(o, width=0.06):
    mod = o.modifiers.new("b", "BEVEL")
    mod.width, mod.segments = width, 1
    return o


def jitter(o, amount):
    """Nudge every vertex a little so edges look worn, not machine-cut."""
    bpy.context.view_layer.objects.active = o
    bpy.ops.object.modifier_apply(modifier=o.modifiers[0].name) if o.modifiers else None
    me = o.data
    for v in me.vertices:
        v.co.x += random.uniform(-amount, amount)
        v.co.y += random.uniform(-amount, amount)
        v.co.z += random.uniform(-amount, amount) * 0.5


def merge(name, objs, material):
    """Apply transforms/modifiers, join into one mesh, give it one material."""
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
        bpy.context.view_layer.objects.active = o
        for mod in list(o.modifiers):
            bpy.ops.object.modifier_apply(modifier=mod.name)
    bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    if len(objs) > 1:
        bpy.ops.object.join()
    o = bpy.context.object
    o.name = o.data.name = name
    o.data.materials.clear()
    o.data.materials.append(MATS[material])
    return o


# ---------- props ----------
def bridge_plank():
    p = bevel(cube((9, 1.6, 0.6)), 0.08)  # long along X
    for mod in list(p.modifiers):
        bpy.context.view_layer.objects.active = p
        bpy.ops.object.modifier_apply(modifier=mod.name)
    jitter(p, 0.05)
    wood = merge("Wood", [p], "Wood")
    nails = merge("Iron", [cube((0.12, 0.12, 0.05), (x, 0, 0.31)) for x in (-3.9, 3.9)], "Iron")
    return [wood, nails]


def rope_post():
    post = cyl(0.3, 4, (0, 0, 2), verts=8)
    bpy.ops.mesh.primitive_cone_add(vertices=8, radius1=0.3, radius2=0.05, depth=0.4, location=(0, 0, 4.2))
    wood = merge("Wood", [post, last()], "DarkWood")
    rope = merge("Rope", [torus(0.33, 0.07, (0, 0, z)) for z in (2.8, 3.0, 3.2)], "Rope")
    return [wood, rope]


def stepping_stone(seed):
    random.seed(seed)
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=1)
    s = last()
    s.scale = (2.4, 2.4, 0.8)
    bpy.ops.object.transform_apply(scale=True)
    for v in s.data.vertices:
        v.co.x *= random.uniform(0.85, 1.1)
        v.co.y *= random.uniform(0.85, 1.1)
        if v.co.z > 0.2:
            v.co.z = 0.5 + random.uniform(-0.05, 0.05)  # walkable flat-ish top
        else:
            v.co.z *= random.uniform(1.0, 1.6)  # rough hanging underside
    return [merge("Stone", [s], "Stone")]


def rail_post():
    # lamp post: the lantern sits on the cap (symmetric, so its rotation never matters)
    foot = cube((0.5, 0.5, 0.2), (0, 0, 0.1))
    post = cube((0.3, 0.3, 4.2), (0, 0, 2.1))
    cap = cube((0.55, 0.55, 0.12), (0, 0, 4.26))
    return [merge("Iron", [foot, post, cap], "Iron")]


def pod_arch():
    legs = [cube((0.4, 0.4, 7), (x, 0, 3.5)) for x in (-5, 5)]
    bpy.ops.mesh.primitive_torus_add(major_radius=5, minor_radius=0.22, major_segments=16, minor_segments=4,
                                     location=(0, 0, 7), rotation=(math.pi / 2, 0, 0))
    arch = last()
    # keep only the top half of the ring
    bm = bmesh.new()
    bm.from_mesh(arch.data)
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.co.y < -0.05], context="VERTS")
    bm.to_mesh(arch.data)
    bm.free()
    rods = [cube((0.08, 0.08, 1.2), (x, 0, 11.3)) for x in (-1.5, 1.5)]  # hang the sign from the arch
    iron = merge("Iron", legs + [arch] + rods, "Iron")
    plate = merge("Glow", [cube((4, 0.15, 1), (0, 0, 10.4))], "Glow")
    return [iron, plate]


def sign_board():
    stake = cube((0.25, 0.25, 4.5), (0, 0, 2.25))
    board = bevel(cube((3.2, 0.2, 1.6), (0, -0.2, 3.6), (0, math.radians(4), 0)), 0.05)
    wood = merge("Wood", [stake, board], "Wood")
    mark = merge("Paint", [cube((2.4, 0.05, 0.25), (0, -0.33, 3.6), (0, math.radians(-12), 0)),
                           cube((2.4, 0.05, 0.25), (0, -0.33, 3.6), (0, math.radians(18), 0))], "Paint")
    return [wood, mark]


def barrel():
    body = cyl(0.9, 2.4, (0, 0, 1.2), verts=10)
    bm = bmesh.new()
    bm.from_mesh(body.data)
    bmesh.ops.subdivide_edges(bm, edges=[e for e in bm.edges if abs(e.verts[0].co.z - e.verts[1].co.z) > 0.1], cuts=2)
    for v in bm.verts:  # bulge the middle
        k = 1 + 0.12 * (1 - (v.co.z / 1.2) ** 2)
        v.co.x *= k
        v.co.y *= k
    bm.to_mesh(body.data)
    bm.free()
    wood = merge("Wood", [body], "Wood")
    bands = merge("Iron", [torus(0.93, 0.05, (0, 0, z), seg=12) for z in (0.35, 2.05)], "Iron")
    return [wood, bands]


PROPS = {
    "bridge_plank": bridge_plank,
    "rope_post": rope_post,
    "stone_a": lambda: stepping_stone(1),
    "stone_b": lambda: stepping_stone(2),
    "stone_c": lambda: stepping_stone(3),
    "rail_post": rail_post,
    "pod_arch": pod_arch,
    "sign_board": sign_board,
    "barrel": barrel,
}

# ---------- build, export, line up ----------
x = 0.0
report = []
for name, build in PROPS.items():
    objs = build()
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    bpy.ops.export_scene.fbx(filepath=os.path.join(OUT, name + ".fbx"), use_selection=True,
                             apply_scale_options="FBX_SCALE_ALL", object_types={"MESH"})
    tris = sum(len(p.vertices) - 2 for o in objs for p in o.data.polygons)
    width = max(max(v.co.x for v in o.data.vertices) - min(v.co.x for v in o.data.vertices) for o in objs)
    report.append(f"{name}: {tris} tris")
    for o in objs:
        o.name = f"{name}_{o.name}"  # avoid clashes in the lineup scene
        o.location.x += x + width / 2
    x += width + 2

# preview: orthographic camera looking at the whole lineup
bpy.ops.object.camera_add(location=(x / 2, -40, 18), rotation=(math.radians(70), 0, 0))
cam = last()
cam.data.type = "ORTHO"
cam.data.ortho_scale = x + 4
scene = bpy.context.scene
scene.camera = cam
scene.render.engine = "BLENDER_WORKBENCH"
scene.display.shading.color_type = "MATERIAL"
scene.display.shading.light = "STUDIO"
scene.display.shading.show_cavity = True
scene.render.resolution_x, scene.render.resolution_y = 1600, 500
scene.render.film_transparent = True
scene.render.filepath = PREVIEW
bpy.ops.render.render(write_still=True)
print("PROPS OK\n" + "\n".join(report))
