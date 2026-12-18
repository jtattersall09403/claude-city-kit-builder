# Authoring a kit piece

Add a piece only when the decision ladder (SKILL.md §B1) shows that no arrangement, transform
or option of existing pieces reads right at game distance and close up, and only as part of the
smallest set designed in §B2. A new piece must meet the same standard as
the core pieces in `tools/pieces_core.py`. That file is the model: read the piece nearest to
yours before writing.

## 1. Blockout from measurements

- Work from the numbers in the massing table: cells, 1/4 or 3/8 levels, and a person of 128 u.
- Doors are about 104 × 156 clear. Steps rise about 25 u. Wall bays are 256 wide and 32 thick.
- **Origin** = bottom centre of the cell. Faces that meet the outside lie on module planes
  (±128, 0, multiples of 256), so pieces abut flush. Outer faces of walls are at y = 0,
  facing -Y.
- Write `fn(b)` with `b.box(x0, x1, y0, y1, z0, z1, top=, side=, bottom=, sides={'-y': ...})`,
  `b.prism_x(...)` for mouldings and slopes, and `b.quad(...)` for anything else. Boxes may
  overlap: everything is unioned exactly.
- Build in stones, not slabs. Masonry reads as coursed blocks because the texture's joints
  are cut into the geometry. Single stones (jambs, lintels, thresholds, capstones, stair
  treads) get MONO or PAV and stay one stone. Make proud members (jambs, lintels, plinths,
  cornices) project 3–14 u, so they cast real shadows.

## 2. Materials and UVs

| Index | Name | For | UVs |
|---|---|---|---|
| MAS 0 | masonry | coursed walls | world box projection; joints cut from `joints.json` |
| PAV 1 | paving | floors, tops, treads | box; slab joints cut |
| TRIM 2 | trim | fret friezes | fitted to the band (tiles along, fits height); fret cut |
| ACC 3 | accent | glyph roundels, small emblems | fitted 0..1 per face; relief from `accent_h` |
| ROOF 4 | roofcap | cornices, roof caps | box |
| WOOD 5 | wood | plank door option | box |
| MONO 6 | monolith | single dressed stones | box |
| MORT 7 | mortar | joint interiors (set by the cutters) | box |
| CARV 8 | carved | figural and glyph relief panels | fitted to `ATLAS[panel]` |
| RUB 9 | rubble | undressed field stone: boulders, riprap | box |

Free-form shapes (boulders) use `b.mesh(verts, faces, mat)` with a closed mesh; give such a
piece `weather=dict(union=False, joints=False, fret=False, setback=0)` so its parts are joined,
not fused, and nothing tries to cut joints into it (`MK_Riprap_*` is the model).

Keep to these materials. Each one costs a draw call per reference.

A new stone look first goes into `textures_stone.py` as a generator returning
`(rgb, height, normal strength)`. Register it in `STONE`, `MICRO` and `RELIEF`, add it to
`kitlib.MATNAMES` / `TEXFILES` / `PILLOW`, and add it to the viewer's material list.

## 3. Carved relief (doors, jambs, lintels, piers, panels)

Heavy carving is real geometry from the carved atlas (`textures_carved.py`). The regions are:

| Region | Use |
|---|---|
| `door` | Argonian figures flanking a Hist tree |
| `jamb` | glyph and serpent-scale registers |
| `lintel` | mask between glyph rows |
| `boss` | small mask |
| `pier` | warden figure |
| `glintel` | gate lintel side panel |
| `gboss` | gate lintel centre mask |
| `tymp` | tympanum mask over fret |
| `panel` | square glyph panel |

```python
b.carved("-y", x0, x1, y0, y1, z0, z1, "jamb", flip=False, sharp=False)
```

- The slab is made at least as deep as the relief and pocketed into the stone behind it.
- It joins after all cuts, so its face stays one quad, UV-fitted to the region and displaced on
  a regular grid. The grid is about 0.55 tris/u² on small panels and 0.3 on large ones.
- `sharp=True` (figural panels such as the door) uses a 1.5 u grid on a lightly softened map.
- Set the face 1–2 u proud of the surrounding stone.
- `flip` mirrors the region, for paired piers facing each other.

A new motif means:
1. a region drawer in `textures_carved.py`, drawn as a height field at its real proportions
   (`SIZE`);
2. a rectangle in `ATLAS`;
3. a regenerated atlas.

Keep motifs in the established Mesoamerican-Argonian vocabulary:
- X-bands, cartouche glyphs, stepped fret, serpent scales;
- saurian masks with ear flares;
- crested, snouted Argonian figures with tails.

## 4. Doors and other separate meshes

