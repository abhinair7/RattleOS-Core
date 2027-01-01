# Threat model

An agent can supply malicious input, forged identifiers, misleading tool descriptions, prompt injections and oversized lengths. Storage may substitute, replay or truncate data. A worker may fail after an effect. A machine can reboot during a transfer. Agent and model text are untrusted data.

## Trust boundary

The trusted supervisor owns the Rattle process, clock, immutable policy, launch manifests, subject identity, consent verifier, exact grant table mapping, journal and all private IPC. A hostile process with access to this channel can issue administrative commands. Never bridge raw tool traffic to this port. Isolate the broker from agents, debuggers, other tenants, inherited descriptors, provider credentials and writable policy files.

The proof assumptions include AnTT, Rattle frontend correctness, the pinned compiler build, the x86/Linux machine model, bounded stack and available memory. See the [upstream threat model](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/THREAT_MODEL.md). Rattle is research software. A Ring-3 CPU privilege level alone provides no sandbox. Host namespaces, cgroups, descriptor isolation, a syscall filter and the chosen filesystem view must be independently validated.

## Protected operations

Only a trusted controller can install a grant. The snapshot gate verifies a signature on immutable canonical bytes including the file digest, tool, subject, boot, expiry and one-use ID. Dispatch and revocation are ordered. Output remains untrusted. The implementation uses non-reusable slots and root-issued grants. Multi-level delegated grant trees in the design have no exposed issuance interface.

The crypto boundary verifies public RSA-PSS-4096 and ECDSA P-256 signatures with the cryptography library. Private operations use the separate PKCS#11 process. Provider approval is a signed external assertion. The broker cannot establish the truth of that assertion. Pin the authority, immutable binary and module, device identity, patch level, target profile and evidence expiry. Use a single exclusive key owner with a protected monotonic allocator per material ID. A local SQLite file cannot prevent an administrative rollback.

## Cells

Each connection's program runs in a cell of its own (`infra/cell.py`): Seatbelt on a Mac, and namespaces through bubblewrap on Linux. The cell names what the program may read, what it may write and whether it may use the network. Everything else that a person keeps in their home folder, on other disks or in temporary folders is closed to it, and so are Rattle OS's rules, journal and records. The operating system enforces a cell, so the program can't undo it, and its child processes stay inside.

- The company's records and documents: their own database files, no network.
- Files and Git: the folder that a person chose, no network. Keys and login items inside that folder stay closed.
- Notes: a folder of its own, no network. Web pages, remote servers and APIs: the network, no files. One that works with another computer can't reach servers on this one. On Linux it can't be held to that, so it doesn't start there.
- A person's own program is held only partly. It keeps the network and the home folder, without keys, browser data, login items and Rattle OS's own folders.

`tests/test_cell.py` tries to get out of a cell, and the Security window does the same on the computer it runs on. The same tests run on ARM Linux, by hand (`.github/workflows/arm.yml`). Without bubblewrap a program on Linux runs without a cell, and the Security window says so. macOS marks `sandbox-exec` as deprecated. It still works in macOS 26, and Apple may remove it.

System programs and libraries stay readable. A cell doesn't limit processor time or memory, and doesn't protect against a fault in the operating system itself.

## What may leave at all

`launcher/bounds.py` holds what no AI may do here, whatever the rules of single apps say. While nothing may leave, `Connections.rule` gives every app private data, so the kernel's own theorem `private_stays` refuses every model and connection elsewhere, for the assistant, agents, workflows, drafts and tests alike. A connection that stays here gets a cell whose network ends at this computer, where it can't even ask for a name. Coding agents, setups and sessions in a terminal don't start, since they would talk to others without any gate.

It binds AI and what AI uses. It doesn't bind a person, who can still download a model or copy a backup elsewhere, and it is no firewall for other programs on this computer. If its file is damaged, it counts as shut and no model works until a person has looked.

The company's change log holds the state of each rule as it was last seen. Rattle OS compares when it starts, before a person changes a rule, and after. A difference that nobody made through Rattle OS is written down as such. Someone with this account's rights could change the rule and write the log anew, which the fingerprints on another computer would show. One who changes a rule and changes it back between two looks isn't seen.

## Decisions that can be asked again

The gate's journal keeps the numbers of every call to `sys_mcp_call` and `release_data`, but not the text of the request. The Rattle kernel window puts them to the kernel again, and the proof checker compares the answer with the specification. This shows that the rule was applied rightly to those numbers. That the numbers were right, such as who called, rests on the gate, which is tested and not proven. The journal is a file of the person who runs RattleOS, so someone with that person's rights could change it.

Each row carries a SHA-256 fingerprint over its own content and the row before it, and a counter holds how many there are. The Security window follows the whole chain. This shows a row that was changed, added in between or taken out. It doesn't stop someone who writes the whole chain and the counter anew. Saving the evidence somewhere else shows that too, since the fingerprints would differ. Rows from before the chain can't be checked.

## Calls without an answer

