"""Jungle temple city (example). Usage: PYTHONPATH=<skill>/tools python3 layout.py <out/layout.json>  (build.py does this)
Built from the 4-view reference: plaza, 6-tier pyramid with temple, side terraces, houses,
pavilions, gates. Everything is placed with the citylib DSL."""
from citylib import *  # noqa: F401,F403   (tools/ is on PYTHONPATH via build.py)

# Heights (cells; 0.75 cell = 192u = 2.74 m = one pyramid tier):
#   ground 0 | side terraces 0.75 | plaza 1.5 (5.5 m) | pyramid top 4.5 (16.5 m)
TIER = 0.75

# --- Central plaza (10 x 8) --------------------------------------------------
fill(-5, 5, -3, 5, 2 * TIER)
dais(0, 1, 2 * TIER, 1.25)
stairway(0, -5, -0.5, 2, 2, "N")                    # main stair: ground -> plaza
building(-3.5, 4, 2, 1, 2 * TIER, doors=[("S", 0), ("S", 1)], door_style="corbel")   # shrine at the pyramid foot

# --- Pyramid: 6 tiers of 192u, 10x10 base, 128u set-back per tier -------------
for k in range(6):
    a = 0.5 * k
    fill(-5 + a, 5 - a, 5 + a, 15 - a, TIER * (k + 1), edge=False)   # stepped tiers: no parapets
stairway(0, 4.5, 2 * TIER, 3, 1, "N")              # south, from the plaza
stairway(0, 17.5, -0.5, 5, 1, "S")                 # north, from the ground
stairway(7.5, 10, -0.5, 5, 1, "W")                 # east
stairway(-7.5, 10, -0.5, 5, 1, "E")                # west
TOP = 6 * TIER
building(-1.5, 9, 3, 2, TOP, doors=[("S", 0), ("S", 1), ("S", 2), ("N", 1)], door_style="carved")   # temple
building(-1, 9.5, 2, 1, TOP + PLINTH + 1 + 48 / CELL, base=False)                                   # roof comb

# --- West terrace (0.75) and raised back terrace (1.5) -------------------------
fill(-12, -5, -5, 7, TIER)
fill(-12, -7, 3, 7, 2 * TIER)
stairway(-6.5, -6, TIER - 1, 1, 1, "N")             # ground -> west terrace
stairway(-6, 1, 2 * TIER - 1, 1, 1, "E")            # west terrace -> plaza
stairway(-9.5, 2, 2 * TIER - 1, 1, 1, "N")          # west terrace -> back terrace
pavilion(-11.5, -4.5, 3, 2, TIER, walled="N")       # forge
building(-11.5, -1.5, 2, 2, TIER, doors=[("S", 1)])
building(-8.5, -1.5, 3, 2, TIER, doors=[("S", 1), ("E", 0)])
building(-11.5, 4, 2, 2, 2 * TIER, doors=[("S", 0)])
building(-9, 4.5, 2, 2, 2 * TIER, doors=[("S", 1)])

# --- East terrace (0.75) --------------------------------------------------------
fill(5, 11, -3, 8, TIER)
stairway(6, 1, 2 * TIER - 1, 1, 2, "W")            # east terrace -> plaza
stairway(10, -4, TIER - 1, 1, 1, "N")              # ground -> east terrace
building(6.5, 5, 3, 2, TIER, doors=[("S", 1), ("W", 0)], storeys=2)
building(7, 2, 3, 2, TIER, doors=[("S", 0), ("W", 1)])
pavilion(7.5, -2.5, 3, 2, TIER, walled="E")        # workshop

# --- Ground level, south --------------------------------------------------------
building(-4.5, -5, 3, 2, 0, doors=[("S", 1)])       # front-left house
pavilion(1.5, -5, 6, 2, 0, walled="N")              # market hall
put("MK_RingTier", 0, -9, ground(0, -9, .8, "min"), 0, 0.8)                # fire-pit kerb

# --- Gates north of the pyramid -------------------------------------------------
gate(-7, 20, style="carved")                       # town gates: the two portal options
gate(7, 20, style="corbel")


save()
