"""Kit-building library (runs inside Blender's Python module, `pip install bpy`).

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
MAS, PAV, TRIM, ACC, ROOF, WOOD, MONO, MORT = 0, 1, 2, 3, 4, 5, 6, 7
MATNAMES = ["Masonry", "Paving", "Trim", "Accent", "RoofCap", "Wood", "Monolith", "Mortar"]
TEXFILES = ["masonry", "paving", "trim", "accent", "roofcap", "wood", "monolith", "mortar"]

REGISTRY = {}


def register(name, fn, desc="", weather=None, tags=(), sockets=None, cull=None):
    """weather: dict(chips=per-100u-of-edge density, chip_r=(rmin,rmax), chip_zmin, chip_zmax,
    cracks=count, crack_mats=(...), seed, joints=True, fret=True)
    sockets: named attachment points {name: dict(pos=(x,y,z), rot=deg, piece="MK_...", desc="")}
    in the piece's local frame. build_kit writes them to sockets.json and as SOCKET_<name> empties;
    layout code places children with attach(parent_ref, name) so nobody hand-computes offsets.
    cull: optional {side letter: (axis 0/1/2, sign +1/-1, plane)} faces that can be buried by
    neighbours. Layouts then reference <name>_<exposed letters> (e.g. MK_Platform_TS) and build_kit
    builds just those variants: hidden faces deleted, no chips on buried edges."""
    REGISTRY[name] = dict(fn=fn, desc=desc, weather=weather or {}, tags=tags, sockets=sockets or {},
                          cull=cull or {})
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

    def box(self, x0, x1, y0, y1, z0, z1, top=PAV, side=MAS, bottom=MAS, sides=None, skip=()):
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
            if k not in ("top", "bottom") and m in (TRIM, ACC):
                along_x = k in ("-y", "+y")
                sgn = 1 if k in ("-y", "+x") else -1
                a0, a1 = (x0, x1) if along_x else (y0, y1)
                if m == TRIM:
                    mode = (lambda p, n, ax=along_x, s=sgn: (s * (p[0] if ax else p[1]) / C,
                                                             (p[2] - z0) / (z1 - z0)))
                else:
                    mode = (lambda p, n, ax=along_x, s=sgn, a0=a0, a1=a1:
                            (((p[0] if ax else p[1]) - a0) / (a1 - a0) if s > 0 else
                             1 - ((p[0] if ax else p[1]) - a0) / (a1 - a0), (p[2] - z0) / (z1 - z0)))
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
        bsdf.inputs["Roughness"].default_value = 0.9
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


HIDDEN = []   # (axis, sign, plane) of faces buried by neighbours, set by build_kit per variant


def _near_hidden(p, margin):
    return any(sg * (p[ax] - pl) > -margin for ax, sg, pl in HIDDEN)


def cull_hidden(ob, margin=3.0):
    """Delete faces lying on (or protruding past) buried sides of a cull variant."""
    if not HIDDEN:
        return
    bm = bmesh.new(); bm.from_mesh(ob.data)
    kill = []
    for f in bm.faces:
        c = f.calc_center_median(); n = f.normal
        for ax, sg, pl in HIDDEN:
            d = sg * (c[ax] - pl)
            if d > .5 or (d > -margin and n[ax] * sg > .3):
                kill.append(f); break
    bmesh.ops.delete(bm, geom=kill, context="FACES")
    bm.to_mesh(ob.data); bm.free()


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
        if any(f.material_index in (WOOD, ACC) for f in e.link_faces):
            continue
        # skip edges of thin plates: both faces must be at least ~2 chip radii deep
        if min(f.calc_area() for f in e.link_faces) < (rmax * 2.2) ** 2:
            continue
        n0, n1 = e.link_faces[0].normal, e.link_faces[1].normal
        if n0.angle(n1, 0) < math.radians(55):
            continue
        if HIDDEN and _near_hidden((e.verts[0].co + e.verts[1].co) / 2, 12):
            continue                                     # buried edge: no chips
        cand.append((e.verts[0].co.copy(), e.verts[1].co.copy(), n0.copy(), n1.copy(), e.calc_length()))
    bm.free()
    out = []
    for a, b, n0, n1, L in cand:
        k = L / 100 * dens
        cnt = int(k) + (1 if rng.random() < k - int(k) else 0)
        t = (b - a).normalized()
        nrm = (n0 + n1).normalized()
        # in-face directions pointing away from the edge
        u0 = -(n1 - n1.dot(n0) * n0).normalized()
        u1 = -(n0 - n0.dot(n1) * n1).normalized()
        for _ in range(cnt):
            r = rng.uniform(rmin, rmax)
            half = r * rng.uniform(1.0, 2.2)                 # spall length along the arris
            s0 = rng.uniform(.05, .95) * L
            if s0 - half < 0 or s0 + half > L:
                half = min(s0, L - s0) * .95
                if half < rmin * .6:
                    continue
            p = a + t * s0
            if not (zmin <= p.z <= zmax) or (keep and not keep(p)):
                continue
            # asymmetric: one face loses more stone than the other
            d0 = r * rng.uniform(.35, 1.0); d1 = r * rng.uniform(.2, .6)
            if rng.random() < .5:
                d0, d1 = d1, d0
            scoop = r * rng.uniform(.08, .22)               # conchoidal hollow of the fracture
            pts = []
            st = 7
            for i in range(st):
                sv = -1 + 2 * i / (st - 1)
                f = max(0.0, 1 - sv * sv) ** .55 * rng.uniform(.75, 1.1)
                c = p + t * (sv * half * rng.uniform(.92, 1.0))
                pts.append(c + u0 * d0 * f + n0 * .02)
                pts.append(c + u1 * d1 * f + n1 * .02)
                pts.append(c - nrm * scoop * f)              # pushes the fracture surface inwards
                pts.append(c + nrm * 4)
            out.append(hull_object(pts, "chip", mats))
            FEATURES.setdefault(base.name, {}).setdefault("chips", []).append(
                [round(c, 2) for c in p] + [round(c, 3) for c in nrm])
    return out


def _face_map(me, poly):
    """Axis-aligned face -> (fw, inv, P2, nrm): 3D <-> world-unit UV maps matching box_uv."""
    nrm = Vector(poly.normal)
    ax = max(range(3), key=lambda i: abs(nrm[i]))
    if abs(nrm[ax]) < .999:
        return None
    sg = 1 if nrm[ax] > 0 else -1
    plane = me.vertices[poly.vertices[0]].co[ax]
    if ax == 2:
        fw = lambda p: (p[0], p[1]); inv = lambda u, v: Vector((u, v, plane))
    elif ax == 0:
        fw = lambda p, s=sg: (s * p[1], p[2]); inv = lambda u, v, s=sg: Vector((plane, s * u, v))
    else:
        fw = lambda p, s=sg: (-s * p[0], p[2]); inv = lambda u, v, s=sg: Vector((-s * u, plane, v))
    return fw, inv, [fw(me.vertices[i].co) for i in poly.vertices], nrm


def _face_stones(J, P2, inset=2.5):
    """Stone rectangles (u0, u1, v0, v1) of bond layout J lying wholly inside face polygon P2."""
    u0, u1 = min(p[0] for p in P2), max(p[0] for p in P2)
    v0, v1 = min(p[1] for p in P2), max(p[1] for p in P2)
    out = []
    for tv in range(math.floor(v0 / C) - 1, math.ceil(v1 / C) + 1):
        for row in J["rows"]:
            ra, rb = (tv + row["v0"]) * C, (tv + row["v1"]) * C
            if rb < v0 or ra > v1:
                continue
            xs = sorted(row["u"])
            if not xs:
                continue
            for tu in range(math.floor(u0 / C) - 1, math.ceil(u1 / C) + 1):
                for k, x in enumerate(xs):
                    xa = (tu + x) * C
                    xb = (tu + (xs[k + 1] if k + 1 < len(xs) else xs[0] + 1)) * C
                    a, b, c, d = xa + inset, xb - inset, ra + inset, rb - inset
                    if b - a < 12 or d - c < 12:
                        continue
                    if all(_pip(q, P2) for q in ((a, c), (b, c), (a, d), (b, d))):
                        out.append((xa, xb, ra, rb))
    return out


def _crack_chain(base, pts2, inv, nrm, mats, w0, w1, dep, rng, out, sink=None):
    """V-wedge cutters along a 2D polyline (tapering w0 -> w1), recorded for the moss layer."""
    n = len(pts2) - 1
    p3 = [inv(*q) for q in pts2]
    for k in range(n):
        a, b = p3[k], p3[k + 1]
        d = (b - a).normalized()
        side = nrm.cross(d).normalized()
        pts = []
        for e, t in ((a - d * .7, k / n), (b + d * .7, (k + 1) / n)):
            wd = (w0 + (w1 - w0) * t) * rng.uniform(.8, 1.15)
            dd = dep * (1 - .4 * t)
            pts += [e + nrm * 1.0 + side * wd, e + nrm * 1.0 - side * wd,
                    e + nrm * .0 + side * wd * .6, e + nrm * .0 - side * wd * .6, e - nrm * dd]
        out.append(hull_object(pts, "crack", mats))
    FEATURES.setdefault(base.name, {}).setdefault("cracks", []).append(
        {"pts": [[round(c, 2) for c in q] for q in p3], "n": [round(c, 3) for c in nrm]})


def _jag(a, b, rng, n, amp):
    """Polyline a->b with n interior points jittered sideways (fracture wander)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = math.hypot(dx, dy) or 1
    px, py = -dy / L, dx / L
    pts = [a]
    off = 0
    for i in range(1, n + 1):
        t = i / (n + 1) + rng.uniform(-.25, .25) / (n + 1)
        off = off * .4 + rng.uniform(-amp, amp)
        pts.append((a[0] + dx * t + px * off, a[1] + dy * t + py * off))
    pts.append(b)
    return pts


