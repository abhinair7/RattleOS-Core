"""New things for a few people first. A flag says for how many in a hundred something is on. The same person always gets the same answer, more people
only ever join when the share grows, and 0 switches it off for everybody at once, without a release.

flags.json: {"new-search": 5}"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path


class Flags:
    def __init__(self, file: Path) -> None:
        self.file = file

    def on(self, name: str, who: str) -> bool:
        """Read anew each time, so that a change counts at once. What can't be read is off."""
        try:
            share = json.loads(self.file.read_text(encoding="utf-8")).get(name, 0)
        except (OSError, ValueError, AttributeError):
            return False
        if isinstance(share, bool) or not isinstance(share, (int, float)):
            return False
        place = int.from_bytes(hashlib.sha256(f"{name}\0{who}".encode()).digest()[:8], "big") / 2**64 * 100
        return place < share
