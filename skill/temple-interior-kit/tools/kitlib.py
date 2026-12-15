"""Kit-building library for the interior kit (runs inside Blender's Python module, `pip install bpy`).
Vendored from the exterior kit (skill/temple-city-kit/tools/kitlib.py) with the interior
material slots, so this skill has no dependency on the exterior skill.

Units: 1 Blender unit = 1 Skyrim unit (~1.43 cm). Grid cell C = 256 u (3.66 m). Z up.
A piece is a function `fn(b: Builder)` that adds boxes / prisms / quads (and optional collision
hulls) to a Builder. `register()` adds it to the registry with weathering + collision specs.

Pipeline per piece (Builder.finish):
  1. union all parts (exact boolean)                -> clean manifold
  2. bevel convex edges (1.5u, 2 segments)          -> catches light like vanilla kits
  3. weathering cutters (exact boolean difference): -> real geometry
       chips   : random convex chunks bitten out of exposed convex edges
       cracks  : jagged chains of thin V-wedges on large faces
       grooves : V-grooves along masonry course joints (match the texture rows)
  4. triangulate; export render mesh, _LOD (no bevel / no weathering) and _COL (convex hulls)
"""
import bpy, bmesh, math, os, json, random
from mathutils import Vector, Matrix

C = 256.0
H = C / 2
# Interior material slots (index = material slot in every exported mesh)
STONE, FLOOR, FRIEZE, RELIEF, CEIL, WOOD, PAINT, METAL = range(8)
MATNAMES = ["IntStone", "IntFloor", "IntFrieze", "IntRelief", "IntCeiling", "IntWood", "IntPaint", "IntMetal"]
TEXFILES = ["int_stone", "int_floor", "int_frieze", "int_relief", "int_ceiling", "int_wood", "int_paint", "int_metal"]
BAND_MATS = (FRIEZE, PAINT)     # side faces: tile along the band, fit its height
FIT_MATS = (RELIEF,)            # side faces: fit the whole face 0..1
NOCHIP_MATS = (WOOD, RELIEF, METAL, PAINT, FRIEZE)
MAS, PAV = STONE, FLOOR         # aliases used by the vendored code below

REGISTRY = {}


def register(name, fn, desc="", weather=None, tags=()):
    """weather: dict(chips=per-100u-of-edge density, chip_r=(rmin,rmax), chip_zmin, chip_zmax,
    cracks=count, crack_mats=(...), grooves=[z,...] course joints on side faces, seed)"""
    REGISTRY[name] = dict(fn=fn, desc=desc, weather=weather or {}, tags=tags)
    return fn


# ------------------------------------------------------------------ builder
def box_uv(p, n):
    ax = max(range(3), key=lambda i: abs(n[i]))
    if ax == 2:
        return p[0] / C, p[1] / C
    if ax == 0:
        return (p[1] if n[0] > 0 else -p[1]) / C, p[2] / C
    return (-p[0] if n[1] > 0 else p[0]) / C, p[2] / C


