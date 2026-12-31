"""One click on a service: its own page, and then Mello reads there. What it may do without asking, how it stays in, and how it leaves."""
from pathlib import Path
import tempfile
import time
import types
import unittest
from unittest import mock

from infra import vault
from launcher import connections, entry, erp, services
from launcher.policy import HOST, Policy
from tests import test_entry

TOOLS = {"search": {"mode": "ask", "pin": "p", "reads": True, "about": ""}, "write_page": {"mode": "ask", "pin": "q", "reads": False, "about": ""}}


class Chain:
    """The macOS keychain, which takes a line of a limited length."""

    def __init__(self):
        self.held = {}

    def run(self, words, text=None):
        done = lambda code=0, out="": types.SimpleNamespace(returncode=code, stdout=out)  # noqa: E731
        if text:
            if len(text) > 4096:
                return done(1)
            _, _, _, _, _, name, _, secret = text.split()
            self.held[name] = bytes.fromhex(secret).decode()
            return done()
        name = words[words.index("-a") + 1]
        if words[1].startswith("delete"):
            return done(0 if self.held.pop(name, None) else 1)
        return done(0, self.held[name] + "\n") if name in self.held else done(44)


class Kept(unittest.TestCase):
    def setUp(self):
        self.chain = Chain()
        for patch in (mock.patch.object(vault, "run", self.chain.run), mock.patch.object(vault.sys, "platform", "darwin")):
            patch.start()
            self.addCleanup(patch.stop)

    def test_a_long_key_is_kept_in_parts_and_leaves_nothing_behind(self):
        long, longer = "a" * 4000 + "b" * 100, "c" * 9000
        vault.put("t/x/KEY", long)
        self.assertEqual((vault.get("t/x/KEY"), len(self.chain.held)), (long, 4))
        vault.put("t/x/KEY", longer)
        self.assertEqual((vault.get("t/x/KEY"), len(self.chain.held)), (longer, 7))
        vault.put("t/x/KEY", "short")
        self.assertEqual(self.chain.held, {"t/x/KEY": "short"})
        vault.put("t/x/KEY", long)
        part = next(k for k in self.chain.held if k.endswith(".1"))
        self.chain.held[part] = self.chain.held[part][:-1] + "z"
        self.assertRaisesRegex(ValueError, "isn't whole", vault.get, "t/x/KEY")
        vault.drop("t/x/KEY")
        self.assertEqual(self.chain.held, {})
        self.assertRaises(ValueError, vault.put, "t/x/KEY", "a" * (vault.LONGEST + 1))


@unittest.skipUnless(HOST.is_file(), "needs the policy host")
class OneClick(test_entry.Somewhere):
    def setUp(self):
        super().setUp()
        folder, self.chain = tempfile.TemporaryDirectory(), Chain()
        self.addCleanup(folder.cleanup)
        home = Path(folder.name).resolve()
        for patch in (mock.patch.object(vault, "run", self.chain.run), mock.patch.object(vault.sys, "platform", "darwin"),
                      mock.patch.object(services, "ALL", [{"id": "notes", "name": "Notes", "about": "Pages", "target": f"{self.root}/mcp", "work": "manager"}])):
            patch.start()
            self.addCleanup(patch.stop)
        self.links = connections.Connections(home, "notes", Policy(True), lambda *_: None, lambda: False)
        self.links.check = self.offered
        self.all = services.Services(self.links)
        self.all.show, self.service.long = self.person(), 3000

    def offered(self, body):
        with self.links.lock:
            held = self.links.load()
            self.links.one(held, body["id"]).update(state="ready", tools={k: dict(v) for k, v in TOOLS.items()})
            self.links.write(held)

    def wait(self):
        until = time.monotonic() + 15
        while self.all.now["state"] in ("open", "look") and time.monotonic() < until:
            time.sleep(.05)
        return self.all.view()

    def test_one_click_and_it_reads_but_asks_before_it_writes(self):
        self.all.do({"do": "start", "id": "notes"})
        said = self.wait()
        self.assertEqual((said["now"]["state"], said["services"][0]["state"]), ("in", "ready"), said["now"])
        c = self.links.load()["connections"][0]
        self.assertEqual((c["apps"], c["tools"]["search"]["mode"], c["tools"]["write_page"]["mode"]), (["assistant"], "allow", "ask"))
        self.assertEqual(vault.get(c["secrets"]["RATTLEOS_KEY"]), "a1" + "x" * 3000)
        seen = str(self.links.view()) + self.links.file.read_text()
        self.assertFalse([word for word in ("xxxx", "r1") if word in seen])
        self.assertNotIn("r1", str(self.links.route(c, self.links.load())))  # Whoever uses the connection can't renew it.

    def test_it_renews_in_time_and_leaves_nothing_when_it_goes(self):
        self.all.do({"do": "start", "id": "notes"})
        self.wait()
        self.all.renew()
        key = self.links.load()["connections"][0]["secrets"]["RATTLEOS_KEY"]
        self.assertTrue(vault.get(key).startswith("a1"))
        with mock.patch.object(entry, "EARLY", 4000):
            self.all.renew()
        self.assertTrue(vault.get(key).startswith("a2"))
        vault.put(self.links.load()["connections"][0]["signin"]["again"], "old")
        with mock.patch.object(entry, "EARLY", 4000):
            self.all.renew()
        c = self.links.load()["connections"][0]
        self.assertEqual((c["state"], c["said"][:13]), ("failed", "Sign in again"))
        self.links.forget(c)
        self.assertEqual(self.chain.held, {})

    def test_a_no_there_leaves_nothing_here(self):
        self.all.show = self.person(code=None, error="access_denied")
        self.all.do({"do": "start", "id": "notes"})
        self.assertIn("said no", self.wait()["now"]["say"])
        self.assertEqual((self.links.load()["connections"], self.chain.held), ([], {}))
        self.assertRaises(ValueError, self.all.do, {"do": "start", "id": "elsewhere"})

    def test_what_nobody_can_sign_in_to_is_said(self):
        self.assertEqual(services.asked("Connect my Notes")["act"]["body"], {"do": "start", "id": "notes"})
        self.assertIn("not registered yet", services.asked("sign in to Gmail")["more"])
        self.assertIsNone(services.asked("Connect the pump to the tank"))
        self.assertEqual((erp.asked("Connect our ERP")["erp"], erp.asked("connect Odoo")["erp"]), ("", "odoo"))
        self.assertIn("yet", erp.asked("Connect NetSuite")["say"])
        self.assertEqual([erp.asked(f"Connect our {w}")["erp"] for w in ("SAP", "SAP S/4HANA", "Salesforce")], ["sap", "sap", "salesforce"])


if __name__ == "__main__":
    unittest.main()
