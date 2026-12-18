"""Lean, self-contained copy of a place's viewer for publishing (artifact / web host).

    python3 publish_copy.py <place>/viewer <out_dir> [--tex 2048] [--decals] [--sculpts] [--glb] [--max-mb 120]

- meshes: every .gltf.json used (kit pieces the layout references + the catalogue's base pieces,
  plant/ivy library, moss, collision, terrain). Kit pieces are their game meshes (kit/game/, what
  ships); the sculpts only where a piece has no game mesh, or all of them with --sculpts (for
  sculpt=1); kept as .gltf.json (the artifact host serves JSON,
  not .glb), or with --glb converted to binary .glb for other hosts (~25% smaller)
- textures: albedo + normal maps resized to --tex; JPEG, except maps whose alpha matters (PNG)
- weathering decals (WX_) are large and left out unless --decals; moss (MX_) is kept
- index.html as is (it finds each map as .png or .jpg), patched only for .glb with --glb
Prints the size per folder; warns above --max-mb (artifact uploads take ~64 MiB per call).
"""
import argparse, base64, json, os, re, shutil, struct
from PIL import Image

ap = argparse.ArgumentParser()
ap.add_argument("viewer"); ap.add_argument("out")
ap.add_argument("--tex", type=int, default=2048); ap.add_argument("--decals", action="store_true")
ap.add_argument("--max-mb", type=float, default=120); ap.add_argument("--glb", action="store_true")
ap.add_argument("--sculpts", action="store_true")
a = ap.parse_args()
V, O = os.path.abspath(a.viewer), os.path.abspath(a.out)
if os.path.exists(O):
    shutil.rmtree(O)
os.makedirs(O)
ALPHA = {"plants_atlas", "moss_fringe", "weather_atlas"}
TEXS = ["masonry", "paving", "trim", "accent", "roofcap", "wood", "monolith", "mortar", "carved", "rubble",
        "weather_atlas", "moss", "moss_fringe", "plants_atlas", "bark"]


def glb(src, dst):
    if not a.glb:                                    # keep glTF JSON, same name
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy(src, dst[:-4] + ".gltf.json" if dst.endswith(".glb") else dst)
        return
    j = json.load(open(src))
    b = j["buffers"][0]
    bin_ = base64.b64decode(b.pop("uri").split(",", 1)[1]); b["byteLength"] = len(bin_)
    js = json.dumps(j, separators=(",", ":")).encode(); js += b" " * ((4 - len(js) % 4) % 4)
    bin_ += b"\0" * ((4 - len(bin_) % 4) % 4)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with open(dst, "wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(bin_)))
        f.write(struct.pack("<II", len(js), 0x4E4F534A) + js + struct.pack("<II", len(bin_), 0x004E4942) + bin_)


EXT = ".glb" if a.glb else ".gltf.json"


def P(*x):
    return os.path.join(V, *x)


# kit
lay = json.load(open(P("layout.json")))
stats = json.load(open(P("kit", "kit_stats.json")))
pieces = {r["p"] for r in lay} | {k for k, v in stats.items() if not v.get("variant_of")}   # + catalogue
for p in sorted(pieces):
    game = os.path.exists(P("kit", "game", p + ".gltf.json"))
    if game:
        glb(P("kit", "game", p + ".gltf.json"), os.path.join(O, "kit", "game", p + ".glb"))
    if (a.sculpts or not game) and os.path.exists(P("kit", p + ".gltf.json")):
        glb(P("kit", p + ".gltf.json"), os.path.join(O, "kit", p + ".glb"))
shutil.copy(P("kit", "kit_stats.json"), os.path.join(O, "kit"))
if os.path.exists(P("kit", "game", "game_stats.json")):
    shutil.copy(P("kit", "game", "game_stats.json"), os.path.join(O, "kit", "game"))
for f in ("layout.json", "lights.json", "terrain_site.json", "terrain_report.json"):
    if os.path.exists(P(f)):
        shutil.copy(P(f), O)
# layers
if os.path.exists(P("plants", "plants.json")):
    idx = json.load(open(P("plants", "plants.json")))
    refs = json.load(open(P("plants", "plants_layout.json")))
    for n in idx["lib"]:                              # the viewer loads the whole library
        glb(P("plants", "lib", n + ".gltf.json"), os.path.join(O, "plants", "lib", n + ".glb"))
    for f in idx.get("ivy", []):
        glb(P("plants", f["file"]), os.path.join(O, "plants", f["file"].replace(".gltf.json", EXT)))
        f["file"] = f["file"].replace(".gltf.json", EXT)
    json.dump(idx, open(os.path.join(O, "plants", "plants.json"), "w"))
    shutil.copy(P("plants", "plants_layout.json"), os.path.join(O, "plants"))
if os.path.exists(P("weather", "weathering.json")):
    idx = json.load(open(P("weather", "weathering.json")))
    keep = [f for f in idx["files"] if a.decals or not f["file"].startswith("WX_")]
    for f in keep:
        glb(P("weather", f["file"]), os.path.join(O, "weather", f["file"].replace(".gltf.json", EXT)))
        f["file"] = f["file"].replace(".gltf.json", EXT)
    idx["tris"] = sum(f.get("tris", 0) for f in keep) or idx.get("tris", 0)
    idx["files"] = keep
    json.dump(idx, open(os.path.join(O, "weather", "weathering.json"), "w"))
for d, names in (("collision", ["scene_col"]), ("terrain", ["terrain", "water"])):
    for n in names:
        if os.path.exists(P(d, n + ".gltf.json")):
            glb(P(d, n + ".gltf.json"), os.path.join(O, d, n + ".glb"))
    for f in ("collision_report.json",):
        if os.path.exists(P(d, f)):
            shutil.copy(P(d, f), os.path.join(O, d))
# textures
os.makedirs(os.path.join(O, "textures"))
for n in TEXS:
    for suf in ("", "_n"):
        src = P("textures", n + suf + ".png")
        if not os.path.exists(src):
            continue
        im = Image.open(src)
        im = im.resize((min(a.tex, im.width), min(a.tex, im.height)), Image.LANCZOS)
        if n in ALPHA and suf == "":
            im.save(os.path.join(O, "textures", n + ".png"), optimize=True)
        else:
            im.convert("RGB").save(os.path.join(O, "textures", n + suf + ".jpg"), quality=88)
# viewer
shutil.copytree(P("lib"), os.path.join(O, "lib"))
h = open(P("index.html")).read()
if a.glb:
  h = h.replace("async function loadGLTF(url){",
              "async function loadGLTF(url){\n  if (url.endsWith('.glb')) return loader.parseAsync(await getFile(url, 'arrayBuffer'), '');")
  h = re.sub(r"(['`/])((?:kit|plants/lib|terrain|collision)/[^'`]*?)\.gltf\.json", r"\1\2.glb", h)
open(os.path.join(O, "index.html"), "w").write(h)
tot = 0
for d in sorted(os.listdir(O)):
    s = sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(os.path.join(O, d)) for f in fs) \
        if os.path.isdir(os.path.join(O, d)) else os.path.getsize(os.path.join(O, d))
    tot += s; print(f"{d:14s} {s / 1e6:7.1f} MB")
print(f"total {tot / 1e6:.1f} MB, {sum(len(fs) for _, _, fs in os.walk(O))} files")
if tot / 1e6 > a.max_mb:
    print(f"WARNING: above {a.max_mb} MB: publish in several calls or lower --tex")
