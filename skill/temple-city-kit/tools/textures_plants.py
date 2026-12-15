"""Procedural plant atlas (free tools only). python3 textures_plants.py <out_dir>

plants_atlas.png / _n.png : RGBA 2048, 4x4 slots of 512 (see SLOTS). Alpha-tested cards.
bark.png / _n.png          : tileable stem/branch bark 512.
Colours: ivy deep glossy green (38,62,28) with pale veins (120,140,90); young ivy (78,112,44);
dead ivy (110,78,42); broadleaf (34,70,34); fern (64,104,40); palmetto (58,92,50);
grass (88,112,52).
"""
import json, math, os, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy import ndimage

OUT = sys.argv[1] if len(sys.argv) > 1 else "textures"
os.makedirs(OUT, exist_ok=True)
S = 512
SS = 3  # supersampling for clean silhouettes
SLOTS = ["ivy_a", "ivy_b", "ivy_young", "ivy_dead", "broadleaf", "fern", "palm_fan", "palm_feather",
         "grass", "", "", "", "", "", "", ""]
R = np.random.default_rng(5)


def canvas():
    return Image.new("L", (S * SS, S * SS), 0), Image.new("L", (S * SS, S * SS), 0)


def P(x, y):
    return (x * S * SS, y * S * SS)


def finish(mask, height, base, vein=None, spec=.0):
    m = np.asarray(mask.resize((S, S), Image.LANCZOS), float) / 255
    h = np.asarray(height.resize((S, S), Image.LANCZOS), float) / 255
    tone = ndimage.gaussian_filter(R.random((S, S)), 6) * 2 - 1
    col = np.array(base, float)[None, None] * (0.85 + .25 * h[..., None] + .18 * tone[..., None])
    if vein is not None:
        v = np.clip(1 - h * 3, 0, 1) * (m > .5)
        col = col * (1 - v[..., None] * .55) + np.array(vein, float) * v[..., None] * .55
    # glossy sheen highlight toward one side + darker margin
    edge = ndimage.gaussian_filter((m > .5).astype(float), 3)
    col *= (0.75 + .25 * edge)[..., None]
    return col, m, h


def leaf_poly(d, h, pts, cx, cy, scale, ang, fill_m=255):
    ca, sa = math.cos(ang), math.sin(ang)
    q = [P(cx + (x * ca - y * sa) * scale, cy + (x * sa + y * ca) * scale) for x, y in pts]
    d.polygon(q, fill=fill_m)
    return q


def ivy_shape(kind):
    """Ivy leaf outline in leaf space (tip at -y, petiole at +y)."""
    if kind == "a":     # 3-5 lobed juvenile ivy
        pts = []
        for t in np.linspace(0, 2 * math.pi, 220):
            r = .36 + .14 * math.cos(3 * t) ** 2 * (1 if math.sin(t) < .4 else .4) + .05 * math.cos(5 * t)
            pts.append((r * math.sin(t), -r * math.cos(t) * .95))
        return pts
    # heart-shaped mature leaf
    pts = []
    for t in np.linspace(0, 2 * math.pi, 220):
        x = .42 * math.sin(t) ** 3 * 1.0 + .06 * math.sin(t)
        y = (.36 * math.cos(t) - .14 * math.cos(2 * t) - .05 * math.cos(3 * t)) - .08
        pts.append((x, y))
    return pts


def slot_ivy(kind, base, vein):
    mask, hgt = canvas()
    dm, dh = ImageDraw.Draw(mask), ImageDraw.Draw(hgt)
    pts = ivy_shape("a" if kind in ("a", "young") else "b")
    leaf_poly(dm, dh, pts, .5, .48, 1.0, 0)
    # height: dome + vein grooves
    hh = Image.new("L", mask.size, 0); dhh = ImageDraw.Draw(hh)
    leaf_poly(dhh, None, pts, .5, .48, .8, 0, 200)
    hh = hh.filter(ImageFilter.GaussianBlur(40))
    dv = ImageDraw.Draw(hh)
    for a in (-2.2, -1.2, 0, 1.2, 2.2):                 # palmate veins from the base
        dv.line([P(.5, .62), P(.5 + .36 * math.sin(a * .55), .62 - .38 * math.cos(a * .55))], fill=0, width=int(5 * SS))
    dm.line([P(.5, .62), P(.5, .98)], fill=255, width=int(9 * SS))   # petiole
    return finish(mask, hh, base, vein)


