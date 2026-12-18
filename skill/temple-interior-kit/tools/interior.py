"""Interior cells for a settlement laid with the temple-city exterior kit: extract -> plan -> compile.

  python3 interior.py extract <layout.json> <buildings.json>
        Reads the settlement's placed pieces and finds every enclosed building: footprint, level,
        storeys and door bays, plus open halls and door bays with no building behind them.
  python3 interior.py plan <buildings.json> <plan.json> <specs dir>
        Writes one interior spec per enclosed building with a door (rooms, partition, stairs,
        cellar). Creates plan.json on the first run; specs listed under "manual" there are left alone.
  python3 interior.py compile <specs dir> <out dir> [--buildings buildings.json]
        Validates every spec and writes cells/<id>.json, interior_placements.csv,
        interior_markers.csv, doors.csv and cells.json (index).

A spec is a small JSON map of rooms on the 256u grid (see "Spec format" in SKILL.md). The compiler
derives every wall, pier, slab, stair and door leaf from it, so a layout can never be un-snapped.
No Blender needed: this file is plain Python.
"""
import json, os, sys, csv, math
from collections import defaultdict, deque

CELL, PITCH = 256, 304
DV = {"N": (0, 1), "S": (0, -1), "E": (1, 0), "W": (-1, 0)}
OPP = {"N": "S", "S": "N", "E": "W", "W": "E"}
WROT = {"S": 0, "N": 180, "W": -90, "E": 90}        # wall on that side of a cell (as exterior WROT)
SROT = {"N": 0, "W": 90, "S": 180, "E": -90}        # stair ascending that way (as exterior ROT)
FACE = {"N": 0, "W": 90, "S": 180, "E": 270}        # facing, degrees CCW from +Y
STYLES = {"carved": "", "plain": "Plain", "stucco": "Stucco", "timber": "Timber", "niche": "Niche"}   # wall style -> piece suffix
VAULTS, COLUMNS = ("flat", "corbel"), ("none", "grid", "aisles", "ring")
COLUMN_STYLES = {"warden": "MKI_PierWarden", "serpent": "MKI_SerpentColumn", "pier": "MKI_Pier"}
FRAMES = {"plain": "", "carved": "_Carved", "corbel": "_Corbel"}     # exterior door frame -> piece suffix
LEAVES = {"stone": "MKI_DoorStone", "plank": "MKI_DoorPlank"}
PAINTS = ("fresh", "faded", "ghost")             # pigment left on painted bands and carvings
_STATS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "kit", "kit_stats.json")
# pieces carrying Paint / IntCarved: they come in paint-fade variants <piece>__faded / __ghost (make_nif.py)
VARIANT_PIECES = {p for p, st in (json.load(open(_STATS)) if os.path.exists(_STATS) else {}).items()
                  if {"Paint", "IntCarved"} & set(st.get("materials", []))}


# ============================================================ extract
DOORWALL, ROOF = "MK_WallDoor", "MK_Roof"
EXT_FRAME = {"MK_WallDoor": "plain", "MK_WallDoor_Carved": "carved", "MK_WallDoor_Corbel": "corbel"}
EXT_LEAF = {"MK_DoorStone": "stone", "MK_Door": "plank"}
is_wall = lambda p: p == "MK_Wall" or p in EXT_FRAME
HALF = CELL // 2          # the exterior sits on whole or half cells
SNAP = 40                 # a wall piece this near a cell edge stands on it (a turned door bay is set back 32)


def extract(layout_json, out_json):
    """Read a settlement laid with the exterior kit (layout.json: [{p, x, y, z, r, s}]) and find every
    enclosed building in it from the pieces alone: roofed cells whose outline is closed by walls.
    Walls give the footprint, MK_WallDoor the door bays, equal footprints one storey apart the storeys.
    A roofed space that is not closed (a colonnade, a market hall) is listed as an open hall; a door
    bay that belongs to no enclosed building is listed under loose_doors."""
    refs = json.load(open(layout_json))
    refs = refs["refs"] if isinstance(refs, dict) else refs
    edges = defaultdict(list)                       # (z, 'h'|'v', a, b) in half cells -> wall refs
    for r in refs:
        if not is_wall(r["p"]) or abs(r.get("s", 1) - 1) > 1e-6:
            continue
        along_x = round(r["r"] / 90) % 2 == 0       # r 0/180: the wall runs east-west
        u, v = (r["x"], r["y"]) if along_x else (r["y"], r["x"])
        line = round(v / HALF)
        if abs(u / HALF - round(u / HALF)) > 0.05 or abs(v - line * HALF) > SNAP:
            print(f"note: {r['p']} at ({r['x']}, {r['y']}) is off the half-cell grid; ignored")
            continue
        k = (round(r["z"]), "h" if along_x else "v", round(u / HALF), line)
        edges[k].append(r)
    roofs = defaultdict(set)                        # wall base z -> roofed cell centres in half cells
    for r in refs:
        if r["p"] == ROOF:
            roofs[round(r["z"]) - CELL].add((round(r["x"] / HALF), round(r["y"] / HALF)))
    side_edge = {"S": lambda c: ("h", c[0], c[1] - 1), "N": lambda c: ("h", c[0], c[1] + 1),
                 "W": lambda c: ("v", c[1], c[0] - 1), "E": lambda c: ("v", c[1], c[0] + 1)}
    step = {"S": (0, -2), "N": (0, 2), "W": (-2, 0), "E": (2, 0)}
    regions, halls, used = [], [], set()
    for z in sorted(roofs):
        todo = set(roofs[z])
        while todo:
            start = todo.pop(); reg, q, closed, rim = {start}, deque([start]), True, []
            while q:
                c = q.popleft()
                for sd in "SNWE":
                    e = (z,) + side_edge[sd](c)
                    if e in edges:
                        rim.append((c, sd, e)); continue
                    n = (c[0] + step[sd][0], c[1] + step[sd][1])
                    if n not in roofs[z]:
                        closed = False
                    elif n not in reg:
                        reg.add(n); todo.discard(n); q.append(n)
            xs, ys = [c[0] for c in reg], [c[1] for c in reg]
            w, d = (max(xs) - min(xs)) // 2 + 1, (max(ys) - min(ys)) // 2 + 1
            zw = next((edges[e][0]["z"] for _, _, e in rim), z)
            rec = dict(x0=(min(xs) - 1) / 2, y0=(min(ys) - 1) / 2, w=w, d=d, z=round(zw / CELL, 6))
            if not closed or not any(e in edges for _, _, e in rim):
                halls.append(dict(rec, kind="open_hall")); continue
            if len(reg) != w * d:
                halls.append(dict(rec, kind="irregular", note="enclosed but not a rectangle: list it as "
                                  "several rectangles in plan.json if it needs an interior")); continue
            doors = []
            for c, sd, e in rim:
                used.add(e)
                dw = next((x for x in edges[e] if x["p"] in EXT_FRAME), None)
                if dw:
                    i = (c[0] - min(xs)) // 2 if sd in "SN" else (c[1] - min(ys)) // 2
                    lf = next((EXT_LEAF[x["p"]] for x in refs if x["p"] in EXT_LEAF and abs(x["z"] - dw["z"]) < 40
                               and math.hypot(x["x"] - dw["x"], x["y"] - dw["y"]) < 90), "stone")
                    doors.append([sd, i, EXT_FRAME[dw["p"]], lf])     # side, bay, frame, leaf
            regions.append(dict(rec, kind="building", storeys=1, doors=sorted(doors), cells=reg))
    out = []
    for r in sorted(regions, key=lambda r: r["z"]):                # stack equal footprints one storey apart
        below = next((o for o in out if o["cells"] == r["cells"]
                      and abs(o["z"] * CELL + o["storeys"] * PITCH - r["z"] * CELL) < 2), None)
        if below:
            below["storeys"] += 1
            if r["doors"]:
                print(f"note: upper-storey door at {bkey(below)} ignored")
        else:
            out.append(r)
    for r in out:
        del r["cells"]; r["key"] = bkey(r)
    loose = [dict(x=w["x"], y=w["y"], z=w["z"], r=w["r"]) for e, ws in sorted(edges.items()) if e not in used
             for w in ws if w["p"] in EXT_FRAME]
    json.dump({"cell": CELL, "storey_pitch": PITCH, "source": os.path.basename(layout_json),
               "buildings": out, "open_halls": halls, "loose_doors": loose}, open(out_json, "w"), indent=1)
    print(f"{len(out)} enclosed buildings ({sum(1 for b in out if b['doors'])} with doors), "
          f"{len(halls)} open or irregular, {len(loose)} loose door bays -> {out_json}")
    for d in loose:
        print(f"  loose door bay at ({d['x']:g}, {d['y']:g}, {d['z']:g}): no enclosed building behind it; "
              "give it an interior_only room in plan.json if it should lead somewhere")


