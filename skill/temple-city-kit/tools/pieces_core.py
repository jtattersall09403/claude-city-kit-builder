"""The 8 core pieces of the temple-city kit. Import registers them.

Conventions: origin bottom-centre of a 256 cell, Z up. Walls: outer face on y=0 facing -Y.
Each piece declares render geometry, collision hulls (b.col_box / b.col_hull) and a weathering
spec (see kitlib.register). To add a piece for a new scene, copy this pattern into a new module
(e.g. scenes/<scene>/pieces_extra.py) and pass it to build_kit.py with --pieces.
"""
import math
from kitlib import (register, C, H, MAS, PAV, TRIM, ACC, ROOF, WOOD, MONO, CARV)


def platform_block(b):
    b.box(-H, H, -H, H, 0, C, top=PAV)
    m = 7
    b.box(-H - m, H + m, -H - m, H + m, C - 34, C - 6, top=MAS, side=TRIM, bottom=MAS)
    b.col_box(-H, H, -H, H, 0, C)


register("MK_Platform", platform_block,
         "Ashlar cube 256^3, paved top, cap moulding 6u below the top (buried where blocks abut, "
         "a cornice where tiers step back). Terraces, plaza, pyramid tiers, plinths, stair fill; "
         "scaled 0.375 = gate posts/lintels.",
         weather=dict(chips=1.8, chip_r=(10, 26), chip_zmin=60, cracks=3, crack_mats=(MAS,),
                      seed=11),
         cull={"T": (2, 1, C), "N": (1, 1, H), "E": (0, 1, H), "S": (1, -1, -H), "W": (0, -1, -H)})


def stair(b):
    steps = 16
    s = C / steps
    for i in range(steps):
        y0 = -H + i * s
        b.box(-H, H, y0, H, i * s, (i + 1) * s - 3, top=MAS, side=MAS)
        b.box(-H, H, y0 - 3, H, (i + 1) * s - 3, (i + 1) * s, top=PAV, side=MAS)
    # collision: one smooth ramp along the step nosings (players don't stutter on steps)
    b.col_hull([(x, y, z) for x in (-H, H) for (y, z) in ((-H - 3, 0), (-H - 3, s), (H, C), (H, 0))])


register("MK_Stair", stair,
         "16-step flight rising 256 over 256 run, ascends +Y, 3u nosings. Side by side for wide flights.",
         weather=dict(chips=2.4, chip_r=(5, 12), chip_zmin=10, cracks=6, crack_mats=(PAV, MAS), seed=12))


def stair_cheek(b):
    w = 20
    b.prism_x(-w, w, [(-H, 0), (H, 0), (H, C + 24), (-H, 24)], [MAS, MAS, MAS, MAS])
    b.prism_x(-24, 24, [(-H, 20), (H, C + 20), (H, C + 40), (-H, 40)], [MAS, MAS, PAV, MAS])
    b.col_hull([(x, y, z) for x in (-24, 24) for (y, z) in ((-H, 0), (H, 0), (H, C + 40), (-H, 40))])


register("MK_StairCheek", stair_cheek,
         "Sloped balustrade (alfarda) 40u wide + 48u capstone; place at +/-(half stair width + 20).",
         weather=dict(chips=2.0, chip_r=(6, 14), chip_zmin=24, cracks=3, seed=13))


