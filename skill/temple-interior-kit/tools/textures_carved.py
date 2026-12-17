# Vendored from skill/temple-city-kit/tools/textures_carved.py (the exterior kit) so interior and exterior stone,
# joints and carving are the same textures; keep in step with it. Unchanged below this header.
"""Carved relief atlas (material "Carved"): one texture holding every heavily carved surface.

Regions (UV rectangles, v up) are listed in ATLAS and written to carved_atlas.json, which kitlib
reads: a box face with material CARV and panel=<region> is UV-fitted to its rectangle, and
kitlib displaces the face by the height map (carved_h.png), so the carving is real geometry.

    door     carved stone door slab (MK_DoorStone): X-band border, glyph cartouches, two
             Argonian figures flanking a Hist tree, glyph band
    jamb     doorway jamb face (MK_WallDoor_Carved): stacked glyphs and serpent-scale bands
    lintel   doorway lintel face: mask flanked by glyphs and scrolls over an X-band
    boss     small mask boss breaking the frieze above a carved doorway
    pier     gate pier face (MK_Gate_*): a standing Argonian warden over glyph registers
    glintel  gate lintel side panel: glyph row over plumed-serpent body
    gboss    gate lintel centre: wide saurian mask with ear flares and scrolls
    tymp     tympanum filling a corbel-vault door head: mask over a stepped fret
    panel    square glyph panel (spare: spandrels, pier faces)

Everything is drawn as a height field (0 = deepest recess, 1 = original surface) in each
region's real proportions (20 px per unit, supersampled) and fitted into the atlas.
    python3 textures_carved.py <texdir>
"""
import math, os, sys
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

sys.argv = sys.argv[:2]
import textures_stone as ts                          # shared helpers, grade, save (writes into OUT)

N = 4096                                              # base = shipped resolution (no upsample): ~20 px/u on the door
# region: (u0, v0, u1, v1) in UV (v up); SIZE = the face it is fitted to, in units
ATLAS = {"door": (0, 0, .5, .875), "jamb": (.5, 0, .5625, .875), "pier": (.5625, 0, .75, .875),
         "lintel": (0, .875, .5, 1), "glintel": (.5, .875, .75, 1), "boss": (.75, .875, .875, 1),
         "gboss": (.75, .6875, 1, .875), "tymp": (.75, .4375, 1, .6875), "panel": (.75, 0, 1, .25)}
SIZE = {"door": (100, 154), "jamb": (22, 156), "pier": (96, 288), "lintel": (184, 36), "glintel": (160, 64),
        "boss": (44, 28), "gboss": (160, 64), "tymp": (84, 48), "panel": (64, 64)}
PX = 20                                               # drawing px per unit (then fitted)

# relief levels
FIELD, BAND, FIG, FAR, RIM, INC = 70, 150, 205, 175, 245, 120


class Canvas:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.img = Image.new("L", (int(w * PX), int(h * PX)), FIELD)
        self.d = ImageDraw.Draw(self.img)

    def P(self, x, y):
        return (x * PX, y * PX)

    def poly(self, pts, v):
        self.d.polygon([self.P(*p) for p in pts], fill=v)

    def rect(self, x0, y0, x1, y1, v, r=0):
        if r:
            self.d.rounded_rectangle([*self.P(x0, y0), *self.P(x1, y1)], radius=r * PX, fill=v)
        else:
            self.d.rectangle([*self.P(x0, y0), *self.P(x1, y1)], fill=v)

    def line(self, pts, v, w):
        self.d.line([self.P(*p) for p in pts], fill=v, width=max(1, int(w * PX)), joint="curve")

    def disk(self, x, y, r, v):
        self.d.ellipse([*self.P(x - r, y - r), *self.P(x + r, y + r)], fill=v)

    def ring(self, x, y, r, v, w):
        self.d.ellipse([*self.P(x - r, y - r), *self.P(x + r, y + r)], outline=v, width=max(1, int(w * PX)))

    def arc(self, x, y, r, a0, a1, v, w):
        self.d.arc([*self.P(x - r, y - r), *self.P(x + r, y + r)], a0, a1, fill=v, width=max(1, int(w * PX)))


