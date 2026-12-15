---
name: temple-city-kit
description: Build a Skyrim-ready place (buildings, platforms, terrain masses; no interiors) from a 4-view reference image of a Mesoamerican-style stone city, ruin or temple complex. Reuses a modular stone kit, adds only the new pieces the place needs, then layers natural weathering, moss and hand-placed plant dressing, verifies collision, and exports meshes, textures and a placement list for the Creation Kit, with a browser viewer for review. Use for "build this place / city / temple from this image for Skyrim" and for extending the kit.
---

# Temple City Kit

From one 4-view image (the same place seen from S, E, N, W) to a to-scale Skyrim place made of
a **small modular kit** placed by reference, with three layers on top that never alter the kit:
**weathering** (wear, discolouration, moss geometry), **dressing** (ivy, ferns, palms...) and
**collision** (per-piece convex hulls, verified over the whole scene).

Everything is free tooling: Blender as a Python module (`bpy`), numpy/scipy/PIL/trimesh,
three.js for the viewer, Playwright (Chromium, software GL) for screenshots.

## 0. Ground rules

- **Units**: 1 Blender unit = 1 Skyrim unit (1.43 cm). Grid cell `C` = 256 u (3.66 m), half `H` = 128.
  A player is ~128 u tall; doors are ~150-170 u. Z up, +Y north, +X east. Rotation is degrees
  CCW about Z (viewer, Blender, `layout.json`). The Creation Kit's Z rotation is clockwise:
  `ck_rot = (360 - r) % 360` (see `references/skyrim_export.md`).
- **Piece origin** = bottom centre of its cell. Walls: outer face on local y = 0 facing -Y
  (wall rotations S 0, N 180, W -90, E 90). Stairs ascend +Y (N 0, W 90, S 180, E -90).
- **Fewest pieces**: reuse first (scale, rotation, sinking blocks into each other, sockets),
  add a piece only when no combination of existing ones reads right at game distance AND close up.
- **Never change a kit piece to fit one place.** Places differ in layout and layers, not in pieces.
  A genuinely new form becomes a new piece, authored to the same standard (section 4).
- **Look at everything you make.** Each step ends with renders you open and compare against the
  reference at the matching zoom. Work coarse -> fine: silhouette/massing first, then storey
  heights and openings, then mouldings and trim, then masonry, chips, cracks, then the layers.
- Budgets are those of good Skyrim SE architecture mods (section 8). Watch draw calls (materials
  x refs) and alpha overdraw more than raw triangles.

## 1. Set up

```bash
pip install bpy==5.* trimesh scipy pillow numpy      # Python 3.11+ (bpy wheel matches it)
cd <skill>/viewer && python3 -m http.server 8765 &   # serve a place's viewer folder (step 7)
```
`tools/` holds everything; `assets/kit` (built meshes) and `assets/textures` (all maps) are the
shared library; `examples/jungle_city/` is a complete worked place (layout + specs).

## 2. Read the reference

1. Split the image into its four views; name them by the compass direction the camera faces from.
   Note the reference grid layout for `compare.py --grid` (default "South,East;North,West").
2. **Measure with people.** Find figures (or doors, steps) in each view; one person ~ 128 u.
   Derive storey height, step rise, tier height, wall thickness, plaza size **in cells**. Snap to
   the grid: heights to 1/4 or 3/8 cell multiples, plans to 1/2 cells. Write the numbers down.
3. Build a **massing table**: every distinct mass (terrace, pyramid tier, building, stair, gate,
   dais...) with footprint, top level, and which views show it. Cross-check each mass in at least
   two views; opposite views mirror left/right.
4. **Gap analysis** against `references/kit_catalog.md`: for each mass, which existing pieces
   build it and how (scale, rotation, sinking, stacking, sockets). List only the forms that cannot
   be made -> these are the new pieces. Typical reuse tricks: MK_Platform makes any terrace,
   tier, plinth and (at 0.375 scale) gate posts and lintels; MK_RingTier nested at three scales is a
   stepped round dais; storeys are stacked walls; colonnades are columns on grid points.

