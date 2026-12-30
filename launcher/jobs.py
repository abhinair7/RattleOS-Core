"""A job description is a company's own list of what it can't do yet. Pasted here, each point is held against what this program does already:
what is covered, with a sentence that shows it at once on the records that are here, what only waits for the company's own access, and what
isn't here. No point is called covered unless its sentence is answered, which tests/test_skills.py holds it to."""

from datetime import date
import re

from apps import business
from . import aiwork, sales, stack
from .colleagues import count

SIGNS = re.compile(r"(?i)\bresponsibilit|\brequire[dms]|\byou will\b|\bwhat you\b|\d\+? (?:to \d+ )?years|\bexperience (?:with|in)\b|\blooking for\b|\bnice to have\b|\bpreferred\b|\bproficien|\bbachelor|\bBS in\b|\btrack record\b|\bskills?\b|\bfluent\b|\bhands-on\b|\bthis role\b")
# What companies ask for: the words, the point in plain words, how it is solved here, and the sentence that shows it.
POINTS = (
    (r"workflows?\b.{0,60}end[- ]to[- ]end|map (?:\w+ ){0,6}workflows?|surrounding (?:human )?workflow|process mapping|business process", "Map a workflow end to end", "Timed from the records, with the step that costs most", "Map our order workflow end to end"),
    (r"\brag\b|retrieval|vector|chunking|embeddings?|semantic search|knowledge base", "Answers from your own documents", "Built, and each answer quotes its page", "Build a RAG pipeline over our documents"),
    (r"evaluat\w+|llm-as-judge|known correct answers|\bevals?\b|benchmark\w*|error analysis", "Prove that the AI is right", "Questions with known right answers, from your records", "Make a test set from our records"),
    (r"guardrails?|escalation|human[- ]in[- ]the[- ]loop|responsible ai|ai safety|governance", "Guardrails, and when a person steps in", "Held by a kernel, and not by a prompt", "Which guardrails do we have?"),
    (r"\bagents?\b|agentic|tool use|multi-step|langgraph|crewai|llamaindex|langchain", "Agents that do a job", "Proposed for your trade, with what each may touch", "Build an agent that reminds customers of late invoices"),
    (r"fine-?tun\w+|\blora\b|training pipelines?", "When to fine-tune, and when not", "Decided from your own data, with the reason", "Do we need fine-tuning?"),
    (r"specification|\bspecs?\b|translate between|trade-offs|what to build", "A spec that everybody can read", "One page with your numbers, ready to copy", "Write a spec for our order process"),
    (r"call prep\w*|prep\w* (?:an? )?(?:rep|call)|before a call|account research|rep coaching|sellers", "Prepare a call with a customer", "What to say first, and what is open between you", "Prepare me for a call"),
    (r"at risk|deal risk|churn|slips|customer retention", "Customers and deals at risk", "Each one's silence, held against their own rhythm", "Which customers are we losing?"),
    (r"pipeline hygiene|data hygiene|crm (?:data|hygiene)|data quality", "Clean records", "Doubles, gaps and odd entries, found in a second", "Which records have mistakes?"),
    (r"(?:sales|revenue|pipeline)?\s?forecast\w*", "A sales forecast", "It says how far off it was in the months before", "What will we sell next month?"),
    (r"\bmcp\b|tool[- ]calling|agent-accessible|tool-use", "Tools behind one gate, over MCP", "The gate stands in front of any of them", None),
    (r"red[- ]?team\w*|adversarial|jailbreak\w*|prompt injection", "Attacks on your own AI", "Real attacks are tried on it here, and shown one by one", None),
    (r"dashboards?|pipeline velocity|\bkpis?\b|analytics", "Dashboards that start with what to do", "One thing to do first, with what it is worth", "What should I do today?"),
    (r"excel|spreadsheets?|csv|inconsistent formats|messy|data ingestion", "Messy files from Excel and other programs", "Read, with every odd row shown before anything is added", None),
    (r"retrieval quality|optimi[sz]e\w*.{0,60}(?:retrieval|llm)|hallucinat\w*", "Why the search misses something", "Measured on your own papers, just when you ask", "How should we chunk our documents?"),
    (r"playbooks?|reusable|productiz\w*|benefits everyone|recipes", "What worked once, used again", "It becomes a flow that runs the same way each time", None),
    (r"high-value opportunit\w*|identify (?:new )?opportunit\w*|(?:discover|unlock|new) use cases|use case (?:ownership|discovery)|pain points", "Where AI pays, and where it doesn’t", "Worked out by trade and size, with hours and money", "Where does AI pay for us?"),
    (r"value measurement|measure (?:success|value|impact)|measurable outcomes|\broi\b", "Whether it was worth it", "What was expected is held against what came", None),
    (r"internal (?:applications?|tools?|products?|apps?)", "Small apps for your own people", "Built from a sentence, on your own data", None),
    (r"docker|kubernetes|contain?eri[sz]|\bci ?/ ?cd\b|devops|devsecops|\baws\b|\bazure\b|\bgcp\b|google cloud", "Containers, clusters and releases", "In the project: a container, a cluster file and checks before each release", "Give me the project code for Docker and Kubernetes"),
    (r"feature flags?|rollback|alerting|run ?books?", "Flags, alarms and a way back", "In the project, with a page for the night when it breaks", "How do I roll out a feature flag safely?"),
    (r"webhooks?|event-driven|rest(?:ful)? apis?|fastapi|microservices?", "A service that other systems can call", "In the project: tokens, signed webhooks, and news that comes twice counts once", "Give me the FastAPI service code"),
    (r"change[- ]management board|change board|vendor[- ]risk|security reviews?|locked-down|on-prem|air-?gapped|regulated", "Through the security review", "A sheet with the answers, and an install without internet", "How do I pass a vendor security review?"),
    (r"application security|appsec|penetration test\w*|offensive security|secure coding|bug bounty|cybersecurity|vulnerabilit\w+", "Security of the application", "Known by its expert, and kept by the project", "When is a penetration test allowed?"),
    (r"\bpii\b|personal data|\bphi\b|protected (?:data|health)|output validation", "Personal data and a model’s output", "Taken out before a model outside sees it, and checked before anybody reads it", "How do I redact personal data for a model?"),
    (r"business cases?|quantif\w+ impact|validate the roi|baseline", "A business case before anything is built", "Worked out from your numbers, at half of what is hoped for", "Make a business case"),
    (r"eliminat\w+|process redesign|question a process|challenge the workflow|process improvement", "Whether the work should exist at all", "Asked before anything is built, in the one-page spec", "Map our order workflow end to end"),
    (r"hand(?:ing)? off|handoff|hand(?:ing)? solutions off|ownership", "Handing it over", "One owner, one page for faults, and a week of only watching", "How do we hand over to the team?"),
    (r"fintech|payments?\b", "Payments", "Never twice, never a card number in your own systems", "How do I avoid charging a customer twice?"),
    (r"\bqa\b|functional (?:testing|tests)|integration tests?|automated testing|unit tests?|pytest", "Tests", "The project brings its own, and one is written before each repair", None),
    (r"document (?:intake|parsing)|pdf|\bfax\b|\bocr\b|unstructured (?:data|documents)", "Documents and scans", "Read here, without a cloud", None),
    (r"\bedi\b|x12|prior authorization|referrals?|claims|eligibility|\bfhir\b|\bhl7\b", "Prior authorizations, claims and patients’ messages", "X12, HL7 and FHIR files are read into plain tables", "What is the difference between HL7 and FHIR?"),
    (r"\bsql\b|pandas|databases?|data (?:analysis|quality|warehouse)|large datasets", "Questions to your data", "Asked in plain words, with the sum behind each answer", "How much did we sell this month?"),
    (r"predict\w*|classic(?:al)? ml|scikit|machine learning|\bml\b", "A prediction from your own table", "Judged on rows that it never saw", None),
    (r"monitor\w*|observab\w*|debug\w*|production issues|tracing|\blogs?\b", "See what the AI did, step by step", "Every call is kept, with its time and answer", None),
    (r"fact[- ]?check\w*|due diligence|\bosint\b|background investigat\w*|report[- ]drafting|regulator", "A report whose facts hold", "Each sentence beside the paper that says it, or says something else", "Check this against our papers"),
    (r"troubleshoot\w*|root[- ]cause|incidents?\b|on-?call|escalat\w+", "A build or a release that fails", "The first fault in its log, the way back, and the smallest repair", "The deployment failed. What do I do first?"),
    (r"undocumented|legacy (?:systems?|stacks?|code|app\w*)|moderni[sz]ation|mainframes?|cobol", "Old systems, and those that nobody documented", "It reads what is there, field by field, before anything is replaced", "How do I connect to a system without documentation?"),
    (r"customer (?:service|support|experience)|help ?desk|support tickets|contact[- ]cent\w+|telephony", "Customer service", "Answers from your own pages, and a person for the hard ones", "How do we answer customer tickets well?"),
    (r"async\w*|background jobs?|message queues?|pub/?sub", "Work that nobody waits for", "In the project: nothing is lost when a program stops, and nothing is done twice", "Do we need a message queue?"),
    (r"email automation|automat\w+.{0,40}\bemails?\b", "Emails that go out by themselves", "Drafts first, and never the same one twice", "How do we automate emails safely?"),
    (r"launch(?:es)?[- ](?:readiness|status|teams?)|\bjira\b|\bconfluence\b|sharepoint|\bpmo\b", "What is at risk before a launch", "Late, stuck, without an owner or quiet, read from the tickets", "What goes into a launch readiness report?"),
    (r"review (?:of )?(?:partner|vendor|code|solution)\w*|code quality|solution designs?", "Review what a partner built", "Five questions, and three cases that you choose yourself", "How do I review a partner’s solution?"),
    (r"latency|throughput|inference|\bvllm\b|quanti[sz]\w+|gpu", "A model that answers quickly", "Measured with many at once, by the wait that people feel", "How fast does an AI answer have to be?"),
    (r"\bnosql\b|relational databases?|query (?:tuning|optimi[sz]ation)", "The right database", "Chosen by what is asked of it, with the reason", "Do we need SQL or NoSQL?"),
    (r"regression|tree-based|neural networks?|ml algorithms?", "The right algorithm", "The simplest that does as well on rows it never saw", "Which algorithm fits our tables?"),
    (r"github copilot|(?<!microsoft )copilot(?! studio)|claude code|\bcursor\b|ai-assisted|spec-driven", "Working with coding assistants", "A short spec, a test first, and a person who reads every line", "How do we work with coding assistants?"),
    (r"ontolog\w+|palantir|knowledge graph", "Things, their links, and what may change them", "The heart of it: each record knows what it belongs to, and each change has its rule", "What is an ontology for?"),
    (r"brows(?:ing|er) (?:agents?|automation|use)|web browsing|computer use|payer portals?|\brpa\b", "Working inside other websites", "In the project: only on sites that you name, and no click without a yes", "Do we need browser automation?"),
    (r"ai strategy|technical strategy|board members?|c-level|roadmap|ai opportunit\w+|short-term trends", "An AI plan for the leadership", "One page: three pieces of work, half of what is hoped for, and the largest risk", "How do I present an AI plan to the board?"),
    (r"appropriate ai approach\w*|trade-offs between|model selection|emerging (?:ai|models?)", "Which approach, and which only sounds good", "The simplest that passes your own cases", "Which specialized model or approach should we choose?"),
    (r"accuracy-sensitive|investment (?:management|firm)|private equity|asset management|underwriting", "AI where every cent counts", "A program computes, the model only explains, and each figure has its source", "How do we keep AI numbers accurate enough for an audit?"),
    (r"concurren\w+|\bgolang\b|\bgrpc\b|distributed systems?", "Many at once, without mixing them up", "Limits, times after which it stops, and one who writes", "How do we avoid race conditions with concurrent threads?"),
    (r"copilot studio|power (?:platform|automate|apps)|(?:microsoft|azure ai) foundry|azure openai", "Agents with Microsoft’s tools", "Your papers as a tool for Copilot Studio, and an agent in Foundry with its tests", "Copilot Studio or Microsoft Foundry?"),
    (r"agentcore|strands|bedrock", "Agents on AWS", "An agent in Strands, its tools behind a gateway, and a payment that a person has to allow", "Give me the project code for Strands and AgentCore"),
    (r"governance|center of excellence|\bcoe\b|deployment[- ]read\w+|release checklists?|safe delivery", "A review before an agent goes out", "Read from your own settings, with what is missing first", "Is our agent ready to go live?"),
    (r"owasp|ai security framework", "The ten known risks of language models", "Each against what holds it here, and where it holds only in part", "How do we stand against the OWASP Top 10?"),
    (r"multi-?tenant|per-tenant|dealer tenants|tenant isolation", "Many customers, each strictly by itself", "The customer comes from the sign-in and never from the model", "How do we keep customers apart in one service?"),
    (r"as-(?:a-)?judge|ci (?:/cd )?gates?|(?:eval|evaluation) (?:gates?|harness\w*)", "A gate that stops a worse version", "It fails the build if more got worse than chance explains, or if it got dearer or slower", "Do we need a release gate?"),
    (r"retail media|programmatic|paid (?:search|social|media)|ad-?tech|campaign (?:management|optimi[sz]ation)|digital advertising", "Advertising that pays", "Paste a campaign report: what to stop, what to raise, and where it’s too early to say", "What does an ad really bring?"),
    (r"paid engagements?|scope (?:paid|meaningful)|expansion opportunit\w+", "A paid engagement on one page", "The result, its number today, what isn’t in it, and one price", "How do I scope a paid engagement?"),
    (r"playbooks?|reusable solutions", "What the second customer teaches", "Written down so that somebody else can do it", "How do I write a delivery playbook?"),
    (r"\biot\b|device (?:provisioning|management|lifecycle)|telemetry", "Devices from the box to their end", "Paste the log of a rollout: which step holds it up, and what the failures have in common", "How do we put a thousand devices into service?"),
    (r"telecom\w*|wireless|\be?sims?\b", "Devices that don’t connect", "Three questions in the right order, before anybody drives there", "Why does a device not connect?"),
    (r"\bestimates\b|development tasks|test plans", "From a requirement to a date that you can promise", "Three numbers for each task, and what they add up to if things go wrong together", "Estimate: login 2-3-8 days, export 1-2-5 days, tests 2-4-6 days"),
    (r"\butilit(?:y|ies)\b|asset-heavy|power grid|outages?", "Utilities and the grid", "What an AI may touch there and what it may not, outages, meters and old equipment", "What does NERC CIP mean for AI?"),
    (r"graph-backed|knowledge graph|graph data", "Answers over several steps", "What belongs to what, each link with its source", "Give me the project code for a knowledge graph"),
    (r"structured extraction|text-to-sql", "Scores for extracted fields and for SQL", "What is wrong, what is missing, and what was invented, each by itself", "How do we score text-to-SQL?"),
    (r"statements? of work|manage scope", "Scope that holds", "What isn’t in it stands on the page, and a wish gets a price", "How do we keep the scope from growing?"),
    (r"review interfaces?|operator-facing", "Screens for whoever decides", "What waits, with its values, a yes and a no", "Give me the project code for a review screen"),
    (r"\ba2a\b|agent-to-agent|agent discovery|task delegation", "Agents of two houses that work together", "A card that says what yours can do, jobs with a state, and a yes only from a person", "Give me the project code for A2A"),
    (r"claude skills?|agents?, skills|skills,? (?:and )?plugins|(?:connectors|servers),? (?:connectors )?(?:and|or) (?:claude )?skills", "Skills for an assistant", "Written so that Claude finds your papers by itself", "Give me the project code for a Claude skill"),
    (r"should have declined|decline correctly|know their limits|goes beyond (?:what|the)|groundedness|hallucinated results|unsupported (?:biological )?claims", "An AI that says when it doesn’t know", "Counted apart: right, rightly left open, and answered where it should have said so", "How does an agent know when it doesn’t know?"),
    (r"semantic (?:layers?|models?)|metric (?:definitions?|layers?)|\b(?:rdf|skos|linkml)\b", "One meaning for each number", "Agreed once, asked for by name, and handed to other programs as SKOS", "Why do two reports show different revenue?"),
    (r"incident response|digital forensics|investigations? (?:slow|work)|responders", "Whether somebody got in", "Paste a sign-in log: who got in by trying, from where, and what they did there", "What do I do first after a break-in?"),
    (r"build,? (?:vs\.?|versus|or|and)? ?buy|buy,? or partner|off-the-shelf", "Build, buy or a partner", "Decided by who needs it, how often it changes, and what it costs to leave again", "Should we build or buy this?"),
    (r"90-day|focused.{0,30}engagements", "Ninety days that end with something that runs", "What stands after two weeks, after 45 days and at the end", "How do I plan a 90-day engagement?"),
    (r"environmental (?:consult\w*|engineer\w*|services)|geotechnical|engineering disciplines|land development", "Engineering and environmental firms", "Paste lab results with their limits: what is over, and where the laboratory couldn’t see low enough", "What do I check in a soil report?"),
    (r"actively used|user adoption|achieve adoption|production adoption|adoption and business value|improvement in user productivity", "Whether people really use it", "Paste who used it and when: who is still there after three weeks, and who came once", "Does anybody really use what we built?"),
    (r"entire functions|ai-native|reimagin\w+|whole departments?", "A whole department, and not one task", "What it owes others, what only exists because work is passed on, and who answers for the result", "How should a department work with agents?"),
    (r"adopt now|adopt, pilot|pilot or wait|adoption opportunities|hold back", "What to adopt now, and what can wait", "Three piles on one page, changed once a quarter", "Which AI tools should we adopt now and which later?"),
    (r"\b[ar]bac\b|\boidc\b|openid|delegated authori[sz]ation|workload identity", "An agent that acts for a person", "It gets no rights beyond those of whoever asks", "How should an agent act for a signed-in user?"),
    (r"circuit breakers?|graceful degradation", "When another system is down", "In the project: patient repeats, a limit, and half a minute of rest", "Give me the project code to connect a REST API"),
    (r"\bomop\b|life sciences?|biotech|pre-?clinical", "Health research and life sciences", "FHIR for one patient, OMOP for many, and what a product was really tested for", "What is the difference between FHIR and OMOP?"),
    (r"genomics|bioinformatics|computational biology|gene expression|immunolog\w+|invalid comparisons", "Answers from research data that hold", "It refuses a comparison that the data can’t carry, and asks before a costly computation", "How do I compare the cells of two groups of mice?"),
    (r"agent loop|stopping conditions|autonomous,? (?:tool[- ]using )?agents?|error recovery|pause and resume|durable state|long[- ]running", "An agent that goes on where it was", "It plans, asks when it should, survives a crash, and never does the same thing twice", "Give me the project code for an agent loop"),
    (r"trajector\w+|task success|tool selection", "How well an agent worked, and not only what it said", "The right tools in the right order, scored on stand-ins before it touches anything real", "How do we score an agent’s path?"),
    (r"orchestrat\w+|sub-?agents?|multi-?agent|multiple agents|reviewer agent", "When one agent isn’t enough", "Mostly it is. Where it isn’t, a helper that only reads", "When do we need a second agent?"),
    (r"tool design|design tools|designing tools|granularity", "Tools that an agent can’t get wrong", "Few, narrow, and with a refusal that says what to do instead", "How do we design tools for an agent?"),
    (r"context and memory|engineer(?:ing)? context|memory persists|context engineering", "What an agent sees and what it keeps", "The job, the last results whole, and older ones in short", "What should an agent see at each step?"),
    (r"rollback|idempoten\w+|partial failures", "A way back when something fails halfway", "Each change carries its own undo, newest first, and what can’t be undone goes to a person", "How do we take back what an agent did?"),
    (r"agent registr\w+|kill switch|audit logging", "One list of all agents, and one switch", "Who answers for each, what it may touch, and every step written down", "What should our list of agents hold?"),
    (r"terraform|cloud ?formation|infrastructure as code", "The cloud as code that a person reads first", "Rights without a star, a release that goes back by itself, an alarm and a limit for costs", "Terraform or CDK?"),
    (r"cost,? (?:and )?latency|cost optimi[sz]ation|reduce (?:cloud )?costs?", "A cloud bill that goes down", "In the order in which it pays", "How do we lower our AWS bill?"),
    (r"bias (?:detection|mitigation)|fairness|explainab\w+|responsible ai", "Whether a model treats everybody alike", "Each group against the others, the same case with only the name changed, and what a decision hung on", "Is our model fair to every group?"),
    (r"model (?:updates?|versions?|versioning)|versioning strateg\w+", "When the model behind an application changes", "Fixed versions, and the old and the new one on the same cases before anybody notices", "What do we do when the provider updates the model?"),
    (r"(?:engineering|application|coding|architecture) standards|reference architectures?|architectural patterns", "Standards that hold for each AI application", "Seven that a machine can check, and none that only stands on paper", "Which standards should every AI application meet?"),
    (r"multiple (?:application )?teams|10 genai applications|applications efficiently|reusable (?:components|patterns)", "The tenth application as easily as the first", "What to share between them, and what never to", "What should ten AI applications share?"),
    (r"mentor\w*|pair programming|code reviews?|design reviews?", "Bringing other engineers along", "In reviews and at one keyboard, on their own work", "How do I mentor engineers?"),
    (r"tech talks?|conference talks?|thought leadership", "A talk that people remember", "One thing that went wrong, and what it taught", "How do I give a good tech talk?"),
    (r"model routing|per-agent cost|cost (?:tracking|and latency (?:budget|management))", "Which model does which work, and what it may cost", "The cheapest that does as well on your cases, and a budget where it stops", "Do we need model routing?"),
    (r"no agent at all|simpler (?:tool|one)|deterministic tool", "Knowing when no agent is right", "A fixed rule comes first, and it says why", "Build an agent that reminds customers of late invoices"),
    (r"coach(?:ing|es)?\b|office hours|how-to guidance", "Getting colleagues to use it", "One task of their own each time, and no lecture", "How do I coach colleagues to use AI?"),
    (r"dealer(?:ship| group)?s?\b", "Car dealers", "Where a dealer earns, and what each day on the lot costs", "What should a car dealer look at first?"),
    (r"security|compliance|hipaa|soc ?2|gdpr|privacy|least privilege", "Data that stays in the house", "It works without the internet and without a cloud", None),
)
ELSE = (  # Asked for, and not here.
    (r"\b(?:cuda|triton|tensorrt)\b", "Code for the graphics card itself", "It measures whether you need any. None is written here, without an NVIDIA card to try it on"), (r"c#|\.net\b|dotnet", "C# and .NET", "The project speaks plain HTTP, so your .NET code can call it"), (r"typescript|node\.?js", "TypeScript and Node", "The project is in Python, and answers over HTTP and MCP"),
    (r"voice of the customer|platform gaps|feedback from the field", "What people ask for and don’t get", "It would mean keeping their questions, and nothing is kept here"),
    (r"sagemaker|azure ml\b|vertex ai", "Training on SageMaker, Azure ML or Vertex AI", "The training here is a plain script. It would run there, and nobody has tried it"),
    (r"tensorflow|\bkeras\b", "TensorFlow", "The training here is in PyTorch, which does the same"),
)
SYSTEMS = r"\b(Epic|Athena(?:health)?|eClinicalWorks|Cerner|Salesforce|HubSpot|SAP|NetSuite|Oracle|Workday|ServiceNow|Snowflake|Databricks|BigQuery|Outreach|ZoomInfo|Gainsight|Shopify|Zendesk|ClickUp|Google Ads|Amazon Ads|Meta Marketing|Campaign Manager|New Relic|OpenSearch|Jira|Slack|SharePoint|Dynamics)\b"
PEOPLE = r"(?i)on-?site|travel|workshops?|stakeholders?|customer conversations|working session|embed(?:ded)? with|explain (?:your|technical)|practice manager|clients?\b|communication"


