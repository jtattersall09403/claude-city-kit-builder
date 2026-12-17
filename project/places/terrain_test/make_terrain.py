"""Synthetic stand-in for an exported area of Skyrim terrain (for testing terrain fitting).

3 x 3 exterior cells (4096 u each) = 97 x 97 LAND vertices at 128 u, heights quantised to the
game's 8 u VHGT steps, 16-bit PNG + terrain.json exactly as a real export would be described.
Shape: ground rising ~700 u to the north, a rounded hill on the west, a stream in a channel
near the south edge with water (XCLW) set in the three southern cells, gentle noise.
    python3 make_terrain.py   -> height.png, terrain.json
"""
import json, math
import numpy as np
from PIL import Image

CELLS = (10, -5)                 # south-west exterior cell of the area
SP, N = 128, 97
EXT = (N - 1) * SP                # 12288 u
ox, oy = CELLS[0] * 4096, CELLS[1] * 4096
r = np.random.default_rng(3)
Z = np.zeros((N, N))
for j in range(N):               # j: row from the south
    for i in range(N):
        x, y = i * SP, j * SP                          # area-local units
        z = 2000 + 900 * (y / EXT) ** 1.3             # rising north
        z += 420 * math.exp(-(((x - 2950) / 1500) ** 2 + ((y - 5600) / 1900) ** 2))   # west hill
        ch = abs(y - 1430 - 160 * math.sin(x / 1300))  # stream channel near the south edge
        z -= 260 * math.exp(-(ch / 300) ** 2)
        Z[j, i] = z
from scipy import ndimage
Z += ndimage.gaussian_filter(r.normal(0, 60, (N, N)), 2.5)
Z = np.round(Z / 8) * 8                                 # VHGT: 8 u steps
off = -2048
img = ((Z - off) / 8).astype(np.uint16)[::-1]           # row 0 = north
Image.fromarray(img).save("height.png")
bed = Z[:24].min()
spec = {"heightmap": "height.png", "origin": [ox, oy], "spacing": SP, "z_scale": 8, "z_offset": off,
        "cell_size": 4096,
        "water": {"default": -14000, "cells": {f"{CELLS[0] + k},{CELLS[1]}": round(bed + 150) for k in range(3)}},
        "site": {"x": ox + 6144, "y": oy + 4992, "rot": 0, "datum": "auto"}}
json.dump(spec, open("terrain.json", "w"), indent=1)
print("terrain", Z.min(), Z.max(), "water", round(bed + 150))