def crack_cutters(base, w, mats, rng, joints=None):
    """Fractures that respect the masonry: each crack lives inside ONE stone of the bond layout,
    running joint-to-joint (split block), cutting off a corner (whose fragment is sunk/tilted
    slightly, like a settled piece), or stopping partway in from a joint. Joints stop cracks.
    Unjointed materials (monolith blocks) get a few edge-to-edge fractures across the face."""
    n = w.get("cracks", 0)
    if not n:
        return []
    n = int(round(n * w.get("stone_crack_scale", 1.6)))
    zmin = w.get("crack_zmin", 6)
    me = base.data
    stones = []                                       # (area, rect, inv, nrm)
    for poly in me.polygons:
        if poly.center.z <= zmin or poly.area < 400:
            continue
        if HIDDEN and _near_hidden(poly.center, 1.0):
            continue
        key = JOINT_MATS.get(poly.material_index)
        fm = _face_map(me, poly)
        if not fm:
            continue
        fw, inv, P2, nrm = fm
        if key and joints and key in joints:
            for r in _face_stones(joints[key], P2):
                stones.append(((r[1] - r[0]) * (r[3] - r[2]), r, inv, nrm))
        elif poly.material_index == MONO and poly.area > 1500:
            u0, u1 = min(p[0] for p in P2), max(p[0] for p in P2)
            v0, v1 = min(p[1] for p in P2), max(p[1] for p in P2)
            stones.append((poly.area * .5, (u0, u1, v0, v1), inv, nrm))
    if not stones:
        return []
    tot = sum(s[0] for s in stones)
    out = []
    used = set()
    for _ in range(n):
        x = rng.uniform(0, tot)
        for st in stones:
            x -= st[0]
            if x <= 0:
                break
        area, (a, b, c, d), inv, nrm = st
        if (a, c, tuple(nrm)) in used:
            continue
        used.add((a, c, tuple(nrm)))
        W, H = b - a, d - c

        def edge_pt(e, t):
            return [(a + W * t, c), (b, c + H * t), (a + W * t, d), (a, c + H * t)][e]
        kind = rng.random()
        w0 = rng.uniform(1.1, 1.9); dep = rng.uniform(3.5, 6)
        if kind < .5:                                 # split block: joint to an opposite/adjacent joint
            e0 = rng.randrange(4)
            e1 = (e0 + 2) % 4 if rng.random() < .65 else (e0 + rng.choice((1, 3))) % 4
            p0, p1 = edge_pt(e0, rng.uniform(.2, .8)), edge_pt(e1, rng.uniform(.2, .8))
            L = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
            pts = _jag(p0, p1, rng, max(2, int(L / 9)), min(4, L * .07))
            _crack_chain(base, pts, inv, nrm, mats, w0, w0 * .55, dep, rng, out)
            if rng.random() < .35:                    # secondary fracture off the main one
                q = pts[len(pts) // 2]
                e2 = rng.choice([e for e in range(4) if e not in (e0, e1)])
                p2 = edge_pt(e2, rng.uniform(.25, .75))
                L2 = math.hypot(p2[0] - q[0], p2[1] - q[1])
                _crack_chain(base, _jag(q, p2, rng, max(1, int(L2 / 9)), min(3, L2 * .07)), inv, nrm, mats,
                             w0 * .6, w0 * .45, dep * .7, rng, out)
        elif kind < .78:                              # broken corner: crack across it + settled fragment
            corner = rng.randrange(4)
            cx, cy = (a, b, b, a)[corner], (c, c, d, d)[corner]
            sx, sy = (1, -1, -1, 1)[corner], (1, 1, -1, -1)[corner]
            ru, rv = W * rng.uniform(.25, .5), H * rng.uniform(.3, .6)
            p0, p1 = (cx + sx * ru, cy), (cx, cy + sy * rv)
            pts = _jag(p0, p1, rng, 2, min(3, (ru + rv) * .06))
            _crack_chain(base, pts, inv, nrm, mats, w0, w0 * .8, dep, rng, out)
            sink = rng.uniform(.8, 2.2)                # fragment sits back / tilts a little
            tri = [(cx - sx * 2, cy - sy * 2)] + pts
            P = []
            for i, q in enumerate(tri):
                tilt = sink * (1.4 if i == 0 else rng.uniform(.4, 1))
                P += [inv(*q) + nrm * 3, inv(*q) - nrm * tilt]
            out.append(hull_object(P, "crack", mats))
        else:                                         # partial: from a joint, dying out inside
            e0 = rng.randrange(4)
            p0 = edge_pt(e0, rng.uniform(.2, .8))
            ctr = ((a + b) / 2 + rng.uniform(-W, W) * .25, (c + d) / 2 + rng.uniform(-H, H) * .25)
            pts = _jag(p0, ctr, rng, 2, 2.5)
            _crack_chain(base, pts, inv, nrm, mats, w0 * .8, .25, dep * .8, rng, out)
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


JOINT_MATS = {MAS: "masonry", PAV: "paving", ROOF: "roofcap"}
JOINT_SIZE = {"paving": (1.0, 2.2)}       # (half width, depth); paving is laid tight


def _pip(pt, poly):
    x, y = pt; inside = False
    for i in range(len(poly)):
        (x0, y0), (x1, y1) = poly[i], poly[i - 1]
        if (y0 > y) != (y1 > y) and x < (x1 - x0) * (y - y0) / (y1 - y0 + 1e-12) + x0:
            inside = not inside
    return inside


def _joint_run(pa, pb, nrm, width, depth, mats, jr):
    """One mortar joint as a chain of short overlapping cutters. Width, depth, arris wear and
    lateral wander vary smoothly from node to node (shared by neighbouring segments, so there
    are no steps), giving a hand-laid, worn joint rather than a machined groove."""
    L = (pb - pa).length
    d = (pb - pa).normalized()
    side = nrm.cross(d).normalized()
    nseg = max(1, int(L / jr.uniform(16, 24)))
    nodes = []
    for k in range(nseg + 1):
        t = k / nseg
        nodes.append((pa + d * (L * t) + side * jr.uniform(-.3, .3),
                      width * jr.uniform(.8, 1.15), depth * jr.uniform(.85, 1.15), jr.uniform(1.1, 1.6)))
    out = []
    for k in range(nseg):
        pts = []
        for (e, ws, dp, fl), ext in ((nodes[k], -1.2 if k == 0 else -.4), (nodes[k + 1], 1.2 if k == nseg - 1 else .4)):
            e = e + d * ext
            for z, f in ((.9, fl * 1.9), (0, fl * 1.45), (-.4 * dp, .9), (-dp, .4)):
                pts += [e + nrm * z + side * ws * f, e + nrm * z - side * ws * f]
        out.append(hull_object(pts, "joint", mats, MORT))
    return out


def stone_setbacks(base, joints, w, mats, rng):
    """Not every block was laid (or has stayed) flush: a fraction of stones on vertical jointed
    faces are set back and slightly tilted, so the wall surface undulates block by block."""
    frac = w.get("setback", .3)
    if not joints or not frac:
        return []
    me = base.data
    out = []
    for poly in me.polygons:
        key = JOINT_MATS.get(poly.material_index)
        if not key or key not in joints or poly.area < 400 or abs(poly.normal.z) > .5:
            continue
        if HIDDEN and _near_hidden(poly.center, 1.0):
            continue
        fm = _face_map(me, poly)
        if not fm:
            continue
        fw, inv, P2, nrm = fm
        for (a, b, c, d) in _face_stones(joints[key], P2, inset=0):
            if rng.random() > frac:
                continue
            P = []
            for q in ((a, c), (b, c), (a, d), (b, d)):
                P += [inv(*q) + nrm * 3, inv(*q) - nrm * rng.uniform(.5, 1.5)]
            ob = hull_object(P, "setback", mats, MAS)
            for f in ob.data.polygons:           # recess walls read as the joint gap (mortar)
                if Vector(f.normal).dot(nrm) > -.9:
                    f.material_index = MORT
            out.append(ob)
    return out


def joint_cutters(base, joints, mats, width=1.6, depth=3.6, step=2.0):
    """Cut the texture's stone joints into the geometry: for every axis-aligned face of a
    jointed material, map the bond layout (joints.json, UV space) back to 3D and cut a
    worn mortar joint (see _joint_run) along each joint segment that lies inside the face polygon."""
    if not joints:
        return []
    me = base.data
    out = []
    jr = random.Random(len(me.polygons) * 7919 + 13)
    for poly in me.polygons:
        key = JOINT_MATS.get(poly.material_index)
        if not key or key not in joints or poly.area < 300:
            continue
        if HIDDEN and _near_hidden(poly.center, 1.0):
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
                        jw, jd = JOINT_SIZE.get(key, (width, depth))
                        out += _joint_run(pa, pb, nrm, jw, jd, mats, jr)
                    run = None
    return out


def _fret_recess_rects(ops):
    """Decompose the fret's recessed (value 0) area into rectangles in motif (u, v_img) space."""
    us = sorted({min(max(x, 0), 1) for o in ops for x in o[1:3]} | {0, 1})
    vs = sorted({min(max(x, 0), 1) for o in ops for x in o[3:5]} | {0, 1})
    val = lambda u, v: ([o[0] for o in ops if o[1] < u < o[2] and o[3] < v < o[4]] or [0])[-1]
    rects = []
    for j in range(len(vs) - 1):
        run = None
        for i in range(len(us) - 1):
            rec = val((us[i] + us[i + 1]) / 2, (vs[j] + vs[j + 1]) / 2) == 0
            if rec and run is None:
                run = us[i]
            if run is not None and (not rec or i == len(us) - 2):
                rects.append((run, us[i + 1] if rec else us[i], vs[j], vs[j + 1]))
                run = None
    merged = True                                   # merge vertically stacked equal-width runs
    while merged:
        merged = False
        for i, a in enumerate(rects):
            for j, b in enumerate(rects):
                if i != j and a[0] == b[0] and a[1] == b[1] and abs(a[3] - b[2]) < 1e-9:
                    rects[i] = (a[0], a[1], a[2], b[3]); rects.pop(j); merged = True; break
            if merged:
                break
    return rects


def fret_cutters(base, joints, mats, depth=3.5, chamfer=1.2):
    """Carve the trim texture's fret into the geometry: every vertical TRIM face gets its
    recessed areas cut as shallow, slightly tapered pockets; the pocket faces carry TRIM UVs
    from the same face mapping, so paint and relief line up."""
    if not joints or "trim" not in joints:
        return []
    P = joints["trim"]["period"]; rects = _fret_recess_rects(joints["trim"]["ops"])
    me = base.data; uvl = me.uv_layers.active.data
    out = []
    for poly in me.polygons:
        if poly.material_index != TRIM or poly.area < 150 or abs(poly.normal.z) > .01:
            continue
        nrm = Vector(poly.normal)
        t = Vector((0, 0, 1)).cross(nrm).normalized() * -1      # horizontal along-face axis
        o = Vector(me.vertices[poly.vertices[0]].co)
        # fit uv = A*[s, z, 1] from the face's loops (affine, exact for our trim mapping)
        rows, U, V = [], [], []
        for li in poly.loop_indices:
            q = Vector(me.vertices[me.loops[li].vertex_index].co)
            rows.append(((q - o).dot(t), q.z)); U.append(uvl[li].uv[0]); V.append(uvl[li].uv[1])
        (s0, z0), (s1, z1) = min(rows), max(rows)
        zlo, zhi = min(r[1] for r in rows), max(r[1] for r in rows)
        slo, shi = min(r[0] for r in rows), max(r[0] for r in rows)
        import numpy as _np
        A = _np.array([[r[0], r[1], 1] for r in rows])
        cu = _np.linalg.lstsq(A, _np.array(U), rcond=None)[0]
        cv = _np.linalg.lstsq(A, _np.array(V), rcond=None)[0]
        if abs(cu[0]) < 1e-6 or abs(cv[1]) < 1e-6:
            continue
        # inverse: s from u, z from v (mapping is separable for axis-aligned trim)
        s_of = lambda u: (u - cu[2] - cu[1] * 0) / cu[0]
        z_of = lambda v: (v - cv[2]) / cv[1]
        ua, ub = sorted((cu[0] * slo + cu[2], cu[0] * shi + cu[2]))
        for k in range(math.floor(ua / P) - 1, math.ceil(ub / P) + 1):
            for (a0, a1, b0, b1) in rects:
                # motif v_img -> blender v = 1 - v_img
                sa, sb = sorted((s_of((k + a0) * P), s_of((k + a1) * P)))
                za, zb = sorted((z_of(1 - b0), z_of(1 - b1)))
                sa, sb = max(sa, slo + .3), min(sb, shi - .3)
                za, zb = max(za, zlo + .3), min(zb, zhi - .3)
                chamfer = .9
                if sb - sa < 1.0 or zb - za < 1.0:
                    continue
                # pockets overlap slightly so adjoining rectangles form one recess; walls taper
                pts = []
                for (ss, zz) in ((sa, za), (sb, za), (sb, zb), (sa, zb)):
                    es = -1 if ss == sa else 1; ez = -1 if zz == za else 1
                    base_p = o + t * ss + Vector((0, 0, zz - o.z))
                    pts.append(base_p + nrm * 1.0 + t * es * chamfer + Vector((0, 0, ez * chamfer)))
                    pts.append(base_p - nrm * depth + t * es * .35 + Vector((0, 0, ez * .35)))
                ob = hull_object(pts, "fret", mats, TRIM)
                # trim UVs on the pocket faces from the face's affine map
                for l in ob.data.loops:
                    q = ob.data.vertices[l.vertex_index].co
                    sv, zv = (q - o).dot(t), q.z
                    ob.data.uv_layers.active.data[l.index].uv = (cu[0] * sv + cu[1] * zv + cu[2],
                                                                cv[0] * sv + cv[1] * zv + cv[2])
                out.append(ob)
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
def _surface_ref(ob):
    """BVH + per-face material of the surface before cutting."""
    from mathutils.bvhtree import BVHTree
    bm = bmesh.new(); bm.from_mesh(ob.data); bm.faces.ensure_lookup_table()
    mats = [f.material_index for f in bm.faces]
    tree = BVHTree.FromBMesh(bm)
    bm.free()
    return tree, mats


def _merge_flat(ob, mat_ids, angle=2.0):
    """Exact booleans leave coplanar faces split into slivers; merge them back (per material,
    UV seams kept) so detail costs triangles only where the surface actually bends."""
    bm = bmesh.new(); bm.from_mesh(ob.data)
    fs = [f for f in bm.faces if f.material_index in mat_ids]
    es = list({e for f in fs for e in f.edges if all(g.material_index in mat_ids for g in e.link_faces)})
    vs = list({v for e in es for v in e.verts})
    bmesh.ops.dissolve_limit(bm, angle_limit=math.radians(angle), verts=vs, edges=es,
                             delimit={"MATERIAL", "NORMAL"})
    bm.to_mesh(ob.data); bm.free()


def _fix_cut_faces(ob, ref):
    """Faces created by weathering cutters inherit the material of the surface they were cut
    into, and get world-scale box UVs so texture scale/colour matches the surrounding stone."""
    tree, mats = ref
    bm = bmesh.new(); bm.from_mesh(ob.data)
    uv = bm.loops.layers.uv.active
    for f in bm.faces:
        c = f.calc_center_median()
        loc, nrm, idx, d = tree.find_nearest(c)
        if idx is None or d < 0.05 or f.material_index == TRIM:
            continue                      # original surface / carved fret pocket: keep authored UVs
        if f.material_index == MORT:
            continue                      # joint: mortar (box UVs from the cutter); the stone's own
                                          # pillowing (_pillow_faces) supplies the worn arris
        m = mats[idx]
        if m in (TRIM, ACC):
            m = MAS                       # banded/fitted UVs can't be box-projected
        f.material_index = m
        for l in f.loops:
            l[uv].uv = box_uv(l.vert.co, f.normal)
    bm.to_mesh(ob.data); bm.free()


FEATURES = {}  # piece -> {"cracks": [{pts, n}], "chips": [[x,y,z,nx,ny,nz]]}; drives moss placement
RELIEF = {}   # material index -> (height array 0..1, depth units); set by build_kit from *_h.png


PILLOW = {MAS: ("masonry", 2.4), PAV: ("paving", 2.2), ROOF: ("roofcap", 1.6), MONO: ("monolith", 1.4)}


def load_relief(texdir):
    """Height maps (<tex>_h.png, written by textures_stone.py) that drive real displacement:
    ACC = carved emblem relief; PILLOW materials = dressed-stone face relief."""
    import numpy as _np
    from PIL import Image as _Im
    p = os.path.join(texdir, "accent_h.png")
    if os.path.exists(p):
        RELIEF[ACC] = (_np.asarray(_Im.open(p).convert("L"), float) / 255.0, 7.0)
    for mi, (tex, depth) in PILLOW.items():
        p = os.path.join(texdir, tex + "_h.png")
        if os.path.exists(p):
            PILLOW_H[mi] = (_np.asarray(_Im.open(p).convert("L"), float) / 255.0, depth)


PILLOW_H = {}


def _pillow_faces(ob, tol=.2, lmin=2.5, lmax=28.0):
    """Stone faces are not flat. Every axis-aligned face of a PILLOW material is re-tessellated
    and its vertices pushed in by (1 - h) * depth from the material's own height map (sampled
    with the same box projection as its UVs): blocks dome, arrises roll off where the texture
    paints the bevel, slabs tilt and undulate. Tessellation is error-driven: an edge is split
    only where the height between its ends departs from a straight line by more than `tol`
    units (or it is longer than lmax), so triangles go to worn edges and lumps, not flat
    centres. Vertices on a piece's true corners stay put, keeping modules flush."""
    if not PILLOW_H:
        return
    bm = bmesh.new(); bm.from_mesh(ob.data)

    def target(f):
        if f.material_index not in PILLOW_H or f.calc_area() < 30:
            return False
        n = f.normal
        return max(abs(n.x), abs(n.y), abs(n.z)) > .999

    def hgt(co, n, mi):
        hm, depth = PILLOW_H[mi]
        u, w = box_uv(co, n)
        H_, W_ = hm.shape
        return (1 - hm[int((1 - (w % 1)) * (H_ - 1)), int((u % 1) * (W_ - 1))]) * depth

    def needs_split(e):
        fs = e.link_faces
        if not fs or not all(target(g) for g in fs):
            return False                               # joint / mortar / cut faces stay coarse
        L = e.calc_length()
        if L > lmax:
            return True
        if L < lmin:
            return False
        f = fs[0]; n = f.normal; mi = f.material_index
        a, b = e.verts[0].co, e.verts[1].co
        ha, hb = hgt(a, n, mi), hgt(b, n, mi)
        for t in (.25, .5, .75):
            if abs(hgt(a.lerp(b, t), n, mi) - (ha * (1 - t) + hb * t)) > tol:
                return True
        return False

    bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if target(f)])
    for _ in range(9):
        split = {e for e in {e for f in bm.faces if target(f) for e in f.edges} if needs_split(e)}
        for f in bm.faces:                         # face interior: dips the edges don't see
            if not target(f) or len(f.verts) != 3:
                continue
            n = f.normal; mi = f.material_index
            hs = [hgt(v.co, n, mi) for v in f.verts]
            if abs(hgt(f.calc_center_median(), n, mi) - sum(hs) / 3) > tol:
                e = max(f.edges, key=lambda e: e.calc_length())
                if e.calc_length() > lmin and all(target(g) for g in e.link_faces):
                    split.add(e)
        split = list(split)
        if not split:
            break
        bmesh.ops.subdivide_edges(bm, edges=split, cuts=1, use_grid_fill=False)
        bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 3 and target(f)])
    moved = {}
    for f in bm.faces:
        if not target(f):
            continue
        n = f.normal.copy()
        for v in f.verts:
            if v.index in moved:
                continue
            if any(target(g) and g.normal.dot(n) < .99 for g in v.link_faces):
                moved[v.index] = None                 # piece corner / edge between set faces: fixed
                continue
            moved[v.index] = (v, n, hgt(v.co, n, f.material_index))
    for m in moved.values():
        if m:
            m[0].co -= m[1] * m[2]
    bm.normal_update()
    bm.to_mesh(ob.data); bm.free()


