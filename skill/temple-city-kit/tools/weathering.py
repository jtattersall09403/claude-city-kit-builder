"""Weathering layer: non-repeating, world-space wear + real moss geometry over an assembled scene.

    python3 weathering.py --kit assets/kit --tex assets/textures --layout layout.json \
        --spec weather_spec.json --out <dir> [--fbx]

It never edits kit pieces. It samples every exposed surface of the placed scene (kit LOD meshes
+ a ray-cast BVH), measures exposure (shelter under ledges, height above the local floor,
facing, concavity, wetness), resolves a wear LEVEL (0 = pristine .. 1 = heavy) from the spec
(global -> regions -> piece types -> single refs, modulated by low-frequency world noise), and
emits two kinds of geometry per spatial cluster:

  WX_<i>_<j>  decals: thin surface-conforming alpha-blended patches (atlas weather_atlas.png):
              drip streaks under ledges, damp tide-lines at wall feet, discolouration blotches,
              algae, sun-bleaching, lichens (orange crust on dry tops, white crust on walls,
              grey-green leafy in shade), calcite runs, soot near sources, moss film.
  MX_<i>_<j>  moss: real geometry with moss.png + moss_fringe.png (alpha-tested fibre cards):
              cushions in inside corners and chips, ropes along mortar joints and cracks,
              mats on ledges/roofs. Colour tint per placement: deep olive when shaded/wet,
              yellow-green in sun, browning when dry.

Skyrim: export the clusters as static NIFs (decals: NiAlphaProperty blend + SLSF Decal /
Dynamic_Decal; moss: alpha test 128, two-sided for the fringe material, vertex colours on).
Shared kit meshes stay shared; only this thin layer is unique per area.
"""
import argparse, json, math, os, random, sys, base64, struct
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import jointmap  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--kit", required=True)
ap.add_argument("--tex", required=True)
ap.add_argument("--layout", required=True)
ap.add_argument("--spec", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--cluster", type=float, default=6.0, help="cluster size in cells")
ap.add_argument("--spacing", type=float, default=22.0, help="surface sampling spacing (units)")
ap.add_argument("--fbx", action="store_true")
a = ap.parse_args()

import trimesh  # noqa: E402
import bpy  # noqa: E402,F401  (provides mathutils)
from mathutils import Vector  # noqa: E402
from mathutils.bvhtree import BVHTree  # noqa: E402

C = 256.0
SPEC = json.load(open(a.spec))
rng = random.Random(SPEC.get("seed", 1))
JOINTS = json.load(open(os.path.join(a.tex, "joints.json")))
FEAT = json.load(open(os.path.join(a.kit, "features.json"))) if os.path.exists(os.path.join(a.kit, "features.json")) else {}
ATLAS = json.load(open(os.path.join(a.tex, "weather_atlas.json")))
LAYOUT = json.load(open(a.layout))
MATIDX = {"Masonry": 0, "Paving": 1, "Trim": 2, "Accent": 3, "RoofCap": 4, "Wood": 5, "Monolith": 6}
LAY = dict(drip=1, damp=1, blotch=1, lichen=1, calcite=1, soot=1, moss_film=1,
           moss_corner=1, moss_joint=1, moss_crack=1, moss_mat=1, moss_chip=1)
LAY.update(SPEC.get("layers", {}))

# ------------------------------------------------------------------ scene
print("loading LOD meshes", flush=True)
LOD = {}
for p in sorted(set(r["p"] for r in LAYOUT)):
    sc = trimesh.load(os.path.join(a.kit, "lod", p + "_LOD.glb"))
    vs, fs, ms = [], [], []
    off = 0
    for g in sc.dump(concatenate=False) if hasattr(sc, "dump") else [sc]:
        mname = getattr(getattr(g.visual, "material", None), "name", "Masonry") or "Masonry"
        vs.append(np.asarray(g.vertices)); fs.append(np.asarray(g.faces) + off)
        ms.append(np.full(len(g.faces), MATIDX.get(mname.split(".")[0], 0)))
        off += len(g.vertices)
    LOD[p] = (np.vstack(vs), np.vstack(fs), np.concatenate(ms))


def xform(r):
    a_ = math.radians(r["r"]); c, s = math.cos(a_), math.sin(a_)
    R = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]]) * r["s"]
    return R, np.array([r["x"], r["y"], r["z"]])


V, F, FM, FR = [], [], [], []
off = 0
for i, r in enumerate(LAYOUT):
    v, f, m = LOD[r["p"]]
    R, t = xform(r)
    V.append(v @ R.T + t); F.append(f + off); FM.append(m); FR.append(np.full(len(f), i))
    off += len(v)
V = np.vstack(V); F = np.vstack(F); FM = np.concatenate(FM); FR = np.concatenate(FR)
# ground plane, so the foot of every wall has a floor
G = 60 * C
gi = len(V)
V = np.vstack([V, [[-G, -G, 0], [G, -G, 0], [G, G, 0], [-G, G, 0]]])
F = np.vstack([F, [[gi, gi + 1, gi + 2], [gi, gi + 2, gi + 3]]])
FM = np.concatenate([FM, [-1, -1]]); FR = np.concatenate([FR, [-1, -1]])
print(f"scene: {len(LAYOUT)} refs, {len(F)} tris", flush=True)
BVH = BVHTree.FromPolygons([tuple(x) for x in V], [tuple(x) for x in F], all_triangles=True)
UP = Vector((0, 0, 1)); DOWN = Vector((0, 0, -1))


