"""Monthly email reporting is exact-scope, local and non-sending."""
from types import SimpleNamespace
import unittest
import tempfile
from pathlib import Path
import stat
from unittest.mock import Mock

from apps import mailreport
from launcher import voice
from launcher.desk import Desk
from launcher.mailreport import synthesize, preferences

CSV = """sender,date,subject,findings
Analyst <A@example.com>,2026-12-01,Inventory,Check completed
a@example.com,2026-12-01,Inventory,Check completed
a@example.com,2026-11-30,Earlier,Outside period
a@example.com,2026-12-02,Missing,
a@example.com.evil.test,2026-12-02,Wrong sender,Do not include
b@example.com,2026-12-03,B,Restricted
"""


class MailReport(unittest.TestCase):
    def body(self):
        return {"csv": CSV, "month": "2026-12", "senders": ["A@example.com"]}

    def test_matching_month_sender_and_duplicate_metadata(self):
        r = mailreport.report(self.body())
        self.assertEqual((r["matched"], r["duplicates"], r["missing_findings"]), (2, 1, 1))
        self.assertEqual([m["row"] for m in r["groups"][0]["messages"]], [2, 5])
        self.assertNotIn("Restricted", str(r))
        self.assertNotIn("Outside period", str(r))
        self.assertNotIn("Wrong sender", str(r))
        self.assertEqual(mailreport.inspect(self.body())["rows"], 6)

    def test_imported_email_body_and_timestamp(self):
        csv = 'From,Sent Date,Subject,Body,Other\nA@example.com,2026-12-05T10:00:00Z,Status,Raw email text,ignored\n'
        result = mailreport.report({**self.body(), "csv": csv})
        self.assertEqual(result["matched"], 1)
        self.assertEqual(result["groups"][0]["messages"][0]["findings"], "Raw email text")

    def test_bad_input_fails(self):
        for body in ({**self.body(), "senders": []}, {**self.body(), "senders": ["a"]},
                     {**self.body(), "month": "2026-13"}, {**self.body(), "csv": "name,date\na,2026-12-01"}):
            with self.assertRaises(ValueError):
                mailreport.report(body)

    def test_synthesis_passes_only_filtered_source_to_explicit_local_tool_free_agent(self):
        remote = {"remote": True, "place": "server", "id": "remote"}
        local = {"remote": False, "place": "here", "id": "here"}
        agent = SimpleNamespace(models=lambda: [remote, local], start=Mock(return_value={"run": {"id": "test"}}))
        self.assertEqual(synthesize(SimpleNamespace(agents=agent), self.body())["run"]["id"], "test")
        args = agent.start.call_args.args[0]
        self.assertEqual(args["model"], "here")
        self.assertTrue(args["local_only"])
        self.assertFalse(args["consent"])
        self.assertFalse(args["connections"])
        self.assertFalse(args["documents"])
        self.assertFalse(args["tables"])
        self.assertFalse(args["records"])
        self.assertNotIn("Outside period", args["ask"])
        self.assertNotIn("Wrong sender", args["ask"])
        self.assertNotIn("Restricted", args["ask"])
        self.assertIn("Check completed", args["ask"])
        agent.models = lambda: [remote]
        with self.assertRaisesRegex(ValueError, "local model"):
            synthesize(SimpleNamespace(agents=agent), self.body())

    def test_repeat_workflow_saves_only_explicit_sender_preferences(self):
        with tempfile.TemporaryDirectory() as tmp:
            desk = SimpleNamespace(profile=Path(tmp))
            self.assertEqual(preferences(desk), {"senders": []})
            self.assertEqual(preferences(desk, {"senders": ["A@example.com"]}), {"senders": ["a@example.com"]})
            place = Path(tmp) / "mail-report-preferences.json"
            self.assertEqual(stat.S_IMODE(place.stat().st_mode), 0o600)
            self.assertNotIn("Check completed", place.read_text())
            self.assertEqual(preferences(desk), {"senders": ["a@example.com"]})
            preferences(desk, {"senders": []})
            self.assertFalse(place.exists())

    def test_generic_assistant_cannot_capture_raw_private_workspaces(self):
        for window in ("mailreport", "mcpdraft"):
            with self.assertRaisesRegex(ValueError, "private workspace"):
                Desk.screen({"window": window, "private": False, "name": "test", "text": "private", "picked": ""})

    def test_spoken_goal_opens_report_not_email_actions(self):
        r = voice.understand("Consolidate findings from their emails for this month", {})
        self.assertEqual((r["kind"], r["app"]), ("open", "mailreport"))
        specified = voice.understand("Consolidate emails from A@example.com for last month", {})
        self.assertEqual(specified["given"], {"senders": ["a@example.com"], "period": "last"})
        precise = voice.understand("Summarize findings from a@example.com for 2026-11 reports", {})
        self.assertEqual(precise["given"]["period"], "2026-11")
        self.assertEqual(voice.understand("Don't consolidate findings from emails this month", {})["kind"], "stop")

    def test_explicit_month_selects_local_report_without_builder(self):
        for request in ("Summarize emails", "Email summary", "Send a summary of emails"):
            result = voice.understand(request + " from Ops@example.com for 2026-11", {})
            self.assertEqual((result["kind"], result["app"]), ("open", "mailreport"))
            self.assertEqual(result["given"], {"senders": ["ops@example.com"], "period": "2026-11"})
        for period in ("2026-13", "2026-11-20", "2026-10 through 2026-11"):
            result = voice.understand("Summarize emails for " + period, {})
            self.assertNotEqual(result.get("app"), "mailreport")
            report = voice.understand("Summarize emails in a report for " + period, {})
            self.assertEqual(report["kind"], "help")

    def test_only_selected_findings_can_enable_synthesis(self):
        agent = Mock()
        desk = SimpleNamespace(agents=agent)
        agent.models.return_value = [{"remote": False, "place": "here", "id": "local"}]
        empty = CSV.replace("Check completed", "   ")
        with self.assertRaisesRegex(ValueError, "No findings"):
            synthesize(desk, {**self.body(), "csv": empty})
        agent.models.assert_not_called()
        agent.start.assert_not_called()
        for claim, opposite in (("Passed inspection", "Failed inspection"), ("Failed inspection", "Passed inspection")):
            synthesize(desk, {**self.body(), "csv": CSV.replace("Check completed", claim)})
            prompt = agent.start.call_args.args[0]["ask"]
            self.assertIn(claim, prompt)
            self.assertNotIn(opposite, prompt)
            self.assertNotIn("Restricted", prompt)

    def test_unmatched_people_are_never_silently_dropped(self):
        body = dict(self.body(), senders=["A@example.com", "C@example.com", "c@example.com"])
        result = mailreport.report(body)
        self.assertEqual(result["missing_senders"], ["c@example.com"])
        self.assertEqual([len(g["messages"]) for g in result["groups"]], [2, 0])
        agent = Mock()
        with self.assertRaisesRegex(ValueError, "selected senders"):
            synthesize(SimpleNamespace(agents=agent), body)
        agent.models.assert_not_called()
        agent.start.assert_not_called()
        people = ", ".join(f"{n}@a.co" for n in range(51))
        action = voice.understand("Summarize emails this month from " + people, {})
        self.assertEqual(action["kind"], "help")
        self.assertNotIn("given", action)
