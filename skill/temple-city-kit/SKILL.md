---
name: temple-city-kit
description: Build a Skyrim-ready place (buildings, platforms, terrain masses; no interiors, no water) from a 4-view reference image of a Mesoamerican-style stone city, ruin or temple complex, optionally fitted onto a given area of Skyrim terrain. Reuses a modular stone kit (with carved doorways, carved stone doors and town gates), adds only the new pieces the place needs, then layers natural weathering, moss and hand-placed instanced plant dressing, verifies collision, and exports meshes, textures and world placements for the Creation Kit, with a browser viewer for review. Use for "build this place / city / temple from this image for Skyrim" and for extending the kit.
---

# Temple City Kit

This skill turns one 4-view image (the same place seen from S, E, N and W) into a to-scale
Skyrim place. The place is a **small modular kit** placed by reference. Three layers sit on top,
and none of them alters the kit:
- **weathering**: wear, discolouration and moss geometry;
- **dressing**: instanced ivy, ferns, palms and so on;
- **collision**: per-piece convex hulls, verified over the whole scene.

If a Skyrim terrain area is given, it is the ground truth and the layout adapts to it.

All tooling is free:
- Blender as a Python module (`bpy`);
- numpy, scipy, PIL and trimesh;
- three.js for the viewer;
- Playwright (Chromium, software GL) for screenshots.

## 0. Ground rules

- **Units.** 1 Blender unit = 1 Skyrim unit (1.43 cm). A grid cell `C` = 256 u (3.66 m);
  half a cell `H` = 128. A player is ~128 u tall; doors are ~156 u. Z is up, +Y north, +X east.
  Rotation is degrees CCW about Z (viewer, Blender, `layout.json`). The Creation Kit's Z
  rotation is clockwise: `ck_rot = (360 - r) % 360`.
- **Piece origin** = bottom centre of its cell.
  - Walls: outer face on local y = 0, facing -Y (S 0, N 180, W -90, E 90).
  - Stairs ascend +Y (N 0, W 90, S 180, E -90).
- **Fewest pieces.** Reuse first: scale, rotation, sinking blocks into each other, sockets,
  style options. Add a piece only when no combination of existing ones reads right at game
  distance AND close up.
- **Never change a kit piece to fit one place.** Places differ in layout and layers, not in
  pieces. A genuinely new form becomes a new piece, authored to the same standard
  (`references/piece_authoring.md`).
- **The terrain is the truth.** When a Skyrim area is given, never edit it: the layout fits it
  (`references/terrain.md`).
- **Look at everything you make.** Each step ends with renders that you open and compare with
  the reference at the matching zoom. Work coarse to fine:
  1. silhouette and massing;
  2. storey heights and openings;
  3. mouldings, trim and carving;
  4. masonry, chips and cracks;
  5. the layers.
- **Budgets** are those of comparable Skyrim SE pieces (section 9). Draw calls (materials × refs)
  and alpha overdraw matter more than raw triangles. Plants are always instanced.

## 1. Set up

```bash
pip install bpy==5.* trimesh scipy pillow numpy      # Python 3.11+ (the bpy wheel matches it)
```
`tools/` holds everything. `assets/kit` (built meshes) and `assets/textures` (all maps) are the
shared library. `examples/jungle_city/` is a complete worked place (layout + specs).
`examples/terrain_test/` is the same place fitted onto a Skyrim-format terrain.

## 2. Read the reference

1. **Split the views.** Split the image into its four views and name each by the compass
   direction the camera looks from. Note the grid layout for `compare.py --grid` (default
   `"South,East;North,West"`).
2. **Measure with people.** Find figures, doors or steps in each view; one person ≈ 128 u.
   - Derive storey height, step rise, tier height, wall thickness and plaza size **in cells**.
   - Snap heights to 1/4 or 3/8 cell multiples and plans to 1/2 cells.
   - Write the numbers down.
3. **Massing table.** List every distinct mass (terrace, pyramid tier, building, stair, gate,
   dais...) with its footprint, top level and the views that show it. Cross-check each mass in at
   least two views; opposite views mirror left and right.