def slot_broadleaf():
    mask, _ = canvas(); dm = ImageDraw.Draw(mask)
    hh = Image.new("L", mask.size, 0); dh = ImageDraw.Draw(hh)
    # a small spray of 5 elliptic leaves on a twig
    dm.line([P(.5, .98), P(.5, .3)], fill=255, width=int(8 * SS))
    for (y, side, sc) in ((.78, -1, .85), (.64, 1, .95), (.52, -1, .95), (.42, 1, .85), (.3, 0, .62)):
        ang = side * 1.0
        pts = [(math.sin(t) * .09, -(.5 - .5 * math.cos(t)) * .42) for t in np.linspace(0, math.pi, 60)]
        pts += [(-x, y_) for x, y_ in reversed(pts)]
        leaf_poly(dm, None, pts, .5, y, sc, ang)
        leaf_poly(dh, None, [(x * .6, y_) for x, y_ in pts], .5, y, sc, ang, 200)
    hh = hh.filter(ImageFilter.GaussianBlur(14))
    return finish(mask, hh, (34, 70, 34), (70, 100, 60))


def slot_fern():
    mask, _ = canvas(); dm = ImageDraw.Draw(mask)
    hh = Image.new("L", mask.size, 0); dh = ImageDraw.Draw(hh)
    dm.line([P(.5, .99), P(.5, .02)], fill=255, width=int(6 * SS))
    for i in range(30):                                   # pinnae angled toward the tip, tapering
        y = .95 - i * .03
        L = .42 * math.sin(math.pi * min(1, (i + 3) / 32)) * (1 - i / 40)
        for sgn in (-1, 1):
            tip = (.5 + sgn * L, y - L * .45)
            w = .016 * (1 - i / 40) + .004
            q = [(.5, y + w), (.5 + sgn * L * .5, y - L * .2 + w * 1.2), tip, (.5 + sgn * L * .5, y - L * .2 - w * 1.2), (.5, y - w)]
            dm.polygon([P(*p) for p in q], fill=255)
            dh.line([P(.5, y), P(*tip)], fill=170, width=int(3 * SS))
    hh = hh.filter(ImageFilter.GaussianBlur(4))
    return finish(mask, hh, (64, 104, 40), (96, 130, 60))


def slot_palm_fan():
    mask, _ = canvas(); dm = ImageDraw.Draw(mask)
    hh = Image.new("L", mask.size, 0); dh = ImageDraw.Draw(hh)
    cx, cy = .5, .92
    n = 26
    for i in range(n):                                    # radiating pleated segments, split tips
        a = math.pi * (.08 + .84 * i / (n - 1))
        L = .82 + .06 * R.random()
        w = .022
        ca, sa = -math.cos(a), -math.sin(a)
        tip = (cx + ca * L, cy + sa * L)
        q = [(cx + ca * .05 - sa * w * .3, cy + sa * .05 + ca * w * .3), (tip[0] - sa * w, tip[1] + ca * w),
             (tip[0] + ca * .02, tip[1] + sa * .02), (tip[0] + sa * w, tip[1] - ca * w),
             (cx + ca * .05 + sa * w * .3, cy + sa * .05 - ca * w * .3)]
        dm.polygon([P(*p) for p in q], fill=255)
        dh.line([P(cx, cy), P(*tip)], fill=220, width=int(4 * SS))
    dm.ellipse([P(cx - .05, cy - .05), P(cx + .05, cy + .05)], fill=255)
    hh = hh.filter(ImageFilter.GaussianBlur(5))
    return finish(mask, hh, (58, 92, 50), (90, 120, 70))


def slot_palm_feather():
    mask, _ = canvas(); dm = ImageDraw.Draw(mask)
    hh = Image.new("L", mask.size, 0); dh = ImageDraw.Draw(hh)
    dm.line([P(.5, .99), P(.5, .01)], fill=255, width=int(7 * SS))
    for i in range(46):
        y = .97 - i * .021
        L = .46 * math.sin(math.pi * min(1, (i + 4) / 50))
        for sgn in (-1, 1):
            droop = .06
            q = [(.5, y), (.5 + sgn * L * .5, y - .02), (.5 + sgn * L, y + droop), (.5 + sgn * L * .5, y - .005)]
            dm.polygon([P(*p) for p in q], fill=255)
            dh.line([P(.5, y), P(.5 + sgn * L, y + droop)], fill=200, width=int(2 * SS))
    hh = hh.filter(ImageFilter.GaussianBlur(3))
    return finish(mask, hh, (60, 96, 44), (100, 130, 70))


