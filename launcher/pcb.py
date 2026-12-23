"""Circuit boards from plain words. Fixed rules read the words into a short form: which blocks, and how many. A model on this
computer may read them instead when the person picks one. The engine
(engine/src/pcb.rs) draws the circuit from datasheets, places and joins the parts, and measures the result. The Rattle kernel
decides whether it holds up. A model never chooses a pin, a value or a wire."""

import base64
import io
import json
import re
import subprocess
import urllib.request
import zipfile

from .bases import ENGINE
from .model_queue import models as inference

BLOCKS = {
    "temperature": ("Temperature sensors", "tells how hot or cold it is around the board, such as in a room or a cabinet", 4),
    "loops": ("4 to 20 mA inputs", "reads an industrial sensor such as pressure, level or flow that gives 4 to 20 mA", 5),
    "inputs": ("24 V inputs", "sees whether something at 24 V is on, such as a limit switch, a proximity sensor or a machine's running signal", 6),
    "lamps": ("Status lamps", "a small green light on the board that shows a state", 4)}
FORM = {"type": "object", "required": ["name", *BLOCKS, "bus", "ambient", "missing"], "properties": {
    "name": {"type": "string"}, **{k: {"type": "integer", "minimum": 0, "maximum": most} for k, (_, _, most) in BLOCKS.items()},
    "bus": {"type": "boolean"}, "ambient": {"type": "integer", "minimum": 20, "maximum": 70}, "missing": {"type": "array", "items": {"type": "string"}, "maxItems": 6}}}
RULES = ("Someone describes a circuit board. Fill in the form with what they ask for and nothing more.\n" + "\n".join(f"- {k}: how many. Each {about}. At most {most}." for k, (_, about, most) in BLOCKS.items()) +
         "\n- bus: true when it talks to a PLC or another device over RS-485 or Modbus RTU.\n- ambient: the hottest air around it in °C. 50 when they don't say.\n- name: two to four words for the board.\n"
         "- missing: what they ask for that none of these can do, such as Wi-Fi, a motor driver, a display, a relay or a battery. Empty when everything is covered. A 24 V supply and a microcontroller are always there, so they never go here.")
SHOWN = [("Read the pressure of two hydraulic lines and send it to our PLC over Modbus. It sits in a hot cabinet, 60 degrees. Show when it has power.", {"name": "Hydraulic pressure board", "temperature": 0, "loops": 2, "inputs": 0, "lamps": 1, "bus": True, "ambient": 60, "missing": []}),
         ("A board with wifi that switches a relay when a door contact at 24V closes, and tells us when the store gets too warm", {"name": "Store door board", "temperature": 1, "loops": 0, "inputs": 1, "lamps": 0, "bus": False, "ambient": 50, "missing": ["Wi-Fi", "Relay"]})]
# Words that nearly always mean a block. A small model overlooks some, so a person is told when they don't match.
HINTS = {"temperature": r"temperature|too (hot|warm|cold)|how (hot|warm|cold)|overheat|thermometer", "loops": r"4 ?(-|–|to) ?20 ?ma|(pressure|flow|level) (sensor|transmitter|meter)", "inputs": r"limit switch|proximity|24 ?v (input|signal|contact)|door contact", "lamps": r"\bleds?\b|\blamps?\b|\blights?\b(?! ?(sensor|barrier|curtain))", "bus": r"modbus|rs-?485|\bplc\b"}
OUTSIDE = 1000  # At most one board in this many may miss a limit


def design(policy, wish, seed=1, boards=10_000):
    if not ENGINE.is_file():
        raise ValueError("The data engine isn't built here. Run make engine.")
    if not isinstance(wish, dict) or set(wish) - {*BLOCKS, "bus", "volts", "ambient"}:
        raise ValueError("The wish can't be read.")
    if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed < 2**31 or isinstance(boards, bool) or not isinstance(boards, int):
        raise ValueError("The layout's number can't be read.")
    try:
        done = subprocess.run([str(ENGINE), "pcb"], input=json.dumps({"wish": wish, "seed": seed, "boards": boards}).encode(), capture_output=True, timeout=120)
    except subprocess.TimeoutExpired:
        raise ValueError("No layout was found in two minutes. Ask for less, or split it over two boards.") from None
    try:
        said = json.loads(done.stdout)
    except ValueError:
        said = {"error": done.stderr.decode(errors="replace").strip()[:300] or "The engine stopped."}
    if done.returncode or "error" in said:
        raise ValueError(said.get("error", "The engine stopped."))
    said["kernel"] = judge(policy, said)
    return said


