"""Game meshes: each sculpted piece baked down to what Skyrim draws (runs in Blender's Python module).

    python3 make_game.py <kit dir> <texture dir> [--only A,B] [--density 4.5] [--samples 6] [--max 4096]
    python3 make_game.py <kit dir> <texture dir> --recolour [--only A,B]

This is how Skyrim's own art carries surface detail at a playable cost (see SKILL.md, "The game
mesh"): the shape a player sees in silhouette is a light mesh, a few thousand triangles; everything
smaller (stones' lumps, rolled and broken arrises, joints, chisel and adze marks, grain, pores) is
in a normal map baked from the detailed sculpt; the colour is one unique texture per piece with
ambient occlusion, cavity grime and broken edge highlights painted in by the bake. One material
per piece means one draw call per placed piece.

For each <kit>/<P>.glb (the sculpt, up to kitlib.TRI_BUDGET triangles) it writes
  <kit>/game/<P>.glb            the game mesh: the piece's unsculpted block-out (<kit>/lod/<P>_LOD.glb)
                                welded, flat runs merged, brought to GAME_TRIS triangles (collapsed
                                if over, subdivided evenly if under) and laid onto the sculpt;
                                smooth-shaded with hard edges over 60 degrees; one UV set (each face
                                projected along its main axis, runs packed) and one material named <P>
  <kit>/game/tex/<P>.png        albedo, sRGB: the materials' textures as the sculpt carries them,
                                times ambient occlusion and cavity grime, lifted on worn edges
  <kit>/game/tex/<P>_n.png      tangent-space normal map (+Y up, OpenGL; make_dds flips it for
                                Skyrim) from sculpt + material normal maps + fine procedural grain;
                                alpha = specular mask (per material, brighter on polished edges)
  <kit>/game/tex/<P>__faded.png and __ghost.png   the albedo with the paint faded (pieces whose
                                sculpt has Paint or IntCarved faces)
  <kit>/game/game_stats.json    triangles, texture size and texel density per piece
  <kit>/game/pass/              the raw bake passes (normal, colour, edge/cavity/specular masks, AO):
                                --recolour redoes the textures from them in a minute, without Blender
The map is the smallest square (512 .. --max) that reaches --density texels per unit after packing.
Each piece runs in its own process (the bake holds the full sculpt in memory).
"""
import argparse, glob, json, math, os, subprocess, sys, time

GAME_TRIS = {"MKI_Slab": 3200, "MKI_Stair": 6500, "MKI_Vault": 4000, "MKI_Pier": 3500, "MKI_PierWarden": 6000,
             "MKI_Rail": 1800, "MKI_PoolKerb": 1800, "MKI_DoorStone": 2400, "MKI_DoorPlank": 2600,
             "MKI_HistStele": 5000, "MKI_SerpentColumn": 12000, "MKI_SerpentGuardian": 10000,
             "MKI_WallHigh": 5000}
WALL_TRIS, DOORWAY_TRIS = 4200, 5600
# per kit material: specular strength 0..1 (the normal map's alpha), and how much a worn edge lifts
SPEC = {"Masonry": .14, "Paving": .22, "Trim": .16, "Accent": .3, "RoofCap": .14, "Wood": .2,
        "Monolith": .2, "Mortar": .05, "Carved": .18, "Rubble": .12, "Plaster": .08, "Paint": .12,
        "IntCarved": .18, "Scales": .35, "WoodEnd": .1}
# (timber barely: a hewn face's checks and scallops read as edges, and a pale lip on every check
# turns oak into streaked cream; its arrises darken with handling instead)
EDGE = {"Mortar": 0.0, "Plaster": .35, "Paint": .4, "Wood": .12, "WoodEnd": .08}         # default 1
VARIANTS = {"faded": {"Paint": "paint_faded", "IntCarved": "icarved_faded"},
            "ghost": {"Paint": "paint_ghost", "IntCarved": "icarved_ghost"}}