def wall(b, door=False, style="plain"):
    """Wall bay; door styles share one opening and the same sockets (swap freely):
    plain  monolithic jambs, lintel with a fret face
    carved carved jambs and a deep carved lintel with a mask boss breaking the frieze
    corbel stepped corbel-vault head over the door, filled by a recessed carved tympanum"""
    t = 32
    b.box(-H, H, -6, t, 0, 14, top=MAS)
    dw, dh, jw = 52, 172, 22
    if not door:
        b.box(-H + 18, H - 18, 0, t, 14, 186, top=MAS)
        b.box(-28, 28, -3, 0, 76, 132, top=MAS, sides={"-y": ACC})
        b.col_box(-H, H, -14, t, 0, C)
    else:
        # Maya-style doorway: monolithic jambs proud of the face, a heavy lintel, raised
        # threshold, and a stop rebate inside the reveal for the separate door leaf.
        b.box(-H + 18, -dw - jw, 0, t, 14, 186, top=MAS)                  # infill either side
        b.box(dw + jw, H - 18, 0, t, 14, 186, top=MAS)
        for sx in (-1, 1):
            xa, xb = sorted((sx * dw, sx * (dw + jw)))
            b.box(xa, xb, -7, t, 16, dh, top=MONO, side=MONO)                # jamb stones (monoliths)
            b.box(xa - 3 * (sx < 0), xb + 3 * (sx > 0), -9, t, 14, 26, top=MAS)  # jamb bases
            sa, sb = sorted((sx * (dw - 6), sx * dw))
            b.box(sa, sb, 20, 26, 16, dh, top=MAS)                         # door stop
            if style == "carved":                                          # carved jamb faces
                b.carved("-y", xa, xb, -8.5, -6, 26, dh, "jamb")
        if style == "plain":
            b.box(-dw - jw - 14, dw + jw + 14, -11, t, dh, 198, top=MONO, side=MONO, bottom=MONO,
                  sides={"-y": TRIM})                                # lintel (one stone)
        elif style == "carved":
            b.box(-92, 92, -12, t, dh, 208, top=MONO, side=MONO, bottom=MONO)   # deep lintel
            b.carved("-y", -92, 92, -13.5, -11, dh, 208, "lintel")
            b.box(-22, 22, -15, -4, 208, 236, top=MONO, side=MONO, bottom=MONO)  # mask boss block
            b.carved("-y", -22, 22, -16.5, -14, 208, 236, "boss")
        else:                                                         # corbel vault head
            for k, (za, zb) in enumerate(((dh, 184), (184, 196), (196, 208), (208, 220))):
                hw = dw - 10 * (k + 1)
                for sx in (-1, 1):
                    xa, xb = sorted((sx * hw, sx * (dw + jw)))
                    b.box(xa, xb, -7, t, za, zb, top=MONO, side=MONO, bottom=MONO)
            b.box(-dw - jw, dw + jw, -7, t, 220, 236, top=MONO, side=MONO, bottom=MONO)   # capstone
            b.box(-42, 42, 16, t, dh, 220, top=MAS, side=MAS, bottom=MAS)                 # tympanum
            b.carved("-y", -42, 42, 14, 17, dh, 220, "tymp")
        b.box(-dw + 6, dw - 6, 20, 26, dh - 6, dh, top=MAS)                # head stop
        b.box(-dw, dw, -9, t, 0, 16, top=MONO, side=MONO)                  # threshold slab
        b.col_box(-H, -dw, -14, t, 0, C)
        b.col_box(dw, H, -14, t, 0, C)
        b.col_box(-dw, dw, -14, t, dh, C)
    for sx in (-1, 1):
        x0, x1 = (-H, -H + 18) if sx < 0 else (H - 18, H)
        b.box(x0, x1, -4, t, 14, 186, top=MAS)
    if door and style == "corbel":                    # moulding + frieze break around the vault head
        for sx in (-1, 1):
            xa, xb = sorted((sx * (dw + jw), sx * H))
            b.box(xa, xb, -8, t, 186, 196, top=MAS)
            b.box(xa, xb, -4, t, 196, 236, top=MAS, sides={"-y": TRIM})
    else:
        b.box(-H, H, -8, t, 186, 196, top=MAS)
        b.box(-H, H, -4, t, 196, 236, top=MAS, sides={"-y": TRIM})
    b.box(-H, H, -14, t, 236, C, top=ROOF)


register("MK_Wall", lambda b: wall(b, False),
         "Wall bay 256x256x32: plinth, end pilasters, moulding, carved frieze, 14u cornice, ochre "
         "glyph roundel. Outer face y=0 faces -Y.",
         weather=dict(chips=2.0, chip_r=(6, 15), chip_zmin=10, cracks=6, crack_mats=(MAS, TRIM), seed=14))
