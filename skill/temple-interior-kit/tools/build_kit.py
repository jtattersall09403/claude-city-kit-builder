"""Build kit pieces (render + LOD + collision) from the registry.

  python3 build_kit.py --out <kitdir> --tex <texdir> [--pieces mod.py ...] [--only A,B] [--skip-existing]

The interior pieces come from pieces_interior.py; extra pieces from modules given with --pieces.
A piece whose inputs (kitlib.py, its pieces module, this script, the height maps and JSON in
<texdir>) are unchanged since its last build is skipped; --force rebuilds it anyway. --stamp records
the current inputs as built without building (after a change known to leave the sculpts as they are).
--lod-only rebuilds just the block-outs (what make_game.py starts from), in seconds.
Outputs per piece in <kitdir>: NAME.{glb,gltf.json,obj,fbx}, lod/NAME_LOD.*, col/NAME_COL.{obj,fbx},
plus kit_stats.json and collision.json (merged with any existing entries, so building only the new
pieces keeps the old ones) and kit.blend.
"""
import argparse, glob, hashlib, importlib.util, inspect, json, math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy
import kitlib
import pieces_interior  # noqa: F401  (registers the interior pieces)

ap = argparse.ArgumentParser()
ap.add_argument("--out", required=True)
ap.add_argument("--tex", required=True)
ap.add_argument("--pieces", nargs="*", default=[], action="extend")
ap.add_argument("--only", default="")
ap.add_argument("--layout", default="", help="layout.json: also build the cull variants it references")
ap.add_argument("--skip-existing", action="store_true")
ap.add_argument("--force", action="store_true", help="rebuild pieces whose inputs are unchanged too")
ap.add_argument("--stamp", action="store_true", help="record the current inputs as built, building nothing")
ap.add_argument("--lod-only", action="store_true", help="rebuild only the block-outs (lod/), in seconds")
a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])

for i, path in enumerate(a.pieces):
    spec = importlib.util.spec_from_file_location(f"extra{i}", os.path.abspath(path))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)

out = os.path.abspath(a.out)
for d in (out, os.path.join(out, "lod"), os.path.join(out, "col")):
    os.makedirs(d, exist_ok=True)
stats_p, col_p = os.path.join(out, "kit_stats.json"), os.path.join(out, "collision.json")
stats = json.load(open(stats_p)) if os.path.exists(stats_p) else {}
colj = json.load(open(col_p)) if os.path.exists(col_p) else {}
sock_p = os.path.join(out, "sockets.json")
sockj = json.load(open(sock_p)) if os.path.exists(sock_p) else {}
only = set(x for x in a.only.split(",") if x)

bpy.ops.wm.read_factory_settings(use_empty=True)
mats = kitlib.make_materials(os.path.abspath(a.tex))
jp = os.path.join(os.path.abspath(a.tex), "joints.json")
JOINTS = json.load(open(jp)) if os.path.exists(jp) else None
kitlib.load_relief(os.path.abspath(a.tex))
JOBS = [(n, sp, []) for n, sp in kitlib.REGISTRY.items()]
if a.layout:                                      # cull variants: <piece>_<exposed sides>
    used = sorted({r["p"] for r in json.load(open(a.layout))})
    for n, sp in kitlib.REGISTRY.items():
        for u in used:
            if sp["cull"] and u.startswith(n + "_") and u[len(n) + 1:].isupper() \
                    and set(u[len(n) + 1:]) <= set(sp["cull"]):
                vis = set(u[len(n) + 1:])
                JOBS.append((u, dict(sp, desc=f"{n} with buried sides culled (exposed: {''.join(sorted(vis))})"),
                             [sp["cull"][k] for k in sp["cull"] if k not in vis]))
TEXH = hashlib.sha256()                           # the texture-side inputs of the sculpt: bonds, heights, atlases
for f in sorted(glob.glob(os.path.join(os.path.abspath(a.tex), "*_h.png")) + glob.glob(os.path.join(os.path.abspath(a.tex), "*.json"))):
    TEXH.update(open(f, "rb").read())


def src_hash(spec, hidden, idx):
    """A piece's inputs: kitlib, the module that defines it, this script, the textures it carves from."""
    h = TEXH.copy()
    for f in sorted({os.path.abspath(kitlib.__file__), os.path.abspath(inspect.getsourcefile(spec["fn"])), os.path.abspath(__file__)}):
        h.update(open(f, "rb").read())
    h.update(json.dumps([spec["weather"], hidden, idx], sort_keys=True, default=str).encode())
    return h.hexdigest()[:16]


