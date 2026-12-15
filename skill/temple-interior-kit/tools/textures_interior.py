"""Procedural texture sets for the lived-in temple-city interior kit (no external assets).

  python3 textures_interior.py <outdir>

Writes <name>.png (albedo) + <name>_n.png (tangent normal, OpenGL +Y) for the 8 interior
materials, and joints.json (stone bond layout, used by the kit builder to cut real joints).
1024 px per 256 Skyrim units for the tiling sets. UV conventions (see kitlib.py):
  int_stone / int_floor / int_ceiling / int_wood / int_metal : world box projection, tile per 256u
  int_frieze / int_paint : tile along the band (u), fitted to the band height (v 0..1)
  int_relief             : fitted to the whole face (0..1), the carved hero panel
int_floor is drawn with the cell edge at u,v = 0.5 (kit slabs are centred on their origin), so
the inlaid border runs along slab edges and the medallion sits on the slab centre.
"""
import numpy as np
from PIL import Image, ImageDraw
import os, sys, json, math
import texlib
from texlib import noise, norm01, blur, bond, record_joints, stone_field, stone_color, mix, streaks, save

texlib.OUT = sys.argv[1] if len(sys.argv) > 1 else "textures"
os.makedirs(texlib.OUT, exist_ok=True)
N = 1024

GOLD = (184, 142, 66)
TEAL = (58, 118, 108)
RED = (126, 56, 42)
CREAM = (204, 194, 166)


def paint_layer(col, mask, colour, n, seed, wear=.45):
    """Lay worn paint: mask * (patchy survival), slight brightness noise."""
    keep = np.clip((noise(n, 40, seed, oct=4) - wear * .55) * 3.2, 0, 1)
    c = np.array(colour, float)[None, None] * (0.86 + .22 * noise(n, 64, seed + 1, oct=3))[..., None]
    m = (np.clip(mask, 0, 1) * keep)[..., None]
    return col * (1 - m) + c * m


def stone():
    """Wall ashlar: warm limestone courses (64u), remnants of limewash, soot and hand grime."""
    n = N
    ids, t = bond(n, 4, 170, 400, 121)
    record_joints('int_stone', ids, 4)
    h, wid, prof = stone_field(ids, t, warp=2.2, joint=2.0, bevel=16, seed=130, cracks=0)
    col = stone_color((146, 140, 124), .24, n, h, prof, t[wid], 131)
    wash = np.clip((noise(n, 6, 132) - .42) * 3, 0, 1) * np.clip(prof * 1.4, 0, 1) * .55
    col = mix(col, wash, CREAM)
    cav = np.clip(1 - blur(h, 5) * 1.5, 0, 1)
    col = mix(col, cav * .35 + streaks(n, 133) * .16, (74, 62, 46))
    col *= (1 + (noise(n, 128, 137, oct=2) - .5) * .2)[..., None]
    col *= np.clip(blur(h, 2.5) * 1.3, .45, 1)[..., None]
    j = prof == 0
    col[j] = np.array([62, 52, 40]) * (0.8 + .4 * noise(n, 64, 135, oct=2)[j, None])
    return col, h, 5.5


def floor():
    """Polished flagstones with an inlaid terracotta border on the cell edge (u,v = .5), thin
    gilt lines either side, and a round inlaid medallion on the cell centre (u,v = 0)."""
    n = N
    ids, t = bond(n, 4, 190, 330, 141)
    h, wid, prof = stone_field(ids, t, warp=1.6, joint=2.2, bevel=7, seed=140, cracks=0)
    col = stone_color((142, 136, 122), .2, n, h, prof, t[wid], 142)
    col = mix(col, np.clip(1 - blur(h, 5) * 1.5, 0, 1) * .3, (84, 72, 56))
    j = prof == 0
    col[j] = np.array([58, 50, 40])
    yy, xx = np.mgrid[0:n, 0:n] / n
    de = np.minimum(np.abs(xx - .5), np.abs(yy - .5))          # distance to cell edge
    band = de < .045
    line = (np.abs(de - .058) < .006)
    rr = np.hypot(np.minimum(xx, 1 - xx), np.minimum(yy, 1 - yy))   # distance to cell centre
    ang = np.arctan2(np.where(yy < .5, yy, yy - 1), np.where(xx < .5, xx, xx - 1))
    disc = rr < .17
    ring = (np.abs(rr - .15) < .012) | (np.abs(rr - .075) < .008)
    petals = (rr < .135) & (rr > .085) & (np.cos(ang * 8) > .25)
    terr = np.array([132, 74, 52]) * (0.82 + .3 * noise(n, 24, 143))[..., None]
    dark = np.array([70, 62, 54]) * (0.85 + .3 * noise(n, 32, 144))[..., None]
    col[band] = terr[band]
    col[disc] = dark[disc]
    col[petals] = terr[petals]
    gilt = np.array(GOLD) * (0.7 + .4 * noise(n, 48, 145, oct=3))[..., None]
    g = line | ring
    col[g] = gilt[g]
    flat = band | disc | line
    h = np.where(flat, .62 + noise(n, 64, 146, oct=3) * .05, h)
    h = np.where(g, .7, h)
    edge = (np.abs(de - .045) < .003) | (np.abs(rr - .17) < .003)
    h[edge] = .3; col[edge] = [52, 44, 36]
    # wear: polished paths, dust in the low spots
    worn = np.clip((noise(n, 3, 147) - .4) * 2, 0, 1)[..., None]
    col = col * (1 - worn * .12) + np.array([170, 158, 136]) * worn * .12
    col *= np.clip(blur(h, 2.5) * 1.3 + .1, .5, 1.02)[..., None]
    return col, h, 3.5