class Builder:
    def __init__(self):
        self.parts = []
        self.hulls = []          # collision: list of point lists (each a convex hull)
        self.new_part()

    # --- render geometry
    def new_part(self):
        self.bm = bmesh.new()
        self.uv = self.bm.loops.layers.uv.new("UVMap")
        self.parts.append(self.bm)

    def quad(self, pts, mat, uvmode=None):
        vs = [self.bm.verts.new(p) for p in pts]
        f = self.bm.faces.new(vs)
        f.material_index = mat
        f.normal_update()
        for l in f.loops:
            p = l.vert.co
            l[self.uv].uv = uvmode(p, f.normal) if uvmode else box_uv(p, f.normal)
        return f

    def box(self, x0, x1, y0, y1, z0, z1, top=STONE, side=STONE, bottom=STONE, sides=None, skip=()):
        """Axis-aligned box. sides: {'-x','+x','-y','+y'} material overrides. TRIM faces get UVs
        that tile along the band and fit its height; ACC faces fit the whole face (0..1)."""
        self.new_part()
        sides = sides or {}
        P = lambda x, y, z: (x, y, z)
        F = {"top": [P(x0, y0, z1), P(x1, y0, z1), P(x1, y1, z1), P(x0, y1, z1)],
             "bottom": [P(x0, y0, z0), P(x0, y1, z0), P(x1, y1, z0), P(x1, y0, z0)],
             "-y": [P(x0, y0, z0), P(x1, y0, z0), P(x1, y0, z1), P(x0, y0, z1)],
             "+y": [P(x1, y1, z0), P(x0, y1, z0), P(x0, y1, z1), P(x1, y1, z1)],
             "-x": [P(x0, y1, z0), P(x0, y0, z0), P(x0, y0, z1), P(x0, y1, z1)],
             "+x": [P(x1, y0, z0), P(x1, y1, z0), P(x1, y1, z1), P(x1, y0, z1)]}
        for k, pts in F.items():
            if k in skip:
                continue
            m = top if k == "top" else bottom if k == "bottom" else sides.get(k, side)
            mode = None
            if k not in ("top", "bottom") and m in BAND_MATS + FIT_MATS:
                along_x = k in ("-y", "+y")
                sgn = 1 if k in ("-y", "+x") else -1
                a0, a1 = (x0, x1) if along_x else (y0, y1)
                if m in BAND_MATS:
                    mode = (lambda p, n, ax=along_x, s=sgn: (s * (p[0] if ax else p[1]) / C,
                                                             (p[2] - z0) / (z1 - z0)))
                else:
                    mode = (lambda p, n, ax=along_x, s=sgn, a0=a0, a1=a1:
                            (((p[0] if ax else p[1]) - a0) / (a1 - a0) if s > 0 else
                             1 - ((p[0] if ax else p[1]) - a0) / (a1 - a0), (p[2] - z0) / (z1 - z0)))
            if m == WOOD:
                # grain (texture v) runs along the longest axis of the box
                L = max(range(3), key=lambda i: (x1 - x0, y1 - y0, z1 - z0)[i])
                O = [i for i in range(3) if i != L]
                mode = (lambda p, n, L=L, O=O: ((p[O[0]] if abs(n[O[0]]) < .5 else p[O[1]]) / C, p[L] / C))
            self.quad(pts, m, mode)

    def prism_x(self, x0, x1, profile, mats, cap=MAS):
        """Extrude a convex (y,z) polygon (CCW seen from +x) along x."""
        self.new_part()
        n = len(profile)
        for i in range(n):
            (y0, z0), (y1, z1) = profile[i], profile[(i + 1) % n]
            self.quad([(x0, y0, z0), (x0, y1, z1), (x1, y1, z1), (x1, y0, z0)], mats[i])
        self.quad([(x1, y, z) for y, z in profile], cap)
        self.quad([(x0, y, z) for y, z in reversed(profile)], cap)

    # --- collision
    def col_box(self, x0, x1, y0, y1, z0, z1):
        self.hulls.append([(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)])

    def col_hull(self, pts):
        self.hulls.append([tuple(p) for p in pts])


# ------------------------------------------------------------------ blender helpers
def make_materials(texdir):
    mats = []
    for name, tf in zip(MATNAMES, TEXFILES):
        m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
        m.use_nodes = True
        nt = m.node_tree
        bsdf = nt.nodes.get("Principled BSDF")
        p = os.path.join(texdir, tf + ".png")
        if os.path.exists(p):
            t = nt.nodes.new("ShaderNodeTexImage"); t.image = bpy.data.images.load(p)
            nt.links.new(t.outputs["Color"], bsdf.inputs["Base Color"])
        bsdf.inputs["Roughness"].default_value = 0.55 if name == "IntMetal" else 0.9
        bsdf.inputs["Metallic"].default_value = 0.8 if name == "IntMetal" else 0.0
        mats.append(m)
    return mats


def bm_to_object(bm, name, mats, link=True):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    for m in mats:
        me.materials.append(m)
    ob = bpy.data.objects.new(name, me)
    if link:
        bpy.context.scene.collection.objects.link(ob)
    return ob


