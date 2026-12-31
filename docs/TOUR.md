# The ten-minute tour

For someone who reads code to judge a project. Each stop is a claim, the code behind it, the test that would fail if it were false, and its limit.

```mermaid
flowchart LR
  P[Person] --> D[Desktop]
  D --> M[Model, here or in a cloud]
  M -->|every tool call| G[Gate]
  G <-->|may it?| K[Rattle kernel]
  G -->|yes| T[Records, documents, MCP servers, APIs]
  G -->|ask| P
  G --> J[(Journal, written before the call)]
```

## 1. The model never holds a permission

The gate is a separate process in front of each tool server. It asks the kernel about every call, and writes the call down before sending it.

- Code: [`infra/stdio_gate.py`](../infra/stdio_gate.py), [`kernel/`](../kernel)
- Test: `test_an_app_gets_only_what_it_was_given` in [`tests/test_connections.py`](../tests/test_connections.py) uses the real gate and kernel
- Limit: the gate doesn't confine what a server does by itself. A server you connect runs with your rights

## 2. Prompt injection is treated as certain

Once a conversation holds both company records and outside text, nothing goes to another computer until a person approves that exact message. The rule is `release_data`. Nothing depends on the model noticing an attack.

- Proof: [`kernel/proofs/`](../kernel/proofs), checked again whenever someone opens the Proof app
- Test: `test_outside_text_and_records_together_need_a_person_to_send`
- Limit: text that a customer wrote *inside* a record isn't recognised as outside text

## 3. An approval covers what the person saw

A change is rehearsed first, and shown as a card. If the records change before the yes, the card is void.

- Code: [`apps/business.py`](../apps/business.py), [`launcher/desk.py`](../launcher/desk.py)
- Test: `test_a_card_is_void_once_its_records_change` in [`tests/test_desk.py`](../tests/test_desk.py)

## 4. What was reported as saved is saved

A change is on the disk and in a chain of hashes before anyone hears of it.

- Code: [`apps/store.py`](../apps/store.py), [`launcher/offsite.py`](../launcher/offsite.py)
- Test: `test_a_killed_process_loses_nothing_that_it_reported` kills the writer again and again. [`tests/test_offsite.py`](../tests/test_offsite.py) restores a lost computer from its recovery key alone
- Limit: a real power cut hasn't been tested. SFTP and S3 backups have code but no test against a real server

## 5. Private documents stay with who may read them

Permission is applied before the search, so a hidden document can't be found, counted or guessed at. Every number, date and code in an answer is looked up in the passages it cites.

- Code: [`apps/search.py`](../apps/search.py), [`apps/library.py`](../apps/library.py), [`launcher/documents.py`](../launcher/documents.py)
- Test: [`tests/test_documents.py`](../tests/test_documents.py), and [`tests/test_search.py`](../tests/test_search.py) with its own question set
- Limit: the check on answers knows nothing about meaning, so it can't catch a wrong conclusion

## 6. Models are measured, not trusted

Evaluations use questions whose answers the records hold, repeat them, and give a confidence bound. `./rattleos evals check` fails a build when a model got worse. Every answer keeps a trace with time, tokens and cost, which exports as OpenTelemetry.

- Code: [`launcher/evals.py`](../launcher/evals.py), [`launcher/trials.py`](../launcher/trials.py), [`launcher/traces.py`](../launcher/traces.py)

## 7. Factory machines can be read, never moved

The OPC UA link has no code that writes a value or calls a method.

- Code: [`apps/opcua.py`](../apps/opcua.py)
- Test: [`tests/test_factory.py`](../tests/test_factory.py) reads a simulated controller through the gate
- Limit: it signs in anonymously, and hasn't met a real controller

## 8. A database is an app, an API and a model

Open Databases and take an example. It is one SQLite file that a small Rust program ([`engine/`](../engine)) looks after:

- Every change goes into a log with hashes, and can be undone. Exports are PostgreSQL, MySQL, Parquet, CSV, JSON and SQLite.
- The API listens only on this computer. Each key says what it may do with which table, and the Rattle kernel decides each request ([`serve.rs`](../engine/src/serve.rs)).
- "App" makes a web app from plain files with nothing to build. Earlier versions of it can come back.
- "Predict" trains gradient boosted trees and a neural network, and keeps the one that does better on rows set aside for that choice. The result comes from other rows, a fifth of all, which neither saw. If the gain over simple guessing could be chance, it says so. [`stats.rs`](../engine/src/stats.rs) holds the methods: Wilson's interval, McNemar's exact test, t tests on groups or stretches of time, Holm's correction, temperature scaling and split conformal ranges. For biotech data, all rows of one donor, patient or batch stay on the same side of the test.

