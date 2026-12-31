"""Questions that reach across several tables: what Rattle OS reads by itself, how the SQL of a model is checked, and what no AI gets to see."""

import csv
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import time
import unittest
from unittest import mock

from launcher import asking, bases, bounds, watch
from launcher.desk import Desk
from launcher.policy import HOST
from tests.test_documents import Policy

TODAY = "2026-12-24T09:00:00Z"
TABLES = {
    "Customers": (["Customer:text", "City:text", "Card number:text"], [["Harbor Dental", "Boston", "4111 1111"], ["Mill River Print", "Lowell", "4222 2222"], ["Quincy Cold Storage", "Boston", "4333 3333"]]),
    "Sites": (["Site:text", "Customer:text", "Size:number"], [["S1", "Harbor Dental", 100], ["S2", "Harbor Dental", 300], ["S3", "Mill River Print", 50], ["S4", "Quincy Cold Storage", 900]]),
    "Visits": (["Site:text", "Day:date", "Hours:number", "Pay:number", "Done:yes"], [["S1", "2026-10-05", 2, 40, "yes"], ["S1", "2026-11-09", 3, 40, "yes"], ["S2", "2026-11-20", 1, 50, "no"], ["S3", "2026-09-01", 4, 30, "yes"], ["S3", "2026-11-02", 6, 30, "yes"], ["S1", "2026-12-24", 2, 40, "no"]]),
}
MODEL = {"id": "small", "label": "Small", "model": "small", "place": "here", "remote": False, "cloud": False, "tools": True}


@unittest.skipUnless(bases.ENGINE.is_file(), "needs make engine")
class Case(unittest.TestCase):
    def setUp(self):
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.home = Path(held.name).resolve()
        self.desk = Desk(self.home, Policy(True), lambda: [MODEL], lambda model, consent: None)
        self.addCleanup(self.desk.close)
        self.bases = self.desk.bases
        tables = [{"name": n, "columns": [dict(zip(("name", "kind"), c.split(":"))) for c in columns]} for n, (columns, _) in TABLES.items()]
        self.id = self.bases.do({"do": "create", "name": "Service", "tables": tables})["id"]
        self.file = self.bases.file(self.id)
        for name, (columns, rows) in TABLES.items():
            out = io.StringIO()
            csv.writer(out).writerows([[c.split(":")[0] for c in columns], *rows])
            self.bases.do({"do": "import", "id": self.id, "table": name, "csv": out.getvalue()})

    def engine(self, what, **more):
        return bases.ask(self.file, {"do": what, "at": TODAY, **more})

    def asked(self, question):
        return next((a for a in self.engine("asked", question=question)["answers"] if not a["unknown"]), None)

    def query(self, sql, question="", **more):
        return self.engine("query", sql=sql, question=question, **more)

    def names(self, a, column=0):
        return sorted(r[1:][column] for r in self.engine("rows", table=a["table"], where=a["where"])["rows"])


class ReadingTest(Case):
    def test_the_links_between_tables_are_found_in_the_data(self):
        self.assertEqual({tuple(t[:4]) for t in self.engine("ties")["ties"]}, {("Sites", "Customer", "Customers", "Customer"), ("Visits", "Site", "Sites", "Site")})

    def test_a_question_follows_them(self):
        a = self.asked("which customers have no visits since november 15?")
        self.assertEqual(self.names(a), ["Mill River Print", "Quincy Cold Storage"])
        self.assertEqual({(s[0], s[2]) for s in a["path"]}, {("Visits", "Sites"), ("Sites", "Customers")})
        a = self.asked("total hours of visits per customer")
        self.assertEqual({g[0]: g[2] for g in a["groups"]}, {"Harbor Dental": 8, "Mill River Print": 10})

    def test_no_row_is_counted_twice(self):
        # Three visits lead to site S1. Its size must not be added up three times.
        self.assertIsNone(self.asked("total size of visits"))
        with self.assertRaisesRegex(ValueError, "once for every row"):
            self.query("SELECT SUM(s.size) FROM visits v JOIN sites s ON v.site = s.site", "total size of the sites with visits", strict=True)

    def test_what_isnt_known_is_said_and_never_dropped(self):
        self.assertIsNone(self.asked("which customers never complained?"))
        self.assertIn("complained", self.engine("near", question="which customers never complained?")["unknown"])

    def test_the_query_it_shows_is_the_one_that_was_run(self):
        a = self.query("SELECT SUM(hours) FROM visits WHERE done = 'yes'")
        with sqlite3.connect(self.file) as db:
            # Plain SQLite runs it, without anything of ours.
            self.assertEqual(db.execute(a["sql"]).fetchone()[0], a["rows"][0][0])
        self.assertEqual(a["rows"], [[15]])

    def test_each_thing_standing_once_is_no_answer_to_which_has_the_most(self):
        self.assertIsNone(self.asked("Which customer has the most customers?"))