def exposed(p, n):
    """True if a surface point is not inside a solid and can see the open world."""
    h = ray(p + n * .5, n, 4000)
    if h[0] is not None and (h[1].dot(n) > 0 or h[3] < 3):
        return False
    return h[0] is None or any(ray(p + n * .5, d, 4000)[0] is None
                               for d in ((n + UP).normalized(), UP, (n * 2 + UP).normalized()))


def ray(o, d, dist):
    loc, nrm, idx, dd = BVH.ray_cast(Vector(o), Vector(d), dist)
    return (loc, nrm, idx, dd) if loc is not None else (None, None, None, None)


# ------------------------------------------------------------------ level field
def vnoise(p, scale, seed=0):
    """Smooth 3D value noise (deterministic hash lattice, trilinear + smoothstep)."""
    q = np.asarray(p, float) / scale
    i0 = [int(math.floor(c)) for c in q]; f = q - np.array(i0)
    f = f * f * (3 - 2 * f)
    acc = 0.0
    for dx in (0, 1):
        for dy in (0, 1):
            for dz in (0, 1):
                h = (i0[0] + dx) * 73856093 ^ (i0[1] + dy) * 19349663 ^ (i0[2] + dz) * 83492791 ^ seed * 2654435761
                h &= 0xffffffff
                hv = ((h * 1103515245 + 12345) & 0x7fffffff) / 0x7fffffff
                w = (f[0] if dx else 1 - f[0]) * (f[1] if dy else 1 - f[1]) * (f[2] if dz else 1 - f[2])
                acc += hv * w
    return acc


def fbm(p, scale, seed=0):
    return (vnoise(p, scale, seed) * .6 + vnoise(p, scale / 2.3, seed + 1) * .28 + vnoise(p, scale / 5.1, seed + 2) * .12)


NZ = SPEC.get("noise", {"scale_cells": 4, "amount": .35})


def level_at(p, ref_i):
    L = SPEC.get("level", .5)
    for reg in SPEC.get("regions", []):
        x0, y0, z0, x1, y1, z1 = [c * C for c in reg["box"]]
        fo = reg.get("falloff", 1.0) * C
        dx = max(x0 - p[0], 0, p[0] - x1); dy = max(y0 - p[1], 0, p[1] - y1); dz = max(z0 - p[2], 0, p[2] - z1)
        d = math.sqrt(dx * dx + dy * dy + dz * dz)
        w = 1.0 if d == 0 else max(0.0, 1 - d / fo) if fo > 0 else 0
        if w > 0:
            L = L * (1 - w) + reg["level"] * w
    if ref_i is not None and ref_i >= 0:
        L += SPEC.get("pieces", {}).get(LAYOUT[ref_i]["p"], 0)
        L = SPEC.get("refs", {}).get(str(ref_i), L)
    L += (fbm(p, NZ["scale_cells"] * C, 7) - .5) * 2 * NZ["amount"]
    return min(1.0, max(0.0, L))


CL = SPEC.get("climate", {})
WET = Vector(CL.get("wet_dir", (0, 1, 0))).normalized()
SUN = Vector(CL.get("sun_dir", (-.35, -.55, .76))).normalized()

# ------------------------------------------------------------------ surface samples
print("sampling exposed surfaces", flush=True)
tri = V[F]
e1 = tri[:, 1] - tri[:, 0]; e2 = tri[:, 2] - tri[:, 0]
cr = np.cross(e1, e2); area = np.linalg.norm(cr, axis=1) / 2
nrm = cr / (np.linalg.norm(cr, axis=1, keepdims=True) + 1e-9)
cand = np.where((FR >= 0) & (nrm[:, 2] > -.3) & (area > 4))[0]
S = []   # samples: dict(p, n, ref, mat, ...)
nprng = np.random.default_rng(SPEC.get("seed", 1))
for fi in cand:
    k = area[fi] / (a.spacing ** 2)
    cnt = int(k) + (1 if nprng.random() < k - int(k) else 0)
    for _ in range(cnt):
        r1, r2 = nprng.random(), nprng.random()
        if r1 + r2 > 1:
            r1, r2 = 1 - r1, 1 - r2
        p = tri[fi, 0] + e1[fi] * r1 + e2[fi] * r2
        n = Vector(nrm[fi])
        pv = Vector(p)
        if pv.z < 1.0:                                   # below ground level
            continue
        h = ray(pv + n * .5, n, 4000)                   # inside a neighbouring block? (exits a solid)
        if h[0] is not None and (h[1].dot(n) > 0 or h[3] < 3):
            continue
        # must see the open world (culled blocks leave sealed cavities inside terraces)
        if h[0] is not None and all(ray(pv + n * .5, d, 4000)[0] is not None
                                    for d in ((n + UP).normalized(), UP, (n * 2 + UP).normalized())):
            continue
        S.append({"p": pv, "n": n, "ref": int(FR[fi]), "mat": int(FM[fi])})
