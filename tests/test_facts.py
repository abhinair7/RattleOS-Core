"""What people told RattleOS to remember: kept as it was said, asked about, replaced, and gone for good once it is forgotten."""

from contextlib import closing
from datetime import date, timedelta
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from apps import business, facts, server, store
from launcher import memory
from launcher.desk import Desk
from tests.test_documents import Policy

MODEL = {"id": "small", "label": "Small", "model": "small", "place": "here", "remote": False, "cloud": False, "tools": True}
SECRET = "Marlow's gate code is Quillfeather-7741"


class Case(unittest.TestCase):
    def setUp(self):
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.home = Path(held.name).resolve()
        self.desk = Desk(self.home, Policy(True), lambda: [MODEL], lambda model, consent: None)
        self.addCleanup(self.desk.close)
        self.desk.start({"name": "Sample", "sample": True})
        with closing(business.connect(self.desk.file)) as db:
            db.execute("DELETE FROM facts")  # Each test tells its own.

    def do(self, name, **arguments):
        return business.run(self.desk.file, name, arguments)

    def say(self, text, **more):
        return self.desk.say({"text": text, **more})

    def yes(self, meant):
        self.assertEqual(meant["kind"], "do", meant)
        return self.desk.confirm({"id": meant["id"], "yes": True})

    def pick(self, meant, label):
        """What clicking one of the choices does."""
        then = next(o["then"] for o in meant["options"] if o["label"] == label)
        return self.say("1", context={"options": [{"label": "1", "then": then}]})

    def kept(self):
        return [f["text"] for f in self.do("facts")]


class Facts(Case):
    def test_a_sentence_is_kept_as_it_was_said_after_a_yes(self):
        meant = self.say("Remember that Hartwell wants paper invoices in the box")
        self.assertEqual(self.kept(), [])  # Nothing is kept before the yes.
        self.assertIn(["Remember", "Hartwell wants paper invoices in the box"], [list(d) for d in meant["details"]])
        self.yes(meant)
        self.assertEqual(self.kept(), ["Hartwell wants paper invoices in the box"])
        said = self.say("How does Hartwell want their invoices?")
        self.assertEqual(said["kind"], "answer")
        self.assertIn("paper invoices", said["say"])

    def test_a_new_one_takes_the_place_of_the_old_one_if_the_person_says_so(self):
        self.yes(self.say("Remember that Kestrel wants deliveries at the side gate"))
        meant = self.say("Remember that Kestrel wants deliveries at the front dock now")
        self.assertEqual(meant["kind"], "choose")
        self.assertIn("side gate", meant["question"])
        self.yes(self.pick(meant, "Replace it"))
        self.assertEqual(self.kept(), ["Kestrel wants deliveries at the front dock now"])
        self.assertNotIn("side gate", self.say("Where does Kestrel want deliveries?")["say"])
        self.assertEqual({f["state"] for f in self.do("facts", past=True)}, {"now", "replaced"})

    def test_both_can_stay(self):
        self.yes(self.say("Remember that Kestrel wants deliveries at the side gate"))
        self.yes(self.pick(self.say("Remember that Kestrel wants deliveries at the front dock now"), "Keep both"))
        self.assertEqual(len(self.kept()), 2)

    def test_a_statement_without_the_word_is_offered(self):
        meant = self.say("Hartwell's new bookkeeper wants every bill on paper")
        self.assertEqual((meant["kind"], meant["question"]), ("choose", "Should Mellobell remember this?"))
        self.yes(self.pick(meant, "Remember it"))
        self.assertEqual(self.kept(), ["Hartwell's new bookkeeper wants every bill on paper"])

    def test_a_task_is_not_a_fact(self):
        meant = self.say("Remember to call Hartwell tomorrow")
        self.assertEqual(meant["kind"], "help")
        self.assertIn("can't remind", meant["say"])

    def test_one_that_has_run_out_is_said_to_have(self):
        self.do("remember", text="The threader is down, send threading to Ridley's shop", until=date.today().isoformat())
        with closing(business.connect(self.desk.file)) as db:
            db.execute("UPDATE facts SET until=?, day=?", ((date.today() - timedelta(days=2)).isoformat(), (date.today() - timedelta(days=9)).isoformat()))
        self.assertEqual(self.kept(), [])
        self.assertTrue(self.say("Where do we send threading jobs?")["say"].startswith("Nothing that still holds. Until "))
        self.assertEqual(memory.told(self.desk, "Where do we send threading jobs?", False), ("", []))

    def test_what_cannot_be_kept_is_said(self):
        self.do("remember", text="The audit is on January 8")
        for arguments, why in (({"text": " "}, "missing"), ({"text": "x" * 501}, "longer"), ({"text": "the audit is on january 8"}, "already"),
                               ({"text": "Old news", "until": "2020-01-01"}, "passed"), ({"text": "New", "replaces": 99}, "no fact")):
            with self.subTest(why), self.assertRaisesRegex(business.Refused, why):
                self.do("remember", **arguments)

    def test_correcting_goes_back_and_a_wrong_time_can_be_set_right(self):
        ident = self.do("remember", text="The audit is on January 8")["id"]
        change = self.do("correct_fact", fact=ident, text="The audit is on January 9")["change"]
        self.assertEqual(self.kept(), ["The audit is on January 9"])
        business.run(self.desk.file, "take_back", {"change": change})
        self.assertEqual(self.kept(), ["The audit is on January 8"])