def apply_boolean(base, objs, op):
    if not objs:
        return
    col = bpy.data.collections.new(base.name + "_ops")
    bpy.context.scene.collection.children.link(col)
    for o in objs:
        for c in o.users_collection:
            c.objects.unlink(o)
        col.objects.link(o)
    mod = base.modifiers.new("BOOL", "BOOLEAN")
    mod.operation = op; mod.operand_type = "COLLECTION"; mod.collection = col
    mod.solver = "EXACT"; mod.material_mode = "INDEX"
    if op == "UNION":
        mod.use_self = True
    bpy.context.view_layer.objects.active = base
    bpy.ops.object.modifier_apply(modifier="BOOL")
    for o in list(col.objects):
        bpy.data.objects.remove(o)
    bpy.data.collections.remove(col)


def cleanup(ob):
    bm = bmesh.new(); bm.from_mesh(ob.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.05)
    bmesh.ops.dissolve_limit(bm, angle_limit=0.001, verts=bm.verts, edges=bm.edges,
                             delimit={"MATERIAL", "UV"})
    bm.to_mesh(ob.data); bm.free()


def hull_object(points, name, mats, mat=MAS):
    """Convex hull of points as a closed mesh with box UVs (used for cutters & collision)."""
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    vs = [bm.verts.new(p) for p in points]
    res = bmesh.ops.convex_hull(bm, input=vs)
    for g in res.get("geom_interior", []) + res.get("geom_unused", []):
        if isinstance(g, bmesh.types.BMVert) and g.is_valid:
            bm.verts.remove(g)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    for f in bm.faces:
        f.material_index = mat
        for l in f.loops:
            l[uv].uv = box_uv(l.vert.co, f.normal)
    return bm_to_object(bm, name, mats)


# ------------------------------------------------------------------ weathering
def _rand_rot(rng):
    return (Matrix.Rotation(rng.uniform(0, 6.283), 3, "Z") @ Matrix.Rotation(rng.uniform(0, 6.283), 3, "Y")
            @ Matrix.Rotation(rng.uniform(0, 6.283), 3, "X"))


def chip_cutters(base, w, mats, rng):
    """Random convex chunks centred just outside sampled points of exposed convex edges."""
    dens = w.get("chips", 0)
    if not dens:
        return []
    rmin, rmax = w.get("chip_r", (4, 12))
    zmin, zmax = w.get("chip_zmin", 4), w.get("chip_zmax", 1e9)
    keep = w.get("chip_filter")
    bm = bmesh.new(); bm.from_mesh(base.data); bm.edges.ensure_lookup_table()
    cand = []
    for e in bm.edges:
        if len(e.link_faces) != 2 or not e.is_convex:
            continue
        if any(f.material_index in NOCHIP_MATS for f in e.link_faces):
            continue
        # skip edges of thin plates: both faces must be at least ~2 chip radii deep
        if min(f.calc_area() for f in e.link_faces) < (rmax * 2.2) ** 2:
            continue
        n0, n1 = e.link_faces[0].normal, e.link_faces[1].normal
        if n0.angle(n1, 0) < math.radians(55):
            continue
        cand.append((e.verts[0].co.copy(), e.verts[1].co.copy(), (n0 + n1).normalized(), e.calc_length()))
    bm.free()
    out = []
    for a, b, nrm, L in cand:
        k = L / 100 * dens
        cnt = int(k) + (1 if rng.random() < k - int(k) else 0)
        for _ in range(cnt):
            p = a.lerp(b, rng.uniform(.05, .95))
            if not (zmin <= p.z <= zmax) or (keep and not keep(p)):
                continue
            r = rng.uniform(rmin, rmax)
            cen = p + nrm * r * rng.uniform(0.0, .3)
            R = _rand_rot(rng)
            pts = []
            for _ in range(11):
                v = Vector((rng.gauss(0, 1), rng.gauss(0, 1), rng.gauss(0, 1))).normalized()
                v = Vector((v.x * r, v.y * r * rng.uniform(.5, .9), v.z * r * rng.uniform(.4, .8)))
                pts.append(cen + R @ v)
            out.append(hull_object(pts, "chip", mats))
    return out


