"""Plant dressing layer: hand-authored, applied on top of the finished (and weathered) scene.
Never edits kit pieces; plants get NO collision.

    python3 plants.py --kit assets/kit --tex assets/textures --layout layout.json \
        --spec dressing_spec.json --out <dir> [--lib-only] [--fbx]

Outputs in <dir>:
  lib/PL_*.gltf.json      reusable plant pieces (Skyrim: one STAT/FLOR each, placed by reference)
  plants_layout.json      refs of library plants  [{p, x, y, z, r, s}]  (same format as the kit)
  IV_<i>_<j>.gltf.json    procedurally grown ivy, clustered in 6x6-cell blocks (unique statics)
  plants.json             index + stats

Spec operations (all coordinates in cells, 1 cell = 256u; see reference/dressing.md):
  {"op": "drape",  "from": [x,y,z], "to": [x,y,z], "out": [dx,dy], "length": [min,max] cells,
                   "density": strands per cell, "seed": n}
      ivy rooted on a top surface near a ledge, creeping to the edge and falling as curtains.
  {"op": "climb",  "at": [x,y], "z": z | "ground", "face": [dx,dy], "height": cells, "stems": n, "spread": cells}
      ivy rooted at a wall foot, climbing and branching up the face, wrapping over edges.
  {"op": "wrap",   "at": [x,y], "z": z, "height": cells, "stems": n}
      vine spiralling up a column/pier.
  {"op": "cover",  "box": [x0,y0,z0,x1,y1,z1], "density": seeds per cell^2, "length": cells}
      creeping ivy over top surfaces in a box, spilling over every edge it reaches.
  {"op": "scatter","box": [...], "plants": {"PL_Fern": w, ...}, "count": n,
                   "where": "wall_foot" | "ground" | "top" | "any", "scale": [min,max]}
  {"op": "place",  "plant": "PL_Palmetto", "at": [x,y,z] | [x,y], "r": deg, "s": scale}
      [x, y] stands the plant on the first surface below (terrain, terrace, roof...).
"""
import argparse, json, math, os, random, sys
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
ap = argparse.ArgumentParser()
ap.add_argument("--kit"); ap.add_argument("--tex", required=True); ap.add_argument("--layout")
ap.add_argument("--spec"); ap.add_argument("--out", required=True)
ap.add_argument("--lib-only", action="store_true"); ap.add_argument("--fbx", action="store_true")
ap.add_argument("--cluster", type=float, default=6.0)
ap.add_argument("--ivy", choices=("lush", "game"), default="lush",
                help="lush: dense hero curtains (~0.5k tris per strand-metre); game: ~half the leaves")
ap.add_argument("--ground", default="", help="terrain_local.npz from terrain_export.py (default: flat z=0)")
a = ap.parse_args()

from scenekit import Scene, Buf, write_gltf, gltf_to_fbx, UP, DOWN, C  # noqa: E402
from mathutils import Vector, Matrix  # noqa: E402

ATL = json.load(open(os.path.join(a.tex, "plants_atlas.json")))
SLOT = {n: i for i, n in enumerate(ATL["slots"]) if n}
GRID = ATL["grid"]
rng = random.Random(3)


def slot_uv(slot, u, v):
    """(u,v) in leaf space (0..1, v=0 bottom) -> atlas uv (Blender convention, v up)."""
    r_, c_ = divmod(SLOT[slot], GRID)
    ins = .004
    U = (c_ + ins + u * (1 - 2 * ins)) / GRID
    Vv = 1 - (r_ + ins + (1 - v) * (1 - 2 * ins)) / GRID
    return (U, Vv)


def rot_to(n):
    """Matrix rotating +Z to n."""
    return Vector((0, 0, 1)).rotation_difference(n).to_matrix()