Anything that moves or is swapped (door leaves, gates' leaves) is its own piece, placed on a
**socket** of its frame:

```python
sockets={"door": dict(pos=(-50, 20, 16), rot=0, piece="MK_DoorStone", desc="hinge line ...")}
```

- Layouts call `attach(ref, "door")`: nobody hand-computes offsets.
- **Light sockets** mark where a light fixture naturally sits on the piece. They carry a kind
  instead of a piece:
  ```python
  sockets={"light_L": dict(pos=(-96, 0, 150), rot=0, light="sconce_wall", desc="sconce left of the door")}
  ```
  The kinds are `sconce_wall`, `brazier_post`, `brazier_standing` and `lamp_hanging`. A new
  kind needs an entry in `citylib.LIGHT_KINDS`, a rule in `lights()` (or a `light()` call in a
  layout) and a row in the project's `lights_map.json` (`references/lighting.md`).
- Variant frames must keep the opening, the sockets and the footprint, so they swap freely
  (`MK_WallDoor`, `_Carved`, `_Corbel`).
- Leaves are solid: a carved stone slab (`MK_DoorStone`), or planks over a solid core
  (`MK_Door`). Never leave see-through gaps.

## 5. Wear built into the piece

Wear is set per piece in `register(..., weather=dict(...))`:

| Key | Meaning |
|---|---|
| `chips` | chips per 100 u of exposed convex edge (~1.4–2.4); radius `chip_r` (4–15 u) |
| `chip_zmin` / `chip_zmax` | keep chips off a plinth's buried foot |
| `cracks` | crack chains on large faces of `crack_mats`. A crack follows the stone joints and stays inside single stones; it never runs across blocks like paint |
| `setback` | fraction of stones set back 0.5–1.5 u and tilted as one plane, so the wall undulates block by block (default .3) |
| `joints` / `fret` | cut mortar joints and the fret (off for small single stones) |
| `seed` | variation; every piece gets its own |

The finishing pipeline (`kitlib` docstring) then:
- bevels arrises: 2.5 u in 3 segments everywhere, and a wide 7 u round on monoliths (gate
  piers, lintels), which are single dressed stones;
- cuts everything in one exact boolean;
- culls buried sides of a variant, including joint and chip walls just under a buried face;
- re-triangulates flat stone regions evenly (constrained Delaunay on a 16 u grid), so displaced
  faces never crease along boolean slivers;
- **wears every stone**. Jointed materials (masonry, paving, roof caps) roll off toward their
  joints: a quarter-round about 3 u deep over 4–8 u, its width ragged along the arris and
  different for each stone, plus a broad 1–1.6 u undulation. Triangles go where the profile
  bends (error tolerance `pillow_tol`, default 0.45 u). Unjointed stone (monolith, rubble) gets
  the broad undulation on the even grid only;
- treats curved and sloped stone (ring walls, balustrade slopes) the same way: split evenly to
  10 u and pushed in along the smooth normal by the profile read at the piece's own UVs;
- leaves undersides flat (never seen);
- smooth-shades with sharp edges above 35° and area-weighted normals, then gives every worn
  stone face the height field's own smooth normal. Mesh facets never crease the shading, so a
  block reads as worn stone, not as crumpled paper or a machined box.

Per piece, `weather=dict(pillow_tol=..., pillow_lmin=...)` coarsens or refines the wear.

## 6. Collision

Hulls are authored with the piece, as simple boxes and convex hulls that follow what the player
touches:
- `b.col_box(...)`, `b.col_hull(points)`;
- walk surfaces exact, within about 2 u;
- doorways open;
- mouldings under 14 u ignored;
- stairs as one sloped hull per flight.

Plants, moss and decals never have collision. `collision.py` verifies the whole scene after
dressing: 0 mismatches is the bar.

## 7. Culled variants

Pieces that abut in arrays (platform blocks) declare `cull={side: (axis, sign, plane)}`.
Layouts then reference `MK_Platform_<exposed sides>`, and `build_kit --layout` builds exactly
those variants: no buried faces, no chips or cracks on buried edges.

## 8. Build, budget, review

```bash
python3 tools/build_kit.py --out assets/kit --tex assets/textures --pieces <place>/pieces_<place>.py --only MK_New
python3 tools/make_game.py assets/kit --only MK_New
python3 tools/catalog.py
```

The sculpt is the review mesh; the game mesh (`make_game.py`) is what ships. Give a new piece
its game budget in `GAME_TRIS` (`tools/make_game.py`), next to the piece it most resembles.

| Piece | Sculpt tris | Game tris |
|---|---|---|
| wall bay | ~20k | 3k |
| doorway frame | 22–33k | 4.5–5.5k |
| stair flight | ~43k | 5k |
| platform variants (by exposed sides) | 11–42k | 2.8–4k |
| ring tier | ~18k | 3.5k |
| carved door leaf, stone door | 14–19k | 2.5–3.5k |
| parapet, post, roof rim, riprap strip | 3–10k | 0.8–2.5k |
| town gate | ~50k | 9k |

A whole place: the jungle city's ~1,400 refs are ~24M sculpt triangles and 3.7M as game meshes,
before plants. Merged for export (`merge_place.py`), its kit costs 208 draw calls.

LODs are the plain unions (`_LOD`, tens to hundreds of tris). If a sculpt is far over, lower
carved density or simplify its blockout before touching the stone finish.

Review every new piece:
1. Textured renders at arm's length and at 10 m (`shots.js`): the viewer shows the game mesh;
   compare it with `sculpt=1` at the same camera. The game mesh should keep the silhouette,
   the worn arrises and the carving's read.
2. A `clay=1` render to judge the geometry alone. Look for clean shading, no X or wedge facets,
   no streaks, and carving that reads.
3. The `col=1` overlay.
4. In situ, next to the core pieces, so the colour, wear and scale match.

Then:
- regenerate `references/kit_catalog.md` with `catalog.py`;
- if the piece recurs by a rule, add the rule to `citylib` (SKILL.md §B4);
- once it is accepted, move its `register()` calls into `tools/pieces_core.py`, so every place
  gets it.
