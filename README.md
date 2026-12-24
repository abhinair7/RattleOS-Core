# RattleOS

**A desktop where a company runs its AI, and every AI tool call passes a kernel whose rules are proven.**

![The Reports app](docs/screens/reports.jpg)

An AI model can be talked into things. So RattleOS doesn't ask the model to behave. A small kernel written in [Rattle](https://github.com/anthropics/rattle) decides each call: which app is asking, which tool, whether private data may leave this computer. Machine-checked proofs cover those rules. On an M4 Mac a decision takes about 30 µs at the 99th percentile.

It is for any company: say what yours does, and **Where AI pays** works out what to begin with, for 135 lines of work from data center cooling to dental offices. The example company is a manufacturer: machines, orders, stock, invoices and private documents.

## Start

```sh
python3 launch.py
```

It opens in your browser with a made-up company to try. An Apple silicon Mac needs only Python 3.9. Other computers build the kernel first, which needs Rust. The Linux desktop hasn't been tested yet, and Windows isn't supported.

## What it does

| | |
|---|---|
| **Where AI pays** | From what your company does and its size: which ideas pay, which few connections they share, in which order, and how long a trial needs. Your own numbers replace the guesses. Uses no AI model |
| **Reports** | What cost the most time, money or failed answers, with the evidence under it |
| **Ask** | Type or say "how much is overdue?" and the records answer, then any table you made or brought, then the closest place in your documents. Keep a question on the start screen and it is answered anew each day. Uses no AI model |
| **Bring in a file** | Orders, parts, customers, suppliers or machines from Excel or CSV, in whatever columns your old program gives them. You see what each column means and every row that is unclear before anything is saved, and can take all of it back |
| **Assistant** | Answers from records and documents. A change waits for your yes, and is void if the records change first |
| **Documents** | Finds the page, the photo or the second in a recording, in files, notes and folders. A summary's points are held against what was said. Assistants read only what you let them |
| **Decisions** (in Reports) | What was decided, why and what was expected, checked against your own records on the day you set |
| **Planning** | What runs when on each machine, what will be late, and whether you can promise a date, with how sure that is. It knows shifts, days off and the batches a machine is set up for |
| **Quality** | Whether a measured size has really moved and since when, what each fault costs, and which machine it comes from when that is more than chance |
| **Production** | What each machine does next, where its time goes in money, and what a piece costs to make |
| **Supply chain** | What is late and which orders hang on it, what to order today and from whom, whether that plan would have held on past weeks, and which orders have something from a bad delivery |
| **Agents** | Describe a problem, pick the model, documents, tables and sites, and watch it work. Changes wait for your yes |
| **Ask AI** | A panel beside any window that knows what the window shows |
| **Databases** | Your own tables with undo and backups. Each gets an API, a small web app, and exports to SQL, Parquet or Iceberg. One that several computers write to can move to PostgreSQL and back, with every value compared |
| **Predict** | Trains decision trees and a neural network on a table, with intervals, significance tests and calibrated chances |
| **Connections** | Which app may use which API, MCP server or model. Factory machines (OPC UA) and Grafana are read-only |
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

[**The ten-minute tour**](docs/TOUR.md) goes from each claim to its code, its test and its limit. [Why it is built this way](docs/WHY.md) starts from real failures at large companies.

## Change it

`make check` runs every test in about half a minute. [CONTRIBUTING.md](CONTRIBUTING.md) shows how to add an app, a tool or a connection. Report a security problem as [SECURITY.md](SECURITY.md) says.

## What it isn't

This is research software, and no company runs on it yet. The proofs cover the kernel's rules, not the whole desktop. A connected program runs with your rights, so connect only software you trust. Company sign-in (SSO), OAuth for connections and signed updates are missing. With a cloud model, the records that a question needs go to that provider, after consent.

[MIT license](LICENSE). Third-party parts keep their own.