def bkey(b):
    return f"{b['x0']:g},{b['y0']:g}"


# ============================================================ spec model
class Spec:
    def __init__(self, d):
        self.d = d
        self.id = d["id"]
        self.levels = {int(k): v for k, v in d["levels"].items()}
        self.W = max(len(r) for g in self.levels.values() for r in g)
        self.D = max(len(g) for g in self.levels.values())
        for k, g in self.levels.items():
            assert len(g) == self.D and all(len(r) == self.W for r in g), f"{self.id}: level {k} grid must be {self.W}x{self.D}"
        self.doors = d.get("doors", [])
        self.stairs = d.get("stairs", [])
        self.pools = {(p["level"], p["x"], p["y"]) for p in d.get("pools", [])}
        self.sky = {(p["level"], p["x"], p["y"]) for p in d.get("skylights", [])}
        self.columns = {(p["level"], p["x"], p["y"]) for p in d.get("columns", [])}
        self.open = set()
        for e in d.get("open", []):
            self.open.add((e["level"], e["x"], e["y"], e["side"]))
            dx, dy = DV[e["side"]]
            self.open.add((e["level"], e["x"] + dx, e["y"] + dy, OPP[e["side"]]))
        self.door_at = {}
        for dr in self.doors:
            k = (dr["level"], dr["x"], dr["y"], dr["side"])
            self.door_at[k] = dr
            if dr.get("type", "inner") == "inner":
                dx, dy = DV[dr["side"]]
                self.door_at[(dr["level"], dr["x"] + dx, dr["y"] + dy, OPP[dr["side"]])] = dr
        # stairs: c1, c2 on `level`, hole over c2 and landing L on level+1
        # headroom: the well opens over both cells of the flight. Over c1 the floor above is cut too
        # when it is the same room as the hole over c2; where it is void, the flight gets a shaft (wall
        # skins round c1 one storey up, capped) so the climb never meets a ceiling.
        self.holes, self.stair_cells, self.shaft = set(), set(), set()
        for s in self.stairs:
            dx, dy = DV[s["dir"]]
            s["c1"] = (s["x"], s["y"]); s["c2"] = (s["x"] + dx, s["y"] + dy)
            s["L"] = (s["x"] + 2 * dx, s["y"] + 2 * dy)
            k1 = s["level"] + 1
            self.holes.add((k1,) + s["c2"])
            up1, up2 = self.room(k1, *s["c1"]), self.room(k1, *s["c2"])
            if up1 is None:
                self.shaft.add((k1,) + s["c1"])
            elif up1 == up2:
                self.holes.add((k1,) + s["c1"])
            self.stair_cells |= {(s["level"],) + s["c1"], (s["level"],) + s["c2"]}
        # halls: a room letter under "halls" is one tall room. Its lowest level is the floor; the
        # same letter repeated on the levels above is the hall's open air (no floor in between).
        self.info = d.get("rooms", {})
        self.halls = d.get("halls", {})
        self.base, self.top, self.axis = {}, {}, {}
        for k, x, y, r in self.cells():
            if r in self.halls:
                self.base[r] = min(k, self.base.get(r, k)); self.top[r] = max(k, self.top.get(r, k))
        self.air = {(k, x, y) for k, x, y, r in self.cells() if r in self.halls and k > self.base[r]}
        both = lambda k, x, y, sd: {(k, x, y, sd), (k, x + DV[sd][0], y + DV[sd][1], OPP[sd])}
        self.rail, self.gap = set(), set()          # parapet edges; edges left open at a stair head
        for (k, x, y) in self.air:
            for sd, (dx, dy) in DV.items():
                nb = self.room(k, x + dx, y + dy)
                if nb and (k, x + dx, y + dy) not in self.air:
                    ov = self.info.get(nb, {}).get("overlooks", [])
                    if self.room(k, x, y) in ([ov] if isinstance(ov, str) else ov) or (k, x, y, sd) in self.open:
                        self.rail |= both(k, x, y, sd)
        for s in self.stairs:
            if (s["level"] + 1,) + s["c2"] in self.air:
                self.gap |= both(s["level"] + 1, *s["c2"], s["dir"])
        heads = {(s["level"] + 1,) + s["c2"] + (s["dir"],) for s in self.stairs}
        for (k, x, y) in self.holes:                # a parapet round every stair well, open at its head
            for sd, (dx, dy) in DV.items():
                n = (k, x + dx, y + dy)
                if (k, x, y, sd) in heads or n in self.holes or n in self.air or (k, x, y, sd) in self.door_at:
                    continue
                if self.room(*n) and self.room(*n) == self.room(k, x, y):
                    self.rail |= both(k, x, y, sd)
        self.rail -= self.gap
        self.open -= self.rail | self.gap
        self.col_hall = {}
        for h, o in self.halls.items():
            if h not in self.base:
                continue
            k = self.base[h]
            B = {(x, y) for kk, x, y, r in self.cells() if kk == k and r == h}
            wx = max(c[0] for c in B) - min(c[0] for c in B); wy = max(c[1] for c in B) - min(c[1] for c in B)
            self.axis[h] = o.get("axis") or ("x" if wx >= wy else "y")
            around = lambda v: [(v[0] - 1, v[1] - 1), (v[0], v[1] - 1), (v[0] - 1, v[1]), (v[0], v[1])]
            inner = {(c[0] + i, c[1] + j) for c in B for i in (0, 1) for j in (0, 1)}
            inner = {v for v in inner if all(c in B for c in around(v))}
            px, py = (0, 1) if self.axis[h] == "x" else (1, 0)
            pat = o.get("columns", "none")
            pick = (inner if pat == "grid" else
                    {v for v in inner if (v[0] + px, v[1] + py) not in inner or (v[0] - px, v[1] - py) not in inner}
                    if pat == "aisles" else
                    {v for v in inner if 0 < sum((k + 1,) + c in self.air for c in around(v)) < 4}
                    if pat == "ring" else set())
            for s in self.stairs:                   # no column in a flight
                if s["level"] == k:
                    pick -= {(s["c2"][0] + i, s["c2"][1] + j) for i in (0, 1) for j in (0, 1)}
            self.columns |= {(k,) + v for v in pick}
            self.col_hall.update({(k,) + v: h for v in pick})

    def style(self, r):
        return self.info.get(r, {}).get("style") or self.d.get("style") or "carved"

    def paint(self, r):
        return self.info.get(r, {}).get("paint") or self.d.get("paint") or "faded"

    def room(self, k, x, y):
        """Room letter of a cell, or None for void. y counts north; grid rows are listed north first."""
        g = self.levels.get(k)
        if g is None or not (0 <= x < self.W and 0 <= y < self.D):
            return None
        c = g[self.D - 1 - y][x]
        return None if c == "." else c

    def cells(self):
        for k in sorted(self.levels):
            for y in range(self.D):
                for x in range(self.W):
                    r = self.room(k, x, y)
                    if r:
                        yield k, x, y, r

    def edge(self, k, x, y, side):
        """'none' | 'wall' | 'door' | 'load' | 'high' (upper wall of a hall) | 'rail' for the edge of a cell."""
        me = self.room(k, x, y)
        dx, dy = DV[side]
        nb = self.room(k, x + dx, y + dy)
        if (k, x, y, side) in self.gap:
            return "none"
        if (k, x, y, side) in self.rail:
            return "rail"
        if (k, x, y) in self.air:
            return "none" if nb == me else "high"
        if (k, x + dx, y + dy) in self.shaft:        # the well of a flight from below opens into the shaft
            return "none"
        dr = self.door_at.get((k, x, y, side))
        if nb is None:
            return "load" if dr else "wall"
        if dr:
            return "door"
        if nb == me or (k, x, y, side) in self.open:
            return "none"
        return "wall"


