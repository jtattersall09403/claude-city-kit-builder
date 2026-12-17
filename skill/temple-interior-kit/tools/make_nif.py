"""Write Skyrim SE NIF files (render mesh + static collision) for the kit pieces. Pure Python.

    python3 make_nif.py [--kit ../assets/kit] [--only MKI_Wall,...] [--tex-prefix textures/mki/mki_]

Reads <kit>/<PIECE>.glb (already Z-up, Skyrim units) and <kit>/collision.json (convex point sets,
Skyrim units) and writes <kit>/nif/<piece lower-case>.nif, plus <piece>__faded.nif and
<piece>__ghost.nif for every piece that carries Paint or IntCarved (same mesh, faded texture sets):

    BSFadeNode
      BSXFlags (130 = havok + articulated, the usual value for a static with collision)
      bhkCollisionObject -> bhkRigidBody (fixed, layer STATIC) -> bhkConvexVerticesShape,
                                             or bhkListShape of them when a piece has several hulls
      BSTriShapes per material (split under 65536 vertices / triangles) -> BSLightingShaderProperty
                                                                          -> BSShaderTextureSet

File layout: Gamebryo 20.2.0.7, user version 12, stream 100 (Skyrim Special Edition).
After writing, every file is read back by an independent parser in this module (`verify`) which
walks the header, the block table and each block and compares counts, bounds and collision points
with the source. That proves the file is self-consistent; it does not replace opening the file in
NifSkope / the Creation Kit once, which is still owed (see SKILL.md "Into the game").
"""
import argparse, json, os, struct
import numpy as np
from scipy.spatial import ConvexHull

HAVOK_SCALE = 1.0 / 69.99125          # Skyrim units -> Havok units
MAT_STONE = 3741512247                # SKY_HAV_MAT_STONE
MAT_WOOD = 500811281                  # SKY_HAV_MAT_WOOD
LAYER_STATIC = 1
CONVEX_RADIUS = 0.02                  # Havok units (about 1.4 game units of shell)
NONE = 0xFFFFFFFF

# glTF material name (kitlib.MATNAMES) -> (texture set, glossiness, specular strength)
MATERIALS = {
    "Masonry": ("masonry", 30.0, 0.35), "Paving": ("paving", 45.0, 0.5), "Trim": ("trim", 35.0, 0.45),
    "Accent": ("accent", 40.0, 0.5), "RoofCap": ("roofcap", 30.0, 0.35), "Wood": ("wood", 25.0, 0.3),
    "Monolith": ("monolith", 35.0, 0.4), "Mortar": ("mortar", 15.0, 0.15), "Carved": ("carved", 35.0, 0.45),
    "Rubble": ("rubble", 25.0, 0.3), "Plaster": ("plaster", 15.0, 0.2), "Paint": ("paint", 20.0, 0.25),
    "IntCarved": ("icarved", 35.0, 0.45), "Scales": ("scales", 40.0, 0.5),
}
# paint fade variants: <piece>__<variant>.nif points these materials at their faded texture sets
VARIANTS = {"faded": {"Paint": ("paint_faded", "paint_faded_n"), "IntCarved": ("icarved_faded", "icarved_n")},
            "ghost": {"Paint": ("paint_ghost", "paint_ghost_n"), "IntCarved": ("icarved_ghost", "icarved_n")}}
PIECE_HAVOK_MAT = {"MKI_DoorPlank": MAT_WOOD}
MAX_V = 60000                         # BSTriShape counts vertices and triangles in 16 bits


def chunks(pos, nrm, uv, tri):
    """Split one primitive into pieces of under 65536 vertices and triangles (Skyrim SE limit)."""
    if len(pos) < MAX_V and len(tri) < MAX_V:
        return [(pos, nrm, uv, tri)]
    out, start = [], 0
    while start < len(tri):
        seen, end = set(), start
        while end < len(tri) and end - start < MAX_V and len(seen) < MAX_V - 3:
            seen.update(tri[end].tolist()); end += 1
        t = tri[start:end]
        keep = np.unique(t)
        remap = np.full(len(pos), -1, np.int64); remap[keep] = np.arange(len(keep))
        out.append((pos[keep], nrm[keep], uv[keep], remap[t]))
        start = end
    return out