# ------------------------------------------------------------------ primitives
def tube(b, pts, radii, tint=(1, 1, 1), sides=5, uv_len=24):
    """Bark tube along a polyline (stems, petioles, trunks)."""
    rows = []
    acc = 0.0
    for k, p in enumerate(pts):
        d = (pts[min(k + 1, len(pts) - 1)] - pts[max(k - 1, 0)])
        d = d.normalized() if d.length > 1e-6 else Vector((0, 0, 1))
        s1 = d.orthogonal().normalized(); s2 = d.cross(s1).normalized()
        if k:
            acc += (p - pts[k - 1]).length
        row = []
        for i in range(sides + 1):
            th = 2 * math.pi * i / sides
            nn = s1 * math.cos(th) + s2 * math.sin(th)
            row.append(b.vert(p + nn * radii[k], nn, (i / sides, acc / uv_len), (*tint, 1)))
        rows.append(row)
    for k in range(len(rows) - 1):
        for i in range(sides):
            q = [rows[k][i], rows[k][i + 1], rows[k + 1][i + 1], rows[k + 1][i]]
            b.tri(q[0], q[1], q[2]); b.tri(q[0], q[2], q[3])


def leaf_card(b, base, axis, face, size, slot, tint, fold=.18, width=1.0):
    """Folded leaf: 5 verts (petiole, tip, left, right, raised midrib). axis = petiole->tip
    direction, face = which way the upper surface looks."""
    axis = axis.normalized()
    side = face.cross(axis).normalized()
    face = axis.cross(side).normalized()
    L = size; W = size * .5 * width
    P0 = base; Pt = base + axis * L
    Pl = base + axis * (L * .5) + side * W - face * (fold * W)
    Pr = base + axis * (L * .5) - side * W - face * (fold * W)
    Pc = base + axis * (L * .5) + face * (fold * W * .3)
    c = (*tint, 1)
    i0 = b.vert(P0, face, slot_uv(slot, .5, 0.0), c); it = b.vert(Pt, face, slot_uv(slot, .5, 1.0), c)
    il = b.vert(Pl, (face + side * .4).normalized(), slot_uv(slot, 0.0, .5), c)
    ir = b.vert(Pr, (face - side * .4).normalized(), slot_uv(slot, 1.0, .5), c)
    ic = b.vert(Pc, face, slot_uv(slot, .5, .5), c)
    b.tri(i0, ic, il); b.tri(ic, it, il); b.tri(i0, ir, ic); b.tri(ic, ir, it)


def frond(b, base, direction, up_hint, length, width, slot, tint, arch=.5, droop=.6, segs=8, twist=0.0):
    """Long arching strip (fern / palm frond) with a V-fold along the rachis."""
    d = direction.normalized()
    side = d.cross(up_hint).normalized()
    if side.length < 1e-3:
        side = d.orthogonal().normalized()
    rows = []
    for k in range(segs + 1):
        t = k / segs
        # arch: rise then fall (parabola in the frond's vertical plane)
        h = arch * length * t * (1 - t) * 2 - droop * length * t * t * .5
        p = base + d * (length * t) + up_hint * h
        w = width * math.sin(math.pi * min(1.0, .15 + t * .95)) * (1 - .35 * t)
        sd = (side * math.cos(twist * t) + up_hint * math.sin(twist * t)).normalized()
        upn = sd.cross(d).normalized()
        if upn.dot(up_hint) < 0:
            upn = -upn
        rows.append((p, sd, upn, w, t))
    idx = []
    for p, sd, upn, w, t in rows:
        c = (*tint, 1)
        l = b.vert(p + sd * w - upn * (w * .25), (upn + sd * .4).normalized(), slot_uv(slot, 0, t), c)
        m = b.vert(p + upn * (w * .08), upn, slot_uv(slot, .5, t), c)
        r = b.vert(p - sd * w - upn * (w * .25), (upn - sd * .4).normalized(), slot_uv(slot, 1, t), c)
        idx.append((l, m, r))
    for k in range(segs):
        (l0, m0, r0), (l1, m1, r1) = idx[k], idx[k + 1]
        b.tri(l0, m0, m1); b.tri(l0, m1, l1); b.tri(m0, r0, r1); b.tri(m0, r1, m1)


def cross_card(b, base, size_w, size_h, slot, tint, n=3, lean=.15):
    """Crossed vertical cards (grass tufts)."""
    for k in range(n):
        th = math.pi * k / n + rng.uniform(-.2, .2)
        sd = Vector((math.cos(th), math.sin(th), 0))
        tip = Vector((rng.uniform(-lean, lean), rng.uniform(-lean, lean), 1)).normalized()
        nn = sd.cross(tip).normalized()
        c = (*tint, 1)
        q = [b.vert(base - sd * size_w / 2, nn, slot_uv(slot, 0, 0), c), b.vert(base + sd * size_w / 2, nn, slot_uv(slot, 1, 0), c),
             b.vert(base + sd * size_w / 2 + tip * size_h, nn, slot_uv(slot, 1, 1), c),
             b.vert(base - sd * size_w / 2 + tip * size_h, nn, slot_uv(slot, 0, 1), c)]
        b.tri(q[0], q[1], q[2]); b.tri(q[0], q[2], q[3])