def bez(p0, p1, p2, p3, n=24):
    t = np.linspace(0, 1, n)[:, None]
    p0, p1, p2, p3 = map(np.array, (p0, p1, p2, p3))
    return list(map(tuple, (1 - t) ** 3 * p0 + 3 * (1 - t) ** 2 * t * p1 + 3 * (1 - t) * t ** 2 * p2 + t ** 3 * p3))


def thick(path, w0, w1):
    """Polygon of a tapering stroke along a path (w0 -> w1)."""
    P = np.array(path, float); n = len(P)
    T = np.gradient(P, axis=0); T /= np.linalg.norm(T, axis=1, keepdims=True) + 1e-9
    Nn = np.stack([-T[:, 1], T[:, 0]], 1)
    w = np.linspace(w0, w1, n)[:, None] / 2
    return list(map(tuple, P + Nn * w)) + list(map(tuple, (P - Nn * w)[::-1]))


# ------------------------------------------------------------------ motifs
def xband(c, x0, y0, x1, y1, seg=10.0):
    """Border band of crossed diagonals between bars (the 'X-band' of the reference)."""
    c.rect(x0, y0, x1, y1, BAND)
    horiz = (x1 - x0) > (y1 - y0)
    L = (x1 - x0) if horiz else (y1 - y0)
    k = max(1, round(L / seg)); s = L / k; t = (y1 - y0) if horiz else (x1 - x0)
    for i in range(k):
        if horiz:
            a, b = x0 + i * s, x0 + (i + 1) * s
            c.rect(a, y0, a + .9, y1, RIM - 20)
            c.line([(a + 1.4, y0 + .8), (b - .5, y1 - .8)], FIG, 1.3)
            c.line([(a + 1.4, y1 - .8), (b - .5, y0 + .8)], FIG, 1.3)
        else:
            a, b = y0 + i * s, y0 + (i + 1) * s
            c.rect(x0, a, x1, a + .9, RIM - 20)
            c.line([(x0 + .8, a + 1.4), (x1 - .8, b - .5)], FIG, 1.3)
            c.line([(x1 - .8, a + 1.4), (x0 + .8, b - .5)], FIG, 1.3)
        cx = (a + b) / 2
        if horiz:
            c.disk(cx + .45, (y0 + y1) / 2, .9, RIM)
        else:
            c.disk((x0 + x1) / 2, cx + .45, .9, RIM)
    del t


