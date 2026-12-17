"""Shared mapping between a piece's box-UV faces and the texture bond layout (joints.json).

Used by kitlib.joint_cutters (to cut the joints) and weathering.py (to grow moss in them), so
geometry, paint and moss always agree. Pure python; vectors are 3-tuples / mathutils Vectors.
"""
import math

C = 256.0
JOINT_MATS = {0: "masonry", 1: "paving", 4: "roofcap"}   # material index -> joints.json key


def face_maps(nrm, plane):
    """Forward (3D -> uv*C) and inverse maps matching kitlib.box_uv for an axis-aligned face."""
    ax = max(range(3), key=lambda i: abs(nrm[i]))
    sg = 1 if nrm[ax] > 0 else -1
    if ax == 2:
        return (lambda p: (p[0], p[1])), (lambda u, v: (u, v, plane))
    if ax == 0:
        return (lambda p, s=sg: (s * p[1], p[2])), (lambda u, v, s=sg: (plane, s * u, v))
    return (lambda p, s=sg: (-s * p[0], p[2])), (lambda u, v, s=sg: (-s * u, plane, v))


def joint_segments(J, u0, u1, v0, v1):
    """All joint segments (in uv*C space) of bond layout J overlapping the rect [u0,u1]x[v0,v1]."""
    segs = []
    for tv in range(math.floor(v0 / C) - 1, math.ceil(v1 / C) + 1):
        for row in J["rows"]:
            vb = (tv + row["v0"]) * C
            if v0 - 1 < vb < v1 + 1:
                segs.append(((u0, vb), (u1, vb)))
            ra, rb = (tv + row["v0"]) * C, (tv + row["v1"]) * C
            if rb < v0 or ra > v1:
                continue
            for tu in range(math.floor(u0 / C) - 1, math.ceil(u1 / C) + 1):
                for uj in row["u"]:
                    x = (tu + uj) * C
                    if u0 - 1 < x < u1 + 1:
                        segs.append(((x, max(ra, v0)), (x, min(rb, v1))))
    return segs