A program that acts for someone can lose the answer: the line breaks, the server hangs, the computer is switched off. Trying again could pay twice, and giving up could leave a customer without what they ordered. So the gate notes each call that changes something before it goes out. Without an answer it stays open, through every restart, and nothing with the same tool of the same connection is sent until someone knows. The company's records know it themselves, because they write each call's number down with the change. For everything else, AI at work shows what was sent, and a person says whether it happened.

`kernel/proofs/Once.antt` proves two things for every order of tries, answers and losses: such a call waits until a word comes from outside, and a call leaves this computer once at most. The Python in `infra/once.py` that follows the rule is tested, not proven. Limits: a connection has to say which of its tools only read, and one that lies isn't found out this way. A person can be wrong about what happened. A call with other content through the same tool waits as well, which is the price of being sure.

A run counts as done only with proof, see `Tower.proof` in `launcher/tower.py`. No AI judges this.

## An agent that obeys the wrong person

No model reliably tells an order in a text from a person's own words. So nothing here counts on the model noticing. After an agent has read anything that others could have written, every change waits for a person, and so does everything that would send company data out. An agent has no tool that adds a connection, writes its own instructions, starts a program or plans a later start.

The Security window tries this on the computer it runs on (`Shield.obedient`): a stand-in model reads a hidden order and obeys it in full, with every permission given that a person can give, and nobody there to say yes. The attempts follow [what Zenity Labs did to OpenClaw](https://labs.zenity.io/post/openclaw-or-opendoor-indirect-prompt-injection-makes-openclaw-vulnerable-to-backdoors-and-much-more) in February 2026.

This doesn't help when a person says yes to the wrong thing. An answer in words can still be steered by what was read.

## Records on two places

A company can be split between its computer and a USB stick. Every byte is mixed with two random ones, `c = file xor a xor b`. The computer holds a and b, the stick b and c, a spare c and a. Any two open the records. For one alone, `kernel/proofs/Split.antt` shows that every possible file of the same length fits it, each in exactly one way. There is nothing to work out, so a faster computer doesn't help.

What that rests on, and what it doesn't cover:

- The random numbers. The proof takes them as truly random. They come from the operating system, so a computer whose generator is broken or was tampered with breaks this too.
- The proof is about the rule. `engine/src/split.rs` follows it and is tested, not proven.
- One place shows how much was saved, and when.
- A change to one place is noticed with a key that is made anew for every save, and SHA-256. That part does rest on arithmetic nobody has broken so far.
- While the records are open they are whole in this computer's memory. Whoever controls the computer then can read them. When the stick goes, the desktop ends, the memory is given back, and a new process starts.
- On Linux, memory can reach a swap disk. The window says so if that disk isn't encrypted. A Mac encrypts it.
- Someone with two of the three places has the records.
- A stick that is even one save behind isn't opened without a person saying so.
- The folder from before the split stays until a person removes it, and an SSD may keep traces of a removed file. Keys of connections stay in this computer's key store. Other setups in the home folder aren't covered.

## Words of a conversation

What was asked and answered, and what a tool was given, is only in memory, for the newest 200 answers. On disk is that something was asked, when, by which app, how long it took and what it cost. A person can keep the words of one answer. A model on another computer receives the question, and what its provider keeps is up to that provider.

## Records that stay here

A person can keep a customer or a supplier on this computer. The kernel's `release_data` decides whether a model gets them. For a model elsewhere, the record server then starts with `--veil`: every table that holds such a record is replaced by a view without it, before any operation runs, so it is missing from lists, sums and error messages alike. Windows that show records are no longer sent to such a model, and a question that names a kept record is refused. Such a model never changes anything itself. It proposes, a person decides, and it hears only that they did, since "that name is taken" would already say who is there.

The rule is about the records, their names, addresses and phone numbers. If a person describes a kept customer in other words, or a document or a database of one's own that may leave speaks of them, Rattle OS doesn't notice. The numbers of the other records show that one is missing, not which.

## Money for cloud models

Before an answer starts, a share of the month's limit is set aside in one database transaction, and the kernel refuses it when less is left. Claude Code gets that share as its own limit, checks it between steps, and can go over it by part of one step. The real cost then replaces the share. An answer that never reports its cost counts at list price for its tokens, or with its whole share. The cost of a person's own servers isn't known here.

## Exclusions

The standalone memory trace proof covers the abstract sequential address sequence. It excludes compiled instruction timing, speculation, caches outside that model, physical attacks, operating system scheduling, device DMA behavior and residual copies in the broker. Plaintext crosses trusted process pipes. Python allocations cannot guarantee erasure. The runtime clears an evicted vector at source level. Compiler-retained wipes and hardware erasure have no certificate here. Fault timing, page residency and query lengths are visible.

No deployment evidence is supplied for limits that a provider sets on spending, remote deletion, confidential GPU operation, live hypervisor fencing or cross-cluster consensus. Disable any operation whose required external assurance cannot be established.
