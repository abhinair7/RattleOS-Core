"""Open problems whose obvious answer is wrong: does the way somebody goes at a problem help, and not only what they know?

    python3 tests/exam_open.py qwen3.5:4b plain first      the model thinks in whatever way it likes
    python3 tests/exam_open.py qwen3.5:4b instinct first   it guesses, looks for the angle, tries to break the guess, and then answers

Nothing is offered to choose from. The answer is a number, right within 3%. Both ways may write equally much. The first half of open.json was used
to choose the way, and the second half was only looked at once that was settled. The same hand wrote the problems and the instructions.
"""

import json
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from exam import said  # noqa: E402
from launcher import colleagues, reckon  # noqa: E402

ALL, KEPT = json.loads((Path(__file__).parent / "open.json").read_text()), Path(__file__).parent / "open-answers.json"
WAYS = {"plain": ("Answer the question.", {"reasoning": 700}),
        "instinct": (f"{colleagues.ONE} {colleagues.BEARING}", {"guess": 100, "angle": 200, "attack": 400}),
        "angle": (f"{colleagues.ONE} {colleagues.BEARING}", {"trap": 150, "angle": 150, "attack": 400})}
SAYS = {"guess": "your boldest guess", "trap": "what most people would answer, and why that could be wrong", "angle": "what is easily overlooked here", "attack": "the calculation, step by step, that would break the guess"}


def shape(parts):
    return {"type": "object", "properties": {**{k: {"type": "string", "maxLength": n} for k, n in parts.items()}, "answer": {"type": "number"}}, "required": [*parts, "answer"]}


def near(x, right):
    return abs(x - right) <= max(.03 * abs(right), .05)


def run(model, way, half):
    rules, parts = WAYS[way]
    told = "" if way == "plain" else "\nWrite in this order: " + "; ".join(f"{k}: {SAYS[k]}" for k in parts) + "; answer: the number."
    mine, right, trapped, began = ALL[:12] if half == "first" else ALL[12:], [], 0, time.time()
    for q in mine:
        key = reckon.work_out(q["work"])
        try:
            x = json.loads(said(model, rules, q["ask"] + told + "\nThe answer is one number.", shape(parts), 420))["answer"]
        except (ValueError, KeyError):
            x = float("inf")  # It ran out of room, which counts as wrong.
        right.append(int(near(x, key)))
        trapped += near(x, q["trap"])
        if not right[-1]:
            print(f"  missed: {q['ask'][:90]} | said {x:g}, right is {key:g}", flush=True)
    kept = json.loads(KEPT.read_text()) if KEPT.exists() else {}
    kept[f"{model} {way} {half}"] = {"right": right, "trapped": trapped, "seconds": round((time.time() - began) / len(mine), 1)}
    KEPT.write_text(json.dumps(kept, indent=1) + "\n")
    print(f"{model} {way} {half}: {sum(right)} of {len(right)}, took the bait {trapped} times, {(time.time() - began) / len(mine):.1f} s each")


if __name__ == "__main__":
    run(*sys.argv[1:4])
