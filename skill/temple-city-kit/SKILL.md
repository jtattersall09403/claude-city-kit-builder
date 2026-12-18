---
name: temple-city-kit
description: Build a Skyrim-ready place (buildings, platforms, terrain masses; no interiors, no water) from any reference image of a Mesoamerican-style stone city, ruin or temple complex, optionally fitted onto a given area of Skyrim terrain. Reuses a modular stone kit (terraces, stairs, walls, carved doorways and stone doors, town gates, parapets, riprap, roofs, daises), decides which new pieces the place really needs and authors only those to the same standard, then adds natural weathering, moss, hand-placed instanced plant dressing, exterior light points and verified collision, and exports meshes, textures and world placements for the Creation Kit, with a browser viewer and timelapse for review. Use for "build this place / city / temple from this image for Skyrim" and for extending the kit.
---

# Temple City Kit

This skill does two jobs.

- **Part A: build a place.** Start from a reference image of a place in this culture (ideally
  four views, S/E/N/W; one view or a few photos work too). End with a to-scale, weathered,
  dressed, lit, collidable place, ready for the Creation Kit.
- **Part B: grow the kit.** Decide whether the place needs pieces the kit lacks. If it does,
  design and build the **fewest** new pieces, at the same quality as the rest.

The place is a **small modular kit placed by reference**. Four layers sit on top, and none of
them alters a kit piece:
1. **weathering**: wear, discolouration and moss geometry;
2. **dressing**: instanced ivy, ferns, palms and so on;
3. **light points**: where fixtures go, by kind, for the project's own Skyrim lights;
4. **collision**: per-piece convex hulls, verified over the whole scene.

All tooling is free:
- Blender as a Python module (`bpy`);
- numpy, scipy, PIL and trimesh;
- three.js for the viewer;
- Playwright (Chromium, software GL) and ffmpeg for renders.

## 0. Ground rules

- **Units.**
  - 1 Blender unit = 1 Skyrim unit (1.43 cm).
  - A grid cell `C` = 256 u (3.66 m); half a cell `H` = 128.
  - A player is ~128 u tall; doors are ~156 u.
- **Axes and rotation.**
  - Z is up, +Y north, +X east.
  - Rotation is degrees CCW about Z (viewer, Blender, `layout.json`).
  - The Creation Kit's Z rotation is clockwise: `ck_rot = (360 - r) % 360`.
- **Piece origin** = bottom centre of its cell.
  - Walls, parapets and rims: outer face on local y = 0, facing -Y (S 0, N 180, W -90, E 90).
  - Stairs ascend +Y (N 0, W 90, S 180, E -90).
- **Reuse before you add.** Layout options, scale, rotation, sinking blocks into each other,
  sockets and style options come first. A new piece is the last rung of the ladder in B1.
- **Never change a kit piece to fit one place.** Places differ in layout and layers, not in
  pieces. A genuinely new form becomes a new piece.
- **The terrain is the truth.** When a Skyrim area is given, never edit it: the layout fits it.
- **Amounts are knobs, not hand edits.** Weathering, moss and plant density are scaled by
  parameters (A6), never by re-placing things by hand.
- **Look at everything you make.** Every step ends with renders that you open and compare with
  the reference at the matching zoom. Work coarse to fine:
  1. silhouette and massing;
  2. storey heights and openings;
  3. edges, mouldings, trim and carving;
  4. masonry, chips and cracks;
  5. the layers.
- **Sculpt to review, game mesh to ship.** Each piece is sculpted in full geometry for review;
  the game gets a few-thousand-triangle mesh made from it (A9), as Skyrim's own architecture
  is made.
- **Budgets** follow comparable Skyrim SE pieces (§B5). The target is a T4-class GPU running a
  heavy mod list with Community Shaders. Draw calls and alpha overdraw matter more than raw
  triangles: export merges each area's pieces into one NIF (A9), and plants are always
  instanced.

## 1. Set up

```bash
pip install bpy==5.* trimesh scipy pillow numpy      # Python 3.11+ (the bpy wheel matches it)
```

