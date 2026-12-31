"""Mello in Slack, against a made-up Slack on this computer: only the person with the code is answered, and what must stay here stays."""

import base64
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from apps import business
from infra import vault
from launcher import gateway, messenger, slack, standing
from launcher.desk import Desk
from launcher.policy import Policy

KEY = "xoxb-" + "1" * 24


class Made(BaseHTTPRequestHandler):
    """Slack as its documentation describes it, with two people."""
    said, sent, files, asked, no = {}, [], {}, [], {}

    def log_message(self, *_):
        pass

    def do_GET(self):
        self.answer(parse_qs(urlsplit(self.path).query), None)

    def do_POST(self):
        self.answer({}, self.rfile.read(int(self.headers.get("Content-Length") or 0)))

    def answer(self, given, body):
        way, one = urlsplit(self.path).path, {k: v[0] for k, v in given.items()}
        if way == "/upload":
            Made.files["raw"] = body
            return self.out({})
        method = way.rsplit("/", 1)[1]
        Made.asked.append(method)
        if self.headers.get("Authorization") != f"Bearer {KEY}":
            return self.out({"ok": False, "error": "invalid_auth"})
        if method in Made.no:
            return self.out(*Made.no.pop(method))
        if method == "auth.test":
            return self.out({"ok": True, "team": "Orion", "user_id": "UMELLO", "bot_id": "B1"})
        if method == "conversations.list":
            return self.out({"ok": True, "channels": [{"id": "D1", "is_im": True, "user": "U1"}, {"id": "D2", "is_im": True, "user": "U2"}]})
        if method == "conversations.history":
            return self.out({"ok": True, "messages": [m for m in reversed(Made.said.get(one["channel"], [])) if float(m["ts"]) > float(one["oldest"])]})
        if method == "files.getUploadURLExternal":
            return self.out({"ok": True, "upload_url": Made.files.get("to") or f"http://127.0.0.1:{self.server.server_port}/upload", "file_id": "F1"})
        given = json.loads(body)
        if method == "chat.postMessage":
            Made.sent.append((given["channel"], given["text"]))
            write(given["channel"], given["text"], bot_id="B1", user="UMELLO")
            assert given["mrkdwn"] is False and given["unfurl_links"] is False
        else:
            Made.files["done"] = given
        self.out({"ok": True})

    def out(self, said, status=200, **head):
        data = json.dumps(said).encode()
        self.send_response(status)
        for k, v in {"Content-Type": "application/json", "Content-Length": str(len(data)), **{k.replace("_", "-"): v for k, v in head.items()}}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)


def write(channel, text, user="U1", **more):
    time.sleep(.002)
    Made.said.setdefault(channel, []).append({"type": "message", "user": user, "ts": f"{time.time():.6f}", "text": text, **more})


