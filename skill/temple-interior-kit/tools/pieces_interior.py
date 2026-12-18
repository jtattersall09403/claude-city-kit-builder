"""The pieces of the temple-city INTERIOR kit. Importing this module registers them.

Grid: 256u cells, storey pitch 304u (256 clear + 48 slab), the exterior kit's pitch (MK_Wall 256 +
MK_Roof 48), so an interior has exactly the exterior's inside dimensions.

Conventions (Z up, units = Skyrim units, 1u ~ 1.43 cm):
  MKI_Wall* / MKI_WallDoor* : origin = midpoint of the cell edge at floor level. The piece is the
      INNER SKIN of that edge: body y 0..32, the room face looks +Y. Same position and rotation as
      the exterior MK_Wall it backs. Back to back (rot +180 on the same point) two make a 64u
      partition, and two doorway skins a 64u passage.
  MKI_WallHigh / MKI_Vault : the same skin for the upper storeys of a hall.
  MKI_Rail, MKI_PoolKerb : origin = midpoint of a cell edge at floor level, on the grid line.
  MKI_Pier, MKI_PierWarden, MKI_SerpentColumn : origin = grid vertex at floor level.
  MKI_Slab  : origin = cell centre; floor at z 0, body down to -48 (the ceiling of the storey
      below). Always rotation 0.
  MKI_Stair : origin = centre of the first of its 2 cells, ascends +Y; the first 128u are flat,
      then 16 steps (24 tread, 19 rise) climb 304u to the far edge of the second cell.
  MKI_DoorStone / MKI_DoorPlank : leaf for a doorway skin, origin = its socket 'door'.
  MKI_HistStele, MKI_SerpentGuardian : free-standing hall features, origin = floor centre.
Walls run from z -56 to 278 and piers to 268: the foot drops through the slab (no gap at a stair
well or sunk pool) and the head ends inside the slab above.

Design (Tsonac, the Stone-Sleepers: sky-blue Argonians who build in stone over old foundations and
keep a sleeping Hist in a ring of three carved steps): carving in the interior atlas (icarved) -
the Sleeping Hist roundel, glyph blocks (closed eye, coiled serpent, Hist leaf, egg, water,
Xanmeer, open hand, tree), root braid, egg clutch, serpent scales, the stele; the exterior atlas
(carved) for door frames and the warden pier, so a doorway reads the same from both sides.
Every piece is finished by kitlib.sculpt (worn arrises, cut joints, multiscale surface); module
planes where it meets a neighbour are listed as seams and stay flush.
"""
import math
from mathutils import Vector
from kitlib import (register, REGISTRY, C, H, MAS, PAV, TRIM, WOOD, MONO, PLAS, PAINT, SCAL)

ZB, ZT, ZP = -56, 278, 268  # wall foot, wall head, pier head
PITCH = 304
FACE = 32                  # room face of a wall skin
DW, DH, JW = 52, 172, 22   # doorway half-width, lintel soffit, jamb width (the exterior MK_WallDoor's)
LOW_GAP, UP_GAP = 78, 96   # wall treatments stop clear of the door frame: below / above the lintel
PIER_S = 41                # a pier stands on every wall end: its shaft (z 22..196) is 40 either side of the
                           # node, 8 proud of the face (cover for the walls' displacement), so bands stop at its side
ANCHORS = {}               # piece -> [{type, pos, facing(deg CCW from +Y) | None}]
SEAM_W = [(0, -H), (0, H), (1, 0), (2, ZB), (2, ZT), (2, 256)]    # wall skins: ends, back, foot, head
W_ = dict(top=WOOD, side=WOOD, bottom=WOOD)
O_ = dict(top=MONO, side=MONO, bottom=MONO)


def _cornice(b, x0, x1, y=FACE):
    """Stone cornice under the slab: a cyma profile springing from the face (one stone run)."""
    b.prism_x(x0, x1, [(0, 236), (y + 4, 236), (y + 8, 242), (y + 11, 250), (y + 12, 256), (0, 256)], [MAS] * 6)


def _ranges(full, gap):
    """x runs of a style's bands: the whole skin, or either side of a doorway's frame (gap), and
    always between the piers' sides (a band run into a pier's shaft pokes through it)."""
    r = [(-H, H)] if full else [(-H, -gap), (gap, H)]
    return [(max(a, -H + PIER_S), min(b, H - PIER_S)) for a, b in r]