- `tools/` holds everything.
- `assets/kit` (built meshes) and `assets/textures` (all maps) are the shared library.
- `examples/jungle_city/` is a complete worked place: `layout.py`, `weather_spec.json` and
  `dressing_spec.json`.
- `examples/terrain_test/` is the same place fitted onto Skyrim-format terrain.

A place is a folder `<place>/` holding:
- `layout.py`;
- `weather_spec.json`;
- `dressing_spec.json`;
- optionally `terrain.json` with its heightmap, and `pieces_<place>.py` for new pieces.

Everything built goes into `<place>/viewer/`.

---

# Part A: build a place from a reference

## A1. Read the reference

1. **Split the views.** Split the image into its views and name each by the compass direction
   the camera looks from. Note the grid layout for `compare.py --grid` (default
   `"South,East;North,West"`). With fewer views, mark which sides are unseen; they are filled in
   the same style.
2. **Measure with people.** Find figures, doors or steps in each view; one person ≈ 128 u.
   - Derive in **cells**: storey height, step rise, tier height, wall thickness and plaza size.
   - Snap heights to 1/4 or 3/8 cell multiples and plans to 1/2 cells.
   - Write the numbers down.
3. **Massing table.** List every distinct mass: terrace, pyramid tier, building, pavilion,
   stair, gate, dais and so on. For each, give its footprint, top level and the views that show
   it. Cross-check each mass in at least two views; opposite views mirror left and right.
4. **Zoom in.** Crop the reference on each portal, frieze, terrace edge, roof edge, stair head
   and wall foot. These crops pick the style options and drive the close-up comparisons later.
   Keep them in `<place>/renders/ref_*.png`.

## A2. Map every mass to the kit

Read `references/kit_catalog.md`: sizes, tris, sockets and the use of every piece. Then fill
in a **mapping table** with one row per mass or detail: what builds it, and how.

| Reference shows | Built with |
|---|---|
| terraces, pyramid tiers, plinths, plaza | `fill()` → `MK_Platform` blocks, culled per exposed side; `edge=False` on stepped tiers whose ledges are open |
| stepped round dais | `dais()` → `MK_RingTier` nested at three scales |
| stair flights with balustrades | `stairway()` → `MK_Stair` + `MK_StairCheek`, supports filled below |
| buildings, houses, temples on top | `building()` → `MK_Wall` storeys, `MK_Roof`, roof rim, a plinth |
| doorways | `doors=[...]` with `door_style`: `""` (`MK_WallDoor`, plain monolith jambs), `"carved"` (glyph jambs, mask boss), `"corbel"` (stepped vault, carved tympanum). All share one opening and the same sockets. |
| door leaves | `leaf=` on the `door` socket: `MK_DoorStone` (carved slab with Argonian figures, the default) or `MK_Door` (planks) |
| entrance steps | `MK_DoorSteps` on the `steps` socket, plus a landing block on terrain |
| open halls, colonnades | `pavilion()` → `MK_Column` on grid points under `MK_Roof`; `open_sides` in `building()` |
| town gates | `gate(style=...)`: `"carved"` (warden piers, mask lintel), `"corbel"` (corbel arch), `"blocks"` (a trilithon of 3/8-scale `MK_Platform`) |
| low walls along terrace edges | automatic in `save()`: `MK_Parapet` runs, `MK_ParapetPost` at corners, run ends and stair heads, open at stair heads and buildings |
| raised kerbs round flat roofs | automatic in `building()`: `MK_RoofRim` on the top roof's edge cells (`rim=False` to omit) |
| boulders at the foot of terrace walls | automatic in `save()`: `MK_Riprap_A/B` where a terrace wall meets open ground |
| anything else | one-off placements with `put(piece, x, y, z, r, s)`, e.g. a 3/8-scale platform as a stela base |

Any row you cannot fill is a **candidate new piece**. Take it to Part B before laying out. Most
places need none.

## A3. Terrain (when a Skyrim area is given)

