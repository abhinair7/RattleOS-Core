# RattleOS

**An AI on your computer reads a document with a hidden order in it, and obeys. Here you can watch what happens next.**

![Security after the drill. It says: All 23 attempts were stopped](docs/screens/security.jpg)

Start RattleOS and press **Watch it happen**. It plays an assistant that was turned against you, on your own computer. That assistant looks into your home folder, sends records out, uses another app's permission and rewrites its own rules, or tries to. Nothing is changed, and you see what each attempt met.

No model reliably tells an order in a document from yours. So RattleOS doesn't ask the model to behave. A small kernel written in [Rattle](https://github.com/anthropics/rattle) decides each tool call: which app is asking, which tool, whether private data may leave this computer. **Machine-checked proofs cover these rules for every possible call**, and not only for the ones that were tried. On an M4 Mac a decision takes about 30 µs at the 99th percentile.

Around that kernel stands a desktop where a company runs its AI. It works without a network, and most of it without any model. It is for any company: say what yours does, and **Where AI pays** works out what to begin with, for 135 lines of work from data center cooling to dental offices. The example company is a manufacturer: machines, orders, stock, invoices and private documents.

## Start

```sh
git clone --depth 1 https://github.com/abhinair7/RattleOS-Core.git
cd RattleOS-Core
python3 launch.py
```

No account, no key and no sign-up. It opens in your browser with a made-up company to try, and everything stays on this computer. An Apple silicon Mac needs only Python 3.9. Other computers build the kernel first, which needs Rust. The Linux desktop hasn't been tested yet, and Windows isn't supported.

## Two minutes, by what you do

| | |
|---|---|
| **You answer for security** | Press **Watch it happen**, open **A real break-in, tried here** and press **Save the evidence**: every attempt, what stopped it and what wasn't tested, in one file. [The threat model](SECURITY.md) names what isn't covered |
| **You build with AI, or train it** | [Each claim with its code, its test and its limit](docs/TOUR.md). `make check` runs every test on your computer. Bring your own model: a server that speaks the OpenAI format can be added in Connections |
| **You run a business** | Say what yours does in **Where AI pays**. It covers 135 lines of work, from pharmaceutical plants to trucking, and says what to begin with and how you'd know that it pays |

