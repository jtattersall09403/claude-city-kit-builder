"""Kit-building library of the INTERIOR kit (runs inside Blender's Python module, `pip install bpy`).

Vendored from the exterior kit (skill/temple-city-kit/tools/kitlib.py), so interior and exterior
stone are made the same way, and extended for interiors:
  * materials 10-13: Plaster (lime plaster), Paint (painted plaster bands; texture variants
    paint / paint_faded / paint_ghost share one mesh), IntCarved (the interior carved atlas,
    `ATLASES`), Scales (carved serpent skin, UV along the body: Builder.tube);
  * `Builder.relief()`: a carving cut into a piece's own face; `Builder.tube()`: a swept body
    (serpents, roots) as one closed mesh;
  * `sculpt()`: the finishing pass that replaces the exterior's pillowing. Every visible surface
    of every material is refined where it bends and displaced by multiscale periodic noise, and
    every convex arris is eroded by a ragged, per-material profile with occasional broken bites,
    so no edge or face stays machine-straight; seams on module planes stay flush (see sculpt()).

Units: 1 Blender unit = 1 Skyrim unit (~1.43 cm). Grid cell C = 256 u (3.66 m). Z up.
A piece is a function `fn(b: Builder)` that adds boxes / prisms / quads / carved panels (and
collision hulls) to a Builder. `register()` adds it to the registry with weathering, sockets, cull.

Pipeline per piece (finish):
   1. union all parts (exact boolean)                 -> one clean manifold
   2. chips: convex chunks sampled on exposed convex edges
   3. one exact boolean difference of all cutters: chips, stone setbacks (tilted planes),
      cracks (chains confined to single stones), mortar joints (from joints.json), fret, timber
      checks, plaster spalls, and pockets behind carved panels
   4. remove small islands; cut faces take the surrounding material + box UVs; merge flat mortar
   5. carved panels: relief displaced on a regular grid, joined uncut
   6. accent relief (emblems) displaced from accent_h
   7. cull hidden faces; sculpt (refine + erode arrises + multiscale surface); triangulate;
      smooth shading from the displaced surface
  Exports: render mesh, _LOD (no weathering) and _COL (convex hulls).
"""
import bpy, bmesh, math, os, json, random
from bisect import bisect_right as _bisect
from mathutils import Vector, Matrix

C = 256.0
H = C / 2
MAS, PAV, TRIM, ACC, ROOF, WOOD, MONO, MORT, CARV, RUB, PLAS, PAINT, ICARV, SCAL, WEND = range(15)
MATNAMES = ["Masonry", "Paving", "Trim", "Accent", "RoofCap", "Wood", "Monolith", "Mortar", "Carved", "Rubble",
            "Plaster", "Paint", "IntCarved", "Scales", "WoodEnd"]
TEXFILES = ["masonry", "paving", "trim", "accent", "roofcap", "wood", "monolith", "mortar", "carved", "rubble",
            "plaster", "paint", "icarved", "scales", "woodend"]
CARVED = (CARV, ICARV)    # relief materials fitted to an atlas rectangle
ATLASES = {CARV: {}, ICARV: {}}   # material -> {region: (u0, v0, u1, v1)}; a panel name picks its atlas
# Carved atlas regions (u0, v0, u1, v1): read from <tex>/carved_atlas.json and icarved_atlas.json
# in load_relief(); a carved face is UV-fitted to its region and displaced by the atlas's _h map.


def atlas_of(panel):
    """(material, rectangle) of a carved region; interior regions win a name clash."""
    for m in (ICARV, CARV):
        if panel in ATLASES[m]:
            return m, ATLASES[m][panel]
    raise KeyError(f"no carved region {panel!r} (run the texture step first)")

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


def _grain_uv(bx, face):
    """UVs for a timber member's face: V along the member's long axis (the wood texture's grain),
    U across it, offset per member so neighbouring boards show different figure. End grain (the
    long axis normal to the face) keeps box UVs."""
    ext = (bx[1] - bx[0], bx[3] - bx[2], bx[5] - bx[4])
    L = max(range(3), key=lambda i: ext[i])
    nax = {"top": 2, "bottom": 2, "-y": 1, "+y": 1, "-x": 0, "+x": 0}[face]
    if L == nax:
        return None
    A = 3 - L - nax                                   # the other in-face axis
    h = math.sin(bx[0] * 12.9898 + bx[2] * 78.233 + bx[4] * 37.719) * 43758.5453
    ou, ov = h % 1, (h * 7.13) % 1
    return lambda p, n, L=L, A=A: (p[A] / C + ou, p[L] / C + ov)


