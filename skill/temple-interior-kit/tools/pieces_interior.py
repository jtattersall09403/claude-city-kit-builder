"""The pieces of the temple-city INTERIOR kit. Importing this module registers them.

Grid: 256u cells, storey pitch 304u (256 clear + 48 slab) - the same pitch as the exterior kit
(MK_Wall 256 + MK_Roof 48), so an interior has exactly the exterior's inside dimensions.

Conventions (Z up, units = Skyrim units):
  MKI_Wall* / MKI_WallDoor* / MKI_Door : origin = midpoint of the cell edge at floor level. The
      piece is the INNER SKIN of that edge: body y 0..32, face looks +Y into the room. It has the
      same position and rotation as the exterior MK_Wall it backs. Back to back (rot +180 on the
      same point) two of them make a 64u partition. One pair per wall style (STYLES).
  MKI_WallHigh / MKI_Vault : the same skin for the upper storeys of a hall (no floor between).
  MKI_Rail  : origin = midpoint of a cell edge at floor level, centred on the grid line.
  MKI_Pier  : origin = grid vertex at floor level. Stands at every vertex a wall touches (hides
      the bay seams and the notch at convex corners); alone it is a hall column.
  MKI_Slab  : origin = cell centre, top face (the floor) at z 0, body down to -48. The same piece
      is the ceiling of the storey below (stone girders on the grid lines, joists along Y, bronze
      boss in the middle). Always rotation 0 so joists and floor inlay line up.
  MKI_Stair : origin = centre of the first of its 2 cells, ascends +Y. The first 128u are left
      flat (approach from the front or either side), then 16 steps (24 tread, 19 rise) climb 304u
      to the far edge of the second cell.
Walls run from z -56 to 278 and piers to 268: the foot (a 4u-proud plinth) drops through the slab
so a sunk pool or a stairwell never shows a gap, and the head ends inside the slab above - high
enough to close the room, low enough to stay under the top steps of a flight that lands over it.
"""
from kitlib import register, REGISTRY, C, H, STONE, FLOOR, FRIEZE, RELIEF, CEIL, WOOD, PAINT, METAL

ZB, ZT, ZP = -56, 278, 268  # wall foot, wall head, pier head
PITCH = 304
DW, DH = 48, 168           # doorway half-width and height (96 x 168, as the exterior MK_WallDoor)
ANCHORS = {}               # piece -> [{type, pos, facing(deg CCW from +Y) | None}]


# ---------------------------------------------------------------- wall styles
# One wall skin and one doorway skin per style. All share the outline (256 x 32, z -56..300), the
# plinth line and the collision, so any style backs any other and meets the same pier and slab.
STYLES = {"carved": "", "plain": "Plain", "stucco": "Stucco", "timber": "Timber", "niche": "Niche"}
STYLE_DESC = {
    "carved": "painted dado, rail, carved sun-serpent panel in a gilt-edged stone frame, glyph frieze, corbelled cornice",
    "plain": "bare dressed ashlar: plinth, one string course, square cornice",
    "stucco": "painted dado, pale stucco field between timber battens, painted band under a timber wall plate",
    "timber": "plank wainscot to head height between timber posts, bare stone above, timber wall plate",
    "niche": "stone dado, three stucco-backed niches with sills in a bronze-edged frame, glyph frieze",
}
W_ = dict(top=WOOD, side=WOOD, bottom=WOOD)
M_ = dict(top=METAL, side=METAL, bottom=METAL)


