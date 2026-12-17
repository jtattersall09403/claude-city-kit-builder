"""Interior-only texture sets (the stone, wood, mortar and the exterior carved atlas come from the
vendored textures_stone.py and textures_carved.py, so inside and outside are the same stone).

    python3 textures_interior.py <texdir> [names...]      # wood plaster paint scales icarved

Run it after textures_stone.py: its wood replaces the stone set's.

All maps are Skyrim-grade: 2048 px per 256 u cell for the tiling sets (8 px per unit, the density
of common 2K overhauls), the carved atlas 4096 px. Each set: <name>.png (albedo), <name>_n.png
(tangent normal, OpenGL +Y); the carved atlas also <name>_h.png (height, displaced into geometry
by kitlib) and icarved_atlas.json (its regions).

  wood      smoke-darkened marsh hardwood, grain along V: uneven rings round knots, pores, checks,
            adze scallops (2048 px native; replaces the stone set's 512 px wood)
  plaster   lime plaster over stone: trowel sweeps, sand grain, hairline crazing, hand grime
  paint     a painted band, 2048x512 (u tiles along the band every 256 u, v spans its 64 u height):
            red-ochre borders, Tsonac sky-blue ground, Hist leaves and eggs on a root cord.
            Fade variants share the one mesh: paint (fresh), paint_faded, paint_ghost
  scales    serpent skin for the serpent statues (u along the body every 64 u, v round it,
            the belly plates at v 0.4-0.6)
  icarved   Stone-Sleeper carving (Tsonac): the Sleeping Hist roundel, a stele, and tiling bands
            (glyph blocks, root braid, egg clutch, serpent scales), with faint mineral paint in
            the recesses; fade variants icarved_faded, icarved_ghost
"""
import math, os, sys, json
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

OUT = sys.argv[1] if len(sys.argv) > 1 else "textures"
os.makedirs(OUT, exist_ok=True)
HI = 2048
PH = HI // 4                       # the painted band is 256 u along by 64 u across
FADES = {"": 0.0, "_faded": 0.55, "_ghost": 0.85}          # share of pigment lost

# Stone-Sleeper palette: mineral pigments on lime
LIME = (214, 205, 184)
OCHRE = (176, 128, 58)
RED = (138, 58, 40)
BLUE = (92, 150, 170)           # the Stone-Sleepers' own sky blue
GREEN = (74, 118, 84)
SOOT = (40, 34, 30)


def gn(n, s, seed, wrap=True):
    """Gaussian-filtered white noise, unit std (periodic if wrap)."""
    g = ndimage.gaussian_filter(np.random.default_rng(seed).standard_normal((n, n)), s, mode="wrap" if wrap else "reflect")
    return g / (g.std() + 1e-9)


def gn2(h, w, s, seed):
    g = ndimage.gaussian_filter(np.random.default_rng(seed).standard_normal((h, w)), s, mode="wrap")
    return g / (g.std() + 1e-9)


def normal_map(h, strength, wrap=True):
    mode = "wrap" if wrap else "nearest"
    dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * strength if wrap else ndimage.sobel(h, 1, mode=mode) * strength / 4
    dy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * strength if wrap else ndimage.sobel(h, 0, mode=mode) * strength / 4
    l = np.sqrt(dx * dx + dy * dy + 1)
    n = np.stack([-dx / l, dy / l, 1 / l], -1)
    return ((n * .5 + .5) * 255).clip(0, 255).astype(np.uint8)


def write(name, rgb, h=None, strength=4.0, wrap=True, height=False):
    Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8)).save(os.path.join(OUT, name + ".png"))
    if h is not None:
        Image.fromarray(normal_map(h, strength, wrap)).save(os.path.join(OUT, name + "_n.png"))
        if height:
            hh = (h - h.min()) / (np.ptp(h) + 1e-9)
            Image.fromarray((hh * 255).astype(np.uint8)).save(os.path.join(OUT, name + "_h.png"))
    print(name, "ok")


