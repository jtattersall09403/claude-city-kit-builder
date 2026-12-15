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

## 3. Two doors to add (the back rooms the owner asked for)

Both are listed in `project/interiors/plan.json` under `proposed_buildings`; once the exterior has
a building at the same `x0,y0` the proposal is dropped and yours is used.

| Interior | Proposal | What to change outside |
|---|---|---|
| `forge_store` | `building(-11.5, -2.5, 2, 1, TIER, doors=[("S", 0)])` | A 2 x 1 lean-to that fills the one-cell gap between the forge's north wall and the house at (-11.5, -1.5). Its south wall is the forge's north wall: bay 0 of that wall becomes a door bay whose door faces south, into the forge. |
| `market_undercroft` | `building(1.5, -3, 3, 2, 0, doors=[("S", 1)])` | No new massing: the room is inside the plaza terrace behind the market hall. Bay 1 of the market's north wall (x 2.5 to 3.5) becomes a door bay facing south, into the hall. |

`MK_WallDoor` has its door on its outer face, so on a pavilion's walled side it must be turned to
face into the pavilion.

## 3b. `layout.py` does not run on its own at the moment

`project/tools/layout.py` looks for `sockets.json` at `project/skill/temple-city-kit/...` (one
`..` too few), finds nothing, and then fails with `KeyError: 'MK_WallDoor'` at the first door.
The path should climb two levels: `os.path.join(here, "..", "..", "skill", ...)`. The interior
tool works round it by loading the kit's `sockets.json` itself, so nothing here is blocked.

## 4. Optional: a door into the pyramid

`temple_pyramid` has a load door on the south wall of its pool hall that pairs with a third door in
the shrine's north wall (the shrine stands against the pyramid's south face). Nothing is needed
outside for that. If you would rather have a visible entrance, a door bay in the pyramid's south
face at x -2.5 to -1.5 would take the same pairing.

## What I will not change

Nothing under `project/kit`, `project/tools`, `project/viewer`, `project/textures` or
`skill/temple-city-kit`. The interior work is in `skill/temple-interior-kit`, `project/interiors`
and `docs/renders/interiors` only, so our branches should merge without conflicts.
