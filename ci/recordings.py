"""What was agreed in a recording, and are the days right? Where do its subjects begin? How much does a model's summary tell?

    python3 ci/recordings.py             what the engine finds without a model in the recordings of tests/heard.json
    python3 ci/recordings.py MODEL       the same recordings summed up by a model in the usual way: the whole text and one prompt
    python3 ci/recordings.py speak       on a Mac: says the lines of tests/recordings.json aloud, hears them, and writes tests/heard.json

The recordings are made up. Their facts, what was agreed and the days were written down before the first summary was made. Those marked
"building" were used while the rules were written. The others were looked at a few times after that, so they are no fresh test any more.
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
    """The way that most guides show: the whole text, and LangChain's prompt for summaries."""
    given, heard = json.loads(FACTS.read_text()), json.loads(HEARD.read_text())
    from launcher.placement import OLLAMA

    total = [0, 0, 0]
    for one in given:
        text = "\n\n".join(p["text"] for p in heard[one["name"]])
        body = {"model": name, "stream": False, "options": {"temperature": 0, "num_ctx": 8192}, "messages": [{"role": "user", "content": f'Write a concise summary of the following:\n\n"{text}"\n\nCONCISE SUMMARY:'}]}
        began = time.time()
        with urllib.request.urlopen(urllib.request.Request(OLLAMA + "/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"}), timeout=900) as got:
            said = json.load(got)["message"]["content"]
        found = told(one["facts"], [s for s in re.split(r"(?<=[.?!])\s+|\n+", said) if s.strip()])
        known = set(folded(text).split())
        invented = [w for w in folded(said).split() if w[0].isdigit() and w not in known]
        total = [total[0] + len(found), total[1] + len(one["facts"]), total[2] + len(invented)]
        print(f"{one['name']} ({one['for']}): {len(found)} of {len(one['facts'])} facts in {len(said.split())} words, {time.time() - began:.0f} s, numbers that nobody said: {invented}")
        if "-v" in sys.argv:
            print("   " + said.replace("\n", "\n   "))
    print(f"{name}: {total[0]} of {total[1]} facts, {total[2]} invented numbers")


def speak():
    """Each line by its voice, half a second between them, heard by the Mac like a recording of a real meeting."""
    from launcher import recordings
    from launcher.documents import program

    if "--here" in sys.argv:  # Before the programs are built into the download.
        recordings.LISTENER = Path(sys.argv[sys.argv.index("--here") + 1])
    out = {}
    with tempfile.TemporaryDirectory() as folder:
        for one in json.loads(FACTS.read_text()):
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
            parts, _, seconds, _ = recordings.heard(place, program, "en-US", one["names"])
            out[one["name"]] = [{"text": text, "places": places} for text, places in parts]
            print(f"{one['name']}: {seconds:.0f} s heard in {time.time() - began:.1f} s")
    HEARD.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")).replace('{"text"', '\n{"text"') + "\n")


if __name__ == "__main__":
    asked = [a for a in sys.argv[1:] if a != "-v"][:1]
    speak() if asked == ["speak"] else model(asked[0]) if asked else judge()