def glyph(c, x0, y0, x1, y1, kind):
    """Rounded cartouche with one abstract glyph (kind 0..5)."""
    w, h = x1 - x0, y1 - y0
    c.rect(x0, y0, x1, y1, RIM - 15, r=min(w, h) * .22)
    c.rect(x0 + 1.6, y0 + 1.6, x1 - 1.6, y1 - 1.6, FIELD + 20, r=min(w, h) * .16)
    cx, cy, s = (x0 + x1) / 2, (y0 + y1) / 2, min(w, h)
    if kind == 0:                                     # stepped fret spiral
        u = s * .12
        pts = [(cx, cy), (cx + u, cy), (cx + u, cy + u), (cx - u, cy + u), (cx - u, cy - u), (cx + 2 * u, cy - u),
               (cx + 2 * u, cy + 2 * u), (cx + u, cy + 2 * u), (cx + u, cy + 3 * u), (cx - 2.5 * u, cy + 3 * u)]
        c.line([(x, y - u) for x, y in pts], FIG, s * .09)
    elif kind == 1:                                   # eye / sun: rings, pupil, four rays
        c.disk(cx, cy, s * .26, FIG); c.ring(cx, cy, s * .2, INC, .6); c.disk(cx, cy, s * .08, FIELD + 30)
        for a in range(0, 360, 90):
            r = math.radians(a + 45)
            c.disk(cx + math.cos(r) * s * .34, cy + math.sin(r) * s * .34, s * .06, FIG)
    elif kind == 2:                                   # hand-and-scale (Argonian 'claw')
        c.rect(cx - s * .2, cy - s * .02, cx + s * .2, cy + s * .26, FIG, r=s * .08)
        for i in range(4):
            x = cx - s * .17 + i * s * .113
            c.poly([(x - s * .04, cy), (x + s * .04, cy), (x + s * .01, cy - s * .3), (x - s * .02, cy - s * .3)], FIG)
            c.poly([(x - s * .01, cy - s * .3), (x + s * .01, cy - s * .3), (x, cy - s * .36)], FIG - 10)
        for i in range(3):
            c.arc(cx - s * .1 + i * s * .1, cy + s * .12, s * .05, 0, 180, INC, .5)
    elif kind == 3:                                   # bar-and-dot numeral (8)
        for i in range(1):
            c.rect(cx - s * .28, cy + s * .08 + i * s * .14, cx + s * .28, cy + s * .18 + i * s * .14, FIG, r=s * .03)
        for i in range(3):
            c.disk(cx - s * .18 + i * s * .18, cy - s * .1, s * .065, FIG)
    elif kind == 4:                                   # egg in a nest of waves (Hist / hatching)
        c.d.ellipse([*c.P(cx - s * .15, cy - s * .27), *c.P(cx + s * .15, cy + s * .1)], fill=FIG)
        c.d.ellipse([*c.P(cx - s * .08, cy - s * .18), *c.P(cx + s * .05, cy - s * .05)], fill=FIG + 15)
        for i in range(3):
            c.arc(cx - s * .16 + i * s * .16, cy + s * .18, s * .08, 180, 360, FIG, s * .05)
    else:                                             # wind 'T' (Ik') in a quatrefoil
        for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
            c.disk(cx + dx * s * .13, cy + dy * s * .13, s * .14, FIG - 25)
        c.rect(cx - s * .17, cy - s * .15, cx + s * .17, cy - s * .06, FIELD + 25)
        c.rect(cx - s * .05, cy - s * .08, cx + s * .05, cy + s * .2, FIELD + 25)


