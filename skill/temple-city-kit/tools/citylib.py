"""citylib - the layout DSL. A layout script imports this, places kit pieces like Skyrim object
references, then calls save(). Coordinates are in grid cells (1 cell = 256 u = 3.66 m);
+X east, +Y north, Z up; levels (z) in cells. Output layout.json:
    [{p: piece, x, y, z (units), r: degrees CCW about Z, s: uniform scale}, ...]

Primitives: put, attach (sockets), fill (platform masses), stairway, building, pavilion, gate,
dais, plinth, ground. Platform blocks are collected by fill()/stairway()/plinth() and emitted by
save(), which drops fully buried blocks and names each block's culled variant.

Terrain: call use_terrain("terrain.json", bbox=(x0, x1, y0, y1)) first (see tools/terrain.py).
The terrain is the truth and is never edited; the layout adapts:
  - platform columns (fill, stair supports, plinths) run down to the lowest ground under them;
  - buildings/pavilions given z=0 stand at the highest ground under their footprint (snapped up
    to 1/16 cell) on a plinth that reaches down to the lowest ground;
  - ground stairs (z0 <= 0) keep their top and gain or lose flights until their foot meets ground;
  - gates and anything placed with ground() follow the ground;
  - block faces buried by terrain are culled like faces against neighbours.
save() then also writes <out dir>/terrain_report.json: datum, foundation depths, stair feet,
door-step gaps, anything standing in water, terraces sunk below ground.
Without terrain, ground is the flat plane z = 0 and the behaviour is unchanged.
"""
import json, os, sys, math
from collections import Counter

CELL = 256
refs = []
blocks = {}  # occupancy of MK_Platform (key on 0.5-cell lattice) -> ref
TERRAIN = None
REPORT = {"stairs": [], "buildings": [], "warnings": []}


def warn(msg):
    """Record a terrain-fit warning once (written to terrain_report.json by save())."""
    if msg not in REPORT["warnings"]:
        REPORT["warnings"].append(msg)
        print("WARNING:", msg)


def use_terrain(path, bbox=None):
    """Load a terrain spec; with site datum "auto", set it to the median ground over bbox
    (cells, local x0, x1, y0, y1)."""
    global TERRAIN
    from terrain import Terrain
    TERRAIN = Terrain(path)
    if TERRAIN.datum == "auto":
        x0, x1, y0, y1 = bbox or (-8, 8, -8, 8)
        pts = [(x * CELL, y * CELL) for x in range(int(x0), int(x1) + 1) for y in range(int(y0), int(y1) + 1)]
        TERRAIN.set_auto_datum(pts)
    REPORT["datum"] = round(TERRAIN.datum, 1)
    if bbox:                     # the whole site must sit on the supplied terrain
        x0, x1, y0, y1 = bbox
        off = [(x, y) for x in (x0, x1) for y in (y0, y1) if not TERRAIN.inside_local(x * CELL, y * CELL)]
        if off:
            warn(f"site bbox corners {off} are off the terrain: export a larger area or move the site")
    return TERRAIN


def gstat(x0, x1, y0, y1):
    """(min, max, mean) ground in cells over a cell rectangle (0, 0, 0 without terrain)."""
    if TERRAIN is None:
        return 0.0, 0.0, 0.0
    for x, y in ((x0, y0), (x1, y1)):
        if not TERRAIN.inside_local(x * CELL, y * CELL):
            warn(f"off terrain at ({x:.1f}, {y:.1f}): ground there is clamped, not real")
            break
    a, b, c = TERRAIN.stats(x0 * CELL, x1 * CELL, y0 * CELL, y1 * CELL)
    return a / CELL, b / CELL, c / CELL


def ground(x, y, r=.5, mode="min"):
    """Ground level (cells) around (x, y): mode min | max | mean over a square of half-size r."""
    st = gstat(x - r, x + r, y - r, y + r)
    return {"min": st[0], "max": st[1], "mean": st[2]}[mode]


