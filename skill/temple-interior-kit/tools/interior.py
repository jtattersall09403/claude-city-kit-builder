"""Interior cells for the temple-city kit: extract -> plan -> compile.

  python3 interior.py extract <exterior layout.py> <buildings.json>
        Runs the exterior layout script and records every building()/pavilion() call
        (footprint, level, storeys, doors). If the exterior project already writes a
        buildings.json in the same schema, skip this step and use that file.
  python3 interior.py plan <buildings.json> <plan.json> <specs dir>
        Writes one interior spec per enclosed building (auto layout: rooms, partition, stairs,
        cellar). Specs listed under "manual" in plan.json are left alone.
  python3 interior.py compile <specs dir> <out dir> [--buildings buildings.json]
        Validates every spec and writes cells/<id>.json, interior_placements.csv,
        interior_markers.csv, doors.csv and cells.json (index).

A spec is a small JSON map of rooms on the 256u grid (see SPEC FORMAT in SKILL.md). The compiler
derives every wall, pier, slab, stair and door leaf from it, so a layout can never be un-snapped.
No Blender needed: this file is plain Python.
"""
import json, os, sys, csv, math, runpy, tempfile, ast
from collections import defaultdict, deque

CELL, PITCH, PLINTH = 256, 304, 0.2
DV = {"N": (0, 1), "S": (0, -1), "E": (1, 0), "W": (-1, 0)}
OPP = {"N": "S", "S": "N", "E": "W", "W": "E"}
WROT = {"S": 0, "N": 180, "W": -90, "E": 90}        # wall on that side of a cell (as exterior WROT)
SROT = {"N": 0, "W": 90, "S": 180, "E": -90}        # stair ascending that way (as exterior ROT)
FACE = {"N": 0, "W": 90, "S": 180, "E": 270}        # facing, degrees CCW from +Y


# ============================================================ extract
def extract(layout_py, out_json):
    """Trace the exterior layout script: every call of building() / pavilion() becomes a record."""
    recs = []

    def prof(frame, event, arg):
        if event == "call" and frame.f_code.co_name in ("building", "pavilion") \
                and os.path.abspath(frame.f_code.co_filename) == os.path.abspath(layout_py):
            a = dict(frame.f_locals)
            r = dict(kind=frame.f_code.co_name, x0=a["x0"], y0=a["y0"], w=a["w"], d=a["d"], z=a["z"],
                     storeys=a.get("storeys", 1), doors=[list(t) for t in a.get("doors", ())],
                     open_sides=a.get("open_sides", ""), walled=a.get("walled", ""),
                     plinth=bool(a.get("base", True)))
            recs.append(r)
    tmp = tempfile.mkdtemp()
    argv, cwd = sys.argv, os.getcwd()
    sys.argv = [layout_py, os.path.join(tmp, "layout.json")]
    sys.setprofile(prof)
    try:
        # Run the script one top-level statement at a time, so that a SOCKETS table the script
        # failed to find (it looks beside itself) can be filled from the kit before it is used.
        src = open(layout_py).read()
        g = {"__name__": "__main__", "__file__": os.path.abspath(layout_py)}
        for node in ast.parse(src, layout_py).body:
            exec(compile(ast.Module([node], []), layout_py, "exec"), g)
            if g.get("SOCKETS") == {}:
                d = os.path.dirname(os.path.abspath(layout_py))
                for _ in range(4):
                    f = os.path.join(d, "skill", "temple-city-kit", "assets", "kit", "sockets.json")
                    if os.path.exists(f):
                        g["SOCKETS"].update(json.load(open(f)))
                        print("note: layout script did not find its sockets.json; used", os.path.relpath(f))
                        break
                    d = os.path.dirname(d)
    finally:
        sys.setprofile(None); sys.argv = argv; os.chdir(cwd)
    for r in recs:
        r["key"] = bkey(r)
    json.dump({"cell": CELL, "storey_pitch": PITCH, "plinth_cells": PLINTH, "buildings": recs},
              open(out_json, "w"), indent=1)
    print(len(recs), "exterior buildings ->", out_json)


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
        self.holes, self.stair_cells = set(), set()
        for s in self.stairs:
            dx, dy = DV[s["dir"]]
            s["c1"] = (s["x"], s["y"]); s["c2"] = (s["x"] + dx, s["y"] + dy)
            s["L"] = (s["x"] + 2 * dx, s["y"] + 2 * dy)
            self.holes.add((s["level"] + 1,) + s["c2"])
            self.stair_cells |= {(s["level"],) + s["c1"], (s["level"],) + s["c2"]}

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
        """'none' | 'wall' | 'door' | 'load' for the edge of a room cell."""
        me = self.room(k, x, y)
        dx, dy = DV[side]
        nb = self.room(k, x + dx, y + dy)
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
    for dr in sp.doors:
        k, x, y, s = dr["level"], dr["x"], dr["y"], dr["side"]
        if (k, x, y) not in cells:
            E(f"door on a void cell {k, x, y, s}"); continue
        dx, dy = DV[s]
        nb = sp.room(k, x + dx, y + dy)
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
        if not r1 or r1 != r2:
            E(f"stair {s['c1']}->{s['c2']} needs two cells of one room on level {k}")
        if not sp.room(k + 1, *s["c2"]):
            E(f"stair hole {s['c2']} must be a room cell on level {k + 1}")
        if not sp.room(k + 1, *s["L"]):
            E(f"stair landing {s['L']} must be a room cell on level {k + 1}")
        elif sp.edge(k + 1, *s["c2"], s["dir"]) == "wall":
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
        if p not in cells:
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
                if a in sp.holes or b in sp.holes:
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
        lost = sorted(c for c in cells - seen - solid)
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
        for side, i in ex.get("doors", []):
            want.add((k0, ox + i, oy, "S") if side == "S" else (k0, ox + i, oy + d - 1, "N") if side == "N"
                     else (k0, ox, oy + i, "W") if side == "W" else (k0, ox + w - 1, oy + i, "E"))
        have = {(dr["level"], dr["x"], dr["y"], dr["side"]) for dr in loads if not dr.get("to_cell")}
        if want != have:
            E(f"load doors {sorted(have)} do not match the exterior doors {sorted(want)}")
    return err, warn