def tris_for(name):
    if name in GAME_TRIS:
        return GAME_TRIS[name]
    return DOORWAY_TRIS if name.startswith("MKI_WallDoor") else WALL_TRIS


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("kit"); ap.add_argument("tex")
    ap.add_argument("--only", default="")
    ap.add_argument("--density", type=float, default=4.5, help="texels per unit (1 u = 1.43 cm)")
    ap.add_argument("--samples", type=int, default=6)
    ap.add_argument("--max", type=int, default=4096)
    ap.add_argument("--one", default="")
    ap.add_argument("--recolour", action="store_true", help="redo the textures from the kept passes only")
    a = ap.parse_args()
    if a.one:
        return bake_one(a)
    only = {x for x in a.only.split(",") if x}
    if a.recolour:
        stats = json.load(open(os.path.join(a.kit, "game", "game_stats.json")))
        for name, st in sorted(stats.items()):
            if not only or name in only:
                compose(os.path.join(a.kit, "game"), name, st.get("variants", []))
                print(name, "recoloured", flush=True)
        return
    os.makedirs(os.path.join(a.kit, "game", "tex"), exist_ok=True)
    sp = os.path.join(a.kit, "game", "game_stats.json")
    stats = json.load(open(sp)) if os.path.exists(sp) else {}
    for f in sorted(glob.glob(os.path.join(a.kit, "MKI_*.glb"))):
        name = os.path.basename(f)[:-4]
        if only and name not in only:
            continue
        t0 = time.time()
        cmd = [sys.executable, os.path.abspath(__file__), a.kit, a.tex, "--one", name, "--density", str(a.density),
               "--samples", str(a.samples), "--max", str(a.max)]
        r = subprocess.run(cmd, capture_output=True, text=True)
        line = [l for l in r.stdout.splitlines() if l.startswith("GAME ")]
        if r.returncode or not line:
            print(name, "FAILED\n", r.stdout[-3000:], r.stderr[-3000:], flush=True)
            continue
        stats[name] = json.loads(line[-1][5:])
        print(name, stats[name], f"{time.time() - t0:.0f}s", flush=True)
        json.dump(stats, open(sp, "w"), indent=1)


# ------------------------------------------------------------------ colouring (no Blender)
def compose(out, name, variants):
    """The game textures from a piece's raw bake passes (game/pass/): albedo = material colour x
    ambient occlusion x cavity grime, lifted a little on worn edges; normal map with the specular
    mask in its alpha. Tuning here needs only `make_game.py <kit> <tex> --recolour`."""
    import numpy as np
    from PIL import Image, ImageFilter
    opass, otex = os.path.join(out, "pass"), os.path.join(out, "tex")
    rd = lambda nm_: np.asarray(Image.open(os.path.join(opass, nm_ + ".png")), np.float32) / 255
    nrm, msk = rd(name + "_nrm"), Image.open(os.path.join(opass, name + "_k.png"))
    res = msk.size[0]
    # the worn-edge mask is soft-edged (a hard one reads as torn white paper on every joint lip)
    edge = np.asarray(msk.getchannel(0).filter(ImageFilter.GaussianBlur(max(1, res / 2048))), np.float32) / 255
    msk = np.asarray(msk, np.float32) / 255
    cav, spm = msk[..., 1], msk[..., 2]
    ao = np.asarray(Image.open(os.path.join(opass, name + "_ao.png")).resize((res, res), Image.BILINEAR), np.float32) / 255

    def albedo(col):
        c = col * (1 - .55 * (1 - ao[..., None])) * (1 - .22 * cav[..., None])
        lum = c.mean(2, keepdims=True)
        worn = np.clip((c * .8 + lum * .2) * 1.22 + .02, 0, 1)        # worn: a little paler and greyer
        return np.clip(c + (worn - c) * (edge[..., None] * .45), 0, 1)
    spec = np.clip(spm * (.75 + .9 * edge) * (.55 + .45 * ao), 0, 1)
    save = lambda arr, nm_, mode="RGB": Image.fromarray((arr * 255 + .5).clip(0, 255).astype(np.uint8), mode).save(
        os.path.join(otex, nm_ + ".png"))
    save(albedo(rd(name + "_col")), name)
    save(np.concatenate([nrm, spec[..., None]], 2), name + "_n", "RGBA")
    for vn in variants:
        save(albedo(rd(name + "__" + vn + "_col")), name + "__" + vn)


