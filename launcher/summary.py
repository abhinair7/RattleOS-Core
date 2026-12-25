"""What matters in a recording or a document, written by a model on this computer and held against the text, and what a photo shows.

A model sums up well, and now and then it adds a figure, a name or a day that nobody said. So each of its points is looked for in the text
without a model (engine/src/rests.rs). A point that rests on it leads to its place. In place of one that doesn't, the text itself is shown.
`python3 ci/recordings.py MODEL` compares this with the usual way.
"""

from contextlib import closing
import json
import re
import threading
import time

from . import placement
from .bases import ask as engine

APP = "documents"
PIECE, MOST = 6000, 240_000  # Letters that a model reads at once, and in a whole text.
ASKED = """{name}, {day}. This was {said}:

{text}

Tell somebody who wasn't there what matters: every figure with what it stands for, names, reasons, decisions, and who promised what until when. One short sentence for each point, up to {most} points, in the order in which it was {said}. Write only what was {said}. Leave out greetings. Write nothing else."""
CAPTION = "Describe this photo in one or two plain sentences, so that somebody finds it by its words: what kind of thing it shows, its parts, material and state, and any writing on it. Say only what can be seen. Write nothing else."


def pieces(parts):
    """Parts that are read together, as (the number of the first one, the parts)."""
    out, size = [], PIECE + 1
    for n, part in enumerate(parts):
        if size + len(part["text"]) > PIECE:
            out.append((n, []))
            size = 0
        out[-1][1].append(part)
        size += len(part["text"])
    return out


def write(ask, name, day, parts, spoken=True, tell=lambda share: None):
    """The points of a text as {text, places, own}, and how many of the model's didn't hold. `ask` sends a request to a model. A point
    that is the text's own words has `own`."""
    points, stopped, groups = [], 0, pieces(parts)
    for turn, (first, group) in enumerate(groups):
        text = "\n\n".join(p["text"] for p in group)
        most = max(5, round(len(text.split()) / 22))
        said = ask({"think": False, "options": {"temperature": 0, "num_ctx": 8192, "num_predict": 60 * most}, "messages": [
            {"role": "user", "content": ASKED.format(name=name, day=day, said="said" if spoken else "written", text=text, most=most)}]})
        seen = set()
        for point in engine("-", {"do": "rests", "parts": group, "said": said, "day": day})["said"]:
            places = [{**p, "part": p["part"] + first} for p in point["places"]]
            if point["missing"]:
                stopped += 1
                places = [p for p in places if (p["part"], p["start"]) not in seen]
            if places:
                points.append({"text": " ".join(p["text"] for p in places), "places": places, "own": True} if point["missing"] else {"text": point["text"], "places": places, "own": False})
                seen.update((p["part"], p["start"]) for p in places)
        tell((turn + 1) / len(groups))
    return points, stopped