# ------------------------------------------------------------------ plaster
def plaster_field(n=HI, seed=700):
    """Height and albedo of lime plaster (periodic)."""
    yy, xx = np.mgrid[0:n, 0:n] / n
    # trowel sweeps: overlapping shallow arcs, each a smooth ridge where the float lifted
    h = gn(n, 90, seed) * .5 + gn(n, 30, seed + 1) * .25
    for k in range(60):
        r = np.random.default_rng(seed + 10 + k)
        cx, cy, rad = r.random(), r.random(), .05 + .09 * r.random()
        d = np.hypot((xx - cx + .5) % 1 - .5, (yy - cy + .5) % 1 - .5)
        h += .35 * np.exp(-((d - rad) / .004) ** 2) * (d < rad * 1.15) * r.random()
    grain = gn(n, .8, seed + 2) * .6 + gn(n, 1.8, seed + 3) * .4
    pits = np.clip(gn(n, 1.1, seed + 4) - 2.3, 0, 1)
    # hairline crazing: thin lines from the ridges of a cellular field
    cell = gn(n, 22, seed + 5)
    craze = np.exp(-(np.abs(cell) / .05) ** 2)
    craze *= np.clip(gn(n, 60, seed + 6) - .6, 0, 1)
    h = h * .05 + grain * .012 - pits * .05 - craze * .03
    lum = 1 + gn(n, 70, seed + 7) * .05 + gn(n, 12, seed + 8) * .03 + grain * .035 - pits * .25 - craze * .22
    grime = np.clip(gn(n, 120, seed + 9) * .5 + gn(n, 25, seed + 10) * .2 - .3, 0, 1) * .12
    rgb = np.array(LIME, float)[None, None] * lum[..., None]
    rgb = rgb * (1 - grime[..., None]) + np.array(SOOT, float) * grime[..., None]
    return h, rgb


def plaster():
    h, rgb = plaster_field()
    write("plaster", rgb, h, strength=60.0)


# ------------------------------------------------------------------ painted band
def paint_design(W=HI, H=PH):
    """(pigment rgb, coverage 0..1) of the band design: u along (tiles), v across."""
    img = Image.new("RGB", (W, H), BLUE)
    cov = Image.new("L", (W, H), 255)
    d = ImageDraw.Draw(img)
    v = lambda t: int((1 - t) * H)
    d.rectangle([0, v(1), W, v(.9)], fill=RED); d.rectangle([0, v(.1), W, v(0)], fill=RED)
    for t in (.9, .1):
        d.rectangle([0, v(t) - 10, W, v(t) + 10], fill=SOOT)
    for t in (.84, .16):                                      # thin ochre fillets
        d.rectangle([0, v(t) - 6, W, v(t) + 6], fill=OCHRE)
    # the root cord: two strands winding over and under along the band
    us = np.linspace(0, W, 800)
    for ph, col in ((0, OCHRE), (math.pi, (150, 104, 48))):
        pts = [(u, v(.5 + .2 * math.sin(2 * math.pi * u / (W / 4) + ph))) for u in us]
        d.line(pts, fill=col, width=26, joint="curve")
    # Hist leaves and eggs alternating, 8 per 256 u
    step = W / 8
    for i in range(8):
        cx = (i + .5) * step
        if i % 2 == 0:                                        # Hist leaf: pointed oval with a midrib
            pts = [(cx + .32 * step * math.cos(a) * (1 - .25 * abs(math.sin(a))),
                    v(.5 + .26 * math.sin(a))) for a in np.linspace(0, 2 * math.pi, 64)]
            d.polygon(pts, fill=GREEN, outline=SOOT)
            d.line([(cx - .3 * step, v(.5)), (cx + .3 * step, v(.5))], fill=OCHRE, width=10)
        else:                                                 # egg in its sap ring
            d.ellipse([cx - .2 * step, v(.72), cx + .2 * step, v(.28)], fill=OCHRE)
            d.ellipse([cx - .15 * step, v(.68), cx + .15 * step, v(.32)], fill=LIME)
    return np.asarray(img, float), np.asarray(cov, float) / 255