def ceiling():
    """Lime stucco between the joists: trowel marks, hairline cracks, soot from lamps."""
    n = N
    tro = noise(n, 12, 150) * .5 + noise(n, 96, 151, oct=3) * .3
    crack = (np.abs(noise(n, 5, 152, oct=5) - .5) < .003) & (noise(n, 3, 156) > .55)
    h = .6 + tro * .25 - crack * .35
    col = np.array([198, 182, 150], float)[None, None] * (0.8 + .28 * norm01(noise(n, 10, 153)))[..., None]
    soot = np.clip((noise(n, 4, 154) - .5) * 3, 0, 1) * .5
    col = mix(col, soot, (72, 60, 48))
    patch = np.clip((noise(n, 9, 155) - .68) * 8, 0, 1)             # fallen stucco -> stone
    col = mix(col, patch * .85, (128, 116, 96))
    h -= patch * .18
    col[crack] = [70, 58, 46]
    col *= np.clip(blur(h, 2) * 1.2 + .3, .5, 1.05)[..., None]
    return col, h, 3.0


def _draw(n, fn, S=3):
    img = Image.new("L", (n * S, n * S), 0)
    fn(ImageDraw.Draw(img), n * S)
    return np.asarray(img.resize((n, n), Image.LANCZOS), float) / 255


