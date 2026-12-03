"""Experience art for Tower of Souls: the logo, the game icon and the thumbnails.

  uv run --no-project --with pillow python tools/art/brand.py icon=icon_7.png chase=chase_8.png ...

Renders art/brand/logo.html to art/brand/logo.png (transparent, headless Chrome: the title is real type, an
image model garbles letters), then frames the key art picked from assets/generated/art (tools/art/keyart.sh):
  art/brand/icon.png          512x512, the experience icon (key art only, no title: it's unreadable that small)
  art/brand/thumb_<name>.png  1920x1080, key art with the logo, for the experience page
"""
import os
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFilter, ImageEnhance

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, "assets/generated/art")
BRAND = os.path.join(ROOT, "art/brand")
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
# where the logo sits on each thumbnail: (centre x, centre y, width) as fractions of the frame
PLACE = {"chase": (0.2, 0.3, 0.36), "flight": (0.19, 0.22, 0.34), "shrine": (0.85, 0.2, 0.28)}  # in each picture's empty sky

picks = dict(a.split("=") for a in sys.argv[1:])
logo_path = os.path.join(BRAND, "logo.png")
subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--default-background-color=00000000",
	"--window-size=1600,900", "--virtual-time-budget=2000", f"--screenshot={logo_path}", "file://" + os.path.join(BRAND, "logo.html")],
	check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
logo = Image.open(logo_path).convert("RGBA")
logo = logo.crop(logo.getchannel("A").getbbox())


def finish(im):  # a touch of contrast and a dark vignette, the same on every piece
	im = ImageEnhance.Contrast(im.convert("RGB")).enhance(1.06).convert("RGBA")
	w, h = im.size
	v = Image.new("L", (w, h), 255)
	ImageDraw.Draw(v).ellipse((-w * 0.15, -h * 0.2, w * 1.15, h * 1.2), fill=0)
	shade = Image.new("RGBA", (w, h), (0, 0, 0, 0))
	shade.putalpha(v.filter(ImageFilter.GaussianBlur(min(w, h) * 0.12)).point(lambda a: int(a * 0.6)))
	im.alpha_composite(shade)
	return im


if "icon" in picks:
	art = Image.open(os.path.join(SRC, picks["icon"])).convert("RGBA").resize((512, 512), Image.LANCZOS)
	finish(art).convert("RGB").save(os.path.join(BRAND, "icon.png"))
	print("ok icon")
for name, (cx, cy, frac) in PLACE.items():
	if name not in picks:
		continue
	art = Image.open(os.path.join(SRC, picks[name])).convert("RGBA").resize((1920, 1080), Image.LANCZOS)
	art = art.filter(ImageFilter.UnsharpMask(radius=2, percent=60, threshold=3))
	art = finish(art)
	w = int(1920 * frac)
	mark = logo.resize((w, int(logo.height * w / logo.width)), Image.LANCZOS)
	x, y = int(1920 * cx - mark.width / 2), int(1080 * cy - mark.height / 2)
	glow = Image.new("RGBA", art.size)  # a dark pool behind the logo so it reads over any sky
	pool = Image.new("L", art.size)
	ImageDraw.Draw(pool).ellipse((x - 60, y - 40, x + mark.width + 60, y + mark.height + 40), fill=150)
	glow.putalpha(pool.filter(ImageFilter.GaussianBlur(70)))
	art.alpha_composite(glow)
	art.alpha_composite(mark, (x, y))
	art.convert("RGB").save(os.path.join(BRAND, f"thumb_{name}.png"))
	print("ok", name)
