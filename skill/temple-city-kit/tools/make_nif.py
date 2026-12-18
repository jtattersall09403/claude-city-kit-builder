r"""Write Skyrim SE NIF files (game mesh + static collision) for the kit pieces. Pure Python.

    python3 make_nif.py [--kit ../assets/kit] [--only MK_Wall,...] [--tex-dir textures\\maya\\] [--prefix maya_]

Reads each piece's game mesh <kit>/game/<PIECE>.glb (make_game.py: Z-up, Skyrim units, one
primitive per kit material, MikkTSpace tangents, occlusion in COLOR_0) and <kit>/collision.json
(convex point sets, Skyrim units) and writes <kit>/nif/<piece lower-case>.nif:

    BSFadeNode
      BSXFlags (130 = havok + articulated, the usual value for a static with collision)
      bhkCollisionObject -> bhkRigidBody (fixed, layer STATIC) -> bhkConvexVerticesShape,
                                             or bhkListShape of them when a piece has several hulls
      one BSTriShape per material (32-byte vertices with colour) -> BSLightingShaderProperty
        (vertex colours on) -> BSShaderTextureSet: the material's shared textures,
        <tex-dir><prefix><material>.dds and _n.dds (specular in alpha), as make_dds.py names them

One shape per material is one draw call per material per placed piece.

File layout: Gamebryo 20.2.0.7, user version 12, stream 100 (Skyrim Special Edition).
After writing, every file is read back by an independent parser in this module (`verify`) which
walks the header, the block table and each block and compares counts, bounds and collision points
with the source. That proves the file is self-consistent; it does not replace opening the file in
NifSkope / the Creation Kit once, which is still owed (references/skyrim_export.md §2).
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

GLOSS, SPEC_STRENGTH = 30.0, 1.0       # each material's normal-map alpha carries its specular level
PIECE_HAVOK_MAT = {"MK_Door": MAT_WOOD}
VARIANTS = {}                         # (texture variants of a material: none in this kit)
MAX_V = 65536                         # BSTriShape counts vertices and triangles in 16 bits


# ---------------------------------------------------------------- glb in
def read_glb(path, tangents=False):
    """Return [(material name, positions Nx3, normals Nx3, uvs Nx2, triangles Mx3)], node transform applied;
    with tangents=True each entry also carries the TANGENT attribute (Nx4, xyz + handedness w)."""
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
            row = (g["materials"][p["material"]]["name"], pos, nrm, uv, tri)
            if tangents:
                col = acc(at["COLOR_0"]) if "COLOR_0" in at else None
                if col is not None and col.dtype != np.float32:
                    col = col.astype(np.float64) / np.iinfo(col.dtype).max
                row += (None if col is None else np.asarray(col, np.float64),)
                row = row[:5] + (acc(at["TANGENT"]).astype(np.float64),) + row[5:]
            out.append(row)
    return out


def mikk_space(nrm, tan):
    """(t, b) in Skyrim's layout from glTF MikkTSpace tangents: b = +u is the tangent itself; t = +v
    of the file's UVs (v down), i.e. minus the MikkTSpace bitangent w * (n x tangent)."""
    b = tan[:, :3] - nrm * np.sum(tan[:, :3] * nrm, axis=1, keepdims=True)
    b /= np.maximum(np.linalg.norm(b, axis=1, keepdims=True), 1e-12)
    t = -tan[:, 3:4] * np.cross(nrm, b)
    return t, b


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
        for txt in (b"temple-city-kit", b"", b""):          # creator, export info 1, 2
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


VDT = [("p", "<f4", 3), ("bx", "<f4"), ("uv", "<f2", 2), ("n", "u1", 3), ("by", "u1"), ("t", "u1", 3), ("bz", "u1"),
       ("c", "u1", 4)]                                         # 32 bytes: + vertex colour (RGBA)


