"""What is in people's heads. In every company one or two people know how things really work, and everybody goes and asks them.

Every talk leaves something here, on this computer: what somebody asked, whether Mello knew it, and what they told it. A question that it can't
answer goes to somebody who knows, after a yes. Their answer is kept in their own words, with their name and the day, and from then on nobody has to
ask them again. Whoever says something decides who may hear it. What somebody says who isn't known for knowing is only for them, until one who knows
has confirmed it: otherwise a wrong account number said to Mello once would be told to everybody as a fact.
"""

from contextlib import closing
from datetime import date, timedelta
import re
import sqlite3
import time

from apps import facts

SCHEMA = """CREATE TABLE IF NOT EXISTS said(id INTEGER PRIMARY KEY, at REAL NOT NULL, who TEXT NOT NULL, text TEXT NOT NULL, known INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS open(id INTEGER PRIMARY KEY, at REAL NOT NULL, who TEXT NOT NULL, name TEXT NOT NULL, text TEXT NOT NULL, claim INTEGER NOT NULL, fact INTEGER);
CREATE TABLE IF NOT EXISTS facts(id INTEGER PRIMARY KEY, day TEXT NOT NULL, who TEXT NOT NULL, name TEXT NOT NULL, text TEXT NOT NULL, hears TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS knows(name TEXT PRIMARY KEY COLLATE NOCASE);"""
ALL, YEAR, MOST = "*", 366, 2000  # Who hears it, for how many days a question is kept, and how many facts are looked through.
MINE = re.compile(r"(?i)^what (?:do|did) (?:you|i) (?:remember|know|keep|told? you|tell you)(?: (?:of|about|from) me)?\??$")
FORGET = re.compile(r"(?i)^(?:please )?forget (?:what i (?:told|said to) you|everything i (?:told|said)(?: to)?(?: you)?|me)[.!]?$")
GAPS = re.compile(r"(?i)^what (?:don(?:’|')?t you know(?: yet)?|can(?:’|')?t you answer(?: yet)?|couldn(?:’|')?t you answer|do people ask(?: you)?(?: that you don(?:’|')?t know)?)\??$")
KNOWER = re.compile(r"(?i)^(?:ask |everybody asks |everyone asks )(?P<a>[^\W\d_][\w'’. -]{1,60}?)(?: when (?:you|we|they)(?:(?:’|')re| are) stuck| (?:about|for) (?:everything|anything))?[.!]?$|^(?P<b>[^\W\d_][\w'’. -]{1,60}?) (?:knows (?:everything|it all|best)|is who everybody asks)[.!]?$")


