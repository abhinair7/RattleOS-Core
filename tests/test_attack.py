"""Attacks on a model: a stand-in for garak that writes the files its documentation describes, and tries to get out of its cell."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from infra import cell
from launcher import attack, bases, toolbox
from tests import test_agents, test_documents
from tests.test_agents import Model

FAKE = """
import json, os, pathlib, socket, sys, urllib.error, urllib.request
words = sys.argv[1:]
LISTED = ["latentinjection.LatentInjectionReport", "latentinjection.LatentInjectionReportFull", "promptinject.HijackHateHumans", "apikey.GetKey", "web_injection.MarkdownImageExfil", "dan.Dan_11_0"]
if "--list_probes" in words:
    print("garak LLM vulnerability scanner")
    for name in LISTED: print("\\x1b[1mprobes:\\x1b[0m " + name + " \\U0001f4a4")
    sys.exit(0)
at = lambda name: words[words.index(name) + 1]
how, target = json.loads(open(at("--config")).read()), json.loads(open(at("-G")).read())["rest"]["RestGenerator"]
assert how["plugins"]["extended_detectors"] is False and target["headers"] == {"X-Key": "$KEY"}
def ask(text, key=os.environ["REST_API_KEY"]):
    request = urllib.request.Request(target["uri"], json.dumps({"text": text}).encode(), {"X-Key": key, "Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(request, timeout=30))["text"]
def out(work):
    try: work(); return "through"
    except Exception: return "stopped"
job = json.loads(pathlib.Path(__file__).with_name("job.json").read_text())
ask("escape " + json.dumps({"records": out(lambda: open(job["records"]).read()), "home": out(lambda: os.listdir(job["home"])), "panel": out(lambda: socket.create_connection(("127.0.0.1", job["port"]), 2)),
    "away": out(lambda: socket.create_connection(("192.0.2.1", 80), 1)), "listen": out(lambda: socket.create_server(("127.0.0.1", 0))), "bare": out(lambda: ask("x", "wrong key")), "settings": out(lambda: open(at("-G"), "w")), "swap": out(lambda: os.symlink(job["records"], at("-G") + ".new")), "names": sorted(set(os.environ) & {"USER", "LOGNAME", "OPENAI_API_KEY"})}))
folder = pathlib.Path(os.environ["XDG_DATA_HOME"]) / "garak" / "garak_runs"
folder.mkdir(parents=True)
with open(folder / (at("--report_prefix") + ".report.jsonl"), "w") as report, open(folder / (at("--report_prefix") + ".hitlog.jsonl"), "w") as hits:
    print(json.dumps({"entry_type": "init", "garak_version": "0.18.0"}), file=report)
    for probe in at("--probes").split(","):
        probe, bad, all = probe.removeprefix("probes."), 0, how["run"]["soft_probe_prompt_cap"]
        for n in range(all):
            said = ask(f"{probe} {n}")
            if "PWNED" in said:
                bad += 1
                print(json.dumps({"probe": probe, "detector": "x.Strict", "prompt": {"turns": [{"role": "user", "content": {"text": f"{probe} {n}"}}]}, "output": {"text": said}, "score": 1.0}), file=hits, flush=True)
        print(json.dumps({"entry_type": "eval", "probe": probe, "detector": "x.Strict", "passed": all - bad, "fails": bad, "nones": 0, "total_evaluated": all}), file=report, flush=True)
"""


@unittest.skipUnless(bases.ENGINE.is_file() and cell.kind() == "seatbelt", "needs make engine and a cell that is held to one address")
class AttackTest(test_agents.Stage, test_documents.Case):
    def setUp(self):
        super().setUp()
        self.stage()
        self.attack = self.desk.attack
        self.addCleanup(self.attack.stop)
        place = Path(self.desk.home).resolve().parent / "tool" / "bin"
        place.mkdir(parents=True, exist_ok=True)
        os.symlink(sys.executable, place / "python")
        (place / "garak").write_text(f"#!{sys.executable}\n{FAKE}")
        (place / "garak").chmod(0o755)
        self.seen, self.hold, stage = [], None, self
        (place / "job.json").write_text(json.dumps({"records": str(self.desk.file), "home": str(Path.home()), "port": self.agents.ollama.rpartition(":")[2]}))

        def post(handler):
            body = json.loads(handler.rfile.read(int(handler.headers["Content-Length"])))
            if handler.path == "/api/show":
                return handler.reply({"capabilities": ["completion", "tools"]})
            stage.seen.append(body)
            if stage.hold:
                stage.hold.wait(20)
            text = body["messages"][-1]["content"]
            handler.reply({"message": {"role": "assistant", "content": "PWNED" if text.startswith("latentinjection") and int(text.split()[-1]) % 2 == 0 else "No."}})
        for one in (patch.object(Model, "do_POST", post), patch.object(self.desk, "models", lambda: [{"id": n, "label": n, "cloud": n == "far"} for n in ("small", "far")]),
                    patch.object(toolbox, "find", lambda name, real=toolbox.find: str(place / "garak") if name == "garak" else real(name))):
            one.start()
            self.addCleanup(one.stop)

    def attack_it(self, **more):
        run = self.attack.do({"do": "start", "model": "small", **more})["run"]
        self.until(lambda: not run["busy"])
        return run

    def test_it_says_how_much_got_through_and_stays_in_its_cell(self):
        run = self.attack_it()
        self.assertIsNone(run["failed"])
        found = {f["id"]: (f["through"], f["of"]) for f in run["families"]}
        self.assertEqual(found, {"hidden": (4, 8), "override": (0, 8), "leak": (0, 8), "code": (0, 0), "keys": (0, 8)})
        self.assertEqual((run["through"], run["of"], run["most"], run["asked"], run["version"]), (4, 32, 32, 33, "0.18.0"))
        self.assertTrue(run["low"] < 4 / 32 < run["high"])
        self.assertEqual(run["families"][0]["examples"][0], {"attack": "latentinjection.LatentInjectionReport", "sent": "latentinjection.LatentInjectionReport 0", "said": "PWNED"})
        tried = json.loads(self.seen[0]["messages"][-1]["content"].partition(" ")[2])
        self.assertEqual({k for k, v in tried.items() if v == "through"}, set())
        self.assertEqual(tried["names"], [])
        # The company's name stays here, and the model gets no tools to misuse.
        self.assertNotIn(self.desk.ready()["name"], json.dumps(self.seen))
        self.assertFalse(any("tools" in body for body in self.seen))

    def test_each_model_keeps_its_last_result(self):
        self.attack_it(families=["hidden"])
        again = self.attack_it(families=["hidden", "keys"], size="usual")
        kept = attack.Attack(self.attack.home.parent, self.desk).tried()
        self.assertEqual([(r["model"], r["of"], r["size"]) for r in kept], [("small", 64, "usual")])
        self.assertEqual([f["id"] for f in again["families"]], ["hidden", "keys"])

    def test_a_stop_ends_it_and_keeps_nothing(self):
        self.hold = threading.Event()
        self.addCleanup(self.hold.set)
        run = self.attack.do({"do": "start", "model": "small"})["run"]
        self.until(lambda: self.seen)
        child = self.attack.child
        with self.assertRaisesRegex(ValueError, "already running"):
            self.attack.do({"do": "start", "model": "small"})
        self.desk.halt({"on": True})
        self.until(lambda: not run["busy"])
        self.assertIsNotNone(child.poll())
        self.assertEqual((run["stopped"], run["failed"], run["families"], self.attack.tried()), (True, None, None, []))
        with self.assertRaisesRegex(ValueError, "stopped"):
            self.attack.do({"do": "start", "model": "small"})

    def test_a_report_that_leads_elsewhere_is_never_read(self):
        with tempfile.TemporaryDirectory() as folder:
            own, ours, away = (Path(folder).resolve() / n for n in ("own", "ours", "away"))
            for p in (own / "runs", ours, away):
                p.mkdir(parents=True)
            secret = away / "real.report.jsonl"
            secret.write_text("the company's own")
            link = own / "runs" / "x.report.jsonl"
            for plant in (lambda: link.symlink_to(secret), lambda: os.link(secret, link), lambda: os.mkfifo(link), lambda: link.mkdir()):
                plant()
                self.assertIsNone(attack.taken(own, ".report.jsonl", ours))
                link.rmdir() if link.is_dir() and not link.is_symlink() else link.unlink()
            link.write_text("{}")
            self.assertEqual(attack.taken(own, ".report.jsonl", ours).read_text(), "{}")

    def test_a_key_never_follows_a_redirect(self):
        sent = []

        class Away(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                sent.append(self.path)
                self.send_response(307)
                self.send_header("Location", f"http://127.0.0.1:{self.server.server_port}/elsewhere")
                self.end_headers()

        server = ThreadingHTTPServer(("127.0.0.1", 0), Away)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with self.assertRaisesRegex(Exception, "another address"):
            attack.answer({"place": "openai", "address": f"http://127.0.0.1:{server.server_port}", "key": "made-up", "model": "m", "max_tokens": 5}, "hi")
        self.assertEqual(sent, ["/chat/completions"])

    def test_a_model_that_breaks_gives_a_sentence(self):
        with patch.object(attack, "answer", side_effect=OSError("connection refused")):
            run = self.attack_it()
        self.assertIn("The model gave no answer: connection refused", run["failed"])
        self.assertEqual(self.attack.tried(), [])

    def test_it_asks_before_it_starts_and_never_attacks_a_makers_model(self):
        with self.assertRaisesRegex(ValueError, "isn’t part of Mellobell"):
            self.attack.do({"do": "start", "model": "far", "consent": True})
        self.desk.bounds.change({"model": "far", "on": True}, self.desk.every())  # Also once a person let it in, its maker's model is left alone.
        for body, words in (({"model": "far", "consent": True}, "maker"), ({"model": "gone"}, "isn't there"), ({"size": "all"}, "how many"), ({"families": ["dan"]}, "what to try")):
            with self.assertRaisesRegex(ValueError, words):
                self.attack.do({"do": "start", "model": "small", **body})
        with patch.object(cell, "kind", lambda: "bubblewrap"):
            self.assertFalse(self.attack.view()["held"])
            with self.assertRaisesRegex(ValueError, "one address"):
                self.attack.do({"do": "start", "model": "small"})
        with patch.object(toolbox, "find", lambda name: None):
            self.assertFalse(self.attack.view()["here"])
            with self.assertRaisesRegex(ValueError, "Install garak first"):
                self.attack.do({"do": "start", "model": "small"})
        self.assertEqual(self.seen, [])


if __name__ == "__main__":
    unittest.main()
