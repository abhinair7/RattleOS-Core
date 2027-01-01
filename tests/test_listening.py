"""No microphone or model in unit tests. Optional offline comparison at the bottom."""
import base64
from pathlib import Path
import json
import math
import re
from statistics import median
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from launcher import listening, voice


MACHINES = ["Mill 1", "Mill 2", "Lathe 3", "Laser 4", "Clean room 5", "Oven 6", "Printer 8"]
PRODUCTS = ["Star tracker", "Reaction wheel", "Magnetorquer", "Sun sensor", "Separation ring", "Wiring harness"]
CUSTOMERS = ["Meridian Satellites", "Vanguard Radar", "Polar Ground Stations", "Tern Aerospace", "Halcyon Orbital"]
STATE = dict(machines=[dict(name=n) for n in MACHINES], products=[dict(name=n) for n in PRODUCTS],
             customers=[dict(name=n) for n in CUSTOMERS], work_orders=[dict(id=3, finished=False)],
             orders=[dict(id=i, status="open") for i in range(1, 61)],
             invoices=[dict(id=i, paid=False) for i in range(1, 11)])

# Exercise the real pipes and process cleanup with a deterministic, in-memory stand-in.
HELPER = """
import json, sys, time
mode = sys.argv[1]
if mode == "blocked":
    time.sleep(30)
if "--check" in sys.argv:
    print(json.dumps({"locales":["en-US"]}))
    sys.exit()
req = json.loads(sys.stdin.buffer.readline())
assert "Mill 2" in req["names"]
print(json.dumps({"text":"yes","final":False}), flush=True)
data = sys.stdin.buffer.read()
if mode == "crash":
    sys.exit(7)
if mode == "stall":
    time.sleep(30)
if mode == "bad":
    print("bad json")
elif mode != "partial":
    print(json.dumps({"text":"We have seven magnet workers left.", "final":True}))
"""


