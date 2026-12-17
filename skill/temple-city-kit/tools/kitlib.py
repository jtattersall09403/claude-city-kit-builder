"""Kit-building library (runs inside Blender's Python module, `pip install bpy`).

Units: 1 Blender unit = 1 Skyrim unit (~1.43 cm). Grid cell C = 256 u (3.66 m). Z up.
A piece is a function `fn(b: Builder)` that adds boxes / prisms / quads / carved panels (and
collision hulls) to a Builder. `register()` adds it to the registry with weathering, sockets, cull.

Pipeline per piece (finish):
   1. union all parts (exact boolean)                 -> one clean manifold
   2. chips: convex chunks sampled on exposed convex edges (before bevel)
   3. bevel convex edges (1.5u, 2 segments)
   4. one exact boolean difference of all cutters: chips, stone setbacks (tilted planes),
      cracks (chains confined to single stones), mortar joints (from joints.json), fret, and
      pockets behind carved panels
   5. remove small islands; cut faces take the surrounding material + box UVs; merge flat mortar
   6. carved panels: own small bevel, relief displaced on a regular grid, joined uncut
   7. accent relief (emblems) displaced from accent_h
   8. pillowing: flat stone regions re-triangulated (constrained Delaunay, even grid: no boolean
      slivers), refined where the blurred height map bends, displaced (domed, worn arrises)
   9. cull hidden faces; triangulate; smooth shading, sharp > 35 deg, area-weighted normals
  Exports: render mesh, _LOD (no bevel / no weathering) and _COL (convex hulls).
"""
import bpy, bmesh, math, os, json, random
from mathutils import Vector, Matrix

C = 256.0
H = C / 2
MAS, PAV, TRIM, ACC, ROOF, WOOD, MONO, MORT, CARV, RUB = 0, 1, 2, 3, 4, 5, 6, 7, 8, 9
MATNAMES = ["Masonry", "Paving", "Trim", "Accent", "RoofCap", "Wood", "Monolith", "Mortar", "Carved", "Rubble"]
TEXFILES = ["masonry", "paving", "trim", "accent", "roofcap", "wood", "monolith", "mortar", "carved", "rubble"]
# Carved atlas regions (u0, v0, u1, v1): read from <tex>/carved_atlas.json (written by
# textures_carved.py) in load_relief(); a CARV face is UV-fitted to ATLAS[panel] and displaced
# by carved_h.png (real relief)
ATLAS = {}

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
        self.panels = []         # carved facing slabs: joined after all cutting (relief stays intact)
        self.panel_boxes = []
        self.panel_dens = []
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

    def box(self, x0, x1, y0, y1, z0, z1, top=PAV, side=MAS, bottom=MAS, sides=None, skip=(), panel="panel",
            flip=False):
        """Axis-aligned box. sides: {'-x','+x','-y','+y'} material overrides. TRIM faces get UVs
        that tile along the band and fit its height; ACC faces fit the whole face (0..1); CARV
        faces fit the carved-atlas rectangle ATLAS[panel] (flip mirrors it)."""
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
            if k not in ("top", "bottom") and m in (TRIM, ACC, CARV):
                along_x = k in ("-y", "+y")
                sgn = 1 if k in ("-y", "+x") else -1
                a0, a1 = (x0, x1) if along_x else (y0, y1)
                if m == TRIM:
                    mode = (lambda p, n, ax=along_x, s=sgn: (s * (p[0] if ax else p[1]) / C,
                                                             (p[2] - z0) / (z1 - z0)))
                else:
                    r = ATLAS[panel] if m == CARV else (0, 0, 1, 1)
                    if m == CARV and flip:
                        sgn = -sgn
                    mode = (lambda p, n, ax=along_x, s=sgn, a0=a0, a1=a1, r=r:
                            (r[0] + (r[2] - r[0]) * (((p[0] if ax else p[1]) - a0) / (a1 - a0) if s > 0 else
                                                     1 - ((p[0] if ax else p[1]) - a0) / (a1 - a0)),
                             r[1] + (r[3] - r[1]) * (p[2] - z0) / (z1 - z0)))
            self.quad(pts, m, mode)

    def carved(self, face, x0, x1, y0, y1, z0, z1, panel, flip=False, back=MONO, density=None, sharp=False):
        """Carved facing slab: a box whose `face` side ('-y', '+y', '-x', '+x') is CARV fitted to
        ATLAS[panel]; it is joined after the piece's booleans and cuts, so the carved face stays
        one quad and gets full relief. Set it 1-2u proud of the stone behind it."""
        need = RELIEF[CARV][1] + 1.5 if CARV in RELIEF else 6.5     # deeper than the deepest recess
        ax = {"-y": 1, "+y": 1, "-x": 0, "+x": 0}[face]
        lo, hi = [(x0, x1), (y0, y1)][ax]
        lo, hi = (lo, max(hi, lo + need)) if face[0] == "-" else (min(lo, hi - need), hi)
        if ax:
            y0, y1 = lo, hi
        else:
            x0, x1 = lo, hi
        self.box(x0, x1, y0, y1, z0, z1, top=back, side=back, bottom=back, sides={face: CARV}, panel=panel, flip=flip)
        self.panels.append(self.parts.pop())
        self.panel_boxes.append((x0, x1, y0, y1, z0, z1))   # pocketed out of the stone behind it
        self.panel_dens.append((density, sharp))             # tris per u^2 (None: by panel size); sharp:
        # figural carving -> fine 1.5u grid over a lightly softened map
        self.new_part()

    def mesh(self, verts, faces, mat, uvmode=None):
        """Closed free-form mesh (shared vertices), e.g. a boulder; box-projected UVs by default."""
        self.new_part()
        vs = [self.bm.verts.new(v) for v in verts]
        for fi in faces:
            f = self.bm.faces.new([vs[i] for i in fi])
            f.material_index = mat
            f.normal_update()
            for l in f.loops:
                l[self.uv].uv = uvmode(l.vert.co, f.normal) if uvmode else box_uv(l.vert.co, f.normal)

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
EXPOSED = []  # the variant's other cull planes, left open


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
        on_open = any(sg * (c[ax] - pl) > -4 for ax, sg, pl in EXPOSED)
        for ax, sg, pl in HIDDEN:
            d = sg * (c[ax] - pl)
            if d > .5 or (d > -margin and n[ax] * sg > .3) or (d > -10 and not on_open and n[ax] * sg > -.3):
                kill.append(f); break                # (last: joint and chip walls just under a buried face)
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
            d0, gx, gy = rng.uniform(.5, 1.0), rng.uniform(-.5, .5), rng.uniform(-.5, .5)
            P = []                               # one tilted PLANE per stone: independent corner depths
            for (q, k) in (((a, c), 0), ((b, c), gx), ((a, d), gy), ((b, d), gx + gy)):   # fold it on a diagonal
                P += [inv(*q) + nrm * 3, inv(*q) - nrm * (d0 + k - min(0, gx) - min(0, gy))]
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


