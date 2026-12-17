r"""PNG texture sets -> Skyrim SE DDS with full mip chains (needs only Pillow).

  python3 make_dds.py <png dir> <dds dir> [prefix]

<name>.png   -> <prefix><name>.dds    BC1 (DXT1) albedo
<name>_n.png -> <prefix><name>_n.dds  BC3 (DXT5) normal map; the normals are flipped to DirectX
                (-Y, what Skyrim expects) and the alpha channel is the specular mask: the PNG's
                own alpha when it has one (the game textures make_game bakes), else a flat level
<name>_h.png    skipped (height fields the build carves from; not used in game)
Output names are lower case (MKI_WallTimber.png -> mki_walltimber.dds).

The rebuild runs it on the game textures make_game.py bakes (assets/kit/game/tex, no prefix): the
files the NIFs name, textures\mki\<piece>.dds and <piece>_n.dds.
"""
import sys, os, io, struct
from PIL import Image

SPEC = {"paving": 70, "accent": 110, "scales": 60, "monolith": 48, "icarved": 48}   # specular alpha (default 36: matte)


def dds_bytes(img, fmt):
    levels, w, h = [], img.width, img.height
    while True:
        buf = io.BytesIO()
        img.resize((max(w, 4), max(h, 4)), Image.LANCZOS).save(buf, "DDS", pixel_format=fmt)
        data = buf.getvalue()
        bpb = 8 if fmt == "DXT1" else 16
        size = max(1, (w + 3) // 4) * max(1, (h + 3) // 4) * bpb
        levels.append(data[128:128 + size])
        if not levels[0:1] or len(levels) == 1:
            head = bytearray(data[:128])
        if w == 1 and h == 1:
            break
        w, h = max(1, w // 2), max(1, h // 2)
    struct.pack_into("<I", head, 8, struct.unpack_from("<I", head, 8)[0] | 0x20000 | 0x80000)  # MIPMAPCOUNT | LINEARSIZE
    struct.pack_into("<I", head, 20, len(levels[0]))
    struct.pack_into("<I", head, 28, len(levels))
    struct.pack_into("<I", head, 108, struct.unpack_from("<I", head, 108)[0] | 0x8 | 0x400000)  # COMPLEX | MIPMAP
    return bytes(head) + b"".join(levels)


def main(src, dst, prefix=""):
    os.makedirs(dst, exist_ok=True)
    for fn in sorted(os.listdir(src)):
        name = fn[:-4]
        if not fn.endswith(".png") or name.endswith("_h"):     # height maps only feed the build
            continue
        im = Image.open(os.path.join(src, fn))
        if name.endswith("_n"):
            r, g, b = im.convert("RGB").split()
            g = g.point(lambda v: 255 - v)
            a = im.getchannel("A") if im.mode == "RGBA" else Image.new("L", im.size, SPEC.get(name[:-2], 36))
            out = dds_bytes(Image.merge("RGBA", (r, g, b, a)), "DXT5")
        else:
            out = dds_bytes(im.convert("RGB"), "DXT1")
        fn = (prefix + name).lower() + ".dds"
        open(os.path.join(dst, fn), "wb").write(out)
        print(fn, len(out))


if __name__ == "__main__":
    main(*sys.argv[1:4])