def frieze():
    """Carved and painted glyph band: 4 cartouches per tile (step-fret spiral, serpent eye,
    bar-and-dot numeral, woven mat) between gilded rails; teal / red grounds."""
    n = N

    def art(d, W):
        u = lambda v: int(v * W)
        R = lambda a, b, c, e, f: d.rectangle([u(a), u(b), u(c), u(e)], fill=f)
        R(0, 0, 1, .09, 255); R(0, .91, 1, 1, 255)
        R(0, .11, 1, .135, 150); R(0, .865, 1, .89, 150)
        for k in range(4):
            x0 = k * .25
            d.rounded_rectangle([u(x0 + .02), u(.19), u(x0 + .23), u(.81)], radius=u(.035), fill=200)
            d.rounded_rectangle([u(x0 + .04), u(.24), u(x0 + .21), u(.76)], radius=u(.02), fill=60)
            cx, cy = x0 + .125, .5
            if k == 0:      # stepped-fret spiral
                p = [(cx - .06, cy + .19), (cx - .06, cy - .17), (cx + .06, cy - .17), (cx + .06, cy + .05),
                     (cx - .01, cy + .05), (cx - .01, cy - .07)]
                d.line([(u(a), u(b)) for a, b in p], fill=230, width=u(.03), joint="curve")
                for s in range(3):
                    R(cx + .0 + s * .022, cy + .19 - s * .045, cx + .075, cy + .215 - s * .045, 230)
            elif k == 1:    # serpent eye
                d.ellipse([u(cx - .07), u(cy - .15), u(cx + .07), u(cy + .15)], fill=225)
                d.ellipse([u(cx - .045), u(cy - .105), u(cx + .045), u(cy + .105)], fill=90)
                d.ellipse([u(cx - .013), u(cy - .095), u(cx + .013), u(cy + .095)], fill=240)
                R(cx - .075, cy + .18, cx + .075, cy + .215, 220)
                R(cx - .075, cy - .215, cx + .075, cy - .18, 220)
            elif k == 2:    # bar-and-dot numeral (13)
                for i in range(2):
                    d.rounded_rectangle([u(cx - .07), u(cy + .02 + i * .1), u(cx + .07), u(cy + .085 + i * .1)],
                                        radius=u(.012), fill=230)
                for i in range(3):
                    ex = cx - .05 + i * .05
                    d.ellipse([u(ex - .02), u(cy - .12), u(ex + .02), u(cy - .04)], fill=235)
                d.arc([u(cx - .05), u(cy - .24), u(cx + .05), u(cy - .12)], 180, 360, fill=220, width=u(.016))
            else:           # woven mat (authority)
                for i in range(-3, 4):
                    d.line([(u(cx - .075), u(cy + i * .07 - .075)), (u(cx + .075), u(cy + i * .07 + .075))],
                           fill=225, width=u(.02))
                    d.line([(u(cx + .075), u(cy + i * .07 - .075)), (u(cx - .075), u(cy + i * .07 + .075))],
                           fill=190, width=u(.02))
                R(x0 + .02, .76, x0 + .23, .81, 200); R(x0 + .02, .19, x0 + .23, .24, 200)
                R(x0 + .02, .19, x0 + .04, .81, 200); R(x0 + .21, .19, x0 + .23, .81, 200)
    hh = _draw(n, art)
    h = blur(hh, 2.2) * .85 + noise(n, 32, 161) * .08 + noise(n, 128, 162, oct=2) * .05
    h -= (noise(n, 64, 163, oct=3) > .76) * (hh > .5) * .2
    yy, xx = np.mgrid[0:n, 0:n] / n
    col = np.array([146, 138, 120], float)[None, None] * (0.8 + .3 * noise(n, 16, 164))[..., None]
    col *= (0.82 + .25 * hh)[..., None]
    rails = (yy < .09) | (yy > .91)
    col = paint_layer(col, rails * (hh > .8), GOLD, n, 165, .35)
    ground = (hh < .4) & ~rails
    k = (xx * 4).astype(int) % 2
    col = paint_layer(col, ground * (k == 0), TEAL, n, 166, .4)
    col = paint_layer(col, ground * (k == 1), RED, n, 167, .4)
    col = paint_layer(col, (hh > .85) & ~rails, GOLD, n, 168, .75)
    col = mix(col, np.clip(1 - blur(h, 6) * 1.25, 0, 1) * .4, (56, 46, 36))
    col *= np.clip(blur(h, 2.5) * .7 + .55, .45, 1.1)[..., None]
    return col, h, 8.0


