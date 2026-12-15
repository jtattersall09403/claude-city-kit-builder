"""Procedural, tileable texture sets for the kit (no external assets).

For each material: <name>.png (albedo) and <name>_n.png (tangent-space normal, OpenGL +Y).
Stone sets are 1024 px per 256 Skyrim units (one grid cell, 3.66 m) - the texel density of
vanilla Skyrim architecture. Everything is periodic so it tiles seamlessly.
"""
import numpy as np
from PIL import Image
from scipy import ndimage
import os, sys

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


def save(name, rgb, h, strength):
    Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8)).save(os.path.join(OUT, name + ".png"))
    Image.fromarray(normal_map(h, strength)).save(os.path.join(OUT, name + "_n.png"))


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
    pits = (noise(n, 96, seed + 7, oct=2) > .8) * .2
    crack = np.abs(noise(n, 10, seed + 8, oct=5) - .5) < .006
    h = h - pits * prof * .6 - crack * .2 * prof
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
    h, wid, prof = stone_field(ids, t, warp=6, joint=2.2, bevel=22, seed=30)
    col = stone_color((134, 131, 116), .34, n, h, prof, t[wid], 31)
    cav = np.clip(1 - blur(h, 5) * 1.5, 0, 1)
    col = mix(col, cav * .35 + streaks(n, 32) * .22, (70, 66, 52))
    speck = (noise(n, 256, 36, oct=1) > .7) * .25
    col *= (1 - speck * .5 + (noise(n, 128, 37, oct=2) - .5) * .25)[..., None]
    moss = np.clip((noise(n, 5, 34) - .55) * 4, 0, 1) * np.clip(1.3 - prof * 1.3, 0, 1) * .8
    col = mix(col, moss, (72, 90, 42))
    col *= np.clip(blur(h, 2.5) * 1.3, .4, 1)[..., None]
    j = prof == 0
    col[j] = np.array([56, 54, 44]) * (0.8 + .4 * noise(n, 64, 35, oct=2)[j, None])
    return col, h, 6.0


def paving():
    n = N
    ids, t = bond(n, 6, 140, 300, 41)
    h, wid, prof = stone_field(ids, t, warp=9, joint=3, bevel=10, seed=40)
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
    h, wid, prof = stone_field(ids, t, warp=10, joint=3, bevel=26, seed=50)
    col = stone_color((130, 129, 120), .18, n, h, prof, t[wid], 52)
    col = mix(col, np.clip(1 - blur(h, 6) * 1.4, 0, 1) * .4, (70, 66, 54))
    col = mix(col, np.clip((noise(n, 4, 54) - .52) * 3.5, 0, 1) * .75, (76, 94, 46))
    lichen = (noise(n, 128, 55, oct=2) > .72) * (noise(n, 8, 56) > .55) * .45
    col = mix(col, lichen.astype(float), (176, 174, 146))
    col *= np.clip(blur(h, 3) * 1.3, .45, 1)[..., None]
    col[prof == 0] = np.array([58, 58, 46])
    return col, h, 4.0


def trim():
    """Carved frieze: stepped fret (greca) between two rails; 4 motifs per tile, fitted to band."""
    n = N
    yy, xx = np.mgrid[0:n, 0:n] / n
    u = (xx % .25) / .25; v = yy
    R = lambda u0, u1, v0, v1: (u > u0) & (u < u1) & (v > v0) & (v < v1)
    m = np.zeros((n, n))
    m[(v < .1) | (v > .9)] = 1
    m[R(.06, .94, .2, .8) & ~R(.17, .83, .32, .68)] = 1
    m[R(.83, .94, .44, .56)] = 0
    m[R(.17, .62, .44, .52)] = 1
    m[R(.52, .62, .44, .62)] = 1
    m[R(.30, .62, .56, .62)] = 0
    m[R(.30, .40, .52, .62)] = 0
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
    return col, h, 7.0


def accent():
    """Carved glyph roundel (mask face), ochre paint surviving in the recesses."""
    n = 512
    yy, xx = np.mgrid[0:n, 0:n] / n - .5
    r = np.hypot(xx, yy)
    h = np.zeros((n, n))
    h[r < .47] = .55
    h[(r > .36) & (r < .41)] = .25
    h[(r > .41) & (r < .47)] = .8
    h[(np.abs(xx) < .2) & (np.abs(yy + .02) < .25)] = .9
    for ex in (-.09, .09):
        h[np.hypot(xx - ex, yy + .08) < .05] = .45
    h[(np.abs(xx) < .1) & (np.abs(yy - .12) < .025)] = .4
    h[(np.abs(xx) < .03) & (yy > -.02) & (yy < .08)] = 1.0
    for k in range(8):
        a = k * np.pi / 4
        h[np.hypot(xx - .44 * np.cos(a), yy - .44 * np.sin(a)) < .025] = 1
    h = blur(h, 2) + noise(n, 32, 70) * .08
    stone = np.array([132, 130, 118]) * (0.8 + .3 * noise(n, 16, 71))[..., None]
    paint = np.array([190, 108, 44]) * (0.85 + .2 * noise(n, 32, 72))[..., None]
    keep = np.clip((noise(n, 48, 73, oct=3) - .3) * 3, 0, 1) * (r < .47) * np.clip(1.5 - h, 0, 1)
    col = stone * (1 - keep[..., None]) + paint * keep[..., None]
    col *= np.clip(blur(h, 4) * .8 + .55, .45, 1.1)[..., None]
    return col, h, 8.0


def wood():
    n = 512
    yy, xx = np.mgrid[0:n, 0:n].astype(float)
    pl = xx // 128
    grain = np.sin((xx % 128) / 0.9 + noise(n, 4, 80) * 12 + pl * 3) * .5 + .5
    h = .6 + grain * .15 + noise(n, 64, 81, oct=3) * .1
    gap = (xx % 128) < 3
    h[gap] = 0
    band = ((yy > 70) & (yy < 96)) | ((yy > 410) & (yy < 436))
    h[band] = .95
    cx = (xx % 128) - 64
    rivet = band & ((cx ** 2 + (yy - 83) ** 2 < 40) | (cx ** 2 + (yy - 423) ** 2 < 40))
    h[rivet] = 1.2
    h = blur(h, 1)
    col = np.array([84, 58, 38], float) * (0.7 + .35 * grain[..., None] + .1 * (pl[..., None] % 2))
    col[gap] = [30, 20, 12]
    iron = np.array([56, 52, 50]) * (0.8 + .4 * noise(n, 32, 82))[..., None]
    rust = np.clip((noise(n, 24, 83) - .5) * 3, 0, 1)[..., None]
    iron = iron * (1 - rust * .6) + np.array([110, 60, 30]) * rust * .6
    col[band] = iron[band]
    return col, h, 4.0


for name, fn in [("masonry", masonry), ("paving", paving), ("roofcap", roofcap), ("trim", trim),
                 ("accent", accent), ("wood", wood)]:
    col, h, s = fn()
    save(name, col, h, s)
    print(name, "ok")
