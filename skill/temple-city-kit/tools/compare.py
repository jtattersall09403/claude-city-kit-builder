"""Reference vs render, side by side, one row per view.

    python3 compare.py <reference.png> <render_prefix> [--grid "South,East;North,West"]

--grid gives the reference's 2x2 layout (rows ';', columns ','), default "South,East;North,West".
Reads <render_prefix>_<View>.png (from shoot.js), writes <render_prefix>_compare.png.
"""
import argparse
from PIL import Image, ImageDraw
ap = argparse.ArgumentParser()
ap.add_argument("ref"); ap.add_argument("prefix"); ap.add_argument("--grid", default="South,East;North,West")
a = ap.parse_args()
ref = Image.open(a.ref).convert("RGB")
rows = [r.split(",") for r in a.grid.split(";")]
cw, ch = ref.width // len(rows[0]), ref.height // len(rows)
views = [(v, (c * cw, r * ch, (c + 1) * cw, (r + 1) * ch)) for r, row in enumerate(rows) for c, v in enumerate(row)]
W, H = cw, ch
out = Image.new("RGB", (W * 2, H * len(views)), "black")
for i, (v, box) in enumerate(views):
    out.paste(ref.crop(box), (0, i * H))
    out.paste(Image.open(f"{a.prefix}_{v}.png").convert("RGB").resize((W, H)), (W, i * H))
    ImageDraw.Draw(out).text((W + 8, i * H + 8), v, fill="white")
out.save(f"{a.prefix}_compare.png")
print("wrote", f"{a.prefix}_compare.png")
