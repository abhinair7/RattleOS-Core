"""Does the assistant's memory hold? Four months of remarks are told one after the other, then questions are asked weeks later.

    python3 ci/memory.py                    what is found, without a model
    python3 ci/memory.py qwen2.5:7b         and the answers of a model: with what Rattle OS gives it, with the four remarks that a search finds, and
                                            with every remark in its prompt
    python3 ci/memory.py building -v        only one set, with every miss

tests/told.json holds made-up sets. Others wrote them without seeing this program. A third of the questions can't be answered: it was
forgotten, its time has passed, or it was never told. There, the right answer is to say so. When a new remark may replace an older one,
Rattle OS asks. Here a person answers who knows it: yes to the right one, no to any other.
"""

import json
import math
from pathlib import Path
import re
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from apps.facts import alike  # noqa: E402
from apps.figures import ENGINE  # noqa: E402
from launcher.memory import listed  # noqa: E402
import subprocess  # noqa: E402
import urllib.request  # noqa: E402

HELD = json.loads((Path(__file__).resolve().parent.parent / "tests/told.json").read_text())


def ask(**given):
    done = subprocess.run([str(ENGINE), "facts"], input=json.dumps(given), capture_output=True, text=True, timeout=20)
    said = json.loads(done.stdout or "{}")
    if "error" in said or done.returncode:
        raise SystemExit(said.get("error") or done.stderr)
    return said


def pairs(held):
    """Which remark takes the place of which, as the questions tell."""
    out = {}
    for q in held["questions"]:
        for old in q["old"]:
            for new in q["facts"]:
                if new > old:
                    out.setdefault(new, set()).add(old)
    return out


def names(held):
    return [[kind[:-1], n] for kind, all_ in held["records"].items() for n in all_]


def replay(held, loud=False):
    """The memory after all that was told, and how it got there."""
    facts, taken, gold = [], {}, pairs(held)
    seen = {"found": 0, "first": 0, "of": 0, "asked": 0, "forgot": 0, "forgets": 0}
    for t in held["told"]:
        read = ask(do="read", text=t["say"], today=t["day"])
        if read["way"] == "forget":
            seen["forgets"] += 1
            near = ask(do="near", question=read["text"], today=t["day"], facts=facts, names=names(held), alike=alike(read["text"], [f["text"] for f in facts]))["facts"]
            if loud:
                print("  forget", t["n"], t["say"], "->", [f["text"] for n in near[:1] for f in facts if f["id"] == n["id"]])
            if near:
                seen["forgot"] += 1
                gone = near[0]["id"]
                facts = [f for f in facts if f["id"] != gone]
                taken[gone] = "forgotten"
            continue
        said = ask(do="clash", text=read["text"], facts=[f for f in facts if not (f["until"] and f["until"] < t["day"])])
        clash = [f["id"] for f in said["facts"]]
        right = gold.get(t["n"], set()) & {f["id"] for f in facts}
        seen["of"] += len(right)
        seen["found"] += len(right & set(clash))
        seen["first"] += said["likely"] in right
        seen["asked"] += said["likely"] is not None and said["likely"] not in right
        if loud and (said["likely"] or right):
            print("  " + ("ok   " if said["likely"] in right else "there" if right & set(clash) else "MISS " if right else "extra"), t["n"], t["say"], "->", [(c["share"], c["id"], f["text"]) for c in said["facts"] for f in facts if f["id"] == c["id"]], "wanted", sorted(right))
        for old in right & set(clash):
            facts = [f for f in facts if f["id"] != old]
            taken[old] = "replaced"
        facts.append({"id": t["n"], "text": read["text"], "day": t["day"], "until": read["until"]})
    return facts, seen


def usual(held, question):
    """The usual memory without a model: every remark is kept, and the four that share the most telling words come back (BM25)."""
    words = lambda text: [re.sub(r"(ies|es|s|ing|ed)$", "", w) for w in re.findall(r"[a-z0-9$%.]+", text.lower()) if w not in STOP]  # noqa: E731
    texts = {t["n"]: words(t["say"]) for t in held["told"]}
    mean, out = sum(map(len, texts.values())) / len(texts), []
    for n, w in texts.items():
        score = 0
        for q in set(words(question)):
            have = sum(q in x for x in texts.values())
            score += math.log(1 + (len(texts) - have + .5) / (have + .5)) * w.count(q) * 2.2 / (w.count(q) + 1.2 * (.25 + .75 * len(w) / mean))
        if score:
            out.append((-score, n))
    return [n for _, n in sorted(out)[:4]]


STOP = set("a an the and or for on of in at to is are was were be do does did has have had what who whom which when where why how it its we our us you your i my me they them their he she his her that this these those with from by as so not no can should will would about there here any some all each if than then get got".split())