def paint():
    h, plas = plaster_field(seed=720)
    h, plas = h[:PH], plas[:PH]
    pig, _ = paint_design()
    pig = ndimage.gaussian_filter(pig, (1.2, 1.2, 0))         # brushed, not printed
    for suf, loss in FADES.items():
        # pigment lost in patches (flaking, rubbed where hands and shoulders pass, chalky fade)
        keep = (gn(HI, 40, 731) * .6 + gn(HI, 9, 732) * .3 + gn(HI, 2, 733) * .1)[:PH]
        keep = np.clip((keep + 1.6 - 2.2 * loss) * 1.4, 0, 1)
        fade = .12 + .5 * loss                               # chalking: towards lime and grey
        p = pig * (1 - fade) + np.array(LIME, float) * fade
        lum = (p * [.3, .59, .11]).sum(-1, keepdims=True)
        p = lum + (p - lum) * (1 - .6 * loss)
        p *= (1 + gn(HI, 3, 734)[:PH, :, None] * .04)
        rgb = plas * (1 - keep[..., None]) + p * keep[..., None] * (plas / np.array(LIME, float)) ** .5
        hh = h + keep * .004                                  # the paint film is a hair proud
        write("paint" + suf, rgb, hh, strength=60.0)


# ------------------------------------------------------------------ wood
def wood():
    """Smoke-darkened marsh hardwood at native 2048 px, grain along V (kitlib lays V along each
    member's long axis). Irregular growth rings bent round knots and arched (flat-sawn cathedral
    figure), open pores in dashes, drying checks, raised latewood where the soft wood has worn,
    adze scallops across the grain, greyed and polished patches. Replaces the stone set's 512 px wood."""
    n = HI
    yy, xx = np.mgrid[0:n, 0:n].astype(float)
    X, Y = xx / n, yy / n
    # ring coordinate: across the grain, bent by low-frequency warp, knots and cathedral arches
    warp = gn(n, 220, 801) * .008 + gn(n, 60, 802) * .0009
    t = X + warp
    for k in range(4):                                              # cathedral figure, periodic in V
        r = np.random.default_rng(810 + k)
        cx, amp, per = r.random(), .03 + .05 * r.random(), 1
        dx = (X - cx + .5) % 1 - .5
        t += amp * np.exp(-(dx / (.05 + .06 * r.random())) ** 2) * np.cos(2 * np.pi * (per * Y + r.random()))
    knots = np.zeros((n, n))
    for k in range(6):
        r = np.random.default_rng(830 + k)
        cx, cy, rad = r.random(), r.random(), (.006 + .012 * r.random())
        dx = (X - cx + .5) % 1 - .5; dy = ((Y - cy + .5) % 1 - .5) / 2.6
        d = np.hypot(dx, dy)
        t += rad * 1.6 * np.sign(dx) * np.exp(-(d / (rad * 3.5)) ** 2)   # rings flow round the knot
        knots = np.maximum(knots, np.clip(1 - d / rad, 0, 1))
    rings = 64                                                       # rings per tile (periodic)
    ph = t * rings
    ph = ph + .35 * np.sin(ph * .37 + 1.3) + .25 * np.sin(ph * .113 + 4.0)   # uneven spacing
    f = ph % 1
    late = np.clip((f - .72) / .28, 0, 1) ** 1.5 * np.clip((1 - f) / .06, 0, 1)   # sharp latewood band
    late *= .65 + .35 * np.clip(gn(n, 30, 840) * .5 + .5, 0, 1)
    pores = ndimage.gaussian_filter(np.random.default_rng(841).standard_normal((n, n)), (7, .7), mode="wrap")
    pores = np.clip((pores / pores.std() - 1.9) * 1.2, 0, 1) * (1 - late * .6)
    checks = ndimage.gaussian_filter(np.random.default_rng(842).standard_normal((n, n)), (60, .6), mode="wrap")
    checks = np.clip((np.abs(checks / checks.std()) - 2.7) * 3, 0, 1) * np.clip(gn(n, 50, 843) - .3, 0, 1)
    adze = (1 - np.abs(np.cos(np.pi * (Y * 28 + gn(n, 60, 844) * .25)))) ** 2    # scallops across grain
    adze *= np.clip(gn(n, 90, 845) * .5 + .6, 0, 1)
    fine = gn(n, 1.2, 846)
    h = .5 + late * .10 - pores * .07 - checks * .35 - adze * .06 + fine * .012 + gn(n, 120, 847) * .05 - knots * .05
    # colour: dark red-brown, smoke-browned, greyed where dry, polished where hands pass
    base = np.array([92, 62, 42], float)
    lum = .88 + gn(n, 200, 850) * .07 + gn(n, 18, 851) * .035 - late * .30 - pores * .25 - checks * .45 \
        - knots * .35 + fine * .025 + adze * .05
    col = base[None, None] * lum[..., None]
    strip = gn(n, 80, 852)                                           # streaks along the grain
    strip = ndimage.gaussian_filter(strip, (40, 2), mode="wrap"); strip /= strip.std()
    col *= (1 + strip * .06)[..., None]
    grey = np.clip(gn(n, 140, 853) * .6 - .35, 0, 1) * .45
    col = col * (1 - grey[..., None]) + np.array([104, 96, 86], float) * grey[..., None] * lum[..., None]
    soot = np.clip(gn(n, 100, 854) * .5 - .2, 0, 1) * .3
    col = col * (1 - soot[..., None]) + np.array(SOOT, float) * soot[..., None]
    write("wood", col, h, strength=26.0)