def column(x, y, top, half=.5):
    """Stack blocks under (x, y) from `top` down to the lowest ground under the block."""
    g = gstat(x - half, x + half, y - half, y + half)[0]
    t = top
    while t > g + 1e-6:
        blk(x, y, t - 1)
        t -= 1
    return g


def put(p, x, y, z, r=0, s=1.0):
    refs.append({"p": p, "x": round(x * CELL, 2), "y": round(y * CELL, 2), "z": round(z * CELL, 2),
                 "r": r % 360, "s": s})
    return refs[-1]


_SOCK = os.environ.get("KIT_SOCKETS") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                                                       "assets", "kit", "sockets.json")
SOCKETS = json.load(open(_SOCK)) if os.path.exists(_SOCK) else {}


def attach(parent, socket, piece=None):
    """Place a child piece on a parent's named socket (see sockets.json), e.g.
    attach(door_wall_ref, "door") -> MK_DoorStone exactly in the doorway, hinged correctly."""
    sk = SOCKETS[parent["p"]][socket]
    a = math.radians(parent["r"]); s = parent["s"]
    px, py, pz = (v * s for v in sk["pos"])
    x = parent["x"] + px * math.cos(a) - py * math.sin(a)
    y = parent["y"] + px * math.sin(a) + py * math.cos(a)
    refs.append({"p": piece or sk["piece"], "x": round(x, 2), "y": round(y, 2), "z": round(parent["z"] + pz, 2),
                 "r": (parent["r"] + sk["rot"]) % 360, "s": s})
    return refs[-1]


def landing(steps, s=.375):
    """Stone landing in front of an MK_DoorSteps ref whose foot stands above the ground: two
    3/8-scale blocks (192u wide, 96u deep) topped at the steps' foot, stacked down into the ground."""
    a = math.radians(steps["r"]); b = s * CELL
    for lx in (-b / 2, b / 2):
        ly = -72 - b / 2
        x = (steps["x"] + lx * math.cos(a) - ly * math.sin(a)) / CELL
        y = (steps["y"] + lx * math.sin(a) + ly * math.cos(a)) / CELL
        g = ground(x, y, s / 2, "min")
        z = steps["z"] / CELL - s
        while True:
            put("MK_Platform", x, y, z, steps["r"], s)
            if z <= g:
                break
            z -= s


ZK = 20             # z key resolution: blocks only hide each other's faces at exactly equal levels
tops = {}          # (i, j) cell -> highest terrace top a fill() gave it
EDGE_CELLS = set() # terrace cells whose exposed edges get parapets / riprap (fill(..., edge=True))
STAIR_HEADS = []   # (x0, x1, y0, y1) strips at the top of each flight: parapet openings
STAIR_RECTS = []   # flight footprints (+ cheeks): no riprap there
FOOTPRINTS = []    # (x0, x1, y0, y1, z) buildings and pavilions
PAVILIONS = []     # (x0, y0, w, d) open halls: hanging lamps
DAISES = []        # (cx, cy, z, base): standing braziers around


def blk(x, y, z):
    k = (round(x * 2), round(y * 2), round(z * ZK))     # x, y on the half-cell lattice; z exact to 1/20
    if k not in blocks:
        blocks[k] = (x, y, z)


def fill(x0, x1, y0, y1, top, edge=True):
    """Platform blocks covering [x0,x1]x[y0,y1] (cell edges) with their tops at `top` (cells).
    Blocks are stacked downward until they reach the ground; sinking blocks gives any height.
    edge: the terrace's exposed edges get parapets and its ground-facing walls riprap at save()
    (False for pyramid tiers and other masses that read as stepped tiers, not walkable terraces)."""
    nx, ny = int(round(x1 - x0)), int(round(y1 - y0))
    for i in range(nx):
        for j in range(ny):
            column(x0 + i + .5, y0 + j + .5, top)
            k = (int(math.floor(x0 + i)), int(math.floor(y0 + j)))
            tops[k] = max(tops.get(k, -99), top)
            if edge:
                EDGE_CELLS.add(k)


