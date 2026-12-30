"""The tools of the trade by name: whether one is needed here, judged by what this company has, and the code for it. The code is one small project in
launcher/service, the same for everybody and with its own tests. What is the company's own goes in beside it, as papers and as questions with known answers."""

import ast
import json
from pathlib import Path
import re
import shutil

from . import aiwork
from .colleagues import count

SOURCE = Path(__file__).parent / "service"
PASSAGES, ROWS = 300_000, 20_000_000  # Up to about here, an exact search and one computer do.


def tool(name, words, file, when, unless, size=None, ran=None):
    return {"name": name, "words": words, "file": file, "when": when, "unless": unless, "size": size, "ran": ran}


TOOLS = (  # Name, the words for it, where its code is, take it when, leave it when, and what of the company decides: its passages, its rows, or nothing.
    tool("Python", r"python(?! ?(?:snake|bite))", "src/service", "Everything here is written in it, typed and tested", "Another language is what your team keeps alive"),
    tool("PyTorch", r"py ?torch", "training/lora.py", "You train or change a model yourself", "You only ask one"),
    tool("Transformers", r"(?:hugging ?face|hf)(?: transformers)?|transformers library", "embed.py", "A model has to run in your own house and code", "Ollama or vLLM serves it already"),
    tool("FastAPI", r"fast ?api", "api.py", "Other programs have to ask the same thing", "Only people ask, for they have Mellobell"),
    tool("pydantic", r"pydantic", "shapes.py", "Data crosses a border: a request, a file, a model’s answer", "It stays inside one function"),
    tool("msgspec", r"msgspec", "pipelines/read_fast.py", "Reading files is what takes the time", "pydantic is quick enough, which it mostly is"),
    tool("FAISS", r"faiss", "stores.py", "The exact search gets slow, and one process searches", "Several services search at once", "passages"),
    tool("Chroma", r"chroma ?db|chroma\b", "stores.py", "A repaired version is out. This project leaves it out until then", "Its server had two critical holes without a repair on December 30, 2026. Take FAISS or Weaviate"),
    tool("Weaviate", r"weaviate|pinecone|qdrant|milvus|elastic ?search|open ?search|pg ?vector|azure ai search|cortex search|vector (?:database|db|store)s?", "stores.py", "Several services search the same passages at once", "One service does, for this is a server that somebody has to look after", "passages"),
    tool("LangGraph", r"lang ?graph", "flows/langgraph_agent.py", "Steps loop, wait for a person, or go on after a crash", "The steps are known and quick. Plain code does that", ran="its steps ran here, and their wiring in LangGraph itself didn’t"),
    tool("LangChain", r"lang ?chain", "flows/langchain_flow.py", "You need one of its many connectors", "It’s one call to one model"),
    tool("LlamaIndex", r"llama ?index", "flows/llamaindex_flow.py", "Most of the work is reading papers of many kinds", "The search here finds your papers already"),
    tool("CrewAI", r"crew ?ai|auto ?gen|semantic kernel|google adk", "flows/crewai_flow.py", "You want to try quickly whether two roles do better than one", "One call does as well on the same questions"),
    tool("MCP", r"mcp(?: servers?)?", "mcp_server.py", "Another AI should use your papers or records", "Only your own code asks"),
    tool("Claude, OpenAI and Gemini", r"(?:claude|openai|gemini|anthropic|gpt)(?:[- ]?\d)? ?(?:api|sdk)s?|llm apis?", "model.py", "A model on your own computer isn’t good enough on your questions", "It is, or the data may not leave"),
    tool("scikit-learn", r"scikit[- ]?learn|sk ?learn", "training/table.py", "A yes or no is to be guessed from a table", "A fixed rule is right just as often"),
    tool("pandas", r"pandas", "pipelines/clean_pandas.py", "A file has to be cleaned and still add up", "A database query does it", "small"),
    tool("Spark", r"(?:apache |py)?spark(?! ?plugs?)", "pipelines/clean_spark.py", "The data no longer fits on one computer", "It only feels large", "rows"),
    tool("Ray", r"ray (?:data|serve|cluster|job|core|train)|(?:use|with|need) ray", "pipelines/embed_ray.py", "The same work has to run on many cores or cards at once", "It’s done by morning anyway", "rows"),
    tool("Airflow", r"air ?flow", "pipelines/nightly_airflow.py", "Many steps depend on each other each night, and one can fail", "One command at three in the morning is all there is"),
    tool("A feature store", r"feature stores?", "pipelines/features.py", "Several models use the same values, and training must not see the future", "There is one model with one table"),
    tool("Docker", r"docker(?:file)?s?|contain?eri[sz]\w+", "Dockerfile", "It has to run elsewhere just as it does here", "It stays on this computer"),
    tool("Kubernetes", r"kubernetes|k8s|helm", "kubernetes.yaml", "Your company runs a cluster already, or many copies have to share the work", "One computer carries it"),
    tool("CI/CD", r"ci ?/ ?cd|github actions|azure devops|dev ?sec ?ops|release pipeline", ".github/workflows/service.yml", "More than one person changes the code", "Never leave this out for long"),
    tool("pytest and mypy", r"pytest|mypy|unit tests?|poetry", "tests", "Always. They find a mistake before your customers do", "It’s a script that runs once"),
    tool("LoRA", r"q?lora\b|peft", "training/lora.py", "Prompts and search weren’t enough, and you have some hundred good examples", "It’s about facts. Those belong in the papers"),
    tool("Feature flags", r"feature (?:flags?|toggles?)", "flags.py", "Something new should reach a few people first", "It can be undone in a minute anyway"),
    tool("vLLM", r"vllm|sglang|nvidia nims?|inference servers?|model serving", "load.py", "Many people ask one model at once, and you have NVIDIA cards", "A few people ask. Ollama does that", ran="it measures any such server, and was tried on a stand-in, not on vLLM"),
    tool("TensorRT, Triton and CUDA", r"tensorrt\w*|triton|cuda", "load.py", "The load test says that the model itself is too slow, also when it’s smaller and quantized", "You haven’t measured yet. A smaller model mostly brings more", ran="it measures before and after. There is no code for the card itself"),
    tool("Training on several cards", r"(?:multi|several|many|two|four|eight)[- ]?gpus?|distributed training|torchrun|ddp|fsdp|deepspeed", "training/lora.py", "One card takes longer than you can wait", "It’s done overnight on one", ran="it ran with two processes on the processor, not on NVIDIA cards"),
    tool("Flask", r"flask", "other_frameworks.py", "Your program is in Flask already", "You begin anew. FastAPI checks what comes in by itself"),
    tool("Django", r"django", "other_frameworks.py", "Your program is in Django already, with its sign-in and its tables", "You only need one small service"),
    tool("SQL", r"sql|postgres\w*|mysql|no ?sql|mongo ?db|redis", "background.py", "Records belong together and have to add up, which is nearly always", "Each read asks for one thing by its key, at a size that one computer can’t hold. Then NoSQL is right"),
    tool("Background work", r"async (?:workflows?|jobs?|work)|(?:job|task|message) queues?|celery|rabbit ?mq|kafka", "background.py", "Somebody would wait for more than a second or two", "It’s done at once. A line is one more thing that can stand still"),
    tool("REST and GraphQL", r"graph ?ql|rest(?:ful)? apis?|api integrations?|undocumented apis?", "connect.py", "Another system has the data that you need", "It can send a file each night. That breaks less often"),
    tool("Jira, Confluence and SharePoint", r"jira|confluence|share ?point|atlassian", "work_tools.py", "Somebody collects by hand what is late, or looks for a decision in old pages", "The tool’s own filter answers it", ran="it ran against a stand-in, not against the real systems"),
    tool("An agent with a browser", r"(?:web )?brows(?:ing|er) (?:agents?|automation|use)|computer use|web browsing|playwright|selenium|\brpa\b", "browse.py", "The other system has no other door", "It has an interface or can send a file", ran="its rules ran against pages made for the test, not in a real browser"),
    tool("Palantir Foundry", r"palantir(?: foundry)?", "connect.py", "Your company keeps its things and their rights there already", "Your records fit in here. Mellobell has things, links and actions of its own", ran="its sign-in and paging ran against a stand-in, not against Foundry"),
    tool("Copilot Studio", r"co-?pilot studio|power (?:platform|automate|apps)|agent flows|(?:microsoft|365) co-?pilot(?! studio)", "microsoft/connector.yaml", "It should live in Teams or Microsoft 365, and people without code look after it", "It needs steps of your own, or a test before each release", ran="it’s the description of a connection, checked for form and not in Copilot Studio"),
    tool("Microsoft Foundry", r"(?:microsoft|azure(?: ai)?) foundry|azure open ?ai|azure ai (?:studio|agents?)", "foundry.py", "Copilot Studio isn’t enough: you need your own steps, your own tests or a certain model", "It only looks things up. Copilot Studio does that without code", ran="its calls ran against a stand-in, not in Azure"),
    tool("Azure Functions and Logic Apps", r"azure functions?|logic apps?", "microsoft/function_app.py", "Power Automate or a Logic App has to ask your papers", "Copilot Studio asks them already", ran="it’s checked for form, and never ran in Azure"),
    tool("Strands and AgentCore", r"strands (?:agents?|sdk)|(?-i:Strands)|agent ?core(?! gateway)|(?:amazon |aws )?bedrock", "flows/strands_flow.py", "Your systems are on AWS, and one agent works for many customers", "A fixed rule or a single call does it. That is cheaper and never guesses", ran="it’s checked for form, and never ran on AWS. Its tools and its steps ran against stand-ins"),
    tool("Lambda, DynamoDB and Step Functions", r"aws lambda|(?-i:Lambda)|event ?bridge|step functions?|dynamo ?db|api gateway|agent ?core gateway|serverless", "aws/app.py", "Work comes in bursts, on AWS, and nobody should look after a server", "It runs all day. Then one server is cheaper", ran="the tools and the steps ran against stand-ins, not on AWS"),
    tool("Athena and Glue", r"(?:aws|amazon) (?:athena|glue)|glue ?(?:/|and|&) ?athena|athena (?:sql|quer\w+)", "pipelines/athena.py", "Your files lie in S3 already", "Your records fit in one database", "rows", ran="it ran against a stand-in, not on AWS"),
    tool("OpenTelemetry and CloudWatch", r"open ?telemetry|otel|cloud ?watch|new relic|datadog|(?:agent|llm|production) observability", "trace.py", "You want to see what each step takes and costs", "Never leave this out for an agent that people rely on", ran="the lines for CloudWatch were checked here. OpenTelemetry itself wasn’t installed"),
    tool("A release gate", r"(?:release|ci|(?:eval|evaluation)|regression|quality) gates?|(?:eval|evaluation) harness\w*|llm[- ]as[- ](?:a[- ])?judge", "gate.py", "You change a prompt or a model that people rely on", "Nobody uses it yet. Collect twenty cases first"),
    tool("An agent loop", r"agent loops?|(?:claude|openai) agents? sdk|agentic workflows?|(?:autonomous|tool[- ]using) agents?|sub-?agents?|agent registr\w+|agent orchestration", "agent.py", "The next step depends on what the last one found", "You know the steps. Write them as code, and let a model do only the one that needs judgment"),
    tool("Scoring an agent’s path", r"trajector\w+|(?:agent(?:’s|'s)?|its) path|task success|tool selection", "trajectory.py", "An agent uses more than one tool", "It gives one answer. Then compare the answer"),
    tool("Terraform", r"terraform|cloud ?formation|infrastructure as code|(?:amazon |aws )?(?:ecs|fargate)", "aws/main.tf", "Somebody who doesn’t write your code has to read it, or there is more than one cloud", "You try something out for a day", ran="no Terraform is installed here, so it was only read and never planned"),
    tool("CDK", r"(?:aws )?cdk", "aws/app.py", "All of it is on AWS, and those who write the code also set it up", "Others have to read it. They read Terraform more easily", ran="its form was checked, and it never ran on AWS"),
    tool("CodeBuild and CodePipeline", r"code ?(?:build|pipeline)", "aws/buildspec.yml", "Your code goes to AWS anyway", "GitHub builds it already", ran="it’s checked for form, and never ran on AWS"),
    tool("OpenShift", r"(?:red ?hat )?open ?shift", "openshift.yaml", "Your company runs OpenShift already", "It doesn’t. Plain Kubernetes needs less", ran="its form was checked, and it never ran on OpenShift"),
    tool("GitLab and Jenkins", r"git ?lab|jenkins", ".gitlab-ci.yml", "Your code lives in GitLab, or your builds run in Jenkins", "It lives on GitHub. The file for that is here too", ran="its form was checked, and it never ran there"),
    tool("Putting devices into service", r"\biot\b|(?:device|fleet) (?:provisioning|management|lifecycle)|provision\w* devices", "devices.py", "Many devices go through the same steps, and some get stuck", "You have ten. A list does it"),
    tool("A2A", r"a2a|agent[- ]to[- ]agent|agent (?:cards?|discovery)", "a2a.py", "An agent that somebody else runs should give yours work, or take some", "Both are yours. Then one is simply a tool of the other", ran="it ran against its own client here, and never with another company’s agent"),
    tool("Agreed metrics", r"semantic (?:layers?|models?|views?)|metrics? (?:definitions?|layers?|stores?)|(?-i:SKOS|RDF|OWL)|linkml|cortex analyst", "metrics.py", "Two reports show two numbers for the same thing, or an agent answers with figures", "One person works out one report"),
    tool("A guarded analysis", r"guarded analys\w+|invalid comparisons?|pseudo-?replicat\w+|scanpy|bioconductor|bioinformatic\w*", "analysis.py", "An agent compares groups for people who will act on it", "It only counts and adds up"),
    tool("A skill for Claude", r"(?:claude|agent) skills?|skill\.md|skills? for claude", "skills/ask-our-papers/SKILL.md", "People ask the same kind of question in Claude again and again", "They ask in Mellobell", ran="its form was checked, and it never ran in Claude"),
    tool("A knowledge graph", r"knowledge graphs?|graph ?rag|graph[- ](?:backed|database|data)|neo4j", "links.py", "An answer takes several steps, such as which customers hang on one transformer", "It stands in one paper. Then a search finds it"),
    tool("Scoring fields and SQL", r"text[- ]to[- ]sql|structured (?:data )?extraction|extracted fields", "fields.py", "A model fills in forms or writes SQL", "It writes free text. Then evaluate.py does it"),
    tool("A review screen", r"review (?:interfaces?|screens?|queues?)|approval (?:screens?|queues?)", "web/review.html", "A person says yes to what an agent wants to change", "It only reads", ran="the page ran in a browser against a stand-in"),
    tool("TypeScript", r"typescript|node\.?js", "clients/ask.ts", "Your other programs are in TypeScript or JavaScript", "They aren’t. Then stay with Python"),
    tool("A fairness check", r"(?:model|ai|agent|answers?) for bias|bias (?:detection|tests?|testing|audits?|checks?)|fairness (?:checks?|tests?|audits?)|(?:is|are) (?:our|the|this|my) (?:model|ai|agent|assistant)s? (?:fair|biased)|explainab\w+|shap\b", "fair.py", "It decides about people, or about their money or care", "It decides nothing about anybody"),
    tool("Model routing", r"model rout\w+|rout\w+ (?:between|across) models|(?:per[- ]agent|agent) (?:costs?|budgets?)|cost per agent", "router.py", "A small model does most of it, and only the hard cases need a large one", "One model on your own computer does all of it"),
    tool("Java", r"(?-i:Java)(?! ?[Ss]cript)|spring ?boot", "clients/Ask.java", "Your other services are in Java", "Nothing else is. Then stay with Python", ran="it’s checked by eye alone, since no Java is installed here"),
    tool("SOAP", r"(?-i:SOAP)\b|wsdl", "connect.py", "The other system is old and speaks nothing else", "It has a newer door as well", ran="it ran against a stand-in"),
    tool("OAuth", r"oauth ?2?(?:\.0)?|client credentials|single sign-?on", "connect.py", "A program signs in to another system", "A person signs in. Then let the browser do it"),
    tool("Go", r"golang|(?-i:Go)(?= (?:services?|clients?|code|backend|programs?))|(?-i:Go)(?=,| and gRPC| or )", "clients/main.go", "Thousands wait at the same time, or a program has to start at once", "Your team writes Python, and it’s quick enough"),
    tool("gRPC", r"grpc|protobufs?|protocol buffers", "service.proto", "Your own services talk to each other a lot", "A browser or somebody else asks. HTTP with JSON is easier"),
    tool("COBOL and mainframes", r"cobol|main ?frames?|copybooks?|jcl|cics|ebcdic|comp-3|db2", "mainframe.py", "You need the old system’s data, or want to know what a program does before it’s replaced", "It runs, and nobody needs anything new from it", ran="its tests ran on records made for them, not on a real mainframe’s"),
    tool("Databricks", r"data ?bricks|ml ?flow|lake ?base|unity catalog", "databricks.yml", "The data no longer fits on one computer, or many teams share the same tables", "It fits. Its clusters cost money while they wait", "rows"),
    tool("Snowflake", r"snow ?flake(?: cortex)?|cortex agents?", "pipelines/warehouse.py", "Your company keeps its data there already", "Your records fit on one computer", "rows"),
    tool("Google Cloud", r"big ?query|cloud run|pub ?/? ?sub|google cloud|gcp|vertex(?: ai)?", "pipelines/google_cloud.py", "Your company is there already, or nobody should look after a server", "One computer in the house carries it"),
    tool("Metaflow", r"meta ?flow", "pipelines/nightly_metaflow.py", "The steps of a data scientist should go on where they stopped", "Airflow runs in the house already"),
    tool("A chat page", r"java ?script|react|chat (?:page|widget|window)|front ?end", "web/index.html", "People outside Mellobell should ask your papers", "They have Mellobell", ran="it’s plain JavaScript, checked for form"),
    tool("Coding assistants", r"github co-?pilot|(?<!microsoft )(?<!365 )co-?pilot(?! studio)|claude code|cursor (?:ai|ide|editor)|coding (?:assistants?|agents?)|spec[- ]driven", "AGENTS.md", "A task is small, clear, and has a test", "Nobody would read what it wrote", ran="seven rules, with nothing to run"),
)
RAN = {"metrics.py", "analysis.py", "links.py", "fields.py", "clients/ask.ts", "devices.py", "agent.py", "trajectory.py", "trace.py", "router.py", "fair.py", "gate.py", "src/service", "training/lora.py", "embed.py", "shapes.py", "training/table.py", "pipelines/clean_pandas.py", "pipelines/features.py", "tests", "flags.py", "model.py", "connect.py", "background.py"}  # Their tests have run with the real libraries.
CODE = re.compile(r"(?i)\b(?:give|write|build|make|create|show|set up|generate|export|hand|get|send|need|want)\b.{0,60}\b(?:code|project|service|repo\w*|api|scaffold\w*|boilerplate|starter|pipeline)\b.{0,40}|\b(?:code|starter project|python project) (?:for|of|to)\b")
ASKS = re.compile(r"(?i)\?|\b(?:do|should|can|could|would|will|when|which|what|how|why|is|are|need|use|using|know|support\w*|work with|write|build|make|give|create|show|set up|compare|vs|versus|or)\b")