def fret_cutters(base, joints, mats, depth=3.5, chamfer=2.2):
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
RELIEF = {}   # material index -> (height array 0..1, depth units, grid cell units); set by build_kit from *_h.png


PILLOW = {MAS: ("masonry", 2.4), PAV: ("paving", 2.2), ROOF: ("roofcap", 1.6), MONO: ("monolith", 1.4), RUB: ("rubble", 3.0)}
# Worn-block profile for jointed materials: every stone of the bond layout rolls off toward its
# joints, `depth` units deep at the joint edge, over `width` units (a smooth quarter-round with a
# ragged, per-stone width), plus a gentle low-frequency undulation of `lump` units from the
# material's height map. Unjointed materials (monolith, rubble) keep the height-map relief.
ROLL = {MAS: ("masonry", 3.0, 6.5, 1.6), PAV: ("paving", 2.0, 5.5, .9), ROOF: ("roofcap", 1.8, 4.5, .9)}


def load_relief(texdir):
    """Height maps (<tex>_h.png, written by textures_stone.py) that drive real displacement:
    ACC = carved emblem relief; PILLOW materials = dressed-stone face relief."""
    import numpy as _np
    from PIL import Image as _Im
    p = os.path.join(texdir, "accent_h.png")
    if os.path.exists(p):
        RELIEF[ACC] = (_np.asarray(_Im.open(p).convert("L"), float) / 255.0, 7.0, 1.9)
    p = os.path.join(texdir, "carved_atlas.json")
    if os.path.exists(p):                     # carved atlas layout: textures_carved.py is the source
        ATLAS.update({k: tuple(v) for k, v in json.load(open(p))["atlas"].items()})
    p = os.path.join(texdir, "carved_h.png")
    if os.path.exists(p):                     # deep figure carving, finer grid
        from scipy.ndimage import gaussian_filter   # geometry takes the soft volumes; the normal map the crisp edges
        RELIEF_SHARP[CARV] = gaussian_filter(_np.asarray(_Im.open(p).convert("L"), float) / 255.0, 3.0)
        RELIEF[CARV] = (gaussian_filter(_np.asarray(_Im.open(p).convert("L"), float) / 255.0, 7.0), 5.0, 1.0)   # ~half a relief-grid cell in every region
    for mi, (tex, depth) in PILLOW.items():
        p = os.path.join(texdir, tex + "_h.png")
        if os.path.exists(p):
            from scipy.ndimage import gaussian_filter   # geometry: low-frequency dome/undulation only; the
            raw = _np.asarray(_Im.open(p).convert("L"), float) / 255.0
            PILLOW_H[mi] = (gaussian_filter(raw, 6.0, mode="wrap"), depth)   # normal map carries the grain (else facets)
            PILLOW_LUMP[mi] = gaussian_filter(raw, 16.0, mode="wrap")         # broad undulation only


