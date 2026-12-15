"""City layout: places kit pieces like Skyrim object references.
Coordinates here are in grid cells (1 cell = 256 units = 3.66 m); +X east, +Y north, Z up.
Writes viewer/layout.json  [{p: piece, x, y, z (units), r: deg about Z, s: uniform scale}].
"""
import json, os, sys, math
from collections import Counter

CELL = 256
refs = []
blocks = {}  # occupancy of MK_Platform (key on 0.5-cell lattice) -> ref


def put(p, x, y, z, r=0, s=1.0):
    refs.append({"p": p, "x": round(x * CELL, 2), "y": round(y * CELL, 2), "z": round(z * CELL, 2),
                 "r": r % 360, "s": s})
    return refs[-1]


_HERE = os.path.dirname(os.path.abspath(__file__))
_SOCK = next((f for f in (os.path.join(_HERE, *up, "skill", "temple-city-kit", "assets", "kit", "sockets.json")
                          for up in (("..",), ("..", ".."))) if os.path.exists(f)), None)
SOCKETS = json.load(open(_SOCK)) if _SOCK else {}


def attach(parent, socket, piece=None):
    """Place a child piece on a parent's named socket (see sockets.json), e.g.
    attach(door_wall_ref, "door") -> MK_Door exactly in the doorway, hinged correctly."""
    sk = SOCKETS[parent["p"]][socket]
    a = math.radians(parent["r"]); s = parent["s"]
    px, py, pz = (v * s for v in sk["pos"])
    x = parent["x"] + px * math.cos(a) - py * math.sin(a)
    y = parent["y"] + px * math.sin(a) + py * math.cos(a)
    refs.append({"p": piece or sk["piece"], "x": round(x, 2), "y": round(y, 2), "z": round(parent["z"] + pz, 2),
                 "r": (parent["r"] + sk["rot"]) % 360, "s": s})
    return refs[-1]


def blk(x, y, z):
    k = (round(x * 2), round(y * 2), round(z * 2))
    if k not in blocks:
        blocks[k] = (x, y, z)


def fill(x0, x1, y0, y1, top):
    """Platform blocks covering [x0,x1]x[y0,y1] (cell edges) with their tops at `top` (cells).
    Blocks are stacked downward until they reach the ground; sinking blocks gives any height."""
    nx, ny = int(round(x1 - x0)), int(round(y1 - y0))
    for i in range(nx):
        for j in range(ny):
            t = top
            while t > 1e-6:
                blk(x0 + i + .5, y0 + j + .5, t - 1)
                t -= 1


# ascend direction -> rotation of MK_Stair (default ascends +Y)
ROT = {"N": 0, "W": 90, "S": 180, "E": -90}
DV = {"N": (0, 1), "S": (0, -1), "E": (1, 0), "W": (-1, 0)}


def stairway(cx, cy, z0, n, width, d, cheeks=True, support=True):
    """Flight of n MK_Stair segments ascending in direction d. (cx,cy) = centre of the bottom
    edge of the flight, z0 = bottom level (cells). width in cells."""
    dx, dy = DV[d]
    lx, ly = -dy, dx  # lateral axis
    for i in range(n):
        ax, ay = cx + dx * (i + .5), cy + dy * (i + .5)
        for w in range(width):
            o = w - (width - 1) / 2
            px, py = ax + lx * o, ay + ly * o
            put("MK_Stair", px, py, z0 + i, ROT[d])
            if support:
                t = z0 + i
                while t > 1e-6:
                    blk(px, py, t - 1)
                    t -= 1
        if cheeks:
            for sgn in (-1, 1):
                o = sgn * (width / 2 + 20 / CELL)
                put("MK_StairCheek", ax + lx * o, ay + ly * o, z0 + i, ROT[d])


# wall rotations: outer face direction
WROT = {"S": 0, "N": 180, "W": -90, "E": 90}


PLINTH = 0.2  # 51u = 0.73 m: house plinth made from MK_Platform sunk into the terrace


def plinth(x0, y0, w, d, z):
    for i in range(w):
        for j in range(d):
            blk(x0 + i + .5, y0 + j + .5, z + PLINTH - 1)
    return z + PLINTH


def building(x0, y0, w, d, z, doors=(), open_sides="", storeys=1, roof=True, piece_wall="MK_Wall", base=True,
             shared=""):
    """Rectangular building on cell rectangle [x0,x0+w]x[y0,y0+d] at level z (cells).
    doors: list of (side, index) e.g. ("S",1). open_sides: sides built as colonnades.
    shared: sides whose wall (and any door listed on it) is a neighbour's and is not built here."""
    z_ground = z
    if base:
        z = plinth(x0, y0, w, d, z)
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
                if (side in open_sides and st == 0) or side in shared:
                    continue
                pc = "MK_WallDoor" if (side, i) in dset else "MK_Wall"
                ref = put(pc, px, py, zz, WROT[side])
                if pc == "MK_WallDoor":
                    attach(ref, "door")                       # separate, openable leaf
                    if base and st == 0:
                        attach(ref, "steps")                  # steps down to the ground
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
        zz += 1 + 48 / CELL


def pavilion(x0, y0, w, d, z, walled="", doors=()):
    """Open hall: columns on all grid points of the perimeter, optional walled sides.
    doors: (side, index) bays of a walled side that are door bays; the door faces into the hall
    (it leads to a back room), so the piece is turned round and set back by the wall's depth."""
    dset = set(tuple(t) for t in doors)
    back = {"S": "N", "N": "S", "W": "E", "E": "W"}
    inw = {"S": (0, 1), "N": (0, -1), "W": (1, 0), "E": (-1, 0)}
    z = plinth(x0, y0, w, d, z)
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
            if (side, i) in dset:
                ix, iy = inw[side]
                ref = put("MK_WallDoor", px + ix * 32 / CELL, py + iy * 32 / CELL, z, WROT[back[side]])
                attach(ref, "door")
            else:
                put("MK_Wall", px, py, z, WROT[side])
    for i in range(w):
        for j in range(d):
            put("MK_Roof", x0 + i + .5, y0 + j + .5, z + 1)


