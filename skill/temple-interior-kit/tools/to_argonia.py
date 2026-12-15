"""Write the compiled cells as placement rows in the shape skyrim-argonia's place tools take.

    python3 to_argonia.py <cells dir> <out dir>

That project lays a room made new from a kit as rows of `draft.add` in a place's `place.json`
(`.claude/skills/place-kit-rooms`, step 5): `space`, `pos` [x, y, z], `rot_z` in radians
(clockwise from above, as the game turns), `base`, `kind`, `why`. Its build then writes the
records and meshes the navmesh from the pieces laid, so neither is written here.

Out: <out>/bases.json            the bases to register once (editor id, kind, mesh path)
     <out>/<cell>.draft_add.json  {"space", "rows": [...], "doors": [...], "lights": [...]}

`base` holds the piece's editor id (MKI_Wall, ...): replace it with the `Plugin:FormID` key the
project gives each base when it registers them. Positions are local to the cell's own origin.
The row shape was read from that project's documents and one of its place files, not run there.
"""
import json, math, os, sys

KIND = {"MKI_Door": "door"}
WHAT = [("MKI_WallDoor", "wall skin with doorway"), ("MKI_WallHigh", "upper wall of a hall"), ("MKI_Wall", "wall skin"),
        ("MKI_Vault", "corbel vault course"), ("MKI_Rail", "gallery parapet"), ("MKI_Slab", "floor / ceiling slab"),
        ("MKI_Pier", "pier at a grid corner"), ("MKI_Stair", "stair flight"), ("MKI_Door", "door leaf")]
STYLE = {"Plain": "plain", "Stucco": "stucco", "Timber": "timber", "Niche": "niche"}


def what(p):
    base, text = next((b, t) for b, t in WHAT if p.startswith(b))
    return text + (" (%s)" % STYLE[p[len(base):]] if p[len(base):] in STYLE else "")


def rad_cw(ccw_deg):
    return round(math.radians((-ccw_deg) % 360), 4)


def main(cells_dir, out):
    os.makedirs(out, exist_ok=True)
    pieces = set()
    for fn in sorted(os.listdir(cells_dir)):
        c = json.load(open(os.path.join(cells_dir, fn)))
        space = c["editor_id"]
        rows = []
        for i, r in enumerate(c["refs"]):
            pieces.add(r["p"])
            lvl = int(math.floor((r["z"] + 1) / c["storey_pitch"]))
            rows.append({"key": "%s.%d" % (c["id"], i), "base": r["p"], "kind": KIND.get(r["p"], "static"),
                         "space": space, "pos": [r["x"], r["y"], r["z"]], "rot_z": rad_cw(r["r"]),
                         "why": "%s: %s, level %d" % (c["name"], what(r["p"]), lvl)})
        doors, lights = [], []
        for m in c["markers"]:
            if m["type"] == "load_door":
                d = {"space": space, "pos": [m["x"], m["y"], m["z"]], "rot_z": rad_cw(m["facing"]),
                     "arrival": m["arrive"], "to": m["to"]}
                if m.get("ext"):
                    d["outside"] = {"building": m["ext"]["building"], "side": m["ext"]["side"],
                                    "bay": m["ext"]["index"], "pos": m["ext"]["pos"],
                                    "rot_z": rad_cw(m["ext"]["facing"])}
                doors.append(d)
            elif m["type"] in ("sconce", "ceiling_light", "niche_light", "skylight"):
                lights.append({"space": space, "fixture": m["type"], "pos": [m["x"], m["y"], m["z"]],
                               "rot_z": rad_cw(m.get("facing") or 0), "room": m.get("room")})
        json.dump({"space": space, "name": c["name"], "rows": rows, "doors": doors, "lights": lights},
                  open(os.path.join(out, c["id"] + ".draft_add.json"), "w"), indent=1)
        print("%-28s %4d rows  %2d doors  %3d light places" % (c["id"], len(rows), len(doors), len(lights)))
    json.dump({p: {"editor_id": p, "kind": KIND.get(p, "static"), "model": "mki/%s.nif" % p.lower(),
                   "what": what(p)} for p in sorted(pieces)},
              open(os.path.join(out, "bases.json"), "w"), indent=1)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