def jit(t, k=.1):
    return tuple(c * rng.uniform(1 - k, 1 + k) for c in t)


# ------------------------------------------------------------------ library plants
def pl_fern(seed):
    random.seed(seed)
    L, B = Buf(), Buf()
    n = rng.randint(12, 17)
    for i in range(n):
        az = 2 * math.pi * i / n + rng.uniform(-.25, .25)
        el = rng.uniform(.35, 1.05)
        d = Vector((math.cos(az) * math.cos(el), math.sin(az) * math.cos(el), math.sin(el)))
        frond(L, Vector((0, 0, 2)), d, UP, rng.uniform(38, 66), rng.uniform(8, 12), "fern",
              jit((1, 1, .95), .12), arch=.25, droop=rng.uniform(.6, 1.1), twist=rng.uniform(-.4, .4))
    return {"Leaves": L}


def pl_grass(seed):
    L = Buf()
    for _ in range(rng.randint(2, 4)):
        o = Vector((rng.uniform(-8, 8), rng.uniform(-8, 8), -1))
        cross_card(L, o, rng.uniform(18, 28), rng.uniform(16, 30), "grass", jit((1, 1, 1), .12))
    return {"Leaves": L}


def pl_palmetto(seed):
    L, B = Buf(), Buf()
    n = rng.randint(7, 11)
    for i in range(n):
        az = 2 * math.pi * i / n + rng.uniform(-.3, .3)
        el = rng.uniform(.75, 1.3)
        d = Vector((math.cos(az) * math.cos(el), math.sin(az) * math.cos(el), math.sin(el)))
        Lp = rng.uniform(45, 95)
        pts = [Vector((0, 0, 0)) + d * (Lp * k / 4) + DOWN * (Lp * .06 * (k / 4) ** 2) for k in range(5)]
        tube(B, pts, [1.6, 1.4, 1.2, 1.0, .9], tint=(.62, .78, .5), sides=4)
        # fan: a pleated half-disc facing up/out at the petiole tip
        tip = pts[-1]
        face = (d * .5 + UP * .8).normalized()
        axis = (d - face * d.dot(face)).normalized()
        R_ = rng.uniform(34, 50)
        side = face.cross(axis).normalized()
        segs = 9
        c = (*jit((1, 1, 1), .1), 1)
        center = L.vert(tip, face, slot_uv("palm_fan", .5, .08), c)
        prev = None
        for k in range(segs + 1):
            th = math.pi * (.08 + .84 * k / segs)
            dirv = axis * math.sin(th) + side * -math.cos(th)
            pleat = (1 if k % 2 else -1) * R_ * .06
            q = tip + dirv * R_ + face * pleat - face * R_ * .12
            u = .5 - .5 * math.cos(th) * .98; v = .08 + .9 * math.sin(th)
            vi = L.vert(q, face, slot_uv("palm_fan", u, v), c)
            if prev is not None:
                L.tri(center, prev, vi)
            prev = vi
    return {"Leaves": L, "Bark": B}


def pl_palm_young(seed):
    L, B = Buf(), Buf()
    H = rng.uniform(90, 150)
    lean = Vector((rng.uniform(-.15, .15), rng.uniform(-.15, .15), 1)).normalized()
    pts = [lean * (H * k / 6) + Vector((math.sin(k) * 2, 0, 0)) for k in range(7)]
    tube(B, pts, [9, 8, 7.5, 7, 6.5, 6, 5.5], tint=(.95, .9, .85), sides=7, uv_len=40)
    top = pts[-1]
    n = rng.randint(9, 13)
    for i in range(n):
        az = 2 * math.pi * i / n + rng.uniform(-.2, .2)
        el = rng.uniform(.1, .9)
        d = Vector((math.cos(az) * math.cos(el), math.sin(az) * math.cos(el), math.sin(el)))
        frond(L, top, d, UP, rng.uniform(150, 230), rng.uniform(26, 36), "palm_feather", jit((1, 1, 1), .1),
              arch=.3, droop=rng.uniform(.8, 1.4), segs=10)
    return {"Leaves": L, "Bark": B}