built = []
for idx, (name, spec, hidden) in enumerate(JOBS):
    kitlib.HIDDEN[:] = hidden
    kitlib.EXPOSED[:] = [p for p in (spec.get("cull") or {}).values() if p not in hidden] if hidden else []
    if only and name not in only and not any(name.startswith(o + "_") for o in only):
        continue
    if a.skip_existing and os.path.exists(os.path.join(out, name + ".gltf.json")) and name in stats:
        continue
    hs = src_hash(spec, hidden, idx)
    if a.stamp:
        stats.setdefault(name, {})["src"] = hs
        continue
    if not a.force and not a.lod_only and stats.get(name, {}).get("src") == hs and os.path.exists(os.path.join(out, name + ".glb")):
        print(f"{name}: unchanged", flush=True)
        continue
    if a.lod_only:
        b2 = kitlib.Builder(blockout=True); spec["fn"](b2)
        lod = kitlib.finish(b2, name + "_LOD", mats, lod=True)
        kitlib.export(lod, os.path.join(out, "lod", name + "_LOD"), gltf_json=False)
        stats.setdefault(name, {})["tris_lod"] = kitlib.tri_count(lod)
        print(f"{name}: LOD {kitlib.tri_count(lod)}", flush=True)
        continue
    built.append(name)
    # render mesh (bevel + weathering)
    b = kitlib.Builder(); spec["fn"](b)
    ob = kitlib.finish(b, name, mats, weather=spec["weather"], seed=idx, joints=JOINTS)
    kitlib.export(ob, os.path.join(out, name))
    # LOD (plain union, no bevel/weathering)
    b2 = kitlib.Builder(blockout=True); spec["fn"](b2)
    lod = kitlib.finish(b2, name + "_LOD", mats, lod=True)
    kitlib.export(lod, os.path.join(out, "lod", name + "_LOD"), gltf_json=False)
    # collision hulls
    b3 = kitlib.Builder(); spec["fn"](b3)
    col, hulls = kitlib.collision_object(b3, name, mats)
    kitlib.export(col, os.path.join(out, "col", name + "_COL"), gltf_json=False)
    colj[name] = [[list(map(lambda v: round(v, 2), p)) for p in h] for h in hulls]
    dims = [round(v, 1) for v in ob.dimensions]
    stats[name] = {"dims_units": dims, "dims_m": [round(v * 0.0142875, 2) for v in dims],
                   "tris": kitlib.tri_count(ob), "tris_lod": kitlib.tri_count(lod),
                   "collision_hulls": len(hulls), "desc": spec["desc"],
                   "materials": sorted({ob.data.materials[f.material_index].name for f in ob.data.polygons}),
                   "anchors": pieces_interior.ANCHORS.get(name, []),
                   "seams": [list(x) for x in spec["weather"].get("seams", [])], "src": hs}
    if hidden:
        stats[name]["variant_of"] = name.rsplit("_", 1)[0]
    sockj[name] = {k: {"pos": list(v["pos"]), "rot": v.get("rot", 0), "piece": v.get("piece"),
                       **({"light": v["light"]} if v.get("light") else {}), "desc": v.get("desc", "")} for k, v in spec["sockets"].items()}
    if not sockj[name]:
        sockj.pop(name)
    for k, v in spec["sockets"].items():          # visible in kit.blend for artists / agents
        e = bpy.data.objects.new(f"SOCKET_{name}_{k}", None); e.empty_display_type = "ARROWS"
        e.empty_display_size = 24; e.location = v["pos"]; e.rotation_euler[2] = math.radians(v.get("rot", 0))
        bpy.context.scene.collection.objects.link(e); e.parent = ob
    ob.location.x = idx * 450; lod.location.x = idx * 450; lod.location.y = 600
    col.location.x = idx * 450; col.location.y = 1200
    print(f"{name}: {stats[name]['tris']} tris, LOD {stats[name]['tris_lod']}, {len(hulls)} hulls", flush=True)
json.dump(stats, open(stats_p, "w"), indent=1)
if a.lod_only or a.stamp or not built:
    sys.exit(0)
# viewer material table: [material, texture file, three.js options]; the texture variants of a
# material (paint_faded, icarved_ghost, ...) are picked by the viewer's `variant` parameter
json.dump([[m, t, {"roughness": .85}] for m, t in zip(kitlib.MATNAMES, kitlib.TEXFILES)],
          open(os.path.join(out, "materials.json"), "w"))
json.dump(colj, open(col_p, "w"), separators=(",", ":"))
json.dump(sockj, open(sock_p, "w"), indent=1)
feat_p = os.path.join(out, "features.json")
featj = json.load(open(feat_p)) if os.path.exists(feat_p) else {}
for k in list(featj):
    if k in built:
        featj.pop(k)
featj.update(kitlib.FEATURES)
json.dump(featj, open(feat_p, "w"), separators=(",", ":"))
# kit.blend keeps every piece: carry over the earlier file's objects for pieces not rebuilt now
blend = os.path.join(out, "kit.blend")
BUILT = {o.name for o in bpy.data.objects}
if os.path.exists(blend):
    with bpy.data.libraries.load(blend, link=False) as (src, dst):
        dst.objects = [n for n in src.objects if n not in BUILT]
    for o in dst.objects:
        if o is not None:
            bpy.context.scene.collection.objects.link(o)
bpy.ops.wm.save_as_mainfile(filepath=blend + ".tmp.blend")   # the old file is still open as a library
os.replace(blend + ".tmp.blend", blend)
