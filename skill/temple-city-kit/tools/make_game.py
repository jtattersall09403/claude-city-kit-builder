"""Game meshes: each kit piece brought down to what Skyrim draws (runs in Blender's Python module).

    python3 make_game.py <kit dir> [--only A,B] [--force]

The kit pieces (<kit>/<P>.glb) are sculpts of 3 000 to 50 000 triangles: every stone, joint, chip and
carving is real geometry. Skyrim's own architecture carries that much surface on a few thousand
triangles: the silhouette is geometry, everything smaller is the shared tiling material set (colour +
normal map per material, the same maps the sculpt wears), and contact shadow is in vertex colours.
This writes that game mesh for each piece (see SKILL.md, A9):

  <kit>/game/<P>.glb    the piece's block-out (<kit>/lod/<P>_LOD.glb: the same parts as a plain
                        union, carved facings flat with their atlas UVs) welded, flat runs merged,
                        brought to GAME_TRIS triangles (collapsed if over, long edges split if under)
                        and laid onto the sculpt: each vertex moves along its normal onto sculpt
                        faces of its own material (or mortar), so the outline takes the sculpt's
                        worn, pillowed stones and broken arrises at the scale of its triangles.
                        Concave corners and carved faces stay put. Every face keeps its kit material
                        and UVs; smooth-shaded, hard over 60 degrees; vertex colour COLOR_0 = ambient
                        occlusion cast against the sculpt (joints, chips, carving).
  <kit>/game/<P>.gltf.json  the same mesh with its buffer embedded, for the place viewer.
  <kit>/game/game_stats.json   triangles (per material), shapes (one per material: one draw call
                        each) and the hash of the inputs: a piece whose sculpt, block-out and this
                        script are unchanged is skipped (--force rebuilds it).
"""
import argparse, hashlib, json, math, os, time

GAME_TRIS = {"MK_Wall": 3000, "MK_WallDoor": 4500, "MK_WallDoor_Carved": 5500, "MK_WallDoor_Corbel": 5500,
             "MK_Gate_Carved": 9000, "MK_Gate_Corbel": 9000, "MK_Stair": 5000, "MK_StairCheek": 1800,
             "MK_Column": 3000, "MK_RingTier": 3500, "MK_Roof": 2000, "MK_RoofRim": 800, "MK_Door": 3500,
             "MK_DoorStone": 2500, "MK_DoorSteps": 1200, "MK_Parapet": 1200, "MK_ParapetPost": 800,
             "MK_Riprap_A": 2500, "MK_Riprap_B": 1500}
PLATFORM_TRIS = 2500                           # MK_Platform and its culled variants (+300 per exposed side)
FLAT = ("Carved", "Accent")       # carvings: kept flat, their normal maps carry the relief
AO_RAYS, AO_DIST, AO_GAIN = 40, 64.0, .6      # rays per corner, reach (u), how dark full occlusion gets


def tris_for(name):
    if name in GAME_TRIS:
        return GAME_TRIS[name]
    if name.startswith("MK_Platform"):
        sides = name[len("MK_Platform_"):] if name != "MK_Platform" else "NESWT"
        return PLATFORM_TRIS + 300 * len(sides)
    for k in sorted(GAME_TRIS, key=len, reverse=True):     # a new piece named after one of these
        if name.startswith(k):
            return GAME_TRIS[k]
    return 3000


def glb_to_json(glb):
    """<P>.glb -> <P>.gltf.json (the same glTF, buffer embedded): the form the place viewer loads."""
    import base64, struct
    b = open(glb, "rb").read()
    n = struct.unpack_from("<I", b, 12)[0]
    j = json.loads(b[20:20 + n])
    m = struct.unpack_from("<I", b, 20 + n)[0]
    j["buffers"][0]["uri"] = "data:application/octet-stream;base64," + base64.b64encode(b[28 + n:28 + n + m]).decode()
    json.dump(j, open(glb[:-4] + ".gltf.json", "w"), separators=(",", ":"))


