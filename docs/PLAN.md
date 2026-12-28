# The plan

[Second collection of 36 voice notes](VOICE_NOTES.md) maps later requests to these parts and their acceptance tests. The two collections use separate numbering.

35 notes and the requests before and after them, merged into one design. Numbers in brackets are note numbers. The figures, formulas and sources are in [PLAN_FACTS.md](PLAN_FACTS.md).

**The idea in one line:** people say or click what they want, RattleOS prepares it, the Rattle kernel clears it or refuses it, a program checks the result, and the company learns from what really happened.

## Rules for every part

1. **Works without the internet and without any AI model.** Downloads happen once, after a yes. Each feature is tested with the network off and all models off before it is called done.
2. **Nothing acts until it's cleared** [13]. One word everywhere for "the kernel allowed it". It means "follows the rules", never "is a good decision", and never "delete".
3. **Right first** [30]. In every comparison a wrong answer scores below zero and "I don't know" scores zero. Cost, speed and style count only among right answers.
4. **Measured, then switched on.** An idea from a paper stays off until it wins on the company's own data by more than chance. Correct for how many were tried.
5. **The simplest thing that works** [18, 20, 24, 31]: a rule before a model, one question before an agent, one database before five, one computer before a cluster. An agent is a choice, not an industry: it is one way to do a job, and it is suggested only when it clearly beats leaving the job alone, a table and a workflow. RattleOS says so where a person is about to set one up. (Done 2026-12-23: `CLEARLY` in `engine/src/plan.rs`, `simpler` in `launcher/agents.py`.)
6. **Keep an old habit only if it still helps** [35]. Act on the thing itself; don't make people write to a chat window.
7. **The look** [12]: one real object or photograph per window, one headline, one line, one main action, detail in a drawer. Color only for what needs a person. No emojis, icon-library look, glass, blur, orbs, dot grids, sparkles, bento boards, three-card rows, fake terminals, rainbow colors, hover motion, all-caps labels, or "It's not X, it's Y".
8. **Plain words** [5]: short active sentences, one instruction each, one meaning per word.
9. **Say what isn't proven.** "Proven" is only for what the Rattle proofs cover. Statistics are "tested".

10. **Two languages carry it.** Rattle for what has to be proven, Rust for what has to run. As models write more of the code, what is left to a person is saying what must be true and checking it, and that is what a proof does. Python and JavaScript stay for the glue and the page. No further languages. (Decided 2026-12-23.)
11. **Nothing is kept unless a person says so.** What was asked and answered lives in memory only. This is how it is built, not a setting that a company could forget.

## The parts

### A. Clearing: kernel, approvals and security [10, 13, 16, 26, 33]
Done on 2026-12-22, except encryption between computers and signed updates, which come with the second computer in step 7.
- An approval seals everything that will happen: every record, amount, date and side effect. Anything else is refused. The desktop's own buttons go through the same path.
- Rules per row, decided by the kernel. Keys that expire. A log where each entry carries the fingerprint of the one before.
- A spending limit per team, app and agent; the next call stops when it's used up.
- Skills and plugins: scan (own Rust check first, SkillSpector as an extra), show in plain words, limit in the locked cell, stop when files change.
- Encryption between computers and signed updates use a proven method and a quantum-safe one together (ML-KEM; a signature standard to be chosen). Methods listed in one replaceable place.
- The desktop runs only its own scripts, known by fingerprint. An offline list of known flaws. A package that nobody here knows needs one exact version and a person who looked it up.
- Decoys (done, `infra/decoys.py`, tested in `tests/test_decoys.py`): fake keys that no honest app needs, laid where only something that looks around finds them. One lies in RattleOS's own folder: using it on the desktop stops all AI. One lies in the private folder that each connected program gets for a run: using it in a call stops that run. A person can put a third in a folder they opened to AI. Each place has its own key, so its use also says what was read. They work offline and need no model. A person can see, change and take them back; an AI is told that its run was stopped, not why. Not noticed: a key that is changed before it is used, or one that a program sends over its own network connection. From Tracebit's test of AI attackers (facts file). Hiding games for an attacker to lose time on stays out: a decoy doesn't depend on an AI getting distracted.
- Each of the 20 holes in [10] has its own attack test (`tests/test_holes.py`), run before every release.

### B. One fair test for everything [4, 9, 11, 19, 21, 28, 29, 30]
Done on 2026-12-22 in `engine/src/fair.rs`. Models, settings, search methods, forecasts, reorder plans, suppliers and trained models use it. Agent parts and database choices join in steps 4 and 5, with corrections that people make as new questions.
One Rust module that all comparisons use: models, settings, search methods, forecasts, agent parts, database choices.
- Questions held back that no contender ever sees. Paired comparison with a margin of error.
- Confidence scored by surprise (log loss). Shaky answers go to a person.
- Loss in money: a person says what each kind of mistake costs.
- What counts as right is decided by records, totals and people's corrections, which the AI can't touch.
- A part of the harness that doesn't help is removed.

### C. Screens [12, 13, 14, 35]
- Overview opens with the one thing that needs a person, not a board of tiles.
- Point at an order, machine or number and say or click what should happen. The answer is the record before and after, then one yes.
- AI work shown like a tower's screen: running, waiting for you, done. Undo wherever possible; ask first only where it isn't.
- The Assistant becomes the record of what was said and done.
- "How clearing works" as one working figure, a lock with a pin per rule. It moves only when touched. `/anatomy` may draw it once its code has passed the skill check.
- Colors: done. The gray of a control cabinet, light and dark, with yellow only for what needs a person. The photographs are cut out, so they stand on either.
- Ten everyday tasks compared in [the timing report](KEYSTROKES.md). Operator times are predictions. Service times are measured. Keep both paths until first-time users have tested errors and speed.

