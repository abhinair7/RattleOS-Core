"""The open models that an owner can add: nothing comes before a yes, only the tested files stay, and Mello goes on without them.
For hearing, a yes to a change is never made up. For forecasts, the plan is there at once and is made again when they are known."""
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from apps import business
from infra import install
from launcher import better, foresight, listening, office, specialist
from launcher.desk import Desk
from launcher.named import named
from launcher.supply import Supply
from tests.test_desk import Policy

NAMES = ["Hallgrim Steel", "Voss Castings", "Meridian Fasteners", "Undine Hotels", "Torque sensor", "Valve manifold", "Mill 2", "Fisher", "Reaction wheel", "Online Metals"]
STAND_IN = """
import json, sys, time
print(json.dumps({"ready": True}), flush=True)
while line := sys.stdin.buffer.readline():
    ask = json.loads(line); sound = sys.stdin.buffer.read(ask["size"])
    if sound[:1] == b"x": sys.exit(3)
    if sound[:1] == b"s": time.sleep(30)
    print(json.dumps({"text": " Halgrim Steele, " + ask["language"]}), flush=True)
"""
# Says for each stretch what the weeks before it needed on average.
FORETELLS = """
import json, sys
print(json.dumps({"ready": True}), flush=True)
while line := sys.stdin.buffer.readline():
    asks = json.loads(sys.stdin.buffer.read(json.loads(line)["size"]))
    print(json.dumps({"said": [[sum(a["weeks"][:k]) / k * ahead] * many for a in asks for k, ahead, many in a["of"]]}), flush=True)
"""


class Names(unittest.TestCase):
    def test_a_name_is_put_right(self):
        for heard, meant in (("Did Halgrim Steele send the 40 torque censors?", "Did Hallgrim Steel send the 40 torque sensors?"), ("Ask Vos Castings about it.", "Ask Voss Castings about it."),
                             ("Meridian Fastners' prices went up.", "Meridian Fasteners' prices went up."), ("What is Halgrim Steele's number?", "What is Hallgrim Steel's number?")):
            self.assertEqual(named(heard, NAMES), meant)

    def test_everything_else_stays(self):
        for said in ("Setup starts each one through the gate and asks for a key.", "It requires a separate user action.", "Fisher's exact test says so.", "Ship order 14 to the fishers.", "Yes.", "No, don't.",
                     "Add a customer called Halgrim Steele.", "Restart mill 3.", "The model leaves out what is only named once."):
            self.assertEqual(named(said, NAMES), said)

    def test_two_names_that_are_as_close(self):
        self.assertEqual(named("Call Norden Steal.", ["Norden Steel", "Norden Stead"]), "Call Norden Steal.")


class Agreed(unittest.TestCase):
    def test_a_yes_needs_both_and_a_no_only_one(self):
        for first, second, stands in (("Yes, do it.", "Yes, Jewish.", "Yes, do it."), ("No.", "Know.", "No."), ("Guess.", "Yes.", "Guess."), ("No, it does.", "No, don't.", "No, don't."), ("", "Stop.", "Stop."),
                                      ("", "Yes.", ""), ("", "Thank you.", ""), ("Did home grim pay?", "Did Hallgrim pay?", "Did Hallgrim pay?")):
            self.assertEqual(listening.agreed(first, second), stands, (first, second))


class Sentences(unittest.TestCase):
    def test_who_asks_for_it(self):
        for text in ("Hear me better", "Can you hear me better?", "Why don’t you understand me?", "You keep mishearing me.", "use whisper for voice", "Turn off the better hearing", "get better ears"):
            self.assertTrue(better.asked(text), text)
        for text in ("I hear the market is better", "Order better steel", "You did not ship order 14", "Remove the better offer", "What do you hear from Voss Castings?"):
            self.assertIsNone(better.asked(text), text)
        for text in ("Forecast better", "Use Chronos", "Can you make better forecasts?", "improve the forecast", "Remove Chronos", "predict demand better"):
            self.assertTrue(foresight.asked(text), text)
        for text in ("What is the forecast for titanium?", "Order better steel", "Add a customer called Chronos", "Better call Voss Castings"):
            self.assertIsNone(foresight.asked(text), text)


