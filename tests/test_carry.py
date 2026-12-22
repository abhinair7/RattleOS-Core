"""Rows dropped on another window: private ones never reach a model somewhere else, whatever the page says."""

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

    def test_the_server_knows_private_rows_again_when_the_page_forgot(self):
        self.desk.carry({"from": "bases", "text": "Donor\tViability\nD001 secret\t77.6"})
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