def relief():
    """Hero wall panel: a carved sun-serpent disc (glyph ring, rope ring, rays, a serpent mask
    with slit pupils and fangs) in a beaded square frame with corner scrolls; gilt, teal and
    red paint survive in the hollows."""
    n = N
    cx = cy = .5

    def art(d, W):
        u = lambda v: int(v * W)
        C = lambda r, f, x=cx, y=cy: d.ellipse([u(x - r), u(y - r), u(x + r), u(y + r)], fill=f)
        d.rectangle([0, 0, W, W], fill=70)
        d.rectangle([0, 0, W, u(.05)], fill=255); d.rectangle([0, u(.95), W, W], fill=255)
        d.rectangle([0, 0, u(.05), W], fill=255); d.rectangle([u(.95), 0, W, W], fill=255)
        for i in range(16):
            t = .08 + i * .056
            for (x, y) in ((t, .075), (t, .925), (.075, t), (.925, t)):
                C(.016, 170, x, y)
        for (x, y, a0) in ((.14, .14, 90), (.86, .14, 180), (.86, .86, 270), (.14, .86, 0)):
            d.arc([u(x - .055), u(y - .055), u(x + .055), u(y + .055)], a0, a0 + 280, fill=215, width=u(.02))
            C(.016, 215, x, y)
        C(.43, 235); C(.405, 95)
        for i in range(20):                                   # glyph ring
            a = 2 * math.pi * (i + .5) / 20
            r0, r1, da = .335, .395, .105
            pts = [(cx + r * math.cos(a + s), cy + r * math.sin(a + s)) for r, s in
                   ((r0, -da), (r1, -da), (r1, da), (r0, da))]
            d.polygon([(u(x), u(y)) for x, y in pts], fill=215)
            mx, my = cx + .365 * math.cos(a), cy + .365 * math.sin(a)
            if i % 2:
                C(.014, 110, mx, my)
            else:
                d.line([(u(cx + .345 * math.cos(a)), u(cy + .345 * math.sin(a))),
                        (u(cx + .385 * math.cos(a)), u(cy + .385 * math.sin(a)))], fill=110, width=u(.012))
        C(.325, 240); C(.30, 100)
        for i in range(48):                                   # rope ring
            a = 2 * math.pi * i / 48
            C(.011, 60, cx + .3125 * math.cos(a), cy + .3125 * math.sin(a))
        for i in range(8):                                    # rays
            a = 2 * math.pi * i / 8 + math.pi / 8
            w = .16 if i % 2 == 0 else .10
            tip = .295 if i % 2 == 0 else .27
            pts = [(cx + .185 * math.cos(a - w), cy + .185 * math.sin(a - w)),
                   (cx + tip * math.cos(a), cy + tip * math.sin(a)),
                   (cx + .185 * math.cos(a + w), cy + .185 * math.sin(a + w))]
            d.polygon([(u(x), u(y)) for x, y in pts], fill=225)
        C(.20, 245); C(.18, 130)
        # serpent mask
        d.rounded_rectangle([u(cx - .13), u(cy - .115), u(cx + .13), u(cy - .085)], radius=u(.012), fill=235)
        for sx in (-1, 1):
            ex = cx + sx * .07
            d.ellipse([u(ex - .05), u(cy - .075), u(ex + .05), u(cy + .005)], fill=240)
            d.ellipse([u(ex - .034), u(cy - .06), u(ex + .034), u(cy - .01)], fill=80)
            d.ellipse([u(ex - .009), u(cy - .058), u(ex + .009), u(cy - .012)], fill=250)
        d.polygon([(u(cx - .02), u(cy - .02)), (u(cx + .02), u(cy - .02)), (u(cx + .035), u(cy + .04)),
                   (u(cx - .035), u(cy + .04))], fill=225)
        C(.008, 70, cx - .014, cy + .028); C(.008, 70, cx + .014, cy + .028)
        d.rounded_rectangle([u(cx - .11), u(cy + .055), u(cx + .11), u(cy + .115)], radius=u(.02), fill=235)
        d.rectangle([u(cx - .095), u(cy + .068), u(cx + .095), u(cy + .102)], fill=60)
        for i in range(6):
            tx = cx - .085 + i * .034
            d.polygon([(u(tx - .012), u(cy + .068)), (u(tx + .012), u(cy + .068)), (u(tx), u(cy + .1))], fill=240)
        d.line([(u(cx), u(cy + .1)), (u(cx), u(cy + .15)), (u(cx - .025), u(cy + .17))], fill=230, width=u(.014))
        d.line([(u(cx), u(cy + .15)), (u(cx + .025), u(cy + .17))], fill=230, width=u(.014))
    hh = _draw(n, art)
    h = blur(hh, 2.6) + noise(n, 32, 170) * .05 + noise(n, 128, 171, oct=2) * .03
    h -= (noise(n, 64, 172, oct=3) > .76) * (hh > .6) * .22
    yy, xx = np.mgrid[0:n, 0:n] / n
    rr = np.hypot(xx - .5, yy - .5)
    col = np.array([146, 138, 120], float)[None, None] * (0.8 + .3 * noise(n, 16, 173))[..., None]
    col *= (0.8 + .28 * hh)[..., None]
    low = hh < .5
    col = paint_layer(col, low & (rr > .30) & (rr < .41), TEAL, n, 174, .35)
    col = paint_layer(col, low & (rr > .18) & (rr < .30), RED, n, 175, .35)
    col = paint_layer(col, low & (rr < .18), TEAL, n, 176, .5)
    col = paint_layer(col, low & (rr > .43), RED, n, 177, .55)
    hi = hh > .86
    col = paint_layer(col, hi & ((np.abs(rr - .417) < .02) | (np.abs(rr - .3125) < .02) | (np.abs(rr - .19) < .015)),
                      GOLD, n, 178, .3)
    col = paint_layer(col, hi & (rr > .185) & (rr < .30), GOLD, n, 179, .5)
    col = paint_layer(col, hi & (rr < .17), GOLD, n, 180, .6)
    col = mix(col, np.clip(1 - blur(h, 6) * 1.25, 0, 1) * .45, (56, 46, 36))
    col *= np.clip(blur(h, 3) * .7 + .55, .45, 1.1)[..., None]
    return col, h, 9.0