class Forgetting(Case):
    def everywhere(self, words):
        """Every file of this desktop that still holds the words."""
        return [f.name for f in self.home.rglob("*") if f.is_file() and words.encode() in f.read_bytes()]

    def test_the_words_are_gone_from_every_file(self):
        self.do("remember", text="Marlow's gate code is Umberlight-5520")
        old = self.do("facts")[0]["id"]
        ident = self.do("remember", text=SECRET, replaces=old)["id"]
        self.do("correct_fact", fact=ident, text=SECRET + ", ask for Pete")
        self.assertTrue(self.everywhere("Quillfeather"))
        meant = self.say("Forget Marlow's gate code")
        self.assertIn("can’t be brought back", meant["final"])
        self.assertFalse(meant["back"])
        self.assertEqual(len([d for d in meant["details"] if "gate code" in str(d[1])]), 2)  # The older one goes with it, and that is said before.
        self.yes(meant)
        self.assertEqual(self.do("facts", past=True), [])
        self.assertEqual(self.everywhere("Quillfeather"), [])
        self.assertEqual(self.everywhere("Umberlight"), [])

    def test_the_log_never_holds_the_words_and_still_checks(self):
        ident = self.do("remember", text=SECRET)["id"]
        self.do("share_fact", fact=ident, stays=False)
        self.do("forget", fact=ident)
        with closing(business.connect(self.desk.file)) as db:
            log = db.execute("SELECT operation, arguments, result FROM changes WHERE operation IN ('remember','forget','share_fact')").fetchall()
        self.assertEqual(len(log), 3)
        self.assertNotIn("7741", str([tuple(r) for r in log]))
        self.assertTrue(all(json.loads(r[1])["fact"] == ident for r in log))

    def test_an_answer_that_rested_on_it_is_not_told_again(self):
        ident = self.do("remember", text=SECRET)["id"]
        turn = {"who": "assistant", "text": "The code is 7741", "facts": [ident], "app": "assistant"}
        self.desk.chat += [turn, {"who": "person", "text": "Thanks", "app": "assistant"}]
        self.assertIn(turn, self.desk.told(False))
        self.yes(self.say("Forget Marlow's gate code"))
        self.assertNotIn(turn, self.desk.told(False))

    def test_forgetting_something_unknown_stays_what_it_was(self):
        self.assertNotEqual(self.say("Forget the old limits of the bore, the tool is new").get("name"), "forget")


