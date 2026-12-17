"""Portal options sheet: the doorway and gate styles side by side (for review renders)."""
from citylib import *  # noqa: F401,F403

for i, st in enumerate(("", "carved", "corbel")):
    ref = put("MK_WallDoor" + ("_" + st.capitalize() if st else ""), -6 + i * 2, 0, 0, 0)
    attach(ref, "door", "MK_DoorStone" if st else "MK_Door")
gate(2, 0, style="carved")
gate(5, 0, style="corbel")
save()