# ------------------------------------------------------------------ serpent skin
def scales():
    n = HI
    yy, xx = np.mgrid[0:n, 0:n].astype(float)
    U = xx / n * 8                                            # 8 scale columns per tile along the body
    V = yy / n * 16
    row = np.floor(V); off = (row % 2) * .5
    fu = (U + off) % 1 - .5; fv = V % 1 - .5
    d = np.hypot(fu * 1.0, fv * 1.4)
    dome = np.clip(1 - d / .62, 0, 1) ** .6                  # overlapping domed scales
    keel = np.exp(-(fu / .05) ** 2) * (fv > -.3) * .15        # a keel down each
    belly = (np.abs(yy / n - .5) < .1)
    plates = 1 - np.abs(((xx / n * 24) % 1) - .5) * 2        # wide belly plates across
    h = np.where(belly, np.clip(plates * 1.4, 0, 1) * .8, dome + keel) * .6 + gn(n, 1.2, 760) * .02
    dorsal = .5 + .5 * np.sin(xx / n * 2 * np.pi * 2 + gn(n, 60, 761) * .8)
    base = np.array((96, 104, 74), float) * (1 - dorsal[..., None] * .3) + np.array((150, 140, 96), float) * dorsal[..., None] * .3
    rgb = np.where(belly[..., None], np.array((176, 160, 112), float), base)
    rgb = rgb * (.72 + .38 * h)[..., None] * (1 + gn(n, 6, 762) * .05)[..., None]
    lum = (rgb * [.3, .59, .11]).sum(-1, keepdims=True)
    rgb = lum + (rgb - lum) * .45                             # carved and once painted, now worn to stone
    rgb = rgb * .5 + np.array((168, 162, 148), float) * .5 * (.8 + .3 * h[..., None])
    write("scales", rgb, h, strength=10.0)


# ------------------------------------------------------------------ Stone-Sleeper carving atlas
NA = 4096
# region: (u0, v0, u1, v1) in UV, v up; SIZE: the face it fits, in units. Bands tile along u
# (one 256 u module per atlas width), so a frieze runs on unbroken from piece to piece.
ATLAS = {"glyphs": (0, 0, 1, .15625), "roots": (0, .15625, 1, .234375), "eggs": (0, .234375, 1, .3125),
         "scales": (0, .3125, 1, .375), "hist": (0, .375, .625, 1), "stele": (.625, .375, .8125, 1),
         "glyph": (.8125, .375, 1, .5625), "eye": (.8125, .5625, 1, .75)}
SIZE = {"glyphs": (256, 40), "roots": (256, 20), "eggs": (256, 20), "scales": (256, 16), "hist": (112, 112),
        "stele": (60, 200), "glyph": (48, 48), "eye": (48, 48)}
BANDS = {"glyphs", "roots", "eggs", "scales"}
# relief levels (1 = the stone's surface)
FIELD, LOW, MID, HIGH, RIM = .30, .55, .75, .92, 1.0


