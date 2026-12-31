"""Questions to a person's own tables. Rattle OS answers what it can read by itself. For the rest, a model on this computer writes the
question down as SQL, and never touches the data.

The model gets the names of the tables and columns, what leads where, and the values of columns that have only a few. What it writes isn't
run as it stands: engine/src/query.rs reads it, holds every piece against the tables and the question, and writes the query that runs.
What is wrong goes back to the model, with the reason. A person sees the query, what it says in plain words, and can change it.
`python3 ci/tables.py` compares this with a model whose SQL is simply run, and docs/TABLES.md says what came out.
"""

from contextlib import suppress
from itertools import zip_longest
import re
import time

from . import watch

TRIES = 4
TASK = """These are a company's tables, in SQLite:

{schema}

Write one SELECT that answers the question of a person who works there.
Use only these tables and columns. Join tables only by the foreign keys.
Return what was asked for and nothing else: the name of a thing instead of its number, and for "for each" its name and the figure.
Add a condition only if the question asks for it.
If no column holds what is asked for, write CANNOT ANSWER: and what is missing.
Return only the SQL."""


def read(ask, look, question, now=None):
    """The answer to a question by a query that a model wrote, or what the tables don't have. engine/src/query.rs reads the query and holds
    it against the tables and the question. What is wrong with it goes back to the model, in words."""
    at = {"at": now} if now else {}
    sheet = look({"do": "sheet", "question": question, **at})
    day = time.strptime(now[:10], "%Y-%m-%d") if now else time.localtime()
    known = [f"“{h['value']}” is a value of {h['at']}." for h in sheet["hints"]]
    known += [*sheet["spans"], *sheet["senses"]]
    talk = [{"role": "system", "content": TASK.format(schema=sheet["schema"])}, {"role": "user", "content": f"Today is {time.strftime('%A, %Y-%m-%d', day)}.\n" + "\n".join(known) + f"\n\nQuestion: {question}"}]
    before, best, wrong, text = set(), None, "", ""
    for turn in range(TRIES):
        said = ask({"think": False, "options": {"temperature": 0.2 * max(0, turn - 1), "seed": 7, "num_ctx": 8192, "num_predict": 400}, "messages": talk})
        said = re.sub(r"<think>.*?</think>", "", said, flags=re.S).strip()
        if (gone := re.search(r"cannot answer:?\s*(.*)", said, re.I)) and not re.search(r"\bselect\b", said, re.I):
            return best or {"missing": gone[1].strip()[:200], "sql": ""}
        block = re.search(r"```(?:\w*)\s*(.*?)```", said, re.S)
        text = (block[1] if block else said).strip()
        try:
            # What the question doesn't say in these words is taken once the model insists. A day, a number or a name that nobody said never is.
            answer = look({"do": "query", "sql": text, "question": question, "strict": text not in before and turn + 1 < TRIES, **at})
            if best is None or len(answer["left"]) < len(best["answer"]["left"]):
                best = {"answer": answer, "sql": answer["asked"]}
            unknown = set(look({"do": "near", "question": " ".join(answer["left"]), **at})["unknown"]) if answer["left"] else set()
            unsaid = [w for w in answer["left"] if w not in unknown]
            if not unsaid or text in before or turn > 1:
                return best
            wrong = f"It leaves out {' and '.join(f'“{w}”' for w in unsaid)}. If the question needs that, add it. If not, write the same query again."
        except ValueError as error:
            wrong = str(error)
        before.add(text)
        talk = [*talk[:2], {"role": "assistant", "content": text}, {"role": "user", "content": f"That query isn't right yet. {wrong} Return only the SQL."}]
    if best:
        return best
    error = ValueError(f"The model couldn't write a query that fits these tables. {wrong}")
    error.sql = text
    raise error


