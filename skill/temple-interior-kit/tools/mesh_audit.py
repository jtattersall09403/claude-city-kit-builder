"""Measure how 'computer-generated' a kit piece looks, fast, without rendering.

    python3 mesh_audit.py kit/MKI_Wall.glb [more.glb ...] [--seams 0:-128,0:128,1:0] [--json out.json]
                          [--marks marks.json]   # failing edges/patches, drawn by piece.html?marks=
    python3 mesh_audit.py --tex tex/             # normal-map fine-detail check

Real worn stone, plaster and timber have no straight line, flat patch or evenly bent curve
longer than a few centimetres (1 Skyrim unit = 1.43 cm). Irregularity is stacked at every
scale, and every edge is broken and rounded, so it catches a thin uneven highlight rather than
a crisp crease. Geometry carries this down to about 1 cm; the 2K normal maps (1 texel = 1.8 mm
at 2048 px per 256 u) carry the millimetre scale. This tool measures both.

Mesh metrics, over visible faces (faces lying on a module seam plane are skipped, since a
neighbour covers them):
  flat      largest coplanar patch (normals within 0.5 deg, within 0.05 u of one plane), in u
  straight  longest straight run of a feature line (dihedral > 15 deg, bends < 1.5 deg,
            off-chord < 0.08 u), in u
  crease    hard convex creases (dihedral > 40 deg), metres per m^2 of visible surface: a
            broken edge rolls off over several small bends, so a hard crease is a CG tell
  facet     long edges (> 3 u) with a visible bend (> 15 deg), metres per m^2: faceting
  arc       longest run of a feature chain whose curvature is even (coefficient of
            variation < 0.15 over 4 u windows): a uniform curve, in u
  rough@r   median residual (u) of vertices from a plane fitted over radius r = 2, 6, 16 u:
            the multiscale irregularity. smooth@6 = share of vertices whose residual is
            under 0.03 u (locally dead-flat)
  maxedge   longest visible triangle edge, in u

The verdict limits (LIMITS) are what every piece must pass before it ships.
"""
import sys, os, json, struct, math
import numpy as np
from scipy.spatial import cKDTree

LIMITS = dict(flat=6.0, straight=4.0, crease=0.25, facet=0.25, arc=6.0, smooth6=0.04, rough2=0.02, rough6=0.06,
              rough16=0.15, maxedge=8.0)


def read_glb(path):
    b = open(path, "rb").read()
    jl = struct.unpack_from("<I", b, 12)[0]
    j = json.loads(b[20:20 + jl])
    off = 20 + jl
    bin_ = b[off + 8:off + 8 + struct.unpack_from("<I", b, off)[0]]
    CT = {5126: np.float32, 5125: np.uint32, 5123: np.uint16, 5121: np.uint8}
    NC = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}

    def acc(i):
        a = j["accessors"][i]; bv = j["bufferViews"][a["bufferView"]]
        o = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
        n = a["count"] * NC[a["type"]]
        return np.frombuffer(bin_, CT[a["componentType"]], n, o).reshape(a["count"], NC[a["type"]])
    V, F, M = [], [], []
    base = 0
    mnames = [m.get("name", "") for m in j.get("materials", [])]
    for mesh in j["meshes"]:
        for p in mesh["primitives"]:
            v = acc(p["attributes"]["POSITION"]).astype(np.float64)
            f = acc(p["indices"]).reshape(-1, 3).astype(np.int64) + base
            V.append(v); F.append(f); M += [mnames[p["material"]] if "material" in p else ""] * len(f)
            base += len(v)
    return np.vstack(V), np.vstack(F), np.array(M)


def weld(V, F, tol=1e-3):
    q = np.round(V / tol).astype(np.int64)
    _, idx, inv = np.unique(q, axis=0, return_index=True, return_inverse=True)
    F2 = inv.reshape(-1)[F]
    keep = (F2[:, 0] != F2[:, 1]) & (F2[:, 1] != F2[:, 2]) & (F2[:, 0] != F2[:, 2])
    return V[idx], F2, keep


