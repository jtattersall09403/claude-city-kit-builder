---
name: temple-interior-kit
description: Give every building of a settlement laid with the temple-city exterior kit (Maya / Argonian stone) its Skyrim-style teleport-to-enter interior. Starts from the settlement's layout.json (the placed exterior pieces), finds each enclosed building, its storeys and door bays, and builds matching unfurnished interior cells from a small set of snapping pieces (rooms in five wall styles, tall halls with galleries, columns and corbel vaults), with markers for lights, doors and water, a walkable viewer, Skyrim SE NIF meshes with collision and DDS textures. Use when asked for interiors for a settlement, to redo them after the exterior changed, to shape one interior by hand (cellars, great halls, chambers inside a pyramid), to choose how rooms look, or to add a piece or texture to the interior kit.
---

# Temple-city interior kit (MKI)

**In:** a settlement's `layout.json`, as the exterior kit's layout step writes it: a list of placed
pieces `{p, x, y, z, r, s}` in Skyrim units, Z up, `r` in degrees counter-clockwise.
**Out:** one interior cell per enclosed building, sized to the building's shell with a door behind
every exterior door bay; placements, door pairs and markers as CSV and JSON; a walkable viewer;
game-ready meshes and textures.

You never place interior pieces by hand. Each cell is a small **spec** (a map of rooms on the
grid). `tools/interior.py` writes the specs from the settlement, derives every wall, pier, slab,
stair, door, vault and parapet from them, and refuses a cell that leaks, cannot be walked, or
disagrees with its exterior. Your part is the choices: what each room is for, how its walls look,
which rooms are halls, and the shape of the few buildings that deserve more than the default.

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
| `style`, `style_b`, `style_up`, `style_cellar` | Wall style of the main room, side room, upper floors and cellar (table below). Unset rooms are `carved`; cellars are `plain` |
| `hall: {"vault": .., "columns": ..}` | Make the main room a hall (step 3 explains the two options). In a two-storey building it rises through both storeys, with an open stair to a gallery along the upper floor; in a one-storey building it only takes the columns |
| `cellar: true` | Add a cellar and its stair |
| `partition: false`, `skip: true` | No side room; no interior at all |
| `manual: [ids]` | Specs you write yourself; `plan` never touches them |
| `interior_only: [{x0, y0, w, d, z, storeys, doors}]` | A room with nothing built outside, entered by a loose door bay (an undercroft in a terrace, a chamber in a hillside). Give it the footprint whose door lands on that bay |

`plan` reports anything it could not lay out (`to write by hand`) and any loose door still leading
nowhere.

**Choose the styles on purpose.** A style is a look, not a function; pick by who lives there and
how much they would spend on the room, and vary them across a settlement so that neighbouring
doors open onto different rooms. Every style has the same outline, so any two meet at a
partition, a pier or a doorway.

| Style | Looks like | Reads as |
|---|---|---|
| `carved` | Painted dado, carved sun panel in a gilt frame, glyph frieze | Ceremony, rank, wealth |
| `stucco` | Painted dado, pale plaster between timber battens, painted band | A kept, comfortable room |
| `timber` | Plank wainscot to head height, posts, bare stone above | Warm, worked, everyday |
| `niche` | Stone dado, three plastered niches with sills per bay, glyph frieze | Keeping and showing things |
| `plain` | Bare dressed stone, one string course | Service, storage, below ground, the poor |

### 3. Shape the cells that need it

Edit a spec in `<work>/specs/`, or write a new one, and add its id to `manual`. Do this for the
buildings that carry the place: a temple, a great hall, rooms inside a mass the exterior only
shows from outside (a pyramid's chambers, reached from the building on top by a stair and bounded
by `envelope`). Format:

```json
{
 "id": "river_house", "name": "River house",
 "exterior": {"key": "6.5,5", "w": 3, "d": 2, "storeys": 2, "doors": [["S", 1], ["W", 0]],
              "origin_cell": [1, 1], "level": 0},
 "levels": {"0": [".....", ".AAB.", ".AAB.", "....."],
            "1": [".....", ".CCC.", ".CCC.", "....."]},
 "doors":  [{"level": 0, "x": 2, "y": 1, "side": "S", "type": "load"},
            {"level": 0, "x": 3, "y": 1, "side": "W", "type": "inner"}],
 "stairs": [{"level": 0, "x": 1, "y": 2, "dir": "E"}],
 "rooms":  {"A": {"use": "common room", "style": "timber"}, "B": {"use": "kitchen", "style": "plain"},
            "C": {"use": "upper room", "style": "stucco"}}
}
```

- `levels`: one grid per storey, all the same size. Rows are listed **north first**; `x` counts
  east from 0, `y` counts north from 0 (the last row is `y = 0`). `.` is solid, a letter is a floor
  cell of that room. Level `k` has its floor at `z = 304 k`; negative levels are cellars.