def _lower(b, x0, x1, style="carved"):
    b.box(x0, x1, 0, 36, ZB, 22)                              # plinth (every style: the foot is shared)
    if style in ("carved", "stucco"):
        b.box(x0, x1, 0, 32, 22, 96, sides={"+y": PAINT})     # painted dado
        if style == "carved":
            b.box(x0, x1, 0, 35, 96, 106)                     # dado rail
        else:
            b.box(x0, x1, 0, 34.5, 96, 105, **W_)
    elif style == "niche":
        b.box(x0, x1, 0, 31, 22, 90)                          # stone dado
        b.box(x0, x1, 0, 37, 90, 100)                         # deep sill course
    elif style == "timber":
        x = x0                                                # plank wainscot, boards alternately proud
        i = 0
        while x < x1 - .5:
            w = min(32, x1 - x)
            if x1 - (x + w) < 8:                              # no sliver board at the end of a flank
                w = x1 - x
            b.box(x + 1, x + w - 1, 0, 32.5 if i % 2 else 31, 21, 152, **W_)
            x += w; i += 1
        b.box(x0, x1, 0, 35, 150, 160, **W_)                  # wainscot rail
        b.box(x0, x1, 0, 34, 20, 33, **W_)                    # skirting
    elif style == "plain":
        b.box(x0, x1, 0, 33, 118, 130)                        # string course


def _upper(b, x0, x1, style="carved"):
    if style in ("carved", "niche"):
        b.box(x0, x1, 0, 35, 206, 214)                        # frieze rail
        b.box(x0, x1, 0, 32, 214, 246, sides={"+y": FRIEZE})  # glyph frieze
        b.box(x0, x1, 0, 40, 246, 256)                        # cornice under the slab
        x = -H + 16                                           # corbel blocks under the cornice
        while x < H:
            if x0 <= x - 8 and x + 8 <= x1:
                b.box(x - 8, x + 8, 0, 37, 236, 246)
            x += 32
    elif style == "stucco":
        b.box(x0, x1, 0, 34, 204, 210, **W_)
        b.box(x0, x1, 0, 32, 210, 238, sides={"+y": PAINT})   # painted band
        b.box(x0, x1, 0, 39, 238, 256, **W_)                  # timber wall plate
    elif style == "timber":
        b.box(x0, x1, 0, 39, 236, 256, **W_)                  # timber wall plate
        x = -H + 32                                           # beam ends under it
        while x < H:
            if x0 <= x - 9 and x + 9 <= x1:
                b.box(x - 9, x + 9, 0, 43, 220, 239, **W_)
            x += 64
    elif style == "plain":
        b.box(x0, x1, 0, 37, 240, 256)                        # square cornice


def _field(b, x0, x1, style, full):
    """What stands between the lower and the upper band. full: a whole bay (not a door flank)."""
    if style == "carved" and full:                            # carved panel in a raised stone frame
        for (a0, a1, z0, z1) in ((-54, -45, 106, 206), (45, 54, 106, 206), (-54, 54, 106, 113), (-54, 54, 199, 206)):
            b.box(a0, a1, 0, 35, z0, z1)
        for (a0, a1, z0, z1) in ((-45, -42, 113, 199), (42, 45, 113, 199), (-45, 45, 113, 116), (-45, 45, 196, 199)):
            b.box(a0, a1, 0, 33.5, z0, z1, **M_)              # gilt fillet round the panel
        b.box(-42, 42, 0, 31, 116, 196, sides={"+y": RELIEF})
    elif style == "stucco":
        b.box(x0, x1, 0, 30, 105, 204, sides={"+y": CEIL})    # stucco field
        xs = [-64, 0, 64] if full else [(x0 + x1) / 2]
        for xc in xs:                                         # timber battens
            b.box(xc - 5, xc + 5, 0, 33, 101, 207, **W_)
    elif style == "timber":
        xs = [-96, -32, 32, 96] if full else [x0 + 14 if x0 < 0 else x1 - 14]
        for xc in xs:                                         # posts up to the wall plate
            b.box(xc - 8, xc + 8, 0, 36.5, 19, 241, **W_)
    elif style == "plain" and full:
        for xc in (-64, 64):                                  # two shallow buttress strips
            b.box(xc - 14, xc + 14, 0, 31, 22, 240)


