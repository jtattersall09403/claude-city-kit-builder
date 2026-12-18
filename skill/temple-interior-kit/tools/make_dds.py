r"""PNG texture sets -> Skyrim SE DDS with full mip chains (needs only Pillow).

  python3 make_dds.py <png dir> <dds dir> [prefix] [--max 2048]

<name>.png   -> <prefix><name>.dds    BC1 (DXT1) albedo
<name>_n.png -> <prefix><name>_n.dds  BC3 (DXT5) normal map; the normals are flipped to DirectX
                (-Y, what Skyrim expects) and the alpha channel is the specular mask: the PNG's
                own alpha when it has one, else the material's level in SPEC
<name>_h.png    skipped (height fields the build carves from; not used in game)
Output names are lower case (MKI_WallTimber.png -> mki_walltimber.dds). --max caps the size: a
larger map is filtered down first (normal maps renormalised), a quarter of the memory per halving.

Each output keeps the hash of its source in <dds dir>/dds_cache.json: an unchanged map is skipped.
The rebuild runs it on the kit's shared material sets (assets/textures -> assets/textures/dds, no
prefix, --max 2048): the files the NIFs name, textures\mki\<material>.dds and <material>_n.dds.
"""
import sys, os, io, struct, json, hashlib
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


def shrink(im, cap, normal):
    if not cap or max(im.size) <= cap:
        return im
    k = cap / max(im.size)
    im = im.resize((max(4, round(im.width * k)), max(4, round(im.height * k))), Image.LANCZOS)
    if normal:                                  # filtering shortens the vectors: make them unit again
        import numpy as np
        a = np.asarray(im, np.float32) / 255
        v = a[..., :3] * 2 - 1
        v /= np.maximum(np.linalg.norm(v, axis=2, keepdims=True), 1e-6)
        a[..., :3] = v * .5 + .5
        im = Image.fromarray((a * 255 + .5).clip(0, 255).astype("uint8"), im.mode)
    return im


def main(src, dst, prefix="", cap=0):
    os.makedirs(dst, exist_ok=True)
    cp = os.path.join(dst, "dds_cache.json")              # source hash per output: unchanged maps are skipped
    cache = json.load(open(cp)) if os.path.exists(cp) else {}
    me = open(os.path.abspath(__file__), "rb").read()
    for fn in sorted(os.listdir(src)):
        name = fn[:-4]
        if not fn.endswith(".png") or name.endswith("_h"):     # height maps only feed the build
            continue
        out_fn = (prefix + name).lower() + ".dds"
        hs = hashlib.sha256(open(os.path.join(src, fn), "rb").read() + me + str(cap).encode()).hexdigest()[:16]
        if cache.get(out_fn) == hs and os.path.exists(os.path.join(dst, out_fn)):
            continue
        im = shrink(Image.open(os.path.join(src, fn)), cap, name.endswith("_n"))
        if name.endswith("_n"):
            r, g, b = im.convert("RGB").split()
            g = g.point(lambda v: 255 - v)
            a = im.getchannel("A") if im.mode == "RGBA" else Image.new("L", im.size, SPEC.get(name[:-2], 36))
            out = dds_bytes(Image.merge("RGBA", (r, g, b, a)), "DXT5")
        else:
            out = dds_bytes(im.convert("RGB"), "DXT1")
        open(os.path.join(dst, out_fn), "wb").write(out)
        cache[out_fn] = hs
        json.dump(cache, open(cp, "w"), indent=0)
        print(out_fn, len(out))


if __name__ == "__main__":
    args = sys.argv[1:]
    cap = 0
    if "--max" in args:
        i = args.index("--max"); cap = int(args[i + 1]); del args[i:i + 2]
    main(*args[:3], cap=cap)
