---
name: temple-interior-kit
description: Give every building of a settlement laid with the temple-city exterior kit (Tsonac / Argonian stone) its Skyrim-style teleport-to-enter interior. Starts from the settlement's layout.json (the placed exterior pieces), finds each enclosed building, its storeys, door bays and door frames, and builds matching unfurnished interior cells from a small set of snapping pieces (rooms in five wall styles, tall halls with galleries, serpent and warden columns, corbel vaults, a Hist shrine), with markers for lights, doors and water, a walkable viewer, Skyrim SE NIF meshes with collision and DDS textures. Use when asked for interiors for a settlement, to redo them after the exterior changed, to shape one interior by hand (cellars, great halls, chambers inside a pyramid), to choose how rooms look, or to add a piece or texture to the interior kit.
---

# Temple-city interior kit (MKI)

**In:** a settlement's `layout.json`, as the exterior kit's layout step writes it: a list of placed
pieces `{p, x, y, z, r, s}` in Skyrim units, Z up, `r` in degrees counter-clockwise.
**Out:** one interior cell per enclosed building, sized to the building's shell with a door behind
every exterior door bay, in the same frame as outside; placements, door pairs and markers as CSV
and JSON; a walkable viewer; game-ready meshes and textures.

You never place interior pieces by hand. Each cell is a small **spec** (a map of rooms on the
grid). `tools/interior.py` writes the specs from the settlement, derives every wall, pier, slab,
stair, door, vault and parapet from them, and refuses a cell that leaks, cannot be walked, or
disagrees with its exterior. Your part is the choices: what each room is for, how its walls look,
which rooms are halls, and the shape of the few buildings that deserve more than the default.

Everything below runs from this skill's folder. Planning and compiling need only Python; the
viewer and textures need `numpy`, `scipy` and `pillow`; rebuilding the pieces needs `bpy`.
Keep a settlement's files together in one folder, here called `<work>`.

## The people these rooms are for

The settlements are Tsonac: Stone-Sleeper Argonians, sky-blue, who build in stone over older
foundations and keep a Hist that sleeps. Every carving and painted band in the kit comes from that:
the Sleeping Hist (a tree with a closed eye in its trunk, crown bowed, in a ring of three carved
steps), roots, egg clutches in sap pools, serpents (great snakes are kept and honoured), water, the
Xanmeer, the three-fingered hand. Pigments are mineral on lime: red ochre, yellow ochre, a pale
sky blue, a little green, soot. Keep new decoration in that language, and check the lore dossiers
of the project the settlement is for before adding a motif.

## Recipe

### 1. Read the settlement

```
python3 tools/interior.py extract <layout.json> <work>/buildings.json
```

It finds buildings from the pieces alone. A building is a set of roofed cells (`MK_Roof`) whose
outline is closed by walls (`MK_Wall`, `MK_WallDoor*`); each doorway on the outline is a door bay;
the same footprint one storey higher is another storey. The file lists:

- `buildings`: `x0, y0` (south-west corner, in cells), `w, d`, `z` (floor level, in cells),
  `storeys`, `doors` as `[side, bay, frame, leaf]` with bays counted from the west or south end,
  `frame` the exterior doorway (`plain`, `carved`, `corbel`) and `leaf` its door (`stone`,
  `plank`), and `key` = `"x0,y0"`. A building with no door gets no interior.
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
| `paint` | How much pigment is left on painted bands and carvings: `fresh`, `faded` (default) or `ghost` |
| `hall: {"vault", "columns", "column_style", "shrine"}` | Make the main room a hall (step 3 explains the options). In a two-storey building it rises through both storeys, with an open stair to a gallery along the upper floor; in a one-storey building it only takes the columns |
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
| `carved` | Monolith courses in ashlar: a root-braid dado, a frieze of glyph blocks (closed eye, serpent, Hist leaf, egg, water, Xanmeer, hand, tree) | Ceremony, rank, the Hist's people |
| `stucco` | Limewashed walls, a painted dado and frieze (Hist leaves and eggs on a root cord between ochre fillets), timber wall plate | A kept, comfortable room |
| `timber` | Adzed plank wainscot with skirting, rail and posts; lime plaster above; timber plate | Warm, worked, everyday |
| `niche` | Ashlar with three offering niches under corbelled heads on a deep sill, an egg-clutch frieze | Keeping, offering, showing things |
| `plain` | Bare dressed ashlar: plinth, string course, cornice | Service, storage, below ground, the poor |

