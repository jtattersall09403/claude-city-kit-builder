# Jungle temple city: an 8-piece modular kit (Skyrim units)

This kit rebuilds the terraced jungle city from the four-view concept (buildings and terrain only:
no plants, people, dressing or water) using **8 kit pieces** on Skyrim's grid.

## Why 8 is the minimum

Every feature in the concept, and the piece that has to exist to build it:

| Feature in the concept | Built from |
|---|---|
| Terraces, plaza, retaining walls, pyramid tiers, house plinths, stair supports | **MK_Platform**, a 256³ ashlar cube. Sinking cubes into each other or into the ground gives any height, so the 2.74 m pyramid tiers and the 0.73 m plinths need no extra piece. |
| Trilithon gates | MK_Platform at uniform scale 0.375 (posts 3 high, lintel 5 long) |
| Every stair | **MK_Stair**, 16 steps rising 1 cell over 1 cell, laid side by side for wider flights |
| Sloped stair balustrades (alfardas) | **MK_StairCheek** |
| House and temple walls | **MK_Wall** (bay with a glyph roundel) and **MK_WallDoor** (framed doorway with a door leaf) |
| Market hall, forge, workshop, open fronts | **MK_Column**, a pier with a mask-carved capital |
| Roofs, upper floors, entablatures | **MK_Roof** |
| Stepped tree dais and fire-pit kerb | **MK_RingTier**, nested at scales 1, 0.75 and 0.5625 for the dais, used alone for the kerb |

Each piece covers geometry that no combination of the others can produce at this scale. Some
merges look possible but don't work:
- A plain wall can't stand in for a door wall: a doorway can't be cut from a wall bay.
- A roof can't be a scaled cube: it would fill the open halls.
- Columns can't be a stack of small cubes: you lose the capitals, and it costs many references.

## Grid and conventions
- 1 unit is 1 Skyrim unit (about 1.43 cm). One cell is 256 units (3.66 m). The player is about 128 units tall. Doorways are 96 × 168.
- Z is up. Each piece's origin is at the bottom centre of its cell. Walls have their outer face on local −Y and run 32 units inward, so you place them with the face on the grid line.
- Rotations are multiples of 90°. Scale is uniform only, and is used just on MK_Platform (gates) and MK_RingTier (dais).
- Mouldings sit 6 units below the top of their block, so where blocks butt together they are buried and don't z-fight.

## Files
- `kit/*.fbx | *.obj | *.glb` contain the full-detail pieces: union of the parts, 1.5-unit bevels, triangulated, 236 to 2,092 triangles each.
- `kit/lod/*_LOD.*` contains unbevelled versions (28 to 384 triangles) for distant LOD (xLODGen) or as a collision base.
- `kit/kit.blend` holds the pieces. `city.blend` is the assembled city: 1,061 linked duplicates.
- `city_placements.csv` lists every reference: model, position, Z rotation and scale, in game units. Use it with an xEdit or CK placement script.
- `textures/*.png` holds the albedo and OpenGL normal map for each material. `textures/dds/maya_*.dds` has the same textures as BC1 (albedo) and BC3 (normal map with a specular alpha of about 0.16), ready for `textures/maya/`.
- `viewer/` is the three.js explorer.
- `tools/` contains the generators. Run them in this order: `make_textures.py`, `build_kit.py` (and `LOD=1 build_kit.py`), `layout.py`, `assemble.py`.

## Into Skyrim
1. Import each FBX into Blender with PyNifly, or into Outfit Studio. Keep the scale at 1.
2. Assign BSLightingShaderProperty texture sets: `maya_<material>.dds` and `maya_<material>_n.dds`. The materials are Masonry, Paving, Trim, Accent, RoofCap and Wood.
3. Add collision: a box per piece for Platform, Wall, Roof and Column; a ramp or convex hull for Stair and StairCheek; a convex hull for RingTier. Then export the NIFs.
4. Make Static records and place them from `city_placements.csv`.

## Not done yet
- Interiors are not built.
- The door leaves are geometry, not load-door references.
- Havok collision is not authored. The LOD meshes are a starting point for it.
- The ground in the viewer stands in for Skyrim landscape.
