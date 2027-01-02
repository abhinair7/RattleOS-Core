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
from launcher import handed  # noqa: E402

# What the page plays, and what it offers besides.
MORNING, MORE = (re.findall(r"'([^']*)'", re.search(rf"{name} = \[(.*?)\];", (ROOT / "site/session.js").read_text(), re.S)[1]) for name in ("MORNING", "MORE"))


# Each kind of answer once. The page has no files, no papers and no other program, and none of these may break because of it.
ASKED = (
    ("What am I missing?", "Mill 2"), ("Which records have mistakes?", "need a look"), ("Which product runs out first?", "runs out first"), ("Give me the project code for Docker and Kubernetes", "comes with Mello"),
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
        cls.folder = Path(folder.name)
        cls.engine = staticmethod(lambda text: real([str(ENGINE), "access" if json.loads(text).get("job") == "access" else "called" if json.loads(text).get("job") == "called" else "ask"], input=text, capture_output=True, text=True, timeout=20).stdout)
        cls.home = cls.folder / "company"
        cls.ask = staticmethod(company.begin(cls.home, cls.engine))

    def talk(self, text, **more):
        return json.loads(self.ask(json.dumps({"do": "talk", "text": text, **more})))

    def test_a_decision_comes_with_what_to_weigh(self):
        a = self.talk("Can we afford a new machine this quarter?")
        self.assertIn("cash forecast", a["say"])
        self.assertEqual(len(a["table"]), 12)
        self.assertNotIn("show me", a["more"])  # It is shown already.
        self.assertIn(ROOT / "launcher/weigh.json", build.needed())  # Without it the page in a browser has the code and not the notes.

    def test_what_a_stranger_types_gets_an_answer(self):
        """Two of these once stopped the page, and the others led nowhere."""
        for text, part in (("what AI model are you?", "No model is set up"), ("make a one page report for my boss", "page is ready"), ("can you migrate us to AWS?", "can’t do that"),
                           ("fix the bug in our login page", "can’t do that"), ("write me a python script", "can’t do that"), ("is my data safe?", "stay on your computer"),
                           ("do you use the cloud?", "stay on your computer"), ("what needs my attention today?", "Order"), ("how are we doing?", "Order"),
                           ("is this real data?", "made up"), ("how do I try this on my own data?", "Run it on your Mac"), ("does this work offline?", "no internet"),
                           ("export this to Excel", "report"), ("give me a summary", "Order"), ("why are sales up?", "month")):
            with self.subTest(text):
                a = self.talk(text)
                self.assertIn(part.lower(), f"{a.get('say')} {a.get('more')}".lower())

    def test_no_question_ends_at_nothing(self):
        """What the page doesn't know, it answers with questions that it does. Every one of those has to have an answer."""
        page = (ROOT / "site/page.js").read_text()
        offered = re.findall(r"'([^']*)'", re.search(r"OFFERS = \[(.*?)\];", page, re.S)[1])
        self.assertGreater(len(offered), 3)
        self.assertIn("OFFERS.map", page)
        for text in offered + ["do we need to buy materials?", "what's in stock?", "who works in production?", "are there any problems I should know about?",
                               "can I trust these numbers?", "how do you work?", "what can't you do?", "is it free?", "email Polar about the money"]:
            with self.subTest(text):
                self.assertTrue(self.talk(text).get("say"))
        self.assertIn("reminder to Polar", self.talk("email Polar about the money")["say"])

    def test_no_confident_wrong_answer(self):
        """Each of these once got an answer that was false or about something else."""
        for text, said in (("when is order 50 due?", "Order 50 for Cobalt Space Labs is open"), ("what is the status of order 47?", "Order 47 for"),
                           ("when is invoice 30 due?", "Invoice 30 to Polar"), ("when is order 999 due?", "no order 999"),
                           ("do we have enough stock?", "Not of everything"), ("what's our biggest risk?", "Send out orders")):
            with self.subTest(text):
                self.assertIn(said, self.talk(text).get("say") or "")
        self.assertNotEqual(self.talk("why is our margin so thin?").get("id"), "craft")

    def test_a_finance_directors_morning(self):
        home = self.folder / "morning"
        ask, approve = company.begin(home, self.engine), ""
        talk = lambda text: json.loads(ask(json.dumps({"do": "talk", "text": text})))  # noqa: E731
        read = lambda name: business.run(home / "company.sqlite", name, {})  # noqa: E731
        late = sum(i["total"] for i in read("invoices") if i["status"] == "overdue")
        on_order = sum(p["total"] for p in read("purchases") if p["status"] == "open")
        first = next(i for i in read("invoices") if i["status"] == "overdue")
        owes = {}
        for i in read("invoices"):
            if i["status"] == "overdue":
                owes[i["customer"]] = owes.get(i["customer"], 0) + i["total"]
        held = next(o for o in read("orders") if o["status"] == "open" and o["customer"] == max(owes, key=owes.get))
        self.assertGreater(len(MORNING) + len(MORE), 12)
        said = {}
        for step in MORNING + MORE:
            text = step.replace("{late}", str(first["id"])).replace("{held}", str(held["id"])).replace("{approve}", approve)
            a = said[step] = talk(text)
            self.assertTrue(a.get("say"), text)
            self.assertNotRegex(a["say"], r"didn.t understand|don.t say|only answer", text)
            approve = next(iter(re.findall(r"approve \d+", a["say"])), approve)
        self.assertIn(f"{late / 100:,.2f}".removesuffix(".00"), said["What\u2019s our cash position?"]["say"])
        self.assertIn("no bank balance", said["What\u2019s our cash position?"]["more"])
        self.assertIn(f"{on_order / 100:,.2f}".removesuffix(".00"), said["How much do we owe suppliers?"]["say"])
        self.assertIn("letter", said["Email the people who owe us"])
        argued = said["Ship order {held}"]
        self.assertTrue(argued["card"] and argued["against"] and f"{owes[held['customer']] / 100:,.2f}".removesuffix(".00") in argued["more"])
        self.assertTrue(said["But they always pay"]["waiting"])
        self.assertIn("invoices they paid", said["But they always pay"]["say"] + said["But they always pay"]["more"])
        self.assertEqual(next(o for o in read("orders") if o["id"] == held["id"])["status"], "open")
        self.assertTrue(said["Mark invoice {late} as paid"]["card"] and said["Yes"]["changed"])
        self.assertIn(f"{(late - first['total']) / 100:,.2f}".removesuffix(".00"), said["What\u2019s our cash position now?"]["say"])
        self.assertTrue(said["{approve}"]["say"].startswith("Done"))
        self.assertIn("Tom Becker", said["{approve}"]["say"])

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

    def test_nothing_changes_without_a_yes_and_nothing_is_made_up(self):
        before = business.run(self.home / "company.sqlite", "orders", {})
        self.assertTrue(self.talk("Ship order 48")["card"])
        self.assertEqual(business.run(self.home / "company.sqlite", "orders", {}), before)
        self.assertIn("Nothing was changed", self.talk("No")["say"])
        self.talk("Yes")  # Nothing waits any more, so this agrees to nothing.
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
            done = subprocess.Popen([sys.executable, "-I", "-c", "import sys, json; sys.path[:0] = ['site', '.']; import company; say = company.begin('home', lambda text: json.dumps({'answers': [], 'missed': [], 'found': []})); [print(json.loads(say(json.dumps({'do': 'talk', 'text': q}))).get('say')) for q in json.loads(sys.argv[1])]", json.dumps([q for q, _ in ASKED])],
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
        dock = re.findall(r"'([^']*)'", re.search(r"DOCK = \[(.*?)\];", (ROOT / "site/session.js").read_text(), re.S)[1])
        asked = {ask for name in dock for _, ask, _ in handed.app(name)[4]}
        self.assertEqual((len(dock), sorted(asked - set(MORNING + MORE))), (4, []))  # Whatever an app asks is tried.
        for name in ("site/session.js", "site/worker.js", "site/company.js", "launcher/page/light.js"):
            self.assertNotIn("http", (ROOT / name).read_text(), name)
        page = (ROOT / "site/page.js").read_text()  # Its one address is the line that a person copies, and it is never loaded.
        self.assertEqual(re.findall(r"https?:(?!//www[.]w3[.]org/2000/svg)", page), [])
        for name, (url, sha) in json.loads((ROOT / "site/python.json").read_text())["files"].items():
            self.assertRegex(url, r"@\d+\.\d+\.\d+/" + re.escape(name) + "$")
            self.assertRegex(sha, r"^[0-9a-f]{64}$")


if __name__ == "__main__":
    unittest.main()
