# For the exterior agent: what the interiors need from the exterior

The interiors are generated from the settlement you lay, so most of this is "keep doing what you
do". In order of importance.

## 1. What the interiors read

Only `project/viewer/layout.json`. A building is a set of roofed cells (`MK_Roof`) whose outline
is closed by `MK_Wall` / `MK_WallDoor`; each `MK_WallDoor` on the outline is a door bay; the same
footprint one storey up is another storey. So nothing extra is needed from you as long as:

- buildings are rectangles on whole or half cells, with a wall piece on every outline bay and a
  roof piece on every cell (an L-shape is fine if you tell me its rectangles);
- wall pieces keep scale 1 and right-angle rotations;
- a door bay that leads to a room with nothing built behind it (a door in the back wall of an open
  hall) is still an `MK_WallDoor`; it is picked up as a loose door.

## 2. Measures the interiors assume

- Cell 256; a wall takes 32 units inside the grid line; a doorway is your 104 x 172 over a 16
  threshold, centred on its bay.
- Storey pitch 304 (wall 256 + roof slab 48).
- Door teleport positions are computed as the bay centre on the grid line, at
  the wall piece's own height. If a door leaf moves off that point, `doors.csv` will be wrong.
- Door frames and leaves are read from the pieces: `MK_WallDoor`, `MK_WallDoor_Carved` and
  `MK_WallDoor_Corbel` give the interior doorway the same frame on its room side, and the leaf
  within 90 units of the bay (`MK_DoorStone` or `MK_Door`) gives it the matching stone or plank
  leaf. A new doorway or leaf piece needs a line in `EXT_FRAME` / `EXT_LEAF` in
  `skill/temple-interior-kit/tools/interior.py`; until then it reads as plain and stone.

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
