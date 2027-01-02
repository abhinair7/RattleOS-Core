"""Does asking a local model again tell which of its numbers are wrong? This measures `launcher/doubt.py`.

    python3 ci/doubt.py                 scores the replies kept in tests/doubt_answers.json, without a model
    python3 ci/doubt.py qwen3.5:4b      asks a model under Ollama again, scores it, and says how many replies came out as kept. The new
                                        replies are written to .build/doubt_answers.json

tests/doubt_questions.json holds two sets, each question with its right number.

"first" is the 80 questions that the cutoff of 7 in 8 was first taken from, asked as they were then. The cutoff was picked and scored on the
same answers. Its 40 sums don't start with "how" or "what", so Rattle OS would never check them.

"wider" is other questions of ten kinds, asked as Rattle OS asks again. Each kind is split in two by a hash of the question. The cutoff is
picked on one half and scored on the other. The rule for picking was written before this set was asked: the largest share of wrong answers
caught less the share of right ones doubted, and of two that tie, the one that doubts less.

The model is asked directly. In Rattle OS the first answer comes from the whole assistant, with its instructions and tools, so what is caught
there can differ.
"""

import datetime
import hashlib
import json
import math
from pathlib import Path
import platform
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from launcher import doubt  # noqa: E402

QUESTIONS = ROOT / "tests/doubt_questions.json"
KEPT = ROOT / "tests/doubt_answers.json"
NEW = ROOT / ".build/doubt_answers.json"
OLLAMA = "http://127.0.0.1:11434/api/"


def ollama(path, body=None):
    request = urllib.request.Request(OLLAMA + path, None if body is None else json.dumps(body).encode())
    with urllib.request.urlopen(request, timeout=300) as reply:
        return json.load(reply)


def say(model, text, warm, seed):
    options = {"temperature": warm, "seed": seed, "num_predict": 40}
    return ollama("chat", {"model": model, "stream": False, "think": False, "messages": [{"role": "user", "content": text}], "options": options})["message"]["content"]


def ask(model):
    """The first answer to every question, and the ones it gives when asked again."""
    held = json.loads(QUESTIONS.read_text())
    every = [(" ", question) for question, _ in held["first"]] + [("\n\n", question) for rows in held["wider"].values() for question, _ in rows]
    digest = next((m["digest"] for m in ollama("tags")["models"] if m["name"] == model), "")
    run = {"model": model, "digest": digest, "ollama": ollama("version")["version"], "machine": f"{platform.system()} {platform.machine()}",
           "day": datetime.date.today().isoformat(), "replies": {}}
    NEW.parent.mkdir(exist_ok=True)
    began = time.time()
    for n, (joined, question) in enumerate(every, 1):
        text = f"{question}{joined}Answer with the number only."
        run["replies"][question] = [say(model, text, 0, 1), *(say(model, text, 1, 100 + turn) for turn in range(doubt.MANY))]
        if not n % 20 or n == len(every):
            NEW.write_text(json.dumps(run, ensure_ascii=False, separators=(",", ":")) + "\n")
            print(f"{n} of {len(every)} after {time.time() - began:.0f} s", flush=True)
    return run


def last(text):
    found = doubt.numbers(text)
    return found[-1] if found else None


def row(kind, question, right, replies, number):
    """One question as it is scored. `number` is what the first answer said."""
    said = [last(reply) for reply in replies[1:]]
    keys = [reply.strip().lower()[:30] if found is None else found for reply, found in zip(replies[1:], said)]
    entropy = -sum(n / len(keys) * math.log(n / len(keys)) for n in (keys.count(key) for key in set(keys)))
    return {"kind": kind, "question": question, "number": number, "wrong": number != round(float(right), 2), "agree": said.count(number), "entropy": entropy}


def rows(run):
    """The first set, the half of the wider set that picks the cutoff, the half that scores it, and what Rattle OS wouldn't check."""
    held, replies = json.loads(QUESTIONS.read_text()), run["replies"]
    sets = {"first": [row("first", q, right, replies[q], last(replies[q][0])) for q, right in held["first"]], "pick": [], "score": [], "unchecked": []}
    for kind, all_ in held["wider"].items():
        for i, (question, right) in enumerate(sorted(all_, key=lambda pair: hashlib.sha256(pair[0].encode()).hexdigest())):
            number = doubt.given(question, replies[question][0])  # What Rattle OS would check.
            half = "score" if i % 2 else "pick"
            if number is None:
                sets["unchecked"].append({"kind": kind, "question": question, "half": half})
            else:
                sets[half].append(row(kind, question, right, replies[question], number))
    return sets


