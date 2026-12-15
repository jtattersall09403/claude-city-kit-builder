"""Assemble the city in Blender from kit/kit.blend + viewer/layout.json (linked duplicates),
and write city_placements.csv (Skyrim units, Z-rotation in degrees, uniform scale)."""
import bpy, json, math, csv, os
root = os.path.abspath(".")
bpy.ops.wm.open_mainfile(filepath=os.path.join(root, "kit/kit.blend"))
layout = json.load(open(os.path.join(root, "viewer/layout.json")))
meshes = {o.name: o.data for o in bpy.data.objects if o.type == "MESH"}
for o in list(bpy.data.objects):
    bpy.data.objects.remove(o)
col = bpy.data.collections.new("City"); bpy.context.scene.collection.children.link(col)
for i, r in enumerate(layout):
    ob = bpy.data.objects.new(f"{r['p']}_{i:04d}", meshes[r["p"]])
    ob.location = (r["x"], r["y"], r["z"]); ob.rotation_euler = (0, 0, math.radians(r["r"]))
    ob.scale = (r["s"],) * 3
    col.objects.link(ob)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(root, "city.blend"))
with open(os.path.join(root, "city_placements.csv"), "w", newline="") as f:
    w = csv.writer(f); w.writerow(["ref", "model", "pos_x", "pos_y", "pos_z", "rot_z_deg", "scale"])
    for i, r in enumerate(layout):
        w.writerow([i, r["p"] + ".nif", r["x"], r["y"], r["z"], r["r"], r["s"]])
print("placed", len(layout))