# ---------------------------------------------------------------- wall styles
# One wall skin and three doorway skins per style. All share the outline (256 x 32, z -56..278),
# the plinth line, the cornice and the collision, so any style backs any other.
STYLES = {"carved": "", "plain": "Plain", "stucco": "Stucco", "timber": "Timber", "niche": "Niche"}
STYLE_DESC = {
    "carved": "glyph-banded: root-braid dado and a frieze of glyph blocks (closed eye, serpent, Hist leaf, "
              "egg, water, Xanmeer, hand, tree) on monolith courses, ashlar between",
    "plain": "bare dressed ashlar in 64u courses: plinth, string course, cornice",
    "stucco": "limewashed: lime plaster over the stone, painted dado and frieze (Hist leaves and eggs on a "
              "root cord between ochre fillets; fresh, faded or ghost), timber wall plate",
    "timber": "panelled: adzed plank wainscot with skirting and rail, posts, lime plaster above, timber plate",
    "niche": "ashlar with three offering niches under corbelled heads on a deep sill, egg-clutch frieze",
}
FRAMES = {"": "plain (monolithic jambs, one dressed lintel stone)",
          "_Carved": "carved (carved jambs, deep carved lintel, mask boss)",
          "_Corbel": "corbel (stepped corbel head over a carved tympanum)"}


def _treat(b, style, full):
    """Style treatment of a wall skin's face (the body is laid by the caller)."""
    # every band stops at the piers' sides: one run behind a pier pokes through its shaft once the
    # sculpt's noise moves both (only the plate beam and cornice, above the capitals, run full width)
    lo, up = _ranges(full, LOW_GAP), _ranges(full, UP_GAP)
    for x0, x1 in lo:                                          # plinth (every style)
        b.box(x0, x1, 0, FACE + 5, ZB, 24 if style != "timber" else 20)
    if style == "plain":
        for x0, x1 in lo:
            b.box(x0, x1, 0, FACE + 4, 118, 128)               # string course
    elif style == "carved":
        for x0, x1 in lo:
            b.box(x0, x1, 0, FACE + 2, 24, 100, **O_)          # dado course of monoliths
        for x0, x1 in lo:
            b.box(x0, x1, 0, FACE + 5, 100, 110, **O_)         # dado rail
        b.relief("+y", FACE + 2, -H, H, 52, 72, "roots")
        for x0, x1 in up:
            b.box(x0, x1, 0, FACE + 3, 192, 236, **O_)          # glyph frieze
        b.relief("+y", FACE + 3, -H, H, 194, 234, "glyphs")
    elif style == "stucco":
        for x0, x1 in lo:
            b.box(x0, x1, 0, FACE + 2, 24, 92, sides={"+y": PAINT})      # painted dado
        for x0, x1 in lo:
            b.box(x0, x1, 0, FACE + 4, 92, 100, sides={"+y": PLAS}, top=PLAS)
        for x0, x1 in up:
            b.box(x0, x1, 0, FACE + 2, 186, 222, sides={"+y": PAINT})    # painted frieze
    elif style == "timber":
        for x0, x1 in lo:
            _wainscot(b, x0, x1)
        posts = (-64, 64) if full else ()
        for xc in posts:
            b.beam(xc - 8, xc + 8, 0, FACE + 7, 24, 226)                # hewn post, from the skirting into the plate
    elif style == "niche":
        for x0, x1 in lo:
            b.box(x0, x1, 0, FACE + 8, 88, 98)                 # deep sill course
        if full:
            for xc in (-68, 0, 68):                             # clear of the piers at the ends
                _niche(b, xc)
        for x0, x1 in up:
            b.box(x0, x1, 0, FACE + 3, 198, 222, **O_)          # egg-clutch frieze
        b.relief("+y", FACE + 3, -H, H, 200, 220, "eggs")
    if style in ("stucco", "timber"):                          # timber wall plate under the cornice
        b.beam(-H, H, 0, FACE + 10, 220, 236, seam_ends=True)       # hewn plate, butt-jointed at the seams
    _cornice(b, -H, H)


def _wainscot(b, x0, x1):
    """Planed plank wainscot 20..124: boards 30-34 wide, each a little proud or back and with its own
    top, in a skirting and under a rail; 1.6u grooves between boards onto a dark backing board. The
    run stops against the piers' sides (x0, x1 from _ranges)."""
    b.box(x0, x1, 0, FACE + 2, 30, 118, **W_)                  # backing: the grooves show wood, not plaster
    x = x0; i = 0
    while x < x1 - .5:
        w = 30 + 4 * ((i * 7) % 3) / 2
        if x1 - (x + w) < 14:
            w = x1 - x
        d = (1.0, 0.0, 1.6, 0.6)[i % 4]
        b.beam(x + .8, x + w - .8, 0, FACE + 3 + d, 30, 118 - (i % 3) * 1.2, finish="planed")
        x += w; i += 1
    b.beam(x0, x1, 0, FACE + 9, 20, 32, finish="planed")       # skirting: posts die into it
    b.beam(x0, x1, 0, FACE + 5.5, 116, 128, finish="planed")   # rail: runs behind the posts