# ============================================================ compile
def compile_spec(sp, buildings=None):
    refs, marks = [], []
    P = lambda p, x, y, z, r=0: refs.append(dict(p=p, x=round(x, 2), y=round(y, 2), z=round(z, 2), r=r % 360, s=1.0))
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
        P("MKI_Wall" if kind == "wall" else "MKI_WallDoor", ex, ey, z, WROT[side])
        for v in edge_verts(x, y, side):
            piers.add((k,) + v); walls[(k,) + v].add((x, y, side))
        if kind == "wall":
            return
        dx, dy = DV[side]
        inward = FACE[OPP[side]]
        if kind == "load":
            P("MKI_Door", ex, ey, z, WROT[side])
            M("load_door", ex, ey, z, inward, room=sp.room(k, x, y), level=k,
              arrive=[round(ex - dx * 96, 1), round(ey - dy * 96, 1), z],
              to=door.get("to_cell") or "exterior", ext=door.get("ext"), door_id=door.get("id"))
        elif side in ("S", "W"):                   # one marker per passage (emit from one side only)
            M("inner_door", ex, ey, z, inward, level=k, rooms=[sp.room(k, x, y), sp.room(k, x + dx, y + dy)],
              note="open passage 96x168x64; optional door leaf (MKI_Door or a vanilla DOOR)")
        elif (k, x + dx, y + dy, OPP[side]) not in sp.door_at:
            pass

    room_cells = defaultdict(list)
    for k, x, y, r in sp.cells():
        z = k * PITCH
        room_cells[(k, r)].append((x, y))
        # floor
        if (k, x, y) in sp.holes:
            pass
        elif (k, x, y) in sp.pools:
            P("MKI_Slab", cx(x), cx(y), z - 48)
            M("water", cx(x), cx(y), z - 14, None, level=k, room=r, size=[CELL, CELL],
              note="water plane; basin floor at z-48")
        else:
            P("MKI_Slab", cx(x), cx(y), z)
        # ceiling
        if not sp.room(k + 1, x, y):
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
                  note="open passage 96x168x64; optional door leaf (MKI_Door or a vanilla DOOR)")
                seen_inner.add((round(ex, 1), round(ey, 1), k * PITCH))
    for s in sp.stairs:
        k = s["level"]; z = k * PITCH
        P("MKI_Stair", cx(s["c1"][0]), cx(s["c1"][1]), z, SROT[s["dir"]])
        dx, dy = DV[s["dir"]]
        M("stair", cx(s["c1"][0]) - dx * 64, cx(s["c1"][1]) - dy * 64, z, FACE[s["dir"]], level=k,
          top=[cx(s["L"][0]) - dx * 64, cx(s["L"][1]) - dy * 64, z + PITCH],
          note="foot of the flight; keep the 128u approach and the landing clear of furniture")
    for (k, vx, vy) in sp.columns:
        piers.add((k, vx, vy))
    for (k, vx, vy) in sorted(piers):
        P("MKI_Pier", vx * CELL, vy * CELL, k * PITCH)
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
            if not ra or ra != rb or (k,) + ca in sp.holes or (k,) + cb in sp.holes:
                continue
            ea, eb = sp.edge(k, *ca, back), sp.edge(k, *cb, back)
            free = (k, vx, vy) in sp.columns and not walls.get((k, vx, vy))
            if free or (ea in ("wall", "door", "load") and eb in ("wall", "door", "load")):
                if any((t["level"],) + c in ((k,) + ca, (k,) + cb) for t in sp.stairs for c in (t["c1"], t["c2"])):
                    continue
                M("sconce", vx * CELL + nx * 40, vy * CELL + ny * 40, k * PITCH + 150, FACE[f], level=k, room=ra,
                  note="wall light on the pier face")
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
        M("portal", cx(s["c2"][0]), cx(s["c2"][1]), (k + 1) * PITCH - 24, None, level=k, horizontal=True,
          rooms=[sp.room(k, *s["c2"]), sp.room(k + 1, *s["c2"])], levels=[k, k + 1], size=[CELL, CELL])
    for (k, r), cs in sorted(room_cells.items()):
        mx = sum(c[0] for c in cs) / len(cs); my = sum(c[1] for c in cs) / len(cs)
        ok = [c for c in cs if (k,) + c not in sp.holes and (k,) + c not in sp.sky
              and not any((t["level"],) + t["c2"] == (k,) + c for t in sp.stairs)]
        if not ok:
            continue
        ok.sort(key=lambda c: (c[0] - mx) ** 2 + (c[1] - my) ** 2)
        lights = [ok[0]] + [c for c in ok[1:] if len(cs) > 6 and (c[0] - ok[0][0]) % 2 == 0 and (c[1] - ok[0][1]) % 2 == 0]
        for c in lights:
            M("ceiling_light", cx(c[0]), cx(c[1]), k * PITCH + 256 - 2, None, level=k, room=r,
              note="hang from the bronze boss of the slab above")
        info = sp.d.get("rooms", {}).get(r, {})
        M("room", cx(mx), cx(my), k * PITCH, None, level=k, room=r, cells=len(cs),
          clear_height=256, use=info.get("use", ""), note=info.get("note", ""))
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
        fx, fy = r["x"] % CELL, r["y"] % CELL
        on = {"MKI_Slab": fx == 128 and fy == 128, "MKI_Stair": fx == 128 and fy == 128,
              "MKI_Pier": fx == 0 and fy == 0}.get(r["p"], sorted((fx, fy)) == [0, 128])
        if not on or r["r"] % 90 or (r["z"] % PITCH not in (0, PITCH - 48)):
            err.append(f"{cid}: off-grid {k}")
        if r["p"] == "MKI_Door" and ("MKI_WallDoor",) + k[1:] not in seen | {(q["p"], q["x"], q["y"], q["z"], q["r"]) for q in refs}:
            err.append(f"{cid}: door leaf without a doorway {k}")
    return err