Export the area as `terrain.json` plus a 16-bit heightmap: LAND heights, water per cell and the
site transform. Call `use_terrain()` first in the layout.

The layout then fits the ground:
- platform columns run down to the lowest ground;
- buildings stand on plinths;
- stairs gain or lose flights;
- door steps get landings.

`terrain_report.json` says how well it fits. Aim for 0 warnings, 0 pieces in water, and
foundations no deeper than about 2 cells. See `references/terrain.md`.

## A4. Lay the place out

Write `<place>/layout.py` with the DSL in `tools/citylib.py`. Read its docstrings; the jungle
example uses every primitive.

```python
from citylib import *
# use_terrain("terrain.json", bbox=(x0, x1, y0, y1))   # first, when building on Skyrim terrain
fill(-5, 5, -3, 5, 1.5)          # terrace: cell rectangle, top level (cells); edge=False: no parapets/riprap from it
stairway(0, -5, -0.5, 2, 2, "N") # flight: bottom-edge centre, start level, segments, width (cells), ascend dir
building(-3.5, 4, 2, 1, 1.5, doors=[("S", 0)], door_style="carved")   # walls, doorways (+ leaf + steps), roof, rim
pavilion(2, 3, 2, 2, 1.5)        # open hall: columns + roof
gate(-7, 20, style="corbel")     # town gate
dais(0, 0, 1.5)                  # stepped round dais
# lights(doors="one", posts=4)   # optional: change the light rules (A6)
save()                           # edges, platform blocks, light points -> layout.json, lights.json (+ terrain_report.json)
```

- `attach(parent_ref, "socket", piece)` places children (door leaves, door steps) on named
  sockets from `assets/kit/sockets.json`. Never hand-compute those offsets.
- `save()` names each platform block `MK_Platform_<exposed sides>` (T top, N E S W). The kit
  step builds exactly the culled variants the layout uses, so there are no faces or chips where
  blocks abut.
- Lay out in passes, rendering the massing after each: terraces and stairs, then buildings,
  then gates and details. Compare with the reference (A7) before adding any layer.

## A5. Build

One command builds the place, in order:

```bash
python3 tools/build.py <place> [--steps layout,kit,weather,plants,collision,viewer]
```

| Step | Writes into `<place>/viewer/` |
|---|---|
| layout | `layout.json` and `lights.json`; `terrain_report.json` and the terrain mesh when on terrain |
| kit | Any new pieces and missing cull variants, into the shared `assets/kit`, and their game meshes (A9). Textures are generated first if `assets/textures` is empty. |
| weather | `weather/` |
| plants | `plants/` |
| collision | `collision/` and `collision_report.json` |
| viewer | `index.html` plus links to the kit and textures |

Rebuild only what changed: `--steps weather`, `--steps plants,collision`, and so on.

## A6. The layers, in this order

1. **Weathering** (`references/weathering.md`). Write `<place>/weather_spec.json` as intent:
   - a global level, from 0 (pristine) to 1 (abandoned);
   - regions with falloff, for how the place is used and exposed;
   - per-piece and per-ref adjustments;
   - soot sources;
   - climate: wet and sun directions.

   The tool makes non-repeating world-space decals (`WX_`), light to heavy, and real moss
   geometry (`MX_`) that follows the stone's contours, joints and ledges.
2. **Dressing** (`references/dressing.md`). Write `<place>/dressing_spec.json` by hand. First
   say in `_doc` where the jungle presses in and what is kept clear. Then place:
   - drapes over ledges;
   - climbs up shaded faces;
   - wraps on columns;
   - covers on neglected terraces;
   - ferns and tufts rooted in the masonry (terrace tops, roofs, riprap);
   - single plants at gates and focal points, standing on built pieces.

   This layer dresses the **buildings** only. Ground cover (grass, undergrowth, trees on the
   terrain) belongs to the mod's own landscape tools: `scatter` and `place` drop anything that
   would stand on the terrain (spec `"ground_plants": 1` turns that off).

   Ivy comes from a library grown once on kit templates (`PL_Ivy*`). Each op places instanced
   refs that fit the spot: a curtain never hangs into the tier below, and a climber never
   passes a wall top. Ivy is built the Skyrim way: thin stems, leaves on alpha-tested sprig
   cards (one card = a cluster of ~25 leaves) and hanging strands as ribbons of strand cards,
   so a piece is 0.2–6k triangles. Plants have no collision.