PILLOW_H = {}
PILLOW_LUMP = {}


def _retess_flat(bm, target, g=11.0):
    """Exact booleans leave flat faces as fans of slivers; displaced, slivers crease into streaks
    and smooth shading smears them into X / wedge facets. Re-triangulate every flat region (target
    faces, one plane, one material) from scratch: its boundary (edges split to <= g) plus an even
    grid of interior points, constrained Delaunay. Guards: area and affine-UV fit must match, no
    new boundary vertices; a region that fails keeps its original faces."""
    import numpy as np
    from mathutils.geometry import delaunay_2d_cdt
    uvl = bm.loops.layers.uv.active

    def key(f):
        n = f.normal; k = max(range(3), key=lambda i: abs(n[i]))
        return (k, n[k] > 0, round(f.verts[0].co[k], 2), f.material_index)

    def regions():
        seen, out = set(), []
        for f in bm.faces:
            if f in seen or not target(f):
                continue
            kf, reg, st = key(f), [], [f]; seen.add(f)
            while st:
                h = st.pop(); reg.append(h)
                for e in h.edges:
                    for o in e.link_faces:
                        if o not in seen and target(o) and key(o) == kf:
                            seen.add(o); st.append(o)
            out.append((kf, reg))
        return out

    def boundary(reg):
        rs = set(reg)
        return [e for e in {e for f in reg for e in f.edges} if sum(1 for o in e.link_faces if o in rs) == 1]

    long_ = {}
    for _, reg in regions():                     # split long boundary edges (neighbours share the split)
        for e in boundary(reg):
            n = int(e.calc_length() // g)
            if n:
                long_.setdefault(min(n, 40), set()).add(e)
    for n, es in long_.items():
        bmesh.ops.subdivide_edges(bm, edges=list(es), cuts=n, use_grid_fill=False)
    done = 0
    for (k, pos, off, mi), reg in regions():
        if len(reg) < 3:
            continue
        a0, a1 = [i for i in range(3) if i != k]
        bnd = boundary(reg)
        bv = list({v for e in bnd for v in e.verts}); idx = {v: i for i, v in enumerate(bv)}
        P = np.array([(v.co[a0], v.co[a1]) for v in bv])
        lo, hi = P.min(0), P.max(0)
        if (hi - lo).min() < 2 * g:
            continue                             # narrow strip: leave as is
        # interior points: offset-row grid, kept >= .55 g from every boundary segment
        xs = np.arange(lo[0] + g / 2, hi[0], g); ys = np.arange(lo[1] + g / 2, hi[1], g * .866)
        G = np.array([(x + (g / 2 if j % 2 else 0), y) for j, y in enumerate(ys) for x in xs]).reshape(-1, 2)
        S0 = np.array([(e.verts[0].co[a0], e.verts[0].co[a1]) for e in bnd]); S1 = np.array([(e.verts[1].co[a0], e.verts[1].co[a1]) for e in bnd])
        if len(G):
            d = S1 - S0; L2 = (d * d).sum(1) + 1e-12
            keep = np.ones(len(G), bool)
            for c in range(0, len(G), 2000):
                q = G[c:c + 2000, None, :]
                t = np.clip(((q - S0) * d).sum(2) / L2, 0, 1)
                keep[c:c + 2000] = (np.linalg.norm(q - (S0 + t[..., None] * d), axis=2).min(1) > .55 * g)
            G = G[keep]
        pts = [Vector(p) for p in P] + [Vector(p) for p in G]
        cons = [(idx[e.verts[0]], idx[e.verts[1]]) for e in bnd]
        try:
            V2, E2, F2, ov, oe, of = delaunay_2d_cdt(pts, cons, [], 0, 1e-6)
        except Exception:
            continue
        if any(not ov[i] for f in F2 for i in f):
            continue                             # CDT added a vertex (crossing constraints): skip
        # inside = odd parity of constrained edges crossed from the hull
        ekey = lambda a, b: (a, b) if a < b else (b, a)
        con = {ekey(*E2[i]) for i, o in enumerate(oe) if o}
        e2f = {}
        for fi, f in enumerate(F2):
            for j in range(len(f)):
                e2f.setdefault(ekey(f[j], f[(j + 1) % len(f)]), []).append(fi)
        par = [None] * len(F2); st = []
        for ek, fl in e2f.items():
            if len(fl) == 1 and par[fl[0]] is None:
                par[fl[0]] = 1 if ek in con else 0; st.append(fl[0])
        while st:
            fi = st.pop(); f = F2[fi]
            for j in range(len(f)):
                ek = ekey(f[j], f[(j + 1) % len(f)])
                for o in e2f[ek]:
                    if par[o] is None:
                        par[o] = par[fi] ^ (ek in con); st.append(o)
        inside = [F2[i] for i in range(len(F2)) if par[i] == 1]
        area = lambda f: abs(sum(V2[f[j]].x * V2[f[(j + 1) % len(f)]].y - V2[f[(j + 1) % len(f)]].x * V2[f[j]].y
                                 for j in range(len(f)))) / 2
        A0 = sum(f.calc_area() for f in reg)
        if not inside or abs(sum(area(f) for f in inside) - A0) > 1e-3 * A0 + .5:
            continue
        # UVs: affine in the plane over the whole region (box projection) or skip
        X, U = [], []
        for f in reg:
            for l in f.loops:
                X.append((l.vert.co[a0], l.vert.co[a1], 1.0)); U.append(tuple(l[uvl].uv))
        X, U = np.array(X), np.array(U)
        M, *_ = np.linalg.lstsq(X, U, rcond=None)
        if np.abs(X @ M - U).max() > 2e-3:
            continue
        smooth = reg[0].smooth
        old_e = {e for f in reg for e in f.edges}; old_v = {v for f in reg for v in f.verts}
        bmesh.ops.delete(bm, geom=reg, context="FACES_ONLY")
        nv = {}
        def vert(i):
            o = ov[i]
            if o and o[0] < len(bv):
                return bv[o[0]]
            if i not in nv:
                co = Vector((0, 0, 0)); co[k] = off; co[a0] = V2[i].x; co[a1] = V2[i].y
                nv[i] = bm.verts.new(co)
            return nv[i]
        want = 1 if pos else -1
        for f in inside:
            vs = [vert(i) for i in f]
            try:
                nf = bm.faces.new(vs)
            except ValueError:
                continue
            nf.normal_update()
            if nf.normal[k] * want < 0:
                nf.normal_flip()
            nf.material_index = mi; nf.smooth = smooth
            pl = bm.faces.layers.int.get("pil")
            if pl is not None:
                nf[pl] = 1
            for l in nf.loops:
                l[uvl].uv = Vector(M.T @ np.array((l.vert.co[a0], l.vert.co[a1], 1.0)))
        bmesh.ops.delete(bm, geom=[e for e in old_e if e.is_valid and not e.link_faces], context="EDGES")
        bmesh.ops.delete(bm, geom=[v for v in old_v if v.is_valid and not v.link_faces], context="VERTS")
        done += 1
    bm.normal_update()
    return done


def _stone_dist(J, u, w):
    """Distance (units) from tile point (u, w) to the nearest joint of bond layout J, and the
    stone's id (for per-stone variation)."""
    fu, fw = u % 1.0, w % 1.0
    for ri, row in enumerate(J["rows"]):
        if row["v0"] <= fw < row["v1"] or ri == len(J["rows"]) - 1:
            break
    xs = sorted(row["u"])
    if not xs:
        return 1e9, ri
    k = max([i for i, x in enumerate(xs) if x <= fu], default=len(xs) - 1)
    xa = xs[k] if xs[k] <= fu else xs[k] - 1
    xb = xs[k + 1] if k + 1 < len(xs) else xs[0] + 1
    du = min(fu - xa, xb - fu); dv = min(fw - row["v0"], row["v1"] - fw)
    return max(0.0, min(du, dv)) * C, ri * 31 + k


def _pillow_faces(ob, tol=.45, lmin=3.0, lmax=20.0, joints=None):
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
    lay = bm.faces.layers.int.get("pil") or bm.faces.layers.int.new("pil")
    for f in bm.faces:             # chosen once: faces split from these inherit the mark, however small
        n = f.normal
        f[lay] = int(f.material_index in PILLOW_H and f.calc_area() >= 30 and n.z > -.5   # undersides stay flat
                     and max(abs(n.x), abs(n.y), abs(n.z)) > .999)

    def target(f):
        return f[lay] == 1

    def hgt(co, n, mi):
        u, w = box_uv(co, n)
        return hgt_uv(u, w, mi)

    def hgt_uv(u, w, mi):
        hm, depth = PILLOW_H[mi]
        H_, W_ = hm.shape
        r_, c_ = int((1 - (w % 1)) * (H_ - 1)), int((u % 1) * (W_ - 1))
        if mi in ROLL and joints and ROLL[mi][0] in joints and "rows" in joints[ROLL[mi][0]]:
            _, dep, wid, lump = ROLL[mi]
            d, sid = _stone_dist(joints[ROLL[mi][0]], u, w)
            wid *= .75 + .5 * ((sid * 0.618034) % 1)                        # each stone worn its own way
            wid *= .8 + .4 * PILLOW_LUMP[mi][(r_ * 7) % H_, (c_ * 7) % W_]   # ragged along the arris
            t = max(0.0, 1.0 - d / wid)
            return dep * (1 - math.sqrt(max(0.0, 1 - t * t))) + (1 - PILLOW_LUMP[mi][r_, c_]) * lump
        if mi == MONO:                    # big slabs: broad undulation only (fine relief would mesh every pit)
            return (1 - PILLOW_LUMP[mi][r_, c_]) * depth
        return (1 - hm[r_, c_]) * depth

    def needs_split(e):
        fs = e.link_faces
        if not fs or not all(target(g) for g in fs):
            return False                               # joint / mortar / cut faces stay coarse
        if fs[0].material_index not in ROLL:
            return False                               # unjointed stone: the even grid is enough
        L = e.calc_length()
        if L > lmax:
            return IT[0] < 3                           # thin strips re-flip long diagonals: cap it
        if L < lmin:
            return False
        f = fs[0]; n = f.normal; mi = f.material_index
        a, b = e.verts[0].co, e.verts[1].co
        ha, hb = hgt(a, n, mi), hgt(b, n, mi)
        for t in (.25, .5, .75):
            if abs(hgt(a.lerp(b, t), n, mi) - (ha * (1 - t) + hb * t)) > tol:
                return True
        return False

    def beautify():                            # edge flips on coplanar target faces: boolean cuts leave
        fs = [f for f in bm.faces if target(f)]  # fans of slivers, and displaced slivers crease into streaks
        es = [e for e in {e for f in fs for e in f.edges} if len(e.link_faces) == 2
              and all(target(g) for g in e.link_faces)
              and e.link_faces[0].normal.dot(e.link_faces[1].normal) > .9999
              and e.link_faces[0].material_index == e.link_faces[1].material_index]
        if es:
            bmesh.ops.beautify_fill(bm, faces=fs, edges=es, use_restrict_tag=False, method="AREA")

    DBG = os.environ.get("KDEBUG")
    cnt = lambda: {m: sum(1 for f in bm.faces if target(f) and f.material_index == m) for m in PILLOW_H}
    if DBG: print("  pillow start", cnt(), flush=True)
    _retess_flat(bm, target, g=16.0)
    bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if target(f)])
    beautify()
    if DBG: print("  after retess", cnt(), flush=True)
    IT = [0]
    for IT[0] in range(9):
        split = {e for e in {e for f in bm.faces if target(f) for e in f.edges} if needs_split(e)}
        for f in bm.faces:                         # face interior: dips the edges don't see
            if not target(f) or len(f.verts) != 3 or f.material_index not in ROLL:
                continue
            n = f.normal; mi = f.material_index
            hs = [hgt(v.co, n, mi) for v in f.verts]
            if abs(hgt(f.calc_center_median(), n, mi) - sum(hs) / 3) > tol:
                e = max(f.edges, key=lambda e: e.calc_length())
                if e.calc_length() > lmin and all(target(g) for g in e.link_faces):
                    split.add(e)
        split = list(split)
        if DBG: print("   iter split", len(split), "long", sum(1 for e in split if e.calc_length() > lmax), "short", sum(1 for e in split if e.calc_length() < lmin), flush=True)
        if not split:
            break
        bmesh.ops.subdivide_edges(bm, edges=split, cuts=1, use_grid_fill=False)
        bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 3 and target(f)])
        beautify()
    if DBG: print("  after splits", cnt(), flush=True)
    moved = {}
    for f in bm.faces:
        if not target(f):
            continue
        n = f.normal.copy()
        for v in f.verts:
            if v in moved:
                continue
            if any(target(g) and g.normal.dot(n) < .99 for g in v.link_faces):
                moved[v] = None                 # piece corner / edge between set faces: fixed
                continue
            moved[v] = (v, n, hgt(v.co, n, f.material_index))
    PILLOW_N.clear()
    for v_, f_ in ((m[0], m[1]) for m in moved.values() if m):
        # shading normal of the displaced surface, from the height field's gradient (the mesh's own
        # facets would crease it): the surface is p - n h(p), so its normal is n + grad h
        mi = next(g.material_index for g in v_.link_faces if target(g))
        t1 = f_.orthogonal().normalized(); t2 = f_.cross(t1)
        e_ = 2.5
        g1 = (hgt(v_.co + t1 * e_, f_, mi) - hgt(v_.co - t1 * e_, f_, mi)) / (2 * e_)
        g2 = (hgt(v_.co + t2 * e_, f_, mi) - hgt(v_.co - t2 * e_, f_, mi)) / (2 * e_)
        nn = (f_ + t1 * g1 + t2 * g2).normalized()
        PILLOW_N[tuple(round(c, 1) for c in (v_.co - f_ * hgt(v_.co, f_, mi)))] = nn
    for m in moved.values():
        if m:
            m[0].co -= m[1] * m[2]
    bm.normal_update()
    # curved and sloped stone (ring walls, balustrade slopes): no flat region to re-tessellate, so
    # split it evenly to <= `step` u and push each vertex in along its smooth normal by the same
    # profile, read at its own UVs (the piece's cylindrical / sloped mapping). Edges shared with
    # other faces stay put, so nothing opens. Small faces (chip and crack walls) are left alone.
    uvl = bm.loops.layers.uv.active
    step = 10.0

    def curved(f):
        n = f.normal
        return (f[lay] == 0 and f.material_index in ROLL and f.calc_area() >= 300 and n.z > -.5
                and max(abs(n.x), abs(n.y), abs(n.z)) < .999)
    if uvl is not None and any(curved(f) for f in bm.faces):
        for f in bm.faces:
            if curved(f):
                f[lay] = 2
        if os.environ.get("KDEBUG"):
            print("  curved faces", sum(1 for f in bm.faces if f[lay] == 2), "area", round(sum(f.calc_area() for f in bm.faces if f[lay] == 2)), flush=True)
        for _ in range(6):
            es = [e for e in {e for f in bm.faces if f[lay] == 2 for e in f.edges}
                  if e.calc_length() > step]     # boundary edges too: neighbours just gain a vertex
            if not es:
                break
            bmesh.ops.subdivide_edges(bm, edges=es, cuts=1, use_grid_fill=False)
            bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if f[lay] == 2 and len(f.verts) > 3])
        bm.normal_update()
        disp = []
        for v in {v for f in bm.faces if f[lay] == 2 for v in f.verts}:
            fs = list(v.link_faces)
            if not all(g[lay] == 2 for g in fs):
                continue                              # on the boundary with flat or cut faces
            nv = sum((g.normal for g in fs), Vector()).normalized()
            lp = next(l for l in v.link_loops if l.face[lay] == 2)
            disp.append((v, nv, hgt_uv(lp[uvl].uv.x, lp[uvl].uv.y, lp.face.material_index)))
        for v, nv, d in disp:
            v.co -= nv * d
        bm.normal_update()
        for v, nv, d in disp:                         # smooth shading over the fine, even mesh
            PILLOW_N[(round(v.co.x, 1), round(v.co.y, 1), round(v.co.z, 1))] = \
                sum((g.normal * g.calc_area() for g in v.link_faces), Vector()).normalized()
    bm.faces.layers.int.remove(lay)
    bm.to_mesh(ob.data); bm.free()