def pl_shrub(seed):
    L, B = Buf(), Buf()
    Rr = rng.uniform(45, 65); H = rng.uniform(80, 120)
    for _ in range(7):
        az = rng.uniform(0, 6.283); el = rng.uniform(.8, 1.3)
        d = Vector((math.cos(az) * math.cos(el), math.sin(az) * math.cos(el), math.sin(el)))
        pts = [d * (H * .6 * k / 3) for k in range(4)]
        tube(B, pts, [2.4, 1.8, 1.3, .9], sides=4)
    for _ in range(110):                              # leaf sprays on an ellipsoid crown
        th = rng.uniform(0, 6.283); ph = math.acos(rng.uniform(-.3, 1))
        nrm = Vector((math.sin(ph) * math.cos(th), math.sin(ph) * math.sin(th), math.cos(ph)))
        p = Vector((nrm.x * Rr, nrm.y * Rr, H * .55 + nrm.z * H * .45)) * rng.uniform(.75, 1.0)
        axis = (nrm + Vector((rng.uniform(-.5, .5), rng.uniform(-.5, .5), rng.uniform(-.2, .6)))).normalized()
        face = (nrm * .6 + UP * .6).normalized()
        sh = .75 + .35 * max(0, nrm.z)                   # inner/lower leaves darker
        leaf_card(L, p - axis * 8, axis, face, rng.uniform(18, 26), "broadleaf", jit((sh, sh, sh * .95), .08),
                  fold=.12, width=1.6)
    return {"Leaves": L, "Bark": B}


LIB = {"PL_Fern": pl_fern, "PL_GrassTuft": pl_grass, "PL_Palmetto": pl_palmetto,
       "PL_PalmYoung": pl_palm_young, "PL_Shrub": pl_shrub}
LIB_DESC = {"PL_Fern": "Ground fern clump ~60u, 12-17 arching fronds",
            "PL_GrassTuft": "Grass tuft 20-30u, crossed cards; joints, wall feet",
            "PL_Palmetto": "Fan palm (palmetto) clump ~110u",
            "PL_PalmYoung": "Young feather palm 1.5-2.5 m, 9-13 arching fronds",
            "PL_Shrub": "Broadleaf shrub ~1.5 m, ellipsoid crown of leaf sprays"}

os.makedirs(os.path.join(a.out, "lib"), exist_ok=True)
stats = {}
for name, fn in LIB.items():
    rng.seed(hash(name) % 1000)
    mats = fn(0)
    stats[name] = write_gltf(os.path.join(a.out, "lib", name), mats, name)
    if a.fbx:
        gltf_to_fbx(os.path.join(a.out, "lib", name + ".gltf.json"), os.path.join(a.out, "lib", name + ".fbx"))
print("library:", stats, flush=True)
if a.lib_only:
    json.dump({"lib": {k: {"tris": v, "desc": LIB_DESC[k]} for k, v in stats.items()}},
              open(os.path.join(a.out, "plants.json"), "w"), indent=1)
    sys.exit(0)

# ------------------------------------------------------------------ scene + ivy growth
SPEC = json.load(open(a.spec))
LAYOUT = json.load(open(a.layout))
print("loading scene", flush=True)
SC = Scene(a.kit, LAYOUT, ground=a.ground or True)
ray = SC.ray
CLUSTERS = {}


def buf(mat, p):
    key = (int(math.floor(p[0] / (a.cluster * C))), int(math.floor(p[1] / (a.cluster * C))))
    return CLUSTERS.setdefault(key, {}).setdefault(mat, Buf())


def V3(c, scale=C):
    return Vector([x * scale for x in c])


IVY_SLOTS = [("ivy_a", .45), ("ivy_b", .34), ("ivy_young", .14), ("ivy_dead", .07)]


def pick_slot(young):
    if young and rng.random() < .55:
        return "ivy_young"
    x = rng.random(); acc = 0
    for s, w in IVY_SLOTS:
        acc += w
        if x < acc:
            return s
    return "ivy_a"


