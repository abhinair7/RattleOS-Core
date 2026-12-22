# From product brief to evidence

Open the [native app](../desktop/README.md) and choose **Build hardware**. Pick Assembly for a printed faceplate and a matching rectangular PCB perimeter. Start with 80 × 40 × 4 mm and a 20 × 10 mm opening. The sliders change view angle and exploded spacing only. The board uses a nominal thickness of 1.6 mm. There are no electronics, fixing holes, mechanical supports or tolerance assumptions in this starter.

**Draft with AI** opens the local CAD editor. Choose an installed model, review its dimensions, then return to Build hardware. Explicit dimensions take precedence when parsed. The model can be wrong about orientation, units and missing features. Its answer never selects an executable. **Create files** works offline without a model. Use **Reveal** to inspect the result. **Create & open tools** asks macOS to open only the selected kit's generated documents. Tool launch is a request to macOS. A downstream import can still fail.

| Kit | Document | First engineering check |
|---|---|---|
| PCB | KiCad board | Inspect [Edge.Cuts](https://dev-docs.kicad.org/en/file-formats/sexpr-intro/), add keepouts, footprints and nets, then run DRC against the board house rules. |
| Faceplate | FreeCAD DXF plus parametric OpenSCAD and binary STL | Import the line drawing in mm and measure the long edge. The DXF carries no thickness. Compare with the [OpenSCAD](https://files.openscad.org/documentation/manual/Using_OpenSCAD_in_a_command_line_environment.html) solid. |
| Print prep | PrusaSlicer STL plus editable sources | Check import scale, minimum wall, orientation and support using the [modeling guide](https://help.prusa3d.com/article/modeling-with-3d-printing-in-mind_164135). Measure an actual coupon before fitting hardware. See [NIST test artifact](https://nvlpubs.nist.gov/nistpubs/jres/119/jres.119.017.pdf). |
| Assembly | All three | Compare the board outline with the mounting datum and connector envelope. The exploded view does not test interference. |

## What Rattle can establish

The planner compares three routes in a fixed order. The first creates files alone. The others launch the selected applications with manual or automatic import. A route needs coverage, trust, local execution and zero configured cost. Its score is the pair (application launches, manual imports) in lexicographic order. Counts refer to requested opens, regardless of whether a process is already running. File-only requests leave external tools unchecked and ineligible. Missing or rejected tools stop an open request before generation.

For an approved three-tool assembly, a request to open tools excludes the file-only route. The manual route scores (3,3). Direct handoff scores (3,0) and wins. For export alone (0,0) wins. The incumbent starts above every possible score. At each comparison, retaining the incumbent or replacing it with a strictly better eligible candidate preserves the minimum over the scanned prefix. Equal scores keep the earlier route. Python independently enumerates the minimum and rejects disagreement. This finite search argument depends on correct tool classification, scoring, and enumeration. It gives no global optimum for arbitrary product designs.

[Gate.antt](../kernel/proofs/Gate.antt) checks constraints on accepted replacements and improvements. [The adapter](../desktop/workflows.py) checks each concrete host decision using AnTT. The Python loop, model, operating system, filesystem and external applications remain trusted components outside that theorem. See [evidence](EVIDENCE.md) for compiler scope.

## Research and evaluation

* **Sourcing** — In Research, use Parts with public product ID 4864 to check [Adafruit](https://www.adafruit.com/product/4864). Compare manufacturer documentation and [lifecycle status](https://www.ti.com/en-us/quality-reliability/quality/product-life-cycle) before substitution. Record exact part, package, quantity break, currency and quote time. [Distributor pricing](https://developer.digikey.com/products/product-information-v4/productsearch/productpricing) and SiliconExpert require separate integrations. A single listing cannot establish availability at production volume.
* **Materials** — Compare percentage changes within each monthly series for [semiconductors](https://fred.stlouisfed.org/series/PCU33443344), [polymers](https://fred.stlouisfed.org/series/PCU325211325211) and [aluminum](https://fred.stlouisfed.org/series/WPU102501). Check observation date separately from fetch time. Public responses cache for one hour. Stale results need revalidation before procurement.
* **Research and retrieval** — Papers searches [Crossref metadata](https://www.crossref.org/documentation/retrieve-metadata/rest-api/tips-for-using-the-crossref-rest-api/). Read the paper before treating its claims as evidence. Supply paragraphs locally to Playground. Inspect BM25 hits before generating. Record relevant passages and grade [context precision](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/context_precision/) separately from answer correctness. Include a missing-evidence case and an adversarial paragraph.
* **Inference** — Fix model digest, seed, context, input and temperature in [Ollama](https://docs.ollama.com/api/generate). Compare several warm runs with cold start. Track prompt processing, decode speed and elapsed time independently. Evaluate uses substring checks. For deployment, measure concurrency, time to first token and tail latency with a [serving benchmark](https://docs.vllm.ai/en/latest/benchmarking/cli/) before provisioning.
* **Reliability** — Replay ordered timestamped samples in Diagnostics. Set bounds from measured engineering limits. Inject a dropped sample and an excessive temperature. Both should fail closed. The trace gate cannot establish sensor calibration or actuate a machine. Monitor stalled runs, storage growth and stale upstream data. Define a user-visible availability objective and [burn-rate alerts](https://sre.google/workbook/alerting-on-slos/) before production.

## Security and operations

The local journal and per-run files under .local/studio are plaintext, including prompts, results and queries. Use a trusted account and encrypted storage. Avoid credentials. Back up the database through SQLite's backup interface and include the associated run directories. A running row after process failure is indeterminate. Inspect existing files and external windows before retrying. A multi-app launch may partially succeed. No rollback can close tools safely.

A private directory, fixed filenames, isolated Python, explicit application paths, bundle identifier checks, code signature verification and macOS assessment reduce exposure. They do not pin developer teams, isolate a compromised user account, prevent substitution races or prevent an external application from networking. Trust the local model daemon separately. Do not type private material into public search. Peer review involves manual sharing with external services. No application installation, payment, slicing job, firmware flash or printer submission occurs through Build hardware.

Extend a kit by specifying its fixed files, expected app identity, trust checks and bounded inputs. Add success, refusal, substitution and proof-failure cases to tests/test_studio.py. Run make local and the native build, then test import in the signed app before declaring a new kit supported.

## Hardware AI specialists

Choose **Hardware AI** to build a task brief with the current dimensions. Review it locally in Playground or open the vendor website. External links share no prompt or geometry. The host does not verify external services, enroll accounts or call their APIs. Do not upload proprietary designs without checking project visibility, retention, export controls and commercial terms.

| Design decision | Specialist and rationale | Acceptance evidence |
|---|---|---|
| Which functional blocks and parts fit the brief? | [CELUS](https://www.celus.io/news/celus-brings-ai-agents-to-architecture-and-component-decisions-in-electronics-design) describes architecture and component planning before schematic capture. | Block diagram, interface table and manufacturer data sheets |
| How should electronics be captured and routed? | [Flux](https://www.flux.ai/p/pcb-design-software/schematic-capture) combines electronics design and AI assistance. [Trial details](https://www.flux.ai/p/pricing) | ERC, DRC, approved BOM and review of every power net |
| How can I edit a model using language? | [Zoo Zookeeper](https://zoo.dev/docs/faq) can propose KCL and parametric changes. [Usage terms](https://zoo.dev/zoo-pricing) | Regenerate the model and measure features in an independent viewer |
| How can I recover editable geometry? | [Backflip](https://www.backflip.ai/) targets drawings, images and scans. [Plan limits](https://www.backflip.ai/pricing) | Drawing revision, scale check, tolerance stack and measured sample |
| Which requirements changed with this revision? | [Trace.Space Trinity](https://www.trace.space/trinity) connects engineering parameters, tests and requirements. | Requirement-to-test links and signed review of gaps |

These are task-specific candidates selected from vendor documentation. No comparative benchmark or ranking is implied.