PILLOW_N = {}       # displaced stone-face vertex position -> smooth shading normal (set by _pillow_faces)


def _pillow_normals(ob):
    """Give displaced stone faces the height field's smooth normals, on every corner whose face
    leans less than 40 deg from it (chips, bevels and joint walls keep their own)."""
    if not PILLOW_N:
        return
    me = ob.data
    cur = [Vector(c.vector) for c in me.corner_normals]
    out, hit = list(cur), 0
    for p in me.polygons:
        pn = p.normal
        for li in p.loop_indices:
            co = me.vertices[me.loops[li].vertex_index].co
            nn = PILLOW_N.get((round(co.x, 1), round(co.y, 1), round(co.z, 1)))
            if nn is not None and nn.dot(pn) > .77:
                out[li] = nn; hit += 1
    me.normals_split_custom_set(out)
    PILLOW_N.clear()


PANEL_DENSITY = ((8000, .55), (1e12, .3))
RELIEF_SHARP = {}                            # lightly softened height maps for figural panels (sharp=True)   # carved face area (u^2) -> target tris per u^2


def _carve_panel(po, spec=(None, False)):
    """Relief on one carved facing slab, as a regular grid (regular grids shade cleanly; decimated
    height fields leave crumpled slivers). Glyph panels: grid sized to the panel (~1.9u under
    8000 u^2, ~2.6u on big gate panels) over the softened height map, the normal map carrying the
    crisp edges. Figural panels (sharp=True, e.g. the door's figures): 1.5u grid over a lightly
    softened map (~14k tris on a door)."""
    density, sharp = spec
    area = sum(p.area for p in po.data.polygons if p.material_index == CARV)
    if not area:
        return
    if sharp:
        _relief_faces(po, cell=1.5, fixed=True, sharp=True, only=(CARV,))
        return
    dens = density or next(d for a, d in PANEL_DENSITY if area < a)
    _relief_faces(po, cell=math.sqrt(2 / dens), fixed=True, only=(CARV,))