def wanted(text):
    """Whether this is a job description, and not a sentence that somebody says."""
    text = " ".join(text.split())
    return len(text) > 160 and len(set(m[0].casefold() for m in SIGNS.finditer(text))) >= 2 and len(points(text)) >= 2


def points(text):
    """What it asks for that is here, in the order in which it is asked."""
    found = [(m.start(), p) for p in POINTS if (m := re.search(f"(?i){p[0]}", text))]
    return [p for _, p in sorted(found, key=lambda f: f[0])]


def listed(names):
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def numbers(desk):
    """What this company's own records make of a point, where that says more than the words."""
    if not desk.ready():
        return {}
    out, (legs, n) = {}, aiwork.steps(desk, False)
    timed = [s for s in legs if s[2] is not None]
    if timed:
        slow = max(timed, key=lambda s: s[2])
        out["Map a workflow end to end"] = f"{slow[0]} takes longest here, {aiwork.days(slow[2])}"
    if cases := aiwork.from_records(desk) + aiwork.from_papers(desk):
        out["Prove that the AI is right"] = f"{len(cases)} questions with known right answers, from your records"
    if papers := len(aiwork.pages(desk)[1]):
        out["Answers from your own documents"] = f"{count(papers, 'paper')} here {'answers' if papers == 1 else 'answer'}, each with its page"
    changes = sum(1 for o in business.OPERATIONS.values() if o[1])
    out["Guardrails, and when a person steps in"] = f"{changes} kinds of changes wait for a yes, held by a kernel"
    return out


