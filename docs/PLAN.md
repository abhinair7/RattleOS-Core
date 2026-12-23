# The plan

[Second collection of 36 voice notes](VOICE_NOTES.md) maps later requests to these parts and their acceptance tests. The two collections use separate numbering.

35 notes and the requests before and after them, merged into one design. Numbers in brackets are note numbers. The figures, formulas and sources are in [PLAN_FACTS.md](PLAN_FACTS.md).

**The idea in one line:** people say or click what they want, RattleOS prepares it, the Rattle kernel clears it or refuses it, a program checks the result, and the company learns from what really happened.

## Rules for every part

1. **Works without the internet and without any AI model.** Downloads happen once, after a yes. Each feature is tested with the network off and all models off before it is called done.
2. **Nothing acts until it's cleared** [13]. One word everywhere for "the kernel allowed it". It means "follows the rules", never "is a good decision", and never "delete".
3. **Right first** [30]. In every comparison a wrong answer scores below zero and "I don't know" scores zero. Cost, speed and style count only among right answers.
4. **Measured, then switched on.** An idea from a paper stays off until it wins on the company's own data by more than chance. Correct for how many were tried.
5. **The simplest thing that works** [18, 20, 24, 31]: a rule before a model, one question before an agent, one database before five, one computer before a cluster.
6. **Keep an old habit only if it still helps** [35]. Act on the thing itself; don't make people write to a chat window.
7. **The look** [12]: one real object or photograph per window, one headline, one line, one main action, detail in a drawer. Color only for what needs a person. No emojis, icon-library look, glass, blur, orbs, dot grids, sparkles, bento boards, three-card rows, fake terminals, rainbow colors, hover motion, all-caps labels, or "It's not X, it's Y".
8. **Plain words** [5]: short active sentences, one instruction each, one meaning per word.
9. **Say what isn't proven.** "Proven" is only for what the Rattle proofs cover. Statistics are "tested".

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