register("MK_WallDoor", lambda b: wall(b, True),
         "Wall bay with an open 104x156 doorway: proud jamb stones, carved lintel, raised threshold, "
         "stop rebate. The leaf is a separate piece on socket 'door' (MK_DoorStone, or MK_Door); steps via "
         "socket 'steps'. Options with the same opening and sockets: MK_WallDoor_Carved, MK_WallDoor_Corbel.",
         weather=dict(chips=2.0, chip_r=(6, 15), chip_zmin=10, cracks=5, crack_mats=(MAS, TRIM), seed=15),
         sockets={"door": dict(pos=(-50, 20, 16), rot=0, piece="MK_DoorStone",
                               desc="hinge line of the leaf (MK_DoorStone, or MK_Door for a plank "
                                    "leaf); leaf swings inward (+Y) about local Z"),
                  "steps": dict(pos=(0, 0, -51.2), rot=0, piece="MK_DoorSteps",
                                desc="foot of the entrance steps when the building sits on a 51u plinth")})

for _style, _desc in (("carved", "carved jambs (glyph and serpent-scale registers), a deep carved lintel "
                                  "(mask between glyph rows over an X-band) and a mask boss breaking the frieze"),
                      ("corbel", "stepped corbel-vault head (four 10u steps and a capstone) over the door, "
                                 "filled by a recessed carved tympanum (mask over a stepped fret)")):
    register(f"MK_WallDoor_{_style.capitalize()}", (lambda st: (lambda b: wall(b, True, st)))(_style),
             f"Doorway option, swaps for MK_WallDoor (same opening, sockets and footprint): {_desc}.",
             weather=dict(chips=2.0, chip_r=(6, 15), chip_zmin=10, cracks=5, crack_mats=(MAS,), seed=15),
             sockets={"door": dict(pos=(-50, 20, 16), rot=0, piece="MK_DoorStone",
                                   desc="hinge line of the leaf (MK_DoorStone or MK_Door)"),
                      "steps": dict(pos=(0, 0, -51.2), rot=0, piece="MK_DoorSteps",
                                    desc="foot of the entrance steps when the building sits on a 51u plinth")})


def door_leaf(b):
    """Plank leaf, origin = bottom of the hinge edge; closes along +X, outer face at y=-6."""
    w, h = 100, 154
    xs = [0, 21, 40, 61, 80, 100]
    for i in range(5):                                     # planks, slightly uneven tops
        b.box(xs[i] + .6, xs[i + 1] - .6, -6, 0, 0, h - (i % 3) * 1.5, top=WOOD, side=WOOD, bottom=WOOD)
    # tongue-and-groove core: the plank seams are 1.5u grooves on each face, never see-through
    b.box(.6, w - .6, -4.5, -1.5, 0, h - 3, top=WOOD, side=WOOD, bottom=WOOD)
    for z0 in (20, 116):                                   # battens on both faces
        b.box(4, 96, 0, 4, z0, z0 + 14, top=WOOD, side=WOOD, bottom=WOOD)
        b.box(3, 97, -11, -6, z0 - 1, z0 + 15, top=WOOD, side=WOOD, bottom=WOOD)
        for xc in (10, 50, 90):                            # rope lashings: 4 turns round the batten
            for k in range(4):
                zc = z0 - 2.5 + k * 5.2
                b.box(xc - 5, xc + 5, -12.6, 5.4, zc, zc + 3.6, top=WOOD, side=WOOD, bottom=WOOD)
    b.box(84, 90, -16, -11, 66, 92, top=WOOD, side=WOOD, bottom=WOOD)  # pull handle block
    b.col_box(0, w, -12, 5, 0, h)


def door_stone(b):
    """Solid carved stone leaf, same envelope and origin as MK_Door (hinge edge, closes along
    +X, outer face y=-10). Outer face = the 'door' panel of the carved atlas (Argonians and
    Hist tree in an X-band frame), displaced into real relief; back and edges plain monolith."""
    w, h = 100, 154
    b.carved("-y", 0, w, -10, 0, 0, h, "door", sharp=True)      # figural: fine relief grid
    b.col_box(0, w, -10, 0, 0, h)


