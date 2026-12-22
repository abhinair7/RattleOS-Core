# Workflow Lab

Start with a repeatable problem. Which requests does an adapter misroute? Can a misclassified request reach a record? How much review capacity does a burst need? The Mac runs a real local classification experiment and separate queue simulations. The company desktop and live ERP remain independent.

## Run

Follow [desktop setup](../desktop/README.md) on Apple silicon. Use Python 3.12, uv, Xcode command line tools, a trusted checkout and the built host policy and AnTT checker. Provisioning downloads packages and a pinned public [SmolLM2 checkpoint](https://huggingface.co/HuggingFaceTB/SmolLM2-135M-Instruct/tree/12fd25f77366fa6b3b4b768ec3050bf629380bac). The local run has no hosted API calls. Use synthetic data only.

```sh
bash desktop/setup-replay.sh
bash desktop/build.sh
bash desktop/replay.sh --rank 4 --rate 2 --staff 4 --top 3 --noise 20 --seed 42
open -n dist/RattleOS.app --args --replay
```

Choose a profile, inspect mistakes and use **Try a request** to exercise a completed checkpoint in shadow mode. The exact read in the selected fixture is the only lookup eligible for a grant. A classification of Read is also necessary. All other prompts are blocked at the tool boundary. A reviewer name records intended routing, without notifying anyone. Captured prompts stay on the Mac. Individual probes use stdin and return a decision to the window without adding the request to the report.

Under **Configure**, save the template and edit one or more entries. Load the JSON and run again. The settings apply to the next run. Use 1–32 entries in a regular UTF-8 file up to 64 KiB. All fields are mandatory. A name must be unique. Keep each text field printable and within 180 UTF-8 bytes, names within 42 characters and the service target within 1–240 minutes. The four requests must be distinct. No scripts, URLs to fetch, executable fields or runtime grants are accepted. Names, evidence, sample requests, sources and review roles are data.

| Field | Meaning |
|---|---|
| name, owner | Display name and simulated handoff role |
| source, record, evidence | Reference system label, synthetic record key and approved extract |
| query, review, incident, deny | Four prompts with expected outcomes, used only for evaluation and fixture scope |
| minutes | Target for completion including review |

## How the experiment works

1. The local Rust projection and AnTT check specific Rattle decisions for a free local route, a paid negative control, data release and request bounds. The sandbox denies network access to the replay process and its children. The trusted host supplies identity, locality, classification and the price of the fixed local operation.
2. MLX runs all 30 frozen layers. The classifier scores four next-token choices using the tied output embeddings. A rank-r residual update maps 576 standardized features through r hidden dimensions to four logits. The update trains on 32 fixed generic examples for 120 steps. At rank four it has 2,320 trainable parameters. This is output-head adaptation, with no pretraining, attention-layer fine-tuning or general chatbot generation. Temperature rescales reported confidence. Positive rescaling leaves the winning class unchanged.
3. The checkpoint is reloaded and checked. The held-out profile examples are never used for gradients. They are reused for comparing settings, so results are exploratory. A future release needs independent test data. Each profile exercises a positive synthetic grant, foreign owner, revocation, missing right, missing approval, and a separate decision on scoped reads. The search uses a disposable SQLite index. A second tenant, stale row and untrusted instruction are excluded by document scope. A positive search requires retrieval of the designated record. This tests explicit identity filtering, not a general solution to prompt injection or stale data detection.
4. Each queue samples 600 Poisson arrivals. The middle 150 requests in the burst scenario have three times the configured rate. One serial worker takes sampled measured classifier, lookup and gate times. Review duration is triangular with minimum 30, mode 90 and maximum 210 seconds. First available reviewer wins. The four case types have equal probability. Scoped reads skip review only for a classified, authorized sample with exact evidence. All comparisons use matched arrivals and service draws for the same seed. Timings include host contention. They do not measure a production service.
5. A candidate is held if classification regresses against the base, a deny or incident is missed, any required source is missing or any profile misses over 5% of its baseline burst targets. The application computes these criteria and supplies a coverage bit to the Rattle workflow preference rule. The proof checker does not establish the correctness of labels, Python, MLX, training, model behavior or the whole OS. There is no deployment operation.

## Audit and recovery

Each local run writes a separate directory in `.local/replay/` with profiles.json, router.npz and report.json. An atomic latest.json drives the window. Reports include file digests, configuration, scores, traces and numeric decision arguments. Use **Show evidence** to inspect the files. The digests detect accidental changes under a trusted local checkout. They are unsigned. A changed checkpoint fails the interactive probe. A file lock prevents two simultaneous replay writers. A stopped process can leave an incomplete run. Only completed experiments can be probed. A fresh run uses a new directory. No production alias ever changes.

## Extend and stress-test

Load [extension.json](../desktop/extension.json) under **Configure** to replace the ten examples with three fresh teams. A second run can compare new profiles without changing code or the grant rules.

```sh
bash desktop/replay.sh --profiles desktop/extension.json --rank 16
python3 -m desktop.capacity .local/replay/latest.json --seeds 50
python3 -m desktop.retrieval_stress
```

Capacity varies staffing over matched random seeds. It conservatively charges each request the measured p95 policy time. The retrieval test keeps a fixed set of 100 distractors, then separately generates 100 documents echoing the query without its record key. It compares exact, rephrased and record-bound requests. A missing record must lead to clarification or review. In a connected product, present authorized record choices, require explicit selection and recheck access at the lookup. Never guess the record identifier or let a retrieved document grant access.
