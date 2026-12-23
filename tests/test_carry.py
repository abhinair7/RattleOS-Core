"""Rows dropped on another window: private ones never reach a model somewhere else, whatever the page says."""

import io
from pathlib import Path
from unittest import mock

from launcher.flows import strings
from tests import test_documents


class Carry(test_documents.Case):
    def test_the_kernel_decides_where_rows_may_go(self):
        near, away = (self.desk.carry({"from": "orders", "model": m}) for m in ("here", "away"))
        self.assertTrue(all(x["ok"] for x in near.values()), near)
        self.assertIn("once you agree", away["assistant"]["why"])
        private = self.desk.carry({"from": "bases", "model": "away"})
        self.assertEqual({x["why"] for x in private.values()}, {"Stays on this computer"})
        self.desk.models = lambda: [{"id": "away", "label": "Away", "cloud": True}]
        self.assertFalse(self.desk.carry({"from": "documents", "model": "away"})["assistant"]["ok"])

    def test_what_uses_the_rows_checks_again(self):
        self.desk.carried({"from": ["orders"]}, True)
        self.desk.carried({"from": ["bases"]}, False)
        with self.assertRaisesRegex(ValueError, "stays on this computer"):
            self.desk.carried({"from": ["orders", "bases"]}, True)
        with self.assertRaises(ValueError):
            self.desk.carried({"from": "bases"}, True)
        with self.assertRaisesRegex(ValueError, "stay on this computer"):
            self.desk.ask({"text": "Sum it", "model": "away", "consent": True, "screen": {"window": "bases", "name": "Databases", "text": "a", "picked": ""}})

    def test_a_private_part_of_an_open_window(self):
        row = "Contract with Meridian\tDocument"
        self.assertTrue(self.desk.carry({"from": "private", "text": row, "model": "away"})["assistant"]["ok"])  # A model that runs here may.
        with self.assertRaisesRegex(ValueError, "stays on this computer"):
            self.desk.carried({}, True, row)
        with self.assertRaisesRegex(ValueError, "stays? on this computer"):
            self.desk.ask({"text": "Sum it", "model": "away", "consent": True, "screen": {"window": "data", "private": True, "name": "Company data", "text": "Another line that nobody dropped", "picked": ""}})
        self.desk.documents.add("terms.txt", io.BytesIO(b"Payment within 30 days."), 23)
        screen = self.desk.screen({"window": "data", "private": True, "name": "Company data", "text": row, "picked": ""})
        self.assertEqual(len(self.desk.shows(screen)), 1)  # The catalog names documents, so what is said about it goes with them.
        self.assertTrue(self.desk.inner(screen))
        self.assertFalse(self.desk.inner({**screen, "private": False}))

    def test_a_workflow_keeps_the_label_of_private_rows(self):
        with self.assertRaisesRegex(ValueError, "stays on this computer"):  # Also once their text was rewritten.
            self.desk.carried({"from": ["orders", "private"]}, True, "Something else entirely")
        for page in ("flows", "agents"):
            self.assertNotRegex((Path(__file__).parents[1] / f"launcher/page/{page}.js").read_text(), r"from = \[[^\]]*d\.from")

    def test_the_server_knows_private_rows_again_when_the_page_forgot(self):
        self.desk.carry({"from": "bases", "text": "Batch\tScore\nD001 secret\t77.6"})
        self.assertTrue(self.desk.carried({}, False, "Sum this up:\n  D001 secret 77.6"))
        with self.assertRaisesRegex(ValueError, "stays on this computer"):
            self.desk.carried({}, True, "Sum this up:\nD001 secret\t77.6")
        with self.assertRaisesRegex(ValueError, "stays on this computer"):
            self.desk.ask({"text": "Sum this up:\nD001 secret\t77.6", "model": "away", "consent": True})
        self.assertFalse(self.desk.carried({}, True, "Something else entirely"))
        self.desk.carry({"from": "orders", "text": "D001 secret\t77.6"})
        with self.assertRaises(ValueError):
            self.desk.carried({}, True, "D001 secret\t77.6")
        self.assertNotIn("secret", repr(self.desk.dropped))

    def test_what_was_picked_or_said_about_private_rows_stays_too(self):
        row = "D001 secret\t77.6"
        self.desk.carry({"from": "bases", "text": row})
        screen = {"window": "orders", "name": "Orders", "text": "Nothing", "picked": f"This one:\n{row}"}
        with self.assertRaisesRegex(ValueError, "stays on this computer"):
            self.desk.ask({"text": "Sum it", "model": "away", "consent": True, "screen": screen})
        self.desk.ready, self.desk.answer = (lambda: {"name": "A", "currency": "EUR"}), lambda *_: None
        with mock.patch("launcher.gateway.available", return_value=True):
            self.desk.ask({"text": f"Sum this up:\n{row}", "model": "here"})
        asked, answered = self.desk.chat[-2:]
        self.assertTrue(asked["private"] and answered["private"] and answered["holds"])
        answered["text"] = "It is 77.6."
        self.desk.chat += [{"who": "person", "text": "And now?"}]
        self.assertEqual(self.desk.told(True), [])

    def test_a_workflow_is_read_as_it_is_and_not_as_json_writes_it(self):
        row = 'D001 "secret"\\path\r\nD002 "other"\\path'
        self.desk.carry({"from": "bases", "text": row})
        found = strings({"steps": [{"text": f"Sum up:\n{row}"}, 3, None, {"when": ["a"]}]})
        self.assertEqual(self.desk.origins(*found), {"bases"})
        self.assertIn("when", found)