def _relief_faces(ob, cell=1.9, fixed=False, sharp=False, only=None):
    """Real carved relief: subdivide every relief-material face into a fine grid and push the
    vertices in by (1 - height) * depth, sampling the texture's own height map through the
    face UVs, so painted design and geometry coincide. Face borders stay put (watertight)."""
    if not RELIEF:
        return
    import numpy as _np
    bm = bmesh.new(); bm.from_mesh(ob.data)
    uvl = bm.loops.layers.uv.active
    for mi, (hm, depth, rcell) in RELIEF.items():
        if only is not None and mi not in only:
            continue                       # each material is displaced exactly once
        if not fixed:
            cell = rcell
        if sharp and mi in RELIEF_SHARP:
            hm = RELIEF_SHARP[mi]
        faces = [f for f in bm.faces if f.material_index == mi and len(f.verts) == 4 and f.calc_area() > 200]
        for f in faces:
            if not f.is_valid:
                continue
            nrm = f.normal.copy()
            e = f.edges
            la, lb = e[0].calc_length(), e[1].calc_length()
            cf = cell
            boundary = set(v.index for v in f.verts)
            # cut counts per edge direction (opposite edges get the same count)
            res = bmesh.ops.subdivide_edges(bm, edges=[e[0], e[2]], cuts=max(1, int(la / cf)), use_grid_fill=True)
            new_faces = [g for g in res["geom"] if isinstance(g, bmesh.types.BMFace)] or [f]
            inner = [g for g in res["geom_inner"] if isinstance(g, bmesh.types.BMEdge)]
            if inner:
                bmesh.ops.subdivide_edges(bm, edges=inner, cuts=max(1, int(lb / cf)), use_grid_fill=True)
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


