# Threat model

An agent can supply malicious input, forged identifiers, misleading tool descriptions, prompt injections and oversized lengths. Storage may substitute, replay or truncate data. A worker may fail after an effect. A machine can reboot during a transfer. Agent and model text are untrusted data.

## Trust boundary

The trusted supervisor owns the Rattle process, clock, immutable policy, launch manifests, subject identity, consent verifier, exact grant table mapping, journal and all private IPC. A hostile process with access to this channel can issue administrative commands. Never bridge raw tool traffic to this port. Isolate the broker from agents, debuggers, other tenants, inherited descriptors, provider credentials and writable policy files.

The proof assumptions include AnTT, Rattle frontend correctness, the pinned compiler build, the x86/Linux machine model, bounded stack and available memory. See the [upstream threat model](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/THREAT_MODEL.md). Rattle is research software. A Ring-3 CPU privilege level alone provides no sandbox. Host namespaces, cgroups, descriptor isolation, a syscall filter and the chosen filesystem view must be independently validated.

## Protected operations

Only a trusted controller can install a grant. The snapshot gate verifies a signature on immutable canonical bytes including the file digest, tool, subject, boot, expiry and one-use ID. Dispatch and revocation are ordered. Output remains untrusted. The implementation uses non-reusable slots and root-issued grants. Multi-level delegated grant trees in the design have no exposed issuance interface.

The crypto boundary verifies public RSA-PSS-4096 and ECDSA P-256 signatures with the cryptography library. Private operations use the separate PKCS#11 process. Provider approval is a signed external assertion. The broker cannot establish the truth of that assertion. Pin the authority, immutable binary and module, device identity, patch level, target profile and evidence expiry. Use a single exclusive key owner with a protected monotonic allocator per material ID. A local SQLite file cannot prevent an administrative rollback.

## Cells

Each connection's program runs in a cell of its own (`infra/cell.py`): Seatbelt on a Mac, and namespaces through bubblewrap on Linux. The cell names what the program may read, what it may write and whether it may use the network. Everything else that a person keeps in their home folder, on other disks or in temporary folders is closed to it, and so are RattleOS's rules, journal and records. The operating system enforces a cell, so the program can't undo it, and its child processes stay inside.

- The company's records and documents: their own database files, no network.
- Files and Git: the folder that a person chose, no network. Keys and login items inside that folder stay closed.
- Notes: a folder of its own, no network. Web pages, remote servers and APIs: the network, no files. One that works with another computer can't reach servers on this one.
- A person's own program is held only partly. It keeps the network and the home folder, without keys, browser data, login items and RattleOS's own folders.

`tests/test_cell.py` tries to get out of a cell, and the Security window does the same on the computer it runs on. The Linux cell has not been run in our tests yet, since they ran on a Mac. Without bubblewrap a program on Linux runs without a cell, and the Security window says so. macOS marks `sandbox-exec` as deprecated. It still works in macOS 26, and Apple may remove it.

System programs and libraries stay readable. A cell doesn't limit processor time or memory, and doesn't protect against a fault in the operating system itself.

## Decisions that can be asked again

The gate's journal keeps the numbers of every call to `sys_mcp_call` and `release_data`, but not the text of the request. The Rattle kernel window puts them to the kernel again, and the proof checker compares the answer with the specification. This shows that the rule was applied rightly to those numbers. That the numbers were right, such as who called, rests on the gate, which is tested and not proven. The journal is a file of the person who runs RattleOS, so someone with that person's rights could change it.

## Exclusions

The standalone memory trace proof covers the abstract sequential address sequence. It excludes compiled instruction timing, speculation, caches outside that model, physical attacks, operating system scheduling, device DMA behavior and residual copies in the broker. Plaintext crosses trusted process pipes. Python allocations cannot guarantee erasure. The runtime clears an evicted vector at source level. Compiler-retained wipes and hardware erasure have no certificate here. Fault timing, page residency and query lengths are visible.

No deployment evidence is supplied for external spending limits, remote deletion, confidential GPU operation, live hypervisor fencing or cross-cluster consensus. Disable any operation whose required external assurance cannot be established.