def main(words):
    loud, sets = "-v" in words, [w for w in words if w in {s["set"] for s in HELD["sets"]}]
    model = next((w for w in words if ":" in w), None)
    for held in HELD["sets"]:
        if sets and held["set"] not in sets:
            continue
        began = time.time()
        facts, seen = replay(held, loud)
        told = time.time() - began
        at = {f["id"]: f for f in facts}
        texts = {t["n"]: t["say"] for t in held["told"]}
        count = {way: {"first": 0, "there": 0, "stale": 0, "quiet": 0} for way in ("RattleOS", "The usual way")}
        known = sum(bool(q["facts"]) for q in held["questions"])
        for q in held["questions"]:
            near = ask(do="near", question=q["ask"], today=held["today"], facts=facts, names=names(held), alike=alike(q["ask"], [f["text"] for f in facts]))
            mine = [f["id"] for f in near["facts"] if not f["past"]]
            for way, got in (("RattleOS", mine), ("The usual way", usual(held, q["ask"]))):
                c = count[way]
                if q["facts"]:
                    c["first"] += got[:1] == q["facts"][:1] or bool(got) and got[0] in q["facts"]
                    c["there"] += set(q["facts"]) <= set(got)
                    c["stale"] += bool(set(q["old"]) & set(got))
                else:
                    c["quiet"] += not got
                    c["stale"] += bool(set(q["old"]) & set(got))
            if loud:
                fine = (mine[:1] and mine[0] in q["facts"]) if q["facts"] else not mine
                if not fine:
                    print("  " + ("MISS " if q["facts"] else "EXTRA"), q["ask"], "wanted", [texts[n] for n in q["facts"]], "got", [(f["share"], f["past"], at[f["id"]]["text"]) for f in near["facts"]], near["unknown"])
        print(f"{held['name']} ({held['set']}): {seen['forgot']} of {seen['forgets']} requests to forget found something. A remark that replaces an older one was named by itself {seen['first']} of {seen['of']} times and stood among the three shown {seen['found']} times. {seen['asked']} other remarks were named without need. {told / len(held['told']) * 1000:.0f} ms each")
        for way, c in count.items():
            print(f"  {way}: the right remark first for {c['first']} of {known}, among those shown for {c['there']}. Silent on {c['quiet']} of {len(held['questions']) - known} that can't be answered. Shows something outdated or forgotten {c['stale']} times")
        if model:
            answers(held, facts, model, loud)


TASK = "Answer in one short sentence, only from what is written here. If it isn't there, say: I don't know."
UNSURE = re.compile(r"(?:don['’]?t|do not|doesn['’]?t|does not|can(?:no|['’])t) (?:know|say|have|mention|specify|tell|find|determine)|not (?:mentioned|specified|known|clear|listed|stated|provided|given|there|available)|isn['’]?t (?:mentioned|there|specified)|no (?:information|record|mention|note|details?)\\b|unknown", re.I)


def said(model, system, question):
    """One answer. The question comes last, so that a model which has read the rest before doesn't read it again."""
    body = {"model": model, "stream": False, "options": {"temperature": 0, "num_predict": 80, "num_ctx": 8192}, "messages": [{"role": "system", "content": system}, {"role": "user", "content": question}]}
    with urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:11434/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"}), timeout=300) as r:
        return json.loads(r.read())["message"]["content"].strip()


def answers(held, facts, model, loud):
    """The same model and the same words each time. Only what it is told differs."""
    texts = {t["n"]: t for t in held["told"]}
    remarks = lambda ns: "What people said, the oldest first:\n" + "\n".join(f"- {texts[n]['day']}: {texts[n]['say']}" for n in sorted(ns))  # noqa: E731
    at = {f["id"]: f for f in facts}

    def ours(q):
        near = ask(do="near", question=q["ask"], today=held["today"], facts=facts, names=names(held), many=12, alike=alike(q["ask"], [f["text"] for f in facts]))["facts"]
        return listed([at[f["id"]] for f in near if not f["past"]])
    for way, told in (("RattleOS", ours), ("Four remarks that a search finds", lambda q: remarks(usual(held, q["ask"]))), ("Every remark", lambda q: remarks(texts))):
        good, quiet, wrong, began = 0, 0, 0, time.time()
        for q in held["questions"]:
            text = said(model, f"{TASK} Today is {held['today']}.\n\n{told(q)}", q["ask"])
            unsure = bool(UNSURE.search(text))
            ok = unsure if not q["facts"] else not unsure and all(re.search(rf"(?<!\\w)(?:{e})", text, re.I) for e in q["expect"])
            good, quiet, wrong = good + (ok and bool(q["facts"])), quiet + (ok and not q["facts"]), wrong + (not ok and not unsure)
            if loud:
                print("  " + ("ok   " if ok else "no   " if unsure else "WRONG"), q["ask"], "->", text[:200].replace("\n", " "), "" if ok else f"wanted {q['expect'] or 'that it does not know'}", flush=True)
        known = sum(bool(q["facts"]) for q in held["questions"])
        print(f"  {model}, told by {way}: {good} of {known} answered right, {quiet} of {len(held['questions']) - known} unanswerable ones refused, {wrong} wrong answers, {(time.time() - began) / len(held['questions']):.1f} s each", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