class InSlack(unittest.TestCase):
    def setUp(self):
        self.folder, self.held = tempfile.TemporaryDirectory(), {}
        for p in (mock.patch.object(gateway, "PROFILES", Path(self.folder.name) / "profiles"), mock.patch.object(vault, "put", self.held.__setitem__), mock.patch.object(vault, "get", self.held.__getitem__), mock.patch.object(vault, "drop", self.held.pop)):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.folder.cleanup)
        self.desk = Desk(Path(self.folder.name) / "home", Policy(True), lambda: [], lambda model: None)
        self.desk.start({"name": "Orion", "sample": True, "papers": True})
        Made.said, Made.sent, Made.files, Made.asked, Made.no = {}, [], {}, [], {}
        server = ThreadingHTTPServer(("127.0.0.1", 0), Made)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.slack = self.desk.slack
        self.slack.place = f"http://127.0.0.1:{server.server_port}"

    def let_in(self):
        code = self.slack.do({"do": "connect", "key": KEY})["code"]
        write("D1", code.lower().replace("-", " "))
        self.slack.look()
        self.assertEqual(self.slack.view()["state"], "on")
        Made.sent.clear()

    def ask(self, text, channel="D1", **more):
        Made.sent.clear()
        write(channel, text, **more)
        self.slack.look()
        return "\n".join(t for _, t in Made.sent)

    def test_only_who_has_the_code_is_answered(self):
        d = self.slack.do({"do": "connect", "key": KEY})
        self.assertEqual((d["state"], d["team"]), ("wait", "Orion"))
        self.assertNotIn(KEY, self.slack.file.read_text())  # The key lies in the keychain and nowhere else.
        self.assertNotIn(KEY, json.dumps(d))
        write("D2", "Who owes us money?", user="U2")
        self.slack.look()
        self.assertEqual(Made.sent, [])
        write("D1", d["code"])
        self.slack.look()
        self.assertEqual([c for c, _ in Made.sent], ["D1"])
        self.assertEqual(self.ask("Who owes us money?", "D2", user="U2"), "")
        self.assertEqual(self.ask("Who owes us money?", user="U2"), "")  # Nor somebody else in the same conversation.
        self.assertIn("Polar Ground Stations", self.ask("Who owes us money?"))
        Made.sent.clear()
        self.slack.look()  # Each is answered once, and its own words never.
        self.assertEqual(Made.sent, [])

    def test_it_says_what_goes_through_slack(self):
        ask = lambda: self.desk.post("/api/desk/office", {"do": "ask", "text": "Who can see what I tell you?"})["more"]  # noqa: E731
        self.assertNotIn("Slack", ask())
        self.let_in()
        self.assertIn("goes through Slack", ask())

    def test_a_code_ends(self):
        d = self.slack.do({"do": "connect", "key": KEY})
        for n in range(slack.WRONG):
            write("D2", f"AAAA-AAA{n + 2}", user="U2")
        self.slack.look()
        write("D1", d["code"])
        self.slack.look()
        self.assertEqual((self.slack.view()["state"], self.slack.view()["code"], Made.sent), ("wait", None, []))
        code = self.slack.do({"do": "code"})["code"]
        self.slack.code[1] = time.monotonic() - 1
        write("D1", code)
        self.slack.look()
        self.assertEqual(self.slack.view()["state"], "wait")

    def test_a_job_is_finished_there(self):
        self.let_in()
        first = self.ask("A customer is angry: the star tracker they got last week doesn't work")
        self.assertRegex(first, r"(?s)new Star tracker.*Hello.*Shall I note the fault and take 1 out of stock\?")
        with business.closing(business.connect(self.desk.file)) as db:
            stock = lambda: db.execute("SELECT stock FROM products WHERE name='Star tracker'").fetchone()[0]  # noqa: E731
            was = stock()
            said = self.ask("yes")
            self.assertIn("undo", said)
            self.assertIn("ready for you to send", said)  # It doesn't claim to have sent it.
            self.assertEqual(stock(), was - 1)
            self.ask("undo")
            self.assertEqual(stock(), was)
        self.assertIn("All right", self.ask("Halcyon says a solar panel is missing") and self.ask("no"))
        both = self.ask("Draft follow-ups to everyone who is overdue")
        self.assertEqual(both.count("Subject: "), 2, both)

    def test_what_stays_here(self):
        self.let_in()
        with business.closing(business.connect(self.desk.file)) as db:
            order = db.execute("SELECT o.id FROM orders o LEFT JOIN invoices i ON i.sale=o.id WHERE o.status='open' AND i.id IS NULL").fetchone()[0]
        self.assertIn("at the computer", self.ask(f"Invoice order {order}"))  # It can't be taken back, so a yes in Slack isn't enough.
        for text in ("Who is on vacation this week?", "What do we pay in salaries?", "How much does Ana earn?"):
            self.assertIn("only at your computer", self.ask(text))
        with mock.patch.object(self.desk, "names", lambda *t: ["Polar"] if "Polar" in " ".join(t) else []):
            said = self.ask("Who owes us money?")
        self.assertNotIn("Polar", said)
        self.assertIn("stays on your computer", said)

    def test_a_file_keeps_names_here_too(self):
        self.let_in()
        named = self.desk.names
        with mock.patch.object(self.desk, "names", lambda *t: ["Polar"] if len(t) > 1 and "Polar" in " ".join(t) else named(*t)):  # Named only inside the file.
            self.assertIn("stays on your computer", self.ask("Make me a report on the open invoices"))
        self.assertNotIn("raw", Made.files)

    def test_nothing_leaves_when_that_is_the_rule(self):
        self.let_in()
        with mock.patch.object(self.desk.bounds, "sealed", lambda: True):
            Made.asked.clear()
            self.assertEqual(self.ask("Who owes us money?"), "")
            self.assertEqual(Made.asked, [])
            with self.assertRaisesRegex(ValueError, "Nothing leaves"):
                self.slack.do({"do": "connect", "key": KEY})

    def test_a_page_arrives_as_a_file(self):
        self.let_in()
        self.assertIn("ready", self.ask("Make me a report on the sales for my boss"))
        self.assertTrue(Made.files["raw"].startswith(b"%PDF-1.4"))
        self.assertEqual((Made.files["done"]["channel_id"], Made.files["done"]["files"][0]["id"]), ("D1", "F1"))
        Made.files["to"], Made.files["raw"] = "https://files.example.com/upload", None
        with self.assertRaisesRegex(ValueError, "isn’t Slack"):
            self.ask("Make me a report on the sales for my boss")
        self.assertIsNone(Made.files["raw"])

    def test_what_is_due_comes_there_when_nobody_looks(self):
        self.let_in()
        self.ask("Remind me tomorrow at 9 to call the bank")
        later = datetime.now() + timedelta(days=1, hours=16)
        due = standing.due
        with mock.patch.object(standing, "due", lambda desk, now=None: due(desk, later)):
            self.desk.seen, Made.sent = time.time(), []
            self.slack.look()
            self.assertEqual(Made.sent, [])  # Somebody has the page open, and it's told there.
            self.assertEqual(self.desk.post("/api/desk/office", {"do": "due", "hidden": True})["told"], [])
            self.desk.seen = 0
            self.slack.look()
            self.slack.look()
            self.assertEqual(len(Made.sent), 1)
        self.assertIn("call the bank", Made.sent[0][1])

    def test_a_reminder_survives_a_broken_line(self):
        self.let_in()
        self.desk.seen, told = 0, [["Call the bank."]]
        with mock.patch.object(messenger.Talk, "due", lambda _: told.pop() if told else []):
            Made.no["chat.postMessage"] = ({"ok": False, "error": "internal_error"},)
            with self.assertRaises(ValueError):
                self.slack.look()
            self.assertEqual(Made.sent, [])
            self.slack.look()
            self.slack.look()
        self.assertEqual([t for _, t in Made.sent], ["Call the bank."])

    def test_the_code_counts_whoever_wrote_last(self):
        code = self.slack.do({"do": "connect", "key": KEY})["code"]
        write("D2", code)  # The other conversation is read first and has a later message.
        write("D1", "Hello?")
        self.slack.look()
        self.assertEqual(self.slack.load()["channel"], "D2")

    def test_keys_and_errors_in_plain_words(self):
        for key, words in (("xoxp-" + "1" * 24, "Bot User"), ("hello", "xoxb-"), ("xoxb-" + "2" * 24, "doesn’t take")):
            with self.assertRaisesRegex(ValueError, words):
                self.slack.do({"do": "connect", "key": key})
        self.assertEqual((self.slack.view()["state"], self.held), ("off", {}))
        Made.no["conversations.list"] = ({"ok": False, "error": "missing_scope"},)
        with self.assertRaisesRegex(ValueError, "may not read"):
            self.slack.do({"do": "connect", "key": KEY})
        self.let_in()
        Made.no["conversations.history"] = ({"ok": False, "error": "ratelimited"}, 429)
        with self.assertRaises(slack.Wait):
            self.slack.look()
        self.slack.do({"do": "forget"})
        self.assertEqual((self.held, self.slack.view()["state"]), ({}, "off"))

    def test_the_way_in(self):
        for text in ("Connect Slack", "can you be in slack?", "I want to talk to you in Slack", "Are you on Slack?", "Can you be in our Slack?", "slack"):
            self.assertTrue(self.desk.post("/api/desk/office", {"do": "ask", "text": text}).get("slack"), text)
        for text in ("Leave Slack", "disconnect from our Slack", "Stop answering in Slack."):
            self.assertEqual(self.desk.post("/api/desk/office", {"do": "ask", "text": text}).get("slack"), "leave", text)
        for text in ("How much slack is in the schedule?", "Is there any slack on Mill 2?", "What did Ana write in Slack?"):
            self.assertIsNone(slack.asked(text), text)
        made = json.loads(parse_qs(urlsplit(slack.LINK).query)["manifest_json"][0])
        self.assertEqual(made["oauth_config"]["scopes"]["bot"], slack.SCOPES)
        self.assertNotIn("channels:history", slack.SCOPES)  # What people write to each other it can't read.
        self.assertEqual(slack.plain("mail <mailto:a@b.example|a@b.example> &amp; <https://x.example>"), "mail a@b.example & https://x.example")
        self.assertTrue(base64)


if __name__ == "__main__":
    unittest.main()
