"""Build a place end to end into <place>/viewer/ (ready to serve and review).

    python3 build.py <place_dir> [--steps layout,kit,weather,plants,collision,viewer] [--copy]
                     [--wear 0..2] [--moss 0..2] [--amount all=1,drape=1,climb=1,wrap=1,cover=1,scatter=1]

<place_dir> holds layout.py, weather_spec.json, dressing_spec.json and optionally
pieces_*.py (new pieces for this place). Steps (default: all, in order):
  layout     python3 layout.py -> viewer/layout.json (+ terrain_report.json, and the terrain/water
             meshes via terrain_export.py when the layout called use_terrain)
  kit        build_kit.py --skip-existing --layout (builds new pieces + any missing cull variants
             into the shared assets/kit; textures are generated first if assets/textures is empty),
             then make_game.py (the game meshes of new or changed pieces, assets/kit/game)
  weather    weathering.py -> viewer/weather
  plants     plants.py     -> viewer/plants
  collision  collision.py  -> viewer/collision (+ collision_report.json)
  viewer     viewer/index.html + kit/ + textures/ (symlinks; --copy for a publishable copy)
To rebuild changed pieces run build_kit.py --only ... yourself (skip-existing keeps old ones).
"""
import argparse, glob, os, shutil, subprocess, sys
T = os.path.dirname(os.path.abspath(__file__))
SK = os.path.dirname(T)
KIT, TEX = os.path.join(SK, "assets", "kit"), os.path.join(SK, "assets", "textures")
ap = argparse.ArgumentParser()
ap.add_argument("place"); ap.add_argument("--steps", default="layout,kit,weather,plants,collision,viewer")
ap.add_argument("--copy", action="store_true")
ap.add_argument("--wear", help="weathering: gain on wear/discolouration (1 = as in weather_spec)")
ap.add_argument("--moss", help="weathering: gain on moss")
ap.add_argument("--amount", default="", help="plants: e.g. 'all=1.2,drape=.5' (1 = as in dressing_spec)")
a = ap.parse_args()
P = os.path.abspath(a.place); V = os.path.join(P, "viewer"); os.makedirs(V, exist_ok=True)
LAY = os.path.join(V, "layout.json")
steps = a.steps.split(",")


ENV = dict(os.environ, PYTHONPATH=T + os.pathsep + os.environ.get("PYTHONPATH", ""))


def run(*cmd):
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True, env=ENV)


py = sys.executable
if "layout" in steps:
    run(py, os.path.join(P, "layout.py"), LAY)
GROUND = []
if os.path.exists(os.path.join(V, "terrain_site.json")):        # layout used Skyrim terrain
    if "layout" in steps or not os.path.exists(os.path.join(V, "terrain", "terrain_local.npz")):
        run(py, os.path.join(T, "terrain_export.py"), V)
    GROUND = ["--ground", os.path.join(V, "terrain", "terrain_local.npz")]
if "kit" in steps:
    if not os.path.exists(os.path.join(TEX, "masonry.png")):
        for g in ("textures_stone.py", "textures_weather.py", "textures_plants.py"):
            run(py, os.path.join(T, g), TEX)
    extra = []
    for f in sorted(glob.glob(os.path.join(P, "pieces_*.py"))):
        extra += ["--pieces", f]
    run(py, os.path.join(T, "build_kit.py"), "--out", KIT, "--tex", TEX, "--skip-existing", "--layout", LAY, *extra)
    run(py, os.path.join(T, "make_game.py"), KIT)
    run(py, os.path.join(T, "catalog.py"))
if "weather" in steps and os.path.exists(os.path.join(P, "weather_spec.json")):
    run(py, os.path.join(T, "weathering.py"), "--kit", KIT, "--tex", TEX, "--layout", LAY,
        "--spec", os.path.join(P, "weather_spec.json"), "--out", os.path.join(V, "weather"), *GROUND,
        *(["--wear", a.wear] if a.wear else []), *(["--moss", a.moss] if a.moss else []))
if "plants" in steps and os.path.exists(os.path.join(P, "dressing_spec.json")):
    run(py, os.path.join(T, "plants.py"), "--kit", KIT, "--tex", TEX, "--layout", LAY,
        "--spec", os.path.join(P, "dressing_spec.json"), "--out", os.path.join(V, "plants"), *GROUND,
        *(["--amount", a.amount] if a.amount else []))
if "collision" in steps:
    run(py, os.path.join(T, "collision.py"), "--kit", KIT, "--layout", LAY, "--out", os.path.join(V, "collision"), *GROUND)
if "viewer" in steps:
    shutil.copy(os.path.join(SK, "viewer", "index.html"), os.path.join(V, "index.html"))
    if os.path.isdir(os.path.join(V, "lib")):
        shutil.rmtree(os.path.join(V, "lib"))
    shutil.copytree(os.path.join(SK, "viewer", "lib"), os.path.join(V, "lib"))
    for name, src in (("kit", KIT), ("textures", TEX)):
        dst = os.path.join(V, name)
        if os.path.islink(dst) or os.path.isfile(dst):
            os.remove(dst)
        elif os.path.isdir(dst):
            shutil.rmtree(dst)
        if a.copy:
            shutil.copytree(src, dst, ignore=shutil.ignore_patterns("*.blend*", "*.fbx", "*.obj", "*.mtl", "col"))
        else:
            os.symlink(src, dst)
    print("viewer ready:", V, "-> cd there && python3 -m http.server 8765")
