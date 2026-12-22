"""Offline independent PCB and mesh read-back. Millimetres, assembled coordinate frame."""

from pathlib import Path
import json
from itertools import combinations, product
import numpy as np
from kiutils.board import Board
import trimesh


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def cells(path, blocks):
    """Recover occupied boxes from STL horizontal crossings for this axis-aligned generator."""
    mesh = trimesh.load(str(path), file_type="stl")
    require(
        mesh.is_volume and mesh.is_watertight and mesh.is_winding_consistent,
        "Invalid mesh",
    )
    require(
        np.allclose(np.abs(mesh.face_normals).max(axis=1), 1),
        "Expected orthogonal mesh",
    )
    axes = [np.unique(mesh.vertices[:, i]).round(4).tolist() for i in range(3)]
    require(all(len(a) <= 80 for a in axes), "Unexpected mesh complexity")
    for i, axis in enumerate(axes):
        require(
            axis == sorted({b[k] for b in blocks for k in (i, i + 3)}),
            "Unexpected mesh coordinates",
        )
    flat = mesh.triangles[np.abs(mesh.face_normals[:, 2]) > 0.9]
    low, high = flat.min(axis=1), flat.max(axis=1)
    spans = [list(zip(a, a[1:])) for a in axes]
    boxes = []
    volume = 0
    for (x, X), (y, Y) in product(*spans[:2]):
        # Every exposed cell is triangulated across its lower-left diagonal.
        a = x + 0.35 * (X - x)
        b = y + 0.61 * (Y - y)
        mask = (low[:, 0] < a) & (high[:, 0] > a) & (low[:, 1] < b) & (high[:, 1] > b)
        hits = set(low[mask, 2].round(4))
        for z, Z in spans[2]:
            c = (z + Z) / 2
            filled = sum(h < c for h in hits) % 2 == 1
            expected = any(
                l < a < r and t < b < u and f < c < g for l, t, f, r, u, g in blocks
            )
            require(filled == expected, "STL differs from design")
            if filled:
                boxes.append((x, y, z, X, Y, Z))
                volume += (X - x) * (Y - y) * (Z - z)
    require(abs(volume - float(mesh.volume)) < 0.1, "Unexpected STL volume")
    return boxes


def overlap(a, b):
    return all(max(a[i], b[i]) + 1e-5 < min(a[i + 3], b[i + 3]) for i in range(3))


def verify(folder):
    layout = json.loads((folder / "layout.json").read_text())
    board = Board().from_file(str(folder / "product.kicad_pcb"))
    w, d, X, Y, t = [layout[k] for k in ("width", "depth", "X", "Y", "wall")]
    off = t + 0.5
    edges = [e for e in board.graphicItems if e.layer == "Edge.Cuts"]
    require(
        len(edges) == 1
        and (edges[0].start.X, edges[0].start.Y, edges[0].end.X, edges[0].end.Y)
        == (0, 0, w, d),
        "Board outline mismatch",
    )
    require((X - w, Y - d) == (2 * off, 2 * off), "Pocket clearance mismatch")
    base = cells(folder / "base.stl", layout["base"])
    raw = cells(folder / "lid.stl", layout["lid"])
    lid = [(l, Y - u, 18 + t - g, r, Y - b, 18 + t - f) for l, b, f, r, u, g in raw]
    for a in lid:
        if a[2] < 18:
            require(not any(overlap(a, b) for b in base), "Lid lip interference")
    shell = base + lid

    def clear(name, box):
        require(not any(overlap(box, b) for b in shell), name + " hits case")

    clear("PCB", (off, off, 5, off + w, off + d, 6.6))
    for x, y in product([off + 1, off + w - 1], [off + 1, off + d - 1]):
        require(
            any(b[0] <= x <= b[3] and b[1] <= y <= b[4] and b[5] == 5 for b in base),
            "Missing PCB support",
        )
    parts = dict(layout["objects"])
    require(
        len(parts) == len(board.footprints) == 3 * len(layout["ports"]),
        "Component count mismatch",
    )
    for (a, u), (b, v) in combinations(parts.items(), 2):
        require(not overlap(u, v), a + " overlaps " + b)
    pads = []
    for fp in board.footprints:
        ref = fp.properties["Reference"]
        box = parts[ref]
        x, y = fp.position.X + off, fp.position.Y + off
        require(
            abs((box[0] + box[3]) / 2 - x) < 0.01 and box[1] <= y <= box[4],
            "Placement mismatch",
        )
        clear(ref, box)
        if ref.startswith(("S", "D")):
            clear(
                "Lid access for " + ref, (x - 3.5, y - 3.5, 6.6, x + 3.5, y + 3.5, 22)
            )
        for pad in fp.pads:
            a, b = x + pad.position.X, y + pad.position.Y
            pads.append([a - off, b - off])
            clear("Solder tail", (a - 1, b - 1, 3, a + 1, b + 1, 5))
            if ref.startswith("J"):
                clear("Wire exit", (0, b - 0.8, 8, a, b + 0.8, 9.6))
    tracks = [[s.net, s.start.X, s.start.Y, s.end.X, s.end.Y] for s in board.traceItems]
    require(tracks == layout["tracks"], "Unexpected routing")
    return dict(
        board=[w, d],
        pads=pads,
        tracks=[t[1:] for t in tracks],
        pocket_mm=0.5,
        lip_gap_mm=0.3,
        parts=len(parts),
        windows=len(layout["ports"]),
        supports=4,
        interferences=0,
        mesh_cells=len(shell),
    )


if __name__ == "__main__":
    try:
        print(json.dumps(verify(Path.cwd())))
    except ValueError as exc:
        print(json.dumps({"error": str(exc)}))
