"""Render a packed UV atlas to a PNG using Pillow (zero matplotlib dependency)."""
from __future__ import annotations

import colorsys
import numpy as np
from PIL import Image, ImageDraw


def _chart_colors_rgb(n: int) -> list[tuple[int, int, int]]:
    rng = np.random.default_rng(7)
    cols = []
    for i in range(max(1, n)):
        h = (i * 0.61803398875) % 1.0
        s = 0.45 + 0.2 * float(rng.random())
        v = 0.78 + 0.16 * float(rng.random())
        r, g, b = colorsys.hsv_to_rgb(h, s, v)
        cols.append((int(r * 255), int(g * 255), int(b * 255)))
    return cols


def render_uv(result, path, size=512, show_stats=True):
    uv = np.asarray(result.uv, dtype=np.float64)
    faces = np.asarray(result.faces, dtype=np.int64)
    fc = np.asarray(result.face_chart, dtype=np.int64)
    n_charts = int(fc.max()) + 1 if len(fc) else 1
    colors = _chart_colors_rgb(n_charts)

    img = Image.new("RGB", (size, size), (36, 38, 44))
    draw = ImageDraw.Draw(img)
    pad = int(size * 0.03)
    span = size - pad * 2
    draw.rectangle([pad, pad, pad + span, pad + span], outline=(110, 114, 128), width=1)

    for idx, f in enumerate(faces):
        pts = [
            (pad + float(uv[v, 0]) * span, pad + (1.0 - float(uv[v, 1])) * span)
            for v in f
        ]
        col = colors[int(fc[idx]) % len(colors)]
        draw.polygon(pts, fill=col, outline=(18, 20, 24))

    img.save(path, format="PNG")
    return path
