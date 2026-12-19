"""
Prepare a portrait image for clean ASCII conversion:
  1. remove the background (rembg) so the subject is isolated
  2. bilateral-smooth away wall/paper/skin texture while keeping facial
     features and edges sharp
  3. stretch tones over the subject so midtones stay readable and darks stay dark
  4. darken fine dark-on-light ridges (difference-of-gaussians) -- eyes, brows,
     mouth, and collar lines stay crisp at ASCII resolution
  5. composite onto white and crop square around the subject

Output: source-prepped.png (grayscale), consumed by make_ascii_svg.py.

    python scripts/prep_photo.py [input.png] [output.png]
"""
import os
import sys

import cv2
import numpy as np
from PIL import Image
from rembg import new_session, remove

HERE = os.path.dirname(os.path.abspath(__file__))
INP = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "..", "source-photo.png")
OUT = sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, "..", "source-prepped.png")

LINE_WEIGHT = float(os.environ.get("LINE_WEIGHT", "0.85"))
SMOOTH_PASSES = int(os.environ.get("SMOOTH_PASSES", "1"))
TONE_LO = float(os.environ.get("TONE_LO", "1"))
TONE_HI = float(os.environ.get("TONE_HI", "98"))
CROP_H = int(os.environ.get("CROP_H", "185"))
FADE_BOTTOM = int(os.environ.get("FADE_BOTTOM", "26"))
REMBG_MODEL = os.environ.get("REMBG_MODEL", "")

# 1. cut out the subject
session = new_session(REMBG_MODEL) if REMBG_MODEL else None
cut = remove(Image.open(INP).convert("RGBA"), session=session, post_process_mask=True)
rgb = np.array(cut.convert("RGB"))
alpha = np.array(cut.split()[-1])                 # 0 = background
gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)

# 2. smooth texture, keep edges
smooth = gray
for _ in range(SMOOTH_PASSES):
    smooth = cv2.bilateralFilter(smooth, 5, 25, 5)

# 3. tone stretch over the subject only
fg = smooth[alpha > 128]
if fg.size == 0:
    raise RuntimeError("background removal left an empty foreground mask")
lo, hi = np.percentile(fg, [TONE_LO, TONE_HI])
tone = np.clip((smooth.astype(np.float32) - lo) / max(float(hi - lo), 1.0), 0, 1)

# 4. dark-on-light ridges -> darken
fine = cv2.GaussianBlur(smooth, (0, 0), 1.0).astype(np.float32)
coarse = cv2.GaussianBlur(smooth, (0, 0), 5.0).astype(np.float32)
lines = np.clip((coarse - fine) / 30.0, 0, 1)
out = np.clip(tone - LINE_WEIGHT * lines, 0, 1) * 255

# 5. paste onto white (feathered a hair to avoid a halo), square crop
mask = cv2.GaussianBlur(alpha.astype(np.float32) / 255.0, (0, 0), 0.8)
out = out * mask + 255.0 * (1.0 - mask)

ys, xs = np.where(alpha > 20)
if CROP_H > 0:
    head_top = ys.min()
    y0 = max(0, head_top - 16)
    side = CROP_H
    head_xs = np.where(alpha[head_top:head_top + 100, :] > 128)[1]
    cx = int(np.median(head_xs)) if head_xs.size else (xs.min() + xs.max()) // 2
    x0 = cx - side // 2
else:
    side = max(xs.max() - xs.min(), ys.max() - ys.min()) + 60
    cx, cy = (xs.min() + xs.max()) // 2, (ys.min() + ys.max()) // 2
    x0, y0 = cx - side // 2, cy - side // 2
canvas = np.full((side, side), 255, np.uint8)
sx0, sy0 = max(x0, 0), max(y0, 0)
sx1, sy1 = min(x0 + side, out.shape[1]), min(y0 + side, out.shape[0])
canvas[sy0 - y0:sy1 - y0, sx0 - x0:sx1 - x0] = out[sy0:sy1, sx0:sx1].astype(np.uint8)
if FADE_BOTTOM > 0 and CROP_H > 0:
    fade_n = min(FADE_BOTTOM, side)
    fade = np.linspace(1.0, 0.0, fade_n)[:, None]
    canvas[-fade_n:, :] = (canvas[-fade_n:, :] * fade + 255.0 * (1.0 - fade)).astype(np.uint8)

Image.fromarray(canvas, mode="L").save(OUT)
print("wrote", OUT, canvas.shape)
