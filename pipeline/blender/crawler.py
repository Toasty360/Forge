# Crawler monster, high-quality master. 1 Blender unit = 1 stud. Faces -Y, Z up.
# Run:  /Applications/Blender.app/Contents/MacOS/Blender -b -P blender/crawler.py
# Out:  art/crawler/crawler_master.blend, art/crawler/render_front.png, art/crawler/render_side.png
# Design: art/crawler/BRIEF.md. The game version is made from the .blend by blender/crawler_game.py.
#
# How it's built: a stick skeleton (Skin modifier) gives the limbs and torso; skull pieces, ribs, joint knobs,
# shoulder blades and hip bones are added as overlapping shapes; everything flesh is then fused into ONE surface
# with a voxel remesh (so it reads as sculpted skin, not parts stuck together), smoothed, and the eye sockets,
# nose and mouth are carved out with booleans. Teeth, claws, spikes and eyes stay separate (other materials).
# The skeleton object "CrawlerSkeleton" is kept (hidden) so the game script can build the rig from it.
import math
import os
import random

import bmesh
import bpy
from mathutils import Euler, Vector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "art", "crawler")
os.makedirs(OUT, exist_ok=True)
random.seed(11)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
VOXEL = 0.03


# ---------------------------------------------------------------- materials
def principled(name, color, rough=0.5, emit=None, strength=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Roughness"].default_value = rough
    if emit:
        b.inputs["Emission Color"].default_value = (*emit, 1)
        b.inputs["Emission Strength"].default_value = strength
    m.diffuse_color = (*color, 1)
    return m


def mottled(name, dark, light, rough, bump_strength, grime):
    """Mottled two-tone colour, darker in crevices (ambient occlusion), fine wrinkle bump + vein bump."""
    m = principled(name, light, rough=rough)
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    coord = nt.nodes.new("ShaderNodeTexCoord")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 4.5
    noise.inputs["Detail"].default_value = 10
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = (*dark, 1)
    ramp.color_ramp.elements[1].color = (*light, 1)
    ramp.color_ramp.elements[0].position = 0.36
    ramp.color_ramp.elements[1].position = 0.6
    nt.links.new(coord.outputs["Object"], noise.inputs["Vector"])
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    color_out = ramp.outputs["Color"]
    if grime:
        ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
        ao.inputs["Distance"].default_value = 0.35
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = 0.85
        nt.links.new(ramp.outputs["Color"], mix.inputs["A"])
        nt.links.new(ao.outputs["AO"], mix.inputs["B"])
        color_out = mix.outputs["Result"]
    nt.links.new(color_out, b.inputs["Base Color"])
    fine = nt.nodes.new("ShaderNodeTexNoise")
    fine.inputs["Scale"].default_value = 55
    fine.inputs["Detail"].default_value = 14
    nt.links.new(coord.outputs["Object"], fine.inputs["Vector"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = bump_strength
    nt.links.new(fine.outputs["Fac"], bump.inputs["Height"])
    if grime:
        vor = nt.nodes.new("ShaderNodeTexVoronoi")
        vor.feature = "DISTANCE_TO_EDGE"
        vor.inputs["Scale"].default_value = 7
        nt.links.new(coord.outputs["Object"], vor.inputs["Vector"])
        veins = nt.nodes.new("ShaderNodeBump")
        veins.inputs["Strength"].default_value = 0.3
        veins.inputs["Distance"].default_value = 0.02
        nt.links.new(vor.outputs["Distance"], veins.inputs["Height"])
        nt.links.new(veins.outputs["Normal"], bump.inputs["Normal"])
    nt.links.new(bump.outputs["Normal"], b.inputs["Normal"])
    return m


SKIN = mottled("Skin", (0.10, 0.095, 0.085), (0.40, 0.38, 0.33), 0.55, 0.5, True)  # ~#A9A59C bone grey
BONE = mottled("Bone", (0.20, 0.13, 0.05), (0.52, 0.42, 0.22), 0.4, 0.25, False)  # yellowed ivory
DARK = principled("Dark", (0.008, 0.006, 0.006), rough=0.95)
EYE = principled("Eye", (0.3, 0.0, 0.0), rough=0.2, emit=(1.0, 0.04, 0.01), strength=5)


def assign(o, mat):
    o.data.materials.clear()
    o.data.materials.append(mat)
    return o


def last():
    return bpy.context.object


def smooth(o):
    for p in o.data.polygons:
        p.use_smooth = True
    return o


def ellipsoid(center, radii, rot=(0, 0, 0), seg=24, rings=14):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=1, segments=seg, ring_count=rings, location=center, rotation=rot)
    o = last()
    o.scale = radii
    return o


def cone_between(a, b, r):
    bpy.ops.mesh.primitive_cone_add(vertices=8, radius1=r, radius2=0.0, depth=(b - a).length)
    o = last()
    o.location = (a + b) / 2
    o.rotation_mode = "QUATERNION"
    o.rotation_quaternion = Vector((0, 0, 1)).rotation_difference(b - a)
    return o


flesh = []  # fused into one remeshed skin surface
extras = []  # teeth, claws, spikes, eyes, dark interiors (separate materials)


def extra(o, mat, smooth_it=True):
    assign(o, mat)
    if smooth_it:
        smooth(o)
    extras.append(o)
    return o


# ---------------------------------------------------------------- skeleton (skin modifier graph)
P, E = {}, []


def pt(name, pos, r):
    P[name] = (Vector(pos), r if isinstance(r, tuple) else (r, r))


def chain(*names):
    for a, b in zip(names, names[1:]):
        E.append((a, b))


def mid(name, a, b, r, lift=(0, 0, 0)):
    pt(name, P[a][0].lerp(P[b][0], 0.5) + Vector(lift), r)


# torso: hips mid-height, hump over the shoulders, pinched waist, head hanging below the shoulders
pt("pelvis", (0, 1.7, 2.05), (0.42, 0.36))
pt("waist", (0, 0.85, 2.6), (0.3, 0.32))
pt("hump", (0, -0.3, 3.25), (0.6, 0.58))
pt("chest", (0, -0.95, 2.85), (0.68, 0.6))
pt("neck", (0, -1.55, 2.05), 0.2)
pt("headbase", (0, -2.05, 1.4), 0.22)
chain("pelvis", "waist", "hump", "chest", "neck", "headbase")

for s, tag in ((1, "L"), (-1, "R")):
    pt("shoulder" + tag, (s * 0.62, -0.6, 2.95), 0.3)
    pt("elbow" + tag, (s * 2.3, -0.45, 4.1), 0.16)
    pt("wrist" + tag, (s * 2.95, -2.6, 0.62), 0.1)
    pt("palm" + tag, (s * 3.1, -3.05, 0.25), 0.13)
    mid("upperarm" + tag, "shoulder" + tag, "elbow" + tag, 0.13)
    mid("forearm" + tag, "elbow" + tag, "wrist" + tag, 0.08)
    chain("hump", "shoulder" + tag, "upperarm" + tag, "elbow" + tag, "forearm" + tag, "wrist" + tag, "palm" + tag)
    for i, ang in enumerate((-60, -25, 10, 45)):  # fingers arch up at the knuckles, tips planted
        a = math.radians(ang)
        d = Vector((s * math.sin(a), -math.cos(a), 0))
        palm = P["palm" + tag][0]
        pt(f"f{i}a{tag}", palm + d * 0.45 + Vector((0, 0, 0.2)), 0.07)
        pt(f"f{i}m{tag}", palm + d * 0.95 + Vector((0, 0, 0.08)), 0.055)
        pt(f"f{i}t{tag}", palm + d * 1.3 + Vector((0, 0, -0.18)), 0.04)
        chain("palm" + tag, f"f{i}a{tag}", f"f{i}m{tag}", f"f{i}t{tag}")
    pt("hip" + tag, (s * 0.52, 1.85, 1.9), 0.34)
    pt("knee" + tag, (s * 1.85, 0.4, 0.8), 0.19)
    pt("ankle" + tag, (s * 2.0, 2.6, 0.55), 0.13)
    pt("foot" + tag, (s * 2.1, 3.2, 0.2), 0.11)
    mid("thigh" + tag, "hip" + tag, "knee" + tag, 0.21)
    mid("shin" + tag, "knee" + tag, "ankle" + tag, 0.09, (0, 0, 0.12))
    chain("pelvis", "hip" + tag, "thigh" + tag, "knee" + tag, "shin" + tag, "ankle" + tag, "foot" + tag)
    for i, ang in enumerate((-35, 0, 35)):
        a = math.radians(ang)
        d = Vector((s * math.sin(a), math.cos(a), 0))
        foot = P["foot" + tag][0]
        pt(f"t{i}a{tag}", foot + d * 0.35 + Vector((0, 0, 0.12)), 0.06)
        pt(f"t{i}m{tag}", foot + d * 0.7 + Vector((0, 0, 0.02)), 0.05)
        pt(f"t{i}t{tag}", foot + d * 0.95 + Vector((0, 0, -0.12)), 0.035)
        chain("foot" + tag, f"t{i}a{tag}", f"t{i}m{tag}", f"t{i}t{tag}")

names = list(P)
me = bpy.data.meshes.new("CrawlerSkeleton")
me.from_pydata([P[n][0] for n in names], [(names.index(a), names.index(b)) for a, b in E], [])
skeleton = bpy.data.objects.new("CrawlerSkeleton", me)
scene.collection.objects.link(skeleton)
skin_mod = skeleton.modifiers.new("Skin", "SKIN")
skin_mod.branch_smoothing = 0.6
for i, n in enumerate(names):
    sv = me.skin_vertices[0].data[i]
    sv.radius = P[n][1]
    sv.use_root = n == "pelvis"
skeleton.modifiers.new("Subdivision", "SUBSURF").levels = 1
dg = bpy.context.evaluated_depsgraph_get()
limbs = bpy.data.objects.new("Limbs", bpy.data.meshes.new_from_object(skeleton.evaluated_get(dg)))
scene.collection.objects.link(limbs)
flesh.append(limbs)
skeleton.hide_render = True
skeleton.hide_set(True)


def spine_point(t):
    keys = ["pelvis", "waist", "hump", "chest", "neck"]
    f = t * (len(keys) - 1)
    i = min(int(f), len(keys) - 2)
    u = f - i
    a, b = P[keys[i]], P[keys[i + 1]]
    return a[0].lerp(b[0], u), a[1][0] * (1 - u) + b[1][0] * u, a[1][1] * (1 - u) + b[1][1] * u


# ---------------------------------------------------------------- flesh details (fused into the skin)
for i in range(9):  # ribs: arcs just proud of the ribcage surface, sides only
    c, rx, rz = spine_point(0.42 + i * 0.038)
    bpy.ops.mesh.primitive_torus_add(major_radius=1, minor_radius=0.06, major_segments=32, minor_segments=8,
                                     location=c - Vector((0, 0, 0.05)), rotation=(math.pi / 2, 0, 0))
    rib = last()
    bm = bmesh.new()
    bm.from_mesh(rib.data)
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.co.y > 0.4 or v.co.y < -0.8], context="VERTS")
    bm.to_mesh(rib.data)
    bm.free()
    rib.scale = (rx * 1.0, rz * 0.98, 1)  # local Y is world Z after the tilt
    flesh.append(rib)

