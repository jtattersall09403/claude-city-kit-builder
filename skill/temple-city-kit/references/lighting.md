# Exterior lighting points

The kit does not ship lights or fixtures. It records **where** light fixtures go and **what
kind** each one is. The project agent, which has the Skyrim assets, then turns each point into
a real fixture and a light record. This keeps the kit free of game assets, and puts every lamp
in a place the architecture gives it: beside a door, on a gate pier, on a post cap, under a hall
roof, round a dais.

## 1. Light sockets on the pieces

A light socket is an ordinary socket with a `light` kind instead of a `piece`. Its position
is the mount point on the stone, and its rotation is the direction the fixture faces.

| Piece | Socket | Kind | Mount |
|---|---|---|---|
| `MK_WallDoor`, `_Carved`, `_Corbel` | `light_L`, `light_R` | `sconce_wall` | (∓96, 0, 150): the wall face beside each jamb, at head height |
| `MK_Gate_Carved`, `_Corbel` | `light_L`, `light_R` | `sconce_wall` | (∓144, 0, 160) on each pier's passage face, facing into the passage |
| `MK_ParapetPost` | `light` | `brazier_post` | (0, 0, 90): the post's cap |
| `MK_Roof` | `light` | `lamp_hanging` | (0, 0, 0): the slab's underside |

`references/kit_catalog.md` lists them all. A new piece that a fixture would naturally sit on
gets a light socket too (`references/piece_authoring.md` §4).

## 2. Choosing the points: `lights()`

`save()` calls `lights()` with default rules, unless the layout called it first. Call it
yourself before `save()` to change the rules:

```python
lights(doors="both", gates=True, posts=3.0, halls=True, daises=4)
```

| Argument | Rule |
|---|---|
| `doors` | `"both"`: a sconce either side of every doorway. `"one"`: the left only. `"none"`: no door sconces. |
| `gates` | Sconces on both piers of every town gate. These are the place's key lights and cast shadows. |
| `posts` | A fire bowl on every parapet post at a stair head, plus any other post at least `posts` cells from every light already chosen. `0` gives stair heads only; `None` gives no post bowls. |
| `halls` | A hanging lamp under every other roof cell of each pavilion. |
| `daises` | 0–4 standing braziers on the diagonals round each dais, just outside its lowest ring. |

Add a single point anywhere with:

```python
light(kind, x, y, z, r)        # units, layout-local
```

Use it for a focal shrine or a lone fire. `save(lit=False)` writes no points at all.

The kinds and their defaults:

| Kind | Radius (u) | Colour | Shadow |
|---|---|---|---|
| `sconce_wall` | 384 | warm torch (255, 168, 92) | no |
| `brazier_post` | 512 | fire (255, 150, 70) | no |
| `brazier_standing` | 768 | fire | yes |
| `lamp_hanging` | 448 | lamp (255, 186, 120) | no |

These are suggestions for the light record; the project's own LIGH records decide.

## 3. `lights.json`

`save()` writes `lights.json` beside `layout.json`, one entry per point:

```json
{"kind": "sconce_wall", "x": -864.0, "y": 1024.0, "z": 585.2, "r": 0,
 "radius": 384, "color": [255, 168, 92], "shadow": false, "host": 11, "socket": "light_L"}
```

- Positions are layout-local units, like the refs.
- `r` is the CCW facing of the mount.
- `host` is the index of the ref it hangs on in `layout.json`, and `socket` names the socket.
  Points from dais or hand rules have no host.

The viewer shows the points as small glowing balls coloured by kind, with a stem to the mount
(the **Lights** button; `lit=0` hides them). Check that none floats in the air, sits inside
stone or blocks a doorway.

## 4. Into the game: `lights_map.json`

Copy `lights_map.example.json` to `<place>/viewer/lights_map.json` once per project and fill it
in from the project's assets:

```json
{"sconce_wall": {"model": "<fixture .nif or EditorID>", "light": "<LIGH EditorID>", "offset": [0, -12, 0]}}
```

- `model` is the fixture: a wall sconce, a fire bowl, a standing brazier or a hanging lamp.
- `light` is the LIGH record placed with it.
- `offset` moves the fixture origin from the mount point, in the mount's frame. Negative y is
  out from the wall.

`assemble.py` then writes two rows per point into `placements.csv`, fixture and light, in world
units with the CK rotation. A kind missing from the map is written as `LIGHT_<kind>` for the
dressing agent to resolve.

## 5. Budget

Skyrim SE with Community Shaders (light limit fix and clustered lighting) handles many
non-shadow point lights cheaply. **Shadow-casting lights are the cost**: the engine renders
only a handful at once (about 4 by default).

- Keep shadows for the few key lights: gate sconces and standing braziers. The defaults give
  8 shadow lights in the jungle city, spread far enough apart that only a few are near the
  camera at once.
- Everything else is non-shadow.
- A whole city gets 40–80 points. The jungle city has 62.
- On the target machine (a T4-class GPU) that is comfortable. Thin it with `doors="one"` or a
  larger `posts` spacing if a dense view drops frames.
- Flicker and the light's fade distance belong to the LIGH record, not the kit.