def tri_shape(nif, name, pos, nrm, uv, tri, tan, col, texpair, tex_dir):
    assert len(pos) < 65536 and len(tri) < 65536, name
    t, b = mikk_space(nrm, tan)
    centre = (pos.min(0) + pos.max(0)) / 2
    radius = float(np.linalg.norm(pos - centre, axis=1).max())
    vd = np.zeros(len(pos), dtype=VDT)
    assert vd.dtype.itemsize == 32
    vd["p"] = pos; vd["bx"] = b[:, 0]; vd["uv"] = uv
    vd["n"] = snorm(nrm); vd["by"] = snorm(b[:, 1]); vd["t"] = snorm(t); vd["bz"] = snorm(b[:, 2])
    c = np.ones((len(pos), 4)) if col is None else np.c_[col[:, :3], np.ones(len(pos))]
    vd["c"] = np.clip(np.round(c * 255), 0, 255).astype(np.uint8)
    vbytes = vd.tobytes(); tbytes = tri.astype("<u2").tobytes()

    ts = bytearray(struct.pack("<I", 9))
    for path in (tex_dir + texpair[0] + ".dds", tex_dir + texpair[1] + ".dds") + ("",) * 7:
        ts += struct.pack("<I", len(path)) + path.encode()
    ts_i = nif.add("BSShaderTextureSet", ts)

    sh = bytearray(struct.pack("<I", 0))                         # shader type: default
    sh += struct.pack("<I", NONE) + refs([]) + struct.pack("<I", NONE)   # name, extra data, controller
    sh += struct.pack("<II", 0x82400301, 0x00008021)             # flags 1, flags 2 (+ vertex colours)
    sh += struct.pack("<4f", 0, 0, 1, 1)                         # uv offset, uv scale
    sh += struct.pack("<I", ts_i)
    sh += struct.pack("<3ff", 0, 0, 0, 1.0)                      # emissive colour, multiple
    sh += struct.pack("<Ifff", 3, 1.0, 0.0, GLOSS)               # clamp mode (wrap), alpha, refraction, gloss
    sh += struct.pack("<3ff", 1, 1, 1, SPEC_STRENGTH)            # specular colour, strength
    sh += struct.pack("<ff", 0.3, 2.0)                           # soft lighting, rim power
    sh_i = nif.add("BSLightingShaderProperty", sh)

    o = bytearray(struct.pack("<I", nif.s(name)) + refs([]) + struct.pack("<I", NONE))
    o += struct.pack("<I", 14) + struct.pack("<3f", 0, 0, 0) + struct.pack("<9f", *IDENT) + struct.pack("<f", 1)
    o += struct.pack("<I", NONE)                                 # collision
    o += struct.pack("<4f", *centre, radius)
    o += struct.pack("<III", NONE, sh_i, NONE)                   # skin, shader, alpha
    o += struct.pack("<Q", 0x0003B00007650408)                   # position, uv, normal, tangent, colour; 32 bytes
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


def textures(mat, variant, matfile, texsrc):
    """(albedo, normal) texture names of a kit material, for a paint variant if it has one."""
    base = matfile[mat]
    alb = VARIANTS.get(variant, {}).get(mat, base)
    nrm = alb + "_n" if os.path.exists(os.path.join(texsrc, alb + "_n.png")) else base + "_n"
    return alb, nrm


def material_files(kit):
    """kit material -> texture name (materials.json where the kit has one, else the name in lower case)."""
    mp = os.path.join(kit, "materials.json")
    m = {m: f for m, f, _ in json.load(open(mp))} if os.path.exists(mp) else {}
    return lambda mat: m.get(mat, mat.lower())