class Builder:
    def __init__(self):
        self.parts = []
        self.panels = []         # carved facing slabs: joined after all cutting (relief stays intact)
        self.panel_boxes = []
        self.panel_dens = []
        self.hulls = []          # collision: list of point lists (each a convex hull)
        self.wood_boxes = []     # timber members (grain direction for sculpt)
        self.cutters = []        # extra boolean cutters (list of point lists: convex hulls), e.g. checks, spalls
        self.reliefs = []        # carvings cut into a face of the piece by sculpt() (see relief())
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
        that tile along the band and fit its height (so do PAINT faces: a painted band); ACC faces
        fit the whole face (0..1); carved faces fit their atlas rectangle (flip mirrors it)."""
        self.new_part()
        if WOOD in (top, side, bottom) or WOOD in (sides or {}).values():
            self.wood_boxes.append((x0, x1, y0, y1, z0, z1))   # grain runs along the box's long side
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
            if m == WOOD:
                mode = _grain_uv((x0, x1, y0, y1, z0, z1), k)
                if mode is None:                       # the end of the member: end grain
                    m = WEND
            if k not in ("top", "bottom") and m in (TRIM, ACC, CARV, ICARV, PAINT):
                along_x = k in ("-y", "+y")
                sgn = 1 if k in ("-y", "+x") else -1
                a0, a1 = (x0, x1) if along_x else (y0, y1)
                if m in (TRIM, PAINT):
                    mode = (lambda p, n, ax=along_x, s=sgn: (s * (p[0] if ax else p[1]) / C,
                                                             (p[2] - z0) / (z1 - z0)))
                else:
                    r = ATLASES[m][panel] if m in CARVED else (0, 0, 1, 1)
                    if m in CARVED and flip:
                        sgn = -sgn
                    mode = (lambda p, n, ax=along_x, s=sgn, a0=a0, a1=a1, r=r:
                            (r[0] + (r[2] - r[0]) * (((p[0] if ax else p[1]) - a0) / (a1 - a0) if s > 0 else
                                                     1 - ((p[0] if ax else p[1]) - a0) / (a1 - a0)),
                             r[1] + (r[3] - r[1]) * (p[2] - z0) / (z1 - z0)))
            self.quad(pts, m, mode)

    def carved(self, face, x0, x1, y0, y1, z0, z1, panel, flip=False, back=MONO, density=None, sharp=False):
        """Carved facing slab: a box whose `face` side ('-y', '+y', '-x', '+x') is fitted to the
        atlas region `panel` (exterior CARV or interior ICARV atlas); it is joined after the piece's
        booleans and cuts, so the carved face stays one quad and gets full relief. Set it 1-2u
        proud of the stone behind it."""
        cm, _ = atlas_of(panel)
        need = RELIEF[cm][1] + 1.5 if cm in RELIEF else 6.5        # deeper than the deepest recess
        ax = {"-y": 1, "+y": 1, "-x": 0, "+x": 0}[face]
        lo, hi = [(x0, x1), (y0, y1)][ax]
        lo, hi = (lo, max(hi, lo + need)) if face[0] == "-" else (min(lo, hi - need), hi)
        if ax:
            y0, y1 = lo, hi
        else:
            x0, x1 = lo, hi
        self.box(x0, x1, y0, y1, z0, z1, top=back, side=back, bottom=back, sides={face: cm}, panel=panel, flip=flip)
        self.panels.append(self.parts.pop())
        self.panel_boxes.append((x0, x1, y0, y1, z0, z1))   # pocketed out of the stone behind it
        self.panel_dens.append((density, sharp))             # tris per u^2 (None: by panel size); sharp:
        # figural carving -> fine 1.5u grid over a lightly softened map
        self.new_part()

    def relief(self, face, plane, a0, a1, z0, z1, panel, flip=False, depth=None):
        """Carve the atlas region `panel` into the piece's own surface: on the face side `face`
        ('-y', '+y', '-x', '+x') lying in the plane y (or x) = `plane`, over a0..a1 along the face
        (x for a y face, y for an x face) and z0..z1. sculpt() cuts the rectangle's outline into
        the face, gives it the atlas material and UVs, refines it where the relief changes and
        displaces it by the atlas height map, so the carving is one surface with the stone round
        it (no slab, no pocket) and wears with it."""
        cm, rect = atlas_of(panel)
        self.reliefs.append(dict(face=face, plane=plane, a=(a0, a1), z=(z0, z1), panel=panel, mat=cm, rect=rect,
                                 flip=flip, depth=depth))

    def tube(self, path, radius, mat, sides=None, flat=None, ulen=64.0, belly=None, scales=0.0, rope=0.0, step=None,
             seg=1.5):
        """Closed swept tube along the polyline `path` [(x, y, z)] with radius(t) (t 0..1 along it)
        or a list of radii, capped at both ends.
          flat   optional list of (sx, sy) section scales (sx across, sy towards the belly) for
                 flattened bodies (a hood)
          belly  optional function(i) -> direction the section's belly side (v = .5) faces at
                 path point i (a serpent's belly towards the column it coils round)
          scales carved scale relief, in units: overlapping domed scales (8 u long) on the back,
                 broad plates on the belly, displaced into the surface
          rope   twisted-strand relief, in units (three strands, one twist per 2.6 r)
          step   resample the path to this spacing first (default: seg)
          sides  segments round the section (default: edges of about seg units round the widest
                 section): sculpt refines flat faces in their plane, so a curved surface must be
                 built about as fine as its finish (edges ~1.5 u both ways), or its facets show
        UVs: u along the length (one tile per `ulen`), v round the section (0..1), belly at .4-.6."""
        self.new_part()
        P = [Vector(p) for p in path]
        if callable(radius):
            S0 = [0.0]
            for i in range(1, len(P)):
                S0.append(S0[-1] + (P[i] - P[i - 1]).length)
            rf = lambda s: radius(s / (S0[-1] or 1))
        else:
            S0 = [0.0]
            for i in range(1, len(P)):
                S0.append(S0[-1] + (P[i] - P[i - 1]).length)
        step = step or seg
        if True:                                   # resample: radius / flat / belly follow by arc length
            L0 = S0[-1]; m = max(2, int(L0 / step) + 1)
            def at(s, seq):
                j = max(0, min(len(S0) - 2, next((k for k in range(len(S0) - 1) if S0[k + 1] >= s), len(S0) - 2)))
                t = (s - S0[j]) / max(S0[j + 1] - S0[j], 1e-9)
                a, b = seq[j], seq[j + 1]
                if isinstance(a, Vector):
                    return a.lerp(b, t)
                if isinstance(a, tuple):
                    return tuple(x + (y - x) * t for x, y in zip(a, b))
                return a + (b - a) * t
            ss = [L0 * k / (m - 1) for k in range(m)]
            radl = None if callable(radius) else [at(x, list(radius)) for x in ss]
            flat = [at(x, list(flat)) for x in ss] if flat else None
            if belly:
                bl = [Vector(belly(i)) for i in range(len(P))]
                belly = (lambda i, bl=[at(x, bl) for x in ss]: bl[i])
            P = [at(x, P) for x in ss]
            radius = radius if callable(radius) else radl
        n = len(P)
        if sides is None:
            rmax = max(radius(t / 20) for t in range(21)) if callable(radius) else max(radius)
            smax = max(max(f_) for f_ in flat) if flat else 1.0
            sides = max(12, int(math.ceil(2 * math.pi * rmax * smax / seg)))
        T = [(P[min(i + 1, n - 1)] - P[max(i - 1, 0)]).normalized() for i in range(n)]
        up = Vector((0, 0, 1)) if abs(T[0].z) < .9 else Vector((1, 0, 0))
        N = [(up - T[0] * up.dot(T[0])).normalized()]
        for i in range(1, n):                      # parallel transport: the section never twists
            v = N[-1] - T[i] * N[-1].dot(T[i])
            N.append(v.normalized() if v.length > 1e-6 else N[-1])
        S = [0.0]
        for i in range(1, n):
            S.append(S[-1] + (P[i] - P[i - 1]).length)
        L = S[-1] or 1.0
        # a faint swell keeps consecutive rings out of one plane (cleanup() would merge a straight run
        # into long strips, and the finish needs the fine rings)
        rad = [(radius(S[i] / L) if callable(radius) else radius[i]) * (1 + .004 * math.sin(S[i] / 7.3)) for i in range(n)]
        a0s = []
        for i in range(n):                         # where the belly (v = .5) points
            B = T[i].cross(N[i])
            if belly:
                bd = Vector(belly(i)); a0s.append(math.atan2(bd.dot(B), -bd.dot(N[i])))
            else:
                a0s.append(math.pi)
        for i in range(1, n):                      # unwrap, so the section turns smoothly
            while a0s[i] - a0s[i - 1] > math.pi:
                a0s[i] -= 2 * math.pi
            while a0s[i] - a0s[i - 1] < -math.pi:
                a0s[i] += 2 * math.pi

        def relief(u, v, r):
            d = 0.0
            if scales:
                bel = max(0.0, 1 - abs(v - .5) / .11)               # belly plates
                U = u / 8.0; V = v * max(6, round(2 * math.pi * r / 7.0))
                row = math.floor(U); off = (row % 2) * .5
                fu = (V + off) % 1 - .5; fv = U % 1
                dome = max(0.0, 1 - math.hypot(fu * 1.1, (fv - .55) * 1.25) / .62) ** .6
                lip = fv ** 2.2                                    # each scale overlaps the next
                plate = 1 - abs((u / 5.0) % 1 - .5) * 2
                d = scales * ((1 - bel) * (.6 * dome + .4 * lip) + bel * min(1.0, plate * 1.6) * .8)
            if rope:
                d += rope * math.cos(3 * 2 * math.pi * v - 2 * math.pi * u / (2.6 * r))
            return d
        ring = []
        for i in range(n):
            B = T[i].cross(N[i])
            sx, sy = flat[i] if flat else (1, 1)
            rr = []
            for k in range(sides):
                v = k / sides
                a = a0s[i] + 2 * math.pi * (v - .5)
                dirn = -N[i] * math.cos(a) * sy + B * math.sin(a) * sx
                rr.append(self.bm.verts.new(P[i] + dirn * (rad[i] + relief(S[i], v, rad[i]))))
            ring.append(rr)

        def face(vs, uvs):
            f = self.bm.faces.new(vs); f.material_index = mat
            for l, uv in zip(f.loops, uvs):
                l[self.uv].uv = uv
        for i in range(n - 1):
            u0, u1 = S[i] / ulen, S[i + 1] / ulen
            for k in range(sides):
                k1 = (k + 1) % sides
                face([ring[i][k], ring[i][k1], ring[i + 1][k1], ring[i + 1][k]],
                     [(u0, k / sides), (u0, (k + 1) / sides), (u1, (k + 1) / sides), (u1, k / sides)])
        cap = lambda vs: [(.5 + .5 * math.cos(2 * math.pi * k / sides), .5 + .5 * math.sin(2 * math.pi * k / sides))
                          for k in range(len(vs))]
        face(list(reversed(ring[0])), cap(ring[0])); face(ring[-1], cap(ring[-1]))
        bmesh.ops.recalc_face_normals(self.bm, faces=self.bm.faces)

    def beam(self, x0, x1, y0, y1, z0, z1, finish="hewn", seed=None, sag=0.0, seam_ends=False, mat=None):
        """A timber member filling the box, made the way it was worked, not as a box. Its long axis
        is the box's longest side.
          finish "hewn"   axe- and adze-dressed: each face a run of shallow scallops (6-13 u long,
                          .25-.6 u deep) whose ridges cross the face on the slant of the swing, the
                          face a little crowned or dished, the member bowed (to .9 u), twisted (to
                          1.2 deg) and tapered; arrises either crisp and chewed or waney (the log's
                          round left on, wandering in and out); one or two drying checks opening
                          along the grain on its wide faces
                 "planed" a board or rail: long plane strokes .05-.1 u deep, near-straight, crisp
                          arrises with small chips
          sag        extra bow downward at mid-length (a joist under load), u
          seam_ends  both ends end on a seam plane: they come back to the same plain section
                     (corners r 1.5) over 12 u, so the next piece's member meets it as a butt joint
        UVs as `box` gives a wood face: V along the member (the grain), U round it; the ends are
        WoodEnd (end grain), the heart near the tile's centre."""
        mat = WOOD if mat is None else mat
        self.new_part()
        lo, hi = (x0, y0, z0), (x1, y1, z1)
        ext = [hi[i] - lo[i] for i in range(3)]
        L = max(range(3), key=lambda i: ext[i])
        A, B = [i for i in range(3) if i != L]
        self.wood_boxes.append((x0, x1, y0, y1, z0, z1))
        h = math.sin(x0 * 12.9898 + y0 * 78.233 + z0 * 37.719 + x1 * 3.1 + z1 * 1.7) * 43758.5453
        rng = random.Random(seed if seed is not None else int(abs(h) * 1000) % 100000)
        ou, ov = h % 1, (h * 7.13) % 1
        hewn = finish == "hewn"
        l0, l1 = lo[L], hi[L]; Ln = l1 - l0
        wa, wb = ext[A] / 2, ext[B] / 2
        ca, cb = (lo[A] + hi[A]) / 2, (lo[B] + hi[B]) / 2

        def wave(amp, wl_lo, wl_hi):                       # smooth 1D wander, a few sines
            ks = [(rng.uniform(wl_lo, wl_hi), rng.uniform(0, 6.283), rng.uniform(.5, 1)) for _ in range(3)]
            tot = sum(k[2] for k in ks)
            return lambda s: amp * sum(a * math.sin(6.283 * s / wl + ph) for wl, ph, a in ks) / tot
        bowA = rng.uniform(-1, 1) * (.9 if hewn else .2); bowB = rng.uniform(-1, 1) * (.9 if hewn else .2)
        wA, wB = wave(.35 if hewn else .06, 50, 140), wave(.35 if hewn else .06, 50, 140)
        twist = math.radians(rng.uniform(-1.2, 1.2) if hewn else rng.uniform(-.25, .25))
        taper = rng.uniform(-.03, .03) if hewn else 0.0
        sizeA, sizeB = wave(.25 if hewn else .04, 40, 120), wave(.25 if hewn else .04, 40, 120)
        # arrises: four corners, (+A+B), (-A+B), (-A-B), (+A-B), counter-clockwise
        thin = min(wa, wb)
        corners = []
        for j in range(4):
            if hewn and rng.random() < .4:                   # waney: the log's round, coming and going
                corners.append(("wane", rng.uniform(2.2, 4.8), wave(1, 25, 70), rng.uniform(0, 1)))
            else:
                corners.append(("crisp", rng.uniform(.45, 1.0) if hewn else rng.uniform(.3, .6), wave(1, 6, 18), 0))
        # scallops per face: cut positions along the member, slant of the swing, depth per cut
        faces = []
        for k in range(4):
            cuts = [l0 - 20.0]
            while cuts[-1] < l1 + 20:
                cuts.append(cuts[-1] + (rng.uniform(6, 13) if hewn else rng.uniform(22, 45)))
            faces.append(dict(cuts=cuts, dep=[rng.uniform(.25, .6) if hewn else rng.uniform(.04, .1) for _ in cuts],
                              slant=rng.uniform(.25, .6) * rng.choice((-1, 1)) if hewn else rng.uniform(-.08, .08),
                              crown=rng.uniform(-.35, .35) if hewn else rng.uniform(-.05, .05)))
        # drying checks on the wide faces (sides 0 and 2 run along A at +-B, sides 1 and 3 along B)
        wide = (0, 2) if wa >= wb else (1, 3)
        checks = {}
        if hewn:
            for k in wide:
                if rng.random() < .7 and min(wa, wb) > 4:
                    a0 = rng.uniform(.05, .45) * Ln; a1 = min(Ln, a0 + rng.uniform(.3, .6) * Ln)
                    checks[k] = (l0 + a0, l0 + a1, rng.uniform(.32, .68), rng.uniform(1.2, min(2.6, .35 * thin * 2)),
                                 rng.uniform(.45, .9), wave(.04, 30, 80))
        dc = 1.5
        n_side = [max(4, int(math.ceil((2 * (wa if k in (0, 2) else wb)) / dc))) for k in range(4)]
        NARC = 4
        ds = 1.4
        ns = max(3, int(math.ceil(Ln / ds)) + 1)

        def scallop(k, s, u, W):
            f = faces[k]
            s2 = s + f["slant"] * (u - .5) * W
            cuts = f["cuts"]
            j = max(0, min(len(cuts) - 2, int(_bisect(cuts, s2)) - 1))
            tau = (s2 - cuts[j]) / (cuts[j + 1] - cuts[j])
            d = f["dep"][j] * max(0.0, 1 - (2 * tau - 1) ** 2) ** .8
            return d + f["crown"] * (1 - (2 * u - 1) ** 2) * (-1)      # crown > 0 bulges out

        rings = []; ring_u = []
        for i in range(ns):
            s = l0 + Ln * i / (ns - 1)
            t = (s - l0) / Ln
            env = 1.0
            if seam_ends:                                     # plain section at both ends
                e = min(s - l0, l1 - s) / 12.0
                env = 0.0 if e <= 0 else 1.0 if e >= 1 else e * e * (3 - 2 * e)
            oa = env * (bowA * math.sin(math.pi * t) + wA(s))
            ob = env * (bowB * math.sin(math.pi * t) + wB(s)) - (sag * math.sin(math.pi * t) if B == 2 else 0)
            if A == 2:
                oa -= sag * math.sin(math.pi * t)
            th = env * twist * (t - .5)
            ha = wa * (1 + env * (taper * (t - .5))) + env * sizeA(s)
            hb = wb * (1 + env * (taper * (t - .5))) + env * sizeB(s)
            rad = []
            for j, (kind, r0, wv, ph) in enumerate(corners):
                if kind == "wane":
                    r = 1.2 + (r0 - 1.2) * max(0.0, min(1.0, .5 + wv(s) * 1.2 + (ph - .5)))
                else:
                    r = r0 * (1 + .6 * max(0.0, wv(s)))
                r = env * r + (1 - env) * 1.5
                rad.append(min(r, .42 * min(ha, hb) * 2))
            # section, counter-clockwise from the +A+B corner, in (a, b) about the centre
            P2 = []; U2 = []
            cen = [(ha - rad[0], hb - rad[0]), (-ha + rad[1], hb - rad[1]), (-ha + rad[2], -hb + rad[2]), (ha - rad[3], -hb + rad[3])]
            nrm = [(0, 1), (-1, 0), (0, -1), (1, 0)]          # outward normal of side k (side k: corner k -> k+1)
            for k in range(4):
                c0, c1 = cen[k], cen[(k + 1) % 4]
                # arc of corner k from the previous side's normal to this side's normal
                n_prev = nrm[(k - 1) % 4]; n_cur = nrm[k]
                a_prev = math.atan2(n_prev[1], n_prev[0]); a_cur = math.atan2(n_cur[1], n_cur[0])
                while a_cur < a_prev:
                    a_cur += 2 * math.pi
                for q in range(1, NARC):
                    a = a_prev + (a_cur - a_prev) * q / NARC
                    P2.append((c0[0] + rad[k] * math.cos(a), c0[1] + rad[k] * math.sin(a), k, None))
                # side k from corner k to corner k+1 (tangent points), sampled, scalloped, maybe checked
                pa = (c0[0] + rad[k] * n_cur[0], c0[1] + rad[k] * n_cur[1])
                pb = (c1[0] + rad[(k + 1) % 4] * n_cur[0], c1[1] + rad[(k + 1) % 4] * n_cur[1])
                W = math.hypot(pb[0] - pa[0], pb[1] - pa[1])
                ck = checks.get(k)
                qc = int(ck[2] * n_side[k]) if ck else -1          # the check sits in one fixed interval
                for q in range(n_side[k] + 1):
                    u = q / n_side[k]
                    pts = [(u, 0.0)]
                    if q == qc:
                        du = 1 / n_side[k]
                        g = 0.0
                        if ck[0] < s < ck[1]:
                            g = env * math.sin(math.pi * (s - ck[0]) / (ck[1] - ck[0])) ** .6
                        w = min((.08 + ck[4] * g) / max(W, 1), .6 * du)
                        uc = min(max(u + du / 2 + ck[5](s) * du * 4, u + w / 2 + .1 * du), u + du - w / 2 - .1 * du)
                        pts += [(uc - w / 2, 0.0), (uc, ck[3] * g + .04), (uc + w / 2, 0.0)]
                    for (uu, inward) in pts:
                        d = env * scallop(k, s, uu, W) * min(1.0, 4 * uu, 4 * (1 - uu)) ** .5
                        x = pa[0] + (pb[0] - pa[0]) * uu - n_cur[0] * (d + inward)
                        y = pa[1] + (pb[1] - pa[1]) * uu - n_cur[1] * (d + inward)
                        P2.append((x, y, k, uu))
            # count must not change from station to station (checks always carry their 3 points)
            co, si = math.cos(th), math.sin(th)
            ring = []; per = [0.0]
            for (a, b_, _, _) in P2:
                ra_, rb_ = a * co - b_ * si, a * si + b_ * co
                p = [0.0, 0.0, 0.0]; p[L] = s; p[A] = ca + oa + ra_; p[B] = cb + ob + rb_
                ring.append(p)
            for q in range(1, len(ring)):
                per.append(per[-1] + math.dist(ring[q], ring[q - 1]))
            rings.append(ring); ring_u.append(per)
        nv = len(rings[0])
        assert all(len(r) == nv for r in rings), "beam section changed size"
        V = [[self.bm.verts.new(p) for p in r] for r in rings]

        def face(vs, uvs, m=mat):
            f = self.bm.faces.new(vs); f.material_index = m
            for l, uv in zip(f.loops, uvs):
                l[self.uv].uv = uv
            return f
        tot = [ring_u[i][-1] + math.dist(rings[i][-1], rings[i][0]) for i in range(ns)]
        for i in range(ns - 1):
            v0 = (l0 + Ln * i / (ns - 1)) / C + ov; v1 = (l0 + Ln * (i + 1) / (ns - 1)) / C + ov
            for q in range(nv):
                q1 = (q + 1) % nv
                u0a = ring_u[i][q] / C + ou; u0b = (ring_u[i][q1] if q1 else tot[i]) / C + ou
                u1a = ring_u[i + 1][q] / C + ou; u1b = (ring_u[i + 1][q1] if q1 else tot[i + 1]) / C + ou
                try:
                    face([V[i][q], V[i][q1], V[i + 1][q1], V[i + 1][q]],
                         [(u0a, v0), (u0b, v0), (u1b, v1), (u1a, v1)])
                except ValueError:
                    pass
        hj = (rng.uniform(-.15, .15) * wa, rng.uniform(-.15, .15) * wb)   # the heart, a little off centre
        for end, ring in ((0, V[0]), (1, V[-1])):           # end grain: a fan round the heart
            c = Vector((0, 0, 0))
            for v in ring:
                c += v.co
            c /= len(ring)
            cv = self.bm.verts.new(c)
            cuv = lambda p, c=c: ((p[A] - c[A] - hj[0]) / C + .5, (p[B] - c[B] - hj[1]) / C + .5)
            for q in range(nv):
                a_, b_ = ring[q], ring[(q + 1) % nv]
                vs = [cv, b_, a_] if end == 0 else [cv, a_, b_]
                try:
                    f = self.bm.faces.new(vs)
                except ValueError:
                    continue
                f.material_index = WEND if mat == WOOD else mat; f.normal_update()
                for l in f.loops:
                    l[self.uv].uv = cuv(l.vert.co)
        bmesh.ops.remove_doubles(self.bm, verts=self.bm.verts, dist=.01)
        bmesh.ops.recalc_face_normals(self.bm, faces=self.bm.faces)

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
        if any(f.material_index in (WOOD, WEND, ACC) for f in e.link_faces):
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
                        # stop short of whatever the face meets (a board, a moulding), but run on
                        # through a module plane, where the neighbour's joint continues it
                        d_ = (pb - pa).normalized()
                        seam = lambda q: any(abs(q[ax_] - v_) < 2.5 for ax_, v_ in SEAMS)
                        if not seam(pa):
                            pa = pa + d_ * 2.0
                        if not seam(pb):
                            pb = pb - d_ * 2.0
                        if (pb - pa).dot(d_) < 2:
                            run = None
                            continue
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
    inside = {}                           # a point on each face: a concave face's median can lie off it
    for t in bm.calc_loop_triangles():
        inside.setdefault(t[0].face, (t[0].vert.co + t[1].vert.co + t[2].vert.co) / 3)
    for f in bm.faces:
        c = inside.get(f, f.calc_center_median())
        loc, nrm, idx, d = tree.find_nearest(c)
        if idx is None or d < 0.05 or f.material_index == TRIM:
            continue                      # original surface / carved fret pocket: keep authored UVs
        if f.material_index == MORT:
            continue                      # joint: mortar (box UVs from the cutter); the stone's own
                                          # pillowing (_pillow_faces) supplies the worn arris
        m = mats[idx]
        if m in (PLAS, PAINT) and f.material_index == MAS:
            m = MAS                       # a chip, crack or spall through the plaster shows the stone
        elif m in (TRIM, ACC):
            m = MAS                       # banded/fitted UVs can't be box-projected
        elif m == PAINT:
            m = PLAS                      # a cut through a painted band shows bare plaster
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
    from scipy.ndimage import gaussian_filter
    for cm, nm in ((CARV, "carved"), (ICARV, "icarved")):
        p = os.path.join(texdir, nm + "_atlas.json")
        if os.path.exists(p):                 # atlas layout: the texture generator is the source
            ATLASES[cm].update({k: tuple(v) for k, v in json.load(open(p))["atlas"].items()})
        p = os.path.join(texdir, nm + "_h.png")
        if os.path.exists(p):                 # geometry takes the soft volumes; the normal map the crisp edges
            raw = _np.asarray(_Im.open(p).convert("L"), float) / 255.0
            RELIEF_SHARP[cm] = gaussian_filter(raw, 3.0)
            RELIEF[cm] = (gaussian_filter(raw, 15.0 if cm == CARV else 10.0), 5.0 if cm == CARV else 8.0, 1.0)
    for mi, (tex, depth) in PILLOW.items():
        p = os.path.join(texdir, tex + "_h.png")
        if os.path.exists(p):
            from scipy.ndimage import gaussian_filter   # geometry: low-frequency dome/undulation only; the
            raw = _np.asarray(_Im.open(p).convert("L"), float) / 255.0
            PILLOW_H[mi] = (gaussian_filter(raw, 6.0, mode="wrap"), depth)   # normal map carries the grain (else facets)
            PILLOW_LUMP[mi] = gaussian_filter(raw, 16.0, mode="wrap")         # broad undulation only


PILLOW_H = {}
PILLOW_LUMP = {}


def _retess_flat(bm, target, g=11.0, shared=True):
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
            if not shared and not all(target(o) for o in e.link_faces):
                continue                         # leave edges shared with other faces as they are
            n = int(e.calc_length() // g)
            if n:
                long_.setdefault(min(n, 40), set()).add(e)
    for n, es in long_.items():
        bmesh.ops.subdivide_edges(bm, edges=list(es), cuts=n, use_grid_fill=False)
    done = 0
    for (k, pos, off, mi), reg in regions():
        if len(reg) < 3 and all(len(f.verts) <= 4 for f in reg):   # a big n-gon is a fan of slivers to be
            continue
        a0, a1 = [i for i in range(3) if i != k]
        bnd = boundary(reg)
        bv = list({v for e in bnd for v in e.verts}); idx = {v: i for i, v in enumerate(bv)}
        P = np.array([(v.co[a0], v.co[a1]) for v in bv])
        lo, hi = P.min(0), P.max(0)
        dbg = os.environ.get("KDEBUG") and (len(reg) > 40 or any(len(f.verts) > 12 for f in reg))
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
            dbg and print("retess: CDT failed", MATNAMES[mi], len(reg)); continue
        if any(not ov[i] for f in F2 for i in f):
            dbg and print("retess: CDT added vertices", MATNAMES[mi], len(reg), [len(f.verts) for f in reg][:8],
                          "axis", k, "at", round(off, 2), "span", lo.round(1).tolist(), hi.round(1).tolist()); continue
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
            dbg and print("retess: area mismatch", MATNAMES[mi], len(reg), A0, sum(area(f) for f in inside) if inside else 0); continue
        # UVs: affine in the plane over the whole region (box projection) or skip
        X, U = [], []
        for f in reg:
            for l in f.loops:
                X.append((l.vert.co[a0], l.vert.co[a1], 1.0)); U.append(tuple(l[uvl].uv))
        X, U = np.array(X), np.array(U)
        M, *_ = np.linalg.lstsq(X, U, rcond=None)
        if np.abs(X @ M - U).max() > 2e-3:
            dbg and print("retess: UV not affine", MATNAMES[mi], len(reg)); continue
        dbg and print("retess: ok", MATNAMES[mi], len(reg))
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
    area = sum(p.area for p in po.data.polygons if p.material_index in CARVED)
    if not area:
        return
    if sharp:
        _relief_faces(po, cell=1.5, fixed=True, sharp=True, only=CARVED)
        return
    dens = density or next(d for a, d in PANEL_DENSITY if area < a)
    _relief_faces(po, cell=math.sqrt(2 / dens), fixed=True, only=CARVED)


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


def _bbox(objs):
    import numpy as _np
    v = _np.concatenate([_np.array([x.co[:] for x in o.data.vertices]).reshape(-1, 3) for o in objs])
    return tuple(v.min(0)) + tuple(v.max(0)) if len(v) else (0,) * 6


def finish(b, name, mats, bevel=0, weather=None, seed=0, lod=False, joints=None):
    """bevel: optional machined bevel before the cuts (the exterior kit's; off here: sculpt() wears
    every arris instead). weather["seams"]: module planes [(axis, value)] where the piece abuts a
    neighbour (default: none)."""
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
        box0 = _bbox(objs)
        apply_boolean(base, objs[1:], "UNION")
        lost = not base.data.polygons or max(abs(a - c) for a, c in zip(box0, _bbox([base]))) > 1.0
        if before and lost:                        # exact solver dropped parts: join them instead
            print(f"WARNING {name}: union failed (parts lost), parts joined")
            base.data = base0
            _join(base, keep)
        else:
            for o in keep:
                bpy.data.objects.remove(o, do_unlink=True)
    else:
        _join(base, objs[1:])                  # free-form parts (boulders) are joined, not fused
    cleanup(base)
    SEAMS[:] = [tuple(s_) for s_ in (weather or {}).get("seams", ())]
    if lod and b.cutters:                     # the block-out keeps the cuts that shape the piece (niches),
        apply_boolean(base, [hull_object(pts, "cutter", mats, mat) for pts, mat in b.cutters], "DIFFERENCE")
        cleanup(base)                         # so the game mesh baked from it has them too
    if not lod:
        w = weather or {}
        rng = random.Random(w.get("seed", seed))
        sc = w.get("sculpt", 1.0)                     # sculpt() carves joints, stones and broken edges itself
        chips = [] if sc else chip_cutters(base, w, mats, rng)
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
        cut = chips if sc else (chips + stone_setbacks(base, joints, w, mats, rng) + crack_cutters(base, w, mats, rng, joints)
                                + (joint_cutters(base, joints, mats) if w.get("joints", True) else []))
        cut += fret_cutters(base, joints, mats) if w.get("fret", True) else []
        cut += [hull_object(pts, "cutter", mats, mat) for pts, mat in b.cutters]   # checks, spalls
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
        sculpt(base, weather, b.wood_boxes, seed=(weather or {}).get("seed", seed), joints=joints, reliefs=b.reliefs)
    bpy.context.view_layer.objects.active = base
    t = base.modifiers.new("T", "TRIANGULATE")
    bpy.ops.object.modifier_apply(modifier="T")
    if base.data.has_custom_normals:          # stale per-loop normals survive booleans/retessellation
        bpy.ops.mesh.customdata_custom_splitnormals_clear()
    base.data.validate(clean_customdata=False)   # drops the degenerate triangles the sculpt leaves
    dec = (weather or {}).get("decimate")
    budget = (weather or {}).get("budget", TRI_BUDGET)
    if not lod and tri_count(base) > budget:   # over budget: collapse to it (dense open faces go first)
        dec = min(dec or 1.0, budget / tri_count(base))
    if dec and not lod:                       # quadric collapse: keeps carved shape, drops flat-field tris
        keep, want = base.data.copy(), tri_count(base) * dec
        d = base.modifiers.new("D", "DECIMATE"); d.decimate_type = "COLLAPSE"; d.ratio = dec
        d.use_collapse_triangulate = True
        bpy.ops.object.modifier_apply(modifier="D")
        base.data.validate(clean_customdata=False)
        for k_ in range(3):                   # the collapse ran away: retry from the full mesh, asking more
            got = tri_count(base)
            if got >= .8 * want:
                break
            print(f"WARNING {name}: decimate gave {got} of {int(want)} tris; retrying", flush=True)
            old = base.data; base.data = keep.copy(); bpy.data.meshes.remove(old)
            d = base.modifiers.new("D", "DECIMATE"); d.decimate_type = "COLLAPSE"
            d.ratio = min(1.0, dec * (want / max(got, 1)) ** (k_ + 1) * 1.1); d.use_collapse_triangulate = True
            bpy.ops.object.modifier_apply(modifier="D")
            base.data.validate(clean_customdata=False)
        bpy.data.meshes.remove(keep)
        for k_ in range(3):                   # the collapse stalled (it can on dense non-manifold seams): again
            got = tri_count(base)
            if got <= 1.25 * want:
                break
            print(f"WARNING {name}: decimate left {got} of {int(want)} tris; collapsing again", flush=True)
            d = base.modifiers.new("D", "DECIMATE"); d.decimate_type = "COLLAPSE"
            d.ratio = want / got; d.use_collapse_triangulate = True
            bpy.ops.object.modifier_apply(modifier="D")
            base.data.validate(clean_customdata=False)
    # smooth shading with sharp edges above 35 deg: displaced stone faces shade softly (no
    # triangle facets) while arrises, chips and cracks stay crisp; exported as split normals
    for p in base.data.polygons:
        p.use_smooth = True
    # sculpted: every arris is rolled, so shading is smooth throughout (a hard edge only past
    # 75 deg: a seam plane's rim). Unsculpted (LOD): flat faces keep their own normals.
    base.data.set_sharp_from_angle(angle=math.radians(75 if not lod else 35))
    if lod:
        wn = base.modifiers.new("W", "WEIGHTED_NORMAL"); wn.mode = "FACE_AREA"; wn.keep_sharp = True; wn.weight = 80
        bpy.ops.object.modifier_apply(modifier="W")
    return base


# ------------------------------------------------------------------ sculpt (interior finishing)
# Per-material finish (units u; 1 u = 1.43 cm):
#   fillet radius range of the worn arris (wanders along it; capped at .45 of the thinner face)
#   bite   share of an arris broken back in bites (radius x1.9)
#   oct    (wavelength, amplitude) octaves of surface noise; wavelengths divide 256 so pieces
#          on the grid meet seamlessly
#   fine   target edge length: (cap inside fillets, open faces); across a fillet edges are r/3,
#          across a joint lip JFINE, and along either ALONG (anisotropic)
#   stone  per-stone (offset, tilt, pillow) of a jointed face: each block sits a little proud
#          or back, a little out of plane, and bellies out
#   joint  (half-width range, lip roll range, bed depth range) of a cut mortar joint
STONE_F = dict(fillet=(2.0, 4.2), bite=.22,
               oct=((128, 2.2), (64, 1.8), (32, 1.2), (16, .8), (8, .55), (4, .35)), fine=(1.5, 4.0),
               stone=(.8, .55, .6), joint=((.5, 1.1), (1.8, 3.4), (2.0, 3.0)))
SCULPT = {
    MAS: STONE_F,
    PAV: dict(STONE_F, fillet=(1.8, 3.8), oct=((128, 1.6), (64, 1.2), (32, .8), (16, .55), (8, .4), (4, .28)),
              stone=(.4, .35, .25), joint=((.35, .8), (1.4, 2.6), (1.4, 2.2))),
    ROOF: STONE_F, TRIM: dict(STONE_F, fillet=(1.8, 3.8)), ACC: dict(STONE_F, fillet=(1.4, 2.8)),
    MONO: dict(STONE_F, fillet=(2.8, 6.0), oct=((128, 2.4), (64, 1.8), (32, 1.1), (16, .7), (8, .5), (4, .32))),
    RUB: STONE_F,
    CARV: dict(STONE_F, fillet=(1.0, 2.2), bite=.12, oct=((64, .8), (16, .45), (8, .32), (4, .22)), fine=(1.6, 3.4)),
    PLAS: dict(fillet=(3.5, 7.0), bite=.15,                      # trowelled lime: soft, round arrises
               oct=((128, 5.0), (64, 3.2), (32, 1.6), (16, .8), (8, .45), (4, .3)), fine=(1.8, 4.4)),
    WOOD: dict(fillet=(.4, 1.0), bite=.12,                         # timber: shape, scallops, checks and
               oct=((16, .22), (8, .16), (4, .1)), fine=(1.2, 3.0), grain=6.0,   # wane are built by
               adze=(9.0, 0.0)),                                   # Builder.beam; only grain-stretched fuzz here
}
TRI_BUDGET = 400000   # triangles of the sculpted source mesh (weather["budget"] overrides); see finish()
DETAIL = 1.6      # sculpt sampling (see sculpt(): edge lengths x DETAIL); KDETAIL / weather["detail"] override
SCULPT[MORT] = dict(fillet=(0, 0), bite=.1, oct=((16, .6), (4, .4)), fine=(1.4, 3.0))
SCULPT[PAINT] = SCULPT[PLAS]
SCULPT[ICARV] = SCULPT[CARV]
SCULPT[WEND] = SCULPT[WOOD]
SCULPT[SCAL] = dict(SCULPT[CARV], fillet=(1.2, 2.6), oct=((64, 1.0), (16, .5), (8, .35), (4, .22)))


def _hash3(ix, iy, iz, seed):
    """Deterministic lattice hash -> [0, 1) (numpy, int arrays)."""
    import numpy as _np
    h = (ix * 73856093) ^ (iy * 19349663) ^ (iz * 83492791) ^ (seed * 2654435761)
    h = (h ^ (h >> 13)) * 1274126177
    h = h ^ (h >> 16)
    return (h & 0xFFFFFF).astype(_np.float64) / float(0x1000000)


def noise3(P, wl, seed=0, per=(C, C, None)):
    """Smooth value noise in [0, 1] at points P (N x 3, units), wavelength wl; periodic with the
    given period (u) on each axis that has one, so pieces tiling the grid share their seams."""
    import numpy as _np
    Q = P / wl
    i0 = _np.floor(Q).astype(_np.int64); f = Q - i0
    u = f * f * f * (f * (f * 6 - 15) + 10)
    out = 0.0
    for dx in (0, 1):
        for dy in (0, 1):
            for dz in (0, 1):
                ii = [i0[:, 0] + dx, i0[:, 1] + dy, i0[:, 2] + dz]
                for a in range(3):
                    if per[a]:
                        n = max(1, int(round(per[a] / wl)))
                        ii[a] = _np.mod(ii[a], n)
                w = ((u[:, 0] if dx else 1 - u[:, 0]) * (u[:, 1] if dy else 1 - u[:, 1]) *
                     (u[:, 2] if dz else 1 - u[:, 2]))
                out = out + w * _hash3(ii[0], ii[1], ii[2], seed)
    return out


def gnoise3(P, wl, seed=0, per=(C, C, None)):
    """Gradient (Perlin) noise in about [-1, 1], periodic like noise3, the lattice shifted by a
    per-seed offset. Value noise is flat at every lattice node, and octaves sharing nodes stack
    those flat spots into a visible grid; gradient noise has slope everywhere."""
    import numpy as _np
    off = _hash3(_np.array([seed, seed + 1, seed + 2]), _np.array([7, 7, 7]), _np.array([1, 2, 3]), 991) * wl
    Q = (P + off) / wl
    i0 = _np.floor(Q).astype(_np.int64); f = Q - i0
    u = f * f * f * (f * (f * 6 - 15) + 10)
    out = 0.0
    for dx in (0, 1):
        for dy in (0, 1):
            for dz in (0, 1):
                ii = [i0[:, 0] + dx, i0[:, 1] + dy, i0[:, 2] + dz]
                for a in range(3):
                    if per[a]:
                        ii[a] = _np.mod(ii[a], max(1, int(round(per[a] / wl))))
                th = _hash3(ii[0], ii[1], ii[2], seed) * 2 * _np.pi
                zc = _hash3(ii[0], ii[1], ii[2], seed + 5) * 2 - 1
                rr = _np.sqrt(1 - zc * zc)
                g = _np.stack([rr * _np.cos(th), rr * _np.sin(th), zc], 1)
                d = f - _np.array([dx, dy, dz])
                w = ((u[:, 0] if dx else 1 - u[:, 0]) * (u[:, 1] if dy else 1 - u[:, 1]) *
                     (u[:, 2] if dz else 1 - u[:, 2]))
                out = out + w * _np.einsum("ij,ij->i", g, d)
    return out * 1.6


SEAMS = []    # (axis, value) module planes of the piece being finished: faces on them abut a neighbour


def _face_uv(P, ax, sg):
    """Face-plane coordinates (u) of points P on an axis-aligned face, matching box_uv and the
    texture's bond (joints.json)."""
    if ax == 2:
        return P[:, 0], P[:, 1]
    if ax == 0:
        return sg * P[:, 1], P[:, 2]
    return -sg * P[:, 0], P[:, 2]


def joint_field(U, V, J, orient=False):
    """Distance (u) from face-plane points to the nearest mortar joint of bond J, and each point's
    stone: (id hash in [0,1) x3, local position across it in [-1, 1] x2); with orient, also which
    joint is nearest (0: a bed joint, running along u; 1: a head joint, along v)."""
    import numpy as _np
    n = len(U)
    D = _np.full(n, 1e9); H = _np.zeros((n, 3)); LU = _np.zeros(n); LV = _np.zeros(n); O = _np.zeros(n, int)
    uu = _np.mod(U, C); vv = _np.mod(V, C); tu = _np.floor(U / C); tv = _np.floor(V / C)
    for ri, row in enumerate(J["rows"]):
        a, b = row["v0"] * C, row["v1"] * C
        m = (vv >= a) & (vv < b)
        if not m.any():
            continue
        us = _np.sort(_np.array(row["u"])) * C
        dh = _np.minimum(vv[m] - a, b - vv[m])
        d = _np.abs(uu[m][:, None] - us[None, :]); d = _np.minimum(d, C - d)
        D[m] = _np.minimum(dh, d.min(1)); O[m] = (d.min(1) < dh).astype(int)   # 0: bed joint (along u), 1: head joint
        k = _np.searchsorted(us, uu[m], side="right") - 1          # joint to the left (absolute u)
        L = _np.where(k >= 0, tu[m] * C + us[_np.maximum(k, 0)], (tu[m] - 1) * C + us[-1])
        kr = k + 1
        R = _np.where(kr < len(us), tu[m] * C + us[_np.minimum(kr, len(us) - 1)], (tu[m] + 1) * C + us[0])
        key = _np.round(_np.mod(L, C) * 4).astype(_np.int64)
        rowid = (tv[m].astype(_np.int64) * 16 + ri)
        for c_ in range(3):
            H[m, c_] = _hash3(key, rowid, _np.full(m.sum(), c_, _np.int64), 77)
        LU[m] = (U[m] - (L + R) / 2) / _np.maximum((R - L) / 2, 1)
        LV[m] = (vv[m] - (a + b) / 2) / ((b - a) / 2)
    if orient:
        return D, H, LU, LV, O
    return D, H, LU, LV


def sculpt(ob, w=None, wood_boxes=(), seed=0, joints=None, reliefs=()):
    """Make every visible surface read as worked material, not a machined solid: no straight
    line, flat patch, hard crease or even curve longer than a few centimetres (measured by
    tools/mesh_audit.py).
      1. Visible faces: those of a material in SCULPT and not on the piece's module planes (SEAMS,
         where it abuts a neighbour). Feature arrises: convex edges (> 22 deg) between them;
         concave junctions: where one member meets another.
      2. Refine, anisotropically: across a fillet edges are r/3 long, across a joint lip JFINE,
         across a junction band 1.8; along any of these ALONG; elsewhere fine[1].
      3. Fillets: each point within an arris's tangent length moves onto an arc tangent to both
         faces, whose radius wanders along the arris, swells into bites and chips, and whose
         section is skewed and broken up (never an even arc).
      4. Along the smooth normal of the filleted surface:
           jointed faces (MAS, PAV, ROOF, in the bond of their texture, joints.json): each stone
             sits a little proud or back, tilts and bellies; mortar joints of wandering width
             roll in over cosine lips to a rough recessed bed (those faces become MORT);
           multiscale gradient noise (octaves 128 u to 4 u, periodic on the grid; an octave fades
             where the mesh is too coarse to carry it), the stone texture's own lumps, timber
             grain stretch and adze scallops.
         Near a concave junction both members hand over to one shared 3D wander field, so they
         meet without folding and the junction line wanders with them.
    Vertices on a seam plane move only within it; every field is periodic on the 256 u grid, so
    the neighbour's matching vertices move the same way and a run of pieces stays closed.
    KSCULPT_OFF=fil,jd,sn,vw (environment) switches fields off when debugging."""
    import numpy as _np
    from scipy.spatial import cKDTree
    w = w or {}
    amp = w.get("sculpt", 1.0)
    if not amp:
        return
    joints = joints or {}
    bm = bmesh.new(); bm.from_mesh(ob.data)
    bm.normal_update()
    # flat faces cut by the union come as fans of slivers; refined and displaced, slivers shade as
    # flat shards. Re-mesh every flat axis-aligned region (not carvings) evenly first.
    # (stone is left alone: its joint and fillet fields drive its own refinement)
    _retess_flat(bm, lambda f: (f.material_index in (PLAS, PAINT, WOOD, WEND)
                                and max(abs(f.normal[0]), abs(f.normal[1]), abs(f.normal[2])) > .9999), g=6.0,
                shared=False)
    bmesh.ops.triangulate(bm, faces=bm.faces)
    bm.normal_update()

    def on_seam(f):
        n = f.normal
        for ax, val in SEAMS:
            if abs(n[ax]) > .99 and all(abs(v.co[ax] - val) < .3 for v in f.verts):
                return True
        return False
    # --- carvings (Builder.relief): cut each rectangle's outline into its face, then give the faces
    # inside it the atlas material and the atlas UVs (a linear map, kept exact through refinement)
    relf = bm.faces.layers.int.new("relief")
    uvl = bm.loops.layers.uv.active
    RL = []
    for ri, rl in enumerate(reliefs):
        ax = 1 if rl["face"][1] == "y" else 0
        sg = 1 if rl["face"][0] == "+" else -1
        oth = 1 - ax                                   # the along-face axis (x for a y face)
        fs = [f for f in bm.faces if abs(f.normal[ax] - sg) < 1e-3 and all(abs(v.co[ax] - rl["plane"]) < .3 for v in f.verts)]
        for co, no in ((rl["a"][0], oth), (rl["a"][1], oth), (rl["z"][0], 2), (rl["z"][1], 2)):
            if not fs:
                break
            geom = list(set(fs) | {e for f in fs for e in f.edges} | {v for f in fs for v in f.verts})
            pc = Vector((0, 0, 0)); pc[no] = co; pn = Vector((0, 0, 0)); pn[no] = 1
            bmesh.ops.bisect_plane(bm, geom=geom, dist=.001, plane_co=pc, plane_no=pn)
            fs = [f for f in bm.faces if abs(f.normal[ax] - sg) < 1e-3 and all(abs(v.co[ax] - rl["plane"]) < .3 for v in f.verts)]
        (a0, a1), (z0, z1) = rl["a"], rl["z"]
        r = rl["rect"]
        # u runs along the face as seen from outside (box_uv's sense), mirrored by flip
        su = (1 if (ax == 1 and sg < 0) or (ax == 0 and sg > 0) else -1) * (-1 if rl["flip"] else 1)

        def amap(p, a0=a0, a1=a1, z0=z0, z1=z1, r=r, su=su, oth=oth):
            t = (p[oth] - a0) / (a1 - a0)
            t = t if su > 0 else 1 - t
            return (r[0] + (r[2] - r[0]) * t, r[1] + (r[3] - r[1]) * (p[2] - z0) / (z1 - z0))
        for f in fs:
            c = f.calc_center_median()
            if a0 - 1e-3 <= c[oth] <= a1 + 1e-3 and z0 - 1e-3 <= c[2] <= z1 + 1e-3:
                f.material_index = rl["mat"]; f[relf] = ri + 1
                for l in f.loops:
                    l[uvl].uv = amap(l.vert.co)
        hm = RELIEF.get(rl["mat"])
        RL.append(dict(rl, ax=ax, sg=sg, oth=oth, amap=amap, hm=hm[0] if hm else None,
                       depth=rl["depth"] or (hm[1] if hm else 4.0)))
    for rl in RL:                                      # gradient of each height map: where the carving needs triangles
        if rl["hm"] is not None:
            gy, gx = _np.gradient(rl["hm"])
            g = _np.hypot(gx, gy); rl["grad"] = g / (_np.percentile(g, 99.5) + 1e-9)
            rl["gdir"] = _np.stack([gx, -gy], -1) / (g[..., None] + 1e-12)     # slope direction in (u, v)

    def relief_sample(rl, P, arr):
        """Bilinear sample of an atlas-sized array at points P (through the carving's UV map)."""
        H_, W_ = arr.shape[:2]
        uv = _np.array([rl["amap"](p) for p in P])
        x = _np.clip(uv[:, 0] * (W_ - 1), 0, W_ - 1.001); y = _np.clip((1 - uv[:, 1]) * (H_ - 1), 0, H_ - 1.001)
        x0 = x.astype(int); y0 = y.astype(int); fx = x - x0; fy = y - y0
        if arr.ndim == 3:
            fx = fx[:, None]; fy = fy[:, None]
        return (arr[y0, x0] * (1 - fx) * (1 - fy) + arr[y0, x0 + 1] * fx * (1 - fy) +
                arr[y0 + 1, x0] * (1 - fx) * fy + arr[y0 + 1, x0 + 1] * fx * fy)
    hid = bm.faces.layers.int.new("hid")
    for f in bm.faces:
        f[hid] = int(on_seam(f) or f.material_index not in SCULPT)
    # --- planar regions (one normal, one material, connected): normal, area, thickness, material
    reg = bm.faces.layers.int.new("reg")
    for f in bm.faces:
        f[reg] = -1
    R = []
    for f in bm.faces:
        if f[reg] >= 0:
            continue
        idx = len(R); stack = [f]; f[reg] = idx; area = 0.0; n0 = f.normal.copy(); fs = []
        while stack:
            g = stack.pop(); area += g.calc_area(); fs.append(g)
            for e in g.edges:
                for h in e.link_faces:
                    if h[reg] < 0 and h.material_index == f.material_index and h.normal.dot(n0) > .9995:
                        h[reg] = idx; stack.append(h)
        bnd = sum(e.calc_length() for g in fs for e in g.edges
                  if any(h[reg] != idx for h in e.link_faces) or len(e.link_faces) < 2)
        ax = max(range(3), key=lambda i: abs(n0[i]))
        jk = JOINT_MATS.get(f.material_index) if abs(n0[ax]) > .999 else None
        R.append([n0, area, 2 * area / max(bnd, 1e-6), f.material_index, ax, 1 if n0[ax] > 0 else -1,
                  joints.get(jk) if jk else None])
    # --- feature arrises: each convex edge (> 22 deg) between visible faces, with its two face
    # normals, sampled into a kd-tree. Each arris is rounded off as a fillet whose radius wanders
    # along it (noise at 3, 9 and 22 u) and swells into broken bites; the radius is capped by the
    # thinner face so battens and mouldings keep their body.
    FE = []                                        # per edge: a, b, n_a, n_b, material, thin
    FS = []; FI = []
    for e in bm.edges:
        fs = e.link_faces
        if len(fs) != 2 or fs[0][hid] or fs[1][hid] or not e.is_convex:
            continue
        if fs[0].material_index in (WOOD, WEND) or fs[1].material_index in (WOOD, WEND):
            continue                               # timber is built with its own arrises (Builder.beam)
        if fs[0].normal.angle(fs[1].normal, 0) < math.radians(22):
            continue
        ra, rb = R[fs[0][reg]], R[fs[1][reg]]
        mi_ = ra[3] if ra[1] >= rb[1] else rb[3]
        a, b = e.verts[0].co, e.verts[1].co
        FE.append((a[:], b[:], ra[0][:], rb[0][:], mi_, min(ra[2], rb[2])))
        k = max(1, int((a - b).length / .8))
        for j in range(k + 1):
            FS.append(a.lerp(b, j / k)[:]); FI.append(len(FE) - 1)
    kd = cKDTree(_np.array(FS)) if FS else None
    FI = _np.array(FI, int)
    if FE:
        EA = _np.array([f_[0] for f_ in FE]); EB = _np.array([f_[1] for f_ in FE])
        ENA = _np.array([f_[2] for f_ in FE]); ENB = _np.array([f_[3] for f_ in FE])
        EM = _np.array([f_[4] for f_ in FE]); ET = _np.array([f_[5] for f_ in FE])
        ED = (EB - EA) / _np.maximum(_np.linalg.norm(EB - EA, axis=1, keepdims=True), 1e-9)

    def fillet_r(Q, ei):
        """Fillet radius at arris points Q (on edges ei)."""
        r = _np.zeros(len(Q))
        wa = noise3(Q, 9.0, seed + 1); wb = noise3(Q, 22.0, seed + 2); wc = noise3(Q, 3.2, seed + 4)
        bite = noise3(Q, 30.0, seed + 3)
        for mi, p in SCULPT.items():
            m = EM[ei] == mi
            w0, w1 = p["fillet"]
            if not m.any() or w1 <= 0:
                continue
            rr = w0 + (w1 - w0) * (.45 * wa[m] + .4 * wb[m] + .15 * wc[m])
            bb = _np.clip((bite[m] - (1 - p["bite"])) / p["bite"], 0, 1)
            ch = _np.clip((noise3(Q[m], 4.5, seed + 5) - .74) / .26, 0, 1)      # small chips
            r[m] = _np.minimum(rr * (1 + .9 * bb + .7 * ch), .45 * ET[ei][m])
        return r
    WID = fillet_r(_np.array(FS), FI) if FS else _np.zeros(0)
    CS = []; CD = []                               # concave junctions: where one member meets another
    for e in bm.edges:
        fs = e.link_faces
        if len(fs) != 2 or fs[0][hid] or fs[1][hid] or e.is_convex:
            continue
        if fs[0].material_index in (WOOD, WEND) and fs[1].material_index in (WOOD, WEND):
            continue                               # checks and scallop valleys within a member
        if fs[0].normal.angle(fs[1].normal, 0) < math.radians(30):
            continue
        a, b = e.verts[0].co, e.verts[1].co
        k = max(1, int((a - b).length / .5))
        CS += [a.lerp(b, j / k)[:] for j in range(k + 1)]
        CD += [((b - a).normalized())[:]] * (k + 1)
    kc = cKDTree(_np.array(CS)) if CS else None
    CD = _np.array(CD)
    JZ = max(p["joint"][0][1] + p["joint"][1][1] + .5 for p in SCULPT.values() if "joint" in p)
    # DETAIL scales the target edge lengths of open faces, of edges running along an arris or junction
    # and of carvings (the budget goes roughly as 1/DETAIL^2). Across a fillet, a junction or a joint
    # the sampling never coarsens: that is where a coarse mesh shows (sawtooth joints, broken rolls).
    DT = float(os.environ.get("KDETAIL", w.get("detail", DETAIL)))
    JFINE = 1.1                                     # joint lips: three edges across the roll, at any DETAIL
    ALONG = 2.6 * DT                                # edge length along a fillet or a joint
    JUNC = 8.0                                      # width of the hand-over band at a concave junction
    RFINE = (.8 * DT, 2.6 * DT)                     # carving: edge length where it changes most / where flat

    def jdist(P, regs):
        """Joint distance at points P for each point's region (1e9 off jointed faces), and the
        joint's direction in 3D."""
        D = _np.full(len(P), 1e9); DIR = _np.zeros((len(P), 3))
        by = {}
        for i, r_ in enumerate(regs):
            if r_ >= 0 and R[r_][6] is not None:
                by.setdefault(r_, []).append(i)
        for r_, ii in by.items():
            ii = _np.array(ii)
            ax, sg = R[r_][4], R[r_][5]
            U, V = _face_uv(P[ii], ax, sg)
            d, _h, _u, _v, o = joint_field(U, V, R[r_][6], orient=True)
            D[ii] = d
            du = {2: (1, 0, 0), 0: (0, sg, 0), 1: (-sg, 0, 0)}[ax]
            dv = (0, 1, 0) if ax == 2 else (0, 0, 1)
            DIR[ii] = _np.where(o[:, None] == 0, _np.array(du, float), _np.array(dv, float))
        return D, DIR
    FINE0 = _np.array([SCULPT.get(m, {"fine": (1e9, 1e9)})["fine"][0] for m in range(16)]) * DT
    FINE1 = _np.array([SCULPT.get(m, {"fine": (1e9, 1e9)})["fine"][1] for m in range(16)]) * DT
    # --- refine
    for it in range(14):
        cand = []
        for e in bm.edges:
            fs = [f for f in e.link_faces if not f[hid]]
            # an edge whose faces have no area (a collinear strip a cut left) never gets shorter by
            # splitting: the new point lands on the same line. Left alone, it refines without end.
            if fs and max(f.calc_area() for f in fs) > 1e-3 * e.calc_length() ** 2:
                cand.append((e, fs[0]))
        if not cand:
            break
        A = _np.array([e.verts[0].co[:] for e, _ in cand]); B = _np.array([e.verts[1].co[:] for e, _ in cand])
        Mi = _np.array([f.material_index for _, f in cand]); Rg = [f[reg] for _, f in cand]
        Mid = (A + B) / 2; L = _np.linalg.norm(B - A, axis=1)
        # anisotropic: across a fillet or a joint lip the surface bends sharply and edges must be
        # short; along it, it hardly bends, and edges may stay long (ALONG)
        Dn = (B - A) / _np.maximum(L, 1e-9)[:, None]
        tgt = FINE1[Mi].copy()
        WD = (Mi == WOOD) | (Mi == WEND)             # timber comes at its finished resolution

        def aniso(cos_, across, along=ALONG):
            return 1.0 / _np.sqrt(cos_ ** 2 / along ** 2 + (1 - cos_ ** 2) / across ** 2)
        if kd is not None:
            d_, i_ = kd.query(Mid)
            inroll = d_ < WID[i_] + .8
            hx = _np.clip(WID[i_] / 3.0, .45, FINE0[Mi] / DT)            # across a fillet: never coarser
            cs = _np.abs((Dn * ED[FI[i_]]).sum(1))
            tgt = _np.where(inroll, _np.minimum(tgt, aniso(cs, hx)), tgt)
        if kc is not None:                         # junction bands: the hand-over (below) bends the surface
            d_, i_ = kc.query(Mid)
            cs = _np.abs((Dn * CD[i_]).sum(1))
            tgt = _np.where(d_ < JUNC, _np.minimum(tgt, aniso(cs, 1.8)), tgt)
        Rf = _np.array([f[relf] for _, f in cand])
        for ri, rl in enumerate(RL):              # carvings: fine where the relief changes, broad where flat
            m = Rf == ri + 1
            if m.any() and "grad" in rl:
                g = _np.clip(relief_sample(rl, Mid[m], rl["grad"]), 0, 1)
                hx = RFINE[1] + (RFINE[0] - RFINE[1]) * _np.sqrt(g)
                gd = relief_sample(rl, Mid[m], rl["gdir"])                # slope direction, in (u, v)
                su = 1 if rl["amap"]((0, 0, 0))[0] < rl["amap"]((1, 1, 0))[0] else -1
                d3 = _np.zeros((m.sum(), 3)); d3[:, rl["oth"]] = gd[:, 0] * su; d3[:, 2] = gd[:, 1]
                d3 /= _np.maximum(_np.linalg.norm(d3, axis=1, keepdims=True), 1e-9)
                cs = _np.sqrt(_np.clip(1 - (Dn[m] * d3).sum(1) ** 2, 0, 1))   # |cos| to the contour
                tgt[m] = _np.minimum(tgt[m], aniso(cs, hx) if True else hx)
        dj, jdir = jdist(Mid, Rg)
        cs = _np.abs((Dn * jdir).sum(1))
        tgt = _np.where(dj < JZ, _np.minimum(tgt, aniso(cs, JFINE, 2.6)), tgt)    # joints: never coarser
        tgt = _np.where(WD, _np.maximum(tgt, 2.2), tgt)
        sel = L > 1.5 * tgt
        split = [cand[i][0] for i in _np.where(sel)[0]]
        if os.environ.get("KDEBUG"):
            from collections import Counter
            print("  refine", it, len(bm.faces), "split", len(split),
                  Counter(MATNAMES[Mi[i]] for i in _np.where(sel)[0]).most_common(4), flush=True)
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
    area = sum(p.area for p in po.data.polygons if p.material_index in CARVED)
    if not area:
        return
    if sharp:
        _relief_faces(po, cell=1.5, fixed=True, sharp=True, only=CARVED)
        return
    dens = density or next(d for a, d in PANEL_DENSITY if area < a)
    _relief_faces(po, cell=math.sqrt(2 / dens), fixed=True, only=CARVED)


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


def _bbox(objs):
    import numpy as _np
    v = _np.concatenate([_np.array([x.co[:] for x in o.data.vertices]).reshape(-1, 3) for o in objs])
    return tuple(v.min(0)) + tuple(v.max(0)) if len(v) else (0,) * 6


def finish(b, name, mats, bevel=0, weather=None, seed=0, lod=False, joints=None):
    """bevel: optional machined bevel before the cuts (the exterior kit's; off here: sculpt() wears
    every arris instead). weather["seams"]: module planes [(axis, value)] where the piece abuts a
    neighbour (default: none)."""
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
        box0 = _bbox(objs)
        apply_boolean(base, objs[1:], "UNION")
        lost = not base.data.polygons or max(abs(a - c) for a, c in zip(box0, _bbox([base]))) > 1.0
        if before and lost:                        # exact solver dropped parts: join them instead
            print(f"WARNING {name}: union failed (parts lost), parts joined")
            base.data = base0
            _join(base, keep)
        else:
            for o in keep:
                bpy.data.objects.remove(o, do_unlink=True)
    else:
        _join(base, objs[1:])                  # free-form parts (boulders) are joined, not fused
    cleanup(base)
    SEAMS[:] = [tuple(s_) for s_ in (weather or {}).get("seams", ())]
    if lod and b.cutters:                     # the block-out keeps the cuts that shape the piece (niches),
        apply_boolean(base, [hull_object(pts, "cutter", mats, mat) for pts, mat in b.cutters], "DIFFERENCE")
        cleanup(base)                         # so the game mesh baked from it has them too
    if not lod:
        w = weather or {}
        rng = random.Random(w.get("seed", seed))
        sc = w.get("sculpt", 1.0)                     # sculpt() carves joints, stones and broken edges itself
        chips = [] if sc else chip_cutters(base, w, mats, rng)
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
        cut = chips if sc else (chips + stone_setbacks(base, joints, w, mats, rng) + crack_cutters(base, w, mats, rng, joints)
                                + (joint_cutters(base, joints, mats) if w.get("joints", True) else []))
        cut += fret_cutters(base, joints, mats) if w.get("fret", True) else []
        cut += [hull_object(pts, "cutter", mats, mat) for pts, mat in b.cutters]   # checks, spalls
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
        sculpt(base, weather, b.wood_boxes, seed=(weather or {}).get("seed", seed), joints=joints, reliefs=b.reliefs)
    bpy.context.view_layer.objects.active = base
    t = base.modifiers.new("T", "TRIANGULATE")
    bpy.ops.object.modifier_apply(modifier="T")
    if base.data.has_custom_normals:          # stale per-loop normals survive booleans/retessellation
        bpy.ops.mesh.customdata_custom_splitnormals_clear()
    base.data.validate(clean_customdata=False)   # drops the degenerate triangles the sculpt leaves
    dec = (weather or {}).get("decimate")
    budget = (weather or {}).get("budget", TRI_BUDGET)
    if not lod and tri_count(base) > budget:   # over budget: collapse to it (dense open faces go first)
        dec = min(dec or 1.0, budget / tri_count(base))
    if dec and not lod:                       # quadric collapse: keeps carved shape, drops flat-field tris
        keep, want = base.data.copy(), tri_count(base) * dec
        d = base.modifiers.new("D", "DECIMATE"); d.decimate_type = "COLLAPSE"; d.ratio = dec
        d.use_collapse_triangulate = True
        bpy.ops.object.modifier_apply(modifier="D")
        base.data.validate(clean_customdata=False)
        for k_ in range(3):                   # the collapse ran away: retry from the full mesh, asking more
            got = tri_count(base)
            if got >= .8 * want:
                break
            print(f"WARNING {name}: decimate gave {got} of {int(want)} tris; retrying", flush=True)
            old = base.data; base.data = keep.copy(); bpy.data.meshes.remove(old)
            d = base.modifiers.new("D", "DECIMATE"); d.decimate_type = "COLLAPSE"
            d.ratio = min(1.0, dec * (want / max(got, 1)) ** (k_ + 1) * 1.1); d.use_collapse_triangulate = True
            bpy.ops.object.modifier_apply(modifier="D")
            base.data.validate(clean_customdata=False)
        bpy.data.meshes.remove(keep)
        for k_ in range(3):                   # the collapse stalled (it can on dense non-manifold seams): again
            got = tri_count(base)
            if got <= 1.25 * want:
                break
            print(f"WARNING {name}: decimate left {got} of {int(want)} tris; collapsing again", flush=True)
            d = base.modifiers.new("D", "DECIMATE"); d.decimate_type = "COLLAPSE"
            d.ratio = want / got; d.use_collapse_triangulate = True
            bpy.ops.object.modifier_apply(modifier="D")
            base.data.validate(clean_customdata=False)
    # smooth shading with sharp edges above 35 deg: displaced stone faces shade softly (no
    # triangle facets) while arrises, chips and cracks stay crisp; exported as split normals
    for p in base.data.polygons:
        p.use_smooth = True
    # sculpted: every arris is rolled, so shading is smooth throughout (a hard edge only past
    # 75 deg: a seam plane's rim). Unsculpted (LOD): flat faces keep their own normals.
    base.data.set_sharp_from_angle(angle=math.radians(75 if not lod else 35))
    if lod:
        wn = base.modifiers.new("W", "WEIGHTED_NORMAL"); wn.mode = "FACE_AREA"; wn.keep_sharp = True; wn.weight = 80
        bpy.ops.object.modifier_apply(modifier="W")
    return base


# ------------------------------------------------------------------ sculpt (interior finishing)
# Per-material finish (units u; 1 u = 1.43 cm):
#   fillet radius range of the worn arris (wanders along it; capped at .45 of the thinner face)
#   bite   share of an arris broken back in bites (radius x1.9)
#   oct    (wavelength, amplitude) octaves of surface noise; wavelengths divide 256 so pieces
#          on the grid meet seamlessly
#   fine   target edge length: (cap inside fillets, open faces); across a fillet edges are r/3,
#          across a joint lip JFINE, and along either ALONG (anisotropic)
#   stone  per-stone (offset, tilt, pillow) of a jointed face: each block sits a little proud
#          or back, a little out of plane, and bellies out
#   joint  (half-width range, lip roll range, bed depth range) of a cut mortar joint
STONE_F = dict(fillet=(2.0, 4.2), bite=.22,
               oct=((128, 2.2), (64, 1.8), (32, 1.2), (16, .8), (8, .55), (4, .35)), fine=(1.5, 4.0),
               stone=(.8, .55, .6), joint=((.5, 1.1), (1.8, 3.4), (2.0, 3.0)))
SCULPT = {
    MAS: STONE_F,
    PAV: dict(STONE_F, fillet=(1.8, 3.8), oct=((128, 1.6), (64, 1.2), (32, .8), (16, .55), (8, .4), (4, .28)),
              stone=(.4, .35, .25), joint=((.35, .8), (1.4, 2.6), (1.4, 2.2))),
    ROOF: STONE_F, TRIM: dict(STONE_F, fillet=(1.8, 3.8)), ACC: dict(STONE_F, fillet=(1.4, 2.8)),
    MONO: dict(STONE_F, fillet=(2.8, 6.0), oct=((128, 2.4), (64, 1.8), (32, 1.1), (16, .7), (8, .5), (4, .32))),
    RUB: STONE_F,
    CARV: dict(STONE_F, fillet=(1.0, 2.2), bite=.12, oct=((64, .8), (16, .45), (8, .32), (4, .22)), fine=(1.6, 3.4)),
    PLAS: dict(fillet=(3.5, 7.0), bite=.15,                      # trowelled lime: soft, round arrises
               oct=((128, 5.0), (64, 3.2), (32, 1.6), (16, .8), (8, .45), (4, .3)), fine=(1.8, 4.4)),
    WOOD: dict(fillet=(.4, 1.0), bite=.12,                         # timber: shape, scallops, checks and
               oct=((16, .22), (8, .16), (4, .1)), fine=(1.2, 3.0), grain=6.0,   # wane are built by
               adze=(9.0, 0.0)),                                   # Builder.beam; only grain-stretched fuzz here
}
TRI_BUDGET = 400000   # triangles of the sculpted source mesh (weather["budget"] overrides); see finish()
DETAIL = 1.6      # sculpt sampling (see sculpt(): edge lengths x DETAIL); KDETAIL / weather["detail"] override
SCULPT[MORT] = dict(fillet=(0, 0), bite=.1, oct=((16, .6), (4, .4)), fine=(1.4, 3.0))
SCULPT[PAINT] = SCULPT[PLAS]
SCULPT[ICARV] = SCULPT[CARV]
SCULPT[WEND] = SCULPT[WOOD]
SCULPT[SCAL] = dict(SCULPT[CARV], fillet=(1.2, 2.6), oct=((64, 1.0), (16, .5), (8, .35), (4, .22)))


def _hash3(ix, iy, iz, seed):
    """Deterministic lattice hash -> [0, 1) (numpy, int arrays)."""
    import numpy as _np
    h = (ix * 73856093) ^ (iy * 19349663) ^ (iz * 83492791) ^ (seed * 2654435761)
    h = (h ^ (h >> 13)) * 1274126177
    h = h ^ (h >> 16)
    return (h & 0xFFFFFF).astype(_np.float64) / float(0x1000000)


def noise3(P, wl, seed=0, per=(C, C, None)):
    """Smooth value noise in [0, 1] at points P (N x 3, units), wavelength wl; periodic with the
    given period (u) on each axis that has one, so pieces tiling the grid share their seams."""
    import numpy as _np
    Q = P / wl
    i0 = _np.floor(Q).astype(_np.int64); f = Q - i0
    u = f * f * f * (f * (f * 6 - 15) + 10)
    out = 0.0
    for dx in (0, 1):
        for dy in (0, 1):
            for dz in (0, 1):
                ii = [i0[:, 0] + dx, i0[:, 1] + dy, i0[:, 2] + dz]
                for a in range(3):
                    if per[a]:
                        n = max(1, int(round(per[a] / wl)))
                        ii[a] = _np.mod(ii[a], n)
                w = ((u[:, 0] if dx else 1 - u[:, 0]) * (u[:, 1] if dy else 1 - u[:, 1]) *
                     (u[:, 2] if dz else 1 - u[:, 2]))
                out = out + w * _hash3(ii[0], ii[1], ii[2], seed)
    return out


def gnoise3(P, wl, seed=0, per=(C, C, None)):
    """Gradient (Perlin) noise in about [-1, 1], periodic like noise3, the lattice shifted by a
    per-seed offset. Value noise is flat at every lattice node, and octaves sharing nodes stack
    those flat spots into a visible grid; gradient noise has slope everywhere."""
    import numpy as _np
    off = _hash3(_np.array([seed, seed + 1, seed + 2]), _np.array([7, 7, 7]), _np.array([1, 2, 3]), 991) * wl
    Q = (P + off) / wl
    i0 = _np.floor(Q).astype(_np.int64); f = Q - i0
    u = f * f * f * (f * (f * 6 - 15) + 10)
    out = 0.0
    for dx in (0, 1):
        for dy in (0, 1):
            for dz in (0, 1):
                ii = [i0[:, 0] + dx, i0[:, 1] + dy, i0[:, 2] + dz]
                for a in range(3):
                    if per[a]:
                        ii[a] = _np.mod(ii[a], max(1, int(round(per[a] / wl))))
                th = _hash3(ii[0], ii[1], ii[2], seed) * 2 * _np.pi
                zc = _hash3(ii[0], ii[1], ii[2], seed + 5) * 2 - 1
                rr = _np.sqrt(1 - zc * zc)
                g = _np.stack([rr * _np.cos(th), rr * _np.sin(th), zc], 1)
                d = f - _np.array([dx, dy, dz])
                w = ((u[:, 0] if dx else 1 - u[:, 0]) * (u[:, 1] if dy else 1 - u[:, 1]) *
                     (u[:, 2] if dz else 1 - u[:, 2]))
                out = out + w * _np.einsum("ij,ij->i", g, d)
    return out * 1.6


SEAMS = []    # (axis, value) module planes of the piece being finished: faces on them abut a neighbour


def _face_uv(P, ax, sg):
    """Face-plane coordinates (u) of points P on an axis-aligned face, matching box_uv and the
    texture's bond (joints.json)."""
    if ax == 2:
        return P[:, 0], P[:, 1]
    if ax == 0:
        return sg * P[:, 1], P[:, 2]
    return -sg * P[:, 0], P[:, 2]


def joint_field(U, V, J, orient=False):
    """Distance (u) from face-plane points to the nearest mortar joint of bond J, and each point's
    stone: (id hash in [0,1) x3, local position across it in [-1, 1] x2); with orient, also which
    joint is nearest (0: a bed joint, running along u; 1: a head joint, along v)."""
    import numpy as _np
    n = len(U)
    D = _np.full(n, 1e9); H = _np.zeros((n, 3)); LU = _np.zeros(n); LV = _np.zeros(n); O = _np.zeros(n, int)
    uu = _np.mod(U, C); vv = _np.mod(V, C); tu = _np.floor(U / C); tv = _np.floor(V / C)
    for ri, row in enumerate(J["rows"]):
        a, b = row["v0"] * C, row["v1"] * C
        m = (vv >= a) & (vv < b)
        if not m.any():
            continue
        us = _np.sort(_np.array(row["u"])) * C
        dh = _np.minimum(vv[m] - a, b - vv[m])
        d = _np.abs(uu[m][:, None] - us[None, :]); d = _np.minimum(d, C - d)
        D[m] = _np.minimum(dh, d.min(1)); O[m] = (d.min(1) < dh).astype(int)   # 0: bed joint (along u), 1: head joint
        k = _np.searchsorted(us, uu[m], side="right") - 1          # joint to the left (absolute u)
        L = _np.where(k >= 0, tu[m] * C + us[_np.maximum(k, 0)], (tu[m] - 1) * C + us[-1])
        kr = k + 1
        R = _np.where(kr < len(us), tu[m] * C + us[_np.minimum(kr, len(us) - 1)], (tu[m] + 1) * C + us[0])
        key = _np.round(_np.mod(L, C) * 4).astype(_np.int64)
        rowid = (tv[m].astype(_np.int64) * 16 + ri)
        for c_ in range(3):
            H[m, c_] = _hash3(key, rowid, _np.full(m.sum(), c_, _np.int64), 77)
        LU[m] = (U[m] - (L + R) / 2) / _np.maximum((R - L) / 2, 1)
        LV[m] = (vv[m] - (a + b) / 2) / ((b - a) / 2)
    if orient:
        return D, H, LU, LV, O
    return D, H, LU, LV


def sculpt(ob, w=None, wood_boxes=(), seed=0, joints=None, reliefs=()):
    """Make every visible surface read as worked material, not a machined solid: no straight
    line, flat patch, hard crease or even curve longer than a few centimetres (measured by
    tools/mesh_audit.py).
      1. Visible faces: those of a material in SCULPT and not on the piece's module planes (SEAMS,
         where it abuts a neighbour). Feature arrises: convex edges (> 22 deg) between them;
         concave junctions: where one member meets another.
      2. Refine, anisotropically: across a fillet edges are r/3 long, across a joint lip JFINE,
         across a junction band 1.8; along any of these ALONG; elsewhere fine[1].
      3. Fillets: each point within an arris's tangent length moves onto an arc tangent to both
         faces, whose radius wanders along the arris, swells into bites and chips, and whose
         section is skewed and broken up (never an even arc).
      4. Along the smooth normal of the filleted surface:
           jointed faces (MAS, PAV, ROOF, in the bond of their texture, joints.json): each stone
             sits a little proud or back, tilts and bellies; mortar joints of wandering width
             roll in over cosine lips to a rough recessed bed (those faces become MORT);
           multiscale gradient noise (octaves 128 u to 4 u, periodic on the grid; an octave fades
             where the mesh is too coarse to carry it), the stone texture's own lumps, timber
             grain stretch and adze scallops.
         Near a concave junction both members hand over to one shared 3D wander field, so they
         meet without folding and the junction line wanders with them.
    Vertices on a seam plane move only within it; every field is periodic on the 256 u grid, so
    the neighbour's matching vertices move the same way and a run of pieces stays closed.
    KSCULPT_OFF=fil,jd,sn,vw (environment) switches fields off when debugging."""
    import numpy as _np
    from scipy.spatial import cKDTree
    w = w or {}
    amp = w.get("sculpt", 1.0)
    if not amp:
        return
    joints = joints or {}
    bm = bmesh.new(); bm.from_mesh(ob.data)
    bm.normal_update()
    # flat faces cut by the union come as fans of slivers; refined and displaced, slivers shade as
    # flat shards. Re-mesh every flat axis-aligned region (not carvings) evenly first.
    # (stone is left alone: its joint and fillet fields drive its own refinement)
    _retess_flat(bm, lambda f: (f.material_index in (PLAS, PAINT, WOOD, WEND)
                                and max(abs(f.normal[0]), abs(f.normal[1]), abs(f.normal[2])) > .9999), g=6.0,
                shared=False)
    bmesh.ops.triangulate(bm, faces=bm.faces)
    bm.normal_update()

    def on_seam(f):
        n = f.normal
        for ax, val in SEAMS:
            if abs(n[ax]) > .99 and all(abs(v.co[ax] - val) < .3 for v in f.verts):
                return True
        return False
    # --- carvings (Builder.relief): cut each rectangle's outline into its face, then give the faces
    # inside it the atlas material and the atlas UVs (a linear map, kept exact through refinement)
    relf = bm.faces.layers.int.new("relief")
    uvl = bm.loops.layers.uv.active
    RL = []
    for ri, rl in enumerate(reliefs):
        ax = 1 if rl["face"][1] == "y" else 0
        sg = 1 if rl["face"][0] == "+" else -1
        oth = 1 - ax                                   # the along-face axis (x for a y face)
        fs = [f for f in bm.faces if abs(f.normal[ax] - sg) < 1e-3 and all(abs(v.co[ax] - rl["plane"]) < .3 for v in f.verts)]
        for co, no in ((rl["a"][0], oth), (rl["a"][1], oth), (rl["z"][0], 2), (rl["z"][1], 2)):
            if not fs:
                break
            geom = list(set(fs) | {e for f in fs for e in f.edges} | {v for f in fs for v in f.verts})
            pc = Vector((0, 0, 0)); pc[no] = co; pn = Vector((0, 0, 0)); pn[no] = 1
            bmesh.ops.bisect_plane(bm, geom=geom, dist=.001, plane_co=pc, plane_no=pn)
            fs = [f for f in bm.faces if abs(f.normal[ax] - sg) < 1e-3 and all(abs(v.co[ax] - rl["plane"]) < .3 for v in f.verts)]
        (a0, a1), (z0, z1) = rl["a"], rl["z"]
        r = rl["rect"]
        # u runs along the face as seen from outside (box_uv's sense), mirrored by flip
        su = (1 if (ax == 1 and sg < 0) or (ax == 0 and sg > 0) else -1) * (-1 if rl["flip"] else 1)

        def amap(p, a0=a0, a1=a1, z0=z0, z1=z1, r=r, su=su, oth=oth):
            t = (p[oth] - a0) / (a1 - a0)
            t = t if su > 0 else 1 - t
            return (r[0] + (r[2] - r[0]) * t, r[1] + (r[3] - r[1]) * (p[2] - z0) / (z1 - z0))
        for f in fs:
            c = f.calc_center_median()
            if a0 - 1e-3 <= c[oth] <= a1 + 1e-3 and z0 - 1e-3 <= c[2] <= z1 + 1e-3:
                f.material_index = rl["mat"]; f[relf] = ri + 1
                for l in f.loops:
                    l[uvl].uv = amap(l.vert.co)
        hm = RELIEF.get(rl["mat"])
        RL.append(dict(rl, ax=ax, sg=sg, oth=oth, amap=amap, hm=hm[0] if hm else None,
                       depth=rl["depth"] or (hm[1] if hm else 4.0)))
    for rl in RL:                                      # gradient of each height map: where the carving needs triangles
        if rl["hm"] is not None:
            gy, gx = _np.gradient(rl["hm"])
            g = _np.hypot(gx, gy); rl["grad"] = g / (_np.percentile(g, 99.5) + 1e-9)
            rl["gdir"] = _np.stack([gx, -gy], -1) / (g[..., None] + 1e-12)     # slope direction in (u, v)

    def relief_sample(rl, P, arr):
        """Bilinear sample of an atlas-sized array at points P (through the carving's UV map)."""
        H_, W_ = arr.shape[:2]
        uv = _np.array([rl["amap"](p) for p in P])
        x = _np.clip(uv[:, 0] * (W_ - 1), 0, W_ - 1.001); y = _np.clip((1 - uv[:, 1]) * (H_ - 1), 0, H_ - 1.001)
        x0 = x.astype(int); y0 = y.astype(int); fx = x - x0; fy = y - y0
        if arr.ndim == 3:
            fx = fx[:, None]; fy = fy[:, None]
        return (arr[y0, x0] * (1 - fx) * (1 - fy) + arr[y0, x0 + 1] * fx * (1 - fy) +
                arr[y0 + 1, x0] * (1 - fx) * fy + arr[y0 + 1, x0 + 1] * fx * fy)
    hid = bm.faces.layers.int.new("hid")
    for f in bm.faces:
        f[hid] = int(on_seam(f) or f.material_index not in SCULPT)
    # --- planar regions (one normal, one material, connected): normal, area, thickness, material
    reg = bm.faces.layers.int.new("reg")
    for f in bm.faces:
        f[reg] = -1
    R = []
    for f in bm.faces:
        if f[reg] >= 0:
            continue
        idx = len(R); stack = [f]; f[reg] = idx; area = 0.0; n0 = f.normal.copy(); fs = []
        while stack:
            g = stack.pop(); area += g.calc_area(); fs.append(g)
            for e in g.edges:
                for h in e.link_faces:
                    if h[reg] < 0 and h.material_index == f.material_index and h.normal.dot(n0) > .9995:
                        h[reg] = idx; stack.append(h)
        bnd = sum(e.calc_length() for g in fs for e in g.edges
                  if any(h[reg] != idx for h in e.link_faces) or len(e.link_faces) < 2)
        ax = max(range(3), key=lambda i: abs(n0[i]))
        jk = JOINT_MATS.get(f.material_index) if abs(n0[ax]) > .999 else None
        R.append([n0, area, 2 * area / max(bnd, 1e-6), f.material_index, ax, 1 if n0[ax] > 0 else -1,
                  joints.get(jk) if jk else None])
    # --- feature arrises: each convex edge (> 22 deg) between visible faces, with its two face
    # normals, sampled into a kd-tree. Each arris is rounded off as a fillet whose radius wanders
    # along it (noise at 3, 9 and 22 u) and swells into broken bites; the radius is capped by the
    # thinner face so battens and mouldings keep their body.
    FE = []                                        # per edge: a, b, n_a, n_b, material, thin
    FS = []; FI = []
    for e in bm.edges:
        fs = e.link_faces
        if len(fs) != 2 or fs[0][hid] or fs[1][hid] or not e.is_convex:
            continue
        if fs[0].material_index in (WOOD, WEND) or fs[1].material_index in (WOOD, WEND):
            continue                               # timber is built with its own arrises (Builder.beam)
        if fs[0].normal.angle(fs[1].normal, 0) < math.radians(22):
            continue
        ra, rb = R[fs[0][reg]], R[fs[1][reg]]
        mi_ = ra[3] if ra[1] >= rb[1] else rb[3]
        a, b = e.verts[0].co, e.verts[1].co
        FE.append((a[:], b[:], ra[0][:], rb[0][:], mi_, min(ra[2], rb[2])))
        k = max(1, int((a - b).length / .8))
        for j in range(k + 1):
            FS.append(a.lerp(b, j / k)[:]); FI.append(len(FE) - 1)
    kd = cKDTree(_np.array(FS)) if FS else None
    FI = _np.array(FI, int)
    if FE:
        EA = _np.array([f_[0] for f_ in FE]); EB = _np.array([f_[1] for f_ in FE])
        ENA = _np.array([f_[2] for f_ in FE]); ENB = _np.array([f_[3] for f_ in FE])
        EM = _np.array([f_[4] for f_ in FE]); ET = _np.array([f_[5] for f_ in FE])
        ED = (EB - EA) / _np.maximum(_np.linalg.norm(EB - EA, axis=1, keepdims=True), 1e-9)

    def fillet_r(Q, ei):
        """Fillet radius at arris points Q (on edges ei)."""
        r = _np.zeros(len(Q))
        wa = noise3(Q, 9.0, seed + 1); wb = noise3(Q, 22.0, seed + 2); wc = noise3(Q, 3.2, seed + 4)
        bite = noise3(Q, 30.0, seed + 3)
        for mi, p in SCULPT.items():
            m = EM[ei] == mi
            w0, w1 = p["fillet"]
            if not m.any() or w1 <= 0:
                continue
            rr = w0 + (w1 - w0) * (.45 * wa[m] + .4 * wb[m] + .15 * wc[m])
            bb = _np.clip((bite[m] - (1 - p["bite"])) / p["bite"], 0, 1)
            ch = _np.clip((noise3(Q[m], 4.5, seed + 5) - .74) / .26, 0, 1)      # small chips
            r[m] = _np.minimum(rr * (1 + .9 * bb + .7 * ch), .45 * ET[ei][m])
        return r
    WID = fillet_r(_np.array(FS), FI) if FS else _np.zeros(0)
    CS = []; CD = []                               # concave junctions: where one member meets another
    for e in bm.edges:
        fs = e.link_faces
        if len(fs) != 2 or fs[0][hid] or fs[1][hid] or e.is_convex:
            continue
        if fs[0].material_index in (WOOD, WEND) and fs[1].material_index in (WOOD, WEND):
            continue                               # checks and scallop valleys within a member
        if fs[0].normal.angle(fs[1].normal, 0) < math.radians(30):
            continue
        a, b = e.verts[0].co, e.verts[1].co
        k = max(1, int((a - b).length / .5))
        CS += [a.lerp(b, j / k)[:] for j in range(k + 1)]
        CD += [((b - a).normalized())[:]] * (k + 1)
    kc = cKDTree(_np.array(CS)) if CS else None
    CD = _np.array(CD)
    JZ = max(p["joint"][0][1] + p["joint"][1][1] + .5 for p in SCULPT.values() if "joint" in p)
    # DETAIL scales the target edge lengths of open faces, of edges running along an arris or junction
    # and of carvings (the budget goes roughly as 1/DETAIL^2). Across a fillet, a junction or a joint
    # the sampling never coarsens: that is where a coarse mesh shows (sawtooth joints, broken rolls).
    DT = float(os.environ.get("KDETAIL", w.get("detail", DETAIL)))
    JFINE = 1.1                                     # joint lips: three edges across the roll, at any DETAIL
    ALONG = 2.6 * DT                                # edge length along a fillet or a joint
    JUNC = 8.0                                      # width of the hand-over band at a concave junction
    RFINE = (.8 * DT, 2.6 * DT)                     # carving: edge length where it changes most / where flat

    def jdist(P, regs):
        """Joint distance at points P for each point's region (1e9 off jointed faces), and the
        joint's direction in 3D."""
        D = _np.full(len(P), 1e9); DIR = _np.zeros((len(P), 3))
        by = {}
        for i, r_ in enumerate(regs):
            if r_ >= 0 and R[r_][6] is not None:
                by.setdefault(r_, []).append(i)
        for r_, ii in by.items():
            ii = _np.array(ii)
            ax, sg = R[r_][4], R[r_][5]
            U, V = _face_uv(P[ii], ax, sg)
            d, _h, _u, _v, o = joint_field(U, V, R[r_][6], orient=True)
            D[ii] = d
            du = {2: (1, 0, 0), 0: (0, sg, 0), 1: (-sg, 0, 0)}[ax]
            dv = (0, 1, 0) if ax == 2 else (0, 0, 1)
            DIR[ii] = _np.where(o[:, None] == 0, _np.array(du, float), _np.array(dv, float))
        return D, DIR
    FINE0 = _np.array([SCULPT.get(m, {"fine": (1e9, 1e9)})["fine"][0] for m in range(16)]) * DT
    FINE1 = _np.array([SCULPT.get(m, {"fine": (1e9, 1e9)})["fine"][1] for m in range(16)]) * DT
    # --- refine
    for it in range(14):
        cand = []
        for e in bm.edges:
            fs = [f for f in e.link_faces if not f[hid]]
            # an edge whose faces have no area (a collinear strip a cut left) never gets shorter by
            # splitting: the new point lands on the same line. Left alone, it refines without end.
            if fs and max(f.calc_area() for f in fs) > 1e-3 * e.calc_length() ** 2:
                cand.append((e, fs[0]))
        if not cand:
            break
        A = _np.array([e.verts[0].co[:] for e, _ in cand]); B = _np.array([e.verts[1].co[:] for e, _ in cand])
        Mi = _np.array([f.material_index for _, f in cand]); Rg = [f[reg] for _, f in cand]
        Mid = (A + B) / 2; L = _np.linalg.norm(B - A, axis=1)
        # anisotropic: across a fillet or a joint lip the surface bends sharply and edges must be
        # short; along it, it hardly bends, and edges may stay long (ALONG)
        Dn = (B - A) / _np.maximum(L, 1e-9)[:, None]
        tgt = FINE1[Mi].copy()
        WD = (Mi == WOOD) | (Mi == WEND)             # timber comes at its finished resolution

        def aniso(cos_, across, along=ALONG):
            return 1.0 / _np.sqrt(cos_ ** 2 / along ** 2 + (1 - cos_ ** 2) / across ** 2)
        if kd is not None:
            d_, i_ = kd.query(Mid)
            inroll = d_ < WID[i_] + .8
            hx = _np.clip(WID[i_] / 3.0, .45, FINE0[Mi] / DT)            # across a fillet: never coarser
            cs = _np.abs((Dn * ED[FI[i_]]).sum(1))
            tgt = _np.where(inroll, _np.minimum(tgt, aniso(cs, hx)), tgt)
        if kc is not None:                         # junction bands: the hand-over (below) bends the surface
            d_, i_ = kc.query(Mid)
            cs = _np.abs((Dn * CD[i_]).sum(1))
            tgt = _np.where(d_ < JUNC, _np.minimum(tgt, aniso(cs, 1.8)), tgt)
        Rf = _np.array([f[relf] for _, f in cand])
        for ri, rl in enumerate(RL):              # carvings: fine where the relief changes, broad where flat
            m = Rf == ri + 1
            if m.any() and "grad" in rl:
                g = _np.clip(relief_sample(rl, Mid[m], rl["grad"]), 0, 1)
                hx = RFINE[1] + (RFINE[0] - RFINE[1]) * _np.sqrt(g)
                gd = relief_sample(rl, Mid[m], rl["gdir"])                # slope direction, in (u, v)
                su = 1 if rl["amap"]((0, 0, 0))[0] < rl["amap"]((1, 1, 0))[0] else -1
                d3 = _np.zeros((m.sum(), 3)); d3[:, rl["oth"]] = gd[:, 0] * su; d3[:, 2] = gd[:, 1]
                d3 /= _np.maximum(_np.linalg.norm(d3, axis=1, keepdims=True), 1e-9)
                cs = _np.sqrt(_np.clip(1 - (Dn[m] * d3).sum(1) ** 2, 0, 1))   # |cos| to the contour
                tgt[m] = _np.minimum(tgt[m], aniso(cs, hx) if True else hx)
        dj, jdir = jdist(Mid, Rg)
        cs = _np.abs((Dn * jdir).sum(1))
        tgt = _np.where(dj < JZ, _np.minimum(tgt, aniso(cs, JFINE, 2.6)), tgt)    # joints: never coarser
        tgt = _np.where(WD, _np.maximum(tgt, 2.2), tgt)
        sel = L > 1.5 * tgt
        split = [cand[i][0] for i in _np.where(sel)[0]]
        if os.environ.get("KDEBUG"):
            from collections import Counter
            print("  refine", it, len(bm.faces), "split", len(split),
                  Counter(MATNAMES[Mi[i]] for i in _np.where(sel)[0]).most_common(4), flush=True)
            if it >= 7:
                pm = sel & (Mi == PLAS)
                if pm.any():
                    print("    plaster split mid", Mid[pm].min(0).round(1).tolist(), Mid[pm].max(0).round(1).tolist(),
                          "L", _np.percentile(L[pm], [5, 50, 95]).round(2).tolist(),
                          "tgt", _np.percentile(tgt[pm], [5, 50, 95]).round(2).tolist(), flush=True)
        if not split:
            break
        bmesh.ops.subdivide_edges(bm, edges=split, cuts=1, use_grid_fill=False)
        bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 3])
        vis = [f for f in bm.faces if not f[hid]]
        es = [e for e in {e for f in vis for e in f.edges} if len(e.link_faces) == 2
              and not any(g[hid] for g in e.link_faces)
              and e.link_faces[0].normal.dot(e.link_faces[1].normal) > .99999
              and e.link_faces[0].material_index == e.link_faces[1].material_index]
        if es:
            bmesh.ops.beautify_fill(bm, faces=vis, edges=es, use_restrict_tag=False, method="AREA")
    bm.normal_update()
    # --- per-vertex frame
    verts = [v for v in bm.verts if any(not f[hid] for f in v.link_faces)]
    if not verts:
        bm.free(); return
    nv = len(verts)
    P = _np.array([v.co[:] for v in verts]); N = _np.zeros_like(P); MI = _np.zeros(nv, int)
    SEAMV = _np.zeros(nv, bool); TH = _np.zeros(nv); BR = _np.zeros(nv, int)
    for i, v in enumerate(verts):
        regs = sorted({f[reg] for f in v.link_faces if not f[hid]}, key=lambda r_: -R[r_][1])
        # the frame v with v.n_i = 1 for each face plane at the vertex: a corner moves exactly as
        # far as each of its faces does (a unit bisector would leave the arris standing proud)
        ns = []
        for r_ in regs:
            if all(abs(R[r_][0].dot(m_)) < .999 for m_ in ns):
                ns.append(R[r_][0])
        if len(ns) == 1:
            n = ns[0]
        else:
            A_ = _np.array([m_[:] for m_ in ns])
            n = Vector(_np.linalg.lstsq(A_, _np.ones(len(ns)), rcond=None)[0])
            if n.length > 2.0:
                n = n.normalized() * 2.0
        N[i] = n[:]; BR[i] = regs[0]; MI[i] = R[regs[0]][3]; TH[i] = min(R[r_][2] for r_ in regs)
        SEAMV[i] = any(f[hid] for f in v.link_faces)
    # --- fillets: a point on a face within the tangent length of an arris moves onto the arc
    # tangent to both faces (a scalar push along each face's normal would cross the two sheets).
    # Where several arrises reach a vertex: the deepest inward part, plus the sideways parts.
    FIL = _np.zeros((nv, 3))
    if kd is not None:
        Dk, Sk = kd.query(P, k=24, distance_upper_bound=float(WID.max()) * 1.5 + .01)
        Nu = N / _np.maximum(_np.linalg.norm(N, axis=1, keepdims=True), 1e-9)
        depth = _np.zeros(nv); side = _np.zeros((nv, 3))
        seen = [set() for _ in range(nv)]
        for j in range(Dk.shape[1]):
            ok_ = _np.isfinite(Dk[:, j])
            if not ok_.any():
                break
            vi_ = _np.where(ok_)[0]
            ei = FI[Sk[vi_, j]]
            fresh = _np.array([e_ not in seen[v_] for v_, e_ in zip(vi_, ei)], bool)
            for v_, e_ in zip(vi_[fresh], ei[fresh]):
                seen[v_].add(e_)
            vi_ = vi_[fresh]; ei = ei[fresh]
            if not len(vi_):
                continue
            p_ = P[vi_]; a_ = EA[ei]; na = ENA[ei]; nb = ENB[ei]
            foot = a_ + ((p_ - a_) * ED[ei]).sum(1, keepdims=True) * ED[ei]
            on_a = _np.abs(((p_ - a_) * na).sum(1)) < 1e-3
            on_b = _np.abs(((p_ - a_) * nb).sum(1)) < 1e-3
            use = on_a | on_b
            nf = _np.where(on_a[:, None], na, nb); ns = _np.where(on_a[:, None], nb, na)
            ca = _np.clip((na * nb).sum(1), -.999, .999); al = _np.arccos(ca)        # angle between normals
            r = fillet_r(foot, ei)
            L = r * _np.tan(al / 2)                                                   # tangent length
            D = -((p_ - a_) * ns).sum(1)                                               # distance from the arris in-face
            use &= (D < L) & (r > 1e-3)
            if not use.any():
                continue
            t_f = -ns + ((ns * nf).sum(1, keepdims=True)) * nf                         # in-face direction away from the arris
            t_f = t_f / _np.maximum(_np.linalg.norm(t_f, axis=1, keepdims=True), 1e-9)
            tang = foot + L[:, None] * t_f                                             # tangent point on face f
            ctr = tang - r[:, None] * nf                                               # the fillet's centre
            # an irregular section, not an even arc: the profile is skewed toward one face or the
            # other (wandering along the arris) and its radius is broken up across and along it
            u_ = 1 - _np.clip(D / _np.maximum(L, 1e-9), 0, 1)
            sa = _np.where(on_a, u_ / 2, 1 - u_ / 2)      # place along the whole arc, from face a's tangent
            k_ = 1.2 * (noise3(foot, 11.0, seed + 6) - .5)
            wa_ = sa + k_ * sa * (1 - sa)                 # smooth monotone skew, the same from either face
            phi = al * _np.where(on_a, wa_, 1 - wa_)
            rr = r * (1 + .16 * gnoise3(p_, 2.6, seed + 7) + .08 * gnoise3(p_, 1.3, seed + 8)) ** (u_ > 0)
            tgt = ctr + rr[:, None] * (_np.cos(phi)[:, None] * nf - _np.sin(phi)[:, None] * t_f)
            d_ = _np.where(use[:, None], tgt - p_, 0)
            dn = (d_ * Nu[vi_]).sum(1)
            dep_ = _np.minimum(dn, 0)                                                  # inward: negative along n
            upd = dep_ < depth[vi_]
            depth[vi_] = _np.where(upd, dep_, depth[vi_])
            side[vi_] += d_ - dn[:, None] * Nu[vi_]
        FIL = depth[:, None] * Nu + side
    vi = {v: i for i, v in enumerate(verts)}
    nb = [[vi[e.other_vert(v)] for e in v.link_edges if e.other_vert(v) in vi
           and any(not f[hid] for f in e.link_faces)] for v in verts]

    def relax(x, n_it, fixed):
        for _ in range(n_it):
            avg = _np.array([x[n_].mean() if n_ else x[i] for i, n_ in enumerate(nb)])
            x = _np.where(fixed, x, .45 * x + .55 * avg)
        return x
    # --- jointed faces: stones and mortar joints
    JD = _np.zeros(nv); INBED = _np.zeros(nv, bool)
    jregs = {}
    for i, v in enumerate(verts):
        for r_ in {f[reg] for f in v.link_faces if not f[hid]}:
            if R[r_][6] is not None:
                jregs.setdefault(r_, []).append(i)
    if jregs:
        DJ = _np.full(nv, 1e9); HS = _np.zeros((nv, 3)); LU = _np.zeros(nv); LV = _np.zeros(nv); JM = _np.full(nv, -1)
        for r_, ii in jregs.items():
            ii = _np.array(ii)
            U, V = _face_uv(P[ii], R[r_][4], R[r_][5])
            d, h, lu, lv = joint_field(U, V, R[r_][6])
            better = d < DJ[ii]
            if r_ == BR[ii[0]] or True:
                take = ii[better | (DJ[ii] > 1e8)]
                sub = better | (DJ[ii] > 1e8)
                DJ[take] = d[sub]; HS[take] = h[sub]; LU[take] = lu[sub]; LV[take] = lv[sub]; JM[take] = R[r_][3]
        for mi, p in SCULPT.items():
            if "joint" not in p:
                continue
            m = (JM == mi)
            if not m.any():
                continue
            so, st, sp = p["stone"]
            stone = (so * (2 * HS[m, 0] - 1) + st * (2 * HS[m, 1] - 1) * LU[m] + st * .7 * (2 * HS[m, 2] - 1) * LV[m]
                     - sp * (1 - LU[m] ** 2) * (1 - LV[m] ** 2))
            (h0, h1), (r0, r1), (b0, b1) = p["joint"]
            q = P[m]
            hw = h0 + (h1 - h0) * (.6 * noise3(q, 11.0, seed + 41) + .4 * noise3(q, 4.0, seed + 42))
            rl = r0 + (r1 - r0) * (.5 * noise3(q, 16.0, seed + 43) + .5 * noise3(q, 5.0, seed + 44))
            rl = rl * (1 + 1.2 * _np.clip((noise3(q, 26.0, seed + 45) - .72) / .28, 0, 1))     # spalled lips
            bed = b0 + (b1 - b0) * noise3(q, 20.0, seed + 46) + .35 * noise3(q, 3.0, seed + 47) + .25 * noise3(q, 6.0, seed + 48)
            t = _np.clip((DJ[m] - hw) / rl, 0, 1)
            lip = stone + (bed - stone) * (.5 + .5 * _np.cos(_np.pi * t))       # rolls in, rolls out: no crease
            JD[m] = _np.where(DJ[m] < hw, bed, lip)
            INBED[_np.where(m)[0][DJ[m] < hw * .85]] = True
        JD = relax(JD, 2, SEAMV)
    # --- surface noise (not relaxed: it is the fine detail). A vertex where materials meet takes
    # the mean of each material's noise, so nothing steps at the boundary.
    VM = [sorted({R[f[reg]][3] for f in v.link_faces if not f[hid]}) for v in verts]
    SN = _np.zeros(nv); CNT = _np.zeros(nv)
    # the mesh can only carry an octave whose wavelength is over ~2.5 of its edges (shorter ones
    # alias into random facets): each octave fades out where the local edges are too long, and
    # the normal map carries that scale instead
    EL = _np.array([max((e.calc_length() for e in v.link_edges), default=1.0) for v in verts])   # longest: anisotropic
    # strips (along an arris, a tube) must not carry noise their long edges would stretch into streaks

    def oct_w(wl, el):
        return _np.clip(wl / (2.5 * el) - 1, 0, 1)
    for mi, p in SCULPT.items():
        m = _np.array([mi in vm_ for vm_ in VM])
        if not m.any():
            continue
        Pm = P[m].copy()
        if mi in (WOOD, WEND) and wood_boxes:
            # grain along each member's long axis: the member whose box holds the point most deeply
            ax = _np.zeros(m.sum(), int); best = _np.full(m.sum(), -1e9)
            for bx in wood_boxes:
                lo = _np.array([bx[0], bx[2], bx[4]]); hi = _np.array([bx[1], bx[3], bx[5]])
                depth = _np.minimum(Pm - lo, hi - Pm).min(1)
                take = depth > best
                best = _np.where(take, depth, best)
                ax = _np.where(take, int(_np.argmax(hi - lo)), ax)
            G = _np.ones_like(Pm); G[_np.arange(len(Pm)), ax] = 1.0 / p["grain"]
            Pg = Pm * G
            sm = sum(a * oct_w(wl * p["grain"] ** .5, EL[m]) * gnoise3(Pg, wl, seed + 10 + k, per=(None, None, None)) for k, (wl, a) in enumerate(p["oct"]))
            wl, aa = p["adze"]
            along = Pm[_np.arange(len(Pm)), ax]
            ph = noise3(Pg, 24.0, seed + 30, per=(None, None, None)) * 6.0
            sm += aa * (1 - _np.abs(_np.cos(_np.pi * along / wl + ph))) * (.5 + noise3(Pm, 16.0, seed + 31, per=(None, None, None)))
        else:
            sm = sum(a * oct_w(wl, EL[m]) * gnoise3(Pm, wl, seed + 10 + k) for k, (wl, a) in enumerate(p["oct"]))
            if mi in PILLOW_LUMP:
                lump = PILLOW_LUMP[mi]; Hh, Ww = lump.shape
                for j, (q, n) in enumerate(zip(Pm, N[m])):
                    u, ww = box_uv(Vector(q), Vector(n))
                    sm[j] += .8 * (1 - lump[int((1 - ww % 1) * (Hh - 1)), int((u % 1) * (Ww - 1))])
        SN[m] += sm; CNT[m] += 1
    SN = SN / _np.maximum(CNT, 1)
    # where one member meets another (a concave junction), both surfaces taper to their planes,
    # so they meet along the junction instead of folding through each other
    # where one member meets another (a concave junction), both surfaces hand over to one shared
    # 3D wander field, so the junction line wanders with them instead of folding or running straight
    off_ = os.environ.get("KSCULPT_OFF", "")
    if "fil" in off_: FIL = FIL * 0
    if "jd" in off_: JD = JD * 0
    if "sn" in off_: SN = SN * 0
    if "vw" in off_: kc = None
    def move(dsp):
        for i, v in enumerate(verts):
            dv = Vector(dsp[i])
            if SEAMV[i]:
                for ax, val in SEAMS:
                    if abs(v.co[ax] - val) < .3:
                        dv[ax] = 0.0
            v.co += dv
    # 1. the fillets; 2. everything else along the smooth normal of the filleted surface (along
    # each face's own normal, the push would change direction abruptly on the arris row and
    # crease it again)
    # carvings: each vertex inside a carving sinks by (1 - height) x depth into its face
    for ri, rl in enumerate(RL):
        if rl["hm"] is None:
            continue
        idx = [i for i, v in enumerate(verts) if any(f[relf] == ri + 1 for f in v.link_faces)]
        if not idx:
            continue
        idx = _np.array(idx)
        inside = _np.array([all(f[relf] == ri + 1 for f in verts[i].link_faces if not f[hid]) for i in idx])
        h = relief_sample(rl, P[idx], rl["hm"])
        # within 1.5 u of its outline the carving rises to the face (the atlas blur would otherwise
        # bring in the neighbouring region and step the outline)
        Pi = P[idx]
        edge = _np.minimum.reduce([Pi[:, rl["oth"]] - rl["a"][0], rl["a"][1] - Pi[:, rl["oth"]],
                                   Pi[:, 2] - rl["z"][0], rl["z"][1] - Pi[:, 2]])
        ramp = _np.clip(edge / 1.5, 0, 1); ramp = ramp * ramp * (3 - 2 * ramp)
        d = (1 - h) * rl["depth"] * inside * ramp     # the outline itself stays on the face
        n = _np.zeros(3); n[rl["ax"]] = rl["sg"]
        FIL[idx] -= d[:, None] * n
        JD[idx] = 0.0                                  # no mortar joint runs through a carving
    move(_np.nan_to_num(FIL))
    bm.normal_update()
    NS = _np.zeros((nv, 3))
    for i, v in enumerate(verts):
        n = Vector()
        for f in v.link_faces:
            if not f[hid]:
                n += f.normal * f.calc_area()
        NS[i] = (n.normalized() if n.length > 1e-12 else Vector(N[i]).normalized())[:]
    disp = _np.nan_to_num((JD + SN * amp)[:, None] * NS)
    if kc is not None:
        dc = kc.query(P)[0]
        tp = _np.clip(dc / JUNC, 0, 1); tp = (tp * tp * (3 - 2 * tp))[:, None]
        VW = _np.stack([.45 * gnoise3(P, 9.0, seed + 60 + a_) + .25 * gnoise3(P, 4.0, seed + 63 + a_) for a_ in range(3)], 1)
        disp = tp * disp + (1 - tp) * VW
    move(-disp)
    _flip_smooth(bm, hid)
    # faces sunk in a joint bed are mortar
    ib = {verts[i] for i in _np.where(INBED)[0]}
    for f in bm.faces:
        if not f[hid] and f.material_index in JOINT_MATS and all(v in ib for v in f.verts):
            f.material_index = MORT
    if os.environ.get("KDEBUG"):
        from collections import Counter
        print("  sculpt tris by material", dict(Counter(f.material_index for f in bm.faces)), "feats", len(FS), flush=True)
    bm.faces.layers.int.remove(hid); bm.faces.layers.int.remove(reg); bm.faces.layers.int.remove(relf)
    bm.normal_update()
    bm.to_mesh(ob.data); bm.free()