def crack_cutters(base, w, mats, rng):
    """Jagged chains of thin V-wedges on large faces of the given materials."""
    n = w.get("cracks", 0)
    if not n:
        return []
    allowed = set(w.get("crack_mats", (STONE,)))
    zmin = w.get("crack_zmin", 6)
    me = base.data
    faces = [(p, p.area) for p in me.polygons if p.material_index in allowed and p.area > 1500
             and p.center.z > zmin]
    if not faces:
        return []
    tot = sum(a for _, a in faces)
    out = []
    for _ in range(n):
        x = rng.uniform(0, tot)
        for p, a in faces:
            x -= a
            if x <= 0:
                break
        nrm = Vector(p.normal)
        vs = [Vector(me.vertices[i].co) for i in p.vertices]
        # random point in polygon bounding box, projected onto plane
        t1 = (vs[1] - vs[0]).normalized()
        t2 = nrm.cross(t1).normalized()
        cs = [((v - vs[0]).dot(t1), (v - vs[0]).dot(t2)) for v in vs]
        u0, u1 = min(c[0] for c in cs), max(c[0] for c in cs)
        v0, v1 = min(c[1] for c in cs), max(c[1] for c in cs)
        q = vs[0] + t1 * rng.uniform(u0 + 8, max(u0 + 9, u1 - 8)) + t2 * rng.uniform(v0 + 8, max(v0 + 9, v1 - 8))
        # mostly-vertical cracks on walls, any direction on floors
        ang = rng.uniform(0, 6.283) if abs(nrm.z) > .7 else rng.gauss(math.pi / 2, .6)
        segs = rng.randint(3, 6)
        width = rng.uniform(3.0, 5.0)
        for s in range(segs):
            d = (t1 * math.cos(ang) + t2 * math.sin(ang)).normalized()
            L = rng.uniform(12, 30)
            q2 = q + d * L
            side = nrm.cross(d).normalized()
            wd = width * (1 - s / (segs + 1))
            dep = rng.uniform(6, 12)
            pts = []
            for e in (q - d * 1.0, q2 + d * 1.0):
                pts += [e + nrm * 1.0 + side * wd / 2, e + nrm * 1.0 - side * wd / 2, e - nrm * dep]
            out.append(hull_object(pts, "crack", mats))
            q = q2
            ang += rng.uniform(-.6, .6)
    return out


def remove_islands(ob, min_size):
    """Delete loose mesh islands smaller than min_size (fragments left by cutters on thin parts)."""
    bm = bmesh.new(); bm.from_mesh(ob.data); bm.faces.ensure_lookup_table()
    seen, kill = set(), []
    for f in bm.faces:
        if f.index in seen:
            continue
        stack, isl = [f], []
        seen.add(f.index)
        while stack:
            g = stack.pop(); isl.append(g)
            for e in g.edges:
                for h in e.link_faces:
                    if h.index not in seen:
                        seen.add(h.index); stack.append(h)
        vs = {v for g in isl for v in g.verts}
        xs = [v.co for v in vs]
        diag = (Vector((max(c.x for c in xs), max(c.y for c in xs), max(c.z for c in xs))) -
                Vector((min(c.x for c in xs), min(c.y for c in xs), min(c.z for c in xs)))).length
        if diag < min_size:
            kill += isl
    if kill:
        bmesh.ops.delete(bm, geom=kill, context="FACES")
    bm.to_mesh(ob.data); bm.free()
    return len(kill)


JOINT_MATS = {STONE: "int_stone"}


def _pip(pt, poly):
    x, y = pt; inside = False
    for i in range(len(poly)):
        (x0, y0), (x1, y1) = poly[i], poly[i - 1]
        if (y0 > y) != (y1 > y) and x < (x1 - x0) * (y - y0) / (y1 - y0 + 1e-12) + x0:
            inside = not inside
    return inside