def exterior_door_world(b, side, i):
    """World position (units) and outward facing of an exterior door of a building record."""
    x0, y0, w, d = b["x0"], b["y0"], b["w"], b["d"]
    z = (b["z"] + (PLINTH if b.get("plinth", True) else 0)) * CELL
    px, py = {"S": (x0 + i + .5, y0), "N": (x0 + i + .5, y0 + d), "W": (x0, y0 + i + .5), "E": (x0 + w, y0 + i + .5)}[side]
    return [round(px * CELL, 1), round(py * CELL, 1), round(z, 1)], FACE[side]


def compile_all(specs_dir, out, buildings_json=None):
    bl = {}
    if buildings_json and os.path.exists(buildings_json):
        for b in json.load(open(buildings_json))["buildings"]:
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
            rows.append([sp.id, i, r["p"] + ".nif", r["x"], r["y"], r["z"], r["r"], (-r["r"]) % 360, r["s"]])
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
    for side, i in b["doors"]:
        x, y = {"S": (M + i, M), "N": (M + i, M + d - 1), "W": (M, M + i), "E": (M + w - 1, M + i)}[side]
        loads.append(dict(level=0, x=x, y=y, side=side, type="load"))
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
    ups = lines(free, True) if st > 1 else [None]
    part = [None]
    if opt.get("partition", w >= 3):
        for col in ([M + w - 1, M] if w >= d else []):
            if not any(c[0] == col for c in door_cells):
                for row in range(M, M + d):
                    part.append((col, row))
    for up in ups:
        for pc in reversed(part):
            if up is None and st > 1:
                continue
            used = set() if up is None else {up[1], up[2], up[3]}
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
                for k in range(1, st):
                    g[str(k)] = grid(lambda x, y, k=k: chr(ord("C") + k - 1) if (x, y) in foot else ".")
                doors = [dict(l) for l in loads]
                stairs = []
                if pc:
                    doors.append(dict(level=0, x=pc[0], y=pc[1], side="W" if pc[0] > M else "E", type="inner"))
                if up:
                    for k in range(st - 1):
                        stairs.append(dict(level=k, x=up[1][0], y=up[1][1], dir=up[4]))
                if dn:
                    cel = set(foot) | {dn[1]}
                    if dn[1] not in foot:          # foot of the stair lies outside: widen the cellar by that strip
                        cel |= ({(dn[1][0], y) for y in range(M, M + d)} if dn[4] in "EW"
                                else {(x, dn[1][1]) for x in range(M, M + w)})
                    g["-1"] = grid(lambda x, y: "K" if (x, y) in cel else ".")
                    stairs.append(dict(level=-1, x=dn[1][0], y=dn[1][1], dir=dn[4]))
                rooms = {"A": dict(use=opt.get("use", "main room")), "B": dict(use=opt.get("use_b", "side room")),
                         "K": dict(use="cellar store"), "C": dict(use="upper room")}
                letters = {c for row in sum(g.values(), []) for c in row if c != "."}
                spec = dict(id=opt["id"], name=opt.get("name", opt["id"]), generated=True,
                            exterior=dict(key=b["key"], w=w, d=d, storeys=st, doors=b["doors"], origin_cell=[M, M], level=0),
                            levels=g, doors=doors, stairs=stairs,
                            rooms={k: v for k, v in rooms.items() if k in letters})
                # multi-storey stairs stack on the same cells only if st == 2; validate decides
                err, _ = validate(Spec(json.loads(json.dumps(spec))))
                if not err:
                    return spec
    raise SystemExit(f"no valid automatic layout for {opt['id']} ({w}x{d}, {st} storeys); write the spec by hand")