3. **Light points** (`references/lighting.md`). The layout step already wrote `lights.json`
   from the pieces' light sockets and the rules in `lights()`:
   - sconces beside doorways and on gate piers;
   - fire bowls on stair-head posts and spaced posts;
   - hanging lamps in halls;
   - standing braziers round daises.

   Only gate sconces and dais braziers cast shadows. Change the rules, or add single points
   with `light()`, in `layout.py`. The project fills `lights_map.json` once, mapping each kind
   to its own fixture and LIGH record, and `assemble.py` places them.
4. **Collision**, last, after dressing. `collision.py` assembles every piece's hulls and
   walk-tests the scene. Read `collision_report.json`: mismatches > 0 mean a gap
   (fall-through), a floating blocker or a missing hull. Fix the piece's hulls, rebuild the
   piece and re-run until it reads 0.

**Amounts: from bare to fully overgrown.** Moss and plants are built past the authored look,
so one build covers the whole range and the amount is chosen afterwards:

| Amount | Moss | Plants |
|---|---|---|
| 0 | bare stone | no plants |
| authored (35% moss, 30% plants by default) | the spec's patches | the spec's ops |
| 100% | every surface moss-covered | completely overgrown |

- **Moss.** `weathering.py` rolls each geometry-moss patch at the authored chance and at
  `moss_over` (2.5) times it. Authored patches go to `MX_` files and the extras to `MXo_`.
  Above the authored amount, the extras grow in, and a directional moss layer spreads over
  tops, ledges and shaded faces until it covers everything at 100%. In the game that layer is
  the STAT's directional material (MATO): moss projected on upward faces, its amount matching
  the slider.
- **Plants.** `plants.py` runs an overgrowth pass after the authored ops. It puts covers on
  every terrace top and roof (dense, with ferns and shrubs in them), drapes on every exposed
  ledge, climbers up every wall and terrace face, wraps on columns, and ferns and tufts
  rooted on built pieces, ranked wettest and most hidden first. Nothing goes on the terrain.
  On jungle_city: ~230 authored refs (0.2M triangles) and ~7.7k at 100% (~10M triangles,
  of which only what is in view and in loaded cells is drawn). Each ref carries a rank `k`: authored refs below the authored amount, overgrowth
  above it. A plant shows when `k` is below the amount.
- **Knobs.** In the spec: `"overgrow": {"on": 1, "authored_at": .3, "cover_density": 14,
  "top_scatter": 5, ...}` for plants (`--overgrow 0` turns it off), and `"moss_over"` / `"moss_authored_at"` for moss.
  `gain` (weathering) and `amount` (plants) still scale the authored layer itself: 0 none,
  1 as authored, 2 double. Rebuild one layer with `build.py <place> --steps weather --moss 1.5`
  or `--steps plants --amount all=1.2,drape=.5`.
- **Lights** change with the `lights()` arguments.

The viewer's **Weathering**, **Moss** and **Plants** sliders set the amounts live. They start
at the authored amounts and add or remove whole patches (a stain, a moss cushion with its
fringe, a plant), never single triangles. Weathering goes to 150%, darkening the stains.
`wear=`, `moss=` and `plants=` (percent) set them from the URL, for shots. Export the chosen
amounts with `assemble.py ... --plants=0.6 --moss=0.5`.

## A7. Review loop (every stage)

Serve `<place>/viewer/` (`python3 -m http.server 8765` inside it), then:

```bash
node tools/shoot.js <place>/renders/v                                  # 4 compass views
python3 tools/compare.py <reference.png> <place>/renders/v             # side by side -> v_compare.png
PORT=8765 node tools/shots.js <place>/renders/c1.png "cam=x,y,z&tgt=x,y,z"   # any close-up (cells)
```