# ---------------------------------------------------------------- glb in
def read_glb(path):
    """Return [(material name, positions Nx3, normals Nx3, uvs Nx2, triangles Mx3)], node transform applied."""
    d = open(path, "rb").read()
    magic, _ver, _total = struct.unpack_from("<4sII", d, 0)
    assert magic == b"glTF", path
    jl, _ = struct.unpack_from("<II", d, 12)
    g = json.loads(d[20:20 + jl])
    bl, _ = struct.unpack_from("<II", d, 20 + jl)
    binbuf = d[28 + jl:28 + jl + bl]
    ctype = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
    ncomp = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}

    def acc(i):
        a = g["accessors"][i]
        bv = g["bufferViews"][a["bufferView"]]
        off = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
        n = ncomp[a["type"]]
        dt = np.dtype(ctype[a["componentType"]])
        stride = bv.get("byteStride", 0)
        if stride and stride != dt.itemsize * n:
            raw = np.frombuffer(binbuf, np.uint8, stride * a["count"], off).reshape(a["count"], stride)
            arr = raw[:, :dt.itemsize * n].copy().view(dt)
        else:
            arr = np.frombuffer(binbuf, dt, a["count"] * n, off)
        return arr.reshape(a["count"], n) if n > 1 else arr

    out = []
    for node in g["nodes"]:
        if "mesh" not in node:
            continue
        assert not any(k in node for k in ("matrix", "rotation", "scale", "translation")), \
            "node transform present: apply transforms before export"
        for p in g["meshes"][node["mesh"]]["primitives"]:
            at = p["attributes"]
            pos = acc(at["POSITION"]).astype(np.float64)
            nrm = acc(at["NORMAL"]).astype(np.float64)
            uv = acc(at["TEXCOORD_0"]).astype(np.float64)
            tri = acc(p["indices"]).astype(np.int64).reshape(-1, 3)
            out.append((g["materials"][p["material"]]["name"], pos, nrm, uv, tri))
    return out


def tangent_space(pos, nrm, uv, tri):
    """Per-vertex (t, b): t follows +v, b follows +u, both made orthogonal to the normal.
    Skyrim stores the +v direction in the 'tangent' bytes and the +u direction in 'bitangent'."""
    p0, p1, p2 = pos[tri[:, 0]], pos[tri[:, 1]], pos[tri[:, 2]]
    w0, w1, w2 = uv[tri[:, 0]], uv[tri[:, 1]], uv[tri[:, 2]]
    e1, e2 = p1 - p0, p2 - p0
    s1, s2 = w1[:, 0] - w0[:, 0], w2[:, 0] - w0[:, 0]
    t1, t2 = w1[:, 1] - w0[:, 1], w2[:, 1] - w0[:, 1]
    det = s1 * t2 - s2 * t1
    r = np.where(np.abs(det) > 1e-12, 1.0 / np.where(det == 0, 1, det), 0.0)[:, None]
    sdir = (e1 * t2[:, None] - e2 * t1[:, None]) * r
    tdir = (e2 * s1[:, None] - e1 * s2[:, None]) * r
    S = np.zeros_like(pos); T = np.zeros_like(pos)
    for k in range(3):
        np.add.at(S, tri[:, k], sdir); np.add.at(T, tri[:, k], tdir)

    def ortho(v):
        v = v - nrm * np.sum(v * nrm, axis=1, keepdims=True)
        ln = np.linalg.norm(v, axis=1, keepdims=True)
        bad = ln[:, 0] < 1e-9
        v = v / np.where(ln < 1e-9, 1, ln)
        if bad.any():                       # degenerate uv: any direction perpendicular to the normal
            a = np.where(np.abs(nrm[bad, 2:3]) < .9, [[0, 0, 1.0]], [[1.0, 0, 0]])
            f = np.cross(nrm[bad], a); v[bad] = f / np.linalg.norm(f, axis=1, keepdims=True)
        return v
    return ortho(T), ortho(S)