STEEP = {"Copilot Studio": 0, "pandas": 0, "MCP": 0, "SQL": 0, "Flask": 0, "Docker": 0, "Python": 0, "Kubernetes": 3, "Terraform": 1, "CDK": 1.2, "An agent loop": 0.5, "Spark": 3, "Strands and AgentCore": 2, "Ray": 2, "Weaviate": 2, "Databricks": 3, "Snowflake": 2, "LangGraph": 2, "CrewAI": 2}  # What it takes to look after.
ALSO = ("Ray", "Go", "Transformers", "SOAP", "Java")  # Beside other tools these are tools too. Alone, Ray may be a colleague, and transformers a delivery.


def named(text):
    find = lambda t, words: re.search(rf"(?i)(?<![\w-])(?:{words})(?!\w)", text)  # noqa: E731
    own = lambda t: f"(?-i:{re.escape(t['name'])})"  # noqa: E731
    found = [(m.start(), t) for t in TOOLS if (m := find(t, t["words"] if t["name"] in ALSO else f"{t['words']}|{own(t)}"))]
    found += [(m.start(), t) for t in TOOLS if found and t["name"] in ALSO and t not in [f for _, f in found] and (m := find(t, own(t)))]
    return [t for _, t in sorted(found, key=lambda f: f[0])]


