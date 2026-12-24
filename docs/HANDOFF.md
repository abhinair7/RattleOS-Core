# Handoff

For whoever goes on from here, a person or an AI with an empty memory. Read this first, then [AGENTS.md](../AGENTS.md) for who has which files, and [PLAN.md](PLAN.md) for the design. Rewrite it whenever a piece of work ends. Last written on 23 December 2026.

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
| Industries | `trades/`, `launcher/industry.py`, `engine/src/reach.rs`, `launcher/page/industry.js` |

## What changed last
- A plan is chosen by what it brings in the team's first year. Before, only what fit into half a year of hours counted, and an idea worth $136,000 a month waited because it took eight months. The numbers are ranges by judgement until a company gives its own.
- Before each backup the records are held against the last clean copy (`apps/clean.py`). Changes that the log doesn't know, many rows gone and text that looks encrypted are named, a person decides, and the last clean copy stays. About 1,170 ordinary operations of the tests gave no false alarm.
- A browser no longer sends a lasting key. Both sides prove themselves at each start (`launcher/browsers.py`). An agent picks its model before it is decided what may leave this computer.
- A browser's key counts only at the address where it was made, a script that another program left there is removed at the first visit, and a yes to changed records counts only for what was on the screen.
- Compute compares a month by the token, rented and bought, with dated prices (`engine/src/meter.rs`, `infra/prices.json`).
- The page that asked for a private link is gone. The Mac app ran with all models off and answered 403, and the page took every 403 for an expired link. Now 401 means no key, 403 means a wrong address, and the app has everything that the browser has.
- An agent on a slow computer read the same facts twice. It now gets them once, and an answer that took minutes takes about 25 seconds.
- Four findings of a security review are fixed: records that stay here also stay out of the sums that a model elsewhere is told, a connected program can't see where a stick's files came from, a restored room has to belong to this person, and restored folders are closed to others.

## What was tried and didn't work
- Asking a model for everything. On a Mac with little free memory it took 83 seconds to say who owes money. The records say it in a third of a second.
- `qwen3.5:4b` gives no first word within 60 seconds on that Mac. The next model takes over, and the order is remembered.
- A list of everything that was tested, on the start. Only what needs a person belongs there.

## What comes next
1. Agents that each play one real user, from an HVAC owner to a bank's IT lead, with a real job and no hints. Few at a time. Fix what stops them, then send them in again.
2. Building equipment read live over BACnet and Modbus, read-only, first against a simulated building.
3. Records for installed equipment, and the window Maintenance.
4. The other notes in PLAN.md, then the public release: README, a contributor guide, the name, a fresh Linux proof run.

## Rules that were learned the hard way
- Nothing may stand between opening RattleOS and using it.
- Never claim more than was proven or measured. Say what is only an idea.
- Ask before any download, with the file, its source and its size.
- After changing anything in `engine/`, run `make prebuilt`. Otherwise every start builds and tests first.
- The whole check: `python3 ci/check.py`, and the engine's own tests with `cargo test --offline --release --manifest-path engine/Cargo.toml`.
