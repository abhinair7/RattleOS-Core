"""Fixed local product recipes. No caller-supplied commands, paths or policy flags."""

from pathlib import Path
import subprocess
from desktop.parts import generate
from infra.stdio_gate import check_antt
from launcher.policy import Policy

TOOLS = {
    "FreeCAD": ("FreeCAD.app", "org.freecad.FreeCAD", "plate.dxf"),
    "PrusaSlicer": ("PrusaSlicer.app", "com.prusa3d.slic3r", "plate.stl"),
    "KiCad": ("KiCad/pcbnew.app", "org.kicad-pcb.pcbnew", "board.kicad_pcb"),
}
KITS = {
    "Faceplate": ("FreeCAD",),
    "Print prep": ("PrusaSlicer",),
    "PCB": ("KiCad",),
    "Assembly": tuple(TOOLS),
}
FIELDS = ("width", "depth", "height", "cutWidth", "cutDepth")
ENV = {"PATH": "/usr/bin:/bin:/usr/sbin:/sbin"}


def trusted(tool):
    bundle, identifier, _ = TOOLS[tool]
    app = Path("/Applications") / bundle
    if not app.is_dir() or app.resolve() != app:
        return False
    identity = f'identifier "{identifier}"'
    if tool == "PrusaSlicer":
        identity = f'({identity} or identifier "{identifier}/")'
    for cmd in (
        [
            "/usr/bin/codesign",
            "--verify",
            "--deep",
            "--strict",
            "-R",
            f"anchor apple generic and {identity}",
            str(app),
        ],
        ["/usr/sbin/spctl", "--assess", "--type", "execute", str(app)],
    ):
        subprocess.run(cmd, env=ENV, check=True, timeout=60, capture_output=True)
    return True


def plan(kit, opening):
    tools = KITS[kit]
    if type(opening) is not bool:
        raise ValueError("Invalid launch request")
    ready = False
    if opening:
        for tool in tools:
            try:
                ready = trusted(tool)
            except (OSError, subprocess.SubprocessError):
                ready = False
            if not ready:
                raise PermissionError(
                    f"{tool} missing or failed macOS trust checks. Use Create files."
                )
    n = len(tools)
    # name, covers request, launches, manual imports
    routes = [
        ("Generate files", int(not opening), 0, 0),
        ("Open apps and import by hand", 1, n, n),
        ("Open generated documents", 1, n, 0),
    ]
    best = (100, 100)
    decisions = []
    winner = None
    with Policy(True).port() as port:
        for name, covered, apps, imports in routes:
            args = (covered, int(apps == 0 or ready), 1, 0, apps, imports, *best)
            answer = port.call("prefer_workflow", *args)
            check_antt(args, answer, "prefer_workflow")
            decisions.append(
                f"{name}  ·  {apps} launches / {imports} imports\nprefer_workflow{args} = {answer}"
            )
            if answer:
                best = (apps, imports)
                winner = name
    expected = min(
        (a, i, j, name)
        for j, (name, c, a, i) in enumerate(routes)
        if c and (not a or ready)
    )
    if (best, winner) != (expected[:2], expected[3]) or winner != routes[
        2 if opening else 0
    ][0]:
        raise PermissionError("Route disagreement")
    return f"{winner} · AnTT checked\n" + "\n".join(decisions)


def outline(w, d, a, b):
    lines = ["0", "SECTION", "2", "ENTITIES"]

    def rect(x, y, u, v):
        pts = [(x, y), (x + u, y), (x + u, y + v), (x, y + v)]
        for (p, q), (r, s) in zip(pts, pts[1:] + pts[:1]):
            lines.extend(
                [
                    "0",
                    "LINE",
                    "8",
                    "0",
                    "10",
                    str(p),
                    "20",
                    str(q),
                    "11",
                    str(r),
                    "21",
                    str(s),
                ]
            )

    rect(0, 0, w, d)
    if a:
        rect((w - a) / 2, (d - b) / 2, a, b)
    return "\n".join(lines + ["0", "ENDSEC", "0", "EOF", ""])


def create(q, folder):
    if set(q) != {"task", "kit", "open", *FIELDS} or q["kit"] not in KITS:
        raise ValueError("Invalid product request")
    kit = q["kit"]
    rule = plan(kit, q["open"])
    if kit == "PCB":
        from math import isfinite

        w, d = q["width"], q["depth"]
        if not all(
            type(t) in (int, float) and isfinite(t) and 1 <= t <= 500 for t in (w, d)
        ):
            raise ValueError("Board size must be 1–500 mm")
    else:
        w, d, h, a, b = generate(q, folder)["dimensions"]
        (folder / "plate.dxf").write_text(outline(w, d, a, b))
    if kit in ("PCB", "Assembly"):
        (folder / "board.kicad_pcb").write_text(
            f"""(kicad_pcb (version 20240108) (generator "rattleos")
 (general (thickness 1.6))
 (layers (0 "F.Cu" signal) (31 "B.Cu" signal) (44 "Edge.Cuts" user))
 (gr_rect (start 0 0) (end {w:.6f} {d:.6f})
 (stroke (width 0.05) (type default)) (fill none) (layer "Edge.Cuts")))
"""
        )
    files = sorted(p.name for p in folder.iterdir())
    if q["open"]:
        for tool in KITS[kit]:
            app, _, file = TOOLS[tool]
            doc = folder / file
            if not trusted(tool) or doc.resolve() != doc or not doc.is_file():
                raise PermissionError("Tool or document changed")
            subprocess.run(
                ["/usr/bin/open", "-a", "/Applications/" + app, str(doc)],
                env=ENV,
                check=True,
                timeout=15,
                capture_output=True,
            )
    return dict(title=kit, text="   ·   ".join(files), rule=rule)