class Can:
    """Drawing canvas for one region, in units (origin top-left, y down)."""
    def __init__(self, w_px, h_px, w_u, h_u):
        self.k = w_px / w_u
        self.img = Image.new("F", (w_px, h_px), FIELD)
        self.paint = Image.new("L", (w_px, h_px), 0)          # 1: blue, 2: red, 3: ochre, 4: green
        self.d = ImageDraw.Draw(self.img); self.pd = ImageDraw.Draw(self.paint)

    def P(self, pts):
        return [(x * self.k, y * self.k) for x, y in pts]

    def poly(self, pts, v, pc=None):
        self.d.polygon(self.P(pts), fill=v)
        if pc:
            self.pd.polygon(self.P(pts), fill=pc)

    def rect(self, x0, y0, x1, y1, v, r=0, pc=None):
        box = [x0 * self.k, y0 * self.k, x1 * self.k, y1 * self.k]
        (self.d.rounded_rectangle(box, radius=r * self.k, fill=v) if r else self.d.rectangle(box, fill=v))
        if pc:
            (self.pd.rounded_rectangle(box, radius=r * self.k, fill=pc) if r else self.pd.rectangle(box, fill=pc))

    def ell(self, cx, cy, rx, ry, v, pc=None):
        box = [(cx - rx) * self.k, (cy - ry) * self.k, (cx + rx) * self.k, (cy + ry) * self.k]
        self.d.ellipse(box, fill=v)
        if pc:
            self.pd.ellipse(box, fill=pc)

    def line(self, pts, v, w, pc=None):
        self.d.line(self.P(pts), fill=v, width=max(1, int(w * self.k)), joint="curve")
        if pc:
            self.pd.line(self.P(pts), fill=pc, width=max(1, int(w * self.k)), joint="curve")

    def arc(self, cx, cy, r, a0, a1, v, w):
        self.d.arc([(cx - r) * self.k, (cy - r) * self.k, (cx + r) * self.k, (cy + r) * self.k], a0, a1, fill=v,
                   width=max(1, int(w * self.k)))

    def arr(self):
        return np.asarray(self.img, np.float32), np.asarray(self.paint, np.uint8)


def wave(c, x0, x1, y, amp, period, ph, v, w, n=200):
    xs = np.linspace(x0, x1, n)
    c.line([(x, y + amp * math.sin(2 * math.pi * x / period + ph)) for x in xs], v, w)


# --- glyphs: the signs of the Stone-Sleepers, each in a square block
def g_eye(c, x, y, s):          # the closed eye: the Hist sleeps
    c.arc(x, y - s * .05, s * .32, 20, 160, HIGH, s * .07)
    for k in (-2, -1, 0, 1, 2):
        a = math.radians(90 + k * 26)
        c.line([(x + s * .32 * math.cos(a), y - s * .05 + s * .32 * math.sin(a)),
                (x + s * .44 * math.cos(a), y - s * .05 + s * .44 * math.sin(a))], HIGH, s * .05)


def g_serpent(c, x, y, s):      # coiled serpent
    pts = [(x + s * (.06 + .055 * t) * math.cos(t * 1.1), y + s * (.06 + .055 * t) * math.sin(t * 1.1)) for t in np.linspace(0, 6, 80)]
    c.line(pts, HIGH, s * .08)
    hx, hy = pts[-1]
    c.ell(hx + s * .04, hy, s * .07, s * .05, HIGH)


def g_leaf(c, x, y, s):         # Hist leaf
    pts = [(x + s * .3 * math.sin(a) * (1 - .3 * abs(math.cos(a))), y - s * .38 * math.cos(a)) for a in np.linspace(0, 2 * math.pi, 48)]
    c.poly(pts, HIGH)
    c.line([(x, y - s * .36), (x, y + s * .36)], MID, s * .04)
    for k in (-1, 1):
        for t in (-.15, .05, .22):
            c.line([(x, y + s * t), (x + k * s * .17, y + s * (t - .12))], MID, s * .03)


def g_egg(c, x, y, s):          # egg in a sap pool
    c.ell(x, y + s * .26, s * .36, s * .09, MID)
    c.ell(x, y - s * .02, s * .2, s * .28, HIGH)


def g_water(c, x, y, s):
    for k in (-1, 0, 1):
        wave(c, x - s * .34, x + s * .34, y + k * s * .18, s * .05, s * .3, 0, HIGH, s * .06)


def g_xanmeer(c, x, y, s):      # the stepped pyramid with its stair
    for k in range(4):
        w = s * (.4 - .08 * k)
        c.rect(x - w, y + s * (.32 - .16 * k) - s * .14, x + w, y + s * (.32 - .16 * k), HIGH)
    c.rect(x - s * .05, y - s * .3, x + s * .05, y + s * .32, MID)