def _niche(b, xc):
    """Offering niche: 44 wide, 92 high, 20 deep, under a two-step corbelled head."""
    b.cutters.append(([(x, y, z) for x in (xc - 22, xc + 22) for y in (12, FACE + 9) for z in (98, 190)], MAS))
    b.cutters.append(([(x, y, z) for x in (xc - 15, xc + 15) for y in (12, FACE + 9) for z in (189, 202)], MAS))
    b.cutters.append(([(x, y, z) for x in (xc - 8, xc + 8) for y in (12, FACE + 9) for z in (201, 212)], MAS))
    b.box(xc - 30, xc + 30, 0, FACE + 4, 212, 220)              # lintel stone over the head


def _frame(b, frame):
    """The room side of the exterior doorway, ported from the exterior kit's wall(): monolithic jambs
    proud of the face, a threshold slab, and the head of the chosen frame."""
    for sx in (-1, 1):
        xa, xb = sorted((sx * DW, sx * (DW + JW)))
        b.box(xa, xb, 0, FACE + 8, 16, DH, **O_)                   # jamb stones
        b.box(xa - 3 * (sx < 0), xb + 3 * (sx > 0), 0, FACE + 10, ZB, 26)   # jamb bases
        sa, sb = sorted((sx * (DW - 6), sx * DW))
        b.box(sa, sb, 6, 12, 16, DH, top=MAS)                       # door stop (leaf closes on it)
    if frame == "_Carved":
        b.relief("+y", FACE + 8, -DW - JW, -DW, 26, DH, "jamb")
        b.relief("+y", FACE + 8, DW, DW + JW, 26, DH, "jamb", flip=True)
    if frame == "":
        b.box(-DW - JW - 14, DW + JW + 14, 0, FACE + 10, DH, 198, **O_)   # lintel: one dressed stone
    elif frame == "_Carved":
        b.box(-H + PIER_S, H - PIER_S, 0, FACE + 11, DH, 208, **O_)   # deep lintel, pier side to pier side
        b.relief("+y", FACE + 11, -H + PIER_S, H - PIER_S, DH, 208, "lintel")
        b.box(-22, 22, 0, FACE + 15, 208, 236, **O_)                  # mask boss
        b.relief("+y", FACE + 15, -22, 22, 208, 236, "boss")
    else:                                                          # stepped corbel head
        for k, (za, zb) in enumerate(((DH, 184), (184, 196), (196, 208), (208, 220))):
            hw = DW - 10 * (k + 1)
            for sx in (-1, 1):
                xa, xb = sorted((sx * hw, sx * (DW + JW)))
                b.box(xa, xb, 0, FACE + 8, za, zb, **O_)
        b.box(-DW - JW, DW + JW, 0, FACE + 8, 220, 236, **O_)          # capstone
        b.relief("+y", FACE, -42, 42, DH, 220, "tymp")                 # tympanum in the wall face
    b.box(-DW + 6, DW - 6, 6, 12, DH - 6, DH, top=MAS)               # head stop
    b.box(-DW, DW, 0, FACE + 8, ZB, 16, **O_)                        # threshold slab


def _body(b, x0, x1, z0, z1, plaster):
    """A run of the skin's body. A plastered one keeps its plaster between the piers' sides only:
    behind a pier it is bare stone, which the sculpt moves far less (plaster swells up to 5 units,
    enough to show through a pier's face)."""
    if not plaster:
        b.box(x0, x1, 0, FACE, z0, z1); return
    a0, a1 = max(x0, -H + PIER_S), min(x1, H - PIER_S)
    if x0 < a0:
        b.box(x0, a0 + 1, 0, FACE, z0, z1)
    b.box(a0, a1, 0, FACE, z0, z1, sides={"+y": PLAS})
    if a1 < x1:
        b.box(a1 - 1, x1, 0, FACE, z0, z1)


def _wall(style):
    def fn(b):
        _body(b, -H, H, ZB, ZT, style in ("stucco", "timber"))
        _treat(b, style, True)
        b.col_box(-H, H, 0, FACE, 0, ZT)
    return fn