print(f"{len(S)} exposed samples", flush=True)
if os.environ.get("WX_DEBUG"):
    np.save(os.environ["WX_DEBUG"], np.array([[*x["p"], *x["n"], x["ref"]] for x in S]))
    sys.exit(0)

for s in S:
    p, n = s["p"], s["n"]
    s["up"] = n.z
    h = ray(p + n * 1.5, UP, 400)
    s["shelter"] = h[3] if h[0] is not None else 1e9             # distance to an overhang above
    if n.z < .7:
        h = ray(p + n * 3, DOWN, 800)
        s["floor"] = h[3] - 0 if h[0] is not None else p.z
    else:
        s["floor"] = 0.0
    occ = 0
    for d in ((1, 0, .6), (-1, 0, .6), (0, 1, .6), (0, -1, .6), (0, 0, 1)):
        dv = Vector(d).normalized()
        if dv.dot(n) < .05:
            dv = (dv + n).normalized()
        if ray(p + n * 1.5, dv, 140)[0] is not None:
            occ += 1
    s["ao"] = occ / 5
    s["L"] = level_at(p, s["ref"])
    wet = .45 * max(0.0, n.dot(WET)) + .3 * max(0.0, 1 - min(1.0, s["floor"] / 160)) + .35 * s["ao"]
    wet += .2 * (1 if s["shelter"] < 300 and n.z > .7 else 0) + (fbm(p, 1.5 * C, 11) - .5) * .5
    s["wet"] = min(1.0, max(0.0, wet))
    s["sun"] = max(0.0, n.dot(SUN)) * (0 if s["shelter"] < 300 else 1)


# ------------------------------------------------------------------ geometry buffers
class Buf:
    def __init__(self):
        self.P, self.N, self.UV, self.Cc, self.I = [], [], [], [], []

    def vert(self, p, n, uv, c):
        self.P.append(tuple(p)); self.N.append(tuple(n)); self.UV.append(tuple(uv)); self.Cc.append(tuple(c))
        return len(self.P) - 1

    def tri(self, a_, b, c):
        self.I.append((a_, b, c))


CLUSTERS = {}


def buf(kind, mat, p):
    key = (kind, int(math.floor(p[0] / (a.cluster * C))), int(math.floor(p[1] / (a.cluster * C))))
    return CLUSTERS.setdefault(key, {}).setdefault(mat, Buf())


def frame(n):
    if abs(n.z) > .7:
        t1 = Vector((math.cos(rng.uniform(0, 6.283)), 0, 0)); t1.y = math.sqrt(max(0, 1 - t1.x ** 2))
        t1 = (t1 - n * t1.dot(n)).normalized()
    else:
        t1 = n.cross(UP).normalized()
    t2 = n.cross(t1).normalized()
    return t1, t2


def conform(q, n, lift=.3, maxd=10):
    """Project point q onto the surface along -n. Returns (point, normal) or (None, None)."""
    h = ray(q + n * 4, -n, maxd + 4)
    if h[0] is None or h[1].dot(n) < .85:
        return None, None
    return h[0] + h[1] * lift, h[1]


# ------------------------------------------------------------------ decals
SLOT = {nm: i for i, nm in enumerate(ATLAS["slots"]) if nm}
GRIDN = ATLAS["grid"]


def decal(anchor, n, slot, w, h, opacity, align="center", up_dir=None, tint=(1, 1, 1)):
    """Surface-conforming grid. align: 'center' | 'top' (hangs down from anchor) | 'bottom'."""
    if up_dir is not None:
        t2 = up_dir; t1 = n.cross(t2).normalized(); t2 = t1.cross(n).normalized()
        t1 = -t1
    else:
        t1, t2 = frame(n)
    if align == "top":
        o = anchor - t2 * h
    elif align == "bottom":
        o = anchor
    else:
        o = anchor - t2 * (h / 2)
    o = o - t1 * (w / 2)
    nx = max(2, min(7, int(w / 22))); ny = max(2, min(9, int(h / 22)))
    si = SLOT[slot]; r_, c_ = divmod(si, GRIDN)
    ins = .004
    flip = rng.random() < .5
    b = buf("WX", "WeatherDecal", anchor)
    idx = {}
    for j in range(ny + 1):
        for i in range(nx + 1):
            q = o + t1 * (w * i / nx) + t2 * (h * j / ny)
            cp, cn = conform(q, n, lift=.35)
            alpha = opacity
            if cp is None:
                cp, cn, alpha = q + n * .35, n, 0.0
            u = i / nx if not flip else 1 - i / nx
            v = j / ny
            U = (c_ + ins + u * (1 - 2 * ins)) / GRIDN
            Vv = 1 - (r_ + ins + (1 - v) * (1 - 2 * ins)) / GRIDN      # glTF/Blender v
            idx[i, j] = b.vert(cp, cn, (U, Vv), (*tint, alpha))
    for j in range(ny):
        for i in range(nx):
            q = [idx[i, j], idx[i + 1, j], idx[i + 1, j + 1], idx[i, j + 1]]
            if all(b.Cc[k][3] == 0 for k in q):
                continue
            b.tri(q[0], q[1], q[2]); b.tri(q[0], q[2], q[3])


