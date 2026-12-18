r"""Merge a place's kit pieces into area clusters: far fewer draw calls in the game. Pure Python.

    python3 merge_place.py <kit dir> <place>/viewer/layout.json <place>/export [--cluster 1024]
                           [--prefix maya_] [--tex-dir textures\\maya\\] [--name MKC]

Skyrim draws every shape of every placed reference separately: a kit piece costs one draw call
per material, so a city of 1,400 pieces asks for about 3,500 draws, 1,300 of them in one
exterior cell. Skyrim SE has no precombined meshes, so this does the combining itself: every kit
ref whose position falls in the same <cluster> x <cluster> square (default 1024 units, a quarter
of an exterior cell's side) goes into one NIF, with one shape per material (split only where a
shape would pass the 65,536-vertex limit). A cluster then costs one draw per material it uses,
whatever number of pieces it holds. The game meshes keep their vertex colours and UVs, so it
looks exactly as the separate pieces do. Each cluster still culls on its own, by its bounds.

Kept separate (their own refs, as before): MK_Door and MK_DoorStone, which become DOOR or STAT
records of their own (references/skyrim_export.md §3).

Writes into <out>:
  meshes/<name>_<i>_<j>.nif      the cluster: game meshes, vertex colours, collision (every ref's
                                 hulls as convex shapes in one list)
  meshes/<name>_<i>_<j>_lod.nif  the cluster's block-outs (lod/), for DynDOLOD object LOD
  merged.json                    cluster -> origin (local units), the layout refs it holds, draws,
                                 triangles; assemble.py reads it and writes one placement row per
                                 cluster in place of those refs
Every NIF is read back and checked (make_nif.verify).
"""
import argparse, json, math, os
import numpy as np
import make_nif as mn

KEEP = ("MK_Door", "MK_DoorStone")


def placed(rows, r):
    """Game-mesh rows of one piece moved to the ref's place (rotation about Z, uniform scale)."""
    a = math.radians(r["r"]); c, s = math.cos(a), math.sin(a)
    R = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
    t = np.array([r["x"], r["y"], r["z"]])
    out = []
    for mat, pos, nrm, uv, tri, tan, col in rows:
        tan2 = None if tan is None else np.c_[tan[:, :3] @ R.T, tan[:, 3:4]]
        out.append((mat, pos @ R.T * r.get("s", 1.0) + t, nrm @ R.T, uv, tri, tan2, col))
    return out


def flat_tangents(nrm):
    """A tangent frame for meshes exported without one (the block-outs): any unit vector normal to n."""
    a = np.where(np.abs(nrm[:, 2:3]) < .9, [[0, 0, 1]], [[1, 0, 0]])
    t = np.cross(a, nrm); t /= np.linalg.norm(t, axis=1, keepdims=True)
    return np.c_[t, np.ones(len(t))]