- Walls are implied: every edge between a room and solid, or between two letters, gets a wall.
  List an edge under `doors` to make it a doorway, or under `open` to leave it out.
- `doors`: `type: "load"` faces solid and is a teleport door, to the exterior unless it has `id`
  and `to_cell: "<cell>#<door id>"` (a door between two interior cells; give the other cell the
  matching door). `type: "inner"` joins two rooms; list it once. List the main way in first: it is
  marked `main`, and it is where a visitor arrives.
- `stairs`: `x, y` is the first cell, `dir` the way it climbs. The flight fills that cell and the
  next; the landing is the cell after that, one level up. Above the second cell there must be a
  room cell (it becomes the hole in that floor) or a hall's air. The foot is reached through the
  flat first half of the first cell.
- `pools`: cells whose floor is sunk 48 (a `water` marker is written). `skylights`: cells with
  solid above that get a light well in place of a ceiling. `columns`: free-standing piers, given
  as grid corners.
- `rooms.<letter>`: `use` and `note` for the furnishing agent, `style` for the walls (a `"style"`
  at the top of the spec sets the default for its rooms), and `overlooks` for a gallery (below).
- `exterior`: the building this cell belongs to. `origin_cell` is the grid cell of its
  south-west corner and `level` the spec level its ground floor is. Those storeys must equal the
  footprint, and every exterior door bay must have its load door. Levels the exterior cannot show
  are free; `"envelope": {"<level>": [x0, y0, x1, y1]}` keeps them inside a known mass.

**Halls.** A hall is a room taller than one storey. Name its letter under `halls` and repeat the
letter on the levels above its floor: there it means open air, not a floor.

```json
"levels": {"1": ["RRRRR", "RHHHR", "RHHHR", "RRRRR"],
           "0": ["HHHHH", "HHHHH", "HHHHH", "HHHHH"]},
"halls":  {"H": {"vault": "flat", "columns": "ring"}},
"rooms":  {"R": {"use": "gallery", "overlooks": "H"}}
```

- The air may cover the whole floor (a plain tall hall) or part of it (above: a low aisle all
  round a two-storey middle). Each air cell must stand over a cell of the same hall, so a hall can
  step in as it rises but never out. Stack as many levels as the mass allows.
- A room on an upper level beside the air is walled off from it, unless it `overlooks` the hall:
  then it gets a parapet and is a gallery. A room over part of the hall's own floor is a
  mezzanine. A stair whose second cell is under air is an open flight inside the hall; its head
  is left free of parapet.
- `vault`: `flat` keeps the slab ceiling; `corbel` steps the top of the two long walls 98 into
  the hall, the corbelled vault of the temple cities. `axis` (`x` or `y`) says which way the
  vault runs when the floor is not clearly longer one way.
- `columns`: `grid` (every inner grid corner: a hypostyle), `aisles` (a row one bay in from each
  long wall), `ring` (round the edge of the raised middle, carrying the galleries), or `none`.
  Corners inside a flight are skipped; `columns` entries add more. A column runs the full height
  of the air beside it.
- What makes a hall read as a hall, and what to vary from one to the next: height, the vault, the
  column pattern, galleries or none, a pool, a light well, how you arrive (at the floor, or on a
  balcony above it). Enter a great one from above when the building allows.

### 4. Compile

```
python3 tools/interior.py compile <work>/specs <work> --buildings <work>/buildings.json
```

Fix every `ERROR` (each names its cell) until it prints `0 spec(s) failed`. A cell that compiles
is guaranteed:

- every room can be walked to from the main door;
- load doors face solid and never open onto a stair, a hole, a pool or a hall's air;
- every stair has its foot, its head and a landing;
- every hall stands on its own floor;
- the storeys the exterior shows match its footprint and door bays;
- every piece is on its lattice and none is doubled.

Written to `<work>`:

| File | Holds |
|---|---|
| `cells/<id>.json` | One cell: rooms and uses, placements, markers |
| `interior_placements.csv` | Every piece: cell, model, position, Z rotation (counter-clockwise and Skyrim clockwise) |
| `doors.csv` | Every load door: place inside, arrival point, and the exterior door bay it pairs with, in the settlement's own coordinates |
| `interior_markers.csv` | Placeholders (below) |

Cells are unfurnished. Markers say where things go: `load_door`, `inner_door` (a passage that may
take a leaf), `sconce` (on a pier face, 150 above the floor), `ceiling_light` (under the slab's
bronze boss; `above_floor` says how far it hangs over a hall floor), `niche_light` (the lamp niche
in each upper wall bay of a hall), `skylight` (in a light well: sun-beam and key light), `water`,
`stair` (foot and head to keep clear), `room` (centre, `use`, `style`, and for a hall its height
and vault), and `room_bound` / `portal` (boxes per room and a plane per opening, for room-by-room
culling).

### 5. Walk through it

