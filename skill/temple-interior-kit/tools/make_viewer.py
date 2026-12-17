"""Assemble the walkable viewer for a set of compiled cells: one static folder, no server code.

    python3 make_viewer.py <compiled dir (holds cells/ and cells.json)> <out dir> [--kit <kit dir>] [--tex <px>]

Copies the viewer page and its three.js files, each piece twice (near: the decimated
view/<PIECE>.gltf.json from make_view_meshes.py; far: its plain LOD), the kit's materials.json and
collision hulls, the textures the materials use (with their paint-fade variants) as WebP at most
<px> wide (default 2048), and every cell. Serve it with `python3 -m http.server -d <out dir>`, or
publish the folder as it is: every file is a type a static host serves (.html .js .json .webp).
"""
import argparse, base64, glob, json, os, shutil, struct
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, "..", "assets")
VARIANT_TEX = ["paint_faded", "paint_faded_n", "paint_ghost", "paint_ghost_n", "icarved_faded", "icarved_ghost"]


def glb_json(path):
    b = open(path, "rb").read()
    jl = struct.unpack_from("<I", b, 12)[0]
    j = json.loads(b[20:20 + jl]); bl = struct.unpack_from("<I", b, 20 + jl)[0]
    j["buffers"][0]["uri"] = "data:application/octet-stream;base64," + base64.b64encode(b[28 + jl:28 + jl + bl]).decode()
    return j


def tris(j):
    return sum(j["accessors"][p["indices"]]["count"] // 3 for m in j["meshes"] for p in m["primitives"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src"); ap.add_argument("out")
    ap.add_argument("--kit", default=os.path.join(ASSETS, "kit"))
    ap.add_argument("--tex", type=int, default=2048)
    a = ap.parse_args()
    src, out, kit = a.src, a.out, a.kit
    for d in ("lib", "kit", "tex", "cells"):
        os.makedirs(os.path.join(out, d), exist_ok=True)
    shutil.copy(os.path.join(ASSETS, "viewer", "index.html"), out)
    for f in glob.glob(os.path.join(ASSETS, "viewer", "lib", "*.js")):
        shutil.copy(f, os.path.join(out, "lib"))
    for f in glob.glob(os.path.join(kit, "view", "MKI_*.gltf.json")):
        p = os.path.basename(f)[:-len(".gltf.json")]
        near = json.load(open(f))
        far = glb_json(os.path.join(kit, "lod", p + "_LOD.glb"))
        if tris(far) > tris(near):              # free-form pieces (tubes) have heavy LODs: the near mesh is lighter
            far = near
        json.dump(near, open(os.path.join(out, "kit", p + ".json"), "w"), separators=(",", ":"))
        json.dump(far, open(os.path.join(out, "kit", p + "_far.json"), "w"), separators=(",", ":"))
    shutil.copy(os.path.join(kit, "collision.json"), out)
    mats = json.load(open(os.path.join(kit, "materials.json")))
    json.dump(mats, open(os.path.join(out, "materials.json"), "w"))
    texdir = os.path.join(ASSETS, "textures")
    for n in sorted({f for _, f, _ in mats} | {f + "_n" for _, f, _ in mats} | set(VARIANT_TEX)):
        im = Image.open(os.path.join(texdir, n + ".png")).convert("RGB")
        if im.width > a.tex:
            im = im.resize((a.tex, round(im.height * a.tex / im.width)), Image.LANCZOS)
        im.save(os.path.join(out, "tex", n + ".webp"), quality=90 if n.endswith("_n") else 84)
    index = []
    for f in sorted(glob.glob(os.path.join(src, "cells", "*.json"))):
        c = json.load(open(f)); c.pop("spec", None)
        json.dump(c, open(os.path.join(out, "cells", os.path.basename(f)), "w"), separators=(",", ":"))
        index.append(dict(id=c["id"], name=c["name"], levels=c["levels"], refs=len(c["refs"]), rooms=len(c["rooms"])))
    json.dump(index, open(os.path.join(out, "cells.json"), "w"))
    print(len(index), "cells ->", out)


if __name__ == "__main__":
    main()
