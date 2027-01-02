# Mello

**You talk to Mello. Behind it stands somebody for every department and field, who works from your own records, tries to break each guess with exact math, and tells you what to do.**

**[Try it in your browser](https://abhinair7.github.io/RattleOS-Core/).** It has a made-up company. There is nothing to install, and nothing you type leaves the page. [How that works](site/README.md)

![Somebody asks: What am I missing? One message names the machine whose runs are cut off far more often, says what to do and what would prove it wrong](docs/screens/missing.jpg)

It runs on your computer. No account, no key, no cloud, and no AI model of another company on board.

**Mello** is the one you talk to. **Mellobell 1.0** is what answers: it reads your question and works from your records with exact math, and it isn’t a large language model. You can add one, on your computer or elsewhere, when you want it. **Rattle OS** is the system that both run on, and it holds every AI to your rules.

```sh
curl -fsSL https://raw.githubusercontent.com/abhinair7/RattleOS-Core/main/install.sh | sh
```

That one line installs Rattle OS with Mello on a Mac with Apple silicon, and starts it. It opens in your browser and asks for one thing. Run the same line again to update, and type `~/.local/bin/mello` to start it another time. It asks for no password. The program goes into `~/.rattleos`, your company's files stay in `~/RattleOS`, and [the script is short enough to read first](install.sh).

Is your company's data in a database? Type `connect our database`. Mello asks for its address and only reads: PostgreSQL and SQLite so far.

Mello argues, too. Ask `should I ship order 49?` on the example company: Mello says what in the records speaks against it and what to do instead, and answers a pushback with that customer's own payment history. The decision stays yours. Say `help me with late payments` and Mello says what it already sees, what it would do first, and what it needs from you that no record can tell it.

A colleague's screen is Mello and a few app icons, as in a car: Finance, Supply chain, Sales, Production, People and IT, each with the few things it can do today. They are betas. Whoever looks after IT says who gets which: `Give Ana the Supply chain app`, or `Give Ana a tile called Morning that asks what should I do today, then who owes us money`, and the steps run in order. IT can also say `Set up Kim as accountant`, and the owner lets Kim in the first time. Each change waits for a yes and is written down. A tile opens nothing: it shows only what that person may see.

Reps who take customer calls can say `listen to my call`. After they have told the caller, Mello puts up that customer’s orders, and what they owe if the rep may see it, as soon as a name or an order number is heard. Nothing of the call is kept. It has been tried with computer voices on a Mac, not yet on real calls.

With git instead: `git clone --depth 1 https://github.com/abhinair7/RattleOS-Core.git`, then `python3 RattleOS-Core/launch.py`.

## Give it a list. It tells you what needs you

Open invoices, orders, stock, contracts, tasks, sign-ins or the log of your support chat, as you have them in Excel or as CSV. Choose the file, drop it, or paste the rows.

![A list of invoices was dropped in. One message says how many are overdue and how much money that is, and which one to start with and why](docs/screens/list.jpg)

- **Say "show me", and it says how it read the list**: which column it took for the day, which for the money, and what counts as done. If a day such as 03/04 can be read in two ways, it asks.
- **It guesses nothing.** It counts and compares. If no column says what is due, it says so.
- **A chat log shows who uses your chat as a free AI**, also under made-up names. An angry customer isn't taken for one.
- **Keep it with one word**, and it looks at the list again each day, because what is on time today may be late tomorrow.
- **The file stays on your computer.** It works without internet and without an AI model.

### Too big for a list? It asks your database where it is

Give it the address of a PostgreSQL database, or an SQLite file. It only reads, the database does the counting, and nothing is copied.

> Most of the payments that failed since 2:05 pm come from one bank, Fjord Bank. Call them first.
>
> 665 of 899 failures. 62% of the payments fail there, and 2.1% everywhere else. Together €129,326 didn’t go through.

That is from 10 million made-up payments. With an index on the time it took 0.4 seconds in an SQLite file on an M4 Mac and 0.5 seconds on a PostgreSQL server at GitHub, and 6.3 seconds without an index in the SQLite file. It names a cause only if chance hardly explains it, and says when it finds none.

No list at hand? "Look at an example" opens a made-up company, and from there one yes starts your own.

An Apple silicon Mac needs only Python 3.9. Other computers build the kernel first, which needs Rust. The Linux desktop hasn't been tested yet, and Windows isn't supported.

## Say one of these

| You say | What comes back |
|---|---|
| **What am I missing?** | The one link in your records that held when it was attacked, what to do about it, and what would prove it wrong. Or that nothing held |
| **Which supplier is late?** | The answer, and what you didn't ask: which customer's order hangs on it, and what that is worth |
| **I'm a new lawyer** | Whoever knows the field best joins, politely, and starts with what is on your desk |
| **Build a Bloomberg style terminal** | At most six questions, one at a time, from a quant, a critic, a designer and others. Then a plan with what it costs, what it earns, and whether to build it at all |
| **We had 30 defects in 12,000 units with 4 opportunities each. What is our sigma level?** | 4.7, worked out exactly, with how. The same for loans, stock, chips, wings and orbits |
| **What are the right words for a landing page?** | What an expert would say to an AI: each usual weakness of a first version, the exact terms for it, and how to see that it is gone |

![Somebody asks for a market terminal. Before anybody builds, Mello asks who would miss it tomorrow, and says what it would answer](docs/screens/build.jpg)

## What it takes off your hands

| Give it | You get |
|---|---|
| **"A customer is angry: the star tracker they got last week doesn't work"** | Which order it was, what to do, the letter, and the stock and the fault ready to write down. One yes does it, and "undo" takes it back |
| **"Give me a briefing every morning at 8"**, or "tell me when an invoice gets overdue" | It tells you by itself, once, and says why when you ask |
| **"Make a one page report on our sales for my boss"** | A PDF from your records |
| **"Make slides about our quarter"**, or "give me the overdue invoices as an Excel file" | A file that your own programs open, with figures from your records |
| **"Design the move of our 40 TB Oracle database to AWS with less than 1 hour of downtime"** | One design with the arithmetic, what it turned down, the way back, and what would change its mind |
| **The log of a build that failed** | The first fault in it, what to do first, the smallest repair, and what keeps it from coming back. Keys in the log are hidden |
| **A report**, with "check this against our papers" | Each sentence with the paper and page behind it, or a plain note that the papers say something else or nothing |
| **The log of a process**, one line for each step | Which step holds everything up, and what those that failed have in common, if it's more than chance |
| **"Estimate: login 2-3-8 days, export 1-2-5 days"** | A date that you can promise, how often you would be late with the likely numbers, and what to do first |
| **A sign-in log** | Whether somebody got in by trying, from where, and what they did there |
| **Lab results with their limits** | What is over, in the same unit, and where “not detected” says nothing |
| **Who used a tool, and when** | How many still use it after three weeks |
| **A campaign report** | What to stop, what to raise by a fifth, and where there are too few orders to say |
| **A job description** | What of it is here already, each point with a sentence to try, and what isn't here |
| **"Is our agent ready to go live?"** | What is missing first, read from your own settings, and a page for a person to sign |
| **"How do we stand against the OWASP Top 10?"** | Each of the ten, held or only in part, as it is on this computer |
| **"Give me the code for a RAG service in FastAPI"** | A small project with its tests and your own test questions, and only the files that this takes |
| **"Make a business case"** | What it frees in money, from your own records, with half of what one would hope for |

These need no AI model. Parts of that project use libraries and clouds that I couldn't run here, such as Kubernetes, Databricks, vLLM, AWS and Azure. Each of those says so.

## How it goes at a problem

Knowing a trade is the entry ticket. What counts is how somebody goes at it, so [`instinct.py`](launcher/instinct.py) works in two moves:

1. **Guess boldly.** It takes the older half of your records and guesses hundreds of links across departments: machine, product, hour, customer, what stopped the day before. It keeps the boldest five.
2. **Try to break them.** Each has to hold on the newer half, which it hasn't looked at, by an exact test that gets stricter with every guess carried. Then it asks whether something else explains it. A mill isn't to blame if it only does the step that goes wrong everywhere.

What breaks is shown as well, because a link that isn't there is worth knowing before you act on it.

## What was measured

Every line can be run again with the file beside it.

| | |
|---|---|
| **It stays quiet when nothing is there** | In 200 made-up companies without any link, it claimed one in 3. The limit it sets itself is 10. [Test](tests/test_instinct.py) |
| **It finds what is there** | One product went wrong on one machine. From 240 runs it was found in 21 of 30 companies, and from 600 runs in 30 of 30. With too few cases it says nothing |
| **It doesn't blame the wrong one** | In 30 companies where a machine only looked guilty, it never blamed the machine |
| **It writes what you meant** | Three computer voices read 20 sentences with ums and corrections. Of 669 words, 19% differed as heard and 6.3% as written. These voices are clearer than people, and no other dictation was tried on them. [Script](tests/dictation.py) |
| **Its notes help a small model** | qwen3.5:4b, which runs on a laptop, got 109 of 144 exam-style questions right alone and 128 with the notes of the field. The notes and the questions come from the same hand, so this isn't a real exam. [Script](tests/exam.py) |
| **The kernel's rules hold** | Machine-checked for every possible call. [What is proven and what is tested](docs/KERNEL.md) |

Two ideas didn't hold up, and they are here so that nobody has to try them again:

- **Telling a small model to use its instinct.** On 24 trick problems it got 9 right, and 8 without being told. The instinct above is math on your records and needs no model. [Script](tests/exam_open.py)
- **An expert's words as a shortcut to a better page.** With six short wishes, a small model mostly made worse pages when it got the words. Claude Opus 5.6 made good pages with and without them. The words changed where a page went, but a blind look at two wishes found no winner. [Small model](tests/words.py), [Opus 5.6](tests/rounds.py)

The instinct assumes that one case doesn't lead to the next. Where faults come in streaks, take its word as a hint and use the test that it gives you.

## Quantum and machine learning

A four-qubit circuit that learns, beside the same circuit without its entangling gates and a classical network of the same size. Where the answer hangs on two numbers together, the entangled circuit was right on 97% of points it never saw, and the one without entanglement on 52%, a coin. It is simulated exactly on your computer, so it shows what entanglement adds, not a quantum advantage. [What it does and what is proved](docs/QUANTUM.md).

## Who stands behind it

You talk to Mello, and to nobody else. It asks nine departments, each with its own drawers of records: Sales, Stock, Production, Purchasing, Finance, HR, Data, Software and Security. For 29 more fields, from law and space to chips, cars and energy, somebody joins when you name the field. Whoever takes on a job stays with it and answers what you ask about it next. They see none of your records unless it is your own trade. HR's file never goes to anybody else.

Their notes follow what the top exams of each trade ask for. They are AI and took no exam, and each says what a licensed person has to check and sign. Everything they know is in [`experts/`](experts), in plain text, to read and to correct. No model is needed for the records and the math. With one on your computer, they also answer in their own words.

It can also earn more freedom, one thing at a time. Each prediction about a late payment or delivery is kept and marked right or wrong. Only somebody who is right far more often than luck allows may ask to change how it talks to you, and it takes your yes. It can never change the rules for AI, the gate or the kernel.

## What holds it

An AI that acts for a company must not be trusted with the keys. So four parties share the work, and none can do another's part:

- **A model proposes.** It may be wrong or turned against you, and the design assumes that it is.
- **A kernel decides.** It is written in [Rattle](https://github.com/anthropics/rattle), with machine-checked proofs of its decision rules. It has under 1,000 lines and no network, and the same question always gets the same answer.
- **A person signs.** The yes covers exactly what stood on the screen. If the records change first, it is void.
- **The records answer.** Money, stock and dates are looked up and added up by SQL and Rust, not by a model.

![A model proposes a call to the gate. The gate asks the Rattle kernel, writes the call down, and passes it on only after a yes](docs/design.svg)

This is the rule for whether something may leave the computer, from [`kernel/sys_gate.rt`](kernel/sys_gate.rt). The line that begins with `ensures` is what the proof has to show for every input there is:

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

The proofs cover the kernel's rules. The facts it is given come from Python and Rust, which are tested and not proven. GitHub doesn't know Rattle yet and counts the kernel as Rust.

**You can use the gate alone**, in front of any tool that you connect to Claude Code, Cursor or another AI over MCP. You write the rules as sentences, such as "It may set the price by up to 10 percent", and it tries to break them for you. [How to, in four steps](docs/GATE.md), or see it in a second: `python3 examples/gate/try.py`

## Where you write

**In Slack**, say "Connect Slack" to Mello and follow three steps. Then ask it there what you would ask it here. It answers only you, reads no channel, and keeps to itself what you decided stays on your computer. What you write there does go through Slack. This was tested against a made-up Slack, not yet in a real one.

[`extension/`](extension) helps in the mail or form that you are writing in. If you write that order 12 ships on January 12 and the records say January 14, a thin line appears under the date, and one click puts it right. Write `??` where you don't know the amount or the day, and it fills it in. It says nothing when it isn't sure.

It reads only on websites that you allowed, one by one, and you can stop each of them. It talks to this computer only, and no AI model sees the text. You can also select a name or a number on any page and see what your records say about it. In Chrome, open `chrome://extensions`, turn on Developer mode and load that folder.

[Everything else it does](docs/FEATURES.md), from planning machines to databases, reports and an attack on your own computer that you can watch being stopped.

[![Rattle](https://img.shields.io/badge/Rattle-30332e?style=flat-square)](kernel)
[![Rust](https://img.shields.io/badge/Rust-30332e?style=flat-square&logo=rust&logoColor=white)](engine/src)
[![Python](https://img.shields.io/badge/Python-30332e?style=flat-square&logo=python&logoColor=white)](launcher)
[![JavaScript](https://img.shields.io/badge/JavaScript-30332e?style=flat-square&logo=javascript&logoColor=white)](launcher/page)
[![SQLite](https://img.shields.io/badge/SQLite-30332e?style=flat-square&logo=sqlite&logoColor=white)](engine/src/sqlite.rs)
[![three.js](https://img.shields.io/badge/three.js-30332e?style=flat-square&logo=threedotjs&logoColor=white)](launcher/three)
[![Bazel](https://img.shields.io/badge/Bazel-30332e?style=flat-square&logo=bazel&logoColor=white)](BUILD.bazel)

## Read the code

These places, in this order, show how it is put together:

| | |
|---|---|
| [`kernel/sys_gate.rt`](kernel/sys_gate.rt) | The rules for AI calls, on fewer than 200 lines, each with what it promises |
| [`kernel/proofs/`](kernel/proofs) | The proofs of those promises |
| [`infra/stdio_gate.py`](infra/stdio_gate.py) | The process between a model and its tools. It asks the kernel, writes the call down, and only then sends it |
| [`launcher/instinct.py`](launcher/instinct.py) | The bold guess, and the try to break it |
| [`launcher/crew.py`](launcher/crew.py) | How a large project is talked through before anybody builds |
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