def argonian(c, x, y, s, face=1):
    """Stylised Argonian in profile, facing +x (face=1) or -x: crested, snouted, plumed
    headdress, digitigrade legs, heavy tail, holding a staff. (x, y) = feet line centre, s =
    figure height (units)."""
    F = lambda px, py: (x + face * px * s, y - (1 - py) * s)     # figure units: y 0 top .. 1 feet
    poly = lambda pts, v: c.poly([F(*p) for p in pts], v)
    line = lambda pts, v, w: c.line([F(*p) for p in pts], v, w * s)
    # far side first (lower relief): tail, rear leg, rear arm, plumes
    tail = bez((-.03, .44), (-.17, .58), (-.19, .86), (-.04, .985), 30)
    poly(thick(tail, .11, .02), FAR)
    poly([(.02, .5), (-.06, .66), (.0, .82), (.06, .97), (.16, .985), (.15, .95), (.08, .93), (.05, .80), (.07, .64)], FAR)
    for i in range(4):                                      # plumed headdress sweeping back from the crown
        poly(thick(bez((.03, .03), (-.06, -.03 + i * .02), (-.16, -.01 + i * .045), (-.21 + i * .012, .05 + i * .06), 16),
                   .045, .012), FAR + 8)
    line([(.04, .2), (-.03, .32), (.01, .42)], FAR, .045)
    # body
    poly([(.01, .13), (.07, .14), (.13, .21), (.12, .33), (.09, .44), (-.03, .46), (-.05, .32), (-.03, .2)], FIG)
    # near leg (digitigrade: thigh forward, shin back, long foot forward)
    poly([(.08, .44), (.15, .58), (.14, .64), (.05, .78), (.09, .95), (.21, .97), (.23, 1.0), (.04, 1.0),
          (-.03, .92), (-.02, .78), (.04, .62), (-.02, .48)], FIG)
    for k in range(3):                                         # toe claws
        poly([(.16 + k * .03, .97), (.19 + k * .03, .97), (.2 + k * .035, 1.0)], FIG)
    # belt and loin flap
    poly([(-.05, .42), (.12, .41), (.12, .47), (-.05, .48)], RIM - 10)
    poly([(.04, .47), (.12, .47), (.10, .60), (.06, .60)], FIG + 10)
    # head: long snout, jaw, brow crest of spines down the back of the skull and neck
    poly([(-.02, .07), (.03, .02), (.10, .02), (.20, .045), (.245, .07), (.24, .085), (.20, .095),
          (.13, .11), (.07, .15), (.01, .14)], FIG + 8)
    for i in range(6):
        t = i / 5
        bx, by = -.01 - t * .05, .03 + t * .17
        poly([(bx + .02, by - .01), (bx - .055 + t * .01, by - .03 + t * .02), (bx + .01, by + .025)], FIG + 4)
    c.disk(*F(.105, .05), .018 * s, INC)                       # eye
    line([(.13, .09), (.235, .078)], INC, .006)                # mouth line
    c.disk(*F(.21, .06), .006 * s, INC)                        # nostril
    # ear spool + collar
    c.disk(*F(.03, .08), .025 * s, RIM - 5); c.disk(*F(.03, .08), .01 * s, INC)
    poly([(-.03, .15), (.09, .14), (.13, .2), (.10, .22), (-.02, .21)], RIM - 15)
    for k in range(4):
        c.disk(*F(-.01 + k * .035, .2), .011 * s, FIG + 20)
    # near arm raised forward, open clawed hand offering towards the tree; wrist cuff
    line([(.08, .22), (.17, .27), (.21, .17)], FIG + 5, .05)
    poly([(.19, .19), (.24, .17), (.25, .12), (.215, .11), (.195, .145)], FIG + 10)
    for k in range(3):
        poly([(.205 + k * .016, .125), (.22 + k * .016, .12), (.222 + k * .02, .085)], FIG + 10)
    line([(.185, .2), (.215, .215)], RIM - 15, .03)
    # scales: rows of small incised arcs on the torso, thigh and tail
    for (sx, sy) in [(.02 + i * .03, .26 + j * .04) for i in range(3) for j in range(4)] + \
                    [(.04 + i * .03, .52 + j * .04) for i in range(2) for j in range(3)]:
        c.arc(*F(sx, sy), .012 * s, 0 if face > 0 else 180, 180 if face > 0 else 360, INC + 30, .004 * s)


def hist_tree(c, x, y0, y1, s):
    """Central sacred tree: twisted trunk, spiral branches, roots, a disk above."""
    h = y1 - y0
    tr = bez((x, y1), (x - s * .5, y1 - h * .35), (x + s * .5, y1 - h * .6), (x, y0 + h * .25), 30)
    c.poly(thick(tr, s * .55, s * .3), FIG)
    tr2 = bez((x + s * .1, y1), (x + s * .5, y1 - h * .3), (x - s * .4, y1 - h * .6), (x + s * .05, y0 + h * .3), 30)
    c.line(tr2, INC + 20, s * .06)
    for sg in (-1, 1):
        for k, (hy, rr) in enumerate(((.35, .9), (.18, .7))):
            by = y0 + h * hy
            br = bez((x, by + s * .3), (x + sg * s * .8, by), (x + sg * s * 1.3, by - s * .6), (x + sg * s * rr * 1.2, by - s * 1.0), 20)
            c.poly(thick(br, s * .26, s * .1), FIG - 5)
            c.disk(x + sg * s * rr * 1.2, by - s * 1.0, s * .2, FIG + 10)
            c.ring(x + sg * s * rr * 1.2, by - s * 1.0, s * .2, INC, s * .04)
        root = bez((x, y1 - s * .2), (x + sg * s * .4, y1 - s * .1), (x + sg * s * .8, y1), (x + sg * s * 1.2, y1), 14)
        c.poly(thick(root, s * .2, s * .05), FIG - 10)
    c.disk(x, y0 + s * .05, s * .55, FIG + 15)                # sun / egg disk crowning the tree
    c.ring(x, y0 + s * .05, s * .42, INC, s * .05)
    c.disk(x, y0 + s * .05, s * .16, FIG + 30)