SRC, ALWAYS = SOURCE / "src/service", ("pyproject.toml", "README.md", "AGENTS.md", "src/service/__init__.py")
BESIDE = {
    "skills/ask-our-papers/SKILL.md": ("src/service/mcp_server.py",), "src/service/metrics.py": ("src/service/fields.py",),
    "web/review.html": ("src/service/api.py", "src/service/tools.py"), "clients/ask.ts": ("src/service/api.py",), "src/service/links.py": ("src/service/rag.py",),
    "openshift.yaml": ("kustomization.yaml", "kubernetes.yaml"), ".gitlab-ci.yml": ("Jenkinsfile", "Dockerfile", "src/service/evaluate.py"),
    "src/service/flows/langgraph_agent.py": ("src/service/flows/langgraph_flow.py", "src/service/trajectory.py"),
    "src/service/agent.py": ("src/service/trajectory.py", "src/service/tools.py"), "src/service/trajectory.py": ("src/service/gate.py",), "aws/main.tf": ("aws/buildspec.yml", "Dockerfile", "src/service/api.py", "src/service/trace.py"), "aws/buildspec.yml": ("src/service/gate.py", "Dockerfile"),
    "clients/main.go": ("src/service/api.py",), "service.proto": ("src/service/shapes.py",),  # What a file is of no use without, where no import says so.
    "src/service/api.py": ("web/index.html", "SECURITY.md", "RUNBOOK.md"), "web/index.html": ("src/service/api.py",), "Dockerfile": (".dockerignore", "src/service/api.py", "offline.sh"), "kubernetes.yaml": ("Dockerfile",), "cloudrun.yaml": ("Dockerfile",),
    "src/service/aws/gateway_tools.py": ("aws/app.py", "src/service/aws/yours.py"), "aws/app.py": ("aws/approval.asl.json", "src/service/aws/gateway_tools.py", "src/service/aws/yours.py"), "src/service/flows/strands_flow.py": ("aws/app.py", "src/service/trace.py"),
    "microsoft/connector.yaml": ("src/service/mcp_server.py", "microsoft/RELEASE.md"), "src/service/foundry.py": ("src/service/evaluate.py", "src/service/gate.py", "microsoft/RELEASE.md"), "microsoft/function_app.py": ("src/service/rag.py",), "clients/Ask.java": ("src/service/api.py",),
    ".github/workflows/service.yml": ("src/service/gate.py", "Dockerfile", "src/service/evaluate.py"), "databricks.yml": ("src/service/pipelines/clean_spark.py",), "src/service/pipelines/google_cloud.py": ("cloudrun.yaml",), "src/service/rag.py": ("src/service/evaluate.py",),
}


