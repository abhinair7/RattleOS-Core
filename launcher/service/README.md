# A small AI service

Mellobell put this folder together, with only the files that your request needs. What is yours lies in `company/`, where there is such a folder: your papers, and questions whose right answers are known. **That is data of your company, so keep it on this computer until you decided where it may go.**

```
pip install poetry && poetry install                                                # what it needs. Larger libraries are in groups: poetry install --with NAME
poetry run pytest                                                                   # its own tests
PYTHONPATH=src poetry run python -m service.evaluate company/cases.jsonl company/papers.jsonl     # how good the search is on your papers
TOKEN=choose-one PERSON_TOKEN=choose-another PYTHONPATH=src poetry run uvicorn service.api:app    # the service, and a page to ask it, on this computer
PYTHONPATH=src poetry run python -m service.load http://127.0.0.1:11434/v1 MODEL 16   # how fast a model answers when 16 ask at once
```

| File | What it is for |
|---|---|
| `chunks.py` | Papers become passages that keep their page |
| `embed.py` | Passages become numbers, by their words or with PyTorch and Transformers |
| `stores.py` | Finds the nearest passages: exact, or with FAISS or Weaviate. Chroma is left out on purpose: on December 30, 2026 its server had two critical holes without a repaired version |
| `rag.py` | Answers from what was found, and names the page |
| `model.py` | One way to ask any model: on this computer, from Claude, or from others. `MODEL` and `MODEL_ADDRESS` choose it |
| `guard.py` | Takes out personal data before a model outside sees it, and checks what comes back |
| `misuse.py` | Notices who uses the chat as a free AI, before the model is asked |
| `evaluate.py` | How good it is, and whose fault a wrong answer was |
| `synthetic.py` | More questions for the test set, written by a model and checked |
| `tools.py` | What it may do by itself, and what waits for a person |
| `watch.py` | Whether it still behaves as it did |
| `flags.py` | Something new for a few people first |
| `api.py` | The same for programs, with FastAPI |
| `web/index.html` | A page to ask it, in plain JavaScript |
| `other_frameworks.py` | The same inside a Flask or Django program |
| `mcp_server.py` | The same for any AI that speaks MCP |
| `connect.py` | Other systems over REST, GraphQL or SOAP, also those that nobody documented |
| `work_tools.py` | Tickets, pages and files from Jira, Confluence and SharePoint, and what is at risk before a launch |
| `mainframe.py` | Records and programs from a mainframe, by their COBOL description |
| `browse.py` | An agent with a browser, that may visit only the sites you name and presses nothing without a yes |
| `clients/main.go` | Many questions at once, from a program in Go |
| `service.proto` | The same question and answer over gRPC |
| `foundry.py` | An agent in Microsoft Foundry, in versions that one can go back to |
| `microsoft/connector.yaml` | Your papers as a tool in Copilot Studio |
| `microsoft/function_app.py` | The same answer for Power Automate and Logic Apps, as an Azure Function |
| `microsoft/RELEASE.md` | What has to be true before an agent goes out, and after |
| `flows/strands_flow.py` | An agent in Strands on AgentCore Runtime |
| `aws/gateway_tools.py` | Its tools behind AgentCore Gateway, each customer strictly by itself |
| `aws/yours.py` | Where your own payment and your own records come in |
| `aws/approval.asl.json` | Asking a person, paying once, and taking it back, as steps in AWS |
| `aws/app.py` | The table, the functions, the steps and the alarm, with CDK |
| `agent.py` | An agent in plain code that waits for a yes, goes on after a crash and can take back what it did |
| `flows/langgraph_agent.py` | The same agent in LangGraph, with its state in a checkpoint, helpers and memory |
| `devices.py` | Many devices through the same steps, a few first, and none twice |
| `openshift.yaml`, `kustomization.yaml` | What OpenShift needs besides `kubernetes.yaml` |
| `.gitlab-ci.yml`, `Jenkinsfile` | The checks for GitLab and for Jenkins |
| `trajectory.py` | How well it worked: the right tools, in order, without detours |
| `aws/main.tf` | The service in ECS with its rights, its alarm and a limit for costs, with Terraform |
| `aws/buildspec.yml` | Test, gate and image for CodeBuild and CodePipeline |
| `links.py` | What belongs to what, over several steps, each with its source |
| `fields.py` | Scores for extracted fields and for SQL that a model wrote |
| `web/review.html` | What waits for a person, with a yes and a no |
| `clients/ask.ts` | A question to the service, from TypeScript |
| `metrics.py` | One agreed meaning for each number, also as SKOS |
| `analysis.py` | Compares two groups, and refuses where the numbers can’t carry it |
| `a2a.py` | Jobs from and to agents that somebody else runs, over A2A 1.0 |
| `skills/ask-our-papers/SKILL.md` | A skill, so that an assistant such as Claude asks your papers by itself |
| `fair.py` | Whether each group is treated alike, and what a decision hung on |
| `gate.py` | Stops a version that got worse, dearer or slower |
| `router.py` | The cheapest model that does as well, and what each agent may cost a day |
| `trace.py` | Time, tokens and cost of each step, for OpenTelemetry and CloudWatch |
| `door.py` | A key before a service without a sign-in |
| `clients/Ask.java` | A question to the service, from a program in Java |
| `pipelines/athena.py` | A question to files in S3, with Athena |
| `background.py` | Work that nobody should wait for |
| `load.py` | How fast a model answers when many ask at once |
| `flows/langgraph_flow.py` | The same steps in LangGraph |
| `flows/langchain_flow.py` | The same steps in LangChain |
| `flows/llamaindex_flow.py` | The same steps in LlamaIndex |
| `flows/crewai_flow.py` | The same steps in CrewAI |
| `training/lora.py` | Fine-tuning with LoRA, on one card or several |
| `training/table.py` | Predicting a column of a table with scikit-learn |
| `pipelines/clean_pandas.py` | A file that is cleaned and still adds up |
| `pipelines/clean_spark.py` | The same with Spark |
| `pipelines/read_fast.py` | Large files read quickly with msgspec |
| `pipelines/embed_ray.py` | Many papers on many cores with Ray |
| `pipelines/features.py` | Values for training that never know the future |
| `pipelines/nightly_airflow.py` | Each night by itself, with Airflow |
| `pipelines/nightly_metaflow.py` | Each night by itself, with Metaflow |
| `pipelines/warehouse.py` | Rows out of Snowflake |
| `pipelines/google_cloud.py` | Questions to BigQuery, and news over Pub/Sub |
| `databricks.yml` | The Spark job on Databricks |
| `Dockerfile` | A container that runs anywhere |
| `kubernetes.yaml` | The container in a cluster |
| `cloudrun.yaml` | The container on Google Cloud Run |
| `offline.sh` | The container for a place without internet |
| `SECURITY.md` | Answers for the security review |
| `RUNBOOK.md` | What to do when it breaks |
| `AGENTS.md` | Seven rules for whoever changes the code, person or assistant |

Start with plain code. Take a framework, a cluster or a larger model only when a number or a real wait asks for it.
