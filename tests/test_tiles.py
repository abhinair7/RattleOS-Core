"""One tap brings at most eight tiles, each a question that the records answer. And whoever opens Mello is welcomed by voice."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

from launcher import gateway, listening, office
from launcher.desk import Desk
from launcher.policy import Policy

PAGE = Path(__file__).resolve().parents[1] / "launcher/page"
STAGE = """const h = () => ({}), icon = p => p, S = {}, store = {}, localStorage = { setItem: (k, v) => { store[k] = v; }, getItem: k => store[k] }, sessionStorage = localStorage, sight = {}, move = () => {}, label = () => {}, window = {}, document = { addEventListener() {} };
globalThis.addEventListener = () => {}; const plainly = t => t.toLowerCase().replace(/[’']/g, '').replace(/[^\\p{L}\\p{N} ]+/gu, ' ').replace(/\\s+/g, ' ').trim();
"""


@unittest.skipUnless(shutil.which("node"), "needs node")
class Tiles(unittest.TestCase):
    def js(self, body):
        code = STAGE + (PAGE / "tiles.js").read_text() + f"\nconsole.log(JSON.stringify({body}));"
        return json.loads(subprocess.run(["node", "-"], input=code, capture_output=True, text=True, check=True, timeout=20).stdout)

    def test_only_what_the_company_has(self):
        full = [{"id": i, "count": 5} for i in ("order", "customer", "product", "material", "machine", "job", "purchase", "supplier", "invoice", "person", "leave")]
        self.assertEqual(len(self.js(f"tilesOf({json.dumps(full)})")), 7)  # With "Everything" these are eight, two rows of four.
        shop = [{"id": "order", "count": 3}, {"id": "machine", "count": 0}, {"id": "invoice", "count": 2, "waits": "2 overdue"}]
        self.assertEqual([(t["name"], t["waits"]) for t in self.js(f"tilesOf({json.dumps(shop)})")], [("Orders", 0), ("Money", 2)])

    def test_what_waits_is_asked_first(self):
        ask = lambda waits: self.js(f"tilesOf([{{id: 'machine', count: 8, waits: {json.dumps(waits)}}}])[0].ask")  # noqa: E731
        self.assertEqual(ask("1 stopped"), "Which machines are stopped?")
        self.assertEqual(ask(None), "Which machine stops most?")

    def test_the_welcome_says_good_day_once(self):
        self.assertEqual(self.js("greeting('3 orders can ship now.', 9)"), "Good morning. 3 orders can ship now.")
        self.assertEqual(self.js("greeting('Good evening. 3 orders can ship now.', 20)"), "Good evening. 3 orders can ship now.")

    def test_be_quiet_holds(self):
        self.assertEqual(self.js("[voiced('Be quiet.'), store.speak]"), ["All right. From now on I only write.", "off"])
        self.assertEqual(self.js("[voiced('Talk to me again'), store.speak]"), ["Gladly. I\u2019ll speak again.", "on"])
        self.assertEqual(self.js("voiced('Be quiet about the price with Halcyon')"), "")


class Aloud(unittest.TestCase):
    def test_what_it_says_is_words_and_never_an_order(self):
        with mock.patch.object(listening.subprocess, "Popen") as started, mock.patch.object(listening.sys, "platform", "darwin"), mock.patch.object(listening.os, "access", return_value=True):
            started.return_value.returncode = 0
            self.assertEqual(listening.aloud({"text": "-o /tmp/x [[volm 1]] Good evening. " + "a" * 500}), {"said": True})
            self.assertEqual(started.call_args[0][0], [listening.SAY, "-f", "-"])  # The words go in through a pipe, so none of them can be an option.
            said = started.return_value.communicate.call_args[0][0].decode()
            self.assertNotIn("[[", said)
            self.assertLessEqual(len(said), 300)
            listening.aloud({})
            started.return_value.terminate.assert_called_once()

    def test_without_a_voice_it_says_so(self):
        with mock.patch.object(listening.sys, "platform", "linux"):
            self.assertEqual(listening.aloud({"text": "Good evening."}), {"said": False})


class Asked(unittest.TestCase):
    def test_the_records_answer_every_tile(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(gateway, "PROFILES", Path(folder) / "profiles"):
            desk = Desk(Path(folder) / "home", Policy(True), lambda: [], lambda model: None)
            desk.start({"name": "Orion", "sample": True})
            asked = re.findall(r"'([A-Z][^']+\?)'", (PAGE / "tiles.js").read_text().split("const ALL")[0])
            self.assertGreaterEqual(len(asked), 7)
            for text in asked:
                a = office.do(desk, {"do": "ask", "text": text})
                self.assertTrue(a.get("say") or desk.say({"text": text}).get("say"), text)


if __name__ == "__main__":
    unittest.main()
