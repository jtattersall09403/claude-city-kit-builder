---
name: temple-interior-kit
description: Build Skyrim-style teleport-to-enter interiors for the temple-city (Maya / Argonian stone) exterior kit from six snapping pieces. Use when asked to make, change or add an interior cell (house, shrine, cellar, multi-storey hall, chambers inside a pyramid), to match interiors to exterior buildings and their doors, to regenerate interiors after the exterior layout changed, or to add a piece or a texture to the interior kit. Outputs meshes (GLB/FBX/OBJ + LOD + collision), DDS textures, per-cell placement CSV/JSON and marker rows for lights, doors and water. Interiors are left unfurnished.
---

# Temple-city interior kit (MKI)

Six pieces on the exterior kit's 256-unit grid build every interior. You never place pieces by hand:
you write a small **spec** (a map of rooms), and `tools/interior.py` derives every wall, pier, slab,
stair and door from it, validates it, and writes the placements. A spec that compiles cannot be
un-snapped, leak to the void, or disagree with its exterior.

## The pieces (assets/kit, described in assets/kit/kit.json)

| Piece | What it is | Snap |
|---|---|---|
| `MKI_Slab` | Floor **and** ceiling, 256 x 256 x 48: inlaid flag floor on top; girders, joists, stucco and a bronze lamp boss underneath; glyph band on the edge | cell centre, top at the floor level, rotation 0 |
| `MKI_Wall` | Inner wall skin 256 x 32: plinth, painted dado, carved sun-serpent panel, glyph frieze, corbelled cornice | midpoint of a cell edge, face into the room |
| `MKI_WallDoor` | The same skin with a 96 x 168 doorway (stepped head, carved lintel) | as the wall |
| `MKI_Pier` | 88 x 88 pier with bronze band and glyph capital | grid vertex |
| `MKI_Stair` | 16 steps climbing one storey (304) inside two cells; the first 128 u stay flat | centre of its first cell |
| `MKI_Door` | Plank door leaf with bronze straps (stand-in for the DOOR record) | same as its doorway |

Why six and no fewer: a doorway cannot be cut from a wall bay; a pier is what closes convex corners
and partition ends (walls are one-sided skins); a stair cannot be stacked from slabs at a walkable
pitch; the door leaf must be its own object because in game it is a DOOR record, not a static.
Why no more: the slab is floor, ceiling, roof, pool basin and light-well cap; two wall skins back to
back are a partition; a pier alone is a hall column; a sunk slab is a pool; four skins round an
empty cell are a light well.

Fixed measures: cell 256, wall skin 32 (so a w x d room has (256w - 64) x (256d - 64) of clear
floor, exactly the inside of the exterior shell), clear height 256, storey pitch 304 (the exterior's
256 wall + 48 roof slab), doorway 96 x 168 centred on its cell edge. Walls and piers run from
z -56 to 300, so pools and stairwells never show a gap.

## Workflow

Tools need `pip install bpy scipy pillow numpy` only for building meshes and textures; planning
and compiling cells is plain Python. Scene files live in the project (here `project/interiors/`).

1. **Read the exterior.** `python3 tools/interior.py extract <exterior layout.py> buildings.json`
   records every `building()` / `pavilion()` call (footprint in cells, level, storeys, doors).
   If the exterior project writes `buildings.json` itself (same schema), use that and skip this.
2. **Plan.** `python3 tools/interior.py plan buildings.json plan.json specs/` writes one spec per
   enclosed building: one room per storey, a side room where there are three bays, a stair per
   extra storey, a cellar where `plan.json` asks for one. `plan.json` holds per-building options
   (`id`, `name`, `cellar`, `partition`, `use`), the ids of hand-written specs (`manual`, never
   overwritten) and `proposed_buildings` the exterior does not have yet.
3. **Write or edit specs by hand** for anything the planner cannot guess (see the format below).
   Give every room a `use`; the furnishing agent reads it.
4. **Compile.** `python3 tools/interior.py compile specs/ <out> --buildings buildings.json`.
   Fix every `ERROR` line (the message names the cell). Outputs: `cells/<id>.json`,
   `interior_placements.csv`, `interior_markers.csv`, `doors.csv`, `cells.json`.
5. **Look.** Serve the viewer and render the shot list:
   `tools/render_shots.sh <viewer dir> shots.txt <out dir>`. Open the pictures. Check at least one
   cutaway per cell (`cell=<id>&cut=<level>`) and one eye-level view with the roof on
   (`cut=all&cam=x,y,z&tgt=x,y,z`, eye height 118 above the floor). Look for: a door that opens
   onto a stair or a wall, a stair with no way to its foot, rooms too dark to read.
6. **Hand over.** Tell the exterior agent about any door or building you need that it does not have
   (`proposed_buildings`), and give the furnishing agent `interior_markers.csv`.