for s in (-1, 1):
    tag = "L" if s == 1 else "R"
    flesh.append(ellipsoid(P["pelvis"][0] + Vector((s * 0.36, 0.1, 0.22)), (0.15, 0.24, 0.12)))  # hip bones
    flesh.append(ellipsoid(P["hump"][0] + Vector((s * 0.36, -0.2, 0.32)), (0.26, 0.34, 0.09), rot=(0.25, s * 0.45, 0)))  # blades
    flesh.append(ellipsoid(P["elbow" + tag][0] + Vector((s * 0.05, 0.12, 0.1)), (0.17, 0.2, 0.15)))  # elbow knob
    flesh.append(ellipsoid(P["knee" + tag][0] + Vector((0, -0.1, 0.05)), (0.19, 0.2, 0.18)))  # knee knob
    flesh.append(ellipsoid(P["wrist" + tag][0], (0.12, 0.12, 0.12)))
    flesh.append(ellipsoid(P["ankle" + tag][0], (0.13, 0.13, 0.13)))

for i in range(15):  # angular vertebrae
    c, rx, rz = spine_point(0.03 + i * 0.062)
    k = random.uniform(0.85, 1.2)
    flesh.append(ellipsoid(c + Vector((0, 0, rz * 0.88)), (0.09 * k, 0.13 * k, 0.11 * k), seg=8, rings=5))

