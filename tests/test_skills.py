"""What companies look for in people, done here: a job description is held against what Mellobell does, no point counts as solved unless its sentence is
answered, the experts answer questions of their trade without a model, and the project that is handed over runs."""

import json
from pathlib import Path
import tempfile
import unittest

from launcher import aiwork, architect, colleagues, experts, factcheck, jobs, known, office, sales, stack, trouble
from launcher.desk import Desk
from launcher.policy import Policy

HERE = Path(__file__).parent
ADS = {
    "ai": """What you will do: design and build RAG pipelines with chunking, embeddings and vector search, and agent workflows with LangGraph, CrewAI or LlamaIndex. Fine-tune models with PyTorch when prompts aren't enough. Build test sets with
        known correct answers, use an LLM-as-judge and do error analysis. Write typed Python services with FastAPI, and pipelines with Ray, Airflow and Spark. Required: 6 years of experience with machine learning.""",
    "health": """You will map prior authorization and referral workflows end to end, connect our agents to Epic and Athena, to payer portals, fax and EDI, and set guardrails and escalation paths. Required: experience with X12 278 and 837, HL7 and FHIR,
        5 years of shipping production code, and a concise specification after a working session with a practice manager.""",
    "sales": """What you'll do: build agentic assistants that prep a rep before a call, do account research, flag a deal at risk, keep the pipeline hygiene and improve forecasting. Connect Salesforce and Slack over MCP. Experience with red-teaming LLM
        agents and GraphQL. 8+ years of software engineering experience, and a track record as a technical lead.""",
    "security": """5+ years as a software or security engineer. Cybersecurity experience is a must, such as application security. Experience deploying into regulated enterprises with change-management boards, vendor-risk reviews and locked-down networks.
        Docker, Kubernetes, CI/CD, webhooks. Preferred qualifications: penetration testing, and C#.""",
    "transform": """Build a business case before you build, with a baseline, and measure results after launch with Finance. Decide whether the answer is an AI agent, a process change or eliminating the process. Hand off ownership with runbooks. HIPAA, PII and output
        validation. Payments experience is a plus. Required: 7+ years of experience with Python, and feature flags and rollback plans.""",
}


