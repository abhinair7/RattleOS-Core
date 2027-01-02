# How the Claude launcher and Core fit together

The launcher prepares a workspace for a Claude Code process. Core makes decisions over a private pipe. They can share a model selection and host measurements. A running Claude Code process has its own context and tools. A setup folder by itself does not connect those tools or that context to Core.

## Use the merged version

From the repository root, run `make review` to list existing setups without starting Claude, cloning repositories or executing any stored command. The review reads bounded JSON files. It compares the names declared in setup.json with the keys in .mcp.json. A matching name says nothing about command identity or what a live process loaded.

Run `python3 launch.py`, or open RattleOS.command on a Mac. It uses the Rust projection and Metal probe in prebuilt/ if their hashes match prebuilt/manifest.json and the manifest matches the current sources. Otherwise it builds them, which needs Rust. The hashes catch stale or damaged files. They are not a signature, and the programs carry no proof verdict. `make launcher-host` always builds. The server binds to loopback on port 4180, or another free one if that is taken, and opens the desktop in your browser. Each browser gets a key of its own there, which its pages can use and can't read. At every start Rattle OS and the browser prove themselves to each other with it, and the pass that follows ends with that start. So tabs and bookmarks go on working, and another program that takes the port learns nothing it could use. The plain address alone shows no data and can change nothing. It offers one button, which opens the signed-in page. A second start opens the one that is running. Security lists the browsers that are signed in. For a disposable workspace, after building the host executable, run the following command.

```sh
python3 -m launcher --host-projection --home "$(mktemp -d)" --port 4280
```

Use `make launcher-linux` to require the Bazel Rattle build. The server never switches engines automatically. The setup UI displays the selected engine. The inspector runs five fixed requests against it. The browser cannot provide an opcode.

## Tools go through the gate

Every MCP server that runs on this computer starts behind `mcp_gate.py`, the stdio gate in STDIO_GATE.md. This includes servers that the user adds as a command. Setup installs the built-in servers once into `.local/<name>/`, starts each one through the gate and asks for its tools. The page then shows each tool as a window. A lit window is allowed. The color and the word beside each switch come from the policy engine's answer to `sys_mcp_call`, not from the switch.

At first a tool is allowed only if it is in `launcher.gateway.DEFAULTS`. Those only read, fetch a page, or add to the setup's own memory file. Every other tool, and every tool of a server that the user added, starts blocked. A change is saved to `.local/<name>/routes.json` at once. The gate reads that file when Claude Code starts it. The page can change a setup only while the launcher that made it is running.

`start.sh` passes `--strict-mcp-config`, so Claude Code ignores MCP servers from anywhere else. The gate doesn't cover these:

- Servers at an https address. They have no local process to stand in front of. The page asks for separate consent.
- Claude Code's built-in tools, such as its terminal and file editor. Claude Code asks the user about those itself.
- What a server's own process does. The gate decides about calls. It isn't a sandbox.

A setup needs this folder. If it moves, `start.sh` says so and stops.

## The desktop

The launcher opens at `/` with the light, one message and one field. Mello says good day and the one thing that needs somebody, aloud. A browser is silent until somebody touches the page, so on a Mac the computer's own voice says it. "Be quiet" ends that, and "talk to me" brings it back.

One tap on "Rattle OS" brings at most eight large tiles (`launcher/page/tiles.js`), and only for what the company has. A tile is a question that Mello answers aloud in one sentence. The last one opens everything else.

Behind that lie the records, the departments, the permissions and the models, for whoever looks after them. The setup page is one of its windows, at `/setup`.

### One message, and a word

- Mello answers in one message, which comes word by word. It says what it would do next, and a word is enough: yes, no, or something else. There are no buttons to choose from (`launcher/page/reply.js`, `gist` and `pressed` in `launcher/page/home.js`). "Show me" brings the rows and how it was worked out.
- A change of the records still waits for a yes, with its exact values in the message.
- Whoever is at the door gets in only if somebody types the number on their screen. `launcher/door.py` checks it, so that a yes meant for something else lets nobody in.
- Behind Mello stand its specialists, one for each department and trade in `experts/`. Nobody has to know them or pick one. For a question of a trade Mello looks through what they know, takes the notes whose title and words fit it (`notes` in `launcher/ground.py`), and answers in its own words. If none fits, nobody is asked. "Show me" says which fields were heard.
- Mello is thirty fine gold lines around a calm light (`launcher/page/light.js`). It has no face. It rests quietly, looks down at what somebody writes, opens while they speak, leans closer when it asks something, and bows at a yes. For each specialist that it really asks, a smaller one stands beside it, and a thread joins it to whoever speaks. When it answers, they are one again. Each picture is worked out as it is shown, with no film and no download. Whoever asked their computer for less motion sees it still.
- Colleagues have the same page without the corner. It has no way to Rattle OS, and says who looks after it. What they may not see is refused as before.
- What Mello speaks of first is what differs from the usual (`launcher/unusual.py`): a customer who fell silent, a machine that stops more than before, somebody late who never was. Each has an exact chance, multiplied by the number of things that were looked at, and above one in ten it isn't mentioned. Then comes what needs somebody, as before. This is counting, and no model is trained for it.

### Work it takes over

One sentence is enough for each of these. Nothing has to be built first, and no model is asked.