def _wall_door(style, frame):
    def fn(b):
        pl = style in ("stucco", "timber")
        _body(b, -H, -DW, ZB, ZT, pl)
        _body(b, DW, H, ZB, ZT, pl)
        _body(b, -DW - 1, DW + 1, DH, ZT, pl)                      # overlaps the sides: no touching-only faces
        _treat(b, style, False)
        _frame(b, frame)
        b.col_box(-H, -DW, 0, FACE, 0, ZT)
        b.col_box(DW, H, 0, FACE, 0, ZT)
        b.col_box(-DW, DW, 0, FACE, DH, ZT)
    return fn


DOOR_SOCK = {"door": dict(pos=(-50, 12, 16), rot=0, piece="MKI_DoorStone",
                          desc="hinge line of the leaf (MKI_DoorStone, or MKI_DoorPlank); room face +Y")}
for _i, (_st, _suf) in enumerate(STYLES.items()):
    register("MKI_Wall" + _suf, _wall(_st),
             f"Inner wall skin 256 x 32, style '{_st}': {STYLE_DESC[_st]}. Face looks +Y; same position "
             "and rotation as the exterior wall it backs.", weather=dict(seed=31 + 10 * _i, seams=SEAM_W))
    ANCHORS["MKI_Wall" + _suf] = ([dict(type="niche", pos=[x, 14, 98], facing=0) for x in (-68, 0, 68)]
                                  if _st == "niche" else [dict(type="wall_hang", pos=[0, FACE + 2, 150], facing=0)])
    for _j, (_fr, _fd) in enumerate(FRAMES.items()):
        register("MKI_WallDoor" + _suf + _fr, _wall_door(_st, _fr),
                 f"Inner wall skin with the exterior's 104 x 172 doorway and 16u threshold, style '{_st}', "
                 f"frame {_fd} - the room side of the matching exterior MK_WallDoor{_fr}. Leaf on socket 'door'; "
                 "back to back, in any two styles, a 64u passage.",
                 weather=dict(seed=37 + 10 * _i + _j, seams=SEAM_W), sockets=DOOR_SOCK)
        ANCHORS["MKI_WallDoor" + _suf + _fr] = [dict(type="door", pos=[0, 17, 16], facing=0)]


# ---------------------------------------------------------------- door leaves
def door_stone(b):
    """Carved stone leaf facing the room: the exterior's 'door' panel (Argonians flanking a Hist tree
    in an X-band frame) cut into a 100 x 154 x 10 slab. Origin = hinge (socket 'door')."""
    b.box(0, 100, 0, 10, 0, 154, **O_)
    b.relief("+y", 10, 0, 100, 0, 154, "door")
    b.col_box(0, 100, 0, 10, 0, 154)


def _lash(b, xc, ya, yb, za, zb, turns=3, r=1.5):
    """Rope lashing: `turns` turns of rope wound round a batten section (y ya..yb, z za..zb) at x xc."""
    pts = []
    n = 40
    cy, cz, hy, hz = (ya + yb) / 2, (za + zb) / 2, (yb - ya) / 2 + r, (zb - za) / 2 + r
    for t in range(turns * n + 1):
        a = 2 * math.pi * t / n
        c, s = math.cos(a), math.sin(a)
        k = 6                                                     # superellipse: a rounded rectangle
        py = cy + hy * math.copysign(abs(c) ** (2 / k), c); pz = cz + hz * math.copysign(abs(s) ** (2 / k), s)
        pts.append((xc - 4 + 8 * t / (turns * n), py, pz))
    b.tube(pts, lambda t: r, WOOD, ulen=16, rope=.28, seg=.9)


def door_plank(b):
    """Plank leaf, the exterior MK_Door mirrored to face the room: lashed battens on the room side."""
    w, h = 100, 154
    xs = [0, 21, 40, 61, 80, 100]
    for i in range(5):
        b.beam(xs[i] + 1, xs[i + 1] - 1, 6, 12, 0, h - (i % 3) * 1.5, finish="planed")
    b.box(.6, w - .6, 7.5, 10.5, 0, h - 3, **W_)                    # tongue-and-groove core
    for z0 in (20, 116):
        b.beam(4, 96, 2, 8.5, z0, z0 + 14, finish="planed")          # back batten
        b.beam(3, 97, 9.5, 17, z0 - 1, z0 + 15)                      # room-side batten, hewn
        for xc in (10, 50, 90):
            _lash(b, xc, 12, 17, z0 - 1, z0 + 15)
    b.beam(84, 90, 14.5, 22, 66, 92)                                  # pull
    b.col_box(0, w, 2, 22, 0, h)


register("MKI_DoorStone", door_stone,
         "Carved stone leaf 100 x 154 x 10 for a doorway skin (the exterior's carved door seen from inside): "
         "Argonians flanking a Hist tree. Origin = hinge; place on the doorway's socket 'door'.",
         weather=dict(seed=21))
