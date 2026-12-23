"""The assistant on a model of the company's own, on this computer or its server: RattleOS's agent asks it, so no other program is needed.

A Claude model is asked through Claude Code. Both go through the same gate, and what the agent does is told in Claude Code's own form,
so one reader (desk.follow, trials) sees either.
"""

import json


def model(desk, chosen, context):
    """How the engine reaches a model. The key goes to it over a pipe and is never written down."""
    asked = {"model": chosen["id"], "temperature": 0, "max_tokens": 1500, "seconds": 300}
    if chosen["place"] != "server":
        return {**asked, "place": "ollama", "address": desk.agents.ollama, "context": context, "think": False}
    address, key = desk.links.server(chosen["server"])
    address = address.rstrip("/")
    return {**asked, "place": "openai", "address": address if address.endswith("/v1") else f"{address}/v1", "model": chosen["model"], "key": "" if key == "none" else key}


def job(desk, chosen, subject, rules, asked, about, servers, context, seconds):
    """`about` is the person's own words. They decide which of the many tools the model is offered from the start."""
    return json.dumps({
        "name": "Assistant", "subject": subject, "rules": rules, "ask": asked, "about": about, "gated": True, "limits": {"steps": 12, "seconds": seconds, "context": context}, "model": model(desk, chosen, context),
        "servers": [{"id": name, "name": name, "words": [s["command"], *s["args"]]} for name, s in servers.items()]}) + "\n"


def told(lines):
    """What the agent did, one event a line, in the form of Claude Code's stream."""
    say = json.dumps
    asking = False
    for line in lines:
        event = json.loads(line)
        if asking and ({"step", "answer", "error"} & event.keys()):
            asking = False
            yield say({"type": "stream_event", "event": {"type": "message_stop"}})
        if "room" in event:
            asking = True
            yield say({"type": "stream_event", "event": {"type": "message_start"}})
        elif "step" in event and "__" in event["step"].get("tool", ""):  # What it does for itself, such as reading a result again, uses nothing.
            step = event["step"]
            yield say({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": step["id"], "name": f"mcp__{step['tool']}", "input": step.get("input") or {}}]}})
        elif "done" in event:
            done = event["done"]
            yield say({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": done["id"], "is_error": done["state"] != "done", "content": done["said"]}]}})
        elif "answer" in event:
            yield say({"type": "result", "result": event["answer"], "is_error": False, "usage": {"input_tokens": event["read"], "output_tokens": event["wrote"]}})
        elif "error" in event:
            yield say({"type": "result", "result": event["error"], "is_error": True})
