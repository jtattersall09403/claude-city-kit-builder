# Weathering

Weathering is a layer over the placed scene. It never changes a kit piece, so shared meshes stay
shared. It has two parts:

1. **Geometry wear in the kit itself.** This is the same on every copy of a piece and is part of
   its authoring (`piece_authoring.md` §5): chips, cracks, set-back stones, cut joints, pillowed
   faces.
2. **The scene layer, made per place** by `tools/weathering.py`: non-repeating world-space wear
   decals plus real moss geometry. No two walls look alike, because the level and the noise are
   sampled in world space.

```bash
python3 tools/weathering.py --kit assets/kit --tex assets/textures --layout <layout.json> \
    --spec <place>/weather_spec.json --out <place>/viewer/weather [--ground terrain_local.npz] [--fbx]
```

`build.py` runs it with the right ground.

## The spec: where the place is worn and why

`weather_spec.json` is written by hand, with intent: decide how the place is used and exposed,
then say so. All lengths are in cells.

```json
{
 "_doc": "why: what is kept clean, what is abandoned, where water runs",
 "seed": 7,
 "level": 0.5,
 "noise": {"scale_cells": 4, "amount": 0.22},
 "climate": {"wet_dir": [0, 1, 0], "sun_dir": [-0.35, -0.55, 0.76]},
 "regions": [
  {"name": "ground band: splash-back, damp", "box": [-30,-30,-1, 30,30,0.45], "z_from": "ground", "level": 0.75, "falloff": 0.4},
  {"name": "north face: shaded, wet", "box": [-6,12,0, 6,19,4.6], "level": 0.85, "falloff": 1.5},
  {"name": "plaza: swept by foot traffic", "box": [-5,-3,1.4, 5,5,1.7], "level": 0.3, "falloff": 0.5}
 ],
 "pieces": {"MK_Roof": 0.12, "MK_DoorStone": -0.1},
 "refs": {"412": 0.95},
 "sources": {"soot": [{"at": [-10, -3.5, 1.2], "radius": 2.2}]},
 "layers": {"lichen": 0.7}
}
```

The level at a surface point is built up in this order:

1. **Base.** `level` is the global value: 0 pristine, .25 light, .5 medium, .75 heavy,
   1 abandoned ruin.
2. **Regions.** Each region blends toward its `level` inside its box. Outside the box the
   effect fades linearly over `falloff`, so later regions override earlier ones.
   `"z_from": "ground"` measures the box's z above the terrain, which suits a band at every
   wall foot.
3. **Pieces.** `pieces` adds an offset per piece type: roofs weather more, carved doors less.
4. **Refs.** `refs` sets the level of a single reference by its layout index.
5. **Noise.** Low-frequency noise of `scale_cells` and ±`amount` keeps uniform areas from
   looking uniform.

The other keys:
- `climate.wet_dir` is where rain and moisture come from. Facing it means wetter, so more
  algae and moss.
- `climate.sun_dir` drives bleaching and dry lichens.
- `sources.soot` adds soot around hearths and torches.
- `layers` multiplies the amount of each effect (0 turns it off): `drip, damp, blotch,
  lichen, calcite, soot, moss_film, wash, moss_corner, moss_joint, moss_crack, moss_mat,
  moss_chip`.
- `gain` holds the two master knobs, `{"wear": 1, "moss": 1}`: 0 none, 1 as authored, 2 double.
  `wear` scales every discolouration layer, `moss` every moss layer. The command-line
  `--wear` / `--moss` (also on `build.py`) override them, so a rebuild at another amount
  needs no spec edit: `build.py <place> --steps weather --moss 1.5`.
- `moss_over` (default 2.5) and `moss_authored_at` (default 0.35) build moss past the authored
  look. Each geometry-moss roll that passes at the authored chance makes an authored patch
  (`MX_` files); one that passes only at `moss_over` times the chance makes an extra patch
  (`MXo_` files). `weathering.json` records `moss_authored_at`, where the viewer's Moss slider
  starts. Below it the slider thins the authored patches; above it the extras grow in and a
  directional moss shader spreads over tops, ledges and shaded faces until every surface is
  covered at 100%. In the game that layer is the STAT's directional material (MATO).
- The Weathering slider thins whole stains live (0–100%) and darkens them up to 150%;
  `wear=` / `moss=` set the sliders from the URL.

## What it makes

For each sample on an exposed surface (spacing about 22 u) the tool measures:
- shelter under ledges;
- height above the local floor;
- facing;
- concavity;
- wetness.

From those it places the effects in the table below. They go into spatial clusters (6 × 6 cells
by default).

| Cluster | Content | Material |
|---|---|---|
| `WX_i_j` | Thin conforming decals: drip streaks under ledges, damp tide-lines at wall feet, discolouration blotches, algae, sun-bleach, lichens (orange crust on dry tops, pale crust on walls, grey-green leafy in shade), calcite runs, soot, moss film | `weather_atlas` (alpha blend) |
| `MX_i_j` | Real moss geometry: cushions in inside corners and chips, ropes along mortar joints (from `joints.json`) and cracks (from the kit's `features.json`), mats on ledges and roofs | `moss` + `moss_fringe` (alpha-tested fibre cards) |

How the moss is shaped:
- it conforms to the stone it sits on, including the displaced and pillowed surface
  (`Scene.conform` against the detailed mesh), so it follows contours instead of floating as
  flat cards;
- its tint depends on placement: deep olive when shaded or wet, yellow-green in sun, browning
  when dry.

## Judging it

Compare with photos of real ruined stone and with good game references, at arm's length and at
20 m:
- wear concentrates where water runs and lies: under ledges, at wall feet, on north faces;
- clean, used places stay clean;
- no effect repeats in a visible pattern;
- moss sits in joints, corners and on ledges, never painted across a clean block face;
- cracks belong to single stones (the kit confines them; check that decals don't contradict
  that);
- colours stay in the grey stone family. Bright lichen should be rare.

Tune the spec, not the code, for a place. Change the code only for something no spec value can
express, and then re-review the jungle example too.

## Skyrim

Export the clusters as static NIFs:
- decals: `NiAlphaProperty` with blend, plus the SLSF1 Decal and Dynamic_Decal flags;
- moss: alpha test 128, two-sided for the fringe material, vertex colours on.

They are unique per area but thin: roughly 1–2 M tris for a whole city, split by cell so they
cull. Give them no collision.