Query flags:

| Flag | Effect |
|---|---|
| `view=South` | start view (South, East, North, West) |
| `cam=x,y,z&tgt=x,y,z` | camera and target in cells |
| `wx=0` | hide weathering |
| `pl=0` | hide plants |
| `lit=0` | hide light points |
| `wear=60&moss=40&plants=80` | amount sliders, in percent |
| `clay=1` | grey, no maps: judge the geometry alone |
| `sculpt=1` | the full-detail review sculpts in place of the game meshes |
| `col=1` | collision overlay |
| `kit=1` | kit catalogue |
| `walk=1` | first-person walk on the collision mesh |
| `grid=1`, `man=1` | grid and a 128 u figure for scale |
| `hideui=1` | clean shots |

The viewer shows what the game will: each piece as its game mesh with its vertex-colour shading,
and the layers built on those meshes. `sculpt=1` swaps in the review sculpts. The city appears
as soon as the kit has loaded; weathering, plants, collision and lights follow behind it, with
progress and any error in place of the loading text.
Software GL is slow with 2K maps (about 1.5 min per shot), so batch shots rather than poll.

Open every image:
1. **Massing.** Compare the 4 views with the reference: silhouettes, tier counts, stair
   positions, building heights.
2. **Details against the crops.** For each `ref_*.png` crop from A1, shoot the same spot at the
   same zoom. Check:
   - parapets, posts and openings at stair heads;
   - roof rims;
   - riprap at wall feet;
   - doorway style and leaf;
   - gate style.
3. **Close-ups a player sees.** Shoot:
   - a wall at arm's length;
   - paving at the feet;
   - a stair;
   - a doorway and its carved leaf;
   - a gate;
   - a corner;
   - a plant against stone;
   - a lit doorway;
   - with terrain, every foundation edge and stair foot.
4. **Quality bar.** Compare with real stonework and good game references:
   - blocks pillowed and worn at the arrises, with clean shading (no X or wedge facets; check
     `clay=1`);
   - dark recessed joints;
   - cracks confined to single blocks;
   - carving that reads as relief;
   - wear where water runs and lies;
   - moss in joints, corners and on ledges, following the surface;
   - nothing tiling visibly;
   - no light point floating or buried.

Fix the problem, rebuild only what changed, and shoot again. A problem in a piece is a Part B
problem: fix the piece for every place, never patch it in one.

## A8. Share and show

- **Hosted viewer.** Make a slim copy first, then publish that folder:
  ```bash
  python3 tools/publish_copy.py <place>/viewer <out>
  ```
  It keeps only:
  - the pieces the layout uses, as their game meshes (`--sculpts` adds the sculpts, for
    `sculpt=1`), plus the plant library;
  - maps at 2048 px JPEG (PNG where there is alpha), the 4K atlases halved;
  - meshes as `.gltf.json` (`--glb` converts them, where `.glb` can be served);
  - `lights.json`.

  The page finds each map as `.png` or `.jpg`, so the same `index.html` serves the full build
  and the slim copy. Copying a newer page over a published one is safe.

  Weathering decals are left out unless `--decals` is given. Hosts with per-call limits take
  the files in batches.
- **Timelapse** of the place being built, one reference per frame: ground up, foundations
  before walls before roofs, the camera orbiting. Moss, light points and plants grow in at the
  end.
  ```bash
  PORT=8765 node tools/timelapse.js <place>/renders/tl 1280 720
  ffmpeg -framerate 30 -i <place>/renders/tl/f%05d.jpg -c:v libx264 -pix_fmt yuv420p -crf 20 <place>/renders/timelapse.mp4
  ```
  One page renders every frame, about 1–3 s each in software GL, so a 1500-ref city takes
  most of an hour. Run it in the background.

## A9. Export to Skyrim

The sculpts are what you review. The game ships lighter meshes made from them, the way Skyrim's
own architecture is made: a few thousand triangles per piece, finer detail in the shared tiling
textures, contact shadow in vertex colours.

