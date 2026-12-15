---
name: temple-interior-kit
description: Give every building of a settlement laid with the temple-city exterior kit (Maya / Argonian stone) its Skyrim-style teleport-to-enter interior. Starts from the settlement's layout.json (the placed exterior pieces), finds each enclosed building, its storeys and door bays, and builds matching unfurnished interior cells from six snapping pieces, with markers for lights, doors and water, a walkable viewer, Skyrim SE NIF meshes with collision and DDS textures. Use when asked for interiors for a settlement, to redo them after the exterior changed, to shape one interior by hand (cellars, halls, chambers inside a pyramid), or to add a piece or texture to the interior kit.
---

# Temple-city interior kit (MKI)

**In:** a settlement's `layout.json`, as the exterior kit's layout step writes it: a list of placed
pieces `{p, x, y, z, r, s}` in Skyrim units, Z up, `r` in degrees counter-clockwise.
**Out:** one interior cell per enclosed building, sized to the building's shell with a door behind
every exterior door bay; placements, door pairs and markers as CSV and JSON; a walkable viewer;
game-ready meshes and textures.

You never place interior pieces by hand. Each cell is a small **spec** (a map of rooms on the
grid). `tools/interior.py` writes the specs from the settlement, derives every wall, pier, slab,
stair and door from them, and refuses a cell that leaks, cannot be walked, or disagrees with its
exterior. You change a spec only where a building deserves more than the default.

Everything below runs from this skill's folder. Planning and compiling need only Python; the
viewer and textures need `numpy`, `scipy` and `pillow`; rebuilding the pieces needs `bpy`.
Keep a settlement's files together in one folder, here called `<work>`.

## Recipe

### 1. Read the settlement

```
python3 tools/interior.py extract <layout.json> <work>/buildings.json
```

It finds buildings from the pieces alone. A building is a set of roofed cells (`MK_Roof`) whose
outline is closed by walls (`MK_Wall`, `MK_WallDoor`); each `MK_WallDoor` on the outline is a door
bay; the same footprint one storey higher is another storey. The file lists:

- `buildings`: `x0, y0` (south-west corner, in cells), `w, d`, `z` (floor level, in cells),
  `storeys`, `doors` as `[side, bay]` with bays counted from the west or south end, and
  `key` = `"x0,y0"`. A building with no door gets no interior.
- `open_halls`: roofed spaces that are not closed (colonnades, market halls) or not rectangles.
  They get no interior. An enclosed L-shape needs its rectangles listed by hand (step 3).
- `loose_doors`: door bays with no enclosed building behind them, such as a door in the back wall
  of an open hall. Each is a question for you: should it lead to a room?

Read the printed summary against a picture of the settlement. A building you can see that is
missing from the list has a gap in its walls or roof; tell whoever owns the exterior.

### 2. Plan

```
python3 tools/interior.py plan <work>/buildings.json <work>/plan.json <work>/specs
```

The first run creates `plan.json` with a row per building and writes a default spec for each: one
room per storey, a side room where the building is three or more bays wide, a flight of stairs
per extra storey. Then make the choices only you can make, in `plan.json`, and run `plan` again:

| Key | Meaning |
|---|---|
| `buildings.<key>.id`, `name` | The cell's file name and display name |
| `use`, `use_b` | What the main and side rooms are for; the furnishing agent reads these |
| `cellar: true` | Add a cellar and its stair |
| `partition: false`, `skip: true` | No side room; no interior at all |
| `manual: [ids]` | Specs you write yourself; `plan` never touches them |
| `interior_only: [{x0, y0, w, d, z, storeys, doors}]` | A room with nothing built outside, entered by a loose door bay (an undercroft in a terrace, a chamber in a hillside). Give it the footprint whose door lands on that bay |

`plan` reports anything it could not lay out (`to write by hand`) and any loose door still leading
nowhere.

### 3. Shape the cells that need it

Edit a spec in `<work>/specs/`, or write a new one, and add its id to `manual`. Do this for the
buildings that carry the place: a temple, a hall, rooms inside a mass the exterior only shows from
outside (a pyramid's chambers, reached from the building on top by a stair and bounded by
`envelope`). Format:

```json
{
 "id": "east_terrace_hall", "name": "East terrace hall",
 "exterior": {"key": "6.5,5", "w": 3, "d": 2, "storeys": 2, "doors": [["S", 1], ["W", 0]],
              "origin_cell": [1, 1], "level": 0},
 "levels": {"0": [".....", ".AAB.", ".AAB.", "....."],
            "1": [".....", ".CCC.", ".CCC.", "....."]},
 "doors":  [{"level": 0, "x": 2, "y": 1, "side": "S", "type": "load"},
            {"level": 0, "x": 3, "y": 1, "side": "W", "type": "inner"}],
 "stairs": [{"level": 0, "x": 1, "y": 2, "dir": "E"}],
 "rooms":  {"A": {"use": "common room"}, "B": {"use": "kitchen"}, "C": {"use": "upper room"}}
}
```

- `levels`: one grid per storey, all the same size. Rows are listed **north first**; `x` counts
  east from 0, `y` counts north from 0 (the last row is `y = 0`). `.` is solid, a letter is a floor
  cell of that room. Level `k` has its floor at `z = 304 k`; negative levels are cellars.
- Walls are implied: every edge between a room and solid, or between two letters, gets a wall.
  List an edge under `doors` to make it a doorway, or under `open` to leave it out.
- `doors`: `type: "load"` faces solid and is a teleport door, to the exterior unless it has `id`
  and `to_cell: "<cell>#<door id>"` (a door between two interior cells; give the other cell the
  matching door). `type: "inner"` joins two rooms; list it once.
- `stairs`: `x, y` is the first cell, `dir` the way it climbs. The flight fills that cell and the
  next; the landing is the cell after that, one level up. The second cell must also be a room cell
  on the upper level (it becomes the hole). The foot is reached through the flat first half of the
  first cell.
- `pools`: cells whose floor is sunk 48 (a `water` marker is written). `skylights`: cells with
  solid above that get a light well in place of a ceiling. `columns`: free-standing piers, given
  as grid corners.
- `exterior`: the building this cell belongs to. `origin_cell` is the grid cell of its
  south-west corner and `level` the spec level its ground floor is. Those storeys must equal the
  footprint, and every exterior door bay must have its load door. Levels the exterior cannot show
  are free; `"envelope": {"<level>": [x0, y0, x1, y1]}` keeps them inside a known mass.

### 4. Compile

```
python3 tools/interior.py compile <work>/specs <work> --buildings <work>/buildings.json
```

Fix every `ERROR` (each names its cell) until it prints `0 spec(s) failed`. A cell that compiles
is guaranteed: every room walkable from the first load door; load doors face solid and never open
onto a stair, a hole or a pool; every stair has its foot, hole and landing; the storeys the
exterior shows match its footprint and door bays; every piece on its lattice, none doubled.

Written to `<work>`:

| File | Holds |
|---|---|
| `cells/<id>.json` | One cell: rooms and uses, placements, markers |
| `interior_placements.csv` | Every piece: cell, model, position, Z rotation (counter-clockwise and Skyrim clockwise) |
| `doors.csv` | Every load door: place inside, arrival point, and the exterior door bay it pairs with, in the settlement's own coordinates |
| `interior_markers.csv` | Placeholders (below) |

Cells are unfurnished. Markers say where things go: `load_door`, `inner_door` (a passage that may
take a leaf), `sconce` (on a pier face, 150 above the floor), `ceiling_light` (under the slab's
bronze boss), `skylight` (in a light well: sun-beam and key light), `water`, `stair` (foot and
head to keep clear), `room` (centre and `use`), and `room_bound` / `portal` (a box per room and a
plane per opening, for room-by-room culling).

### 5. Walk through it

```
python3 tools/make_viewer.py <work> <work>/walk
python3 -m http.server 8766 -d <work>/walk
```