# ------------------------------------------------------------------ moss pieces
def moss_tint(s):
    """Palette pick by exposure: shade/wet -> deep olive, sun -> yellow-green, dry -> browning."""
    wet, sun = s["wet"], s["sun"]
    t = np.array([.80, .88, .78]) * wet + np.array([1.12, 1.08, .82]) * sun * (1 - wet) + np.array([1, 1, 1]) * (1 - wet) * (1 - sun)
    if wet < .25 and sun > .5:
        t = t * .6 + np.array([1.1, .98, .78]) * .4
    t = t * np.array([.82, .84, .8]) * rng.uniform(.9, 1.06)     # keep moss in a natural, slightly dull olive range
    return tuple(float(x) for x in t)


def fringe_cards(b, pts, ns, height, tint, lean=.35):
    """Fibre cards standing on a polyline: breaks up the silhouette like real moss tufts."""
    acc = 0.0
    for k in range(len(pts) - 1):
        p0, p1 = pts[k], pts[k + 1]
        n0, n1 = ns[k], ns[k + 1]
        L = (p1 - p0).length
        if L < .5:
            continue
        d = (p1 - p0).normalized()
        side = n0.cross(d).normalized()
        hh0 = height * rng.uniform(.6, 1.2); hh1 = height * rng.uniform(.6, 1.2)
        u0, u1 = acc / 14, (acc + L) / 14
        acc += L
        for sgn in (1, -1):
            out = side * sgn * lean
            a0 = b.vert(p0 - n0 * .5, n0, (u0, 0), (*tint, 1)); a1 = b.vert(p1 - n1 * .5, n1, (u1, 0), (*tint, 1))
            a2 = b.vert(p1 + (n1 + out).normalized() * hh1, n1, (u1, 1), (*tint, 1))
            a3 = b.vert(p0 + (n0 + out).normalized() * hh0, n0, (u0, 1), (*tint, 1))
            b.tri(a0, a1, a2); b.tri(a0, a2, a3)


def moss_rope(pts, ns, width, height, tint):
    """Moss growing out of a joint/crack: a half-tube bulging off the surface + fringe cards."""
    if len(pts) < 2:
        return
    b = buf("MX", "Moss", pts[0]); bf = buf("MX", "MossFringe", pts[0])
    ring = 4
    rows = []
    acc = 0.0
    for k, (p, n) in enumerate(zip(pts, ns)):
        if k:
            acc += (p - pts[k - 1]).length
        d = (pts[min(k + 1, len(pts) - 1)] - pts[max(k - 1, 0)]).normalized()
        side = n.cross(d).normalized()
        taper = min(1.0, min(k, len(pts) - 1 - k) / 2 + .35)
        wv = width * taper * rng.uniform(.75, 1.25); hv = height * taper * rng.uniform(.6, 1.3)
        row = []
        for i in range(ring + 1):
            th = math.pi * i / ring
            q = p + side * math.cos(th) * wv + n * (math.sin(th) * hv - .6)
            nn = (side * math.cos(th) + n * math.sin(th)).normalized()
            row.append(b.vert(q, nn, (acc / 16, i / ring * wv / 8), (*tint, 1)))
        rows.append(row)
    for k in range(len(rows) - 1):
        for i in range(ring):
            q = [rows[k][i], rows[k][i + 1], rows[k + 1][i + 1], rows[k + 1][i]]
            b.tri(q[0], q[2], q[1]); b.tri(q[0], q[3], q[2])
    tips = [p + n * height * .7 for p, n in zip(pts, ns)]
    fringe_cards(bf, tips, ns, height * 1.1, tint)


def moss_cushion(p, n, r, hgt, tint):
    """Dome of moss (lat-long), lumpy outline, sunk slightly; fringe ring for a soft silhouette."""
    b = buf("MX", "Moss", p); bf = buf("MX", "MossFringe", p)
    t1, t2 = frame(n)
    seg, rings = 10, 4
    lob = [rng.uniform(.7, 1.25) for _ in range(seg)]
    top = b.vert(p + n * hgt, n, (.5, .5), (*tint, 1))
    prev = None; base_ring = []
    for j in range(1, rings + 1):
        ph = (math.pi / 2) * j / rings
        cur = []
        for i in range(seg):
            th = 2 * math.pi * i / seg
            rr = r * math.sin(ph) * (lob[i] * .7 + lob[(i + 1) % seg] * .3) * rng.uniform(.9, 1.1)
            q = p + (t1 * math.cos(th) + t2 * math.sin(th)) * rr + n * (hgt * math.cos(ph) - (1.2 if j == rings else 0))
            nn = ((t1 * math.cos(th) + t2 * math.sin(th)) * math.sin(ph) + n * math.cos(ph)).normalized()
            cur.append(b.vert(q, nn, (q.dot(t1) / 24, q.dot(t2) / 24), (*tint, 1)))
            if j == rings:
                base_ring.append((q + n * 1.0, nn))
        if prev is None:
            for i in range(seg):
                b.tri(top, cur[i], cur[(i + 1) % seg])
        else:
            for i in range(seg):
                q4 = [prev[i], cur[i], cur[(i + 1) % seg], prev[(i + 1) % seg]]
                b.tri(q4[0], q4[1], q4[2]); b.tri(q4[0], q4[2], q4[3])
        prev = cur
    pts = [q for q, _ in base_ring] + [base_ring[0][0]]
    fringe_cards(bf, pts, [n] * len(pts), max(2.0, hgt * .45), tint, lean=.9)


