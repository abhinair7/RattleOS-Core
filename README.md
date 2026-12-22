# RattleOS Core

RattleOS Core implements a single-tenant userspace reference monitor for autonomous model workloads. The [Linux Rattle proof build](docs/EVIDENCE.md) passed for the recorded kernel and runtime snapshot. The surrounding host applications remain research software. Do not use it as the sole isolation boundary for untrusted workloads.

## Native hardware studio

[Build the Mac app](desktop/README.md) for the product workspace. [The engineering guide](docs/ENGINEERING.md) covers CAD exports, tool launch checks, local AI and the limits of workflow optimization. Original code is available under the [MIT license](LICENSE). Third-party licenses remain in force.

## The desktop

Open [RattleOS.command](RattleOS.command) on macOS or run `python3 launch.py`. A desktop for a manufacturer opens in the browser. It opens on **Overview**, whose panels each person can choose and order for running a factory, serving models or building agents. Describe a problem in the search field, and **Solve** suggests whether to build a web page, an app, a workflow, an agent, an MCP connection or an API, and why. Ready-made apps cover production, customers, orders, stock and invoices. An assistant can look things up in them. A change it wants to make waits on a card until someone approves it. **AI setup** suggests a model for a job, with the research behind it, and sets up models, tools, a GitHub repository and skills.

Hold Space and speak, or press Ctrl+Shift+Space anywhere. In a text field the words are typed there. Elsewhere they open apps, move windows, look things up, ask the assistant or prepare a change, such as "stop mill 2, spindle too hot". A change is read back and happens only after yes. "Stop all AI" works at any time. Speech is turned into text by macOS on this computer and isn't stored, which needs macOS 26 for now. Typing `>` in the search field takes the same commands. The right mouse button or menu key shows what can be done with a row, a window or the desktop.

**Connections** says which app may use which API or MCP server, where each app's model runs, and whether its data may leave this computer. The kernel decides every call. A new tool asks first. Once a conversation holds both outside text and company records, nothing more goes out without a person's yes. **Compare models** in the same app asks models questions whose answers the records hold, and says when the difference is too small to tell.

**Documents** answers from a company's own files: PDF, Word, text, and scans that macOS reads on this computer. An answer cites its passages, and a citation opens the page with that passage marked. Each number, date and code in an answer is looked up in the passages it cites, and one that isn't there is pointed out. That check knows nothing about meaning, so it can't catch a wrong conclusion. A new document stays on this computer and only the Assistant app may read it. The kernel's `release_data` rule keeps it from any model elsewhere, also in later answers that build on it. When documents were left out of an answer, a line under it tells you how many and why. The model isn't told. Python picks the documents for that rule and searches them, and that part is tested, not proven. After a document was read, every change to the records and everything sent out waits for a person, since a supplier could have written instructions into it. Backups hold the records and not the documents, so keep your originals.

The desktop has a page of tools for each kind of engineer: **Machine learning**, **Inference**, **Forward deployed** and **Security**. **Compute** plans how many GPUs a model needs, writes vLLM, SGLang, Slurm, Kubernetes and Terraform files, and times every token of a running server. **Answer traces** shows every model and tool call of an answer on a time line, with its tokens and cost, and saves it as OpenTelemetry JSON. Questions and answers are kept in it on this computer until you delete them. **Data** has read-only SQL, the change log and backups. **Proof** runs the proof checker over the kernel's rules and checks that the system is healthy. It also says what isn't proven yet. The same tools work in a terminal, and each command takes `--json`:

```sh
./rattleos plan Qwen/Qwen3-32B --concurrency 32
./rattleos bench http://127.0.0.1:11434/v1 --model qwen3.5:4b
./rattleos backups --check
./rattleos evals run --model qwen3.5:4b
```

A change is on the disk and in the log before anyone is told that it happened. The log is a chain of hashes, so an edited entry shows. A copy is made every hour in which something changed, and opened and checked before it counts. Tests kill the writer again and again to check that nothing it reported is lost. A real power cut hasn't been tested. `desktop.json` in the home folder holds the theme, row height and panels, and can be edited by hand.

Records stay in one file on the computer. With a Claude model, the records that a question needs go to Anthropic, after consent.

Apple silicon Macs with macOS 13 or later use the programs in `prebuilt/`, so they need Python 3.9 and no compiler. Other computers build them, which needs Rust. The [integration guide](docs/LAUNCHER.md) describes the apps, the shared policy and the limits of approval. Local MCP servers run behind the [stdio gate](docs/STDIO_GATE.md). Claude Code's built-in tools stay outside it.

After changing the kernel run `make prebuilt`. `make package` zips a copy to share into `dist/`. Run `make review` to inspect existing setups without executing them. [AGENTS.md](AGENTS.md) says who works on what.

## Run locally

This checkout already has the pinned sources in `references/`. A clean extraction needs Git, Python 3.9+, Rustup, Clang, GNU Make and the Python dependencies. Rustup reads the pinned nightly from rust-toolchain.toml. The standalone proof checker builds from the pinned AnTT sources.

```sh
make refs
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r requirements.txt
make local
make inventory
```

