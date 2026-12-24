"""The Builder: tell it a problem, argue with it about the best way, give it what it needs, and it builds.

The engine (engine/src/plan.rs) does the thinking with rules and statistics. No AI model is needed, and nothing leaves this
computer. Nothing is made before a person says so, and a workflow that it makes runs only when a person starts it."""

import json
import subprocess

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
    return think(given)


def fits(desk, body):
    """Does this file have what the plan needs? Nothing is kept yet."""
    seen = look(desk, body.get("csv"))
    columns = seen["columns"]
    said = think({"talk": body.get("talk"), "text": "", "here": here(desk), "columns": columns})
    used = set(said["plan"]["columns"].values())
    # From now on there is a file, so less has to be typed in.
    now = say(desk, {"talk": body.get("talk"), "pick": {"key": "file", "value": True}})
    return {**now, "say": [], "fits": [c["name"] for c in columns if c["name"] in used], "adds": [c["name"] for c in said["plan"]["adds"]], "notes": seen["notes"]}


def build(desk, body):
    if desk.halted():
        raise ValueError("All AI is stopped. Start it again first.")
    csv = body.get("csv") or None
    given = {"talk": body.get("talk"), "text": "", "here": here(desk)}
    if csv:
        given["columns"] = look(desk, csv)["columns"]
    plan = think(given)["plan"]
    if plan["way"] == "none":
        raise ValueError("The advice is to leave it as it is. Pick another way first if you want it built.")
    with desk.policy.port() as port:  # What it is made from is private, and it stays here.
        if port.call("release_data", 1, 0, 0) != 1:
            raise ValueError("The Rattle kernel refuses this.")
    made = {"way": plan["way"], "name": plan["name"], "base": None, "flow": None, "agent": plan["agent"], "app": plan["app"], "asks": 0}
    table = plan["table"]
    if table:
        if csv:  # The file's own columns. Where one is still empty, the plan knows what will go in it.
            table = {"name": table["name"], "columns": [*({"name": c["name"], "kind": plan["kinds"].get(c["name"], "text")} if c.get("empty") else c for c in given["columns"]), *plan["adds"]]}
    agreed = Acceptance.before(table, csv, plan["flow"])
    if table:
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