class QueryTest(Case):
    """SQL that a model or a person wrote. It is read, held against the tables and the question, and written anew."""

    def test_what_a_small_model_gets_wrong_is_put_right(self):
        for sql, rows in (
            # A customer with three visits is one customer.
            ("SELECT c.customer FROM customers c JOIN sites s ON c.customer = s.customer JOIN visits v ON v.site = s.site WHERE v.done = 1", [["Harbor Dental"], ["Mill River Print"]]),
            ("SELECT city, COUNT(*) FROM customers WHERE city = 'boston' GROUP BY city", [["Boston", 2]]),
            ("SELECT customer FROM customers WHERE customer NOT IN (SELECT s.customer FROM sites s JOIN visits v ON v.site = s.site)", [["Quincy Cold Storage"]]),
            # A condition on what may be missing belongs to the link, or nobody would be missing.
            ("SELECT s.site FROM sites s LEFT JOIN visits v ON v.site = s.site WHERE v.done = 1 AND v.site IS NULL", [["S2"], ["S4"]]),
        ):
            with self.subTest(sql):
                self.assertEqual(sorted(self.query(sql)["rows"]), rows)

    def test_what_fits_nothing_says_why(self):
        for sql, why in (("SELECT name FROM clients", "clients"), ("SELECT town FROM customers", "town"), ("SELECT customer FROM customers WHERE city = 'Paris'", "Paris"),
                         ("SELECT c.customer FROM customers c JOIN visits v ON c.customer = v.site", "Join by")):
            with self.subTest(sql), self.assertRaisesRegex(ValueError, why):
                self.query(sql, strict=True)

    def test_it_can_only_read(self):
        for sql in ("DELETE FROM customers", "DROP TABLE customers", "SELECT customer FROM customers; DELETE FROM customers", "UPDATE customers SET city = 'X'", "PRAGMA writable_schema = 1",
                    "ATTACH DATABASE '/tmp/x' AS x", "SELECT load_extension('x')", "SELECT readfile('/etc/passwd')", "SELECT name FROM sqlite_master", "SELECT * FROM pragma_table_info('Customers')",
                    "INSERT INTO customers SELECT * FROM customers", "WITH x AS (DELETE FROM customers RETURNING *) SELECT * FROM x"):
            with self.subTest(sql), self.assertRaises(ValueError):
                self.query(sql, person=True)
        self.assertEqual(self.engine("rows", table="Customers")["total"], 3)

    def test_a_day_number_or_name_that_nobody_said_is_not_taken(self):
        for question, sql, told in (("How many visits aren't done?", "SELECT COUNT(*) FROM visits WHERE done = 0 AND day >= '2026-11-01'", "2026-11-01"),
                                    ("Which visits took long?", "SELECT site FROM visits WHERE hours > 3", "3"),
                                    ("Which customers have sites?", "SELECT customer FROM customers WHERE city = 'Boston'", "Boston")):
            with self.subTest(question), self.assertRaisesRegex(ValueError, told):
                self.query(sql, question, strict=True)

    def test_which_one_is_one_and_not_the_whole_list(self):
        sql = "SELECT s.customer, SUM(v.hours) AS hours FROM visits v JOIN sites s ON s.site = v.site GROUP BY s.customer"
        self.assertEqual(self.query(sql + " ORDER BY hours DESC", "Which customer had the most hours of visits?")["rows"], [["Mill River Print", 10]])
        self.assertEqual(self.query(sql + " ORDER BY hours DESC", "Hours of visits for each customer?")["of"], 2)
        with self.assertRaisesRegex(ValueError, "LIMIT 1"):
            self.query(sql, "Which customer had the most hours of visits?", strict=True)

    def test_words_that_the_query_doesnt_account_for_are_named(self):
        a = self.query("SELECT COUNT(*) FROM visits WHERE done = 0", "How many visits that aren't done were cancelled by the weather?")
        self.assertIn("weather", a["left"])
        self.assertNotIn("visits", a["left"])

    def test_it_says_in_plain_words_what_it_does(self):
        a = self.query("SELECT s.customer, SUM(v.hours) AS hours FROM visits v JOIN sites s ON s.site = v.site WHERE v.done = 1 GROUP BY s.customer ORDER BY hours DESC LIMIT 1", "Which customer had the most hours of visits that are done?")
        said = " / ".join(watch.plain(a["told"]))
        for part in ("Visits", "Sites", "Done", "for each Customer", "highest"):
            self.assertIn(part, said)
        found = watch.queried(self.file, a, "?")
        self.assertIn("Mill River Print", found["text"])

    def test_last_month_is_another_one_a_month_later(self):
        sql, question = "SELECT COUNT(*) FROM visits WHERE day BETWEEN '2026-11-01' AND '2026-11-30'", "How many visits last month?"
        self.assertEqual(self.query(sql, question)["rows"], [[3]])
        later = bases.ask(self.file, {"do": "query", "at": "2027-01-10T09:00:00Z", "sql": sql, "question": question, "was": "2026-12-24", "person": True})
        self.assertIn("2026-12-01", later["sql"])
        self.assertEqual((later["rows"], later["day"]), ([[1]], "2027-01-10"))