def g_hand(c, x, y, s):         # the open three-fingered hand with claws
    c.ell(x, y + s * .12, s * .18, s * .16, HIGH)
    for k in (-1, 0, 1):
        a = math.radians(-90 + k * 28)
        x1, y1 = x + s * .42 * math.cos(a), y + s * .12 + s * .42 * math.sin(a)
        c.line([(x + s * .06 * k, y), (x1, y1)], HIGH, s * .08)
        c.poly([(x1 - s * .04, y1), (x1 + s * .04, y1), (x1 + s * .02 * k, y1 - s * .09)], HIGH)
    c.line([(x + s * .16, y + s * .18), (x + s * .36, y + s * .1)], HIGH, s * .07)


def g_tree(c, x, y, s):         # small Hist: trunk, drooping crown, roots
    c.rect(x - s * .05, y - s * .15, x + s * .05, y + s * .25, HIGH)
    c.ell(x, y - s * .2, s * .3, s * .16, HIGH)
    for k in (-1, 1):
        c.line([(x + k * s * .1, y - s * .15), (x + k * s * .34, y + s * .02)], HIGH, s * .05)
        c.line([(x, y + s * .22), (x + k * s * .3, y + s * .36)], HIGH, s * .05)
        c.line([(x, y + s * .22), (x + k * s * .14, y + s * .38)], HIGH, s * .04)


GLYPHS = [g_eye, g_serpent, g_leaf, g_egg, g_water, g_xanmeer, g_hand, g_tree]


def block(c, x0, y0, s, fn, pc=1):
    """A glyph block: raised rim, sunk field (painted), the sign raised in it, a joint each side."""
    c.rect(x0 + .6, y0 + .6, x0 + s - .6, y0 + s - .6, RIM, r=s * .06)
    c.rect(x0 + s * .1, y0 + s * .1, x0 + s * .9, y0 + s * .9, FIELD, r=s * .08, pc=pc)
    fn(c, x0 + s / 2, y0 + s / 2, s)
    c.rect(x0, y0, x0 + .5, y0 + s, LOW)                       # the joint between blocks


def draw_glyphs(c, w, h):
    c.rect(0, 0, w, h, RIM)
    c.rect(0, 0, w, 3, MID, pc=2); c.rect(0, h - 3, w, h, MID, pc=2)
    s = 32
    for i in range(8):
        block(c, i * s, (h - s) / 2, s, GLYPHS[i])


def draw_roots(c, w, h):        # root braid: three strands over and under
    c.rect(0, 0, w, h, FIELD)
    c.rect(0, 0, w, 1.6, RIM); c.rect(0, h - 1.6, w, h, RIM)
    for k, ph in enumerate((0, 2 * math.pi / 3, 4 * math.pi / 3)):
        wave(c, -4, w + 4, h / 2, h * .26, 64, ph, HIGH - .06 * k, h * .22)
    for x in np.arange(8, w, 16):                              # rootlet hairs
        c.line([(x, h * .5), (x + 3, h * .85)], MID - .1, .5)


def draw_eggs(c, w, h):         # the egg clutch: eggs in a sap trough, tied by rootlets
    c.rect(0, 0, w, h, RIM)
    c.rect(0, h * .58, w, h * .92, LOW, pc=3)
    for i in range(16):
        x = (i + .5) * 16
        c.ell(x, h * .5, 6.0, 7.4, HIGH, pc=None)
        c.ell(x - 1.6, h * .38, 1.8, 2.2, RIM)                 # the egg's highlight bulge
        c.line([(x + 6, h * .78), (x + 10, h * .72)], MID, .6)


def draw_scales(c, w, h):
    c.rect(0, 0, w, h, LOW)
    s = 8
    for r in range(int(h / (s * .6)) + 2):
        for i in range(int(w / s) + 2):
            x = i * s + (r % 2) * s / 2; y = r * s * .6
            c.ell(x, y, s * .52, s * .5, MID + .2 * (r % 2 == 0))