def door(c):
    W, Hh = c.w, c.h
    c.rect(0, 0, W, Hh, RIM)                                   # plain rim
    xband(c, 4, 4, W - 4, 13)                                  # X-band, top
    xband(c, 4, Hh - 13, W - 4, Hh - 4)                        # bottom
    xband(c, 4, 13, 13, Hh - 13)                               # sides
    xband(c, W - 13, 13, W - 4, Hh - 13)
    c.rect(13, 13, W - 13, Hh - 13, RIM - 30)                  # inner moulding
    c.rect(15, 15, W - 15, Hh - 15, FIELD)
    for i, k in enumerate((1, 4)):                             # top register: two cartouches
        x0 = 19 + i * 32
        glyph(c, x0, 18, x0 + 30, 40, k)
    c.rect(15, 43, W - 15, 46, RIM - 30)
    # main register: two Argonians facing a Hist tree
    argonian(c, 27.5, 118, 60, 1)
    argonian(c, W - 27.5, 118, 60, -1)
    hist_tree(c, W / 2, 56, 118, 7.5)
    c.rect(15, 119, W - 15, 122, RIM - 30)
    for i, k in enumerate((3, 0, 5)):                          # bottom register: three small glyphs
        x0 = 18 + i * 22
        glyph(c, x0, 124, x0 + 20, 137, k)


def jamb(c):
    W, Hh = c.w, c.h
    c.rect(0, 0, W, Hh, RIM)
    c.rect(2.5, 2.5, W - 2.5, Hh - 2.5, FIELD)
    k = 0
    y = 4
    while y + 26 < Hh - 3:                                     # glyph, then a band of serpent scales
        glyph(c, 4, y, W - 4, y + 17, (k * 2 + 1) % 6); y += 19
        c.rect(4, y, W - 4, y + 6, BAND)
        for i in range(3):
            c.arc(6.5 + i * 4.5, y + 6, 2.4, 180, 360, FIG, .8)
        y += 8; k += 1
    if y < Hh - 5:
        c.rect(4, y, W - 4, Hh - 4, BAND)


def scroll(c, x, y, s, sg):
    c.arc(x, y, s, 0, 360, FIG, s * .25)
    c.arc(x + sg * s * .3, y - s * .2, s * .45, 0, 360, FIG, s * .2)
    c.disk(x + sg * s * .35, y - s * .2, s * .15, FIG)


def lintel(c):
    W, Hh = c.w, c.h
    c.rect(0, 0, W, Hh, RIM)
    c.rect(3, 3, W - 3, Hh - 3, FIELD)
    mask(c, W / 2, Hh / 2, Hh * .86)
    for sg in (-1, 1):
        for i in range(4):
            x = W / 2 + sg * (27 + i * 17)
            glyph(c, x - 7.5, 5, x + 7.5, 20, (i + (sg > 0) * 2) % 6)
        xb = (4, W / 2 - 18) if sg < 0 else (W / 2 + 18, W - 4)
        xband(c, xb[0], 23, xb[1], Hh - 4, seg=8)


