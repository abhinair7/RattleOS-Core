"""A fleet of devices, from the box to their end. Each step first asks the other side whether it is done already. So a batch that broke off just runs again, and no
SIM is activated twice. The first few go ahead: if too many of them fail, the rest stay in their boxes.

Every step leaves a line in a table. Paste that into Mellobell, and it says which step holds everything up and what those that failed have in common."""

from __future__ import annotations

import csv
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, Mapping, NamedTuple, Sequence


class Step(NamedTuple):
    name: str
    there: Callable[[str], bool]  # Asks the platform or the carrier, and changes nothing.
    do: Callable[[str], None]


class Stopped(RuntimeError):
    """Too many of the first ones failed."""


def run(devices: Mapping[str, Mapping[str, str]], steps: Sequence[Step], log: Path, first: int = 20, most: float = 0.1) -> Dict[str, str]:
    """Brings each device through all steps, and says for each that didn't make it where it stands. `devices` maps an id to what is known of it, such as its
    carrier, firmware and region. For the end of a device, give the steps of the end: take away its key, end its SIM, delete its data."""
    stuck: Dict[str, str] = {}
    about = sorted({k for known in devices.values() for k in known})
    fresh = not log.exists()
    with log.open("a", newline="", encoding="utf-8") as out:
        line = csv.writer(out)
        if fresh:
            line.writerow(["device", "step", "started_at", "ended_at", "result", *about])
        for n, (device, known) in enumerate(devices.items()):
            if n == first and len(stuck) > most * first:
                raise Stopped(f"{len(stuck)} of the first {first} failed, such as {', '.join(f'{d}: {why}' for d, why in list(stuck.items())[:3])}.")
            for step in steps:
                began, why = datetime.now(timezone.utc), ""
                try:
                    if step.there(device):
                        continue
                    step.do(device)
                    if not step.there(device):  # A yes from the other side isn't enough. It has to show.
                        why = "failed: it said yes, and nothing changed"
                except Exception as error:  # One bad device doesn't stop the others.
                    why = f"failed: {type(error).__name__}: {error}"[:200]
                line.writerow([device, step.name, began.isoformat(), datetime.now(timezone.utc).isoformat(), why or "ok", *(known.get(k, "") for k in about)])
                if why:
                    stuck[device] = f"{step.name} {why}"
                    break
    return stuck