def draw_hist(c, w, h):
    """The Sleeping Hist roundel: a ring of three carved steps round the tree (the Hist square of
    Tsonac), the tree with a closed eye in its trunk and its crown folded down in sleep, roots
    reaching to the steps, eggs in the sap pools between them, an egg-bead border."""
    cx = cy = w / 2; R = w / 2 - 1
    c.ell(cx, cy, R, R, RIM)
    for k in range(40):                                        # egg beads round the border
        a = 2 * math.pi * k / 40
        c.ell(cx + (R - 3) * math.cos(a), cy + (R - 3) * math.sin(a), 2.2, 2.6, HIGH)
    for k, lv in enumerate((MID + .1, MID, LOW + .1)):         # the three steps
        r = R - 7 - k * 6
        c.ell(cx, cy, r, r, lv)
    rf = R - 7 - 3 * 6
    c.ell(cx, cy, rf, rf, FIELD, pc=1)
    # roots, spreading to the steps
    for k in range(9):
        a = math.radians(200 + k * 17.5)
        sx = math.cos(a); L = rf + 2
        pts = [(cx + sx * L * t + 2.5 * math.sin(t * 7 + k) * t, cy + 20 + 10 * t * t * (1.2 - abs(sx)) + 2 * math.sin(t * 5 + k * 2))
               for t in np.linspace(0, 1, 40)]
        for j in range(len(pts) - 1):                          # taper towards the tip
            c.line(pts[j:j + 2], MID + .1, (3.4 - 1.4 * (k % 2)) * (1 - .7 * j / len(pts)))
    for k in range(4):                                         # eggs in the sap pools
        a = math.radians(220 + k * 33)
        ex, ey = cx + (rf - 9) * math.cos(a) * .8, cy + 30 + 4 * (k % 2)
        c.ell(ex, ey + 2.5, 5.5, 2.0, LOW, pc=3); c.ell(ex, ey, 3.2, 4.2, HIGH)
    # trunk: five braided strands, flared into the roots below and the fork above
    for k in range(5):
        o = (k - 2) * 2.6
        pts = []
        for t in np.linspace(0, 1, 48):                          # t 0 at the roots, 1 at the fork
            flare = 1 + 1.3 * (1 - t) ** 3 + 0.9 * t ** 4
            pts.append((cx + o * flare + 1.4 * math.sin(t * 9 + k * 1.7), cy + 22 - 36 * t))
        c.line(pts, HIGH - .04 * (k % 2), 3.6 - .3 * abs(k - 2))
    c.arc(cx, cy + 3, 4.0, 20, 160, MID, 1.2)                   # the closed eye in the trunk
    for k in (-1, 0, 1):
        c.line([(cx + k * 2.4, cy + 7), (cx + k * 3.2, cy + 9.5)], MID, .9)
    # weeping boughs: up and out from the fork, then bowed down in sleep, fronds hanging
    rng = np.random.default_rng(5)
    for k in range(8):
        sx = -1 if k < 4 else 1
        j = k % 4
        reach, lift = 12 + 7.5 * j + rng.uniform(-1.5, 1.5), 8 + 5 * (3 - j) + rng.uniform(-2, 2)
        pts = [(cx + sx * (2 + reach * t), cy - 14 - lift * math.sin(math.pi * t * .8) + 9 * t ** 2.2)
               for t in np.linspace(0, 1, 36)]
        c.line(pts, HIGH, 3.0 - .45 * j)
        for q in range(4, 36, 5):                                # leaf clusters along the bough
            x, y = pts[q]
            c.ell(x + rng.uniform(-1, 1), y - 1.2, 2.6 + rng.uniform(0, 1.2), 1.7, HIGH - .02)
        for q in range(10, 36, 6):                               # fronds hanging from it
            x, y = pts[q]
            L = 6 + 7 * rng.random() + 4 * j
            fr = [(x + .9 * math.sin(u * 3 + q), y + L * u) for u in np.linspace(0, 1, 14)]
            c.line(fr, MID + .12, 1.1 * (1 - .3 * rng.random()))
        lx, ly = pts[-1]
        g_leaf(c, lx, ly + 4, 8 + j)


def draw_stele(c, w, h):
    c.rect(0, 0, w, h, RIM)
    c.rect(3, 3, w - 3, h - 3, MID)
    g_tree(c, w / 2, 30, 44)
    g_eye(c, w / 2, 20, 18)
    for i, fn in enumerate((g_leaf, g_egg, g_serpent, g_hand)):
        block(c, (w - 44) / 2, 62 + i * 30, 28, fn)
    for k in range(5):                                         # roots at the foot
        x0 = 8 + k * (w - 16) / 4
        c.line([(w / 2, h - 18), (x0, h - 5)], HIGH, 2.2)


