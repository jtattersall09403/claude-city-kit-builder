"""Procedural textures for the weathering layer (decals + moss). Free tools only (numpy/scipy/PIL).

    python3 textures_weather.py <out_dir>

Writes:
  weather_atlas.png / _n.png  RGBA 4096, 4x4 slots of 1024 (see SLOTS) - alpha-blended decals
  moss.png / _n.png           RGBA 2048 tileable moss surface (alpha = density, for fringe edges)
  moss_fringe.png / _n.png    RGBA 2048x1024 strip of moss fibre tufts for silhouette cards
Colour choices (sRGB):
  moss  deep olive (59,74,31) in shade/wet; mid (86,104,42); sunlit yellow-green (122,138,46);
        dry/brown tips (138,122,70); sporophyte specks (120,70,40)
  lichen orange crust (196,120,44, Caloplaca-like) / grey-white crust (205,205,192) /
        grey-green leafy (140,152,118)
  stains drip grime (62,64,52), algal black (40,46,36), damp (58,58,50), soot (30,28,26),
        calcite (220,218,205)
"""
import json, os, sys
import math
import numpy as np
from PIL import Image
from scipy import ndimage

OUT = sys.argv[1] if len(sys.argv) > 1 else "textures"
os.makedirs(OUT, exist_ok=True)
K = 2                                 # resolution factor over the 512-px-slot design
S = 512 * K

SLOTS = ["drip", "drip_algal", "blotch", "algae", "lichen_orange", "lichen_white", "lichen_green",
         "damp", "soot", "calcite", "bleach", "moss_film", "wash", "", "", ""]


def noise(n, cells, seed, oct=5, gain=.55, m=None):
    """Periodic fbm on an n x m grid (bicubic-upsampled lattices)."""
    m = m or n
    r = np.random.default_rng(seed)
    acc = np.zeros((n, m)); amp = 1; tot = 0
    for o in range(oct):
        c = cells * 2 ** o
        cy, cx = max(2, int(c * n / max(n, m))), max(2, int(c * m / max(n, m)))
        g = r.random((cy, cx))
        g = np.tile(g, (3, 3))
        up = ndimage.zoom(g, (n * 3 / g.shape[0], m * 3 / g.shape[1]), order=3, mode="grid-wrap")
        up = up[n:2 * n, m:2 * m] if up.shape[0] >= 2 * n else np.resize(up, (n, m))
        acc += up * amp; tot += amp; amp *= gain
    return acc / tot


def n01(a):
    a = a - a.min()
    return a / (a.max() + 1e-9)


def blur(a, s, wrap=False):
    return ndimage.gaussian_filter(a, s * K, mode="wrap" if wrap else "nearest")


def radial_fade(n, soft=.35, seed=0):
    yy, xx = (np.mgrid[0:n, 0:n] + .5) / n * 2 - 1
    r = np.sqrt(xx ** 2 + yy ** 2) + (noise(n, 6, seed, oct=3) - .5) * .5
    return np.clip((1 - r) / soft, 0, 1)


def edge_fade(n, px=24):
    px *= K
    yy, xx = np.mgrid[0:n, 0:n]
    d = np.minimum(np.minimum(xx, n - 1 - xx), np.minimum(yy, n - 1 - yy))
    return np.clip(d / px, 0, 1)


def colonies(n, count, rmin, rmax, seed, lobed=True):
    """Lichen rosettes: round colonies with lobed margins, paler rims, older dead centres."""
    r = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:n, 0:n].astype(float)
    a = np.zeros((n, n)); rim = np.zeros((n, n))
    ang_noise = noise(n, 24, seed + 1, oct=3)
    for _ in range(count):
        cx, cy = r.uniform(.1, .9) * n, r.uniform(.1, .9) * n
        rad = r.uniform(rmin, rmax) * K
        d = np.hypot(xx - cx, yy - cy)
        th = np.arctan2(yy - cy, xx - cx)
        lob = 1 + (.18 * np.sin(th * r.integers(7, 13) + r.uniform(0, 6)) if lobed else 0) + (ang_noise - .5) * .3
        m = d < rad * lob
        a = np.maximum(a, m * 1.0)
        rim = np.maximum(rim, m * np.clip(1 - (rad * lob - d) / (rad * .25), 0, 1))
        dead = d < rad * .35 * r.uniform(.4, 1)
        a[dead] *= .55
    return a, rim