def mask(c, cx, cy, s):
    """Front-facing mask (abstract saurian deity): brow, round eyes, snout plate, fangs, ear flares."""
    c.rect(cx - s * .5, cy - s * .48, cx + s * .5, cy + s * .48, RIM - 10, r=s * .12)
    c.rect(cx - s * .44, cy - s * .42, cx + s * .44, cy + s * .42, FIELD + 25, r=s * .1)
    c.rect(cx - s * .4, cy - s * .36, cx + s * .4, cy - s * .2, FIG)            # brow
    for sg in (-1, 1):
        c.disk(cx + sg * s * .2, cy - s * .06, s * .12, FIG + 15)              # eyes
        c.ring(cx + sg * s * .2, cy - s * .06, s * .12, INC, s * .03)
        c.disk(cx + sg * s * .2, cy - s * .06, s * .045, INC)
        c.rect(cx + sg * s * .46 - s * .06, cy - s * .2, cx + sg * s * .46 + s * .06, cy + s * .2, FIG, r=s * .04)  # ear flares
        c.disk(cx + sg * s * .46, cy, s * .05, INC)
    c.poly([(cx - s * .12, cy - s * .04), (cx + s * .12, cy - s * .04), (cx + s * .16, cy + s * .16), (cx - s * .16, cy + s * .16)], FIG + 5)
    c.rect(cx - s * .28, cy + s * .18, cx + s * .28, cy + s * .26, FIG)          # upper lip
    for i in range(5):                                                         # fangs
        fx = cx - s * .2 + i * s * .1
        c.poly([(fx - s * .03, cy + s * .26), (fx + s * .03, cy + s * .26), (fx, cy + s * .37)], FIG + 10)


def boss(c):
    c.rect(0, 0, c.w, c.h, RIM)
    mask(c, c.w / 2, c.h / 2, c.h * .95)
    for sg in (-1, 1):
        scroll(c, c.w / 2 + sg * 17, c.h / 2, 3.5, sg)


def panel(c):
    c.rect(0, 0, c.w, c.h, RIM)
    c.rect(3, 3, c.w - 3, c.h - 3, FIELD)
    for i in range(2):
        for j in range(2):
            glyph(c, 5 + i * 28, 5 + j * 28, 31 + i * 28, 31 + j * 28, (i + 2 * j + 2) % 6)


def pier(c):
    W, Hh = c.w, c.h
    c.rect(0, 0, W, Hh, RIM)
    xband(c, 3, 3, W - 3, 11); xband(c, 3, Hh - 11, W - 3, Hh - 3)
    xband(c, 3, 11, 11, Hh - 11); xband(c, W - 11, 11, W - 3, Hh - 11)
    c.rect(11, 11, W - 11, Hh - 11, RIM - 30); c.rect(13, 13, W - 13, Hh - 13, FIELD)
    for i, k in enumerate((1, 4, 0)):                          # top register: glyphs
        glyph(c, 16 + i * 22, 16, 36 + i * 22, 38, k)
    c.rect(13, 41, W - 13, 44, RIM - 30)
    argonian(c, W / 2 - 6, 200, 152, 1)                          # warden, facing the passage
    c.rect(13, 203, W - 13, 206, RIM - 30)
    for j in range(2):
        for i in range(3):
            glyph(c, 16 + i * 22, 210 + j * 33, 36 + i * 22, 240 + j * 33, (i + 3 * j + 2) % 6)


def glintel(c):
    W, Hh = c.w, c.h
    c.rect(0, 0, W, Hh, RIM)
    c.rect(3, 3, W - 3, Hh - 3, FIELD)
    for i in range(6):
        glyph(c, 6 + i * 25.5, 6, 28 + i * 25.5, 27, (i * 5 + 1) % 6)
    body = [(6 + t * (W - 12), 44 + 7 * math.sin(t * math.pi * 3)) for t in np.linspace(0, 1, 60)]
    c.poly(thick(body, 13, 13), FIG - 10)                       # plumed serpent body
    for t in np.linspace(.03, .97, 22):
        x = 6 + t * (W - 12); y = 44 + 7 * math.sin(t * math.pi * 3)
        c.arc(x, y + 2, 3.2, 200, 340, INC + 20, .9)
        c.poly([(x - 2, y - 6), (x + 2, y - 6), (x + 4, y - 12), (x, y - 10)], FIG)
    xband(c, 3, Hh - 9, W - 3, Hh - 3, seg=9)


