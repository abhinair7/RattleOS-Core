"""A circuit board asked for in one sentence, by somebody at their own page: designed, checked and handed over as the files that a factory takes.

What doesn't fit on one board goes on several of the same line, since that is what an engineer would do and not a reason to stop. The drawing and
the checks are those of launcher/pcb.py: the engine draws and measures, and the Rattle kernel says whether it holds.
"""

import base64
from concurrent.futures import ThreadPoolExecutor
import io
import re
import zipfile

from . import pcb

ASKS = re.compile(r"(?i)\b(?:design|make|build|create|draw|lay ?out|need|give me|want)\b.{0,60}?\b(circuit board|pcb|board)s?\b(?! (?:meeting|of|member|room|pack|report|paper|presentation|deck|minutes))")
SAYS = {"temperature": ("temperature sensor", "temperature sensors"), "loops": ("4 to 20 mA input", "4 to 20 mA inputs"), "inputs": ("24 V input", "24 V inputs"), "lamps": ("lamp", "lamps")}
MOST = 4  # Boards in all.


def shares(wish, n):
    """What each of n boards takes, as evenly as it goes. Several boards need a line that joins them."""
    return [{**wish, **{k: wish[k] // n + (i < wish[k] % n) for k in pcb.BLOCKS}, "bus": wish["bus"] or n > 1} for i in range(n)]


def listed(parts):
    return parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} and {parts[-1]}"


def packed(boards):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for i, b in enumerate(boards, 1):
            for file, text in sorted(b["files"].items()):
                z.writestr(zipfile.ZipInfo(f"board-{i}/{file}" if len(boards) > 1 else file, (2026, 1, 1, 0, 0, 0)), text, zipfile.ZIP_DEFLATED)
    return {"name": "boards.zip" if len(boards) > 1 else "board.zip", "zip": base64.b64encode(out.getvalue()).decode()}


def answer(policy, text):
    m = ASKS.search(text)
    if not m or len(text) > 2000:
        return None
    read = pcb.plain(text)
    wish = {**read["wish"], **read["over"]}
    can = f"I can place {listed([many for _, many in SAYS.values()])}, and a line to a PLC over Modbus."
    if not any(wish[k] for k in pcb.BLOCKS):
        return {"say": "What should it read or show?", "more": can, "rows": [], "how": "", "id": "board"} if m[1].lower() != "board" or read["missing"] else None
    for n in range(1, MOST + 1):
        parts = shares(wish, n)
        if any(p[k] > pcb.BLOCKS[k][2] for p in parts for k in pcb.BLOCKS):
            continue
        try:
            with ThreadPoolExecutor(MOST) as several:
                boards = list(several.map(lambda p: pcb.design(policy, p, 1), parts))
            break
        except ValueError as error:
            why = str(error)
    else:
        return {"say": f"That is more than {MOST} boards hold.", "more": why if "why" in locals() else can, "rows": [], "how": "", "id": "board"}
    holds, one = all(b["kernel"]["said"] for b in boards), len(boards) == 1
    does = listed([f"{wish[k]} × {SAYS[k][0]}" for k in pcb.BLOCKS if wish[k]])
    wrong = [p["what"] for b in boards for p in b["kernel"]["parts"] if not p["held"]]
    more = [f"I left out {listed(read['missing'])}, since I have no tested circuit for that yet."] if read["missing"] else []
    more += [] if one else ["They share one RS-485 line, so your PLC sees all of them."]
    hot = max(next(x["high"] for x in b["trial"]["limits"] if x["what"] == "Heat of the converter") for b in boards)
    rows = [("Does", does), *((("Size" if one else f"Board {i}"), f"{b['width']:g} × {b['height']:g} mm, {len(b['parts'])} parts") for i, b in enumerate(boards, 1)),
            ("Pins checked", f"{sum(b['check']['joined'] + len(b['nets']) for b in boards)}, all joined as drawn" if holds else "See above"), ("Hottest part", f"{hot:.0f} °C with {wish['ambient']} °C around it"),
            ("Simulated", f"{sum(b['trial']['good'] for b in boards):,} of {sum(b['trial']['boards'] for b in boards):,} boards with real part tolerances stay within every limit")]
    return {"say": ("Your board is ready to order." if one else f"That needs {len(boards)} boards. They are ready to order.") if holds else "I drew it, but I wouldn’t order it yet.", "more": " ".join([*wrong, *more, "Nobody has built this one yet, so order five and test those first."] if holds else [*wrong, *more]),
            "rows": rows, "how": "Two layers, for KiCad and any factory. Calculated and simulated, not measured.", "id": "board", "file": packed(boards)}
