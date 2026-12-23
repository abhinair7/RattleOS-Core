#!/usr/bin/env python3
"""Every version that infra/locks can install, and the holes that osv.dev knows in it.

python3 ci/flaws.py          compares the list in infra/locks/flaws.json with the locks. It needs no network.
python3 ci/flaws.py --fetch  asks osv.dev again and writes the list. It sends the names and versions of these public packages, nothing else.
"""

from datetime import date
import json
from pathlib import Path
import re
import sys
import urllib.request

LOCKS = Path(__file__).resolve().parents[1] / "infra/locks"
LIST = LOCKS / "flaws.json"
OLD = 60  # Days after which the list has to be made again before a release.


def pinned():
    """(ecosystem, name, version) of everything that the locks name."""
    out = set()
    for file in sorted(LOCKS.glob("*.txt")):
        out |= {("PyPI", name.lower(), version) for name, version in re.findall(r"^([A-Za-z0-9._-]+)(?:\[[^\]]*\])?==([^\s;\\]+)", file.read_text(), re.M)}
    for file in sorted(LOCKS.glob("*/package-lock.json")):
        for place, item in json.loads(file.read_text())["packages"].items():
            if place and "version" in item:
                out.add(("npm", item.get("name") or place.rpartition("node_modules/")[2], item["version"]))
    return sorted(out)


def key(item):
    return "{}:{}@{}".format(*item)


def problems(today=None):
    """What is wrong with the list, in words. Empty if every version was looked up lately and has no known hole."""
    try:
        held = json.loads(LIST.read_text())
    except (OSError, ValueError):
        return ["infra/locks/flaws.json is missing. Run python3 ci/flaws.py --fetch"]
    want, have = {key(p) for p in pinned()}, held["packages"]
    out = [f"{p} was never looked up" for p in sorted(want - set(have))] + [f"{p} isn't in any lock any more" for p in sorted(set(have) - want)]
    out += [f"{p} has known holes: {', '.join(h)}" for p, h in have.items() if h]
    age = ((today or date.today()) - date.fromisoformat(held["checked"])).days
    return out + ([f"The list is {age} days old"] if age > OLD else [])


def fetch():
    items, found = pinned(), {}
    for i in range(0, len(items), 500):
        part = items[i:i + 500]
        body = json.dumps({"queries": [{"package": {"ecosystem": e, "name": n}, "version": v} for e, n, v in part]}).encode()
        request = urllib.request.Request("https://api.osv.dev/v1/querybatch", body, {"Content-Type": "application/json", "User-Agent": "flaw-list"})
        with urllib.request.urlopen(request, timeout=60) as answer:
            said = json.load(answer)["results"]
        if len(said) != len(part):
            sys.exit("osv.dev answered with another number of packages, so nothing was written.")
        found.update({key(p): sorted(v["id"] for v in r.get("vulns", [])) for p, r in zip(part, said)})
    LIST.write_text(json.dumps({"source": "https://osv.dev", "checked": date.today().isoformat(), "packages": found}, indent=1) + "\n")


if __name__ == "__main__":
    if sys.argv[1:] == ["--fetch"]:
        fetch()
    wrong = problems()
    print("\n".join(wrong) or f"{len(pinned())} versions, none with a known hole")
    sys.exit(bool(wrong))