def grow(p, n, d, length, climb=0.0, gravity=0.0, spiral=0.0, branch=.05, depth=0, leaf_density=1.3,
         hang=True, sway=.25, out=None):
    """Grow one ivy stem across the scene's surfaces; returns list of (point, normal, free?) and
    recursively grows branches. Leaves and stems are emitted into cluster buffers."""
    step = 3.0
    pts = [(p.copy(), n.copy(), False)]
    free = False
    nsteps = int(length / step)
    for k in range(nsteps):
        if free:
            d = (d * .55 + DOWN * 1.0 + Vector((rng.uniform(-sway, sway), rng.uniform(-sway, sway), 0)) * .5).normalized()
            q = p + d * step
            h = ray(p, d, step + .5)
            if h[0] is not None:                         # landed on something: attach again
                p, n, free = h[0] + h[1] * .6, h[1], False
            else:
                p = q
            pts.append((p.copy(), n.copy(), free))
        else:
            want = d * 1.0 + UP * climb + DOWN * gravity
            if spiral:
                want += n.cross(UP).normalized() * spiral
            want += Vector((rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(-1, 1))) * .45
            want -= n * want.dot(n)
            if want.length < 1e-4:
                want = n.orthogonal()
            want.normalize()
            h = ray(p + n * .3, want, step + .8)           # wall ahead (concave): turn onto it
            if h[0] is not None and h[1].dot(n) < .8:
                d = (n - h[1] * n.dot(h[1])).normalized() if (n - h[1] * n.dot(h[1])).length > 1e-4 else UP
                p, n = h[0] + h[1] * .6, h[1]
                pts.append((p.copy(), n.copy(), False)); continue
            q = p + want * step
            h = ray(q + n * 2, -n, 4.5)
            if h[0] is not None and h[1].dot(n) > .6:
                p, n, d = h[0] + h[1] * .6, h[1], want
            else:                                          # convex edge: wrap over it if possible
                h2 = ray(q - n * 2.5, -want, step + 3)
                if h2[0] is not None and h2[1].dot(want) > .5:
                    p, d, n = h2[0] + h2[1] * .6, -n, h2[1]
                elif hang:
                    free = True; p = q; d = (want + DOWN).normalized()
                else:
                    break
            pts.append((p.copy(), n.copy(), free))
        if depth < 3 and rng.random() < branch:
            rem = (nsteps - k) * step * rng.uniform(.4, .8)
            if rem > 12:
                nd = (d + n.cross(d) * rng.choice((-1, 1)) * rng.uniform(.5, 1.2)).normalized()
                grow(p.copy(), n.copy(), nd, rem, climb, gravity, spiral, branch * .8, depth + 1, leaf_density,
                     hang, sway, out)
    emit_stem(pts, depth)
    return pts


# ivy density presets: strands per spec density unit, leaf probability per 3u step (attached, hanging),
# leaf size at root -> tip
IVY = {"lush": dict(strands=1.0, leaf=(1.0, .9), extra=.45, size=(9.5, 4.8)),
       "game": dict(strands=.6, leaf=(.8, .55), extra=0.0, size=(10.5, 5.0))}[a.ivy]
STRAND_SCALE = IVY["strands"]


def emit_stem(pts, depth):
    if len(pts) < 3:
        return
    b = buf("Bark", pts[0][0]); L = buf("Leaves", pts[0][0])
    N = len(pts)
    r0 = max(.35, 1.1 - depth * .25)
    ks = list(range(0, N, 3)) + ([N - 1] if (N - 1) % 3 else [])     # stems are thin: sample every ~9 u
    tube(b, [pts[k][0] for k in ks], [r0 * (1 - .6 * k / N) for k in ks], tint=(.9, .85, .8),
         sides=4 if depth == 0 else 3, uv_len=12)
    for k, (q, n, free) in enumerate(pts):
        t = k / N
        cnt = (1 if rng.random() < IVY["leaf"][1 if free else 0] else 0) + (1 if rng.random() < IVY["extra"] else 0)
        for _ in range(cnt):
            if free:
                face = Vector((rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(-.2, .6))).normalized()
                axis = (DOWN * .6 + face * .5 + Vector((rng.uniform(-.6, .6), rng.uniform(-.6, .6), 0))).normalized()
            else:
                face = (n * .85 + UP * .3 + Vector((rng.uniform(-.4, .4), rng.uniform(-.4, .4), rng.uniform(-.2, .4)))).normalized()
                tang = n.orthogonal().normalized()
                axis = (tang * math.cos(rng.uniform(0, 6.283)) + n.cross(tang) * math.sin(rng.uniform(0, 6.283)))
                axis = (axis - n * axis.dot(n) + UP * .35).normalized()
            size = (IVY["size"][0] - (IVY["size"][0] - IVY["size"][1]) * t) * rng.uniform(.8, 1.25)   # mature near the root
            sh = rng.uniform(.92, 1.22)
            base = q + n * rng.uniform(.8, 2.2) + axis * rng.uniform(.5, 2)
            leaf_card(L, base, axis, face, size, pick_slot(t > .7), (sh, sh * rng.uniform(.97, 1.04), sh * .95),
                      fold=rng.uniform(.12, .3))