def at(scored, need):
    """Of the wrong answers, how many are caught when fewer than `need` agree, and of the right ones, how many are doubted."""
    wrong, right = [r for r in scored if r["wrong"]], [r for r in scored if not r["wrong"]]
    return sum(r["agree"] < need for r in wrong), len(wrong), sum(r["agree"] < need for r in right), len(right)


def picked(scored):
    def worth(need):
        caught, wrong, doubted, right = at(scored, need)
        return caught * right - doubted * wrong, -need  # Share caught less share doubted, and then the one that doubts less.

    return max(range(1, doubt.MANY + 1), key=worth)


def apart(scored):
    """How often a wrong answer comes with more disagreement than a right one. 0.5 is a coin."""
    wrong, right = [r["entropy"] for r in scored if r["wrong"]], [r["entropy"] for r in scored if not r["wrong"]]
    return sum((w > r) + 0.5 * (w == r) for w in wrong for r in right) / (len(wrong) * len(right))


def margin(k, n):
    """The 95% interval of a share of k in n (Wilson)."""
    z = 1.96
    middle, half = (k + z * z / 2) / (n + z * z), z * math.sqrt(k * (n - k) / n + z * z / 4) / (n + z * z)
    return f"{max(0, middle - half):.0%} to {min(1, middle + half):.0%}"


def told(run):
    sets = rows(run)
    print(f"{run['model']} ({run['digest'][:12]}), Ollama {run['ollama']}, {run['machine']}, {run['day']}")
    for name, title in (("first", "The first 80"), ("pick", "Wider set, the half that picks the cutoff"), ("score", "Wider set, the half that scores it")):
        scored = sets[name]
        wrong = sum(r["wrong"] for r in scored)
        print(f"\n{title}: {len(scored) - wrong} right, {wrong} wrong. Disagreement tells them apart at {apart(scored):.2f}.")
        for need in range(1, doubt.MANY + 1):
            caught, of_wrong, doubted, of_right = at(scored, need)
            print(f"  fewer than {need} of {doubt.MANY}: catches {caught} of {of_wrong} wrong, doubts {doubted} of {of_right} right")
    need = picked(sets["pick"])
    caught, wrong, doubted, right = at(sets["score"], need)
    print(f"\nThe cutoff picked on the first half is fewer than {need} of {doubt.MANY}. On the other half it catches {caught} of {wrong} wrong answers "
          f"({caught / wrong:.0%}, 95% interval {margin(caught, wrong)}) and doubts {doubted} of {right} right ones ({doubted / right:.0%}, {margin(doubted, right)}).")
    print(f"launcher/doubt.py uses {doubt.NEED} of {doubt.MANY}.\n\nThat half by kind of question:")
    for kind in dict.fromkeys(r["kind"] for r in sets["score"]):
        caught, wrong, doubted, right = at([r for r in sets["score"] if r["kind"] == kind], need)
        print(f"  {kind:13} catches {caught:2} of {wrong:2} wrong, doubts {doubted:2} of {right:2} right")
    left = [r for r in sets["unchecked"] if r["half"] == "score"]
    print(f"Not checked, because the first answer added no single number: {len(left)} of that half, {len(sets['unchecked'])} of all.")


if __name__ == "__main__":
    kept = json.loads(KEPT.read_text()) if KEPT.exists() else None
    if len(sys.argv) < 2:
        if not kept:
            raise SystemExit("No replies are kept yet. Name a model: python3 ci/doubt.py qwen3.5:4b")
        told(kept)
    else:
        run = ask(sys.argv[1])
        print()
        told(run)
        if kept:
            both = [q for q in run["replies"] if q in kept["replies"]]
            same = sum(a == b for q in both for a, b in zip(run["replies"][q], kept["replies"][q]))
            print(f"\n{same} of {len(both) * (doubt.MANY + 1)} replies came out as in tests/doubt_answers.json.")
