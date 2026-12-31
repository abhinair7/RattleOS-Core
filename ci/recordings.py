"""What was agreed in a recording, and are the days right? Where do its subjects begin? How much does a model's summary tell?

    python3 ci/recordings.py             what the engine finds without a model in the recordings of tests/heard.json
    python3 ci/recordings.py MODEL       the same recordings summed up by a model in two ways: the usual one, which is the whole text and
                                         LangChain's prompt, and Rattle OS's, which holds each point against the text (-v shows them)
    python3 ci/recordings.py check       how many true sentences the check lets through, and how many falsified ones it stops (-v names the misses)
    python3 ci/recordings.py speak       on a Mac: says the lines of tests/recordings.json that nobody heard yet, hears them, and writes tests/heard.json

The recordings are made up. Their facts, what was agreed and the days were written down before the first summary was made. Those marked
"building" and "testing" were used while the rules were written. Those marked "fresh" were written after that, and measured once.
A fact counts when all its words stand in one sentence of the summary, or in two that follow each other.
"""

import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
import wave

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

SMALL = {n: i for i, n in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())}
SMALL.update({n: 10 * i for i, n in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)})
FACTS, HEARD = HERE / "tests/recordings.json", HERE / "tests/heard.json"


def folded(text):
    """Small letters, figures for numbers, and no endings, so that "Two hundred bars" and "200 bar" are the same."""
    text = re.sub(r"(?<=\d),(?=\d{3})", "", text.lower().replace("%", " percent ").replace("$", " "))
    text = re.sub(r"\b(\d+(?:\.\d+)?) (million|thousand)\b", lambda m: f"{float(m[1]) * {'million': 1e6, 'thousand': 1e3}[m[2]]:g}", text)
    out, now = [], None
    for word in re.findall(r"\d+(?:\.\d+)?(?:st|nd|rd|th)?|[^\W\d_]+", text) + [""]:
        if word in SMALL or word == "hundred" and now is not None:
            now = now * 100 if word == "hundred" else (now or 0) + SMALL[word] if now is None or now % 10 == 0 and now % 100 + SMALL[word] < 100 and now else SMALL[word] if now is None else now * 10 + SMALL[word]
            continue
        if now is not None:
            out.append(str(now))
            now = None
        if word:
            out.append(re.sub(r"(?<=\d)(st|nd|rd|th)$", "", word) if word[0].isdigit() else word if len(word) < 4 else re.sub(r"(ies|y)$", "i", word) if re.search(r"(ies|y)$", word) else re.sub(r"(?<!s)s$|(?<=[^aeiou])ed$", "", word))
    return " " + " ".join(out) + " "


def told(facts, sentences):
    """The facts that these sentences tell."""
    pairs = [folded(a) + folded(b) for a, b in zip(sentences, sentences[1:])] or [folded(" ".join(sentences))]
    return [fact for fact in facts if any(all(folded(word) in pair for word in fact) for pair in pairs)]


def engine(asked):
    from launcher.bases import ask

    return ask("-", {"do": "gist", **asked})


def sentences(parts):
    return [s for part in parts for s in re.split(r"(?<=[.?!])\s+", part["text"]) if s.strip()]


def size(texts):
    return sum(len(t.split()) for t in texts)


def judge():
    """Subjects and what was agreed, both found without a model."""
    given, heard = json.loads(FACTS.read_text()), json.loads(HEARD.read_text())
    totals = {}
    for one in given:
        began = time.time()
        got = engine({"parts": heard[one["name"]], "day": one["day"]})
        took = time.time() - began
        open_, extra, right = [list(a) for a in one["agreed"]], [], 0
        for todo in got["todo"]:
            text = folded(f"{todo.get('before') or ''} {todo['who'] or ''} {todo['text']}")
            hit = next((a for a in open_ if folded(a[0]) in text), None)
            if hit:
                open_.remove(hit)
                right += hit[1] is None or (todo["day"] or "").startswith(hit[1])
            else:
                extra.append(todo["text"])
        titles = [c["title"] for c in got["chapters"]]
        named = sum(any(folded(c) in folded(t) for t in titles) for c in one["chapters"])
        print(f"{one['name']} ({one['for']}), {size(sentences(heard[one['name']]))} words, {took * 1000:.0f} ms")
        print(f"   agreed: {len(one['agreed']) - len(open_)} of {len(one['agreed'])} found, {right} with the right day, {len(extra)} more. Missing: {[a[0] for a in open_]}")
        print(f"   subjects: {named} of {len(one['chapters'])}: {' | '.join(titles)}")
        if "-v" in sys.argv:
            for t in got["todo"]:
                print("     ", t["day"], t["who"], "|", t["text"], "|", t.get("before") or "")
        mark = totals.setdefault(one["for"], {})
        for name, n in {"agreed": len(one["agreed"]), "found": len(one["agreed"]) - len(open_), "right day": right, "more": len(extra), "subjects": len(one["chapters"]), "named": named}.items():
            mark[name] = mark.get(name, 0) + n
    for kind, mark in totals.items():
        print(f"{kind}: " + ", ".join(f"{name} {n:g}" for name, n in mark.items()))