# ascend direction -> rotation of MK_Stair (default ascends +Y)
ROT = {"N": 0, "W": 90, "S": 180, "E": -90}
DV = {"N": (0, 1), "S": (0, -1), "E": (1, 0), "W": (-1, 0)}


def stairway(cx, cy, z0, n, width, d, cheeks=True, support=True):
    """Flight of n MK_Stair segments ascending in direction d. (cx,cy) = centre of the bottom
    edge of the flight, z0 = bottom level (cells). width in cells."""
    dx, dy = DV[d]
    lx, ly = -dy, dx  # lateral axis
    if TERRAIN is not None and z0 <= 0:
        # ground stair: keep the top edge, add/remove flights until the foot meets the ground
        top = z0 + n; tx, ty = cx + dx * n, cy + dy * n
        lw = width / 2
        def foot_g(k):
            fx, fy = tx - dx * k, ty - dy * k
            return gstat(fx - abs(lx) * lw - .1 * abs(dx), fx + abs(lx) * lw + .1 * abs(dx),
                         fy - abs(ly) * lw - .1 * abs(dy), fy + abs(ly) * lw + .1 * abs(dy))[2]
        k = next((k for k in range(1, 15) if top - k <= foot_g(k) + .05), 14)   # fewest flights reaching ground
        REPORT["stairs"].append({"at": [round(tx, 2), round(ty, 2)], "dir": d, "top": round(top, 3),
                                 "segments": [n, k], "foot_ground": round(foot_g(k), 3),
                                 "foot_level": round(top - k, 3)})
        n, z0, cx, cy = k, top - k, tx - dx * k, ty - dy * k
    hw = width / 2 + 44 / CELL                          # half width incl. cheeks
    tx, ty = cx + dx * n, cy + dy * n
    rect = lambda a0, a1, b0, b1: (min(a0, a1), max(a0, a1), min(b0, b1), max(b0, b1))
    ho = width / 2 - .02                                 # parapet opening: the flight's width
    if dx:
        STAIR_HEADS.append(rect(tx - .05 * dx, tx + .3 * dx, ty - ho, ty + ho))
        STAIR_RECTS.append(rect(cx - .3 * dx, tx, cy - hw, cy + hw))
    else:
        STAIR_HEADS.append(rect(tx - ho, tx + ho, ty - .05 * dy, ty + .3 * dy))
        STAIR_RECTS.append(rect(cx - hw, cx + hw, cy - .3 * dy, ty))
    for i in range(n):
        ax, ay = cx + dx * (i + .5), cy + dy * (i + .5)
        for w in range(width):
            o = w - (width - 1) / 2
            px, py = ax + lx * o, ay + ly * o
            put("MK_Stair", px, py, z0 + i, ROT[d])
            if support:
                column(px, py, z0 + i)
        if cheeks:
            for sgn in (-1, 1):
                o = sgn * (width / 2 + 20 / CELL)
                put("MK_StairCheek", ax + lx * o, ay + ly * o, z0 + i, ROT[d])


# wall rotations: outer face direction
WROT = {"S": 0, "N": 180, "W": -90, "E": 90}


PLINTH = 0.2  # 51u = 0.73 m: house plinth made from MK_Platform sunk into the terrace


def plinth(x0, y0, w, d, z, to_ground=False):
    """Plinth blocks sunk into whatever is below; to_ground: columns reach the terrain."""
    for i in range(w):
        for j in range(d):
            if to_ground:
                column(x0 + i + .5, y0 + j + .5, z + PLINTH)
            else:
                blk(x0 + i + .5, y0 + j + .5, z + PLINTH - 1)
    return z + PLINTH


def site_level(x0, y0, w, d, z):
    """z = 0 on terrain -> the highest ground under the footprint, snapped up to 1/16 cell."""
    if TERRAIN is None or z != 0:
        return z
    g0, g1, _ = gstat(x0, x0 + w, y0, y0 + d)
    lvl = math.ceil(g1 * 16 - 1e-6) / 16
    REPORT["buildings"].append({"at": [x0, y0, w, d], "level": lvl, "ground_min": round(g0, 3),
                                "ground_max": round(g1, 3), "foundation_cells": round(lvl - g0, 3)})
    return lvl