class ModelTest(Case):
    def read(self, question, *says):
        self.sent, says = [], iter(says)
        return asking.read(lambda request: self.sent.append(request) or next(says), lambda given: bases.ask(self.file, given), question, TODAY)

    def test_a_model_writes_a_query_and_is_told_what_was_wrong_with_it(self):
        right = "SELECT customer FROM customers WHERE customer NOT IN (SELECT s.customer FROM sites s JOIN visits v ON v.site = s.site WHERE v.day >= '2026-11-15')"
        said = self.read("Who did we neglect since november 15?", "SELECT name FROM clients", f"```sql\n{right}\n```")
        self.assertEqual(sorted(r[0] for r in said["answer"]["rows"]), ["Mill River Print", "Quincy Cold Storage"])
        self.assertEqual(said["answer"]["left"], ["neglect"])
        self.assertIn("clients", self.sent[1]["messages"][-1]["content"])
        self.assertIn("Today is Thursday, 2026-12-24", self.sent[0]["messages"][1]["content"])

    def test_an_answer_that_leaves_words_out_goes_back_once(self):
        said = self.read("How many hours of visits were done in Boston?", "SELECT SUM(hours) FROM visits WHERE done = 1", "SELECT SUM(v.hours) FROM visits v JOIN sites s ON s.site = v.site JOIN customers c ON c.customer = s.customer WHERE v.done = 1 AND c.city = 'Boston'")
        self.assertIn("“boston”", self.sent[1]["messages"][-1]["content"])
        self.assertEqual((said["answer"]["rows"], said["answer"]["left"]), ([[5]], []))

    def test_it_can_say_that_no_column_holds_it(self):
        self.assertEqual(self.read("Which customers are angry?", "CANNOT ANSWER: how a customer feels")["missing"], "how a customer feels")

    def test_it_gives_up_after_a_few_tries(self):
        with self.assertRaisesRegex(ValueError, "couldn't write"):
            self.read("Who?", *["nothing"] * asking.TRIES)
        self.assertEqual(len(self.sent), asking.TRIES)

    def test_it_is_told_what_there_is_and_no_rows(self):
        self.read("How is Harbor Dental doing?", "CANNOT ANSWER: how it is doing")
        text = json.dumps(self.sent[0])
        self.assertIn("\\u201cHarbor Dental\\u201d is a value of customers.customer", text)
        self.assertNotIn("2026-11-09", text)