def uses(file):
    """The files of the project that this one takes something from."""
    out = set()
    for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))) if file.suffix == ".py" else ():
        if not isinstance(node, ast.ImportFrom):
            continue
        parts = (node.module or "").split(".") if node.module else []
        if node.level:
            base = file.parents[node.level - 1]
        elif parts[0] == "service":
            base, parts = SRC, parts[1:]
        else:
            base = file.parent  # A test's own helper.
        place = base.joinpath(*parts)
        out |= {p for p in ([place.with_suffix(".py")] if parts and place.with_suffix(".py").is_file() else [place / f"{a.name}.py" for a in node.names]) if p.is_file()}
    return {str(p.relative_to(SOURCE)) for p in out}


def needed(text=""):
    """Only the files that this takes: what was named, what that uses, and the tests of both. Less code is less to look after."""
    if not SOURCE.is_dir():
        return []  # The page that tries Mellobell in a browser carries no project.
    first = {t["file"] for t in named(str(text or ""))} - {"src/service", "tests"} or {"api.py", "Dockerfile"}
    out = {f if (SOURCE / f).is_file() else f"src/service/{f}" for f in first} | set(ALWAYS)
    tests = {str(p.relative_to(SOURCE)): uses(p) for p in (SOURCE / "tests").glob("test_*.py")}
    while True:
        more = {u for f in out for u in (*uses(SOURCE / f), *BESIDE.get(f, ()))}
        more |= {f"{Path(f).parent}/__init__.py" for f in out if f.startswith("src/service/")}
        here = {Path(f).stem for f in out | more if f.startswith("src/")}
        more |= {t for t, u in tests.items() if Path(t).stem[5:] in here or {x for x in u if x.startswith("src/")} <= out}
        if more <= out:
            return sorted(out)
        out |= more


