# Export to Skyrim SE

Everything is made in Skyrim units, Z up, so nothing is rescaled on the way in. The kit's own
tools write the textures (`make_dds.py`), the game meshes (`make_game.py`) and the NIFs with their
collision (`make_nif.py`). Free tools for the rest:
- **NifSkope** to open a NIF once and check it;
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
- Height maps (`_h`) are build inputs only and are not shipped. In the game mesh the wear they
  drive is in the outline and the vertex colours, and the carving is in the normal maps.
- Moss above the authored amount: give the kit's STAT records a directional material (MATO)
  using the moss maps (`<mod>_moss.dds`), so moss is projected on upward faces; its amount
  plays the part of the viewer's directional moss. Ship the `MXo_` moss clusters with it
  (`assemble.py --moss=<amount>`).

## 2. Kit pieces → NIF

The sculpts in `assets/kit/<P>.glb` (every stone, joint, chip and carving in geometry,
3–50k triangles) are the review and source meshes. They are not shipped. Skyrim's own
architecture carries that surface on a few thousand triangles: the silhouette is geometry, finer
detail is the shared tiling texture set, and contact shadow is in vertex colours. The kit ships
the same way:

```bash
python3 tools/make_game.py assets/kit          # game meshes -> assets/kit/game/<P>.glb (+ game_stats.json)
python3 tools/make_nif.py --kit assets/kit --prefix <mod>_ --tex-dir "textures\\<mod>\\"
```

**`make_game.py`** starts from the piece's block-out (`lod/<P>_LOD.glb`: the same parts as a
plain union, carved facings flat with their atlas UVs). For each piece it:
1. welds the block-out and merges flat runs;
2. brings it to the piece's budget (`GAME_TRIS`): collapses it if over, splits long edges if
   under;
3. lays each vertex onto the sculpt. The vertex moves along its normal onto sculpt faces of its
   own material (or mortar), so the outline takes the worn, pillowed stones and broken arrises at
   the scale of its triangles. Concave corners, carved faces and the 128-unit seam planes stay put,
   so neighbouring pieces still meet exactly;
4. keeps each face's kit material and UVs, smooth-shaded, hard over 60°;
5. writes ambient occlusion cast against the sculpt (joints, chips, carving) into vertex colour
   `COLOR_0`.

It takes about 2 minutes for the whole kit. A piece whose sculpt, block-out and script are
unchanged is skipped (`--force` rebuilds it).

**`make_nif.py`** writes `assets/kit/nif/<p>.nif` for each game mesh. The file is Gamebryo
20.2.0.7, user version 12, stream 100 (SSE):
- one BSTriShape per material, which is one draw call per material per placed piece (the merge
  in §5 combines a whole area's pieces into one NIF, so a place costs far fewer):
  - 32-byte vertices: position, UV, normal, tangent and colour;
  - a BSLightingShaderProperty with vertex colours on;
  - the texture set `<tex-dir><prefix><material>.dds` / `_n.dds`, as `make_dds.py` names them;
- collision from `collision.json`: each hull is a bhkConvexVerticesShape (several go in a
  bhkListShape) on a fixed bhkRigidBody, layer STATIC, material Stone (Wood for `MK_Door`);
- BSXFlags 130.

Every file is read back by an independent parser and checked against its source
(`nif/nif_report.json`). Open one in NifSkope and the CK once before shipping a batch.

`_LOD` meshes (`lod/`) become `<P>_lod_0.nif`/`_lod_1.nif` for DynDOLOD object LOD. They are the
plain unions (16–330 triangles), so they cost almost nothing.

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

## 5. Merge and place

```bash
python3 tools/merge_place.py assets/kit <place>/viewer/layout.json <place>/export --prefix <mod>_ --tex-dir "textures\\<mod>\\"
python3 tools/assemble.py assets/kit <place>/viewer/layout.json <place>/export
```

**Merge.** Skyrim draws every shape of every reference separately, and SSE has no precombined
meshes. `merge_place.py` does the combining. Every kit ref in the same 1024 × 1024 square
(`--cluster`; a quarter of an exterior cell's side) goes into one NIF, `meshes/MKC_<i>_<j>.nif`:
- one shape per material (split only past the 65,536-vertex limit), so the cluster costs one
  draw per material whatever number of pieces it holds;
- the same game meshes, vertex colours and UVs, so it looks exactly as the separate pieces do;
- every ref's collision hulls, in one list;
- a block-out twin, `MKC_<i>_<j>_lod.nif`, for DynDOLOD object LOD.

Doors (`MK_Door`, `MK_DoorStone`) stay separate refs (§3). `merged.json` records which refs
each cluster holds. Every file is read back and checked. Smaller clusters cull more finely and
cost more draws; larger ones the reverse. Re-run the merge whenever the layout or a piece
changes.

**Place.** `assemble.py` writes `place.blend` (the whole place from linked duplicates, for a
final look) and `placements.csv`:
- one row per merged cluster (at its origin) and per ref left separate (doors, plants and ivy
  refs, the unique layer clusters); without `merged.json`, one row per kit piece;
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

Measured on `examples/jungle_city` (1,421 kit refs):

| | Sculpts (review) | Game meshes, merged (shipped) |
|---|---|---|
| kit triangles, whole city | 23.8 M | 3.7 M |
| each of the two busiest 4096-unit cells (~540 refs) | 8.9–9.5 M | 1.45 M |
| per piece | 3–49k | 0.8–9k |
| kit draw calls, whole city | (3,435 as separate pieces) | 208 in 37 clusters |
| kit draw calls, busiest cell | (about 1,300 as separate pieces) | 63 |

- **Triangles.** Game pieces sit where Skyrim's own architecture does: a wall bay 3k, a doorway
  4.5–5.5k, a stair flight 5k, a platform 2.8–4k, a town gate 9k.
- **Draw calls** cost more than triangles, and the merge (§5) takes care of them. As separate
  refs, each piece draws once per material (1–5 draws), which came to about 1,300 in the busiest
  cell. Merged, a cluster draws once per material it uses (3–8). The cost is memory: merged
  geometry is unique rather than shared, about 100 MB of NIFs for the whole city with their LOD
  twins, against 4 MB for the separate pieces. Keep materials per piece few all the same: each one
  is a draw in every cluster that uses it.
- **Textures** are shared: every piece using a material uses the same two maps.
  - The kit's ten materials come to about 104 MB of DDS (stone 2K, carved atlas 4K).
  - The layers (weathering atlas 4K, moss) add about 59 MB, and the plant atlas and bark about 45 MB.
  - Nothing is per piece, so adding pieces costs no texture memory.
- **Plants** are instanced library refs. Ivy curtains are alpha-tested, so budget overdraw where
  the camera usually is. The 100% overgrowth (~10 M triangles) is for screenshots and strong
  GPUs; ship at the authored amount or close to it.
- **Weathering decals** are unique but thin: roughly 1–2 M triangles for a whole city, split by
  cluster. Alpha-blended decals are the main overdraw cost after ivy.
- **Distant LOD** is the `_LOD` block-outs through DynDOLOD.
