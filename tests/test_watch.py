"""Questions that a company's own tables answer without a model, and those that stand on the start screen."""

import os
from datetime import date, timedelta
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch

from apps import business
from launcher import bases, watch
from launcher.desk import Desk
from tests.test_desk import Policy

day = lambda n: (date.today() + timedelta(days=n)).strftime("%m/%d/%Y")  # noqa: E731
CONTRACTS = "Customer,Site,Yearly Amt,End Date,Phone\n" + "".join(f"{name},{site},{amount},{end},{phone}\n" for name, site, amount, end, phone in (
    ("Rudy's Diner", "Memorial Dr", 3200, day(10), "918 555 0161"), ("Blue Dome BBQ", "S Lewis", 1200, day(45), ""), ("Cherry Cafe", "Memorial Dr", 6500, day(200), "918 555 0162"),
    ("St. Mark's School", "Main", 950, "", "918 555 0163"), ("Hank's Burgers", "S Lewis", 1450, day(-20), "918 555 0164")))


@unittest.skipUnless(bases.ENGINE.is_file(), "needs make engine")
class Watching(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.desk = Desk(Path(folder.name).resolve() / "company", Policy(True), list, None)
        self.addCleanup(self.desk.bases.stop)
        self.desk.home.mkdir(mode=0o700, parents=True, exist_ok=True)
        business.start(self.desk.file, "Harbor Heating")
        columns = bases.ask("-", {"do": "look", "csv": CONTRACTS})["columns"]
        self.id = self.desk.bases.do({"do": "create", "name": "Contracts", "tables": [{"name": "Contracts", "columns": columns}]})["id"]
        self.desk.bases.do({"do": "import", "id": self.id, "table": "Contracts", "csv": CONTRACTS})

    def ask(self, question):
        return self.desk.asked({"text": question})["records"]

    def test_a_question_that_the_records_do_not_know_goes_to_the_tables(self):
        [said] = self.ask("Which contracts end in the next 60 days?")
        self.assertEqual((said["window"], said["value"], [r[0] for r in said["rows"]]), ("bases", 2, ["Rudy's Diner", "Blue Dome BBQ"]))
        self.assertIn("2 of 5 in Contracts", said["text"])
        self.assertIn("Yearly Amt comes to 4,400.", said["text"])
        self.assertIn("1 more has no End Date, so it isn’t counted.", said["text"], "what is missing from a list to work from is said")
        self.assertEqual(said["go"], {"id": self.id, "table": "Contracts", "question": "Which contracts end in the next 60 days?"})
        [said] = self.ask("total yearly amt per site")
        self.assertEqual((said["columns"], said["rows"]), (["Site", "Rows", "Yearly Amt"], [["Memorial Dr", 2, 9700], ["S Lewis", 2, 2650], ["Main", 1, 950]]))
        self.assertEqual(self.ask("Which site has the fewest contracts?")[0]["text"], "Main has the fewest, 1 of 5 in Contracts.")
        self.assertEqual(self.ask("Which site has the most contracts?")[0]["text"], "Memorial Dr and S Lewis have the most, 2 each of 5 in Contracts.")
        self.assertEqual(self.ask("What is the average yearly amt?")[0]["text"], "Yearly Amt is on average 2,660 for 5 in Contracts.")
        self.assertEqual(self.ask("Which site brings in the most?")[0]["text"], "Memorial Dr has the highest Yearly Amt, 9,700 of 13,300, in Contracts.")
        [said] = self.ask("top 2 customers by yearly amt")
        self.assertEqual([r[0] for r in said["rows"]], ["Cherry Cafe", "Rudy's Diner"])
        [said] = self.ask("most expensive contracts")
        self.assertTrue(said["text"].endswith("The highest Yearly Amt comes first."), said["text"])
        [said] = self.ask("contracts per month")
        self.assertEqual((said["columns"][0], said["rows"][-1][0], sum(r[1] for r in said["rows"])), ("Month", "Empty", 5))
        self.assertRegex(said["rows"][0][0], r"^[A-Z][a-z]{2} 20\d\d$")

    def test_a_small_number_is_not_rounded_away(self):
        self.assertEqual([watch.number(n) for n in (0.0042, 0.889, 0.05, 1234.5, 0.0, 7)], ["0.0042", "0.89", "0.05", "1,234.5", "0", "7"])

    def test_a_word_that_means_nothing_there_is_not_passed_over(self):
        for question in ("Which contracts in Tulsa end in the next 60 days?", "Which contracts are profitable?", "Which contracts did Ray sign?"):
            self.assertEqual(self.ask(question), [], question)

    def test_the_records_go_first_once_they_hold_any(self):
        self.assertEqual(self.ask("How many customers do we have?")[0]["window"], "bases", "an empty list says nothing, and the contracts name customers")
        business.run(self.desk.file, "add_customer", {"name": "Rudy's Diner"})
        said = self.ask("How many customers do we have?")[0]
        self.assertEqual((said["window"], said["value"]), ("customers", 1))

    def test_a_table_on_a_server_is_not_asked(self):
        with patch.object(self.desk.bases, "away", return_value={"server": 1}):
            self.assertEqual(self.ask("Which contracts end in the next 60 days?"), [])

    def test_a_damaged_table_does_not_silence_the_others(self):
        other = self.desk.bases.do({"do": "create", "name": "Other", "tables": [{"name": "Vans", "columns": [{"name": "Van", "kind": "text"}]}]})["id"]
        self.desk.bases.file(other).write_bytes(b"not a database" * 90)
        self.assertEqual(len(self.ask("Which contracts end in the next 60 days?")), 1)

    def test_a_question_is_kept_and_worked_out_anew(self):
        shown = self.desk.pins.do({"question": "  Which contracts end   in the next 60 days? "})["pins"]
        self.assertEqual((shown[0]["question"], shown[0]["text"]), ("Which contracts end in the next 60 days?", "2 of 5 in Contracts. Yearly Amt comes to 4,400. 1 without End Date."))
        self.desk.bases.do({"do": "add", "id": self.id, "table": "Contracts", "values": {"Customer": "Zink", "Yearly Amt": 600, "End Date": (date.today() + timedelta(days=5)).isoformat()}})
        self.assertIn("3 of 6 in Contracts. Yearly Amt comes to 5,000.", self.desk.pins.view()["pins"][0]["text"])
        held = self.desk.pins.file.read_text()
        self.assertNotIn("Rudy", held)
        self.assertNotIn("4,400", held, "the question is kept, and nothing of what came of it")
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(self.desk.pins.file.stat().st_mode), 0o600)
        with self.assertRaisesRegex(ValueError, "already"):
            self.desk.pins.do({"question": "Which contracts end in the next 60 days?"})

    def test_a_question_asked_inside_a_table_stays_with_it(self):
        self.desk.pins.do({"question": "ends in the next 60 days", "base": self.id, "table": "Contracts"})
        self.assertEqual(self.desk.pins.view()["pins"][0]["value"], 2)
        self.desk.pins.do({"question": "How many customers do we have?"})
        self.assertEqual([p["gone"] for p in self.desk.pins.view()["pins"]], [False, False])
        self.desk.bases.do({"do": "delete", "id": self.id})
        first, second = self.desk.pins.view()["pins"]
        self.assertTrue(first["gone"])
        self.assertIn("No answer any more", first["text"])
        self.assertFalse(second["gone"])
        self.assertEqual([p["question"] for p in self.desk.pins.do({"remove": first["id"]})["pins"]], ["How many customers do we have?"])

    def test_the_list_has_an_end_and_a_damaged_one_does_no_harm(self):
        for n in range(6):
            self.desk.pins.do({"question": f"How many customers do we have? {n}"})
        with self.assertRaisesRegex(ValueError, "up to 6"):
            self.desk.pins.do({"question": "One more"})
        for bad in ("", "x" * 301, None):
            with self.assertRaisesRegex(ValueError, "300 characters"):
                self.desk.pins.do({"question": bad})
        for damaged in ("{", "7", '[1, {"question": 5}, null]'):
            self.desk.pins.file.write_text(damaged)
            self.assertEqual(self.desk.pins.view(), {"pins": []})


if __name__ == "__main__":
    unittest.main()