# ------------------------------------------------------------------ operations
REFS = []
cnt = {}


def bump(k, n=1):
    cnt[k] = cnt.get(k, 0) + n


def find_wall(p, face_hint=None, maxd=200):
    """Nearest wall from p (horizontal rays). Returns (hit point, wall normal) or (None, None)."""
    dirs = [Vector((-face_hint[0], -face_hint[1], 0)).normalized()] if face_hint else \
        [Vector((math.cos(t), math.sin(t), 0)) for t in np.linspace(0, 2 * math.pi, 16, endpoint=False)]
    best = None
    for d in dirs:
        h = ray(p, d, maxd)
        if h[0] is not None and abs(h[1].z) < .4 and (best is None or h[3] < best[3]):
            best = h
    return (best[0], best[1]) if best else (None, None)


def op_drape(o):
    A, B = V3(o["from"]), V3(o["to"])
    out = Vector((o["out"][0], o["out"][1], 0)).normalized()
    L = (B - A).length
    n_strands = max(1, int(L / C * o.get("density", 14) * STRAND_SCALE))
    lo, hi = o.get("length", [.6, 1.6])
    for i in range(n_strands):
        t = (i + rng.random()) / n_strands
        q = A.lerp(B, t) - out * rng.uniform(4, 30)
        h = ray(q + UP * 60, DOWN, 200)
        if h[0] is None:
            continue
        grow(h[0] + h[1] * .6, h[1], (out + Vector((rng.uniform(-.3, .3), rng.uniform(-.3, .3), 0))).normalized(),
             rng.uniform(lo, hi) * C + 30, gravity=.3, branch=.04, sway=.18)
        bump("drape_strands")


def zroot(o):
    """Root height (cells): a number, or "ground" = the terrain (flat z=0 without terrain) under "at"."""
    z = o.get("z", 0)
    return SC.ground_z(o["at"][0] * C, o["at"][1] * C) / C if z == "ground" else z


def op_climb(o):
    base = V3((o["at"][0], o["at"][1], zroot(o))) + UP * 6
    face = o.get("face")
    for i in range(o.get("stems", 5)):
        jitter = Vector((rng.uniform(-1, 1), rng.uniform(-1, 1), 0)) * o.get("spread", .5) * C * .5
        hp, hn = find_wall(base + jitter, face)
        if hp is None:
            continue
        grow(hp + hn * .6, hn, UP, o.get("height", 1.5) * C * rng.uniform(.7, 1.15), climb=.9,
             branch=.07, hang=True)
        bump("climb_stems")


def op_wrap(o):
    base = V3((o["at"][0], o["at"][1], zroot(o))) + UP * 8
    for i in range(o.get("stems", 2)):
        hp, hn = find_wall(base + Vector((rng.uniform(-20, 20), rng.uniform(-20, 20), 0)), None, 120)
        if hp is None:
            continue
        grow(hp + hn * .6, hn, UP, o.get("height", 1.0) * C * rng.uniform(.8, 1.1), climb=.65,
             spiral=rng.choice((-1, 1)) * .9, branch=.05)
        bump("wrap_stems")