```
python3 tools/make_viewer.py <work> <work>/walk
python3 -m http.server 8766 -d <work>/walk
```

A first-person viewer, for a desk or a phone: you start at a cell's main door, stairs, walls and
parapets are solid, a door between two cells takes you through it, and Overview shows each level
cut open. The folder is static (`.html .js .json .webp`), so it can be published as it is for
someone else to review.

Take pictures and **look at them** before calling a cell done:

```
tools/render_shots.sh <work>/walk <work>/shots.txt <out dir>
```

`shots.txt` has one `name|query` per line: `cell=<id>&cut=<level>` for a cutaway, or
`cell=<id>&cut=all&nomark=1&cam=x,y,z&tgt=x,y,z` for a view from inside (cell units, eye 112
above the floor). One cutaway per level and one eye-level view per cell is the least; a hall also
needs a view from its floor and one from each gallery. Look for a door that opens onto a wall or
a stair, a room with no reason to exist, a hall that reads as a tall room and nothing more, the
same walls in every house.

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

## The pieces

| Piece | What it is | Snap |
|---|---|---|
| `MKI_Slab` | Floor and ceiling, 256 x 256 x 48: inlaid flags on top; girders, joists, stucco and a bronze lamp boss underneath | cell centre, top at floor level |
| `MKI_Wall` + style | Inner wall skin, 256 wide, 32 deep. `MKI_Wall` is `carved`; `MKI_WallPlain`, `MKI_WallStucco`, `MKI_WallTimber`, `MKI_WallNiche` are the other styles | middle of a cell edge, face into the room |
| `MKI_WallDoor` + style | The same skin with a 96 x 168 doorway, one per style | as the wall |
| `MKI_WallHigh` | Upper wall of a hall: string course, glyph band, gilt lamp niche between painted fields | as the wall, on a hall's upper levels |
| `MKI_Vault` | Corbel course: the upper wall stepping 98 into the hall under the ceiling | as the wall, on a hall's top level, its two long sides |
| `MKI_Rail` | Gallery parapet, 54 high, a post at one end | middle of a cell edge, on the grid line |
| `MKI_Pier` | 88 x 88 pier with bronze band and glyph capital | grid corner |
| `MKI_Stair` | 16 steps climbing one storey inside two cells; collision is a 38-degree ramp | centre of its first cell |
| `MKI_Door` | Plank door leaf with bronze straps; a DOOR record in game | in its doorway |

Cell 256, storey pitch 304 (the exterior's 256 wall and 48 roof slab), clear height 256. A wall
skin takes 32 inside the grid line, so a `w x d` building has `(256w - 64) x (256d - 64)` of clear
floor: the inside of its exterior shell. `assets/kit/kit.json` describes every piece for a
machine: snap rule, anchors for hanging things, collision shapes, materials and files.

The pieces do more than their names: the slab is also roof, pool basin and light-well cap; two
wall skins back to back are a partition; piers stacked are a hall column; four skins round an
empty cell are a light well. Add a piece only when no arrangement of these makes the shape, and a
wall style only when a kind of room has no look of its own.

## Changing the kit

- **A new piece** is a function in `tools/pieces_interior.py`: origin on the lattice; closed
  boxes, none of zero width and none with a face lying in another's; collision as `col_box` /
  `col_hull`; anchors; nothing coplanar with a neighbour's visible face. Wall heads stop at 278
  and pier heads at 268, inside the slab above and under the top steps of a flight that lands
  over them: keep a new piece below that line. Teach `interior.py` where to place it, and give it
  a line in `WHAT` (`tools/to_argonia.py`) and `SNAP` (`tools/make_manifest.py`). The viewer
  loads whatever the kit holds.
- **A new wall style** is an entry in `STYLES` in `tools/pieces_interior.py` and in
  `tools/interior.py`, drawn in `_lower`, `_field` and `_upper`. It keeps the shared outline,
  plinth and collision, so it backs every other style. Add its row to the style table in step 2.
- **A new material** is a slot in `tools/kitlib.py` and a generator in
  `tools/textures_interior.py`. Never repaint an existing slot for one settlement.

Then rebuild, in this order:

```
python3 tools/textures_interior.py assets/textures
python3 tools/build_kit.py --out assets/kit --tex assets/textures [--only MKI_Wall]
python3 tools/make_dds.py assets/textures assets/textures/dds mki_
python3 tools/make_nif.py
python3 tools/make_manifest.py assets/kit
```

`make_nif.py` writes the NIFs without a NIF library and reads each one back to check it against
the format (`assets/kit/nif/nif_report.json`). Then recompile a settlement, run its sealed-room
test and walk it: a wall piece whose mesh lost a part shows up there as a leak. After changing a
piece, open its NIF in NifSkope once; if the game disagrees with a file, look first at its shader
flags and its collision shape radius (`CONVEX_RADIUS`).
