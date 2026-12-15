"""Export a place's Skyrim terrain (and water) in the layout's local frame.

    python3 terrain_export.py <place>/viewer        (reads terrain_site.json written by citylib)

Writes <viewer>/terrain/terrain_local.npz (V, F: for the layers' ray casts, collision.py and
weathering/plants --ground), terrain.gltf.json (vertex-coloured by slope and height, for review)
and water.gltf.json (one quad per cell whose XCLW water stands above its ground).
"""
import json, os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from terrain import Terrain                     # noqa: E402
from scenekit import Buf, write_gltf            # noqa: E402

V_DIR = os.path.abspath(sys.argv[1])
site = json.load(open(os.path.join(V_DIR, "terrain_site.json")))
T = Terrain(site["terrain"]); T.datum = site["datum"]
out = os.path.join(V_DIR, "terrain"); os.makedirs(out, exist_ok=True)
V, F = T.mesh_local()
np.savez(os.path.join(out, "terrain_local.npz"), V=V, F=F)
# vertex normals + colours: grass on gentle ground, earth on slopes, rock on steep, damp near water
N = np.zeros_like(V)
for f in F:
    n = np.cross(V[f[1]] - V[f[0]], V[f[2]] - V[f[0]]); N[f] += n
N /= np.linalg.norm(N, axis=1, keepdims=True) + 1e-9
b = Buf()
for p, n in zip(V, N):
    slope = 1 - n[2]
    grass, earth, rock = np.array([.36, .42, .24]), np.array([.42, .36, .27]), np.array([.47, .46, .43])
    c = grass * max(0, 1 - slope * 9) + earth * min(1, max(0, slope * 9 - .2) if slope < .25 else 0) + rock * (slope >= .25)
    if slope < .25:
        c = grass * (1 - min(1, slope * 6)) + earth * min(1, slope * 6)
    if p[2] < T.water_local(*p[:2]) + 40:
        c = c * .7 + np.array([.25, .24, .18]) * .3
    b.vert(p, n, (p[0] / 512, p[1] / 512), (*np.clip(c / 1.25, 0, 1), 1))
for f in F:
    b.tri(*map(int, f))
tris = write_gltf(os.path.join(out, "terrain"), {"Terrain": b}, "Terrain")
w = Buf()
for q in T.water_quads_local():
    ids = [w.vert(p, (0, 0, 1), (p[0] / 1024, p[1] / 1024)) for p in q]
    w.tri(ids[0], ids[1], ids[2]); w.tri(ids[0], ids[2], ids[3])
if w.I:
    write_gltf(os.path.join(out, "water"), {"Water": w}, "Water")
print(f"terrain: {tris} tris, water quads {len(w.I) // 2}, datum {T.datum:.0f}")