class KeptTest(Case):
    """A column that a person keeps from AI."""

    def setUp(self):
        super().setUp()
        self.bases.apart({"id": self.id, "table": "Customers", "column": "Card number", "yes": True})

    def test_no_model_learns_that_it_exists(self):
        sheet = json.dumps(self.engine("sheet", question="Whose card number is 4111 1111?"))
        self.assertNotIn("card", sheet.lower())
        self.assertNotIn("4111", sheet)
        for sql in ("SELECT customer FROM customers WHERE card_number = '4111 1111'", "SELECT * FROM customers WHERE \"Card number\" IS NOT NULL", "SELECT \"Card number\" FROM \"Customers\""):
            with self.assertRaisesRegex(ValueError, "(?i)card.number"):
                self.query(sql)
        self.assertNotIn("4111", json.dumps(self.query("SELECT * FROM customers")))

    def test_a_person_still_sees_it_and_asks_about_it(self):
        self.assertIn("4111 1111", str(self.bases.do({"do": "rows", "id": self.id, "table": "Customers"})["rows"]))
        said = self.desk.asking.ask({"id": self.id, "question": "Whose card is it?", "sql": "SELECT customer FROM customers WHERE card_number = '4111 1111'"})
        self.assertEqual(said["answer"]["rows"][0][0], "Harbor Dental")
        self.assertTrue(said["apart"])

    def test_the_page_cant_ask_as_someone_else(self):
        with self.assertRaises(ValueError):
            self.bases.do({"do": "query", "id": self.id, "person": True, "sql": "SELECT * FROM customers"})

    def test_the_switch_is_logged_and_ends_what_is_being_written(self):
        self.desk.start({"name": "Service", "currency": "USD"})
        with mock.patch.object(self.desk, "interrupt") as ends:
            self.desk.post("/api/desk/apart", {"id": self.id, "table": "Customers", "column": "City", "yes": True})
            ends.assert_called_once()
        self.assertIn("No AI gets to see City of Customers in Service.", bounds.decided(self.desk).values())
        with self.assertRaises(ValueError):  # There is one way to it, and that one is logged.
            self.desk.post("/api/desk/bases", {"do": "apart", "id": self.id, "table": "Customers", "column": "City", "yes": False})

    def test_an_older_copy_doesnt_open_it(self):
        self.bases.apart({"id": self.id, "table": "Customers", "column": "Card number", "yes": False})
        copy = self.bases.do({"do": "backups", "id": self.id, "make": True})["made"]
        self.bases.apart({"id": self.id, "table": "Customers", "column": "Card number", "yes": True})
        self.bases.do({"do": "backups", "id": self.id, "restore": copy})
        self.assertEqual(self.bases.kept_apart(self.file), [("Customers", "Card number")])

    def test_a_copy_opens_nothing_when_what_was_kept_cant_be_read_or_set(self):
        self.bases.apart({"id": self.id, "table": "Customers", "column": "Card number", "yes": False})
        copy = self.bases.do({"do": "backups", "id": self.id, "make": True})["made"]
        self.bases.apart({"id": self.id, "table": "Customers", "column": "Card number", "yes": True})
        ask, before = bases.ask, self.file.read_bytes()
        def fails(file, body, *more, **others):
            if body["do"] == "apart":
                self.assertNotEqual(Path(file), self.file)  # It is done in a draft, while the tables that everyone reads are as they were.
                raise ValueError("no")
            return ask(file, body, *more, **others)
        with mock.patch.object(bases, "ask", fails), self.assertRaisesRegex(ValueError, "wasn't brought back"):
            self.bases.do({"do": "backups", "id": self.id, "restore": copy})
        self.assertEqual((self.bases.kept_apart(self.file), self.file.read_bytes(), list(self.file.parent.glob(".draft-*"))), ([("Customers", "Card number")], before, []))
        self.file.write_bytes(b"broken" * 1000)
        with self.assertRaises(ValueError):
            self.bases.kept_apart(self.file)
        self.assertTrue(self.bases.do({"do": "backups", "id": self.id, "restore": copy})["closed"])
        every = [(t["name"], c["name"]) for t in self.bases.ask(self.file, {"do": "view"})["tables"] for c in t["columns"]]
        self.assertEqual(self.bases.kept_apart(self.file), every)

    def test_a_column_that_a_copy_doesnt_have_stays_kept_in_the_next(self):
        self.bases.apart({"id": self.id, "table": "Customers", "column": "Card number", "yes": False})
        copy = lambda: self.bases.do({"do": "backups", "id": self.id, "make": True})["made"]
        without = copy()
        self.bases.do({"do": "column", "id": self.id, "table": "Customers", "column": {"name": "Birthday", "kind": "text"}})
        time.sleep(1.1)  # Copies are named by the second.
        with_it = copy()
        self.bases.apart({"id": self.id, "table": "Customers", "column": "Birthday", "yes": True})
        self.bases.do({"do": "backups", "id": self.id, "restore": without})
        self.assertEqual(self.bases.kept_apart(self.file), [])
        self.bases.do({"do": "backups", "id": self.id, "restore": with_it})
        self.assertEqual(self.bases.kept_apart(self.file), [("Customers", "Birthday")])
        # Opened by a person, it is open. Once the tables were too damaged to say, what they don't have counts as kept.
        self.bases.apart({"id": self.id, "table": "Customers", "column": "Birthday", "yes": False})
        self.bases.do({"do": "backups", "id": self.id, "restore": with_it})
        self.assertEqual(self.bases.kept_apart(self.file), [])
        self.file.write_bytes(b"")
        self.assertTrue(self.bases.do({"do": "backups", "id": self.id, "restore": without})["closed"])
        for table, column in self.bases.kept_apart(self.file):
            self.bases.apart({"id": self.id, "table": table, "column": column, "yes": False})
        self.bases.do({"do": "backups", "id": self.id, "restore": with_it})
        self.assertEqual(self.bases.kept_apart(self.file), [("Customers", "Birthday")])

    def test_an_answer_about_it_is_told_to_no_model(self):
        self.desk.chat += [{"who": "person", "text": "Whose card is 4111 1111?", "apart": True}, {"who": "assistant", "text": "Harbor Dental has 4111 1111.", "apart": True},
                           {"who": "person", "text": "And now?"}, {"who": "assistant", "text": ""}]
        self.assertEqual([t["text"] for t in self.desk.told(False)], ["And now?"])

    def test_the_same_switch_brings_it_back(self):
        self.bases.apart({"id": self.id, "table": "Customers", "column": "Card number", "yes": False})
        self.assertIn("card_number", self.engine("sheet", question="")["schema"])


