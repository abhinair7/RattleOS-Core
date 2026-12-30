"""What companies look for in people, done here: a job description is held against what Mellobell does, no point counts as solved unless its sentence is
answered, the experts answer questions of their trade without a model, and the project that is handed over runs."""

from datetime import date, timedelta
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from apps import business
from launcher import ads, aiwork, architect, colleagues, experts, factcheck, jobs, known, lab, office, reckon, release, sales, stack, steps, trouble, usage
from launcher.desk import Desk
from launcher.policy import Policy

HERE = Path(__file__).parent
CAMPAIGNS = """Campaign,Spend,Clicks,Conversions,Revenue
Search non-brand,$4000,2100,130,$15600
Search brand,$900,1500,140,$16800
Social cold,$3000,900,18,$2160
Retail shelf,$1500,700,33,$3960
Display,$700,3000,0,$0
Video,$60,300,0,$0
Total,$10160,8500,321,$38520"""
ADS = {
    "responders": """You will build the interfaces where analysts direct AI agents and review their findings, and turn how responders investigate into agent tools. Required: 5 years of experience at a cybersecurity company, a modern web frontend with Golang or
        Python, and coding agents. Digital forensics or incident response experience is a plus.""",
    "limits": """You will build agents that know their limits and measure how often they answer correctly or decline correctly. You maintain MCP servers and skills, shape semantic models and metric definitions, and say what to adopt, pilot or wait on. Required:
        4 years of experience, Python and SQL, Snowflake, evaluation, and an interest in life sciences.""",
    "houses": """You will build MCP servers and agent-to-agent integrations with task delegation, skills, plugins and multi-agent patterns, with OIDC, RBAC, circuit breakers and OpenTelemetry. Required: 10 years of experience in software, LLM evaluation, and
        Python or Java.""",
    "firm": """You will find where AI helps in an engineering and environmental consulting firm, in focused 60- to 90-day engagements, and recommend whether to build, buy, or partner. Required: 8 years of experience in software or solutions engineering, LLM
        applications, APIs, and Microsoft Power Platform.""",
    "whole": """You will reimagine how entire functions operate as AI-native systems, prepare statements of work, and iterate until solutions are trusted and actively used. Required: 5 years of experience, Python or TypeScript, RAG, tool use, model evaluation and
        CI/CD.""",
    "research": """You will build an agent that answers researchers' questions from gene expression data through MCP, with safeguards against hallucinated results and invalid comparisons, and FHIR or OMOP for patients' data. Required: experience in computational
        biology or genomics, Python with pandas, LLM tool calling and testing.""",
    "utility": """You will embed with utilities to build retrieval over graph-backed data sources, evaluations for structured extraction and text-to-SQL, and review interfaces for operators. You manage scope against statements of work. Required: 5 years of
        experience, Python and TypeScript, and experience with outages or other asset-heavy work.""",
    "house": """You will turn business requirements into estimates, development tasks and test plans, and build REST APIs, webhooks and retrieval-augmented generation with vector search. Required: 3 years of experience, Azure OpenAI and Copilot Studio,
        Workday, CI/CD, and human-in-the-loop review.""",
    "devices": """You will build agents and MCP servers in Python or Java that automate IoT device provisioning and lifecycle management, and find bottlenecks in telemetry data. Required: 8 years of experience, LLM tool calling, evaluation frameworks,
        knowledge of wireless telecom, Docker, Kubernetes and Red Hat OpenShift, PostgreSQL or MySQL, GitLab, Jenkins and OAuth2.""",
    "marketing": """You will work with brands to build agents for their advertising: retail media, search, social and programmatic, with campaign management, optimization and measurement. You scope paid engagements with Sales, write delivery playbooks,
        and use Claude Code and MCP. Required: 5 years of experience in engineering or adtech.""",
    "office": """You will build agents in Microsoft Copilot Studio and Azure AI Foundry, with Power Automate flows and connectors over MCP. You set data policies and an intake review for our center of excellence, keep a release checklist, and test for
        groundedness and cost. You hold office hours for colleagues and check our work against the OWASP Top 10 for LLM applications. Required: Azure Functions, Logic Apps and Azure DevOps.""",
    "cloud": """You will ship agents for many dealer tenants on Amazon Bedrock AgentCore with Strands, with tools on Lambda, EventBridge, Step Functions and DynamoDB, set up with CDK. LLM-as-a-judge gates in CI, per-agent cost and model routing,
        OpenTelemetry and CloudWatch, set up with Terraform and CodePipeline, and New Relic beside it. Required: 2 years of experience with AWS. You connect Java services with Spring Boot and old SOAP interfaces, and you know when no agent at all is the right answer.""",
    "agents": """You will turn work that people do by hand into autonomous agents: the agent loop with stopping conditions and error recovery, tool design, context and memory, and orchestration of multiple agents. You score task success, tool selection
        and trajectory quality in a sandbox, and build rollback, idempotent writes, audit logging, an agent registry and a kill switch. Required: experience with the Claude Agent SDK or LangGraph, Lakebase, and ClickUp.""",
    "lead": """You will take AI applications from prototype to production for a health plan, set application standards that several teams adopt, and mentor engineers in code reviews and pair programming. You handle model updates and versioning, bias detection
        and explainability, and write Python, Go and MCP servers. Nice to have: open-source work and conference talks.""",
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
        guests = experts.fields()
        habits = [e["habit"] for e in guests.values()] + [c.habit for c in shown]
        self.assertEqual(len(set(habits)), len(habits))
        for k, e in guests.items():
            self.assertIn(e["habit"], experts.welcome(k, False))
            self.assertIn(e["habit"], experts.brief(k, "How do I begin?", True))

    def test_what_a_colleague_says_first_keeps_to_their_habit(self):
        said = {r["id"]: r["hello"] for r in office.view(self.desk)["rooms"]}
        for room, words in {"sales": r"^\d+ orders? can go out today", "stock": r"\d+ days?", "production": r"stands still", "purchasing": r"from .+ and .+ from ", "finance": r"The oldest is invoice \d+", "data": r"from \d+ cases?",
                            "software": r"nothing has to be built", "security": r"Besides you, no program was given a key"}.items():
            self.assertRegex(said[room], words, room)

    # Advertising
    def test_a_campaign_report_says_what_to_stop_and_what_to_raise(self):
        said = self.ask(CAMPAIGNS + "\nOur margin is 40%")
        self.assertEqual((said["id"], said["room"]), ("ads", "expert:ads"))
        self.assertEqual({r[0].split(": ")[1]: r[0].split(": ")[0] for r in said["rows"]}, {"Social cold": "Stop", "Display": "Stop", "Search non-brand": "Raise by a fifth", "Search brand": "Switch it off in two towns first",
                         "Retail shelf": "Leave it", "Video": "Leave it"})
        self.assertIn("$3,700", said["say"])
        self.assertIn("$800", said["more"])  # A fifth more, and not all that was freed.
        without = self.ask(CAMPAIGNS)
        self.assertIn("margin", without["more"])
        self.assertEqual([r[0] for r in without["rows"] if r[0].startswith("Stop")], ["Stop: Social cold", "Stop: Display"])
        self.assertNotIn("Raise", str(without["rows"]))
        for text in ("Campaign,Spend\nA,5\nB,6", "Which campaigns do we run?", "order,product,quantity,price\n1,Bolt,5,3\n2,Nut,6,2"):
            self.assertIsNone(ads.answer(text), text)
        low, high = ads.between(10)
        self.assertTrue(4.7 < low < 4.9 and 18.3 < high < 18.5, (low, high))  # The exact limits for 10 are 4.80 and 18.39.

    # Steps
    def rollout(self, bad, cases=120):
        """Devices of three carriers. SIMs take longest, and the first contact fails with carrier B for a share of `bad` in ten."""
        lines = ["device_id,step,started_at,ended_at,result,carrier,firmware"]
        for i in range(cases):
            fails = i % 3 == 1 and i % 10 < bad or i % 40 == 0
            lines += [f"D{i},Activate SIM,2026-12-01T08:00:00,2026-12-01T08:{20 + i % 30}:00,ok,{'ABC'[i % 3]},{1 + i % 2}", f"D{i},First contact,2026-12-01T09:00:00,2026-12-01T09:0{1 + i % 5}:00,{'timeout' if fails else 'ok'},{'ABC'[i % 3]},{1 + i % 2}"]
        return "\n".join(lines)

    def test_a_log_of_steps_says_what_holds_it_up_and_what_failures_share(self):
        said = self.ask(self.rollout(6))
        self.assertEqual((said["id"], said["room"]), ("steps", "data"))
        self.assertTrue(said["say"].startswith("Activate SIM holds it up"), said["say"])
        self.assertIn("carrier B first", said["more"])
        chance = self.ask(self.rollout(0))  # Only a few failures, spread over all.
        self.assertNotIn("more than chance", chance["more"])
        self.assertIsNone(steps.answer("order,product,quantity,price\n1,Bolt,5,3"))

    # Whether somebody got in
    def test_a_sign_in_log_says_who_got_in_and_what_they_did(self):
        head = "Time (UTC),User,IP address,Event,Result,Country"
        usual = [f"2026-12-01T0{h}:00:00Z,{who}@orion.example,198.51.100.{n},Sign-in,Success,US" for n, who in enumerate(("ana", "ben", "eva")) for h in (7, 8)]
        tries = [f"2026-12-02T03:{m:02}:00Z,{who}@orion.example,203.0.113.9,Sign-in,Failure,RO" for m, who in enumerate(("ana", "ben", "eva", "ida", "leo", "mia", "ben"))]
        after = ["2026-12-02T03:09:00Z,ben@orion.example,203.0.113.9,Sign-in,Success,RO", "2026-12-02T03:11:00Z,ben@orion.example,203.0.113.9,New-InboxRule,Success,RO", "2026-12-02T09:00:00Z,ana@orion.example,198.51.100.0,Sign-in,Success,US"]
        said = self.ask("\n".join([head, *usual, *tries, *after]))
        self.assertEqual((said["id"], said["room"], said["say"]), ("signins", "security", "Somebody very likely got into ben@orion.example."))
        self.assertIn("New-InboxRule", str(said["rows"]))
        self.assertIn("nobody got in", self.ask("\n".join([head, *usual, *tries]))["say"])
        clumsy = [f"2026-12-02T07:{m:02}:00Z,ana@orion.example,198.51.100.0,Sign-in,Failure,US" for m in range(8)]  # From where they always sign in.
        self.assertIn("I see nobody", self.ask("\n".join([head, *usual, *clumsy, after[2]]))["say"])
        moved = self.ask("\n".join([head, *usual, "2026-12-01T08:30:00Z,eva@orion.example,192.0.2.4,Sign-in,Success,BR"]))
        self.assertEqual(moved["say"], "Ask eva@orion.example where they were.")

    def test_lab_results_are_held_against_their_limits_in_one_unit(self):
        said = self.ask("""Sample ID,Analyte,Result,Units,Qualifier,Reporting limit,Screening level,Screening level units
B-1,Lead,900,mg/kg,,5,400,mg/kg
B-1,Benzene,3,ug/kg,,1,0.06,mg/kg
B-2,Benzene,0.5,mg/kg,J,0.1,60,ug/kg
B-2,Arsenic,ND,mg/kg,U,20,16,mg/kg
B-3,Arsenic,ND,mg/kg,U,2,16,mg/kg
B-3,Lead,12,mg/l,,5,400,mg/kg""")
        self.assertEqual((said["id"], said["room"]), ("lab", "expert:construction"))
        self.assertEqual([r[0] for r in said["rows"]], ["Over: Benzene in B-2", "Over: Lead in B-1", "Can’t say: Arsenic in B-2", "Look at: Lead in B-3"])
        self.assertIn("8.3 times", said["say"])  # 500 µg/kg beside 60, and not half beside 60.
        self.assertIn("estimated", said["rows"][0][1])
        self.assertEqual(lab.judge({"unit": "", "limit_unit": "", "limit": "6.5-8.5", "result": "5.9", "low": "", "flag": ""})[0], "over")
        self.assertIsNone(lab.answer("product,quantity,price\nBolt,5,3"))

    def test_whoever_came_once_was_only_curious(self):
        day = lambda n: (date(2026, 11, 1) + timedelta(days=n)).isoformat()  # noqa: E731
        lines = [f"p{p},{day(d)}" for p in range(20) for d in ((0, 2, 9, 25, 33) if p < 6 else (1,) if p < 15 else (30, 33))]
        said = self.ask("Do people still use it?\nuser,date\n" + "\n".join(lines))
        self.assertEqual((said["id"], said["room"], said["say"]), ("usage", "expert:adoption", "6 of 15 people still use it after three weeks."))  # The five who began last week aren't counted.
        self.assertIn("9 came on one day only", said["more"])
        self.assertIn("too early", self.ask("Usage\nuser,date\n" + "\n".join(f"p{p},{day(p % 9)}" for p in range(20)))["say"])
        self.assertIsNone(usage.answer("user,date\n" + "\n".join(lines)))  # Nobody asked about use.

    # An estimate
    def test_three_numbers_for_each_task_become_a_date(self):
        said = self.ask("Estimate: login 2-3-8 days, export 1-2-5 days, tests 2-4-6 days")
        self.assertEqual((said["id"], said["room"]), ("estimate", "expert:manager"))
        self.assertIn("expect 11 days", said["say"])  # 4.2 + 2.6 + 4.0
        self.assertEqual(dict(map(tuple, said["rows"]))["Do first"].split(",")[0], "Login")
        self.assertIsNone(reckon.estimate("Order 41 is due on 2026-12-30 and order 42 on 2027-01-05, how long does it take in days?"))
        self.assertIsNone(reckon.estimate("Estimate our sales for 3 days"))

    # Before an agent goes out
    def test_an_agent_is_ready_only_when_people_say_so(self):
        said = self.ask("Is our agent ready to go live?")
        self.assertTrue(said["say"].startswith("Not yet."), said["say"])
        self.assertIn("Signed by, on:", said["copy"])
        alone = release.ready(self.desk)["rows"]
        self.assertIn(["What it may change by itself", "Nothing"], alone)
        operation = next(name for name, o in business.OPERATIONS.items() if o[1])
        with mock.patch.object(self.desk, "allowed", return_value={operation}):
            less = release.ready(self.desk)
        self.assertIn("may do 1 thing without a yes", less["more"])
        self.assertNotIn(["What it may change by itself", "Nothing"], less["rows"])

    def test_the_ten_risks_are_told_as_they_stand(self):
        said = self.ask("How do we stand against the OWASP Top 10?")
        self.assertEqual(len(said["rows"]), 10)
        self.assertIn("not a certificate", said["how"])
        held = sum(r[1].startswith("Held") for r in said["rows"])
        self.assertLess(held, 10)
        self.assertTrue(said["say"].startswith(f"{held} of the ten"))
        for text in ("Which orders are ready to ship?", "Is the machine safe to run?", "What are our top ten customers?"):
            self.assertIsNone(release.answer(self.desk, text), text)

    def test_one_of_two_tools_is_a_decision(self):
        self.assertEqual(self.ask("Spark or pandas?")["say"], "Take pandas.")
        for text, names in (("Copilot Studio or Microsoft Foundry?", ("Copilot Studio", "Microsoft Foundry")), ("LangGraph vs CrewAI?", ("LangGraph", "CrewAI"))):
            said = self.ask(text)
            self.assertTrue(all(n in said["say"] + said["more"] for n in names), said)
        self.assertEqual([t["name"] for t in stack.named("Do we need Microsoft Copilot Studio?")], ["Copilot Studio"])
        self.assertEqual([t["name"] for t in stack.named("Do we need Azure AI Foundry?")], ["Microsoft Foundry"])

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
        self.assertIn("checked for form", self.ask("When should we use CrewAI?")["rows"][2][1])
        self.assertIn("LangGraph itself didn’t", self.ask("When should we use LangGraph?")["rows"][2][1])
        self.assertIn("never ran on the real thing here", self.ask(ADS["cloud"])["more"])  # A job description doesn't hide it either.


if __name__ == "__main__":
    unittest.main()
