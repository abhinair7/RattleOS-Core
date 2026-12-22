"""Independent read-back of the released example's file formats. No device access."""

from collections import defaultdict
from pathlib import Path
import json
from kiutils.board import Board
import trimesh


def require(ok):
    if not ok:
        raise ValueError("Indicator geometry or netlist mismatch")


def inspect(folder):
    board = Board().from_file(str(folder / "indicator.kicad_pcb"))
    edge = [g for g in board.graphicItems if g.layer == "Edge.Cuts"]
    require(
        len(edge) == 1
        and (edge[0].start.X, edge[0].start.Y, edge[0].end.X, edge[0].end.Y)
        == (0, 0, 44, 24)
    )
    pads = defaultdict(set)
    signals = defaultdict(set)
    for fp in board.footprints:
        for p in fp.pads:
            pads[p.net.number].add(
                (
                    round(fp.position.X + p.position.X, 3),
                    round(fp.position.Y + p.position.Y, 3),
                )
            )
            signals[p.net.name].add(fp.properties["Reference"] + "." + p.number)
    require(
        signals
        == {"+5V": {"J1.1", "R1.1"}, "GND": {"J1.2", "D1.1"}, "LED_A": {"D1.2", "R1.2"}}
    )
    require(
        len(board.traceItems) == 3 and {t.net for t in board.traceItems} == {1, 2, 3}
    )
    for t in board.traceItems:
        require(
            t.layer == "F.Cu"
            and t.width == 0.5
            and pads[t.net] == {(t.start.X, t.start.Y), (t.end.X, t.end.Y)}
        )
    require(
        pads
        == {
            1: {(6, 10.73), (12, 10.73)},
            2: {(22.16, 10.73), (32, 10.73)},
            3: {(6, 13.27), (32, 13.27)},
        }
    )
    summary = {}
    for part, dimensions in (("base", [49, 29, 16]), ("lid", [49, 29, 4])):
        mesh = trimesh.load(str(folder / (part + ".stl")), file_type="stl")
        require(
            mesh.is_volume
            and mesh.is_watertight
            and mesh.is_winding_consistent
            and mesh.extents.tolist() == dimensions
        )
        neighbors = defaultdict(set)
        for a, b, c in mesh.faces:
            neighbors[a].update([b, c])
            neighbors[b].update([a, c])
            neighbors[c].update([a, b])
        todo = [0]
        seen = set()
        while todo:
            v = todo.pop()
            if v not in seen:
                seen.add(v)
                todo.extend(neighbors[v] - seen)
        require(len(seen) == len(mesh.vertices))
        summary[part] = dict(
            mm=dimensions,
            volume_mm3=round(mesh.volume, 3),
            faces=len(mesh.faces),
            watertight=True,
            connected=True,
        )
    return dict(
        nets={k: sorted(v) for k, v in signals.items()},
        routes=3,
        meshes=summary,
        tracks=[[t.start.X, t.start.Y, t.end.X, t.end.Y] for t in board.traceItems],
    )


if __name__ == "__main__":
    print(json.dumps(inspect(Path.cwd())))