def build_rows(name, rows, hulls, havok_mat, tex_dir, matfile, texsrc="", variant="", prefix=""):
    """One NIF from game-mesh rows [(material, pos, nrm, uv, tri, tan, col)]: one BSTriShape per row
    (one draw call each), collision from convex point sets. Returns (nif bytes, shapes, hulls)."""
    nif = Nif()
    root = nif.reserve()
    bsx = nif.add("BSXFlags", struct.pack("<II", nif.s("BSX"), 130 if hulls else 0))
    nif.s(name)
    co = collision(nif, root, hulls, havok_mat) if hulls else NONE      # LOD meshes: none
    kids, prims = [], []
    for mat, pos, nrm, uv, tri, tan, col in rows:
        assert len(pos) < MAX_V and len(tri) < MAX_V, "%s: shape over the BSTriShape limit" % name
        pair = tuple(prefix + t for t in textures(mat, variant, {mat: matfile(mat)}, texsrc))
        kids.append(tri_shape(nif, f"{name}:{mat}", pos, nrm, uv, tri, tan, col, pair, tex_dir))
        prims.append((mat, pair, pos, nrm, uv, tri))
    o = bytearray(struct.pack("<I", nif.s(name)) + refs([bsx]) + struct.pack("<I", NONE))
    o += struct.pack("<I", 14) + struct.pack("<3f", 0, 0, 0) + struct.pack("<9f", *IDENT) + struct.pack("<f", 1)
    o += struct.pack("<I", co) + refs(kids) + refs([])
    nif.put(root, "BSFadeNode", o)
    return nif.tobytes(), prims, hulls


def build(piece, kit, tex_dir, texsrc, variant="", prefix=""):
    """A kit piece's NIF: its game mesh (one shape per material) and its collision hulls."""
    hulls = json.load(open(os.path.join(kit, "collision.json")))[piece]
    rows = read_glb(os.path.join(kit, "game", piece + ".glb"), tangents=True)
    return build_rows(piece, rows, hulls, PIECE_HAVOK_MAT.get(piece, MAT_STONE), tex_dir, material_files(kit),
                      texsrc, variant, prefix)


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
        assert f["strings"][r.u("I")] == f"{piece}:{mat}"
        assert r.u("I") == 0; r.raw(4 + 4 + 12 + 36 + 4 + 4)
        cx, cy, cz, rad = r.u("4f")
        _skin, sh, _alpha = r.u("III")
        desc = r.u("Q")
        vsize = (desc & 0xF) * 4
        nt, nv, ds = r.u("HHI")
        assert vsize == 32 and desc >> 44 & 0x20 and ds == nv * vsize + nt * 6 and (nv, nt) == (len(pos), len(tri))
        v = np.frombuffer(r.raw(nv * vsize), dtype=VDT)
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
    if co == NONE:
        assert not hulls
        return {"blocks": len(bl), "shapes": len(kids), "tris": int(ntri), "hulls": 0,
                "bounds": [np.round(lo, 2).tolist(), np.round(hi, 2).tolist()], "bytes": len(data)}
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
    ap.add_argument("--tex-dir", default="textures\\maya\\")
    ap.add_argument("--prefix", default="maya_", help="as make_dds.py --prefix")
    ap.add_argument("--tex", default=os.path.join(here, "..", "assets", "textures"), help="the material PNGs")
    a = ap.parse_args()
    col = json.load(open(os.path.join(a.kit, "collision.json")))
    names = [n for n in a.only.split(",") if n] or sorted(col)
    out = os.path.join(a.kit, "nif"); os.makedirs(out, exist_ok=True)
    report = {}
    jobs = [(p, "") for p in names]
    stats = json.load(open(os.path.join(a.kit, "game", "game_stats.json")))
    for p in names:                       # texture variants (none in this kit)
        jobs += [(p, v) for v in stats[p].get("variants", [])]
    for piece, variant in jobs:
        data, prims, hulls = build(piece, a.kit, a.tex_dir, a.tex, variant, a.prefix)
        info = verify(data, piece, prims, hulls)
        fn = piece.lower() + (f"__{variant}" if variant else "") + ".nif"
        open(os.path.join(out, fn), "wb").write(data)
        report[fn] = info
        print("%-34s %8d bytes  %3d blocks  %2d shapes  %6d tris  %d hull(s)" % (
            fn, info["bytes"], info["blocks"], info["shapes"], info["tris"], info["hulls"]), flush=True)
    json.dump(report, open(os.path.join(out, "nif_report.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