def op_cover(o):
    x0, y0, z0, x1, y1, z1 = [c * C for c in o["box"]]
    n = int((x1 - x0) * (y1 - y0) / (C * C) * o.get("density", 2))
    for _ in range(n):
        x, y = rng.uniform(x0, x1), rng.uniform(y0, y1)
        h = ray((x, y, z1), DOWN, z1 - z0)
        if h[0] is None or h[1].z < .7:
            continue
        d = Vector((math.cos(rng.uniform(0, 6.283)), math.sin(rng.uniform(0, 6.283)), 0))
        grow(h[0] + h[1] * .6, h[1], d, o.get("length", 1.2) * C * rng.uniform(.6, 1.2), gravity=.15, branch=.08)
        bump("cover_seeds")


def surface_point(x0, y0, x1, y1, z0, z1, where):
    for _ in range(40):
        x, y = rng.uniform(x0, x1), rng.uniform(y0, y1)
        h = ray((x, y, z1), DOWN, z1 - z0 + 1)
        if h[0] is None or h[1].z < .9:
            continue
        p = h[0]
        if where in ("ground",) and p.z > 4:
            continue
        if where == "top" and p.z < 4:
            continue
        if where == "wall_foot":
            hp, hn = find_wall(p + UP * 8, None, 60)
            if hp is None:
                continue
            p = Vector((hp.x, hp.y, p.z)) + hn * rng.uniform(14, 34)
            hh = ray(p + UP * 20, DOWN, 40)
            if hh[0] is None:
                continue
            p = hh[0]
        # stay off stairs: need flat ground within 20u around
        flat = all((ray(p + Vector((dx, dy, 30)), DOWN, 40)[0] or Vector((0, 0, -999))).z > p.z - 6
                   for dx, dy in ((16, 0), (-16, 0), (0, 16), (0, -16)))
        if flat:
            return p
    return None


def op_scatter(o):
    x0, y0, z0, x1, y1, z1 = [c * C for c in o["box"]]
    names = list(o["plants"]); w = [o["plants"][k] for k in names]
    smin, smax = o.get("scale", [.8, 1.25])
    for _ in range(o.get("count", 10)):
        p = surface_point(x0, y0, x1, y1, z0, z1, o.get("where", "any"))
        if p is None:
            continue
        pl = rng.choices(names, w)[0]
        REFS.append({"p": pl, "x": round(p.x, 2), "y": round(p.y, 2), "z": round(p.z - 1, 2),
                     "r": round(rng.uniform(0, 360), 1), "s": round(rng.uniform(smin, smax), 3)})
        bump(pl)


def op_place(o):
    if len(o["at"]) == 2:                          # [x, y]: stand on whatever surface is below
        h = SC.drop(o["at"][0] * C, o["at"][1] * C, 20000)
        o = dict(o, at=[o["at"][0], o["at"][1], (h[0].z if h[0] is not None else 0) / C])
    p = V3(o["at"])
    REFS.append({"p": o["plant"], "x": p.x, "y": p.y, "z": p.z, "r": o.get("r", 0), "s": o.get("s", 1)})
    bump(o["plant"])


OPS = {"drape": op_drape, "climb": op_climb, "wrap": op_wrap, "cover": op_cover, "scatter": op_scatter,
       "place": op_place}
for o in SPEC["ops"]:
    if o.get("seed") is not None:
        rng.seed(o["seed"])
    OPS[o["op"]](o)
print("dressing:", json.dumps(cnt), flush=True)

index, tot = [], 0
for (i, j), mats in sorted(CLUSTERS.items()):
    name = f"IV_{i}_{j}"
    n_ = write_gltf(os.path.join(a.out, name), mats)
    if n_:
        index.append({"file": name + ".gltf.json", "tris": n_}); tot += n_
        if a.fbx:
            gltf_to_fbx(os.path.join(a.out, name + ".gltf.json"), os.path.join(a.out, name + ".fbx"))
json.dump(REFS, open(os.path.join(a.out, "plants_layout.json"), "w"), separators=(",", ":"))
json.dump({"lib": {k: {"tris": v, "desc": LIB_DESC[k]} for k, v in stats.items()}, "ivy": index, "ivy_tris": tot,
           "refs": len(REFS), "counts": cnt}, open(os.path.join(a.out, "plants.json"), "w"), indent=1)
print(f"ivy: {len(index)} clusters, {tot} tris; {len(REFS)} plant refs", flush=True)