## 3. Lay the place out

Write `<place>/layout.py` with the DSL in `tools/citylib.py` (read its docstrings; the jungle
example uses every primitive):

```python
from citylib import *            # put, attach, fill, stairway, building, pavilion, gate, dais, save
fill(-5, 5, -3, 5, 1.5)          # platform mass: cell rectangle, top level (cells)
stairway(0, -5, -0.5, 2, 2, "N") # flight: bottom-edge centre, start level, segments, width, ascend dir
building(-3.5, 4, 2, 1, 1.5, doors=[("S", 0)])   # walls, door bays (+ door leaf + steps by socket), roof
save()                           # emits platform blocks (buried ones dropped, buried faces culled)
```

- `attach(parent_ref, "socket")` places child pieces (door leaves, door steps) on named sockets
  from `assets/kit/sockets.json`: never hand-compute those offsets.
- `save()` names each platform block `MK_Platform_<exposed sides>` (T top, N E S W). Build the
  kit with `--layout` so exactly those culled variants exist (no faces or chips where blocks abut).
- Run it: `python3 <place>/layout.py <place>/viewer/layout.json`.

## 4. Add new pieces (only those from the gap analysis)

Follow `references/piece_authoring.md` - the full method and quality bar used for the core
pieces: blockout from measurements, materials and UVs, joints/fret/relief, chips and cracks,
weather parameters, sockets, collision hulls, LOD, budgets, review renders. In short:
write `<place>/pieces_<place>.py` with `register()` calls (see `tools/pieces_core.py`), then

```bash
python3 tools/build_kit.py --out assets/kit --tex assets/textures \
    --pieces <place>/pieces_<place>.py --only MK_New1,MK_New2 --layout <place>/viewer/layout.json
```
New pieces go into the shared library (`assets/kit`) and `references/kit_catalog.md`
(regenerate with `python3 tools/catalog.py`). A new material needs a texture generator in
`tools/textures_stone.py` (and `kitlib.MATNAMES/TEXFILES`, viewer material list).

## 5. Build textures and kit (whole library, when anything shared changed)

```bash
python3 tools/textures_stone.py assets/textures      # stone, mortar, trim, accent, wood, monolith + _n + _h + joints.json
python3 tools/textures_weather.py assets/textures    # weather_atlas, moss, moss_fringe
python3 tools/textures_plants.py assets/textures     # plants_atlas, bark
python3 tools/build_kit.py --out assets/kit --tex assets/textures --layout <layout.json>
```
build_kit writes per piece: `<P>.glb/.gltf.json/.obj/.fbx`, `lod/<P>_LOD.*`, `col/<P>_COL.fbx`,
plus `kit_stats.json`, `collision.json`, `sockets.json`, `features.json` (crack/chip positions
for the moss layer), `kit.blend`. Stone maps are 2048 px per cell (8 px/u); height maps (`_h`)
drive real geometry: stone faces are displaced, joints and fret are cut, emblems carved.

## 6. Layers

**Weathering** - write `<place>/weather_spec.json` (see `references/weathering.md`): a global
level (0 pristine .. 1 abandoned), regions (boxes with falloff) for how the place is used and
exposed, per-piece and per-ref adjustments, soot sources, climate (wet and sun directions).
```bash
python3 tools/weathering.py --kit assets/kit --tex assets/textures --layout <layout.json> \
    --spec <place>/weather_spec.json --out <place>/viewer/weather
```

**Dressing** - write `<place>/dressing_spec.json` (see `references/dressing.md`) by hand, with
intent: say in `_doc` where the jungle presses in and what is kept clear, then place drapes over
ledges, climbs up shaded faces, wraps on columns, covers on neglected terraces, scatters at wall
feet and on ground, and single plants at gates and focal points.
```bash
python3 tools/plants.py --kit assets/kit --tex assets/textures --layout <layout.json> \
    --spec <place>/dressing_spec.json --out <place>/viewer/plants
```