def moss_mat(p, n, R, thick, tint):
    """Lumpy moss mat on a (near-)flat top: heightfield on a 3u grid inside a noisy blob outline,
    conformed to the stone (stops at edges, never overhangs), tapered to a sunk rim, with
    crevice-dark / tip-light vertex colour so the cushions read under any light."""
    b = buf("MX", "Moss", p)
    t1, t2 = frame(n)
    st = 3.0
    m = int(R / st) + 1
    seed = rng.random() * 100
    def rim(i, j):
        th = math.atan2(j, i)
        return R * (.72 + .28 * fbm((math.cos(th) * 3 + seed, math.sin(th) * 3, 0), 1.3, 3))
    verts = {}
    for i in range(-m, m + 1):
        for j in range(-m, m + 1):
            d = math.hypot(i * st, j * st); rr = rim(i, j)
            if d > rr + st:
                continue
            q = p + t1 * (i * st) + t2 * (j * st)
            cp, cn = conform(q, n, lift=0, maxd=5)
            if cp is None:
                continue
            f = min(1.0, max(0.0, (rr - d) / max(4.0, rr * .45)))          # 0 at rim -> 1 inside
            lump = fbm((i * .37 + seed, j * .37, 0), 1.0, 5)
            hgt = thick * (f ** .6) * (.55 + .9 * lump) - (.6 if f == 0 else 0)
            shade = .72 + .5 * lump * f
            c = (tint[0] * shade, tint[1] * shade, tint[2] * shade, 1)
            verts[i, j] = (cp + cn * hgt, cn, cp)
    idx = {}
    for k, (q, cn, cp) in verts.items():
        idx[k] = b.vert(q, cn, (cp.dot(t1) / 24, cp.dot(t2) / 24), (tint[0], tint[1], tint[2], 1))
    # per-vertex colour after the fact (needs lump value): recompute cheaply from height above stone
    for k, (q, cn, cp) in verts.items():
        h = (q - cp).dot(cn)
        sh = .7 + .55 * min(1.0, max(0.0, h / max(thick, .5)))
        b.Cc[idx[k]] = (tint[0] * sh, tint[1] * sh, tint[2] * sh, 1)
    for i in range(-m, m):
        for j in range(-m, m):
            q = [(i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)]
            if all(k in idx for k in q):
                a0, a1, a2, a3 = (idx[k] for k in q)
                b.tri(a0, a1, a2); b.tri(a0, a2, a3)
    # smooth normals from the heightfield so lumps shade
    for (i, j), vi in idx.items():
        px = verts.get((i + 1, j), verts[i, j])[0] - verts.get((i - 1, j), verts[i, j])[0]
        py = verts.get((i, j + 1), verts[i, j])[0] - verts.get((i, j - 1), verts[i, j])[0]
        nn = px.cross(py)
        if nn.length > 1e-6:
            nn.normalize()
            if nn.dot(n) < 0:
                nn = -nn
            b.N[vi] = tuple(nn)
    # fringe cards along the outline for a soft, fibrous edge
    ring = []
    for k in range(24):
        th = 2 * math.pi * k / 24
        rr = rim(math.cos(th), math.sin(th)) * .9
        q = p + (t1 * math.cos(th) + t2 * math.sin(th)) * rr
        cp, cn = conform(q, n, lift=0, maxd=5)
        if cp is not None:
            ring.append((cp, cn))
    if len(ring) > 4:
        bf = buf("MX", "MossFringe", p)
        fringe_cards(bf, [r_[0] for r_ in ring] + [ring[0][0]], [r_[1] for r_ in ring] + [ring[0][1]],
                     max(1.5, thick * .7), tint, lean=.9)


# ------------------------------------------------------------------ placement rules
def chance(x):
    return rng.random() < x


spaced = {}