A first-person viewer: WASD and mouse, stairs and walls are solid, `E` at a door between two cells
takes you through it, and Overview shows each level cut open. The folder is static (`.html .js
.json .webp`), so it can be published as it is for someone else to review.

Take pictures and **look at them** before calling a cell done:

```
tools/render_shots.sh <work>/walk <work>/shots.txt <out dir>
```

`shots.txt` has one `name|query` per line: `cell=<id>&cut=<level>` for a cutaway, or
`cell=<id>&cut=all&nomark=1&cam=x,y,z&tgt=x,y,z` for a view from inside (cell units, eye 112
above the floor). One cutaway per level and one eye-level view per cell is the least. Look for a
door that opens onto a wall or a stair, a room with no reason to exist, a hall too dark to read.

### 6. Hand over

- **Game files.** `assets/kit/nif/*.nif` go to `Data/meshes/mki/`, `assets/textures/dds/*.dds` to
  `Data/textures/mki/`. The NIFs are Skyrim SE, one shape per material, collision inside.
- **Placements.** The CSVs above suit any importer. For a `skyrim-argonia` checkout,
  `python3 tools/to_argonia.py <work>/cells <work>/argonia` writes each cell as that project's
  `draft.add` rows, and `tools/check_with_argonia.py` runs its sealed-room test on them.
- **Furnishing.** Give the furnishing agent `interior_markers.csv` and the `rooms` of each cell.
- **Exterior.** Tell its owner about every loose door you gave a room, and every building you
  could not read.
- **Say what was not tested.** These tools check the files; they do not run the game. Unless
  someone has opened a NIF in NifSkope or the Creation Kit and walked a cell in game, say so.

## The six pieces

| Piece | What it is | Snap |
|---|---|---|
| `MKI_Slab` | Floor and ceiling, 256 x 256 x 48: inlaid flags on top; girders, joists, stucco and a bronze lamp boss underneath | cell centre, top at floor level |
| `MKI_Wall` | Inner wall skin, 256 wide, 32 deep: plinth, painted dado, carved panel, glyph frieze, cornice | middle of a cell edge, face into the room |
| `MKI_WallDoor` | The same skin with a 96 x 168 doorway | as the wall |
| `MKI_Pier` | 88 x 88 pier with bronze band and glyph capital | grid corner |
| `MKI_Stair` | 16 steps climbing one storey inside two cells; collision is a 38-degree ramp | centre of its first cell |
| `MKI_Door` | Plank door leaf with bronze straps; a DOOR record in game | in its doorway |

Cell 256, storey pitch 304 (the exterior's 256 wall and 48 roof slab), clear height 256. A wall
skin takes 32 inside the grid line, so a `w x d` building has `(256w - 64) x (256d - 64)` of clear
floor: the inside of its exterior shell. `assets/kit/kit.json` describes every piece for a
machine: snap rule, anchors for hanging things, collision shapes, materials and files.

The six do more than their names: the slab is also roof, pool basin and light-well cap; two wall
skins back to back are a partition; a pier alone is a hall column; four skins round an empty cell
are a light well. Add a seventh only when no arrangement of these makes the shape.

## Changing the kit

A new piece is a function in `tools/pieces_interior.py`: origin on the lattice, closed boxes,
collision as `col_box` / `col_hull`, anchors, nothing coplanar with a neighbour's visible face.
Teach `interior.py` where to place it. A new material is a slot in `tools/kitlib.py` and a
generator in `tools/textures_interior.py`; never repaint an existing slot for one settlement.
Then rebuild, in this order:

```
python3 tools/textures_interior.py assets/textures
python3 tools/build_kit.py --out assets/kit --tex assets/textures [--only MKI_Wall]
python3 tools/make_dds.py assets/textures assets/textures/dds mki_
python3 tools/make_nif.py
python3 tools/make_manifest.py assets/kit
```

`make_nif.py` writes the NIFs without a NIF library and reads each one back to check it against
the format (`assets/kit/nif/nif_report.json`). After changing a piece, open its NIF in NifSkope
once; if the game disagrees with a file, look first at its shader flags and its collision shape
radius (`CONVEX_RADIUS`).
