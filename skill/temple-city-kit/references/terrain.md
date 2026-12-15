# Building on Skyrim terrain

The place is built on an area of real Skyrim worldspace. **The terrain is the truth**: it is
never edited, and where it disagrees with the reference image the layout adapts. The reference
says what the place looks like; the terrain says where the ground is.

## 1. Export the area from the game data

Use a free worldspace tool such as TESAnnwyn (heightmap export) or an xEdit script. The spec
needs:

- **Heights.** The LAND records' VHGT: 33 × 33 vertices per 4096 u exterior cell, 128 u apart,
  with shared edges. Export them as one 16-bit greyscale PNG covering the cells around the site,
  one pixel per vertex, row 0 = the north edge. Record:
  - the world X/Y of the south-west pixel;
  - the scale (Skyrim stores heights in 8 u steps) and the offset, so that
    `world Z = pixel * z_scale + z_offset`.
- **Water.** Each cell's water height (CELL XCLW), keyed `"x,y"` by cell grid coordinates, plus
  the worldspace default.
- **Anything else that must not move.** Roads, existing references, navmesh edges: note them as
  boxes to keep clear. citylib does not read these; keep them clear when you plan the layout.

Write `<place>/terrain.json` (format in the `tools/terrain.py` docstring;
`examples/terrain_test/` holds a complete one):

```json
{"heightmap": "height.png", "origin": [40960, -20480], "spacing": 128, "z_scale": 8, "z_offset": -2048,
 "cell_size": 4096, "water": {"default": -14000, "cells": {"10,-5": 1934}},
 "site": {"x": 47104, "y": -15488, "rot": 0, "datum": "auto"}}
```

`site` is where the layout's local origin sits in the world:
- `rot` turns the whole layout;
- `datum` is the world Z of local level 0. `"auto"` means the median ground under the
  footprint.

Pick the site so that:
- the main axis of the reference faces where the place should face;
- the footprint stays on dry ground.

## 2. Lay out on it

Call `use_terrain()` once, before any primitive:

```python
use_terrain(os.path.join(here, "terrain.json"), bbox=(x0, x1, y0, y1))   # local footprint, cells
```

The same layout code then fits itself to the ground:

| Thing | Behaviour on terrain |
|---|---|
| Platform columns (`fill`, stair supports, plinths) | Run down to the lowest ground under each cell. |
| Terrace cells the hill rises through | Stepped up as solid blocks, unless a piece stands there. Those are reported as `set_into_slope`; move the piece or accept the cut. |
| Buildings and pavilions given z = 0 | Stand at the highest ground under their footprint, snapped up to 1/16 cell, on a plinth reaching the lowest ground. |
| Ground stairs (z0 ≤ 0) | Keep their top; gain or lose flights until the foot meets the ground. |
| Door steps left hanging | Get a landing block under them (`landing()`). |
| Gates and `ground()` | Follow the ground (gates sit on the minimum under their piers). |
| Block faces buried by terrain | Culled, like faces against neighbours. |
| Anything off the terrain or in water | Warns. |

## 3. Check the fit

`save()` writes `terrain_report.json` beside `layout.json`. It holds:
- the datum;
- foundation depths;
- refitted stairs;
- stepped cells and `set_into_slope`;
- door landings;
- pieces in water;
- warnings.

Aim for:
- **0 warnings**;
- **0 pieces in water**, unless the design wants a water stair;
- foundations no deeper than about 2 cells. If they are deeper, move or rotate the site, or
  lower the layout.

`build.py` exports the terrain for the review layers (`terrain_export.py` →
`viewer/terrain/terrain_local.npz` plus a viewer mesh with water planes). Weathering, plants and
collision then use the real ground instead of z = 0: moss at wall feet, plant drops and the
walk test all follow it.

Review renders:
- the viewer shades the terrain neutrally, with contour lines every 64 u (major lines every
  256 u), so slope reads clearly;
- look at every foundation edge, each stair foot, the gate thresholds and the water edges.

## 4. Into the game

Placements stay relative to the local frame. Convert each ref to world space with the site
transform before writing CK placements: `assemble.py` reads `terrain_site.json` when present.

Do not touch the LAND records. If the ground must change, that is a decision for the terrain
owner, not for this kit.