def plan(buildings_json, plan_json, specs_dir):
    data = json.load(open(buildings_json))
    pl = json.load(open(plan_json)) if os.path.exists(plan_json) else {}
    bl = list(data["buildings"]) + [dict(b, key=bkey(b), proposed=True) for b in pl.get("proposed_buildings", [])
                                    if bkey(b) not in {x["key"] for x in data["buildings"]}]
    os.makedirs(specs_dir, exist_ok=True)
    manual = set(pl.get("manual", []))
    n = 0
    for b in bl:
        if b["kind"] != "building" or not b["doors"]:
            continue
        opt = dict(pl.get("buildings", {}).get(b["key"], {}))
        opt.setdefault("id", "bldg_" + b["key"].replace(",", "_").replace(".", "p").replace("-", "m"))
        if opt.get("skip") or opt["id"] in manual:
            continue
        try:
            spec = auto_spec(b, opt)
        except SystemExit:
            if not opt.get("cellar"):
                raise
            print(f"  note: {opt['id']}: no room for a cellar stair as well; planned without a cellar")
            spec = auto_spec(b, dict(opt, cellar=False))
        if b.get("proposed"):
            spec["exterior"]["proposed"] = True
        json.dump(spec, open(os.path.join(specs_dir, opt["id"] + ".json"), "w"), indent=1)
        n += 1
    json.dump(dict(data, buildings=bl), open(buildings_json, "w"), indent=1)
    print(n, "specs planned ->", specs_dir, "| manual:", sorted(manual))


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
