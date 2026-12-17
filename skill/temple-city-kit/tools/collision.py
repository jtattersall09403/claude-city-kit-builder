"""Scene collision: assemble every placed piece's convex collision hulls (collision.json from
build_kit) into one world-space mesh for checking and for the viewer's walk mode, and verify it
against the render geometry. Plants, moss and weathering decals deliberately have NO collision.

    python3 collision.py --kit <kit_dir> --layout layout.json --out <dir>

Writes <dir>/scene_col.gltf.json (material "Collision") and <dir>/collision_report.json:
hull/ref counts plus a fit check - on a grid of vertical probes the first collision hit is compared
with the first render (LOD) hit; probes differing by > 24 u (and still 10 u away on every side, so cornice
overhangs and edges don't count) are listed so gaps (fall-through),
floating blockers and missing hulls are found before export. In Skyrim each piece's hulls ship
inside its NIF (bhkConvexVerticesShape / bhkListShape, see references/skyrim_export.md), so this
file is for verification only.
"""
import argparse, json, math, os, sys
import numpy as np
from scipy.spatial import ConvexHull
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from scenekit import Scene, Buf, write_gltf, xform, C   # noqa: E402
from mathutils import Vector                              # noqa: E402
from mathutils.bvhtree import BVHTree                     # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--kit", required=True); ap.add_argument("--layout", required=True)
ap.add_argument("--out", required=True); ap.add_argument("--probe", type=float, default=48)
ap.add_argument("--ground", default="", help="terrain_local.npz: probes then also check walkable ground under the place")
a = ap.parse_args()
os.makedirs(a.out, exist_ok=True)
layout = json.load(open(a.layout))
colj = json.load(open(os.path.join(a.kit, "collision.json")))

b = Buf(); V = []; F = []; nh = 0; missing = set()
for r in layout:
    hulls = colj.get(r["p"])
    if hulls is None:
        missing.add(r["p"]); continue
    R, t = xform(r)
    for h in hulls:
        P = np.asarray(h, float) @ R.T + t
        try:
            ch = ConvexHull(P)
        except Exception:
            continue
        nh += 1
        base = len(V)
        V.extend(P.tolist())
        for s, eq in zip(ch.simplices, ch.equations):
            i, j, k = (int(x) for x in s)
            if np.dot(np.cross(P[j] - P[i], P[k] - P[i]), eq[:3]) < 0:
                j, k = k, j
            F.append((base + i, base + j, base + k))
            n = eq[:3]
            vi = [b.vert(P[x], n, (0, 0)) for x in (i, j, k)]
            b.tri(*vi)
tris = write_gltf(os.path.join(a.out, "scene_col"), {"Collision": b}, "SceneCollision")

# fit check: vertical probes over the footprint, collision vs render surface. With terrain, the
# terrain (which has its own collision in Skyrim) is part of both, so foundations that fail to
# reach the ground and stair feet hanging above it show up as mismatches too.
if a.ground:
    tz = np.load(a.ground); base = len(V)
    V.extend(tz["V"].tolist()); F.extend([tuple(int(i) + base for i in f) for f in tz["F"]])
col = BVHTree.FromPolygons([tuple(v) for v in V], F, all_triangles=True)
scene = Scene(a.kit, layout, ground=a.ground or False)
xs = [r["x"] for r in layout]; ys = [r["y"] for r in layout]
bad = []; n = 0
for x in np.arange(min(xs) - C + 17, max(xs) + C, a.probe):           # offset: probes never sit on cell lines
    for y in np.arange(min(ys) - C + 17, max(ys) + C, a.probe):
        def probe(px, py):
            o = Vector((px, py, 6000)); d = Vector((0, 0, -1))
            hc = col.ray_cast(o, d, 7000); hr = scene.ray(o, d, 7000)
            return (hc[0].z if hc[0] is not None else None), (hr[0].z if hr[0] is not None else None)

        def bad_at(zc, zr):
            return zc is None or zr is None or abs(zc - zr) > 24

        zc, zr = probe(x, y)
        if zc is None and zr is None:
            continue
        n += 1
        # edges: cornice overhangs and mouldings (a few u past the hull) are not gaps - a mismatch
        # counts only if it persists 10 u away in every direction
        if bad_at(zc, zr) and all(bad_at(*probe(x + dx, y + dy)) for dx, dy in ((10, 0), (-10, 0), (0, 10), (0, -10), (10, 10), (-10, 10), (10, -10), (-10, -10))):   # corners too
            bad.append({"x": round(float(x), 1), "y": round(float(y), 1),
                        "collision_z": None if zc is None else round(zc, 1),
                        "render_z": None if zr is None else round(zr, 1)})
rep = {"refs": len(layout), "hulls": nh, "tris": tris, "missing_pieces": sorted(missing),
       "probes": n, "mismatches": len(bad), "mismatch_samples": bad[:200]}
json.dump(rep, open(os.path.join(a.out, "collision_report.json"), "w"), indent=1)
print(f"collision: {nh} hulls, {tris} tris; fit probes {n}, mismatches {len(bad)}; missing {sorted(missing)}")