def building(x0, y0, w, d, z, doors=(), open_sides="", storeys=1, roof=True, piece_wall="MK_Wall", base=True,
             door_style="", leaf="MK_DoorStone", rim=True):
    """Rectangular building on cell rectangle [x0,x0+w]x[y0,y0+d] at level z (cells).
    doors: list of (side, index) e.g. ("S",1). open_sides: sides built as colonnades.
    door_style: "" (plain jambs and lintel) | "carved" | "corbel" -> MK_WallDoor[_Carved|_Corbel];
    leaf: the door leaf on each doorway's socket (MK_DoorStone carved slab, or MK_Door planks).
    rim: MK_RoofRim around the top roof (E/W rims 1/4u higher so the corner overlaps never flicker)."""
    on_ground = TERRAIN is not None and z == 0
    z = site_level(x0, y0, w, d, z)
    z_ground = z
    FOOTPRINTS.append((x0, x0 + w, y0, y0 + d, z))
    if base:
        z = plinth(x0, y0, w, d, z, on_ground)
    zz = z
    for st in range(storeys):
        dset = set(tuple(t) for t in doors) if st == 0 else set()
        for side in "SNWE":
            n = w if side in "SN" else d
            for i in range(n):
                if side == "S":
                    px, py = x0 + i + .5, y0
                elif side == "N":
                    px, py = x0 + i + .5, y0 + d
                elif side == "W":
                    px, py = x0, y0 + i + .5
                else:
                    px, py = x0 + w, y0 + i + .5
                if side in open_sides and st == 0:
                    continue
                dpc = "MK_WallDoor" + ("_" + door_style.capitalize() if door_style else "")
                pc = dpc if (side, i) in dset else "MK_Wall"
                ref = put(pc, px, py, zz, WROT[side])
                if pc == dpc:
                    attach(ref, "door", leaf)                 # separate, openable leaf
                    if base and st == 0:
                        sref = attach(ref, "steps")           # steps down to the ground
                        if on_ground:                         # steps' foot vs the real ground
                            sx, sy = sref["x"] / CELL, sref["y"] / CELL
                            gap = sref["z"] / CELL - ground(sx, sy, .3, "min")
                            if gap > 10 / CELL:               # landing of small blocks down to the ground
                                landing(sref)
                                REPORT.setdefault("landings", []).append([round(sx, 2), round(sy, 2), round(gap * CELL)])
        # colonnades: columns on every grid point of the open side
        if st == 0:
            for side in open_sides:
                n = w if side in "SN" else d
                inset = 38 / CELL
                for i in range(n + 1):
                    if side == "S":
                        px, py = x0 + i, y0 + inset
                    elif side == "N":
                        px, py = x0 + i, y0 + d - inset
                    elif side == "W":
                        px, py = x0 + inset, y0 + i
                    else:
                        px, py = x0 + w - inset, y0 + i
                    px = min(max(px, x0 + inset), x0 + w - inset)
                    py = min(max(py, y0 + inset), y0 + d - inset)
                    put("MK_Column", px, py, zz)
        if roof:
            for i in range(w):
                for j in range(d):
                    put("MK_Roof", x0 + i + .5, y0 + j + .5, zz + 1)
            if rim and st == storeys - 1:
                rz = zz + 1 + 36 / CELL
                for i in range(w):
                    put("MK_RoofRim", x0 + i + .5, y0, rz, WROT["S"])
                    put("MK_RoofRim", x0 + i + .5, y0 + d, rz, WROT["N"])
                for j in range(d):
                    put("MK_RoofRim", x0, y0 + j + .5, rz + .25 / CELL, WROT["W"])
                    put("MK_RoofRim", x0 + w, y0 + j + .5, rz + .25 / CELL, WROT["E"])
        zz += 1 + 48 / CELL