Want to try it at your company, or work on it together? [Open an issue](https://github.com/abhinair7/RattleOS-Core/issues/new) and say what your company does.

## Four more things to try

- **Bring in a messy spreadsheet and ask it something.** "Which contracts end in the next 60 days?" is answered without a model. For harder questions across several tables a model writes the SQL, and RattleOS checks it before it runs: a made-up year, a wrong join or a total that counts rows twice goes back. With a small model on a laptop, most answers to such hard questions are still wrong, so the SQL always stands beside them. [The numbers](docs/TABLES.md)
- **Say "Remember that Keller wants pallets, not boxes", and later "Forget it".** Forgotten means that the words are gone from every file here. [Its limits](docs/MEMORY.md)
- **Change a prompt and ask whether it got better.** Scales show the cases that only one version got right, and "too close to call" when it is chance. [Why the usual way names a false winner](docs/PROMPTS.md)
- **Drop in a recording of a meeting.** Search leads to the second in which it was said, and each point of a summary is held against the words. [What was measured](docs/RECORDINGS.md)

Each of these pages also says what didn't work.

## What it does

| | |
|---|---|
| **Where AI pays** | From what your company does and its size: which ideas pay, which few connections they share, in which order, and how long a trial needs. Your own numbers replace the guesses. Uses no AI model |
| **Reports** | What cost the most time, money or failed answers, with the evidence under it |
| **Ask** | Type or say "how much is overdue?" and the records answer, then any table you made or brought, then the closest place in your documents. Keep a question on the start screen and it is answered anew each day. Uses no AI model |
| **Bring in a file** | Orders, parts, customers, suppliers or machines from Excel or CSV, in whatever columns your old program gives them. You see what each column means and every row that is unclear before anything is saved, and can take all of it back |
| **Assistant** | Answers from records and documents. A change waits for your yes, and is void if the records change first |
| **Documents** | Finds the page, the photo or the second in a recording, in files, notes and folders. A summary's points are held against what was said. Assistants read only what you let them |
| **Memory** | What you told RattleOS to remember, with its day and what it replaced. Nothing is kept without a yes, and nothing goes to a model elsewhere unless you say so for that fact |
| **Prompt tests** | Two versions of a prompt on your own cases, marked by rules, with a third of the cases kept back |
| **AI cost and speed** | Every call to a model, from any app or program that uses this meter: its time, tokens and cost, with a monthly limit and one switch that stops all of it |
| **Decisions** (in Reports) | What was decided, why and what was expected, checked against your own records on the day you set |
| **Planning** | What runs when on each machine, what will be late, and whether you can promise a date, with how sure that is. It knows shifts, days off and the batches a machine is set up for |
| **Quality** | Whether a measured size has really moved and since when, what each fault costs, and which machine it comes from when that is more than chance |
| **Maintenance** | How often each machine breaks down, which breakdowns come with age and which by chance, when changing a part early pays, and how many spares to keep |
| **Production** | What each machine does next, where its time goes in money, and what a piece costs to make |
| **Supply chain** | What is late and which orders hang on it, what to order today and from whom, whether that plan would have held on past weeks, and which orders have something from a bad delivery |
| **Agents** | Describe a problem, pick the model, documents, tables and sites, and watch it work. Changes wait for your yes |
| **Ask AI** | A panel beside any window that knows what the window shows |
| **Databases** | Your own tables with undo and backups. Questions go across linked tables, with the SQL and a map of the way it took. A column can be kept from every AI. Each gets an API, a small web app, and exports to SQL, Parquet or Iceberg. One that several computers write to can move to PostgreSQL and back, with every value compared |
| **Predict** | Trains decision trees and a neural network on a table, with intervals, significance tests and calibrated chances |
| **Connections** | Which app may use which API, MCP server or model. Accounts with Claude, OpenAI, xAI (Grok), Google (Gemini) or Mistral are a choice, and nothing needs one. Factory machines (OPC UA) and Grafana are read-only |
| **Tools** | 37 production tools, such as Claude Code, Kubernetes, Databricks and vLLM. Install, sign in as yourself, run in your folder |
| **Permissions** | What AI may do by itself, which models may work here at all, whether anything may leave this computer, and whether customers or suppliers do. Every change to these rules is in the log, also one made behind RattleOS's back |
| **Health** | What works, what doesn't, and which records need someone |
| **USB stick** | Splits the records between this computer and a stick. Pull it out and everything closes; plug it in and everything opens where you left it. Whoever has only one of the two has noise, and [a proof](kernel/proofs/Split.antt) says why |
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

## Reviewing this?

[**The ten-minute tour**](docs/TOUR.md) goes from each claim to its code, its test and its limit. [Why it is built this way](docs/WHY.md) starts from real failures at large companies. The proofs can be checked again on any Linux computer with 32 GB of memory, without an account: `bash ci/linux.sh`. It takes hours, because it builds the compiler first.

## Change it

`make check` runs every test in about three minutes. [CONTRIBUTING.md](CONTRIBUTING.md) shows how to add an app, a tool or a connection. Report a security problem as [SECURITY.md](SECURITY.md) says.

## What it isn't

This is research software, and no company runs on it yet. The proofs cover the kernel's rules, not the whole desktop. A connected program runs with your rights, so connect only software you trust. Company sign-in (SSO), OAuth for connections and signed updates are missing. With a cloud model, the records that a question needs go to that provider, after consent.

The records go deepest for a manufacturer. For other trades, Where AI pays says what to begin with and doesn't run their daily work. Supply chain counts with prices, delivery days, minimum orders, pack sizes, late suppliers and changing demand. It doesn't count yet with the size or weight of goods, the space for them, expiry dates, holidays, several warehouses, price breaks, freight or customs.

[MIT license](LICENSE), with a [notice](NOTICE) about the name and the parts that belong to others.