class ListeningTests(unittest.TestCase):
    def setUp(self):
        self.ears = listening.Listening(lambda: STATE)
        self.ears.kept = ["en-US"]
        self.mode = "ok"
        spawn = subprocess.Popen
        fake = patch.object(listening.subprocess, "Popen",
                            lambda argv, **kw: spawn([sys.executable, "-B", "-c", HELPER, self.mode, *argv[1:]], **kw))
        fake.start()
        self.addCleanup(fake.stop)
        self.addCleanup(self.ears.close)

    def start(self):
        return self.ears.hear({"start": True, "locale": "en-GB"})["id"]

    def test_live_and_final(self):
        ident = self.start()
        until = time.monotonic() + 2
        while not self.ears.hear({"id": ident})["text"] and time.monotonic() < until:
            time.sleep(.01)
        self.assertEqual(self.ears.hear({"id": ident, "sound": "AAAAAA=="})["text"], "yes")
        result = self.ears.hear({"id": ident, "end": True})
        self.assertTrue(result["final"])
        self.assertIn("magnet workers", result["first"])
        self.assertEqual(result["text"], "We have seven Magnetorquers left.")
        self.assertEqual(self.ears.meaning(result)["arguments"], dict(stock=7, product="Magnetorquer"))
        self.assertEqual(self.ears.meaning({"text": "stop all AI"})["kind"], "halt")
        self.assertFalse(self.ears.turns)

    def test_no_partial_approval_after_crash_timeout_or_invalid_response(self):
        with patch.object(listening, "TIMEOUT", .35):
            for self.mode in ("crash", "stall", "bad", "partial", "blocked"):
                with self.subTest(self.mode):
                    ident = self.start()
                    turn = self.ears.turns[ident]
                    started = time.monotonic()
                    with self.assertRaisesRegex(ValueError, "listening program"):
                        self.ears.hear({"id": ident, "end": True, "sound": base64.b64encode(bytes(400000))})
                    self.assertLess(time.monotonic() - started, 2)
                    self.assertIsNotNone(turn.child.poll())
                    self.assertFalse(self.ears.turns)

    def test_cancel_close_invalid_sound_and_expiration(self):
        ident = self.start()
        self.assertEqual(self.ears.hear({"id": ident, "cancel": True}), {"text": "", "final": True})
        with self.assertRaises(ValueError):
            self.ears.hear({"id": ident, "end": True})
        for data in ("???", "AQ=="):
            with self.assertRaises(ValueError):
                self.ears.hear({"id": self.start(), "sound": data})
            self.assertFalse(self.ears.turns)
        turn = self.ears.turns[self.start()]
        turn.began -= 200
        self.start()
        self.assertIsNotNone(turn.child.poll())
        self.ears.close()
        self.assertFalse(self.ears.turns)

    def test_readiness(self):
        self.ears.kept = None
        with patch.object(listening.sys, "platform", "darwin"), patch.object(listening, "EARS", Path(sys.executable)):
            self.mode = "blocked"
            with patch.object(listening, "TIMEOUT", .15):
                self.assertFalse(self.ears.ready()["ready"])
            self.mode = "ok"
            self.assertEqual(self.ears.ready()["locales"], ["en-US"])

    def test_alternatives(self):
        def pick(a, b, confidence=.58, other=.56):
            choices = [dict(text=a, confidence=confidence), dict(text=b, confidence=other)]
            return listening.corrected(a, [choices], listening.names(STATE))
        a, b = "Orders for Maridevan Satellites", "Orders for Meridian Satellites"
        self.assertEqual(pick(a, b), b)
        self.assertEqual(pick(a, b, .99), a)
        self.assertEqual(pick(a, b, other=.1), a)
        self.assertEqual(pick("Invoices for Vandard Radar", "Invoices for Vanguard Radar"), "Invoices for Vanguard Radar")
        for a, b in [("Stock mill 2", "Stop mill 2"), ("yesterday", "yes"), ("No", "Go"),
                     ("We have 7 magnet orcas left", "We have 8 Magnetorquers left"),
                     ("We have no magnet orcas left", "We have Magnetorquers left"),
                     ("Open Sunset", "Open Sun sensor"), ("Show Tern Aerospace", "Show Halcyon Orbital")]:
            self.assertEqual(pick(a, b), a)
        self.assertEqual(listening.spelling("Stop Mill 1 spindle 2 hot", STATE), "Stop Mill 1 spindle too hot")
        self.assertEqual(listening.spelling("Stop Mill 2 hot", STATE), "Stop Mill 2 hot")
        self.assertEqual(listening.spelling("Stock Mill 1", STATE), "Stock Mill 1")
        for t in ("We have 6 magnet talkers left", "We have 8 magnet orcas on hand", "Find star trekkers"):
            self.assertNotEqual(listening.spelling(t, STATE), t)
            self.assertEqual(voice.interpret(t, STATE, {}), voice.interpret(listening.spelling(t, STATE), STATE, {}))

    def test_ambiguous_or_unrelated(self):
        for t in ("New customer named Magnet Workers", "We have seven magnet workers left", "Ship order 49"):
            state = dict(STATE, products=STATE["products"] + [{"name": "Magnet workers"}])
            self.assertEqual(listening.spelling(t, state).casefold(), t.casefold())

    def test_held_out_text_keeps_actions(self):
        for phrase in HELD_OUT:
            restored = listening.spelling(phrase, STATE)
            self.assertEqual(action(phrase), action(restored), phrase)
            self.assertEqual(list(tokens(phrase)), list(tokens(restored)), phrase)


SUPPLIED = [
    "Stop mill two, spindle too hot", "Twelve good and one scrap on work order three",
    "Ship order forty eight", "We have seven magnetorquers left",
    "Show me the invoices for Meridian Satellites",
    "New order for Vanguard Radar, two star trackers and one sun sensor", "Who owes us money?",
]
HELD_OUT = [
    "Find Tern Aerospace", "List orders for Halcyon Orbital", "Show invoices for Polar Ground Stations",
    "Find Vanguard Radar", "Open Meridian Satellites", "Restart printer eight",
    "Stop laser four because the lens is cracked", "Resume lathe three",
    "We have eleven wiring harnesses on hand", "There are nine separation rings in stock",
    "Set stock for reaction wheel to fourteen", "Find the sun sensor",
    "Create an order for Tern Aerospace three reaction wheels", "Cancel order twenty six",
    "Mark invoice eight paid", "Open order nineteen", "Show late work orders",
    "Record five good parts on work order three", "Do not dispatch order sixteen",
    "What time is sunset?", "Show overdue invoices", "Never mind",
    "Move this window to the right", "How many customers do we have?",
]