def _relief_faces(ob, cell=1.9):
    """Real carved relief: subdivide every relief-material face into a fine grid and push the
    vertices in by (1 - height) * depth, sampling the texture's own height map through the
    face UVs, so painted design and geometry coincide. Face borders stay put (watertight)."""
    if not RELIEF:
        return
    import numpy as _np
    bm = bmesh.new(); bm.from_mesh(ob.data)
    uvl = bm.loops.layers.uv.active
    for mi, (hm, depth) in RELIEF.items():
        faces = [f for f in bm.faces if f.material_index == mi and len(f.verts) == 4 and f.calc_area() > 200]
        for f in faces:
            if not f.is_valid:
                continue
            nrm = f.normal.copy()
            e = f.edges
            la, lb = e[0].calc_length(), e[1].calc_length()
            boundary = set(v.index for v in f.verts)
            # cut counts per edge direction (opposite edges get the same count)
            res = bmesh.ops.subdivide_edges(bm, edges=[e[0], e[2]], cuts=max(1, int(la / cell)), use_grid_fill=True)
            new_faces = [g for g in res["geom"] if isinstance(g, bmesh.types.BMFace)] or [f]
            inner = [g for g in res["geom_inner"] if isinstance(g, bmesh.types.BMEdge)]
            if inner:
                bmesh.ops.subdivide_edges(bm, edges=inner, cuts=max(1, int(lb / cell)), use_grid_fill=True)
        bm.faces.ensure_lookup_table()
        H_, W_ = hm.shape
        moved = {}
        for f in bm.faces:
            if f.material_index != mi:
                continue
            for l in f.loops:
                v = l.vert
                if v.index in moved or any(g.material_index != mi for g in v.link_faces):
                    continue
                u, w = l[uvl].uv
                col = int((u % 1) * (W_ - 1)); row = int((1 - (w % 1)) * (H_ - 1))
                moved[v.index] = (v, f.normal.copy(), (1 - hm[row, col]) * depth)
        for v, n_, d in moved.values():
            v.co -= n_ * d
    bm.normal_update()
    bm.to_mesh(ob.data); bm.free()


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
        cut = chips + stone_setbacks(base, joints, w, mats, rng) + crack_cutters(base, w, mats, rng, joints) + (joint_cutters(base, joints, mats) if w.get("joints", True) else [])
        cut += fret_cutters(base, joints, mats) if w.get("fret", True) else []
        ref = _surface_ref(base)
        apply_boolean(base, cut, "DIFFERENCE")
        remove_islands(base, w.get("min_island", 14))
        _fix_cut_faces(base, ref)
        _merge_flat(base, (MORT,))
    if not lod:
        _relief_faces(base)
        _pillow_faces(base, (weather or {}).get("pillow_tol", .2))
    cull_hidden(base)
    bpy.context.view_layer.objects.active = base
    t = base.modifiers.new("T", "TRIANGULATE")
    bpy.ops.object.modifier_apply(modifier="T")
    # smooth shading with sharp edges above 35 deg: displaced stone faces shade softly (no
    # triangle facets) while arrises, chips and cracks stay crisp; exported as split normals
    for p in base.data.polygons:
        p.use_smooth = True
    base.data.set_sharp_from_angle(angle=math.radians(35))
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
