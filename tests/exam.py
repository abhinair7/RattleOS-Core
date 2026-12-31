"""How well the people do on hard questions of their trade, each with one right answer of four.

    python3 tests/exam.py qwen3.5:4b known        asks a model on this computer, and keeps each answer in exam-answers.json
    python3 tests/exam.py report                  compares what was kept, question by question

There are three ways: `bare` is the model alone, `notes` adds what experts/ says about the question, and `known` also lets code do the
arithmetic, as in Rattle OS. With `fast` at the end the model has to answer without a word of reasoning.

The questions are in exam.json. They were written for this by the same hand as the notes, so they show whether knowledge gets through to a
model, and not how anybody would do in a real exam. The order of the answers is shuffled, the same way in every run.
"""

from collections import defaultdict
import json
from math import comb
from pathlib import Path
from random import Random
import sys
import time
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from launcher import colleagues, experts, reckon  # noqa: E402

HERE = Path(__file__).parent
QUESTIONS, KEPT = json.loads((HERE / "exam.json").read_text()), HERE / "exam-answers.json"
NAMES = {**{k: c.name for k, c in colleagues.TEAM.items()}, **{k: e["who"] for k, e in experts.fields().items()}}
LETTER = {"type": "string", "enum": list("ABCD")}


def said(model, system, text, shape, length):
    body = {"model": model, "stream": False, "think": False, "format": shape, "messages": [{"role": "system", "content": system}, {"role": "user", "content": text}], "options": {"temperature": 0, "seed": 7, "num_ctx": 4096, "num_predict": length}}
    r = urllib.request.Request("http://127.0.0.1:11434/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(r, timeout=180).read())["message"]["content"]


def put(i, q, how):
    """The rules, the question with its shuffled options, and the right letter."""
    options = [q["right"], *q["wrong"]]
    Random(i).shuffle(options)
    text = f"{q['ask']}\n" + "\n".join(f"{c}. {o}" for c, o in zip("ABCD", options)) + "\nAnswer with the one best letter."
    rules = "Answer the question." if how == "bare" else colleagues.brief({"id": q["who"], "name": q["who"].capitalize()}, q["ask"]) if q["who"] in colleagues.TEAM else experts.brief(q["who"], q["ask"], False)
    return rules, text, "ABCD"[options.index(q["right"])]


def run(model, how, fast):
    right, began = [], time.time()
    shape = {"type": "object", "properties": {**({} if fast else {"reasoning": {"type": "string", "maxLength": 400}}), "answer": LETTER}, "required": [*([] if fast else ["reasoning"]), "answer"]}
    for i, q in enumerate(QUESTIONS):
        rules, text, key = put(i, q, how)
        if how == "known":
            sums = reckon.answer(q["ask"])
            worked = f"Worked out exactly: {sums['say']} {'; '.join(f'{k}: {v}' for k, v in sums['rows'])}" if sums and sums["id"] else reckon.by_model(q["ask"], lambda *a: said(model, *a, 160))
            text = f"{worked}\n\n{text}" if worked else text
        try:
            answer = json.loads(said(model, rules, text, shape, 12 if fast else 260))["answer"]
        except (ValueError, KeyError):
            answer = ""  # It ran out of room, which counts as wrong.
        right.append(int(answer == key))
        if answer != key:
            print("  missed:", NAMES[q["who"]], "|", q["ask"][:100], flush=True)
    kept = json.loads(KEPT.read_text()) if KEPT.exists() else {}
    kept[f"{model} {how}{' fast' if fast else ''}"] = {"right": right, "seconds": round((time.time() - began) / len(right), 1)}
    KEPT.write_text(json.dumps(kept) + "\n")
    print(sum(right), "of", len(right))


def report():
    kept = json.loads(KEPT.read_text())
    for name, r in kept.items():
        low, high = reckon.wilson(sum(r["right"]), len(r["right"]))
        print(f"{name}: {sum(r['right'])} of {len(r['right'])}, {100 * low:.0f} to {100 * high:.0f}% with 95% confidence, {r['seconds']} s each")
    names = list(kept)
    for a in names:
        for b in names[names.index(a) + 1:]:
            if a.split()[0] == b.split()[0] and a.endswith("fast") == b.endswith("fast"):
                x, y = (sum(p > q for p, q in zip(kept[m]["right"], kept[n]["right"])) for m, n in ((b, a), (a, b)))
                luck = min(1.0, 2 * sum(comb(x + y, k) for k in range(max(x, y), x + y + 1)) / 2 ** (x + y)) if x + y else 1.0
                print(f"{b} against {a}: {x} questions gained, {y} lost, p = {luck:.4f}")
    best = names[-1]
    by = defaultdict(list)
    for q, ok in zip(QUESTIONS, kept[best]["right"]):
        by[NAMES[q["who"]]].append(ok)
    print(f"{best}: " + ", ".join(f"{k} {sum(v)} of {len(v)}" for k, v in by.items()))


if __name__ == "__main__":
    report() if sys.argv[1:] == ["report"] else run(sys.argv[1], sys.argv[2] if sys.argv[2:] else "known", sys.argv[-1] == "fast")