register("MK_DoorStone", door_stone,
         "Separate carved stone door leaf (Skyrim DOOR/activator), the default leaf: 100x154x10 slab, "
         "Argonian figures flanking a Hist tree in an X-band frame, real relief. Origin at the hinge; "
         "place with attach(<MK_WallDoor ref>, 'door').",
         weather=dict(chips=0, cracks=0, joints=False, fret=False, seed=21))


register("MK_Door", door_leaf,
         "Plank door leaf, the alternative to MK_DoorStone (same envelope and origin): 100x154 lashed "
         "planks. Place with attach(<MK_WallDoor ref>, 'door', 'MK_Door'); opens about local Z.",
         weather=dict(chips=0, cracks=0, joints=False, fret=False, seed=20))


def column(b):
    b.box(-36, 36, -36, 36, 0, 16, top=MAS)
    b.box(-28, 28, -28, 28, 16, 168, top=MAS)
    b.box(-38, 38, -38, 38, 168, 244, top=MAS, side=ACC)
    b.box(-42, 42, -42, 42, 244, C, top=MAS, side=TRIM)
    b.col_box(-36, 36, -36, 36, 0, 168)
    b.col_box(-42, 42, -42, 42, 168, C)


register("MK_Column", column,
         "Square pier: base, shaft, mask-carved capital block (Accent on 4 sides), abacus.",
         weather=dict(chips=2.4, chip_r=(5, 12), chip_zmin=10, cracks=4, crack_mats=(MAS,), seed=16))


def roof(b):
    b.box(-H, H, -H, H, 0, 36, top=ROOF, side=TRIM, bottom=MAS)
    b.box(-H + 6, H - 6, -H + 6, H - 6, 36, 48, top=ROOF, side=MAS)
    b.col_box(-H, H, -H, H, 0, 48)


register("MK_Roof", roof,
         "Roof/floor slab 256x256x48, carved frieze edge, 12u joint between neighbouring slabs.",
         weather=dict(chips=1.8, chip_r=(6, 14), chip_zmin=30, cracks=5, crack_mats=(ROOF,), seed=17))


def ring(b):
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
    # concave ring -> 16 convex sector hulls
    for i in range(16):
        a0, a1 = 2 * math.pi * i / 16, 2 * math.pi * (i + 1) / 16
        pts = []
        for a in (a0, (a0 + a1) / 2, a1):
            for r in (ri, ro):
                for z in (0, hgt):
                    pts.append((r * math.cos(a), r * math.sin(a), z))
        b.col_hull(pts)


register("MK_RingTier", ring,
         "Round tier r256/r192, 40 tall. Nest at scales 1, .75, .5625 for a stepped dais; alone = kerb.",
         weather=dict(chips=1.4, chip_r=(6, 14), chip_zmin=20, cracks=6, crack_mats=(PAV, MAS), seed=18))


def door_steps(b):
    """Three risers from ground up to a building plinth (PLINTH = 0.2 cells = 51.2u)."""
    rise = 51.2 / 3
    run = 30
    hw = 74
    for k in (1, 2):
        b.box(-hw, hw, -6 - (3 - k) * run, 2, 0, k * rise, top=PAV, side=MAS)
    # low sloped cheeks (alfardas) either side
    prof = [(-6 - 2 * run - 4, 0), (2, 0), (2, 51.2 + 8), (-12, 51.2 + 8), (-6 - 2 * run - 4, 22)]
    for x0, x1 in ((-hw - 18, -hw), (hw, hw + 18)):
        b.prism_x(x0, x1, prof, [MAS, MAS, PAV, PAV, MAS])
    b.col_hull([(x, y, z) for x in (-hw - 18, hw + 18)
                for (y, z) in ((-6 - 2 * run - 4, 0), (-6 - 2 * run - 4, rise), (2, 51.2), (2, 0))])


register("MK_DoorSteps", door_steps,
         "Entrance flight: 3 risers (17u) from ground to a 51u house plinth, with low cheeks. "
         "Origin on the plinth face below the door; place at base level with the wall's rotation.",
         weather=dict(chips=2.0, chip_r=(4, 9), chip_zmin=6, cracks=2, crack_mats=(PAV, MAS), seed=19))