**Collision** - last, after dressing. Plants, moss and decals have none.
```bash
python3 tools/collision.py --kit assets/kit --layout <layout.json> --out <place>/viewer/collision
```
Read `collision_report.json`: mismatches > 0 mean a gap (fall-through), a floating blocker or a
missing hull - fix the piece's `col_*` hulls, rebuild, re-run.

## 7. Review loop (every stage)

`python3 tools/build.py <place>` assembles `<place>/viewer/` (viewer template, kit, textures,
layout, layers) - or copy `viewer/index.html` and link `kit`, `textures` yourself. Serve that folder
on port 8765, then:
```bash
node tools/shoot.js <place>/renders/v                     # 4 compass views
python3 tools/compare.py <reference.png> <place>/renders/v  # side by side -> v_compare.png
node tools/shots.js <place>/renders/c1.png "cam=x,y,z&tgt=x,y,z"   # any close-up (cells)
```
Query flags: `wx=0` hide weathering, `pl=0` hide plants, `col=1` collision overlay, `kit=1` kit
catalogue, `walk=1` first-person walk on the collision mesh. Software GL is slow with 2K maps
(~1-2 min per shot): batch shots, don't poll.

Open every image. Compare massing in the 4 views first; then walk the close-ups a player would
see: wall at arm's length, paving at the feet, a stair, a doorway, a corner, a plant against
stone. Check against real stonework and good game references: blocks pillowed and worn at the
arrises, dark recessed joints, cracks confined to single blocks, wear concentrated where water
runs and lies, moss in joints/corners/ledges following the surface, nothing tiling visibly.
Fix, rebuild only what changed (`--only`), re-shoot.

## 8. Export to Skyrim

See `references/skyrim_export.md`: FBX/OBJ -> NIF (Outfit Studio or PyNifly), BSLightingShader
texture sets, DDS conversion (`tools/make_dds.py`), collision hulls into bhkConvexVerticesShape,
LOD, statics and placement from `assemble.py`'s `placements.csv` (CK rotation is clockwise),
weathering/ivy clusters as unique statics, plants as STAT references.

Budgets (full-detail mesh, per piece): wall/stair bays 10-20k tris, big hero pieces up to ~35k,
culled platform variants 10-30k, door leaf ~10k, plants 0.3-3k per instance; distant LOD via the
`_LOD` meshes. Up to 8 materials per piece = 8 draw calls per ref: keep materials shared.

## Files

| Path | What |
|---|---|
| `tools/kitlib.py` | piece builder, finishing pipeline (union, chips, cracks, joints, fret, relief, pillowing, cull), exporters |
| `tools/pieces_core.py` | the core pieces (register calls) - the model for new pieces |
| `tools/build_kit.py` | builds pieces (+ cull variants) and all kit metadata |
| `tools/textures_*.py` | procedural, tileable texture generators |
| `tools/citylib.py` | layout DSL |
| `tools/weathering.py`, `tools/jointmap.py` | weathering + moss layer |
| `tools/plants.py` | plant library + ivy grower + dressing ops |
| `tools/collision.py` | scene collision assembly and fit check |
| `tools/scenekit.py` | shared scene loading, ray queries, compact glTF writer |
| `tools/build.py` | one-command place build into a viewer folder |
| `tools/shots.js`, `tools/shoot.js`, `tools/compare.py` | review renders |
| `tools/assemble.py`, `tools/make_dds.py`, `tools/catalog.py` | Blender scene + CK placements, DDS, catalogue |
| `viewer/index.html` | three.js viewer template |
| `references/` | kit catalogue, piece authoring, weathering, dressing, Skyrim export |
| `examples/jungle_city/` | complete worked place |
