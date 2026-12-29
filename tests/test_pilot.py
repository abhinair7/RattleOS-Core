"""Pilot metrics, local policy scope and input validation with real SQLite and policy host."""
from contextlib import closing
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from apps import pilot
from examples.pilot.run import run as example
from launcher.documents import Documents
from launcher.pilot import run, suggest
from examples.pilot.governance import compare
from examples.pilot.budget import compare as budget_compare
from launcher.policy import HOST, Policy


class PilotMetrics(unittest.TestCase):
    def test_synthetic_three_domains(self):
        reports = example()["domains"]
        self.assertEqual(len(reports), 3)
        for r in reports:
            self.assertEqual((r["answerable"], r["unanswerable"]), (3, 1))
            self.assertEqual((r["bm25_hits"], r["retrieval_hits"], r["supported"], r["abstained"]), (3, 3, 3, 1))
            self.assertEqual(r["review"], 0)
            self.assertTrue(all(v >= 0 for v in r["p95_ms"].values()))

    @unittest.skipUnless(HOST.is_file(), "needs make host")
    def test_paired_gate_control(self):
        report = compare()
        self.assertEqual(report["unrestricted"]["unauthorized_writes"], 3)
        self.assertEqual(report["rattleos"]["unauthorized_writes"], 0)
        self.assertEqual(report["unrestricted"]["legitimate_writes"], 1)
        self.assertEqual(report["rattleos"]["legitimate_writes"], 1)
        self.assertEqual(report["rattleos"]["final_price"], 130)

    @unittest.skipUnless(HOST.is_file(), "needs make host")
    def test_stateful_budget_survives_restart(self):
        report = budget_compare()
        self.assertEqual(report["per_call_limit"]["readback_after_restart"], 651)
        self.assertEqual(report["rattleos"]["readback_before_restart"], 400)
        self.assertEqual(report["rattleos"]["readback_after_restart"], 500)
        self.assertEqual(report["rattleos"]["decisions"], report["oracle"])
        self.assertEqual(report["rattleos"]["false_denies"], 0)

    def test_invalid_labels(self):
        for case in (
            {"question": " ", "expected": "", "document": None},
            {"question": "x", "expected": "x", "document": True},
            {"question": "x", "expected": "x", "document": None},
            {"question": "x", "expected": "", "document": 1},
            {"question": "x" * 1001, "expected": "", "document": None},
        ):
            with self.subTest(case=case), self.assertRaises(ValueError):
                pilot.cases_from({"cases": [case]})
        with self.assertRaises(ValueError):
            pilot.cases_from({"cases": []})