ANCHORS["MKI_DoorStone"] = []
register("MKI_DoorPlank", door_plank,
         "Plank leaf 100 x 154, the exterior MK_Door from inside: five planks, two battens rope-lashed at "
         "three points, a pull. Origin = hinge; place on the doorway's socket 'door'.",
         weather=dict(seed=22))
ANCHORS["MKI_DoorPlank"] = []


# ---------------------------------------------------------------- hall walls
def wall_high(b):
    b.box(-H, H, 0, FACE, ZB, ZT, sides={"+y": PLAS})
    b.box(-H, H, 0, FACE + 5, ZB, 12)                               # string course over the wall below
    b.box(-H, H, 0, FACE + 3, 12, 56, **O_)                          # glyph band
    b.relief("+y", FACE + 3, -H, H, 14, 54, "glyphs")
    b.box(-62, 62, 0, FACE + 4, 68, 192, **O_)                       # the Sleeping Hist roundel stone
    b.relief("+y", FACE + 4, -56, 56, 74, 186, "hist")
    b.box(-H, H, 0, FACE + 3, 198, 222, **O_)                        # egg-clutch frieze
    b.relief("+y", FACE + 3, -H, H, 200, 220, "eggs")
    _cornice(b, -H, H)
    b.col_box(-H, H, 0, FACE, 0, ZT)


register("MKI_WallHigh", wall_high,
         "Upper register of a hall wall (every storey of a hall above its first): string course, glyph band, "
         "the Sleeping Hist roundel (the tree with closed eye in its ring of three steps) between limewashed "
         "fields, egg-clutch frieze, cornice. Stacks on any wall style.",
         weather=dict(seed=94, seams=SEAM_W))
ANCHORS["MKI_WallHigh"] = [dict(type="wall_hang", pos=[-96, FACE + 2, 130], facing=0),
                           dict(type="wall_hang", pos=[96, FACE + 2, 130], facing=0)]

V0, VSTEP, VRISE, VN = 88, 14, 24, 7                          # corbel: 7 steps of 14 out, 24 up


def vault(b):
    b.box(-H, H, 0, FACE, ZB, ZT)
    b.box(-H, H, 0, FACE + 5, ZB, 12)
    b.box(-H, H, 0, FACE + 3, 12, 56, **O_)
    b.relief("+y", FACE + 3, -H, H, 14, 54, "glyphs")
    for i in range(VN):
        y1 = FACE + VSTEP * (i + 1)
        if i == 3:
            b.box(-H, H, 0, y1, V0 + VRISE * i, V0 + VRISE * (i + 1), **O_)
            b.relief("+y", y1, -H, H, V0 + VRISE * i + 4, V0 + VRISE * i + 20, "scales")
        else:
            b.box(-H, H, 0, y1, V0 + VRISE * i, V0 + VRISE * (i + 1))
    b.col_box(-H, H, 0, FACE, 0, ZT)
    yt = FACE + VSTEP * VN
    b.col_hull([(x, y, z) for x in (-H, H) for (y, z) in ((0, V0), (FACE, V0), (yt, 256), (0, 256))])


register("MKI_Vault", vault,
         "Corbelled vault course: the top register of a hall's long walls. Seven ashlar courses step 98u "
         "into the hall (the fourth a serpent-scale band), so two facing rows close a tall hall to a narrow "
         "stone sky.", weather=dict(seed=92, seams=SEAM_W))
ANCHORS["MKI_Vault"] = []


def rail(b):
    b.box(-114, H, -14, 14, 0, 10)                                  # base course
    b.box(-114, H, -9, 9, 10, 44, **O_)
    b.relief("+y", 9, -H, H, 17, 37, "roots")
    b.relief("-y", -9, -H, H, 17, 37, "roots")
    b.box(-114, H, -13, 13, 44, 54, **O_)                           # coping
    b.box(-142, -114, -16, 16, 0, 64)                               # post on the grid vertex at -X
    b.box(-145, -111, -19, 19, 64, 72, **O_)
    b.col_box(-142, H, -13, 13, 0, 54)


register("MKI_Rail", rail,
         "Gallery and stair-well parapet 54 high on a cell edge, centred on the grid line: root-braid "
         "carved both faces, coping, one post on the vertex at its -X end (a run of them posts every vertex).",
         weather=dict(seed=93, seams=[(0, H), (2, 0)]))
ANCHORS["MKI_Rail"] = []


