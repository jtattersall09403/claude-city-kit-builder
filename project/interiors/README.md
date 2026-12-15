# Jungle temple city: interiors (6-piece kit, Skyrim units)

**Bringing this into `skyrim-argonia`: start at [HANDOFF_ARGONIA.md](HANDOFF_ARGONIA.md).**

Every enclosed building of the exterior scene has an interior cell here, entered by teleport door.
All of it is six pieces (`MKI_Slab`, `MKI_Wall`, `MKI_WallDoor`, `MKI_Pier`, `MKI_Stair`,
`MKI_Door`) on the exterior's 256-unit grid: 11 cells, 750 references. Rooms are unfurnished;
lights, doors and water are marker rows for the furnishing agent.

The kit, its tools and the recipe for new interiors are the skill
[`skill/temple-interior-kit`](../../skill/temple-interior-kit/SKILL.md). This folder is the scene.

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
  cells, with wall faces 32 units inside the grid line (the back of the exterior wall) and a load
  door at each exterior door bay. The compiler refuses a cell that differs.
- **Below ground is free.** Cellars (level -1) and the chambers inside the pyramid are not shown by
  the exterior. Cellars may reach one bay past the house so the stair has a foot. The pyramid's
  levels 0 to 2 are checked against the largest rectangle that fits inside its stone at each height.
- **`temple_pyramid`** is one cell of four levels: the summit temple (level 3, the exterior's 3 x 2
  with its four doors), a priests' landing, the hall of records round a light well, and the pool
  hall with sanctum, store and vault. The shrine at the pyramid's foot has a third door into the
  pool hall.
- **`forge_store`** and **`market_undercroft`** are the back rooms. Their doors are now in the
  exterior layout on this branch: bay 0 of the forge's north wall and bay 1 of the market hall's
  north wall are door bays facing into the halls. The forge store is a one-cell lean-to behind the
  forge wall (one cell only, so the alley to the smith's house door stays open). The undercroft is
  inside the plaza terrace and has no massing outside; it stays listed in `plan.json` as an
  interior-only room. See `HANDOFF_EXTERIOR.md` for what was changed in the exterior's files.

The two exterior door bays: `docs/renders/interiors/exterior_forge_store_door.jpg` and
`exterior_market_undercroft_door.jpg`.

Renders: [`docs/renders/interiors/`](../../docs/renders/interiors). Viewer:
`python3 -m http.server 8766 -d viewer`, then open `http://localhost:8766` (cell list, level cutaway,
markers, walk mode, kit view).

## Files

| File | What it holds |
|---|---|
| `buildings.json` | The exterior's buildings as the interiors read them (extracted from `../tools/layout.py`, plus the proposed ones) |
| `plan.json` | Per-building options, hand-written spec ids, proposed buildings |
| `specs/<cell>.json` | The room map of each cell (source of truth; `shrine` and `temple_pyramid` are hand-written, the rest planned) |
| `cells/<cell>.json` | Compiled cell: references, markers, counts, the spec |
| `interior_placements.csv` | Every reference: cell, model, position, Z rotation (counter-clockwise and Skyrim's clockwise), scale |
| `interior_markers.csv` | Every placeholder: type, position, facing, data (room, use, arrival point, notes) |
| `doors.csv` | Every load door: interior position, facing and arrival point; its exterior door's world position and facing, or the cell and door it pairs with |
| `shots.txt` | The render list |
| `../../skill/temple-interior-kit/assets/kit/` | Meshes: `*.glb`, `*.fbx`, `*.obj`; `lod/`; `col/`; `kit.json` (sizes, snap rules, anchors, collision boxes, materials) |
| `../../skill/temple-interior-kit/assets/textures/` | 8 texture sets as PNG, and `dds/mki_*.dds` (BC1 colour, BC3 normal with specular in alpha, full mip chains) |

Positions are in each cell's own frame: grid cell (0,0) of the spec has its south-west corner at
the origin, level 0's floor is z = 0, +X east, +Y north.

Regenerate after the exterior changes:

```bash
T=../../skill/temple-interior-kit/tools
python3 $T/interior.py extract ../tools/layout.py buildings.json
python3 $T/interior.py plan buildings.json plan.json specs
python3 $T/interior.py compile specs . --buildings buildings.json
python3 $T/to_argonia.py cells argonia
$T/render_shots.sh viewer shots.txt ../../docs/renders/interiors   # then convert the PNGs to JPEG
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

### Into `skyrim-argonia`

Read from that repository's own documents, not tried there:

- Its asset pipeline note says `tools/newworld/niflod` writes a static NIF (BSFadeNode, BSTriShape,
  BSLightingShaderProperty, texture set) without collision, and its art plan lists a collision
  writer for made shells as still owed (row A21). `tools/make_nif.py` in the skill writes the
  collision for this kit itself (`bhkConvexVerticesShape`, in a `bhkListShape` when a piece has
  several) and has no dependency beyond numpy and scipy, so it can be lifted for that row.
- Its room kit index (`newworld/sources/rooms/argonian-kit.json`) uses a 64-unit grid and positions
  local to a shell. This kit's 256 grid and 32-unit wall skin sit on that lattice, and
  `cells/<id>.json` is already positions local to the cell.
- Its rule on doors keeps a building's designed door. `MKI_Door` is this kit's designed door.
- Nothing here is a game or mod file: all meshes and textures are generated by the tools in the
  skill, so they can be committed or rebuilt there.

## Not done

- The NIF files were written by `make_nif.py` and checked two ways: by its own read-back, and by
  `skyrim-argonia`'s own readers (`tools/navmesh/nif.py` for collision, `tools/navmesh/nif_bounds.py`
  for the visible mesh), which that project's navmesh build uses. Both read all six files with
  nothing skipped; the visible bounds and collision extents match the sources, every body is on
  the static layer, and the stair's walking surface reads as 37.9 degrees against that build's
  45-degree limit. They have not been opened in NifSkope, the Creation Kit or the game, none of
  which run here; shader and texture blocks are therefore checked by the read-back only.
- No plugin records and no navmesh are written here, on purpose: `skyrim-argonia` writes both in
  its own build from placement rows (its `place-kit-rooms` skill: rows of `draft.add`, then "the
  build meshes its navmesh from the pieces laid"). `argonia/<cell>.draft_add.json` holds every
  cell as such rows (`space`, `pos`, `rot_z` in radians clockwise, `base`, `kind`, `why`), with the
  door pairs and light places beside them, and `argonia/bases.json` lists the six bases to register
  first. `base` is the piece's editor id until that project gives each a form id. The row shape
  was read from that project's documents and one of its place files. Checked with that project's
  own room code (`tools/check_with_argonia.py`): every row laid by its `kit.world_tris`, then its
  sealed-room test `kit.leaks` from every floor cell of every level; no cell leaks
  (`argonia/sealed_check.json`; the pyramid on LOD meshes). The full `draft add` and plugin build
  were not run: they need that project's source bundles, which are not in its repository.
- Not walked in the game. The stair is a 37.9-degree ramp in collision (16 steps of 19 drawn over
  it), inside the 45-degree walkable angle.
- `temple_pyramid` is about 506,000 triangles in one cell, kept whole so its three stairs stay
  walkable without load screens. By level: 195k, 164k, 89k, 52k; no one room is more than a part
  of a level. `interior_markers.csv` carries a
  `room_bound` box for every room and a `portal` for every opening and stair hole, so the engine
  draws only the rooms in view once those are placed as room markers and portals.
- The light wells are closed boxes with a marker; the sun-beam effect and the bright pane are for
  the furnishing agent.
- No navmesh.
