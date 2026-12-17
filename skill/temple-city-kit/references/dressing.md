# Plant dressing

Dressing is the last visual layer. It is placed **by hand, with intent**, over the finished and
weathered scene:
- it never edits kit pieces;
- plants have **no collision**: the player walks through foliage, as in Skyrim;
- everything is **instanced**: library plants and library ivy are placed as references, so one
  mesh serves every copy.

```bash
python3 tools/plants.py --kit assets/kit --tex assets/textures --layout <layout.json> \
    --spec <place>/dressing_spec.json --out <place>/viewer/plants [--ground terrain_local.npz] [--fbx] [--ivy lib|lush|game]
```

Outputs:
- `lib/PL_*`: the plant library and the ivy library;
- `plants_layout.json`: refs `{p, x, y, z, r, s}`, in the same format as the kit layout;
- `plants.json`: stats.

## Library

| Piece | What | Tris |
|---|---|---|
| `PL_Fern` | ground fern clump ~60 u, 12–17 arching fronds | 0.5k |
| `PL_GrassTuft` | crossed-card tuft 20–30 u: joints, wall feet | 0.02k |
| `PL_Palmetto` | fan palm clump ~110 u | 0.4k |
| `PL_PalmYoung` | young feather palm 1.5–2.5 m | 0.4k |
| `PL_Shrub` | broadleaf shrub ~1.5 m | 0.6k |
| `PL_IvyDrape_{XS,S,M,L}{A,B}` | ivy curtain over a ledge: 8 strands on 128 u of edge, falls ~70 / 150 / 235 / 330 u | 0.4–4.2k |
| `PL_IvyClimb_{1,2,3}{A,B}` | ivy climbing a wall face from its foot, 1 / 1.6 / 2.4 cells high, 256 u wide | 0.8–6.3k |
| `PL_IvyWrap_{1,2}{A,B}` | vine spiralling up a column, .8 / 1 cell | 0.2–0.6k |
| `PL_IvyCover_{A,B,C}` | creeping patch on a terrace top, ~1.5 cells across | 1.8–1.9k |

Actual counts are in `plants.json`.

**How the ivy library is made (Skyrim practice).** Skyrim does not grow ivy per scene: it places
a few ivy statics made for its modular kit. Here, each ivy op has a **template** built from
this kit's own modules:
- a ledge of `MK_Platform_TS` over `MK_Platform_S`;
- a wall of `MK_Wall`;
- a `MK_Column` stack;
- a top of `MK_Platform_T`.

The variants are grown once on the template by the same stem grower used for hero ivy. Stems
creep, branch, turn onto faces, wrap convex edges and hang free with sway. Leaves are built the
way Skyrim builds foliage, not one by one:
- along attached stretches, a **sprig card** every ~18 u: a folded quad (4 tris) carrying an
  atlas slot painted with a whole sprig of ~25 overlapping leaves on a stem (`ivy_cluster_a`,
  `_b`, `_young` near the tips), tilted off the wall and spun around the growth direction;
- down hanging stretches, a **strand ribbon**: one square strand card (`ivy_strand_a`, `_b`:
  a stem with alternating drooping leaves, continuous top and bottom) every ~28 u, twisting
  slowly so curtains are not flat;
- bark tubes (3 sides) only on main runs; side branches are hidden under their cards.
The presets live in `IVY` (`card`, `card_step`, `card_p`, `strand_w`). Expect ~20x fewer
triangles than modelled leaves for the same coverage. Each piece is saved with its origin at a measured
**anchor**: the ledge edge at top height, the wall foot, the column axis foot, or the top
surface. Because kit modules share dimensions, a piece fits every ledge, wall or column of the
kit. A new kit with different module sizes needs its own templates: add them in
`ivy_library()`.

`--ivy lush` (or `game`, with about half the leaves) grows unique ivy across the whole scene
instead, as `IV_i_j` cluster statics. Use it only for a hero vista where instancing would show.

## Spec

`dressing_spec.json`: lengths in cells; `seed` per op for repeatable variation.

```json
{"_doc": "where the jungle presses in, what is kept clear, and why",
 "ops": [
  {"op": "drape",  "from": [-1.45, 9.08, 5.95], "to": [1.45, 9.08, 5.95], "out": [0, -1], "length": [0.5, 1.1], "density": 24, "seed": 101},
  {"op": "climb",  "at": [-3.0, 15.25], "z": "ground", "face": [0, 1], "height": 2.4, "stems": 7, "spread": 1.2},
  {"op": "wrap",   "at": [-11.35, -4.35], "z": 0.95, "height": 0.9},
  {"op": "cover",  "box": [-12, 3, 1.4, -7, 7, 2.0], "density": 1.4},
  {"op": "scatter","box": [-14, -8, -0.2, 14, 21, 0.3], "where": "wall_foot", "count": 170,
                   "plants": {"PL_Fern": 4, "PL_GrassTuft": 3, "PL_Palmetto": 1}, "scale": [0.8, 1.25]},
  {"op": "place",  "plant": "PL_PalmYoung", "at": [0.05, 1.0], "r": 20, "s": 1.35}
 ]}
```