def pool_kerb(b):
    b.box(-H, H, -18, 6, -6, 12, top=PAV)                           # kerb, coping over the pool (+Y)
    b.box(-H, H, 0, 6, -48, -6, **O_)                               # fascia down the pool wall
    b.relief("+y", 6, -H, H, -36, -16, "eggs")
    b.col_box(-H, H, -18, 6, -48, 12)


register("MKI_PoolKerb", pool_kerb,
         "Kerb round a sunk pool (a cell whose slab sits 48 low): on the cell edge, the pool on its +Y side; "
         "a coping 12 high and an egg-clutch fascia down the pool wall.",
         weather=dict(seed=95, seams=[(0, -H), (0, H), (2, -48)]))
ANCHORS["MKI_PoolKerb"] = []


# ---------------------------------------------------------------- piers and columns
def pier(b):
    b.box(-44, 44, -44, 44, ZB, 22)
    b.box(-40, 40, -40, 40, 21, 197)                                # 8 proud of a wall face: overlaps, no stacked faces
    b.box(-44, 44, -44, 44, 196, 246, **O_)                         # capital: a glyph block each face
    for f, pl in (("+y", 44), ("-y", -44)):
        b.relief(f, pl, -24, 24, 199, 243, "eye" if f == "+y" else "glyph")
    for f, pl in (("+x", 44), ("-x", -44)):
        b.relief(f, pl, -24, 24, 199, 243, "glyph" if f == "+x" else "eye")
    b.box(-48, 48, -48, 48, 246, 256)
    b.box(-40, 40, -40, 40, 256, ZP)
    b.col_box(-44, 44, -44, 44, 0, ZP)


PIER_SEAMS = [(2, ZB), (2, ZP)]
register("MKI_Pier", pier,
         "Pier 88 x 88: plinth, ashlar shaft, monolith capital with a glyph block (closed eye / Hist tree) "
         "on each face, abacus. On every grid vertex a wall touches; free-standing it is a hall column.",
         weather=dict(seed=33, seams=PIER_SEAMS))
ANCHORS["MKI_Pier"] = [dict(type="sconce", pos=[0, 42, 150], facing=0), dict(type="sconce", pos=[-42, 0, 150], facing=90),
                       dict(type="sconce", pos=[0, -42, 150], facing=180), dict(type="sconce", pos=[42, 0, 150], facing=270)]


def pier_warden(b):
    b.box(-48, 48, -48, 48, ZB, 22)
    b.box(-40, 40, -40, 40, 22, 246, **O_)                          # one monolith, a warden on two faces
    b.relief("+y", 40, -36, 36, 27, 243, "pier")
    b.relief("-y", -40, -36, 36, 27, 243, "pier")
    b.box(-50, 50, -50, 50, 246, 256)
    b.box(-40, 40, -40, 40, 256, ZP)
    b.col_box(-48, 48, -48, 48, 0, ZP)


register("MKI_PierWarden", pier_warden,
         "Hall pier: one monolith shaft with the standing Argonian warden (the exterior's carved pier) on "
         "two opposite faces. For the first storey of a hall's free columns.",
         weather=dict(seed=36, seams=PIER_SEAMS))
ANCHORS["MKI_PierWarden"] = []


def _head_path(base, fwd, up=24.0, reach=26.0, n=22):
    """The hood rises straight up from `base`, then the head bends to look along `fwd`."""
    x, y, z = base; fx, fy = fwd
    pts = []
    for k in range(1, n + 1):
        t = k / n
        if t <= .5:
            pts.append((x, y, z + up * t / .5))
        else:
            u = (t - .5) / .5
            ang = u * math.pi * .42                                  # the bend: up, then forward
            pts.append((x + fx * reach * math.sin(ang) * u ** .3, y + fy * reach * math.sin(ang) * u ** .3,
                        z + up + 9 * math.sin(math.pi * u * .9)))
    return pts


