"""Skyrim terrain as the ground truth for a place.

A terrain spec (terrain.json) describes a local area of a Skyrim worldspace the way the game
stores it (see references/terrain.md for exporting one from the game data):

{
  "heightmap": "height.png",      16-bit greyscale PNG, one pixel per LAND vertex (128 u spacing,
                                  33 x 33 per 4096 u cell, shared edges), row 0 = north edge
  "origin": [x, y],               world X/Y of the SOUTH-WEST pixel (bottom-left of the image)
  "spacing": 128,                 world units between vertices
  "z_scale": 8, "z_offset": -2048,  world Z = pixel * z_scale + z_offset (VHGT steps are 8 u)
  "water": {"default": -14000, "cells": {"x,y": z, ...}},   XCLW water height per exterior cell
  "cell_size": 4096,
  "site": {"x": X, "y": Y, "rot": 0, "datum": Z | "auto"}   where the layout's local origin sits:
                                  local (x, y) cells -> world = site + Rz(rot) * local * 256;
                                  local z = 0 -> world Z = datum ("auto": median ground under the
                                  layout's footprint, set by citylib on save)
}

The terrain is never edited: the layout adapts to it (citylib: foundations reach the ground,
ground-level buildings sit on its highest point under them, ground stairs gain or lose flights).
Everything in the pipeline works in the layout's LOCAL frame (cells for citylib, units for the
layers); this module converts.
"""
import json, math, os
import numpy as np
from PIL import Image

C = 256.0


class Terrain:
    def __init__(self, path):
        self.path = os.path.abspath(path)
        self.spec = j = json.load(open(path))
        img = Image.open(os.path.join(os.path.dirname(self.path), j["heightmap"]))
        h = np.asarray(img).astype(np.float64)
        self.H = h[::-1] * j.get("z_scale", 8) + j.get("z_offset", 0)   # row 0 = south
        self.sp = j.get("spacing", 128)
        self.ox, self.oy = j["origin"]
        self.cell = j.get("cell_size", 4096)
        w = j.get("water", {})
        self.water_default = w.get("default", -14000)
        self.water_cells = {tuple(int(v) for v in k.split(",")): z for k, z in w.get("cells", {}).items()}
        s = j.get("site", {})
        self.sx, self.sy = s.get("x", 0.0), s.get("y", 0.0)
        self.rot = s.get("rot", 0)
        self.datum = s.get("datum", "auto")

    # ---- world queries (units)
    def height_w(self, X, Y):
        """Bilinear height at world X, Y (clamped to the area)."""
        gx = (X - self.ox) / self.sp; gy = (Y - self.oy) / self.sp
        ny, nx = self.H.shape
        gx = min(max(gx, 0), nx - 1.001); gy = min(max(gy, 0), ny - 1.001)
        i, j = int(gx), int(gy); fx, fy = gx - i, gy - j
        h = self.H
        return (h[j, i] * (1 - fx) * (1 - fy) + h[j, i + 1] * fx * (1 - fy) +
                h[j + 1, i] * (1 - fx) * fy + h[j + 1, i + 1] * fx * fy)

    def water_w(self, X, Y):
        k = (math.floor(X / self.cell), math.floor(Y / self.cell))
        return self.water_cells.get(k, self.water_default)

    # ---- local frame
    def to_world(self, x, y):
        """local units -> world units."""
        a = math.radians(self.rot)
        return self.sx + x * math.cos(a) - y * math.sin(a), self.sy + x * math.sin(a) + y * math.cos(a)

    def to_local(self, X, Y):
        a = math.radians(self.rot); dx, dy = X - self.sx, Y - self.sy
        return dx * math.cos(a) + dy * math.sin(a), -dx * math.sin(a) + dy * math.cos(a)

    def inside_local(self, x, y):
        """True if local x, y (units) lies on the heightmap (outside it heights are clamped)."""
        X, Y = self.to_world(x, y)
        ny, nx = self.H.shape
        return 0 <= (X - self.ox) / self.sp <= nx - 1 and 0 <= (Y - self.oy) / self.sp <= ny - 1

    def z_local(self, x, y):
        """Ground height (units, relative to the datum) under local x, y (units)."""
        return self.height_w(*self.to_world(x, y)) - self.datum

    def water_local(self, x, y):
        return self.water_w(*self.to_world(x, y)) - self.datum

    def stats(self, x0, x1, y0, y1, step=64.0):
        """(min, max, mean) ground in local units over a local-unit rectangle."""
        xs = np.arange(x0, x1 + 1e-6, min(step, max(x1 - x0, 1)))
        ys = np.arange(y0, y1 + 1e-6, min(step, max(y1 - y0, 1)))
        z = [self.z_local(x, y) for x in xs for y in ys]
        return min(z), max(z), sum(z) / len(z)

    def set_auto_datum(self, pts_local):
        """Median raw height under the given local points (units) -> datum."""
        self.datum = 0.0
        self.datum = float(np.median([self.height_w(*self.to_world(x, y)) for x, y in pts_local]))
        return self.datum

    # ---- mesh in the local frame (for the viewer and the layers' ray casts)
    def mesh_local(self, margin=2048):
        """Vertices/faces of the heightmap grid (local units), cropped to the area."""
        ny, nx = self.H.shape
        V = []
        for j in range(ny):
            for i in range(nx):
                X, Y = self.ox + i * self.sp, self.oy + j * self.sp
                x, y = self.to_local(X, Y)
                V.append((x, y, self.H[j, i] - self.datum))
        F = []
        for j in range(ny - 1):
            for i in range(nx - 1):
                a = j * nx + i
                F += [(a, a + 1, a + nx + 1), (a, a + nx + 1, a + nx)]
        return np.array(V), np.array(F)

    def water_quads_local(self):
        """One quad per exterior cell whose water is above that cell's lowest ground."""
        ny, nx = self.H.shape
        X0, Y0 = self.ox, self.oy
        X1, Y1 = X0 + (nx - 1) * self.sp, Y0 + (ny - 1) * self.sp
        out = []
        for cx in range(math.floor(X0 / self.cell), math.ceil(X1 / self.cell)):
            for cy in range(math.floor(Y0 / self.cell), math.ceil(Y1 / self.cell)):
                z = self.water_cells.get((cx, cy), self.water_default)
                xa, xb = max(cx * self.cell, X0), min((cx + 1) * self.cell, X1)
                ya, yb = max(cy * self.cell, Y0), min((cy + 1) * self.cell, Y1)
                gmin = min(self.height_w(x, y) for x in np.linspace(xa, xb, 17) for y in np.linspace(ya, yb, 17))
                if z > gmin:
                    out.append([(*self.to_local(x, y), z - self.datum) for x, y in ((xa, ya), (xb, ya), (xb, yb), (xa, yb))])
        return out