DRAW = {"glyphs": draw_glyphs, "roots": draw_roots, "eggs": draw_eggs, "scales": draw_scales,
        "hist": draw_hist, "stele": draw_stele,
        "glyph": lambda c, w, h: block(c, 0, 0, 48, g_tree),
        "eye": lambda c, w, h: block(c, 0, 0, 48, g_eye)}
PIGMENT = {1: BLUE, 2: RED, 3: OCHRE, 4: GREEN}


def icarved():
    H_ = np.zeros((NA, NA), np.float32); PC = np.zeros((NA, NA), np.uint8)
    for name, (u0, v0, u1, v1) in ATLAS.items():
        x0, x1 = int(u0 * NA), int(u1 * NA); y0, y1 = int((1 - v1) * NA), int((1 - v0) * NA)
        wu, hu = SIZE[name]
        c = Can(x1 - x0, y1 - y0, wu, hu)
        DRAW[name](c, wu, hu)
        h, pc = c.arr()
        k = (x1 - x0) / wu                                      # px per unit
        # chisel: walls slope over ~0.35 u, edges soften over ~0.15 u, the faces get tool texture
        mode = "wrap" if name in BANDS else "nearest"
        # carved forms are rounded, not terraced: every level step rounds over within ~1.2 u
        # (distance from the step edge, eased), then the chisel softens what is left
        lv = np.unique(np.round(h, 3)); out = h.copy()
        for a, b in zip(lv[:-1], lv[1:]):
            inside = h >= b - 1e-4
            dist = ndimage.distance_transform_edt(inside) / k
            out -= (b - a) * np.where(inside, np.exp(-dist / 1.2) * .55, 0)
        h = ndimage.gaussian_filter(out, k * .3, mode=mode)
        h = h + ndimage.gaussian_filter(np.random.default_rng(len(name)).standard_normal(h.shape), k * .25) * .006
        H_[y0:y1, x0:x1] = h; PC[y0:y1, x0:x1] = pc
    json.dump({"atlas": ATLAS, "size": SIZE}, open(os.path.join(OUT, "icarved_atlas.json"), "w"), indent=1)
    n = NA
    # limestone: the same grade as the exterior's carved stone
    stone = np.array((176, 170, 156), float)
    mott = gn(n, 60, 801) * .5 + gn(n, 12, 802) * .3 + gn(n, 3, 803) * .2
    grain = gn(n, 1.0, 804)
    cav = np.clip(1 - ndimage.gaussian_filter(H_, 6) * 1.1, 0, 1)        # grime in the recesses
    base = stone * (1 + mott * .06 + grain * .07)[..., None] * (.78 + .22 * H_)[..., None]
    base = base * (1 - cav[..., None] * .35) + np.array(SOOT, float) * cav[..., None] * .12
    hh = H_ + grain * .004 + mott * .003
    for suf, loss in FADES.items():
        keep = np.clip((gn(n, 30, 810) * .6 + gn(n, 6, 811) * .4 + 1.2 - 1.8 * loss) * 1.3, 0, 1)
        rgb = base.copy()
        for code, col in PIGMENT.items():
            m = (PC == code) * keep * (1 - .4 * loss) * np.clip((MID - H_) / (MID - FIELD), 0, 1)
            m = ndimage.gaussian_filter(m.astype(np.float32), 1.0)
            rgb = rgb * (1 - m[..., None] * .75) + np.array(col, float) * (rgb / stone) * m[..., None] * .75
        Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8)).save(os.path.join(OUT, "icarved" + suf + ".png"))
        print("icarved" + suf, "ok")
    Image.fromarray(normal_map(hh, 14.0, wrap=False)).save(os.path.join(OUT, "icarved_n.png"))
    Image.fromarray((np.clip(H_, 0, 1) * 255).astype(np.uint8)).save(os.path.join(OUT, "icarved_h.png"))
    print("icarved_n, icarved_h ok")


ALL = {"wood": wood, "plaster": plaster, "paint": paint, "scales": scales, "icarved": icarved}

if __name__ == "__main__":
    for nm in (sys.argv[2:] or ALL):
        ALL[nm]()