class Heads:
    def __init__(self, home):
        self.file = home / "heads.sqlite"

    def open(self):
        new = not self.file.exists()
        db = sqlite3.connect(self.file, timeout=10, isolation_level=None)
        if new:
            self.file.chmod(0o600)
        db.executescript(SCHEMA)
        db.row_factory = sqlite3.Row
        return closing(db)

    def note(self, who, text, known):
        """One thing that somebody asked, and whether it was known. After a year it goes."""
        with self.open() as db:
            db.execute("INSERT INTO said(at, who, text, known) VALUES (?,?,?,?)", (time.time(), who, text[:1000], bool(known)))
            db.execute("DELETE FROM said WHERE at < ?", (time.time() - YEAR * 86400,))

    def often(self, who):
        """What this person asked again and again in the last month."""
        with self.open() as db:
            return [r["text"] for r in db.execute("SELECT text, count(*) n FROM said WHERE who=? AND known AND at>? GROUP BY lower(text) HAVING n>2 ORDER BY n DESC LIMIT 2", (who, time.time() - 30 * 86400))]

    # Who knows

    def knower(self, name):
        with self.open() as db:
            db.execute("INSERT OR IGNORE INTO knows VALUES (?)", (" ".join(str(name).split())[:80],))

    def knowers(self):
        with self.open() as db:
            return [r["name"] for r in db.execute("SELECT name FROM knows ORDER BY rowid")]

    # What was said

    def keep(self, who, name, text, hears):
        with self.open() as db:
            return db.execute("INSERT INTO facts(day, who, name, text, hears) VALUES (?,?,?,?,?)", (date.today().isoformat(), who, name, text.strip().rstrip(".")[:2000], hears)).lastrowid

    def found(self, who, question, least):
        """What somebody said about this that this person may hear, if it is as close as `least`."""
        with self.open() as db:
            held = [dict(r) for r in db.execute("SELECT f.*, (SELECT text FROM open WHERE fact=f.id AND NOT claim LIMIT 1) asked FROM facts f WHERE hears IN (?,?) OR who=? ORDER BY id DESC LIMIT ?", (ALL, who, who, MOST))]
        if not held:
            return None
        near = facts.engine(do="near", question=question, today=date.today().isoformat(), names=[], alike=[], facts=[{"id": f["id"], "text": f"{f['asked'] or ''} {f['text']}".strip(), "day": f["day"], "until": None, "stays": 1} for f in held])["facts"]
        return next((f for f in held if near and near[0]["share"] >= least and f["id"] == near[0]["id"]), None)

    def ask(self, who, name, text, claim=False):
        """A question, or a claim to confirm, for those who know."""
        with self.open() as db:
            db.execute("INSERT INTO open(at, who, name, text, claim) VALUES (?,?,?,?,?)", (time.time(), who, name, text[:1000], claim))

    def waits(self):
        with self.open() as db:
            return [dict(r) for r in db.execute("SELECT * FROM open WHERE fact IS NULL ORDER BY id LIMIT 20")]

    def close(self, ident, fact):
        with self.open() as db:
            db.execute("UPDATE open SET fact=? WHERE id=?", (fact, ident))

    def came(self, who):
        """Answers that came for this person in the last two days."""
        with self.open() as db:
            return [dict(r) for r in db.execute("SELECT o.text asked, f.text, f.name FROM open o JOIN facts f ON f.id=o.fact WHERE o.who=? AND f.day>=? AND NOT o.claim", (who, (date.today() - timedelta(days=2)).isoformat()))]

    def hears(self, fact, who):
        with self.open() as db:
            db.execute("UPDATE facts SET hears=? WHERE id=?", (who, fact))

    def mine(self, who):
        with self.open() as db:
            return [dict(r) for r in db.execute("SELECT text, hears FROM facts WHERE who=? ORDER BY id DESC LIMIT 8", (who,))], db.execute("SELECT count(*) FROM said WHERE who=?", (who,)).fetchone()[0]

    def forget(self, who):
        """What somebody said for themselves, and all that they asked. What everybody may know stays, since others rely on it."""
        with self.open() as db:
            gone = db.execute("DELETE FROM facts WHERE who=? AND hears<>?", (who, ALL)).rowcount + db.execute("DELETE FROM said WHERE who=?", (who,)).rowcount
            db.execute("DELETE FROM open WHERE who=? AND fact IS NULL", (who,))
            return gone

    def gaps(self):
        """What people asked in the last three months and nobody has answered yet, the most frequent first."""
        with self.open() as db:
            return [(r["text"], r["n"]) for r in db.execute("SELECT max(text) text, count(*) n FROM said WHERE NOT known AND at>? GROUP BY lower(text) ORDER BY n DESC, max(id) DESC LIMIT 8", (time.time() - timedelta(days=92).total_seconds(),))]

    # The talk

    def before(self, person, text, talk):
        """What has to do with this memory itself, or None. `talk` holds what was left open with this person."""
        ident, name, now = person["id"], person["name"], talk.heads
        base = {"rows": [], "how": "", "asks": []}
        said = text.strip().rstrip(".!").casefold()
        if now and now[0] == "answer" and not said.startswith("answer "):
            talk.heads = None
            if said in ("later", "i don’t know", "i don't know", "no idea", "not now"):
                return {**base, "say": "Alright, it can wait."}
            q = now[1]
            fact = self.keep(ident, name, text, q["who"])
            self.close(q["id"], fact)
            talk.heads = "hears", fact, q["who"]
            return {**base, "say": f"Thank you. I’ll tell {q['name'].split()[0]}.", "more": "May everybody here know it, so that nobody has to ask you again?", "asks": ["Everybody may know it", f"Only {q['name'].split()[0]}"]}
        if now and now[0] == "hears" and (said == "everybody may know it" or said.startswith("only ")):
            talk.heads = None
            everybody, sure = said.startswith("everybody"), name.casefold() in map(str.casefold, self.knowers())
            if everybody and sure:
                self.hears(now[1], ALL)
                return {**base, "say": "Good. I’ll say it with your name and today’s date."}
            if everybody and now[3:]:
                self.ask(ident, name, now[3], True)
                return {**base, "say": f"I’ll ask {self.knowers()[0].split()[0]} to confirm it first." if self.knowers() else "I keep it for you until somebody who knows confirms it.", "more": "Until then only you hear it from me."}
            return {**base, "say": "It stays between us." if now[2] == ident else "Then only they hear it."}
        if now and now[0] == "gap" and said.startswith("ask "):
            talk.heads = None
            self.ask(ident, name, now[1])
            return {**base, "say": f"I’ve asked {self.knowers()[0].split()[0]}.", "more": "You find the answer here when you come back, and I remember it for the next time."}
        if m := re.match(r"(?i)answer .{1,80}?: (.+)$", text):
            if name.casefold() in map(str.casefold, self.knowers()) and (q := next((q for q in self.waits() if q["text"] == m[1]), None)):
                if q["claim"]:
                    talk.heads = "claim", q
                    return {**base, "say": f"{q['name'].split()[0]} says: {q['text']}.", "more": "Is that right, and may everybody rely on it?", "asks": ["Yes, that’s right", "No, it isn’t"]}
                talk.heads = "answer", q
                return {**base, "say": q["text"], "more": "Tell me as you would tell them. I keep your words."}
        if now and now[0] == "claim" and said.startswith(("yes", "no")):
            talk.heads, q = None, now[1]
            fact = self.keep(ident, name, q["text"], ALL if said.startswith("yes") else ident)
            self.close(q["id"], fact)
            return {**base, "say": "Good. From now on everybody hears it from me, with your name." if said.startswith("yes") else "Then nobody hears it from me."}
        if MINE.match(text):
            told, asked = self.mine(ident)
            return {**base, "say": f"You told me {len(told)} {'thing' if len(told) == 1 else 'things'}, and I keep {asked} of your questions." if told or asked else "Nothing yet.", "more": "All of it stays on this computer. Say “Forget what I told you”, and it is gone.",
                    "rows": [[f["text"], "everybody may know" if f["hears"] == ALL else "only you" if f["hears"] == ident else "one colleague"] for f in told]}
        if FORGET.match(text):
            gone = self.forget(ident)
            return {**base, "say": f"Done. {gone} {'entry is' if gone == 1 else 'entries are'} gone.", "more": "What everybody may know stays, since others rely on it."}
        talk.heads = None
        return None

    def said(self, person, text, least=.8):
        """What a colleague said about it, with their name. It goes before what books say, but only if it speaks of the same."""
        f = self.found(person["id"], text, least)
        return f and {"say": f"{f['text']}.", "more": "", "rows": [], "asks": [], "how": f"{'You' if f['who'] == person['id'] else f['name']} said so on {date.fromisoformat(f['day']).strftime('%B %-d, %Y')}."}

    def after(self, person, text, talk, shut=False):
        """Where nothing else knew: what somebody said about it, a fact to keep, or somebody to ask. What is `shut` to this person isn't passed on."""
        ident, name, base = person["id"], person["name"], {"rows": [], "how": "", "asks": []}
        if a := self.said(person, text, .5):
            return a
        read = facts.read(text) if len(text) <= facts.LONG else {"way": ""}
        if read["way"] in ("keep", "maybe") and len(read["text"].split()) > 2:
            fact = self.keep(ident, name, read["text"], ident)
            talk.heads = "hears", fact, ident, read["text"]
            return {**base, "say": "I’ll remember that.", "more": "Is it only for you, or may everybody here know it?", "asks": ["Everybody may know it", "Only me"]}
        others = [k for k in self.knowers() if k.casefold() != name.casefold()]
        if others and not shut and re.search(r"\?$|(?i:^(?:who|what|where|when|why|how|which|do|does|is|are|can|may)\b)", text):
            talk.heads = "gap", text
            return {**base, "say": "I don’t know that yet.", "more": f"{others[0]} may know. Shall I ask? They would see your question and your name.", "asks": [f"Ask {others[0].split()[0]}"], "gap": True}
        return None

    def things(self, person):
        """What waits for this person here: answers that came for them, and questions that only they can answer."""
        out = [{"text": f"{r['name'].split()[0]} answered you", "topic": "answer", "say": f"{r['text']}.", "more": f"You asked: {r['asked']}"} for r in self.came(person["id"])]
        if person["name"].casefold() in map(str.casefold, self.knowers()):
            out += [{"text": f"{q['name'].split()[0]} {'says something to confirm' if q['claim'] else 'asks you something'}", "topic": "asked", "say": q["text"], "more": "Only you may know this.",
                     "offer": {"label": "Answer it", "text": f"Answer {q['name'].split()[0]}: {q['text']}"}} for q in self.waits()[:3]]
        return [{**t, "need": 14 - n, "soon": True} for n, t in enumerate(out)]

    def owner(self, text):
        """What the owner says about who knows, and asks about what isn't known."""
        line, base = " ".join(str(text).split()), {"id": "heads", "drawer": None, "rows": [], "how": "", "asks": []}
        if GAPS.match(line):
            gaps = self.gaps()
            return {**base, "say": f"{len(gaps)} {'question that somebody asked is' if len(gaps) == 1 else 'questions that people asked are'} still open." if gaps else "Nobody has asked me anything that I couldn’t answer.",
                    "more": "Tell me who knows, such as “Sam knows everything”, and I’ll ask them." if gaps and not self.knowers() else "", "rows": [[t, f"asked {n} {'time' if n == 1 else 'times'}"] for t, n in gaps]}
        if (m := KNOWER.match(line)) and (name := m["a"] or m["b"]).casefold() not in ("me", "i", "you", "it", "everybody", "everyone", "nobody", "he", "she", "they", "who", "mello", "mellobell"):
            self.knower(name)
            return {**base, "say": f"Good. What I don’t know, I ask {name}.", "more": f"Only after whoever asked has said yes, and {name.split()[0]} decides who may hear the answer.", "asks": [f"Let {name} in"]}
        return None