def _wall(style):
    def fn(b):
        if style == "niche":                                  # body left open behind the three niches
            b.box(-H, H, 0, 28, ZB, 104); b.box(-H, H, 0, 28, 192, ZT)
            for a0, a1 in ((-H, -104), (-56, -24), (24, 56), (104, H)):
                b.box(a0, a1, 0, 28, 104, 192)
            for xc in (-80, 0, 80):
                b.box(xc - 24, xc + 24, 0, 8, 104, 192, sides={"+y": CEIL})     # niche back
                b.box(xc - 28, xc + 28, 0, 34, 192, 200)                       # head
                b.box(xc - 24, xc - 21, 8, 30, 104, 192, **M_)                 # bronze reveals
                b.box(xc + 21, xc + 24, 8, 30, 104, 192, **M_)
            b.box(-112, 112, 0, 34, 100, 104)
        else:
            b.box(-H, H, 0, 28, ZB, ZT)
        _lower(b, -H, H, style); _upper(b, -H, H, style); _field(b, -H, H, style, True)
        b.col_box(-H, H, 0, 32, 0, ZT)
    return fn


def _wall_door(style):
    def fn(b):
        for x0, x1 in ((-H, -62), (62, H)):
            b.box(x0, x1, 0, 28, ZB, ZT)
            _lower(b, x0, x1, style); _field(b, x0, x1, style, False)
        b.box(-62, 62, 0, 28, DH, ZT)
        _upper(b, -H, H, style)
        jm = W_ if style in ("timber", "stucco") else {}
        b.box(-64, -DW, 0, 38, ZB, DH, **jm)                  # jambs
        b.box(DW, 64, 0, 38, ZB, DH, **jm)
        if style in ("carved", "niche"):
            b.box(-74, 74, 0, 40, DH, 206, sides={"+y": FRIEZE})  # carved lintel
        elif style == "plain":
            b.box(-74, 74, 0, 40, DH, 200)                    # plain stone lintel
        else:
            b.box(-78, 78, 0, 41, DH - 1, 196, **W_)          # timber lintel
        for s in (-1, 1):                                     # corbelled (stepped) door head
            b.box(min(s * DW, s * 36), max(s * DW, s * 36), 0, 38, 144, DH, **jm)
            b.box(min(s * DW, s * 24), max(s * DW, s * 24), 0, 38, 156, DH, **jm)
        b.box(-DW, DW, 0, 32, ZB, 3)                          # threshold
        b.col_box(-H, -DW, 0, 32, 0, ZT)
        b.col_box(DW, H, 0, 32, 0, ZT)
        b.col_box(-DW, DW, 0, 32, DH, ZT)
    return fn


for _i, (_st, _suf) in enumerate(STYLES.items()):
    _wz = dict(chips=.6, chip_r=(3, 7), chip_zmin=24, chip_zmax=250, cracks=0, joints=False)
    register("MKI_Wall" + _suf, _wall(_st),
             f"Inner wall skin 256 x 32, style '{_st}': {STYLE_DESC[_st]}. Face looks +Y; same position "
             "and rotation as the exterior wall it backs.", weather=dict(_wz, seed=31 + 10 * _i))
    ANCHORS["MKI_Wall" + _suf] = ([dict(type="niche", pos=[x, 20, 104], facing=0) for x in (-80, 0, 80)]
                                  if _st == "niche" else [dict(type="wall_hang", pos=[0, 36, 156], facing=0)])
    register("MKI_WallDoor" + _suf, _wall_door(_st),
             f"Inner wall skin with a 96 x 168 doorway, style '{_st}'. Alone on the perimeter it frames a "
             "load door (add MKI_Door); back to back, in any two styles, it is a 64u-deep passage.",
             weather=dict(_wz, seed=37 + 10 * _i))
    ANCHORS["MKI_WallDoor" + _suf] = [dict(type="door", pos=[0, 11, 0], facing=0)]