def slot_drip(n, seed, col):
    x = noise(n, 22, seed, oct=3, m=n)
    streak = ndimage.uniform_filter1d(noise(n, 40, seed + 1, oct=2), 160 * K, axis=0, mode="nearest")
    lines = np.clip((streak - .48) * 6, 0, 1) * np.clip((x - .3) * 3, 0, 1)
    yy = np.mgrid[0:n, 0:n][0] / n
    length = .45 + .55 * noise(n, 9, seed + 2, oct=2)        # each run stops at its own length
    fade = np.clip((length - yy) / .25, 0, 1) * np.clip(yy / .03, 0, 1)
    top = np.clip(1 - yy / .12, 0, 1) * .6                    # wash right under the ledge
    a = np.clip(lines * fade + top * np.clip(x * 1.5, 0, 1), 0, 1) * edge_fade(n, 18)
    a = blur(a, 1.2) * .85
    rgb = np.array(col, float)[None, None] * (0.85 + .3 * noise(n, 40, seed + 3, oct=2))[..., None]
    return rgb, a, a * .3


def slot_blotch(n, seed, col, strength=.7):
    f = noise(n, 5, seed, oct=5)
    a = np.clip((f - .36) * 2.6, 0, 1) * radial_fade(n, .6, seed + 2) * strength
    a = blur(a, 2)
    rgb = np.array(col, float)[None, None] * (0.8 + .4 * noise(n, 30, seed + 1, oct=3))[..., None]
    return rgb, a, a * .1


def slot_lichen(n, seed, col, count, rmin, rmax, lobed=True, rimcol=None):
    a, rim = colonies(n, count, rmin, rmax, seed, lobed)
    a = a * radial_fade(n, .35, seed + 3)
    tex = noise(n, 90, seed + 4, oct=2)
    a = np.clip(a * (.75 + .4 * tex), 0, 1)
    rgb = np.array(col, float)[None, None] * (0.85 + .3 * tex)[..., None]
    if rimcol is not None:
        rgb = rgb * (1 - rim[..., None] * .6) + np.array(rimcol, float) * rim[..., None] * .6
    dots = (noise(n, 160, seed + 5, oct=1) > .78) & (a > .5)   # apothecia
    rgb[dots] *= .45
    return rgb, blur(a, .7), blur(a, 1.2) * .5 + rim * .2


def slot_wash(n, seed, col):
    """Large-scale weathering wash for whole wall faces: rain-darkened streaky field that is
    strongest near the top and patchy everywhere, with very soft edges (breaks tiling)."""
    yy = np.mgrid[0:n, 0:n][0] / n
    st = ndimage.uniform_filter1d(noise(n, 24, seed, oct=3), 120 * K, axis=0, mode="nearest")
    big = noise(n, 4, seed + 1, oct=4)
    a = np.clip((st - .35) * 2.2, 0, 1) * (.55 + .45 * np.clip(1.2 - yy, 0, 1)) * np.clip((big - .25) * 2, 0, 1)
    a = blur(a, 3) * edge_fade(n, 90) * .75
    rgb = np.array(col, float)[None, None] * (0.85 + .3 * noise(n, 30, seed + 2, oct=2))[..., None]
    return rgb, a, a * .05


def slot_damp(n, seed, col):
    yy = np.mgrid[0:n, 0:n][0] / n
    edge = .3 + .22 * blur(noise(n, 6, seed, oct=4), 6)[0:1, :]   # ragged tide line
    a = np.clip((yy - (1 - edge)) / .18, 0, 1) * edge_fade(n, 30) * .8
    a *= .8 + .2 * noise(n, 40, seed + 1, oct=2)
    rgb = np.array(col, float)[None, None] * (0.9 + .2 * noise(n, 50, seed + 2))[..., None]
    return rgb, blur(a, 1.5), a * .05


def slot_soot(n, seed, col):
    yy, xx = (np.mgrid[0:n, 0:n] + .5) / n
    plume = np.exp(-((xx - .5) / (.12 + .3 * (1 - yy))) ** 2) * np.clip((1 - yy) * 1.4, 0, 1)
    a = np.clip(plume * (.6 + .6 * noise(n, 8, seed, oct=4)), 0, 1) * edge_fade(n, 20) * .85
    return np.array(col, float)[None, None] * np.ones((n, n, 1)), blur(a, 3), a * 0


def slot_calcite(n, seed, col):
    rgb, a, h = slot_drip(n, seed, col)
    a = np.clip(a * 1.2 - .15, 0, 1) * .8
    return rgb, a, a * .6


def slot_moss_film(n, seed, col):
    f = noise(n, 7, seed, oct=5)
    a = np.clip((f - .45) * 4, 0, 1) * radial_fade(n, .45, seed + 1) * .8
    speck = noise(n, 120, seed + 2, oct=2)
    rgb = np.array(col, float)[None, None] * (0.75 + .5 * speck)[..., None]
    return rgb, blur(a, 1.5), a * .4 + speck * a * .3


def normal_from_h(h, strength):
    gy, gx = np.gradient(h * strength)
    nz = np.ones_like(h)
    nv = np.stack([-gx, gy, nz], -1)
    nv /= np.linalg.norm(nv, axis=-1, keepdims=True)
    return ((nv * .5 + .5) * 255).clip(0, 255).astype(np.uint8)


