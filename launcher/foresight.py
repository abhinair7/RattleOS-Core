"""Better forecasts, for an owner who wants them. How the model comes and where it runs is in specialist.py.

The engine makes its own plan and says which forecasts it would like to have. This gets them from the model, and the engine plans
again. It believes them only if they came closer than its own on the company's past weeks. See `Other` in engine/src/supply.rs.
"""

import json
from pathlib import Path
import re
import threading
import time

from .specialist import Specialist

TOLD = {"id": "foresight", "drawer": None, "rows": [], "how": "", "asks": []}
ASKED = re.compile(r"(?i)(?:please )?(?:(?:can|could|would) you )?(?:(?:forecast|predict|foretell)(?: \w+){0,3} better|(?:improve|better) (?:your |the |my |our )?(?:forecasts?|forecasting|predictions?)"
                   r"|(?:make|get) (?:your |the |my |our |me )?(?:better )?(?:forecasts?|predictions?)(?: better)?|(?:use|get|install|download|add|turn on|turn off|remove|delete) (?:the )?(?:chronos(?:[ -]?3)?(?: mini)?|better forecasts?)(?: (?:for|to) .{1,30})?)(?: please)?[.!?]*")
AT_ONCE = 2000  # Forecasts in one question, which takes about two seconds.


def asked(text):
    return {**TOLD, "say": "I’ll show you.", "more": "", "specialist": "foresight"} if ASKED.fullmatch(" ".join(str(text).split())) else None


class Foresight(Specialist):
    KEY, NAME, LICENCE = "foresight", "Chronos-3 mini", "Apache 2.0"
    FROM = "https://huggingface.co/amazon/chronos-3-mini/resolve/beab35ff4ac40b6a0c1c814cc2911c87af64cc2f/"
    FILES = {
        "config.json": (2220, "3cef5aa4c2a8621292c12b2918b43a817a303efca30af38859726c4245a7b014"),
        "model.safetensors": (92882932, "dc42c2b3f18cfac3838af76fc325a54a88ddf44b170268a80f719b133504ca4c"),
    }
    PROGRAM = Path(__file__).resolve().parents[1] / "infra/foresight/foretell.py"

    def __init__(self, tools):
        super().__init__(tools)
        self.kept, self.busy = {}, False  # What it said, by the weeks that it saw.

    @staticmethod
    def rows(asks):
        for one in asks:
            for known, ahead, many in one["of"]:
                yield one["id"], known, ahead, many, (tuple(one["weeks"][:known]), ahead, many)

    def known(self, asks):
        """What it has said about all of this already, as the engine reads it, or None if something is missing."""
        out = [{"id": i, "weeks": known, "ahead": ahead, "said": self.kept.get(key)} for i, known, ahead, _, key in self.rows(asks)]
        return out if all(x["said"] for x in out) else None

    def tell(self, asks, then):
        """Find it out meanwhile, and say `then` whether it did."""
        with self.lock:
            if self.busy:
                return
            self.busy = True
        threading.Thread(target=self.find, args=(asks, then), daemon=True).start()

    def find(self, asks, then):
        good = False
        try:
            self.warm()
            until = time.monotonic() + 60
            while not self.ready and self.starting and time.monotonic() < until:
                time.sleep(0.05)
            if sum(len(k[0]) for k in list(self.kept)) > 5_000_000:
                self.kept = {}
            parts, size = [[]], 0
            for one in asks:
                if not all(key in self.kept for *_, key in self.rows([one])):
                    if size + len(one["of"]) > AT_ONCE and parts[-1]:
                        parts.append([])
                        size = 0
                    parts[-1].append(one)
                    size += len(one["of"])
            for part in parts:
                rows = [key for *_, key in self.rows(part)]
                said = (self.ask({}, json.dumps([{"weeks": x["weeks"], "of": x["of"]} for x in part]).encode(), 60) or {}).get("said")
                if not isinstance(said, list) or len(said) != len(rows) or not all(isinstance(x, list) and len(x) == key[2] for x, key in zip(said, rows)):
                    return
                self.kept.update(zip(rows, said))
            good = True
        finally:
            self.busy = False
            then(good)