def free(kind, p, dist):
    """Poisson-ish thinning per layer so patches don't pile up."""
    key = (kind, int(p.x // dist), int(p.y // dist), int(p.z // dist))
    if key in spaced:
        return False
    spaced[key] = 1
    return True


SOOT = [Vector([c * C for c in s["at"]]) for s in SPEC.get("sources", {}).get("soot", [])]
SOOT_R = [s.get("radius", 2) * C for s in SPEC.get("sources", {}).get("soot", [])]
cnt = {}


def bump(k):
    cnt[k] = cnt.get(k, 0) + 1


print("placing decals + moss", flush=True)
for s in S:
    p, n, L, wet = s["p"], s["n"], s["L"], s["wet"]
    if L <= 0.02:
        continue
    vertical = abs(n.z) < .3
    top = n.z > .9
    # drips: right under a ledge/cornice on a vertical face
    if vertical and s["shelter"] < 26 and chance(.55 * L * LAY["drip"]) and free("drip", p, 120):
        slot = "drip_algal" if wet > .55 else ("calcite" if chance(.12 * LAY["calcite"]) else "drip")
        decal(p + UP * s["shelter"] * .8, n, slot, rng.uniform(40, 110), rng.uniform(70, 160 + 160 * L),
              min(1, .35 + .6 * L), align="top", up_dir=UP); bump(slot)
    # damp tide-line at wall feet
    if vertical and s["floor"] < 24 and chance(.35 * (L + wet) / 2 * LAY["damp"]) and free("damp", p, 260):
        decal(p - UP * (s["floor"] - 1), n, "damp", rng.uniform(110, 220), rng.uniform(40, 70 + 80 * wet),
              min(1, .3 + .6 * L * (.5 + wet)), align="bottom", up_dir=UP); bump("damp")
    # broad discolouration: blotch / algae / bleach (breaks texture tiling at distance)
    if chance(.10 * L * LAY["blotch"]) and free("blotch", p, 320):
        slot = "algae" if wet > .6 else ("bleach" if s["sun"] > .6 and wet < .3 else "blotch")
        sz = rng.uniform(90, 260)
        decal(p, n, slot, sz, sz * rng.uniform(.7, 1.3), min(1, .25 + .55 * L)); bump(slot)
    # large-scale wash over whole faces: the main defence against visible texture tiling
    if vertical and chance(.12 * (.3 + L) * LAY.get("wash", 1)) and free("wash", p, 260):
        top_h = s["shelter"] if s["shelter"] < 600 else rng.uniform(120, 300)
        decal(p + UP * min(top_h * .9, 240), n, "wash", rng.uniform(220, 420), rng.uniform(220, 420),
              min(1, .35 + .6 * L), align="top", up_dir=UP); bump("wash")
    if top and chance(.06 * (.3 + L)) and free("washtop", p, 300):
        sz = rng.uniform(200, 420)
        decal(p, n, "blotch" if wet < .55 else "algae", sz, sz, min(1, .25 + .5 * L)); bump("blotch_top")
    # lichens: orange crust on dry sunny tops & edges, white crust on dry walls, green leafy in shade
    if chance(.10 * L * LAY["lichen"]) and free("lichen", p, 150):
        if top and wet < .4 and s["sun"] > .5 and chance(.45):
            slot = "lichen_orange"
        elif wet < .5:
            slot = "lichen_white" if chance(.8) else "lichen_green"
        else:
            slot = "lichen_green"
        sz = rng.uniform(26, 60 + 40 * L) * (.7 if slot == "lichen_orange" else 1)
        decal(p, n, slot, sz, sz, min(1, .55 + .45 * L)); bump(slot)
    # moss film on wet faces
    if wet > .5 and chance(.12 * L * LAY["moss_film"]) and free("film", p, 240):
        sz = rng.uniform(60, 150)
        decal(p, n, "moss_film", sz, sz, min(1, .3 + .6 * L * wet)); bump("moss_film")
    # soot near sources
    for sp, sr in zip(SOOT, SOOT_R):
        if vertical and (p - sp).length < sr and chance(.5 * LAY["soot"]) and free("soot", p, 120):
            decal(p, n, "soot", rng.uniform(70, 140), rng.uniform(90, 200), .75, align="bottom", up_dir=UP); bump("soot")
    # --- moss geometry
    mL = L * (.35 + .9 * wet)
    if vertical and s["floor"] < 10 and chance(.8 * mL * LAY["moss_corner"]) and free("corner", p, 90):
        along = n.cross(UP).normalized()
        fl = ray(p + n * 4, DOWN, 30)
        if fl[0] is not None:
            wdt = rng.uniform(2.5, 4 + 8 * mL)
            base = fl[0] + n * (wdt * .5 - 4)
            half = rng.uniform(20, 40 + 110 * mL)
            pts, ns = [], []
            for k in range(-int(half / 6), int(half / 6) + 1):
                q = base + along * (k * 6) + n * rng.uniform(-.5, 1.2)
                cp, cn = conform(q, UP, lift=0, maxd=8)
                if cp is None or ray(cp + UP * 3, -n, wdt + 8)[0] is None:
                    if pts:
                        break
                    continue
                pts.append(cp); ns.append(cn)
            if len(pts) > 2:
                moss_rope(pts, ns, wdt, rng.uniform(2, 3 + 6 * mL), moss_tint(s)); bump("moss_foot")
    if top:
        # inside corner: a wall rises right beside this floor point -> a continuous moss strip
        for d in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0)):
            h = ray(p + n * 3, Vector(d), 22)
            if h[0] is not None and abs(h[1].z) < .3:
                if chance(.75 * mL * LAY["moss_corner"]) and free("corner", p, 90):
                    wn = h[1]                                   # wall normal (points back at us)
                    along = wn.cross(UP).normalized()
                    wdt = rng.uniform(2.5, 3.5 + 3.5 * mL)
                    base = h[0] + wn * (wdt * .55)
                    base.z = p.z
                    half = rng.uniform(15, 30 + 90 * mL)
                    pts, ns = [], []
                    for k in range(-int(half / 6), int(half / 6) + 1):
                        q = base + along * (k * 6) + wn * rng.uniform(-.6, .9)
                        cp, cn = conform(q, n, lift=0, maxd=6)
                        if cp is None or ray(cp + UP * 3, -wn, wdt + 6)[0] is None:   # floor or wall ends
                            if pts:
                                break
                            continue
                        pts.append(cp); ns.append(cn)
                    if len(pts) > 2:
                        moss_rope(pts, ns, wdt, rng.uniform(1.8, 2.5 + 3.5 * mL), moss_tint(s))
                        bump("moss_corner")
                        if chance(.35):
                            k = rng.randrange(len(pts))
                            moss_cushion(pts[k], n, wdt * rng.uniform(1.2, 2), rng.uniform(2.5, 4 + 3 * mL), moss_tint(s))
                break
        # ledge / roof mats near drop-offs
        edge = False
        for d in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0)):
            q = p + Vector(d) * 18
            if ray(q + n * 2, DOWN, 8)[0] is None:
                edge = True; break
        if (edge or s["shelter"] < 400) and chance(.18 * mL * LAY["moss_mat"]) and free("mat", p, 150):
            moss_mat(p, n, rng.uniform(18, 30 + 40 * mL), rng.uniform(1.5, 2.5 + 2.5 * mL), moss_tint(s)); bump("moss_mat")
    # mortar-joint moss on wet faces of jointed materials
    if s["mat"] in jointmap.JOINT_MATS and wet > .35 and chance(.22 * mL * LAY["moss_joint"]) and free("joint", p, 96):
        r = LAYOUT[s["ref"]]
        R, t = xform(r)
        lp = np.linalg.solve(R, np.array(p) - t); ln = np.linalg.solve(R, np.array(n)); ln /= np.linalg.norm(ln)
        if np.abs(ln).max() > .99:
            ax = int(np.argmax(np.abs(ln)))
            fw, inv = jointmap.face_maps(ln, lp[ax])
            u, v = fw(lp)
            segs = jointmap.joint_segments(JOINTS[jointmap.JOINT_MATS[s["mat"]]], u - 50, u + 50, v - 50, v + 50)
            if segs:
                def dist(sg):
                    (x0, y0), (x1, y1) = sg
                    return math.hypot(min(max(u, x0), x1) - u, min(max(v, y0), y1) - v)
                (x0, y0), (x1, y1) = min(segs, key=dist)
                L_ = rng.uniform(16, 40 + 60 * mL)
                if abs(y1 - y0) < 1e-6:
                    a0 = max(x0, u - L_ / 2); a1 = min(x1, u + L_ / 2); pa, pb = (a0, y0), (a1, y0)
                else:
                    a0 = max(y0, v - L_ / 2); a1 = min(y1, v + L_ / 2); pa, pb = (x0, a0), (x0, a1)
                k = max(2, int(math.hypot(pb[0] - pa[0], pb[1] - pa[1]) / 6))
                pts, ns = [], []
                for i in range(k + 1):
                    uu = pa[0] + (pb[0] - pa[0]) * i / k; vv = pa[1] + (pb[1] - pa[1]) * i / k
                    wp = Vector(R @ np.array(inv(uu, vv)) + t)
                    cp, cn = conform(wp, n, lift=0, maxd=6)
                    if cp is None:
                        break
                    pts.append(cp); ns.append(cn)
                if len(pts) > 2:
                    moss_rope(pts, ns, rng.uniform(1.6, 2.6), rng.uniform(1.2, 2.2 + 1.5 * mL), moss_tint(s))
                    bump("moss_joint")