def gboss(c):
    W, Hh = c.w, c.h
    c.rect(0, 0, W, Hh, RIM)
    c.rect(3, 3, W - 3, Hh - 3, FIELD)
    mask(c, W / 2, Hh / 2, Hh * .92)
    for sg in (-1, 1):
        for k in range(2):
            scroll(c, W / 2 + sg * (48 + k * 24), Hh / 2 - 6 + k * 6, 9, sg)
        c.rect(W / 2 + sg * 34 - 4, 8, W / 2 + sg * 34 + 4, Hh - 8, FIG - 15, r=2)
        glyph(c, (W - 26 if sg > 0 else 4), 8, (W - 4 if sg > 0 else 26), Hh - 8, 2 if sg > 0 else 4)


def tymp(c):
    W, Hh = c.w, c.h
    c.rect(0, 0, W, Hh, FIELD + 20)
    mask(c, W / 2, Hh * .38, Hh * .55)
    for sg in (-1, 1):
        scroll(c, W / 2 + sg * 28, Hh * .34, 6, sg)
    y = Hh * .72                                               # stepped fret band
    pts = []
    for i in range(9):
        x = 4 + i * (W - 8) / 8
        pts += [(x, y), (x, y - 5), (x + 4, y - 5), (x + 4, y + 4), (x + 8, y + 4)]
    c.line(pts, FIG, 2.2)
    c.rect(2, Hh - 8, W - 2, Hh - 2, BAND)


DRAW = {"door": door, "jamb": jamb, "lintel": lintel, "boss": boss, "panel": panel, "pier": pier,
        "glintel": glintel, "gboss": gboss, "tymp": tymp}


def main():
    H = np.zeros((N, N)); MASK = np.zeros((N, N))
    for name, (u0, v0, u1, v1) in ATLAS.items():
        c = Canvas(*SIZE[name]); DRAW[name](c)
        x0, x1 = int(u0 * N), int(u1 * N); r0, r1 = int((1 - v1) * N), int((1 - v0) * N)
        im = c.img.filter(__import__("PIL.ImageFilter", fromlist=["x"]).GaussianBlur(PX * .25))
        H[r0:r1, x0:x1] = np.asarray(im.resize((x1 - x0, r1 - r0), Image.LANCZOS), float) / 255
        MASK[r0:r1, x0:x1] = 1
    hh = H.copy()
    n = N
    noise = ts.noise
    h = hh + (noise(n, 24, 301) - .5) * .05 + (noise(n, 160, 302, oct=2) - .5) * .03
    # worn carving: softened arrises and broken edges on the raised parts
    wear = (noise(n, 48, 303, oct=3) > .7) * (hh > .6) * .12
    h = h - ndimage.gaussian_filter(wear, 3)
    stone = np.array([132, 128, 114], float)[None, None] * (0.84 + .24 * noise(n, 14, 304))[..., None]
    stone *= (0.68 + .42 * hh)[..., None]
    rec = np.clip(.62 - hh, 0, 1) * 2.2                         # recesses
    paint_keep = np.clip((noise(n, 40, 305, oct=3) - .52) * 3, 0, 1) * np.clip(rec, 0, 1) * .35
    ochre = np.array([170, 98, 44], float); teal = np.array([66, 116, 108], float)
    pick = noise(n, 10, 306) > .5
    paint = np.where(pick[..., None], ochre, teal) * (.85 + .2 * noise(n, 32, 307))[..., None]
    col = stone * (1 - paint_keep[..., None]) + paint * paint_keep[..., None]
    grime = np.clip(rec, 0, 1) * .45 + np.clip(.5 - ts.blur(h, 10), 0, 1) * .2
    col = ts.mix(col, np.clip(grime, 0, 1), (62, 60, 50))
    ts.save("carved", col, np.clip(h, 0, 1), 10.0)
    import json
    json.dump({"atlas": ATLAS, "size": SIZE}, open(os.path.join(ts.OUT, "carved_atlas.json"), "w"), indent=1)
    print("carved ok")


if __name__ == "__main__":
    main()