def joint_cutters(base, joints, mats, width=2.4, depth=2.6, step=2.0):
    """Cut the texture's stone joints into the geometry: for every axis-aligned face of a
    jointed material, map the bond layout (joints.json, UV space) back to 3D and cut a
    V-groove along each joint segment that lies inside the face polygon."""
    if not joints:
        return []
    me = base.data
    out = []
    for poly in me.polygons:
        key = JOINT_MATS.get(poly.material_index)
        if not key or key not in joints or poly.area < 300:
            continue
        nrm = Vector(poly.normal)
        ax = max(range(3), key=lambda i: abs(nrm[i]))
        if abs(nrm[ax]) < .999:
            continue
        sg = 1 if nrm[ax] > 0 else -1
        plane = me.vertices[poly.vertices[0]].co[ax]
        # forward (3D->uv*C) and inverse maps matching box_uv
        if ax == 2:
            fw = lambda p: (p[0], p[1]); inv = lambda u, v: Vector((u, v, plane))
        elif ax == 0:
            fw = lambda p, s=sg: (s * p[1], p[2]); inv = lambda u, v, s=sg: Vector((plane, s * u, v))
        else:
            fw = lambda p, s=sg: (-s * p[0], p[2]); inv = lambda u, v, s=sg: Vector((-s * u, plane, v))
        P2 = [fw(me.vertices[i].co) for i in poly.vertices]
        u0, u1 = min(p[0] for p in P2), max(p[0] for p in P2)
        v0, v1 = min(p[1] for p in P2), max(p[1] for p in P2)
        segs = []
        J = joints[key]
        for tv in range(math.floor(v0 / C) - 1, math.ceil(v1 / C) + 1):
            for row in J["rows"]:
                vb = (tv + row["v0"]) * C          # horizontal joint at the bottom of each row
                if v0 - 1 < vb < v1 + 1:
                    segs.append(((u0, vb), (u1, vb)))
                ra, rb = (tv + row["v0"]) * C, (tv + row["v1"]) * C
                if rb < v0 or ra > v1:
                    continue
                for tu in range(math.floor(u0 / C) - 1, math.ceil(u1 / C) + 1):
                    for uj in row["u"]:
                        x = (tu + uj) * C
                        if u0 - 1 < x < u1 + 1:
                            segs.append(((x, max(ra, v0)), (x, min(rb, v1))))
        # clip each segment to the polygon by sampling, emit runs
        for (a, b) in segs:
            L = math.hypot(b[0] - a[0], b[1] - a[1])
            if L < 1:
                continue
            k = max(2, int(L / step))
            run = None
            for i in range(k + 1):
                t = i / k
                q = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
                ins = _pip(q, P2)
                if ins and run is None:
                    run = [q, q]
                elif ins:
                    run[1] = q
                if (not ins or i == k) and run is not None:
                    if math.hypot(run[1][0] - run[0][0], run[1][1] - run[0][1]) > 3:
                        pa, pb = inv(*run[0]), inv(*run[1])
                        d = (pb - pa).normalized()
                        side = nrm.cross(d).normalized()
                        pts = []
                        for e in (pa - d * 1.2, pb + d * 1.2):
                            pts += [e + nrm * .8 + side * width, e + nrm * .8 - side * width, e - nrm * depth]
                        out.append(hull_object(pts, "joint", mats))
                    run = None
    return out


def groove_cutters(base, w, mats):
    """V-grooves along course joints at the given heights on all four side faces of a block
    (only meaningful for MK_Platform-like cubes centred on the origin)."""
    zs = w.get("grooves")
    if not zs:
        return []
    out = []
    ext = w.get("groove_extent", H)
    for z in zs:
        for ax, sgn in ((0, 1), (0, -1), (1, 1), (1, -1)):
            pts = []
            for t in (-ext - 2, ext + 2):
                for dz, dn in ((-2.6, 1.5), (2.6, 1.5), (0, -3.2)):
                    p = [0, 0, z + dz]
                    p[ax] = sgn * (ext + dn)
                    p[1 - ax] = t
                    pts.append(p)
            out.append(hull_object(pts, "groove", mats))
    return out