```bash
python3 tools/make_dds.py assets/textures <Data>/textures/<mod> --prefix <mod>_
python3 tools/make_game.py assets/kit        # game meshes (build.py's kit step already runs it)
python3 tools/make_nif.py --kit assets/kit --prefix <mod>_ --tex-dir "textures\\<mod>\\"
python3 tools/merge_place.py assets/kit <place>/viewer/layout.json <place>/export --prefix <mod>_ --tex-dir "textures\\<mod>\\"
```

`make_nif.py` writes one NIF per piece. `merge_place.py` combines each 1024 × 1024 area of the
place into one NIF with one shape per material: Skyrim draws every shape of every ref
separately, and this takes the jungle city from 3,435 kit draw calls to 208.

`references/skyrim_export.md` covers:
- the DDS formats;
- how the game mesh is made from the block-out and the sculpt;
- the NIF layout: one shape per material, vertex colours, collision hulls as
  bhkConvexVerticesShape;
- the merge into area clusters, with their LOD twins;
- `_LOD` meshes for DynDOLOD;
- doors as separate DOOR or STAT records;
- weathering and moss clusters as unique statics;
- library plants and ivy as shared STATs;
- the measured performance of a whole city.

Finally, place it (after the merge, into the same folder):

```bash
python3 tools/assemble.py assets/kit <place>/viewer/layout.json <place>/export [--plants=0.3] [--moss=0.35]
```

This writes `placements.csv` at the chosen amounts (default: the authored ones):
- merged kit clusters, doors, plant, layer-cluster and light rows;
- world units;
- the CK rotation.

---

# Part B: grow the kit with the fewest new pieces

## B1. Decide: is a new piece needed?

Take each candidate from A2 down this ladder, and stop at the first rung that reads right
**both at game distance (10–30 m) and at arm's length**:

1. **Layout.** A different arrangement of existing pieces: tiers stepped back, blocks sunk
   into each other, a platform as a plinth, stela base or bench.
2. **Transform.** Scale (uniform, so the masonry scale stays plausible: 3/8 for gate posts, the
   ring tiers at 1, .75, .5625), rotation, or sinking below ground or another block.
3. **Existing options and sockets.** A door style, a gate style, a leaf, the door steps.
4. **A new option of an existing piece.** The same envelope, opening and sockets, with a
   different face: the doorway and gate options were made this way. It swaps in everywhere the
   original fits and needs no layout code.
5. **A new piece.** Only when the form itself is new: a new silhouette, a new function, or a
   new element that repeats along edges.

Test before deciding. Build a stand-in from rungs 1–4 in a scratch layout, then shoot it next
to the reference crop at both distances. A stand-in fails when:
- its silhouette or proportions are wrong (a scaled block has scaled cornices and joints);
- its scale breaks: masonry courses, steps or doors are visibly the wrong size;
- it costs far more than the budget for that role;
- it puts geometry where a player walks.

**Example.** Terrace-edge walls could be stacked 3/8-scale platform blocks. But at that scale
their cornice and courses shrink to toy size, and each block costs ~42k tris. A dedicated
256-long parapet costs ~7k and reads correctly, so it became a new piece. Riprap, roof rims
and posts followed the same test.

## B2. Design the smallest set

- **One piece per form family.** Make variety with options (B1 rung 4), random seeds (two
  riprap variants from one generator) and placement rules. Do not make one piece per
  occurrence.
- **Keep the grid.** Each piece is 256 long (or a whole number of cells), with its origin at
  the bottom centre and outer faces on module planes, so it abuts the existing pieces flush.
  Repeating edge elements take one cell and carry their own end treatment, such as a post.
- **Reuse materials.** Use the kit's shared materials (`references/piece_authoring.md` §2).
  Add a material only for a genuinely new surface, as rubble was for undressed field stone.
  Each material is a draw call per ref.
- **Sockets.** Give the piece sockets for everything that will be attached to it:
  - door leaves and steps;
  - light mounts (`light=` kind), wherever a fixture naturally sits.