def judge(policy, said):
    check, trial = said["check"], said["trial"]
    heat = next(x for x in trial["limits"] if x["what"] == "Heat of the converter")
    # The kernel's rule for a recorded run: it has to be whole, fine enough, in time, and below the limit.
    allowed, nearest = round(check["allowed"] * 1000), int(check["nearest"] * 1000 + 1e-6)
    call = [int(not check["wrong"]), trial["boards"], allowed, nearest, trial["boards"] - trial["good"], trial["boards"] // OUTSIDE, max(1, int(-(-heat["high"] // 1))), int(heat["to"])]
    with policy.port() as port:
        ruled = port.call("admit_trace", *call)
    return {"said": int(ruled == 1), "call": f"admit_trace({', '.join(map(str, call))}) = {ruled}", "parts": [
        {"what": f"All {check['joined'] + len(said['nets'])} pins are joined as drawn, and nothing else touches", "held": call[0] == 1},
        {"what": f"Copper stays {nearest / 1000:.2f} mm apart or more, and {allowed / 1000:.2f} mm is needed", "held": allowed <= nearest},
        {"what": f"At most 1 in {OUTSIDE:,} simulated boards misses a limit. Here {call[4]} of {call[1]:,} did", "held": call[4] <= call[5]},
        {"what": f"The converter reaches {heat['high']:.0f} °C at most, and may reach {call[7]} °C", "held": call[6] < call[7]}]}


def doubts(text, wish):
    """What the words speak of and the wish leaves out."""
    return [k for k, sign in HINTS.items() if re.search(sign, text, re.I) and not wish[k]]


COUNTS = {"a": 1, "an": 1, "one": 1, "single": 1, "two": 2, "both": 2, "pair": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "twelve": 12}
# What people ask for that has no tested block here yet, by the words they use for it.
OTHERS = {"Wi-Fi": r"wi-?fi|wlan|wireless", "Bluetooth": r"bluetooth|\bble\b", "Ethernet": r"ethernet|\blan\b|network port", "a relay": r"relay", "a motor driver": r"motor|stepper|servo", "a display": r"display|screen|\blcd\b|\boled\b", "a battery": r"batter(y|ies)", "a mobile network": r"\blte\b|\b[45]g\b|\bgsm\b|\bsim\b", "GPS": r"\bgps\b|\bgnss\b", "a camera": r"camera", "a memory card": r"\bsd\b|memory card", "a buzzer": r"buzzer|alarm sound|siren", "a CAN bus": r"\bcan ?bus\b|canopen", "a button": r"push ?button|\bbuttons?\b"}
NUMBER = re.compile(r"(?<![\w.,-])(\d{1,2}|" + "|".join(COUNTS) + r")(?![\w.,]*\d)(?! ?(?:(?:v|volts?|ma|a|amps?|°|degrees?|c|mm|cm|k?hz|bars?|%|percent|to|–)\b|°|%|-))", re.I)


# "No lamps or Modbus" rules out both. "No more than two lamps" rules out nothing.
NOT = re.compile(r"\b(?:no|not|without|never|neither|nor|\w+n[’']t)\b(?! (?:more|less|fewer|later|only|sure)\b)", re.I)
UNTIL = re.compile(r"[.;:]|\b(?:but|just|only|and|yet|however|instead)\b|,(?![^.;:]*\b(?:n?or)\b)", re.I)


def plain(text):
    """Read a description by fixed rules. No model is needed, and the same words always give the same board."""
    text = " ".join(text.split())
    out = [(m.end(), end.start() if (end := UNTIL.search(text, m.end())) else len(text)) for m in NOT.finditer(text)]
    wanted = lambda sign: [m for m in re.finditer(sign, text, re.I) if not any(a <= m.start() < b for a, b in out)]
    signs, spans = [(k, m) for k, sign in HINTS.items() for m in wanted(sign)], {}
    # A number belongs to the block that is nearest to it inside its own part of the sentence.
    for found in NUMBER.finditer(text):
        near = [(min(abs(m.start() - found.end()), abs(found.start() - m.end())), k, m.start()) for k, m in signs if not re.search(r"[.;,:()]|\band\b", text[min(m.end(), found.end()) : max(m.start(), found.start())], re.I)]
        if near and min(near)[0] <= 30:
            _, k, at = min(near)
            spans.setdefault(k, {})[at] = max(spans.get(k, {}).get(at, 0), COUNTS.get(found[1].lower()) or int(found[1]))
    # Two limit switches and two proximity sensors are four inputs.
    asked = {k: (sum(spans[k].values()) if k in spans else int(any(s == k for s, _ in signs))) for k in BLOCKS}
    warm = re.search(r"(?:up to|ambient|around it|air|hall|room)\D{0,24}?(\d{2}) ?(?:°|degrees)", text, re.I)
    return {"name": "", "model": "", "missing": [name for name, sign in OTHERS.items() if wanted(sign)][:6], "doubts": [], "over": {k: n for k, n in asked.items() if n > BLOCKS[k][2]},
            "wish": {**{k: min(n, BLOCKS[k][2]) for k, n in asked.items()}, "bus": any(k == "bus" for k, _ in signs), "ambient": min(max(int(warm[1]), 20), 70) if warm else 50}}


def words(desk, body):
    """Turn a description into the form: by rules, or by a model on this computer when the person picks one."""
    text = body.get("words")
    if not isinstance(text, str) or not 8 <= len(text.strip()) <= 2000:
        raise ValueError("Describe the board in a sentence or two.")
    if not body.get("model"):
        return plain(text)
    if desk.halted():
        raise ValueError("All AI is stopped. Start it again first.")
    here = [m["id"] for m in desk.agents.models() if m["place"] == "here" and not m["remote"]]
    if not here:
        raise ValueError("Download a model first, or set the numbers yourself.")
    model = body.get("model")
    if model and model not in here:
        raise ValueError("Pick a model on this computer.")
    chosen = desk.chosen("agents", model or next((m for m in ((desk.tune.setting() or {}).get("model"),) if m in here), here[0]))
    if chosen["place"] != "here" or chosen["remote"]:
        raise ValueError("Descriptions of boards are read by a model on this computer.")
    turns = [{"role": who, "content": said} for asked, form in SHOWN for who, said in (("user", asked), ("assistant", json.dumps(form)))]
    request = {"model": chosen["id"], "stream": False, "think": False, "format": FORM, "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 300}, "messages": [{"role": "system", "content": RULES}, *turns, {"role": "user", "content": text.strip()}]}
    try:
        with inference.use("Pcb draft", timeout=15), urllib.request.urlopen(urllib.request.Request(f"{desk.agents.ollama}/api/chat", json.dumps(request).encode(), {"Content-Type": "application/json"}), timeout=180) as answer:
            said = json.loads(json.loads(answer.read(1_000_000))["message"]["content"])
        wish = {**{k: min(max(int(said[k]), 0), most) for k, (_, _, most) in BLOCKS.items()}, "bus": said["bus"] is True, "ambient": min(max(int(said["ambient"]), 20), 70)}
        return {"name": str(said["name"])[:60], "missing": [str(m)[:60] for m in said["missing"]][:6], "model": chosen["label"], "wish": wish, "doubts": doubts(text, wish)}
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ValueError(f"The model gave no usable answer ({type(error).__name__}). Set the numbers yourself.") from None


def packed(name, files):
    """Everything a factory asks for, in one zip."""
    if not isinstance(files, dict) or not files or len(files) > 20 or not all(isinstance(k, str) and re.fullmatch(r"[a-z-]+\.[a-z0-9_]+", k) and isinstance(v, str) for k, v in files.items()):
        raise ValueError("The board's files can't be read.")
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for file, text in files.items():
            z.writestr(zipfile.ZipInfo(file, (2026, 1, 1, 0, 0, 0)), text, zipfile.ZIP_DEFLATED)
    return {"name": re.sub(r"[^a-z0-9]+", "-", str(name).lower()).strip("-")[:40] or "board", "zip": base64.b64encode(out.getvalue()).decode()}


def do(desk, body):
    what = body.get("do")
    if what == "words":
        return words(desk, body)
    if what == "design":
        return design(desk.policy, body.get("wish"), body.get("seed", 1))
    if what == "pack":
        return packed(body.get("name"), body.get("files"))
    raise ValueError("Unknown action")