class Summaries:
    """Writes them one after another in the background, so that nobody has to wait in front of a window."""

    def __init__(self, desk):
        self.desk, self.lock, self.running = desk, threading.Lock(), {}
        self.errands = {}

    def models(self, sees=False):
        """The models on this computer. What is private isn't sent away to be summed up."""
        can = {m["name"] for m in placement.held() if "vision" in (m.get("capabilities") or ())} if sees else ()
        return [m for m in self.desk.choices() if m["place"] == "here" and not m["remote"] and (not sees or m["id"] in can)]

    def view(self, body):
        """The summary of a document, if there is one, and how far one is that is being written."""
        ident = whole(body.get("id"))
        with closing(self.desk.documents.open()) as db:
            row = db.execute("SELECT * FROM summaries WHERE document=?", (ident,)).fetchone()
        return {**({"points": json.loads(row["points"]), "stopped": row["stopped"], "model": row["model"], "at": row["at"]} if row else {"points": []}),
                "running": self.running.get(ident), "models": [{"id": m["id"], "label": m.get("label") or m["id"]} for m in self.models()]}

    def start(self, body):
        """Sum up a recording or a document, or describe a photo."""
        ident, docs = whole(body.get("id")), self.desk.documents
        if self.desk.halted():
            raise ValueError("All AI is stopped. Start it again first.")
        with closing(docs.open()) as db:
            row = db.execute("""SELECT d.name, d.kind, d.added, r.spoken, r.made, p.document AS photo FROM documents d LEFT JOIN recordings r ON r.document=d.id
                LEFT JOIN pictures p ON p.document=d.id WHERE d.id=?""", (ident,)).fetchone()
            pages = db.execute("SELECT text, places FROM pages WHERE document=? ORDER BY page", (ident,)).fetchall()
        if not row:
            raise ValueError("That document isn't here any more.")
        parts = [{"text": p["text"], "places": json.loads(p["places"]) if p["places"] and row["made"] else []} for p in pages]
        if row["spoken"]:
            parts = parts[:row["spoken"]]
        if not row["photo"] and sum(len(p["text"]) for p in parts) > MOST:
            raise ValueError(f"This text is too long to sum up at once. Up to {MOST // 1000 * 1000:,} letters work.")
        here = self.models(bool(row["photo"]))
        chosen = next((m for m in here if m["id"] == body.get("model")), here[0] if here else None)
        if not chosen:
            raise ValueError("No model on this computer can look at pictures. Describe it yourself, or download one that can." if row["photo"] else "Download a model first. Connections has some that run on this computer.")
        with self.lock:
            if ident in self.running:
                return self.view(body)
            self.running[ident] = {"share": 0.0, "model": chosen.get("label") or chosen["id"], "error": "", "what": "Caption" if row["photo"] else "Summary", "name": row["name"], "began": time.time()}
            self.errands[ident] = {}
        threading.Thread(target=self.work, args=(ident, dict(row), parts, chosen), daemon=True).start()
        return self.view(body)

    def work(self, ident, row, parts, chosen):
        now, errand = self.running[ident], self.errands[ident]
        try:
            ask = lambda request, what="Summary": self.once(chosen, request, what, errand)
            if row["photo"]:
                image = self.desk.documents.source({"document": ident, "page": 1})["image"]
                said = ask({"think": False, "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 160}, "messages": [{"role": "user", "content": CAPTION, "images": [image]}]}, "Caption")
                said = " ".join(re.sub(r"<think>.*?</think>", "", said, flags=re.S).split())[:600]
                if not said:
                    raise ValueError("The model said nothing about this picture.")
                self.desk.documents.caption({"id": ident, "text": said}, chosen["id"])
            else:
                day = row["made"] or time.strftime("%Y-%m-%d", time.localtime(row["added"] / 1000))
                points, stopped = write(ask, row["name"], day, parts, bool(row["spoken"]), lambda share: now.update(share=round(share, 3)))
                if not points:
                    raise ValueError("The model wrote nothing that the text says. Try another one.")
                with closing(self.desk.documents.open()) as db:
                    # A note may have been changed or removed while the model wrote.
                    same = [r["text"] for r in db.execute("SELECT text FROM pages WHERE document=? ORDER BY page", (ident,))][:len(parts)] == [p["text"] for p in parts]
                    if not same:
                        raise ValueError("The text changed while it was summed up. Do it again.")
                    db.execute("INSERT OR REPLACE INTO summaries VALUES(?,?,?,?,?)", (ident, json.dumps(points), stopped, chosen["id"], int(time.time() * 1000)))
            self.running.pop(ident, None)
        except Exception as error:  # Whatever it is, the person hears of it in the window.
            if "left" in errand:  # A person stopped it, so there is nothing to tell them.
                self.running.pop(ident, None)
                return
            now["error"] = str(error) if isinstance(error, ValueError) else f"The model didn't answer ({type(error).__name__}). Try again."
            threading.Timer(20, self.running.pop, (ident, None)).start()

    def stop(self, body):
        """A person has waited long enough."""
        ident = whole(body.get("id"))
        if ident in self.errands:
            self.desk.meter.leave(self.errands[ident])
        return self.view(body)

    def stop_all(self):
        for errand in list(self.errands.values()):
            self.desk.meter.leave(errand)

    def under_way(self):
        return [{"kind": "documents", "what": f"{run['what']} of {run['name']}", "began": run["began"], "now": "Waiting for the model" if not run["share"] else f"{run['share']:.0%} read", "model": run["model"]}
                for run in list(self.running.values()) if not run["error"]]

    def once(self, chosen, request, what, errand):
        if self.desk.halted():
            raise ValueError("All AI was stopped.")
        return self.desk.meter.ask(APP, chosen, request, 600, what, 900, errand)


def whole(value):
    if type(value) is not int or not 0 < value < 2**53:
        raise ValueError("Unknown document")
    return value