- **Serve future places.** Prefer the general form over the one in this image. A parapet
  serves every terrace; a 3-cell carved façade serves one building.
- **Write it down first.** For each new piece, note:
  - its role;
  - its envelope in u;
  - its materials;
  - its sockets;
  - its tris budget;
  - its placement: by hand, or by a rule.

## B3. Author

Follow `references/piece_authoring.md`. It covers:
- blockout in stones from the measurements;
- materials and UVs;
- free-form meshes (`b.mesh`) for undressed stone;
- carved relief from the carved atlas;
- separate meshes and sockets, including light sockets;
- built-in wear;
- collision hulls;
- culled variants;
- review.

Model each piece on the nearest existing one in `tools/pieces_core.py`. Write
`<place>/pieces_<place>.py` with `register()` calls, then:

```bash
python3 tools/build_kit.py --out assets/kit --tex assets/textures \
    --pieces <place>/pieces_<place>.py --only MK_New1,MK_New2 --layout <place>/viewer/layout.json
python3 tools/make_game.py assets/kit --only MK_New1,MK_New2
```

If the piece needs a new stone look, carving motif or material, add it to the texture
generators first (§B6).

## B4. Place it

- **By hand.** A one-off piece is placed with `put()`, and its children with `attach()`.
- **By rule.** A piece that recurs wherever a condition holds gets a rule in `citylib`, so no
  layout ever places it by hand. Models:
  - `edges()` puts parapets, posts and riprap from terrace exposure and drops;
  - `building(rim=True)` puts roof rims;
  - `lights()` uses light sockets.

  A rule reads the layout's state (blocks, footprints, stairs) and has an off switch.

## B5. Build, budget, review, catalogue

1. **Build** the piece and check its triangle counts against the budget for its role. The
   sculpt is the review mesh; the game mesh (`make_game.py`, A9) is what ships. Give a new
   piece its game budget in `GAME_TRIS` (`tools/make_game.py`).

   | Piece | Sculpt tris | Game tris |
   |---|---|---|
   | wall bay | ~20k | 3k |
   | doorway frame | 22–33k | 4.5–5.5k |
   | stair flight | ~43k | 5k |
   | platform and its culled variants | 11–42k | 2.8–4k |
   | ring tier | ~18k | 3.5k |
   | carved door leaf, stone door | 14–19k | 2.5–3.5k |
   | parapet, post, roof rim, riprap strip | 3–10k | 0.8–2.5k |
   | town gate | ~50k | 9k |
   | plants | | 0.02–0.6k per instance |
   | ivy library pieces | | 0.2–6k per instance (sprig and strand cards) |

   Each material a piece uses is a draw call in every merged cluster it lands in (A9): keep it
   to five or fewer. Distant LOD uses the `_LOD` meshes (plain unions).
2. **Review** it as in `references/piece_authoring.md` §8:
   - textured at arm's length and at 10 m;
   - `clay=1`;
   - `col=1`;
   - in situ beside the core pieces, so colour, wear and scale match.
3. **Re-run** the place's weathering, plants and collision. A new piece changes what they land
   on. Collision must read 0 mismatches.
4. **Catalogue.** Run `python3 tools/catalog.py` to regenerate `references/kit_catalog.md`.
5. **Promote.** When the piece is accepted, move its `register()` calls into
   `tools/pieces_core.py`, so every later place gets it. Pieces are shared, never per place.

## B6. Whole library rebuild (when anything shared changed)

```bash
python3 tools/textures_stone.py assets/textures [names...]   # masonry, paving, trim, accent, roofcap, wood, monolith, mortar, rubble (+_n, _h, joints.json)
python3 tools/textures_carved.py assets/textures     # carved relief atlas (doors, jambs, lintels, piers, tympana) + carved_atlas.json
python3 tools/textures_weather.py assets/textures    # weather_atlas, moss, moss_fringe
python3 tools/textures_plants.py assets/textures     # plants_atlas, bark
python3 tools/build_kit.py --out assets/kit --tex assets/textures --layout <layout.json>   # ~10 min for the whole kit
python3 tools/make_game.py assets/kit                # game meshes, ~2 min (unchanged pieces are skipped)
python3 tools/catalog.py
```

