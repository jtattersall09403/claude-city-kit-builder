# Jungle temple city: interiors

Every enclosed building of the exterior settlement (`../viewer/layout.json`) has an interior cell
here, entered by teleport door: 11 cells, 902 placed pieces, all from the kit in
[`skill/temple-interior-kit`](../../skill/temple-interior-kit/SKILL.md). Rooms are unfurnished;
lights, doors and water are marker rows for the furnishing agent. This folder is that skill's
recipe run on this settlement.

- Walk through it: `python3 -m http.server 8766 -d walk`, then open `http://localhost:8766`.
- Pictures: [`docs/renders/interiors/`](../../docs/renders/interiors).
- Bringing it into `skyrim-argonia`: [HANDOFF_ARGONIA.md](HANDOFF_ARGONIA.md).
- What was changed in, and is asked of, the exterior: [HANDOFF_EXTERIOR.md](HANDOFF_EXTERIOR.md).

## The cells

| Cell | Exterior building (x0,y0) | Levels | Rooms (wall style) | Load doors | Refs | Triangles (full detail) |
|---|---|---|---|---|---|---|
| `back_terrace_house_e` | -9,4.5 | -1, 0 | one-room home (stucco), cellar store (plain) | 1 | 56 | 4.5M |
| `back_terrace_house_w` | -11.5,4 | 0 | one-room home (plain) | 1 | 25 | 2.1M |
| `east_terrace_hall` | 6.5,5 | 0, 1 | common room (carved, hall), kitchen (timber), gallery (stucco) | 2 | 63 | 4.9M |
| `east_terrace_house` | 7,2 | 0 | hearth room (timber), sleeping room (stucco) | 2 | 39 | 3.1M |
| `forecourt_house` | -4.5,-5 | -1, 0 | hearth room (stucco), sleeping room (niche), cellar store (plain) | 1 | 76 | 6.3M |
| `forge_store` | -11.5,-2.5 | 0 | smith's store (plain) | 1 | 11 | 0.8M |
| `market_undercroft` | 1.5,-3 | 0 | traders' store (plain, hall) | 1 | 38 | 3.2M |
| `shrine` | -3.5,4 | 0 | shrine (carved) | 3 | 19 | 1.4M |
| `smith_house` | -11.5,-1.5 | -1, 0 | hearth room (timber), cellar store (plain) | 1 | 56 | 4.6M |
| `temple_pyramid` | -1.5,9 | -2, -1, 0, 1, 2, 3 | summit temple (carved), upper gallery (carved), hall of records (niche), pool hall (carved, hall), inner sanctum (carved), offering store (niche), stair lobby (plain), crypt balcony (plain), crypt (plain, hall) | 5 | 480 | 39.7M |
| `west_terrace_house` | -8.5,-1.5 | 0 | hearth room (stucco), sleeping room (timber) | 2 | 39 | 3.1M |

- **Same size, shape and doors as outside.** A building of w x d cells has an interior of w x d
  cells, wall faces 32 units inside the grid line, and a load door behind each exterior door bay.
  The compiler refuses a cell that differs.
- **Below ground is free.** Cellars (level -1) and the chambers inside the pyramid are not shown by
  the exterior. A cellar may reach one bay past the house so its stair has a foot. The pyramid's
  lower levels are held inside the largest rectangle that fits its stone at each height.
- **`temple_pyramid`** is entered at the top. It is one cell of six levels: the summit temple
  (level 3, the exterior's 3 x 2 with its four doors) has a stair down to an upper gallery, then
  the hall of records, a gallery all round; both look into the pool hall, whose middle rises three
  storeys from a sunk pool to the underside of the temple, on a ring of columns. Off the hall floor
  are the sanctum, a store and the stair lobby; in its south-east corner a stair goes down to a
  balcony over the crypt, a corbel-vaulted hall two storeys high, reached by an open flight. The
  pool hall's ring is twelve serpent-wound columns, with serpent guardians at the pool steps and
  warden piers at its doors. The shrine at the pyramid's foot has a back door into the pool hall.
  Kept whole so its five stairs need no load screens; `room_bound` and `portal` markers are there
  for culling. In game meshes it is 480 pieces, 1.8M triangles and 480 draw calls, the
  heaviest cell here; see "Checked, and not".
- **Halls.** Three kinds are built here: the pyramid's galleried pool hall (`columns: ring`), its
  crypt (`vault: corbel`), and `east_terrace_hall`, where `hall` in `plan.json` turned a two-storey
  house into a corbel-vaulted common room with an open stair to a gallery. `market_undercroft` is
  a low columned store (`columns: grid`).
- **Wall styles** are chosen per room in `plan.json` (`style`, `style_b`, `style_up`) or in a
  hand-written spec: carved for the temple and the hall, timber and stucco in the houses, niches
  for the records gallery and stores, plain stone for cellars, the crypt and the poorest house.
- **`forge_store`** is a one-cell lean-to behind the forge's north wall, entered from the forge.
- **`market_undercroft`** is inside the plaza terrace, entered by a door bay in the market hall's
  north wall. Nothing is built for it outside, so it is listed under `interior_only` in `plan.json`.
  It has a Hist stele shrine (`feature` marker) at its clear end; `east_terrace_hall` has no clear
  floor for one.
- **Doors.** Every door bay of this settlement is the exterior's plain frame with a stone leaf, so
  every interior doorway here is `frame: plain`, `leaf: stone`. The kit's other frames (carved,
  corbel) and the plank leaf are used when the exterior's layout asks for them.
