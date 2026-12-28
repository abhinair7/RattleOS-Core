"""The Builder: tell it a problem, argue with it about the best way, give it what it needs, and it builds.

The engine (engine/src/plan.rs) does the thinking with rules and statistics. No AI model is needed, and nothing leaves this
computer. Nothing is made before a person says so, and a workflow that it makes runs only when a person starts it."""

import json
import re
import subprocess

from . import voice
from .bases import ENGINE
from .inspection import Acceptance


def think(body):
    if not ENGINE.is_file():
        raise ValueError("The data engine isn't built here. Run make engine.")
    done = subprocess.run([str(ENGINE), "plan"], input=json.dumps(body).encode(), capture_output=True, timeout=30)
    try:
        said = json.loads(done.stdout)
    except ValueError:
        raise ValueError("The engine stopped.") from None
    if done.returncode or "error" in said:
        raise ValueError(said.get("error", "The engine stopped."))
    return said


def here(desk):
    return {"models": sum(not m["remote"] for m in desk.agents.models())}


def look(desk, csv):
    if not isinstance(csv, str) or not csv.strip():
        raise ValueError("This file is empty.")
    return desk.bases.do({"do": "look", "csv": csv})


def say(desk, body):
    given = {"talk": body.get("talk"), "text": body.get("text") or "", "pick": body.get("pick"), "here": here(desk)}
    if not isinstance(given["text"], str):
        raise ValueError("That can't be read.")
    if (heard := voice.chat(given["text"])) and not given["pick"]:
        return {"talk": given["talk"], "say": [heard if given["talk"] else HELLO.get(heard, heard)]}
    first = not given["talk"] and not given["pick"] and given["text"].strip()
    other = aside(desk, given["text"]) if first else None
    if other and other.pop("sure"):
        return other  # The person wanted something else than a thing to build.
    said = think(given)
    if first and not said.get("ways"):
        if other:
            return other
        if len(re.findall(r"[^\W\d_]{2,}", given["text"])) < 3:
            return {"talk": None, "say": ["I didn’t get that. Say in a sentence what goes wrong or takes too long, such as “Requests come in by email and some get forgotten”."]}
    return {**said, "there": there(desk, said)}


HELLO = {"Hello. What do you need?": "Hello. Tell me what goes wrong or takes too long, and I’ll build something that does it for you."}
ASKS = re.compile(r"(?i)\s*(?:(?:who|whose|whom|what|which|when|where|why|how|is|are|was|were|do|does|did|can|could|will|would|should|has|have|show|list|open|find|search)\b|.*\?\s*$)")


def aside(desk, text):
    """A question, or a wish for a window, that was typed here. It is answered here, or gets a button to where the answer is."""
    if not text.strip() or not ASKS.match(text) and voice.interpret(text, {}, {})["kind"] != "open":
        return None
    meant = desk.say({"text": text})
    if meant["kind"] == "answer":
        return {"sure": True, "talk": None, "say": [meant["say"]], "go": [{"ask": text, "label": "Show it all"}]}
    if meant["kind"] == "open":
        return {"sure": True, "talk": None, "say": ["That is in another window."], "go": [{"app": meant["app"], "find": meant.get("find")}]}
    if meant["kind"] == "choose":
        return {"sure": True, "talk": None, "say": [meant["say"]], "go": [{"ask": text, "label": o["label"], "app": o["then"].get("app"), "find": o["then"].get("find")} for o in meant["options"]]}
    return {"sure": False, "talk": None, "say": ["That is a question, and here I build things. On the start, everything can answer it: your records, your documents and your agents."], "go": [{"ask": text, "label": "Ask it there"}]}


def there(desk, said):
    """The tables that are here already, go by the name that the plan has for its own, and hold what it needs. The largest comes first."""
    plan = said.get("plan") or {}
    if not plan.get("source") or not plan.get("table"):
        return []
    words = lambda name: {w[:-1] if len(w) > 3 and w.endswith("s") else w for w in re.findall(r"[a-z]+", name.lower())}  # noqa: E731
    wanted, out = words(plan["table"]["name"]), []
    for base in desk.bases.view()["bases"]:
        for t in base.get("tables", ()) if not base.get("kept") else ():
            if t["rows"] and wanted & words(t["name"] if len(base["tables"]) > 1 else f"{t['name']} {base['name']}"):
                try:
                    think({"talk": said["talk"], "text": "", "here": here(desk), "columns": t["columns"]})
                except ValueError:  # It is called the same and holds something else.
                    continue
                out.append({"base": base["id"], "table": t["name"], "rows": t["rows"], "name": base["name"]})
    return sorted(out, key=lambda t: -t["rows"])[:3]