# ============================================================ validate
def validate(sp, buildings=None):
    err, warn = [], []
    E = lambda m: err.append(f"{sp.id}: {m}")
    cells = {(k, x, y) for k, x, y, _ in sp.cells()}
    for h, o in sp.halls.items():
        if h not in sp.base:
            E(f"hall {h} is not on any level"); continue
        if o.get("vault", "flat") not in VAULTS or o.get("columns", "none") not in COLUMNS or o.get("axis", "x") not in "xy":
            E(f"hall {h}: vault is one of {VAULTS}, columns one of {COLUMNS}, axis x or y")
        if o.get("column_style", "warden") not in COLUMN_STYLES:
            E(f"hall {h}: column_style is one of {sorted(COLUMN_STYLES)}")
        if o.get("vault") == "corbel" and sp.top[h] == sp.base[h]:
            E(f"hall {h}: a corbel vault needs the hall to be at least two levels high")
    for (k, x, y) in sorted(sp.air):
        if sp.room(k - 1, x, y) != sp.room(k, x, y):
            E(f"hall air {k, x, y} must stand over a cell of the same hall")
    for r, i in sp.info.items():
        if i.get("style") and i["style"] not in STYLES:
            E(f"room {r}: style is one of {sorted(STYLES)}")
        for h in ([i["overlooks"]] if isinstance(i.get("overlooks"), str) else i.get("overlooks", [])):
            if h not in sp.halls:
                E(f"room {r} overlooks {h}, which is not a hall")
    if sp.d.get("style") and sp.d["style"] not in STYLES:
        E(f"style is one of {sorted(STYLES)}")
    for r, i in list(sp.info.items()) + [("(cell)", sp.d)]:
        if i.get("paint") and i["paint"] not in PAINTS:
            E(f"{r}: paint is one of {PAINTS}")
    for dr in sp.doors:
        if dr.get("frame", "plain") not in FRAMES or dr.get("leaf", "stone") not in LEAVES:
            E(f"door {dr}: frame is one of {sorted(FRAMES)}, leaf one of {sorted(LEAVES)}")
    for s in sp.stairs:
        k1 = s["level"] + 1
        a, b = sp.room(k1, *s["c1"]), sp.room(k1, *s["c2"])
        if a is not None and a != b and (k1,) + s["c1"] not in sp.air:
            warn.append(f"{sp.id}: stair {s['c1']}: the room above its foot is another room, so its well opens "
                        "over the upper cell only (low headroom at the first steps)")
    for dr in sp.doors:
        k, x, y, s = dr["level"], dr["x"], dr["y"], dr["side"]
        if (k, x, y) not in cells:
            E(f"door on a void cell {k, x, y, s}"); continue
        dx, dy = DV[s]
        nb = sp.room(k, x + dx, y + dy)
        if (k, x, y) in sp.air or (k, x + dx, y + dy) in sp.air:
            E(f"door {k, x, y, s} opens into the air of a hall"); continue
        if dr.get("type", "inner") == "load":
            if nb is not None:
                E(f"load door {k, x, y, s} must face void")
            if (k, x, y) in sp.holes or (k, x, y) in sp.pools:
                E(f"load door {k, x, y, s} opens onto a stair hole or a pool")
            if (k, x, y) in sp.stair_cells:
                st = [t for t in sp.stairs if (t["level"],) + t["c2"] == (k, x, y)]
                if st or s == [t for t in sp.stairs if (t["level"],) + t["c1"] == (k, x, y)][0]["dir"]:
                    E(f"load door {k, x, y, s} is blocked by a stair")
        elif nb is None:
            E(f"inner door {k, x, y, s} faces void")
    for s in sp.stairs:
        k = s["level"]
        r1, r2 = sp.room(k, *s["c1"]), sp.room(k, *s["c2"])
        if not r1 or r1 != r2 or (k,) + s["c1"] in sp.air or (k,) + s["c2"] in sp.air:
            E(f"stair {s['c1']}->{s['c2']} needs two floor cells of one room on level {k}")
        if not sp.room(k + 1, *s["c2"]):
            E(f"stair hole {s['c2']} must be a room cell on level {k + 1}")
        if not sp.room(k + 1, *s["L"]) or (k + 1,) + s["L"] in sp.air:
            E(f"stair landing {s['L']} must be a floor cell on level {k + 1}")
        elif sp.edge(k + 1, *s["c2"], s["dir"]) != "none":
            E(f"a wall closes the top of stair {s['c1']}->{s['c2']}")
        if (k + 1,) + s["L"] in sp.holes or (k + 1,) + s["L"] in sp.pools:
            E(f"stair landing {s['L']} is a hole or a pool")
        for c in (s["c1"], s["c2"]):
            if (k,) + c in sp.pools or (k,) + c in sp.holes:
                E(f"stair cell {c} is a pool or under-stair hole")
        if sum(1 for t in sp.stairs if (t["level"],) + t["c1"] in ((k,) + s["c1"], (k,) + s["c2"])
               or (t["level"],) + t["c2"] in ((k,) + s["c1"], (k,) + s["c2"])) > 1:
            E(f"stairs overlap at {s['c1']}")
    for p in sp.pools:
        if p not in cells or p in sp.air:
            E(f"pool on void {p}")
        if sp.room(p[0] - 1, p[1], p[2]):
            warn.append(f"{sp.id}: pool {p} lowers the ceiling of the room below by 48u")
    for p in sp.sky:
        if p not in cells or sp.room(p[0] + 1, p[1], p[2]):
            E(f"skylight {p} needs a room cell with void above")
    # reachability from the first load door
    adj = defaultdict(set)
    for k, x, y, r in sp.cells():
        for s, (dx, dy) in DV.items():
            if sp.edge(k, x, y, s) in ("none", "door") and sp.room(k, x + dx, y + dy):
                a, b = (k, x, y), (k, x + dx, y + dy)
                # the solid upper half of a stair blocks walking through c2; a hole cannot be crossed
                if a in sp.holes or b in sp.holes or a in sp.air or b in sp.air:
                    continue
                if any((t["level"],) + t["c2"] in (a, b) for t in sp.stairs):
                    continue
                adj[a].add(b); adj[b].add(a)
    for s in sp.stairs:
        a, b = (s["level"],) + s["c1"], (s["level"] + 1,) + s["L"]
        adj[a].add(b); adj[b].add(a)
    loads = [d for d in sp.doors if d.get("type") == "load"]
    if not loads:
        E("no load door")
    else:
        st = (loads[0]["level"], loads[0]["x"], loads[0]["y"])
        seen, q = {st}, deque([st])
        while q:
            for n in adj[q.popleft()]:
                if n not in seen:
                    seen.add(n); q.append(n)
        solid = sp.holes | {(t["level"],) + t["c2"] for t in sp.stairs}
        lost = sorted(c for c in cells - seen - solid - sp.air)
        if lost:
            E(f"cells not reachable from the load door: {lost[:8]}{'...' if len(lost) > 8 else ''}")
    # exterior match
    ex = sp.d.get("exterior")
    if ex:
        ox, oy = ex.get("origin_cell", [0, 0]); k0 = ex.get("level", 0)
        w, d, st = ex["w"], ex["d"], ex.get("storeys", 1)
        foot = {(x, y) for x in range(ox, ox + w) for y in range(oy, oy + d)}
        for k in range(k0, k0 + st):
            got = {(x, y) for kk, x, y in cells if kk == k}
            if got != foot:
                E(f"level {k} is {len(got)} cells but the exterior footprint is {w}x{d} at cell {ox, oy}")
        env = {int(a): b for a, b in sp.d.get("envelope", {}).items()}
        for k in sorted(sp.levels):
            got = {(x, y) for kk, x, y in cells if kk == k}
            if k0 <= k < k0 + st or not got:
                continue
            if k in env:
                x0, y0, x1, y1 = env[k]
                out = [c for c in got if not (x0 <= c[0] < x1 and y0 <= c[1] < y1)]
                if out:
                    E(f"level {k} leaves its envelope {env[k]}: {sorted(out)[:6]}")
            elif k > k0:
                E(f"level {k} is above the exterior's {st} storey(s)")
            else:
                warn.append(f"{sp.id}: level {k} ({len(got)} cells) is below ground and not shown by the exterior")
        want = set()
        for dd in ex.get("doors", []):
            side, i = dd[:2]
            want.add((k0, ox + i, oy, "S") if side == "S" else (k0, ox + i, oy + d - 1, "N") if side == "N"
                     else (k0, ox, oy + i, "W") if side == "W" else (k0, ox + w - 1, oy + i, "E"))
        have = {(dr["level"], dr["x"], dr["y"], dr["side"]) for dr in loads if not dr.get("to_cell")}
        if want != have:
            E(f"load doors {sorted(have)} do not match the exterior doors {sorted(want)}")
    return err, warn