# ---------------------------------------------------------------- skull pieces (fused) + carve shapes
hc = Vector((0, -2.4, 1.05))
flesh.append(ellipsoid(hc + Vector((0, 0.12, 0.13)), (0.44, 0.62, 0.46)))  # cranium, long front-to-back
flesh.append(ellipsoid(hc + Vector((0, -0.42, 0.22)), (0.43, 0.15, 0.11)))  # brow ridge
for s in (-1, 1):
    flesh.append(ellipsoid(hc + Vector((s * 0.33, -0.28, -0.06)), (0.1, 0.24, 0.09)))  # cheekbones
flesh.append(ellipsoid(hc + Vector((0, -0.5, -0.14)), (0.27, 0.32, 0.19)))  # snout / upper jaw
# lower jaw: a long bony U hinged at the back of the mouth, hanging open
bpy.ops.mesh.primitive_torus_add(major_radius=0.26, minor_radius=0.085, major_segments=32, minor_segments=10)
jaw = last()
bm = bmesh.new()
bm.from_mesh(jaw.data)
bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.co.y > 0.02], context="VERTS")
for v in bm.verts:
    v.co.y *= 1.55
bm.to_mesh(jaw.data)
bm.free()
JAW_HINGE, JAW_OPEN = hc + Vector((0, -0.02, -0.3)), math.radians(38)
jaw.location, jaw.rotation_euler = JAW_HINGE, (JAW_OPEN, 0, 0)
flesh.append(jaw)