On macOS run `make metal` before inventory for a GPU command-buffer check. On Linux, NVIDIA discovery uses nvidia-smi. The dedicated Linux proof runner is described in [the evidence record](docs/EVIDENCE.md).

## Architecture

```mermaid
flowchart LR
  L[Launcher] -->|setup preflight| B
  A[Agent] -->|bounded input| B[Trusted supervisor]
  B <-->|private ROS1 pipe| C[Rattle runtime]
  C --> D[ContextMMU and resident pages]
  C --> E[SyscallGate and grant table]
  C --> F[CryptoShield admission]
  B --> G[Durable intent journal]
  B -->|approved invocation| H[Linux isolated MCP worker]
  B --> I[PKCS11 token worker]
  B -->|sealed KV| J[Versioned storage]
  B -->|approved input| K[Model endpoint]
```

Rattle owns page state, resident byte buffers, transfer IDs, authorization, one-shot dispatch, pricing, hard placement limits, nonce arithmetic and result admission. The runtime uses the Rattle Rust dialect for framed I/O. Rust supplies process containment, an IPC client and PKCS#11 operations. Python handles host APIs, SQLite, storage and external receipts. The C header implements the byte-level control ABI. The separate x86 ELF fixture verifies section placement at 0x1000.

| Component | Main files |
|---|---|
| Kernel transitions and state | [machine.rt](kernel/machine.rt), [mmu.rt](kernel/mmu.rt), [ipc.rt](kernel/ipc.rt), [sys_gate.rt](kernel/sys_gate.rt) |
| Cryptography | [crypto_shield.rt](kernel/crypto_shield.rt), [token worker](mcp_sandboxes/token_worker.rs), [provider admission](infra/token.py) |
| Placement and inference | [fabric.rt](kernel/fabric.rt), [discovery](infra/fabric/__init__.py), [cloud clients](infra/cloud/__init__.py) |
| Storage and migration | [pager](infra/pager.py), [checkpoint coordinator](infra/fabric/migration.py) |
| Proofs | [specs](kernel/specs), [checked model lemmas](kernel/proofs), [verification limits](docs/EVIDENCE.md) |
| Operational controls | [threat model](docs/THREAT_MODEL.md), [recovery](docs/RECOVERY.md), [ABI](docs/ABI.md) |

## Use the kernel

```python
from infra.core import Port
from infra.cloud import Model, select
import time

port = Port(".build/host/policy-host", boot=7, balance=100)
try:
    local = Model("local", "qwen2.5:14b", 0, 0, 50000, 8192, 1, 1, int(time.time()) + 60, "edge")
    score, cost, model = select(port, [local], 1024, 128, 1, set(), {"edge"}, 100, 100000, 1, 1, 1)
    print(model.model, score, cost)
finally:
    port.close()
```

This example makes no network request and uses a synthetic rate card. Replace the executable with `bazel-bin/runtime/rattleos_runtime` only after a successful proof build. Never expose the Port object, process pipes or administrative opcodes to an agent.

## Infrastructure boundaries

- A context has at most 256 page indices, 64 MiB per image and 256 MiB total resident storage. Each broker dedicates one process to one tenant and context. Select a layout that includes the complete model, tokenizer, precision, adapter and position identity. The last partial page is immutable.
- Inference adapters use a local Ollama endpoint, Anthropic Messages or OpenAI Responses. Input bounds, tariff revisions, regions, model permissions, current labels, deadlines and spend limits come from trusted policy. Set provider credentials only in the broker environment. No automatic cloud fallback is enabled. Provider token accounting and external billing limits require independent enforcement.
- S3 requires boto3, a versioned bucket and scoped credentials. Encrypted KV is separate from exported model input. The PKCS#11 bridge requires a pinned module, serial, key label, PIN reader and independently signed evidence. Software-AES test keys exist only in tests.
- Kubernetes claims use the DRA v1 interface with a pinned CA, namespace, device class and signed single-use plan. A pool administrator must enforce TTL and billing caps independently. A claim receipt does not launch a pod. CXL and RDMA inventory informs placement. Physical peer DMA and accelerator execution require hardware-specific enforcement outside this repository.
- The MCP endpoint supports one read-only immutable snapshot per authorized process. It requires Linux x86-64, Bubblewrap, unprivileged user namespaces, seccomp and a delegated systemd user scope. It never accepts a shell command. Additional servers require separate policy and containment review.

The [architecture](rattle_repo_architecture.json) and [contracts](rattle_contract_spec.json) remain the design inputs. The checked-in implementations split each operation between Rattle decisions and the trusted effect adapters. The 48 function mappings are checked for consistency. Their full end-to-end specifications remain proof obligations.

## Provenance

Run `python3 ci/references.py` to validate the exact clean revisions of [Rattle](https://github.com/anthropics/rattle), [MCP reference servers](https://github.com/modelcontextprotocol/servers) and [xv6-riscv](https://github.com/mit-pdos/xv6-riscv). Their original licenses remain in their checkouts. The design adapts the page ownership and syscall dispatch ideas from xv6. No RISC-V kernel is linked. The reference checkouts and installed tools are excluded from the portable source archive.