4. **Gap analysis** against `references/kit_catalog.md`. For each mass, note which existing
   pieces build it and how. The forms that cannot be made are the new pieces. Typical reuse:
   - **Terraces and plinths:** `MK_Platform` makes any terrace, tier and plinth.
   - **Daises:** `MK_RingTier`, nested at three scales, makes a stepped round dais.
   - **Buildings:** storeys are stacked walls; colonnades are columns on grid points.
   - **Doorways:** choose by style. `MK_WallDoor` (plain monolith jambs), `_Carved` (glyph
     jambs, carved lintel, mask boss) and `_Corbel` (stepped vault head, carved tympanum) share
     one opening and the same sockets.
   - **Door leaves:** `MK_DoorStone` (a carved stone slab with Argonian figures) or `MK_Door`
     (planks).
   - **Town gates:** `MK_Gate_Carved` (warden piers, mask lintel), `MK_Gate_Corbel` (corbel
     arch), or `blocks` (an MK_Platform trilithon at 3/8 scale).
   - **Edges, automatic:** `save()` puts `MK_Parapet` runs (with `MK_ParapetPost` at corners,
     run ends and stair heads) on every exposed terrace edge, and `MK_Riprap_A/B` boulders at
     the foot of terrace walls that face open ground. `building()` rims its top roof with
     `MK_RoofRim`. Check the reference shows these; turn them off with `fill(..., edge=False)`,
     `save(edge=False)` or `building(..., rim=False)`.
   - **Zoom in.** Crop the reference on each portal, frieze, terrace edge and roof to pick the
     matching options.

## 3. Terrain (when a Skyrim area is given)

Export the area as `terrain.json` plus a 16-bit heightmap (LAND heights, water per cell, site
transform), then call `use_terrain()` in the layout. See `references/terrain.md` for the
format, the adaptations and the fit report.

## 4. Lay the place out

Write `<place>/layout.py` with the DSL in `tools/citylib.py`. Read its docstrings; the jungle
example uses every primitive.

```python
from citylib import *            # put, attach, fill, stairway, building, pavilion, gate, dais, use_terrain, save
# use_terrain("terrain.json", bbox=(x0, x1, y0, y1))   # first, when building on Skyrim terrain
fill(-5, 5, -3, 5, 1.5)          # terrace: cell rectangle, top level (cells); edge=False for stepped tiers
stairway(0, -5, -0.5, 2, 2, "N") # flight: bottom-edge centre, start level, segments, width, ascend dir
building(-3.5, 4, 2, 1, 1.5, doors=[("S", 0)], door_style="carved")   # walls, doorways (+ leaf + steps on sockets), roof
gate(-7, 20, style="corbel")     # town gate: "blocks" | "carved" | "corbel"
save()                           # terrace edges (parapets, posts, riprap), then platform blocks (buried ones dropped)
```

- `attach(parent_ref, "socket", piece)` places children (door leaves, door steps) on named
  sockets from `assets/kit/sockets.json`. Never hand-compute those offsets.
- `save()` names each platform block `MK_Platform_<exposed sides>` (T top, N E S W). Build the
  kit with `--layout` so exactly those culled variants exist (no faces or chips where blocks
  abut). With terrain it also writes `terrain_report.json`.
- Run it with `tools/` on `PYTHONPATH`, or let `build.py` do it:
  `python3 <place>/layout.py <place>/viewer/layout.json`.

## 5. Add new pieces (only those from the gap analysis)

Follow `references/piece_authoring.md`. It covers:
- blockout from measurements;
- materials and UVs;
- carved relief from the carved atlas;
- separate meshes on sockets;
- built-in wear;
- collision hulls;
- cull variants;
- budgets;
- clay and textured review.

In short: write `<place>/pieces_<place>.py` with `register()` calls (model:
`tools/pieces_core.py`), then

```bash
python3 tools/build_kit.py --out assets/kit --tex assets/textures \
    --pieces <place>/pieces_<place>.py --only MK_New1,MK_New2 --layout <place>/viewer/layout.json
python3 tools/catalog.py                              # regenerates references/kit_catalog.md
```

New pieces join the shared library.

## 6. Textures and kit (whole library, when anything shared changed)

