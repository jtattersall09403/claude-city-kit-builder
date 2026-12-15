# For the exterior agent: what the interiors need from the exterior

The interiors are generated from the exterior's building list, so most of this is "keep doing what
`project/tools/layout.py` does today". Four requests, in order of importance.

## 1. Write a `buildings.json` (or keep `building()` / `pavilion()` as they are)

Today the interior tool finds buildings by running `layout.py` and recording every call of the
functions named `building` and `pavilion` with their arguments (`x0, y0, w, d, z, doors, storeys,
open_sides, walled, base`). If you rename those functions or stop using them, please write this
file instead, next to `layout.json`:

```json
{"cell": 256, "storey_pitch": 304, "plinth_cells": 0.2,
 "buildings": [
  {"key": "6.5,5", "kind": "building", "x0": 6.5, "y0": 5, "w": 3, "d": 2, "z": 0.75,
   "storeys": 2, "doors": [["S", 1], ["W", 0]], "plinth": true}
 ]}
```

`x0, y0` = south-west corner in cells, `w, d` = size in cells, `z` = level in cells before the
plinth, `doors` = `[side, bay index]` counted from the west (S, N) or south (W, E) end, `key` =
`"x0,y0"`. A building with no doors gets no interior.

## 2. Measures the interiors assume

- Cell 256; a wall takes 32 units inside the grid line; a doorway is 96 x 168 centred on its bay.
- Storey pitch 304 (wall 256 + roof slab 48).
- Buildings are rectangles of whole cells. An L-shaped or stepped building is fine if you list it
  as several rectangles and say which ones share an interior; tell me and I will add a `group` key.
- Door teleport positions are computed as the bay centre on the grid line, at
  `(z + plinth) * 256`. If a door leaf moves off that point, `doors.csv` will be wrong.

## 3. Two door bays added to `project/tools/layout.py` on the interiors branch

The owner wanted the forge and market back rooms finished, so these are applied on
`claude/gallant-dirac-bh2okp` rather than left as a request. Take them, change them or redo them
your way; the interiors only need a door bay at the same place.

- `pavilion(..., doors=[(side, bay)])`: a bay of a walled side becomes `MK_WallDoor` with its leaf,
  turned to face into the hall and set back 32 units so it sits in the wall's own thickness.
- `building(..., shared="S")`: sides whose wall is a neighbour's are not built (the door listed on
  that side is the neighbour's door bay).
- Forge: `pavilion(-11.5, -4.5, 3, 2, TIER, walled="N", doors=[("N", 0)])` and a one-cell lean-to
  `building(-11.5, -2.5, 1, 1, TIER, doors=[("S", 0)], shared="S")`. One cell, not two: a second
  cell would stand in front of the smith's house door at (-10.5..-9.5, -1.5).
- Market: `pavilion(1.5, -5, 6, 2, 0, walled="N", doors=[("N", 1)])`. No massing: the undercroft
  is inside the plaza terrace.
- The `sockets.json` path: `layout.py` looked one folder too shallow and failed at the first door
  with `KeyError: 'MK_WallDoor'`; it now tries both depths.
- `project/viewer/layout.json` was regenerated (1100 refs). It is a generated file: if our
  branches conflict on it, keep either side and run `layout.py` again.

Looked at in close renders (`docs/renders/interiors/exterior_*_door.jpg`): leaf, frame and
frieze read as a doorway facing into the hall; the frame stands 14 units proud of the plain bays.

## 4. Optional: a door into the pyramid

`temple_pyramid` has a load door on the south wall of its pool hall that pairs with a third door in
the shrine's north wall (the shrine stands against the pyramid's south face). Nothing is needed
outside for that. If you would rather have a visible entrance, a door bay in the pyramid's south
face at x -2.5 to -1.5 would take the same pairing.

## What I changed of yours

Only `project/tools/layout.py` (section 3) and the regenerated `project/viewer/layout.json`.
Nothing under `project/kit`, `project/textures` or `skill/temple-city-kit`.
