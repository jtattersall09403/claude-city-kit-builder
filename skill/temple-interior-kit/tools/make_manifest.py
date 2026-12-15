"""Write assets/kit/kit.json: one machine-readable description of the interior kit (pieces, sizes,
snap rules, anchors, collision boxes, materials and texture files) for importers and for agents.

  python3 make_manifest.py <kit dir>
"""
import json, os, sys

kit = sys.argv[1]
stats = json.load(open(os.path.join(kit, "kit_stats.json")))
col = json.load(open(os.path.join(kit, "collision.json")))
WALL = "origin on the midpoint of a cell edge (x or y a multiple of 256, the other 128 + n*256), z = level*304; rot 0/90/180/270 so the face looks into the room (S side of a cell 0, E 90, N 180, W 270 = -90)"
SNAP = [
 ("MKI_WallDoor", "as MKI_Wall"),
 ("MKI_WallHigh", "as MKI_Wall, on every level of a hall above its first"),
 ("MKI_Wall", WALL),
 ("MKI_Vault", "as MKI_Wall, on the top level of a hall, on the two sides its vault springs from"),
 ("MKI_Rail", "origin on the midpoint of a cell edge, z = level*304 of the gallery floor; rotation as a wall on that side of the gallery cell (the post is then at the start of each edge going round the gallery)"),
 ("MKI_Door", "same position and rotation as its MKI_WallDoor"),
 ("MKI_Pier", "origin on a grid vertex (x, y multiples of 256), z = level*304; any rotation of 90; one per level stacked for a hall column"),
 ("MKI_Slab", "origin on a cell centre (128 + n*256), z = level*304 (floor) ; z = level*304 - 48 for a sunk pool; rotation always 0"),
 ("MKI_Stair", "origin on the centre of the first of its two cells, z = level*304; rot 0 ascends +Y (N), 90 W, 180 S, 270 E; leave the slab above the SECOND cell out"),
]
MATS = [("IntStone", "int_stone", "wall ashlar, piers, steps; world box projection"),
        ("IntFloor", "int_floor", "floor inlay; cell edge at u,v = .5"),
        ("IntFrieze", "int_frieze", "glyph band; tiles along u, fitted to the band height"),
        ("IntRelief", "int_relief", "carved sun-serpent panel; fitted 0..1"),
        ("IntCeiling", "int_ceiling", "stucco between the joists"),
        ("IntWood", "int_wood", "joists and door planks; grain along v"),
        ("IntPaint", "int_paint", "painted dado; tiles along u, fitted to the band height"),
        ("IntMetal", "int_metal", "gilded bronze bands, boss, door straps")]
pieces = {}
for name, st in stats.items():
    boxes = []
    for h in col.get(name, []):
        xs, ys, zs = zip(*h)
        box = len({(x, y, z) for x, y, z in h}) == 8 and all(
            (x in (min(xs), max(xs)) and y in (min(ys), max(ys)) and z in (min(zs), max(zs))) for x, y, z in h)
        boxes.append({"type": "box", "min": [min(xs), min(ys), min(zs)], "max": [max(xs), max(ys), max(zs)]} if box
                     else {"type": "convex", "points": h})
    pieces[name] = {
        "desc": st["desc"], "dims_units": st["dims_units"], "tris": st["tris"], "tris_lod": st["tris_lod"],
        "files": {"render": [f"{name}.glb", f"{name}.fbx", f"{name}.obj"], "lod": f"lod/{name}_LOD.glb",
                  "collision_mesh": f"col/{name}_COL.glb"},
        "nif": f"meshes/mki/{name.lower()}.nif",
        "nif_file": f"nif/{name.lower()}.nif" if os.path.exists(os.path.join(kit, "nif", name.lower() + ".nif")) else None, "snap": next((t for b, t in SNAP if name.startswith(b)), ""), "anchors": st.get("anchors", []),
        "collision": boxes,
    }
out = {
 "kit": "temple-city interior kit (MKI)", "units": "Skyrim units (1 u = 1.428 cm), Z up",
 "grid": 256, "subgrid": 64, "storey_pitch": 304, "clear_height": 256, "slab": 48, "doorway": [96, 168],
 "wall_thickness": 32,
 "wall_styles": {"carved": "", "plain": "Plain", "stucco": "Stucco", "timber": "Timber", "niche": "Niche"},
 "wall_style_rule": "MKI_Wall + suffix and MKI_WallDoor + suffix; a room uses one style, any two styles back each other",
 "rotation": "degrees about Z, counter-clockwise seen from above (CSV also gives Skyrim's clockwise value)",
 "anchor_facing": "degrees CCW from the piece's local +Y; null = no direction",
 "exterior_match": "a room of w x d cells is the inside of an exterior building of w x d cells: interior wall faces sit 32u inside the grid line, exactly where the exterior MK_Wall's back is, so the clear floor is (256w - 64) x (256d - 64)",
 "materials": [{"slot": i, "name": n, "png": f"{f}.png", "png_normal": f"{f}_n.png", "dds": f"textures/mki/mki_{f}.dds",
                "dds_normal": f"textures/mki/mki_{f}_n.dds", "use": u} for i, (n, f, u) in enumerate(MATS)],
 "pieces": pieces,
}
json.dump(out, open(os.path.join(kit, "kit.json"), "w"), indent=1)
print("kit.json:", len(pieces), "pieces")
