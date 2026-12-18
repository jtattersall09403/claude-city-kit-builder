"""Shared scene utilities for the layers that sit on top of the kit (weathering, plants, collision).

- load_scene(kit_dir, layout): every placed ref's LOD mesh in world space + a ray-cast BVH;
  layers conform to each piece's game mesh (what ships)
- Scene.ray / conform / exposed: surface queries
- Buf + write_gltf: compact glTF (.gltf.json, embedded buffer, KHR_mesh_quantization)
Requires bpy (for mathutils) and trimesh.
"""
import base64, json, math, os
import numpy as np
import trimesh
import bpy  # noqa: F401  (mathutils)
from mathutils import Vector
from mathutils.bvhtree import BVHTree

C = 256.0
UP = Vector((0, 0, 1)); DOWN = Vector((0, 0, -1))
MATIDX = {"Masonry": 0, "Paving": 1, "Trim": 2, "Accent": 3, "RoofCap": 4, "Wood": 5, "Monolith": 6, "Mortar": 7, "Carved": 8, "Rubble": 9}


def xform(r):
    a = math.radians(r["r"]); c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]]) * r.get("s", 1.0), np.array([r["x"], r["y"], r["z"]])


def load_lod(kit_dir, piece, detail=False):
    """detail=False: the block-out (lod/). detail=True: the surface that ships, i.e. the game mesh
    (game/, make_game.py), or the sculpt where a piece has none yet."""
    path = os.path.join(kit_dir, "lod", piece + "_LOD.glb")
    if detail:
        path = os.path.join(kit_dir, "game", piece + ".glb")
        if not os.path.exists(path):
            path = os.path.join(kit_dir, piece + ".glb")
    sc = trimesh.load(path)
    vs, fs, ms = [], [], []
    off = 0
    for g in (sc.dump(concatenate=False) if hasattr(sc, "dump") else [sc]):
        mname = getattr(getattr(g.visual, "material", None), "name", "Masonry") or "Masonry"
        vs.append(np.asarray(g.vertices)); fs.append(np.asarray(g.faces) + off)
        ms.append(np.full(len(g.faces), MATIDX.get(mname.split(".")[0], 0)))
        off += len(g.vertices)
    return np.vstack(vs), np.vstack(fs), np.concatenate(ms)


class Scene:
    def __init__(self, kit_dir, layout, ground=True, skip=()):
        """ground: True = flat plane z=0, False = none, path = terrain_local.npz (Skyrim terrain)."""
        self.layout = layout
        self.kit_dir = kit_dir
        self._detail = {}
        lod = {}
        V, F, FM, FR = [], [], [], []
        off = 0
        for i, r in enumerate(layout):
            if r["p"] in skip:
                continue
            if r["p"] not in lod:
                lod[r["p"]] = load_lod(kit_dir, r["p"])
            v, f, m = lod[r["p"]]
            R, t = xform(r)
            V.append(v @ R.T + t); F.append(f + off); FM.append(m); FR.append(np.full(len(f), i))
            off += len(v)
        V = np.vstack(V); F = np.vstack(F); FM = np.concatenate(FM); FR = np.concatenate(FR)
        self.gbvh = None
        if isinstance(ground, str) and ground:          # terrain mesh in the local frame (terrain_export.py)
            tz = np.load(ground); gi = len(V)
            self.gbvh = BVHTree.FromPolygons([tuple(x) for x in tz["V"]], [tuple(x) for x in tz["F"]], all_triangles=True)
            V = np.vstack([V, tz["V"]]); F = np.vstack([F, tz["F"] + gi])
            FM = np.concatenate([FM, np.full(len(tz["F"]), -1)]); FR = np.concatenate([FR, np.full(len(tz["F"]), -1)])
        elif ground:
            G = 60 * C; gi = len(V)
            V = np.vstack([V, [[-G, -G, 0], [G, -G, 0], [G, G, 0], [-G, G, 0]]])
            F = np.vstack([F, [[gi, gi + 1, gi + 2], [gi, gi + 2, gi + 3]]])
            FM = np.concatenate([FM, [-1, -1]]); FR = np.concatenate([FR, [-1, -1]])
        self.V, self.F, self.FM, self.FR = V, F, FM, FR
        self.bvh = BVHTree.FromPolygons([tuple(x) for x in V], [tuple(x) for x in F], all_triangles=True)

    def ray(self, o, d, dist):
        loc, nrm, idx, dd = self.bvh.ray_cast(Vector(o), Vector(d), dist)
        return (loc, nrm, idx, dd) if loc is not None else (None, None, None, None)

    def detail_bvh(self, piece):
        """The piece's shipped surface (game mesh, else sculpt) as a local BVH."""
        if piece not in self._detail:
            try:
                v, f, _ = load_lod(self.kit_dir, piece, detail=True)
                self._detail[piece] = BVHTree.FromPolygons([tuple(x) for x in v], [tuple(x) for x in f], all_triangles=True)
            except Exception:
                self._detail[piece] = None
        return self._detail[piece]

    def conform(self, q, n, lift=.3, maxd=10, mindot=.85, detail=True):
        """Project q onto the surface along -n. Returns (point, normal) or (None, None).
        The LOD hit finds which ref is underneath; the ray is then repeated against that piece's
        game mesh (in its local frame) so layers lie on the surface the game draws."""
        h = self.ray(q + n * 4, -n, maxd + 4)
        if h[0] is None:
            return None, None
        ri = int(self.FR[h[2]]) if h[2] is not None and h[2] < len(self.FR) else -1
        if detail and ri >= 0:
            r = self.layout[ri]
            bvh = self.detail_bvh(r["p"])
            if bvh is not None:
                R, t = xform(r)
                Ri = np.linalg.inv(R)
                o = Ri @ (np.array(q + n * 4) - t); d = Ri @ np.array(-n); d /= np.linalg.norm(d)
                loc, nrm, _, _ = bvh.ray_cast(Vector(o), Vector(d), (maxd + 4) / r.get("s", 1.0))
                if loc is not None:
                    P = Vector(R @ np.array(loc) + t)
                    N = Vector(R @ np.array(nrm)); N.normalize()
                    if N.dot(n) < mindot:
                        return None, None
                    return P + N * lift, N
        if h[1].dot(n) < mindot:
            return None, None
        return h[0] + h[1] * lift, h[1]

    def exposed(self, p, n):
        """Not inside a solid, and can see the open world (culled blocks leave sealed cavities)."""
        h = self.ray(p + n * .5, n, 4000)
        if h[0] is not None and (h[1].dot(n) > 0 or h[3] < 3):
            return False
        return h[0] is None or any(self.ray(p + n * .5, d, 4000)[0] is None
                                   for d in ((n + UP).normalized(), UP, (n * 2 + UP).normalized()))

    def ground_z(self, x, y):
        """Height of the ground itself (terrain, or the flat plane z = 0) under x, y."""
        if self.gbvh is None:
            return 0.0
        h = self.gbvh.ray_cast(Vector((x, y, 20000)), DOWN, 40000)
        return h[0].z if h[0] is not None else 0.0

    def drop(self, x, y, ztop=4000):
        """First surface straight down from (x, y, ztop)."""
        h = self.ray((x, y, ztop), DOWN, ztop + 10)
        return h