# ------------------------------------------------------------------ one piece (inside Blender)
def bake_one(a):
    import bpy, bmesh
    from mathutils import Matrix
    import numpy as np
    from PIL import Image
    name = a.one
    kit, tex = os.path.abspath(a.kit), os.path.abspath(a.tex)
    out = os.path.join(kit, "game"); otex = os.path.join(out, "tex")
    os.makedirs(otex, exist_ok=True)
    matdef = {m: f for m, f, _ in json.load(open(os.path.join(kit, "materials.json")))}
    stats = json.load(open(os.path.join(kit, "kit_stats.json")))
    seams = stats.get(name, {}).get("seams", [])

    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    bpy.ops.import_scene.gltf(filepath=os.path.join(kit, name + ".glb"))
    H = next(o for o in sc.objects if o.type == "MESH")
    H.name = "HIGH"
    # the import turned the Z-up file Y-up: put it back so seam planes read in kit coordinates
    bpy.ops.object.select_all(action="DESELECT"); H.select_set(True); bpy.context.view_layer.objects.active = H
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    H.data.transform(Matrix.Rotation(-math.pi / 2, 4, "X"))   # (x, -z, y) -> (x, y, z)
    H.data.update()
    used = sorted({H.data.materials[p.material_index].name for p in H.data.polygons})
    for p in H.data.polygons:
        p.use_smooth = True
    n_high = sum(len(p.vertices) - 2 for p in H.data.polygons)

    # ---- low mesh: the piece's unsculpted block-out (the kit's LOD file) reduced to the budget. The
    # sculpt is noisy everywhere, so a decimator cannot tell its features from its grain; the block-out
    # has clean planes and arrises, and the sculpt lies within a few units of it for the bake to find.
    lod = os.path.join(kit, "lod", name + "_LOD.glb")
    if os.path.exists(lod):
        before = set(sc.objects)
        bpy.ops.import_scene.gltf(filepath=lod)
        L = next(o for o in sc.objects if o not in before and o.type == "MESH")
        bpy.ops.object.select_all(action="DESELECT"); L.select_set(True); bpy.context.view_layer.objects.active = L
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        L.data.transform(Matrix.Rotation(-math.pi / 2, 4, "X"))
    else:
        L = H.copy(); L.data = H.data.copy(); sc.collection.objects.link(L)
    L.name = "GAME"
    # the file splits the surface at every material border: weld it, or the decimator pulls the sheets
    # apart; then flat runs become single polygons so the budget goes to shape
    bm = bmesh.new(); bm.from_mesh(L.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=.002)
    bmesh.ops.dissolve_limit(bm, angle_limit=math.radians(1.0), verts=bm.verts, edges=bm.edges,
                             delimit={"MATERIAL"})
    bmesh.ops.triangulate(bm, faces=bm.faces)
    bm.to_mesh(L.data); bm.free()
    n_src = sum(len(p.vertices) - 2 for p in L.data.polygons)
    want = tris_for(name)
    if n_src > want:                        # quadric collapse: the block-out's planes and arrises hold, so
        d = L.modifiers.new("D", "DECIMATE")    # seam-plane rims stay put without pinning
        d.decimate_type = "COLLAPSE"; d.ratio = want / n_src; d.use_collapse_triangulate = True
        bpy.context.view_layer.objects.active = L
        bpy.ops.object.modifier_apply(modifier="D")
    # the block-out's outline is machine-straight. Spend what is left of the budget evenly over its
    # surface, then move every vertex onto the sculpt: the game mesh takes the sculpt's rolled, wandering
    # arrises and uneven faces at the scale of its triangles (the normal map carries the rest).
    # Vertices on a seam plane stay on it, so neighbours still meet.
    bm = bmesh.new(); bm.from_mesh(L.data)
    area0 = sum(f.calc_area() for f in bm.faces)
    lmax = math.sqrt(4 * area0 / (want * math.sqrt(3))) * 1.15     # edge of an even triangle at the budget
    for _ in range(14):                     # longest edges first, until the budget is spent
        if len(bm.faces) >= want:
            break
        long = sorted((e for e in bm.edges if e.calc_length() > lmax), key=lambda e: -e.calc_length())
        long = long[:max(1, (want - len(bm.faces)) // 2)]
        if not long:
            break
        bmesh.ops.subdivide_edges(bm, edges=long, cuts=1, use_grid_fill=False)
        bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 3])
    # vertices in a concave corner (a joist into the ceiling, a plinth against the wall) stay where
    # they are: projected along their diagonal normal they land units out along one of the two faces,
    # tilting the strip beside them, and the bake then paints that strip with the other member
    bm.normal_update()
    corner = {v.index for e in bm.edges if len(e.link_faces) == 2 and not e.is_convex
              and e.link_faces[0].normal.angle(e.link_faces[1].normal, 0) > math.radians(30) for v in e.verts}
    bm.to_mesh(L.data); bm.free()
    on_seam = [(v.index, int(ax), val) for v in L.data.vertices for ax, val in seams
               if abs(v.co[int(ax)] - val) < .05]
    vg = L.vertex_groups.new(name="corner")
    if corner:
        vg.add(sorted(corner), 1.0, "REPLACE")
    # along each vertex's own normal, both ways, a few units at most: the nearest point would pull a
    # vertex in a concave corner (a niche, a jamb) onto the wrong face
    sw = L.modifiers.new("S", "SHRINKWRAP"); sw.target = H; sw.wrap_method = "PROJECT"
    sw.use_negative_direction = True; sw.use_positive_direction = True; sw.project_limit = 6.0
    sw.vertex_group = "corner"; sw.invert_vertex_group = True
    bpy.context.view_layer.objects.active = L
    bpy.ops.object.modifier_apply(modifier="S")
    for i, ax, val in on_seam:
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
    for p in L.data.polygons:
        p.use_smooth = True
    L.data.set_sharp_from_angle(angle=math.radians(60))
    n_low = sum(len(p.vertices) - 2 for p in L.data.polygons)
    area = sum(p.area for p in L.data.polygons)

    # ---- UVs: islands split at hard turns, packed into one square
    while L.data.uv_layers:
        L.data.uv_layers.remove(L.data.uv_layers[0])
    L.data.uv_layers.new(name="UVMap")
    bpy.ops.object.select_all(action="DESELECT"); L.select_set(True); bpy.context.view_layer.objects.active = L
    # each face projects along its dominant axis; a run of connected faces facing the same way (and sharing
    # a material) is one island, so the decimated surface's wobble does not shatter the atlas
    bm = bmesh.new(); bm.from_mesh(L.data); bm.normal_update()
    uvl = bm.loops.layers.uv.verify()
    AX = ((1, 2), (0, 2), (0, 1))
    bm.faces.ensure_lookup_table()
    side = {}
    for f in bm.faces:
        n = f.normal; k = max(range(3), key=lambda i: abs(n[i]))
        side[f] = k * 2 + (n[k] < 0)
    for _ in range(4):                     # lone faces at arrises and in rough bands join the run around them
        new = {}
        for f in bm.faces:
            vote = {}
            for e in f.edges:
                for g in e.link_faces:
                    if g is not f and g.material_index == f.material_index:
                        vote[side[g]] = vote.get(side[g], 0.0) + g.calc_area()
            if vote:
                best = max(vote, key=vote.get)
                k, neg = divmod(best, 2)
                if best != side[f] and vote[best] > 1.5 * vote.get(side[f], 0.0) \
                        and f.normal[k] * (-1 if neg else 1) > .35:
                    new[f] = best
        if not new:
            break
        side.update(new)
    for f in bm.faces:
        k, neg = divmod(side[f], 2); sg = -1.0 if neg else 1.0
        i, j = AX[k]
        off = side[f] * 100000.0 + f.material_index * 7000.0   # far apart: never one island
        for lp in f.loops:
            co = lp.vert.co
            lp[uvl].uv = (co[i] * (sg if k != 1 else -sg) + off, co[j])
    bm.to_mesh(L.data); bm.free()
    bpy.ops.object.mode_set(mode="EDIT"); bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.pack_islands(rotate=True, margin_method="FRACTION", margin=.003)   # 6 px at 2K
    bpy.ops.object.mode_set(mode="OBJECT")
    uvs = np.array([d.uv[:] for d in L.data.uv_layers[0].data])
    loops_area = 0.0
    for p in L.data.polygons:
        q = [uvs[i] for i in p.loop_indices]
        loops_area += abs((q[1][0] - q[0][0]) * (q[2][1] - q[0][1]) - (q[2][0] - q[0][0]) * (q[1][1] - q[0][1])) / 2
    per_px = math.sqrt(loops_area / max(area, 1e-9))      # texels per unit per pixel of map size
    res = 512                                             # the smallest map that reaches the density
    while res < a.max and res * per_px < a.density:
        res *= 2
    density = res * per_px

    # ---- the sculpt's materials, as the bake sees them
    imgs = {}

    def img(f, color=True):
        p = os.path.join(tex, f + ".png")
        if (f, color) not in imgs:
            im = bpy.data.images.load(p, check_existing=False)
            im.colorspace_settings.name = "sRGB" if color else "Non-Color"
            imgs[f, color] = im
        return imgs[f, color]
    rigs = {}
    for m in H.data.materials:
        m.use_nodes = True
        nt = m.node_tree; nt.nodes.clear()
        o = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        uvn = nt.nodes.new("ShaderNodeUVMap"); uvn.uv_map = H.data.uv_layers[0].name
        f = matdef.get(m.name, "masonry")
        ti = nt.nodes.new("ShaderNodeTexImage"); ti.image = img(f); ti.interpolation = "Cubic"
        nt.links.new(uvn.outputs["UV"], ti.inputs["Vector"])
        nt.links.new(ti.outputs["Color"], bsdf.inputs["Base Color"])
        tn = nt.nodes.new("ShaderNodeTexImage"); tn.image = img(f + "_n", False); tn.interpolation = "Cubic"
        nt.links.new(uvn.outputs["UV"], tn.inputs["Vector"])
        nm = nt.nodes.new("ShaderNodeNormalMap"); nm.uv_map = uvn.uv_map
        nt.links.new(tn.outputs["Color"], nm.inputs["Color"])
        # fine procedural grain at the scales the sculpt's mesh is too coarse to carry (2-10 u)
        geo = nt.nodes.new("ShaderNodeNewGeometry")
        nz1 = nt.nodes.new("ShaderNodeTexNoise"); nz1.inputs["Scale"].default_value = 1 / 7.0
        nz2 = nt.nodes.new("ShaderNodeTexNoise"); nz2.inputs["Scale"].default_value = 1 / 2.6
        for nz in (nz1, nz2):
            nz.inputs["Detail"].default_value = 3.0
            nt.links.new(geo.outputs["Position"], nz.inputs["Vector"])
        mix = nt.nodes.new("ShaderNodeMath"); mix.operation = "MULTIPLY_ADD"
        nt.links.new(nz2.outputs["Fac"], mix.inputs[0]); mix.inputs[1].default_value = .45
        nt.links.new(nz1.outputs["Fac"], mix.inputs[2])
        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 1.0
        bump.inputs["Distance"].default_value = 0.0 if m.name in ("Mortar",) else .35
        nt.links.new(mix.outputs[0], bump.inputs["Height"])
        nt.links.new(nm.outputs["Normal"], bump.inputs["Normal"])
        nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
        # masks for the EMIT bake: R worn edge, G cavity, B specular
        pt = geo.outputs["Pointiness"]
        e1 = nt.nodes.new("ShaderNodeMapRange"); nt.links.new(pt, e1.inputs["Value"])
        e1.inputs["From Min"].default_value = .515; e1.inputs["From Max"].default_value = .6
        brk = nt.nodes.new("ShaderNodeTexNoise"); brk.inputs["Scale"].default_value = 1 / 3.0
        brk.inputs["Detail"].default_value = 6.0
        nt.links.new(geo.outputs["Position"], brk.inputs["Vector"])
        br = nt.nodes.new("ShaderNodeMapRange"); nt.links.new(brk.outputs["Fac"], br.inputs["Value"])
        br.inputs["From Min"].default_value = .42; br.inputs["From Max"].default_value = .58
        em = nt.nodes.new("ShaderNodeMath"); em.operation = "MULTIPLY"
        nt.links.new(e1.outputs["Result"], em.inputs[0]); nt.links.new(br.outputs["Result"], em.inputs[1])
        em2 = nt.nodes.new("ShaderNodeMath"); em2.operation = "MULTIPLY"
        nt.links.new(em.outputs[0], em2.inputs[0]); em2.inputs[1].default_value = EDGE.get(m.name, 1.0)
        c1 = nt.nodes.new("ShaderNodeMapRange"); nt.links.new(pt, c1.inputs["Value"])
        c1.inputs["From Min"].default_value = .49; c1.inputs["From Max"].default_value = .4
        comb = nt.nodes.new("ShaderNodeCombineColor")
        nt.links.new(em2.outputs[0], comb.inputs[0]); nt.links.new(c1.outputs["Result"], comb.inputs[1])
        comb.inputs[2].default_value = SPEC.get(m.name, .15)
        emis = nt.nodes.new("ShaderNodeEmission"); nt.links.new(comb.outputs["Color"], emis.inputs["Color"])
        rigs[m.name] = (nt, o, bsdf, emis, ti)
        nt.links.new(bsdf.outputs["BSDF"], o.inputs["Surface"])

    def show(which):
        for nt, o, bsdf, emis, ti in rigs.values():
            nt.links.new((bsdf.outputs["BSDF"] if which == "bsdf" else emis.outputs["Emission"]), o.inputs["Surface"])

    # ---- the game material, its bake targets
    for _ in range(len(L.data.materials)):
        L.data.materials.pop()
    gm = bpy.data.materials.new(name); gm.use_nodes = True
    L.data.materials.append(gm)
    for p in L.data.polygons:
        p.material_index = 0
    gnt = gm.node_tree

    def target(nm_, r, color):
        im = bpy.data.images.new(nm_, r, r, alpha=False, float_buffer=False)
        im.colorspace_settings.name = "sRGB" if color else "Non-Color"
        node = gnt.nodes.new("ShaderNodeTexImage"); node.image = im
        return im, node

    def bake(kind, node, **kw):
        for n_ in gnt.nodes:
            n_.select = False
        node.select = True; gnt.nodes.active = node
        bpy.ops.object.select_all(action="DESELECT")
        H.select_set(True); L.select_set(True); bpy.context.view_layer.objects.active = L
        bpy.ops.object.bake(type=kind, use_selected_to_active=True, cage_extrusion=8.0, max_ray_distance=16.0,
                            margin=max(8, res // 128), margin_type="EXTEND", **kw)

    def pixels(im):
        r = im.size[0]
        return np.array(im.pixels[:], np.float32).reshape(r, r, 4)[::-1, :, :3]

    sc.render.engine = "CYCLES"; sc.cycles.device = "CPU"
    sc.render.threads_mode = "FIXED"; sc.render.threads = max(1, os.cpu_count() or 1)
    sc.cycles.use_denoising = False
    w = bpy.data.worlds.new("W"); sc.world = w
    w.light_settings.distance = 14.0                   # ambient occlusion reach: local cavities only

    sc.cycles.samples = a.samples
    show("bsdf")
    n_im, n_node = target(name + "_n", res, False)
    bake("NORMAL", n_node, normal_space="TANGENT")
    c_im, c_node = target(name, res, True)
    bake("DIFFUSE", c_node, pass_filter={"COLOR"})
    show("emit")
    k_im, k_node = target(name + "_k", res, False)
    bake("EMIT", k_node)
    show("bsdf")
    sc.cycles.samples = max(16, a.samples * 4)
    o_im, o_node = target(name + "_ao", res // 2, False)
    bake("AO", o_node)
    sc.cycles.samples = a.samples

    # the raw passes are kept (game/pass/), so the colouring can be redone without baking
    opass = os.path.join(out, "pass"); os.makedirs(opass, exist_ok=True)
    keep = lambda arr, nm_: Image.fromarray((arr * 255 + .5).clip(0, 255).astype(np.uint8)).save(
        os.path.join(opass, nm_ + ".png"))
    keep(pixels(n_im), name + "_nrm"); keep(pixels(c_im), name + "_col"); keep(pixels(k_im), name + "_k")
    keep(pixels(o_im)[..., 0], name + "_ao")
    variants = []
    if any(m in used for m in ("Paint", "IntCarved")):
        for vn, swap in VARIANTS.items():
            for mname, f in swap.items():
                if mname in rigs:
                    rigs[mname][4].image = img(f)
            v_im, v_node = target(name + "__" + vn, res, True)
            bake("DIFFUSE", v_node, pass_filter={"COLOR"})
            keep(pixels(v_im), name + "__" + vn + "_col")
            variants.append(vn)
            for mname in swap:
                if mname in rigs:
                    rigs[mname][4].image = img(matdef[mname])

    compose(out, name, variants)

    # ---- export the game mesh (Z-up, as the kit's other files)
    bpy.data.objects.remove(H, do_unlink=True)
    bpy.ops.object.select_all(action="DESELECT"); L.select_set(True); bpy.context.view_layer.objects.active = L
    bpy.ops.export_scene.gltf(filepath=os.path.join(out, name + ".glb"), use_selection=True, export_format="GLB",
                              export_yup=False, export_image_format="NONE", export_apply=True,
                              export_tangents=True, export_normals=True)
    print("GAME " + json.dumps(dict(tris=n_low, source_tris=n_high, tex=res, texels_per_u=round(density, 2),
                                    materials_baked=used, variants=variants)), flush=True)


if __name__ == "__main__":
    main()
