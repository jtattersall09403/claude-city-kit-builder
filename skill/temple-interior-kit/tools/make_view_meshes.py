"""Light meshes for the walkable viewer: each built piece decimated to a triangle budget.

    python3 make_view_meshes.py <kit dir> [--tris 14000] [--only A,B]

Writes <kit>/view/<PIECE>.gltf.json (self-contained glTF, data-URI buffer). The render pieces carry
their small-scale irregularity in geometry (60-170k triangles each); a browser walking a cell of
several hundred refs cannot draw that, so the viewer shows these collapse-decimated copies near the
camera and the plain LOD meshes (lod/<PIECE>_LOD.glb) beyond. The game uses the full pieces.
"""
import argparse, glob, math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy
import kitlib

ap = argparse.ArgumentParser()
ap.add_argument("kit")
ap.add_argument("--tris", type=int, default=14000)
ap.add_argument("--only", default="")
a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])
only = set(x for x in a.only.split(",") if x)
os.makedirs(os.path.join(a.kit, "view"), exist_ok=True)
for f in sorted(glob.glob(os.path.join(a.kit, "MKI_*.glb"))):
    name = os.path.basename(f)[:-4]
    if only and name not in only:
        continue
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=f)
    ob = next(o for o in bpy.context.scene.objects if o.type == "MESH")
    n = sum(len(p.vertices) - 2 for p in ob.data.polygons)
    if n > a.tris:
        d = ob.modifiers.new("D", "DECIMATE"); d.decimate_type = "COLLAPSE"; d.ratio = a.tris / n
        d.use_collapse_triangulate = True
        bpy.context.view_layer.objects.active = ob
        bpy.ops.object.modifier_apply(modifier="D")
    for p in ob.data.polygons:
        p.use_smooth = True
    ob.data.set_sharp_from_angle(angle=math.radians(70))
    bpy.ops.object.select_all(action="DESELECT"); ob.select_set(True)
    out = os.path.join(a.kit, "view", name + ".glb")
    bpy.ops.export_scene.gltf(filepath=out, use_selection=True, export_format="GLB", export_yup=True,   # the import turned the Z-up file Y-up
                              export_image_format="NONE", export_apply=True)
    kitlib.glb_to_json(out); os.remove(out)
    print(name, n, "->", sum(len(p.vertices) - 2 for p in ob.data.polygons), flush=True)