def audit(path, seams=(), mat_skip=("Mortar",), marks=None):
    V, F, M = read_glb(path)
    V, F, keep = weld(V, F)
    F, M = F[keep], M[keep]
    a, b, c = V[F[:, 0]], V[F[:, 1]], V[F[:, 2]]
    cr = np.cross(b - a, c - a)
    area = np.linalg.norm(cr, axis=1) * .5
    N = cr / np.maximum(area[:, None] * 2, 1e-12)
    ok = area > 1e-6
    # hidden: on a seam plane
    vis = ok.copy()
    for ax, val in seams:
        on = (np.abs(a[:, ax] - val) < .05) & (np.abs(b[:, ax] - val) < .05) & (np.abs(c[:, ax] - val) < .05)
        vis &= ~on
    # edges -> faces
    E = np.sort(np.stack([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]], 1).reshape(-1, 2), 1)
    fid = np.repeat(np.arange(len(F)), 3)
    o = np.lexsort((E[:, 1], E[:, 0]))
    E, fid = E[o], fid[o]
    same = np.all(E[1:] == E[:-1], 1)
    pi = np.where(same)[0]
    e2 = E[pi]; f1 = fid[pi]; f2 = fid[pi + 1]
    pv = vis[f1] | vis[f2]
    pv &= ok[f1] & ok[f2]
    e2, f1, f2 = e2[pv], f1[pv], f2[pv]
    # edges lying in a seam plane meet the neighbour piece: not visible
    on_seam = np.zeros(len(e2), bool)
    for ax, val in seams:
        on_seam |= (np.abs(V[e2[:, 0], ax] - val) < .05) & (np.abs(V[e2[:, 1], ax] - val) < .05)
    e2, f1, f2 = e2[~on_seam], f1[~on_seam], f2[~on_seam]
    dih = np.degrees(np.arccos(np.clip(np.einsum("ij,ij->i", N[f1], N[f2]), -1, 1)))
    el = np.linalg.norm(V[e2[:, 1]] - V[e2[:, 0]], axis=1)
    # convex: f2's far vertex lies behind f1's plane
    far = F[f2].sum(1) - e2.sum(1)
    convex = np.einsum("ij,ij->i", V[far] - V[e2[:, 0]], N[f1]) < -1e-6
    r = {"file": os.path.basename(path), "tris": int(len(F)), "vis_tris": int(vis.sum())}
    m2 = max(float(area[vis].sum()) * (1.43 / 100) ** 2, 1e-6)       # visible area, m^2
    r["area_m2"] = round(m2, 2)
    r["crease"] = round(float(el[(dih > 40) & convex].sum()) * .0143 / m2, 3)   # m of hard crease per m^2
    if ((dih > 40) & convex).any():
        k = np.argmax(np.where((dih > 40) & convex, el, 0))
        r["crease_at"] = [round(float(x)) for x in V[e2[k]].mean(0)]
    r["facet"] = round(float(el[(el > 3) & (dih > 15)].sum()) * .0143 / m2, 3)    # m of facet line per m^2
    # per-material breakdown of hard convex creases
    mc = {}
    for m_, l_ in zip(M[f1][(dih > 40) & convex], el[(dih > 40) & convex]):
        mc[m_] = mc.get(m_, 0) + l_
    r["crease_by"] = {k: round(float(v)) for k, v in sorted(mc.items(), key=lambda t: -t[1])}
    # maxedge over visible faces
    vf = np.where(vis)[0]
    L = np.stack([np.linalg.norm(b - a, axis=1), np.linalg.norm(c - b, axis=1), np.linalg.norm(a - c, axis=1)], 1)
    r["maxedge"] = round(float(L[vf].max()), 1) if len(vf) else 0
    # flat patches: union-find over edges with dihedral < 1 deg, then check coplanarity of the region
    par = np.arange(len(F))

    def find(x):
        while par[x] != x:
            par[x] = par[par[x]]; x = par[x]
        return x
    for i in np.where((dih < 0.5) & vis[f1] & vis[f2])[0]:
        x, y = find(f1[i]), find(f2[i])
        if x != y:
            par[x] = y
    roots = np.array([find(i) for i in range(len(F))])
    best = 0.0; worst = None
    vr = roots[vis]
    uniq, counts = np.unique(vr, return_counts=True)
    for rt in uniq[counts >= 2]:
        fs = np.where(roots == rt)[0]
        P = V[np.unique(F[fs])]
        n0 = N[fs].mean(0); n0 /= np.linalg.norm(n0)
        d = P @ n0
        if np.ptp(d) > .05:
            continue
        ext = float(np.linalg.norm(np.ptp(P - np.outer(d, n0), axis=0)))
        if ext > 3 and marks is not None:
            marks.setdefault("flat", []).append(np.unique(F[fs]).size and V[F[fs]].reshape(-1, 3).tolist())
        if ext > best:
            best, worst = ext, P.mean(0); r["flat_mat"] = str(M[fs[0]])
    r["flat"] = round(best, 1)
    if worst is not None:
        r["flat_at"] = [round(float(x)) for x in worst]
    # straight runs along visible edges
    sel = dih > 15
    fe = e2[sel]
    adj = {}
    for k, (p, q) in enumerate(fe):
        adj.setdefault(p, []).append(k); adj.setdefault(q, []).append(k)
    dirs = V[fe[:, 1]] - V[fe[:, 0]]
    dl = np.linalg.norm(dirs, axis=1); dirs = dirs / np.maximum(dl, 1e-9)[:, None]
    used = np.zeros(len(fe), bool)
    best = 0.0; where = None; nlong = 0; runs = []
    cos15 = math.cos(math.radians(1.5))
    for k0 in np.argsort(-dl):
        if used[k0]:
            continue
        used[k0] = True
        chain = [fe[k0, 0], fe[k0, 1]]
        for end in (1, 0):
            cur = chain[-1] if end else chain[0]
            prev = chain[-2] if end else chain[1]
            while True:
                dv = V[cur] - V[prev]; dv /= max(np.linalg.norm(dv), 1e-9)
                nxt = None
                for k in adj.get(cur, ()):
                    if used[k]:
                        continue
                    o_ = fe[k, 1] if fe[k, 0] == cur else fe[k, 0]
                    dn = V[o_] - V[cur]; dn /= max(np.linalg.norm(dn), 1e-9)
                    if dn @ dv > cos15:
                        # off-chord test against the run so far
                        s0 = V[chain[0] if end else chain[-1]]
                        ch = V[o_] - s0; chl = np.linalg.norm(ch)
                        pts = V[chain] - s0
                        off = np.linalg.norm(pts - np.outer(pts @ ch / max(chl, 1e-9), ch / max(chl, 1e-9)), axis=1)
                        if off.max() < .08:
                            nxt = (k, o_); break
                if nxt is None:
                    break
                used[nxt[0]] = True
                prev, cur = cur, nxt[1]
                if end:
                    chain.append(cur)
                else:
                    chain.insert(0, cur)
        ln = float(np.linalg.norm(V[chain[-1]] - V[chain[0]]))
        if ln > 3:
            nlong += 1; runs.append(V[[chain[0], chain[-1]]].tolist())
        if ln > best:
            best, where = ln, (V[chain[0]] + V[chain[-1]]) / 2
    r["straight"] = round(best, 1); r["straight_n"] = nlong
    if marks is not None:
        marks["straight"] = runs
        hc = (dih > 40) & convex
        marks["crease"] = V[e2[hc]].tolist()
        marks["facet"] = V[e2[(el > 3) & (dih > 15)]].tolist()
    if where is not None:
        r["straight_at"] = [round(float(x)) for x in where]
    # uniform curves: walk feature chains (dihedral > 15) and look at turning per length
    r["arc"] = round(_arcs(V, e2[dih > 15]), 1)
    # multiscale roughness on visible, non-mortar vertices
    vm = vis & ~np.isin(M, mat_skip)
    vv = np.unique(F[vm])
    P = V[vv]
    tree = cKDTree(V[np.unique(F[vis])])
    Pall = V[np.unique(F[vis])]
    rng = np.random.default_rng(0)
    samp = P[rng.choice(len(P), min(len(P), 6000), replace=False)] if len(P) else P
    for rad in (2, 6, 16):
        res = []
        for p, nb in zip(samp, tree.query_ball_point(samp, rad)):
            if len(nb) < 6:
                continue
            Q = Pall[nb] - Pall[nb].mean(0)
            w, U = np.linalg.eigh(Q.T @ Q)
            res.append(abs((p - Pall[nb].mean(0)) @ U[:, 0]))
        res = np.array(res) if res else np.zeros(1)
        r[f"rough{rad}"] = round(float(np.median(res)), 3)
        if rad == 6:
            r["smooth6"] = round(float((res < .03).mean()), 3)
    fails = []
    for k, lim in LIMITS.items():
        v = r.get(k, 0)
        bad = v < lim if k.startswith("rough") else v > lim
        if bad:
            fails.append(k)
    r["fail"] = fails
    return r


