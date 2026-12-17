# Vendored from skill/temple-city-kit/tools/textures_stone.py (the exterior kit) so interior and exterior stone,
# joints and carving are the same textures; keep in step with it. Unchanged below this header.
"""Procedural, tileable texture sets for the kit (no external assets).

For each material: <name>.png (albedo) and <name>_n.png (tangent-space normal, OpenGL +Y).
Stone sets are 1024 px per 256 Skyrim units (one grid cell, 3.66 m) - the texel density of
vanilla Skyrim architecture. Everything is periodic so it tiles seamlessly.
"""
import numpy as np
from PIL import Image
from scipy import ndimage
import os, sys, json

OUT = sys.argv[1] if len(sys.argv) > 1 else "textures"
os.makedirs(OUT, exist_ok=True)
N = 1024


# ------------------------------------------------------------------ helpers
def noise(n, cells, seed, oct=5, gain=.55):
    """Periodic fbm value noise on an n x n grid, base period `cells`."""
    r = np.random.default_rng(seed)
    acc = np.zeros((n, n)); amp = 1; tot = 0; c = cells
    for _ in range(oct):
        g = r.random((c, c))
        x = np.arange(n) * c / n
        i = x.astype(int); f = x - i; f = f * f * (3 - 2 * f)
        i1 = (i + 1) % c
        a = g[i][:, i] * (1 - f) + g[i][:, i1] * f
        b = g[i1][:, i] * (1 - f) + g[i1][:, i1] * f
        acc += amp * (a * (1 - f)[:, None] + b * f[:, None])
        tot += amp; amp *= gain; c *= 2
        if c > n:
            break
    return acc / tot


def norm01(a):
    a = a - a.min(); return a / (a.max() + 1e-9)


def wrap_sample(img, yy, xx):
    n = img.shape[0]
    return img[np.mod(np.round(yy).astype(int), n), np.mod(np.round(xx).astype(int), n)]


def periodic_edt(mask):
    n = mask.shape[0]
    d = ndimage.distance_transform_edt(np.tile(mask, (3, 3)))
    return d[n:2 * n, n:2 * n]


def blur(a, s):
    return ndimage.gaussian_filter(a, s, mode="wrap")


def normal_map(h, strength):
    dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * strength
    dy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * strength
    l = np.sqrt(dx * dx + dy * dy + 1)
    n = np.stack([-dx / l, dy / l, 1 / l], -1)   # rows run down the image -> green = +dy
    return ((n * .5 + .5) * 255).clip(0, 255).astype(np.uint8)


# Limestone grade: the kit targets weathered grey limestone (see reference: cool grey with a faint
# warm cast, light values). Applied to every stone material after generation.
STONE_GRADE = {"sat": .6, "gain": 1.12, "tint": (1.03, 1.0, 0.94)}
STONE = {"mortar", "masonry", "paving", "trim", "roofcap", "monolith", "accent", "carved", "rubble"}


def grade(rgb, name):
    if name not in STONE:
        return rgb
    lum = (rgb * [.3, .59, .11]).sum(-1, keepdims=True)
    k = STONE_GRADE["sat"] if name not in ("accent", "carved") else .75     # keep a little of the glyph's paint
    out = (lum + (rgb - lum) * k) * STONE_GRADE["gain"] * np.array(STONE_GRADE["tint"])
    return out


# Close-up detail. Base sets are authored at 1024 px / cell (vanilla density); the shipped maps are
# HI = 2048 px / cell (8 px per Skyrim unit, the density of common 2K texture overhauls). The base is
# upsampled and a genuine 2K micro layer is added on top: limestone grain, pores (vugs), pecked tool
# striations and dark/light micro-speckle. Joints (height ~0) and carved recesses get grit instead.
HI = 2048
MICRO = {"masonry": 1.0, "paving": .8, "roofcap": .9, "trim": .7, "accent": .55, "monolith": .6, "carved": .5, "rubble": 1.1,
         "mortar": 0, "wood": 0}