def model(name):
    """The same model in the usual way, and in ours. Which numbers nobody said is told of both."""
    from launcher.placement import OLLAMA
    from launcher.summary import write

    given, heard, spent = json.loads(FACTS.read_text()), json.loads(HEARD.read_text()), [0.0]

    def ask(request):
        body = {**request, "model": name, "stream": False}
        body.pop("think", None)
        began = time.time()
        with urllib.request.urlopen(urllib.request.Request(OLLAMA + "/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"}), timeout=900) as got:
            said = json.load(got)["message"]["content"]
        spent[0] = time.time() - began
        return said

    totals = {}
    for one in given:
        if only and one["for"] != only:
            continue
        parts = heard[one["name"]]
        text = "\n\n".join(p["text"] for p in parts)
        known = set(folded(text).split())
        usual = ask({"options": {"temperature": 0, "num_ctx": 8192}, "messages": [{"role": "user", "content": f'Write a concise summary of the following:\n\n"{text}"\n\nCONCISE SUMMARY:'}]})
        ways = [("usual", [s for s in re.split(r"(?<=[.?!])\s+|\n+", usual) if s.strip()], 0, spent[0])]
        points, stopped = write(ask, one["name"], one["day"], parts)
        ways.append(("RattleOS", [p["text"] for p in points], stopped, spent[0]))
        for way, said, stopped, took in ways:
            found = told(one["facts"], said)
            invented = [w for w in folded(" ".join(said)).split() if w[0].isdigit() and w not in known]
            mark = totals.setdefault((one["for"], way), [0] * 6)
            for i, v in enumerate((len(found), len(one["facts"]), size(said), len(invented), stopped, took)):
                mark[i] += v
            print(f"{one['name']} ({one['for']}), {way}: {len(found)} of {len(one['facts'])} facts in {size(said)} words, {took:.0f} s, numbers that nobody said: {invented}, stopped {stopped}")
            if "-v" in sys.argv:
                print("\n".join("      " + s for s in said))
            sys.stdout.flush()
    for (kind, way), mark in totals.items():
        print("{}, {}, {}: {} of {} facts in {} words, {} numbers that nobody said, {} points stopped, {:.0f} s".format(name, kind, way, *mark))


def speak():
    """Each line by its voice, half a second between them, heard by the Mac like a recording of a real meeting."""
    from launcher import recordings
    from launcher.documents import program

    if "--here" in sys.argv:  # Before the programs are built into the download.
        recordings.LISTENER = Path(sys.argv[sys.argv.index("--here") + 1])
    out = json.loads(HEARD.read_text()) if HEARD.is_file() else {}
    with tempfile.TemporaryDirectory() as folder:
        for one in json.loads(FACTS.read_text()):
            if one["name"] in out:
                continue
            pieces = []
            for i, (voice, line) in enumerate(one["lines"]):
                file = Path(folder) / f"{i}.wav"
                subprocess.run(["say", "-v", voice, "-o", str(file), "--data-format=LEI16@22050", line], check=True)
                with wave.open(str(file)) as sound:
                    pieces.append(sound.readframes(sound.getnframes()))
            place = Path(folder) / "all.wav"
            with wave.open(str(place), "wb") as sound:
                sound.setparams((1, 2, 22050, 0, "NONE", ""))
                sound.writeframes((b"\0\0" * 11025).join(pieces))
            began = time.time()
            parts, _, facts, _ = recordings.heard(place, program, "en-US", one["names"])
            out[one["name"]] = [{"text": text, "places": places} for text, places in parts]
            print(f"{one['name']}: {facts['seconds']:.0f} s heard in {time.time() - began:.1f} s")
    HEARD.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")).replace('{"text"', '\n{"text"') + "\n")


def check():
    """Does the check let true sentences through, and stop falsified ones? Half of the recordings weren't seen while it was built."""
    from launcher.bases import ask

    heard, days, halves = json.loads(HEARD.read_text()), {r["name"]: r["day"] for r in json.loads(FACTS.read_text())}, {}
    for name, one in json.loads((HERE / "tests/held.json").read_text()).items():
        stopped = lambda text: any(s["missing"] for s in ask("-", {"do": "rests", "parts": heard[name], "said": text, "day": days[name]})["said"])
        half = halves.setdefault(one["half"], {"true": [0, 0]})
        for kind, text in [("true", t) for t in one["true"]] + one["false"]:
            count = half.setdefault(kind, [0, 0])
            count[1] += 1
            fell = stopped(text)
            count[0] += fell != (kind == "true")
            if "-v" in sys.argv and fell == (kind == "true"):
                print(f"  {kind}, {'stopped' if fell else 'let through'}: {text}")
    for half, kinds in halves.items():
        false = [c for k, c in kinds.items() if k != "true"]
        print(f"{half}: true sentences let through {kinds['true'][0]} of {kinds['true'][1]}, falsified ones stopped {sum(c[0] for c in false)} of {sum(c[1] for c in false)}")
        print("   " + ", ".join(f"{k} {a} of {b}" for k, (a, b) in kinds.items() if k != "true"))


if __name__ == "__main__":
    asked = [a for a in sys.argv[1:] if a != "-v"]
    only = asked[1] if len(asked) > 1 else ""  # "fresh", for instance.
    speak() if asked[:1] == ["speak"] else check() if asked[:1] == ["check"] else model(asked[0]) if asked else judge()
