"""Does a prompt test tell a better prompt from luck, and does it mark replies as a person would?

    python3 ci/prompts.py                 made-up versions whose real quality is known, 300 tests of each kind
    python3 ci/prompts.py marks [-v]      300 replies with a verdict: how Rattle OS marks them, and the usual "contains"
    python3 ci/prompts.py qwen2.5:7b      a real model: the same prompt twice, and one with a planted fault

The usual way asks both versions once and takes the one with the higher share of right answers. The cases differ in how hard they are, so
what one version finds hard is mostly hard for the other one, too, as with real cases.
"""

import json
import math
from pathlib import Path
import random
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from launcher import evals  # noqa: E402
from launcher.prompts import FEW, messages  # noqa: E402

WAYS = ("label", "number", "words", "fields")
SETS = {"tuned": "80 replies that the rules were made with", "first": "80 more of the same kind", "second": "60 replies in free words", "third": "80 more in free words"}


def verdict(old, new):
    """What Rattle OS says of two versions, from what each got right."""
    if len(old) < FEW:
        return "unclear"
    said = evals.fair([{"id": i} for i in range(len(old))], [{"name": "old", "answers": [{"right": r} for r in old]}, {"name": "new", "answers": [{"right": r} for r in new]}])
    return said["against"][0]["says"]


def one(seed, cases, gain, tries):
    """One made-up test. `gain` is how much better the new version really is on cases that nobody saw. With `tries`, a person has
    looked at the mistakes and mended the prompt for them that many times before."""
    r = random.Random(seed)
    skill, hard = .85, [r.gauss(0, 1.6) for _ in range(cases)]
    share = lambda s, h: 1 / (1 + math.exp(h - s))  # noqa: E731
    old = [r.random() < share(skill, h) for h in hard]
    kept = [r.random() < 1 / 3 for _ in hard]
    # How much skill gives that many points more, over all cases.
    more = 0
    if gain:
        low, high, some = 0, 8, [random.Random(1).gauss(0, 1.6) for _ in range(2000)]
        base = sum(share(skill, h) for h in some) / len(some)
        for _ in range(30):
            more = (low + high) / 2
            low, high = (more, high) if sum(share(skill + more, h) for h in some) / len(some) - base < gain else (low, more)
    new = [r.random() < share(skill + more, h) for h in hard]
    usual_old, usual_new = old, new
    if tries:
        # Each change mends about half of the mistakes that were looked at. The usual way looks at all of them, Rattle OS shows two thirds.
        for _ in range(tries):
            usual_new = [ok or r.random() < .5 for ok in usual_new]
        old, new = [o for o, k in zip(old, kept) if k], [n for n, k in zip(new, kept) if k]
    a, b = sum(usual_old), sum(usual_new)
    return ("better" if b > a else "worse" if b < a else "unclear"), verdict(old, new)


def made_up(times=300):
    print(f"{times} made-up tests in each line. How often each way says that the new version is better, or worse:\n")
    print(f"{'':64}{'usual way':>22}{'RattleOS':>22}")
    for title, gain, tries in (("The new version is no better", 0, 0), ("It is no better, but was mended twice for the mistakes seen", 0, 2), ("It is 10 points better", .10, 0), ("It is 20 points better", .20, 0)):
        for cases in (20, 50, 200):
            with ThreadPoolExecutor(6) as pool:
                got = list(pool.map(lambda i: one(i * 7919 + cases, cases, gain, tries), range(times)))  # noqa: B023
            say = lambda k: "{:>10.0%}{:>12.0%}".format(*(sum(g[k] == v for g in got) / times for v in ("better", "worse")))  # noqa: B023, E731
            print(f"{title + f', {cases} cases':64}{say(0)}{say(1)}")


def contains(r):
    """What most tools do: is the right answer somewhere in the reply?"""
    if r["way"] == "fields":
        found = re.search(r"\{.*\}", r["said"], re.S)
        try:
            got = json.loads(found[0])
        except (TypeError, ValueError):
            return False
        return any(all(got.get(k) == v for k, v in a.items()) for a in r["answers"])
    return any(str(a).lower() in r["said"].lower() for a in r["answers"])


def marks(loud):
    replies = json.loads((ROOT / "tests/marks.json").read_text())
    print("Each reply was written with a verdict, by others who didn't know the rules. All of them have been looked at since, so these numbers")
    print("say that nothing got worse. The first ones, on replies that were still unseen, are in docs/PROMPTS.md.\n")
    for name, title in SETS.items():
        for way in WAYS:
            mine = [r for r in replies if r["set"] == name and r["way"] == way]
            if not mine:
                continue
            done = subprocess.run([str(evals.ENGINE), "mark"], input=json.dumps({"way": way, "items": mine}), capture_output=True, text=True, timeout=60)
            said = json.loads(done.stdout)["marks"]
            print(f"{title}, {way:7} {sum(m['right'] == r['right'] for r, m in zip(mine, said))} of {len(mine)} as a person marked them, with “contains” {sum(contains(r) == r['right'] for r in mine)}")
            for r, m in zip(mine, said):
                if loud and m["right"] != r["right"]:
                    print(f"    should be {'right' if r['right'] else 'wrong'}: {r['said'][:160]!r}, wanted {r['answers']}. {m['why']}")


PROMPTS = {"as it is": "Sort this message from a customer into complaint, question or order. Reply with that one word only.",
           "with a fault": "Sort this message from a customer into complaint or question. Reply with that one word only."}


def real(model):
    import urllib.request
    cases = [(text, label) for label, texts in json.loads((ROOT / "tests/messages.json").read_text()).items() for text in texts]

    def ask(prompt, given):
        body = json.dumps({"model": model, "messages": messages(prompt, given), "stream": False, "options": {"temperature": 0, "num_predict": 60}}).encode()
        return json.loads(urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:11434/api/chat", body, {"Content-Type": "application/json"}), timeout=300).read())["message"]["content"]

    def run(prompt):
        said = [ask(prompt, text) for text, _ in cases]
        done = subprocess.run([str(evals.ENGINE), "mark"], input=json.dumps({"way": "label", "items": [{"said": s, "answers": [label], "input": text} for s, (text, label) in zip(said, cases)]}), capture_output=True, text=True, timeout=60)
        return [m["right"] for m in json.loads(done.stdout)["marks"]]
    first = run(PROMPTS["as it is"])
    print(f"The prompt gets {sum(first)} of {len(first)} right.")
    for title, prompt in (("The same prompt once more", PROMPTS["as it is"]), ("The prompt without the word “order”", PROMPTS["with a fault"])):
        new = run(prompt)
        print(f"{title}: {sum(new)} of {len(new)} right. Rattle OS says: {verdict(first, new)}")


if __name__ == "__main__":
    words = [a for a in sys.argv[1:] if not a.startswith("-")]
    if not words:
        made_up()
    elif words[0] == "marks":
        marks("-v" in sys.argv)
    else:
        real(words[0])