class Models(Case):
    def test_a_model_here_is_told_what_fits_and_one_elsewhere_is_not(self):
        ident = self.do("remember", text=SECRET)["id"]
        self.do("remember", text="The audit is on January 8")
        text, ids = memory.told(self.desk, "What is the gate code of Marlow?", False)
        self.assertIn("7741", text)
        self.assertIn(ident, ids)
        self.assertEqual(memory.told(self.desk, "What is the gate code of Marlow?", True), ("", []))
        self.do("share_fact", fact=ident, stays=False)
        self.assertIn("7741", memory.told(self.desk, "What is the gate code of Marlow?", True)[0])

    def test_one_that_names_a_kept_customer_never_leaves(self):
        who = self.do("customers")[0]
        ident = self.do("remember", text=f"{who['name']} pays late in summer")["id"]
        self.do("share_fact", fact=ident, stays=False)
        self.assertTrue(memory.told(self.desk, f"When does {who['name']} pay late?", True)[1])
        self.do("keep_here", customer=who["id"], stays=True)
        self.assertEqual(memory.told(self.desk, f"When does {who['name']} pay late?", True)[1], [])
        self.assertNotIn("summer", str(business.run_veiled(self.desk.file, "facts", {"past": True})))

    def test_a_private_fact_alone_is_enough_to_hold_back(self):
        """No customer is kept here, only a fact. A model elsewhere still doesn't get it by looking."""
        self.assertFalse(self.desk.holds_back())
        self.assertFalse(self.desk.veiled(True))
        ident = self.do("remember", text=SECRET)["id"]
        self.assertEqual((self.desk.veiled(True), self.desk.veiled(False)), (True, False))
        self.assertEqual(business.run_veiled(self.desk.file, "facts", {"past": True}), [])
        self.assertNotIn("memory", self.desk.open())
        self.do("share_fact", fact=ident, stays=False)
        self.assertFalse(self.desk.veiled(True))

    def test_a_model_elsewhere_that_is_already_at_work_doesnt_get_a_new_fact(self):
        self.assertFalse(self.desk.veiled(True))
        self.desk.write_routes(self.desk.profile / "elsewhere.json", [{"name": "facts", "arguments": "*"}], away=True)
        self.assertIn("--away", (self.desk.profile / "elsewhere.json").read_text())
        look = lambda **more: json.loads(server.answer(str(self.desk.file), "tools/call", {"name": "facts", "arguments": {}}, **more)["content"][0]["text"])
        self.assertEqual(look(away=True), [])
        self.do("remember", text=SECRET)  # It was started before this, and asks after it.
        self.assertEqual((look(away=True), len(look())), ([], 1))
        self.do("share_fact", fact=look()[0]["id"], stays=False)
        self.assertEqual(len(look(away=True)), 1)

    def test_an_older_copy_of_the_records_lets_nothing_out(self):
        ident, who, other = self.do("remember", text=SECRET)["id"], *self.do("customers")[:2]
        self.do("share_fact", fact=ident, stays=False)
        copy = store.backup(self.desk.file).name
        self.do("share_fact", fact=ident, stays=True)
        self.do("keep_here", customer=who["id"], stays=True)
        self.do("keep_here", every="supplier", stays=True)
        business.restore(self.desk.file, copy)
        self.assertEqual((self.desk.holds_back(), [c["id"] for c in business.kept(self.desk.file)["customer"]], self.do("facts")[0]["stays"]), ({"customer": "some", "supplier": "all"}, [who["id"]], True))
        store.verify(self.desk.file)
        for spoil in (lambda f: f.write_bytes(b"broken" * 5000), lambda f: f.write_bytes(b""), lambda f: f.unlink()):  # Damaged, empty or gone.
            for beside in ("-wal", "-shm"):
                self.desk.file.with_name(self.desk.file.name + beside).unlink(missing_ok=True)
            spoil(self.desk.file)
            self.assertTrue(business.restore(self.desk.file, copy)["closed"])
            self.assertEqual((self.desk.holds_back(), self.do("facts")[0]["stays"]), ({"customer": "all", "supplier": "all"}, True))
            self.assertEqual(business.run_veiled(self.desk.file, "customers", {}), [])

    def test_a_decision_outlives_a_copy_that_doesnt_know_the_record(self):
        before = store.backup(self.desk.file).name
        late = business.run(self.desk.file, "add_customer", {"name": "Quillfeather Optics"})["id"]
        with_it = store.backup(self.desk.file).name
        self.do("keep_here", customer=late, stays=True)
        business.restore(self.desk.file, before)
        self.assertNotIn("Quillfeather Optics", [c["name"] for c in self.do("customers")])
        self.assertEqual(business.kept(self.desk.file).get("customer", []), [])
        other = business.run(self.desk.file, "add_customer", {"name": "Umberlight Glass"})["id"]
        self.assertEqual((other, business.kept(self.desk.file).get("customer", [])), (late, []))  # The same number, and someone else.
        self.do("keep_here", customer=other, stays=True)
        self.do("keep_here", customer=other, stays=False)  # That was about the other one.
        business.restore(self.desk.file, with_it)
        self.assertEqual([c["id"] for c in business.kept(self.desk.file)["customer"]], [late])
        store.verify(self.desk.file)

    def test_someone_added_again_after_an_older_copy_still_stays_here(self):
        copy, beside = store.backup(self.desk.file).name, self.desk.file.with_name("staying.json")
        new = lambda kind, name: business.run(self.desk.file, f"add_{kind}", {"name": name})["id"]  # noqa: E731
        for kind in ("customer", "supplier"):
            self.do("keep_here", **{kind: new(kind, "Quillfeather Müller")}, stays=True)
        business.restore(self.desk.file, copy)
        self.assertEqual(beside.stat().st_mode & 0o777, 0o600)
        self.assertEqual([f.name for f in beside.parent.glob("staying.*")], ["staying.json"])
        for kind in ("customer", "supplier"):
            ident = new(kind, "quillfeather MÜLLER")
            self.assertEqual([r["id"] for r in business.kept(self.desk.file)[kind]], [ident])
            self.assertNotIn("quillfeather", json.dumps(business.run_veiled(self.desk.file, f"{kind}s", {})).lower())
            new(kind, "Umberlight Glass")
            self.assertEqual([r["id"] for r in business.kept(self.desk.file)[kind]], [ident])
        beside.write_text("broken")  # Nobody knows, so whoever is new stays.
        late = new("customer", "Pellworth")
        self.assertIn(late, [r["id"] for r in business.kept(self.desk.file)["customer"]])
        self.assertTrue(business.restore(self.desk.file, copy)["closed"])
        self.assertEqual(self.desk.holds_back(), {"customer": "all", "supplier": "all"})

    def test_new_words_need_a_new_yes_before_they_leave(self):
        ident = self.do("remember", text="Deliveries go to dock 7")["id"]
        self.do("share_fact", fact=ident, stays=False)
        for change in (("correct_fact", {"fact": ident, "text": SECRET}), ("remember", {"text": SECRET, "replaces": ident})):
            card, = business.propose_all(self.desk.file, [change])
            self.assertTrue(any(d[0] == "Who may read it" and "Only this computer" in d[1] for d in card[2]), card)
        self.do("correct_fact", fact=ident, until="2030-01-01")
        self.assertFalse(self.do("facts")[0]["stays"])  # The same words, only until when they hold.
        self.do("correct_fact", fact=ident, text=SECRET)
        self.assertTrue(self.do("facts")[0]["stays"])
        self.do("share_fact", fact=ident, stays=False)
        self.do("remember", text="The gate code of Marlow is 1234", replaces=ident)
        self.assertTrue(self.do("facts")[0]["stays"])

    def test_an_answer_remembers_which_facts_a_model_looked_up(self):
        ident = self.do("remember", text=SECRET)["id"]
        asked, answer = {"who": "person", "text": "What is the code?", "app": "assistant"}, {"who": "assistant", "text": "7741", "app": "assistant"}
        self.desk.chat += [asked, answer]
        self.desk.recalled(answer, json.dumps(self.do("facts")))
        self.assertEqual((answer["facts"], answer["private"], asked["private"]), ([ident], True, True))
        self.desk.chat.append({"who": "person", "text": "Thanks", "app": "assistant"})
        self.assertEqual((self.desk.told(True), self.desk.told(False)), ([], [asked, answer]))
        self.yes(self.say("Forget Marlow's gate code"))
        self.assertNotIn(answer, self.desk.told(False))
        self.desk.recalled(answer, "not what it should be")
        self.assertTrue(answer["private"])

    def test_what_an_assistant_wants_to_keep_waits_for_a_person(self):
        shown = business.propose_all(self.desk.file, [("remember", {"text": "The audit is on January 8"})])[0]
        self.assertIn(["Remember", "The audit is on January 8"], [list(d) for d in shown[2]])
        self.assertEqual(self.kept(), [])

    def test_the_engine_failing_is_said_and_keeps_nothing(self):
        with mock.patch.object(facts, "engine", side_effect=business.Refused("The engine gave no answer.")), self.assertRaises(business.Refused):
            memory.heard(self.desk, "Remember that the audit is on January 8")
        self.assertEqual(self.kept(), [])


if __name__ == "__main__":
    unittest.main()
