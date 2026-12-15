"""Build the modular kit with Blender's Python module (bpy).

Units: 1 Blender unit = 1 Skyrim game unit (~1.43 cm). Grid cell = 256 u (3.66 m).
Every piece has its origin at the bottom centre of a 256x256 cell unless noted, Z up,
and is meant to be placed on a 256 grid (128 for pyramid set-backs) with 90-degree
rotations. Exports: kit/<piece>.glb (viewer), kit/<piece>.obj and .fbx (to NIF via
Outfit Studio / PyNifly), and kit/kit.blend.
"""
import bpy, bmesh, math, os, sys, json
from mathutils import Vector

LOD = os.environ.get("LOD") == "1"
OUT = os.path.abspath(sys.argv[-1] if sys.argv[-1].endswith("kit") else "kit")
TEX0 = os.path.abspath(os.path.join(OUT, "..", "textures"))
if LOD:
    OUT = os.path.join(OUT, "lod")
TEX = TEX0
os.makedirs(OUT, exist_ok=True)

MAS, PAV, TRIM, ACC, ROOF, WOOD = 0, 1, 2, 3, 4, 5
MATNAMES = ["Masonry", "Paving", "Trim", "Accent", "RoofCap", "Wood"]
TEXFILES = ["masonry.png", "paving.png", "trim.png", "accent.png", "roofcap.png", "wood.png"]
C = 256.0  # grid cell


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def make_materials():
    mats = []
    for name, tf in zip(MATNAMES, TEXFILES):
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        nt = m.node_tree
        bsdf = nt.nodes.get("Principled BSDF")
        img = bpy.data.images.load(os.path.join(TEX, tf))
        t = nt.nodes.new("ShaderNodeTexImage"); t.image = img
        nt.links.new(t.outputs["Color"], bsdf.inputs["Base Color"])
        bsdf.inputs["Roughness"].default_value = 0.9
        mats.append(m)
    return mats


