#!/usr/bin/env python3
"""JSON from tools/anim/convert.luau -> a looping KeyframeSequence .rbxmx that Open Cloud uploads as an
Animation (POST /assets/v1/assets, assetType "Animation", content type model/x-rbxm).

  python3 tools/anim/to_rbxmx.py clip.json out.rbxmx [--priority Movement|Idle|Action]
  python3 tools/anim/to_rbxmx.py --selftest
A dump from tools/anim/dump.luau ("raw": true) is written back verbatim instead.

Pose tree is plain R15, the skeleton tools/gen3d/rig.py gives every monster.
"""
import json, sys
from xml.sax.saxutils import escape

TREE = {  # parent -> children
    "HumanoidRootPart": ["LowerTorso"],
    "LowerTorso": ["UpperTorso", "LeftUpperLeg", "RightUpperLeg"],
    "UpperTorso": ["Head", "LeftUpperArm", "RightUpperArm"],
    "LeftUpperArm": ["LeftLowerArm"], "LeftLowerArm": ["LeftHand"],
    "RightUpperArm": ["RightLowerArm"], "RightLowerArm": ["RightHand"],
    "LeftUpperLeg": ["LeftLowerLeg"], "LeftLowerLeg": ["LeftFoot"],
    "RightUpperLeg": ["RightLowerLeg"], "RightLowerLeg": ["RightFoot"],
}
PRIORITY = {"Idle": 0, "Movement": 1, "Action": 2, "Core": 1000}


def quat_to_matrix(x, y, z, w):
    n = (x * x + y * y + z * z + w * w) ** 0.5 or 1
    x, y, z, w = x / n, y / n, z / n, w / n
    return [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w),
            2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w),
            2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]


def cframe(px, py, pz, qx, qy, qz, qw):
    m = quat_to_matrix(qx, qy, qz, qw)
    names = ["R00", "R01", "R02", "R10", "R11", "R12", "R20", "R21", "R22"]
    rot = "".join(f"<{k}>{v:.6f}</{k}>" for k, v in zip(names, m))
    return f'<CoordinateFrame name="CFrame"><X>{px}</X><Y>{py}</Y><Z>{pz}</Z>{rot}</CoordinateFrame>'


def pose(name, poses, indent):
    pad = " " * indent
    kids = "".join(pose(c, poses, indent + 1) for c in TREE.get(name, []))
    v = poses.get(name, [0, 0, 0, 0, 0, 0, 1])
    cf = cframe(*([0, 0, 0] + v if len(v) == 4 else v))  # rotation-only rows have no position
    return (f'{pad}<Item class="Pose"><Properties><string name="Name">{escape(name)}</string>{cf}'
            f'<token name="EasingDirection">0</token><token name="EasingStyle">0</token>'
            f'<float name="Weight">1</float></Properties>\n{kids}{pad}</Item>\n')


def build(clip, priority="Movement"):
    fps, bones = clip["fps"], clip["bones"]
    frames = clip["frames"] + [clip["frames"][0]]  # close the loop: last key = first pose
    keys = []
    for i, row in enumerate(frames):
        poses = dict(zip(bones, row))
        keys.append(f'<Item class="Keyframe"><Properties><string name="Name">Keyframe</string>'
                    f'<float name="Time">{i / fps:.5f}</float></Properties>\n'
                    f'{pose("HumanoidRootPart", poses, 1)}</Item>\n')
    return ('<roblox xmlns:xmime="http://www.w3.org/2005/05/xmlmime" version="4">\n'
            '<Item class="KeyframeSequence"><Properties>'
            f'<string name="Name">{escape(clip["name"])}</string><bool name="Loop">true</bool>'
            f'<token name="Priority">{PRIORITY[priority]}</token></Properties>\n'
            + "".join(keys) + "</Item>\n</roblox>\n")


def build_raw(clip):
    """Verbatim copy of a dumped KeyframeSequence (tools/anim/dump.luau): same poses, CFrames, weights (and
    easing, when a pose row carries it: [name, cf, kids, weight, style, direction])."""
    names = ["X", "Y", "Z", "R00", "R01", "R02", "R10", "R11", "R12", "R20", "R21", "R22"]

    def pose_raw(p, indent):
        name, cf, kids, weight = p[:4]
        style, direction = (p[4], p[5]) if len(p) > 5 else (0, 0)  # PoseEasingStyle / Direction values
        pad = " " * indent
        c = "".join(f"<{k}>{v}</{k}>" for k, v in zip(names, cf))
        inner = "".join(pose_raw(k, indent + 1) for k in kids)
        return (f'{pad}<Item class="Pose"><Properties><string name="Name">{escape(name)}</string>'
                f'<CoordinateFrame name="CFrame">{c}</CoordinateFrame><token name="EasingDirection">{direction}</token>'
                f'<token name="EasingStyle">{style}</token><float name="Weight">{weight}</float></Properties>\n{inner}{pad}</Item>\n')

    keys = "".join(f'<Item class="Keyframe"><Properties><string name="Name">Keyframe</string>'
                   f'<float name="Time">{t}</float></Properties>\n' + "".join(pose_raw(p, 1) for p in roots) + "</Item>\n"
                   for t, roots in clip["keys"])
    return ('<roblox xmlns:xmime="http://www.w3.org/2005/05/xmlmime" version="4">\n'
            '<Item class="KeyframeSequence"><Properties>'
            f'<string name="Name">{escape(clip["name"])}</string><bool name="Loop">{str(clip["loop"]).lower()}</bool>'
            f'<token name="Priority">{clip["priority"]}</token></Properties>\n' + keys + "</Item>\n</roblox>\n")


def selftest():
    clip = {"name": "t", "fps": 30, "bones": ["LowerTorso", "Head"],
            "frames": [[[0, 0.1, 0, 0, 0, 0, 1], [0, 0.7071, 0, 0.7071]]]}
    x = build(clip)
    assert x.count('class="Keyframe"') == 2, "loop must close with a copy of the first key"
    assert x.count('class="Pose"') == 2 * 16, "every key carries the full R15 tree (root + 15 bones)"
    assert "<R02>1.000000</R02>" in x and "<R20>-1.000000</R20>" in x, "90 deg turn about Y"
    print("selftest ok")


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        selftest()
        sys.exit()
    src, dst = sys.argv[1], sys.argv[2]
    pri = sys.argv[sys.argv.index("--priority") + 1] if "--priority" in sys.argv else "Movement"
    clip = json.load(open(src))
    if clip.get("raw"):
        open(dst, "w").write(build_raw(clip))
        print(f"{dst}: verbatim copy, {len(clip['keys'])} keys")
        sys.exit()
    open(dst, "w").write(build(clip, pri))
    print(f"{dst}: {len(clip['frames'])} frames at {clip['fps']} fps, loop seam {clip.get('seam')} deg")
