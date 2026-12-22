"""What the desktop suggests for a problem, and the computer's own controls. No command runs here."""

import json
import unittest
from unittest.mock import patch

from launcher import advice, controls
from launcher.solve import APPROACHES, FACTS, WEIGHTS, solve

EXPECTED = {
    "Mill 2 keeps stopping and nobody knows why": "agent",
    "Every morning someone copies orders from emails into our ERP": "workflow",
    "Suppliers keep calling to ask when we will pay them": "webpage",
    "Customers want to see where their order is": "webpage",
    "Our ERP has to send finished quantities to the customer's system": "api",
    "Operators write scrap counts on paper": "app",
    "I want to ask questions about our ERP data": "mcp",
    "We track tool calibration in a spreadsheet": "app",
    "Alert the shift lead when oven temperature drifts": "workflow",
    "Figure out why scrap went up last month": "agent",
    "Purchase orders arrive as PDFs and we retype them": "workflow",
    "Sync work orders between our MES and SAP": "api",
}


class Solve(unittest.TestCase):
    def test_factory_problems(self):
        for problem, wanted in EXPECTED.items():
            with self.subTest(problem):
                found = solve(problem)
                self.assertEqual(found["ranked"][0]["id"], wanted, (found["facts"], [(r["id"], r["fit"]) for r in found["ranked"]]))
                self.assertTrue(found["ranked"][0]["why"])

    def test_a_correction_changes_the_answer(self):
        problem = "Operators write scrap counts on paper"
        first = solve(problem)
        self.assertNotIn("goal", first["guessed"])
        self.assertIn("when", first["guessed"])
        again = solve(problem, {"who": "systems", "when": "repeat"})
        self.assertEqual(again["ranked"][0]["id"], "api")
        self.assertNotIn("when", again["guessed"])
        for bad in ({"who": "nobody"}, {"other": "team"}):
            with self.assertRaises(ValueError):
                solve(problem, bad)
        for text in ("", "  ", None, "x" * 4001):
            with self.assertRaises(ValueError):
                solve(text)

    def test_every_choice_counts_and_every_job_exists(self):
        self.assertEqual({(key, choice) for key, _, choices in FACTS for choice, _, _ in choices}, set(WEIGHTS))
        self.assertLessEqual({about["job"] for about in APPROACHES.values()}, {job["id"] for job in advice.JOBS})
        json.dumps(solve("anything at all"))


class Controls(unittest.TestCase):
    def test_only_known_values_reach_a_command(self):
        with patch.object(controls, "run") as run, patch.object(controls, "read", return_value={}), patch.object(controls, "MAC", True), patch.object(controls, "wifi_port", return_value="en0"):
            for body in ({"what": "volume", "value": "50; ls"}, {"what": "volume", "value": 101}, {"what": "volume", "value": True}, {"what": "wifi", "value": "off"}, {"what": "settings", "value": "file:///"}, {"what": "shell"}, {}):
                with self.assertRaises(ValueError):
                    controls.change(body)
            run.assert_not_called()
            controls.change({"what": "volume", "value": 40})
            self.assertIn("set volume output volume 40", run.call_args[0])
            controls.change({"what": "wifi", "value": False})
            self.assertEqual(run.call_args[0], ("networksetup", "-setairportpower", "en0", "off"))

    def test_what_the_computer_says(self):
        said = {"networksetup": "Hardware Port: Wi-Fi\nDevice: en0\nWi-Fi Power (en0): On\n", "osascript": "output volume:61, input volume:50, alert volume:100, output muted:false", "pmset": " -InternalBattery-0 (id=1)\t78%; discharging; 2:44"}
        with patch.object(controls, "MAC", True), patch.object(controls, "ask", side_effect=lambda *words, **_: said.get(words[0])):
            self.assertEqual(controls.read(), {"wifi": {"on": True, "switch": True}, "bluetooth": None, "sound": {"volume": 61, "muted": False}, "battery": {"percent": 78, "charging": False}})

    def test_accounts_name_nobody(self):
        with patch.object(controls.shutil, "which", return_value="/bin/x"), patch.object(controls, "ask", return_value='{"loggedIn": true, "email": "a@b.example"}'):
            self.assertEqual(controls.accounts(), {"claude": "in", "github": "in", "icons": {}})
            with self.assertRaises(ValueError):
                controls.sign_in({"id": "gmail; ls"})


if __name__ == "__main__":
    unittest.main()