def pavilion(x0, y0, w, d, z, walled=""):
    """Open hall: columns on all grid points of the perimeter, optional walled sides."""
    on_ground = TERRAIN is not None and z == 0
    z = site_level(x0, y0, w, d, z)
    FOOTPRINTS.append((x0, x0 + w, y0, y0 + d, z))
    PAVILIONS.append((x0, y0, w, d))
    z = plinth(x0, y0, w, d, z, on_ground)
    inset = 38 / CELL
    pts = set()
    for i in range(w + 1):
        for j in (0, d):
            pts.add((i, j))
    for j in range(d + 1):
        for i in (0, w):
            pts.add((i, j))
    for i, j in pts:
        on_wall = (("S" in walled and j == 0) or ("N" in walled and j == d) or
                   ("W" in walled and i == 0) or ("E" in walled and i == w))
        if on_wall:
            continue
        px = x0 + min(max(i, inset), w - inset)
        py = y0 + min(max(j, inset), d - inset)
        put("MK_Column", px, py, z)
    for side in walled:
        n = w if side in "SN" else d
        for i in range(n):
            px, py = {"S": (x0 + i + .5, y0), "N": (x0 + i + .5, y0 + d),
                      "W": (x0, y0 + i + .5), "E": (x0 + w, y0 + i + .5)}[side]
            put("MK_Wall", px, py, z, WROT[side])
    for i in range(w):
        for j in range(d):
            put("MK_Roof", x0 + i + .5, y0 + j + .5, z + 1)


def gate(cx, cy, along="x", style="blocks"):
    """Town gate centred on (cx, cy), posts spaced along `along`, passage across it.
    style "blocks": trilithon from MK_Platform at 3/8 scale (two 3-high posts, 5-long lintel;
    clear opening 4.1 m square). "carved" / "corbel": the MK_Gate_Carved / MK_Gate_Corbel piece
    (same 288u clear opening; carved wardens and mask lintel, or a corbel arch)."""
    s = 0.375
    z0 = ground(cx, cy, 1.0, "min") if TERRAIN is not None else 0.0   # posts sink into high ground
    if style != "blocks":
        return put("MK_Gate_" + style.capitalize(), cx, cy, z0, 0 if along == "x" else 90)
    for k in range(5):
        o = (k - 2) * s
        px, py = (cx + o, cy) if along == "x" else (cx, cy + o)
        put("MK_Platform", px, py, z0 + 3 * s, 0, s)
        if k in (0, 4):
            for h in range(3):
                put("MK_Platform", px, py, z0 + h * s, 0, s)


def dais(cx, cy, z, base=1.0):
    """Three nested MK_RingTier refs (scales b, .75b, .5625b) -> stepped round tree dais."""
    h = 40 / CELL
    DAISES.append((cx, cy, z, base))
    for i, s in enumerate((1.0, .75, .5625)):
        put("MK_RingTier", cx, cy, z + i * h * base, 0, round(s * base, 4))


# ---------------------------------------------------------------- platform culling
def neighbours_full(k):
    x, y, z = k
    nb = [(x + 2, y, z), (x - 2, y, z), (x, y + 2, z), (x, y - 2, z), (x, y, z + ZK)]
    return all(n in blocks for n in nb)


def platform_variant(k):
    """MK_Platform_<exposed sides> (T top, N E S W): buried faces are culled at build time.
    A block exposed on every side is plain MK_Platform."""
    x, y, z = k
    nb = {"T": (x, y, z + ZK), "N": (x, y + 2, z), "E": (x + 2, y, z), "S": (x, y - 2, z), "W": (x - 2, y, z)}
    top = z / ZK + 1                                  # block top (cells)
    cx, cy = x / 2, y / 2
    strip = {"T": None, "N": (cx - .5, cx + .5, cy + .5, cy + .6), "S": (cx - .5, cx + .5, cy - .6, cy - .5),
             "E": (cx + .5, cx + .6, cy - .5, cy + .5), "W": (cx - .6, cx - .5, cy - .5, cy + .5)}

    def buried(sd):                                   # side face entirely below the terrain beside it
        return TERRAIN is not None and strip[sd] and gstat(*strip[sd])[0] >= top - .02
    vis = "".join(s for s in "TNESW" if nb[s] not in blocks and not buried(s))
    return "MK_Platform" if vis == "TNESW" else "MK_Platform_" + vis