# ---------------------------------------------------------------- hall pieces
def wall_high(b):
    b.box(-H, H, 0, 28, ZB, 60); b.box(-H, H, 0, 28, 190, ZT)
    b.box(-H, -30, 0, 28, 60, 190); b.box(30, H, 0, 28, 60, 190)
    b.box(-H, H, 0, 36, ZB, 14)                               # string course over the wall below
    b.box(-H, H, 0, 32, 14, 46, sides={"+y": FRIEZE})         # glyph band
    b.box(-30, 30, 0, 8, 60, 190, sides={"+y": METAL})        # lamp niche with a gilt back
    for a0, a1, z0, z1 in ((-40, -30, 52, 198), (30, 40, 52, 198), (-40, 40, 52, 60), (-40, 40, 190, 198)):
        b.box(a0, a1, 0, 36, z0, z1)
    for s in (-1, 1):                                         # painted fields either side
        b.box(min(s * 52, s * 116), max(s * 52, s * 116), 0, 30.5, 60, 190, sides={"+y": PAINT})
    _upper(b, -H, H)
    b.col_box(-H, H, 0, 32, 0, ZT)


register("MKI_WallHigh", wall_high,
         "Upper register of a hall wall (every storey of a hall above its first): string course, glyph "
         "band, lamp niche with a gilt back between painted fields, frieze and cornice. Stacks on any "
         "wall style.", weather=dict(chips=.6, chip_r=(3, 7), chip_zmin=24, chip_zmax=250, cracks=0, joints=False, seed=94))
ANCHORS["MKI_WallHigh"] = [dict(type="niche_light", pos=[0, 22, 110], facing=0)]

V0, VSTEP, VRISE, VN = 88, 14, 24, 7                          # corbel: 7 steps of 14 out, 24 up


def vault(b):
    b.box(-H, H, 0, 28, ZB, ZT)
    b.box(-H, H, 0, 36, ZB, 14)
    b.box(-H, H, 0, 32, 14, 46, sides={"+y": FRIEZE})
    b.box(-H, H, 0, 30.5, 46, V0, sides={"+y": PAINT})
    for i in range(VN):
        y1 = 32 + VSTEP * (i + 1)
        b.box(-H, H, 0, y1, V0 + VRISE * i, V0 + VRISE * (i + 1), sides={"+y": FRIEZE} if i == 3 else None)
    b.col_box(-H, H, 0, 32, 0, ZT)
    yt = 32 + VSTEP * VN
    b.col_hull([(x, y, z) for x in (-H, H) for (y, z) in ((0, V0), (32, V0), (yt, 256), (0, 256))])


register("MKI_Vault", vault,
         "Corbelled vault course: the top register of a hall's long walls. Seven courses step 98u into "
         "the hall under the ceiling, so two facing rows close a tall hall to a narrow stone sky.",
         weather=dict(chips=.5, chip_r=(3, 7), chip_zmin=24, chip_zmax=250, cracks=0, joints=False, seed=92))
ANCHORS["MKI_Vault"] = []


def rail(b):
    b.box(-114, H, -14, 14, 0, 10)                            # base course
    b.box(-114, H, -9, 9, 10, 44, sides={"+y": FRIEZE, "-y": FRIEZE})
    b.box(-114, H, -13, 13, 44, 54)                           # coping
    b.box(-142, -114, -15, 15, -4, 62)                        # post on the grid vertex at -X
    b.box(-144, -112, -17, 17, 62, 68, **M_)
    b.col_box(-142, H, -13, 13, 0, 54)


register("MKI_Rail", rail,
         "Gallery parapet 54 high on a cell edge, centred on the grid line, with one post on the vertex "
         "at its -X end (a run of them posts every vertex). Where an upper room overlooks a hall.",
         weather=dict(chips=.4, chip_r=(3, 6), chip_zmin=4, cracks=0, joints=False, seed=93))
ANCHORS["MKI_Rail"] = []


def pier(b):
    b.box(-44, 44, -44, 44, ZB, 22)
    b.box(-36, 36, -36, 36, 22, 196)
    b.box(-38, 38, -38, 38, 96, 106, side=METAL)              # bronze band at dado-rail height
    b.box(-44, 44, -44, 44, 196, 246, side=FRIEZE)            # carved capital
    b.box(-48, 48, -48, 48, 246, 256)
    b.box(-40, 40, -40, 40, 256, ZP)
    b.col_box(-44, 44, -44, 44, 0, ZP)