def gate(cx, cy, along="x"):
    """Trilithon gate from MK_Platform at 3/8 scale (96u = 1.37 m cubes): two 3-high posts and a
    5-long lintel; clear opening 3 x 3 small blocks (4.1 m x 4.1 m)."""
    s = 0.375
    for k in range(5):
        o = (k - 2) * s
        px, py = (cx + o, cy) if along == "x" else (cx, cy + o)
        put("MK_Platform", px, py, 3 * s, 0, s)
        if k in (0, 4):
            for h in range(3):
                put("MK_Platform", px, py, h * s, 0, s)


def dais(cx, cy, z, base=1.0):
    """Three nested MK_RingTier refs (scales b, .75b, .5625b) -> stepped round tree dais."""
    h = 40 / CELL
    for i, s in enumerate((1.0, .75, .5625)):
        put("MK_RingTier", cx, cy, z + i * h * base, 0, round(s * base, 4))


# ================================================================== the city
# Heights (cells; 0.75 cell = 192u = 2.74 m = one pyramid tier):
#   ground 0 | side terraces 0.75 | plaza 1.5 (5.5 m) | pyramid top 4.5 (16.5 m)
TIER = 0.75

# --- Central plaza (10 x 8) --------------------------------------------------
fill(-5, 5, -3, 5, 2 * TIER)
dais(0, 1, 2 * TIER, 1.25)
stairway(0, -5, -0.5, 2, 2, "N")                    # main stair: ground -> plaza
building(-3.5, 4, 2, 1, 2 * TIER, doors=[("S", 0), ("S", 1)])   # shrine at the pyramid foot

# --- Pyramid: 6 tiers of 192u, 10x10 base, 128u set-back per tier -------------
for k in range(6):
    a = 0.5 * k
    fill(-5 + a, 5 - a, 5 + a, 15 - a, TIER * (k + 1))
stairway(0, 4.5, 2 * TIER, 3, 1, "N")              # south, from the plaza
stairway(0, 17.5, -0.5, 5, 1, "S")                 # north, from the ground
stairway(7.5, 10, -0.5, 5, 1, "W")                 # east
stairway(-7.5, 10, -0.5, 5, 1, "E")                # west
TOP = 6 * TIER
building(-1.5, 9, 3, 2, TOP, doors=[("S", 0), ("S", 1), ("S", 2), ("N", 1)])   # temple
building(-1, 9.5, 2, 1, TOP + PLINTH + 1 + 48 / CELL, base=False)                                   # roof comb

# --- West terrace (0.75) and raised back terrace (1.5) -------------------------
fill(-12, -5, -5, 7, TIER)
fill(-12, -7, 3, 7, 2 * TIER)
stairway(-6.5, -6, TIER - 1, 1, 1, "N")             # ground -> west terrace
stairway(-6, 1, 2 * TIER - 1, 1, 1, "E")            # west terrace -> plaza
stairway(-9.5, 2, 2 * TIER - 1, 1, 1, "N")          # west terrace -> back terrace
pavilion(-11.5, -4.5, 3, 2, TIER, walled="N", doors=[("N", 0)])       # forge; door to its store
building(-11.5, -2.5, 1, 1, TIER, doors=[("S", 0)], shared="S")           # forge store (lean-to behind the wall)
building(-11.5, -1.5, 2, 2, TIER, doors=[("S", 1)])
building(-8.5, -1.5, 3, 2, TIER, doors=[("S", 1), ("E", 0)])
building(-11.5, 4, 2, 2, 2 * TIER, doors=[("S", 0)])
building(-9, 4.5, 2, 2, 2 * TIER, doors=[("S", 1)])

# --- East terrace (0.75) --------------------------------------------------------
fill(5, 11, -3, 8, TIER)
stairway(6, 1, 2 * TIER - 1, 1, 2, "W")            # east terrace -> plaza
stairway(10, -4, TIER - 1, 1, 1, "N")              # ground -> east terrace
building(6.5, 5, 3, 2, TIER, doors=[("S", 1), ("W", 0)], storeys=2)
building(7, 2, 3, 2, TIER, doors=[("S", 0), ("W", 1)])
pavilion(7.5, -2.5, 3, 2, TIER, walled="E")        # workshop

# --- Ground level, south --------------------------------------------------------
building(-4.5, -5, 3, 2, 0, doors=[("S", 1)])       # front-left house
pavilion(1.5, -5, 6, 2, 0, walled="N", doors=[("N", 1)])   # market hall; door to the undercroft in the terrace
put("MK_RingTier", 0, -9, 0, 0, 0.8)                # fire-pit kerb

# --- Gates north of the pyramid -------------------------------------------------
gate(-7, 20)
gate(7, 20)

# ---------------------------------------------------------------- platform culling
def neighbours_full(k):
    x, y, z = k
    nb = [(x + 2, y, z), (x - 2, y, z), (x, y + 2, z), (x, y - 2, z), (x, y, z + 2)]
    return all(n in blocks for n in nb)


for k, (x, y, z) in blocks.items():
    if neighbours_full(k):
        continue  # fully buried: no reference needed
    put("MK_Platform", x, y, z)

out = sys.argv[1] if len(sys.argv) > 1 else "viewer/layout.json"
json.dump(refs, open(out, "w"), separators=(",", ":"))
c = Counter(r["p"] for r in refs)
print(len(refs), "refs", dict(c))
