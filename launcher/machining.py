"""Check a milling program before a machine runs it. The engine (engine/src/cut.rs) works out every move, and the Rattle kernel
decides whether the result holds up. This replays a program on the screen. It can't start a machine."""

import json
from pathlib import Path
import subprocess

from .bases import ENGINE

SAMPLE = Path(__file__).with_name("bracket.nc")
# What it takes to cut each metal, in newtons for a square millimetre. Usual values from tool makers' tables; the real one
# depends on the tool and the chip, so power is an estimate.
METALS = {"aluminium": ("Aluminium", 800), "steel": ("Steel", 2000), "stainless": ("Stainless steel", 2400), "titanium": ("Titanium", 1700), "brass": ("Brass", 800), "plastic": ("Plastic", 200)}
SHIFT = 8 * 3600


def number(value, low, high, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
        raise ValueError(f"{name} has to be between {low:g} and {high:g}.")
    return float(value)


def check(policy, text, given):
    if not ENGINE.is_file():
        raise ValueError("The data engine isn't built here. Run make engine.")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("The program is empty.")
    metal = given.get("metal") or "aluminium"
    if metal not in METALS:
        raise ValueError("Pick one of the metals.")
    job = {"text": text, "force": METALS[metal][1], "power": number(given.get("power", 15000), 50, 500000, "The spindle's power"), "travel": [number(v, 1, 20000, "The reach") for v in given.get("travel") or [600, 500, 450]][:3]}
    if given.get("block"):
        job["block"] = [number(v, -20000 if i < 2 else 0.1, 20000, "The block") for i, v in enumerate(given["block"])]
        if len(job["block"]) != 5:
            raise ValueError("Give the block as X, Y, width, length and height.")
    if given.get("tools"):
        job["tools"] = {str(int(k)): {"wide": number(v["wide"], 0.1, 200, "A tool"), "ball": v.get("ball") is True} for k, v in given["tools"].items()}
    longest = number(given.get("longest", SHIFT), 1, 10**7, "The longest time")
    try:
        done = subprocess.run([str(ENGINE), "cut"], input=json.dumps(job).encode(), capture_output=True, timeout=60)
    except subprocess.TimeoutExpired:
        raise ValueError("Working it out took more than a minute. Split the program into parts.") from None
    said = json.loads(done.stdout or b'{"error": "The engine stopped."}')
    if done.returncode or "error" in said:
        raise ValueError(said["error"])
    # The kernel's rule for a recorded run: it has to be whole, fine enough, in time, and below the limit.
    fine, needed = round(said["cell"] * 1000), round(min(t["wide"] for t in said["tools"].values()) * 250)
    said["block_guessed"] = said.pop("guessed")
    guessed = [n for n, t in said["tools"].items() if not t["known"]]
    sound, known = not said["found"] and not said["unread"], not guessed and not said["block_guessed"]
    call = [int(sound and known), len(said["frames"]), fine, needed, round(said["seconds"]), round(longest), round(said["peak"]), round(said["power"])]
    with policy.port() as port:
        ruled = port.call("admit_trace", *call)
    said["kernel"] = {"said": int(ruled == 1), "call": f"admit_trace({', '.join(map(str, call))}) = {ruled}", "parts": [
        {"what": "Nothing crashes, and every line was understood", "held": sound},
        {"what": "The block and every tool are given, not guessed", "held": known},
        {"what": f"Checked in squares of {said['cell']:.2f} mm, at most a quarter of the smallest tool", "held": 0 < fine <= needed},
        {"what": f"Done within {longest / 3600:g} hours", "held": call[4] <= call[5]},
        {"what": f"At most {said['peak'] / 1000:.1f} kW of the spindle's {said['power'] / 1000:g} kW", "held": call[6] < call[7]}]}
    said["guessed"] = guessed
    return said


def do(policy, body):
    if body.get("sample"):
        text = SAMPLE.read_text()
        return {"name": "Sample bracket", "text": text, **check(policy, text, {**body, "block": [0, 0, 120, 80, 25]})}
    return check(policy, body.get("text"), body)