def step_out_of_ground():
    """Where the terrain rises above a finished terrace (all fills done), step that cell up to the
    next quarter-cell above the ground so no grass shows through the paving. Cells carrying a
    building, stair or other piece are left alone (they stand set into the slope) and reported."""
    used = {(math.floor(r["x"] / CELL + 1e-6), math.floor(r["y"] / CELL + 1e-6)) for r in refs}
    for (i, j), top in sorted(tops.items()):
        cx, cy = i + .5, j + .5
        hi = gstat(cx - .5, cx + .5, cy - .5, cy + .5)[1]
        if hi <= top + .05:
            continue
        if (i, j) in used:
            REPORT.setdefault("set_into_slope", []).append([cx, cy, top, round(hi, 2)])
            continue
        up = math.ceil((hi + .02) * 4) / 4
        column(cx, cy, up)
        REPORT.setdefault("raised", []).append([cx, cy, top, up])


# ---------------------------------------------------------------- terrace edges
_SIDES = {"S": ((0, -1), (0, 1)), "N": ((0, 1), (0, -1)), "W": ((-1, 0), (1, 0)), "E": ((1, 0), (-1, 0))}


def _hits(r, rects):
    return any(r[0] < q[1] - 1e-6 and q[0] < r[1] - 1e-6 and r[2] < q[3] - 1e-6 and q[2] < r[3] - 1e-6
               for q in rects)


def _strip(i, j, side, d0, d1):
    """Rectangle along cell (i, j)'s `side` edge, from d0 to d1 cells inward (negative = outside)."""
    return {"S": (i, i + 1, j + d0, j + d1), "N": (i, i + 1, j + 1 - d1, j + 1 - d0),
            "W": (i + d0, i + d1, j, j + 1), "E": (i + 1 - d1, i + 1 - d0, j, j + 1)}[side]


def edges(min_drop=.4):
    """Parapets along every exposed terrace edge (drop >= min_drop cells to the neighbour or the
    ground), MK_ParapetPost at corners and run ends, MK_Riprap boulders at the foot of edges that
    face open ground. Openings: stair heads, and buildings on the terrace standing at the edge.
    Called by save(); terraces made with fill(..., edge=False) are skipped."""
    segs = {}
    for (i, j) in sorted(EDGE_CELLS):
        t = tops[(i, j)]
        for side, ((ox, oy), _) in _SIDES.items():
            nb = (i + ox, j + oy)
            nt = tops[nb] if nb in tops else (gstat(nb[0], nb[0] + 1, nb[1], nb[1] + 1)[2] if TERRAIN else 0.0)
            if t - nt < min_drop:
                continue
            if nb not in tops and t - nt >= .5:
                out = _strip(i, j, side, -.45, 0)
                if not _hits(out, STAIR_RECTS) and not _hits(out, [f[:4] for f in FOOTPRINTS]):
                    mx, my = (out[0] + out[1]) / 2, (out[2] + out[3]) / 2
                    gz = gstat(*out)[2] if TERRAIN else 0.0
                    ex, ey = {"S": (i + .5, j), "N": (i + .5, j + 1), "W": (i, j + .5), "E": (i + 1, j + .5)}[side]
                    put("MK_Riprap_" + "AB"[(i * 7 + j * 13 + ord(side)) % 2], ex, ey, gz, WROT[side])
            inner = _strip(i, j, side, 0, 40 / CELL)
            if _hits(inner, STAIR_HEADS) or _hits(inner, [f[:4] for f in FOOTPRINTS if abs(f[4] - t) < .5]):
                continue
            segs[(i, j, side)] = t
    o = 32 / CELL
    posts = {}
    for (i, j, side), t in segs.items():
        n = _SIDES[side][1]
        ex, ey = {"S": (i + .5, j), "N": (i + .5, j + 1), "W": (i, j + .5), "E": (i + 1, j + .5)}[side]
        put("MK_Parapet", ex, ey, t, WROT[side])
        a = (abs(n[1]), abs(n[0]))                        # along the edge
        for sg in (-1, 1):
            ax, ay = a[0] * sg, a[1] * sg
            if (i + ax, j + ay, side) in segs:
                continue                                  # the run goes straight on
            px, py = ex + ax * .5, ey + ay * .5           # segment end point
            c1, c2 = (i + ax, j + ay), (i + ax - n[0], j + ay - n[1])
            concave = all(c in tops and abs(tops[c] - t) < .05 for c in (c1, c2))
            k = 1 if concave else -1
            q = (round(px + n[0] * o + ax * o * k, 4), round(py + n[1] * o + ay * o * k, 4), t)
            posts[q] = 1
    for (x, y, t) in posts:
        put("MK_ParapetPost", x, y, t)
    return len(segs), len(posts)