carve = []
for s in (-1, 1):
    carve.append(ellipsoid(hc + Vector((s * 0.19, -0.52, 0.05)), (0.13, 0.2, 0.16), rot=(0, s * 0.25, 0)))  # sockets
carve.append(ellipsoid(hc + Vector((0, -0.76, -0.08)), (0.055, 0.12, 0.08)))  # nose hole
carve.append(ellipsoid(hc + Vector((0, -0.58, -0.33)), (0.24, 0.3, 0.11)))  # mouth gap

# ---------------------------------------------------------------- fuse flesh into one sculpted surface
bpy.ops.object.select_all(action="DESELECT")
for o in flesh:
    o.select_set(True)
bpy.context.view_layer.objects.active = limbs
bpy.ops.object.convert(target="MESH")
bpy.ops.object.join()
body = bpy.context.object
body.name = body.data.name = "CrawlerBody"
rm = body.modifiers.new("Remesh", "REMESH")
rm.mode, rm.voxel_size, rm.adaptivity = "VOXEL", VOXEL, 0.0
sm = body.modifiers.new("Smooth", "SMOOTH")
sm.factor, sm.iterations = 0.6, 4
for c in carve:
    b = body.modifiers.new("Carve", "BOOLEAN")
    b.operation, b.object, b.solver = "DIFFERENCE", c, "EXACT"
bpy.ops.object.select_all(action="DESELECT")
body.select_set(True)
bpy.context.view_layer.objects.active = body
for m in list(body.modifiers):
    bpy.ops.object.modifier_apply(modifier=m.name)
for c in carve:
    bpy.data.objects.remove(c)
tex = bpy.data.textures.new("SkinLumps", "CLOUDS")
tex.noise_scale = 0.28
disp = body.modifiers.new("Displace", "DISPLACE")
disp.texture, disp.strength, disp.mid_level = tex, 0.04, 0.5
assign(body, SKIN)
smooth(body)

# ---------------------------------------------------------------- dark interiors, eyes
for s in (-1, 1):
    extra(ellipsoid(hc + Vector((s * 0.19, -0.4, 0.05)), (0.11, 0.12, 0.13)), DARK)  # deep socket void
    extra(ellipsoid(hc + Vector((s * 0.19, -0.5, 0.05)), (0.028, 0.028, 0.028), seg=12, rings=8), EYE)  # pinprick
extra(ellipsoid(hc + Vector((0, -0.66, -0.08)), (0.045, 0.09, 0.07)), DARK)
extra(ellipsoid(hc + Vector((0, -0.45, -0.34)), (0.22, 0.24, 0.1)), DARK)  # mouth void
for x, z, r in ((-0.08, 0.27, 0.045), (0.07, 0.29, 0.05), (0.0, 0.19, 0.035), (-0.17, 0.33, 0.035), (0.16, 0.32, 0.04)):
    extra(ellipsoid(hc + Vector((x, -0.55 + abs(x) * 0.3, z)), (r, r, r), seg=12, rings=8), EYE)  # brow cluster
glow = bpy.data.lights.new("FaceGlow", "POINT")
glow.energy, glow.color, glow.shadow_soft_size = 8, (1, 0.1, 0.05), 0.1
glow_o = bpy.data.objects.new("FaceGlow", glow)
scene.collection.objects.link(glow_o)
glow_o.location = hc + Vector((0, -1.0, 0.3))


# ---------------------------------------------------------------- teeth: uneven, curved, fangs, both jaws
def teeth(center, down, count, length, width, depth, frame=None):
    fangs = {1, count - 2}
    for i in range(count):
        a = math.radians(12 + 156 * i / (count - 1)) + random.uniform(-0.07, 0.07)
        base = center + Vector((width * math.cos(a), -depth * math.sin(a), 0))
        l = length * (2.6 if i in fangs else random.uniform(0.5, 1.3))
        r = 0.05 if i in fangs else 0.03
        sign = -1 if down else 1
        tip = base + Vector((random.uniform(-0.04, 0.04), -0.06 * random.random(), sign * l))
        if frame:
            base, tip = frame @ base, frame @ tip
        extra(cone_between(base, tip, r), BONE, False)


