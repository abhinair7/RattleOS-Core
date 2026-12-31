"""The assistant on a model of the company's own, on this computer or its server: Rattle OS's agent asks it, so no other program is needed.

A Claude model is asked through Claude Code. Both go through the same gate, and what the agent does is told in Claude Code's own form,
so one reader (desk.follow, trials) sees either.
"""

import json


def job(way, chosen, subject, rules, asked, about, servers, context, seconds, cards=False):
    """`way` says how the model is reached, and gives the pass for it (see meter.py). The pass goes to the engine over a pipe and is never
    written down. `about` is the person's own words. They decide which of the many tools the model is offered from the start. With `cards`
    the agent waits after each change that the gate refused until it hears whether a person sees it now, or why it can't be done."""
    here = {} if chosen["place"] == "server" else {"context": context, "think": False}
    model = way(temperature=0, max_tokens=1500, seconds=300, **here)
    if here and "qwen2.5" in chosen["id"].lower():  # Measured on this one: a short list of all tools is read twice as fast (docs/LAUNCHER.md).
        model = {**model, "listed": True}
    return json.dumps({
        "name": "Assistant", "subject": subject, "rules": rules, "ask": asked, "about": about, "gated": True, "cards": cards, "limits": {"steps": 12, "seconds": seconds, "context": context}, "model": model,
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
            # What the engine left out of a change because nobody said it, or kept though nobody did (engine/src/heard.rs).
            unsaid = {"unsaid": {k: step.get(k) or [] for k in ("left", "doubt")}}
            yield say({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": step["id"], "name": f"mcp__{step['tool']}", "input": step.get("input") or {}, **unsaid}]}})
        elif "done" in event:
            done = event["done"]
            yield say({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": done["id"], "is_error": done["state"] != "done", "content": done["said"]}]}})
        elif "answer" in event:
            yield say({"type": "result", "result": event["answer"], "is_error": False, "usage": {"input_tokens": event["read"], "output_tokens": event["wrote"]}})
        elif "error" in event:
            yield say({"type": "result", "result": event["error"], "is_error": True})