# ------------------------------------------------------------------ finishing / export
def finish(b, name, mats, bevel=1.5, weather=None, seed=0, lod=False, joints=None):
    objs = []
    for i, bm in enumerate(b.parts):
        if len(bm.faces) == 0:
            bm.free(); continue
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.01)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        objs.append(bm_to_object(bm, f"{name}_p{i}", mats))
    base = objs[0]
    base.name = name; base.data.name = name
    apply_boolean(base, objs[1:], "UNION")
    cleanup(base)
    if not lod:
        w = weather or {}
        rng = random.Random(w.get("seed", seed))
        chips = chip_cutters(base, w, mats, rng)      # sample sharp edges BEFORE bevelling
        if bevel:
            bv = base.modifiers.new("B", "BEVEL")
            bv.width = bevel; bv.segments = 2; bv.limit_method = "ANGLE"
            bv.angle_limit = math.radians(40); bv.harden_normals = True; bv.miter_outer = "MITER_ARC"
            bpy.context.view_layer.objects.active = base
            bpy.ops.object.modifier_apply(modifier="B")
        cut = chips + crack_cutters(base, w, mats, rng) + (joint_cutters(base, joints, mats) if w.get("joints", True) else [])
        apply_boolean(base, cut, "DIFFERENCE")
        remove_islands(base, w.get("min_island", 14))
    bpy.context.view_layer.objects.active = base
    t = base.modifiers.new("T", "TRIANGULATE")
    bpy.ops.object.modifier_apply(modifier="T")
    # flat-ish shading: autosmooth by angle keeps bevels soft but chips crisp
    for p in base.data.polygons:
        p.use_smooth = False
    return base


def collision_object(b, name, mats):
    """All hulls joined in one object named <name>_COL (each hull a separate mesh island)."""
    hulls = b.hulls
    if not hulls:   # fallback: bounding box of the render parts
        xs, ys, zs = [], [], []
        for bm in b.parts:
            for v in bm.verts:
                xs.append(v.co.x); ys.append(v.co.y); zs.append(v.co.z)
        hulls = [[(x, y, z) for x in (min(xs), max(xs)) for y in (min(ys), max(ys)) for z in (min(zs), max(zs))]]
    obs = [hull_object(h, f"{name}_COL_{i}", mats) for i, h in enumerate(hulls)]
    bpy.ops.object.select_all(action="DESELECT")
    for o in obs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = obs[0]
    if len(obs) > 1:
        bpy.ops.object.join()
    ob = bpy.context.view_layer.objects.active
    ob.name = name + "_COL"; ob.data.name = name + "_COL"
    return ob, hulls


def export(ob, path_noext, gltf_json=True):
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.export_scene.gltf(filepath=path_noext + ".glb", use_selection=True, export_format="GLB",
                              export_yup=False, export_image_format="NONE", export_apply=True)
    bpy.ops.wm.obj_export(filepath=path_noext + ".obj", export_selected_objects=True, forward_axis="Y",
                          up_axis="Z", export_materials=True, path_mode="RELATIVE")
    bpy.ops.export_scene.fbx(filepath=path_noext + ".fbx", use_selection=True, axis_forward="Y", axis_up="Z",
                             global_scale=1.0, apply_unit_scale=False, path_mode="RELATIVE")
    if gltf_json:
        glb_to_json(path_noext + ".glb")


def glb_to_json(path):
    """GLB -> self-contained .gltf.json (data-URI buffer) that static hosts serve as JSON."""
    import struct, base64
    b = open(path, "rb").read()
    jl = struct.unpack_from("<I", b, 12)[0]
    j = json.loads(b[20:20 + jl])
    off = 20 + jl
    bl = struct.unpack_from("<I", b, off)[0]
    j["buffers"][0]["uri"] = "data:application/octet-stream;base64," + base64.b64encode(b[off + 8:off + 8 + bl]).decode()
    json.dump(j, open(path[:-4] + ".gltf.json", "w"), separators=(",", ":"))


def tri_count(ob):
    return sum(len(p.vertices) - 2 for p in ob.data.polygons)
