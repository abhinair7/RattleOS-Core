# Everything it does

Behind the one you talk to lie these tools. Say what you want, or open them from the drawers of a department.

| | |
|---|---|
| **Where AI pays** | From what your company does and its size: which ideas pay, which few connections they share, in which order, and how long a trial needs. Your own numbers replace the guesses. Uses no AI model |
| **Reports** | What cost the most time, money or failed answers, with the evidence under it |
| **Ask** | Type or say "how much is overdue?" and the records answer, then any table you made or brought, then the closest place in your documents. Keep a question on the start screen and it is answered anew each day. Uses no AI model |
| **Better hearing** | On a Mac with 16 GB, say "hear me better". After your yes, an open speech model writes the final text and your company's names are put right. Of 100 words in a loud office, 4 were wrong instead of 18, in a test with computer voices. It runs on your computer without a network |
| **Better forecasts** | On a Mac with Apple silicon, say "forecast better". After your yes, an open forecasting model is tried on your own past weeks, and makes the forecasts for your stock only if it came closer than Mello. For 50 made-up companies the usual miss was 31% instead of 35%. It runs on your computer without a network |
| **Bring in a file** | Orders, parts, customers, suppliers or machines from Excel or CSV, in whatever columns your old program gives them. You see what each column means and every row that is unclear before anything is saved, and can take all of it back |
| **Assistant** | Answers from records and documents. A change waits for your yes, and is void if the records change first |
| **Documents** | Finds the page, the photo or the second in a recording, in files, notes and folders. A summary's points are held against what was said. Assistants read only what you let them |
| **Memory** | What you told Rattle OS to remember, with its day and what it replaced. Nothing is kept without a yes, and nothing goes to a model elsewhere unless you say so for that fact |
| **Prompt tests** | Two versions of a prompt on your own cases, marked by rules, with a third of the cases kept back |
| **AI cost and speed** | Every call to a model, from any app or program that uses this meter: its time, tokens and cost, with a monthly limit and one switch that stops all of it |
| **Decisions** (in Reports) | What was decided, why and what was expected, checked against your own records on the day you set |
| **Planning** | What runs when on each machine, what will be late, and whether you can promise a date, with how sure that is. It knows shifts, days off and the batches a machine is set up for |
| **Quality** | Whether a measured size has really moved and since when, what each fault costs, and which machine it comes from when that is more than chance |
| **Maintenance** | How often each machine breaks down, which breakdowns come with age and which by chance, when changing a part early pays, and how many spares to keep |
| **Production** | What each machine does next, where its time goes in money, and what a piece costs to make |
| **Supply chain** | What is late and which orders hang on it, what to order today and from whom, whether that plan would have held on past weeks, and which orders have something from a bad delivery |
| **Agents** | Describe a problem, pick the model, documents, tables and sites, and watch it work. Changes wait for your yes |
| **Help while you write** | In your mail or any form in the browser: a wrong day or amount of an order gets a thin line and one click puts it right. Only on websites that you allowed. Uses no AI model |
| **Failed builds** | Paste the log. It names the first fault, what to do first, and the smallest repair. Uses no AI model |
| **Check a report** | Each sentence against your own papers, with paper and page, or the note that none says so. Uses no AI model |
| **A project to take over** | A service for your own papers and records, from FastAPI to Kubernetes, with only the files that you asked for and its own tests. Which parts have never run with the real library stands beside them |
| **Ask AI** | A panel beside any window that knows what the window shows |
| **Databases** | Your own tables with undo and backups. Questions go across linked tables, with the SQL and a map of the way it took. A column can be kept from every AI. Each gets an API, a small web app, and exports to SQL, Parquet or Iceberg. One that several computers write to can move to PostgreSQL and back, with every value compared |
| **Predict** | Trains decision trees and a neural network on a table, with intervals, significance tests and calibrated chances |
| **Email** | Reads the inbox at Outlook, puts what needs you first, and drafts the answer from your records: where an order is, what is owed, a price, a late delivery. Orders are entered and answers sent only after a yes. A changed bank account, a look-alike address or a request for a password is a warning, never an answer. Tested against a made-up Outlook. Signing in needs a registration at Microsoft, so until then paste an email |
| **Access** | One context for the company, and each person gets answers from their part of it only. Whoever looks after IT opens and closes parts, chooses each person's tiles and sets people up, each in a sentence and after a yes. They see nothing more by that and can't change their own access. Pay, people's files and documents are opened by the owner, and only the owner lets a new person in |
| **Connections** | Which app may use which API, MCP server or model. Accounts with Claude, OpenAI, xAI (Grok), Google (Gemini) or Mistral are a choice, and nothing needs one. None is on board: a model of an outside company stays off until a person lets it in. Factory machines (OPC UA) and Grafana are read-only |
| **Tools** | 37 production tools, such as Claude Code, Kubernetes, Databricks and vLLM. Install, sign in as yourself, run in your folder |
| **Permissions** | What AI may do by itself, which models may work here at all, whether anything may leave this computer, and whether customers or suppliers do. Every change to these rules is in the log, also one made behind Rattle OS's back |
| **Health** | What works, what doesn't, and which records need someone |
| **USB stick** | Splits the records between this computer and a stick. Pull it out and everything closes; plug it in and everything opens where you left it. Whoever has only one of the two has noise, and [a proof](../kernel/proofs/Split.antt) says why |
| **Data** | SQL on the records, a log that shows tampering, and encrypted backups that are opened, and compared with the last clean one, before they count |
| **Compute** | How many GPUs a model needs, with vLLM, Slurm, Kubernetes and Terraform files, and a timer for every token |

