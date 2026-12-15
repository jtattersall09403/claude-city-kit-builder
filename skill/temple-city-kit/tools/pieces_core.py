"""The 8 core pieces of the temple-city kit. Import registers them.

Conventions: origin bottom-centre of a 256 cell, Z up. Walls: outer face on y=0 facing -Y.
Each piece declares render geometry, collision hulls (b.col_box / b.col_hull) and a weathering
spec (see kitlib.register). To add a piece for a new scene, copy this pattern into a new module
(e.g. scenes/<scene>/pieces_extra.py) and pass it to build_kit.py with --pieces.
"""
import math
from kitlib import (register, C, H, MAS, PAV, TRIM, ACC, ROOF, WOOD)


def platform_block(b):
    b.box(-H, H, -H, H, 0, C, top=PAV)
    m = 7
    b.box(-H - m, H + m, -H - m, H + m, C - 34, C - 6, top=MAS, side=TRIM, bottom=MAS)
    b.col_box(-H, H, -H, H, 0, C)


register("MK_Platform", platform_block,
         "Ashlar cube 256^3, paved top, cap moulding 6u below the top (buried where blocks abut, "
         "a cornice where tiers step back). Terraces, plaza, pyramid tiers, plinths, stair fill; "
         "scaled 0.375 = gate posts/lintels.",
         weather=dict(chips=1.8, chip_r=(10, 26), chip_zmin=60, cracks=7, crack_mats=(MAS,),
                      seed=11))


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


def wall(b, door=False):
    t = 32
    b.box(-H, H, -6, t, 0, 14, top=MAS)
    if not door:
        b.box(-H + 18, H - 18, 0, t, 14, 186, top=MAS)
        b.box(-28, 28, -3, 0, 76, 132, top=MAS, sides={"-y": ACC})
        b.col_box(-H, H, -14, t, 0, C)
    else:
        dw, dh = 48, 168
        b.box(-H + 18, -dw - 16, 0, t, 14, 186, top=MAS)
        b.box(dw + 16, H - 18, 0, t, 14, 186, top=MAS)
        b.box(-dw - 16, -dw, -7, t, 14, dh, top=MAS)
        b.box(dw, dw + 16, -7, t, 14, dh, top=MAS)
        b.box(-dw - 16, dw + 16, -9, t, dh, 186, top=MAS, sides={"-y": TRIM})
        b.box(-dw, dw, 20, 26, 14, dh, top=MAS, side=WOOD)
        b.box(-dw, dw, -6, 20, 0, 14, top=PAV)
        # frame + lintel + (removable) leaf; drop the leaf hull when a load door replaces it
        b.col_box(-H, -dw, -14, t, 0, C)
        b.col_box(dw, H, -14, t, 0, C)
        b.col_box(-dw, dw, -14, t, dh, C)
        b.col_box(-dw, dw, 20, 26, 0, dh)
    for sx in (-1, 1):
        x0, x1 = (-H, -H + 18) if sx < 0 else (H - 18, H)
        b.box(x0, x1, -4, t, 14, 186, top=MAS)
    b.box(-H, H, -8, t, 186, 196, top=MAS)
    b.box(-H, H, -4, t, 196, 236, top=MAS, sides={"-y": TRIM})
    b.box(-H, H, -14, t, 236, C, top=ROOF)


register("MK_Wall", lambda b: wall(b, False),
         "Wall bay 256x256x32: plinth, end pilasters, moulding, carved frieze, 14u cornice, ochre "
         "glyph roundel. Outer face y=0 faces -Y.",
         weather=dict(chips=2.0, chip_r=(6, 15), chip_zmin=10, cracks=6, crack_mats=(MAS, TRIM), seed=14))
register("MK_WallDoor", lambda b: wall(b, True),
         "Wall bay with framed 96x168 doorway (player is ~128u tall), iron-banded door leaf, threshold.",
         weather=dict(chips=2.0, chip_r=(6, 15), chip_zmin=10, cracks=5, crack_mats=(MAS, TRIM), seed=15))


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