def answer(desk, text):
    text = " ".join(text.split())
    here, own = points(text), numbers(desk)
    missing = [[name, (*why, "Not here yet")[0]] for words, name, *why in ELSE if re.search(f"(?i){words}", text)]
    if tools := stack.named(text):  # Each tool by its name, and whether it's worth taking here.
        here = [(None, f"{count(len(tools), 'tool')} by name", ", ".join(x["name"] for x in tools[:6]) + (f" and {len(tools) - 6} more" if len(tools) > 6 else ""), f"Give me the project code for {listed([x['name'] for x in tools[:3]])}"), *here]
    systems = list(dict.fromkeys(m[1] for m in re.finditer(SYSTEMS, text)))
    if paper := next((line for _, _, page in aiwork.pages(desk)[0] for line in page.splitlines() if 6 <= len(line.split()) <= 25 and line.endswith(".")), None):
        shows = f"Check this against our papers: {paper}"
    else:
        shows = None  # Without papers there is nothing to hold it against.
    here = [(*p[:3], shows) if p[3] == "Check this against our papers" else p for p in here]
    unproven = [t["name"] for t in tools if t["ran"] or t["file"] not in stack.RAN]  # Written and read, but never run on the real thing.
    left = ([f"a first run of {listed([*unproven[:3], *([f'{len(unproven) - 3} more'] if len(unproven) > 3 else [])])}, which never ran on the real thing here,"] if unproven else []) + ([f"access to {listed(systems[:4])}"] if systems else ["the addresses and sign-ins of your own systems"]) + (["somebody who works with your people"] if re.search(PEOPLE, text) else [])
    first = desk.ready() and sales.whom(lambda name: business.run(desk.file, name, {}), date.today())
    asks = [f"{p[3]} with {first}" if first and p[3] == "Prepare me for a call" else p[3] for p in here if p[3]]
    return {"id": "job", "drawer": None, "say": f"{len(here)} of these {len(here) + len(missing)} are covered here already." if missing else f"All {len(here)} of these are covered here already.",
            "more": f"What is left to put it to work: {' and '.join(left)}.", "rows": [*[[p[1], own.get(p[1], p[2])] for p in here], *missing],
            "how": f"I read it as a list of problems. {'The numbers come from the records that are here now.' if own else 'Bring in your records, and the answers use your own numbers.'}", "asks": list(dict.fromkeys(asks))[:6], "project": "Put the project in a folder" if tools else None}