def tokens(s):
    words = re.findall(r"[a-z]+|\d+", s.lower())
    while words:
        if words[0] in voice.SMALL + voice.TENS:
            n, used = voice.count(words)
            yield str(n)
            del words[:used]
        else:
            yield words.pop(0)


def distance(a, b):
    row = list(range(len(b) + 1))
    for i, ref in enumerate(a, 1):
        prior, row = row, [i]
        for j, word in enumerate(b, 1):
            row.append(min(prior[j] + 1, row[-1] + 1, prior[j-1] + (ref != word)))
    return row[-1]


def action(text):
    def fields(value):
        if isinstance(value, list):
            return [fields(item) for item in value]
        if isinstance(value, dict):
            return {k: fields(v) for k, v in value.items() if k not in ("text", "say", "heard")}
        return value
    return fields(voice.understand(text, STATE))


def metrics(rows):
    """Micro WER, exact entity mentions, full command mismatches including abstentions."""
    errors = total = hits = mentions = wrong = 0
    delay = []
    for reference, heard, ms in rows:
        a, b = list(tokens(reference)), list(tokens(heard))
        errors += distance(a, b)
        total += len(a)
        wrong += action(reference) != action(heard)
        for name in listening.names(STATE):
            pattern = r"\b" + " ".join(tokens(name)) + r"(?:es|s)?\b"
            if re.search(pattern, " ".join(a)):
                mentions += 1
                hits += bool(re.search(pattern, " ".join(b)))
        delay.append(ms)
    return dict(n=len(rows), wer=round(100*errors/total, 2), names=f"{hits}/{mentions}", wrong=wrong,
                p50=round(median(delay), 2), p95=round(sorted(delay)[math.ceil(.95*len(delay))-1], 2))


def fixtures(folder, ramdir):
    if folder:
        for i, ref in enumerate(SUPPLIED):
            for v in ("Samantha", "Daniel", "Rishi"):
                for noise in ("", "n"):
                    yield "supplied", ref, (folder / f"{i}{v}{noise}.raw").read_bytes()
    if ramdir:
        # say needs a seekable output. Use a RAM volume for these synthetic fixtures.
        with tempfile.TemporaryDirectory(dir=ramdir) as tmp:
            for i, ref in enumerate(HELD_OUT):
                for v in ("Samantha", "Daniel", "Rishi", "Karen"):
                    file = Path(tmp) / f"{i}{v}.aiff"
                    subprocess.run(["say", "-v", v, "-o", str(file), ref], check=True, timeout=15)
                    for noise in (False, True):
                        args = ["ffmpeg", "-v", "error", "-i", str(file)]
                        if noise:
                            args += ["-f", "lavfi", "-i", "anoisesrc=color=pink:amplitude=0.12:r=22050:seed=73",
                                     "-filter_complex", "[0][1]amix=duration=first:normalize=0"]
                        pcm = subprocess.check_output(args + ["-ar", "16000", "-ac", "1", "-f", "s16le", "-"], timeout=15)
                        if not pcm:
                            raise RuntimeError("Speech synthesis produced no samples.")
                        yield "held-out", ref, pcm
                    file.unlink()