register("MKI_Pier", pier,
         "Pier 88 x 88: plinth, shaft with a bronze band, glyph capital, abacus. On every grid vertex "
         "a wall touches (pilaster, corner post, partition end); free-standing it is a hall column.",
         weather=dict(chips=.7, chip_r=(3, 7), chip_zmin=24, chip_zmax=250, cracks=0, joints=False, seed=33))
ANCHORS["MKI_Pier"] = [dict(type="sconce", pos=[0, 38, 150], facing=0),
                       dict(type="sconce", pos=[-38, 0, 150], facing=90),
                       dict(type="sconce", pos=[0, -38, 150], facing=180),
                       dict(type="sconce", pos=[38, 0, 150], facing=270)]


def slab(b):
    b.box(-H, H, -H, H, -30, 0, top=FLOOR, side=FRIEZE, bottom=CEIL)
    for s in (-1, 1):                                         # stone girders on the grid lines
        b.box(-H, H, min(s * 116, s * H), max(s * 116, s * H), -48, -30)
        b.box(min(s * 116, s * H), max(s * 116, s * H), -H, H, -48, -30)
    for xc in (-72, -24, 24, 72):                             # joists
        b.box(xc - 10, xc + 10, -117, 117, -45, -29, top=WOOD, side=WOOD, bottom=WOOD)
    b.box(-11, 11, -11, 11, -50, -29, side=METAL, bottom=METAL)   # lamp boss
    b.col_box(-H, H, -H, H, -48, 0)


register("MKI_Slab", slab,
         "Floor AND ceiling slab 256 x 256 x 48. Top: inlaid flag floor (border on the cell edge, "
         "medallion in the centre). Underside: stone girders, four joists, stucco, bronze lamp boss. "
         "Edge: glyph band (shows at stairwells and sunk pools). Always rotation 0.",
         weather=dict(chips=.4, chip_r=(3, 6), chip_zmin=-48, chip_zmax=-34, cracks=0, joints=False, seed=34))
ANCHORS["MKI_Slab"] = [dict(type="ceiling_hang", pos=[0, 0, -50], facing=None),
                       dict(type="floor_centre", pos=[0, 0, 0], facing=None)]

STEPS, TREAD, RISE = 16, 24, 19


def stair(b):
    top = STEPS * TREAD
    for i in range(STEPS):
        y0 = i * TREAD
        b.box(-H, H, y0, top, -8 if i == 0 else i * RISE, (i + 1) * RISE - 3)
        b.box(-H, H, y0 - 2, top, (i + 1) * RISE - 3, (i + 1) * RISE)
    b.col_hull([(x, y, z) for x in (-H, H) for (y, z) in ((-6, -8), (-6, 0), (top, PITCH), (top, -8))])


register("MKI_Stair", stair,
         "Flight of 16 steps (24 tread, 19 rise) climbing one storey (304) inside 2 cells; the first "
         "128u stay flat for the approach. Origin = centre of the first cell, ascends +Y.",
         weather=dict(chips=.5, chip_r=(3, 7), chip_zmin=6, cracks=0, joints=False, seed=35))
ANCHORS["MKI_Stair"] = []


def door(b):
    b.box(-47, 47, 7, 15, .5, DH - 1, top=WOOD, side=WOOD, bottom=WOOD)
    for z0 in (26, 124):
        b.box(-47.5, 47.5, 5.5, 16.5, z0, z0 + 14, top=METAL, side=METAL, bottom=METAL)
    b.box(26, 38, 4, 18, 78, 92, top=METAL, side=METAL, bottom=METAL)
    b.col_box(-47, 47, 7, 15, 0, DH)


register("MKI_Door", door,
         "Door leaf for the 96 x 168 doorway: dark planks, two bronze straps, pull. Same position and "
         "rotation as its MKI_WallDoor. Stand-in for the DOOR record (load door or room door).",
         weather=dict(chips=0, cracks=0, joints=False, seed=36))
ANCHORS["MKI_Door"] = []

for _n, _a in ANCHORS.items():
    REGISTRY[_n]["anchors"] = _a