class Builder:
    """Accumulates axis-aligned boxes / prisms into one bmesh with per-face material + box UVs."""

    def __init__(self):
        self.parts = []
        self.new_part()

    def new_part(self):
        self.bm = bmesh.new()
        self.uv = self.bm.loops.layers.uv.new("UVMap")
        self.parts.append(self.bm)

    def quad(self, pts, mat, uvmode=None):
        vs = [self.bm.verts.new(p) for p in pts]
        f = self.bm.faces.new(vs)
        f.material_index = mat
        f.normal_update()
        self._uv(f, uvmode)
        return f

    def _uv(self, f, mode):
        n = f.normal
        ax = max(range(3), key=lambda i: abs(n[i]))
        for l in f.loops:
            p = l.vert.co
            if mode is not None:
                l[self.uv].uv = mode(p, n)
                continue
            if ax == 2:
                u, v = p.x / C, p.y / C
            elif ax == 0:
                u, v = (p.y if n.x > 0 else -p.y) / C, p.z / C
            else:
                u, v = (-p.x if n.y > 0 else p.x) / C, p.z / C
            l[self.uv].uv = (u, v)

    def box(self, x0, x1, y0, y1, z0, z1, top=PAV, side=MAS, bottom=MAS, sides=None, skip=(), fit=None):
        """sides: optional dict for '-x','+x','-y','+y' material overrides; skip: faces to omit."""
        self.new_part()
        sides = sides or {}
        P = lambda x, y, z: (x, y, z)
        F = {
            "top": [P(x0, y0, z1), P(x1, y0, z1), P(x1, y1, z1), P(x0, y1, z1)],
            "bottom": [P(x0, y0, z0), P(x0, y1, z0), P(x1, y1, z0), P(x1, y0, z0)],
            "-y": [P(x0, y0, z0), P(x1, y0, z0), P(x1, y0, z1), P(x0, y0, z1)],
            "+y": [P(x1, y1, z0), P(x0, y1, z0), P(x0, y1, z1), P(x1, y1, z1)],
            "-x": [P(x0, y1, z0), P(x0, y0, z0), P(x0, y0, z1), P(x0, y1, z1)],
            "+x": [P(x1, y0, z0), P(x1, y1, z0), P(x1, y1, z1), P(x1, y0, z1)],
        }
        for k, pts in F.items():
            if k in skip:
                continue
            m = top if k == "top" else bottom if k == "bottom" else sides.get(k, side)
            mode = None
            if k not in ("top", "bottom") and m in (TRIM, ACC):
                horiz = (lambda p, n: (p[0], p[1])) if k in ("-y", "+y") else (lambda p, n: (p[1], p[0]))
                if m == TRIM:   # tile along the band, fit band height to the texture
                    sgn = 1 if k in ("-y", "+x") else -1
                    mode = (lambda p, n, k=k, sgn=sgn: (sgn * (p[0] if k in ("-y", "+y") else p[1]) / C,
                                                       (p[2] - z0) / (z1 - z0)))
                else:           # fit whole face
                    a0, a1 = (x0, x1) if k in ("-y", "+y") else (y0, y1)
                    mode = (lambda p, n, k=k, a0=a0, a1=a1: (((p[0] if k in ("-y", "+y") else p[1]) - a0) / (a1 - a0) if k in ("-y", "+x") else 1 - ((p[0] if k in ("-y", "+y") else p[1]) - a0) / (a1 - a0),
                                                             (p[2] - z0) / (z1 - z0)))
            self.quad(pts, m, mode)

    def prism_x(self, x0, x1, profile, mats):
        """Extrude a convex (y,z) polygon along x. mats[i] is the material of edge i; caps masonry."""
        self.new_part()
        n = len(profile)
        for i in range(n):
            (y0, z0), (y1, z1) = profile[i], profile[(i + 1) % n]
            self.quad([(x0, y0, z0), (x0, y1, z1), (x1, y1, z1), (x1, y0, z0)], mats[i])
        self.quad([(x1, y, z) for y, z in profile], MAS)
        self.quad([(x0, y, z) for y, z in reversed(profile)], MAS)

    def finish(self, name, mats, bevel=1.5):
        """Union all parts into one clean manifold (exact boolean), then bevel hard edges."""
        objs = []
        for i, bm in enumerate(self.parts):
            if len(bm.faces) == 0:
                bm.free(); continue
            bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.01)
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            me = bpy.data.meshes.new(f"{name}_p{i}")
            bm.to_mesh(me); bm.free()
            for m in mats:
                me.materials.append(m)
            ob = bpy.data.objects.new(me.name, me)
            bpy.context.scene.collection.objects.link(ob)
            objs.append(ob)
        base = objs[0]
        base.name = name; base.data.name = name
        if len(objs) > 1:
            col = bpy.data.collections.new(name + "_ops")
            bpy.context.scene.collection.children.link(col)
            for o in objs[1:]:
                bpy.context.scene.collection.objects.unlink(o)
                col.objects.link(o)
            mod = base.modifiers.new("U", "BOOLEAN")
            mod.operation = "UNION"; mod.operand_type = "COLLECTION"; mod.collection = col
            mod.solver = "EXACT"; mod.use_self = True
            bpy.context.view_layer.objects.active = base
            bpy.ops.object.modifier_apply(modifier="U")
            for o in objs[1:]:
                bpy.data.objects.remove(o)
            bpy.data.collections.remove(col)
        bm = bmesh.new(); bm.from_mesh(base.data)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.05)
        bmesh.ops.dissolve_limit(bm, angle_limit=0.001, verts=bm.verts, edges=bm.edges,
                                 delimit={"MATERIAL", "UV"})
        bm.to_mesh(base.data); bm.free()
        if bevel:
            bv = base.modifiers.new("B", "BEVEL")
            bv.width = bevel; bv.segments = 2; bv.limit_method = "ANGLE"
            bv.angle_limit = math.radians(40); bv.harden_normals = True; bv.miter_outer = "MITER_ARC"
            bpy.context.view_layer.objects.active = base
            bpy.ops.object.modifier_apply(modifier="B")
        tri = base.modifiers.new("T", "TRIANGULATE")
        bpy.ops.object.modifier_apply(modifier="T")
        return base