Rebuilding the kit itself (only after changing a piece or a texture):
`python3 tools/textures_interior.py assets/textures`, `python3 tools/build_kit.py --out assets/kit
--tex assets/textures [--only MKI_Wall]`, `python3 tools/make_manifest.py assets/kit`,
`python3 tools/make_dds.py assets/textures assets/textures/dds mki_`, `python3 tools/make_nif.py`
(before `make_manifest.py`, which lists the files it finds).

## Spec format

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
  east from 0, `y` counts north from 0 (the last row is `y = 0`). `.` is solid/void, a letter is a
  floor cell of that room. Level `k` has its floor at `z = 304 k`; negative levels are cellars.
- Walls are implied: every edge between a room and void, or between two different letters, gets a
  wall skin on each room side. List an edge under `doors` to make it a doorway, or under `open` to
  leave it out (one wide room on two letters).
- `doors`: `type: "load"` must face void and is a teleport door (to the exterior by default; give
  `id` and `to_cell: "<cell>#<door id>"` for a door between two interior cells). `type: "inner"`
  joins two rooms; list it once, from either side.
- `stairs`: `x, y` is the first cell, `dir` the way it climbs. It fills that cell and the next; the
  landing is the cell after that, one level up. The second cell must be a room cell on the upper
  level too (it becomes the hole); the first cell keeps its ceiling. Reach the foot through the
  flat first half of the first cell, from the front or either side.
- `pools`: cells whose slab is sunk 48 u (a `water` marker is written). `skylights`: cells with void
  above that get a light well instead of a ceiling. `columns`: free-standing piers, given as grid
  **vertices** (`x, y` of the cell corner).
- `exterior`: which building this cell belongs to. `origin_cell` is the grid cell of the
  footprint's south-west corner, `level` the spec level the exterior shows. The validator then
  demands that those storeys are exactly the footprint and that every exterior door has its load
  door. Levels the exterior cannot show (cellars, chambers in a pyramid) are free; bound them with
  `"envelope": {"<level>": [x0, y0, x1, y1]}` when they must stay inside a known mass.

## What the validator guarantees

Every room cell can be walked to from the first load door; load doors face void and never open onto
a stair, a hole or a pool; stair foot, hole and landing exist and are not walled off; storeys shown
by the exterior match its footprint and door positions; all pieces sit on their lattice with no
duplicates; every door leaf sits in a doorway.

## Markers (placeholders for the furnishing agent)

Written to `interior_markers.csv` and each cell JSON, in the cell's own frame:
`load_door` (door position, facing, arrival point, target), `inner_door` (open passage that may take
a door), `sconce` (wall light point on a pier face, 150 above the floor), `ceiling_light` (under the
slab's bronze boss), `skylight` (inside a light well: sun-beam effect and key light), `water`
(plane 14 below the floor over a pool), `stair` (foot and head to keep clear), `room` (centre, cell
count, `use`), `room_bound` (one box per rectangle of a room, `min`/`max`) and `portal` (one per
opening between rooms and per stair hole) for the engine's room-bound occlusion. Each piece's own anchor points are in `kit.json` (`wall_hang` on the panel of
`MKI_Wall`, `ceiling_hang` on `MKI_Slab`, `sconce` x4 on `MKI_Pier`).

## Adding a piece or a material

Only when no arrangement of the six can make the shape. Add the function to
`tools/pieces_interior.py` (or a scene module passed with `--pieces`), following its conventions:
origin on the lattice, closed boxes, collision as `col_box` / `col_hull`, anchors, nothing coplanar
with a neighbour's visible face. Teach `interior.py` where to place it, then rebuild with `--only`.
A new material is a new slot in `kitlib.py` (`MATNAMES`, `TEXFILES`) and a generator in
`textures_interior.py`; never repaint an existing slot for one scene.

## Into the game

`tools/make_nif.py` writes one Skyrim SE NIF per piece into `assets/kit/nif/` (copy to
`Data/meshes/mki/`; textures in `assets/textures/dds/` go to `Data/textures/mki/`). Each file is a
BSFadeNode with BSXFlags 130, one BSTriShape + BSLightingShaderProperty + BSShaderTextureSet per
material, and a fixed bhkRigidBody on the static layer whose shape is one bhkConvexVerticesShape
per hull in `collision.json` (a bhkListShape when there are several). The writer is plain Python
with no NIF library; it reads every file back with a separate parser and checks block sizes, vertex
and triangle counts, positions, normals, bounds and that each hull vertex lies on its planes
(`nif/nif_report.json`). That is a check of the file against the format, not of the game: **open
one piece in NifSkope or the Creation Kit before trusting a new build**, and say so when you hand
over if nobody has. Values to look at first if the game disagrees: convex radius (0.02), the
empty filter list entries of the bhkListShape, shader flags (0x82400301 / 0x8001).

`tools/to_argonia.py <cells dir> <out dir>` writes each cell as the placement rows the
`skyrim-argonia` project's place tools take (see its docstring); that project's build makes the
records and the navmesh. The skill itself does not write plugin records. The steps from the files to a playable cell are listed in
`project/interiors/README.md` of the repository this skill came with. The CSV gives both
counter-clockwise and Skyrim (clockwise) Z rotations.