- **A customer isn't happy** (`launcher/complaint.py`). "The star tracker they got last week doesn't work" finds the order, says what to do, writes the letter and prepares the changes. One yes does all of them, and they can be taken back. If it has to guess which customer it is, it says so. If it can't know which part is meant, it asks once. It never promises what isn't in stock, and never moves money.
- **Briefings, checks and reminders** (`launcher/standing.py`). "Give me a briefing every morning at 8", "Tell me when an invoice gets overdue", "Remind me on Tuesday to call Halcyon". Each thing is told once, with the reason when somebody asks. "What do you check on your own?" lists them, and "Stop the morning briefing" ends one. They run only while Mello runs.
- **A page to hand on** (`launcher/paper.py`). "Make me a report on this month's sales" gives a PDF with the figures from the records. "Prepare my meeting with Polar Ground Stations" says what to bring up.
- **Files to take along** (`launcher/handout.py`). "Give me the overdue invoices as an Excel file", "Draw a chart of purchases by supplier", "Make slides about our quarter". "Compare this month with the last one" counts both over the same number of days. In the first week of a month, quarter or year it takes the last full one, since a few days say nothing. Words go into a spreadsheet as words, so a name that begins with "=" is never a formula.
- **A design** (`launcher/design.py`). "Design the move of our 40 TB Oracle database to AWS with less than 1 hour of downtime. Our line is 500 Mbit/s." It works out how long the copy takes, decides, and says what it turned down, how to go back, and what would change its mind. If a wish can't be met, such as 200 TB over 1 Gbit/s in two weeks, it says so first. It knows databases, files, systems for many people, cloud accounts, software for many customers, mainframes, answers from documents, and agents. No model takes part. What the makers offer is as of December 2026, and nobody has carried out one of these designs yet.

- **The list of customers** (`launcher/contacts.py`). "Clean up our customer list" says who is in there twice and who has no address. "Halcyon's email is now ..." is written down after a yes. It can't join two entries into one yet.

A letter opens in the person's own mail program. Mello doesn't send it.

### Mello in Slack

"Connect Slack" shows three steps (`launcher/slack.py`). The company makes its own Slack app from a link that has everything filled in, and Mello keeps the key in the computer's keychain. This computer looks for new messages itself, so it needs no public address.

- Only the person who sent the code from Mello's page is answered, in that one conversation. The key can read only what is written to Mello, and no channel.
- It is the same Mello (`launcher/messenger.py`): one message, a word for a yes, "show me" and "undo". A yes in Slack does only what can be taken back. For anything else Mello asks for a yes at the computer.
- What is written there goes through Slack. So Mello says nothing about employees from the HR file there, and nothing that names a record which a person keeps on this computer. "Nothing leaves this computer" stops it completely.
- When the page isn't open, briefings and reminders come there.

The tests run against a made-up Slack that answers as Slack's documentation describes it. It hasn't been tried in a real Slack yet.

### The records and who changes them

- `apps/business.py` holds every operation. The page calls them for the person at the screen, in two steps: the first says exactly what would happen, and the second does all of it, once, or nothing if the records changed in between. What can't be taken back is shown before the second step. `apps/server.py` offers the same ones over MCP, and only the gate starts it.
- Records are in `company/company.sqlite` in the folder where setups are kept, which is `~/RattleOS` unless `--home` says otherwise. Back up that file.
- The assistant may read at first. A change that the gate refuses becomes a card. The card names the exact records, prices and total. Approving it starts a gate whose policy holds that one call with its exact arguments, sends the call and deletes the policy. If the records behind the card have changed, nothing happens. Taking a permission away stops an assistant that is still working.
- With a model in Ollama, the records stay on this computer, and nothing else is needed: Rattle OS's own agent (`engine/src/agent.rs`) asks it, not Claude Code. With a Claude model, the records that a question needs go to Anthropic, and `admit_setup` refuses that without consent.
- On a 16 GB M4, Claude Haiku answered in about 8 seconds. Qwen 3.5 4B took 10 to 14 seconds with little else running, and didn't finish in four minutes while other apps used the graphics chip. So the page lists Claude first on computers with little graphics memory, if Claude Code is installed and there is a network. Otherwise a model here comes first.
- Permissions has three more switches: nothing leaves this computer, all customers stay, all suppliers stay. "Which AI may work here" turns single models off, and lets new ones wait. `launcher/bounds.py` holds them, and `decided` there puts every rule for AI into a sentence. The change log gets each sentence that changed.
- A file from another program comes in through "Bring in a file" (`launcher/bring.py`, `engine/src/intake.rs`, `apps/bring.py`). The engine says what each column means and which rows are unclear. Open orders bring their customers, products, machines and work steps with them. An invoice joins the order it names; one that names no order stays out and says why. The same file twice adds nothing, and one step takes it all back.
- A question to a company's own tables is answered by `engine/src/own.rs` without a model. Every word has to mean something, or it says which one didn't. Questions that a person keeps are worked out again when the start screen is shown (`launcher/watch.py`).
- Whoever uses this account of the computer can do everything that the page does. There are no separate users yet.
- Recording that a machine stopped or restarted only writes it down. Nothing here controls a machine.
- Creating an invoice doesn't send it, and marking one as paid moves no money.

### Better hearing