class Asking:
    """Questions to a person's own databases, each asked by somebody who waits for the answer."""

    def __init__(self, desk):
        self.desk, self.errands = desk, {}

    def models(self):
        """The models on this computer. The names of a person's tables and columns aren't sent away."""
        return [m for m in self.desk.choices() if m["place"] == "here" and not m["remote"]]

    def view(self, body):
        """What the window shows before anything is asked: the tables, and which column leads to which."""
        bases = self.desk.bases
        file = bases.file(body.get("id"))
        ties, about = bases.ask(file, {"do": "ties"}, seconds=20)["ties"], next(b for b in bases.view()["bases"] if b["id"] == file.parent.name)
        return {"ties": ties, "examples": self.examples(file, about.get("tables", []), ties), "models": self.named()}

    def named(self):
        return [{"id": m["id"], "label": m.get("label") or m["id"]} for m in self.models()]

    def examples(self, file, tables, ties):
        """Questions about these very tables, each tried first, so that nobody is shown one that isn't understood."""
        held, tries = {t["name"]: t for t in tables}, []
        for source, _, to, _, _ in sorted(ties, key=lambda t: -held[t[0]].get("rows", 0)):
            if source == to:
                continue
            much = [c["name"] for c in held[source]["columns"] if c["kind"] == "number"]
            group = next((c["name"] for c in held[to]["columns"] if c["kind"] == "choice"), None)
            one = to[:-1] if to.endswith("s") and not to.endswith("ss") else to
            mine = [*([f"Which {to.lower()} have no {source.lower()}?"] if source.endswith("s") else []), *([f"Total {much[0].lower()} of {source.lower()} per {one.lower()}"] if much else []),
                          *([f"How many {source.lower()} per {n.lower()}?" for n in (group, one) if n] if source.endswith("s") else [])]
            if mine:
                tries.append(mine[len(tries) % len(mine):] + mine[:len(tries) % len(mine)])  # Each pair starts with another kind of question.
        out, asked = [], 0
        for question in (q for turn in zip_longest(*tries) for q in turn if q):  # One of each pair first, so that they differ.
            if len(out) == 4 or asked == 10:
                break
            asked += 1
            with suppress(ValueError, RuntimeError, OSError):
                if any(not a["unknown"] and (a["path"] or a["by"]) for a in self.desk.bases.ask(file, {"do": "asked", "question": question}, seconds=20)["answers"]):
                    out.append(question)
        return out

    def ask(self, body):
        """The answer of a database. Rattle OS reads the question by itself, or the SQL that stands beside it, or a model does if one is named."""
        bases, question = self.desk.bases, " ".join(str(body.get("question") or "").split())
        file = bases.file(body.get("id"))
        if not 0 < len(question) <= 1000:
            raise ValueError("Ask a question of at most 1,000 characters.")
        if body.get("sql"):  # Written by a person, or by a model on an earlier day. Then "last month" is another one by now.
            return self.queried(file, bases.ask(file, {"do": "query", "person": True, "sql": str(body["sql"])[:20_000], "question": question, "was": str(body.get("was") or "")}, seconds=20), question)
        if body.get("model"):
            chosen = next((m for m in self.models() if m["id"] == body["model"]), None)
            if not chosen:
                raise ValueError("That model isn't there any more. Pick another one.")
            return self.read(file, question, chosen)
        said = [a for a in bases.ask(file, {"do": "asked", "question": question}, seconds=20)["answers"] if not a["unknown"]]
        if said:
            return self.shown(file, max(said, key=lambda a: a["of"]), question)
        near = bases.ask(file, {"do": "near", "question": question}, seconds=20)
        return {"answer": None, "unknown": near["unknown"], "models": self.named()}

    def read(self, file, question, chosen, waits=60, errand=None):
        """Let a model write the question down. A second question to the same database ends the first."""
        self.stop({"id": file.parent.name})
        errand = self.errands[file.parent.name] = {} if errand is None else errand
        if self.desk.halted():
            raise ValueError("All AI is stopped. Start it again first.")
        began = time.monotonic()
        try:
            said = read(lambda request: self.desk.meter.ask("bases", chosen, request, 300, "Question", waits, errand), lambda given: self.desk.bases.ask(file, given, seconds=20), question)
        finally:
            if self.errands.get(file.parent.name) is errand:
                del self.errands[file.parent.name]
        label = chosen.get("label") or chosen["id"]
        if "missing" in said:
            return {"answer": None, "missing": said["missing"], "model": label, "took": round(time.monotonic() - began, 1)}
        return {**self.queried(file, said["answer"], question), "model": label, "took": round(time.monotonic() - began, 1)}

    def queried(self, file, a, question):
        """The answer of a query, with what it says in plain words."""
        found = watch.queried(file, a, question)
        return {"answer": found, "list": False, "said": watch.plain(a["told"]), "sql": a["sql"], "path": a["path"], "table": a["told"]["rows"] or "", "blind": [], "apart": a["apart"], "notes": a["notes"], "left": a["left"], "written": True}

    def shown(self, file, a, question):
        """An answer with everything it rests on."""
        found = watch.found(self.desk.bases, file, a, question)
        return {"answer": found, "list": a["what"] == "rows" and not a["by"], "said": a["said"], "sql": a["sql"], "path": a["path"], "table": a["table"], "blind": a["blind"], "apart": a["apart"], "notes": a["notes"], "left": [], "written": False}

    def stop(self, body):
        errand = self.errands.get(body.get("id"))
        if errand is not None:
            self.desk.meter.leave(errand)
        return {}

    def about(self, question):
        """The database that a question is most about, if there is one: most of its words name something there."""
        best = None
        for file in sorted(self.desk.bases.folder.glob("*/data.sqlite")):
            if self.desk.bases.away(file) or self.desk.bases.about(file).get("kept"):
                continue
            try:
                near = self.desk.bases.ask(file, {"do": "near", "question": question}, seconds=20)
            except (ValueError, RuntimeError, OSError):
                continue
            if near["known"] >= 2 and near["known"] * 5 >= near["of"] * 3 and (not best or near["known"] > best[0]):
                best = near["known"], file
        return best and best[1]