# cracks + chips from the kit's feature records
print("moss in cracks/chips", flush=True)
for i, r in enumerate(LAYOUT):
    fe = FEAT.get(r["p"])
    if not fe:
        continue
    R, t = xform(r)
    for ck in fe.get("cracks", []):
        pw = [Vector(R @ np.array(q) + t) for q in ck["pts"]]
        nw = Vector(R @ np.array(ck["n"])).normalized()
        if nw.z < -.3:
            continue
        L = level_at(pw[0], i)
        if not exposed(pw[0], nw):
            continue
        wet = min(1, .45 * max(0, nw.dot(WET)) + .35 + (fbm(pw[0], 1.5 * C, 11) - .5) * .5)
        if chance(.7 * L * (.4 + wet) * LAY["moss_crack"]):
            pts, ns = [], []
            for k in range(len(pw) - 1):
                for j in range(3):
                    q = pw[k].lerp(pw[k + 1], j / 3)
                    cp, cn = conform(q, nw, lift=0, maxd=8)
                    if cp is not None:
                        pts.append(cp); ns.append(cn)
            if len(pts) > 2:
                s = {"wet": wet, "sun": max(0, nw.dot(SUN))}
                moss_rope(pts, ns, rng.uniform(1.4, 2.4), rng.uniform(1.2, 2.6 + 2 * L), moss_tint(s)); bump("moss_crack")
    for ch in fe.get("chips", []):
        pw = Vector(R @ np.array(ch[:3]) + t); nw = Vector(R @ np.array(ch[3:])).normalized()
        L = level_at(pw, i)
        if chance(.06 * L * LAY["moss_chip"]) and exposed(pw, nw):
            h = ray(pw + nw * 6, -nw, 14)
            if h[0] is not None:
                s = {"wet": .6, "sun": max(0, nw.dot(SUN))}
                moss_cushion(h[0] - h[1] * .8, h[1], rng.uniform(3, 5.5), rng.uniform(.8, 1.6), moss_tint(s)); bump("moss_chip")
