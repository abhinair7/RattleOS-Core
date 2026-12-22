"""One reference design. All dimensions are mm. No model text enters the CAD evaluator."""

from pathlib import Path
from desktop.parts import solid

ASSETS = Path(__file__).with_name("indicator")
# x,y,z and the opposite corner. Plate origin inside base is (2.5,2.5,5).
# Four corner supports leave the wire pads and the two component rows clear.
BASE = [
    (0, 0, 0, 49, 29, 2),
    (0, 0, 2, 49, 2, 16),
    (0, 27, 2, 49, 29, 16),
    (47, 2, 2, 49, 27, 16),
    (0, 2, 2, 2, 27, 7),
    (0, 2, 7, 2, 10, 16),
    (0, 19, 7, 2, 27, 16),
    *[(x, y, 2, x + 5, y + 5, 5) for x in (2, 42) for y in (2, 22)],
]
# Print outside-down. Flip about X for installation. The split lip clears the wire exit.
LID = [
    (0, 0, 0, 31, 29, 2),
    (38, 0, 0, 49, 29, 2),
    (31, 0, 0, 38, 11, 2),
    (31, 18, 0, 38, 29, 2),
    (2.3, 2.3, 2, 46.7, 3.9, 4),
    (2.3, 25.1, 2, 46.7, 26.7, 4),
    (45.1, 3.9, 2, 46.7, 25.1, 4),
    (2.3, 3.9, 2, 3.9, 9, 4),
    (2.3, 20, 2, 3.9, 25.1, 4),
]


def geometry(blocks, path):
    axes = [
        sorted({p[i] for p in blocks for i in (axis, axis + 3)}) for axis in range(3)
    ]

    def inside(x, y, z):
        return any(a < x < d and b < y < e and c < z < f for a, b, c, d, e, f in blocks)

    count = solid(*axes, inside, path)
    lines = ["@settings(defaultLengthUnit = mm)"]
    for i, (x, y, z, u, v, w) in enumerate(blocks):
        lines.append(
            f"""block{i} = startSketchOn(offsetPlane(XY, offset = {z}))
  |> startProfile(at = [{x}, {y}])
  |> line(end = [{u-x:.4f}, 0])
  |> line(end = [0, {v-y:.4f}])
  |> line(end = [{x-u:.4f}, 0])
  |> close()
  |> extrude(length = {w-z})"""
        )
    lines.append(
        "part = union([" + ", ".join(f"block{i}" for i in range(len(blocks))) + "])"
    )
    return count, "\n".join(lines) + "\n"


def assemble(q, folder):
    import json, hashlib, subprocess, tempfile, shutil
    from desktop.zoo import checked, measure, PYTHON, offline

    if set(q) != {"task"} or q["task"] != "Indicator":
        raise ValueError("No custom commands or file paths permitted")
    events = []
    if (
        checked("release_data", (1, 1, 1), events) != 0
        or checked("prefer_workflow", (1, 1, 1, 1, 0, 0, 1, 1), events) != 0
    ):
        raise PermissionError("Unsafe policy response")
    if not checked("prefer_workflow", (1, 1, 1, 0, 1, 0, 2, 1), events) or not checked(
        "release_data", (1, 0, 0), events
    ):
        raise PermissionError("Local workflow denied")
    if not PYTHON.is_file():
        raise ValueError("Install the hardware dependencies first")
    for name in ["indicator.kicad_pcb", "bom.csv"]:
        file = ASSETS / name
        if file.resolve() != file:
            raise PermissionError("Unexpected template location")
        (folder / name).write_bytes(file.read_bytes())
    base, lid = folder / "base.stl", folder / "lid.stl"
    sources = {base: geometry(BASE, base)[1], lid: geometry(LID, lid)[1]}
    with tempfile.TemporaryDirectory() as temp:
        scratch = Path(temp).resolve()
        for name in ("base.stl", "lid.stl", "indicator.kicad_pcb"):
            shutil.copyfile(folder / name, scratch / name)
        readback = subprocess.run(
            offline(scratch, "-"),
            input=ASSETS.with_name("verify_indicator.py").read_bytes(),
            cwd=scratch,
            check=True,
            timeout=30,
            capture_output=True,
            env={
                "PATH": "/usr/bin:/bin",
                "HOME": str(scratch),
                "TMPDIR": str(scratch),
                "OPENBLAS_NUM_THREADS": "1",
            },
        )
    checks = json.loads(readback.stdout)
    measure({base: [49, 29, 16], lid: [49, 29, 4]}, events, sources)
    (folder / "ASSEMBLY.md").write_text(
        """# 5 V indicator • design study

The two leads feed a series 1 kΩ resistor and red LED. Check polarity against the BOM. The nominal PCB is 44 × 24 × 1.6 mm. Source wires pass through the left notch. Trim solder tails to clear the 3 mm underside space. The LED center at board (32,12) maps to the lid window at (34.5,14.5) mm. The contact face of the board rests on four corner ledges. The pocket allows 0.5 mm per side. The loose lid locates with a 0.3 mm nominal gap per side and has no latch. No strain relief, mounting hardware or sealing is included.

Import the two STL files separately in millimeters, flat side down. Turn the lid lip down for assembly. Inspect the slicer preview and print a fit coupon. KCL is editable source formatted by Zoo, without hosted execution. The files need DRC, footprint and part selection review, electrical validation and a physical fit test before fabrication. No fabrication or purchase was requested.
"""
    )
    hashes = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in folder.iterdir()
        if p.is_file()
    }
    receipt = dict(
        design="5 V red indicator",
        service_cost_usd=0,
        checks=checks,
        events=events,
        sha256=hashes,
    )
    (folder / "verification.json").write_text(json.dumps(receipt, indent=2))
    return dict(
        title="Indicator",
        tracks=checks["tracks"],
        text="5 V indicator · 44 × 24 mm PCB · 3 routed nets\nZoo MCP · 4 calls · $0 service spend\nBase 49 × 29 × 16 mm · lid 49 × 29 × 4 mm\nBoth meshes closed. DRC and physical fit pending.",
        rule=json.dumps(events, indent=2),
    )
