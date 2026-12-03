"""Frames the item art into the two icon sets, all with one look.

  uv run --no-project --with pillow python tools/art/compose.py

For each item in ITEMS it takes its picked source (assets/generated/art/<file>), cuts the background out
(rembg, cached as <file>_cut.png) unless the source already has transparency (the Blender wing renders), and
writes:
  art/icons/<name>.png   512x512, transparent: the object with a soft glow in its colour and a thin dark
                         edge, for the in-game shop cards and buttons (uploaded as images; ids in Items.ICON)
  art/store/<name>.png   512x512, opaque: the same on the game's night backdrop (indigo, a ring, the glow),
                         for the Creator Dashboard (developer products) and the Roblox store page
"""
import os
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, "assets/generated/art")
ICONS = os.path.join(ROOT, "art/icons")
STORE = os.path.join(ROOT, "art/store")
S = 512

# name: (source file, accent colour, badge text or None)
ITEMS = {
	"crow_wings": ("wings_crow.png", (150, 110, 255), None),
	"angel_wings": ("wings_angel.png", (120, 190, 255), None),
	"hellfire_wings": ("wings_hellfire.png", (255, 120, 40), None),
	"slap": ("slap_101.png", (255, 70, 70), None),
	"ward": ("ward_101_1.png", (255, 90, 60), None),
	"flare": ("flare_101.png", (255, 60, 110), None),
	"souls": ("souls_101.png", (80, 220, 255), None),
	"souls_small": ("souls_small_101.png", (80, 220, 255), None),
	"souls_big": ("souls_big_101.png", (80, 220, 255), None),
	"double_souls": ("double_101.png", (80, 220, 255), "2x"),
	"revive": ("revive_202.png", (255, 200, 90), None),
}
PICK = dict(a.split("=") for a in sys.argv[1:])  # name=file overrides, e.g. slap=slap_202.png


def cutout(path):
	im = Image.open(path).convert("RGBA")
	if im.getextrema()[3][0] < 250:  # already transparent
		return im
	cut = path[:-4] + "_cut.png"
	if not os.path.exists(cut):
		subprocess.run(["uvx", "--from", "rembg[cpu,cli]", "rembg", "i", "-m", "isnet-general-use", path, cut], check=True,
			stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
	return Image.open(cut).convert("RGBA")


def mass(im):
	"""Where the eye puts an object's middle: the centre of its light-weighted opacity (a flame's thin tips
	stretch its box, but the bright bulb is what you look at)."""
	small = im.resize((128, 128 * im.height // im.width or 1))
	a, l = small.getchannel("A").load(), small.convert("L").load()
	sx = sy = total = 0
	for y in range(small.height):
		for x in range(small.width):
			w = a[x, y] * (40 + l[x, y])
			sx, sy, total = sx + w * x, sy + w * y, total + w
	return (sx / total + 0.5) * im.width / small.width, (sy / total + 0.5) * im.height / small.height


def fit(im, box):
	"""The object cropped to what's visible, scaled to fit a box x box square, its mass on the middle (as far
	as the square allows)."""
	alpha = im.getchannel("A").point(lambda a: 255 if a > 24 else 0)
	im = im.crop(alpha.getbbox())
	k = box / max(im.size)
	im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)
	mx, my = mass(im)
	x = min(max(round(S / 2 - mx), 0), S - im.width)
	y = min(max(round(S / 2 - my), 0), S - im.height)
	out = Image.new("RGBA", (S, S))
	out.paste(im, (x, y))
	return out


def tinted(alpha, color, opacity):
	layer = Image.new("RGBA", (S, S), color + (0,))
	layer.putalpha(alpha.point(lambda a: int(a * opacity)))
	return layer


def glow(obj, color, radius, opacity):
	return tinted(obj.getchannel("A").filter(ImageFilter.GaussianBlur(radius)), color, opacity)


def edge(obj):  # a thin dark line round the object, so it reads on light cards too
	a = obj.getchannel("A").filter(ImageFilter.MaxFilter(5))
	return tinted(a, (8, 8, 14), 0.85)


def badge(img, text, color):
	font = ImageFont.truetype("/System/Library/Fonts/Avenir Next Condensed.ttc", 150, index=8)  # Heavy
	d = ImageDraw.Draw(img)
	x, y = S - 40, S - 34
	d.text((x, y), text, font=font, anchor="rs", fill=(255, 255, 255), stroke_width=12, stroke_fill=(10, 12, 24))
	sheen = Image.new("RGBA", (S, S))
	ImageDraw.Draw(sheen).text((x, y), text, font=font, anchor="rs", fill=color)
	img.alpha_composite(glow(sheen, color, 10, 0.6))


def backdrop(color):
	bg = Image.new("RGBA", (S, S))
	px = bg.load()
	for y in range(S):  # indigo night, darker at the bottom
		t = y / S
		c = tuple(int(a + (b - a) * t) for a, b in zip((22, 26, 48), (7, 8, 14)))
		for x in range(S):
			px[x, y] = c + (255,)
	halo = Image.new("L", (S, S))
	ImageDraw.Draw(halo).ellipse((S * 0.14, S * 0.14, S * 0.86, S * 0.86), fill=255)
	bg.alpha_composite(tinted(halo.filter(ImageFilter.GaussianBlur(70)), color, 0.42))
	ring = Image.new("L", (S, S))
	ImageDraw.Draw(ring).ellipse((S * 0.08, S * 0.08, S * 0.92, S * 0.92), outline=255, width=3)
	bg.alpha_composite(tinted(ring.filter(ImageFilter.GaussianBlur(0.8)), color, 0.35))
	vignette = Image.new("L", (S, S), 255)
	ImageDraw.Draw(vignette).ellipse((-S * 0.2, -S * 0.2, S * 1.2, S * 1.2), fill=0)
	bg.alpha_composite(tinted(vignette.filter(ImageFilter.GaussianBlur(60)), (0, 0, 0), 0.7))
	noise = Image.effect_noise((S, S), 40).convert("L")  # a little film grain
	bg.alpha_composite(Image.merge("RGBA", [noise, noise, noise, Image.new("L", (S, S), 12)]))
	return bg


os.makedirs(STORE, exist_ok=True)
for name, (file, color, text) in ITEMS.items():
	path = os.path.join(SRC, PICK.get(name, file))
	if not os.path.exists(path):
		print("skip", name, "(no", os.path.basename(path) + ")")
		continue
	obj = fit(cutout(path), 430)
	icon = Image.new("RGBA", (S, S))
	icon.alpha_composite(glow(obj, color, 18, 0.75))
	icon.alpha_composite(edge(obj))
	icon.alpha_composite(obj)
	if text:
		badge(icon, text, color)
	icon.save(os.path.join(ICONS, name + ".png"))
	store = backdrop(color)
	store.alpha_composite(fit(icon, 420))  # inside the ring
	store.convert("RGB").save(os.path.join(STORE, name + ".png"))
	print("ok", name)