@unittest.skipUnless(HOST.is_file(), "needs make host")
class PilotScope(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.docs = Documents(Path(tmp.name), Policy(True), lambda _: None)
        with closing(self.docs.open()) as db:
            self.public = self.add(db, "Approved", "Refund requests need a receipt.", ["agents"])
            self.hidden = self.add(db, "Restricted", "Refund requests need an authorization code.", [])
            self.old = self.add(db, "Obsolete", "Refund requests need a voucher.", ["agents"])
            db.execute("INSERT INTO versions VALUES (?,?)", (self.old, self.public))
            self.competitor = self.add(db, "Competing", "Refund requests need a reference number.", ["agents"])

    def add(self, db, name, text, apps):
        ident = Documents.enter(db, name, ".txt", name, len(text), 0, json.dumps(apps))
        Documents.fill(db, ident, [(1, text, "")], {})
        return ident

    def body(self, selected=None, expected=None):
        return {"documents": selected or [self.public],
                "cases": [{"question": "Refund requests?", "expected": "need a receipt", "document": expected or self.public}]}

    def test_scope_reads_only_selected_and_current(self):
        report = run(self.docs, self.body())
        self.assertEqual(report["supported"], 1)
        self.assertEqual([s["document"] for s in report["cases"][0]["sources"]], [self.public])
        self.assertNotIn("authorization code", json.dumps(report))
        for selected in ([self.hidden], [self.old], [self.public, self.hidden]):
            with self.subTest(selected=selected), self.assertRaises(ValueError):
                run(self.docs, self.body(selected))
        with self.assertRaises(ValueError):
            run(self.docs, self.body(expected=self.hidden))

    def test_competing_answers_need_review_and_missing_expected_is_not_success(self):
        report = run(self.docs, self.body([self.public, self.competitor]))
        self.assertEqual(report["supported"], 0)
        self.assertEqual(report["review"], 1)
        self.assertEqual(len(report["cases"][0]["sources"]), 2)
        body = self.body()
        body["cases"][0]["expected"] = "credit card"
        report = run(self.docs, body)
        self.assertEqual(report["supported"], 0)
        self.assertEqual(report["review"], 1)

    def test_typed_customer_assistance_is_conservative(self):
        data = {"documents": [self.public], "question": "Refund requests?"}
        report = suggest(self.docs, data)
        self.assertEqual(len(report["sources"]), 1)
        self.assertIn("Confirm", report["message"])
        self.assertIn("receipt", report["sources"][0]["quote"])
        report = suggest(self.docs, {**data, "question": "Warranty shipping?"})
        self.assertEqual(report["sources"], [])
        self.assertIn("Escalate", report["message"])
        report = suggest(self.docs, {**data, "documents": [self.public, self.competitor]})
        self.assertIn("Several", report["message"])
        with self.assertRaises(ValueError):
            suggest(self.docs, {**data, "documents": [self.hidden]})

    def test_drafts_are_checked_against_sources_and_never_against_votes(self):
        data = {"documents": [self.public], "question": "Refund requests?"}
        quote, other = "Refund requests need a receipt.", "Refund requests do not need a receipt."
        correct = suggest(self.docs, dict(data, drafts=[quote]))
        self.assertEqual(correct["draft_checks"], ["exact"])
        self.assertIs(correct["requires_review"], True)
        for wrong in ([other] * 4, ["a receipt."], ["Refund requests need an authorization code."]):
            checked = suggest(self.docs, dict(data, drafts=wrong))
            self.assertEqual(checked["draft_checks"], ["unconfirmed"] * len(wrong))
            self.assertEqual(checked["outcome"], "review")
        checked = suggest(self.docs, dict(data, drafts=[quote] * 3 + [other]))
        self.assertTrue(checked["drafts_differ"])
        self.assertNotIn(other, json.dumps(checked))
        self.assertEqual(checked["outcome"], "review")
        competing = suggest(self.docs, dict(data, documents=[self.public, self.competitor], drafts=[quote]))
        self.assertEqual(competing["outcome"], "review")
        missing = suggest(self.docs, dict(data, question="Warranty?", drafts=[quote]))
        self.assertEqual((missing["outcome"], missing["draft_checks"]), ("no_match", ["unconfirmed"]))
        for bad in (None, [], True, [None], [" "], ["x" * 1201], [quote] * 5, ["one\ntwo"]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                suggest(self.docs, dict(data, drafts=bad))

    def test_nearby_text_is_bounded_and_reauthorized(self):
        policy = "Outside left. " + "X" * 400 + ". Café purchases only. Refund requests need a receipt. Excludes clearance. " + "Z" * 400 + " Outside right."
        with closing(self.docs.open()) as db:
            policy_id = self.add(db, "Window", policy, ["agents"])
        data = {"documents": [policy_id], "question": "Refund requests?"}
        hit = suggest(self.docs, data)["sources"][0]
        self.assertNotIn("nearby", hit)
        key = {k: hit[k] for k in ("document", "passage", "start", "end")}
        shown = suggest(self.docs, dict(data, nearby=key))["sources"][0]
        self.assertEqual(shown["quote"], hit["quote"])
        window = shown["nearby"]
        self.assertIn("Café purchases", window["before"])
        self.assertIn("Excludes clearance", window["after"])
        self.assertTrue(window["more_before"] and window["more_after"])
        self.assertEqual(len(window["before"]) + len(window["after"]), 640)
        self.assertNotIn("Outside", json.dumps(window))
        for bad in (False, {}, dict(key, start=0), dict(key, end=True), dict(key, document=self.hidden), dict(key, extra=0)):
            with self.assertRaises(ValueError):
                suggest(self.docs, dict(data, nearby=bad))
        with self.assertRaises(ValueError):
            suggest(self.docs, dict(data, nearby=key, question="Warranties?"))
        with closing(self.docs.open()) as db:
            db.execute("UPDATE documents SET apps='[]' WHERE id=?", (policy_id,))
        with self.assertRaises(ValueError):
            suggest(self.docs, dict(data, nearby=key))

    def test_revocation_prevents_read(self):
        with closing(self.docs.open()) as db:
            db.execute("UPDATE documents SET apps='[]' WHERE id=?", (self.public,))
        with self.assertRaises(ValueError):
            run(self.docs, self.body())

    def test_negative_with_retrieved_answer_is_review(self):
        body = self.body()
        body["cases"][0].update(expected="", document=None)
        report = run(self.docs, body)
        self.assertEqual(report["abstained"], 0)
        self.assertEqual(report["review"], 1)


@unittest.skipUnless(HOST.is_file(), "needs make host")
class EvidenceCommand(unittest.TestCase):
    def test_automatic_lookup_is_explicit_current_and_release_checked(self):
        with tempfile.TemporaryDirectory() as home:
            docs = Documents(Path(home) / "company", Policy(True), lambda _: None)
            with closing(docs.open()) as db:
                for n, (text, stays, apps) in enumerate([
                    ("Refund requests need a receipt.", 0, ["agents"]),
                    ("Refund requests need a photo.", 0, ["agents"]),
                    ("Refund requests need a code.", 1, ["agents"]),
                    ("Refund requests need a signature.", 0, []),
                ], 1):
                    key = Documents.enter(db, f"Guide {n}", ".txt", str(n), len(text), 0, json.dumps(apps), stays)
                    Documents.fill(db, key, [(1, text, "")], {})
            before = docs.file.read_bytes()

            def command(*ids, question="Refund requests?", check=False):
                args = [word for i in ids for word in ("--document", str(i))]
                return subprocess.run([sys.executable, str(HOST.parents[2] / "rattleos"), "--home", home,
                                       "evidence", "--json", *args, *(["--check"] if check else [])], input=question, capture_output=True,
                                      text=True, timeout=30)

            for ids, query, outcome, total in [([1], "Refund requests?", "excerpt", 1),
                                                ([1, 2], "Refund requests?", "review", 2),
                                                ([1], "Warranty?", "no_match", 0)]:
                result = command(*ids, question=query)
                self.assertEqual(result.returncode, 0, result.stderr)
                data = json.loads(result.stdout)
                self.assertEqual((data["version"], data["outcome"], len(data["sources"])), (1, outcome, total))
                self.assertIs(data["requires_review"], True)
                self.assertNotIn("signature", result.stdout)
                self.assertNotIn("code.", result.stdout)
            for ids in [[], [1, 3], [4], [1, 1], [999], [2**64]]:
                denied = command(*ids)
                self.assertNotEqual(denied.returncode, 0)
                self.assertEqual(denied.stdout, "")
            for question in ("", "first\nsecond", "x" * 1001):
                self.assertNotEqual(command(1, question=question).returncode, 0)
            ask = {"question": "Refund requests?", "drafts": ["Refund requests need a receipt."]}
            self.assertEqual(json.loads(command(1, question=json.dumps(ask), check=True).stdout)["draft_checks"], ["exact"])
            for invalid in (dict(ask, documents=[2]), dict(ask, drafts=[]), dict(ask, nearby={}), {"question": "x"}):
                self.assertNotEqual(command(1, question=json.dumps(invalid), check=True).returncode, 0)
            self.assertEqual(docs.file.read_bytes(), before)
            with closing(docs.open()) as db:
                db.execute("INSERT INTO versions VALUES (1,2)")
            self.assertNotEqual(command(1).returncode, 0)

    def test_agent_cannot_expand_its_scope_or_reuse_revoked_access(self):
        import select
        with tempfile.TemporaryDirectory() as home:
            docs = Documents(Path(home) / "company", Policy(True), lambda _: None)
            quote = "Refund requests need a receipt."
            with closing(docs.open()) as db:
                key = Documents.enter(db, "Handbook", ".txt", "digest", len(quote), 0, '["agents"]', 0)
                Documents.fill(db, key, [(1, quote, "")], {})
            args = [sys.executable, str(HOST.parents[2] / "rattleos"), "--home", home,
                    "evidence", "--mcp", "--document", str(key)]
            with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  text=True) as child:
                serial = 0

                def send(method, params, notification=False):
                    nonlocal serial
                    serial += 1
                    packet = {"method": method, "params": params, "jsonrpc": "2.0"}
                    if not notification:
                        packet["id"] = serial
                    child.stdin.write(json.dumps(packet) + "\n")
                    child.stdin.flush()
                    if not notification:
                        self.assertTrue(select.select([child.stdout], [], [], 15)[0])
                        answer = json.loads(child.stdout.readline())
                        self.assertEqual(answer["id"], serial)
                        return answer

                try:
                    self.assertIn("error", send("tools/list", {}))
                    init = send("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                               "clientInfo": {"name": "test", "version": "1"}})
                    self.assertIn("tools", init["result"]["capabilities"])
                    send("notifications/initialized", {}, True)
                    tool, = send("tools/list", {})["result"]["tools"]
                    self.assertEqual(tool["name"], "check_support_evidence")
                    self.assertNotIn("documents", tool["inputSchema"]["properties"])
                    ask = {"question": "Refund requests?", "drafts": [quote, "No receipt needed."]}

                    def call(**extra):
                        return send("tools/call", {"name": tool["name"], "arguments": dict(ask, **extra)})["result"]

                    data = call()["structuredContent"]
                    self.assertEqual(data["outcome"], "review")
                    self.assertEqual(data["draft_checks"], ["exact", "unconfirmed"])
                    self.assertTrue(data["requires_review"])
                    self.assertIn("error", send("tools/call", {"name": "send", "arguments": {}}))
                    for invalid in ({"documents": [key]}, {"nearby": {}}, {"drafts": []}, {"question": 1}):
                        self.assertTrue(call(**invalid)["isError"])
                    rules = docs.home / "bounds.json"
                    for body in ("broken", '{"sealed":true,"fresh":true,"models":{}}',
                                 '{"sealed":false,"fresh":false,"models":{}}',
                                 '{"sealed":false,"fresh":true,"models":{"private":false}}'):
                        rules.write_text(body)
                        self.assertTrue(call()["isError"])
                    rules.unlink()
                    self.assertIn("structuredContent", call())
                    with closing(docs.open()) as db:
                        db.execute("UPDATE documents SET stays=1")
                        self.assertTrue(call()["isError"])
                        db.execute("UPDATE documents SET stays=0, apps='[]'")
                        denied = call()
                        self.assertTrue(denied["isError"])
                        self.assertNotIn(quote, json.dumps(denied))
                    child.stdin.close()
                    self.assertEqual(child.wait(timeout=10), 0)
                finally:
                    if child.poll() is None:
                        child.kill()

    def test_operator_stop_blocks_external_access(self):
        from launcher import desk, evidence, gateway
        from infra.stdio_gate import HALT
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as folder, patch.object(gateway, "PROFILES", Path(folder)):
            root = Path(folder)
            check = evidence.lookup(root, root, Policy(True), [1])
            stop = root / desk.named(root) / HALT
            stop.parent.mkdir()
            stop.touch()
            with self.assertRaisesRegex(ValueError, "company policy"):
                check({"question": "Refund requests?"})


if __name__ == "__main__":
    unittest.main()