LIBRARIES = {"faiss-cpu": "faiss", "weaviate-client": "weaviate", "scikit-learn": "sklearn", "apache-airflow": "airflow", "google-cloud-bigquery": "google", "google-cloud-pubsub": "google", "snowflake-connector-python": "snowflake", "strands-agents": "strands", "bedrock-agentcore": "bedrock_agentcore", "aws-cdk-lib": "aws_cdk", "opentelemetry-sdk": "opentelemetry", "azure-ai-projects": "azure", "azure-identity": "azure", "azure-functions": "azure", "uvicorn": "fastapi", "httpx": "fastapi", "llama-index-llms-openai-like": "llama_index", "llama-index-embeddings-huggingface": "llama_index", "llama-index-core": "llama_index"}


def fitted(name, text, files):
    """The page that explains the project, or its list of libraries, without a word about what isn't in it."""
    if name == "README.md":
        there = lambda f: any(g == f or g == f"src/service/{f}" or g.startswith(f"src/service/{f}") and f.endswith("/") for g in files)  # noqa: E731
        module = lambda line: all(there(m.replace(".", "/") + ".py") for m in re.findall(r"service\.([a-z_.]+[a-z_])", line))  # noqa: E731
        rows = [line for line in text.splitlines() if (not (m := re.match(r"\| `([^`]+)`", line)) or there(m[1])) and (line.startswith("|") or module(line))]
        return "\n".join(rows) + "\n"
    if name == "pyproject.toml":
        code = "\n".join((SOURCE / f).read_text(encoding="utf-8") for f in files if f.endswith(".py"))
        has = lambda lib: re.search(rf"(?m)^\s*(?:from|import) {LIBRARIES.get(lib, lib.replace('-', '_'))}\b", code)  # noqa: E731
        out = []
        for part in re.split(r"\n(?=\[)", text.rstrip("\n").replace("# Take only the groups that you use: poetry install --with embed,faiss\n", "")):
            if ".dependencies]" in part:
                head, *libs = part.splitlines()
                libs = [x for x in libs if x.strip() and ((lib := x.split(" =")[0]) in ("python", "pytest", "mypy") or has(lib))]
                if not libs:
                    if out[-1].rstrip().endswith("optional = true"):
                        out.pop()
                    continue
                part = "\n".join([head, *libs, ""])
            out.append(part)
        return "\n".join(out) + "\n"
    return text