NEGLECTED = "SELECT customer FROM customers WHERE customer NOT IN (SELECT s.customer FROM sites s JOIN visits v ON v.site = s.site)"


class AskingTest(Case):
    def ask(self, question, **more):
        return self.desk.asking.ask({"id": self.id, "question": question, **more})

    def test_rattleos_answers_by_itself_and_says_how(self):
        said = self.ask("which customers have no visits?")
        self.assertEqual([r[0] for r in said["answer"]["rows"]], ["Quincy Cold Storage"])
        self.assertTrue(said["sql"].startswith("SELECT"))
        self.assertEqual(said["answer"]["go"]["all"], True)
        self.assertFalse(said["apart"])

    def test_a_model_is_only_asked_if_the_person_says_so(self):
        with mock.patch.object(self.desk.meter, "ask", side_effect=AssertionError) as asks:
            said = self.ask("Which customers did we neglect?")
            self.assertIn("neglect", said["unknown"])
            self.assertEqual(said["models"], [{"id": "small", "label": "Small"}])
            asks.assert_not_called()
        with mock.patch.object(self.desk.meter, "ask", return_value=NEGLECTED) as asks:
            said = self.ask("Which customers did we neglect?", model="small")
        self.assertEqual((said["model"], said["answer"]["rows"], said["answer"]["text"]), ("Small", [["Quincy Cold Storage"]], "Quincy Cold Storage."))
        self.assertTrue(said["sql"].startswith("SELECT"))
        self.assertIn("neglect", said["left"])

    def test_a_model_elsewhere_isnt_offered(self):
        self.desk.models = lambda: [{**MODEL, "id": "far", "place": "claude", "remote": True, "cloud": True}]
        self.assertEqual(self.ask("Which customers did we neglect?")["models"], [])
        with self.assertRaisesRegex(ValueError, "isn't there"):
            self.ask("Which customers did we neglect?", model="far")

    def test_the_assistant_answers_from_the_tables_before_an_agent_starts(self):
        def chat(question):
            message = {"who": "assistant", "text": ""}
            self.desk.chat = [{"who": "person", "text": question}, message]
            return message
        message = chat("Which customers without visits to their sites did we neglect?")
        with mock.patch.object(self.desk.meter, "ask", return_value=NEGLECTED):
            self.assertTrue(self.desk.tabled(MODEL, message))
        [found] = message["found"]["records"]
        self.assertEqual((found["rows"][0][0], found["read"], found["left"][-1]), ("Quincy Cold Storage", "Small", "neglect"))
        self.assertTrue(message["private"] and self.desk.chat[-2]["private"])  # No model elsewhere is told of it later.
        # What has nothing to do with the tables goes on to the assistant, and so does what the model can't write down.
        with mock.patch.object(self.desk.meter, "ask", side_effect=AssertionError):
            self.assertFalse(self.desk.tabled(MODEL, chat("Write a poem about winter")))
        with mock.patch.object(self.desk.meter, "ask", return_value="I don't know"):
            self.assertFalse(self.desk.tabled(MODEL, chat("Which customers without visits to their sites did we neglect?")))

    def test_stop_ends_it(self):
        began = threading.Event()

        def slow(app, chosen, request, seconds, what, wait, errand):
            began.set()
            for _ in range(200):
                if "left" in errand:
                    raise ValueError("It was stopped.")
                time.sleep(.01)
            raise AssertionError("Nobody stopped it.")
        failed = []

        def go():
            try:
                self.ask("Which customers did we neglect?", model="small")
            except ValueError as error:
                failed.append(str(error))
        with mock.patch.object(self.desk.meter, "ask", slow):
            run = threading.Thread(target=go)
            run.start()
            began.wait(5)
            self.desk.asking.stop({"id": self.id})
            run.join(5)
        self.assertEqual(failed, ["It was stopped."])

    def test_a_question_on_the_start_screen_needs_no_model_again(self):
        self.desk.pins.do({"question": "Which customers did we neglect?", "base": self.id, "table": "Customers", "sql": NEGLECTED, "was": "2026-12-24"})
        with mock.patch.object(self.desk.meter, "ask", side_effect=AssertionError):
            [pin] = self.desk.pins.view()["pins"]
        self.assertEqual((pin["value"], pin["gone"], pin["text"]), (1, False, "Quincy Cold Storage."))

    def test_the_examples_are_ones_that_it_can_answer(self):
        said = self.desk.asking.view({"id": self.id})
        self.assertGreaterEqual(len(said["examples"]), 3)
        for question in said["examples"]:
            self.assertIsNotNone(self.ask(question)["answer"], question)

    def test_only_a_question_about_these_tables_is_read_with_them(self):
        self.assertEqual(self.desk.asking.about("Which customers did we neglect on visits?"), self.file)
        self.assertIsNone(self.desk.asking.about("Write a poem about the sea"))


if __name__ == "__main__":
    unittest.main()