print("placed:", json.dumps(cnt), flush=True)


# ------------------------------------------------------------------ export (glTF json, embedded)
def write_gltf(path, mats):
    binv = bytearray(); views = []; accs = []; meshes_prims = []; materials = []
    def add(arr, target, comp, typ, minmax=False, normalized=False, stride=None):
        nonlocal binv
        while len(binv) % 4:
            binv += b"\0"
        off = len(binv)
        if stride:                                   # pad each element to a 4-byte stride
            k = arr.shape[1]; padded = np.zeros((arr.shape[0], stride), arr.dtype); padded[:, :k] = arr
            data = padded.tobytes()
        else:
            data = arr.tobytes()
        binv += data
        bv = {"buffer": 0, "byteOffset": off, "byteLength": len(data)}
        if target:
            bv["target"] = target
        if stride:
            bv["byteStride"] = stride
        views.append(bv)
        acc = {"bufferView": len(views) - 1, "componentType": comp, "count": int(arr.shape[0]), "type": typ}
        if normalized:
            acc["normalized"] = True
        if minmax:
            acc["min"] = arr.min(0).tolist(); acc["max"] = arr.max(0).tolist()
        accs.append(acc)
        return len(accs) - 1
    for mi, (mname, b) in enumerate(mats.items()):
        if not b.I:
            continue
        P = np.array(b.P, np.float32); N = np.array(b.N, np.float32)
        N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-6)
        UV = np.array(b.UV, np.float32); UV[:, 1] = 1 - UV[:, 1]          # Blender v -> glTF v
        Cc = np.array(b.Cc, np.float32); Cc[:, 3] = np.clip(Cc[:, 3] * 1.25, 0, 1.25)
        I = np.array(b.I, np.uint32).reshape(-1)
        N8 = np.round(N * 127).astype(np.int8)                         # KHR_mesh_quantization
        C8 = np.round(np.clip(Cc / 1.25, 0, 1) * 255).astype(np.uint8)  # tints up to 1.25 -> viewer x1.25
        attrs = {"POSITION": add(P, 34962, 5126, "VEC3", True),
                 "NORMAL": add(N8, 34962, 5120, "VEC3", normalized=True, stride=4),
                 "TEXCOORD_0": add(UV, 34962, 5126, "VEC2"),
                 "COLOR_0": add(C8, 34962, 5121, "VEC4", normalized=True)}
        ind = add(I, 34963, 5125, "SCALAR")
        materials.append({"name": mname, "alphaMode": "BLEND" if mname == "WeatherDecal" else "MASK",
                          "doubleSided": mname == "MossFringe"})
        meshes_prims.append({"attributes": attrs, "indices": ind, "material": len(materials) - 1})
    if not meshes_prims:
        return 0
    g = {"asset": {"version": "2.0", "generator": "temple-city-kit weathering.py"},
         "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0, "name": os.path.basename(path)}],
         "meshes": [{"primitives": meshes_prims, "name": os.path.basename(path)}], "materials": materials,
         "buffers": [{"byteLength": len(binv), "uri": "data:application/octet-stream;base64," + base64.b64encode(bytes(binv)).decode()}],
         "bufferViews": views, "accessors": accs, "extensionsUsed": ["KHR_mesh_quantization"],
         "extensionsRequired": ["KHR_mesh_quantization"]}
    json.dump(g, open(path + ".gltf.json", "w"), separators=(",", ":"))
    return sum(len(b.I) for b in mats.values())


os.makedirs(a.out, exist_ok=True)
index = []
tot = 0
for (kind, i, j), mats in sorted(CLUSTERS.items()):
    name = f"{kind}_{i}_{j}"
    n_ = write_gltf(os.path.join(a.out, name), mats)
    if n_:
        index.append({"file": name + ".gltf.json", "kind": kind, "tris": n_})
        tot += n_
json.dump({"spec": os.path.basename(a.spec), "counts": cnt, "files": index, "tris": tot},
          open(os.path.join(a.out, "weathering.json"), "w"), indent=1)
print(f"wrote {len(index)} cluster files, {tot} tris", flush=True)

if a.fbx:
    import bpy as _b
    for e in index:
        _b.ops.wm.read_factory_settings(use_empty=True)
        src = os.path.join(a.out, e["file"])
        tmp = src.replace(".gltf.json", ".gltf")
        open(tmp, "w").write(open(src).read())
        _b.ops.import_scene.gltf(filepath=tmp)
        _b.ops.export_scene.fbx(filepath=src.replace(".gltf.json", ".fbx"), use_selection=False,
                                colors_type="LINEAR")
        os.remove(tmp)
    print("fbx written", flush=True)