def _serpent(b, coil, rise, head, cbelly, fwd, r0=9.0):
    """A great serpent as one swept, scaled body: `coil` (tail first; belly towards cbelly(p)),
    `rise` (the rearing neck, its belly turning to face forward, `fwd`), then the head along `head`
    (see _head_path). The joined path is smoothed (no kink where the parts meet); the hood swells
    by arc length over the top of the neck, widest just under the skull, and the head ends in a
    rounded snout, belly down."""
    path = [Vector(p) for p in coil + rise + head]
    for _ in range(6):                                              # smooth the joins
        path = [path[0]] + [(path[i - 1] + 2 * path[i] + path[i + 1]) / 4 for i in range(1, len(path) - 1)] + [path[-1]]
    nc, nr = len(coil), len(rise)
    S = [0.0]
    for i in range(1, len(path)):
        S.append(S[-1] + (path[i] - path[i - 1]).length)
    sh, sl = S[nc + nr], S[-1]                                       # where the head starts; the end
    fwd = Vector(fwd).normalized()
    sm = lambda x: 0.0 if x <= 0 else 1.0 if x >= 1 else x * x * (3 - 2 * x)
    rad, flat, bel = [], [], []
    for i, p in enumerate(path):
        si = S[i]
        if i < nc:
            t = i / max(nc - 1, 1)
            r = max(1.0, r0 * min(1.0, .12 + t * 2.2))               # the tail tapers
        else:
            r = r0 * .93
        u = (si - (sh + .5 * (sl - sh))) / (.5 * (sl - sh))          # the skull and snout: last half of the head
        k = sm((u + .35) / .5)                                          # hand-over from neck to skull
        rs = r0 * (.62 + .12 * math.sin(math.pi * min(max(u, 0) / .4, 1))) * math.sqrt(max(0.0, 1 - max(u, 0) ** 3)) + .5
        r = r * (1 - k) + rs * k
        x = (si - (sh - 3.2 * r0)) / (3.2 * r0 + .45 * (sl - sh))      # hood: from 3.2 r0 down the neck
        hood = math.sin(math.pi * min(max(x, 0), 1) ** 1.6) if 0 < x < 1 else 0.0
        rad.append(r)
        fx, fy = 1.0 + 1.6 * hood, .9 - .48 * hood
        flat.append((fx * (1 - k) + 1.35 * k, fy * (1 - k) + .72 * k))
        down = Vector((0, 0, -1))
        if i < nc:
            bel.append(Vector(cbelly(p)))
        else:                                                           # belly: coil side -> down -> forward
            t = (si - S[nc]) / max(sh - S[nc], 1e-6)
            c0 = Vector(cbelly(path[nc - 1])).normalized()
            v = c0.lerp(down, sm(t * 3)) if t < 1 / 3 else down.lerp(fwd, sm(t * 3 - 1))
            v = v if v.length > .2 else down
            bel.append(v.lerp(down, sm((si - sh) / max(sl - sh, 1e-6) * 2.5 - 1.1)))
    b.tube([tuple(p) for p in path], rad, SCAL, flat=flat, belly=lambda i: bel[i], scales=.9)


def serpent_column(b):
    b.box(-46, 46, -46, 46, ZB, 20)                                 # plinth
    b.box(-36, 36, -36, 36, 20, 30)
    b.tube([(0, 0, 26), (0, 0, 238)], lambda t: 31 - 2.5 * t + 1.2 * math.sin(math.pi * t), MONO, ulen=256)   # entasis   # round shaft
    b.box(-44, 44, -44, 44, 236, 256, **O_)                         # capital and abacus
    b.box(-40, 40, -40, 40, 256, ZP)
    R = 37.0
    coil = []
    for i in range(141):                                            # 2.25 turns up the shaft
        a = 2 * math.pi * 2.25 * i / 140 - math.pi / 2
        coil.append((R * math.cos(a), R * math.sin(a), 36 + 146 * i / 140))
    a_end = 2 * math.pi * 2.25 - math.pi / 2
    rise = []
    for i in range(1, 17):                                         # leaves the shaft, rears out
        t = i / 16
        rr = R + 34 * t
        a = a_end + .45 * t
        rise.append((rr * math.cos(a), rr * math.sin(a), 182 + 30 * math.sin(t * math.pi / 2)))
    a = a_end + .45; ux, uy = math.cos(a), math.sin(a)
    head = _head_path(rise[-1], (ux, uy), up=16, reach=24)
    _serpent(b, coil, rise, head, lambda p: (-p[0], -p[1], 0), (ux, uy, 0))
    b.col_box(-46, 46, -46, 46, 0, ZP)


register("MKI_SerpentColumn", serpent_column,
         "Hall column: a round monolith shaft with a great serpent coiled 2.25 times up it, rearing out "
         "under the capital with its hood spread (scaled skin, banded belly plates). On a grid vertex of a "
         "hall, first storey; MKI_Pier stacks above.",
         weather=dict(seed=37, seams=PIER_SEAMS))
ANCHORS["MKI_SerpentColumn"] = []