```bash
python3 tools/textures_stone.py assets/textures [names...]   # masonry, paving, trim, accent, roofcap, wood, monolith, mortar, rubble (+_n, _h, joints.json)
python3 tools/textures_carved.py assets/textures     # carved relief atlas (doors, jambs, lintels, piers, tympana) + carved_atlas.json
python3 tools/textures_weather.py assets/textures    # weather_atlas, moss, moss_fringe
python3 tools/textures_plants.py assets/textures     # plants_atlas, bark
python3 tools/build_kit.py --out assets/kit --tex assets/textures --layout <layout.json>   # ~6 min for the whole kit
```

build_kit writes, for each piece:
- `<P>.glb/.gltf.json/.obj/.fbx`;
- `lod/<P>_LOD.*` and `col/<P>_COL.fbx`.

It also writes `kit_stats.json`, `collision.json`, `sockets.json`, `features.json` (crack and
chip positions for the moss layer) and `kit.blend`.

Stone maps are 2048 px per cell, and stone colours stay in a grey family. Height maps (`_h`)
drive real geometry:
- joints and fret are cut;
- emblems and carved panels are displaced;
- stone faces are re-triangulated evenly and pillowed from a blurred height map, while the
  normal map carries the grain.

## 7. Layers

**Weathering** (`references/weathering.md`). Write `<place>/weather_spec.json` with intent:
- a global level (0 pristine .. 1 abandoned);
- regions with falloff for how the place is used and exposed;
- per-piece and per-ref adjustments;
- soot sources;
- climate (wet and sun directions).

The tool makes non-repeating world-space decals (`WX_`) and real moss geometry (`MX_`) that
follows the stone's contours.

**Dressing** (`references/dressing.md`). Write `<place>/dressing_spec.json` by hand. Say in
`_doc` where the jungle presses in and what is kept clear, then place:
- drapes over ledges;
- climbs up shaded faces;
- wraps on columns;
- covers on neglected terraces;
- scatters at wall feet and on the ground;
- single plants at gates and focal points.

Ivy comes from a library grown once on kit templates (`PL_Ivy*`). Each op places instanced
refs that fit the spot: a curtain never hangs into the tier below, and a climber never passes a
wall top. Plants get no collision.

**Amounts are knobs, not hand edits.** Weathering: `gain.wear` and `gain.moss` in the spec, or
`build.py <place> --steps weather --wear 0.6 --moss 1.5` (0 none, 1 as authored, 2 double).
Plants: `amount` in the spec, or `--steps plants --amount all=1.2,drape=.5`. The viewer's
Plants slider previews thinner dressing live.

**Collision** comes last, after dressing. Read `collision_report.json`: mismatches > 0 mean a
gap (fall-through), a floating blocker or a missing hull. Fix the piece's hulls, rebuild and
re-run.

One command runs the whole place, in order:

```bash
python3 tools/build.py <place> [--steps layout,kit,weather,plants,collision,viewer]
```

It writes the layout, the missing cull variants, terrain export (if any), weathering, plants,
collision and the viewer, all into `<place>/viewer/`.

## 8. Review loop (every stage)

Serve `<place>/viewer/` (`python3 -m http.server 8765` inside it), then:
```bash
node tools/shoot.js <place>/renders/v                                  # 4 compass views
python3 tools/compare.py <reference.png> <place>/renders/v             # side by side -> v_compare.png
PORT=8765 node tools/shots.js <place>/renders/c1.png "cam=x,y,z&tgt=x,y,z"   # any close-up (cells)
```

Query flags:

| Flag | Effect |
|---|---|
| `wx=0` | hide weathering |
| `pl=0` | hide plants |
| `clay=1` | grey, no maps: judge the geometry alone |
| `col=1` | collision overlay |
| `kit=1` | kit catalogue |
| `walk=1` | first-person walk on the collision mesh |
| `hideui=1` | clean shots |

Software GL is slow with 2K maps (about 1.5 min per shot): batch shots, don't poll.

The viewer shows the city as soon as the kit is loaded, then adds weathering, plants and
collision behind it, with progress and any error in place of the loading text.

Timelapse of the place being built, one reference per frame (ground up, foundations before
walls before roofs, the camera orbiting; moss and plants grow in at the end). One page renders
every frame, about 1 s each in software GL:
```bash
PORT=8765 node tools/timelapse.js <place>/renders/tl 1280 720
ffmpeg -framerate 30 -i <place>/renders/tl/f%05d.jpg -c:v libx264 -pix_fmt yuv420p -crf 20 <place>/renders/timelapse.mp4
```

