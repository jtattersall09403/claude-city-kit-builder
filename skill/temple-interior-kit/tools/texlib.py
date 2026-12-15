"""Texture helpers shared by the interior texture generator (periodic noise, bonded stonework,
normal maps). Vendored from the exterior kit's textures_stone.py so this skill stands alone."""
import numpy as np
from PIL import Image
from scipy import ndimage
import os

N = 1024
OUT = "textures"
JOINTS = {}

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


def stone_field(ids, table, warp, joint, bevel, seed, cracks=.2):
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
    h = h - pits * prof * .6 - crack * cracks * prof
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