# ---------------------------------------------------------------- lighting points
LIGHT_KINDS = {   # suggested Skyrim light per kind (radius u, colour, shadow); the asset map picks models
    "sconce_wall":      {"radius": 384, "color": [255, 168, 92], "shadow": False},
    "brazier_post":     {"radius": 512, "color": [255, 150, 70], "shadow": False},
    "brazier_standing": {"radius": 768, "color": [255, 150, 70], "shadow": True},
    "lamp_hanging":     {"radius": 448, "color": [255, 186, 120], "shadow": False},
}
LIGHTS = []


def socket_xf(parent, socket):
    """World (layout-local) position and facing of a parent ref's socket."""
    sk = SOCKETS[parent["p"]][socket]
    a = math.radians(parent["r"]); s = parent["s"]
    px, py, pz = (v * s for v in sk["pos"])
    return (parent["x"] + px * math.cos(a) - py * math.sin(a), parent["y"] + px * math.sin(a) + py * math.cos(a),
            parent["z"] + pz, (parent["r"] + sk.get("rot", 0)) % 360)


def light(kind, x, y, z, r=0, host=None, socket=None, **kw):
    """Record one light point (units, layout-local). kind: a LIGHT_KINDS key."""
    d = {"kind": kind, "x": round(x, 2), "y": round(y, 2), "z": round(z, 2), "r": round(r, 2),
         **LIGHT_KINDS[kind], **kw}
    if host is not None:
        d.update(host=host, socket=socket)
    LIGHTS.append(d)
    return d


def lights(doors="both", gates=True, posts=3.0, halls=True, daises=4):
    """Pick light points from the kit's light sockets and a few layout rules:
    doors  "both" | "one" | "none": sconces either side of every doorway (one = the left only);
    gates  sconces on both piers of every town gate (shadow-casting: the key lights);
    posts  braziers on parapet posts at stair heads, plus any post at least `posts` cells from
           every other chosen light (0 = stair heads only, None = no post braziers);
    halls  a hanging lamp under every other roof cell of each pavilion;
    daises standing braziers on the diagonals round each dais (count 0..4).
    Writes nothing itself: save() puts the result in lights.json beside layout.json."""
    idx = {id(r): i for i, r in enumerate(refs)}
    for r in refs:
        sk = SOCKETS.get(r["p"], {})
        if r["p"].startswith("MK_WallDoor") and doors != "none":
            for s in (("light_L", "light_R") if doors == "both" else ("light_L",)):
                if s in sk:
                    x, y, z, rr = socket_xf(r, s); light(sk[s]["light"], x, y, z, rr, idx[id(r)], s)
        if r["p"].startswith("MK_Gate_") and gates:
            for s in ("light_L", "light_R"):
                if s in sk:
                    x, y, z, rr = socket_xf(r, s); light(sk[s]["light"], x, y, z, rr, idx[id(r)], s, shadow=True)
    for (cx, cy, z, base) in DAISES[:]:
        R = (256 * base + 72) / CELL
        for k in range(min(daises, 4)):
            a = math.radians(45 + 90 * k)
            light("brazier_standing", (cx + R * math.cos(a)) * CELL, (cy + R * math.sin(a)) * CELL, z * CELL)
    if halls:
        for (x0, y0, w, d) in PAVILIONS:
            for r in refs:
                if r["p"] == "MK_Roof" and x0 * CELL < r["x"] < (x0 + w) * CELL and y0 * CELL < r["y"] < (y0 + d) * CELL:
                    i, j = int(r["x"] / CELL - x0), int(r["y"] / CELL - y0)
                    if (i + j) % 2 == 0 and "light" in SOCKETS.get("MK_Roof", {}):
                        x, y, z, rr = socket_xf(r, "light"); light("lamp_hanging", x, y, z - 4, rr, idx[id(r)], "light")
    if posts is not None:
        heads = [r for r in refs if r["p"] == "MK_ParapetPost" and
                 _hits((r["x"] / CELL - .35, r["x"] / CELL + .35, r["y"] / CELL - .35, r["y"] / CELL + .35), STAIR_HEADS)]
        rest = [r for r in refs if r["p"] == "MK_ParapetPost" and r not in heads]
        for r in heads + (rest if posts > 0 else []):
            x, y, z, rr = socket_xf(r, "light")
            if r in rest and any(math.hypot(x - L["x"], y - L["y"]) < posts * CELL and abs(z - L["z"]) < CELL
                                 for L in LIGHTS):
                continue
            light("brazier_post", x, y, z, rr, idx[id(r)], "light")
    return LIGHTS