`paint` is the other dial: `fresh` for a room still kept, `faded` for most, `ghost` for old or
abandoned places. Set it for the settlement in `plan.json`, or per spec and per room (step 3).

### 3. Shape the cells that need it

Edit a spec in `<work>/specs/`, or write a new one, and add its id to `manual`. Do this for the
buildings that carry the place: a temple, a great hall, rooms inside a mass the exterior only
shows from outside (a pyramid's chambers, reached from the building on top by a stair and bounded
by `envelope`). Format:

```json
{
 "id": "river_house", "name": "River house", "paint": "faded",
 "exterior": {"key": "6.5,5", "w": 3, "d": 2, "storeys": 2, "doors": [["S", 1, "carved", "stone"], ["W", 0]],
              "origin_cell": [1, 1], "level": 0},
 "levels": {"0": [".....", ".AAB.", ".AAB.", "....."],
            "1": [".....", ".CCC.", ".CCC.", "....."]},
 "doors":  [{"level": 0, "x": 2, "y": 1, "side": "S", "type": "load", "frame": "carved", "leaf": "stone"},
            {"level": 0, "x": 3, "y": 1, "side": "W", "type": "inner"}],
 "stairs": [{"level": 0, "x": 1, "y": 2, "dir": "E"}],
 "rooms":  {"A": {"use": "common room", "style": "timber"}, "B": {"use": "kitchen", "style": "plain"},
            "C": {"use": "upper room", "style": "stucco", "paint": "ghost"}}
}
```

- `levels`: one grid per storey, all the same size. Rows are listed **north first**; `x` counts
  east from 0, `y` counts north from 0 (the last row is `y = 0`). `.` is solid, a letter is a floor
  cell of that room. Level `k` has its floor at `z = 304 k`; negative levels are cellars.
- Walls are implied: every edge between a room and solid, or between two letters, gets a wall.
  List an edge under `doors` to make it a doorway, or under `open` to leave it out.
- `doors`: `type: "load"` faces solid and is a teleport door, to the exterior unless it has `id`
  and `to_cell: "<cell>#<door id>"` (a door between two interior cells; give the other cell the
  matching door). A load door is the room side of its exterior doorway: `frame` (`plain`,
  `carved`, `corbel`) and `leaf` (`stone`, `plank`) copy the exterior's, and `plan` fills them in
  from `buildings.json`. `type: "inner"` joins two rooms; list it once. List the main way in
  first: it is marked `main`, and it is where a visitor arrives.
- `stairs`: `x, y` is the first cell, `dir` the way it climbs. The flight fills that cell and the
  next; the landing is the cell after that, one level up. The floor above opens over **both**
  cells, with a parapet round the well, so the climb has full headroom. The cell over the second
  must be a room cell or a hall's air; over the first it is the same room, or solid, which then
  becomes a shaft walled and capped one storey up. The foot is reached through the flat first
  half of the first cell.
- `pools`: cells whose floor is sunk 48, with a carved kerb (a `water` marker is written).
  `skylights`: cells with solid above that get a light well in place of a ceiling. `columns`:
  free-standing piers, given as grid corners.
- `rooms.<letter>`: `use` and `note` for the furnishing agent, `style` and `paint` for the walls
  (a `style` or `paint` at the top of the spec sets the default for its rooms), and `overlooks`
  for a gallery (below).