def atlas():
    A = np.zeros((4 * S, 4 * S, 4)); Hh = np.zeros((4 * S, 4 * S))
    gen = {
        "drip": lambda: slot_drip(S, 11, (62, 64, 52)),
        "drip_algal": lambda: slot_drip(S, 12, (40, 46, 36)),
        "blotch": lambda: slot_blotch(S, 13, (84, 80, 68)),
        "algae": lambda: slot_blotch(S, 14, (70, 88, 50), .65),
        "lichen_orange": lambda: slot_lichen(S, 15, (178, 122, 62), 16, 10, 34, rimcol=(206, 166, 102)),
        "lichen_white": lambda: slot_lichen(S, 16, (168, 170, 160), 30, 10, 40, rimcol=(190, 192, 182)),   # pale, not white: reads as crust, not paint
        "lichen_green": lambda: slot_lichen(S, 17, (140, 152, 118), 14, 24, 70, rimcol=(170, 180, 150)),
        "damp": lambda: slot_damp(S, 18, (58, 58, 50)),
        "soot": lambda: slot_soot(S, 19, (30, 28, 26)),
        "calcite": lambda: slot_calcite(S, 20, (220, 218, 205)),
        "bleach": lambda: slot_blotch(S, 21, (196, 192, 180), .45),
        "moss_film": lambda: slot_moss_film(S, 22, (52, 66, 30)),
        "wash": lambda: slot_wash(S, 23, (66, 68, 60)),
    }
    for i, name in enumerate(SLOTS):
        if not name:
            continue
        rgb, a, h = gen[name]()
        r, c = divmod(i, 4)
        A[r * S:(r + 1) * S, c * S:(c + 1) * S, :3] = rgb
        A[r * S:(r + 1) * S, c * S:(c + 1) * S, 3] = a * 255
        Hh[r * S:(r + 1) * S, c * S:(c + 1) * S] = h
    Image.fromarray(np.clip(A, 0, 255).astype(np.uint8), "RGBA").save(os.path.join(OUT, "weather_atlas.png"))
    Image.fromarray(normal_from_h(Hh, 6 * K)).save(os.path.join(OUT, "weather_atlas_n.png"))
    json.dump({"grid": 4, "slots": SLOTS}, open(os.path.join(OUT, "weather_atlas.json"), "w"), indent=1)


def moss_surface():
    n = 1024 * K
    yy, xx = np.mgrid[0:n, 0:n].astype(float)
    # cushions: soft cellular clumps
    clump = n01(noise(n, 22, 31, oct=4) * .5 + noise(n, 64, 38, oct=3) * .5)
    cush = n01(blur(clump, 3, True))
    # fibres: many short oriented strokes = anisotropic high-frequency noise
    # fibres: short fronds as line integrals of white noise along 4 directions, the direction
    # drifting patch to patch (periodic shifts keep it tileable; no lattice, no blur smear)
    wn = np.random.default_rng(32).standard_normal((n, n))
    reg = noise(n, 30, 34, oct=2) * 4
    fib = np.zeros((n, n)); wsum = np.zeros((n, n))
    for i, ang in enumerate((0, .785, 1.571, 2.356)):
        acc = np.zeros((n, n)); L = 3 * K
        for t in range(-L, L + 1):
            acc += np.roll(wn, (int(round(t * math.sin(ang))), int(round(t * math.cos(ang)))), (0, 1))
        acc = ndimage.gaussian_filter(acc, .7, mode="wrap")
        w = np.clip(1 - np.abs(((reg - i + 2) % 4) - 2), 0, 1) ** 2 + 1e-3
        fib += acc * w; wsum += w
    fib = n01(fib / wsum)
    tips = np.clip((ndimage.gaussian_filter(np.random.default_rng(37).standard_normal((n, n)), .8 * K, mode="wrap") * 2.5 - 2.2), 0, 1)
    h = cush * .6 + fib * .4
    pal = np.array([[59, 74, 31], [86, 104, 42], [122, 138, 46]], float)
    t = np.clip(h * 1.15 - .05, 0, 1)
    rgb = np.where(t[..., None] < .5,
                   pal[0] + (pal[1] - pal[0]) * (t[..., None] * 2),
                   pal[1] + (pal[2] - pal[1]) * ((t[..., None] - .5) * 2))
    dry = np.clip((noise(n, 18, 35, oct=3) - .62) * 4, 0, 1) * (fib > .6)
    rgb = rgb * (1 - dry[..., None] * .7) + np.array([138, 122, 70]) * dry[..., None] * .7
    spores = (noise(n, 300, 36, oct=1) > .8) & (fib > .7)
    rgb[spores] = rgb[spores] * .4 + np.array([120, 70, 40]) * .6
    rgb *= (0.62 + .5 * blur(h, .5, True))[..., None]           # crevice darkening between fronds
    tip = tips * (cush > .45)
    rgb = rgb * (1 - tip[..., None] * .6) + np.array([150, 160, 60]) * tip[..., None] * .6   # sunlit frond tips
    a = np.clip((cush - .18) * 4 + fib * .6, 0, 1)                # used only where edges fade out
    Image.fromarray(np.dstack([np.clip(rgb, 0, 255), a * 255]).astype(np.uint8), "RGBA").save(
        os.path.join(OUT, "moss.png"))
    Image.fromarray(normal_from_h(blur(h, .4, True), 14 * K)).save(os.path.join(OUT, "moss_n.png"))


