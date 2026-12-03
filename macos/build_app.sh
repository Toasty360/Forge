#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP_NAME="Roblox Forge"
APP_BUNDLE="${ROOT}/build/${APP_NAME}.app"
CONTENTS="${APP_BUNDLE}/Contents"
MACOS="${CONTENTS}/MacOS"
RESOURCES="${CONTENTS}/Resources"

echo "==> Building Web UI single-file bundle..."
(cd "${ROOT}/web" && npm run build)

echo "==> Creating macOS .app bundle structure..."
rm -rf "${APP_BUNDLE}"
mkdir -p "${MACOS}" "${RESOURCES}"
cp "${ROOT}/macos/Info.plist" "${CONTENTS}/Info.plist"
/usr/libexec/PlistBuddy -c "Add :ForgeRepoRoot string ${ROOT}" "${CONTENTS}/Info.plist" 2>/dev/null || \
  /usr/libexec/PlistBuddy -c "Set :ForgeRepoRoot ${ROOT}" "${CONTENTS}/Info.plist"

echo "==> Generating AppIcon.icns..."
ICONSET="${ROOT}/build/AppIcon.iconset"
rm -rf "${ICONSET}"
mkdir -p "${ICONSET}"
ICONSET="${ICONSET}" "${ROOT}/.venv/bin/python" - <<'PY'
import os
from PIL import Image, ImageDraw

size = 1024
img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
# Rounded dark obsidian plate
pad = 96
d.rounded_rectangle([pad, pad, size - pad, size - pad], radius=210, fill=(22, 24, 30, 255), outline=(245, 158, 11, 255), width=28)
# Isometric forge cube
cx, cy = size // 2, size // 2
r = 250
top = (cx, cy - r)
tr = (cx + int(r * 0.866), cy - r // 2)
br = (cx + int(r * 0.866), cy + r // 2)
bot = (cx, cy + r)
bl = (cx - int(r * 0.866), cy + r // 2)
tl = (cx - int(r * 0.866), cy - r // 2)
d.polygon([top, tr, br, bot, bl, tl], fill=(245, 158, 11, 44), outline=(245, 158, 11, 255), width=26)
for p in (top, tr, tl, bot):
    d.line([(cx, cy), p], fill=(245, 158, 11, 255), width=22)
d.ellipse([cx - 34, cy - 34, cx + 34, cy + 34], fill=(253, 230, 138, 255))
d.ellipse([tr[0] - 26, tr[1] - 26, tr[0] + 26, tr[1] + 26], fill=(56, 189, 248, 255))
d.ellipse([tl[0] - 26, tl[1] - 26, tl[0] + 26, tl[1] + 26], fill=(244, 114, 182, 255))

iconset = os.environ["ICONSET"]
for s in (16, 32, 128, 256, 512):
    img.resize((s, s), Image.Resampling.LANCZOS).save(f"{iconset}/icon_{s}x{s}.png")
    img.resize((s * 2, s * 2), Image.Resampling.LANCZOS).save(f"{iconset}/icon_{s}x{s}@2x.png")
PY
iconutil -c icns "${ICONSET}" -o "${RESOURCES}/AppIcon.icns"
rm -rf "${ICONSET}"

echo "==> Compiling native Swift macOS app..."
swiftc -O \
  -target arm64-apple-macos13.0 \
  -framework AppKit \
  -framework WebKit \
  -o "${MACOS}/RobloxForge" \
  "${ROOT}/macos/Sources/main.swift"

echo "==> Ad-hoc signing for local launch..."
codesign --force --deep --sign - "${APP_BUNDLE}"

echo "==> Done! App bundle ready at: ${APP_BUNDLE}"