def save(out=None, edge=True, lit=True):
    """Emit terrace edges (see edges(); edge=False to skip) and platform blocks (skipping fully
    buried ones); pick light points (lights() with default rules unless it was called already;
    lit=False to skip) into lights.json; write layout.json (+ terrain_report.json on terrain)."""
    if TERRAIN is not None:
        step_out_of_ground()
    if edge:
        print("edges: %d parapets, %d posts" % edges())
    for k, (x, y, z) in blocks.items():
        if neighbours_full(k):
            continue  # fully buried: no reference needed
        v = platform_variant(k)
        if v == "MK_Platform_":
            continue  # every face buried (neighbours / terrain)
        put(v, x, y, z)
    out = out or (sys.argv[1] if len(sys.argv) > 1 else "layout.json")
    if lit and not LIGHTS and SOCKETS:
        lights()                                     # default rules; call lights(...) before save() to change them
    if LIGHTS:
        json.dump(LIGHTS, open(os.path.join(os.path.dirname(os.path.abspath(out)), "lights.json"), "w"), indent=0)
        print("lights:", dict(Counter(L["kind"] for L in LIGHTS)))
    json.dump(refs, open(out, "w"), separators=(",", ":"))
    if TERRAIN is not None:
        wet = []
        for r in refs:
            if r["p"].startswith("MK_Platform"):
                continue                                 # foundations may stand in water
            w = TERRAIN.water_local(r["x"], r["y"])
            if r["z"] < w - 4:
                wet.append({"piece": r["p"], "at": [r["x"], r["y"], r["z"]], "water_z": round(w, 1)})
        found = [b["foundation_cells"] for b in REPORT["buildings"]]
        REPORT.update({"site": TERRAIN.spec.get("site"), "in_water": wet,
                       "max_building_foundation_cells": max(found) if found else 0,
                       "stairs_changed": sum(1 for s in REPORT["stairs"] if s["segments"][0] != s["segments"][1])})
        rp = os.path.join(os.path.dirname(os.path.abspath(out)), "terrain_report.json")
        json.dump(REPORT, open(rp, "w"), indent=1)
        json.dump({"terrain": TERRAIN.path, "datum": TERRAIN.datum},
                  open(os.path.join(os.path.dirname(os.path.abspath(out)), "terrain_site.json"), "w"))
        print(f"terrain: datum {TERRAIN.datum:.0f}, {len(REPORT['warnings'])} warnings, "
              f"{len(wet)} pieces in water, {REPORT['stairs_changed']} stairs refitted, "
              f"{len(REPORT.get('raised', []))} terrace cells stepped up, {len(REPORT.get('landings', []))} door landings")
    c = Counter(r["p"] for r in refs)
    print(len(refs), "refs", dict(c))
    return refs