- **Paint.** Each room has a paint level (`fresh`, `faded`, `ghost`). Every room here is
  `faded`, the default; set `paint` on a room or spec to change it. Faded and ghost pieces use
  their own NIFs (`__faded`, `__ghost`).

## Files

| File | Holds |
|---|---|
| `buildings.json` | The buildings, open halls and loose door bays read from the settlement |
| `plan.json` | Names, uses, wall styles, halls and cellars per building; hand-written spec ids; interior-only rooms |
| `specs/<cell>.json` | The room map of each cell (`shrine` and `temple_pyramid` are hand-written) |
| `cells/<cell>.json` | Compiled cell: rooms, placements, markers |
| `interior_placements.csv` | Every piece: cell, model, position, Z rotation (counter-clockwise and Skyrim clockwise) |
| `interior_markers.csv` | Every placeholder: type, position, facing, data |
| `doors.csv` | Every load door: place inside, arrival point, and the exterior door bay or interior door it pairs with |
| `argonia/` | The cells as `skyrim-argonia` placement rows, and the result of its sealed-room test |
| `walk/` | The walkable viewer (built by the skill's `make_viewer.py`) |
| `shots.txt` | The picture list |

Positions are in each cell's own frame: grid cell (0,0) of the spec has its south-west corner at
the origin, level 0's floor is z = 0, +X east, +Y north. Exterior door positions in `doors.csv`
are in the settlement's coordinates.

After the exterior changes:

```bash
T=../../skill/temple-interior-kit/tools
python3 $T/interior.py extract ../viewer/layout.json buildings.json
python3 $T/interior.py plan buildings.json plan.json specs
python3 $T/interior.py compile specs . --buildings buildings.json
python3 $T/make_viewer.py . walk
python3 $T/to_argonia.py cells argonia
$T/render_shots.sh walk shots.txt ../../docs/renders/interiors   # then convert the PNGs to JPEG
```

## Into Skyrim

Follow [HANDOFF_ARGONIA.md](HANDOFF_ARGONIA.md). In short:

1. **Meshes and textures.** Generated by the skill (`make_nif.py`, `make_dds.py`), not committed:
   `assets/kit/nif/*.nif` to `Data/meshes/mki/`, `assets/kit/game/dds/*.dds` to
   `Data/textures/mki/`. Skyrim SE NIFs, done the way Skyrim's own are: each piece is one
   BSTriShape (one draw call) of 1,800 to 12,000 triangles, with its own albedo and normal map
   (2K or 4K) baked from a sculpt of up to 400k triangles; the sculpt's chisel marks, mortar,
   grain and broken edges live in the normal map, its ambient occlusion and grime in the albedo,
   specular in the normal map's alpha. Pieces with paint or painted carving have `__faded` and
   `__ghost` NIFs that use the same mesh with a different albedo.
2. **Collision.** In the NIFs: a fixed rigid body with the convex shapes `kit.json` lists.
3. **Records.** Every piece is a STAT, door leaves included (the load door is a marker row; the
   doorway opening is 104 x 172 with a 16-unit threshold).
4. **Cells, doors, lights.** From `argonia/`, or from `interior_placements.csv`, `doors.csv` and
   `interior_markers.csv` (use `rot_z_skyrim_deg`).

## Checked, and not

- **Compiler:** all 11 cells pass: every room walkable, every door and stair clear, footprints and
  door bays equal to the exterior's.
- **Viewer:** a simulated walk in every cell stays inside its walls and reaches every level; a
  scripted walk goes from the pyramid's summit door down every stair to the crypt floor, and a
  gallery parapet holds a walker pushed at it.
- **NIF files:** all 70 read back and verified by the writer (vertex and triangle counts, both
  texture slots). The previous kit's NIFs were also read by `skyrim-argonia`'s readers; this one's
  have not been.
- **Rows for `skyrim-argonia`:** laid with that project's transform; every base in
  `argonia/bases.json` has a NIF. Its sealed-room test was passed by the previous kit and has
  not been rerun on this one.
- **Surface:** every game mesh is laid onto its sculpt (silhouettes follow the broken edges and
  sagging courses) and every bake was looked at in the walk. Known flaw: the stone band along the
  top of the timber wall, mostly above the ceiling, has a pale wedge and streaks.
- **Cost per cell:** a house is 11 to 76 pieces (40k to 285k triangles, as many draw calls); the
  pyramid is 480 pieces and 1.8M triangles. Texture memory, which is not streamed, is the larger
  cost: about 30 MB per 4K pair, 130 to 330 MB per house and about 400 MB for the pyramid.
  `make_game.py --max 2048` quarters it if that proves too much.
- **Not done here:** nothing was opened in NifSkope, the Creation Kit or the game; no plugin
  records or navmesh (that project's build makes them); the sun-beam effect and bright pane of the
  light wells are left to the furnishing agent.