# ============================================================ compile
def compile_spec(sp, buildings=None):
    refs, marks = [], []
    def P(p, x, y, z, r=0, room=None):
        ref = dict(p=p, x=round(x, 2), y=round(y, 2), z=round(z, 2), r=r % 360, s=1.0)
        pv = sp.paint(room) if room else sp.d.get("paint", "faded")
        if pv != "fresh" and p in VARIANT_PIECES:
            ref["tex"] = pv                        # texture variant: <piece>__<tex>.nif (see make_nif.py)
        refs.append(ref)

    def at(x, y, rot, lx, ly):                     # a piece's local point, placed at (x, y) turned rot
        c, s_ = math.cos(math.radians(rot)), math.sin(math.radians(rot))
        return x + lx * c - ly * s_, y + lx * s_ + ly * c
    M = lambda t, x, y, z, f=None, **kw: marks.append(dict(type=t, x=round(x, 1), y=round(y, 1), z=round(z, 1), facing=f, **kw))
    cx = lambda x: (x + .5) * CELL
    piers = set()                                  # (level, vx, vy)
    walls = defaultdict(set)                       # (level, vx, vy) -> set of (cell, side) wall edges

    def edge_pos(x, y, side):
        dx, dy = DV[side]
        return cx(x) + dx * CELL / 2, cx(y) + dy * CELL / 2

    def edge_verts(x, y, side):
        return {"S": [(x, y), (x + 1, y)], "N": [(x, y + 1), (x + 1, y + 1)],
                "W": [(x, y), (x, y + 1)], "E": [(x + 1, y), (x + 1, y + 1)]}[side]

    def put_edge(k, x, y, side, kind, door=None):
        ex, ey = edge_pos(x, y, side)
        z = k * PITCH
        dx, dy = DV[side]
        inward = FACE[OPP[side]]
        r = sp.room(k, x, y)
        if kind == "rail":                         # one parapet per edge, laid from the floor side
            if (k, x, y) not in sp.air and (k, x, y) not in sp.holes:
                P("MKI_Rail", ex, ey, z, WROT[side], r)
                M("portal", ex, ey, z + 128, inward, level=k, rooms=[r, sp.room(k, x + dx, y + dy)], size=[CELL, 256])
            return
        if kind == "high":                         # upper register of a hall wall
            corbel = (sp.halls[r].get("vault") == "corbel" and (k + 1, x, y) not in sp.air
                      and side in ("NS" if sp.axis[r] == "x" else "EW"))
            P("MKI_Vault" if corbel else "MKI_WallHigh", ex, ey, z, WROT[side], r)
            if not corbel:
                M("niche_light", ex - dx * 22, ey - dy * 22, z + 110, inward, level=k, room=r,
                  note="lamp niche high on the hall wall")
        elif kind == "wall":
            P("MKI_Wall" + STYLES[sp.style(r)], ex, ey, z, WROT[side], r)
        else:                                      # doorway: the exterior's frame on a load door
            P("MKI_WallDoor" + STYLES[sp.style(r)] + FRAMES[(door or {}).get("frame", "plain")], ex, ey, z, WROT[side], r)
        for v in edge_verts(x, y, side):
            piers.add((k,) + v); walls[(k,) + v].add((x, y, side))
        if kind in ("wall", "high"):
            return
        if kind == "load":                         # the leaf on the doorway's socket 'door' (hinge -50, 12, 16)
            hx, hy = at(ex, ey, WROT[side], -50, 12)
            P(LEAVES[door.get("leaf", "stone")], hx, hy, z + 16, WROT[side])
            M("load_door", ex, ey, z, inward, room=sp.room(k, x, y), level=k,
              arrive=[round(ex - dx * 96, 1), round(ey - dy * 96, 1), z],
              to=door.get("to_cell") or "exterior", ext=door.get("ext"), door_id=door.get("id"),
              main=door is next(d for d in sp.doors if d.get("type") == "load"))
        elif side in ("S", "W"):                   # one marker per passage (emit from one side only)
            M("inner_door", ex, ey, z, inward, level=k, rooms=[sp.room(k, x, y), sp.room(k, x + dx, y + dy)],
              note="open passage 104x172x64 over a 16u threshold; optional door leaf (MKI_DoorPlank or a vanilla DOOR)")
        elif (k, x + dx, y + dy, OPP[side]) not in sp.door_at:
            pass

    room_cells = defaultdict(list)
    for k, x, y, r in sp.cells():
        z = k * PITCH
        room_cells[(k, r)].append((x, y))
        # floor
        if (k, x, y) in sp.holes or (k, x, y) in sp.air:
            pass
        elif (k, x, y) in sp.pools:
            P("MKI_Slab", cx(x), cx(y), z - 48)
            for side, (dx, dy) in DV.items():      # kerb on every edge to the surrounding floor
                n = (k, x + dx, y + dy)
                if sp.room(*n) and n not in sp.pools and n not in sp.holes and n not in sp.air \
                        and sp.edge(k, x, y, side) == "none":
                    ex, ey = edge_pos(x, y, side)
                    P("MKI_PoolKerb", ex, ey, z, WROT[side], r)
            M("water", cx(x), cx(y), z - 14, None, level=k, room=r, size=[CELL, CELL],
              note="water plane; basin floor at z-48")
        else:
            P("MKI_Slab", cx(x), cx(y), z)
        # ceiling
        if (k + 1, x, y) in sp.shaft:              # stair shaft: skins round the cell one storey up, capped
            for side in "SNWE":
                if sp.edge(k + 1, x, y, side) == "none" or any(
                        (k,) + t["c2"] == (k, x + DV[side][0], y + DV[side][1]) for t in sp.stairs
                        if (k,) + t["c1"] == (k, x, y)):
                    continue
                ex, ey = edge_pos(x, y, side)
                P("MKI_Wall" + STYLES[sp.style(r)], ex, ey, z + PITCH, WROT[side], r)
            P("MKI_Slab", cx(x), cx(y), z + 2 * PITCH)
        elif not sp.room(k + 1, x, y):
            if (k, x, y) in sp.sky:                # light well: 4 skins round the cell above, capped
                for side in "SNWE":
                    if (k, x + DV[side][0], y + DV[side][1]) in sp.sky:
                        continue                   # neighbouring skylights share one shaft
                    ex, ey = edge_pos(x, y, side)
                    P("MKI_Wall", ex, ey, z + PITCH, WROT[side])
                if not sp.room(k + 2, x, y):       # else the floor two levels up already caps the well
                    P("MKI_Slab", cx(x), cx(y), z + 2 * PITCH)
                M("skylight", cx(x), cx(y), z + 2 * PITCH - 52, None, level=k, room=r,
                  note="light well 192x192x304 above the ceiling; put the sun-beam FX and key light here")
            else:
                P("MKI_Slab", cx(x), cx(y), z + PITCH)
        # edges
        for side in "SNWE":
            e = sp.edge(k, x, y, side)
            if e != "none":
                put_edge(k, x, y, side, e, sp.door_at.get((k, x, y, side)))
    # inner-door markers were emitted from the S/W side only; add the ones only reachable from N/E
    seen_inner = {(m["x"], m["y"], m["z"]) for m in marks if m["type"] == "inner_door"}
    for (k, x, y, side), dr in sp.door_at.items():
        if dr.get("type", "inner") == "inner":
            ex, ey = edge_pos(x, y, side)
            if (round(ex, 1), round(ey, 1), k * PITCH) not in seen_inner:
                dx, dy = DV[side]
                M("inner_door", ex, ey, k * PITCH, FACE[OPP[side]], level=k,
                  rooms=[sp.room(k, x, y), sp.room(k, x + dx, y + dy)],
                  note="open passage 104x172x64 over a 16u threshold; optional door leaf (MKI_DoorPlank or a vanilla DOOR)")
                seen_inner.add((round(ex, 1), round(ey, 1), k * PITCH))
    for s in sp.stairs:
        k = s["level"]; z = k * PITCH
        P("MKI_Stair", cx(s["c1"][0]), cx(s["c1"][1]), z, SROT[s["dir"]])
        dx, dy = DV[s["dir"]]
        M("stair", cx(s["c1"][0]) - dx * 64, cx(s["c1"][1]) - dy * 64, z, FACE[s["dir"]], level=k,
          top=[cx(s["L"][0]) - dx * 64, cx(s["L"][1]) - dy * 64, z + PITCH],
          note="foot of the flight; keep the 128u approach and the landing clear of furniture")
    for (k, vx, vy) in sp.columns:               # a column runs up for as long as it stands in hall air
        piers.add((k, vx, vy))
        kk = k + 1
        while any((kk, a, b) in sp.air for a in (vx - 1, vx) for b in (vy - 1, vy)):
            piers.add((kk, vx, vy)); kk += 1
    for (k, vx, vy) in sorted(piers):
        h = sp.col_hall.get((k, vx, vy))
        free = h and not walls.get((k, vx, vy))
        P(COLUMN_STYLES[sp.halls[h].get("column_style", "warden")] if free else "MKI_Pier", vx * CELL, vy * CELL, k * PITCH,
          room=h)
        # sconce points: a pier face looking into a room across a straight run of wall, or any
        # free face of a column
        for f, (nx, ny) in DV.items():
            # the two cells on the (nx,ny) side of this vertex
            if nx:
                ca, cb = (vx + (0 if nx > 0 else -1), vy - 1), (vx + (0 if nx > 0 else -1), vy)
                back = OPP[f]
            else:
                ca, cb = (vx - 1, vy + (0 if ny > 0 else -1)), (vx, vy + (0 if ny > 0 else -1))
                back = OPP[f]
            ra, rb = sp.room(k, *ca), sp.room(k, *cb)
            if not ra or ra != rb or (k,) + ca in sp.holes or (k,) + cb in sp.holes or (k,) + ca in sp.air:
                continue
            ea, eb = sp.edge(k, *ca, back), sp.edge(k, *cb, back)
            free = (k, vx, vy) in sp.columns and not walls.get((k, vx, vy))
            if free or (ea in ("wall", "door", "load") and eb in ("wall", "door", "load")):
                if any((t["level"],) + c in ((k,) + ca, (k,) + cb) for t in sp.stairs for c in (t["c1"], t["c2"])):
                    continue
                M("sconce", vx * CELL + nx * 42, vy * CELL + ny * 42, k * PITCH + 150, FACE[f], level=k, room=ra,
                  note="wall light on the pier face")
    # hall shrine: the Sleeping Hist stele between two rearing serpents, 150 in from a wall: the wall
    # facing the hall's first door if it has clear floor, else the nearest clear place along any wall
    for h, o in sp.halls.items():
        if h not in sp.base or not o.get("shrine", True):
            continue
        k = sp.base[h]
        B = {(x, y) for kk, x, y, r in sp.cells() if kk == k and r == h}
        dk = next((key for key, d in sorted(sp.door_at.items(), key=lambda t: (t[1].get("type") != "load", t[0]))
                   if key[0] == k and key[1:3] in B), None)
        if not dk:
            continue
        sd = dk[3]                                  # the wall of the hall the first door is in
        xs, ys = [c[0] for c in B], [c[1] for c in B]
        cands = []                                  # (rank, anchor, facing): every wall of the hall, each
        for wall in "NSEW":                         # cell centre and grid vertex along it, 150 inward
            fx, fy = DV[wall]
            if wall in "NS":
                line = ((max(ys) + 1) if wall == "N" else min(ys)) * CELL - fy * 150
                pts = [(t / 2 * CELL, line) for t in range(2 * min(xs) + 1, 2 * max(xs) + 2)]
                mid = (min(xs) + max(xs) + 1) / 2 * CELL
            else:
                line = ((max(xs) + 1) if wall == "E" else min(xs)) * CELL - fx * 150
                pts = [(line, t / 2 * CELL) for t in range(2 * min(ys) + 1, 2 * max(ys) + 2)]
                mid = (min(ys) + max(ys) + 1) / 2 * CELL
            for px, py in pts:
                off = abs((px if wall in "NS" else py) - mid)
                cands.append(((wall != OPP[sd], wall == sd, off), (px, py), FACE[OPP[wall]], wall))
        ok = None
        for _, (ax, ay), face, wall in sorted(cands):
            spots = [at(ax, ay, face, lx, 0) for lx in (-92, 0, 92)]
            cl = {(int(math.floor(px / CELL)), int(math.floor(py / CELL))) for sx, sy in spots
                  for px, py in ((sx + a, sy + b) for a in (-58, 58) for b in (-58, 58))}
            if not all(c in B and (k,) + c not in sp.holes | sp.pools | sp.stair_cells | sp.sky for c in cl):
                continue
            if any(c[0] == k and max(abs(sx - c[1] * CELL), abs(sy - c[2] * CELL)) < 104
                   for sx, sy in spots for c in sp.columns):
                continue                            # a free column too close
            if any(sp.edge(k, *c, wall) in ("door", "load") for c in cl):
                continue                            # never in front of a doorway
            ok = (ax, ay, face, spots); break
        if not ok:
            print(f"  note: {sp.id}: no clear floor for hall {h}'s shrine; left out")
            continue
        ax, ay, face, spots = ok
        for i, (sx, sy) in enumerate(spots):
            P("MKI_HistStele" if i == 1 else "MKI_SerpentGuardian", sx, sy, k * PITCH, face, h)
        M("feature", ax, ay, k * PITCH, face, level=k, room=h,
          note="hall shrine: Sleeping Hist stele flanked by two serpent guardians; offering spot in front")

    # room bounds and portals (the engine's occlusion: one box per rectangle of a room, a portal
    # in every opening between two rooms, level to level through each stair hole)
    for (k, r), cs in sorted(room_cells.items()):
        left = set(cs)
        while left:
            x0, y0 = min(left, key=lambda c: (c[1], c[0]))
            x1 = x0
            while (x1 + 1, y0) in left:
                x1 += 1
            y1 = y0
            while all((x, y1 + 1) in left for x in range(x0, x1 + 1)):
                y1 += 1
            left -= {(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)}
            M("room_bound", (x0 + x1 + 1) / 2 * CELL, (y0 + y1 + 1) / 2 * CELL, k * PITCH + 128, None, level=k, room=r,
              size=[(x1 - x0 + 1) * CELL, (y1 - y0 + 1) * CELL, PITCH], min=[x0 * CELL, y0 * CELL, k * PITCH - 48],
              max=[(x1 + 1) * CELL, (y1 + 1) * CELL, k * PITCH + 256])
    for m in [m for m in marks if m["type"] == "inner_door"]:
        M("portal", m["x"], m["y"], m["z"] + 84, m["facing"], level=m["level"], rooms=m["rooms"], size=[96, 168])
    for (k, x, y, side) in sorted(sp.open):
        if side in ("S", "W"):
            ex, ey = edge_pos(x, y, side)
            dx, dy = DV[side]
            M("portal", ex, ey, k * PITCH + 128, FACE[OPP[side]], level=k,
              rooms=[sp.room(k, x, y), sp.room(k, x + dx, y + dy)], size=[CELL, 256])
    for s in sp.stairs:
        k = s["level"]
        if (k + 1,) + s["c2"] in sp.air:           # an open flight inside a hall: no floor to pass
            continue
        M("portal", cx(s["c2"][0]), cx(s["c2"][1]), (k + 1) * PITCH - 24, None, level=k, horizontal=True,
          rooms=[sp.room(k, *s["c2"]), sp.room(k + 1, *s["c2"])], levels=[k, k + 1], size=[CELL, CELL])
    for (k, r), cs in sorted(room_cells.items()):
        mx = sum(c[0] for c in cs) / len(cs); my = sum(c[1] for c in cs) / len(cs)
        ok = [c for c in cs if (k,) + c not in sp.holes and (k,) + c not in sp.sky and (k + 1,) + c not in sp.air
              and not any((t["level"],) + t["c2"] == (k,) + c for t in sp.stairs)]
        ok.sort(key=lambda c: (c[0] - mx) ** 2 + (c[1] - my) ** 2)
        lights = ok[:1] + [c for c in ok[1:] if len(cs) > 6 and (c[0] - ok[0][0]) % 2 == 0 and (c[1] - ok[0][1]) % 2 == 0]
        drop = (k - sp.base[r]) * PITCH + 256 if r in sp.halls else 256
        for c in lights:
            M("ceiling_light", cx(c[0]), cx(c[1]), k * PITCH + 256 - 2, None, level=k, room=r, above_floor=drop,
              note="hang from the bronze boss of the slab above")
        if (k,) + cs[0] in sp.air:
            continue
        info = sp.info.get(r, {})
        hall = dict(sp.halls[r], levels=sp.top[r] - k + 1, axis=sp.axis[r]) if r in sp.halls else None
        M("room", cx(mx), cx(my), k * PITCH, None, level=k, room=r, cells=len(cs),
          clear_height=256 + (PITCH * (hall["levels"] - 1) if hall else 0), style=sp.style(r), hall=hall,
          use=info.get("use", ""), note=info.get("note", ""))
    return refs, marks