def paint():
    """Painted dado band (fitted to the band height): red-ochre plaster, a cream border with a
    dark-red stepped fret along the top, dark base line; scuffed and chipped low down."""
    n = N
    yy, xx = np.mgrid[0:n, 0:n] / n          # yy 0 = top of the band
    tro = noise(n, 14, 190) * .5 + noise(n, 128, 191, oct=3) * .3
    h = .6 + tro * .16
    col = np.array(RED, float)[None, None] * (0.78 + .34 * norm01(noise(n, 9, 192)))[..., None]
    border = (yy > .06) & (yy < .26)
    cream = np.array(CREAM, float) * (0.84 + .2 * noise(n, 20, 193))[..., None]
    col[border] = cream[border]
    u = (xx * 8) % 1; v = (yy - .06) / .2
    fret = border & (((v > .2) & (v < .8) & (u > .1) & (u < .25)) | ((v > .2) & (v < .38) & (u > .1) & (u < .75)) |
                     ((v > .2) & (v < .8) & (u > .6) & (u < .75)) | ((v > .62) & (v < .8) & (u > .4) & (u < .75)) |
                     ((v > .45) & (v < .8) & (u > .4) & (u < .52)))
    col[fret] = np.array([112, 40, 30]) * (0.85 + .3 * noise(n, 40, 194)[fret, None])
    lines = (yy < .045) | ((yy > .275) & (yy < .3)) | (yy > .95)
    col[lines] = np.array([58, 36, 28]) * (0.8 + .4 * noise(n, 40, 195)[lines, None])
    # wear grows toward the floor: chips through to stone, pale scuffs, dirt at the bottom
    low = np.clip((yy - .45) * 1.8, 0, 1)
    chip = np.clip((noise(n, 28, 196, oct=4) - .70 + low * .16) * 9, 0, 1)
    col = mix(col, chip, (150, 138, 114))
    h -= chip * .14
    scuff = np.clip((noise(n, 60, 197, oct=2) - .6) * 4, 0, 1) * low * .5
    col = mix(col, scuff, (190, 150, 128))
    col = mix(col, np.clip((yy - .8) * 4, 0, 1) * .5, (60, 50, 40))
    crack = (np.abs(noise(n, 6, 198, oct=5) - .5) < .003) & (noise(n, 3, 199) > .6)
    col[crack] = [60, 40, 30]; h[crack] -= .25
    col *= np.clip(blur(h, 2) * 1.1 + .35, .5, 1.05)[..., None]
    return col, h, 3.0


def wood():
    """Dark adzed hardwood (grain runs along v): beams, joists, door planks."""
    n = 512
    yy, xx = np.mgrid[0:n, 0:n].astype(float)
    wob = noise(n, 4, 200) * 26
    grain = np.sin((xx + wob) / 1.7) * .5 + .5
    fine = noise(n, 128, 201, oct=2)
    adze = norm01(blur(noise(n, 10, 202, oct=2), 6))
    h = .55 + grain * .12 + adze * .25 + fine * .06
    split = (np.abs(np.sin((xx + wob) / 1.7 * .08 + 1.3)) < .02) & (noise(n, 6, 204) > .62)
    h[split] -= .3
    col = np.array([82, 56, 36], float)[None, None] * (0.66 + .3 * grain + .22 * adze)[..., None]
    col *= (0.9 + .2 * fine)[..., None]
    col[split] = [26, 17, 10]
    return col, blur(h, .8), 4.0


def metal():
    """Aged gilded bronze: hammered, tarnished, verdigris in the hollows."""
    n = 512
    ham = norm01(blur(noise(n, 40, 210, oct=2), 3))
    h = .5 + ham * .4 + noise(n, 128, 211, oct=2) * .06
    col = np.array(GOLD, float)[None, None] * (0.62 + .5 * ham)[..., None]
    tarn = np.clip((noise(n, 8, 212) - .45) * 2.5, 0, 1) * .55
    col = mix(col, tarn, (84, 60, 34))
    verd = np.clip((noise(n, 14, 213, oct=4) - .66) * 7, 0, 1) * (1 - ham) * .9
    col = mix(col, verd, (70, 128, 108))
    return col, h, 4.0


for name, fn in [("int_stone", stone), ("int_floor", floor), ("int_frieze", frieze), ("int_relief", relief),
                 ("int_ceiling", ceiling), ("int_wood", wood), ("int_paint", paint), ("int_metal", metal)]:
    col, h, s = fn()
    save(name, col, h, s)
    print(name, "ok", flush=True)
json.dump(texlib.JOINTS, open(os.path.join(texlib.OUT, "joints.json"), "w"), indent=1)