teeth(hc + Vector((0, -0.44, -0.24)), True, 13, 0.2, 0.24, 0.32)
jaw_mat = Euler((JAW_OPEN, 0, 0)).to_matrix().to_4x4()
jaw_mat.translation = JAW_HINGE
teeth(Vector((0, -0.4, 0.06)), False, 12, 0.17, 0.24, 0.36, frame=jaw_mat)  # in the jaw's hinged frame

# ---------------------------------------------------------------- spikes, joint spurs, claws
for i in range(9):
    c, rx, rz = spine_point(0.1 + i * 0.07)
    length = 0.25 + 0.5 * math.sin(i / 8 * math.pi) * random.uniform(0.8, 1.15)  # tallest at the hump
    base = c + Vector((0, 0.05, rz * 0.85))
    tip = base + Vector((random.uniform(-0.06, 0.06), length * 0.45, length))
    extra(cone_between(base, tip, 0.07), BONE)
for s, tag in ((1, "L"), (-1, "R")):
    e = P["elbow" + tag][0]
    extra(cone_between(e + Vector((0, 0.15, 0.1)), e + Vector((s * 0.1, 0.65, 0.45)), 0.07), BONE)  # elbow spur
    a = P["ankle" + tag][0]
    extra(cone_between(a + Vector((0, 0.1, 0.05)), a + Vector((0, 0.55, 0.2)), 0.06), BONE)  # heel spur
for name, (pos, _) in P.items():
    if len(name) == 4 and name[0] in "ft" and name[2] == "t":
        d = pos - P[name[:2] + "m" + name[3:]][0]
        d = Vector((d.x, d.y, 0)).normalized()
        base = pos
        for length, droop, rad in ((0.22, -0.02, 0.055), (0.22, 0.2, 0.035)):  # two segments: hooks down
            tip = base + d * length + Vector((0, 0, -droop))
            extra(cone_between(base, tip, rad), BONE, False)
            base = tip

for o in extras:
    o.parent = body
glow_o.parent = body

# ---------------------------------------------------------------- render
prefs = bpy.context.preferences.addons["cycles"].preferences
prefs.compute_device_type = "METAL"
prefs.get_devices()
for d in prefs.devices:
    d.use = True
scene.render.engine = "CYCLES"
scene.cycles.device = "GPU"
scene.cycles.samples = 160
scene.cycles.use_denoising = True
scene.render.resolution_x, scene.render.resolution_y = 1600, 1000
scene.view_settings.view_transform = "AgX"
for look in ("AgX - Medium High Contrast", "Medium High Contrast"):
    try:
        scene.view_settings.look = look
        break
    except TypeError:
        pass

world = bpy.data.worlds.new("World")
scene.world = world
world.use_nodes = True
world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.01, 0.01, 0.013, 1)
bpy.ops.mesh.primitive_plane_add(size=60, location=(0, 0, 0))
assign(last(), principled("Floor", (0.025, 0.024, 0.026), rough=0.85))


def light(name, loc, energy, color, size, target=Vector((0, -0.8, 1.6))):
    data = bpy.data.lights.new(name, "AREA")
    data.energy, data.color, data.size = energy, color, size
    o = bpy.data.objects.new(name, data)
    scene.collection.objects.link(o)
    o.location = loc
    o.rotation_mode = "QUATERNION"
    o.rotation_quaternion = Vector((0, 0, -1)).rotation_difference(target - Vector(loc))


light("Key", (-5, -6, 8), 1700, (1.0, 0.97, 0.93), 3)
light("ColdRim", (-2, 7, 5), 2000, (0.6, 0.72, 1.0), 3)
light("Fill", (7, -2, 2), 150, (0.7, 0.75, 0.85), 5)

target = bpy.data.objects.new("Target", None)
scene.collection.objects.link(target)
target.location = (0, -0.8, 1.6)
cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam"))
scene.collection.objects.link(cam)
cam.data.lens = 42
cam.constraints.new("TRACK_TO").target = target
scene.camera = cam
for view, loc in (("front", (5.5, -10.5, 2.6)), ("side", (12.0, -1.0, 2.2))):
    cam.location = loc
    scene.render.filepath = os.path.join(OUT, f"render_{view}.png")
    bpy.ops.render.render(write_still=True)

bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, "crawler_master.blend"))
print(f"CRAWLER OK: body {len(body.data.polygons)} faces")