# ---------------------------------------------------------------- pieces
H = C / 2


def platform_block(b):
    """MK_Platform: 256 cube of ashlar, paved top, projecting cap moulding on all sides.
    The moulding top sits 6u below the block top so where blocks abut it is buried inside the
    neighbour (no z-fighting); where a tier steps back it reads as the tier cornice.
    Builds pyramid tiers, terraces, plaza, plinths, stair fill and (scaled 3/8) the gate posts."""
    b.box(-H, H, -H, H, 0, C, top=PAV)
    m = 7
    b.box(-H - m, H + m, -H - m, H + m, C - 34, C - 6, top=MAS, side=TRIM, bottom=MAS)


def stair(b):
    """MK_Stair: 256 wide flight rising 256 over 256 run (16 steps of 16u), ascending toward +Y.
    Each tread has a 3u nosing."""
    steps = 16
    s = C / steps
    for i in range(steps):
        y0 = -H + i * s
        b.box(-H, H, y0, H, i * s, (i + 1) * s - 3, top=MAS, side=MAS)
        b.box(-H, H, y0 - 3, H, (i + 1) * s - 3, (i + 1) * s, top=PAV, side=MAS)


def stair_cheek(b):
    """MK_StairCheek: sloped balustrade (alfarda), 40u wide with a 48u capstone, for either side
    of any stair run. Origin at bottom centre; place at x = +/-(stair half-width + 20)."""
    w = 20
    b.prism_x(-w, w, [(-H, 0), (H, 0), (H, C + 24), (-H, 24)], [MAS, MAS, MAS, MAS])
    b.prism_x(-24, 24, [(-H, 20), (H, C + 20), (H, C + 40), (-H, 40)], [MAS, MAS, PAV, MAS])


def wall(b, door=False):
    """MK_Wall / MK_WallDoor: 256 long, 256 tall, 32 thick. Outer face on y=0 (faces -Y), body
    runs inward to y=+32. Plinth, bay pilasters at both ends, moulding, carved frieze and a
    14u projecting cornice. Plain bay carries an ochre glyph roundel; door bay a framed
    96 x 168 opening (Skyrim player is ~128u tall)."""
    t = 32
    b.box(-H, H, -6, t, 0, 14, top=MAS)                                   # plinth
    if not door:
        b.box(-H + 18, H - 18, 0, t, 14, 186, top=MAS)                    # body
        b.box(-28, 28, -3, 0, 76, 132, top=MAS, sides={"-y": ACC})        # glyph roundel
    else:
        dw, dh = 48, 168
        b.box(-H + 18, -dw - 16, 0, t, 14, 186, top=MAS)
        b.box(dw + 16, H - 18, 0, t, 14, 186, top=MAS)
        b.box(-dw - 16, -dw, -7, t, 14, dh, top=MAS)                      # jambs
        b.box(dw, dw + 16, -7, t, 14, dh, top=MAS)
        b.box(-dw - 16, dw + 16, -9, t, dh, 186, top=MAS, sides={"-y": TRIM})  # lintel
        b.box(-dw, dw, 20, 26, 14, dh, top=MAS, side=WOOD)                # recessed door leaf
        b.box(-dw, dw, -6, 20, 0, 14, top=PAV)                            # threshold
    for sx in (-1, 1):                                                    # bay pilasters
        x0, x1 = (-H, -H + 18) if sx < 0 else (H - 18, H)
        b.box(x0, x1, -4, t, 14, 186, top=MAS)
    b.box(-H, H, -8, t, 186, 196, top=MAS)                                # moulding
    b.box(-H, H, -4, t, 196, 236, top=MAS, sides={"-y": TRIM})            # frieze
    b.box(-H, H, -14, t, 236, C, top=ROOF)                                # cornice