What it doesn't do: images, sequences, language models or training on a GPU. It learns from tables, on the CPU. It is no medical device, and its results need review by people who know the data.

How the statistics were checked: the distributions, t test, Wilson's interval and McNemar's test (today a cross-check of `fair.rs`) agree with SciPy 1.18 to nine digits. On simulated tables of 300 rows, pure noise was called better than guessing in under 1 of 100 runs, and 90% ranges held 90% of new values. With 30 donors and no real signal, a test that mixes donors was fooled in 52 of 100 runs, and one that keeps them together in 2. On series where days resemble each other, a false claim came in 4 of 100 runs, above the 2.5 that the method aims for.

Tests: [`tests/test_bases.py`](../tests/test_bases.py) and the tests in `stats.rs`.

## 9. An agent gets only what was ticked

Agents run on demand, on a model here or on your own server. [`agent.rs`](../engine/src/agent.rs) runs the loop, and asks the Rattle kernel about each tool of its own. Calls to connections go through the gate.

- A change to a table always waits for a person. So does a web address once company data was read, and a connection's tool that doesn't say it only reads once outside text was read.
- Changing a document's rule, stopping all AI or closing Rattle OS ends a run.
- Search is by words, by meaning with a local embedding model, or both.

What it doesn't do: run on a schedule, keep a setup for later, or use AWS or Azure. A run shows its steps on screen but keeps no lasting log of them. Tests with a stand-in model: [`tests/test_agents.py`](../tests/test_agents.py).

## 10. A guess counts once it survived an attack

A model that is asked for patterns always finds some. [`instinct.py`](../launcher/instinct.py) uses none. It guesses from the older half of the records and carries at most five guesses. Each has to pass Fisher's exact test on the newer half, with Holm's correction for the number carried. Then it is compared among cases that are alike in everything else, which is how a wrong culprit is let go.

- Test: [`test_instinct.py`](../tests/test_instinct.py) builds companies in which the truth is known, with a link, without one, and with a false one.
- Limit: it needs cases that don't lead to each other, and about ten of a kind in each half. It finds what goes together, and not why.

## 11. Freedom is earned by being right

Each prediction about a late payment or delivery is made again from what was known on its day, and marked. [`finds.py`](../launcher/finds.py) treats the record as a bet against the usual rate. Only at 20 to 1 may it ask to change one thing on a fixed list, with a yes that can be taken back. The rules for AI, the gate and the kernel aren't on that list.

- Test: [`test_crew.py`](../tests/test_crew.py) checks that luck reaches those odds in at most 1 of 20 records, and that no prediction uses something that was only known later.
- Limit: in the example company 5 of 6 predictions were right, which isn't enough yet, so it has earned nothing.

## Choices, and what they cost

| Choice | Instead of | Why | Cost |
|---|---|---|---|
| Decide outside the model | A stricter prompt | An instruction isn't a permission | Every tool needs a gate process |
| One SQLite file | A database server | Stock and money have to be right, and a company can start in a minute | One computer writes. A database that people made can move to PostgreSQL if more should |
| Plain JavaScript, no build step | React | Anyone can change a screen and reload | No types, and more care with names |
| Fixed versions and hashes for installed servers | The newest version | A hijacked release doesn't get in | Someone has to update the locks |
| Fixed commands in Tools | A command field in the page | A flaw in the page can't run anything else | A new command is a code change |

## Run the evidence

```sh
make check          # every test, the page and a search for leaked keys
./rattleos gate     # how long the kernel takes to decide
make check-models   # the proofs, and changed rules that must fail them
```

Rattle's own full Linux build has passed for [one recorded version](EVIDENCE.md). On a Mac the kernel is translated from the same source and tested, which is weaker.

## How it was made

One person directed it and two AI coding agents, Claude Code and Codex, wrote most of the code. The checks above exist because of that: agents write convincing code that is wrong, so a claim here needs a test that can fail. [`AGENTS.md`](../AGENTS.md) holds the working rules that the agents share.
