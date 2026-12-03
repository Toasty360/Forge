#!/usr/bin/env python3
"""Image -> Roblox-ready mesh with Hunyuan3D (MLX, local).

  python3 tools/gen3d/gen3d.py art/refs/thing.png --name thing --height 8 [--paint]
  python3 tools/gen3d/gen3d.py --prompt "a cracked gravestone" --name grave --height 5

Steps: (--prompt: Z-Image Turbo via mflux makes the picture) -> cut out background (macOS Vision) -> hy3d shape -> Blender decimate
-> (optional) hy3d paint PBR -> Blender scale/pivot/export FBX + preview strip.
Output: assets/generated/<name>/<name>.fbx (+ preview.png, cut.png, shape.glb).
Import the FBX in Studio (3D Importer), 1 unit = 1 stud, pivot at the feet.
"""
import argparse
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get("ROBLOX_PROJECT_ROOT") or os.path.dirname(os.path.dirname(HERE))
HY3D = os.environ.get("HY3D_HOME", os.path.expanduser("~/Desktop/Projects/Hunyuan3D-Swift"))
BLENDER = os.environ.get("BLENDER", "/Applications/Blender.app/Contents/MacOS/Blender")
CUTOUT = os.path.join(HERE, ".bin", "cutout")
MFLUX = os.environ.get("MFLUX", os.path.expanduser("~/.local/bin/mflux-generate-z-image-turbo"))
EDIT = os.path.expanduser("~/.local/bin/mflux-generate-flux2-edit")
# --apose: redraw any reference so limbs and hands are separate (fused hands come from hands touching the body/props)
APOSE = ("The same character, same art style, colors and texture, now standing upright in a symmetrical A-pose, "
         "full body front view: arms held straight out and down away from the body, both hands open with fingers "
         "spread apart, not touching anything, empty hands, legs straight and apart. Centered, whole body in frame, "
         "plain white background, no smoke, no particles, no props.")
# wrapped around --prompt so the picture suits image-to-3D: one object, whole, plain backdrop, 3/4 view
FRAME = ("{}, single object, three-quarter view, entire object in frame, centered, "
         "isolated on a plain white background, flat even diffuse studio lighting, "
         "no harsh shadows, matte PBR 3D game asset concept render")


def run(cmd, label):
	t = time.time()
	print(f"== {label}", flush=True)
	p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
	keep = [l for l in p.stdout.splitlines() if l.startswith(("FIT", "shape:", "[pipeline]", "error", "Error", "Traceback")) or "rror" in l]
	print("\n".join(keep[-6:]))
	if p.returncode:
		print(p.stdout[-3000:])
		sys.exit(f"{label} failed ({p.returncode})")
	print(f"   {time.time() - t:.0f}s", flush=True)