def serpent_guardian(b):
    b.box(-54, 54, -54, 54, 0, 14)                                  # stepped plinth
    b.box(-44, 44, -44, 44, 14, 30)
    coil = []
    for i in range(201):                                            # coils heaped on the plinth
        t = i / 200
        a = 2 * math.pi * 2.2 * t + math.pi / 2
        rr = 33 - 17 * t
        coil.append((rr * math.cos(a), rr * math.sin(a), 41 + 18 * t * t))
    cx, cy, cz = coil[-1]
    rise = []
    for i in range(1, 31):                                         # rears up in a slow S
        t = i / 30
        rise.append((cx * (1 - t) + 7 * math.sin(t * math.pi), cy * (1 - t) - 10 * math.sin(t * math.pi * .5) * t,
                     cz + 112 * t))
    head = _head_path(rise[-1], (0, 1), up=24, reach=26)
    _serpent(b, coil, rise, head, lambda p: (0, 0, -1), (0, 1, 0), r0=12.0)
    b.col_box(-54, 54, -54, 54, 0, 30)
    b.col_box(-26, 26, -26, 26, 30, 216)


register("MKI_SerpentGuardian", serpent_guardian,
         "Hall statue: a great serpent coiled on a stepped plinth, rearing 2.1 m with its hood spread, facing "
         "+Y. In pairs flanking a hall door, a stele or the Hist roundel.",
         weather=dict(seed=38, seams=[(2, 0)]))
ANCHORS["MKI_SerpentGuardian"] = []


def hist_stele(b):
    b.box(-44, 44, -24, 24, 0, 20)                                  # base
    b.box(-30, 30, -10, 10, 20, 228, **O_)                          # stele, carved both faces
    b.relief("+y", 10, -30, 30, 24, 224, "stele")
    b.relief("-y", -10, -30, 30, 24, 224, "stele", flip=True)
    b.prism_x(-34, 34, [(-14, 228), (14, 228), (6, 244), (-6, 244)], [MONO] * 4, cap=MONO)   # capstone
    b.col_box(-44, 44, -24, 24, 0, 20)
    b.col_box(-30, 30, -10, 10, 20, 244)


register("MKI_HistStele", hist_stele,
         "Free-standing glyph stele 60 x 20 x 244 on a base: the Hist tree with closed eye over four glyph "
         "blocks (leaf, egg, serpent, hand), roots at its foot, carved on both faces. Hall feature; in "
         "pairs beside a seat or the pool.",
         weather=dict(seed=39, seams=[(2, 0)]))
ANCHORS["MKI_HistStele"] = []


# ---------------------------------------------------------------- slab and stair
def slab(b):
    b.box(-H, H, -H, H, -30, 0, top=PAV, side=MAS, bottom=PLAS)
    for s in (-1, 1):                                               # monolith girders on the grid lines
        b.box(-H, H, min(s * 112, s * H), max(s * 112, s * H), -48, -30, **O_)
        b.box(min(s * 112, s * H), max(s * 112, s * H), -H, H, -48, -30, **O_)
    for xc in (-66, -22, 22, 66):                                   # adzed joists
        b.beam(xc - 9, xc + 9, -120, 120, -46, -26, sag=.8)        # ends buried 8 u in the girders         # hewn joist, a little sag
    b.col_box(-H, H, -H, H, -48, 0)


register("MKI_Slab", slab,
         "Floor AND ceiling slab 256 x 256 x 48. Top: flagged floor in the exterior's paving bond. "
         "Underside: monolith girders on the grid lines, four adzed joists, limewash between. Always rot 0.",
         weather=dict(seed=34, seams=[(0, -H), (0, H), (1, -H), (1, H)]))
ANCHORS["MKI_Slab"] = [dict(type="ceiling_hang", pos=[0, 0, -48], facing=None),
                       dict(type="floor_centre", pos=[0, 0, 0], facing=None)]

STEPS, TREAD, RISE = 16, 24, 19


def stair(b):
    top = STEPS * TREAD
    for i in range(STEPS):
        y0 = i * TREAD
        b.box(-H, H, y0, top, -8 if i == 0 else i * RISE - 6, (i + 1) * RISE - 4)
        b.box(-H, H, y0 - 2, top, (i + 1) * RISE - 4, (i + 1) * RISE, top=PAV, side=MAS)   # tread slab, nosing
    b.col_hull([(x, y, z) for x in (-H, H) for (y, z) in ((-6, -8), (-6, 0), (top, PITCH), (top, -8))])


register("MKI_Stair", stair,
         "Flight of 16 steps (24 tread, 19 rise) climbing one storey (304) inside 2 cells; the first 128u "
         "stay flat for the approach. Origin = centre of the first cell, ascends +Y. The compiler opens a "
         "two-cell well above it (rails round the well), so the climb has full headroom.",
         weather=dict(seed=35, seams=[(0, -H), (0, H), (2, -8)]))
ANCHORS["MKI_Stair"] = []

for _n, _a in ANCHORS.items():
    REGISTRY[_n]["anchors"] = _a