def _arcs(V, fe):
    adj = {}
    for k, (p, q) in enumerate(fe):
        adj.setdefault(p, []).append(q); adj.setdefault(q, []).append(p)
    seen = set(); best = 0.0
    for s in adj:
        if len(adj[s]) == 2 or s in seen:
            continue
        for n0 in adj[s]:
            path = [s, n0]
            while len(adj.get(path[-1], ())) == 2 and path[-1] not in seen:
                seen.add(path[-1])
                a, b_ = adj[path[-1]]
                nx = a if a != path[-2] else b_
                if nx == path[0]:
                    break
                path.append(nx)
            best = max(best, _even_run(V[path]))
    return best


def _even_run(P):
    if len(P) < 5:
        return 0.0
    seg = np.diff(P, axis=0); sl = np.linalg.norm(seg, axis=1)
    d = seg / np.maximum(sl, 1e-9)[:, None]
    turn = np.arccos(np.clip(np.einsum("ij,ij->i", d[1:], d[:-1]), -1, 1))
    k = turn / np.maximum((sl[1:] + sl[:-1]) / 2, 1e-9)      # curvature per vertex
    s = np.concatenate([[0], np.cumsum((sl[1:] + sl[:-1]) / 2)])
    best = 0.0; i = 0
    for j in range(len(k)):
        while s[j] - s[i] > 4:
            i += 1
        w = k[i:j + 1]
        if s[j] - s[i] > 2 and w.mean() > .01 and w.std() / w.mean() < .15:
            # extend the even window as long as it stays even
            best = max(best, s[j] - s[i])
    # merge: longest stretch whose windows are all even
    run = 0.0; cur0 = None
    for j in range(len(k)):
        lo = np.searchsorted(s, s[j] - 4)
        w = k[lo:j + 1]
        even = s[j] - s[lo] > 2 and w.mean() > .01 and w.std() / w.mean() < .15
        if even:
            cur0 = lo if cur0 is None else cur0
            run = max(run, s[j] - s[cur0])
        else:
            cur0 = None
    return max(best, run)