def main():
	ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
	ap.add_argument("image", nargs="?", help="input picture (or use --prompt)")
	ap.add_argument("--prompt", help="describe the object instead of giving an image")
	ap.add_argument("--name", help="output name (default: image file name)")
	ap.add_argument("--height", type=float, default=8, help="model height in studs (default 8)")
	ap.add_argument("--tris", type=int, default=5000, help="triangle budget (Roblox max 20000; default 5000)")
	ap.add_argument("--paint", action="store_true", help="also bake PBR texture (~1.5 min)")
	ap.add_argument("--hq", action="store_true", help="paint at full quality: 15 steps, 512 views, upscaler (~6 min, 27 GB)")
	ap.add_argument("--tex", type=int, default=2048, help="paint bake resolution (default 2048)")
	ap.add_argument("--texsize", type=int, default=1024, help="texture size in the FBX (Roblox max 1024; default 1024)")
	ap.add_argument("--steps", type=int, default=8, help="shape denoise steps (turbo model; default 8)")
	ap.add_argument("--octree", type=int, default=384, help="shape grid resolution (default 384)")
	ap.add_argument("--seed", type=int, help="seed for the picture and the shape; change it for a different take")
	ap.add_argument("--apose", action="store_true", help="first redraw the picture as a clean A-pose (FLUX.2 klein 4B, 5 GB RAM): free hands, nothing touching, riggable")
	ap.add_argument("--no-cutout", action="store_true", help="image already has a transparent background")
	ap.add_argument("--cutout", default="isnet-general-use", help="rembg model for background removal (default isnet-general-use: keeps thin props like chains; 'vision' = macOS Vision)")
	a = ap.parse_args()
	if not (a.image or a.prompt):
		ap.error("give an image or --prompt")
	if a.tris > 20000:
		sys.exit("Roblox meshes are capped at 20000 triangles")

	name = a.name or (os.path.splitext(os.path.basename(a.image))[0] if a.image else "prop")
	out = os.path.join(ROOT, "assets", "generated", name)
	os.makedirs(out, exist_ok=True)
	f = lambda n: os.path.join(out, n)
	t0 = time.time()

	if a.prompt:
		cmd = [MFLUX, "--model", "mflux-community/z-image-turbo-mflux-q4", "--base-model", "z-image-turbo", "--steps", "9", "--width", "1024", "--height", "1024",
		       "--prompt", FRAME.format(a.prompt), "--output", f("prompt.png")]
		if a.seed is not None:
			cmd += ["--seed", str(a.seed)]
		run(cmd, "picture (Z-Image Turbo)")
	img = os.path.abspath(a.image) if a.image else f("prompt.png")
	if a.apose:
		cmd = [EDIT, "-m", "flux2-klein-4b", "-q", "8", "--steps", "4", "--width", "1024", "--height", "1024",
		       "--image-paths", img, "--prompt", APOSE, "--output", f("apose.png")]
		if a.seed is not None:
			cmd += ["--seed", str(a.seed)]
		run(cmd, "A-pose redraw (FLUX.2 klein 4B)")
		img = f("apose.png")
	if not a.no_cutout and a.cutout != "vision":
		run(["uvx", "--from", "rembg[cpu,cli]", "rembg", "i", "-m", a.cutout, img, f("cut.png")], f"cut out background (rembg {a.cutout})")
		img = f("cut.png")
	elif not a.no_cutout:
		src = os.path.join(HERE, "cutout.swift")
		if not os.path.exists(CUTOUT) or os.path.getmtime(CUTOUT) < os.path.getmtime(src):
			os.makedirs(os.path.dirname(CUTOUT), exist_ok=True)
			run(["swiftc", "-O", src, "-o", CUTOUT], "compile cutout")
		run([CUTOUT, img, f("cut.png")], "cut out background")
		img = f("cut.png")

	shape = [os.path.join(HY3D, ".build/release/hy3d"), "shape", img, "-o", f("shape.glb"),
	         "--weights", os.path.join(HY3D, "weights/shape-large")]
	for k in ("steps", "octree", "seed"):
		if getattr(a, k) is not None:
			shape += [f"--{k}", str(getattr(a, k))]
	run(shape, "shape (Hunyuan3D MLX)")

	fit = [BLENDER, "-b", "-P", os.path.join(HERE, "fit.py"), "--"]
	mesh = f("shape.glb")
	bake_args = []
	if a.paint:
		run(fit + [mesh, f("low.glb"), "--tris", str(a.tris)], "decimate")
		run([os.path.join(HY3D, ".build/release/hy3d"), "paint", f("low.glb"), img, "-o", f("paint.glb"),
		     "--weights", os.path.join(HY3D, "weights/paint-root"), "--model", "pbr", "--tex", str(a.tex)]
		    + ([] if a.hq else ["--steps", "12", "--res", "512", "--no-superres"]), "paint (PBR)")
		mesh = f("paint.glb")
		bake_args = ["--bake-from", f("shape.glb")]

	out_mesh = f(name + ".glb")
	run(fit + [mesh, out_mesh, "--tris", str(a.tris), "--height", str(a.height), "--texsize", str(a.texsize),
	           "--preview", f("preview.png")] + bake_args, "fit for Roblox")
	print(f"done in {time.time() - t0:.0f}s -> {out_mesh}\npreview: {f('preview.png')}")


if __name__ == "__main__":
	main()
