# Verification record

The completed local runs used an ARM64 Mac. No Linux Rattle executable or production security certificate was generated.

| Check | Result and scope |
|---|---|
| Rattle grammar | Nine files and 85 extracted bodies accepted by the upstream AnTT grammar. Four parser controls passed. |
| Standalone AnTT | 85 declarations across nine modules accepted with no holes. Includes definitions and proof terms. |
| Negative controls | A one-byte overread, a missing right, inverted cloud consent, removal of the privacy check , a reused counter, an unsafe trace and an untrusted workflow each caused its intended theorem to fail. |
| Native kernel behavior | Nine tests on the Rust-compatible projection of the Rattle source. Both the host and the macOS ARM64 prebuilt passed 16 opcode 44 cases covering binary inputs, destination 2 and u64 boundaries. |
| Host integration | Unit tests for the launcher, its gate and the choice of tools, the prebuilt programs, a 256 KiB page, invalid tags, signed authorization changes, pricing, correlated IPC, migration and provider fixtures. |
| Rust | Three tests and Linux x86-64 target checking with all features. No physical token was contacted. |
| Bazel | Dependency analysis for the library, binary and test suite. The standalone specification test passed. |
| Hardware | ARM SIMD and an Apple M4 Metal blit/readback probe. |
| ELF | Independent x86-64 layout check with entry 0x1000 and no writable executable segment. |

## How to reproduce

Run `make refs` followed by `make local`. Install the Rust target with `rustup target add x86_64-unknown-linux-gnu` before `make check-linux` on a cross-check host. The standalone checker imports the same AnTT files in a temporary project, remapping only their module paths. It checks them without cache. The generated Rattle given/needs records, runtime glue and MIR refinement are outside this standalone run. The root .proof files mirror the corresponding kernel .antt sources. Bazel consumes the latter.

`ci/host.py` creates a temporary Rust projection by removing annotations, ghost imports and contract clauses and adapting stdout. It enables overflow checks. Passing those tests does not establish Rattle typechecking or proof completion.

## Linux proof build

Use a fresh x86-64 Linux runner with AVX2, at least 32 GiB RAM, sufficient disk, Bash, Python with venv, Rustup, GCC, Clang, GNU utilities and Bazelisk available as bazel. Run `bash ci/linux.sh` or manually dispatch the workflow on an isolated runner labeled rattle-avx2. The upstream bootstrap can take several hours. The script compares upstream compiler stages, checks the standalone models, builds the Rattle targets and reruns integration tests with the actual executable. Logs and successful output hashes go to .build/evidence.

Resolve any emitted proof goals against the exact compiler-generated context. Use `bazel run //kernel:rattleos_core.dev` for iteration and rerun the full build. The project enables no unproved modules or extra axioms. The pinned upstream core, alloc and std rules declare 12 module exclusions. The upstream rule requires a verdict to cover every dependency the program uses. The missing Linux verdict leaves that coverage unresolved.

`make proof-plan` checks the Bazel action graph for project theorem inputs and verdict actions, rejects project proof exclusions and lists the upstream exclusions in .build/evidence/proof-plan.txt. The build uses checked=off to disable reuse of upstream release proof artifacts. Graph analysis alone executes no proof actions. Keep the verdict tied to the unmodified binary. Do not treat a green functional build as evidence for cryptographic timing, sandbox isolation or provider behavior.

## Outstanding work

Compiler-generated obligations and the full state-machine refinement have no verified verdict. Live Linux containment, independently validated cryptographic evidence, managed model billing, Kubernetes provisioning, S3 durability, CUDA, CXL, RDMA and multi-host failover have not been exercised. Production deployment is blocked on the evidence relevant to each of these features.