def _join(base, others):
    """Merge other objects' meshes into base (same material slots), without operators."""
    if not others:
        return
    bm = bmesh.new()
    bm.from_mesh(base.data)
    for o in others:
        bm.from_mesh(o.data)                   # appends
        bpy.data.objects.remove(o, do_unlink=True)
    bm.to_mesh(base.data); bm.free()


def finish(b, name, mats, bevel=2.5, weather=None, seed=0, lod=False, joints=None):
    objs = []
    for i, bm in enumerate(b.parts):
        if len(bm.faces) == 0:
            bm.free(); continue
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.01)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        objs.append(bm_to_object(bm, f"{name}_p{i}", mats))
    if not objs:                               # piece made only of carved panels (e.g. a stone door)
        objs.append(bm_to_object(bmesh.new(), f"{name}_p0", mats))
    base = objs[0]
    base.name = name; base.data.name = name
    if (weather or {}).get("union", True) and len(objs) > 1:
        before = sum(len(o.data.polygons) for o in objs)
        keep = [o.copy() for o in objs[1:]]
        for o in keep:
            o.data = o.data.copy(); bpy.context.scene.collection.objects.link(o)
        base0 = base.data.copy()
        apply_boolean(base, objs[1:], "UNION")
        if before and not base.data.polygons:      # exact solver gave up: join the parts instead
            print(f"WARNING {name}: union failed, parts joined")
            base.data = base0
            _join(base, keep)
        else:
            for o in keep:
                bpy.data.objects.remove(o, do_unlink=True)
    else:
        _join(base, objs[1:])                  # free-form parts (boulders) are joined, not fused
    cleanup(base)
    if not lod:
        w = weather or {}
        rng = random.Random(w.get("seed", seed))
        chips = chip_cutters(base, w, mats, rng)      # sample sharp edges BEFORE bevelling
        if bevel and any(p.material_index == MONO for p in base.data.polygons):
            # monoliths (gate piers, lintels) are single dressed stones: a broad worn arris, not a
            # machined edge. Their outer edges get a wide round bevel first.
            me = base.data
            att = me.attributes.get("bevel_weight_edge") or me.attributes.new("bevel_weight_edge", "FLOAT", "EDGE")
            ef = {}
            for p in me.polygons:
                for ek in p.edge_keys:
                    ef.setdefault(ek, []).append(p)
            for e in me.edges:
                fs = ef.get(e.key, [])
                att.data[e.index].value = float(len(fs) == 2 and all(f.material_index == MONO for f in fs)
                                                and fs[0].normal.dot(fs[1].normal) < .77)
            bm_ = base.modifiers.new("BM", "BEVEL")
            bm_.width = 7.0; bm_.segments = 4; bm_.limit_method = "WEIGHT"; bm_.miter_outer = "MITER_ARC"
            bpy.context.view_layer.objects.active = base
            bpy.ops.object.modifier_apply(modifier="BM")
            me.attributes.remove(me.attributes["bevel_weight_edge"])
        if bevel:
            bv = base.modifiers.new("B", "BEVEL")
            bv.width = bevel; bv.segments = 3; bv.limit_method = "ANGLE"
            bv.angle_limit = math.radians(40); bv.harden_normals = False; bv.miter_outer = "MITER_ARC"
            bpy.context.view_layer.objects.active = base
            bpy.ops.object.modifier_apply(modifier="B")
        cut = chips + stone_setbacks(base, joints, w, mats, rng) + crack_cutters(base, w, mats, rng, joints) + (joint_cutters(base, joints, mats) if w.get("joints", True) else [])
        cut += fret_cutters(base, joints, mats) if w.get("fret", True) else []
        cut += [hull_object([(x, y, z) for x in bx[:2] for y in bx[2:4] for z in bx[4:]], "pocket", mats, MONO)
                for bx in b.panel_boxes]             # carved slabs sit in pockets: no stone in front of a recess
        ref = _surface_ref(base)
        apply_boolean(base, cut, "DIFFERENCE")
        remove_islands(base, w.get("min_island", 14))
        _fix_cut_faces(base, ref)
        _merge_flat(base, (MORT,))
    for i, bm in enumerate(b.panels):          # carved facings: own small bevel, then joined uncut
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.01)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        po = bm_to_object(bm, f"{name}_panel{i}", mats)
        if bevel and not lod:
            bv = po.modifiers.new("B", "BEVEL"); bv.width = .8; bv.segments = 1
            bv.limit_method = "ANGLE"; bv.angle_limit = math.radians(40)
            bpy.context.view_layer.objects.active = po
            bpy.ops.object.modifier_apply(modifier="B")
        if not lod:
            _carve_panel(po, b.panel_dens[i])
        bpy.ops.object.select_all(action="DESELECT")
        po.select_set(True); base.select_set(True)
        bpy.context.view_layer.objects.active = base
        bpy.ops.object.join()
    cull_hidden(base)                         # before displacement: buried sides are still flat
    if not lod:
        _relief_faces(base, only=(ACC,))   # carved panels were displaced before joining
        _pillow_faces(base, (weather or {}).get("pillow_tol", .45), lmin=(weather or {}).get("pillow_lmin", 3.0), joints=joints)
    bpy.context.view_layer.objects.active = base
    dec = (weather or {}).get("decimate")
    if dec and not lod:                       # quadric collapse: keeps carved shape, drops flat-field tris
        d = base.modifiers.new("D", "DECIMATE"); d.decimate_type = "COLLAPSE"; d.ratio = dec
        bpy.ops.object.modifier_apply(modifier="D")
    t = base.modifiers.new("T", "TRIANGULATE")
    bpy.ops.object.modifier_apply(modifier="T")
    # smooth shading with sharp edges above 35 deg: displaced stone faces shade softly (no
    # triangle facets) while arrises, chips and cracks stay crisp; exported as split normals
    if base.data.has_custom_normals:          # stale per-loop normals survive booleans/retessellation
        bpy.ops.mesh.customdata_custom_splitnormals_clear()
    base.data.validate(clean_customdata=False)
    for p in base.data.polygons:
        p.use_smooth = True
    base.data.set_sharp_from_angle(angle=math.radians(35))
    # area-weighted normals: a big flat face keeps its own normal at a vertex it shares with a
    # small chip or bevel face (plain averaging bends it and smears a wedge of shading across
    # the long triangle: X / star facets on block faces)
    wn = base.modifiers.new("W", "WEIGHTED_NORMAL"); wn.mode = "FACE_AREA"; wn.keep_sharp = True; wn.weight = 80
    bpy.ops.object.modifier_apply(modifier="W")
    if not lod:
        _pillow_normals(base)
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