### D. Company knowledge and search [7, 11, 17, 18, 22, 25, 27, 29, 32, 34]
- **Catalog:** every table, file and document with meaning, unit, owner, freshness and who may see it. Each number, such as "on time", is defined once.
- **Files on arrival:** type, dates, amounts and part numbers read by rules and linked to records; unsure values marked.
- **Search:** BM25 and query likelihood as contenders; HNSW, IVF-PQ or DiskANN only when size calls for it, with the share missed against brute force shown. Rights applied during the search.
- **Outline:** a table of contents from headings; read the whole section with the definitions and exclusions it points to; show the path.
- **Answers:** each sentence checked against its source; numbers, dates and names by rules. "The documents don't say" when nothing fits. A new version replaces the old one in search.
- **Connections:** follow links through records for recalls (done 2026-12-23: `engine/src/recall.rs`, `apps/recall.py`) and "who is hit if this supplier closes?" (done). Findings such as a shared bank account are "worth a look", shown only to people allowed to see them.
- **The question picks the way:** documents, records, or both, without a model (done 2026-12-23: `engine/src/ask.rs`, `apps/ask.py`, `near` in `apps/search.py`, `./rattleos ask`). Connections still go through the assistant.
- **Databases:** SQLite by default, Postgres when many write; a specialized one only after a test shows the need. Moving copies, compares every record, and keeps the old one until a yes. Add Apache Iceberg export. (Written 2026-12-23: `engine/src/{postgres,db,moving,iceberg}.rs`, `launcher/servers.py`, Databases, Where it lives. Tested on a stand-in and with readers of our own. Still to run on a real PostgreSQL and a real Iceberg reader.)
- **Decision memo:** what was decided, why, what was expected; brought back on a set date and compared (done 2026-12-23: `apps/decisions.py`, `apps/figures.py`, `engine/src/memo.rs`, Reports, Decisions).
- **Early signals:** counts from photos, quote requests, late payments; kept only if they improve forecasts on unseen weeks. Counts things, not people. (Done 2026-12-23: `engine/src/signals.rs`, "Early signals" in Supply chain, with counts from the company's records and from a person's own tables. Still missing: counts from photos.)

### E. Agents and workflows [2, 20, 21, 22, 24, 28]
- **Agree first:** "It works when…" is approved before building, and the builder can't change it. (Codex, 2026-12-23, for agents: a word-for-word quote or a change that the database confirms, picked before the run. Still missing: for workflows and what the Builder makes.)
- **Inspector:** mostly a program. It uses the app in a hidden browser, tests the API and looks in the database. It reports how to repeat a fault. Fixed number of tries, then a person.
- **Map of the workplace** before starting: tables, documents, tools and past work the agent may see.
- **Memory** with source, date and expiry; readable, correctable, deletable. Text from outside never becomes memory without a yes.
- **Workflows** pause for days, survive a restart, never do a step twice, and can be repaired in the middle. Steps an agent took several times can be offered as a workflow. A person starts each run; nothing is scheduled.
- **Locked cells:** measure start time and how many fit; learn from Agent Substrate and gVisor without depending on Kubernetes.
- **From NOCA:** a step counts as done only when evidence for it is cited, and a model that ends its turn has proven nothing. **From OpenShell:** network rules name the program as well as the address, and a cell sees a stand-in for a key, never the key.
- **From Muse:** what an agent remembers is a file that a person can read, correct and delete. Reading and changing are two separate rights for each connection.

### F. Models [3, 4, 19, 23, 26, 30]
- One address inside RattleOS for every app, so the engine behind it can change. Suggest vLLM only when requests queue and a test on the same hardware shows a gain. New engine beside the old, a few requests first, switch back if worse. People before overnight jobs.
- Before a download: does it fit, what license, who altered it. Only file formats that can't run code. Altered "uncensored" versions are not suggested; the kernel limits are the same for all.
- Priority: prefix caching, then speculative decoding where acceptance is high enough, then LoRA with differential privacy, then the cosine trap check.
- "What if this provider doubles its price or closes?" shows what is affected and which local model could take over.
- **From OpenJarvis:** energy belongs beside speed and cost in every comparison, and an automatic change to a setup is kept only if nothing got worse (B does that already).
- Before a model is used, its license is shown in plain words: Muse Glimmer 30B is Apache-2.0, Muse Spark Open demands a notice in the product and a contract above $20 million.
- Learning from results applies to choices around the model (which model, which tool, when to search), never to weights by full GRPO.

### G. From idea to live use [8, 28, 31]
Request with testable points → checks in a locked cell → trial on copied records → a yes → a small group → watch → undo when errors rise beyond chance. The same path for RattleOS changing itself. Every app is one standard container. The suggested place is the company's own computer; cloud files are written for people who choose it, and a person starts anything that costs money.

### H. Chip design and the small GPT [1, 6, 19, 22]
- Workload (attention) → roofline → number format (MXINT8) → golden model → RTL checked against it → throughput → 130 nm layout. The first four need no download.
- A small GPT trained offline in the Training window: loss falling layer by layer, how sure it was on each wrong guess, which earlier words it looked at. The chip path uses the same attention.

