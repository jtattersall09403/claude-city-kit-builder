# Jungle temple city: interiors

Every enclosed building of the exterior settlement (`../viewer/layout.json`) has an interior cell
here, entered by teleport door: 11 cells, 744 placed pieces, all from the six-piece kit in
[`skill/temple-interior-kit`](../../skill/temple-interior-kit/SKILL.md). Rooms are unfurnished;
lights, doors and water are marker rows for the furnishing agent. This folder is that skill's
recipe run on this settlement.

- Walk through it: `python3 -m http.server 8766 -d walk`, then open `http://localhost:8766`.
- Pictures: [`docs/renders/interiors/`](../../docs/renders/interiors).
- Bringing it into `skyrim-argonia`: [HANDOFF_ARGONIA.md](HANDOFF_ARGONIA.md).
- What was changed in, and is asked of, the exterior: [HANDOFF_EXTERIOR.md](HANDOFF_EXTERIOR.md).

## The cells

| Cell | Exterior building (x0,y0) | Levels | Rooms | Load doors | Refs | Triangles |
|---|---|---|---|---|---|---|
| `back_terrace_house_e` | -9,4.5 | -1, 0 | one-room home, cellar store | 1 | 53 | 81k |
| `back_terrace_house_w` | -11.5,4 | 0 | one-room home | 1 | 25 | 36k |
| `east_terrace_hall` | 6.5,5 | 0, 1 | common room, kitchen, upper room | 2 | 65 | 103k |
| `east_terrace_house` | 7,2 | 0 | hearth room, sleeping room | 2 | 39 | 61k |
| `forecourt_house` | -4.5,-5 | -1, 0 | hearth room, sleeping room, cellar store | 1 | 74 | 115k |
| `forge_store` | -11.5,-2.5 | 0 | smith's store (one cell) | 1 | 11 | 17k |
| `market_undercroft` | 1.5,-3 | 0 | traders' store, strong room | 1 | 38 | 59k |
| `shrine` | -3.5,4 | 0 | shrine | 3 | 19 | 29k |
| `smith_house` | -11.5,-1.5 | -1, 0 | hearth room, cellar store | 1 | 53 | 81k |
| `temple_pyramid` | -1.5,9 | 0, 1, 2, 3 | summit temple, priests' landing, priests' cell, hall of records, scroll room, pool hall, inner sanctum, offering store, vault | 5 | 328 | 506k |
| `west_terrace_house` | -8.5,-1.5 | 0 | hearth room, sleeping room | 2 | 39 | 61k |

- **Same size, shape and doors as outside.** A building of w x d cells has an interior of w x d
  cells, wall faces 32 units inside the grid line, and a load door behind each exterior door bay.
  The compiler refuses a cell that differs.
- **Below ground is free.** Cellars (level -1) and the chambers inside the pyramid are not shown by
  the exterior. A cellar may reach one bay past the house so its stair has a foot. The pyramid's
  lower levels are held inside the largest rectangle that fits its stone at each height.
- **`temple_pyramid`** is one cell of four levels: the summit temple (level 3, the exterior's 3 x 2
  with its four doors), a priests' landing, the hall of records round a light well, and the pool
  hall with sanctum, store and vault. The shrine at the pyramid's foot has a third door into the
  pool hall. It is about 506,000 triangles (195k on its largest level), kept whole so its three
  stairs need no load screens; `room_bound` and `portal` markers are there for culling.
- **`forge_store`** is a one-cell lean-to behind the forge's north wall, entered from the forge.
- **`market_undercroft`** is inside the plaza terrace, entered by a door bay in the market hall's
  north wall. Nothing is built for it outside, so it is listed under `interior_only` in `plan.json`.

## Files

| File | Holds |
|---|---|
| `buildings.json` | The buildings, open halls and loose door bays read from the settlement |
| `plan.json` | Names, uses and cellars per building; hand-written spec ids; interior-only rooms |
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

1. **Meshes.** Copy `skill/temple-interior-kit/assets/kit/nif/*.nif` to `Data/meshes/mki/` and
   `assets/textures/dds/*.dds` to `Data/textures/mki/`. The NIFs are Skyrim SE format, one
   BSTriShape per material, texture paths `textures\mki\mki_<set>.dds` and `mki_<set>_n.dds`.
   The GLB, FBX and OBJ files hold the same meshes for any other route.
2. **Collision.** Already in the NIFs: a fixed rigid body on the static layer with one convex
   shape for slab, wall, pier and door, three for the doorway, one ramp for the stair (the same
   shapes `kit.json` lists). No MOPP.
3. **Records.** A STAT per piece except `MKI_Door`, which should be a DOOR record (or swap it for
   a door you already have: the opening is 96 x 168).
4. **Cells.** One interior CELL per `cells/<id>.json`; place the rows of
   `interior_placements.csv` (use `rot_z_skyrim_deg`).
5. **Doors.** For each row of `doors.csv`: the interior door reference at `int_*`, its teleport
   target at the exterior door (`ext_*`, world units of the exterior scene), and the arrival marker
   at `arrive_*`. Rows with `to = <cell>#<door id>` pair two interior doors.
6. **Lights and dressing.** From `interior_markers.csv`.

## Checked, and not

- **Compiler:** all 11 cells pass: every room walkable, every door and stair clear, footprints and
  door bays equal to the exterior's.
- **Viewer:** a simulated walk in every cell stays inside its walls and reaches every level.
- **NIF files:** read back by the writer, and read by `skyrim-argonia`'s own NIF readers with
  nothing skipped: bounds and collision match the sources, and the stair's walking surface is
  37.9 degrees against that project's 45-degree limit. Shader and texture blocks have only the
  writer's read-back behind them.
- **Rows for `skyrim-argonia`:** laid with that project's transform and passed through its
  sealed-room test; no cell leaks (`argonia/sealed_check.json`; the pyramid on LOD meshes).
- **Not done here:** nothing was opened in NifSkope, the Creation Kit or the game; no plugin
  records or navmesh (that project's build makes them); the sun-beam effect and bright pane of the
  light wells are left to the furnishing agent.
