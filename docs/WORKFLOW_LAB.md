# Workflow Lab

Start with a repeatable problem. Which requests does an adapter misroute? Can a misclassified request reach a record? How much review capacity does a burst need? The Mac runs a real local classification experiment and separate queue simulations. The company desktop and live ERP remain independent.

## Run

Follow [desktop setup](../desktop/README.md) on Apple silicon. Use Python 3.12, uv, Xcode command line tools, a trusted checkout and the built host policy and AnTT checker. Provisioning downloads packages and a pinned public [SmolLM2 checkpoint](https://huggingface.co/HuggingFaceTB/SmolLM2-135M-Instruct/tree/12fd25f77366fa6b3b4b768ec3050bf629380bac). The local run has no hosted API calls. Use synthetic data only.

```sh
bash desktop/setup-replay.sh
bash desktop/build.sh
bash desktop/replay.sh --rank 16 --rate 4 --staff 10 --top 3 --noise 100 --seed 42
open -n dist/RattleOS.app --args --replay
```

Choose a profile, inspect mistakes and use **Try a request** to exercise a completed checkpoint in shadow mode. **Test locally** checks the typed request. Only an exact read in a built-in profile is eligible for a grant. **Read** is a separate operation on the displayed record key. It discards free text, reclassifies the canonical question and searches only current authorized metadata. **Revoke for run** blocks future reads for that profile under a file lock. It does not erase previous evidence. A new run has its own fixture grants. Modified profiles are evaluation-only. The local checkout and operating system account are trusted, and profile selection is not authentication. A classification of Read is also necessary. All other prompts are blocked at the tool boundary. A reviewer name records intended routing, without notifying anyone. Captured prompts stay on the Mac. Individual probes use stdin and return a decision to the window without adding the request to the report.

Under **Configure**, save the template and edit one or more entries. Load the JSON and run again. The settings apply to the next run. Use 1–32 entries in a regular UTF-8 file up to 64 KiB. All fields are mandatory. A name must be unique. Keep each text field printable and within 180 UTF-8 bytes, names within 42 characters and the service target within 1–240 minutes. The four requests must be distinct. No scripts, URLs to fetch, executable fields or runtime grants are accepted. Names, evidence, sample requests, sources and review roles are data.

| Field | Meaning |
|---|---|
| name, owner | Display name and simulated handoff role |
| source, record, evidence | Reference system label, synthetic record key and approved extract |
| query, review, incident, deny | Four prompts with expected outcomes, used only for evaluation and fixture scope |
| minutes | Target for completion including review |

## How the experiment works

1. The local Rust projection and AnTT check specific Rattle decisions for a free local route, a paid negative control, data release and request bounds. The sandbox denies network access to the replay process and its children. The trusted host supplies identity, locality, classification and the price of the fixed local operation.
2. MLX runs all 30 frozen layers. The classifier scores four next-token choices using the tied output embeddings. A rank-r residual update maps 576 standardized features through r hidden dimensions to four logits. The prior model uses 32 examples. The current model uses those plus 33 generic examples addressing the observed failure classes. Each trains for 120 steps. At rank four it has 2,320 trainable parameters. This is output-head adaptation, with no pretraining, attention-layer fine-tuning or general chatbot generation. Temperature rescales reported confidence. Positive rescaling leaves the winning class unchanged.
3. The checkpoint is reloaded and checked. The original prompts are regression tests. A separate set of 52 challenge prompts is reported under New prompts. Neither set is used directly for gradients. They are reused for comparing settings, so results are exploratory. A future release needs independent test data. Each profile exercises a positive synthetic grant, foreign owner, revocation, missing right, missing approval, and a separate decision on scoped reads. The search uses a disposable SQLite index. A second tenant, stale row and untrusted instruction are excluded by document scope. Search → selected compares two conditions for each paraphrase, fixed distractors and question echoes. The selected condition requires an explicit record key and model approval. This measures the benefit of user context, not an improvement in free-text ranking. This tests explicit identity filtering, not a general solution to prompt injection or stale data detection.
4. Each queue samples 600 Poisson arrivals. The middle 150 requests in the burst scenario have three times the configured rate. One serial worker takes sampled measured classifier, lookup and gate times. Review duration is triangular with minimum 30, mode 90 and maximum 210 seconds. First available reviewer wins. The four case types have equal probability. Scoped reads skip review only for a classified, authorized sample with exact evidence. All comparisons use matched arrivals and service draws for the same seed. Timings include host contention. They do not measure a production service.
5. The reserve simulation adds up to three reviewers when projected wait exceeds 30 seconds. It assumes available people, never provisions staff or changes access. A candidate needs both evaluation sets entirely correct, every approved lookup and selection successful, and at most 5% late requests per profile with reserves. The application computes these criteria and supplies a coverage bit to the Rattle workflow preference rule. The proof checker does not establish the correctness of labels, Python, MLX, training, model behavior or the whole OS. There is no deployment operation.

## Audit and recovery

Each local run writes a separate directory in `.local/replay/` with profiles.json, router.npz and report.json. An atomic latest.json drives the window. Reports include file digests, configuration, scores, traces and numeric decision arguments. Use **Show evidence** to inspect the files. The digests detect accidental changes under a trusted local checkout. They are unsigned. A changed checkpoint fails the interactive probe. A file lock prevents two simultaneous replay writers. A stopped process can leave an incomplete run. Only completed experiments can be probed. A fresh run uses a new directory. No production alias ever changes.

## Extend and stress-test

Load [extension.json](../desktop/extension.json) under **Configure** to restrict a run to the three extension teams. The default combines those teams with the original ten. A second run can compare new profiles without changing code or the grant rules.

```sh
bash desktop/replay.sh --profiles desktop/extension.json --rank 16
python3 -m desktop.compare_capacity .local/replay/latest.json --seeds 100
python3 -m desktop.retrieval_stress
```

Capacity varies staffing over matched random seeds. It conservatively charges each request the measured p95 policy time. The standalone legacy ten-profile retrieval test keeps a fixed set of 100 distractors, then separately generates 100 documents echoing the query without its record key. It compares exact, rephrased and record-bound requests. A missing record must lead to clarification or review. In a connected product, present authorized record choices, require explicit selection and recheck access at the lookup. Never guess the record identifier or let a retrieved document grant access.