### I. Teams, farming, the IDE and a second computer [9, 15, 20, 26, 34]
- **Named people with roles.** Today RattleOS trusts the account of the computer: whoever is signed in there may do everything a person may, and the log of rules names that account. A company needs more: people with their own sign-in and a role (who may only look, who may order, who may change a rule for AI), two people for the few steps that nobody should do alone (letting data leave, taking a decoy's stop back, restoring a copy), and each change under a person's name. The kernel then gets the person's role as one more fact to decide about, with its own theorem. Until that is built, RattleOS doesn't claim it.
- **Every department, each as deep as supply chain:** [DEPARTMENTS.md](DEPARTMENTS.md) has what each one struggles with, decides and measures, what RattleOS does for it, its object, and the order in which to add the records. They share records and one definition per KPI. The farm window and the CRM are part of it.
- TimesFM as an optional extra contender in the forecast contest.
- IDE for Rattle, Rust and Python: faults and proofs beside the line; looks for existing code first; shows unused and copied code; never drops a test to get shorter.
- Several computers in one building: copies and takeover, finding each other without outside DNS, a queue with back pressure. Money and approvals wait when the link is cut; stock is kept as movements so counts reconcile. Tests pull the cable and stop halfway through a save.
- Dependence on a single supplier, customer or provider shown on the finance page.

### J. Public release [5, 6, 7, 12, 17, 20]
- Page code formatted to read normally (about 440 lines are over 400 characters long), big files split, a check that refuses very long lines and the look faults in rule 7.
- README for technical managers: hard part → code → test. A one-page memo and a short deck with real screenshots and measured numbers, written last.
- NOTICE, contributor guide, private vulnerability reporting. Check the right to use the name "Rattle".

## Left out, and why
CDN, microservices, sharding and federation (no need at this size); LSH and ScaNN (others cover it); ring attention and Medusa heads (low gain here); schedules or triggers for agents; trading or betting; quantum features; a separate graph database; biology and medicine; copies of other companies' decks or of copyrighted word lists.

## What comes from the open projects
Ideas only, rewritten here. RattleOS needs none of these programs, and works without them. Sources are in PLAN_FACTS.

| Project | License | Taken | Not taken |
|---|---|---|---|
| Muse (Meta) | App closed. Gadget SDK and Glimmer 30B Apache-2.0. Spark Open under its own license | One place for approvals, rights that end, memory as readable files | The app and its cloud computer; Spark Open needs at least 700 GB of GPU memory |
| NOCA (NVIDIA) | Apache-2.0 | Work is written down before it starts, cut-off work never shows as done, an answer's claim is held against what happened | Steering other programs by looking at the screen |
| OpenShell (CNCF) | Apache-2.0 | Rules per program and address, stand-ins for keys | Docker and Kubernetes |
| openSkydive | Apache-2.0 | A correction while an answer is being written, trying a change without doing it | Its key and screen logs, which keep passwords as plain text |
| OpenJarvis (Stanford) | Apache-2.0 | Energy as a measure, no change that makes something worse | Edits proposed by cloud models |

## Order

| Step | Done when |
|---|---|
| 1. The supply chain faults, then ship it (done 2026-12-22) | Each fault has a test that failed before; download test passes |
| 2. A and B (done 2026-12-22) | Attack tests pass; every old comparison uses the one test |
| 3. C (windows done 2026-12-23) | Ten tasks timed, so far only [estimated](KEYSTROKES.md), not with people; every window looked at in light, dark and narrow |
| 4. D | Own question set answered with sources, network and models off |
| 5. E, F and G | A stopped workflow goes on without repeating; a bad change undoes itself |
| 6. H | RTL equals the golden model bit for bit |
| 7. I | Each department meets the four tests at the end of "Records to add" in DEPARTMENTS |
| 8. J | A stranger installs it and finishes a task from the README alone |

Codex reviews each finished step before it ships.

## The 29 faults found in the supply chain (all fixed on 2026-12-22)

Codex reviewed the supply chain four times. The two small faults from the last review were fixed after it. The tests are in `tests/test_supply.py`, `tests/test_voice.py` and at the end of `engine/src/supply.rs`. Two findings were withdrawn: an order that can't arrive in time isn't asked for, and a file can add a line to an order that had been complete.

- **What the replay knew.** It chose suppliers, amounts and starting stock with the whole history, and drew delays from it. Now each plan sees only what was known on its day, and a delay comes from deliveries up to that time. "Runs out less often" fell from 77% to 69% in the example company.
- **When to order.** Far deliveries held back urgent orders. What was due today counted as late, an order without waiting time arrived a week late, and exact stock was ordered a day early.
- **What counts as one delivery.** The supplier test counted each line as a delivery of its own, and the delivery that was left out for testing was still in the guess.
- **Files.** Decimal commas made prices 100 times too high. The same file twice doubled orders, a received amount without a day was dropped, older rows replaced newer prices, the order of the rows mattered, and a closed order could open again.
- **Approvals.** They didn't cover the materials that parts take, the delivery date, or anything done on the desktop. One approval could be used twice, a set of orders could be done in part, and a price that changed at the wrong moment could slip through. A delivery could also go to another line than the one that was picked.
- **Limits.** Very large amounts broke the sums, and a spoken receipt could pick the wrong order.

## Downloads, none fetched yet
| What | For | Size |
|---|---|---|
| garak | Attacking models | about 362 MB |
| SkillSpector | Scanning skills | 1.4 MB, plus packages it needs |
| anatomy | Working figures | about 13 MB |
| TimesFM 2.5 (Apache-2.0; version 3.0 is 1.3 GB under another license, so not used) | Optional forecast contender | 925 MB, plus PyTorch |
| docling | Reading difficult PDFs | about 312 MB |
| guidellm | Load tests | about 235 MB |
| LibreLane, cocotb and simulators | Chip layout | about 3 GB |
| sky130 chip kit, high-density cells only | Chip layout | about 290 MB packed |

## Where each note went
1 H · 2 E · 3 F · 4 B, F · 5 rules, J · 6 H, J · 7 D, J · 8 G · 9 B, I · 10 A · 11 B, D · 12 rules, C, J · 13 rules, A, C · 14 C · 15 I · 16 A · 17 D, J · 18 D · 19 B, F, H · 20 E, I, J · 21 B, E · 22 D, E, H · 23 F · 24 E · 25 D · 26 A, F, I · 27 D · 28 B, E, G · 29 B, D · 30 rules, B, F · 31 G · 32 D · 33 A · 34 D, I · 35 rules, C

## What an experienced buyer would pay for (23 December 2026)

| What they said | RattleOS now | Still open |
|---|---|---|
| Choose languages by what the future holds | Rule 10 | |
| As easy as a BIOS | One start screen that has tested every part | Starting a computer from the stick itself. That needs downloads, so it is asked first |
| Zero data retention as architecture | Rule 11. `tests/test_words.py` talks to the assistant and an agent and then reads every byte that was left on the disk | A model at a provider keeps what the provider's terms say. [Anthropic, for one, offers zero retention only by arrangement](https://platform.claude.com/docs/en/manage-claude/api-and-data-retention). A model here keeps nothing |
| Everything connected when the computer opens | Records, documents, models here, databases and connections are there and tested at the start | |
| Data on hardware that nobody can work out, however good computers and models get | The company on a USB stick: `engine/src/split.rs`, `launcher/stick.py`, proofs in `kernel/proofs/Split.antt` | Linux isn't tested. Someone outside the project should try to break it |
| Just speak, and it does what the place, the trade and the task need | The question field answers from the records without a model, and otherwise picks the simplest way: a record, a rule, a workflow, and an agent only where it clearly wins | |

One correction to what he had heard: the hashing in Bitcoin hasn't been reversed. Coins were stolen with stolen keys. What is at risk are its signatures, once large quantum computers exist: in March 2026 [Google Research](https://research.google/pubs/securing-elliptic-curve-cryptocurrencies-against-quantum-vulnerabilities-resource-estimates-and-mitigations-2/) lowered the estimate of what that takes. The conclusion still holds, so the stick rests on neither.

## The notes of 23 December 2026
Read against the code, not from memory. "Has" means that a test shows it.

| Note | RattleOS has | To add |
|---|---|---|
| Securing long runs of several agents (Ken Huang, "Harness Engineering") | Rights per app, table, tool and site. Text from outside makes every later change wait for a person. Company data and text from outside together make every sending wait. Each decision with who asked, chained by fingerprint. Refusals tested as hard as permissions (`tests/test_holes.py`, `tests/test_agents.py`). One run can be stopped without the others | E: when one agent hands work to another, the second gets the narrower rights of both, and the log names both. G: a tested setup counts as untested once its model, instructions or tools changed, also when the model kept its name |
| [OpenClaw taken over by a document](https://labs.zenity.io/post/openclaw-or-opendoor-indirect-prompt-injection-makes-openclaw-vulnerable-to-backdoors-and-much-more) (Zenity Labs, February 2026) | The case runs in Security, "A turned assistant, tried here": an agent obeys the hidden order in full, and the six steps after it are tried on the real engine and kernel. The first stage, being fooled, can happen here too, and the window says so | When agents get a memory (E), a further attempt: an order from outside that wants to be remembered |
| [C3 AI CHARM](https://c3.ai/charm), a pretrained model for sensor readings. In private preview, from $1,000 a month. Its figures are the maker's own | Forecasts with ranges, tested on weeks that they haven't seen | Maintenance, without a model or the internet: readings of a machine against its own normal; what fixed it before, with the past case shown; a question to a person when no past case is close, whose answer is kept |
| 13 ideas that Y Combinator wants to fund | [The live list](https://www.ycombinator.com/rfs) is now the one for Winter 2027, and it differs. Two of its items describe what RattleOS does: AI where no internet may be used, and companies that own their intelligence instead of renting it | J: say this in the README and the memo. I: several people in one agent's run. D: when a connected service changes how it wants to be asked, say what changed and draft the new call. A: a report for auditors from the log |
| Looking inside a model (the X-ray study) | A comparison is decided by right answers on questions held back | A picture of a model's inside is shown as a picture, and never as a sign of quality. Removing a model's refusals stays out, see F |
| Plain words before new jargon | Rule 8 | Nothing |

## Every trade, and the IT team (23 December 2026)
The product isn't only for manufacturers. A company that is good at its trade asks where AI helps, not how AI works. And a report of orders and sales is something it can get elsewhere. What it can't get is an answer to: with the few hours that our IT team has, what should we connect and build first, so that the whole company gets the most out of it?

| Part | State |
|---|---|
| Industries by official code and by how they really work (`trades/`) | Done |
| The plan: ideas chosen together because they share connections, ordered by when the money comes, limited by the team's hours, with the number that is worth asking for next (`engine/src/reach.rs`) | Done, tested against every combination |
| Window "Where AI pays", also from a sentence in the question field | Done |
| Ten more problems that the Builder knows, from field service and other trades | Done |
| HVAC records: installed systems, dispatch, contracts, quotes, warranty, refrigerant | With row 2 and 3 of "Records to add" |
| A trial that is measured in RattleOS itself, and ends or widens the idea | Open, with G |
| Someone from each trade says whether the plan makes sense | Open. The ranges are judgement until then |

## Five rules for AI that acts on a computer (23 December 2026)
From [NVIDIA's NOCA](https://research.nvidia.com/ai-security/five-controls-help-keep-computer-use-agents-within-scope), published on 18 December 2026. It is a research project under Apache-2.0 that asks an AI model to judge the evidence and keeps the list of sent calls in memory.

| Rule | In RattleOS |
|---|---|
| Whoever proposes doesn't decide | The Rattle kernel decides each call. Proven |
| An action holds only for what was seen | A yes is void if the row or the records changed since. Tested |
| Look, don't repeat | A call without an answer waits until someone knows. Rule proven, code tested. The list is on disk and survives a restart |
| A yes to exactly this call | The policy holds one call with its exact arguments, and is deleted after it. Tested |
| Done only with proof | Checked by code, not by a model. Tested |

## New open models (read on 23 December 2026)
| Model | Needs | So |
|---|---|---|
| [Muse Glimmer 1.5](https://dev.meta.ai/models/muse-glimmer), 30B, Apache 2.0 with a usage policy | 15.7 GB as INT4, so a graphics card with 24 GB or a Mac with 32 GB | For one workstation or a small server |
| [Mistral 5 Nano](https://huggingface.co/mistralai/NemoChonk-Nano-95B-A7B-Preview), 95B with 6.7B active | One H100 or H200 | For one server that many people share |
| [Mistral 5 Flash](https://huggingface.co/mistralai/NemoChonk-Flash-422B-A24B-Preview), 422B with 24B active | 8 H100 or 4 H200 | Only where Nano was measured and isn't enough |

The difference between Nano and Flash: on the makers' own index 35.6 against 40.4, for about four times the memory and twice the price. Glimmer gets 34 there, on a tenth of the hardware. Licence of the Mistral models: modified MIT, with a separate agreement above $1 billion of revenue or for hosting them for others. These are the makers' figures. Which one is right for a task is decided by the comparison on the company's own questions.

## One place to say it (23 December 2026)
Nothing may stand between opening RattleOS and using it. No link, no setup, no search for the right window. A person says what they need, and it happens where they said it.

| Rule | State |
|---|---|
| Opening it is enough. A browser that was let in once stays in until someone signs it out | Done |
| The records answer first, at once. A model only steps in for what takes reading | Done on the start |
| A change is shown whole and waits for a yes. It can be taken back | Done |
| An agent that starts from a sentence can read and can't change anything | Done |
| Agents play real users, one for each trade and team, with a real job and no hints. What stops them gets fixed, and they come back | Next, once it runs |

## The notes of the evening (23 December 2026)
| Note | What RattleOS does with it |
|---|---|
| A model asked about old prices may remember them. [GPT-4o](https://arxiv.org/html/2504.14765v2) missed the S&P 500 by about 0.6% on 8,488 days up to September 2023, and by about 17% on 292 days after. Telling it to forget, or hiding the names, didn't help | A forecast comes from the statistics engine, never from a language model. A test of a model on past figures counts only for days after its cutoff, or on made-up data, and says so otherwise |
| Four rules from [a harness that came first](https://huggingface.co/blog/harness-hub/introducing-oppi-a-pi-plugin-optimized-for-the-har) by its makers' own count, on tasks that they had looked at | Fail loudly: an agent says when a tool failed or gave nothing. What the task says counts more than what the computer assumes. Only the tools that a job needs are named. Work that an agent started isn't stopped unasked |
| [Pokee-Isaac](https://pokee.ai/research/isaac), 28B, with room for 10 million tokens | Can be connected as a model server (not tried). Not the default: its weights aren't open, so the text leaves the building, and more text in one go isn't a better answer. For the rare job over hundreds of papers |
| A skill that nobody asked for is wasted text | A skill reaches a model only when the job calls for it, and the run shows which one it got. Whether it helps is measured with and without it, not by asking the model |
| Pick by sight instead of by the technical word | Apps: show real examples of each part, take the one that is clicked, and write the exact instruction. With C |
| 17 teams of one company's AI department | A checklist of what one system has to cover, and the people whom the agents play |
| Google's grid models CANOS ([switching](https://arxiv.org/pdf/2612.11860), [phase shifting](https://arxiv.org/pdf/2612.08029)): 21% and 31% less overload, on simulated networks | In the field of energy, marked as simulated only |
| A computer inside a language model ([Qwenputer](https://github.com/divagr18/qwenputer), after [Percepta](https://www.percepta.ai/blog/constructing-llm-computer)) | A lesson, not a feature: exact work belongs to a real program, and language to the model |
| Five projects for agents that finish long work: [Superpowers](https://github.com/obra/superpowers), [Agent Skills](https://github.com/addyosmani/agent-skills), [CrewAI](https://github.com/crewAIInc/crewAI) and [Claude Cookbooks](https://github.com/anthropics/claude-cookbooks) under MIT, [autoresearch](https://github.com/karpathy/autoresearch) without a stated licence | The Builder plans first, a job is done only with proof, and a comparison decides about settings. New: change one step of a workflow, score it on held-back cases, and keep it only if it wins. Several agents stay the exception. Nothing is copied from autoresearch while it has no licence |
| A long talk makes a model worse, and a summary keeps its mistakes | An agent that runs long or gets stuck writes a short note: the goal, the state, what it used, what changed, what failed, what is next. A fresh one goes on from that. This project has one too, [HANDOFF.md](HANDOFF.md) |
| [CVE-2026-142748](https://www.microsoft.com/en-us/security/blog/2026/12/11/critical-asp-net-iis-vulnerabilities-exploitation-mitigation-microsoft-defender-guidance/) in IIS and ASP.NET on .NET Framework, patched on 8 December 2026: one request from anybody runs code | RattleOS has neither. A request without a key is refused before its contents are read, nothing listens on the network, and no bytes from outside become objects or code (`tests/test_browsers.py`). For IT teams: a list of what each server runs, checked against what is being attacked, also from a file without internet |
| A backup that nobody can change is no help if what went in was already damaged | Each copy, and the records themselves within minutes of a change, are compared with the last clean copy: changes that the log has no entry for, another log, rows gone, rows changed all at once, text that no longer reads like the company's own. The clean copy stays until a person has settled it (`apps/clean.py`) |
| A factory of agents that took down its owner's Mac, and [jcode](https://github.com/1jehuang/jcode), a coding agent in Rust (MIT), as the way out | Measured here: one RattleOS agent took at most 4.4 MB, and the whole server 32 MB, beside the one model that all share. One model runs at a time on a small computer, and the rest wait in line. Programs named jcode by others aren't the original |
| The business of compute: a GPU rented for $4.50 an hour that writes 4 million tokens at $2 a million earns $8, so why does the gap stay open? | Because it only pays while the GPU is busy: 56% of the time in that example. Compute compares a month by the token, rented and bought, with the busiest hour counted, prices read on the sellers' own pages and dated (`infra/prices.json`), and the point where the cheapest way changes. No network is needed for it |
| Agents need others that check their work, also for cheating | Code and records do the checking, not a second model, because a model that judges can be talked round: [NeurIPS found its own checklist assistant](https://blog.neurips.cc/?p=1171) open to gaming. New: a run that changed the test, the rule or the figure it is measured by is never "done", and says so |

## Seven things that AI engineers are asked to build (24 December 2026)
Each is one sentence to RattleOS, on a person's own data, and never a folder of starter code. Five parts of the system carry all seven, so that what one learns the others have. Each has to beat the usual way of building it on the same test, and the numbers stand in this repository with the command that makes them again.

| What is asked | What a person says | The part that carries it | Works with no model | What a model adds | The test |
|---|---|---|---|---|---|
| Prompt test bench (done, [PROMPTS.md](PROMPTS.md)) | "Which of these two instructions is better?" | One test bench for any instruction, model or setting, on cases that a person marked right or wrong | Exact answers, forms, forbidden words, sources and figures are checked by rules | Writing the answers that are compared | It finds a mistake planted on purpose, and says "no difference" when there is none |
| Search over notes (done) | "Where did I write about the leaking valve?" | One search over notes, documents, pictures, sound and video. A folder is named once and stays current | Words, related words, neighbours and units. Meaning worked out from the notes themselves was tried and didn't help ([SEARCH.md](SEARCH.md)) | A sense of meaning | Share of the right notes among the first five, beside plain word search and beside embeddings alone |
| Questions to tables (done, [TABLES.md](TABLES.md)) | "Which region sold less in March than in February?" | The engine reads the question, joins linked tables, shows the SQL and only ever reads | All of it | Odd wordings. Its SQL is checked before it runs | A set of questions with known answers, and one of questions that must be refused |
| Captions for pictures (done) | "Describe these photos" | The same reader as documents: what is in it, the text in it, when it was taken | On a Mac: what is in it and its text, from the system itself | Whole sentences | Pictures with known contents |
| Summary of a video (done, [RECORDINGS.md](RECORDINGS.md)) | "Summarize this recording" | Speech becomes text with times, and each point of a summary links to its second | What was said with each word's time, the subjects, and what was promised with its day. Picking the sentences that carry most was no better than chance on recordings that the rules hadn't seen | The summary, each point checked against the text | Points without support, counted |
| Chat with memory (done, [MEMORY.md](MEMORY.md)) | "Remember that Keller wants pallets, not boxes" | Facts with who said it, when, and until when. A person reads, corrects and deletes them | Remember, recall, correct, forget | Noticing what is worth keeping, always with a yes | Old facts replaced, forgotten ones gone everywhere |
| Cost and speed of models (done) | "What did AI cost this week, and what was slow?" | One meter at one door: every call of every app, and of other programs that use this address | All of it | Nothing | Its counts against the maker's own bill |

YouTube's own terms forbid fetching videos or texts by a program without permission. So RattleOS takes a recording that a person has, or the text that they copied from the page.

## The notes of 24 December 2026
A note is a fact, not a task. It changes RattleOS only where the product needs it anyway.

| Note | What RattleOS does with it |
|---|---|
| Finding vehicles in a video: boxes, then the shape of each one, then a number that follows it from picture to picture. The usual package, [Ultralytics YOLO](https://github.com/ultralytics/ultralytics), is under AGPL-3.0 | Counting parts and vehicles belongs to the photo counting that is planned. That package can't go into RattleOS, which is under MIT. A person can connect it as a program of their own |
| [SuperMimic](https://arxiv.org/abs/2610.28480) (UC Berkeley): a robot learns movements in 3 hours on one H100, where NVIDIA's SONIC took 128 L40 for 7 days, and fails on 25 of 129,514 motions against 179. It learns how the robot reacts, and improves by following that model's slope. The paper names no price. The GPU is a newer type and it used less data. It learned in a simulator, on flat ground, and showed four motions on a real robot. [DynaMimic](https://arxiv.org/abs/2611.32944) reports smaller errors by keeping the laws of physics in the model | For machines and buildings that are read live: learn from the company's own records how one reacts, with the known physics kept in it, and try a change there first. Only a short way ahead, only within what the records have seen, with the error on held-back days beside it. A person makes the change. With I |
| Four "stacks" for coding agents. [gstack](https://github.com/garrytan/gstack) and [pstack](https://github.com/cursor/plugins/tree/main/pstack) are real. "MStack" is [mattpocock/skills](https://github.com/mattpocock/skills). No "AStack" is on Andrej Karpathy's account | Nothing is installed. gstack tests each skill against the same model without it, publishes losses too and deletes what loses. The test bench does the same for every instruction and skill here |
| A computer the size of a bank card that never sleeps. [OpenClaw](https://docs.openclaw.ai/install/raspberry-pi) runs on a Raspberry Pi 5, thinks in the cloud and is reached by Telegram | Turned round: a small box in the building holds the records, reads machines, makes the backups and answers from the records, which takes no model. A bigger computer in the same building runs the models. Nothing leaves, and no chat from outside gives orders. The server took 32 MB here. Not tried on a Pi: it needs a build for Linux on that chip. With I |
| Compute becomes something to hedge. In November 2026 Hyperbolic bought a one-year put on about $5 million of its B200 rental income, settled each month against [Silicon Data's price index](https://hashrateindex.com/blog/first-otc-option-gpu-rental-prices-b200-put/). The price paid isn't public. The company itself names [over $80 million a year in revenue](https://www.hyperbolic.ai/blog/gpu-compute-markets) | A fact beside Compute's own answer: a long contract is a bet that prices stay up and that the GPUs stay busy. RattleOS doesn't trade |
| "Purple Cow" (Seth Godin): the first brown cow on a trip is nice, and after the sixth nobody looks. Only what is remarkable turns a head. "To Sell Is Human" (Daniel Pink): people are moved by what serves them | The README and the first screen open with the one thing that people haven't seen elsewhere: an AI being stopped, live, by a rule that is mathematically proven. The list of features comes after it |
| The fun of a manual car, the ease of real buttons and the efficiency of an electric one, where new cars only have a screen | What is used daily has a real switch or dial in a fixed place, and says what it does before it is touched. The efficient part works quietly below. The meter for AI cost and speed is the first window held to that |
| Agents that were started outside, each tied to an owner, and stopped at a boundary. [Arcjet](https://docs.arcjet.com/shadow-ai) puts a service on each laptop that watches the connections to AI providers. An administrator assigns the owner, and blocking has to be turned on. Coding agents are held by [rules at their tool calls](https://docs.arcjet.com/coding-agents/policies). No page speaks of queries to a database | Here the kernel decides each tool call before it runs. Another program gets a key of its own at the meter, with a name, its models and a limit, and can be cut off. What goes past the meter isn't seen, and the window says so |
| Fewer tokens. [TOON](https://github.com/toon-format/toon) names the fields of a list only once: in its own tests 43% fewer tokens than JSON with line breaks, 14% fewer than JSON without, and more than CSV for a plain table. [caveman](https://github.com/JuliusBrussee/caveman) makes answers 3% shorter than the words "Answer concisely" do, by its own count | Rows of a database already go to a model with each column named once. Lists from the records still repeat the names. The meter shows what a change there saves, on our own lists, before it is made |
| Mistral borrows [229 million euros](https://thenextweb.com/news/mistral-229m-les-ulis-compute-financing) from six banks for computers at Les Ulis, with the state behind part of it. Open models on servers in the country, though the chips of its first own site are [Nvidia's](https://www.bloomberg.com/news/articles/2026-03-30/ai-startup-mistral-raises-830-million-in-data-center-debt-rush) | The same step, closer to home: the model on the company's own computer or server, without the internet. Compute names Mistral 5 Flash only where Nano was measured and isn't enough |
| What an agent remembers has to fit beside the model. [FlashOffloading](https://arxiv.org/abs/2611.07542) (Huawei): GLM-5.2 keeps 95 kB for each token, so a million tokens take 93 GiB where 20 were free. Kept in ordinary memory and fetched in time, the longest request grew from 368,000 to 1.6 million tokens, and writing was up to 1.91 times faster | Compute counts this memory for each model and length, now with the index of sparse attention, and gives the paper's number. What an assistant should remember lies in the records and is looked up, so it takes no room there |
| Writing a block of words at once. [Nemotron-Labs-Sigma](https://research.nvidia.com/labs/genair/sigma/) (NVIDIA, 3B and 8B) writes 8 tokens at a time in math and 4 in code, "with negligible accuracy loss", and as its own drafter gets 3.46 times the throughput on a GB200 | One more kind of model to run. The meter times each call to a model, so a gain shows on a company's own work, and the test bench shows whether the answers stay as good |
| Learning from a teacher and a strict checker together, for long documents. [Group-calibrated distillation](https://arxiv.org/abs/2608.19181): Qwen3-4B went from 29.1 to 40.5 points on average, where copying the teacher alone reached 39.3 | RattleOS doesn't train models for it. The strict checker works when it answers: a quote has to stand in the document word for word |
| A code in a Zurich law firm's windows, read by letting a computer guess letters until they looked like real words. No report of it was found, so the story is not checked | The method is old and needs no model: try over and over, and let a strict test of real words say when it is right |
| Rules for agents inside the database. [EDB, December 8, 2026](https://enterprisedb.com/press-releases/edb-advances-its-sovereign-intelligence-data-system-launching-agent-governance): Postgres "enforces permissions down to rows and columns" for each agent and writes the record in the same transaction; with Vakamo's Lakekeeper+ the same for Iceberg tables, as a preview. That it alone scored 100% comes from a study that EDB paid for | Rights go by table and action here, and the log shows a later change. **Missing: a rule for one column**, such as card numbers in a table that an agent may otherwise read. It goes in with the questions across linked tables, where the engine already sees every column that a question touches |
| AI solves open mathematics when it is let loose on hundreds of problems, and a systematic look gives 1 to 2 in 100. [A database of attempts](https://the-decoder.com/gpt-5-2-pro-solves-another-erdos-problem-while-a-new-database-reveals-most-attempts-still-fail/) says the same for the Erdős problems, and that failures rarely get published | Results count over every try. What the test bench and the README say about RattleOS shows the misses beside the wins |
| Which word or sentence in one language matches which in another. [OmniAlign](https://github.com/MilkDargon/OmniAlign) ([paper](https://arxiv.org/abs/2608.18474), Apache-2.0, ten languages named) does both with one small model | A quote has to stand in the document word for word, so an English answer about a German contract can't be tied to its sentence yet. A model like this could do it offline. It would be a download, and its model runs code that comes with it, so it is looked at before anything else |
| A model that reads other models. Theta (Waitspace Labs) is said to have learned from the weights of 50,000 networks and to put similar ones close together: in 94% of cases the nearest one comes from the same field. A network rebuilt from it loses a lot, 60% instead of 76% for a ResNet-50. From a voice note, the source is not checked yet | Not built in, since RattleOS has to work without any model. Worth keeping: saying what a downloaded model file is from the file itself, and not from its name |
| A quantum attack on the lattice puzzles behind today's quantum-safe encryption, which its own title calls galactic: it wins on paper, at a size that can't exist (7 with 252 zeros of quantum states for the easiest puzzle). From a voice note about a paper by Anthropic, the paper is not read yet | Nothing changes. A proven method and a quantum-safe one are planned together, so both would have to break, and the methods are listed in one replaceable place. For every such headline: on paper, or at a size that exists? |
| Eight activation functions, from the step to softmax, each fixing a problem of the one before: sigmoid fades in deep networks, ReLU can get stuck at 0, GELU and SwiGLU serve large language models. From a voice note | The small network in `engine/src/net.rs` has ReLU in its two hidden layers and softmax at the end. That stays: the later ones were made for much larger networks. If units that are stuck at 0 ever show in a test, leaky ReLU is the first thing to try |
| A reasoning model small enough for a laptop. Neutrino-2 (Fermion Research) squeezes Inkling-2-Mini, 26 billion parameters, into [4.8 GB](https://letsdatascience.com/news/fermion-research-releases-neutrino-2-a-26b-reasoning-model-i-c755572b), for Apple silicon or an NVIDIA card. The maker's own nine tests give 86.97% against 88.01% for the larger file, and nobody else has repeated them yet. The weights are said to be free for personal use and small companies only, [above $1 million in revenue or funding a license is needed](https://mer.vin/news/neutrino-2-a-26b-reasoning-model-in-4-8-gb-benchmarks-and-license/). From reports, the maker's page is not read yet | Never built in and never picked for a company, because of that license. A person can add it like any other model of their own once it runs behind a local address. To try first when a model for laptops is wanted: the one it was made from, which is said to be under Apache-2.0 |
| Faster memory for AI chips. SK Hynix is said to have started making HBM4E on December 27, 2026: 32 GB in a stack, over 18 Gbit/s for each pin. With the 2,048 data pins of HBM4 that would be about 4.6 TB/s for a stack. From a voice note, the source is not checked yet | `launcher/capacity.py` already works out speed from memory bandwidth, and has NVIDIA Rubin with its published figures. A chip with this memory is added once its maker has published a spec sheet, not from the news |
| Estimating a state that can't be seen from what can be measured, with a hidden Markov model. Leonard Baum and colleagues worked out the method in the 1960s, and it is said to have led to the first trading of Renaissance Technologies. From a voice note, the source is not checked yet | Not for trading. A machine is healthy, wearing or about to fail, and nobody sees which. Its stops, faults and measurements could give the likely state and how soon it changes, by plain math and without a model. This would belong to the Maintenance window, next to its wear estimate |
| Question every requirement, delete steps, simplify, speed up, and automate last. From a voice note about The Algorithm, a book by a former president of Tesla, not checked | "Where AI pays" asks first whether a step is needed at all, then whether a rule or a table does it, and only then suggests AI. Not built yet |
