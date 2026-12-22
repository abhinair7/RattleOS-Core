"""Read two bounded reports. HTTP requests cannot start a build or invoke gh."""

import json
from .policy import PROJECT


def verification():
    def read(name):
        path = PROJECT / ".build/evidence" / (name + ".json")
        try:
            if path.resolve() != path or not path.is_file():
                return None
            with path.open("rb") as f:
                raw = f.read(16385)
            if len(raw) > 16384:
                return None
            data = json.loads(raw)
            return data if isinstance(data, dict) else None
        except (ValueError, OSError, RuntimeError, RecursionError):
            return None

    return {"native": read("native-run"), "local": read("local-checks")}