def slot_grass():
    mask, _ = canvas(); dm = ImageDraw.Draw(mask)
    hh = Image.new("L", mask.size, 0); dh = ImageDraw.Draw(hh)
    for _ in range(46):
        x0 = .15 + .7 * R.random(); L = .5 + .45 * R.random(); bend = (R.random() - .5) * .5; w = .012 + .01 * R.random()
        pts = []
        for t in np.linspace(0, 1, 12):
            pts.append((x0 + bend * t * t, .99 - L * t))
        poly = [(x - w * (1 - t), y) for (x, y), t in zip(pts, np.linspace(0, 1, 12))]
        poly += [(x + w * (1 - t), y) for (x, y), t in reversed(list(zip(pts, np.linspace(0, 1, 12))))]
        dm.polygon([P(*p) for p in poly], fill=255)
        dh.line([P(*pts[0]), P(*pts[-1])], fill=200, width=int(2 * SS))
    hh = hh.filter(ImageFilter.GaussianBlur(3))
    return finish(mask, hh, (88, 112, 52), (120, 130, 70))


def normal_from_h(h, strength):
    gy, gx = np.gradient(h * strength)
    nv = np.stack([-gx, gy, np.ones_like(h)], -1)
    nv /= np.linalg.norm(nv, axis=-1, keepdims=True)
    return ((nv * .5 + .5) * 255).clip(0, 255).astype(np.uint8)


def bark():
    n = 512
    yy, xx = np.mgrid[0:n, 0:n].astype(float)
    r = np.random.default_rng(9)
    g = ndimage.gaussian_filter(r.random((n, n)), (1, 12), mode="wrap")
    g = (g - g.min()) / (g.max() - g.min())
    fiss = np.clip((g - .55) * 5, 0, 1)
    h = 1 - fiss * .6 + ndimage.gaussian_filter(r.random((n, n)), 2, mode="wrap") * .2
    col = np.array([74, 60, 44], float)[None, None] * (0.7 + .4 * h[..., None])
    Image.fromarray(np.clip(col, 0, 255).astype(np.uint8)).save(os.path.join(OUT, "bark.png"))
    Image.fromarray(normal_from_h(h, 5)).save(os.path.join(OUT, "bark_n.png"))


def main():
    A = np.zeros((4 * S, 4 * S, 4)); Hh = np.zeros((4 * S, 4 * S))
    gen = {"ivy_a": lambda: slot_ivy("a", (38, 62, 28), (120, 140, 90)),
           "ivy_b": lambda: slot_ivy("b", (34, 58, 26), (110, 132, 84)),
           "ivy_young": lambda: slot_ivy("young", (78, 112, 44), (140, 160, 100)),
           "ivy_dead": lambda: slot_ivy("b", (110, 78, 42), (140, 110, 70)),
           "broadleaf": slot_broadleaf, "fern": slot_fern, "palm_fan": slot_palm_fan,
           "palm_feather": slot_palm_feather, "grass": slot_grass}
    for i, nm in enumerate(SLOTS):
        if not nm:
            continue
        col, m, h = gen[nm]()
        r_, c_ = divmod(i, 4)
        A[r_ * S:(r_ + 1) * S, c_ * S:(c_ + 1) * S, :3] = col
        A[r_ * S:(r_ + 1) * S, c_ * S:(c_ + 1) * S, 3] = m * 255
        Hh[r_ * S:(r_ + 1) * S, c_ * S:(c_ + 1) * S] = h
    # bleed colour into transparent texels so mip-maps don't fringe dark
    a = A[..., 3] > 127
    for _ in range(12):
        grown = ndimage.grey_dilation(A[..., :3] * a[..., None], size=(3, 3, 1))
        A[..., :3] = np.where(a[..., None], A[..., :3], grown)
        a = a | ndimage.binary_dilation(a)
    Image.fromarray(np.clip(A, 0, 255).astype(np.uint8), "RGBA").save(os.path.join(OUT, "plants_atlas.png"))
    Image.fromarray(normal_from_h(Hh, 5)).save(os.path.join(OUT, "plants_atlas_n.png"))
    json.dump({"grid": 4, "slots": SLOTS}, open(os.path.join(OUT, "plants_atlas.json"), "w"), indent=1)
    bark()


if __name__ == "__main__":
    main(); print("plants ok")
