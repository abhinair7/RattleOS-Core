# Handoff

For whoever goes on from here, a person or an AI with an empty memory. Read this first, then [AGENTS.md](../AGENTS.md) for who has which files, and [PLAN.md](PLAN.md) for the design. Rewrite it whenever a piece of work ends. Last updated on 29 December 2026.

## Browser companion

See [the panel](../companion/README.md) for the offline and extension tests. Keep mailbox content and host permissions outside the panel.

## Company model preview

Read [the session limits](COMPANY_MODEL.md). Keep examples out of logs, disable background capture and test the installed engine before shipping.

## Decision preview, 29 December

See [PREDICTIONS.md](PREDICTIONS.md) for the evaluation contract and the [contributor checks](../CONTRIBUTING.md#reproduce-a-decision) for the portable ZIP. The desktop and CLI share apps/predictions.py. Keep ERP answers outside the audit inputs. Gate the optional local model worker on the current company policy and check pinned weights. The portable replay, desktop checks, CPU model integration and native Linux proofs have separate scopes. Report their results separately.

Check saved message imports in apps/monthly.py and launcher/page/mailreport.js against the same incomplete selection as the Maildir job. Missing people must stay visible. Do not infer sender authenticity or mailbox completeness from a local export.

## Support evidence, 29 December

Keep the support lookup in launcher/pilot.py common to the desktop and launcher/evidence.py. External callers pass the export gate every time. Run `python3 ci/check.py test_pilot test_home test_mcpdraft test_search test_tower page type twice one leaks` after installing the prebuilt host. The MCP subprocess test changes permissions during one session. Chromium exercises editing drafts, reading an exception and switching snapshot formats. These scenarios use synthetic data. No provider or telephone service is required. Never claim that exact quotation establishes truth or that local stdio enables remote access.

## Meter readings

Search for “Meter readings” or open Compute. Enter two cumulative readings from the same meter, the elapsed time and an optional limit for that interval. The view calculates the difference in kWh or litres and the average power or flow. It does not assign site consumption to individual tasks. The hardware planner shows rated power separately. The cost comparison uses the same 730-hour assumption as the engine.

Run `python3 ci/check.py test_meter_interval page type` for arithmetic and page checks. The Chromium scenario checks both units, a backwards register, clearing stale results and a target comparison. The source is manual input. No sensor calibration or measurement uncertainty is inferred.

## 28 December handoff after a422217

Start with `python3 examples/gate/try.py` and repeat with `--limit 20`. The sample shop logs writes independently and answers a final price query. The offline page in `examples/gate/index.html` replays three recorded runs. Refresh them with `python3 examples/gate/capture.py`. The example test compares the recordings with fresh results.

The ten service tasks passed through both paths seven times each. `tests/test_shop_day.py` checks a declined shipment, repeated approvals, restart with a pending invoice, stock and payment. These are service checks. Browser interaction still needs a run on a host that allows localhost. Test the three limits, evidence drawer and reset, then the desktop setup and sample order through payment. Check narrow and wide windows. No human timing data yet.

The initial full check passed 58 of 88 groups. Local ports were denied and several subprocesses failed to start. Following fixes, 154 focused tests and five static checks passed. The separate discovery run recorded 24 failures, 182 errors and 14 skips in 912 tests. It ran while packaging work was in progress. This environment rejects socket binding, sandbox-exec and RAM disk creation. The reader now reports startup failure when sandbox-exec exits 71 without output. Rerun the whole suite before release. Rust passed 237 tests with four permission failures in wire. The Linux receipt reader now expects the current 30 files. The old report remains invalid. A fresh Linux run is still needed. No release published.

## Daily workspace, 28 December (later)

The authoritative local checkout and public personal main both pointed to a422217. The private organization repository pointed to 8476b30, an older divergent commit. Neither remote was changed. Earlier uncommitted release work is preserved.

The home workspace now proposes a concrete workflow from available record types instead of relying on an empty prompt. Customer service gets a read-only typed pilot, with an explicit missing-knowledge and telephony-integration caveat. Other opportunities lead to stock, invoices, maintenance and the industry plan. The expandable comparison uses editable workload, output rates, token prices and handling-time assumptions. These are not measured provider rates or savings. It separates search-only, local and paid inference and calls for held-back correctness and full-response latency tests before live use. The task is prepared in the existing agent setup, not executed automatically.

The request input has a visible submit control and keyboard-aware suggestion semantics. A stale approval or undo button can no longer act on a newer request. The new test uses a Node VM and a minimal DOM stub; it is not browser testing. It passed, as did 64 focused Python tests (shop day, gate example, plain rules and store), and five static checks. A larger 39-test run had 13 errors including denied loopback sockets. The native Chrome file demo opened but its rendered view was blank to the automation surface, so no browser click-through success is claimed. The current host denies socket binding and is Darwin, so a full desktop test and Linux proof receipt still need a suitable runner. Do not publish until the full suite, browser workflow and current Linux receipt pass.

## Full release validation, 28 December

The full discovery run completed 916 tests: 696 passed, 24 failed, 182 errored and 14 skipped. No failure count was reduced by hiding a test. A direct capability probe confirms loopback binding is denied and Seatbelt exits 71 with sandbox_apply denied. The RAM-disk tests also could not mount their test media. These common causes account for much of the suite, but the full set must pass on a capable host before publication.

Run `bash ci/release_validate.sh` from a normal Apple-silicon Mac Terminal. It has a host-capability preflight and writes each check to `.build/evidence/release/summary.txt`; no downloads or publication are performed. Run the browser smoke test on real Chromium, not a mocked DOM. It checks the replay's three price limits, real sample setup, inference scenario updates, declining a proposed customer record and explicitly approving it, with authenticated data readback. The dependency is Playwright 1.66.0 under Python 3.10 or newer. A separate GitHub Actions browser job is prepared but not uploaded; the public source upload was refused before release gates were met. No public branch or release was created. The Python smoke script was syntax-checked, not executed here.

Connection startup now reports the actual exit status on silent failure. The targeted diagnostic and home tests passed. The earlier 65-test focused run and static checks passed. The original GitHub proof workflow remains self-hosted. The user allows only free or existing self-hosted runners, not Depot charges. The free standard Linux runner does not have the 31 GB required by the existing proof preflight. Use an isolated x86-64 AVX2 Linux host with sufficient RAM and the documented prerequisites. Do not relax the preflight or substitute Mac projection tests for native proof.

## Research evaluation, 28 December (later)

The desktop opportunity now provides a local typed question lookup and held-back quotation evaluation on explicitly selected, current, agent-readable sources. The server rechecks scope, rejects unauthorized and replaced documents, compares BM25 with current retrieval, counts abstentions and flags conflicting evidence. It does not call a model or write records. The authored small example passed 9/9 answerable cases for both retrieval engines and 3/3 no-evidence cases. An actual paired shop run showed 3 unauthorized writes in the unrestricted control and 0 with the gate, with $130 confirmed. These are synthetic demonstrations, not human-study results or comparative research claims. The targeted tests and static checks run locally; the expanded Playwright click-through has not run here because of the existing localhost restriction. See docs/RESEARCH.md. No GitHub publication or proof refresh in this change.

## Outcome-first workspace and security control, 28 December (later)

The home composer leads into a flat list of six outcomes with advanced tools behind disclosure; the current contextual recommendation still appears below. Creation intent routes prepare a ticket system, open a read-only MCP generator, or clarify email automation (including monthly source-backed reporting). The generated MCP is checked in a private temporary directory and tested behind the real gate. Email export accepts sender/date/subject/body or findings, filters complete normalized addresses and recorded calendar dates, omits exact duplicates, labels CSV rows, optionally remembers sender addresses only, and supports explicit local-only model synthesis without tools. The user may review and save a report; no connected mailbox, sending or schedule is implemented. The generic AI screen-capture route refuses the two private new workspaces. A separate targeted Builder test builds and runs the real ticket table/workflow on one synthetic ticket. The paired refund experiment retains the $500 cumulative bound across a restart: $651 in per-call-only baseline vs $500 gated, two versus zero unauthorized writes, no false denies. This is local projection and scripted simulator evidence. The voice helper receives contextual phrases for the new tasks; audio quality is not measured. Browser click-through was extended but remains unexecuted on this host. No release or push.

## The goal
A company downloads RattleOS, opens it, says what it needs, and it happens. Every call that an AI makes is decided by a kernel written in Rattle, whose rules are proven. It works without internet and without any AI model, for every trade and for its IT team. It will be open source, easy enough for anybody, and good enough for the engineers who will judge it.

## Where it is
- Opening RattleOS is enough. There is no link and no setup before it. A browser that was let in once proves itself at each start, without anybody noticing.
- The desktop begins with one field, "What do you need?". The records answer at once, a change waits for a yes, and what takes reading starts an agent that can read and can't change anything.
- Supply chain, production, planning, quality, records, workflows, agents, the Builder, security and records on a USB stick are built and tested.
- "Where AI pays" sorts companies by what they do in 2026: 16 fields, 135 lines of work. Each says what changed, what helps today, what could come next and what is missing for it. The official industry stands beside it.

## Files of the current work
| Work | Files |
|---|---|
| The start and the Assistant | `launcher/page/home.js`, `launcher/page/assistant.js`, `launcher/page/answer.js`, `launcher/front.py`, `launcher/desk.py` (`say`, `ask`) |
| Who gets in | `launcher/browsers.py`, `launcher/__main__.py`, `tests/test_browsers.py` |
| The Mac app | `desktop/`, tested by `desktop/test_workspace.py` |
| What AI may do at all | `launcher/bounds.py`, `launcher/page/permissions.js`, `tests/test_bounds.py` |
| Files from other programs | `launcher/bring.py`, `launcher/sheets.py`, `apps/bring.py`, `engine/src/intake.rs`, `launcher/page/bring.js` |
| Questions to any table | `engine/src/own.rs`, `launcher/watch.py`, `launcher/page/bases.js` |
| Equipment over the network | `engine/src/wire.rs`. Only the engine's part with simulated devices. No window yet |
| The meter for every model call | `launcher/meter.py`, `engine/src/{door,calls}.rs`, `launcher/page/meter.js`, `ci/meter.py` |
| What a small model reads and may change | `engine/src/{pick,lean,room,heard,called,dated}.rs`, `ci/everyday.py` |
| Documents: search, notes, pictures, recordings, folders, summaries | `apps/search.py`, `launcher/{documents,recordings,folders,summary}.py`, `launcher/page/documents.js`, `launcher/three/drawer.js`, `infra/documents/`, `engine/src/{gist,rests}.rs`, `ci/search_manual.py`, `ci/recordings.py` |
| Questions across tables | `engine/src/{tied,clue,query}.rs`, `launcher/asking.py`, `launcher/page/inquire.js`, `ci/tables.py`, `tests/linked.json` |
| Memory | `engine/src/facts.rs`, `apps/facts.py`, `launcher/memory.py`, `launcher/page/memory.js`, `infra/words/alike.swift`, `ci/memory.py` |
| Prompt tests | `engine/src/mark.rs`, `launcher/prompts.py`, `launcher/page/prompts.js`, `launcher/three/scales.js`, `ci/prompts.py` |
| Industries | `trades/`, `launcher/industry.py`, `engine/src/reach.rs`, `launcher/page/industry.js` |

## What changed last
- The seven abilities are built. New: questions across linked tables with checked SQL (`docs/TABLES.md`), a memory that forgets (`docs/MEMORY.md`), prompt tests on scales (`docs/PROMPTS.md`). Each page has the numbers on data that nobody had looked at, also where they are poor: with a 7B model, 19 of 48 hard questions to unknown tables are answered right, and the usual way gets 10.
- What the first four users still missed: a promise names what sets its date, the Builder works with a table that is already here, the start is the one question and no longer a page of ideas, and "Where AI pays" gives a range while its numbers are guesses.
- What anybody sees first is the break-in drill, one click away, and no form (`hello` in `launcher/desk.js`). Setting up a company of one's own is a link below it. The start offers the drill until somebody has run it, and begins with what needs a person today, in one sentence.
- Documents takes notes, photos, recordings and videos beside files, and folders that it reads along. A search leads to the page or the second. A summary comes from a model, and each point is held against what was said (`docs/RECORDINGS.md`, with what didn't work).
- Of the models on a computer, the one that was measured fastest comes first. A model below 3 words a second comes last.
- Every call to a model goes through one meter, also those of a terminal session and of other programs that are let in. It counts what the maker of the model bills, adds under a millisecond, and has the button that stops all AI and the dial for the monthly limit. `python3 ci/meter.py` compares it with a made-up maker's bill.
- The first thing that it measured was RattleOS itself. A short question to a model on this computer took 67 seconds, and 57 of them went into reading descriptions of 30 tools. The model now reads one short list, and everyday changes come out right about twice as often (`docs/LAUNCHER.md`, "From a sentence to a change").
- Search finds the right page first for 57 of 100 questions and not for 40 (`docs/SEARCH.md`).
- Four agents played real users for a first time: an HVAC owner, a dental office, a machine shop's planner and a bank's security lead. None would have paid. The shop couldn't bring in its files, questions to own tables needed a model, and the bank missed a trace of changed rules, a switch for single models and one for everything that leaves. All of that is built now.
- `engine/src/intake.rs` reads the files that other programs give. `engine/src/own.rs` answers questions to any table without a model, and says which word it doesn't know instead of guessing.
- Permissions has a switch that keeps everything AI does on this computer. The proven rule for private data does the refusing. Each change to a rule is in the change log, also one that was made in the files.
- The break-in drill says "not tested" where an attempt couldn't be made. Before, that counted as one that got through.
- A plan is chosen by what it brings in the team's first year. Before, only what fit into half a year of hours counted, and an idea worth $136,000 a month waited because it took eight months. The numbers are ranges by judgement until a company gives its own.
- Before each backup the records are held against the last clean copy (`apps/clean.py`). Changes that the log doesn't know, many rows gone and text that looks encrypted are named, a person decides, and the last clean copy stays. About 1,170 ordinary operations of the tests gave no false alarm.
- A browser no longer sends a lasting key. Both sides prove themselves at each start (`launcher/browsers.py`). An agent picks its model before it is decided what may leave this computer.
- A browser's key counts only at the address where it was made, a script that another program left there is removed at the first visit, and a yes to changed records counts only for what was on the screen.
- Compute compares a month by the token, rented and bought, with dated prices (`engine/src/meter.rs`, `infra/prices.json`).
- The page that asked for a private link is gone. The Mac app ran with all models off and answered 403, and the page took every 403 for an expired link. Now 401 means no key, 403 means a wrong address, and the app has everything that the browser has.
- An agent on a slow computer read the same facts twice. It now gets them once, and an answer that took minutes takes about 25 seconds.
- Four findings of a security review are fixed: records that stay here also stay out of the sums that a model elsewhere is told, a connected program can't see where a stick's files came from, a restored room has to belong to this person, and restored folders are closed to others.

## What was tried and didn't work
- Labels for photographs from macOS alone. They name about 10 of 45 workshop objects, so a caption has to come from a person or a model that sees.
- A summary made of the sentences that say most. On recordings that its rules hadn't seen, it was no better than chance, so a model has to write it, and what it writes has to be checked against the recording.
- The language model that comes with macOS, for search by meaning. Plain words with better counting did more.
- Asking a model for everything. On a Mac with little free memory it took 83 seconds to say who owes money. The records say it in a third of a second.
- `qwen3.5:4b` gives no first word within 60 seconds on that Mac. The next model takes over, and the order is remembered.
- A list of everything that was tested, on the start. Only what needs a person belongs there.

## What comes next
1. The repository is public since December 24, 2026, with private vulnerability reports switched on. Still open: a fresh Linux proof run, the right to the name.
2. The next four users: a GPU cloud engineer, a farm owner, a trucking dispatcher and a law firm. Later the first four again.
3. Building equipment read live over BACnet and Modbus, read-only, first against a simulated building.
4. Records for installed equipment. The window Maintenance is there (`launcher/upkeep.py`, `engine/src/upkeep.rs`). It knows stops, not yet the parts that were changed in time.
5. Supply chain: holidays of the company and of suppliers, size and space, expiry dates. After that several warehouses, price breaks, freight.
6. The other notes in PLAN.md.

## Rules that were learned the hard way
- Nothing may stand between opening RattleOS and using it.
- Never claim more than was proven or measured. Say what is only an idea.
- Ask before any download, with the file, its source and its size.
- After changing anything in `engine/`, run `make prebuilt`. Otherwise every start builds and tests first.
- The whole check: `python3 ci/check.py`, and the engine's own tests with `cargo test --offline --release --manifest-path engine/Cargo.toml`.

## Candidate validation, 28 December

The full discovery run against the shared worktree counted 938 tests, 24 failures, 182 errors and 14 skips. The restricted Mac denied loopback, Seatbelt subprocesses, RAM disks and Chromium registration. Recheck on a normal isolated Mac before release. Both speech helpers returned empty locale lists here. The GitHub integration could read both heads but rejected candidate creation. Use the personal public repository only. Never publish a candidate from the mixed working folder. Build from the reviewed candidate checkout, where packaging rejects unexpected untracked files and links. Run bash ci/release_validate.sh with Python Playwright, Chromium, Node, the pinned references and Cargo dependencies installed. The separate Linux workflow requires an isolated free self-hosted runner. A matching native verdict is still outstanding.