# ---------------------------------------------------------------- blocks
class Nif:
    def __init__(self):
        self.blocks = []                    # (type name, bytes)
        self.strings = []

    def s(self, text):
        if text is None:
            return NONE
        if text not in self.strings:
            self.strings.append(text)
        return self.strings.index(text)

    def reserve(self):
        self.blocks.append(None)
        return len(self.blocks) - 1

    def put(self, idx, typ, data):
        self.blocks[idx] = (typ, bytes(data))

    def add(self, typ, data):
        self.blocks.append((typ, bytes(data)))
        return len(self.blocks) - 1

    def tobytes(self):
        types = []
        for t, _ in self.blocks:
            if t not in types:
                types.append(t)
        o = bytearray(b"Gamebryo File Format, Version 20.2.0.7\n")
        o += struct.pack("<IBII", 0x14020007, 1, 12, len(self.blocks))
        o += struct.pack("<I", 100)
        for txt in (b"temple-interior-kit", b"", b""):          # creator, export info 1, 2
            o += struct.pack("<B", len(txt) + 1) + txt + b"\0"
        o += struct.pack("<H", len(types))
        for t in types:
            o += struct.pack("<I", len(t)) + t.encode()
        for t, _ in self.blocks:
            o += struct.pack("<H", types.index(t))
        for _, b in self.blocks:
            o += struct.pack("<I", len(b))
        o += struct.pack("<II", len(self.strings), max([len(s) for s in self.strings] or [0]))
        for s in self.strings:
            o += struct.pack("<I", len(s)) + s.encode()
        o += struct.pack("<I", 0)                                 # groups
        for _, b in self.blocks:
            o += b
        o += struct.pack("<II", 1, 0)                             # footer: one root, block 0
        return bytes(o)


IDENT = (1, 0, 0, 0, 1, 0, 0, 0, 1)
PROP = struct.pack("<III", 0, 0, 0x80000000)                     # hkWorldObjCInfoProperty


def refs(ids):
    return struct.pack("<I", len(ids)) + b"".join(struct.pack("<I", i) for i in ids)


def snorm(v):
    return np.clip(np.round((v + 1.0) * 127.5), 0, 255).astype(np.uint8)


def tri_shape(nif, name, pos, nrm, uv, tri, texpair, gloss, spec, tex_prefix):
    assert len(pos) < 65536 and len(tri) < 65536, name
    t, b = tangent_space(pos, nrm, uv, tri)
    centre = (pos.min(0) + pos.max(0)) / 2
    radius = float(np.linalg.norm(pos - centre, axis=1).max())
    vd = np.zeros(len(pos), dtype=[("p", "<f4", 3), ("bx", "<f4"), ("uv", "<f2", 2),
                                   ("n", "u1", 3), ("by", "u1"), ("t", "u1", 3), ("bz", "u1")])
    assert vd.dtype.itemsize == 28
    vd["p"] = pos; vd["bx"] = b[:, 0]; vd["uv"] = uv
    vd["n"] = snorm(nrm); vd["by"] = snorm(b[:, 1]); vd["t"] = snorm(t); vd["bz"] = snorm(b[:, 2])
    vbytes = vd.tobytes(); tbytes = tri.astype("<u2").tobytes()

    ts = bytearray(struct.pack("<I", 9))
    for path in (tex_prefix + texpair[0] + ".dds", tex_prefix + texpair[1] + ".dds") + ("",) * 7:
        ts += struct.pack("<I", len(path)) + path.encode()
    ts_i = nif.add("BSShaderTextureSet", ts)

    sh = bytearray(struct.pack("<I", 0))                         # shader type: default
    sh += struct.pack("<I", NONE) + refs([]) + struct.pack("<I", NONE)   # name, extra data, controller
    sh += struct.pack("<II", 0x82400301, 0x00008001)             # flags 1, flags 2
    sh += struct.pack("<4f", 0, 0, 1, 1)                         # uv offset, uv scale
    sh += struct.pack("<I", ts_i)
    sh += struct.pack("<3ff", 0, 0, 0, 1.0)                      # emissive colour, multiple
    sh += struct.pack("<Ifff", 3, 1.0, 0.0, gloss)               # clamp mode (wrap), alpha, refraction, gloss
    sh += struct.pack("<3ff", 1, 1, 1, spec)                     # specular colour, strength
    sh += struct.pack("<ff", 0.3, 2.0)                           # soft lighting, rim power
    sh_i = nif.add("BSLightingShaderProperty", sh)

    o = bytearray(struct.pack("<I", nif.s(name)) + refs([]) + struct.pack("<I", NONE))
    o += struct.pack("<I", 14) + struct.pack("<3f", 0, 0, 0) + struct.pack("<9f", *IDENT) + struct.pack("<f", 1)
    o += struct.pack("<I", NONE)                                 # collision
    o += struct.pack("<4f", *centre, radius)
    o += struct.pack("<III", NONE, sh_i, NONE)                   # skin, shader, alpha
    o += struct.pack("<Q", 0x0001B00000650407)                   # position, uv, normal, tangent; 28 bytes
    o += struct.pack("<HHI", len(tri), len(pos), len(vbytes) + len(tbytes))
    o += vbytes + tbytes
    o += struct.pack("<I", 0)                                    # particle data size
    return nif.add("BSTriShape", o)