class Skills(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.desk = Desk(Path(cls.temp.name).resolve(), Policy(True), lambda: [], lambda model, consent: None)
        cls.desk.start({"name": "Orion", "sample": True, "papers": True})

    @classmethod
    def tearDownClass(cls):
        cls.desk.close()
        cls.temp.cleanup()

    def ask(self, text):
        """What the page would show: the staff first, then the records, the papers and the experts."""
        said = office.do(self.desk, {"do": "ask", "text": text})
        return said if said.get("say") or said.get("crew") else self.desk.say({"text": text})

    def test_a_job_description_is_read_and_each_sentence_it_offers_is_answered(self):
        offered = {}
        for name, text in ADS.items():
            said = self.ask(text)
            self.assertEqual(said["id"], "job", name)
            self.assertGreaterEqual(len(said["rows"]), 5, name)
            offered.update(dict.fromkeys(said["asks"]))
        offered.update(dict.fromkeys(p[3] for p in jobs.POINTS if p[3]))
        for text in offered:
            said = self.ask(text)
            if said.get("kind") == "solve":  # The Builder proposes a way of its own.
                self.assertTrue(office.do(self.desk, {"do": "plan", "text": text})["plan"], text)
            else:
                self.assertNotIn(said.get("kind"), ("agent", "open", "help"), text)
                self.assertTrue(said.get("say"), text)

    def test_what_isnt_here_is_said(self):
        for name, missing in (("security", "C# and .NET"),):
            said = self.ask(ADS[name])
            self.assertIn(missing, [r[0] for r in said["rows"]])
            self.assertRegex(said["say"], r"^\d+ of these \d+ ")
        self.assertIn("Epic and Athena", self.ask(ADS["health"])["more"])

    def test_an_everyday_sentence_is_no_job_description(self):
        for text in ("Who owes us money?", "Stop mill 1 because of coolant", "We need someone with experience in welding, please write to the agency. " * 6):
            self.assertFalse(jobs.wanted(text), text)

    # A build that failed
    def test_a_log_gives_its_first_fault_and_what_to_do(self):
        for log, say, first in (
            ("Run npm ci\nnpm error code EUSAGE\nnpm error `npm ci` can only install packages when your package.json and package-lock.json are in sync.\nError: Process completed with exit code 1.", "lock file", "lock file anew"),
            ("  File \"app.py\", line 3\nTraceback (most recent call last):\nModuleNotFoundError: No module named 'httpx'\n##[error]Process completed with exit code 1.", "httpx", "list of packages"),
            ("deployment.apps/shop configured\nWaiting for deployment \"shop\" rollout to finish\nerror: deployment \"shop\" exceeded its progress deadline", "never said that it’s ready", "rollout undo"),
            ("subprocess.TimeoutExpired: Command './start' timed out after 60 seconds", "never came", "what it waited for"),
            ("$ ./deploy.sh\nERROR: KeyError: 'DATABASE_URL'\nexit status 1", "DATABASE_URL", "branch"),
        ):
            said = self.ask(log)
            self.assertEqual(said["id"], "trouble", log)
            self.assertIn(say, said["say"])
            self.assertIn(first, said["more"])

    def test_one_fault_that_repeats_stays_one_and_no_secret_comes_back(self):
        said = trouble.answer("Traceback (most recent call last):\n" + "FileNotFoundError: [Errno 2] No such file or directory: '/a/b/engine'\n" * 34 + "AssertionError: 3 != 4\nfatal: unable to access 'https://bot" ":hunter2hunter2@git.example/x'\n")
        self.assertIn("engine isn’t there", said["say"])
        self.assertIn("33 more times", str(said["rows"]))
        said = trouble.answer("Step 1/4\nerror: login failed, password=hunter2hunter2 ghp" "_abcdefghijklmnopqrstuvwxyz0123\nexit code 1")
        self.assertNotIn("hunter2", str(said))
        self.assertNotIn("ghp_", str(said))

    def test_a_short_description_in_one_line_is_one_too(self):
        said = self.ask("Requirements 5+ years of Python and FastAPI Experience with LangGraph, Docker and Kubernetes Work with customers on site Responsibilities Build RAG pipelines and agents Evaluate models and present results to executives")
        self.assertEqual(said["id"], "job")
        for text in ("We need our workflow end to end, since we are required to show it to the bank.", "Is any AI allowed to send email?", "What skills does our CRM team need for the evaluation of RAG?"):
            self.assertNotEqual(self.ask(text).get("id"), "job", text)
        self.assertIn("changed, sent or paid", self.ask("Is any AI allowed to send email?")["say"])

    def test_what_isnt_a_log_is_left_alone(self):
        for text in ("Who owes us money?", "Which orders can ship?", "Our release party is on Friday, who orders the cake?", "Hello Ana,\nthe error in invoice 12 was ours.\nWe have sent a new one.\nBest regards"):
            self.assertIsNone(trouble.answer(text), text)

    # Facts of a report
    def test_a_report_is_held_against_the_papers(self):
        said = self.ask("Check this against our papers: Every star tracker is tested for 48 hours in the thermal chamber before it ships. Every star tracker is tested for 72 hours in the thermal chamber before it ships. Our whales sing loudly at midnight.")
        self.assertEqual(said["id"], "factcheck")
        self.assertEqual([r[1].split(",")[0] for r in said["rows"]], ["Quality handbook.txt", "No paper says this", "Quality handbook.txt"])
        self.assertIn("72 hours", said["rows"][0][1])

    # Whoever gets the job stays with it
    def test_the_one_who_builds_answers_what_is_asked_about_it(self):
        job = "Build an agent that reminds customers of late invoices"
        for text in ("How do we test it?", "What can go wrong?", "What does it cost?", "Which framework would you take?", "What do you recommend?"):
            said = office.do(self.desk, {"do": "ask", "text": text, "job": job})
            self.assertEqual(said["id"], "agent", text)
        self.assertIsNone(architect.follow(self.desk, job, "Which customers are late with their orders?"))
        self.assertIsNone(architect.follow(self.desk, "Who owes us money?", "What does it cost?"))

    # A part, a room and a habit for each
    def test_each_colleague_has_a_thing_and_a_habit_of_their_own(self):
        shown = [*colleagues.TEAM.values()]
        things = [c.thing for c in shown] + [e["thing"] for e in experts.fields().values()]
        self.assertEqual(len(things), len(set(things)))
        for thing in things:
            self.assertTrue((HERE.parent / "art/objects" / f"{thing}.webp").is_file(), thing)
        self.assertEqual(len({c.habit for c in shown}), len(shown))
        self.assertTrue(all(c.habit for c in shown))

    def test_the_stock_is_counted_in_days(self):
        last = known.lasting(office.reader(self.desk))
        self.assertEqual(last, sorted(last))
        self.assertIn(last[0][1], self.ask("Which product runs out first?")["say"])
        self.assertIn(last[0][1], next(r for r in office.view(self.desk)["rooms"] if r["id"] == "stock")["hello"])

    # The experts, without a model

    def test_a_question_of_the_trade_is_answered_by_whoever_knows(self):
        for text, field in (("How do I appeal a denied prior authorization?", "care"), ("Should I use Spark or pandas?", None), ("How do I pass a vendor security review?", "security"), ("How long should a pilot be?", "field"),
                            ("How do I avoid charging a customer twice?", "money"), ("How do I keep a pod from restarting?", "compute"), ("How do I run a working session with a customer?", "manager"), ("What is pipeline velocity?", "sales")):
            said = self.ask(text)
            self.assertTrue(said.get("say"), text)
            if field:
                self.assertEqual((said["kind"], said["room"].removeprefix("expert:")), ("known", field), text)
                self.assertIn("isn’t from your records", said["how"])

    def test_the_records_and_papers_go_first(self):
        self.assertIn("customers", self.ask("How many customers do we have?")["say"])
        self.assertIn("15 years", self.ask("How long do we keep inspection records?")["say"])
        self.assertIsNone(experts.knows("How do I reach Tern Aerospace?", ["Tern Aerospace"]))

    def test_everyday_sentences_rarely_end_in_a_book(self):
        said = json.loads((HERE / "front_cases.json").read_text())
        all_ = [row[0] for k in said if k != "about" for row in said[k]]
        caught = [t for t in all_ if experts.knows(t)]
        self.assertGreater(len(all_), 50)
        self.assertLessEqual(len(caught), len(all_) // 50, caught)

    def test_the_words_that_people_ask_with_belong_to_a_note(self):
        for k, e in experts.all_().items():
            self.assertLessEqual(set(e.get("asked", {})), {n.split(":")[0] for n in e["notes"]}, k)

    # The work of an AI engineer, on the company's own records and papers

    def test_each_right_answer_of_the_test_is_a_direct_count(self):
        cases = {q: a for q, a, _ in aiwork.from_records(self.desk)}
        state = self.desk.state()
        self.assertEqual(cases["How many customers do we have?"], len(state["customers"]))
        self.assertGreaterEqual(len(aiwork.from_papers(self.desk)), 10)
        self.assertTrue(aiwork.holds("There are 1,200 of them.", 1200) and not aiwork.holds("There are 1,200 of them.", 12))

    def test_the_search_is_measured_and_not_claimed(self):
        m = aiwork.measured(self.desk)
        self.assertGreaterEqual(m["three"], .9 * m["asked"])
        self.assertEqual(aiwork.chance([True] * 10, [True] * 10), 1)
        self.assertLess(aiwork.chance([False] * 8, [True] * 8), .05)

    def test_a_business_case_counts_and_assumes_nothing(self):
        said = aiwork.answer(self.desk, "Business case for 300 a month, 6 minutes each, $40 an hour, $5,000 to build")
        self.assertEqual(said["rows"], [["Time it takes today", "30 hours a month"], ["What that costs", "$1,200 a month"], ["If half of it goes away", "$600 a month"], ["Paid back after", "9 months"]])
        self.assertTrue(said["say"].startswith("Do it."))
        self.assertTrue(aiwork.answer(self.desk, "Business case for 30 a month, 6 minutes each, $40 an hour, $5,000 to build")["say"].startswith("Leave it."))
        self.assertRegex(aiwork.answer(self.desk, "Make a business case")["say"], r"^Each day that customers pay sooner frees \$[\d,]+, once\.$")
        self.assertIn("could go away", aiwork.answer(self.desk, "Map our order workflow end to end")["copy"])

    # Sales

    def test_silence_is_held_against_their_own_rhythm(self):
        from datetime import date, timedelta
        today = date(2026, 12, 30)
        order = lambda who, ago: {"customer": who, "day": (today - timedelta(ago)).isoformat(), "status": "done", "total": 100}  # noqa: E731
        orders = [order("Weekly", 30 + 7 * i) for i in range(6)] + [order("Yearly", 40 + 90 * i) for i in range(6)] + [order("New", 200)]
        self.assertEqual([q[0] for q in sales.quiet(orders, today)], ["Weekly"])

    def test_a_forecast_without_a_past_isnt_leaned_on(self):
        self.assertIn("Don’t lean on it", sales.answer(self.desk, "What will we sell next month?", office.reader(self.desk), office.money(self.desk))["more"])

    # The tools by name, and the project

    def test_a_tool_is_judged_by_the_size_of_the_company(self):
        said = self.ask("Should we use Weaviate?")
        self.assertEqual(said["say"], "Not yet.")
        self.assertIn("passages", said["more"])
        self.assertEqual(len(self.ask("Do you know PyTorch, LangChain, Ray and FastAPI?")["rows"]), 4)
        for text in ("Order spark plugs for the van", "Ask Ray in accounting whether the invoice is paid", "What does the python on the logo mean"):
            self.assertFalse([t["name"] for t in stack.named(text) if t["name"] in ("Spark", "Ray")], text)

    def test_every_tool_has_its_code_and_says_whether_it_ran(self):
        for t in stack.TOOLS:
            place = stack.SOURCE / t["file"]
            inside = stack.SOURCE / "src/service" / t["file"]
            self.assertTrue(place.exists() or inside.exists(), t["name"])
        self.assertIn("checked for form", self.ask("When should we use LangGraph?")["rows"][2][1])


if __name__ == "__main__":
    unittest.main()