Open every image:
1. **Massing first.** Compare the massing in the 4 views.
2. **Close-ups.** Walk the close-ups a player would see: a wall at arm's length, paving at the
   feet, a stair, a doorway and its carved leaf, a gate, a corner, a plant against stone, and
   (with terrain) every foundation edge and stair foot.
3. **Check against real stonework and good game references.** Look for:
   - blocks pillowed and worn at the arrises, with clean shading (no X or wedge facets: check
     `clay=1`);
   - dark recessed joints;
   - cracks confined to single blocks;
   - carving that reads as relief;
   - wear concentrated where water runs and lies;
   - moss in joints, corners and on ledges, following the surface;
   - nothing tiling visibly.

Fix the problem, rebuild only what changed (`--only`, `--steps`), and shoot again.

To share the viewer as a hosted page, make a slim copy first:
`python3 tools/publish_copy.py <place>/viewer <out>`. It keeps only the pieces the layout uses
plus the plant library, resizes maps to 1024 px JPEG (PNG where alpha), and leaves out the
weathering decals unless `--decals` is given. Its meshes stay `.gltf.json` (`--glb` converts
them where `.glb` can be served).

## 9. Export to Skyrim

See `references/skyrim_export.md`:
- DDS conversion (`tools/make_dds.py`);
- FBX → NIF (Blender + PyNifly, or Outfit Studio) with BSLightingShader texture sets;
- collision hulls → bhkConvexVerticesShape;
- `_LOD` meshes for DynDOLOD;
- doors as separate DOOR or STAT records;
- weathering and moss clusters as unique statics;
- library plants and ivy as shared STATs;
- `assemble.py` writing `placements.csv` in world units, with CK rotation, kit + plants +
  clusters.

Budgets (full-detail mesh per piece):

| Piece | Tris |
|---|---|
| wall bay | 15–20k |
| doorway frame | 18–27k |
| stair flight | ~35k |
| culled platform variants | 10–30k |
| carved door leaf | ~14k |
| parapet, post, roof rim, riprap strip | 3.5–5k |
| town gate | ~55k |
| plants | 0.02–0.6k per instance |
| ivy library pieces | 1–45k per instance |

Distant LOD uses the `_LOD` meshes. Each material a piece uses is one draw call per ref, so a
new piece uses the kit's shared materials, as few as it needs.

## Files

| Path | What |
|---|---|
| `tools/kitlib.py` | piece builder (boxes, prisms, carved panels, hulls) and finishing pipeline (union, chips, setbacks, cracks, joints, fret, carving, relief, re-triangulation and pillowing, culling, normals), exporters |
| `tools/pieces_core.py` | the core pieces (`register` calls): the model for new pieces |
| `tools/build_kit.py` | builds pieces (+ cull variants) and all kit metadata |
| `tools/textures_stone.py`, `textures_carved.py`, `textures_weather.py`, `textures_plants.py` | procedural texture generators (tileable stone, carved relief atlas, weathering atlas, plant atlas) |
| `tools/citylib.py` | layout DSL (+ terrain fitting) |
| `tools/terrain.py`, `tools/terrain_export.py` | Skyrim terrain spec, queries, export to the local frame |
| `tools/weathering.py`, `tools/jointmap.py` | weathering + moss layer |
| `tools/plants.py` | plant library, ivy library (templates) and grower, dressing ops |
| `tools/collision.py` | scene collision assembly and fit check |
| `tools/scenekit.py` | shared scene loading, ray queries, compact glTF writer |
| `tools/build.py` | one-command place build into a viewer folder |
| `tools/shots.js`, `tools/shoot.js`, `tools/compare.py` | review renders |
| `tools/timelapse.js` | build-up timelapse frames (one reference per frame) |
| `tools/publish_copy.py` | slim, shareable copy of a place viewer |
| `tools/assemble.py`, `tools/make_dds.py`, `tools/catalog.py` | Blender scene + world placements, DDS, catalogue |
| `viewer/index.html` | three.js viewer template |
| `references/` | kit catalogue, piece authoring, terrain, weathering, dressing, Skyrim export |
| `examples/jungle_city/`, `examples/terrain_test/` | worked places (flat ground; Skyrim terrain) |