def combine(parts, origin):
    """[(mat, pos, nrm, uv, tri, tan, col)] -> one row per material, split under the vertex limit."""
    by = {}
    for p in parts:
        by.setdefault(p[0], []).append(p)
    rows = []
    for mat in sorted(by):
        cur = []
        def flush():
            if not cur:
                return
            off, tris = 0, []
            for p in cur:
                tris.append(p[4] + off); off += len(p[1])
            col = [p[6] if p[6] is not None else np.ones((len(p[1]), 4)) for p in cur]
            col = [np.c_[c, np.ones(len(c))] if c.shape[1] == 3 else c for c in col]
            rows.append((mat, np.vstack([p[1] for p in cur]) - origin, np.vstack([p[2] for p in cur]),
                         np.vstack([p[3] for p in cur]), np.vstack(tris), np.vstack([p[5] for p in cur]),
                         np.vstack(col)))
            cur.clear()
        nv = nt = 0
        for p in by[mat]:
            if nv + len(p[1]) >= mn.MAX_V or nt + len(p[4]) >= mn.MAX_V:
                flush(); nv = nt = 0
            cur.append(p); nv += len(p[1]); nt += len(p[4])
        flush()
    return rows


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser()
    ap.add_argument("kit"); ap.add_argument("layout"); ap.add_argument("out")
    ap.add_argument("--cluster", type=float, default=1024.0)
    ap.add_argument("--prefix", default="maya_")
    ap.add_argument("--tex-dir", default="textures\\maya\\")
    ap.add_argument("--name", default="MKC")
    ap.add_argument("--tex", default=os.path.join(here, "..", "assets", "textures"))
    a = ap.parse_args()
    kit = os.path.abspath(a.kit)
    layout = json.load(open(a.layout))
    hulls = json.load(open(os.path.join(kit, "collision.json")))
    matfile = mn.material_files(kit)
    os.makedirs(os.path.join(a.out, "meshes"), exist_ok=True)
    game, lod, clusters = {}, {}, {}
    for i, r in enumerate(layout):
        if r["p"] in KEEP:
            continue
        clusters.setdefault((math.floor(r["x"] / a.cluster), math.floor(r["y"] / a.cluster)), []).append(i)
    merged, before, after = {}, 0, 0
    for (ci, cj), idx in sorted(clusters.items()):
        name = f"{a.name}_{ci}_{cj}"
        origin = np.array([(ci + .5) * a.cluster, (cj + .5) * a.cluster, 0.0])
        parts, lparts, hs = [], [], []
        for i in idx:
            r = layout[i]; p = r["p"]
            if p not in game:
                game[p] = mn.read_glb(os.path.join(kit, "game", p + ".glb"), tangents=True)
                lod[p] = [(m, pos, nrm, uv, tri, flat_tangents(nrm), None)
                          for m, pos, nrm, uv, tri in mn.read_glb(os.path.join(kit, "lod", p + "_LOD.glb"))]
            parts += placed(game[p], r); lparts += placed(lod[p], r)
            a_ = math.radians(r["r"]); c, s = math.cos(a_), math.sin(a_)
            R = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]]) * r.get("s", 1.0)
            for h in hulls[p]:
                hs.append((np.asarray(h, float) @ R.T + [r["x"], r["y"], r["z"]] - origin).round(3).tolist())
            before += len(game[p])
        rows = combine(parts, origin)
        data, prims, hh = mn.build_rows(name, rows, hs, mn.MAT_STONE, a.tex_dir, matfile, a.tex, "", a.prefix)
        info = mn.verify(data, name, prims, hh)
        open(os.path.join(a.out, "meshes", name + ".nif"), "wb").write(data)
        lrows = combine(lparts, origin)
        ldata, lprims, _ = mn.build_rows(name + "_lod", lrows, [], mn.MAT_STONE, a.tex_dir, matfile, a.tex, "", a.prefix)
        mn.verify(ldata, name + "_lod", lprims, [])
        open(os.path.join(a.out, "meshes", name + "_lod.nif"), "wb").write(ldata)
        after += info["shapes"]
        merged[name] = {"origin": origin.tolist(), "refs": idx, "draws": info["shapes"], "tris": info["tris"],
                        "hulls": info["hulls"], "bytes": info["bytes"]}
        print("%-14s %4d refs  %2d draws (was %4d)  %7d tris  %4d hulls" % (
            name, len(idx), info["shapes"], sum(len(game[layout[i]["p"]]) for i in idx), info["tris"], info["hulls"]),
            flush=True)
    kept = sum(1 for r in layout if r["p"] in KEEP)
    json.dump({"cluster": a.cluster, "kept_separate": list(KEEP), "clusters": merged,
               "draws_before": before, "draws_after": after, "refs_kept_separate": kept},
              open(os.path.join(a.out, "merged.json"), "w"), indent=1)
    print(f"{len(merged)} clusters: kit draws {before} -> {after} (+ {kept} door refs kept separate)")


if __name__ == "__main__":
    main()