def _flip_smooth(bm, hid, passes=3, gain=2.0):
    """Data-dependent triangulation: flip every bent edge whose flip bends the surface less (by
    over `gain` degrees). On a displaced ramp (a fillet, a joint lip, a carving's wall) diagonals
    that cross the slope alternate and shade as a sawtooth; flipped, they follow the contours."""
    from mathutils.geometry import normal as _nrm
    for _ in range(passes):
        flips = []
        busy = set()
        for e in bm.edges:
            fs = e.link_faces
            if len(fs) != 2 or fs[0][hid] or fs[1][hid] or fs[0].material_index != fs[1].material_index:
                continue
            f1, f2 = fs
            if len(f1.verts) != 3 or len(f2.verts) != 3 or f1 in busy or f2 in busy:
                continue
            d0 = f1.normal.angle(f2.normal, 0)
            if d0 < math.radians(6):
                continue
            a, b = e.verts
            c = next(v for v in f1.verts if v not in (a, b)); d = next(v for v in f2.verts if v not in (a, b))
            # keep f1's winding: f1 = (a, b, c) or (b, a, c)
            lo = [v for v in f1.verts]
            i = lo.index(c)
            p_, q_ = lo[(i + 1) % 3], lo[(i + 2) % 3]          # f1 = (c, p_, q_): edge p_ -> q_
            n3 = _nrm(c.co, p_.co, d.co); n4 = _nrm(c.co, d.co, q_.co)
            if n3.length < .5 or n4.length < .5:
                continue
            avg = (f1.normal + f2.normal).normalized()
            if n3.dot(avg) < .3 or n4.dot(avg) < .3:
                continue                                        # the flip would fold (concave quad)
            if n3.angle(n4, 0) < d0 - math.radians(gain):
                flips.append(e); busy.add(f1); busy.add(f2)
        if not flips:
            break
        bmesh.ops.rotate_edges(bm, edges=flips, use_ccw=False)
        bm.normal_update()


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
