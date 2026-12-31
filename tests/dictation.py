"""How well dictation writes what was meant: this Mac's own voices speak, Rattle OS listens, and the words that differ are counted.

    python3 tests/dictation.py

Three computer voices read twenty sentences with the ums and corrections of real talk. The rules in launcher/polish.py were improved after looking at
the misses of both lists, so these are not unseen. People speak less clearly than these voices, and no other dictation was measured on them.
"""

import base64
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from launcher import listening  # noqa: E402

LISTS = (
    [("Um, please move the delivery to Thursday, no wait, Friday morning.","Please move the delivery to Friday morning."),
     ("Uh, we need eighty, sorry, ninety brackets by June 12.","We need ninety brackets by June 12."),
     ("The invoice for Polar Ground Stations is, you know, three weeks late.","The invoice for Polar Ground Stations is three weeks late."),
     ("Tell the team that the spindle on Mill 2 is running hot again.","Tell the team that the spindle on Mill 2 is running hot again."),
     ("I spoke with Calder Titanium, and they can't deliver before the end of the month.","I spoke with Calder Titanium, and they can't deliver before the end of the month."),
     ("The customer wants a discount of eight percent, but I would offer a longer term instead.","The customer wants a discount of eight percent, but I would offer a longer term instead."),
     ("Um, remind me to, uh, call Halcyon Orbital about the star tracker.","Remind me to call Halcyon Orbital about the star tracker."),
     ("Let's meet on Monday at 9 a.m., no make that 10 a.m., in the small room.","Let's meet on Monday at 10 a.m., in the small room."),
     ("We don't ship anything until the certificate has arrived.","We don't ship anything until the certificate has arrived."),
     ("Please write that the reaction wheel passed the vibration test on the second try.","Please write that the reaction wheel passed the vibration test on the second try.")],
    [("Um, the shipment for Northwind Robotics leaves on Wednesday, no wait, Thursday.","The shipment for Northwind Robotics leaves on Thursday."),
     ("Ask Pallas Composites whether they can, uh, hold the price until March.","Ask Pallas Composites whether they can hold the price until March."),
     ("We sold twelve, sorry, eleven thermal blankets last week.","We sold eleven thermal blankets last week."),
     ("The oven was down for two hours because the door seal failed.","The oven was down for two hours because the door seal failed."),
     ("I don't think that we should accept the contract as it is written.","I don't think that we should accept the contract as it is written."),
     ("Tell Ostervik Bearings that forty of the bearings were damaged.","Tell Ostervik Bearings that forty of the bearings were damaged."),
     ("Book the room for Tuesday at 2 p.m., I mean 4 p.m., and invite everybody.","Book the room for Tuesday at 4 p.m., and invite everybody."),
     ("The new hire starts on January 11 and needs a laptop and a badge.","The new hire starts on January 11 and needs a laptop and a badge."),
     ("Please check why the wiring harness costs more than it did in the fall.","Please check why the wiring harness costs more than it did in the fall."),
     ("Uh, thank you for your patience, and we will call you tomorrow.","Thank you for your patience, and we will call you tomorrow.")],
)
NAMES = {"machines": ["Mill 2", "Oven 6"], "products": ["Star tracker", "Reaction wheel", "Thermal blanket", "Wiring harness"],
         "customers": ["Polar Ground Stations", "Halcyon Orbital", "Northwind Robotics"], "suppliers": ["Calder Titanium", "Pallas Composites", "Ostervik Bearings"]}
STATE = {k: [{"name": n} for n in v] for k, v in NAMES.items()}
NUMBERS = {w: str(i) for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())}
NUMBERS.update(forty="40", eighty="80", ninety="90", percent="%")


def words(text):
    return [NUMBERS.get(w, w) for w in re.sub(r"[^a-z0-9%' ]", " ", text.lower().replace("\u2019", "'").replace("%", " % ").replace("a.m.", "am").replace("p.m.", "pm")).split()]


def apart(a, b):
    """How many words have to be changed, added or taken out."""
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        before, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            before, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, before + (x != y))
    return row[-1]


def spoken(job):
    folder, n, (said, meant), voice = job
    file = Path(folder) / f"{n}-{voice}.wav"
    subprocess.run(["say", "-v", voice, "-o", str(file), "--data-format=LEI16@16000", said], check=True)
    sound = file.read_bytes()
    sound, ears = sound[sound.index(b"data") + 8:], listening.Listening(lambda: STATE)
    ident = ears.hear({"start": True, "locale": "en-US"})["id"]
    for k in range(0, len(sound), 32000):
        ears.hear({"id": ident, "sound": base64.b64encode(sound[k:k + 32000]).decode()})
    got = ears.hear({"id": ident, "end": True, "dictate": True})
    return meant, got["first"], got["text"], got["ms"]


if __name__ == "__main__":
    all_ = [x for one in LISTS for x in one]
    with tempfile.TemporaryDirectory() as folder, ThreadPoolExecutor(2) as pool:
        out = list(pool.map(spoken, [(folder, n, x, v) for n, x in enumerate(all_) for v in ("Samantha", "Daniel", "Karen")]))
    count = sum(len(words(m)) for m, *_ in out)
    heard, wrote = (sum(apart(words(o[0]), words(o[i])) for o in out) for i in (1, 2))
    print(f"{len(out)} recordings, {count} words. Different from what was meant: {heard} ({100 * heard / count:.1f}%) as heard, {wrote} ({100 * wrote / count:.1f}%) as written. Longest wait {max(o[3] for o in out)} ms.")
    for meant, _, text, _ in out:
        if words(meant) != words(text):
            print("  meant:", meant, "\n  wrote:", text)
