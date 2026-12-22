"""Independent two-wire LEDs and three-wire passive sensor dividers."""

import json
from desktop.indicator import geometry


def design(spec, folder):
    width = spec["width_mm"]
    rows = spec["channels"]
    depth = 6 + 14 * len(rows)
    wall = spec["wall_mm"]
    dx = wall + 0.5
    X, Y = width + 2 * dx, depth + 2 * dx
    nets, parts, tracks, objects, ports = [], [], [], [], []
    bom = ["Ref,Value,Pin order,Pitch mm"]
    library = folder / "RattleOS.pretty"
    library.mkdir(exist_ok=True)
    (folder / "fp-lib-table").write_text(
        '(fp_lib_table (version 7) (lib (name "RattleOS")(type "KiCad")(uri "${KIPRJMOD}/RattleOS.pretty")(options "")(descr "Kit footprints")))\n'
    )
    (folder / "product.kicad_pro").write_text("{}\n")

    def padnet(name):
        nets.append(name)
        return len(nets)

    def place(ref, value, label, x, y, points, pins, pitch, body):
        key = label + str(len(points))

        def footprint(instance):
            head = (
                f'(footprint "RattleOS:{key}" (layer "F.Cu") (at {x} {y})'
                if instance
                else f'(footprint "{key}" (version 20240108) (generator "rattleos") (layer "F.Cu")'
            )
            fields = [head]
            for tag, txt, dy in [
                (
                    "Reference",
                    ref if instance else "REF**",
                    -6 if label == "Lead" else -4.3,
                ),
                ("Value", value if instance else key, 4.3),
            ]:
                fields.append(
                    f'(property "{tag}" "{txt}" (at 0 {dy}) (layer "F.SilkS") (effects (font (size 0.85 0.85) (thickness 0.13))))'
                )
            fields.append("(attr through_hole)")
            l, b, r, t, h = body
            fields.append(
                f'(fp_rect (start {l-.25} {b-.25}) (end {r+.25} {t+.25}) (stroke (width 0.05) (type default)) (fill none) (layer "F.CrtYd"))'
            )
            for i, (u, v, n) in enumerate(points, 1):
                net = f'(net {n} "{nets[n-1]}")' if instance else ""
                shape = "rect" if i == 1 else "circle"
                fields.append(
                    f'(pad "{i}" thru_hole {shape} (at {u} {v}) (size 1.9 1.9) (drill 1) (layers "*.Cu" "*.Mask") {net})'
                )
            return "\n".join(fields) + ")\n"

        (library / (key + ".kicad_mod")).write_text(footprint(False))
        parts.append(footprint(True))
        bom.append(f"{ref},{value},{pins},{pitch}")
        l, b, r, t, h = body
        objects.append(
            [ref, [x + dx + l, y + dx + b, 6.6, x + dx + r, y + dx + t, 6.6 + h]]
        )

    def track(n, x, y, a, b):
        tracks.append((n, x, y, a, b))

    col = width - 9
    for i, kind in enumerate(rows, 1):
        y = 10 + 14 * (i - 1)
        a, b = y - 1.27, y + 1.27
        sensor = kind in ("temperature", "light")
        supply = padnet(f"CH{i}_{spec['supply']}")
        ground = padnet(f"CH{i}_GND")
        mid = padnet(f"CH{i}_" + ("OUT" if sensor else "A"))
        pins = [(0, -1.27, supply), (0, 1.27, ground)]
        if sensor:
            pins.append((0, -3.81, mid))
        place(
            f"J{i}",
            "WIRE",
            "Lead",
            6,
            y,
            pins,
            "V+ GND" + (" OUT" if sensor else ""),
            2.54,
            (-1.1, -4.8 if sensor else -2.3, 1.1, 2.3, 3),
        )
        resistance = "10k" if sensor else ("1k" if spec["supply"] == "5V" else "470R")
        place(
            f"R{i}",
            resistance,
            "Axial",
            17.08,
            a,
            [(-5.08, 0, supply), (5.08, 0, mid)],
            "V+ node",
            10.16,
            (-6.1, -1.5, 6.1, 1.5, 3),
        )
        value = {"light": "LDR", "temperature": "NTC10K"}.get(kind, kind.upper())
        place(
            ("S" if sensor else "D") + str(i),
            value,
            "Radial",
            col,
            y,
            [(0, 1.27, ground), (0, -1.27, mid)],
            "GND node" if sensor else "K A",
            2.54,
            (-3, -3, 3, 3, 9),
        )
        track(supply, 6, a, 12, a)
        track(mid, 22.16, a, col, a)
        track(ground, 6, b, col, b)
        if sensor:
            track(mid, 6, y - 3.81, 22.16, y - 3.81)
            track(mid, 22.16, y - 3.81, 22.16, a)
        ports.append([col + dx, y + dx])

    lines = [
        '(kicad_pcb (version 20240108) (generator "rattleos") (general (thickness 1.6))',
        '(layers (0 "F.Cu" signal) (31 "B.Cu" signal) (36 "B.SilkS" user) (37 "F.SilkS" user) (38 "B.Mask" user) (39 "F.Mask" user) (44 "Edge.Cuts" user) (47 "F.CrtYd" user))',
        '(setup (pad_to_mask_clearance 0)) (net 0 "")',
        f'(gr_rect (start 0 0) (end {width} {depth}) (stroke (width 0.05) (type default)) (fill none) (layer "Edge.Cuts"))',
    ]
    lines.extend(f'(net {n} "{v}")' for n, v in enumerate(nets, 1))
    lines.extend(parts)
    lines.extend(
        f'(segment (start {x} {y}) (end {u} {v}) (width 0.5) (layer "F.Cu") (net {n}))'
        for n, x, y, u, v in tracks
    )
    (folder / "product.kicad_pcb").write_text("\n".join(lines) + ")\n")
    (folder / "bom.csv").write_text("\n".join(bom) + "\n")
    return dict(
        width=width,
        depth=depth,
        X=X,
        Y=Y,
        wall=wall,
        ports=ports,
        objects=objects,
        tracks=tracks,
    )