def hull_planes(points):
    """Unique vertices and outward planes (n, -n.p) of the convex hull of `points` (Havok units)."""
    pts = np.unique(np.round(np.asarray(points, float), 6), axis=0)
    h = ConvexHull(pts)
    verts = pts[np.unique(h.simplices)]
    planes = []
    for eq in h.equations:                                       # n.x + d <= 0 inside
        if not any(np.allclose(eq, q, atol=1e-6) for q in planes):
            planes.append(eq)
    return verts, np.array(planes)


def convex_shape(nif, points, material):
    verts, planes = hull_planes(np.asarray(points, float) * HAVOK_SCALE)
    o = bytearray(struct.pack("<If", material, CONVEX_RADIUS)) + PROP + PROP
    o += struct.pack("<I", len(verts)) + b"".join(struct.pack("<4f", *v, 0) for v in verts)
    o += struct.pack("<I", len(planes)) + b"".join(struct.pack("<4f", *p) for p in planes)
    return nif.add("bhkConvexVerticesShape", o)


def collision(nif, root, hulls, material):
    co = nif.reserve(); body = nif.reserve()
    shapes = [convex_shape(nif, h, material) for h in hulls]
    if len(shapes) == 1:
        shape = shapes[0]
    else:
        o = bytearray(refs(shapes)) + struct.pack("<I", material) + PROP + PROP
        o += struct.pack("<I", len(shapes)) + b"\0\0\0\0" * len(shapes)
        shape = nif.add("bhkListShape", o)
    filt = struct.pack("<BBH", LAYER_STATIC, 0, 0)
    b = bytearray(struct.pack("<I", shape)) + filt + struct.pack("<iB3x", 0, 1) + PROP   # bhkWorldObject
    b += struct.pack("<BBHI", 1, 0, 0xFFFF, 0) + filt + b"\0" * 12                       # response, delay, filter copy
    b += struct.pack("<4f", 0, 0, 0, 0) + struct.pack("<4f", 0, 0, 0, 1)                 # translation, rotation xyzw
    b += b"\0" * 32 + b"\0" * 48 + b"\0" * 16                                           # velocities, inertia, centre
    b += struct.pack("<3f", 0.0, 0.1, 0.05)                                             # mass, linear, angular damping
    b += struct.pack("<2f", 1.0, 1.0)                                                   # time factor, gravity factor
    b += struct.pack("<2f", 0.5, 0.0)                                                   # friction, rolling friction
    b += struct.pack("<4f", 0.4, 104.4, 31.57, 0.15)                                    # restitution, max vel, penetration
    b += struct.pack("<4B", 7, 1, 1, 1)                                                 # fixed motion, no deactivation, fixed quality
    b += b"\0" * 4 + b"\0" * 12 + refs([]) + struct.pack("<H", 0)
    nif.put(body, "bhkRigidBody", b)
    nif.put(co, "bhkCollisionObject", struct.pack("<IHI", root, 1, body))
    return co


def build(piece, kit, tex_prefix, variant=""):
    """Returns (nif bytes, shapes [(material, texture pair, pos, nrm, uv, tri)], hulls)."""
    hulls = json.load(open(os.path.join(kit, "collision.json")))[piece]
    shapes = []
    for mat, pos, nrm, uv, tri in read_glb(os.path.join(kit, piece + ".glb")):
        texset, gloss, spec = MATERIALS[mat]
        pair = VARIANTS[variant].get(mat, (texset, texset + "_n")) if variant else (texset, texset + "_n")
        shapes += [(mat, pair, gloss, spec) + c for c in chunks(pos, nrm, uv, tri)]
    nif = Nif()
    root = nif.reserve()
    bsx = nif.add("BSXFlags", struct.pack("<II", nif.s("BSX"), 130))
    nif.s(piece)
    co = collision(nif, root, hulls, PIECE_HAVOK_MAT.get(piece, MAT_STONE))
    kids = [tri_shape(nif, "%s:%s" % (piece, mat), pos, nrm, uv, tri, pair, gloss, spec, tex_prefix)
            for mat, pair, gloss, spec, pos, nrm, uv, tri in shapes]
    prims = [(mat, pair, pos, nrm, uv, tri) for mat, pair, gloss, spec, pos, nrm, uv, tri in shapes]
    o = bytearray(struct.pack("<I", nif.s(piece)) + refs([bsx]) + struct.pack("<I", NONE))
    o += struct.pack("<I", 14) + struct.pack("<3f", 0, 0, 0) + struct.pack("<9f", *IDENT) + struct.pack("<f", 1)
    o += struct.pack("<I", co) + refs(kids) + refs([])
    nif.put(root, "BSFadeNode", o)
    return nif.tobytes(), prims, hulls