def tex_audit(d):
    """Normal-map fine detail: mean angle (deg) of the normal from flat at 1, 4 and 16 px scales."""
    from PIL import Image
    out = {}
    for fn in sorted(os.listdir(d)):
        if not fn.endswith("_n.png"):
            continue
        im = np.asarray(Image.open(os.path.join(d, fn)).convert("RGB"), np.float32) / 127.5 - 1
        h, w = im.shape[:2]
        n = im / np.maximum(np.linalg.norm(im, axis=2, keepdims=True), 1e-6)
        row = {"px": w}
        for s in (1, 4, 16):
            k = n[:h - h % s, :w - w % s].reshape(h // s, s, w // s, s, 3).mean((1, 3))
            fine = n[:h - h % s:s, :w - w % s:s] - k if s > 1 else n
            # deviation of each block from its neighbourhood: angle between block mean and its 3x3 blurred mean
            kb = (np.roll(k, 1, 0) + np.roll(k, -1, 0) + np.roll(k, 1, 1) + np.roll(k, -1, 1) + k) / 5
            c = np.einsum("ijk,ijk->ij", k, kb) / np.maximum(np.linalg.norm(k, axis=2) * np.linalg.norm(kb, axis=2), 1e-6)
            row[f"detail{s}px"] = round(float(np.degrees(np.arccos(np.clip(c, -1, 1))).mean()), 2)
        flat = np.degrees(np.arccos(np.clip(n[..., 2], -1, 1)))
        row["dead_flat"] = round(float((flat < .5).mean()), 3)
        out[fn] = row
    return out


if __name__ == "__main__":
    args = sys.argv[1:]
    if args and args[0] == "--tex":
        for k, v in tex_audit(args[1]).items():
            print(k, v)
        sys.exit(0)
    seams, jout, files, mout = [], None, [], None
    i = 0
    while i < len(args):
        if args[i] == "--seams":
            seams = [(int(s.split(":")[0]), float(s.split(":")[1])) for s in args[i + 1].split(",")]; i += 2
        elif args[i] == "--marks":
            mout = args[i + 1]; i += 2
        elif args[i] == "--json":
            jout = args[i + 1]; i += 2
        else:
            files.append(args[i]); i += 1
    rows = []
    for f in files:
        sm = seams
        st = f[:-4] + ".stats.json"
        ks = os.path.join(os.path.dirname(f), "kit_stats.json")      # build_kit records each piece's seams
        if not sm and os.path.exists(st):
            sm = [tuple(s) for s in json.load(open(st)).get("seams", [])]
        elif not sm and os.path.exists(ks):
            sm = [tuple(s) for s in json.load(open(ks)).get(os.path.basename(f)[:-4], {}).get("seams", [])]
        mk = {} if mout else None
        r = audit(f, sm, marks=mk); rows.append(r)
        if mout:
            json.dump(mk, open(mout if len(files) == 1 else mout.replace(".json", "_" + os.path.basename(f)[:-4] + ".json"), "w"))
        print(json.dumps(r))
    if jout:
        json.dump(rows, open(jout, "w"), indent=1)
    sys.exit(1 if any(r["fail"] for r in rows) else 0)
