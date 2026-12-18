"""Assemble the place in Blender from kit.blend + layout.json (linked duplicates), and write
placements.csv for the Creation Kit.

    python3 assemble.py <kit_dir> <layout.json> <out_dir> [--plants=0.3] [--moss=0.35]

--plants / --moss: the amounts to ship, on the viewer sliders' 0-1 scale (default: the authored
amounts recorded in plants.json / weathering.json). Plant refs with rank k >= plants are left
out; the extra moss clusters (MXo_) are shipped only when moss is above the authored amount.

With <out_dir>/merged.json (merge_place.py, run first into the same out_dir), the kit refs it merged
are written as one row per cluster (model <cluster>.nif at the cluster origin) instead of one per
piece; the refs it kept separate (doors) stay as they are.

placements.csv: one row per reference, in Skyrim WORLD units:
    ref, model, pos_x, pos_y, pos_z, rot_z_deg_ccw, ck_rot_z (clockwise, as the CK wants), scale
Kit pieces come from layout.json. Plant refs come from <layout dir>/plants/plants_layout.json and
the ivy library from <layout dir>/plants/lib when present; light points from lights.json
(mapped to real fixtures by lights_map.json, see below). Weathering, moss and grown-ivy
clusters (WX_/MX_/IV_) are unique statics at the local origin.
With terrain (<layout dir>/terrain_site.json, written by citylib), local coordinates are turned
into world ones with the site transform (x, y, rot, datum); without it, local = world.
"""
import bpy, json, math, csv, os, sys
OPT = dict(a_.lstrip("-").split("=", 1) for a_ in sys.argv if a_.startswith(("--plants=", "--moss=")))
POS = [a_ for a_ in sys.argv[sys.argv.index("--") + 1:] if not a_.startswith("--")] if "--" in sys.argv \
    else [a_ for a_ in sys.argv[1:] if not a_.startswith("--")]
kit, lay, out = (os.path.abspath(x) for x in POS[-3:])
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


mj = os.path.join(out, "merged.json")
merged = json.load(open(mj))["clusters"] if os.path.exists(mj) else {}
gone = {i for c in merged.values() for i in c["refs"]}
rows = [(r["p"], r) for i, r in enumerate(layout) if i not in gone]
rows += [(n + ".nif", {"x": c["origin"][0], "y": c["origin"][1], "z": c["origin"][2], "r": 0, "s": 1})
         for n, c in sorted(merged.items())]
pl = os.path.join(here, "plants", "plants_layout.json")
def _authored(path, key, dflt):
    try:
        return json.load(open(path)).get(key, dflt)
    except (OSError, ValueError):
        return dflt


P_AMT = float(OPT.get("plants", _authored(os.path.join(here, "plants", "plants.json"), "authored_at", 1.0)))
M_AT = _authored(os.path.join(here, "weather", "weathering.json"), "moss_authored_at", 1.0)
M_AMT = float(OPT.get("moss", M_AT))
if os.path.exists(pl):
    rows += [(r["p"], r) for r in json.load(open(pl)) if r.get("k", 0) < P_AMT]
for d, pre in ((os.path.join(here, "weather"), ("WX_", "MX_") + (("MXo_",) if M_AMT > M_AT else ())),
               (os.path.join(here, "plants"), ("IV_",))):
    if os.path.isdir(d):
        rows += [(f.split(".")[0], {"x": 0, "y": 0, "z": 0, "r": 0, "s": 1}) for f in sorted(os.listdir(d))
                 if f.startswith(pre) and f.endswith(".gltf.json")]
# light points (citylib lights() -> lights.json). <layout dir>/lights_map.json, written once per
# project from its own Skyrim assets, maps each kind to a fixture model and a LIGH record:
#   {"sconce_wall": {"model": "<fixture .nif or EditorID>", "light": "<LIGH EditorID>",
#                    "offset": [0, -18, 0]}, ...}      offset: fixture origin from the mount (local)
# Unmapped kinds are written as LIGHT_<kind> rows for the dressing agent to resolve.
lp, mp = os.path.join(here, "lights.json"), os.path.join(here, "lights_map.json")
LMAP = json.load(open(mp)) if os.path.exists(mp) else {}
if os.path.exists(lp):
    for L in json.load(open(lp)):
        m = LMAP.get(L["kind"], {})
        ox, oy, oz = m.get("offset", (0, 0, 0)); a_ = math.radians(L["r"])
        P = {"x": L["x"] + ox * math.cos(a_) - oy * math.sin(a_), "y": L["y"] + ox * math.sin(a_) + oy * math.cos(a_),
             "z": L["z"] + oz, "r": L["r"], "s": 1}
        rows.append((m.get("model", "LIGHT_" + L["kind"]), P))
        if m.get("light"):
            rows.append((m["light"], P))
with open(os.path.join(out, "placements.csv"), "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["ref", "model", "pos_x", "pos_y", "pos_z", "rot_z_deg_ccw", "ck_rot_z", "scale"])
    for i, (p, r) in enumerate(rows):
        x, y, z, rr = world(r)
        model = p if (p.endswith(".nif") or p.startswith("LIGHT_") or not p.startswith(("MK_", "PL_", "WX_", "MX_", "IV_"))) else p + ".nif"
        w.writerow([i, model, x, y, z, rr, round((360 - rr) % 360, 2), r.get("s", 1)])
print("placed", len(layout), "kit refs" + (f" ({len(gone)} of them in {len(merged)} merged clusters)" if merged else "")
      + ";", len(rows), "rows in placements.csv")