def check_refs(cid, refs):
    """Snap and overlap checks on compiled references (every piece on its lattice, no two pieces
    of one kind in the same place, every door leaf in a doorway)."""
    err, seen = [], set()
    for r in refs:
        k = (r["p"], r["x"], r["y"], r["z"], r["r"])
        if k in seen:
            err.append(f"{cid}: duplicate {k}")
        seen.add(k)
        if r["p"] in LEAVES.values():
            if not any(q["p"].startswith("MKI_WallDoor") and q["r"] == r["r"] and q["z"] == r["z"] - 16 for q in refs):
                err.append(f"{cid}: door leaf without a doorway {k}")
            continue
        if r["p"] in ("MKI_HistStele", "MKI_SerpentGuardian"):
            continue
        fx, fy = r["x"] % CELL, r["y"] % CELL
        on = {"MKI_Slab": fx == 128 and fy == 128, "MKI_Stair": fx == 128 and fy == 128}.get(
            r["p"], fx == 0 and fy == 0 if r["p"] in COLUMN_STYLES.values() else sorted((fx, fy)) == [0, 128])
        if not on or r["r"] % 90 or (r["z"] % PITCH not in (0, PITCH - 48)):
            err.append(f"{cid}: off-grid {k}")
    return err


def exterior_door_world(b, side, i):
    """World position (units) and outward facing of an exterior door of a building record."""
    x0, y0, w, d = b["x0"], b["y0"], b["w"], b["d"]
    z = b["z"] * CELL
    px, py = {"S": (x0 + i + .5, y0), "N": (x0 + i + .5, y0 + d), "W": (x0, y0 + i + .5), "E": (x0 + w, y0 + i + .5)}[side]
    return [round(px * CELL, 1), round(py * CELL, 1), round(z, 1)], FACE[side]