def moss_fringe():
    """Silhouette strip for moss edges: a bumpy cushion outline built from short, dense,
    curling fibres (moss is ~0.5-3 cm tall: the strip's 512 px = ~6 units of height)."""
    w, hgt = 1024 * K, 512 * K
    r = np.random.default_rng(41)
    yy, xx = np.mgrid[0:hgt, 0:w].astype(float)
    # cushion profile: sum of bumps, periodic in x
    prof = np.zeros(w)
    for _ in range(26):
        c, wd, ht = r.uniform(0, w), r.uniform(25, 80) * K, r.uniform(.35, .85)
        d = (np.arange(w) - c + w / 2) % w - w / 2
        prof = np.maximum(prof, ht * np.exp(-(d / wd) ** 2))
    prof = np.clip(prof, .25, 1) * hgt
    body = (hgt - yy) < prof[None, :] * .8
    img = np.zeros((hgt, w, 4)); hh = np.zeros((hgt, w))
    pal = np.array([[59, 74, 31], [86, 104, 42], [122, 138, 46], [138, 122, 70]], float)
    tone = n01(noise(hgt, 40, 42, oct=3, m=w))
    t = (hgt - yy) / hgt
    base = pal[0] + (pal[1] - pal[0]) * np.clip(t * 1.6, 0, 1)[..., None]
    base = base + (pal[2] - pal[1]) * np.clip(t * 1.6 - .6, 0, 1)[..., None] * tone[..., None]
    img[..., :3] = base; img[..., 3] = body * 255
    # fibres: short curling strokes breaking the outline
    for _ in range(5000 * K):
        x0 = r.uniform(0, w)
        top = hgt - prof[int(x0) % w] * .8
        y0 = top + r.uniform(-10, 40) * K
        L = r.uniform(12, 55) * K; th = r.uniform(1.4, 2.6) * K; curl = r.normal(0, .08); ang = -np.pi / 2 + r.normal(0, .5)
        c = pal[r.choice(4, p=[.15, .35, .38, .12])] * r.uniform(.85, 1.15)
        x, y = x0, y0
        for k in range(int(L)):
            ang += curl
            x = (x + np.cos(ang)) % w; y = y + np.sin(ang)
            if y < 1:
                break
            rad = th * (1 - k / L * .6)
            ys, xs = int(y), int(x)
            q = int(th) + 2
            ya, yb, xa, xb = max(0, ys - q), min(hgt, ys + q + 1), max(0, xs - q), min(w, xs + q + 1)
            d = np.hypot(yy[ya:yb, xa:xb] - y, xx[ya:yb, xa:xb] - x)
            m = d < rad
            img[ya:yb, xa:xb, :3][m] = c * (0.8 + .3 * k / L)
            img[ya:yb, xa:xb, 3][m] = 255
            hh[ya:yb, xa:xb][m] = np.maximum(hh[ya:yb, xa:xb][m], 1 - d[m] / rad)
    capsule = r.uniform(0, w, 40)
    c40, c46, c38 = 40 * K, 46 * K, 38 * K                              # a few sporophyte stalks
    for cx in capsule:
        top = hgt - prof[int(cx)] * .8
        img[int(top) - c40:int(top), int(cx):int(cx) + 2 * K, :3] = (120, 70, 40)
        img[int(top) - c40:int(top), int(cx):int(cx) + 2 * K, 3] = 255
        img[int(top) - c46:int(top) - c38, int(cx) - K:int(cx) + 3 * K, :3] = (96, 60, 34)
        img[int(top) - c46:int(top) - c38, int(cx) - K:int(cx) + 3 * K, 3] = 255
    hh += body * .3
    Image.fromarray(np.clip(img, 0, 255).astype(np.uint8), "RGBA").save(os.path.join(OUT, "moss_fringe.png"))
    Image.fromarray(normal_from_h(blur(hh, 1), 4 * K)).save(os.path.join(OUT, "moss_fringe_n.png"))


if __name__ == "__main__":
    atlas(); print("weather_atlas ok")
    moss_surface(); print("moss ok")
    moss_fringe(); print("moss_fringe ok")
