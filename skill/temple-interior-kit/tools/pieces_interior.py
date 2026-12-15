"""The 6 pieces of the temple-city INTERIOR kit. Importing this module registers them.

Grid: 256u cells, storey pitch 304u (256 clear + 48 slab) - the same pitch as the exterior kit
(MK_Wall 256 + MK_Roof 48), so an interior has exactly the exterior's inside dimensions.

Conventions (Z up, units = Skyrim units):
  MKI_Wall / MKI_WallDoor / MKI_Door : origin = midpoint of the cell edge at floor level. The piece
      is the INNER SKIN of that edge: body y 0..32, carved face looks +Y into the room. It has the
      same position and rotation as the exterior MK_Wall it backs. Back to back (rot +180 on the
      same point) two of them make a 64u partition.
  MKI_Pier  : origin = grid vertex at floor level. Stands at every vertex a wall touches (hides
      the bay seams and the notch at convex corners); alone it is a hall column.
  MKI_Slab  : origin = cell centre, top face (the floor) at z 0, body down to -48. The same piece
      is the ceiling of the storey below (stone girders on the grid lines, joists along Y, bronze
      boss in the middle). Always rotation 0 so joists and floor inlay line up.
  MKI_Stair : origin = centre of the first of its 2 cells, ascends +Y. The first 128u are left
      flat (approach from the front or either side), then 16 steps (24 tread, 19 rise) climb 304u
      to the far edge of the second cell.
Walls and piers run from z -56 to 300: the foot (a 4u-proud plinth) drops through the slab so a
sunk pool or a stairwell never shows a gap, and the head runs up behind the slab to the next
storey's plinth.
"""
from kitlib import register, REGISTRY, C, H, STONE, FLOOR, FRIEZE, RELIEF, CEIL, WOOD, PAINT, METAL

ZB, ZT = -56, 300          # wall / pier extent
PITCH = 304
DW, DH = 48, 168           # doorway half-width and height (96 x 168, as the exterior MK_WallDoor)
ANCHORS = {}               # piece -> [{type, pos, facing(deg CCW from +Y) | None}]


def _lower(b, x0, x1):
    b.box(x0, x1, 0, 36, ZB, 22)                              # plinth
    b.box(x0, x1, 0, 32, 22, 96, sides={"+y": PAINT})         # painted dado
    b.box(x0, x1, 0, 35, 96, 106)                             # dado rail


def _upper(b, x0, x1):
    b.box(x0, x1, 0, 35, 206, 214)                            # frieze rail
    b.box(x0, x1, 0, 32, 214, 246, sides={"+y": FRIEZE})      # glyph frieze
    b.box(x0, x1, 0, 40, 246, 256)                            # cornice under the slab
    x = -H + 16                                               # corbel blocks under the cornice
    while x < H:
        if x0 <= x - 8 and x + 8 <= x1:
            b.box(x - 8, x + 8, 0, 37, 236, 246)
        x += 32


def wall(b):
    b.box(-H, H, 0, 28, ZB, ZT)
    _lower(b, -H, H); _upper(b, -H, H)
    # carved panel in a raised stone frame
    for (x0, x1, z0, z1) in ((-54, -45, 106, 206), (45, 54, 106, 206), (-54, 54, 106, 113), (-54, 54, 199, 206)):
        b.box(x0, x1, 0, 35, z0, z1)
    for (x0, x1, z0, z1) in ((-45, -42, 113, 199), (42, 45, 113, 199), (-45, 45, 113, 116), (-45, 45, 196, 199)):
        b.box(x0, x1, 0, 33.5, z0, z1, side=METAL, top=METAL, bottom=METAL)   # gilt fillet round the panel
    b.box(-42, 42, 0, 31, 116, 196, sides={"+y": RELIEF})
    b.col_box(-H, H, 0, 32, 0, ZT)


register("MKI_Wall", wall,
         "Inner wall skin 256 x 32: plinth, painted dado, rail, carved sun-serpent panel in a stone "
         "frame, glyph frieze, cornice. Face looks +Y; same position and rotation as the exterior wall.",
         weather=dict(chips=.6, chip_r=(3, 7), chip_zmin=24, chip_zmax=250, cracks=0, joints=False, seed=31))
ANCHORS["MKI_Wall"] = [dict(type="wall_hang", pos=[0, 36, 156], facing=0)]


def wall_door(b):
    for x0, x1 in ((-H, -62), (62, H)):
        b.box(x0, x1, 0, 28, ZB, ZT)
        _lower(b, x0, x1)
    b.box(-62, 62, 0, 28, DH, ZT)
    _upper(b, -H, H)
    b.box(-64, -DW, 0, 38, ZB, DH)                            # jambs
    b.box(DW, 64, 0, 38, ZB, DH)
    b.box(-74, 74, 0, 40, DH, 206, sides={"+y": FRIEZE})      # carved lintel
    for s in (-1, 1):                                         # corbelled (stepped) door head
        b.box(min(s * DW, s * 36), max(s * DW, s * 36), 0, 38, 144, DH)
        b.box(min(s * DW, s * 24), max(s * DW, s * 24), 0, 38, 156, DH)
    b.box(-DW, DW, 0, 32, ZB, 3)                              # threshold
    b.col_box(-H, -DW, 0, 32, 0, ZT)
    b.col_box(DW, H, 0, 32, 0, ZT)
    b.col_box(-DW, DW, 0, 32, DH, ZT)


register("MKI_WallDoor", wall_door,
         "Inner wall skin with a 96 x 168 doorway (jambs, carved lintel, threshold). Alone on the "
         "perimeter it frames a load door (add MKI_Door); back to back it is a 64u-deep passage.",
         weather=dict(chips=.6, chip_r=(3, 7), chip_zmin=24, chip_zmax=250, cracks=0, joints=False, seed=32))
ANCHORS["MKI_WallDoor"] = [dict(type="door", pos=[0, 11, 0], facing=0)]


def pier(b):
    b.box(-44, 44, -44, 44, ZB, 22)
    b.box(-36, 36, -36, 36, 22, 196)
    b.box(-38, 38, -38, 38, 96, 106, side=METAL)              # bronze band at dado-rail height
    b.box(-44, 44, -44, 44, 196, 246, side=FRIEZE)            # carved capital
    b.box(-48, 48, -48, 48, 246, 256)
    b.box(-40, 40, -40, 40, 256, ZT)
    b.col_box(-44, 44, -44, 44, 0, ZT)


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
