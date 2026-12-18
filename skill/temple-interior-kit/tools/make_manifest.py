"""Write assets/kit/kit.json: one machine-readable description of the interior kit (pieces, sizes,
snap rules, anchors, collision boxes, the game files and the sculpt's materials) for importers and
for agents. Run it after make_game.py and make_nif.py: each piece's game entry comes from
<kit>/game/game_stats.json.

  python3 make_manifest.py <kit dir>
"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from make_nif import VARIANTS

kit = sys.argv[1]
stats = json.load(open(os.path.join(kit, "kit_stats.json")))
col = json.load(open(os.path.join(kit, "collision.json")))
game = json.load(open(os.path.join(kit, "game", "game_stats.json")))
WALL = "origin on the midpoint of a cell edge (x or y a multiple of 256, the other 128 + n*256), z = level*304; rot 0/90/180/270 so the face looks into the room (S side of a cell 0, E 90, N 180, W 270 = -90)"
SNAP = [
 ("MKI_WallDoor", "as MKI_Wall; the room side of the exterior MK_WallDoor with the same frame suffix (_Carved, _Corbel, none = plain)"),
 ("MKI_WallHigh", "as MKI_Wall, on every level of a hall above its first"),
 ("MKI_Wall", WALL),
 ("MKI_Vault", "as MKI_Wall, on the top level of a hall, on the two sides its vault springs from"),
 ("MKI_Rail", "origin on the midpoint of a cell edge, z = level*304 of the gallery floor; rotation as a wall on that side of the gallery cell (the post is then at the start of each edge going round the gallery)"),
 ("MKI_DoorStone", "on its MKI_WallDoor's socket 'door': local (-50, 12, 16) of the doorway, same rotation"),
 ("MKI_DoorPlank", "on its MKI_WallDoor's socket 'door': local (-50, 12, 16) of the doorway, same rotation"),
 ("MKI_PierWarden", "origin on a grid vertex, z = level*304 of a hall floor; rotation 0 or 90 (warden faces +-Y)"),
 ("MKI_Pier", "origin on a grid vertex (x, y multiples of 256), z = level*304; any rotation of 90; one per level stacked for a hall column"),
 ("MKI_SerpentColumn", "origin on a grid vertex, z = level*304 of a hall floor; any rotation of 90; MKI_Pier stacks above"),
 ("MKI_SerpentGuardian", "free on a hall floor, facing +Y at rot 0; in pairs either side of a stele or door"),
 ("MKI_HistStele", "free on a hall floor, faces +-Y"),
 ("MKI_PoolKerb", "origin on the midpoint of a cell edge, z = level*304; the sunk pool cell on its +Y side"),
 ("MKI_Slab", "origin on a cell centre (128 + n*256), z = level*304 (floor); z = level*304 - 48 for a sunk pool; rotation always 0"),
 ("MKI_Stair", "origin on the centre of the first of its two cells, z = level*304; rot 0 ascends +Y (N), 90 W, 180 S, 270 E; leave the slabs above BOTH cells out (the well)"),
]
MATS = [("Masonry", "masonry", "ashlar courses, piers, steps"),
        ("Paving", "paving", "floor flags, treads, coping"),
        ("Trim", "trim", "door stops and small trims"),
        ("Accent", "accent", "fitted accent panels"),
        ("RoofCap", "roofcap", "(exterior set; unused inside)"),
        ("Wood", "wood", "long grain of joists, posts, plates, wainscot, door planks; along each member"),
        ("Monolith", "monolith", "single dressed stones: jambs, lintels, capitals, girders, shafts"),
        ("Mortar", "mortar", "joint packing inside the carved joints"),
        ("Carved", "carved", "the exterior carved atlas (door, jamb, lintel, boss, tympanum, warden pier)"),
        ("Rubble", "rubble", "(exterior set; unused inside)"),
        ("Plaster", "plaster", "lime plaster and limewash"),
        ("Paint", "paint", "painted bands; fade variants paint_faded, paint_ghost"),
        ("IntCarved", "icarved", "the interior carved atlas (glyphs, roots, eggs, scales, Hist roundel, stele); fade variants icarved_faded, icarved_ghost"),
        ("Scales", "scales", "serpent skin on the serpent statues"),
        ("WoodEnd", "woodend", "end grain: the sawn or axed ends of timber members (heart at the tile centre)")]
pieces = {}
for name, st in stats.items():
    boxes = []
    for h in col.get(name, []):
        xs, ys, zs = zip(*h)
        box = len({(x, y, z) for x, y, z in h}) == 8 and all(
            (x in (min(xs), max(xs)) and y in (min(ys), max(ys)) and z in (min(zs), max(zs))) for x, y, z in h)
        boxes.append({"type": "box", "min": [min(xs), min(ys), min(zs)], "max": [max(xs), max(ys), max(zs)]} if box
                     else {"type": "convex", "points": h})
    g, low = game[name], name.lower()
    matfile = {m: f for m, f, _ in json.load(open(os.path.join(kit, "materials.json")))}
    tx = lambda m, v="": VARIANTS.get(v, {}).get(m, matfile[m])
    pieces[name] = {
        "desc": st["desc"], "dims_units": st["dims_units"],
        "game": {"nif": f"meshes/mki/{low}.nif", "tris": g["tris"], "draw_calls": g["shapes"],
                 "tris_by_material": g["tris_by_material"],
                 "textures": sorted({f"textures/mki/{tx(m)}{s_}.dds" for m in g["tris_by_material"] for s_ in ("", "_n")}),
                 "variants": {v: {"nif": f"meshes/mki/{low}__{v}.nif",
                                  "albedo": sorted({f"textures/mki/{tx(m, v)}.dds" for m in g["tris_by_material"]
                                                    if m in VARIANTS[v]})}
                              for v in g.get("variants", [])}},
        "files": {"nif": f"nif/{low}.nif", "game_mesh": f"game/{name}.glb",
                  "sculpt": [f"{name}.glb", f"{name}.fbx", f"{name}.obj"], "sculpt_tris": st["tris"],
                  "blockout": f"lod/{name}_LOD.glb", "collision_mesh": f"col/{name}_COL.glb"},
        "snap": next((t for b, t in SNAP if name.startswith(b)), ""), "anchors": st.get("anchors", []),
        "materials": st.get("materials", []),
        "collision": boxes,
    }
out = {
 "kit": "temple-city interior kit (MKI)", "units": "Skyrim units (1 u = 1.428 cm), Z up",
 "grid": 256, "subgrid": 64, "storey_pitch": 304, "clear_height": 256, "slab": 48, "doorway": [104, 172],
 "wall_thickness": 32,
 "wall_styles": {"carved": "", "plain": "Plain", "stucco": "Stucco", "timber": "Timber", "niche": "Niche"},
 "wall_style_rule": "MKI_Wall + suffix and MKI_WallDoor + suffix; a room uses one style, any two styles back each other",
 "rotation": "degrees about Z, counter-clockwise seen from above (CSV also gives Skyrim's clockwise value)",
 "anchor_facing": "degrees CCW from the piece's local +Y; null = no direction",
 "exterior_match": "a room of w x d cells is the inside of an exterior building of w x d cells: interior wall faces sit 32u inside the grid line, exactly where the exterior MK_Wall's back is, so the clear floor is (256w - 64) x (256d - 64)",
 "game_mesh": "each piece is a few thousand triangles laid onto the detailed sculpt, one shape (one draw call) per kit material, textured with the kit's shared tiling materials (textures/mki/<material>.dds and <material>_n.dds, specular in the normal's alpha) and ambient occlusion in its vertex colours",
 "paint_variants": "pieces with Paint or IntCarved faces also ship as <piece>__faded and <piece>__ghost NIFs: the same mesh naming the faded paint textures",
 "sculpt_materials": [{"slot": i, "name": n, "png": f"{f}.png", "png_normal": f"{f}_n.png", "use": u}
                      for i, (n, f, u) in enumerate(MATS)],
 "pieces": pieces,
}
json.dump(out, open(os.path.join(kit, "kit.json"), "w"), indent=1)
print("kit.json:", len(pieces), "pieces")