def benchmark():
    """PYTHONPATH=. python3 -B tests/test_listening.py --benchmark --supplied DIR --ramdir RAM_VOLUME"""
    import argparse
    from collections import defaultdict

    parser = argparse.ArgumentParser()
    parser.add_argument("--benchmark", action="store_true")
    parser.add_argument("--supplied", type=Path, help="directory containing 0Samantha.raw etc.")
    parser.add_argument("--ramdir", type=Path, help="RAM volume for say's synthetic held-out fixtures")
    parser.add_argument("--before", default=".build/hear-base")
    parser.add_argument("--after", default=".build/hear-next")
    parser.add_argument("--paced", action="store_true", help="send frames at 1x speed for live latency")
    args = parser.parse_args()
    if not args.supplied and not args.ramdir:
        parser.error("Provide supplied recordings or a RAM volume.")
    modes = {
        "before": [args.before], "without names": [args.after, "--plain"],
        "with names": [args.after, "--plain"], "cold": [args.after, "--cold"],
        "prepared": [args.after], "dictation": [args.after, "--dictation"],
    }
    for mode, cmd in list(modes.items()):
        check = json.loads(subprocess.check_output(cmd + ["--check"], timeout=10))
        if "en-US" not in check.get("locales", []):
            print(mode, "unavailable", check, flush=True)
            del modes[mode]
    if not modes:
        raise SystemExit("No installed en-US transcriber accessible.")
    results, partial = defaultdict(list), defaultdict(list)
    spawn = subprocess.Popen
    for group, ref, pcm in fixtures(args.supplied, args.ramdir):
        for mode, cmd in modes.items():
            state = {} if mode == "without names" else STATE
            start = time.perf_counter()
            with patch.object(listening.subprocess, "Popen", lambda argv, **kw: spawn(cmd, **kw)):
                turn = listening.Turn("en-US", state)
            first = None
            try:
                for i in range(0, len(pcm), 3200):
                    chunk = pcm[i:i+3200]
                    if args.paced:
                        time.sleep(max(0, start + (i+len(chunk))/32000 - time.perf_counter()))
                    turn.write(chunk)
                    if turn.text and first is None:
                        first = round((time.perf_counter()-start)*1000)
                end = time.perf_counter()
                picked = turn.end()
                delay = (time.perf_counter()-end)*1000
                results[group, mode].append((ref, turn.text, delay))
                if first is not None:
                    partial[group, mode].append(first)
                if mode in ("prepared", "dictation"):
                    out = listening.spelling(picked, STATE)
                    results[group, mode+" rescored"].append((ref, out, (time.perf_counter()-end)*1000))
            finally:
                turn.close()
    for key, rows in results.items():
        first = partial[key]
        print(*key, "paced" if args.paced else "batch", metrics(rows),
              "partial count", len(first), "first p50", median(first) if first else None)


class Model:
    """Stands in for the speech model, so that no download is needed to test what is done with it."""
    SPEAKS = {"de", "en"}

    def __init__(self, there=True):
        self.there, self.ready, self.got = there, False, None

    def here(self):
        return self.there

    def fits(self):
        return ""

    def warm(self):
        self.ready = True

    def wait(self, seconds):
        return self.ready

    def final(self, sound, language, seconds=None):
        self.got = (len(sound), language)
        return "How many star trackers are left?"


class WithoutApple(unittest.TestCase):
    def setUp(self):
        patched = patch.object(listening, "EARS", Path("/nonexistent/hear"))
        patched.start()
        self.addCleanup(patched.stop)

    def test_the_model_writes_it_down_when_they_stop(self):
        model = Model()
        ears = listening.Listening(lambda: STATE, model)
        self.assertEqual(ears.ready(), {"ready": True, "locales": ["de", "en"], "accurate": False, "live": False})
        turn = ears.hear({"start": True, "locale": "en-US"})
        self.assertFalse(turn["live"])
        sound = base64.b64encode(bytes(3200)).decode()
        self.assertEqual(ears.hear({"id": turn["id"], "sound": sound})["text"], "")
        said = ears.hear({"id": turn["id"], "sound": sound, "end": True})
        self.assertTrue(said["final"])
        self.assertIn("star trackers", said["text"])
        self.assertEqual(model.got, (6400, "en"))
        self.assertEqual(ears.turns, {})

    def test_without_the_model_it_says_what_to_do(self):
        with patch.object(listening.sys, "platform", "linux"):
            can = listening.Listening(lambda: STATE, Model(there=False)).ready()
        self.assertFalse(can["ready"])
        self.assertIn("hear me better", can["why"])


if __name__ == "__main__":
    benchmark() if "--benchmark" in sys.argv else unittest.main()