def column(b):
    """MK_Column: square pier with base, mask-carved capital block and abacus, 256 tall."""
    b.box(-36, 36, -36, 36, 0, 16, top=MAS)
    b.box(-28, 28, -28, 28, 16, 168, top=MAS)
    b.box(-38, 38, -38, 38, 168, 244, top=MAS, side=ACC)
    b.box(-42, 42, -42, 42, 244, C, top=MAS, side=TRIM)


def roof(b):
    """MK_Roof: 256x256 roof / floor slab, 48 thick, carved frieze edge, 12u joint between slabs."""
    b.box(-H, H, -H, H, 0, 36, top=ROOF, side=TRIM, bottom=MAS)
    b.box(-H + 6, H - 6, -H + 6, H - 6, 36, 48, top=ROOF, side=MAS)


def ring(b):
    """MK_RingTier: round stepped tier, outer r 256, inner r 192, 40 tall. Uniform scale
    1, .75, .5625 nest exactly into a 3-step dais; one ring alone is the fire-pit kerb."""
    seg, ro, ri, hgt = 48, 256, 192, 40
    uo = lambda p, n: ((math.atan2(p[1], p[0]) % (2 * math.pi)) * 256 / C, p[2] / C)
    for i in range(seg):
        a0, a1 = 2 * math.pi * i / seg, 2 * math.pi * (i + 1) / seg
        c0, s0, c1, s1 = math.cos(a0), math.sin(a0), math.cos(a1), math.sin(a1)
        arc = lambda r, z: [(r * c0, r * s0, z), (r * c1, r * s1, z)]
        (p0, p1), (p2, p3) = arc(ro, 0), arc(ro, hgt)
        b.quad([p0, p1, p3, p2], MAS, uo)
        (q0, q1), (q2, q3) = arc(ri, 0), arc(ri, hgt)
        b.quad([q1, q0, q2, q3], MAS, uo)
        b.quad([p2, p3, q3, q2], PAV)
        b.quad([p1, p0, q0, q1], MAS)


PIECES = {
    "MK_Platform": platform_block,
    "MK_Stair": stair,
    "MK_StairCheek": stair_cheek,
    "MK_Wall": lambda b: wall(b, False),
    "MK_WallDoor": lambda b: wall(b, True),
    "MK_Column": column,
    "MK_Roof": roof,
    "MK_RingTier": ring,
}


def export(ob, name):
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.export_scene.gltf(filepath=os.path.join(OUT, name + ".glb"), use_selection=True,
                              export_format="GLB", export_yup=False, export_image_format="NONE")
    bpy.ops.wm.obj_export(filepath=os.path.join(OUT, name + ".obj"), export_selected_objects=True,
                          forward_axis="Y", up_axis="Z", export_materials=True, path_mode="RELATIVE")
    bpy.ops.export_scene.fbx(filepath=os.path.join(OUT, name + ".fbx"), use_selection=True,
                             axis_forward="Y", axis_up="Z", global_scale=1.0, apply_unit_scale=False,
                             path_mode="RELATIVE")


def main():
    reset()
    mats = make_materials()
    stats = {}
    for i, (name, fn) in enumerate(PIECES.items()):
        b = Builder()
        fn(b)
        ob = b.finish(name, mats, bevel=0 if LOD else 1.5)
        bpy.ops.object.select_all(action="DESELECT")
        bpy.context.view_layer.objects.active = ob
        export(ob, name + ("_LOD" if LOD else ""))
        dims = [round(v, 1) for v in ob.dimensions]
        tris = sum(len(p.vertices) - 2 for p in ob.data.polygons)
        stats[name] = {"dims_units": dims, "dims_m": [round(v * 0.0142875, 2) for v in dims], "tris": tris}
        ob.location.x = i * 400  # lay out for the .blend
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, "kit.blend"))
    json.dump(stats, open(os.path.join(OUT, "kit_stats.json"), "w"), indent=1)
    print(json.dumps(stats, indent=1))


main()
