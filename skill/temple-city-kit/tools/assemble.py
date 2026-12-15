"""Assemble the place in Blender from kit.blend + layout.json (linked duplicates), and write
placements.csv for the Creation Kit.

    python3 assemble.py <kit_dir> <layout.json> <out_dir>

placements.csv: one row per reference, in Skyrim WORLD units:
    ref, model, pos_x, pos_y, pos_z, rot_z_deg_ccw, ck_rot_z (clockwise, as the CK wants), scale
Kit pieces come from layout.json. Plant refs come from <layout dir>/plants/plants_layout.json and
the ivy library from <layout dir>/plants/lib when present. Weathering, moss and grown-ivy
clusters (WX_/MX_/IV_) are unique statics at the local origin.
With terrain (<layout dir>/terrain_site.json, written by citylib), local coordinates are turned
into world ones with the site transform (x, y, rot, datum); without it, local = world.
"""
import bpy, json, math, csv, os, sys
kit, lay, out = (os.path.abspath(x) for x in sys.argv[-3:])
os.makedirs(out, exist_ok=True)
bpy.ops.wm.open_mainfile(filepath=os.path.join(kit, "kit.blend"))
layout = json.load(open(lay))
here = os.path.dirname(lay)
meshes = {o.name: o.data for o in bpy.data.objects if o.type == "MESH"}
for o in list(bpy.data.objects):
    bpy.data.objects.remove(o)
col = bpy.data.collections.new("Place"); bpy.context.scene.collection.children.link(col)
for i, r in enumerate(layout):
    ob = bpy.data.objects.new(f"{r['p']}_{i:04d}", meshes[r["p"]])
    ob.location = (r["x"], r["y"], r["z"]); ob.rotation_euler = (0, 0, math.radians(r["r"]))
    ob.scale = (r["s"],) * 3
    col.objects.link(ob)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, "place.blend"))

# site transform (local -> world)
sx = sy = rot = datum = 0.0
ts = os.path.join(here, "terrain_site.json")
if os.path.exists(ts):
    t = json.load(open(ts))
    site = json.load(open(t["terrain"])).get("site", {})
    sx, sy, rot, datum = site.get("x", 0.0), site.get("y", 0.0), site.get("rot", 0.0), t.get("datum", 0.0)
ca, sa = math.cos(math.radians(rot)), math.sin(math.radians(rot))


def world(r):
    return (round(sx + ca * r["x"] - sa * r["y"], 2), round(sy + sa * r["x"] + ca * r["y"], 2),
            round(datum + r["z"], 2), round((r["r"] + rot) % 360, 2))


rows = [(r["p"], r) for r in layout]
pl = os.path.join(here, "plants", "plants_layout.json")
if os.path.exists(pl):
    rows += [(r["p"], r) for r in json.load(open(pl))]
for d, pre in ((os.path.join(here, "weather"), ("WX_", "MX_")), (os.path.join(here, "plants"), ("IV_",))):
    if os.path.isdir(d):
        rows += [(f.split(".")[0], {"x": 0, "y": 0, "z": 0, "r": 0, "s": 1}) for f in sorted(os.listdir(d))
                 if f.startswith(pre) and f.endswith(".gltf.json")]
with open(os.path.join(out, "placements.csv"), "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["ref", "model", "pos_x", "pos_y", "pos_z", "rot_z_deg_ccw", "ck_rot_z", "scale"])
    for i, (p, r) in enumerate(rows):
        x, y, z, rr = world(r)
        w.writerow([i, p + ".nif", x, y, z, rr, round((360 - rr) % 360, 2), r.get("s", 1)])
print("placed", len(layout), "kit refs;", len(rows), "rows in placements.csv")
