"""Search on something bigger than a test file: the manual pages of the computer that this runs on.

    python3 ci/search_manual.py [QUESTIONS]

Every page of the manual says in one line what it is about. That line becomes the question, and is taken out of the page. The page that it
came from has to be found again among all of them. Three ways are compared on the same passages: the one that is built in, plain word search
(BM25), and a language model of single words (Dirichlet). Nothing is downloaded, and the numbers differ with the computer.
"""

from contextlib import closing
import gzip
import math
from pathlib import Path
import random
import re
import sqlite3
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from apps import search  # noqa: E402

FOLDERS = ["/usr/share/man", "/Library/Developer/CommandLineTools/usr/share/man"]
SECTIONS = "14578"


def plain(place):
    """A manual page as text."""
    said = place.read_bytes()
    if place.suffix == ".gz":
        said = gzip.decompress(said)
    tool = ["mandoc", "-T", "utf8"] if Path("/usr/bin/mandoc").is_file() else ["groff", "-mandoc", "-Tutf8"]
    out = subprocess.run(tool, input=said, capture_output=True, timeout=30).stdout.decode(errors="replace")
    return re.sub(r".\x08|\x1b\[[0-9;]*m", "", out)


def pages():
    """(what it is about, the rest) for each manual page of this computer."""
    found, seen = [], set()
    for folder in FOLDERS:
        for place in sorted(Path(folder).glob(f"man[{SECTIONS}]/*")):
            name = place.name.removesuffix(".gz") if hasattr(str, "removesuffix") else re.sub(r"\.gz$", "", place.name)
            if name in seen or not place.is_file() or place.stat().st_size > 400_000:
                continue
            seen.add(name)
            text = re.sub(r"[ \t]+", " ", plain(place))
            told = re.search(r"\n ?NAME\n(.*?)(?=\n ?[A-Z][A-Z ]{3,}\n)", text, re.S)
            about = re.search(r"\s[–—-]+\s(.+)", " ".join(told[1].split())) if told else None
            rest = text[told.end():] if told else ""
            if about and 3 <= len(about[1].split()) <= 20 and len(rest) > 400:
                found.append((about[1], rest[:200_000]))
    return found


def main(many):
    all_ = pages()
    if len(all_) < 100:
        sys.exit("This computer has no manual pages, or no program that reads them.")
    asked = random.Random(11).sample(range(len(all_)), min(many, len(all_)))
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript("CREATE TABLE pages(document INTEGER, page INTEGER, text TEXT, places TEXT, PRIMARY KEY(document,page));" + search.SCHEMA)
        for i, (_, text) in enumerate(all_, 1):
            db.execute("INSERT INTO pages VALUES(?,1,?,NULL)", (i, text))
            search.index(db, i)
        every = list(range(1, len(all_) + 1))
        print(f"{len(asked)} questions to {len(all_)} manual pages\n\n| | Right page first | Among the first ten | nDCG@10 | Half within |\n| --- | --- | --- | --- | --- |")
        for name, method in (("RattleOS", "current"), ("BM25", "bm25"), ("Dirichlet", "likelihood")):
            first = ten = gain = 0
            times = []
            for i in asked:
                began = time.perf_counter()
                hits = search.search(db, all_[i][0], every, limit=400, method=method)
                times.append(time.perf_counter() - began)
                order = list(dict.fromkeys(h["document"] for h in hits))
                place = order.index(i + 1) if i + 1 in order else len(all_)
                first += place == 0
                ten += place < 10
                gain += 1 / math.log2(place + 2) if place < 10 else 0
            n = len(asked)
            print(f"| {name} | {100 * first / n:.0f}% | {100 * ten / n:.0f}% | {gain / n:.3f} | {1000 * sorted(times)[n // 2]:.0f} ms |", flush=True)


def typos(many=300):
    """One letter wrong in a word that the pages have: does the search find the word that was meant?"""
    some, rng = random.Random(3).sample(pages(), 300), random.Random(8)
    db = sqlite3.connect(":memory:")
    db.executescript("CREATE TABLE pages(document INTEGER, page INTEGER, text TEXT, places TEXT);" + search.SCHEMA)
    for n, (about, rest) in enumerate(some, 1):
        db.execute("INSERT INTO pages VALUES(?,1,?,NULL)", (n, about + ". " + rest[:30_000]))
        search.index(db, n)
    stem = lambda word: list(search._terms(word))[:1]
    words, count, took = sorted({w for about, _ in some for w in re.findall(r"\b[a-z]{5,}\b", about)}), {"right": 0, "another word": 0, "none": 0}, []
    for word in rng.sample(words, min(many, len(words))):
        at, letter = rng.randrange(len(word) - 1), rng.choice("abcdefghijklmnopqrstuvwxyz")
        wrong = rng.choice([word[:at] + word[at + 1:], word[:at] + letter + word[at:], word[:at] + letter + word[at + 1:], word[:at] + word[at + 1] + word[at] + word[at + 2:]])
        if stem(wrong) == stem(word) or db.execute("SELECT 1 FROM passage_places WHERE term=?", (stem(wrong) or [""])).fetchone():
            continue  # That is a word as well.
        began = time.perf_counter()
        got = search.meant(db, wrong, range(1, len(some) + 1))
        took.append(time.perf_counter() - began)
        count["none" if not got else "right" if stem(got[0][1]) == stem(word) else "another word"] += 1
        if "-v" in sys.argv and (not got or stem(got[0][1]) != stem(word)):
            print(f"  {word}, typed {wrong}: {got[0][1] if got else 'none'}")
    print(f"{sum(count.values())} misspelled words: " + ", ".join(f"{k} {n}" for k, n in count.items()) + f", {1000 * sorted(took)[len(took) // 2]:.0f} ms each")


if __name__ == "__main__":
    if "typos" in sys.argv:
        sys.exit(typos())
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 400)