# ---------------------------------------------------------------- read back
class R:
    def __init__(self, d, p=0):
        self.d, self.p = d, p

    def u(self, fmt):
        v = struct.unpack_from("<" + fmt, self.d, self.p)
        self.p += struct.calcsize("<" + fmt)
        return v if len(v) > 1 else v[0]

    def raw(self, n):
        v = self.d[self.p:self.p + n]; self.p += n
        return v


def parse(data):
    """Independent reader: returns {types, strings, blocks:[(type, payload)], root}."""
    nl = data.index(b"\n")
    assert data[:nl] == b"Gamebryo File Format, Version 20.2.0.7"
    r = R(data, nl + 1)
    ver, endian, user, nblocks, stream = r.u("IBIII")
    assert (ver, endian, user, stream) == (0x14020007, 1, 12, 100)
    for _ in range(3):
        r.raw(r.u("B"))
    types = [r.raw(r.u("I")).decode() for _ in range(r.u("H"))]
    tidx = [r.u("H") for _ in range(nblocks)]
    sizes = [r.u("I") for _ in range(nblocks)]
    nstr, maxlen = r.u("II")
    strings = [r.raw(r.u("I")).decode() for _ in range(nstr)]
    assert maxlen == max(len(s) for s in strings)
    assert r.u("I") == 0
    blocks = [(types[t], r.raw(sz)) for t, sz in zip(tidx, sizes)]
    nroots, root = r.u("II")
    assert nroots == 1 and r.p == len(data), "trailing or missing bytes"
    return {"types": types, "strings": strings, "blocks": blocks, "root": root}


