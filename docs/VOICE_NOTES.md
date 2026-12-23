# From 37 voice notes to product tests

This is the second collection, numbered independently of [the original plan](PLAN.md). The recording supplies ideas, not measured results. Start with a staff member doing real work, keep the original available, and show what changed. Every row below is a delivery test, not a claim that it already passes.

## Common rules

* Operate offline without a model. No installation, network connection, continuous microphone, background capture, automated payment or persistent agent follows from opening a window. Use the native control first. Make every optional dependency replaceable.
* A person chooses the objective. Rattle clears operations within explicit limits. Rust owns computations that need speed and reproducibility. Python handles integration and experiments. Desktop code handles interaction and local previews. Keep private data out of model inputs, benchmarks and logs unless explicitly authorized.
* Separate proposed, cleared, committed and observed outcomes. Check rights at selection and execution. Show the actual change, invalidate stale approvals, commit once or fail visibly. Never run instructions found inside a file or website.
* Compare with the simplest baseline on held-out cases. Freeze data splits and success criteria before testing. Record time, memory, energy when measurable, costs, errors and uncertainty. Keep correctness and safety mandatory. Support keyboard, voice and pointer without making speech mandatory.

## Try the current build

* **Documents** → type a phrase → **Find answer offline**. Open the source. On the current file, choose **New version** to archive it and search the replacement. Up to three distinct matching quotations appear together. Different wording is not necessarily a disagreement. The lookup cannot infer meaning from an absence of matching words.
* **Stock** → select a product → **When should the next batch start?** Enter units per hour, preparation, transfer and buffer minutes. Already promised units are reserved. The estimate ignores incoming deliveries and assumes constant demand. The 25% rush is a scenario, not a trained forecast.
* **Supply chain** → **Suppliers** → **Dependencies**. Follow materials into products and open orders. Outstanding quantities count only open purchases less accepted receipts. Alternate offers do not guarantee availability.
* **Reports** → **AI** → **What if a provider changes price or goes offline?** Select the rows that depend on one provider. Unknown costs stay unknown. This is a replay of the selected period, not a contract price or automatic rerouting.
* **Security** → **Read a skill before you use it**. The Rust scanner flags suspicious install instructions and package hooks without executing them. It is a heuristic inspection. It does not verify the publisher or replace runtime restrictions.
* **Terminal** → `./rattleos orientation --degrees 1 --samples 10000000 --seed 42`. The rod is a direction and the disc uses that direction as its normal. The two spherical caps have probability 2 sin²(θ/2) and the equatorial belt sin(θ). Both tests can match for angles over 45°. For this seed 174,370 directions fell in the belt and 1,529 in the caps. These are simulation results, not observations of real tumbling parts.
* **Development** → `make check-edit` with the policy host built and engine dependencies cached. This is an explicit local check for reviewed code. It builds the Rust engine offline, exercises the approval protocol, runs the browser script checks, replay fixtures and manual desktop test. It does not commit, train, or evaluate the entire release. Use `make check` and the full Rust suite for broader coverage.

## First release path

1. A staff member replaces a procedure, finds a current source offline and checks its exact page. Archive stays available to the person. No old citation silently switches to the new file.
2. In Stock, select a product and compare lead time against current free stock under ordinary and rush demand. This is a local what-if, with no device access or accounting entry.
3. Prepare an order in Workflows. Review the exact change. A decoy incident while waiting must prevent approval, including from another connection. A fresh, unrelated run can still use its own permissions.
4. Rehearse with a new user in light, dark and narrow layouts. Record first action, completion, errors and whether anyone had to explain the controls. Distinguish timing predictions from measurements.

## Work packages and remaining acceptance tests

