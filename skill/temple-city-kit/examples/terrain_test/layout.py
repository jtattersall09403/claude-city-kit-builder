"""Terrain experiment: the jungle city layout, unchanged, fitted onto Skyrim terrain.
The only difference from examples/jungle_city is use_terrain() before the layout runs."""
import os, runpy
import citylib
from citylib import use_terrain

here = os.path.dirname(os.path.abspath(__file__))
use_terrain(os.path.join(here, "terrain.json"), bbox=(-12, 11, -9, 21))   # local footprint (cells)
runpy.run_path(os.path.join(os.path.dirname(citylib.__file__), "..", "examples", "jungle_city", "layout.py"),
               run_name="__main__")