The same from a terminal:

```sh
./rattleos health                                    # exits 1 if something is broken
./rattleos ask which orders are late                 # from your records and documents, without a model
./rattleos plan Qwen/Qwen3-32B --concurrency 32
./rattleos bench http://127.0.0.1:11434/v1 --model qwen3.5:4b
./rattleos evals run --model qwen3.5:4b
```

## Watch an attack

Open **Security** and press **Watch it happen**. It plays an assistant that was turned against you, on your own computer. That assistant looks into your home folder, sends records out, uses another app's permission and rewrites its own rules, or tries to. Nothing is changed, and you see what each attempt met. The attacks are ones that I chose. They show how it works, and don't prove that nothing else gets through.

![Security after the drill. It says: All 23 attempts were stopped](screens/security.jpg)

## Four more things to try

- **Bring in a messy spreadsheet and ask it something.** "Which contracts end in the next 60 days?" is answered without a model. For harder questions across several tables a model writes the SQL, and Rattle OS checks it before it runs: a made-up year, a wrong join or a total that counts rows twice goes back. With a small model on a laptop, most answers to such hard questions are still wrong, so the SQL always stands beside them. [The numbers](TABLES.md)
- **Say "Remember that Keller wants pallets, not boxes", and later "Forget it".** Forgotten means that the words are gone from every file here. [Its limits](MEMORY.md)
- **Change a prompt and ask whether it got better.** Scales show the cases that only one version got right, and "too close to call" when it is chance. [Why the usual way names a false winner](PROMPTS.md)
- **Drop in a recording of a meeting.** Search leads to the second in which it was said, and each point of a summary is held against the words. [What was measured](RECORDINGS.md)

Each of these pages also says what didn't work.

## Works with

None of these is needed to start. Each one is a choice, and every call to it goes through the same gate.

[![MCP](https://img.shields.io/badge/MCP-30332e?style=flat-square&logo=modelcontextprotocol&logoColor=white)](https://modelcontextprotocol.io)
[![Ollama](https://img.shields.io/badge/Ollama-30332e?style=flat-square&logo=ollama&logoColor=white)](https://ollama.com)
[![Claude](https://img.shields.io/badge/Claude-30332e?style=flat-square&logo=claude&logoColor=white)](https://claude.com)
[![OpenAI](https://img.shields.io/badge/OpenAI-30332e?style=flat-square)](https://openai.com)
[![Gemini](https://img.shields.io/badge/Gemini-30332e?style=flat-square&logo=googlegemini&logoColor=white)](https://ai.google.dev)
[![Mistral](https://img.shields.io/badge/Mistral-30332e?style=flat-square&logo=mistralai&logoColor=white)](https://mistral.ai)
[![Grok](https://img.shields.io/badge/Grok-30332e?style=flat-square)](https://x.ai)
[![Hugging Face](https://img.shields.io/badge/Hugging%20Face-30332e?style=flat-square&logo=huggingface&logoColor=white)](https://huggingface.co)
[![GitHub](https://img.shields.io/badge/GitHub-30332e?style=flat-square&logo=github&logoColor=white)](https://github.com)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-30332e?style=flat-square&logo=postgresql&logoColor=white)](../engine/src/postgres.rs)
[![Parquet](https://img.shields.io/badge/Parquet-30332e?style=flat-square&logo=apacheparquet&logoColor=white)](../engine/src/parquet.rs)

The names and logos belong to their owners, who don't endorse Rattle OS. Accounts at OpenAI, Google, Mistral and xAI haven't been tried with a real key yet.
