"""Who knows what: every field has its person, a question brings the notes that fit, and a guest sees no records."""

from pathlib import Path
import re
import tempfile
import unittest

from launcher import colleagues, experts, industry, office
from launcher.desk import Desk
from launcher.policy import Policy


class Experts(unittest.TestCase):
    def test_every_line_of_work_has_somebody(self):
        for f in industry.fields():
            for line in f["lines"]:
                self.assertTrue(experts.of_lines([(f["id"], line["id"])]) or f["id"] == "making", f"{f['id']}: {line['id']}")  # Whoever makes things has Production.
        trades = {f["id"] for f in industry.fields()} | {line["id"] for f in industry.fields() for line in f["lines"]}
        for k, e in experts.fields().items():
            self.assertLessEqual(set(e["trade"]), trades, k)

    def test_every_department_and_field_knows_its_trade(self):
        self.assertEqual(set(colleagues.TEAM), {i for i, *_ in office.USUAL})
        self.assertEqual(set(experts.all_()), set(colleagues.TEAM) | set(experts.fields()) | {"judgment"})
        names = [*(c.name for c in colleagues.TEAM.values()), *(e["who"] for e in experts.fields().values())]
        self.assertEqual(len(names), len(set(names)))
        for k, e in experts.all_().items():
            self.assertGreaterEqual(len(e["notes"]), 6, k)
            self.assertTrue(e["covers"], k)
            for n in e["notes"]:
                self.assertRegex(n, r"^[A-Z][^:]{1,40}: .{40,}[.!?)]$", k)
                self.assertLess(len(n), 420, k)

    def test_nobody_claims_an_exam(self):
        text = " ".join([*(colleagues.brief({"id": i, "name": n}, "exam certificate") for i, n, _ in office.USUAL), *(experts.brief(k, "exam certificate", False) for k in experts.fields())])
        self.assertIsNone(re.search(r"(?i)you(?: are|\u2019re|r)[^.]{0,30}(?:certified|licensed|certificat)", text))

    def test_a_question_brings_the_notes_that_fit(self):
        for k, question, note in (("people", "Somebody worked 50 hours one week and 30 the next. Is overtime due?", "Overtime"), ("law", "They want to settle before the deposition", "Settlement"), ("chips", "The wafer map shows a ring", "Wafer maps"),
                                  ("space", "How many stages does it need?", "Staging"), ("software", "Should this be an agent or a workflow?", "Workflow or agent"), ("security", "Ransomware on the file server", "Ransomware"), ("data", "One spark task runs forever because of skew", "Skew")):
            self.assertTrue(any(n.startswith(note) for n in experts.notes(k, question)), (question, [n[:20] for n in experts.notes(k, question)]))
        self.assertEqual(experts.notes("law", "Hello there"), [])
        self.assertLess(max(len(experts.brief(k, " ".join(e["notes"]), False)) for k, e in experts.fields().items()), 6500)

    def test_somebody_is_brought_to_the_person_of_a_field(self):
        for text, who, new in (("I'm a new lawyer", "law", True), ("Take me to space", "space", False), ("I want to talk to Helindor", "solar", False), ("We are a solar company", "solar", False), ("We are a car maker", "cars", False), ("We are a dental clinic", "care", False), ("Who can help me with a rocket?", "space", False), ("I am a junior attorney.", "law", True)):
            self.assertEqual(experts.entered(text), (who, new), text)
        for text in ("I am tired", "Take me to finance", "Who owes us money?", "I'm a bit lost", ""):
            self.assertIsNone(experts.entered(text), text)


class Guests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.desk = Desk(Path(cls.temp.name).resolve(), Policy(True), lambda: [], lambda model, consent: None)
        cls.desk.start({"name": "Orion", "sample": True})

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_a_guest_sees_no_records(self):
        ours = office.trade(self.desk)
        for k in experts.fields():
            ops, documents, brief, private = office.reads(self.desk, f"expert:{k}", "What do our people earn?")
            self.assertEqual((bool(ops), documents, private), (k in ours, k in ours, ""), k)
            self.assertEqual("none of this company" in brief, k not in ours)
        with self.assertRaises(ValueError):
            office.reads(self.desk, "expert:nobody", "")

    def test_whoever_does_the_figures_reads_nothing_about_people(self):
        ops, _, _, private = office.reads(self.desk, "data", "What do our people earn?")
        self.assertTrue({"orders", "invoices", "machines"} <= ops)
        self.assertEqual(private, "")

    def test_the_person_of_a_field_answers(self):
        say = lambda text, at=None: office.do(self.desk, {"do": "ask", "text": text, "room": at})  # noqa: E731
        self.assertEqual(say("I'm a new lawyer")["room"], "expert:law")
        self.assertEqual(say("What delta-v with an Isp of 311, a full mass of 549,054 and an empty mass of 130,000?")["room"], "expert:space")
        self.assertEqual(say("Break-even with fixed costs of $50,000, a price of $25 and variable costs of $15")["room"], "finance")
        at = lambda text, room=None: office.do(self.desk, {"do": "where", "text": text, "room": room})["room"]  # noqa: E731
        self.assertEqual(at("What limits a rocket most?"), "expert:space")
        self.assertEqual(at("And why is that?", "expert:law"), "expert:law")
        self.assertEqual(at("Who owes us money?", "expert:law"), "finance")


if __name__ == "__main__":
    unittest.main()