def gn(n, s, seed):
    """Periodic gaussian-filtered white noise, unit std: organic at every scale, no lattice."""
    g = blur(np.random.default_rng(seed).standard_normal((n, n)), s)
    return g / (g.std() + 1e-9)


def micro_detail(rgb, h, name, seed=500):
    k = MICRO.get(name, 0)
    f = max(1, HI // rgb.shape[0])
    rgb = ndimage.zoom(rgb, (f, f, 1), order=3, mode="grid-wrap")
    h = ndimage.zoom(h, f, order=3, mode="grid-wrap")
    if not k:
        return rgb, h, f
    n = rgb.shape[0]
    sd = seed + sum(map(ord, name))
    face = np.clip(norm01(blur(h, 3)) * 2.2 - .25, 0, 1)            # stone faces vs joints / recesses
    yy, xx = np.mgrid[0:n, 0:n].astype(float)
    mott = gn(n, 48, sd) * .5 + gn(n, 14, sd + 1) * .35 + gn(n, 4, sd + 2) * .2      # tonal mottling
    grain = gn(n, 1.0, sd + 3) * .6 + gn(n, 2.2, sd + 4) * .4                       # sand grain
    pores = np.clip((gn(n, 1.4, sd + 5) - 2.2) * .9, 0, 1) * (gn(n, 70, sd + 6) > -.3)   # vugs
    v = np.sin((xx * .6 + yy) * 2 * np.pi * 2 / n + gn(n, 110, sd + 7) * 2.2 + gn(n, 18, sd + 8) * .5)
    vein = np.exp(-v * v / .003) * np.clip(gn(n, 90, sd + 9) - .2, 0, 1)            # calcite veins
    ang = (xx + yy * .55) * (2 * np.pi * 96 / n) + gn(n, 60, sd + 10) * 3
    tool = (np.sin(ang) * .5 + .5) ** 6 * np.clip(gn(n, 80, sd + 11) - .6, 0, 1)    # pecked tooling, in patches
    lap = ndimage.laplace(blur(h, 4), mode="wrap"); lap /= lap.std() + 1e-9
    convex = np.clip(-lap - .8, 0, 2) / 2                                             # worn arrises: lighter
    concave = np.clip(lap - .8, 0, 2) / 2                                             # grime in hollows
    grit = gn(n, 1.2, sd + 12)
    dark = np.clip(gn(n, .9, sd + 14) - 1.9, 0, 1.5) * (gn(n, 30, sd + 15) > -.5)        # mineral speckle
    lite = np.clip(gn(n, .8, sd + 16) - 2.1, 0, 1.5)                                     # calcite crystals
    dh = (grain * .010 + mott * .006 - pores * .06 - tool * .025 - vein * .006) * k * face \
        + grit * .012 * (1 - face)
    h = h + dh
    lum = 1 + (mott * .075 + grain * .09 - tool * .05 + vein * .08 - dark * .28 + lite * .18) * k * face \
        - pores * .45 * k * face + convex * .10 * k - concave * .16 * k + grit * .08 * (1 - face)
    warm = gn(n, 64, sd + 13) * .025 * k                                              # warm / cool drift
    out = rgb * lum[..., None]
    out[..., 0] *= 1 + warm; out[..., 2] *= 1 - warm
    return out, h, f


def save(name, rgb, h, strength):
    rgb = grade(rgb, name)
    if name in RELIEF:                                  # height map, displaced into geometry (base res)
        Image.fromarray((norm01(h) * 255).astype(np.uint8)).save(os.path.join(OUT, name + "_h.png"))
    rgb, h, f = micro_detail(rgb, h, name)
    strength *= f                                       # same slope per texel after upsampling
    Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8)).save(os.path.join(OUT, name + ".png"))
    Image.fromarray(normal_map(h, strength)).save(os.path.join(OUT, name + "_n.png"))


RELIEF = {"accent", "masonry", "paving", "roofcap", "monolith", "carved", "rubble"}


