"""Deterministic rectangular plate generator. Coordinates are millimetres."""

from collections import Counter
import math, struct


def generate(p, folder):
    w, d, h, a, b = [
        p[key] for key in ("width", "depth", "height", "cutWidth", "cutDepth")
    ]
    if (
        not all(
            type(t) in (int, float) and math.isfinite(t) and 0 <= t <= 500
            for t in (w, d, h, a, b)
        )
        or min(w, d, h) < 1
        or bool(a) != bool(b)
        or (a and (min(a, b) < 1 or min(w - a, d - b) < 2))
    ):
        raise ValueError(
            "Check dimensions. Require 1–500 mm and at least 1 mm around the opening."
        )
    xs = [0, (w - a) / 2, (w + a) / 2, w] if a else [0, w]
    ys = [0, (d - b) / 2, (d + b) / 2, d] if b else [0, d]
    triangles = solid(
        xs,
        ys,
        [0, h],
        lambda x, y, z: not (a and abs(x - w / 2) < a / 2 and abs(y - d / 2) < b / 2),
        folder / "plate.stl",
    )
    (folder / "plate.scad").write_text(
        f"""// Dimensions in millimetres
width={w}; depth={d}; height={h}; cutWidth={a}; cutDepth={b};
difference() {{
  cube([width,depth,height]);
  if (cutWidth>0 && cutDepth>0)
    translate([(width-cutWidth)/2,(depth-cutDepth)/2,-1]) cube([cutWidth,cutDepth,height+2]);
}}
"""
    )
    return dict(
        title="Plate · dimensions in mm",
        dimensions=[w, d, h, a, b],
        text=f"{w:g} × {d:g} × {h:g} mm · opening {a:g} × {b:g} mm\nClosed mesh · {triangles} triangles · {(w*d-a*b)*h/1000:.2f} cm³\nCheck dimensions, fit and slicer preview before fabrication.",
    )


def solid(xs, ys, zs, occupied, path):
    faces = {}

    def face(*verts):
        key = tuple(sorted(verts))
        if key in faces:
            del faces[key]
        else:
            faces[key] = verts

    for lo, h in zip(zs, zs[1:]):
        for i, (x, X) in enumerate(zip(xs, xs[1:])):
            for j, (y, Y) in enumerate(zip(ys, ys[1:])):
                if not occupied((x + X) / 2, (y + Y) / 2, (lo + h) / 2):
                    continue
                low = [(x, y, lo), (X, y, lo), (X, Y, lo), (x, Y, lo)]
                high = [(u, v, h) for u, v, z in low]
                face(*high)
                face(*reversed(low))
                for t in range(4):
                    face(low[t - 1], low[t], high[t], high[t - 1])
    edges = Counter()
    data = bytearray(80) + struct.pack("<I", 2 * len(faces))
    for A, B, C, D in faces.values():
        for u, v, z in ((A, B, C), (A, C, D)):
            for pair in ((u, v), (v, z), (z, u)):
                edges[pair] += 1
            f = [v[i] - u[i] for i in range(3)]
            g = [z[i] - u[i] for i in range(3)]
            n = [f[i - 2] * g[i - 1] - f[i - 1] * g[i - 2] for i in range(3)]
            data += struct.pack(
                "<12fH", *(e / math.hypot(*n) for e in n), *u, *v, *z, 0
            )
    if any(count != 1 or edges[v, u] != 1 for (u, v), count in edges.items()):
        raise ValueError("Non-manifold output")
    path.write_bytes(data)
    return len(faces) * 2