class Buf:
    def __init__(self):
        self.P, self.N, self.UV, self.Cc, self.I = [], [], [], [], []

    def vert(self, p, n, uv, c=(1, 1, 1, 1)):
        self.P.append(tuple(p)); self.N.append(tuple(n)); self.UV.append(tuple(uv)); self.Cc.append(tuple(c))
        return len(self.P) - 1

    def tri(self, a, b, c):
        self.I.append((a, b, c))


ALPHA = {"WeatherDecal": "BLEND", "Moss": "OPAQUE", "MossFringe": "MASK", "Leaves": "MASK", "Bark": "OPAQUE"}
TWO_SIDED = {"MossFringe", "Leaves"}
CSCALE = 1.25   # vertex colours stored /1.25 (lets tints brighten); viewer multiplies material colour by 1.25


def write_gltf(path, mats, name=None):
    """mats: {material_name: Buf}. Writes <path>.gltf.json. Returns triangle count."""
    binv = bytearray(); views = []; accs = []; prims = []; materials = []

    def add(arr, target, comp, typ, minmax=False, normalized=False, stride=None):
        nonlocal binv
        while len(binv) % 4:
            binv += b"\0"
        off = len(binv)
        if stride:
            k = arr.shape[1]; pad = np.zeros((arr.shape[0], stride), arr.dtype); pad[:, :k] = arr
            data = pad.tobytes()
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

    for mname, b in mats.items():
        if not b.I:
            continue
        P = np.array(b.P, np.float32); N = np.array(b.N, np.float32)
        N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-6)
        UV = np.array(b.UV, np.float32); UV[:, 1] = 1 - UV[:, 1]          # Blender v -> glTF v
        Cc = np.array(b.Cc, np.float32); Cc[:, 3] = Cc[:, 3] * CSCALE
        N8 = np.round(N * 127).astype(np.int8)
        C8 = np.round(np.clip(Cc / CSCALE, 0, 1) * 255).astype(np.uint8)
        I = np.array(b.I, np.uint32).reshape(-1)
        attrs = {"POSITION": add(P, 34962, 5126, "VEC3", True),
                 "NORMAL": add(N8, 34962, 5120, "VEC3", normalized=True, stride=4),
                 "TEXCOORD_0": add(UV, 34962, 5126, "VEC2"),
                 "COLOR_0": add(C8, 34962, 5121, "VEC4", normalized=True)}
        ind = add(I, 34963, 5125, "SCALAR")
        materials.append({"name": mname, "alphaMode": ALPHA.get(mname, "OPAQUE"), "doubleSided": mname in TWO_SIDED})
        prims.append({"attributes": attrs, "indices": ind, "material": len(materials) - 1})
    if not prims:
        return 0
    nm = name or os.path.basename(path)
    g = {"asset": {"version": "2.0", "generator": "temple-city-kit scenekit"},
         "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0, "name": nm}],
         "meshes": [{"primitives": prims, "name": nm}], "materials": materials,
         "buffers": [{"byteLength": len(binv), "uri": "data:application/octet-stream;base64," + base64.b64encode(bytes(binv)).decode()}],
         "bufferViews": views, "accessors": accs, "extensionsUsed": ["KHR_mesh_quantization"],
         "extensionsRequired": ["KHR_mesh_quantization"]}
    json.dump(g, open(path + ".gltf.json", "w"), separators=(",", ":"))
    return sum(len(b.I) for b in mats.values())


def gltf_to_fbx(src_gltf_json, dst_fbx):
    """Convert one of our .gltf.json files to FBX via Blender (for NIF conversion tools)."""
    import bpy as _b
    _b.ops.wm.read_factory_settings(use_empty=True)
    tmp = src_gltf_json.replace(".gltf.json", ".tmp.gltf")
    open(tmp, "w").write(open(src_gltf_json).read())
    _b.ops.import_scene.gltf(filepath=tmp)
    _b.ops.export_scene.fbx(filepath=dst_fbx, use_selection=False, colors_type="LINEAR")
    os.remove(tmp)