def src_hash(kit, name):
    h = hashlib.sha256(open(os.path.abspath(__file__), "rb").read())
    for p in (os.path.join(kit, name + ".glb"), os.path.join(kit, "lod", name + "_LOD.glb")):
        h.update(open(p, "rb").read() if os.path.exists(p) else b"-")
    return h.hexdigest()[:16]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("kit")
    ap.add_argument("--only", default="")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    kit = os.path.abspath(a.kit)
    only = {x for x in a.only.split(",") if x}
    out = os.path.join(kit, "game"); os.makedirs(out, exist_ok=True)
    sp = os.path.join(out, "game_stats.json")
    stats = json.load(open(sp)) if os.path.exists(sp) else {}
    names = sorted(f[:-4] for f in os.listdir(kit) if f.startswith("MK_") and f.endswith(".glb"))
    for name in names:
        if only and name not in only:
            continue
        hs = src_hash(kit, name)
        if not a.force and stats.get(name, {}).get("src") == hs and os.path.exists(os.path.join(out, name + ".glb")):
            print(name, "unchanged", flush=True)
            continue
        t0 = time.time()
        stats[name] = dict(game_one(kit, name), src=hs)
        print(name, json.dumps({k: v for k, v in stats[name].items() if k != "src"}), f"{time.time() - t0:.1f}s", flush=True)
        json.dump(stats, open(sp, "w"), indent=1)
    for name in names:
        g = os.path.join(out, name + ".glb")
        if os.path.exists(g) and (not os.path.exists(g[:-4] + ".gltf.json")
                                  or os.path.getmtime(g[:-4] + ".gltf.json") < os.path.getmtime(g)):
            glb_to_json(g)
    for k in [k for k in stats if k not in names]:
        stats.pop(k)
    json.dump(stats, open(sp, "w"), indent=1)