def verify(data, piece, prims, hulls):
    f = parse(data)
    bl = f["blocks"]
    t, b = bl[f["root"]]
    assert t == "BSFadeNode"
    r = R(b)
    assert f["strings"][r.u("I")] == piece
    extra = [r.u("I") for _ in range(r.u("I"))]; r.u("I")
    assert [bl[i][0] for i in extra] == ["BSXFlags"]
    r.raw(4 + 12 + 36 + 4)
    co = r.u("I")
    kids = [r.u("I") for _ in range(r.u("I"))]
    assert r.u("I") == 0 and r.p == len(b)
    assert len(kids) == len(prims)
    lo, hi, ntri = np.full(3, 1e9), np.full(3, -1e9), 0
    for k, (mat, pair, pos, nrm, uv, tri) in zip(kids, prims):
        t, b = bl[k]
        assert t == "BSTriShape"
        r = R(b)
        assert f["strings"][r.u("I")].endswith(mat)
        assert r.u("I") == 0; r.raw(4 + 4 + 12 + 36 + 4 + 4)
        cx, cy, cz, rad = r.u("4f")
        _skin, sh, _alpha = r.u("III")
        desc = r.u("Q")
        vsize = (desc & 0xF) * 4
        nt, nv, ds = r.u("HHI")
        assert vsize == 28 and ds == nv * vsize + nt * 6 and (nv, nt) == (len(pos), len(tri))
        v = np.frombuffer(r.raw(nv * vsize), dtype=[("p", "<f4", 3), ("bx", "<f4"), ("uv", "<f2", 2),
                                                    ("n", "u1", 3), ("by", "u1"), ("t", "u1", 3), ("bz", "u1")])
        ix = np.frombuffer(r.raw(nt * 6), "<u2")
        assert r.u("I") == 0 and r.p == len(b)
        assert ix.max() < nv and np.allclose(v["p"], pos, atol=1e-3)
        n = v["n"] / 127.5 - 1
        assert np.abs(np.linalg.norm(n, axis=1) - 1).max() < 0.03
        assert np.abs(np.sum(n * (v["t"] / 127.5 - 1), axis=1)).max() < 0.05
        assert np.linalg.norm(v["p"] - [cx, cy, cz], axis=1).max() <= rad + 1e-2
        assert np.abs(v["uv"].astype(float) - uv).max() < 0.01, "uv outside half-float precision"
        lo, hi, ntri = np.minimum(lo, v["p"].min(0)), np.maximum(hi, v["p"].max(0)), ntri + nt
        st, sb = bl[sh]
        assert st == "BSLightingShaderProperty" and len(sb) == 100
        tsi = struct.unpack_from("<I", sb, 40)[0]
        tt, tb = bl[tsi]
        assert tt == "BSShaderTextureSet"
        r2 = R(tb); tex = [r2.raw(r2.u("I")).decode() for _ in range(r2.u("I"))]
        assert len(tex) == 9 and tex[0].endswith(pair[0] + ".dds") and tex[1].endswith(pair[1] + ".dds") and r2.p == len(tb)
    t, b = bl[co]
    assert t == "bhkCollisionObject" and len(b) == 10
    target, _flags, body = struct.unpack("<IHI", b)
    assert target == f["root"] and bl[body][0] == "bhkRigidBody" and len(bl[body][1]) == 250
    shape = struct.unpack_from("<I", bl[body][1], 0)[0]
    if bl[shape][0] == "bhkListShape":
        r = R(bl[shape][1]); subs = [r.u("I") for _ in range(r.u("I"))]
    else:
        subs = [shape]
    assert len(subs) == len(hulls)
    for s, h in zip(subs, hulls):
        t, b = bl[s]
        assert t == "bhkConvexVerticesShape"
        r = R(b); r.raw(8 + 24)
        vs = np.array([r.u("4f") for _ in range(r.u("I"))])[:, :3]
        pl = np.array([r.u("4f") for _ in range(r.u("I"))])
        assert r.p == len(b)
        h = np.asarray(h, float) * HAVOK_SCALE
        assert np.allclose(vs.min(0), h.min(0), atol=1e-5) and np.allclose(vs.max(0), h.max(0), atol=1e-5)
        # every vertex on or behind every plane, and touching at least three
        dist = vs @ pl[:, :3].T + pl[:, 3]
        assert dist.max() < 1e-4 and ((np.abs(dist) < 1e-4).sum(1) >= 3).all()
        assert np.allclose(np.linalg.norm(pl[:, :3], axis=1), 1, atol=1e-5)
    return {"blocks": len(bl), "shapes": len(kids), "tris": int(ntri), "hulls": len(subs),
            "bounds": [np.round(lo, 2).tolist(), np.round(hi, 2).tolist()], "bytes": len(data)}


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser()
    ap.add_argument("--kit", default=os.path.join(here, "..", "assets", "kit"))
    ap.add_argument("--only", default="")
    ap.add_argument("--tex-prefix", default="textures\\mki\\mki_")
    a = ap.parse_args()
    col = json.load(open(os.path.join(a.kit, "collision.json")))
    names = [n for n in a.only.split(",") if n] or sorted(col)
    out = os.path.join(a.kit, "nif"); os.makedirs(out, exist_ok=True)
    report = {}
    jobs = [(p, "") for p in names]
    for p in names:                       # fade variants for pieces carrying Paint / IntCarved
        mats = {m for m, *_ in read_glb(os.path.join(a.kit, p + ".glb"))}
        if mats & {"Paint", "IntCarved"}:
            jobs += [(p, v) for v in VARIANTS]
    for piece, variant in jobs:
        data, prims, hulls = build(piece, a.kit, a.tex_prefix, variant)
        info = verify(data, piece, prims, hulls)
        fn = piece.lower() + (f"__{variant}" if variant else "") + ".nif"
        open(os.path.join(out, fn), "wb").write(data)
        report[fn] = info
        print("%-34s %8d bytes  %3d blocks  %2d shapes  %6d tris  %d hull(s)" % (
            fn, info["bytes"], info["blocks"], info["shapes"], info["tris"], info["hulls"]), flush=True)
    json.dump(report, open(os.path.join(out, "nif_report.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
