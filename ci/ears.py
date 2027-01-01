"""Can this computer hear without Apple? It gets the speech model, speaks some sentences with whatever voice is here, and hears them the way the page does.

    python3 ci/ears.py FOLDER_FOR_THE_MODEL
"""

import array
import base64
from pathlib import Path
import re
import resource
import shutil
import subprocess
import sys
import tempfile
import time
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from launcher import listening  # noqa: E402
from launcher.better import Better  # noqa: E402

SAID = ["Show me the overdue invoices", "How many star trackers are left in stock", "Which customers have not paid this month",
        "Make slides about our quarter", "Remind me to call the supplier on Friday"]


def spoken(text, folder):
    """The sentence as 16,000 numbers of 16 bits a second."""
    path = str(Path(folder) / "one.wav")
    if shutil.which("espeak-ng"):
        subprocess.run(["espeak-ng", "-v", "en-us", "-s", "150", "-w", path, text], check=True)
    else:
        subprocess.run(["say", "-o", path, "--data-format=LEI16@16000", text], check=True)
    with wave.open(path) as file:
        rate, data = file.getframerate(), array.array("h", file.readframes(file.getnframes()))
    step = rate / 16000
    return array.array("h", (data[int(i * step)] for i in range(int(len(data) / step)))).tobytes()


def wrong(said, heard):
    """Words to put in, take out or change."""
    a, b = (re.findall(r"[a-z0-9]+", t.lower()) for t in (said, heard))
    row = list(range(len(b) + 1))
    for i, word in enumerate(a, 1):
        last, row[0] = row[0], i
        for j, other in enumerate(b, 1):
            last, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, last + (word != other))
    return row[-1], len(a)


def main(tools):
    listening.EARS = Path("/nonexistent/hear")  # Apple's recognizer stays out of it, also on a Mac.
    better = Better(tools)
    better.get()
    while better.view()["state"] == "getting":
        time.sleep(2)
    if not better.here():
        sys.exit(f"The model didn't come: {better.view()['why']}")
    ears = listening.Listening(lambda: {}, better)
    if ears.ready().get("live") is not False:
        sys.exit(f"It can't hear: {ears.ready()}")
    missed = total = 0
    with tempfile.TemporaryDirectory() as folder:
        began = time.monotonic()
        better.warm()
        if not better.wait(300):
            sys.exit("The model didn't wake up.")
        awake, began = time.monotonic() - began, time.monotonic()
        alone = better.final(spoken(SAID[0], folder), "en", 300)  # With no limit to speak of, so that a slow computer shows how slow.
        print(f"Awake after {awake:.0f} s. One sentence straight to the model: {time.monotonic() - began:.1f} s, {'running' if better.ready else 'stopped'}: {alone}", flush=True)
        for said in SAID:
            sound = spoken(said, folder)
            turn = ears.hear({"start": True, "locale": "en-US"})["id"]
            began = time.monotonic()
            heard = ears.hear({"id": turn, "sound": base64.b64encode(sound).decode(), "end": True})["text"]
            miss, words = wrong(said, heard)
            missed, total = missed + miss, total + words
            print(f"{len(sound) / 32000:.1f} s of speech, written in {time.monotonic() - began:.1f} s: {heard}", flush=True)
    better.close()
    # Off a Mac the model runs inside a cell whose memory this count doesn't reach, so nothing is said about it there.
    held = f" At most {resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1e9:.1f} GB of memory." if sys.platform == "darwin" else ""
    print(f"{missed} of {total} words wrong.{held} No Apple recognizer was used.")
    sys.exit(0 if missed * 3 <= total else "Too many words were wrong.")


if __name__ == "__main__":
    main(sys.argv[1])