def compile_all(specs_dir, out, buildings_json=None):
    bl = {}
    if buildings_json and os.path.exists(buildings_json):
        data = json.load(open(buildings_json))
        for b in data["buildings"] + data.get("interior_only", []):
            bl[b["key"]] = b
    os.makedirs(os.path.join(out, "cells"), exist_ok=True)
    rows, mrows, drows, index, bad = [], [], [], [], 0
    for fn in sorted(os.listdir(specs_dir)):
        if not fn.endswith(".json"):
            continue
        d = json.load(open(os.path.join(specs_dir, fn)))
        sp = Spec(d)
        err, warn = validate(sp)
        for w in warn:
            print("  note:", w)
        if err:
            bad += 1
            for e in err:
                print("  ERROR:", e)
            continue
        refs, marks = compile_spec(sp)
        for e in check_refs(sp.id, refs):
            bad += 1; print("  ERROR:", e)
        ex = d.get("exterior") or {}
        b = bl.get(ex.get("key", ""))
        for m in marks:
            if m["type"] == "load_door" and m["to"] == "exterior" and b:
                ox, oy = ex.get("origin_cell", [0, 0])
                gx, gy = int(m["x"] // CELL), int(m["y"] // CELL)
                side = {0: "S", 180: "N", 270: "W", 90: "E"}[m["facing"]]
                # facing is inward; the wall side is the opposite
                i = (round((m["x"] - CELL / 2) / CELL) - ox) if side in "SN" else (round((m["y"] - CELL / 2) / CELL) - oy)
                pos, face = exterior_door_world(b, side, i)
                m["ext"] = dict(building=ex["key"], side=side, index=i, pos=pos, facing=face)
        cnt = defaultdict(int)
        for r in refs:
            cnt[r["p"]] += 1
        cell = dict(id=sp.id, name=d.get("name", sp.id), editor_id=d.get("editor_id", "MKI" + sp.id.title().replace("_", "")),
                    exterior=ex, size_cells=[sp.W, sp.D], levels=sorted(sp.levels), storey_pitch=PITCH,
                    rooms=d.get("rooms", {}), counts=dict(cnt), refs=refs, markers=marks, spec=d)
        json.dump(cell, open(os.path.join(out, "cells", sp.id + ".json"), "w"), separators=(",", ":"))
        for i, r in enumerate(refs):
            rows.append([sp.id, i, r["p"] + (f"__{r['tex']}" if r.get("tex") else "") + ".nif", r["x"], r["y"], r["z"],
                         r["r"], (-r["r"]) % 360, r["s"]])
        for i, m in enumerate(marks):
            extra = {k: v for k, v in m.items() if k not in ("type", "x", "y", "z", "facing")}
            mrows.append([sp.id, i, m["type"], m["x"], m["y"], m["z"], "" if m["facing"] is None else m["facing"],
                          "" if m["facing"] is None else (-m["facing"]) % 360, json.dumps(extra, separators=(",", ":"))])
            if m["type"] == "load_door":
                e = m.get("ext") if isinstance(m.get("ext"), dict) else None
                drows.append([sp.id, m.get("door_id") or "", m["x"], m["y"], m["z"], (-m["facing"]) % 360,
                              *m["arrive"], m["to"], e["building"] if e else "", e["side"] if e else "",
                              e["index"] if e else "", *(e["pos"] if e else ["", "", ""]),
                              (-e["facing"]) % 360 if e else ""])
        index.append(dict(id=sp.id, name=cell["name"], exterior=ex.get("key"), levels=cell["levels"], refs=len(refs),
                          markers=len(marks), counts=dict(cnt)))
        print(f"{sp.id}: {len(refs)} refs {dict(cnt)}, {len(marks)} markers")

    def wcsv(name, head, data):
        with open(os.path.join(out, name), "w", newline="") as f:
            w = csv.writer(f); w.writerow(head); w.writerows(data)
    wcsv("interior_placements.csv", ["cell", "ref", "model", "pos_x", "pos_y", "pos_z", "rot_z_ccw_deg", "rot_z_skyrim_deg", "scale"], rows)
    wcsv("interior_markers.csv", ["cell", "marker", "type", "pos_x", "pos_y", "pos_z", "facing_ccw_deg", "facing_skyrim_deg", "data"], mrows)
    wcsv("doors.csv", ["cell", "door_id", "int_x", "int_y", "int_z", "int_facing_skyrim_deg", "arrive_x", "arrive_y", "arrive_z",
                       "to", "ext_building", "ext_side", "ext_index", "ext_x", "ext_y", "ext_z", "ext_facing_skyrim_deg"], drows)
    json.dump(index, open(os.path.join(out, "cells.json"), "w"), indent=1)
    tot = defaultdict(int)
    for c in index:
        for p, n in c["counts"].items():
            tot[p] += n
    print(f"{len(index)} cells, {len(rows)} refs {dict(tot)}; {bad} spec(s) failed")
    return bad


# ============================================================ plan (auto layout)
def auto_spec(b, opt):
    """Interior spec for one exterior building record. opt: id, name, cellar (bool), partition (bool),
    rooms {letter: {use}}. Tries candidate layouts and keeps the first that validates."""
    w, d, st = b["w"], b["d"], b.get("storeys", 1)
    M = 1                                            # margin so a cellar stair may start outside
    W, D = w + 2 * M, d + 2 * M
    foot = [(x, y) for x in range(M, M + w) for y in range(M, M + d)]
    loads = []
    for dd in b["doors"]:
        side, i = dd[:2]
        x, y = {"S": (M + i, M), "N": (M + i, M + d - 1), "W": (M, M + i), "E": (M + w - 1, M + i)}[side]
        loads.append(dict(level=0, x=x, y=y, side=side, type="load", frame=dd[2] if len(dd) > 2 else "plain",
                          leaf=dd[3] if len(dd) > 3 else "stone"))
    door_cells = {(l["x"], l["y"]) for l in loads}

    def lines(cands_c2, need_c1_in):
        out = []
        for c2 in cands_c2:
            for dr, (dx, dy) in DV.items():
                c1 = (c2[0] - dx, c2[1] - dy); L = (c2[0] + dx, c2[1] + dy)
                if L not in foot or (need_c1_in and c1 not in foot):
                    continue
                score = (L in door_cells) * 2 + (c1 not in foot) + (c2[1] != M + d - 1 and c2[0] not in (M, M + w - 1)) * .5
                out.append((score, c1, c2, L, dr))
        return sorted(out)

    free = [c for c in foot if c not in door_cells]
    flights = lines(free, True) if st > 1 else []
    if st <= 2:
        ups = [(f,) for f in flights] or [()]
    else:                                            # one flight per storey; a flight never starts where
        ups = []                                     # the one below it runs, so they wind up the building
        def wind(seq):
            if len(ups) >= 400:
                return
            if len(seq) == st - 1:
                ups.append(tuple(seq)); return
            for f in flights:
                if not seq or not ({f[1], f[2]} & {seq[-1][1], seq[-1][2]}):
                    wind(seq + [f])
        wind([])
    part = [None]
    if opt.get("partition", w >= 3):
        for col in ([M + w - 1, M] if w >= d else []):
            if not any(c[0] == col for c in door_cells):
                for row in range(M, M + d):
                    part.append((col, row))
    for up in ups:
        for pc in reversed(part):
            if not up and st > 1:
                continue
            used = {c for f in up[:1] for c in f[1:4]}
            downs = [None]
            if opt.get("cellar"):
                downs = [t for t in lines([c for c in free if c not in used], False) if t[1] not in used and t[3] not in used] or [None]
                if downs == [None]:
                    continue
            for dn in downs:
                g = {}
                def grid(fn):
                    return ["".join(fn(x, D - 1 - r) for x in range(W)) for r in range(D)]
                B = lambda x, y: "B" if pc and x == pc[0] else "A"
                g["0"] = grid(lambda x, y: B(x, y) if (x, y) in foot else ".")
                hall = opt.get("hall")
                hall = {} if hall is True else hall
                gal = set()
                if hall is not None and st == 2:     # the main room rises through both storeys; the
                    L, dr = up[0][3], up[0][4]       # upper floor is a gallery along the stair head
                    gal = {c for c in foot if (c[1] == L[1] if dr in "NS" else c[0] == L[0]) or (pc and c[0] == pc[0])}
                for k in range(1, st):
                    g[str(k)] = grid(lambda x, y, k=k: "." if (x, y) not in foot else
                                     "A" if gal and (x, y) not in gal else chr(ord("C") + k - 1))
                doors = [dict(l) for l in loads]
                stairs = []
                if pc:
                    doors.append(dict(level=0, x=pc[0], y=pc[1], side="W" if pc[0] > M else "E", type="inner"))
                for k, f in enumerate(up):
                    stairs.append(dict(level=k, x=f[1][0], y=f[1][1], dir=f[4]))
                if dn:
                    cel = set(foot) | {dn[1]}
                    if dn[1] not in foot:          # foot of the stair lies outside: widen the cellar by that strip
                        cel |= ({(dn[1][0], y) for y in range(M, M + d)} if dn[4] in "EW"
                                else {(x, dn[1][1]) for x in range(M, M + w)})
                    g["-1"] = grid(lambda x, y: "K" if (x, y) in cel else ".")
                    stairs.append(dict(level=-1, x=dn[1][0], y=dn[1][1], dir=dn[4]))
                rooms = {"A": dict(use=opt.get("use", "main room")), "B": dict(use=opt.get("use_b", "side room")),
                         "K": dict(use="cellar store", style=opt.get("style_cellar", "plain")),
                         "C": dict(use="gallery", overlooks="A") if gal else dict(use="upper room")}
                for r_, key in (("A", "style"), ("B", "style_b"), ("C", "style_up")):
                    if opt.get(key) or opt.get("style"):
                        rooms[r_]["style"] = opt.get(key) or opt["style"]
                for k in range(2, st):
                    rooms[chr(ord("C") + k - 1)] = dict(rooms["C"])
                letters = {c for row in sum(g.values(), []) for c in row if c != "."}
                spec = dict(id=opt["id"], name=opt.get("name", opt["id"]), generated=True, paint=opt.get("paint", "faded"),
                            exterior=dict(key=b["key"], w=w, d=d, storeys=st, doors=b["doors"], origin_cell=[M, M], level=0),
                            levels=g, doors=doors, stairs=stairs,
                            rooms={k: v for k, v in rooms.items() if k in letters})
                if hall is not None and (gal or st == 1):
                    spec["halls"] = {"A": dict(hall) if gal else {k: v for k, v in hall.items() if k != "vault"}}
                err, _ = validate(Spec(json.loads(json.dumps(spec))))
                if not err:
                    return spec
    raise SystemExit(f"no valid automatic layout for {opt['id']} ({w}x{d}, {st} storeys); write the spec by hand")


def plan(buildings_json, plan_json, specs_dir):
    """One spec per enclosed building with a door. plan.json holds the choices a person or agent makes
    (names, uses, cellars, hand-written specs, rooms with no massing outside); it is created with a
    row per building on the first run and never overwritten."""
    data = json.load(open(buildings_json))
    found = [b for b in data["buildings"] if b["doors"]]
    auto_id = lambda b: "bldg_" + b["key"].replace(",", "_").replace(".", "p").replace("-", "m")
    if not os.path.exists(plan_json):
        json.dump({"about": "buildings: options per enclosed building, keyed 'x0,y0' in cells: id, name, use, "
                            "use_b (second room), partition, cellar, style / style_b / style_up / style_cellar "
                            "(carved, plain, stucco, timber, niche), paint (fresh, faded, ghost), hall ({vault, columns, "
                            "column_style, shrine}), skip. manual: spec ids written by "
                            "hand (plan leaves them alone). interior_only: rooms with no massing outside, entered "
                            "by a loose door bay: {x0, y0, w, d, z, storeys, doors}.",
                   "buildings": {b["key"]: {"id": auto_id(b), "name": "", "use": ""} for b in found},
                   "manual": [], "interior_only": []}, open(plan_json, "w"), indent=1)
        print("wrote", plan_json, "- name the buildings and their uses there, then run plan again")
    pl = json.load(open(plan_json))
    keys = {b["key"] for b in found}
    extra = [dict(b, kind="building", key=bkey(b), interior_only=True) for b in pl.get("interior_only", [])
             if bkey(b) not in keys]
    loose = list(data.get("loose_doors", []))
    for b in extra:                                     # each interior-only door must be a real door bay outside
        for dd in b["doors"]:
            (x, y, _), _ = exterior_door_world(b, dd[0], dd[1])
            hit = next((d for d in loose if abs(d["x"] - x) <= SNAP and abs(d["y"] - y) <= SNAP), None)
            if hit:
                loose.remove(hit)
            else:
                print(f"  warning: interior_only {b['key']} door {sd}{i} at ({x:g}, {y:g}): no door bay there outside")
    for d in loose:
        print(f"  note: loose door bay at ({d['x']:g}, {d['y']:g}) leads nowhere yet")
    os.makedirs(specs_dir, exist_ok=True)
    manual, n, todo = set(pl.get("manual", [])), 0, []
    for b in found + extra:
        opt = dict(pl.get("buildings", {}).get(b["key"], {}))
        opt.setdefault("id", auto_id(b))
        opt["name"] = opt.get("name") or opt["id"]
        if opt.get("skip") or opt["id"] in manual:
            continue
        try:
            try:
                spec = auto_spec(b, opt)
            except SystemExit:
                if not opt.get("cellar"):
                    raise
                print(f"  note: {opt['id']}: no room for a cellar stair as well; planned without a cellar")
                spec = auto_spec(b, dict(opt, cellar=False))
        except SystemExit as e:
            print("  TO DO BY HAND:", e); todo.append(opt["id"]); continue
        if b.get("interior_only"):
            spec["exterior"]["interior_only"] = True
        json.dump(spec, open(os.path.join(specs_dir, opt["id"] + ".json"), "w"), indent=1)
        n += 1
    json.dump(dict(data, interior_only=extra), open(buildings_json, "w"), indent=1)
    print(n, "specs planned ->", specs_dir, "| manual:", sorted(manual), "| to write by hand:", todo)


if __name__ == "__main__":
    a = sys.argv[1:]
    if a and a[0] == "extract":
        extract(a[1], a[2])
    elif a and a[0] == "plan":
        plan(a[1], a[2], a[3])
    elif a and a[0] == "compile":
        bj = a[a.index("--buildings") + 1] if "--buildings" in a else None
        sys.exit(1 if compile_all(a[1], a[2], bj) else 0)
    else:
        print(__doc__)