def wanted(text):
    text = str(text)
    return len(text) < 1500 and bool(named(text) and ASKS.search(text) or re.search(r"(?i)\b(?:python|ai|rag|starter|developer|engineer\w*) (?:project|service|repo\w*|code)\b", text) and CODE.search(text))


def sizes(desk):
    """How much there is here that a tool would have to carry."""
    from apps import business
    words = sum(len(r[2].split()) for r in aiwork.pages(desk)[0])
    orders = len(business.run(desk.file, "orders", {})) if desk.ready() else 0
    return {"passages": -(-words // aiwork.SIZE), "rows": orders}


def fits(t, has):
    """What the company's own size says to a tool, or None where size doesn't decide."""
    if t["size"] == "passages":
        n = has["passages"]
        return (f"Not yet. Your papers make about {count(n, 'passage')}, and an exact search reads up to {PASSAGES:,} in a moment." if n else "Not yet. There are no papers here to search.") if n < PASSAGES else f"Yes. Your papers make about {n:,} passages."
    if t["size"] == "rows":
        n = has["rows"]
        return (f"Not yet. You have {count(n, 'order')}, and one computer reads millions." if n else "Not yet. There are no records here to work on.") if n < ROWS else f"Yes. You have {n:,} orders."
    return None


def spoken(t):
    """Its name within a sentence. Only a real name keeps its capital."""
    return t["name"][0].lower() + t["name"][1:] if t["name"].split()[0] in ("A", "An", "Feature", "Background", "Coding", "Training", "Model", "Scoring", "Putting") else t["name"]


def ran(t):
    return t["ran"] or ("its tests ran with the real library" if t["file"] in RAN else "checked for form, not run yet")


def answer(desk, text):
    text = str(text)
    if not wanted(text):
        return None
    found, has = named(text), sizes(desk)
    here = SOURCE.is_dir()
    base = {"id": "stack", "drawer": None, "asks": [], **({"project": "Put the project in a folder"} if here else {})}
    if len(found) == 2 and not CODE.search(text) and re.search(r"(?i)\b(?:or|vs\.?|versus|better than|rather than)\b", text):  # One of two is a decision, and both are none.
        a, b = sorted(found, key=lambda t: STEEP.get(t["name"], 1))  # The smaller step comes first.
        if (large := fits(b, has)) and large.startswith("Not yet"):
            return {**base, "say": f"Take {spoken(a)}.", "more": large, "rows": [["Take the other one when", b["when"]]], "how": "The size comes from your own records and papers, just now."}
        return {**base, "say": f"Take {spoken(a)} when {a['when'][0].lower() + a['when'][1:]}.", "more": f"Take {spoken(b)} when {b['when'][0].lower() + b['when'][1:]}. If you can’t say which, begin with {spoken(a)}, for it’s the smaller step.",
                "rows": [["Its code", f"{t['name']}: {t['file']}"] for t in found], "how": "Neither of them ran here with the real thing, so try yours on ten cases first." if all(t["ran"] for t in found) else "What decides is your case, and not which one is newer."}
    if len(found) != 1 or CODE.search(text):
        shown = found or [t for t in TOOLS if t["file"] in ("src/service", "api.py", "embed.py", "tests", "Dockerfile")]
        first, done = fits(shown[0], has) if len(shown) == 1 else None, sum(t["file"] in RAN and not t["ran"] for t in shown)
        needless = [spoken(t) for t in shown if (f := fits(t, has)) and f.startswith("Not yet")]
        more = f"You get {len(needed(text))} files, and nothing that this doesn’t need. Your own papers come with it where they are used." + (f" At your size you don’t need {' or '.join([', '.join(needless[:-1]), needless[-1]] if len(needless) > 1 else needless)} yet." if needless and not first else "")
        if not here:
            return {**base, "say": "The code comes with Mellobell on your own computer.", "more": first, "rows": [[t["name"], t["file"]] for t in shown], "how": "This page carries no files, so there is nothing to take from here."}
        return {**base, "say": "The code is ready to take." if CODE.search(text) or not found else f"All {len(shown)} are in it, each where it belongs.", "more": " ".join(filter(None, (first, more))),
                "rows": [[t["name"], t["file"]] for t in shown], "how": f"{done or 'None'} of these {len(shown)} {'has' if done == 1 else 'have'} run here with the real library. {'All' if not done else 'The others'} are checked for form only, so run their tests before you rely on them." if done < len(shown) else "All of these have run here with the real library."}
    t = found[0]
    size = fits(t, has)
    return {**base, "say": size.split(". ")[0] + "." if size else f"Take {spoken(t)} when " + t["when"][0].lower() + t["when"][1:] + "." if not t["when"].startswith("Always") else t["when"].split(". ")[0] + ".",
            "more": size.split(". ", 1)[1] if size else f"Leave it when {t['unless'][0].lower()}{t['unless'][1:]}." if t["name"] != "CI/CD" else "", "rows": [["Take it when", t["when"]], ["Leave it when", t["unless"]], ["Its code", f"{t['file']}, {ran(t)}"]],
            "how": "The size comes from your own records and papers, just now." if size else "The code works on your own papers once you take it."}


def needed_all():
    return sorted(str(p.relative_to(SOURCE)) for p in SOURCE.rglob("*") if p.is_file() and "__pycache__" not in p.parts)


def write(desk, folder, text=""):
    """What `text` takes of the project, in a folder, with what is the company's own. What a person changed there stays."""
    place, kept = Path(folder) / "ai-service", []
    files = needed(text)
    for name in files:
        source, there = SOURCE / name, place / name
        if name in ("README.md", "pyproject.toml"):  # These two speak of all the files that lie there now, also from the time before.
            lie = [f for f in needed_all() if f in files or (place / f).exists()]
            fresh = fitted(name, source.read_text(encoding="utf-8"), lie).encode()
            told = [fitted(name, source.read_text(encoding="utf-8"), [f for f in needed_all() if (place / f).exists()]).encode()]
        else:
            fresh, told = source.read_bytes(), []
        if there.exists() and there.read_bytes() not in (fresh, *told):
            kept.append(name)
            continue
        there.parent.mkdir(parents=True, exist_ok=True)
        there.write_bytes(fresh)
        shutil.copymode(source, there)
    if "src/service/chunks.py" not in files:
        return {"folder": str(place), "kept": kept, "files": len(files), "papers": 0, "cases": 0}
    rows, names = aiwork.pages(desk)
    cases = [{"question": q, "answer": str(a), "source": s, "kind": kind} for kind, held in (("records", aiwork.from_records(desk)), ("papers", aiwork.from_papers(desk))) for q, a, s in held]
    own = place / "company"
    own.mkdir(exist_ok=True)
    own.chmod(0o700)
    for name, lines in (("papers.jsonl", [{"paper": names[d], "page": p, "text": t} for d, p, t in rows]), ("cases.jsonl", cases)):
        (own / name).write_text("".join(json.dumps(line, ensure_ascii=False) + "\n" for line in lines), encoding="utf-8")
    return {"folder": str(place), "kept": kept, "files": len(files), "papers": len(names), "cases": len(cases)}
