"""Assemble the walkable viewer for a set of compiled cells: one static folder, no server code.

    python3 make_viewer.py <compiled dir (holds cells/ and cells.json)> <out dir>

Copies the viewer page and its three.js files, the kit pieces as glTF JSON, the textures as WebP,
the kit's collision hulls and every cell. Serve it with `python3 -m http.server -d <out dir>`, or
publish the folder as it is: every file is a type a static host serves (.html .js .json .webp).
"""
import glob, json, os, shutil, sys
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, "..", "assets")


def main(src, out):
    for d in ("lib", "kit", "tex", "cells"):
        os.makedirs(os.path.join(out, d), exist_ok=True)
    shutil.copy(os.path.join(ASSETS, "viewer", "index.html"), out)
    for f in glob.glob(os.path.join(ASSETS, "viewer", "lib", "*.js")):
        shutil.copy(f, os.path.join(out, "lib"))
    for f in glob.glob(os.path.join(ASSETS, "kit", "MKI_*.gltf.json")):
        shutil.copy(f, os.path.join(out, "kit", os.path.basename(f).replace(".gltf.json", ".json")))
    shutil.copy(os.path.join(ASSETS, "kit", "collision.json"), out)
    for f in glob.glob(os.path.join(ASSETS, "textures", "int_*.png")):
        n = os.path.basename(f)[:-4]
        Image.open(f).convert("RGB").save(os.path.join(out, "tex", n + ".webp"), quality=92 if n.endswith("_n") else 86)
    index = []
    for f in sorted(glob.glob(os.path.join(src, "cells", "*.json"))):
        c = json.load(open(f)); c.pop("spec", None)
        json.dump(c, open(os.path.join(out, "cells", os.path.basename(f)), "w"), separators=(",", ":"))
        index.append(dict(id=c["id"], name=c["name"], levels=c["levels"], refs=len(c["refs"]), rooms=len(c["rooms"])))
    json.dump(index, open(os.path.join(out, "cells.json"), "w"))
    print(len(index), "cells ->", out)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