class Getting(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tools, self.asked, self.whole = Path(folder.name) / "tools", [], b"one file of the model" * 100
        self.files = {"model.safetensors": (len(self.whole), hashlib.sha256(self.whole).hexdigest())}
        self.better = better.Better(self.tools)
        self.addCleanup(self.better.close)
        for what in (patch.object(better.Better, "FILES", self.files), patch.object(specialist.Specialist, "fits", classmethod(lambda cls: "")), patch.object(specialist.urllib.request, "urlopen", self.open),
                     patch.object(install, "install", self.install), patch.object(specialist.Specialist, "warm", lambda self: None)):
            what.start()
            self.addCleanup(what.stop)
        self.sent, self.wait = self.whole, None

    def install(self, folder, name):
        if install.installed(folder, name):
            return
        place = Path(folder) / name
        (place / "bin").mkdir(parents=True)
        (place / "bin/python").symlink_to(sys.executable)
        (place / "installed").write_text(install.lock(name))

    def open(self, ask, timeout):
        self.asked.append((ask.full_url, ask.headers.get("Range")))
        at = int((ask.headers.get("Range") or "bytes=0-")[6:-1])
        answer = io.BytesIO(self.sent[at:])
        answer.status = 206 if at else 200
        if self.wait:
            self.wait.wait(5)
        return answer

    def done(self):
        until = time.monotonic() + 5
        while self.better.view()["state"] == "getting" and time.monotonic() < until:
            time.sleep(.01)
        return self.better.view()

    def test_nothing_comes_before_it_is_asked_for(self):
        self.assertEqual(self.better.do({"do": "view"})["state"], "none")
        self.better.close()
        self.assertEqual((self.asked, self.tools.exists()), ([], False))

    def test_it_comes_is_checked_and_goes_again(self):
        self.better.do({"do": "get"})
        self.assertEqual(self.done()["state"], "here")
        self.assertTrue(self.asked[0][0].startswith("https://huggingface.co/CohereLabs/cohere-transcribe-2.0-nano/resolve/d99838e261282b5198596c33d7a106ca66230ff0/"))
        self.better.do({"do": "remove"})
        self.assertEqual((self.better.view()["state"], list(self.tools.glob("specialists/*")), (self.tools / "models").exists()), ("none", [], False))

    def test_what_two_of_them_share_stays_for_the_other(self):
        self.better.do({"do": "get"})
        whole = self.done()["size"]
        other = foresight.Foresight(self.tools)
        self.addCleanup(other.close)
        with patch.object(foresight.Foresight, "FILES", self.files):
            self.assertEqual(other.view()["size"], len(self.whole))  # Only its own files are left to get.
            other.do({"do": "get"})
            until = time.monotonic() + 5
            while other.view()["state"] == "getting" and time.monotonic() < until:
                time.sleep(.01)
            self.better.do({"do": "remove"})
            self.assertEqual((other.view()["state"], self.better.view()["state"], whole), ("here", "none", len(self.whole)))
            other.do({"do": "remove"})
        self.assertFalse((self.tools / "models").exists())

    def test_another_file_is_thrown_away(self):
        self.sent = self.whole[:-1] + b"!"
        self.better.do({"do": "get"})
        got = self.done()
        self.assertEqual(got["state"], "failed")
        self.assertIn("isn’t the file that was tested", got["why"])
        self.assertEqual(list((self.tools / "specialists/hearing").iterdir()), [])

    def test_it_goes_on_where_it_stopped(self):
        self.sent = self.whole[:700]
        self.better.do({"do": "get"})
        self.assertEqual(self.done()["state"], "failed")
        self.sent = self.whole
        self.better.do({"do": "get"})
        self.assertEqual((self.done()["state"], self.asked[-1][1]), ("here", "bytes=700-"))

    def test_a_pause_in_talking_does_not_stop_the_download(self):
        self.wait = threading.Event()
        self.better.do({"do": "get"})
        self.better.rest()
        self.wait.set()
        self.assertEqual(self.done()["state"], "here")

    def test_what_changed_afterwards_is_not_used(self):
        self.better.do({"do": "get"})
        self.assertEqual(self.done()["state"], "here")
        (self.tools / "specialists/hearing/tested").write_text("something else")
        self.assertEqual(self.better.view()["state"], "none")


class Using(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.program, self.cells = Path(folder.name) / "final.py", []
        self.program.write_text(STAND_IN)
        self.better = better.Better(Path(folder.name) / "tools")
        self.addCleanup(self.better.close)

        def wrap(held, argv, own):
            self.cells.append(held)
            return [sys.executable, *argv[1:]]
        for what in (patch.object(better.Better, "PROGRAM", self.program), patch.object(specialist.cell, "wrap", wrap), patch.object(better.Better, "here", lambda self: True)):
            what.start()
            self.addCleanup(what.stop)
        self.wake()

    def wake(self):
        self.better.warm()
        until = time.monotonic() + 10
        while (self.better.starting or not self.better.ready) and time.monotonic() < until:
            time.sleep(.01)

    def test_it_writes_and_has_no_network(self):
        self.assertEqual(self.better.final(b"a" * 6400, "de-DE"), "Halgrim Steele, de")
        self.assertEqual((self.cells[0]["net"], self.cells[0]["write"]), (False, []))

    def test_a_language_it_does_not_know_and_too_little_sound(self):
        self.assertIsNone(self.better.final(b"a" * 6400, "hi-IN"))
        self.assertIsNone(self.better.final(b"a" * 100, "en-US"))

    def test_when_it_stops_nobody_waits_and_it_wakes_again(self):
        self.assertIsNone(self.better.final(b"x" * 6400, "en-US"))
        self.assertIsNone(self.better.child)
        self.wake()
        self.assertEqual(self.better.final(b"a" * 6400, "en-US"), "Halgrim Steele, en")

    def test_what_started_it_stays_while_it_runs(self):
        """On Linux the cell ends with the thread that started it, so that thread may not end first."""
        time.sleep(.2)
        self.assertTrue(self.better.starter.is_alive())
        self.better.rest()
        self.better.starter.join(5)
        self.assertFalse(self.better.starter.is_alive())

    def test_when_it_is_slow_it_is_ended(self):
        began = time.monotonic()
        self.assertIsNone(self.better.final(b"s" * 6400, "en-US"))
        self.assertLess(time.monotonic() - began, 4)
        self.assertIsNone(self.better.child)


class Planning(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.place = Path(folder.name)
        self.program = self.place / "foretell.py"
        self.program.write_text(FORETELLS)
        business.start(self.place / "company.sqlite", "Orion", "EUR", "19", True)
        self.model, self.on = foresight.Foresight(self.place / "tools"), True
        self.addCleanup(self.model.close)
        for what in (patch.object(foresight.Foresight, "PROGRAM", self.program), patch.object(specialist.cell, "wrap", lambda held, argv, own: [sys.executable, *argv[1:]]), patch.object(foresight.Foresight, "here", lambda _: self.on)):
            what.start()
            self.addCleanup(what.stop)
        self.supply = Supply(self.place / "company.sqlite", self.place, None, self.model)

    def settled(self):
        until = time.monotonic() + 20
        while (said := self.supply.view())["coming"] and time.monotonic() < until:
            time.sleep(.02)
        return said

    def test_the_plan_is_there_at_once_and_is_made_again_when_the_forecasts_are_known(self):
        self.on = False
        plain = self.supply.view()
        self.assertEqual((plain["coming"], plain["other"], self.model.child), (False, None, None))
        self.on = True
        first = self.supply.view()
        self.assertEqual((first["coming"], first["materials"]), (True, plain["materials"]))
        after = self.settled()
        self.assertEqual((after["coming"], after["other"]["materials"]), (False, 16))
        self.supply.key = None
        self.assertFalse(self.supply.view()["coming"])  # What it said before is still known.
        self.on = False
        self.assertEqual(self.supply.view()["materials"], plain["materials"])

    def test_if_it_stops_the_plan_stays(self):
        self.program.write_text("import json; print(json.dumps({'ready': True}), flush=True)")
        first, after = self.supply.view(), self.settled()
        self.assertEqual((after["coming"], after["other"], after["materials"]), (False, None, first["materials"]))

    def test_an_answer_of_the_wrong_length_is_not_used(self):
        self.program.write_text(FORETELLS.replace("* many", "* 3"))
        self.supply.view()
        self.assertIsNone(self.settled()["other"])
        self.assertEqual(self.model.kept, {})


class Kept(unittest.TestCase):
    def test_every_package_has_a_hash_and_a_kit_does_not_offer_it(self):
        lines = (install.LOCKS / "models.txt").read_text().split("\n")
        self.assertTrue(all("==" in x or x.strip().startswith("--hash=sha256:") for x in lines if x.strip() and not x.startswith("#")))
        self.assertNotIn("models", install.CARRIED)

    def test_on_arm_linux_hearing_runs_and_takes_the_build_for_the_processor_alone(self):
        memory = {"SC_PAGE_SIZE": 4096, "SC_PHYS_PAGES": 2 * 2**20}  # 8 GB
        with patch.object(install, "system", lambda: "linux_arm64"), patch.object(specialist.os, "sysconf", memory.get):
            with patch.object(specialist.cell, "kind", lambda: "bubblewrap"):
                self.assertEqual(better.Better.fits(), "")
                self.assertIn("Apple silicon", foresight.Foresight.fits())  # It was never tried there.
            with patch.object(specialist.cell, "kind", lambda: None):
                self.assertIn("bubblewrap", better.Better.fits())
            there = install.wanted("models")
        self.assertRegex(there, r"(?m)^torch @ https://download-r2\.pytorch\.org/whl/cpu/torch-2\.16\.0%2Bcpu-\S+aarch64\.whl --hash=sha256:[0-9a-f]{64}$")
        self.assertNotIn("torch==", there)
        self.assertEqual(there.count("=="), len([x for x in (install.LOCKS / "models.txt").read_text().split("\n") if "==" in x]) - 1)
        with patch.object(install, "system", lambda: "darwin_arm64"):
            self.assertEqual(install.wanted("models"), (install.LOCKS / "models.txt").read_text())


class Wired(unittest.TestCase):
    def test_the_owner_is_offered_it_and_what_is_heard_goes_through_it(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        desk = Desk(Path(folder.name).resolve() / "company", Policy(True), list, None)
        self.addCleanup(desk.close)
        desk.start({"name": "Sample", "sample": False})
        self.assertEqual(office.do(desk, {"do": "ask", "text": "Hear me better", "room": None})["specialist"], "hearing")
        self.assertEqual(office.do(desk, {"do": "ask", "text": "Forecast better", "room": None})["specialist"], "foresight")
        self.assertIs(desk.ears.better, desk.better)
        self.assertIs(desk.supply.foresight, desk.foresight)

    def test_the_final_text_is_the_better_one_with_the_names_put_right(self):
        class Fake:
            ready, given = True, []

            def final(self, sound, language):
                self.given.append((bytes(sound), language))
                return "Did Halgrim Steele pay?"
        turn = object.__new__(listening.Turn)
        turn.better, turn.sound, turn.locale, turn.words, turn.end = Fake(), bytearray(b"abc"), "en-US", NAMES, lambda: "Did home grim pay?"
        self.assertEqual(turn.whole(), "Did Hallgrim Steel pay?")
        self.assertEqual(Fake.given, [(b"abc", "en-US")])
        turn.better.ready = False
        self.assertEqual(turn.whole(), "Did home grim pay?")


if __name__ == "__main__":
    unittest.main()
