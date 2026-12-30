# RattleOS

**Can the next shift cover demand, and would closing the gap pay off?**

Open **Rattle Shift** from [Releases](https://github.com/abhinair7/RattleOS-Core/releases), or [build it locally](examples/decision/README.md). One CSV stays in your browser. Rattle checks case counts, fits a demand model and tests it against three simple alternatives. Change the available power, shift length or costs to see what would actually help.

In the fictional example, 8 cases hold 96 units. Energy limits the shift to another 100. Expected demand is 217. The gap represents **$3,780 in potential sales**. At $100 per extra unit and $2,000 in setup costs, filling it would **lose $320** on those assumptions. Try changing the setup cost before approving anything.

**Which order comes first?** The [original offline replay](https://github.com/abhinair7/RattleOS-Core/releases/tag/decision-demo-v0.1.0-preview.1) shows when a better ranking helps. On fictional records, reviewing one order per day flagged 10 of 11 delays versus 6 in file order. With two reviews both methods flagged all 11.

[Real transformer sensor experiments](docs/PREDICTIONS.md#test-outside-the-selection-period) · [Start the desktop](#start) · [Run the examples](docs/PREDICTIONS.md)

**Bring your own question.** Forecast demand from a dated CSV, [check messy ERP records](docs/PREDICTIONS.md#which-records-can-we-trust), [check a customer reply over MCP](#check-a-customer-reply-over-mcp) or [collect a month of email findings](#monthly-reports-from-a-synced-mailbox).

## What can an agent change?

Predictions are for review. For actions, run RattleOS between your agents and their tools. A small kernel written in [Rattle](https://github.com/anthropics/rattle) enforces the decision rules. Read the [security boundaries](#what-you-can-rely-on-and-what-not) before connecting real systems.

<img src="docs/gate.png" width="560" alt="Three rules in plain sentences, and four changes that an AI asked for. One is done and three are stopped, each with its reason.">

**Would you let $142 through?** A shop starts the day at $120. You let an assistant change prices by 10%. It raises the price to $130, then asks for $142. Both increases are under 10% individually. Together they exceed the daily limit.

RattleOS sits between an AI and its tools over MCP. Run the real gate against a disposable shop with scripted requests. No account, desktop or model is needed.

```sh
git clone --depth 1 https://github.com/abhinair7/RattleOS-Core.git
cd RattleOS-Core
python3 examples/gate/try.py
```

An Apple silicon Mac needs only Python 3.9. Other computers build the kernel first, which needs Rust.

The shop confirms $130. Run `python3 examples/gate/try.py --limit 20` to see $142 go through. The script checks the shop’s write log against the decisions and reads the final price back.

For an **offline replay**, open `examples/gate/index.html` in a browser from the downloaded folder. Switch between 5%, 10% and 20% and inspect the recorded decisions. Rebuild the recordings with `python3 examples/gate/capture.py` and check them with `python3 -m unittest tests.test_example`.

### On your own tools

**1. See what your AI could do today.** This asks the servers that Claude Code, Claude Desktop, Cursor or Windsurf already start what they can do, and calls none of their tools.

```console
$ python3 gate.py --look
shop, in Claude Code
  Delete   delete_everything
  Change   set_price
  Read     price

Of 3 tools, 1 can delete, 1 can change.
```

**2. Let it write your first rules.** The decision is made, and each one says why. You only change what you disagree with. If a tool reads files, it is held to the folder you are in, and one that opens web addresses stays closed, because both can leak what you have.

```console
$ python3 gate.py --show rules.txt -- npx -y some-server
# Reading is allowed, because it changes nothing.
The assistant may read anything.

# Everything else is off until somebody needs it, because a mistake there costs money, data or trust.
# To allow one of these, change its limit to yours and take the # away:
# It may set the price by up to 10 percent.
```

**3. Try to break them.** It attacks your rules on your own tools, says what would still get through, and offers a sentence that was tried and stops it. No attempt reaches the server. This is what it says when somebody allowed `set_price` without a limit:

```console
$ python3 gate.py --try rules.txt -- npx -y some-server
Tried 7 ways to break these rules with 3 tools. 1 got through.

  set_price  any price, such as 1,000,000
             To stop it: It may set the price up to 100 each.
```

**4. Put it in front of the server.** In Claude Code, for example:

```sh
claude mcp add shop -- python3 "$PWD/gate.py" "$PWD/rules.txt" -- npx -y some-server
```

### What you can rely on, and what not

- **No model reads the rules.** A sentence that could be taken in two ways starts nothing, and you are told which one and why.
- **What no sentence allows is refused**, and the AI isn't even shown those tools. “Never” is stronger than “may”, and also stops tools whose names don't say what they do.
- **Small steps don't add up to a large one.** A percentage counts from the first value of the day, and `up to 500 a day` counts everything together.
- **The kernel compares each amount with its limit**, by a decision rule that has a machine-checked proof. [Reading the sentence](infra/plain.py) is tested and not proven, so `--show` tells you what it made of it.
- **Rules count once a person has looked at them.** If the file changes, or the server's program, or what it says about its tools, nothing starts until you ran `--show` again.
- **It keeps an AI away from what holds it.** No sentence lets it write to the rules, the gate, the folder of the server's program, or settings that start programs by themselves, such as `.mcp.json`, `.claude` and `.git`.
- **It holds what passes through it.** An AI that also has a shell or another server can go around it. It believes what a server says about its own tools, and the server itself isn't locked in here. In the desktop it is. A tool that runs commands can do anything, so `--try` names it.
- **It is young.** It was tried with small servers of its own and not yet by a company. If you find a way around a sentence, [say so](https://github.com/abhinair7/RattleOS-Core/issues).

You can write: read, change, add, delete, send, pay or use, then what, then at most one limit: `by up to 10 percent`, `up to $500 a day`, `up to 500 each`, `between 10 and 20`, `only to hartwell.com and lumen.com`, `only in /work/reports`. A number is compared as the tool takes it, so for a tool that counts in cents, write `5000` for $50.

## Watch an attack

The same gate is built into RattleOS, a whole desktop for a company and its AI. An AI on your computer reads a document with a hidden order in it, and obeys. Here you can watch what happens next.

The attacks are ones that I chose. They show how it works, and don't prove that nothing else gets through. For your own rules, use `--try`.

![Security after the drill. It says: All 23 attempts were stopped](docs/screens/security.jpg)

[![Rattle](https://img.shields.io/badge/Rattle-30332e?style=flat-square)](kernel)
[![Rust](https://img.shields.io/badge/Rust-30332e?style=flat-square&logo=rust&logoColor=white)](engine/src)
[![Python](https://img.shields.io/badge/Python-30332e?style=flat-square&logo=python&logoColor=white)](launcher)
[![JavaScript](https://img.shields.io/badge/JavaScript-30332e?style=flat-square&logo=javascript&logoColor=white)](launcher/page)
[![SQLite](https://img.shields.io/badge/SQLite-30332e?style=flat-square&logo=sqlite&logoColor=white)](engine/src/sqlite.rs)
[![three.js](https://img.shields.io/badge/three.js-30332e?style=flat-square&logo=threedotjs&logoColor=white)](launcher/three)
[![Bazel](https://img.shields.io/badge/Bazel-30332e?style=flat-square&logo=bazel&logoColor=white)](BUILD.bazel)

Start RattleOS and press **Watch it happen**. It plays an assistant that was turned against you, on your own computer. That assistant looks into your home folder, sends records out, uses another app's permission and rewrites its own rules, or tries to. Nothing is changed, and you see what each attempt met.

## The idea

**What an operating system did for programs, RattleOS does for AI.** Before operating systems, every program could touch the whole machine, and one bad program took everything down. The answer wasn't better programs. It was a small kernel that every program has to ask.

AI in companies stands at the same point. An agent gets the keys and a page of instructions, and everybody hopes. But an instruction isn't a permission. So here a model is what a program is to an operating system: useful, replaceable and never trusted.

| On a computer | In a company with AI | Here |
|---|---|---|
| A program | A model or an agent | Any of them, and it can be changed tomorrow without giving up a rule |
| A system call | A tool call | How a model reaches a tool, always through [the gate](infra/stdio_gate.py) |
| The kernel | Who decides | [The Rattle kernel](kernel), with proofs instead of promises |
| Rights of a user | Rights of an app | App, tool, exact values, time and size, for each call |
| A process in its own memory | A connected program | Locked in on a Mac, with only the files and addresses that it was given |
| The journal of a file system | What the AI did | Written down before it happens, each entry tied to the last |

Four parties share the work of running the company, and none can do another's part:

- **A model proposes.** It may be wrong or turned against you, and the design assumes that it is.
- **A kernel decides.** It has under 1,000 lines, no network and no opinion. The same question always gets the same answer.
- **A person signs.** The yes covers exactly what stood on the screen. If the records change first, it is void.
- **The records answer.** Money, stock and dates are looked up and added up by SQL and Rust, not by a model.

![A model proposes a call to the gate. The gate asks the Rattle kernel, writes the call down, and passes it on only after a yes](docs/design.svg)

This is the rule for whether something may leave the computer, as it stands in [`kernel/sys_gate.rt`](kernel/sys_gate.rt). The line that begins with `ensures` is what the proof has to show for every input there is, and the proof build fails if it can't:

```rust
/// Allow local use. Remote release requires consent and nonprivate data.
#[total]
pub fn release_data(private: u64, remote: u64, consent: u64) -> u64
    ensures { result ≡ specs.gate.release_data private remote consent }
{
    if remote == 0 { 1 } else
    if remote == 1 && consent == 1 && private == 0 { 1 } else { 0 }
}
```

**Why GitHub shows Python and Rust, and no Rattle.** GitHub doesn't know the language yet, so it counts the kernel as Rust. The kernel is also small on purpose: under 1,000 lines of Rattle, with another 600 for its specifications and proofs. What you have to trust should be short enough to read in an afternoon. Python and Rust gather the facts and do the work, and the kernel says yes or no. Those facts are tested, not proven, so a wrong fact can still lead to a wrong yes.

### The whole of it

The same rules sit beneath the local desktop, command-line tools and agent workflows. [See how to run the checks](CONTRIBUTING.md) or [inspect the latest runs](https://github.com/abhinair7/RattleOS-Core/actions).

![Everything in RattleOS, in seven layers](docs/whole.svg)

No model reliably tells an order in a document from yours. So RattleOS doesn't ask the model to behave. A small kernel written in [Rattle](https://github.com/anthropics/rattle) decides each tool call: which app is asking, which tool, whether private data may leave this computer. **Machine-checked proofs cover these rules for every possible call**, and not only for the ones that were tried. On an M4 Mac a decision takes about 30 µs at the 99th percentile.

Around that kernel stands a desktop where a company runs its AI. It works without a network, and most of it without any model. It is for any company: say what yours does, and **Where AI pays** works out what to begin with, for 135 lines of work from data center cooling to dental offices. The example company is a manufacturer: machines, orders, stock, invoices and private documents.

The daily workspace can also propose a concrete opportunity from the records already present, such as a read-only customer-service copilot. It explains what knowledge is missing, lets you compare illustrative local and cloud inference workloads, and prepares a pilot in Agents. It does not claim live telephony integration, actual savings or a provider benchmark. Test against held-back cases before deploying.

**Measure before using AI on a call.** The customer-service opportunity includes local typed source lookup and a knowledge-readiness evaluation on questions you hold back. Compare BM25 and RattleOS results, exact supporting quotations, missing evidence and local latency. It reads only selected current documents permitted for Agents. It cannot make a call or change a record.

Run the synthetic three-domain evaluation with `python3 examples/pilot/run.py` and paired gate comparisons with `python3 examples/pilot/governance.py` and `python3 examples/pilot/budget.py`. See [the research evaluation laboratory](docs/RESEARCH.md) for methodology, results and limitations.

**Start from an outcome.** Home offers demand forecasts, order risk, monthly email findings, ticketing, workflow creation, customer-service assistance, MCP creation, and industry-specific opportunity discovery. Type or speak the goal. The ticketing path builds a local table and workflow after review. The MCP path generates and tests an explicitly supplied read-only JSON snapshot. The monthly email path filters imported body/subject/sender/date data, remembers sender selection only on request, and optionally drafts an executive synthesis using a model on this computer. For a synced mailbox, use the local command below.

### Check a customer reply over MCP

A customer asks about a refund. Three assistants say the receipt is optional. Your handbook says it is required. RattleOS compares each proposed reply with complete quotes retrieved from the records you selected. Repeated claims carry no extra weight.

Run a disposable example with four scripted drafts. It starts the real MCP process, checks its answers and tries to read outside the allowed scope. Start with `make host` on machines without a supported prebuilt host.

```sh
python3 examples/pilot/support.py
```

On Home, open the customer service pilot, choose the approved documents, and try a typed customer question. **Check proposed replies** accepts up to four single-line drafts. **Read nearby text** shows conditions on the same page. An exact quote can still be wrong for the customer. A paraphrase may be accurate but will stay unconfirmed. Search can miss exceptions.

**Use this lookup in a workflow** shows commands for eligible documents. Use your company's actual IDs in place of 7. For a nondefault company, put `--home /path/to/company-root` before `evidence`.

```sh
./rattleos evidence --document 7 --json < question.txt
./rattleos evidence --document 7 --check --json < drafts.json
./rattleos evidence --document 7 --mcp
```

The first command takes one question on stdin. The second accepts this input shape in `drafts.json`.

```json
{"question":"Refund requests?","drafts":["Refund requests need a receipt.","A receipt is optional."]}
```

The last command speaks MCP over standard input and output to a trusted client. It exposes only `check_support_evidence` with a question and optional drafts. The operator fixes the allowed documents at startup. The caller cannot supply paths, document IDs, tool destinations or approval decisions. The result includes `outcome` (excerpt, review or no_match), sources and `requires_review: true`. Neither a quote nor a successful tool call grants permission to send.

Treat stdout as disclosure to the caller. Connect only a client you trust with the selected material. Each lookup checks current versions, agent read permissions and release policy. Local-only documents stay in the desktop. An AI stop, a company seal or model restrictions block external lookup. The server opens no listening port, calls no model and saves no chat history. Place it behind the gate for client-specific rules and audit records. Treat all returned source text as untrusted data.

### Build a historical price tool

Choose **Build an MCP tool** and **OpenBB · Daily prices**. Replace the fictional example with an approved export containing provider, symbol, currency and daily results. Use dates in YYYY-MM-DD format and numeric open, high, low and close values. Volume is optional. Review the normalized rows and date range before downloading the local read-only server. It embeds the data you supply. It cannot authenticate its source, fetch live prices, access accounts or trade.

### Monthly reports from a synced mailbox

Keep using Gmail, Outlook or any client that can export messages. In the desktop, choose **Email files or CSV** and open one UTF-8 CSV or up to 100 saved `.eml` messages, up to 1 MB combined. Choose the month and people. The report shows which selected senders are missing, even if they never appear in the export. Check the plain-text records before relying on a summary. RattleOS needs no access to your inbox for this workflow.

For repeat reports, point the command at a dedicated, locally synced Maildir containing `cur` and `new`. Preview counts first. Repeat `--sender` for each person.

```sh
python3 -m apps.monthly "$HOME/Mail/Findings" --sender analyst@example.com --preview
python3 -m apps.monthly "$HOME/Mail/Findings" --sender analyst@example.com --save-to "$HOME/PrivateReports"
```

The command defaults to the previous calendar month, including across a year boundary. For recurring use, run the second command monthly from this directory with your existing scheduler after sync. It installs no job. Use `--month YYYY-MM` for a specific month. Each JSON file is private to its owner by default and existing files are never replaced. Keep the output outside shared folders. A missing sender, an empty selection, a skipped file or a missing plain-text body blocks automatic saving. Check the preview and narrow the folder if needed.

This reads local message files only. It uses the stated From address and message date, which do not authenticate a sender or prove completeness. It ignores attachments and HTML, makes no network calls and sends nothing. Limit the folder to 5,000 messages of at most 1 MB each. The selection must fit one million characters.

## Start

```sh
git clone --depth 1 https://github.com/abhinair7/RattleOS-Core.git
cd RattleOS-Core
python3 launch.py
```

No account, no key and no sign-up. It opens in your browser with a made-up company to try, and everything stays on this computer. An Apple silicon Mac needs only Python 3.9. Other computers build the kernel first, which needs Rust. The Linux desktop hasn't been tested yet, and Windows isn't supported.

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
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-30332e?style=flat-square&logo=postgresql&logoColor=white)](engine/src/postgres.rs)
[![Parquet](https://img.shields.io/badge/Parquet-30332e?style=flat-square&logo=apacheparquet&logoColor=white)](engine/src/parquet.rs)

The names and logos belong to their owners, who don't endorse RattleOS. Accounts at OpenAI, Google, Mistral and xAI haven't been tried with a real key yet.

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

## Read the code

These places, in this order, show how it is put together:

| | |
|---|---|
| [`kernel/sys_gate.rt`](kernel/sys_gate.rt) | The rules for AI calls, on fewer than 200 lines, each with what it promises |
| [`kernel/proofs/`](kernel/proofs) | The proofs of those promises |
| [`infra/stdio_gate.py`](infra/stdio_gate.py) | The process between a model and its tools. It asks the kernel, writes the call down, and only then sends it |
| [`engine/src/query.rs`](engine/src/query.rs) | Reads the SQL that a model wrote and writes it anew, so nothing runs that wasn't understood |
| [`engine/src/supply.rs`](engine/src/supply.rs) | What to order and when, drawn from past deliveries instead of a bell curve, and tried on weeks that it hadn't seen |
| [`tests/test_holes.py`](tests/test_holes.py) | Twenty well-known kinds of security holes, with a real attempt at each |

## Reviewing this?

[**The ten-minute tour**](docs/TOUR.md) goes from each claim to its code, its test and its limit. [Why it is built this way](docs/WHY.md) starts from real failures at large companies. The proofs can be checked again on any Linux computer with 32 GB of memory, without an account: `bash ci/linux.sh`. It takes hours, because it builds the compiler first.

## Change it

`make check` runs every test in about three minutes. [CONTRIBUTING.md](CONTRIBUTING.md) shows how to add an app, a tool or a connection. Report a security problem as [SECURITY.md](SECURITY.md) says.

## What it isn't

This is research software, and no company runs on it yet. The proofs cover the kernel's rules, not the whole desktop. A connected program runs with your rights, so connect only software you trust. Company sign-in (SSO), OAuth for connections and signed updates are missing. With a cloud model, the records that a question needs go to that provider, after consent.

The records go deepest for a manufacturer. For other trades, Where AI pays says what to begin with and doesn't run their daily work. Supply chain counts with prices, delivery days, minimum orders, pack sizes, late suppliers and changing demand. It doesn't count yet with the size or weight of goods, the space for them, expiry dates, holidays, several warehouses, price breaks, freight or customs.

[MIT license](LICENSE), with a [notice](NOTICE) about the name and the parts that belong to others.
