# Export to Skyrim SE

Everything is made in Skyrim units, Z up, so nothing is rescaled on the way in. Free tools:
- Blender with **PyNifly** (NIF import and export, SSE);
- Outfit Studio as an alternative mesh route;
- **xEdit** for records;
- **DynDOLOD** for distant LOD;
- the **Creation Kit**.

## 1. Textures

```bash
python3 tools/make_dds.py assets/textures <Data>/textures/<modname> --prefix <mod>_
```

- Albedo → BC1. Alpha maps (decals, moss, plants) → BC3.
- Normal maps → BC3 `_n.dds`, with the specular mask in alpha (stone is low).
- Full mip chains.
- Stone maps are 2048 px per cell; the carved, weathering and plant atlases 4096. Keep them at
  that size: each is shared by every piece that uses it, so a few large maps cost less than
  many small ones.
- Height maps (`_h`) are build inputs only and are not shipped. The carving and wear they
  drive are already in the geometry.
- Moss above the authored amount: give the kit's STAT records a directional material (MATO)
  using the moss maps (`<mod>_moss.dds`), so moss is projected on upward faces; its amount
  plays the part of the viewer's directional moss. Ship the `MXo_` moss clusters with it
  (`assemble.py --moss=<amount>`).

## 2. Kit pieces → NIF

For each `assets/kit/<P>.fbx` (or `.obj`):

1. Import into Blender. Each piece has one mesh with up to 8 material slots, which PyNifly
   exports as one BSTriShape per material.
2. Give each slot a BSLightingShaderProperty texture set: diffuse `<mod>_<mat>.dds`, normal
   `<mod>_<mat>_n.dds`.
3. Set the shader flags:
   - Model_Space_Normals off;
   - vertex colours off on kit pieces;
   - the custom split normals are exported as authored;
   - ROOF and PAV can take Specular at low strength.
4. Add collision from `col/<P>_COL.fbx`. Each island is one convex hull →
   bhkConvexVerticesShape, all in a bhkListShape (or bhkCompressedMeshShape) on a bhkRigidBody,
   layer STATIC, material Stone.
5. Export as `meshes/<mod>/<P>.nif`.

`_LOD` meshes (`lod/`) become `<P>_lod_0.nif`/`_lod_1.nif` for DynDOLOD object LOD. They are the
plain unions, so they cost almost nothing.

Sockets (`sockets.json`, also `SOCKET_*` empties in `kit.blend`) are layout-time helpers and are
not exported. Light sockets reach the game only as rows in `placements.csv`.

## 3. Doors and other separate pieces

`MK_DoorStone` and `MK_Door` are separate NIFs:
- a plain STAT for a sealed door;
- a DOOR record (with an open/close animation, or a teleport door) for a working one.

Their refs come from the layout at the `door` socket. The frame's collision leaves the opening
clear, so the leaf's own collision decides passage.

## 4. Layers

| Layer | Files | Record | Notes |
|---|---|---|---|
| Weathering decals | `viewer/weather/WX_i_j` | STAT, unique | NiAlphaProperty blend; SLSF1 Decal + Dynamic_Decal; vertex colours on; no collision |
| Moss | `viewer/weather/MX_i_j` | STAT, unique | alpha test 128; fringe two-sided; vertex colours on; no collision |
| Plant library | `viewer/plants/lib/PL_*` (incl. `PL_Ivy*`) | STAT (FLOR if harvestable), shared | alpha test 128; two-sided leaves; vertex colours on; no collision |
| Unique ivy (only with `--ivy lush/game`) | `viewer/plants/IV_i_j` | STAT, unique | as plants |

The layers are cut into spatial clusters (6 × 6 cells) so they cull and stream per area.
Split them further, by exterior cell, if a cluster crosses a cell boundary in the world.

## 5. Placement

```bash
python3 tools/assemble.py assets/kit <place>/viewer/layout.json <place>/export
```

This writes `place.blend` (the whole place from linked duplicates, for a final look) and
`placements.csv`:
- one row per reference: kit pieces, plants and ivy refs, and the unique layer clusters;
- two rows per light point (fixture model and LIGH record) from `lights.json`, mapped through
  the project's `lights_map.json` (`references/lighting.md`); unmapped kinds come out as
  `LIGHT_<kind>`;
- positions in **world** units (the terrain site transform is applied when the place was laid
  out on terrain);
- the CCW angle and `ck_rot_z = (360 − r) % 360` (the CK's Z rotation is clockwise);
- scale.

Create the references from the CSV with an xEdit script (REFR in the right exterior cells,
NAME = the STAT for `model`), or place them by hand in the CK for small places.

Keep the place in its own plugin. The terrain (LAND) is never touched.

## 6. Performance (target: SSE with community shaders on a T4-class GPU, dense plant mods)

- Kit pieces are 10–55k tris each but shared. Draw calls (materials × visible refs) and alpha
  overdraw cost more than triangles. Keep 8 materials or fewer per piece and reuse the same
  texture sets.
- Plants are instanced library refs. Ivy curtains are alpha-tested, so budget overdraw
  where the camera usually is.
- The weathering layer is unique but thin, roughly 1–2 M tris for a whole city, split by cluster.
- Use precombines/previs only when the place is final.
