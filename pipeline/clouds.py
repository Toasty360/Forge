#!/usr/bin/env python3
"""Tileable cloud texture for the cloud deck round the tower (client/Weather.client.luau).

  uv run --with numpy --with pillow python3 tools/clouds.py art/clouds.png

Spectral synthesis: white noise shaped to a 1/f^3.5 spectrum is periodic by construction, so the tile repeats
with no seams. Then a soft threshold turns it into billows with gaps (alpha), brighter where thicker.
"""
import sys
import numpy as np
from PIL import Image

N = 512
rng = np.random.default_rng(29)
fx = np.fft.fftfreq(N)[:, None]
fy = np.fft.fftfreq(N)[None, :]
f = np.sqrt(fx * fx + fy * fy)
f[0, 0] = 1
spectrum = np.fft.fft2(rng.standard_normal((N, N))) / f ** 1.75  # amplitude ~ f^-1.75 -> power ~ f^-3.5: soft billows, little grain
spectrum[f < 2 / N] = 0  # no blobs bigger than half the tile: keeps the repeat from showing
n = np.real(np.fft.ifft2(spectrum))
n = (n - n.min()) / (n.max() - n.min())


def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


alpha = smooth(0.3, 0.72, n)
shade = 0.7 + 0.3 * smooth(0.45, 0.9, n)
rgba = np.dstack([shade, shade, shade * 1.04, alpha])
img = Image.fromarray((np.clip(rgba, 0, 1) * 255).astype(np.uint8), "RGBA")

if __name__ == "__main__":
    a = np.asarray(img)[..., 3].astype(int)
    seam = np.abs(a[:, -1] - a[:, 0]).mean()  # neighbouring columns across the wrap
    inner = np.abs(np.diff(a, axis=1)).mean()  # any other neighbouring columns
    assert seam < inner * 1.5, f"tile seam {seam:.1f} vs {inner:.1f} inside: not periodic"
    img.save(sys.argv[1] if len(sys.argv) > 1 else "clouds.png")
    print(f"saved, cover {alpha.mean():.2f}, seam {seam:.2f} (inside {inner:.2f})")