| Op | Instanced behaviour |
|---|---|
| `drape` | Along the ledge `from`→`to` (z = the ledge's top level), facing `out`. Pieces are stratified along the edge, enough to cover it and to give `density` strands per cell. At each one the tool measures the drop below the edge and picks only variants that fit it: a curtain never hangs into the tier below. `length` [min, max] chooses short, medium or long. |
| `climb` | Finds the wall facing `face` from `at` (z a level, or `"ground"`), measures the clear height of that face, and places `stems/5` climbers spread over `spread`. Each is the variant nearest `height` that fits under the wall top, scaled ±15%. |
| `wrap` | Column vine, snapped to the axis of the column nearest `at` (within 64 u, same level), height-matched, random turn. With no column there it becomes a climb up the nearest face. |
| `cover` | Patches on top surfaces in `box`, `density` seeds per cell², random turn. |
| `scatter` | Library plants on surface points: `where` is `wall_foot` (inside corners against walls), `ground`, `top` or `any`. |
| `place` | One plant; `[x, y]` drops it onto whatever surface is below. |

## Authoring with intent

Decide the story first and write it in `_doc`:
- where the jungle presses in (shaded north faces, the back of the site, neglected terraces);
- what people keep clear (stairs, thresholds, the plaza, roofs in use).

Then dress:

1. **Drapes** on the ledges the reference shows green, with dense curtains where the image does.
2. **Climbs** up shaded faces from the ground, and from terrace levels against higher walls.
3. **Wraps** on a few columns, not all.
4. **Covers** on neglected tops, finished with drapes on their edges.
5. **Scatter** ferns and tufts into terrace tops, roofs and riprap. Nothing on the terrain:
   ground cover is the landscape's job (spec `"ground_plants": 1` allows it if ever needed).
6. **Single plants** at gates, stair heads and focal points.

Review with renders against the reference and close up:
- no curtain cut by a tier;
- no climber floating past a wall top;
- nothing blocking a doorway or a stair;
- density reads like the image at 20 m.

**Amount.** `"amount": {"all": 1, "drape": 1, "climb": 1, "wrap": 1, "cover": 1, "scatter": 1}`
at the top of the spec (or `--amount all=1.2,drape=.5` on `plants.py` / `build.py`) scales every
authored op's density: 0 none, 1 as authored. For drapes it also scales curtain length (more =
hangs lower) and, below 1, drops whole curtains.

**Overgrowth.** After the authored ops, an overgrowth pass makes the buildings completely
overgrown at 100%: dense covers (`cover_density` 14) plus `top_scatter` ferns and tufts on
every terrace top and roof, long drapes on every exposed ledge with room below, eight-stem
climbers up every wall and every terrace face (rooted on the tier below), wraps on columns, and
plants rooted in riprap. Nothing is placed on the terrain. Each candidate is scored for
wildness (large-scale noise, the wet side, height) and ranked. Every ref carries a rank `k`:
authored refs in [0, `authored_at`), and overgrowth refs above, wildest first. On jungle_city
that is ~230 authored refs (0.2M triangles) and ~7.7k at 100% (~10M triangles summed over the
whole city; the game only draws what is in view in the loaded cells, so 100% is shippable). The
spec's `"overgrow": {"on": 1, "authored_at": .3, "drape": 1, "climb": 1, "cover": 1, "wrap": 1,
"scatter": 1, "cover_density": 14, "top_scatter": 5}` sets it (`--overgrow 0` turns it off).
The viewer's Plants slider shows the refs with `k` below its value, starting at `authored_at`.
`assemble.py --plants=0.6` exports the same set.

Plant counts are cheap because of instancing. Alpha overdraw is the cost, so avoid dense leaf
stacks in front of the camera's usual path.

## Skyrim

- Each `PL_*` becomes one STAT (FLOR for harvestables) NIF:
  - alpha test 128, two-sided leaves, vertex colours on;
  - `SLSF2_Tree_Anim` only for trees. Ivy uses no wind.
- `plants_layout.json` refs become placements (`assemble.py` adds them to `placements.csv`).
- No collision. For large shrubs, add a cheap bhkSphere only if the player must not walk into
  them.
