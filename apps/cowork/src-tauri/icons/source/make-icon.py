"""Builds rai-icon.png (the app icon master) from rai.png — B's artwork,
images/RAI.png converted WebP→PNG. Keeps only the round emblem (wordmark,
tagline and sparkle are replaced by the artwork's own paper tone), centred on a
824px macOS rounded plate inside a 1024 canvas. Regenerate the set with:
    ../../../../../.venv/bin/python make-icon.py && npx tauri icon source/rai-icon.png -o ..
"""
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
S = 2048/768
img = Image.open('rai.png').convert('RGB')
cx, cy, r = 386*S, 334*S - 8, 214*S       # optical centre (two visual reviews)
half = r / 0.74
box = tuple(int(round(v)) for v in (cx-half, cy-half, cx+half, cy+half))
a = np.asarray(img.crop(box).resize((824, 824), Image.LANCZOS)).astype(float)
n = 824; c = n/2; rr = 0.74*n/2
yy, xx = np.mgrid[0:n, 0:n]; d = np.hypot(xx-c, yy-c)
# Paper = smooth radial gradient from the ring just outside the emblem to the tile
# corners (sampled, so the tone is the artwork's own) — replaces everything that is
# NOT the emblem: wordmark, tagline, sparkle, any stray glyph.
ring = a[(d > rr*1.06) & (d < rr*1.12)]
inner = np.median(ring, axis=0)
corner = np.median(np.concatenate([a[:40, :40].reshape(-1, 3), a[:40, -40:].reshape(-1, 3)]), axis=0)
t = np.clip((d - rr*1.04) / (n*0.71 - rr*1.04), 0, 1)[..., None]
paper = (1-t)*inner + t*corner
keep = np.clip((rr*1.06 - d) / (rr*0.03), 0, 1)[..., None]   # soft 3% edge, keeps paper-cut shadow
out = keep*a + (1-keep)*paper
tile = Image.fromarray(out.clip(0, 255).astype('uint8')).convert('RGBA')
m = Image.new('L', (n*4, n*4), 0); ImageDraw.Draw(m).rounded_rectangle((0, 0, n*4-1, n*4-1), 185*4, fill=255)
tile.putalpha(m.resize((n, n), Image.LANCZOS))
canvas = Image.new('RGBA', (1024, 1024), (0, 0, 0, 0)); canvas.alpha_composite(tile, (100, 100))
canvas.save('rai-icon.png'); print('box', box, 'inner', inner.round(), 'corner', corner.round())