def housing(layout, folder):
    w = layout["wall"]
    X, Y = layout["X"], layout["Y"]
    base = [
        (0, 0, 0, X, Y, 2),
        (0, 0, 2, X, w, 18),
        (0, Y - w, 2, X, Y, 18),
        (X - w, w, 2, X, Y - w, 18),
        (0, w, 2, w, Y - w, 7),
    ]
    base.extend(
        (x, y, 2, x + 4, y + 4, 5) for x in (w, X - w - 4) for y in (w, Y - w - 4)
    )
    a = layout["ports"][0][0] - 4
    lid = [(0, 0, 0, a, Y, w), (a + 8, 0, 0, X, Y, w)]
    cursor = w
    cut = 0
    for _, y in layout["ports"]:
        base.append((0, cursor, 7, w, y - 5.5, 18))
        cursor = y + 4
    base.append((0, cursor, 7, w, Y - w, 18))
    for _, y in reversed(layout["ports"]):
        lid.append((a, cut, 0, a + 8, Y - y - 4, w))
        cut = Y - y + 4
    lid.append((a, cut, 0, a + 8, Y, w))
    g = w + 0.3
    lid.extend(
        [
            (g, g, w, X - g, g + 1.5, w + 2),
            (g, Y - g - 1.5, w, X - g, Y - g, w + 2),
            (X - g - 1.5, g + 1.5, w, X - g, Y - g - 1.5, w + 2),
        ]
    )
    sources = {}
    for name, blocks in [("base", base), ("lid", lid)]:
        p = folder / (name + ".stl")
        sources[p] = geometry(blocks, p)[1]
    layout.update(base=base, lid=lid)
    (folder / "layout.json").write_text(json.dumps(layout, indent=2))
    return sources
