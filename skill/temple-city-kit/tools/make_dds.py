"""Convert the kit's PNG textures to Skyrim SE DDS with full mip chains.

    python3 make_dds.py <texdir> <outdir> [--prefix maya_]

Albedo without alpha -> BC1 (DXT1); albedo with alpha (decals, moss, plants) -> BC3 (DXT5);
normal maps -> BC3 with the alpha channel used by Skyrim as the specular mask (stone: low).
Output names: <prefix><name>.dds and <prefix><name>_n.dds (Skyrim's _n convention).
Mips are box-filtered in linear light for albedo; each level is encoded with Pillow's BCn encoder
and spliced into one file (Pillow writes a single level).
"""
import argparse, glob, io, os, struct
import numpy as np
from PIL import Image

ap = argparse.ArgumentParser()
ap.add_argument("texdir"); ap.add_argument("outdir"); ap.add_argument("--prefix", default="maya_")
a = ap.parse_args()
os.makedirs(a.outdir, exist_ok=True)
SPEC = {"wood": 40, "bark": 30, "plants_atlas": 70, "moss": 20, "moss_fringe": 20, "mortar": 10}


def mips(img, srgb):
    arr = np.asarray(img, np.float32) / 255
    if srgb:
        arr[..., :3] = arr[..., :3] ** 2.2
    out = []
    while True:
        lv = arr.copy()
        if srgb:
            lv[..., :3] = lv[..., :3] ** (1 / 2.2)
        out.append(Image.fromarray((lv.clip(0, 1) * 255 + .5).astype(np.uint8), img.mode))
        h, w = arr.shape[:2]
        if h <= 4 or w <= 4:
            return out
        arr = arr[:h // 2 * 2, :w // 2 * 2].reshape(h // 2, 2, w // 2, 2, -1).mean((1, 3))


def write(levels, fmt, path):
    data = b""; head = None
    for im in levels:
        b = io.BytesIO(); im.save(b, "DDS", pixel_format=fmt); d = b.getvalue()
        if head is None:
            head = bytearray(d[:128])
        data += d[128:]
    struct.pack_into("<I", head, 8, struct.unpack_from("<I", head, 8)[0] | 0x20000)   # DDSD_MIPMAPCOUNT
    struct.pack_into("<I", head, 28, len(levels))
    struct.pack_into("<I", head, 108, 0x1000 | 0x8 | 0x400000)                         # TEXTURE|COMPLEX|MIPMAP
    open(path, "wb").write(bytes(head) + data)


n = 0
for p in sorted(glob.glob(os.path.join(a.texdir, "*.png"))):
    name = os.path.basename(p)[:-4]
    if name.endswith("_h"):
        continue                                   # height maps drive geometry only
    im = Image.open(p)
    if name.endswith("_n"):
        base = name[:-2]
        rgba = im.convert("RGBA"); arr = np.array(rgba)
        arr[..., 3] = SPEC.get(base, 25)          # specular mask
        write(mips(Image.fromarray(arr, "RGBA"), False), "DXT5", os.path.join(a.outdir, f"{a.prefix}{name}.dds"))
    elif im.mode == "RGBA":
        write(mips(im, True), "DXT5", os.path.join(a.outdir, f"{a.prefix}{name}.dds"))
    else:
        write(mips(im.convert("RGB"), True), "DXT1", os.path.join(a.outdir, f"{a.prefix}{name}.dds"))
    n += 1
print("wrote", n, "dds to", a.outdir)