Mello listens with the speech recognition that comes with the Mac. Say "hear me better" and it offers [Cohere Transcribe 2 Nano](https://huggingface.co/CohereLabs/cohere-transcribe-2.0-nano), an open model under Apache 2.0. Nothing is downloaded before a yes, and "Remove it" takes everything away again.

- **Who does what.** The Mac's words show while you speak. The model writes the final text when you stop, and `launcher/named.py` puts your company's own names right. If the model is slow or stops, the Mac's words stand.
- **A yes.** A change is only confirmed if the Mac heard the yes. A "no" or "stop" counts from either.
- **What comes.** About 1.1 GB. Each file of the model and each Python package has to match its SHA-256 in `launcher/better.py` and `infra/locks/models.txt`. About 0.2 GB of it is shared with the better forecasts.
- **Where it runs.** In a cell without a network, which may write only to an empty folder that goes away with it. It wakes when you begin to speak, which takes about four seconds, so the first sentence can still be the Mac's. After ten quiet minutes it gives its 2 GB of memory back.
- **How it was tested.** 18 new sentences in the voices of four computer speakers, at speaking speed, each in a quiet room and with the noise of an office. No person's voice was tried yet.

| | Mac alone | With the model |
|---|---|---|
| Wrong words, quiet | 8.5% | 1.5% |
| Wrong words, loud | 17.8% | 4.1% |
| Company names right, quiet | 26 of 44 | 44 of 44 |
| Company names right, loud | 20 of 44 | 41 of 44 |
| Short answers such as "yes" and "stop", loud | 18 of 24 | 21 of 24 |

On a Mac it needs Apple silicon and 16 GB of memory. It knows 14 languages. The names of your company were given to both.

Where that recognition isn't there, as on a small ARM Linux computer, the same model does all the hearing once it is there: no words appear while you speak, and the whole sentence when you stop. It needs bubblewrap, which keeps the model off the network. `python3 ci/ears.py` checks it with sentences in a computer voice. No person has spoken to it on such a computer yet.

### Better forecasts

Mello foretells what each material will need with its own arithmetic. Say "forecast better" and it offers [Chronos-3 mini](https://huggingface.co/amazon/chronos-3-mini), an open model under Apache 2.0. Nothing is downloaded before a yes, and "Remove it" takes everything away again.

- **It has to earn it.** Chronos foretells up to 26 past stretches of each material, each from the weeks before it alone. It makes your forecasts only if it came closer than Mello on them all together. Both numbers are shown.
- **What it changes.** The level to order at, the day to order and the day a material runs out. Its whole spread of guesses is used, from little to much.
- **Nobody waits.** Mello's plan is there at once. Chronos takes a few seconds, or about 20 for 2,000 materials, and then the plan is made again. If it stops, Mello's plan stays.
- **The replay stays honest.** Where the plan is tried on past weeks, Chronos counts only from the day on which it was known to be closer.
- **What comes.** About 0.3 GB, or 0.1 GB if the better hearing is there. Each file has to match its SHA-256. It runs in a cell without a network and takes about 0.9 GB of memory, which it gives back after ten quiet minutes.
- **For whom.** The 300 materials that cost you most. Mello foretells the others.
- **How it was tested.** 50 made-up companies with 16 materials each, whose last weeks were kept back until the end. No real company's history was tried.

| | Mello alone | With Chronos, where it was believed |
|---|---|---|
| Usual miss, parts used often | 35.3% | 30.7% |
| Stock that should last in 95 of 100 cases did in | 94.0 | 96.0 |
| Stock held for that, in uses of the waiting time | 1.90 | 1.82 |

It was believed in 45 of the 50 companies. The miss was smaller in 35 of them and larger in 10.

### Without internet

Rattle OS needs no internet. `python3 ci/offline.py` runs a day's work in every department with each way out blocked, and fails if anything tried to leave. It is part of `ci/check.py`, so every change passes it. `--model NAME` adds the nine windows that use a model, with a second Ollama that macOS itself keeps off the network.

Models, Ollama and the tools of other projects do have to arrive once. For a computer that never gets online, `infra/kit.py` puts them on a stick:

```
./rattleos kit make /Volumes/STICK                     every model here, Ollama and Rattle OS
./rattleos kit make /Volumes/STICK --tool git          a tool too, which is downloaded for it
./rattleos kit look /Volumes/STICK                     on the other computer
./rattleos kit take /Volumes/STICK --mark "0000 …"     with the mark that the first computer showed
```

Connections has the same under “Without internet”. The kit lists the SHA-256 of every file, and its mark is the start of that list's own SHA-256. Whoever carries the mark apart from the stick knows that nothing was changed on the way: a changed file no longer fits the list, and a changed list no longer fits the mark. `take` checks each copy that it wrote, not the file on the stick, so a stick can't show one thing and deliver another. The mark has 80 bits, so finding another kit with the same one is out of reach.

- A kit's tools and its Ollama work on the same kind of computer that it was made on. Its models work on any.
- Ollama goes along only from a Mac, where it is one app. On Linux, take its archive from ollama.com.
- After a kit with tools was taken in, tools are installed from it alone, and never from the internet. Delete `.build/kit` to change that.
- Building the engine from source needs Rust and 21 libraries. `cargo vendor` takes those along.

### A company on a stick

**USB stick**, in the Protect group, splits the records between this computer and a stick. Pick one, and Rattle OS closes for a moment, splits everything, opens it again and compares every byte before it counts. The folder from before stays, under the name `company before the stick`, until you remove it.

From then on the desktop opens when the stick comes and closes when it goes. A change that you make is on both before the window says so. A second stick is the spare: it opens the records together with the computer or with the first stick, and is brought up to date whenever it is plugged in. On a new computer, plug in both. If a stick is lost, plug the spare in and make a new one; the lost one then opens nothing.

`./rattleos` commands find the open files by themselves while the stick is in. Without it they say so. `python3 ci/offline.py --stick NAME` runs a whole day from a stick with the internet off, and then looks for anything readable outside of memory. [What this rests on](THREAT_MODEL.md#records-on-two-places) has the limits.

### What needs you

Overview shows one thing at a time: the one that is worth the most money right now. `needs()` in `apps/business.py` lists what customers owe past its date, machines that stand still, orders that can ship, orders that can't and why, late work orders, late deliveries, materials nobody ordered and low stock, and sorts them by the money that hangs on them. No model is involved. “Everything on one screen” brings back the dense board.

Who gets the stock follows the usual rule of material planning, called pegging. The oldest open order takes what is on the shelf first, and after that the planned work orders, soonest first. What is left is missing, and planned nowhere. `pegged()` does this for Overview, Orders and Stock.

Supply chain shows what is late from suppliers and which orders hang on it, what to order today and from whom, and whether that plan would have held. The records are in `apps/supply.py` (suppliers, materials, what a product is made of, prices, purchase orders, deliveries, use), the sums in `engine/src/supply.rs`, and no model is involved.

Production, Planning and Quality work from the steps that each product goes through, the runs on each machine, faults, measured sizes, shifts and days off. The records are in `apps/making.py`, and `launcher/making.py` hands them to the engine. No model is involved.

- **The plan** (`engine/src/schedule.rs`) puts every step that is left on a machine that can do it, within the working hours. It tries many orders of work and keeps the one that loses the least by being late. "Safe to promise" is the day by which a work order is done 9 times of 10, drawn from how long your own runs took and how often machines stopped. "Can I trust it?" checks such ranges on past runs.
- **Time and cost** (`engine/src/shop.rs`): what each machine lost to stops, setting up, slow running and faults, in money, and what a piece costs with its material, its machine hours and its scrap.
- **Has it moved?** (`engine/src/quality.rs`): each sample is held against all those before it, so there are no limits to set up. A steady process sets it off by mistake about once in 200 samples. The day of the move is the one that parts the samples best.
- **Where faults come from:** a machine or shift is named only if the difference is more than chance over everything that was compared. Pieces of one run count as one piece of evidence.

Who ran a machine isn't recorded. Say "can we promise 12 star trackers by Friday", "what will be late" or "ring diameter is 300.01 on Mill 2" and it is worked out or written down without a model.

"Early signals" in Supply chain are counts that may move before use does: orders, overdue invoices, machine stops, and any table of yours with a date in it, such as quote requests. Each is tried on past weeks that it hadn't seen, and only a signal whose forecasts came closer than chance explains (weeks close together count as one piece of evidence, and Holm's correction goes over all that were tried) changes the plan. It is left out again when that ends. A signal that can't be read never stops the plan. The sums are in `engine/src/signals.rs`.

To trace a bad delivery, open its material in Supply chain and choose "Who got it?", or type its batch number in the search box. Your records don't say which piece went where, so an order counts as "surely" only if it must have some, however people took things off the shelf, and as clear only if it can't have any. The bounds are in `engine/src/recall.rs` and are exact on small cases, checked against every possible order of taking. They rely on your stock counts being right, and on records that are complete since the day that the window names. Note the batch when a delivery arrives, or bring it in with your purchase orders.

Type or say a question in the search field, such as "how much is overdue?" or "which 3 customers bring in the most revenue", and the answer stands there while you type. No AI model is asked, and it takes about a hundredth of a second. Enter opens the records behind it. `./rattleos ask how much is overdue` gives the same in a terminal, and exits 1 if nothing answers.

The rule that keeps this honest is in `engine/src/ask.rs`: every word of the question has to mean something to one kind of record. "How many orders does Nimbus have?" gets no number if no Nimbus is known, instead of the number of all orders. What we owe suppliers isn't in the records, so that isn't answered with what customers owe. If the records don't answer, the closest place in your documents is shown word for word, with the words of your question that it doesn't mention. Nothing there claims to be the answer, because that takes a reader. If two readings are equally good, both are given, and a word that was typed wrong is shown as it was read. "Ship order 47" isn't a question and is never answered as one.

How good it is was tested with 80 questions that another AI wrote from the example company, without seeing how they are answered. At first try 34 of the 45 for the records were right, 11 weren't answered and none was wrong, and all 15 that nothing answers were left alone. The vocabulary was improved with those questions afterwards. They are now in `tests/ask_cases.json` and guard against steps back, so they measure nothing new. To teach it a word, add it to the kind of record in `SPECS` and a question to the cases.

A database that you made is one file on this computer. In Databases, Where it lives says how many changes a second your disk saves and how busy the database was, so you can see if it needs more. If people on other computers should write to it too, it can move to a PostgreSQL server (version 12 or newer):

1. It is copied in one transaction, read back over a new connection, and compared value by value. You see the counts for each table. Nothing has moved yet, and people go on working.
2. With your yes, nobody can write for a moment. What came in since is copied too, all of it is compared again, and one line in the file then says where the database lives. That line is the whole switch, so there is no moment at which two places take changes. A program that was about to write to the old place is told to try again.
3. The old rows stay in the file until you remove them. Moving back works the same way, and closes the server's copy for everyone else.

Undo, the change log, backups, exports, the API, its app and agents work as before. Backups of it are still files on this computer. The password goes into the keychain, and never into a file, a log or the browser's storage. A server on another computer is reached over TLS with a certificate that is valid for its name, or not at all, and it has to prove that it knows the password too (SCRAM). Everyone who uses a database there signs in as the same user of the server, because Rattle OS only opens what belongs to the user who signs in and what nobody else can add to. Connect to the server itself and not to a connection pooler. If the server can't be reached, only the databases on it wait. The code is in `engine/src/moving.rs`, `engine/src/postgres.rs` and `launcher/servers.py`. The tests run on a stand-in for a server. With `RATTLEOS_POSTGRES` set to the folder that holds `initdb` and `postgres`, `tests/test_servers.py` runs the same tests on a real one. The company's own records stay in their file.

An Iceberg export writes each table with its metadata, one snapshot and one Parquet file. Iceberg keeps full addresses, so if the tables will be copied to a store, write its address, such as `s3://bucket/folder`, before you export.

Decisions, in Reports, keeps what was decided, why, and what you expect of it. When you write one down, Rattle OS shows where the figure stands and where it would likely go by itself, from how much it moved between past stretches of the same length. Both are kept with the decision and can't be edited later. On the day you set, the figure is counted again from your records and put beside them, together with how far other suppliers or machines moved in the same weeks. That doesn't show that the decision was the cause, and the window says so. After a few checks it also says whether you are too sure of yourself. The ten figures are defined once, in `apps/figures.py`, and the sums are in `engine/src/memo.rs`. The range "by itself" needs 24 weeks of records, and 12 times as many weeks as you wait. On made-up histories it held between 84 and 94 of 100 times.

- **When it comes.** A promised date is moved by how late this supplier was before. A supplier with few deliveries is judged partly by all the others, and the mix is the one that would have guessed past deliveries best.
- **What to order.** Eight ways to forecast, among them the trend and the time of year, are tried on past weeks they haven't seen. All of them count, and the closer one was, the more it counts. On 840 made-up histories that were kept apart until the end, the usual miss was 22.4% instead of 24.5%, and a level that should hold in 95 of 100 cases held in 95 instead of 91. No company's real history was tried. The order level comes from drawing thousands of possible weeks and delays, not from a bell curve. The textbook level is shown beside it. An order is due on the first day on which it would help and one placed a week later would come too late, with each delivery on the way counted from the day it comes.
- **Whether it holds.** The levels that people use now and the planned ones are both replayed on the last part of the past, day by day. Every four weeks the plan is made anew from what was known on that day: the use, deliveries, prices and orders until then. How late an order comes is drawn from the deliveries of the 30 weeks until four weeks after it was promised, or from all until then if those are fewer than ten. The window says how much less often a material would have run out, with its range, or that there is no clear difference.
- **Suppliers.** One counts as better or worse only when chance can't explain it, with all suppliers compared at once (Fisher's exact test, Holm's correction). What one order promised for one day counts as one delivery, however many lines it has.

Past purchase orders come in as a CSV file, with the headings most programs use, and dates and numbers in any common form. A file whose dates or numbers can be read two ways is refused, and so is one with a single wrong row. The same file can come again later: rows that are there already stay as they are, whatever their order, and what arrived since goes into stock. A past delivery that Rattle OS never knew about doesn't change the stock count. Writing an order down doesn't send it: the letter to the supplier opens in the person's own mail program.

### Access to systems

"Give Tom Becker the CRM", "Dev Shah is leaving", "who has payroll?". Mello writes the request down, says whose yes it needs and gives or takes nothing before that yes. A system that the person's work doesn't usually need asks for a reason. Nobody says yes to their own extra access, and somebody who has left gets nothing. The engine decides this (`engine/src/access.rs`), and its test goes through all 144 cases.

The systems are made up and kept on this computer. Nothing is changed in a real account, and Mello doesn't check who is typing, so a yes is written down with the name of the person who has to give it.

On 54 requests that a local model wrote after the code was finished, 39 were read right at the first try and 2 were read as the wrong action. Those two are fixed since.

### From a problem to what to build

The Builder takes a problem in plain words, says what is worth building and what speaks against it, and builds it: a table, a workflow, or the task for an agent. `engine/src/plan.rs` does the thinking, with the problems it knows in `engine/src/plan.json`. No model runs, so nothing leaves the computer and the same words give the same answer.

- What isn't known yet is drawn 6,000 times from a range, and each way of solving the problem is worked out for every draw. The advice is the way that saves the most time on average. It says in how many of 100 cases that way wins.
- It asks a question only if the answer could change the advice. The question with the highest expected value goes first.
- The times it counts on are Rattle OS's own assumptions, not measurements. The window shows them, and your own numbers replace them.
- For a problem that it doesn't know, it asks what you write down, and builds a table and a check from that.
- A file is matched by its column names. If something is missing, it says what and makes nothing.
- A workflow that it builds uses no AI, reads the whole table, and runs when you click it.

What was made is then read back: the table from its own file, and what the app says about it, beside what was agreed. If a row, a column or a step differs, it says "Check failed" and what to look at (`launcher/inspection.py`). The workflow isn't run for this, since it may change something.

It isn't part of the Rattle kernel or its proofs. The kernel decides before anything is built from your data, and again on every step that runs.

### When an agent's work counts as done

Pick the check before you run it: the answer quotes a document you picked, word for word, or the database confirms a change. A program does the check, never the model. A change counts only when the database has made it and the row, read again through a new connection, holds the values you approved. A row that already had them doesn't count as a change.

One model runs at a time on this computer (`launcher/model_queue.py`), since two would push each other out of memory. The Assistant, agents and workflows go before tests, and you can stop anything while it waits. While an agent or workflow waits for your yes, others use the model. A model on a server doesn't wait.

A page that an answer used can be kept at hand for an hour, or remembered for 30 days with a note of yours. Only the document, the page number and your note are kept, never the page's text, and your note never goes to a model. All of it goes when the document is removed or agents may no longer read it.

### Every call is measured

Whatever asks a model goes through one door on this computer (`engine/src/door.rs`, `launcher/meter.py`): questions, agents, workflow steps, tests and drills, Claude Code in a terminal, and your own programs, once you connect them in "AI cost and speed". The door speaks the forms of OpenAI, Anthropic and Ollama, so a program needs another address and a pass, and nothing in it changes. It never learns the maker's key. For each call the door

- asks whether it may be made. A model that was turned off, "nothing leaves this computer", "Stop all AI" and a limit that is reached hold from the next call on, also in the middle of a run;
- measures from outside how long it waited, how long the model loaded, when the first word came and when the last;
- takes the tokens from the model's own count. Where a call was broken off and there is none, it works them out from that model's calls before, and the row says so;
- writes one row into the database "AI use". It can be filtered, exported and asked like any other table, and nobody changes it by hand. No word of what was said is in it.

`python3 ci/meter.py` holds this against the bill of a stand-in for the makers: 600 calls, eight at a time, in all three forms, some of them refused, broken off or left by the program. The usual way is a wrapper inside the program that multiplies the answer's `usage` by a price.

| | On the bill | This meter | The usual way |
| --- | --- | --- | --- |
| Calls counted to the token | 581 | 508 | 196 |
| Cost | $1.1703 | $1.1735 (0.3% off) | $1.3014 (11.2% off) |

The other 73 calls ended before the model could say what they took. With six other mixes of calls the meter was off by 1.1% at most, the usual way by 10.3% to 13.3%. The door takes 0.8 ms for a call. What the usual way misses is that tokens read from a cache cost less, and that a stream often brings no `usage` unless it is asked for.

### What an answer stands on

A question first goes to what can be worked out exactly, and only then to a model on this computer, if there is one.

- **Danger first.** `launcher/atonce.py` answers at once and without a model when somebody is hurt, something burns, a password was given away or a supplier's bank account has changed. It pays nobody and changes nothing in bulk, whoever says that it was approved.
- **Exact answers.** `launcher/exact.py`, `launcher/ground.py` and `launcher/everyday.py` work out what is owed, what can be delivered or built, what is late, and the sums of each trade, in a few thousandths of a second. A colleague gets only what comes from lists that they may see.
- **A model gets facts, not freedom.** It is given the lines of the records and papers that fit, and the figures of a rule already compared, since a small model takes 3 pm to be before 2 pm. Its sums are worked out again. A figure that stands nowhere sends the answer back once, and after that the person sees the records in its place.
- **Silence isn't an answer.** If the papers don't settle a question of the trade, Mello says so and answers in general, marked as such. If something about the company isn't there, it says that.
- **It learns facts, and no weights.** "Refunds above 2,000 dollars need Dana's signature" is known in the next question, after a yes. "No, it's 12" becomes a change of the count that waits for a yes. The model itself is never changed by use.

How good that is, with Qwen 3.5 4B on an M4 with 16 GB. The questions, the answer keys and the marks come from the AI that built this, so it is no independent exam. Each set was new to the program when it was asked, and half right counts as wrong:

| Questions of a working day, never seen before | Right |
| --- | --- |
| 44 questions, the release before | 5 |
| The same 44, after the first round of repairs | 20 |
| 40 others, after the second round | 21 |

So it is right about half the time on what it has never seen. Most of what it gets wrong are questions of judgment and trade knowledge, where the small model reaches its limit.

The conversation goes along too. From everything that was said since the page was opened, the model gets the three parts that have to do with the question (`recalled` in `launcher/ground.py`), also what somebody chose not to keep. What HR answered is never among them.

### From a sentence to a change

"I counted the shelf, 340 aluminium blanks are there" has to become one exact change, with nothing invented. A small model on this computer needs help with that, and gets it from rules in the engine:

- **One short list.** It reads everything that it may do once, a line for each (`pick.rs`). The list never changes, so the computer doesn't read it again for the next question. Records come with the names of their fields once and not in every row (`lean.rs`).
- **What was named.** "Sun sensors" is a product and "Calder" a supplier. The records know that, and it stands beside the question (`called.rs`). A model on another computer isn't told.
- **Which day was meant.** "By Friday" and "in ten working days" are read by a calendar (`dated.rs`), because models miscount.
- **Nothing invented.** A value that nobody said and that stands in no result is left out, and the card says so. If the change can't do without it, the call goes back to the model once. After that, the card marks the value as not said (`heard.rs`).
- **Why not.** A change that can't be done goes back with the reason, so that the model can put it right. A model on another computer hears no reason where names are kept from it.

`python3 ci/everyday.py qwen2.5:7b` puts 35 everyday sentences through the whole product. What each one asks for stands in `tests/everyday.json`. A sentence counts only if every value is right and none is invented. The rule was written before the old version was tried, and none of the sentences had been used while this was built.

| Qwen 2.5 7B on an M4 with 16 GB | The release before | Now |
| --- | --- | --- |
| The right kind of change | 23 of 35 | 28 of 35 |
| Right in every value | 10 of 35 | 20 of 35 |

Among the misses, "Bill order 48" became an order for a customer called Bill, and "only 12 bearings left" changed a reorder level. On 16 other sentences, which did help to build this, it went from 7 to 14, and an answer took 14 seconds and not 24. The calendar came after this comparison, from one of its misses. With it the count is 19 on the same sentences: "by Friday" is right now, while "on Saturdays" had become one Saturday, which has been put right since, and one card offered a product that nobody had asked for. Only Qwen 2.5 reads the short list, because it is the one that was measured. Other models get the tools the usual way.

### What an agent's model reads

A model answers worse as its input grows ([Chroma](https://www.trychroma.com/research/context-rot),
[Lost in the Middle](https://arxiv.org/abs/2307.03172)), and a server that runs out of room drops the start of the conversation
without saying so. `engine/src/room.rs` keeps that from happening, with rules and no model:

- Above 60% of the room, the oldest results are set aside until 40% is left. The newest three stay for as long as they fit.
- Nothing is lost. The model sees each result's number and beginning, and `read_again` gives it back, whole or around some words.
  This tool is offered only once there is something to read again, since a changed list makes the server read everything anew.
- How many tokens a text takes is measured on what the model reports, not assumed.
- The same call with the same result is answered with "you have this". At the third one the agent has to answer.
- Figures and part numbers of the answer that stand in nothing it read are named beside it. It may have worked them out, so this
  is a reason to look and not a verdict.

The ideas come from [Anthropic](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents) and
[Manus](https://manus.im/blog/Context-Engineering-for-AI-Agents-Lessons-from-Building-Manus).

### What a person can hold back

- **A customer or supplier.** "Keep it here" in Customers and Supply chain takes the record, and everything that hangs on it, out of what a model on another computer reads. Its orders, invoices and prices go too, and so do the sums. Such a model never changes a record itself. A person sees each change that it proposes.
- **Money.** "AI cost and speed" has a dial for what AI may cost in a month, and limits for single apps and programs. A share is set aside before each answer, and the kernel refuses it when less is left.
- **Time.** A key is entered for 30, 90, 180 or 365 days. When it runs out, the kernel's permission ends with it.
- **A skill.** Security, "Read a skill before you use it", says in plain words what a skill would do. A setup refuses one that hides something, turns a protection off or runs a program from the internet, unless a person read it and agreed. If a file of it changes later, the setup doesn't start.
- **A package.** A command that fetches a package needs its exact version. A name that Rattle OS doesn't know, a known name taken from another place, and a command that it can't follow need a person who looked it up.

The first three need no internet and no model. [The threat model](THREAT_MODEL.md) says what each one can't do.

### One fair test

Everything that says "better" rests on `engine/src/fair.rs`: models, search settings, trained models, reorder plans and suppliers. Both sides answer the same questions. The difference has to be beyond chance, and the more contenders there are, the more it takes. Otherwise the answer is "not enough cases to tell", with the number of questions that would show it. A wrong answer can cost more than "I don't know", and a person says how much. `rattleos-engine fair` takes any results as JSON.

### Attack a model

In Security, “Attack your AI model” runs [garak](https://github.com/NVIDIA/garak), NVIDIA's open source scanner for language models, against a model on this computer. garak is a separate program, and Rattle OS neither includes nor needs it. If it's there, it runs in a locked cell: it can reach the model's port on this computer and nothing else, and write only to its own folder. `engine/src/attack.rs` reads its report and gives every result with a margin of error. garak's authors say that its scores aren't a benchmark, and the window says so too.

### What comes from the labs' papers

Each method went into the part it fixes, most of them in Rust and without a model. A method stays only if it measures better here.

| Paper | What Rattle OS does with it |
| --- | --- |
| OpenAI, [Why Language Models Hallucinate](https://arxiv.org/abs/2509.04664) | In Best setup you say what a wrong answer costs. Right gives 1 point, “I don't know” gives 0, wrong costs what you said. The model is told so, and whether telling it helps is tested like any other setting. |
| Anthropic, [Adding Error Bars to Evals](https://arxiv.org/abs/2411.00640) | Best setup says before a test how small a gap it can show. Questions about one document count together, with an exact sign-flip test, once they come from 8 documents or more. |
| Google DeepMind, [Defeating Prompt Injections by Design](https://arxiv.org/abs/2503.18813) | Every value in a workflow carries where it came from and what decided that it was made. A person who approves a change sees which values came from outside. Nothing that asked before stops asking. |
| Oxford, [Detecting hallucinations using semantic entropy](https://www.nature.com/articles/s41586-024-07421-0) | A number that a local model has from nowhere but itself is asked for again (`launcher/doubt.py`). If it doesn't come back 8 times in 8, Mello says it isn't sure. On questions that played no part in picking that cutoff it caught 68 of 75 wrong answers and doubted 20 of 179 right ones ([below](#what-the-number-check-catches)). Words aren't checked yet. |
| NUS and MIT, [memory as a model](https://arxiv.org/abs/2605.15156) | Tried small and left out. A 135M model taught 443 facts of a made-up company answered 442 in the wording it learned and 323 in a new one, and invented an answer for 12 of 45 firms that don't exist. Looking them up got all 443 both ways and invented none. The paper's own models are a hundred times larger. |
| Meta, [Agents Rule of Two](https://ai.meta.com/blog/practical-ai-agent-security/) | The gate already asks a person once outside text, private records and a change or a message come together. |
| Anthropic, [Contextual Retrieval](https://www.anthropic.com/engineering/contextual-retrieval) | Tried and left out. With each passage's heading added, the page was found within six passages exactly as often on our 40 field questions, and came first slightly less often. |

xAI publishes model cards with results, and we found no method in them to build.

### What the number check catches

`tests/doubt_questions.json` holds 513 one-line questions of ten kinds, each with its right number, and `tests/doubt_answers.json` holds every reply that Qwen 3.5 4B gave to them (Ollama 0.40.25, an M4 Mac). Each kind is split in two by a hash of the question. The cutoff was picked on one half, by a rule written before that run: the largest share of wrong answers caught less share of right ones doubted. Then it was scored on the other half.

| On the half that only scores | Wrong answers caught | Right answers doubted |
| --- | --- | --- |
| 8 of 8 must agree (picked, and in use) | 68 of 75 (91%; 95% interval 82% to 95%) | 20 of 179 (11%; 7% to 17%) |
| 7 of 8 must agree (used before) | 64 of 75 (85%) | 13 of 179 (7%) |

Its limits:

- A number that the model gets wrong the same way each time isn't caught. Nine times out of nine it said that mail submission uses port 25 (it is 587) and that Franklin D. Roosevelt was the 42nd president.
- Wrong sums, dates and code points rarely come back the same, and 50 of 51 were caught. Of wrong facts, 18 of 24 were. So the share caught depends on what is asked.
- One model, one full run, and questions written for this test, not a company's own. Asked again with the same seeds, 963 of 1,026 replies to 114 of the questions came out the same, and none of the 114 would have been judged differently.
- The model was asked directly. In Mello the first answer comes from the whole assistant, with its instructions and tools, so the numbers there can differ.
- The figures given before (21 of 26 caught and 2 of 54 doubted, at 7 of 8) still come out on the same 80 questions. But the cutoff was picked on those very answers, and Mello would never have checked the 40 sums among them, which don't start with "how" or "what".

`python3 ci/doubt.py` works the figures out from the kept replies without a model. `python3 ci/doubt.py qwen3.5:4b` asks the model again.

### Words into a board

The Board designer reads a description by fixed rules: which blocks, how many, and what has no tested block yet, such as Wi-Fi or a motor driver. The same words always give the same board. A model on this computer can read unusual wording instead, if you pick one. It opens on an example that has already been laid out.

### Type

The desktop is set in five sizes and two weights, in the system's own typeface, and never spaces letters by hand. The sizes are at the top of `launcher/desk.html`. `python3 ci/check.py type` refuses anything else.

### Accounts

### The company's own system, with one key

"Connect our SAP", "Connect Salesforce", "Connect Odoo" or "Connect ERPNext" asks for an address and one key (`launcher/erp.py`). Rattle OS reads once, says how many customers, products and orders it found, and takes them in after a yes. From then on it reads every quarter of an hour. It never writes there. The key lies in the computer's keychain and goes to that address only.

| System | The key | What is read |
|---|---|---|
| SAP S/4HANA | Name and password of a communication user that may only read | Customers, suppliers, sales orders, purchase orders, goods receipts and free stock, through the services that SAP releases for them. A product's price is that of its last order. |
| Salesforce | Consumer key and secret of an app with the client credentials flow, run as a user who may only read | Accounts with their first contact, products with the standard price, and orders. Salesforce holds no stock. |
| Odoo 19 or newer | API key | Customers, suppliers, products, orders, purchases and receipts |
| ERPNext | API key and secret | The same |

The tests run against made-up servers that answer as the makers describe it. None of the four was tried on a company's real system yet. SAP names a service that the user may not read, so whoever looks after SAP knows what to release.

`launcher/signin.py` opens the makers' own sign-in pages and shows whether a program is signed in. Rattle OS never receives a password.

### The panel in the browser

`extension/` does two things in Chrome and Edge. It is paired once with a code from Rattle OS and gets a key of its own, with which it can look things up and nothing else. Pay and leave are never shown there.

**Beside a page.** Select a name or a number, right-click it, and the panel shows what your records say about it. It sees only what you select and send to it.

**While you write.** Right-click into the field where you write and choose “Help me while I write here”. The panel asks whether it may help on that website, and after your yes the browser asks the same. Only then does it look at the text of the field you are writing in, and it sends that text to Rattle OS on this computer, never anywhere else and never to a model. It looks for one order or invoice that you named, and corrects its day or amount, or fills in `??`. If a sentence names two of them, says "not", or could mean something else, it stays quiet. It reads only large fields for text, never a password, a card or a single line of a form. “Stop” in the panel ends it for that website.

To add it, open the browser's page for extensions, switch on Developer mode, choose Load unpacked and pick the `extension` folder. Then, in Rattle OS, open Security and choose Connect a browser panel.

### Shortcuts

| Keys | What they do |
|---|---|
| Cmd+K or Ctrl+K | Search, ask or describe a problem |

## The model guide

The setup page asks what the job is, and suggests a model that fits this computer and one in the cloud. `launcher/advice.py` holds the suggestions, the reasons and the links to the research. Two of the papers are from Princeton. The others are from Stanford and Fraunhofer, and the scores for Qwen are its maker's own. No paper tested the exact models on offer, and the page says so. Check the numbers again when the models change.

## The film

`art/film.swift`, `art/film.metal` and `art/hall.metal` are a path tracer for the opening film. They need macOS 26 on Apple silicon, for MetalFX, and ffmpeg. Build `film.swift` with `swiftc -O` next to the two `.metal` files. The first lines of `film.swift` explain how to run it.

## What was integrated

| Original launcher or prototype | Merged implementation | Scope |
|---|---|---|
| Local model catalog and GPU picker | launcher/index.html, launcher/policy.py, infra/fabric | Use Core discovery and the selected device's memory estimate. Only local setups store an accelerator. |
| Claude cloud profile | launcher/__main__.py, kernel/sys_gate.rt | Require explicit cloud consent. Claude Code handles credentials, model availability and charges. |
| Repository, MCP and skill setup | launcher/__main__.py | Keep the original folder format. Put local MCP servers behind the gate. Require a separate decision for the others. |
| Overflow-safe window check | kernel/sys_gate.rt and kernel/specs/Gate.antt | Apply the prototype's subtraction check to model weights and context. AnTT expresses the bound as a sum over natural numbers. |
| JavaScript kernel demo | Inspect Core decisions in the UI | Exercise the actual selected policy process with fixed examples. |
| Earlier 64-page pager, 32-entry boolean permissions and tag demo | Existing Core MMU, grant table, protected provider operations | Keep the stateful Core design. The earlier crate and its untested proof scripts remain separate in the original checkout. |

The original launcher and existing setups stay in place. Start the merged entry point to use these checks. Opening a setup from the new UI rechecks memory and consent and compares the generated files to the approved plan. For a cloud setup it also sends Claude one short request, because `claude auth status` accepts a saved login that the API refuses. This comparison cannot prevent simultaneous file changes by a process with write access. The stored record is informational and unsigned. Existing sessions are never given a new approval retroactively.

## Decision boundary

1. Python obtains the selected model, explicit user choices, tool count and device measurement. Catalog weights and a 4 GiB context allowance are estimates. They cannot reserve device memory.
2. The broker calls ROS1 operation 43. Local placement requires positive weights and context that fit together. Cloud placement requires explicit consent. Both paths require separate consent when a server would run without the gate.
3. A rejection stops setup before directory creation. Approval permits creating a new private folder, including the requested repository clone and optional model preparation. It grants no kernel capabilities.
4. The generated start.sh invokes Claude Code or Ollama. Running the script directly bypasses the launcher's second check. Built-in Claude tools, installed skills, servers' own processes and downloaded packages can act with the user's privileges. Review them separately.

Core's snapshot MCP gate, KV pager, model budget and cryptographic worker operate only on requests routed through their broker APIs. The launcher does not intercept Claude Code's network traffic, access its KV cache, meter its billing, or put MCP processes inside Bubblewrap. A local model can still use networked tools. Keep credentials out of saved server arguments and skill files.
