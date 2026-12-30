"""The page in a browser runs the same code, so what it says is held against the records here, with every other program out of reach."""

import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "site"))

import build  # noqa: E402
import company  # noqa: E402
from apps import business  # noqa: E402
from apps.figures import ENGINE  # noqa: E402

PAGE = (ROOT / "site/page.js").read_text()
OFFERED = [t for block in re.findall(r"const (?:TRIES|MORE) = (.+)|const all = (.+)", PAGE) for t in re.findall(r"'([A-Z][^']+\?|Build a [^']+)'", "".join(block))]


# Each kind of answer once. The page has no files, no papers and no other program, and none of these may break because of it.
ASKED = (
    ("What am I missing?", "Mill 2"), ("Which records have mistakes?", "need a look"), ("Which product runs out first?", "runs out first"), ("Give me the project code for Docker and Kubernetes", "comes with Mellobell"),
    ("Do we need Kubernetes?", "Kubernetes"), ("Do we need fine-tuning?", "No."), ("Build a RAG pipeline over our documents", "papers"), ("Which guardrails do we have?", "changed, sent or paid"), ("Make a test set from our records", "questions with known right answers"),
    ("Error: deployment \"shop\" exceeded its progress deadline\nexit code 1", "ready"), ("Check this against our papers: Every tracker is tested for 48 hours.", "no papers"), ("Make a business case", "customers pay sooner"),
    ("Prepare me for a call", "With whom?"), ("What is an ontology for?", "names the things"),
    ("Requirements\n5+ years of Python and FastAPI\nExperience with LangGraph, Docker and Kubernetes\nWork with customers on site\nResponsibilities\nBuild RAG and agents\nEvaluate models", ""),
)


class Site(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        real, folder = subprocess.run, tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        keep = mock.patch.object(subprocess, "run", real)  # begin() puts the reader of the browser there.
        keep.start()
        cls.addClassCleanup(keep.stop)
        cls.home = Path(folder.name) / "company"
        cls.ask = staticmethod(company.begin(cls.home, lambda text: real([str(ENGINE), "ask"], input=text, capture_output=True, text=True, timeout=20).stdout))

    def talk(self, text, **more):
        return json.loads(self.ask(json.dumps({"do": "talk", "text": text, **more})))

    def test_whatever_it_offers_has_an_answer(self):
        self.assertGreater(len(OFFERED), 12)
        for text in OFFERED:
            a = self.talk(text)
            self.assertTrue(a.get("say") or a.get("crew"), text)

    def test_the_numbers_are_those_of_the_records(self):
        read = lambda name: business.run(self.home / "company.sqlite", name, {})  # noqa: E731
        owes = sum(c["owes"] for c in read("customers"))
        self.assertIn(f"{owes / 100:,.2f}", self.talk("Who owes us money?")["say"])
        rows = json.loads(self.ask('{"do": "drawer", "drawer": "runs"}'))["table"]
        ended = [r for r in rows if r[3] != "Still running"]
        mine, others = [r for r in ended if r[0] == "Mill 2"], [r for r in ended if r[0] != "Mill 2"]
        self.assertIn(f"{sum(bool(r[3]) for r in mine)} of {len(mine)} against {sum(bool(r[3]) for r in others)} of {len(others)}", self.talk("What am I missing?")["say"])
        for d in json.loads(self.ask('{"do": "drawers"}'))["drawers"]:
            self.assertEqual(len(json.loads(self.ask(json.dumps({"do": "drawer", "drawer": d["id"]})))["table"]), d["count"], d["name"])

    def test_nothing_changes_and_nothing_is_made_up(self):
        before = business.run(self.home / "company.sqlite", "orders", {})
        self.assertIn("only answer", self.talk("Ship order 48")["say"])
        self.assertEqual(business.run(self.home / "company.sqlite", "orders", {}), before)
        self.assertIsNone(self.talk("What is the weather?")["say"])
        self.assertIn("takes an AI model", self.talk("How many panels fit on my roof?")["say"])

    def test_a_large_thing_is_talked_through_to_the_end(self):
        c, given = self.talk("Build a trading terminal")["crew"], {}
        for _ in range(12):
            if not c["ask"]:
                break
            given[c["ask"]["id"]] = c["ask"]["ways"][0]
            c = self.talk(c["text"], given=given)["crew"]
        self.assertTrue(c["verdict"]["say"] and c["steps"] and c["brief"])

    def test_the_pack_holds_what_is_needed_and_nothing_that_reaches_out(self):
        with tempfile.TemporaryDirectory() as folder:
            build.build(Path(folder))
            with zipfile.ZipFile(Path(folder) / "mellobell.zip") as z:
                z.extractall(Path(folder) / "x")
                code = {n: z.read(n).decode() for n in z.namelist() if n.endswith(".py")}
            for name, text in code.items():
                self.assertNotRegex(text, r"(?m)^\s*(?:import|from) (?:socket|ssl|urllib|http|requests|ctypes)\b", name)
            done = subprocess.Popen([sys.executable, "-I", "-c", "import sys, json; sys.path[:0] = ['site', '.']; import company; say = company.begin('home', lambda text: json.dumps({'answers': [], 'missed': []})); [print(json.loads(say(json.dumps({'do': 'talk', 'text': q}))).get('say')) for q in json.loads(sys.argv[1])]", json.dumps([q for q, _ in ASKED])],
                                    cwd=Path(folder) / "x", stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            out, err = done.communicate(timeout=60)
            self.assertEqual(len(out.splitlines()), len(ASKED), out + err)
            for (question, answer), said in zip(ASKED, out.splitlines()):
                self.assertIn(answer, said, question)

    def test_the_page_loads_only_from_its_own_address(self):
        rule = re.search(r'Content-Security-Policy" content="([^"]+)"', (ROOT / "site/index.html").read_text())[1]
        self.assertNotIn("http", rule)
        self.assertIn("default-src 'none'", rule)
        self.assertNotIn("unsafe-inline", rule)
        for name in ("page.js", "worker.js", "company.js"):
            self.assertNotIn("http", (ROOT / "site" / name).read_text(), name)
        for name, (url, sha) in json.loads((ROOT / "site/python.json").read_text())["files"].items():
            self.assertRegex(url, r"@\d+\.\d+\.\d+/" + re.escape(name) + "$")
            self.assertRegex(sha, r"^[0-9a-f]{64}$")


if __name__ == "__main__":
    unittest.main()