def held(desk, use):
    """The table that a person picked, as it is now."""
    base = next((b for b in desk.bases.view()["bases"] if isinstance(use, dict) and b["id"] == use.get("base") and not b.get("kept")), {})
    found = next((t for t in base.get("tables", ()) if t["name"] == use.get("table")), None)
    if not found:
        raise ValueError("That table isn't there any more.")
    return base, found


def fits(desk, body):
    """Does this file, or this table, have what the plan needs? Nothing is kept yet."""
    seen = {"columns": held(desk, body["use"])[1]["columns"], "notes": []} if body.get("use") else look(desk, body.get("csv"))
    columns = seen["columns"]
    said = think({"talk": body.get("talk"), "text": "", "here": here(desk), "columns": columns})
    used = set(said["plan"]["columns"].values())
    # From now on there is a file, so less has to be typed in.
    now = say(desk, {"talk": body.get("talk"), "pick": {"key": "file", "value": True}})
    return {**now, "say": [], "fits": [c["name"] for c in columns if c["name"] in used], "adds": [c["name"] for c in said["plan"]["adds"]], "notes": seen["notes"]}


def build(desk, body):
    if desk.halted():
        raise ValueError("All AI is stopped. Start it again first.")
    csv, use = body.get("csv") or None, body.get("use") or None
    given = {"talk": body.get("talk"), "text": "", "here": here(desk)}
    if use:
        base, own = held(desk, use)
        given["columns"] = own["columns"]
    elif csv:
        given["columns"] = look(desk, csv)["columns"]
    plan = think(given)["plan"]
    if plan["way"] == "none":
        raise ValueError("The advice is to leave it as it is. Pick another way first if you want it built.")
    with desk.policy.port() as port:  # What it is made from is private, and it stays here.
        if port.call("release_data", 1, 0, 0) != 1:
            raise ValueError("The Rattle kernel refuses this.")
    made = {"way": plan["way"], "name": plan["name"], "base": None, "flow": None, "agent": plan["agent"], "app": plan["app"], "asks": 0}
    table = plan["table"]
    if table and use:  # The workflow goes to the person's own table, which gets the columns that it lacks.
        for step in plan["flow"]["steps"] if plan["flow"] else ():
            if (step.get("with") or {}).get("table") == table["name"]:
                step["with"]["table"] = own["name"]
        table = {"name": own["name"], "columns": [*own["columns"], *plan["adds"]]}
    elif table:
        if csv:  # The file's own columns. Where one is still empty, the plan knows what will go in it.
            table = {"name": table["name"], "columns": [*({"name": c["name"], "kind": plan["kinds"].get(c["name"], "text")} if c.get("empty") else c for c in given["columns"]), *plan["adds"]]}
    agreed = Acceptance.before(table, csv, plan["flow"], own["rows"] if use else None)
    if table and use:
        for column in plan["adds"]:
            desk.bases.do({"do": "column", "id": base["id"], "table": own["name"], "column": column})
        made["base"] = {"id": base["id"], "name": base["name"], "table": own["name"], "rows": own["rows"]}
    elif table:
        what = {"name": plan["name"], "tables": [table], "csv": csv} if csv else {"name": plan["name"], "tables": [table]}
        said = desk.bases.do({"do": "create", **what})
        base = next(b for b in said["bases"] if b["id"] == said["id"])
        made["base"] = {"id": said["id"], "name": base["name"], "table": base["tables"][0]["name"], "rows": base["tables"][0]["rows"]}
    if plan["flow"]:
        flow = json.loads(json.dumps(plan["flow"]).replace('"$BASE"', json.dumps((made["base"] or {}).get("id"))))
        checked = desk.flows.check({"flow": flow})
        if not checked["ok"]:
            raise ValueError(f"The workflow didn't pass its check: {checked['wrong'][0]['says']}")
        made["flow"], made["uses"] = flow, checked["uses"]
        asks = {t["id"] for t in desk.flows.tools() if t["asks"]}
        made["asks"] = sum(s["kind"] in ("person", "add", "change") or s.get("tool") in asks for s in flow["steps"])
    made["issue"] = agreed.inspect(desk, made)
    return made


def do(desk, body):
    what = {"say": say, "fits": fits, "build": build}.get(body.get("do"))
    if not what:
        raise ValueError("Unknown action")
    return what(desk, body)
