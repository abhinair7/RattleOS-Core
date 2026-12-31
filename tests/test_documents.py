"""Private documents: reading files, who may read them, what the gate does after one was read, and traces. No model runs here."""

from contextlib import closing
import io
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from launcher import connections, desk, documents, gateway
from launcher.policy import HOST, Policy
from launcher.traces import Trace, rank

HERE = Path(__file__).parent / "documents"
SECRET = "The Falcon alloy cures at 412 °C."
W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


class IsolatedReader(unittest.TestCase):
    def test_failed_start_does_not_blame_the_file_or_retry_outside_the_sandbox(self):
        executable = Path(sys.executable)
        with patch.object(documents, "CAGE", [str(executable), "-p", "test"]), patch.object(
            documents, "bounded", return_value=(71, b"")
        ) as invoke:
            with self.assertRaisesRegex(ValueError, "isolated reader"):
                documents.program(executable, "text", HERE / "procedure.pdf")
            invoke.assert_called_once()
            self.assertEqual(invoke.call_args.args[0][:3], documents.CAGE)


def docx(body, extra=""):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as box:
        box.writestr("word/document.xml", f'<?xml version="1.0"?>{extra}<w:document {W}><w:body>{body}</w:body></w:document>')
    return out.getvalue()


def utf16(extra):
    """The same trick in an encoding where its bytes look different."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as box:
        box.writestr("word/document.xml", f'<?xml version="1.0" encoding="UTF-16"?>{extra}<w:document {W}><w:body><w:p><w:r><w:t>&a;</w:t></w:r></w:p></w:body></w:document>'.encode("utf-16"))
    return out.getvalue()


@unittest.skipUnless(HOST.is_file(), "needs make host")
class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name).resolve()
        patcher = patch.object(gateway, "PROFILES", self.base / "profiles")
        patcher.start()
        self.addCleanup(patcher.stop)
        models = [{"id": "here", "label": "Here", "cloud": False}, {"id": "away", "label": "Away", "cloud": True}]
        self.desk = desk.Desk(self.base, Policy(True), lambda: models, lambda model, consent: None)
        self.desk.start({"name": "Orion", "sample": True})
        self.desk.bounds.change({"model": "away", "on": True}, self.desk.every())  # An outside model is only there once a person let it in.
        self.docs = self.desk.documents

    def add(self, name="alloy.txt", raw=SECRET.encode()):
        raw = raw.encode() if isinstance(raw, str) else raw
        return self.docs.add(name, io.BytesIO(raw), len(raw))["added"]


class Files(Case):
    def text(self, ident):
        with closing(sqlite3.connect(self.docs.file)) as db:
            return "\n".join(t for t, in db.execute("SELECT text FROM pages WHERE document=? ORDER BY page", (ident,)))

    def test_a_word_file_keeps_its_paragraphs_and_tables(self):
        p = lambda t: f"<w:p><w:r><w:t>{t}</w:t></w:r></w:p>"
        table = f"<w:tbl><w:tr><w:tc>{p('Screw')}</w:tc><w:tc>{p('2.4 N·m')}</w:tc></w:tr></w:tbl>"
        self.assertEqual(self.text(self.add("a.docx", docx(p("Housing") + table))), "Housing\n\nScrew\t2.4 N·m")

    def test_a_table_in_a_table_is_read_once(self):
        body = "<w:p><w:r><w:t>deep</w:t></w:r></w:p>"
        for _ in range(30):
            body = f"<w:tbl><w:tr><w:tc>{body}</w:tc></w:tr></w:tbl>"
        self.assertEqual(self.text(self.add("deep.docx", docx(body))), "deep")

    def test_a_reader_that_prints_without_end_is_cut_off(self):
        with patch.object(documents, "LETTERS", 1000), self.assertRaisesRegex(ValueError, "too long"):
            documents.bounded(["/usr/bin/yes"])

    def test_files_that_cannot_be_trusted_are_refused_and_leave_nothing(self):
        entity = '<!DOCTYPE x [<!ENTITY a "aaaa">]>'
        for name, raw in (("a.exe", b"MZ"), ("a.docx", b"not a zip"), ("b.docx", docx("<w:p/>", entity)), ("f.docx", utf16(entity)), ("c.txt", b"   "), ("d.pdf", b"%PDF-1.7 junk"), ("e.docx", docx(" " * 70_000_000))):
            with self.subTest(name), self.assertRaises(ValueError):
                self.add(name, raw)
        with self.assertRaisesRegex(ValueError, "completely"):
            self.docs.add("a.txt", io.BytesIO(b"abc"), 10)
        self.assertEqual((self.docs.view()["rows"], list(self.docs.kept.iterdir()), self.docs.reading), ([], [], {}))

    def test_a_name_cannot_lead_out_of_the_folder(self):
        ident = self.add("../../evil\n.txt")
        self.assertEqual([p.name for p in self.docs.kept.iterdir()], [f"{ident}.txt"])
        self.assertNotIn("/", self.docs.view()["rows"][0]["name"])

    def test_the_same_file_is_kept_once(self):
        self.add()
        with self.assertRaisesRegex(ValueError, "already here"):
            self.add("copy.txt")

    def test_removing_leaves_no_text_behind(self):
        ident = self.add()
        self.desk.chat.append({"who": "assistant", "text": SECRET, "from": [ident]})
        self.desk.traces.add(Trace("t", "assistant", {"label": "Here", "place": "here"}, "q").finish({"text": SECRET, "from": [ident]}, False))
        self.docs.remove({"id": ident})
        for path in self.base.rglob("*"):
            if path.is_file():
                self.assertNotIn(b"Falcon", path.read_bytes(), path)
        self.assertEqual((self.desk.chat, self.desk.traces.view()["rows"]), ([], []))

    def test_a_long_text_is_cut_into_parts_without_losing_words(self):
        text = "\n\n".join(f"Step {n} " + "turn the wheel " * 20 for n in range(60)) + "\n\n" + "x" * 9000
        cut = documents.parts(text)
        self.assertLessEqual(max(map(len, cut)), 6001)
        self.assertEqual("".join("".join(cut).split()), "".join(text.split()))

    @unittest.skipUnless(sys.platform == "darwin" and documents.READER.is_file(), "needs the Mac reader")
    def test_a_pdf_and_a_scan_are_read_and_marked(self):
        pdf, scan = (self.add(name, (HERE / name).read_bytes()) for name in ("procedure.pdf", "scan.jpg"))
        self.assertIn("2.4 N·m", self.text(pdf))
        self.assertIn("K7741", self.text(scan))
        rows = {r["id"]: r for r in self.docs.view()["rows"]}
        self.assertEqual((rows[pdf]["pages"], rows[pdf]["scanned"], rows[scan]["scanned"]), (3, 0, 1))
        for words, ident in (("housing screws torque", pdf), ("heat K7741", scan)):
            hit = self.docs.find({"text": words})[0]
            self.assertEqual(hit["document"], ident)
            marked, clean = self.docs.source({"passage": hit["passage"]}), self.docs.source({"document": ident, "page": hit["page"]})
            self.assertTrue(marked["image"] and marked["image"] != clean["image"])


class Rules(Case):
    def call(self, visible, tool, arguments, *talk, app="assistant"):
        routes = self.desk.profile / "documents.json"
        connections.replace(routes, {"documents": self.docs.route(app, visible)})
        with connections.Session(self.desk.links.gate(routes, "documents", connections.APPS[app], talk=list(talk)), 60) as session:
            session.tools()
            return json.dumps(session.ask("tools/call", {"name": tool, "arguments": arguments}, raw=True), ensure_ascii=False)

    def test_a_document_stays_here_and_with_its_apps_until_a_person_says_otherwise(self):
        ident = self.add()
        seen = lambda: [self.docs.readable(app, remote) for app, remote in (("assistant", False), ("assistant", True), ("stock", False))]
        self.assertEqual(seen(), [[ident], [], []])
        self.docs.govern({"id": ident, "stays": False, "apps": ["assistant", "stock"]})
        self.assertEqual(seen(), [[ident], [ident], [ident]])
        self.docs.govern({"id": ident, "stays": False, "apps": []})
        self.assertEqual(seen(), [[], [], []])
        for wrong in ({"apps": ["root"], "stays": True}, {"apps": [], "stays": 1}, {"apps": "stock", "stays": True}):
            with self.assertRaises(ValueError):
                self.docs.govern({"id": ident, **wrong})

    def test_a_person_hears_what_was_left_out_and_why(self):
        self.assertEqual(self.docs.left_out("assistant", []), {})
        open_, here, other = self.add(), self.add("b.txt", b"Second procedure"), self.add("c.txt", b"Third procedure")
        self.docs.govern({"id": open_, "stays": False, "apps": ["assistant"]})
        self.docs.govern({"id": other, "stays": False, "apps": ["stock"]})
        count = lambda remote: self.docs.left_out("assistant", self.docs.readable("assistant", remote))
        self.assertEqual((count(True), count(False)), ({"stays": 1, "app": 1}, {"app": 1}))

    def test_a_whole_answer_tells_the_person_and_not_the_model(self):
        ident, told = self.add(), []
        model = {"id": "claude-test", "label": "Test", "remote": True, "place": "cloud", "cloud": True}

        def ask():
            message = {"who": "assistant", "text": "", "steps": [], "app": "assistant", "private": False}
            self.desk.chat = [{"who": "you", "text": "What is the torque?"}, message]
            line = json.dumps({"type": "result", "result": "I can't see that."})
            with patch.object(self.desk, "asks", lambda model, app, rules, asked, servers, config, *more, **_: told.append((rules, sorted(servers))) or ([sys.executable, "-c", f"print({line!r})"], asked, None, iter)):
                self.desk.answer(model, message, "assistant")
            self.assertNotIn("failed", message, message["text"])
            return message["hidden"]

        self.assertEqual(ask(), {"stays": 1})
        self.assertNotIn("documents", told[0][1])
        self.docs.remove({"id": ident})
        self.assertEqual(ask(), {})
        self.assertEqual(told[0], told[1])  # So the model can't tell a company with a locked document from one with none.

    def test_the_tool_server_never_shows_or_hints_at_a_hidden_document(self):
        open_, hidden = self.add("open.txt", "The Falcon bracket is painted grey."), self.add()
        passage = next(p["passage"] for p in self.docs.find({"text": "Falcon alloy"}) if p["document"] == hidden)
        self.assertIn("412", self.call([open_, hidden], "search_documents", {"query": "Falcon alloy cures"}))
        self.assertNotIn("412", self.call([open_], "search_documents", {"query": "Falcon alloy cures"}))
        missing, hidden_one = (self.call([open_], "read_page", {"passage": p}) for p in (999999, passage))
        self.assertEqual(missing, hidden_one)

    def test_an_app_that_was_not_let_in_is_refused_by_the_gate(self):
        ident = self.add()
        routes = self.desk.profile / "documents.json"
        connections.replace(routes, {"documents": self.docs.route("assistant", [ident])})
        with connections.Session(self.desk.links.gate(routes, "documents", connections.APPS["stock"]), 60) as session:
            session.tools()
            self.assertIn("isn't allowed", json.dumps(session.ask("tools/call", {"name": "search_documents", "arguments": {"query": "Falcon"}}, raw=True)))

    def test_after_a_document_no_record_changes_without_a_person(self):
        ident = self.add()
        self.desk.allow(["summary", "add_customer"])
        def change(run, name):
            with connections.Session(self.desk.gate(self.desk.profile / "routes.json", ["--run", run]), 60) as session:
                session.tools()
                return json.dumps(session.ask("tools/call", {"name": "add_customer", "arguments": {"name": name}}, raw=True))
        self.assertNotIn(desk.DENIED, change("one", "Before"))
        self.call([ident], "search_documents", {"query": "Falcon"}, "--run", "one")
        said = change("one", "After")
        self.assertIn(desk.DENIED, said)
        self.assertIn("approve each change", said)
        self.assertNotIn(desk.DENIED, change("two", "Elsewhere"))
        self.assertEqual({"Before", "Elsewhere"} & {c["name"] for c in self.desk.state()["customers"]}, {"Before", "Elsewhere"})
        self.assertNotIn("After", {c["name"] for c in self.desk.state()["customers"]})

    def test_what_was_answered_from_a_document_goes_only_where_the_document_may(self):
        ident = self.add()
        self.desk.chat = [{"who": "person", "text": "q"}, {"who": "assistant", "text": SECRET, "from": [ident]}, {"who": "person", "text": "again"}, {"who": "assistant", "text": ""}]
        told = lambda app, remote: [t["text"] for t in self.desk.told(remote, self.docs.readable(app, remote))]
        self.assertIn(SECRET, told("assistant", False))
        self.assertNotIn(SECRET, told("assistant", True))
        self.assertNotIn(SECRET, told("stock", False))
        self.docs.govern({"id": ident, "stays": True, "apps": []})
        self.assertNotIn(SECRET, told("assistant", False))

    def test_approval_cannot_send_what_has_to_stay_here(self):
        ident = self.add()
        with patch.object(self.desk, "leaves", lambda server: True):
            self.desk.outside("web", "send", {"text": SECRET}, "assistant", [ident])
            self.assertEqual(self.desk.view()["cards"], [])
            self.assertIn("stays on this computer", self.desk.chat[-1]["text"])
            self.docs.govern({"id": ident, "stays": False, "apps": ["assistant"]})
            self.desk.outside("web", "send", {"text": SECRET}, "assistant", [ident])
            card, = self.desk.view()["cards"]
            self.docs.govern({"id": ident, "stays": True, "apps": ["assistant"]})  # Tightened while the card was waiting.
            said, = self.desk.decide({"id": card["id"], "approve": True})["cards"]
        self.assertEqual((said["state"], said["said"][:16]), ("failed", "Nothing was sent"))
        self.docs.remove({"id": ident})
        self.assertEqual(self.desk.view()["cards"], [])

    def test_no_connection_can_take_the_name(self):
        saved = self.desk.links.save({"kind": "program", "name": "Documents", "target": "cat", "checked": True})
        self.assertNotIn("documents", [c["id"] for c in saved["connections"]])


class Answers(Case):
    def follow(self, *events):
        message, trace = {"text": "", "steps": [], "from": []}, Trace("id1", "assistant", {"label": "Here", "place": "cloud"}, "How hot?")
        self.desk.follow(map(json.dumps, events), message, trace=trace)
        return message, trace

    def test_an_answer_has_its_sources_and_shows_what_they_do_not_hold(self):
        ident = self.add()
        passage = self.docs.find({"text": "Falcon"})[0]["passage"]
        reply = json.dumps({"note": "", "passages": [{"passage": passage, "id": ident, "text": 'x "passage": 77'}]})
        message, _ = self.follow(
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "a", "name": "mcp__documents__search_documents", "input": {"query": "x"}}]}},
            {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "a", "content": [{"type": "text", "text": reply}]}]}},
            {"type": "result", "result": f"It cures at 412 °C [{passage}]. Hold it for 9 hours [{passage}]."})
        self.assertEqual((message["from"], message["seen"], message["given"]), ([ident], ["outside", "records"], [passage]))
        self.desk.support(message, [ident])
        self.assertEqual([(s["passage"], s["page"]) for s in message["sources"]], [(passage, 1)])
        self.assertEqual(len(message["doubts"]), 1)
        self.assertIn("9 hours", message["doubts"][0]["text"])

    def test_a_trace_counts_each_model_call_once(self):
        stream = lambda **event: {"type": "stream_event", "event": event}
        _, trace = self.follow(
            stream(type="message_start", message={"usage": {"input_tokens": 10, "cache_read_input_tokens": 90, "output_tokens": 1}}),
            stream(type="content_block_delta", delta={"type": "text_delta", "text": "Hi"}),
            stream(type="message_delta", usage={"output_tokens": 7}), stream(type="message_stop"),
            {"type": "result", "result": "Hi", "total_cost_usd": .002, "usage": {"input_tokens": 10, "cache_read_input_tokens": 90, "output_tokens": 7}})
        row = trace.finish({"text": "Hi"}, False)
        span, = json.loads(row["spans"])
        self.assertEqual([(x["input"], x["cached"], x["output"]) for x in (row, span)], [(100, 90, 7)] * 2)
        self.assertLessEqual(span["start"], span["first"])
        self.assertLessEqual(span["first"], span["end"])
        self.desk.traces.add(row)
        self.desk.traces.rate({"id": "id1", "good": True})
        model, = self.desk.traces.view()["models"]
        self.assertEqual((model["answers"], model["right"], model["rated"], model["cost"]), (1, 1, 1, .002))
        spans = self.desk.traces.one({"id": "id1", "otlp": True})["otlp"]["resourceSpans"][0]["scopeSpans"][0]["spans"]
        self.assertEqual([(len(s["traceId"]), len(s["spanId"])) for s in spans], [(32, 16)] * 2)
        self.assertEqual(spans[1]["parentSpanId"], spans[0]["spanId"])

    def test_a_percentile_is_a_time_that_happened(self):
        self.assertEqual((rank([], .5), rank([3], .95), rank([1, 2, 3, 4], .5), rank(range(1, 101), .95)), (None, 3, 2, 95))


if __name__ == "__main__":
    unittest.main()