def gate(b, style):
    """Town gate, standalone. Origin at the passage's bottom centre; piers on +/-X, passage along
    Y; 288u clear opening. carved: trilithon with carved warden piers, a lintel of two glyph /
    serpent panels and a central mask, stepped cornice. corbel: Labna-style corbel arch rising
    from the piers to a capstone at 344u, glyph panels on the piers, fret frieze with a mask."""
    for sx in (-1, 1):
        xa, xb = sorted((sx * 136, sx * 248))
        b.box(xa, xb, -56, 56, 0, 20, top=MAS)                                  # pier plinths
        pa, pb = sorted((sx * 144, sx * 240))
        ztop = 308 if style == "carved" else 200
        b.box(pa, pb, -48, 48, 20, ztop, top=MONO, side=MONO, bottom=MONO)       # piers
        if style == "carved":
            b.carved("-y", pa, pb, -50, -46, 20, 308, "pier", flip=sx > 0)      # wardens face the passage
            b.carved("+y", pa, pb, 46, 50, 20, 308, "pier", flip=sx < 0)
        else:
            b.carved("-y", pa + 16, pb - 16, -50, -46, 110, 174, "panel")
            b.carved("+y", pa + 16, pb - 16, 46, 50, 110, 174, "panel")
        b.col_box(xa, xb, -56, 56, 0, ztop)
    if style == "carved":
        b.box(-256, 256, -52, 52, 308, 372, top=MONO, side=MONO, bottom=MONO)  # lintel (one stone)
        for face, y0, y1 in (("-y", -54, -51), ("+y", 51, 54)):
            b.carved(face, -240, -80, y0, y1, 308, 372, "glintel", flip=face == "+y")
            b.carved(face, -80, 80, y0, y1, 308, 372, "gboss")
            b.carved(face, 80, 240, y0, y1, 308, 372, "glintel", flip=face == "-y")
        z = 372
    else:
        for k in range(1, 7):                                                    # corbel steps
            hw, za = 144 - 24 * k, 200 + 24 * (k - 1)
            for sx in (-1, 1):
                xa, xb = sorted((sx * hw, sx * 240))
                b.box(xa, xb, -48, 48, za, za + 24, top=MONO, side=MONO, bottom=MONO)
            b.col_box(-240, -hw, -48, 48, za, za + 24); b.col_box(hw, 240, -48, 48, za, za + 24)
        b.box(-256, 256, -50, 50, 344, 392, top=MAS, side=MAS, sides={"-y": TRIM, "+y": TRIM})  # fret frieze
        b.carved("-y", -80, 80, -52, -49, 344, 392, "gboss")
        b.carved("+y", -80, 80, 49, 52, 344, 392, "gboss")
        z = 392
    b.box(-264, 264, -60, 60, z, z + 14, top=MAS, side=MONO, bottom=MONO)       # stepped cornice
    b.box(-248, 248, -52, 52, z + 14, z + 30, top=ROOF, side=MONO)
    b.col_box(-264, 264, -60, 60, z - 64 if style == "carved" else z - 48, z + 30)


register("MK_Gate_Carved", lambda b: gate(b, "carved"),
         "Town gate option (standalone portal, 528x120x402): carved trilithon - two piers faced with "
         "Argonian wardens, a lintel with glyph/serpent panels round a central mask, stepped cornice. "
         "288u clear passage along Y; origin at the passage's bottom centre. citylib gate(style='carved').",
         weather=dict(chips=1.4, chip_r=(5, 12), chip_zmin=24, cracks=3, crack_mats=(MONO,), seed=31))
register("MK_Gate_Corbel", lambda b: gate(b, "corbel"),
         "Town gate option (standalone portal, 528x120x422): Labna-style corbel arch - piers with glyph "
         "panels, six 24u corbel steps closing at 344u, fret frieze with a mask boss, stepped cornice. "
         "288u passage along Y; origin at the passage's bottom centre. citylib gate(style='corbel').",
         weather=dict(chips=1.4, chip_r=(5, 12), chip_zmin=24, cracks=3, crack_mats=(MONO,), seed=32))
