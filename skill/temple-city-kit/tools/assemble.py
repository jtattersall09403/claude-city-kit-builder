"""Assemble the place in Blender from kit.blend + layout.json (linked duplicates), and write
placements.csv (Skyrim units, Z rotation in degrees, uniform scale) for the Creation Kit.

    python3 assemble.py <kit_dir> <layout.json> <out_dir>
"""
import bpy, json, math, csv, os, sys
kit, lay, out = (os.path.abspath(x) for x in sys.argv[-3:])
os.makedirs(out, exist_ok=True)
bpy.ops.wm.open_mainfile(filepath=os.path.join(kit, "kit.blend"))
layout = json.load(open(lay))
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
with open(os.path.join(out, "placements.csv"), "w", newline="") as f:
    w = csv.writer(f); w.writerow(["ref", "model", "pos_x", "pos_y", "pos_z", "rot_z_deg_ccw", "scale"])
    for i, r in enumerate(layout):
        w.writerow([i, r["p"] + ".nif", r["x"], r["y"], r["z"], r["r"], r["s"]])
print("placed", len(layout))