def bond(n, rows, minw, maxw, seed):
    """Running-bond stone id map (periodic) + per-stone random table."""
    r = np.random.default_rng(seed)
    ids = np.zeros((n, n), int)
    rh = n // rows; sid = 0
    for row in range(rows):
        ws = []
        while sum(ws) < n:
            ws.append(int(r.integers(minw, maxw)))
        ws[-1] -= sum(ws) - n
        if ws[-1] < minw * .6:
            ws[-2] += ws[-1]; ws.pop()
        off = int(r.integers(0, n)); x = 0
        for w in ws:
            sid += 1
            xs = (np.arange(x, x + w) + off) % n
            ids[row * rh:(row + 1) * rh][:, xs] = sid
            x += w
    return ids, r.random((sid + 1, 4))


JOINTS = {}


def record_joints(name, ids, rows):
    """Export the bond layout so the kit builder can cut matching geometric joints.
    UV convention (Blender/glTF/NIF): u = column/n, v = 1 - row/n (image top = v 1)."""
    n = ids.shape[0]
    rh = n // rows
    out = []
    for r in range(rows):
        row = ids[r * rh + rh // 2]
        xs = [x / n for x in range(n) if row[x] != row[x - 1]]
        out.append({"v0": round(1 - (r + 1) / rows, 5), "v1": round(1 - r / rows, 5), "u": [round(x, 5) for x in xs]})
    JOINTS[name] = {"rows": out, "h": [round(1 - r / rows, 5) % 1 for r in range(rows)]}


def stone_field(ids, table, warp, joint, bevel, seed):
    """Hand-cut stones: domain-warped joints, bevelled & chipped arrises, per-stone tilt,
    surface noise, pits and hairline cracks. Returns (height, warped ids, profile)."""
    n = ids.shape[0]
    yy, xx = np.mgrid[0:n, 0:n].astype(float)
    wx = (noise(n, 8, seed) - .5) * 2 * warp + (noise(n, 64, seed + 1, oct=2) - .5) * warp * .6
    wy = (noise(n, 8, seed + 2) - .5) * 2 * warp + (noise(n, 64, seed + 3, oct=2) - .5) * warp * .6
    wid = wrap_sample(ids, yy + wy, xx + wx)
    b = (wid != np.roll(wid, 1, 0)) | (wid != np.roll(wid, 1, 1))
    d = periodic_edt(~b)
    chip = noise(n, 32, seed + 4, oct=4)
    dd = np.clip((d - joint) / bevel + (chip - .5) * .8, 0, 1)
    prof = np.sqrt(dd) * (d > joint * (0.6 + 0.8 * chip))
    t = table[wid]
    surf = noise(n, 16, seed + 5) * .3 + noise(n, 128, seed + 6, oct=3) * .2
    h = prof * (0.7 + (t[..., 0] - .5) * .2 + surf)
    pits = np.clip((noise(n, 96, seed + 7, oct=2) - .78) * 12, 0, 1) * .2      # soft-edged pits
    # short, sparse fissures: thin noise isolines gated by a patchy mask so they never close into loops
    # (no painted fissures: cracks are cut into the geometry per stone - see kitlib.crack_cutters)
    h = h - pits * prof * .6
    return h, wid, prof


def streaks(n, seed):
    col = noise(n, 64, seed, oct=2)
    st = ndimage.uniform_filter1d(col, 300, axis=0, mode="wrap")
    return np.clip((st - .5) * 4, 0, 1)


def stone_color(base, var, n, h, prof, t, seed):
    lum = 0.8 + 0.16 * norm01(noise(n, 24, seed)) + 0.1 * (h - .4) + 0.08 * noise(n, 256, seed + 1, oct=2)
    col = np.array(base, float)[None, None] * lum[..., None]
    col *= (1 + (t[..., 2:3] - .5) * var)
    col[..., 0] *= 1 + (t[..., 3] - .5) * .1          # warm / cool stones
    col[..., 2] *= 1 - (t[..., 3] - .5) * .1
    return col


def mix(col, mask, c):
    return col * (1 - mask[..., None]) + np.array(c, float) * mask[..., None]


# ------------------------------------------------------------------ materials
def masonry():
    n = N
    ids, t = bond(n, 4, 150, 420, 21)
    record_joints('masonry', ids, 4)
    h, wid, prof = stone_field(ids, t, warp=2.5, joint=2.2, bevel=22, seed=30)
    col = stone_color((134, 131, 116), .34, n, h, prof, t[wid], 31)
    cav = np.clip(1 - blur(h, 5) * 1.5, 0, 1)
    col = mix(col, cav * .35 + streaks(n, 32) * .22, (70, 66, 52))
    col *= (1 + (noise(n, 128, 37, oct=2) - .5) * .18)[..., None]
    moss = np.clip((noise(n, 5, 34) - .55) * 4, 0, 1) * np.clip(1.3 - prof * 1.3, 0, 1) * .8
    col = mix(col, moss, (72, 90, 42))
    col *= np.clip(blur(h, 2.5) * 1.3, .4, 1)[..., None]
    j = prof == 0
    col[j] = np.array([56, 54, 44]) * (0.8 + .4 * noise(n, 64, 35, oct=2)[j, None])
    return col, h, 6.0


def paving():
    n = N
    ids, t = bond(n, 6, 140, 300, 41)
    record_joints('paving', ids, 6)
    h, wid, prof = stone_field(ids, t, warp=2.5, joint=3, bevel=10, seed=40)
    col = stone_color((152, 148, 134), .22, n, h, prof, t[wid], 42)
    col = mix(col, np.clip(1 - blur(h, 5) * 1.5, 0, 1) * .3 + np.clip((noise(n, 4, 43) - .5) * 2, 0, 1) * .25, (90, 80, 62))
    grass = np.clip((noise(n, 6, 44) - .45) * 3, 0, 1) * (prof < .3) * .85
    col = mix(col, grass, (78, 98, 46))
    col *= np.clip(blur(h, 2.5) * 1.4, .5, 1)[..., None]
    j = prof == 0
    col[j] = np.array([62, 70, 40]) * (0.7 + .6 * noise(n, 64, 45, oct=2)[j, None])
    return col, h, 4.0


def roofcap():
    n = N
    ids, t = bond(n, 2, 380, 640, 51)
    record_joints('roofcap', ids, 2)
    h, wid, prof = stone_field(ids, t, warp=2.5, joint=3, bevel=26, seed=50)
    col = stone_color((130, 129, 120), .18, n, h, prof, t[wid], 52)
    col = mix(col, np.clip(1 - blur(h, 6) * 1.4, 0, 1) * .4, (70, 66, 54))
    col = mix(col, np.clip((noise(n, 4, 54) - .52) * 3.5, 0, 1) * .75, (76, 94, 46))
    lichen = (noise(n, 128, 55, oct=2) > .72) * (noise(n, 8, 56) > .55) * .45
    col = mix(col, lichen.astype(float), (176, 174, 146))
    col *= np.clip(blur(h, 3) * 1.3, .45, 1)[..., None]
    col[prof == 0] = np.array([58, 58, 46])
    return col, h, 4.0


# stepped fret (greca), in one motif's (u,v) space; v = image row (0 = top). Applied in order.
FRET_OPS = [(1, -1, 2, -1, .1), (1, -1, 2, .9, 2),
            (1, .06, .94, .2, .8), (0, .17, .83, .32, .68), (0, .83, .94, .44, .56),
            (1, .17, .62, .44, .52), (1, .52, .62, .44, .62), (0, .30, .62, .56, .62), (0, .30, .40, .52, .62)]


def trim():
    """Carved frieze: stepped fret (greca) between two rails; 4 motifs per tile, fitted to band."""
    n = N
    yy, xx = np.mgrid[0:n, 0:n] / n
    u = (xx % .25) / .25; v = yy
    m = np.zeros((n, n))
    for val, a0, a1, b0, b1 in FRET_OPS:          # same ops are carved into the geometry
        m[(u > a0) & (u < a1) & (v > b0) & (v < b1)] = val
    JOINTS["trim"] = {"period": .25, "ops": FRET_OPS}
    relief = blur(m, 2.5)
    chips = (noise(n, 64, 63, oct=3) > .7) * relief * .35
    h = relief * .8 + noise(n, 32, 61) * .12 + noise(n, 128, 62, oct=2) * .08 - chips
    jx = np.minimum(xx, 1 - xx) * n < 2.5   # block joint at the cell edge
    h[jx] = 0
    lum = 0.72 + .26 * relief + .14 * (noise(n, 16, 64) - .5)
    col = np.array([136, 134, 122], float) * lum[..., None]
    col = mix(col, np.clip((1 - relief) * .5 + (noise(n, 6, 65) - .5) * .3, 0, 1) * .5, (64, 60, 48))
    col = mix(col, np.clip((noise(n, 5, 66) - .6) * 4, 0, 1) * (1 - relief) * .7, (72, 90, 42))
    col *= np.clip(blur(h, 3) * 1.4 + .45, .4, 1.05)[..., None]
    return col, h, 3.0


def accent():
    """Abstract carved glyph cartouche (Mesoamerican style): rounded-square frame with a bead
    row, a xicalcoliuhqui (stepped-fret spiral) as the main sign, a T-shaped 'wind' (Ik') cut,
    corner volutes and a bar-and-dot numeral; ochre paint survives in the recesses."""
    from PIL import ImageDraw
    n = 1024
    S = 4  # draw at 4x then downsample for clean edges
    img = Image.new("L", (n * S // 2, n * S // 2), 0)
    d = ImageDraw.Draw(img)
    W = n * S // 2
    u = lambda v: int(v * W)
    # field (recessed background = 90), raised frame (255)
    d.rounded_rectangle([u(.03), u(.03), u(.97), u(.97)], radius=u(.12), fill=255)
    d.rounded_rectangle([u(.11), u(.11), u(.89), u(.89)], radius=u(.07), fill=70)
    d.rounded_rectangle([u(.135), u(.135), u(.865), u(.865)], radius=u(.06), outline=110, width=u(.01))
    for i in range(12):                                  # bead row in the frame
        t = (i + .5) / 12
        for (x, y) in ((t, .07), (t, .93), (.07, t), (.93, t)):
            if .14 < x < .86 or .14 < y < .86:
                d.ellipse([u(x - .018), u(y - .018), u(x + .018), u(y + .018)], fill=140)
    # xicalcoliuhqui: square spiral hook + staircase, raised (230)
    lw = u(.055)
    cx, cy = .44, .40
    pts = [(cx, cy), (cx + .08, cy), (cx + .08, cy + .09), (cx - .07, cy + .09), (cx - .07, cy - .09),
           (cx + .17, cy - .09), (cx + .17, cy + .18)]
    # staircase from the hook down to lower-left
    sx, sy = cx + .17, cy + .18
    pts += [(sx - .09, sy), (sx - .09, sy + .07), (sx - .18, sy + .07), (sx - .18, sy + .14), (sx - .30, sy + .14)]
    d.line([(u(x), u(y)) for x, y in pts], fill=230, width=lw, joint="curve")
    # stepped mass under the staircase (solid steps)
    d.polygon([(u(sx), u(sy + .03)), (u(sx), u(sy + .17)), (u(sx - .30), u(sy + .17)), (u(sx - .30), u(sy + .17)),
               (u(sx - .18), u(sy + .17)), (u(sx - .18), u(sy + .10)), (u(sx - .09), u(sy + .10)), (u(sx - .09), u(sy + .03))],
              fill=200)
    # quatrefoil 'kin' flower in a raised panel, top-right
    d.rounded_rectangle([u(.63), u(.15), u(.85), u(.39)], radius=u(.05), fill=150)
    for (dx, dy) in ((0, -.055), (0, .055), (-.055, 0), (.055, 0)):
        d.ellipse([u(.74 + dx - .042), u(.27 + dy - .042), u(.74 + dx + .042), u(.27 + dy + .042)], fill=235)
    d.ellipse([u(.74 - .035), u(.27 - .035), u(.74 + .035), u(.27 + .035)], fill=250)
    d.ellipse([u(.74 - .014), u(.27 - .014), u(.74 + .014), u(.27 + .014)], fill=60)
    # incised line running inside the spiral band
    d.line([(u(x), u(y)) for x, y in pts], fill=150, width=u(.012), joint="curve")
    # corner volutes (scrolls)
    for (x, y, a0) in ((.19, .19, 180), (.81, .81, 0), (.19, .81, 90)):
        d.arc([u(x - .05), u(y - .05), u(x + .05), u(y + .05)], a0, a0 + 270, fill=220, width=u(.022))
        d.ellipse([u(x - .014), u(y - .014), u(x + .014), u(y + .014)], fill=220)
    # bar-and-dot numeral (7), set vertically on the right
    d.rounded_rectangle([u(.79), u(.47), u(.84), u(.72)], radius=u(.015), fill=235)
    for y in (.53, .66):
        d.ellipse([u(.70), u(y - .03), u(.76), u(y + .03)], fill=235)
    hh = np.asarray(img.resize((n, n), Image.LANCZOS), float) / 255
    h = blur(hh, 3.0) + noise(n, 32, 70) * .05 + noise(n, 128, 74, oct=2) * .03
    chips = (noise(n, 64, 75, oct=3) > .74) * (hh > .6) * .25
    h -= chips
    stone = np.array([134, 131, 118]) * (0.82 + .26 * noise(n, 16, 71))[..., None]
    stone *= (0.85 + .2 * hh)[..., None]
    paint = np.array([176, 98, 40]) * (0.85 + .2 * noise(n, 32, 72))[..., None]
    teal = np.array([70, 120, 112]) * (0.85 + .2 * noise(n, 32, 76))[..., None]
    rec = np.clip(.75 - hh, 0, 1) * 1.6
    keep = np.clip((noise(n, 48, 73, oct=3) - .5) * 3, 0, 1) * np.clip(rec, 0, 1) * .45
    col = stone * (1 - keep[..., None]) + paint * keep[..., None]
    ik = np.zeros((n, n), bool); ik[int(.15 * n):int(.39 * n), int(.63 * n):int(.85 * n)] = True
    tk = ik & (hh > .5) & (hh < .65)
    col[tk] = (teal * .7 + col * .3)[tk]
    col *= (0.9 + .14 * hh)[..., None]          # geometry carries the relief now: light baked AO only
    grime = np.clip(1 - blur(h, 6) * 1.3, 0, 1) * .18
    col = mix(col, grime, (70, 66, 56))
    return col, h, 4.0


def wood():
    """Weathered tropical hardwood, grain along V (vertical on box-UV faces). No gaps or
    bands: plank gaps, battens and lashings are geometry."""
    n = 512
    yy, xx = np.mgrid[0:n, 0:n].astype(float)
    warp = noise(n, 3, 80) * 9 + noise(n, 24, 84, oct=2) * 2.5
    ring = (np.sin((xx + warp) / n * 2 * np.pi * 90) * .5 + .5) ** 2
    fine = noise(n, 128, 85, oct=2)
    streak = ndimage.uniform_filter1d(noise(n, 96, 86, oct=2), 60, axis=0, mode="wrap")
    knots = np.zeros((n, n))
    rr = np.random.default_rng(87)
    for _ in range(5):
        cx, cy, r = rr.uniform(0, n), rr.uniform(0, n), rr.uniform(6, 12)
        dx = (xx - cx + n / 2) % n - n / 2; dy = ((yy - cy + n / 2) % n - n / 2) / 2.4
        knots = np.maximum(knots, np.clip(1 - np.sqrt(dx ** 2 + dy ** 2) / r, 0, 1))
    h = .55 + ring * .12 + (fine - .5) * .12 + (streak - .5) * .2 - knots * .25
    grey = np.clip((noise(n, 6, 88) - .35) * 1.6, 0, 1)           # silvered, sun-bleached areas
    col = np.array([88, 70, 52], float)[None, None] * (0.82 + .22 * ring[..., None] + .25 * (streak[..., None] - .5))
    col = mix(col, .25 + grey * .5, (112, 106, 96))
    col = mix(col, knots * .8, (46, 30, 20))
    col = mix(col, np.clip(1 - h * 1.4, 0, 1) * .5, (40, 30, 22))
    return col, h, 3.0


def monolith():
    """Single dressed stone (jambs, lintels, thresholds): no joints, pecked tooling, a few
    hairline fissures; matches the masonry colour family."""
    n = N
    yy, xx = np.mgrid[0:n, 0:n].astype(float)
    surf = noise(n, 12, 90) * .3 + noise(n, 96, 91, oct=3) * .2
    peck = (noise(n, 300, 92, oct=1) > .62) * .08
    crack = np.zeros((n, n))
    pits = (noise(n, 80, 94, oct=2) > .85) * .07                # sparse, shallow: dressed stone, not stucco
    h = .7 + surf - peck * .6 - crack - pits
    lum = 0.86 + .18 * norm01(noise(n, 10, 95)) + .1 * (h - .7)
    col = np.array([140, 134, 116], float)[None, None] * lum[..., None]
    col = mix(col, streaks(n, 96) * .2, (72, 68, 54))
    col = mix(col, crack * 3, (50, 48, 40))
    return col, h, 3.2


def rubble():
    """Undressed field stone (boulders, riprap): rough, darker and more mottled than the dressed
    masonry, with lichen rosettes, dark weathering pits and fracture lines; no joints."""
    n = N
    big = noise(n, 6, 120); mid = noise(n, 24, 121, oct=4); fine = noise(n, 160, 122, oct=3)
    frac = np.abs(noise(n, 14, 123, oct=3) - .5) < .012                       # fracture lines
    frac = blur(frac.astype(float), 1.2)
    pits = np.clip((noise(n, 120, 124, oct=2) - .72) * 6, 0, 1)
    h = .55 + mid * .35 + fine * .18 + big * .15 - pits * .25 - frac * .5
    lum = .78 + .34 * norm01(big) + .22 * (mid - .5) + .2 * (fine - .5) - pits * .25
    col = np.array([118, 116, 106], float)[None, None] * lum[..., None]
    lich = np.clip((noise(n, 40, 125, oct=2) - .66) * 7, 0, 1)                 # pale lichen rosettes
    col = mix(col, lich * .55, (172, 174, 160))
    green = np.clip((noise(n, 9, 126) - .55) * 3, 0, 1)                        # algae film
    col = mix(col, green * .35, (84, 94, 60))
    col = mix(col, frac * 2, (46, 44, 38))
    col = mix(col, streaks(n, 127) * .25, (70, 68, 58))
    return col, h, 5.0


def mortar():
    """Lime mortar / joint packing seen inside the geometric joints: gritty, darker than the stone,
    with sand grains, small pebbles, voids and organic staining."""
    n = N
    base = noise(n, 32, 110) * .4 + noise(n, 256, 111, oct=3) * .6
    peb_f = noise(n, 160, 112, oct=1)
    peb = np.clip((peb_f - .72) * 8, 0, 1)
    void = np.clip((noise(n, 200, 113, oct=1) - .84) * 10, 0, 1)
    sand = noise(n, 512, 114, oct=1)
    h = .5 + base * .3 + peb * .35 - void * .4 + (sand - .5) * .2
    lum = .75 + .3 * norm01(base) + (sand - .5) * .35 + peb * .25 - void * .5
    col = np.array([82, 79, 70], float)[None, None] * lum[..., None]
    stain = np.clip((noise(n, 6, 115) - .45) * 3, 0, 1)
    col = mix(col, stain * .45, (58, 66, 40))
    return col, h, 6.0


def main(only=()):
  for name, fn in [("mortar", mortar), ("masonry", masonry), ("paving", paving), ("roofcap", roofcap), ("trim", trim),
                 ("accent", accent), ("wood", wood), ("monolith", monolith), ("rubble", rubble)]:
    if only and name not in only:
        continue
    col, h, s = fn()
    save(name, col, h, s)
    print(name, "ok")
  if not only:                        # joints come from every jointed texture: write only on a full run
    json.dump(JOINTS, open(os.path.join(OUT, "joints.json"), "w"), indent=1)
    print("joints.json ok")


if __name__ == "__main__":
    main(tuple(sys.argv[2:]))          # textures_stone.py <texdir> [names...]: regenerate just those