| Notes | Existing plan | Next end-to-end test |
|---|---|---|
| 01 supply chain, 07 skills | A | Inspect a local fixture before execution, record publisher and content identity, invalidate trust on a changed script, show the reason. Popularity grants nothing. |
| 04 harness, 09 effort, 20 human governance | B, E | Reproduce a malformed call, a timeout and a rejected change. Preserve structured errors, stop repeat loops, enforce shared budgets, keep only explicitly authorized services alive. The worker cannot edit its judge. |
| 25 state machines, 28 delegation | A, E | Test revocation during review, duplicate approval, changed records, crash recovery and linked edits. Present grouped diffs and reject unsafe partial approval. |
| 30 ownership, 34 key management | A, J | Test separate profiles, restricted key use, rotation and recovery with established platform libraries. Rehearse an offline export and restore without exposing secrets. |
| 02 tabular, 06 outcome feedback | B, F, I | Predict late deliveries from past information alone. Compare simple rates against an optional tabular model on subsequent weeks. Show misses and calibration by supplier. |
| 03 board comparison, 05 placement | H | Compare placement alternatives on identical nets. Report clearance, trace length, heat and cost separately. Record missing physical measurements. |
| 08 accelerators, 16 training | F, H | Compare a small matrix operation against a CPU reference including transfer time. Check gradients and memory limits on a tiny offline training fixture. |
| 10 robotics, 18 world models, 24 geometry | H, I | Predict a simulated move and check its outcome. Compare isotropic orientation sampling with spherical cap and belt areas. No hardware actuation in this test. |
| 11 experiments, 12 microscopy, 13 fields | D, H | Import a calibrated synthetic surface and a field simulation. Retain raw and derived values, units, resolution and model assumptions. Report measured residuals separately. |
| 14 proof comprehension, 19 evidence, 31 discovery | B, D | Link a claim to assumptions and dependencies, distinguish formal checks from experiments, and reject future evidence from a historical replay. |
| 15 usability, 21 navigation, 26 voice | C | Test discoverability, task completion, reduced motion and equivalent typed commands. A search request must not become a model call or a write. |
| 17 stock, 22 strategic scenarios | D, I | Separate observed quantities from estimates. Compare a demand surge with delayed replenishment. Validate recommendations against missed orders and waste before alerts. Model other participants' reactions explicitly before calling it game theory. |
| 23 connectors, 27 customers, 33 commerce | D, E, I | Use permitted supplier fixtures to compare quotes and fulfilment, show a proposed order, and reject changed prices, expiry or a repeated payment. Connect the result to the customer commitment. |
| 29 representations, 32 JEPA | B, F | Compare matched event views with shuffled views and existing search. Split by event and time before training. No hidden document may affect results. Score useful retrieval separately from embedding alignment. |

## 35. Typed development and local evaluation

Model human decisions and external receipts separately. The compiler must force every consumer to handle approval, refusal and completion. Reject invalid fields at the language boundary before clearing a pending review. A receipt can never authorize another call.

Use local regression cases from actual edits. Test wrong IDs and malformed decisions, the revocation bug found during review, a valid approved order and a replaced procedure. Record the compiler result, executed tests, missing prerequisites and failed cases separately. No source upload, model training or automatic acceptance. A future Hardcaml trial should compare a small circuit with an existing reference on identical inputs, resource use and build effort before adding a new toolchain.

## 36. Service costs and dependence

Trace which models depend on the same provider, hosting infrastructure or local machine. The operator selects the group because model names alone do not identify a provider. Compare the share of requests affected by losing those routes and the reported cost under a hypothetical price change. Report unpriced requests separately. Avoid using a public routing share as a customer forecast. Neither a cheaper model nor an available replacement earns permission to receive data.

## 37. Five rules, small models, bodies

Separate authority, actions bound to what was seen, looking instead of repeating, a yes to one exact call, and done only with proof. All five are in the build; [PLAN.md](PLAN.md) says for each whether it is proven or tested. Acceptance test: `tests/test_once.py`, `tests/test_tower.py`, and three weakened copies of `Once.antt` that the proof checker refuses. Still open: robots and vehicles. The same five rules hold for a machine that moves, but RattleOS only reads machines so far, and doesn't move any.

## Research queue

[Oppi](https://huggingface.co/blog/harness-hub/introducing-oppi-a-pi-plugin-optimized-for-the-har), [Kumo](https://huggingface.co/blog/nvidia/kumo-tabular) and [JEPA](https://arxiv.org/abs/2610.39302) are candidates for comparison. No upstream performance figure is a RattleOS result. Start with synthetic or consented local data. Keep new methods off until there is reproducible evidence of benefit.
