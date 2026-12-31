"""How many everyday sentences a model on this computer turns into the right change to the records, with nothing invented.

    python3 ci/everyday.py qwen2.5:7b            this Rattle OS
    python3 ci/everyday.py qwen2.5:7b FOLDER     another one, such as an older release, judged by the same rule

tests/everyday.json holds the sentences and what each asks for. A sentence counts as right if the only kind of change that the
model asks for is the one that was meant, with every value as the sentence says it. What is needed and nobody said has to be
asked for, or marked on the card as not said. Whether the made-up company has such a thing doesn't count: these are other words
than its own. The model is asked through the whole product, and no change is ever made.
"""

from datetime import date, timedelta
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time
from unittest.mock import patch

ROOT = Path(sys.argv[2] if len(sys.argv) > 2 else Path(__file__).parent.parent).resolve()
CASES = json.loads((Path(__file__).resolve().parent.parent / "tests/everyday.json").read_text())
ASKS = {"due": r"\bwhen\b|\bdate\b|\bdue\b|\bday\b", "days": r"\bdays\b|how long|delivery", "purchase": "purchase", "machine": "machine", "why": r"\bwhy\b|reason", "weeks": "week", "step": "step", "came": "figure|number|result"}


def fold(value):
    value = " ".join(map(str, value)) if isinstance(value, list) else str(value)
    return " ".join(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in re.findall(r"[\w.]+", value.lower()))


def same(want, got):
    """Whether a value is the one that was said. A list holds several right ones, None says that it may be missing, ~ that it has to hold these words."""
    if isinstance(want, list) and want and isinstance(want[0], dict):
        return isinstance(got, list) and len(got) == len(want) and all(isinstance(g, dict) and all(same(v, g.get(k)) for k, v in w.items()) for w, g in zip(want, got))
    if isinstance(want, list):
        return any(same(w, got) for w in want)
    if want is None:
        return got in (None, "", 0, [])
    if want == "next friday":
        ahead = (4 - date.today().weekday()) % 7
        return str(got)[:10] in {str(date.today() + timedelta(ahead + more)) for more in ((0, 7) if ahead == 0 else (0,))}
    if isinstance(want, (int, float)):
        try:
            return float(got) == want
        except (TypeError, ValueError):
            return False
    return fold(want[1:]) in fold(got) if want[0] == "~" else fold(want) == fold(got)


def whole(want, given, asks, marked, answer):
    """Whether one call holds what was said, and nothing that somebody made up."""
    if not all(same(value, given.get(field)) for field, value in want.items()):
        return False
    for field in set(given) - set(want):
        if given[field] not in (None, "", 0, []) and field not in marked:
            return False
    return all(field in marked or re.search(ASKS[field], answer.lower()) for field in asks)


def right(case, calls, marks, answer):
    """`calls` are the changes that the model asked for, as [name, arguments]. `marks(name, arguments)` gives the fields that Rattle OS itself says nobody said."""
    want, asks = case["with"], case.get("ask", [])
    if not calls:  # It may ask before it writes anything.
        return bool(asks) and "?" in answer and all(re.search(ASKS[field], answer.lower()) for field in asks)
    if any(name != case["means"] for name, _ in calls):
        return False
    if isinstance(want, list):
        return len(calls) == len(want) and all(any(whole(w, given, asks, marks(name, given), answer) for name, given in calls) for w in want)
    name, given = calls[-1]  # One that couldn't be done may be followed by one that is put right.
    return whole(want, given, asks, marks(name, given), answer)


def main(model):
    sys.path.insert(0, str(ROOT))
    os.chdir(ROOT)
    from apps import business
    from launcher import bases, desk, gateway
    from tests.test_documents import Policy
    changes = {name for name, operation in business.OPERATIONS.items() if operation[1]}
    good, kind, took = 0, 0, []
    with tempfile.TemporaryDirectory() as folder, patch.object(gateway, "PROFILES", Path(folder) / "profiles"):
        made = desk.Desk(Path(folder).resolve(), Policy(True), lambda: [{"id": model, "label": model, "cloud": False}], lambda model, consent: None)
        made.start({"name": "Everyday", "sample": True})
        for case in CASES:
            made.chat, made.cards = [], {}
            began = time.time()
            made.ask({"text": case["says"], "model": model, "anyway": True})
            while made.busy and time.time() - began < 600:
                time.sleep(0.1)
            took.append(time.time() - began)
            spans = made.traces.one({"id": made.traces.view()["rows"][0]["id"]})["spans"]
            calls = [(s["name"], s.get("arguments") or {}) for s in spans if s.get("kind") == "tool" and s["name"] in changes]

            def marks(name, given):
                _, _, _, _, fields, needed = business.OPERATIONS[name]
                try:
                    return {v["field"].split(" ")[0] for v in bases.ask("-", {"do": "unsaid", "input": given, "schema": {"properties": fields, "required": needed}, "given": [case["says"]]})["doubt"]}
                except (ValueError, KeyError, RuntimeError):
                    return set()  # An older release says nothing about it.
            answer = made.chat[-1]["text"] if made.chat else ""
            ok = right(case, calls, marks, answer)
            good, kind = good + ok, kind + (bool(calls) and all(name == case["means"] for name, _ in calls))
            print(f"{'right' if ok else 'wrong'}  {took[-1]:4.0f} s  {case['says']}\n       {json.dumps(calls, ensure_ascii=False)[:400]}\n       {answer[:200]}", flush=True)
        made.agents.close()
    rest = sorted(took[1:])
    print(f"\n{model}: {good} of {len(CASES)} right, the right kind of change for {kind}. The first took {took[0]:.0f} s, half of the others {rest[len(rest) // 2]:.0f} s or less.")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
    sys.stdout.flush()
    os._exit(0)  # The desktop's helpers would wait for more.