def game_one(kit, name):
    import bpy, bmesh
    from mathutils import Matrix, Vector
    from mathutils.bvhtree import BVHTree
    import numpy as np
    out = os.path.join(kit, "game")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene

    def load(path):
        before = set(sc.objects)
        bpy.ops.import_scene.gltf(filepath=path)
        o = next(o for o in sc.objects if o not in before and o.type == "MESH")
        bpy.ops.object.select_all(action="DESELECT"); o.select_set(True); bpy.context.view_layer.objects.active = o
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        o.data.transform(Matrix.Rotation(-math.pi / 2, 4, "X"))   # the import turned Z-up to Y-up: back
        o.data.update()
        return o
    lod = os.path.join(kit, "lod", name + "_LOD.glb")
    L = load(lod) if os.path.exists(lod) else load(os.path.join(kit, name + ".glb"))
    L.name = "GAME"                             # loaded first: its materials keep the kit's names
    H = load(os.path.join(kit, name + ".glb"))
    n_high = sum(len(p.vertices) - 2 for p in H.data.polygons)
    flat_mi = {i for i, m in enumerate(L.data.materials) if m and m.name in FLAT}

    # the file splits the surface at every material border: weld it (UVs stay per corner), then flat
    # runs of one material and one UV mapping become single polygons, so the budget goes to shape
    bm = bmesh.new(); bm.from_mesh(L.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=.002)
    bmesh.ops.dissolve_limit(bm, angle_limit=math.radians(1.0), verts=bm.verts, edges=bm.edges,
                             delimit={"MATERIAL", "UV"})
    bmesh.ops.triangulate(bm, faces=bm.faces)
    bm.to_mesh(L.data); bm.free()
    n_src = sum(len(p.vertices) - 2 for p in L.data.polygons)
    want = tris_for(name)
    bpy.context.view_layer.objects.active = L
    if n_src > want * .6:                   # quadric collapse: the block-out's planes and arrises hold;
        d = L.modifiers.new("D", "DECIMATE")    # a share of the budget is left for the open faces below
        d.decimate_type = "COLLAPSE"; d.ratio = want * .6 / n_src; d.use_collapse_triangulate = True
        bpy.ops.object.modifier_apply(modifier="D")
    # the block-out's outline is machine-straight: spend the rest of the budget evenly over its
    # surface (longest edges first), then lay every vertex onto the sculpt
    bm = bmesh.new(); bm.from_mesh(L.data)
    area0 = sum(f.calc_area() for f in bm.faces)
    lmax = math.sqrt(4 * area0 / (want * math.sqrt(3))) * 1.15
    for _ in range(14):
        if len(bm.faces) >= want:
            break
        long = sorted((e for e in bm.edges if e.calc_length() > lmax), key=lambda e: -e.calc_length())
        long = long[:max(1, (want - len(bm.faces)) // 2)]
        if not long:
            break
        bmesh.ops.subdivide_edges(bm, edges=long, cuts=1, use_grid_fill=False)
        bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 3])
    bm.normal_update()
    bm.verts.index_update()
    # module planes: a coordinate on a half-cell line (x or y a multiple of 128) is where a neighbour
    # meets the piece; it stays there, so neighbours still close (the other coordinates follow the sculpt)
    on_seam = [(v.index, ax, round(v.co[ax] / 128) * 128) for v in bm.verts for ax in (0, 1)
               if abs(v.co[ax] - round(v.co[ax] / 128) * 128) < .05]
    # pinned: vertices in a concave corner (projected along their diagonal normal they land units out
    # along one face) and those of carved faces (flat: the sculpt's carving is in their normal map)
    pin = {v.index for e in bm.edges if len(e.link_faces) == 2 and not e.is_convex
           and e.link_faces[0].normal.angle(e.link_faces[1].normal, 0) > math.radians(30) for v in e.verts}
    pin |= {v.index for f in bm.faces if f.material_index in flat_mi for v in f.verts}
    # each vertex moves along its own normal, both ways, a few units at most (the nearest point would
    # pull a vertex in a niche or a jamb onto the wrong face), and only onto sculpt faces of its own
    # materials (or mortar): plaster set back behind a stone band must not land on the band's face
    hm = H.data
    hmat = [m.name.split(".")[0] if m else "" for m in hm.materials]
    lmat = [m.name.split(".")[0] if m else "" for m in L.data.materials]
    hco = [v.co.copy() for v in hm.vertices]
    trees = {}
    for k in set(hmat):
        polys = [list(p.vertices) for p in hm.polygons if hmat[p.material_index] == k]
        if polys:
            trees[k] = BVHTree.FromPolygons(hco, polys)
    for v in bm.verts:
        if v.index in pin:
            continue
        want_m = {lmat[f.material_index] for f in v.link_faces} | {"Mortar"}
        n, best = v.normal, None
        for k in want_m & set(trees):
            for d in (n, -n):
                hit = trees[k].ray_cast(v.co, d, 6.0)
                if hit[0] is not None and (best is None or hit[3] < best[1]):
                    best = (hit[0], hit[3])
        if best:
            v.co = best[0]
    bm.to_mesh(L.data); bm.free()
    for i, ax, val in on_seam:               # seam vertices stay in their plane, so neighbours still meet
        L.data.vertices[i].co[ax] = val
    n_now = sum(len(p.vertices) - 2 for p in L.data.polygons)
    if n_now > want * 1.1:
        d = L.modifiers.new("D", "DECIMATE"); d.decimate_type = "COLLAPSE"
        d.ratio = want / n_now; d.use_collapse_triangulate = True
        bpy.ops.object.modifier_apply(modifier="D")
    bm = bmesh.new(); bm.from_mesh(L.data)
    bmesh.ops.dissolve_degenerate(bm, dist=1e-4, edges=bm.edges)
    bmesh.ops.triangulate(bm, faces=bm.faces)
    bm.to_mesh(L.data); bm.free()
    me = L.data
    for p in me.polygons:
        p.use_smooth = True
    me.set_sharp_from_angle(angle=math.radians(60))
    me.validate(clean_customdata=False)

    # ---- ambient occlusion per face corner, cast against the sculpt (its joints, mouldings, carving):
    # cosine-weighted rays about the corner's shading normal; the ray starts 1.5 u out, clear of the
    # surface's own grain
    bvh = BVHTree.FromObject(H, bpy.context.evaluated_depsgraph_get())
    rng = np.random.default_rng(7)
    u1, u2 = rng.random(AO_RAYS), rng.random(AO_RAYS)
    r_, ph = np.sqrt(u1), 2 * math.pi * u2
    hemi = np.stack([r_ * np.cos(ph), r_ * np.sin(ph), np.sqrt(1 - u1)], 1)
    cache, col = {}, me.color_attributes.new("Col", "BYTE_COLOR", "CORNER")
    for li, lp in enumerate(me.loops):
        n = Vector(me.corner_normals[li].vector).normalized()
        key = (lp.vertex_index, round(n.x, 2), round(n.y, 2), round(n.z, 2))
        if key not in cache:
            t = n.orthogonal().normalized(); b = n.cross(t)
            o = me.vertices[lp.vertex_index].co + n * 1.5
            occ = 0.0
            for hx, hy, hz in hemi:
                hit = bvh.ray_cast(o, t * hx + b * hy + n * hz, AO_DIST)
                if hit[0] is not None:
                    occ += 1 - (hit[3] / AO_DIST) ** .5
            cache[key] = 1 - AO_GAIN * occ / AO_RAYS
        g = cache[key]
        col.data[li].color = (g, g, g, 1.0)
    me.color_attributes.active_color = col

    per = {}
    for p in me.polygons:
        k = me.materials[p.material_index].name
        per[k] = per.get(k, 0) + len(p.vertices) - 2
    bpy.data.objects.remove(H, do_unlink=True)
    bpy.ops.object.select_all(action="DESELECT"); L.select_set(True); bpy.context.view_layer.objects.active = L
    bpy.ops.export_scene.gltf(filepath=os.path.join(out, name + ".glb"), use_selection=True, export_format="GLB",
                              export_yup=False, export_image_format="NONE", export_apply=True,
                              export_tangents=True, export_normals=True, export_vertex_color="ACTIVE")
    return dict(tris=sum(per.values()), source_tris=n_high, shapes=len(per), tris_by_material=per)


if __name__ == "__main__":
    main()