For each piece, build_kit writes:
- `<P>.glb/.gltf.json/.obj/.fbx`;
- `lod/<P>_LOD.*`;
- `col/<P>_COL.fbx`.

make_game writes `game/<P>.glb` and `game/game_stats.json`. build_kit also writes the kit
metadata:
- `kit_stats.json`;
- `collision.json`;
- `sockets.json` (light sockets carry their `light` kind);
- `features.json` (crack and chip positions for the moss layer);
- `kit.blend`.

Every map is Skyrim-overhaul resolution: stone tileables 2048 px per cell (8 px per unit),
the carved relief, weathering and plant atlases 4096, moss and bark 2048. The detail is real at
that size, not upsampled:
- stone: limestone grain, pores, calcite veins, mineral speckle, lighter worn arrises and grime
  in hollows;
- moss: frond fibres and sunlit tips;
- leaves: tissue, minor veins, spots and nibbled holes.

Stone colours stay in a grey family. Height maps (`_h`) drive the sculpt's geometry:
- joints and fret are cut;
- emblems and carved panels are displaced;
- every stone is worn: it rolls off toward its joints in a ragged quarter-round and undulates
  broadly, on flat, sloped and curved faces alike, with smooth normals from the height field
  (`references/piece_authoring.md` §5). The normal map carries the grain.

---

## Files

| Path | What |
|---|---|
| `tools/kitlib.py` | Piece builder: boxes, prisms, free meshes, carved panels, hulls. Finishing pipeline: union or join, bevels, chips, setbacks, cracks, joints, fret, carving, relief, culling, re-triangulation, stone wear on flat, sloped and curved faces, normals. Exporters. |
| `tools/pieces_core.py` | the kit's pieces (`register` calls): the model for new pieces |
| `tools/build_kit.py` | builds pieces (+ cull variants) and all kit metadata |
| `tools/textures_stone.py`, `textures_carved.py`, `textures_weather.py`, `textures_plants.py` | procedural texture generators: tileable stone, carved relief atlas, weathering atlas, plant atlas |
| `tools/citylib.py` | layout DSL: primitives, terrain fitting, automatic edges and rims, light points |
| `tools/terrain.py`, `tools/terrain_export.py` | Skyrim terrain spec, queries, export to the local frame |
| `tools/weathering.py`, `tools/jointmap.py` | weathering and moss layer |
| `tools/plants.py` | plant library, ivy library (templates) and grower, dressing ops |
| `tools/collision.py` | scene collision assembly and fit check |
| `tools/scenekit.py` | shared scene loading, ray queries, compact glTF writer |
| `tools/build.py` | one-command place build into a viewer folder |
| `tools/shots.js`, `tools/shoot.js`, `tools/compare.py` | review renders |
| `tools/timelapse.js` | build-up timelapse frames |
| `tools/publish_copy.py` | slim, shareable copy of a place viewer |
| `tools/make_game.py` | game meshes: the block-out laid onto the sculpt at the game budget, vertex-colour occlusion |
| `tools/make_nif.py` | Skyrim SE NIFs (one shape per material, collision hulls), verified on write |
| `tools/merge_place.py` | a place's kit refs merged into area-cluster NIFs (one draw per material per cluster) |
| `tools/assemble.py`, `tools/make_dds.py`, `tools/catalog.py` | Blender scene + world placements (incl. lights), DDS, catalogue |
| `lights_map.example.json` | template mapping light kinds to the project's fixtures and LIGH records |
| `viewer/index.html` | three.js viewer template |
| `references/` | kit catalogue, piece authoring, terrain, weathering, dressing, lighting, Skyrim export |
| `examples/jungle_city/`, `examples/terrain_test/` | worked places (flat ground; Skyrim terrain) |
