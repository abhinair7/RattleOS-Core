"""Open problems whose obvious answer is wrong: does the way somebody goes at a problem help, and not only what they know?

    python3 tests/exam_open.py qwen3.5:4b plain first      the model thinks in whatever way it likes
    python3 tests/exam_open.py qwen3.5:4b instinct first   it guesses, looks for the angle, tries to break the guess, and then answers
    python3 tests/exam_open.py qwen3.5:4b work first       it looks for the angle and writes the calculation, and code works it out
    python3 tests/exam_open.py qwen3.5:4b votes first      the same three times, and what most of the three come to counts

Nothing is offered to choose from. The answer is a number, right within 3%. Both ways may write equally much. The first half of open.json was used
to choose the way, and the second half was only looked at once that was settled. The same hand wrote the problems and the instructions.
"""

import json
from pathlib import Path
import sys
import time
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from exam import said  # noqa: E402
from launcher import colleagues, reckon  # noqa: E402

ALL, KEPT = json.loads((Path(__file__).parent / "open.json").read_text()), Path(__file__).parent / "open-answers.json"
WAYS = {"plain": ("Answer the question.", {"reasoning": 700}),
        "instinct": (f"{colleagues.ONE} {colleagues.BEARING}", {"guess": 100, "angle": 200, "attack": 400}),
        "angle": (f"{colleagues.ONE} {colleagues.BEARING}", {"trap": 150, "angle": 150, "attack": 400})}
ASKS = {"type": "object", "properties": {"trap": {"type": "string", "maxLength": 160}, "facts": {"type": "string", "maxLength": 260}, "calculation": {"type": "string", "maxLength": 160}}, "required": ["trap", "facts", "calculation"]}
CODE = ("A program works out the calculation that you write, so write the right one and don't work it out yourself. trap: the answer that comes to mind first, and why it could be wrong here. "
        "facts: which of the numbers matter, which don't, and what really limits or decides the outcome. calculation: one line with numbers, + - * / ** and brackets that gives exactly the number asked for, in the unit asked for.")
SAYS = {"guess": "your boldest guess", "trap": "what most people would answer, and why that could be wrong", "angle": "what is easily overlooked here", "attack": "the calculation, step by step, that would break the guess"}


def shape(parts):
    return {"type": "object", "properties": {**{k: {"type": "string", "maxLength": n} for k, n in parts.items()}, "answer": {"type": "number"}}, "required": [*parts, "answer"]}


def near(x, right):
    return abs(x - right) <= max(.03 * abs(right), .05)


def worked(model, ask, seed=None):
    """What code makes of the calculation that a model writes. Nothing if it can't be worked out."""
    body = {"model": model, "stream": False, "think": False, "format": ASKS, "messages": [{"role": "system", "content": CODE}, {"role": "user", "content": ask}],
            "options": {"temperature": .7 if seed else 0, "seed": seed or 7, "num_ctx": 4096, "num_predict": 420}}
    r = urllib.request.Request("http://127.0.0.1:11434/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
    try:
        return reckon.work_out(json.loads(json.loads(urllib.request.urlopen(r, timeout=180).read())["message"]["content"])["calculation"])
    except (ValueError, KeyError):
        return None


def vote(values):
    """The value that most agree on, and how many do."""
    there = [v for v in values if v is not None]
    best = max(there, key=lambda v: sum(near(w, v) for w in there), default=float("inf"))
    return best, sum(near(w, best) for w in there)


def run(model, way, half):
    rules, parts = WAYS.get(way, ("", {}))
    agreed = []
    told = "" if way == "plain" else "\nWrite in this order: " + "; ".join(f"{k}: {SAYS[k]}" for k in parts) + "; answer: the number."
    mine, right, trapped, began = ALL[:12] if half == "first" else ALL[12:], [], 0, time.time()
    for q in mine:
        key = reckon.work_out(q["work"])
        try:
            if way in ("work", "votes"):
                x, n = vote([worked(model, q["ask"], seed) for seed in ((None,) if way == "work" else (1, 2, 3))])
                agreed.append(n)
            else:
                x = json.loads(said(model, rules, q["ask"] + told + "\nThe answer is one number.", shape(parts), 420))["answer"]
        except (ValueError, KeyError):
            x = float("inf")  # It ran out of room, which counts as wrong.
        right.append(int(near(x, key)))
        trapped += near(x, q["trap"])
        if not right[-1]:
            print(f"  missed: {q['ask'][:90]} | said {x:g}, right is {key:g}", flush=True)
    kept = json.loads(KEPT.read_text()) if KEPT.exists() else {}
    kept[f"{model} {way} {half}"] = {"right": right, "trapped": trapped, **({"agreed": agreed} if way == "votes" else {}), "seconds": round((time.time() - began) / len(mine), 1)}
    KEPT.write_text(json.dumps(kept, indent=1) + "\n")
    print(f"{model} {way} {half}: {sum(right)} of {len(right)}, took the bait {trapped} times, {(time.time() - began) / len(mine):.1f} s each")


if __name__ == "__main__":
    run(*sys.argv[1:4])
