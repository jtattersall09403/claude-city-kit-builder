"""Assemble the walkable viewer for a set of compiled cells: one static folder, no server code.

    python3 make_viewer.py <compiled dir (holds cells/ and cells.json)> <out dir> [--kit <kit dir>]
                           [--textures <material PNG dir>] [--tex <px>]

Copies the viewer page and its three.js files, each piece's game mesh (<kit>/game/<PIECE>.glb from
make_game.py, the mesh the NIF carries) as a self-contained glTF, the kit's shared material
textures (colour and normal map, paint-fade variants too) as WebP at most <px> wide (default
1024), kit/tex.json (material -> its two textures, as the NIFs name them), the collision hulls,
and every cell. Serve it with `python3 -m http.server -d <out dir>`, or publish the folder as
it is: every file is a type a static host serves (.html .js .json .webp).
"""
import argparse, base64, glob, json, os, shutil, struct, sys
from PIL import Image
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from make_nif import VARIANTS, textures

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, "..", "assets")


def glb_json(path):
    b = open(path, "rb").read()
    jl = struct.unpack_from("<I", b, 12)[0]
    j = json.loads(b[20:20 + jl]); bl = struct.unpack_from("<I", b, 20 + jl)[0]
    j["buffers"][0]["uri"] = "data:application/octet-stream;base64," + base64.b64encode(b[28 + jl:28 + jl + bl]).decode()
    return j


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src"); ap.add_argument("out")
    ap.add_argument("--kit", default=os.path.join(ASSETS, "kit"))
    ap.add_argument("--textures", default=os.path.join(ASSETS, "textures"))
    ap.add_argument("--tex", type=int, default=1024)
    a = ap.parse_args()
    src, out, kit = a.src, a.out, a.kit
    for d in ("lib", "kit", "tex", "cells"):
        os.makedirs(os.path.join(out, d), exist_ok=True)
    shutil.copy(os.path.join(ASSETS, "viewer", "index.html"), out)
    for f in glob.glob(os.path.join(ASSETS, "viewer", "lib", "*.js")):
        shutil.copy(f, os.path.join(out, "lib"))
    game = os.path.join(kit, "game")
    for f in sorted(glob.glob(os.path.join(game, "MKI_*.glb"))):
        p = os.path.basename(f)[:-4]
        json.dump(glb_json(f), open(os.path.join(out, "kit", p + ".json"), "w"), separators=(",", ":"))
    shutil.copy(os.path.join(kit, "collision.json"), out)
    matfile = {m: f for m, f, _ in json.load(open(os.path.join(kit, "materials.json")))}
    texset = {m: textures(m, "", matfile, a.textures) for m in matfile}
    texset.update({f"{m}__{v}": textures(m, v, matfile, a.textures) for v in VARIANTS for m in VARIANTS[v]})
    json.dump(texset, open(os.path.join(out, "kit", "tex.json"), "w"))
    for n in sorted({x for pair in texset.values() for x in pair}):
        im = Image.open(os.path.join(a.textures, n + ".png")).convert("RGB")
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