- `exterior`: the building this cell belongs to. `origin_cell` is the grid cell of its
  south-west corner and `level` the spec level its ground floor is. Those storeys must equal the
  footprint, and every exterior door bay must have its load door. Levels the exterior cannot show
  are free; `"envelope": {"<level>": [x0, y0, x1, y1]}` keeps them inside a known mass.

**Halls.** A hall is a room taller than one storey. Name its letter under `halls` and repeat the
letter on the levels above its floor: there it means open air, not a floor.

```json
"levels": {"1": ["RRRRR", "RHHHR", "RHHHR", "RRRRR"],
           "0": ["HHHHH", "HHHHH", "HHHHH", "HHHHH"]},
"halls":  {"H": {"vault": "corbel", "columns": "ring", "column_style": "serpent", "shrine": true}},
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
  the hall, the corbelled vault of the temple cities, with a serpent-scale course. `axis` (`x`
  or `y`) says which way the vault runs when the floor is not clearly longer one way.
- `columns`: `grid` (every inner grid corner: a hypostyle), `aisles` (a row one bay in from each
  long wall), `ring` (round the edge of the raised middle, carrying the galleries), or `none`.
  Corners inside a flight are skipped; `columns` entries add more. A column runs the full height
  of the air beside it.
- `column_style`: the free columns on the hall floor: `warden` (default: a monolith with the
  standing Argonian warden carved on two faces), `serpent` (a round shaft with a great serpent
  coiled up it, rearing under the capital; keep it for the greatest hall of a place, it is a
  heavy mesh), or `pier`. Above the first storey every column is a plain pier.
- `shrine` (default `true`): the hall gets a Sleeping Hist stele between two rearing serpent
  guardians, 150 in from the far wall (the wall facing the main door, else the next clear one),
  with a `feature` marker for the offering spot. `compile` leaves it out, with a note, where no
  wall has clear floor in front of it.
- What makes a hall read as a hall, and what to vary from one to the next: height, the vault, the
  column pattern and style, galleries or none, a pool, a light well, the shrine, how you arrive
  (at the floor, or on a balcony above it). Enter a great one from above when the building allows:
  the Xanmeer is entered at its top and descends to its chambers.

### 4. Compile

```
python3 tools/interior.py compile <work>/specs <work> --buildings <work>/buildings.json
```

Fix every `ERROR` (each names its cell) until it prints `0 spec(s) failed`, and read the
`warning`s and `note`s. A cell that compiles is guaranteed:

- every room can be walked to from the main door;
- load doors face solid and never open onto a stair, a hole, a pool or a hall's air;
- every stair has its foot, its head, its well and a landing;
- every hall stands on its own floor;
- the storeys the exterior shows match its footprint and door bays;
- every piece is on its lattice, none is doubled, and every door leaf sits in a doorway.

Written to `<work>`:

| File | Holds |
|---|---|
| `cells/<id>.json` | One cell: rooms and uses, placements (`tex` names a paint variant), markers |
| `interior_placements.csv` | Every piece: cell, model (`mki_wall__faded.nif` for a faded one), position, Z rotation (counter-clockwise and Skyrim clockwise) |
| `doors.csv` | Every load door: place inside, arrival point, and the exterior door bay it pairs with, in the settlement's own coordinates |
| `interior_markers.csv` | Placeholders (below) |

Cells are unfurnished. Markers say where things go: `load_door`, `inner_door` (a passage that may
take a leaf), `sconce` (on a pier face, 150 above the floor), `ceiling_light` (under the slab;
`above_floor` says how far it hangs over a hall floor), `niche_light` (the lamp niche in each
upper wall bay of a hall), `skylight` (in a light well: sun-beam and key light), `water`, `stair`
(foot and head to keep clear), `feature` (a hall shrine's offering spot), `room` (centre, `use`,
`style`, and for a hall its height and vault), and `room_bound` / `portal` (boxes per room and a
plane per opening, for room-by-room culling).

### 5. Walk through it

```
python3 tools/make_viewer.py <work> <work>/walk
python3 -m http.server 8766 -d <work>/walk
```

A first-person viewer, for a desk or a phone: you start at a cell's main door, stairs, walls and
parapets are solid, a door between two cells takes you through it, and Overview shows each level
cut open. It draws the game meshes with the kit's shared material textures (at most 1024 px;
`--tex` changes it) and their vertex-colour occlusion, one instanced draw per piece, paint and
material, as the game does, and a cell fetches only the pieces and textures it uses. The folder
is static (`.html .js .json .webp`), so it can be published as it is for someone else to review.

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
  `Data/textures/mki/`. Each NIF is Skyrim SE: the piece's game mesh as one shape per material,
  each naming that material's shared textures (`textures\mki\masonry.dds`, `masonry_n.dds`, ...),
  collision inside (see "The game mesh"). A piece carrying paint or painted carving also comes as
  `__faded` and `__ghost` NIFs: the same mesh naming the faded paint textures.
- **Placements.** The CSVs above suit any importer. For a `skyrim-argonia` checkout,
  `python3 tools/to_argonia.py <work>/cells <work>/argonia` writes each cell as that project's
  `draft.add` rows (a faded piece is its own base, `MKI_Wall__faded`), and
  `tools/check_with_argonia.py` runs its sealed-room test on them.
- **Furnishing.** Give the furnishing agent `interior_markers.csv` and the `rooms` of each cell.
- **Exterior.** Tell its owner about every loose door you gave a room, and every building you
  could not read.
- **Say what was not tested.** These tools check the files; they do not run the game. Unless
  someone has opened a NIF in NifSkope or the Creation Kit and walked a cell in game, say so.

## The pieces

| Piece | What it is | Snap |
|---|---|---|
| `MKI_Slab` | Floor and ceiling, 256 x 256 x 48: flagged floor on top; monolith girders, adzed joists and limewash underneath | cell centre, top at floor level, rot 0 |
| `MKI_Wall` + style | Inner wall skin, 256 wide, 32 deep. `MKI_Wall` is `carved`; `MKI_WallPlain`, `MKI_WallStucco`, `MKI_WallTimber`, `MKI_WallNiche` are the other styles | middle of a cell edge, face into the room: the place and rotation of the exterior wall it backs |
| `MKI_WallDoor` + style + frame | The skin with the exterior's 104 x 172 doorway and 16 threshold, framed as outside: no suffix `plain` (monolith jambs, one lintel stone), `_Carved` (carved jambs, deep carved lintel, mask boss), `_Corbel` (stepped corbel head over a carved tympanum). The style's panelling stops clear of the frame | as the wall |
| `MKI_DoorStone`, `MKI_DoorPlank` | Closed door leaves: the exterior's carved stone door and lashed plank door seen from inside | on the doorway's `door` socket (the hinge), at every load door |
| `MKI_WallHigh` | Upper register of a hall wall: string course, glyph band, the Sleeping Hist roundel, egg-clutch frieze, cornice | as the wall, on a hall's upper levels |
| `MKI_Vault` | Corbel course: seven ashlar courses stepping 98 into the hall, one carved with serpent scales | as the wall, on a hall's top level, its two long sides |
| `MKI_Rail` | Gallery and stair-well parapet, 54 high, root braid carved on both faces, a post at its -X end | middle of a cell edge, on the grid line |
| `MKI_Pier` | 88 x 88 pier: plinth, ashlar shaft, glyph-block capital | grid corner |
| `MKI_PierWarden` | Hall column: a monolith with the standing warden carved on two faces | grid corner, hall floor |
| `MKI_SerpentColumn` | Hall column: a round shaft with a great serpent coiled up it, rearing under the capital | grid corner, hall floor |
| `MKI_SerpentGuardian` | A great serpent coiled on a stepped plinth, rearing 2.1 m, hood spread, facing +Y | free, in pairs (the shrine) |
| `MKI_HistStele` | Free-standing stele: the Sleeping Hist over glyph blocks, carved both faces | free (the shrine) |
| `MKI_PoolKerb` | Coping and egg-clutch fascia round a sunk pool | middle of a cell edge, pool on +Y |
| `MKI_Stair` | 16 steps climbing one storey inside two cells; collision is a ramp | centre of its first cell |

Cell 256, storey pitch 304 (the exterior's 256 wall and 48 roof slab), clear height 256. A wall
skin takes 32 inside the grid line, so a `w x d` building has `(256w - 64) x (256d - 64)` of clear
floor: the inside of its exterior shell. `assets/kit/kit.json` describes every piece for a
machine: snap rule, anchors for hanging things, collision shapes, materials and files.

The pieces do more than their names: the slab is also roof, pool basin and well cap; two wall
skins back to back are a partition; piers stacked are a hall column; four skins round an empty
cell are a light well or a stair shaft. Add a piece only when no arrangement of these makes the
shape, and a wall style only when a kind of room has no look of its own.

## The surface standard

Every piece must survive a close look in raking light without looking computer-made: no straight
line, flat patch or evenly bent curve longer than a few centimetres, every arris broken and rolled
so it catches a thin uneven highlight, irregularity at every scale. Design a piece for that from
the start: stones as separate blocks with real joints, monoliths with their own outline, carving as
height fields (the `*_h.png` atlases) displaced into the mesh, timber as hewn or planed members
(`b.beam`) with grain along each one and end grain on its cut ends. The finisher (`kitlib.finish`
and `sculpt`) does the rest: it fuses the parts, carves the joints into recessed mortar, rolls every
arris to a fillet, adds noise at several scales by material, and displaces the reliefs. Scale:
1 u = 1.43 cm.

That detailed mesh, the **sculpt** (`<kit>/<P>.glb`, up to `kitlib.TRI_BUDGET` = 400 000
triangles), is never shipped: the game mesh is laid onto it and takes its occlusion from it. Two
knobs shape it: `kitlib.DETAIL` (default 1.6; `KDETAIL` in the environment or `weather["detail"]` per piece) sets
how finely open faces are sampled (lower is finer; fillets, joints and reliefs keep their own fine
sampling), and `TRI_BUDGET` (`weather["budget"]` per piece) caps it. Neither costs frame time.

## The game mesh

Skyrim shows that much surface at a playable cost by drawing very little geometry: a vanilla hall
ramp is about 430 triangles, a castle stair about 1 200. Its architecture is textured from shared
tiling sets (one stone set covers a whole dungeon kit), with contact shadow in vertex colours and
specular in the normal map's alpha. What costs frame time, roughly in order:

- **Draw calls.** One per shape per frame, before the triangles are counted.
- **Lights.** About four lights touch each piece of geometry, and shadow-casting lights are few
  and dear. Interiors are lit by the furnishing pass; keep the kit from needing more.
- **What is drawn at all.** Room bounds, portals and occlusion planes stop the game drawing rooms
  you cannot see. The cells carry `room_bound` and `portal` markers for that.
- **Texture memory.** Skyrim does not stream textures: every map a cell uses is resident. A 2K
  BC1 + BC3 pair is about 8 MB with mips. Shared sets are loaded once, however many pieces use them.
- **Triangles**, last: a few thousand per piece is cheap; hundreds of thousands per piece is not.
  The engine's own parallax is unreliable in SE, so shape lives in the normal map only.

The kit does the same. `tools/make_game.py` makes the game mesh for each piece in seconds:

```
python3 tools/make_game.py assets/kit [--only A,B] [--force]
```

- **Mesh:** the piece's block-out (`<kit>/lod/<P>_LOD.glb`: the same parts unsculpted, timber at a
  game mesh's spacing, carvings cut in flat with their atlas material and UVs) welded and its flat
  runs merged, brought to `GAME_TRIS` (about 4 200 for a wall, 5 600 for a doorway, 10 000 to
  12 000 for the serpent statues): collapsed if it is over, its longest edges split if it is
  under. Then every vertex moves along its normal onto the sculpt, onto faces of its own material
  only, so the outline has the sculpt's rolled, wandering arrises at the scale of the triangles;
  vertices in concave corners, on carved faces and on seam planes stay put, so neighbours still
  meet. The block-out, not the sculpt, is the starting point: a noisy surface gives a decimator
  nothing to keep.
- **Surface:** every face keeps its kit material and that material's UVs (box, grain or atlas, the
  same the sculpt carries), so it wears the shared set in `assets/textures` at 8 texels per unit
  (2048 px over the 256 grid). Carving is the carved atlases' normal maps on flat faces. Ambient
  occlusion is cast against the sculpt (its joints, mouldings and carving) into vertex colours.
- **Out:** `<kit>/game/<P>.glb` and `<kit>/game/game_stats.json` (triangles per material, shapes,
  paint variants, and a hash of the inputs: an unchanged piece is skipped; `--force` redoes it).
  `make_dds.py` (also hash-cached) and `make_nif.py` take it from there; the NIF writes one
  `BSTriShape` per material with the GLB's tangents and vertex colours.

A wall comes out at about 4 000 triangles in two to eight shapes where its sculpt is 100 000
triangles. A house of 11 to 76 pieces is 40 000 to 285 000 triangles in 37 to 311 draws and needs
59 to 69 MB of textures; the Xanmeer, 480 pieces, is 1.8 million triangles in about 2 000 draws
(room culling draws a fraction of them) and 67 MB. That is the trade against a unique map per
piece: a few more draws per piece, a fraction of the memory, and no bake. A tiny shape (a few
dozen triangles of skirting or end grain) costs a draw like a large one; fold such a detail into a
neighbouring material when a piece's draws matter more than its look.

## Checking a piece

Judge the game mesh, with its textures on, because that is what a player sees. Check the sculpt
when changing how a piece is made. After every change:

```
node tools/piece_shot.js <out.png> "p=MKI_Wall&game=1&cam=0,300,150&tgt=0,0,130"
node tools/piece_shot.js <out.png> "p=MKI_Wall&game=1&clay=1&light=raking&cam=-30,110,160&tgt=-64,20,150"
node tools/piece_shot.js <out.png> "p=MKI_Wall&clay=1&light=flat&cam=0,300,150&tgt=0,0,130"
python3 tools/mesh_audit.py assets/kit/MKI_Wall.glb [--marks <dir>/marks.json]
```

`piece_shot.js` renders pieces close up from `assets/viewer/piece.html`, serving `kit/` from
`assets/kit` (`--kit` another) and `tex/` from `assets/textures`:

- `game=1` shows the game mesh textured; `game=1&clay=1` shows it grey with its normal maps and
  occlusion still on, the honest clay of a game mesh. Without `game=1` it shows the sculpt.
- `light=flat` shows faceting; `light=raking&ld=x,y,z` shows relief; `wire=1` shows the triangles.
- `variant=faded` (or `ghost`) shows a fade; `variant={"Paint":"_faded"}` picks per material.

Compare the game mesh beside its sculpt from a normal distance and from arm's length: a hole, a
sliver of one material across another, or a member that has lost its shape is a fault to fix
before anything else (look at the block-out too: `p=lod/MKI_Wall_LOD`). `mesh_audit.py` measures
the sculpt without rendering: the longest flat patch, straight feature line and even curve, hard
creases and facets per square metre, roughness at 2, 6 and 16 u, and the longest edge. It names each measure over its `LIMITS`, and `--marks`
writes the failures for the review page to draw (`marks=marks.json`). Look at the pictures.

## Changing the kit

- **A new piece** is a function in `tools/pieces_interior.py`: origin on the lattice; closed
  boxes, none of zero width; stacked boxes overlap by 1 rather than share a face (the exact union
  can drop parts that only touch; `finish` warns and joins them when the outline shrinks);
  carving with `b.relief(face, plane, x0, x1, z0, z1, region)` on an atlas region; curved forms
  with `b.tube(path, radius, ...)`; timber with `b.beam(x0, x1, y0, y1, z0, z1, finish="hewn" or
  "planed", sag=, seam_ends=)`, a member along its longest side with bow, twist, wane or crisp
  arrises, tool scallops, drying checks and end grain (bury its ends a few units in what carries
  it; the block-out draws the same member without checks or scallops, so the game mesh is laid
  onto the timber's surface, not into its grooves); collision as `col_box` / `col_hull`;
  anchors; `seams` for the planes a neighbour covers. Wall heads stop at 278 and pier heads at
  268, inside the slab above: keep a new piece below that line. Teach `interior.py` where to place it, and give it a line in
  `WHAT` (`tools/to_argonia.py`) and `SNAP` (`tools/make_manifest.py`), and a triangle target in
  `GAME_TRIS` (`tools/make_game.py`) if the default (4 200) does not suit its silhouette. The
  viewer loads whatever the kit holds.
- **A new wall style** is an entry in `STYLES` and `STYLE_DESC` in `tools/pieces_interior.py`,
  drawn in `_treat`, and in `STYLES` in `tools/interior.py`. It keeps the shared outline and
  collision, so it backs every other style. Its bands (courses, rails, friezes, wainscot) take
  their runs from `_ranges`: between the piers' sides (`PIER_S`), never behind a pier, and clear
  of a doorway's frame. Only the plate beam and cornice run the full width, above the capitals.
  Add its row to the style table in step 2.
- **A new material** is a slot in `MATNAMES` / `TEXFILES` in `tools/kitlib.py` (with its
  `SCULPT` entry), a generator in `tools/textures_interior.py`, its specular level in `SPEC` in
  `tools/make_dds.py`, and its row in `MATS` in `tools/make_manifest.py`. Never repaint an
  existing slot for one settlement: every piece shares it. A new carving is a region drawn in
  `icarved()` in `tools/textures_interior.py`.

Then rebuild, in this order. The stone sets and the exterior's carved atlas come first and the
interior's own sets after them, since its wood replaces the stone set's:

```
python3 tools/textures_stone.py assets/textures
python3 tools/textures_carved.py assets/textures
python3 tools/textures_interior.py assets/textures
python3 tools/build_kit.py --out assets/kit --tex assets/textures
python3 tools/make_game.py assets/kit
python3 tools/make_dds.py assets/textures assets/textures/dds --max 2048
python3 tools/make_nif.py
python3 tools/make_manifest.py assets/kit
```

Every step skips what has not changed. `build_kit.py` hashes each piece's inputs (`kitlib.py`, its
pieces module, itself, the height maps and atlas JSON): a full build of the sculpts takes about 35
minutes on 4 cores, and only a change to those files costs it; `--only` narrows it, `--force`
redoes it, `--lod-only` rebuilds just the block-outs in a minute, and `--stamp` records the inputs
as built after a change known to leave the sculpts as they are. `make_game.py` takes about 5
minutes for all pieces and seconds for one; `make_dds.py` half a minute; `make_nif.py` a second.
`build_kit.py` and `make_game.py` hold a sculpt in memory: run one at a time. The meshes, NIFs,
texture PNGs and DDS are not in git (`.gitignore`): a fresh checkout runs these steps before
`make_viewer.py` or the copy into Skyrim. The kit's JSON descriptions are tracked. `make_nif.py`
writes the NIFs without a NIF library and reads each one back to check it against the format
(`assets/kit/nif/nif_report.json`). Then recompile a settlement, run its sealed-room test and
walk it: a wall piece whose mesh lost a part shows up there as a leak. After changing a piece,
open its NIF in NifSkope once; if the game disagrees with a file, look first at its shader flags
(vertex colours on, `SLSF2_Vertex_Colors`) and its collision shape radius (`CONVEX_RADIUS`).
