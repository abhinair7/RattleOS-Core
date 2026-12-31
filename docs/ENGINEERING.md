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

Choose **Build indicator · $0** for the offline 5 V reference design. Choose **Hardware AI** to measure a custom plate through Zoo or test the [Flux](https://docs.flux.ai/flux/account/flux-mcp-server) and [CELUS](https://www.celus.io/knowledge/claude-connector) MCP endpoints. Those two tests send only an anonymous initialization request when clicked. They cannot read a project or create one. Backflip and Trace.Space remain disabled. **Review design locally** stages a prompt in Playground. Inference requires a separate user action and a trusted local model.

### Reproduce on Apple Silicon

Use Python 3.12 installed under /opt/homebrew, uv, the Mac developer tools and a trusted checkout. Build the host and checker as described in the desktop guide. The offline sandbox relies on the macOS dyld profile. If the profile or a dependency is absent the operation stops.

```sh
uv venv --python /opt/homebrew/bin/python3.12 .tools/hardware
uv pip install --python .tools/hardware/bin/python --only-binary :all: -r desktop/hardware-requirements.txt
bash desktop/build.sh
echo '{"task":"Indicator"}' | /usr/bin/python3 -I desktop/studio.py
```

The result includes an id for `open -n dist/RattleOS.app --args --indicator-run ID`. The product is a fixed reference circuit. Its KiCad board and BOM are authored in desktop/indicator. KiUtils checks the three expected two-pad nets against copper endpoints. Rattle OS creates two closed STL meshes and corresponding KCL from rectangular blocks. A separate process checks connectedness, winding, volume and bounds. The [official Zoo MCP server](https://zoo.dev/docs/developer-tools/mcp) measures both STL files and formats both KCL files. It receives no API key. A network-denied macOS process profile confines the verifier and Zoo to disposable working folders for writes. Formatting does not execute the KCL model.

The local host projection evaluates release_data, prefer_workflow and sys_mcp_call with concrete decisions checked by AnTT. A private remote disclosure and a positive-cost candidate are tested as negative controls. No design action accepts a URL, arbitrary tool name, model output or caller-supplied price. The $0 figure covers hosted service charges for this fixed recipe. It excludes electricity, materials, production and external accounts. The app, installed dependencies and classifications are trusted inputs. The receipt is an unsigned per-run record. No design-rule check, manufacturing order or physical print is performed. The following table describes potential vendor capabilities, separate from the enabled actions above.

| Design decision | Specialist and rationale | Acceptance evidence |
|---|---|---|
| Which functional blocks and parts fit the brief? | [CELUS](https://www.celus.io/news/celus-brings-ai-agents-to-architecture-and-component-decisions-in-electronics-design) describes architecture and component planning before schematic capture. | Block diagram, interface table and manufacturer data sheets |
| How should electronics be captured and routed? | [Flux](https://www.flux.ai/p/pcb-design-software/schematic-capture) combines electronics design and AI assistance. [Trial details](https://www.flux.ai/p/pricing) | ERC, DRC, approved BOM and review of every power net |
| How can I edit a model using language? | [Zoo Zookeeper](https://zoo.dev/docs/faq) can propose KCL and parametric changes. [Usage terms](https://zoo.dev/zoo-pricing) | Regenerate the model and measure features in an independent viewer |
| How can I recover editable geometry? | [Backflip](https://www.backflip.ai/) targets drawings, images and scans. [Plan limits](https://www.backflip.ai/pricing) | Drawing revision, scale check, tolerance stack and measured sample |
| Which requirements changed with this revision? | [Trace.Space Trinity](https://www.trace.space/trinity) connects engineering parameters, tests and requirements. | Requirement-to-test links and signed review of gaps |

These are task-specific candidates selected from vendor documentation. No comparative benchmark or ranking is implied.

## Generate a custom wired panel

**Build hardware → Generate & check** uses a separate recipe from the reference indicator. For example, enter “Make a 56 mm wide 5 V environmental panel with a green power LED, an analog ambient light sensor and an analog temperature sensor. Use a 2 mm case wall.” Progress comes from the running process. **Operations → Inspect** reopens the result. **Inspect in 3D** loads the generated base. Open the lid separately with **Open binary STL**. Use the mouse to orbit, zoom or switch to wireframe.

This recipe supports one to four independent externally wired channels. Choose red, amber or green LEDs, LDRs and NTC dividers. Supply is 3.3 V or 5 V DC. Width is 40–90 mm and wall thickness is 2 or 3 mm. Check design.json against the brief before relying on the proposed dimensions. The generator never executes model code. The geometry and electrical routing are deterministic functions of validated design choices. A model can still misunderstand an unsupported request.

Install the hardware environment above. This recipe also expects the Ollama Mac app under /Applications and a local qwen2.5:7b checkpoint matching the manifest and digest in desktop/idea.py. The isolated Ollama instance uses a temporary home, local model storage and a loopback-only network profile. No remote fallback exists. Use the signed [KiCad 10.0.9 universal Mac release](https://github.com/KiCad/kicad-source-mirror/releases/tag/10.0.9). Verify the DMG against SHA-256 `1d4ee0a26649559b257616255f1efbfbf4094ebd3fe493bb72cf7a5a6a8ec742` and macOS signature checks. Copy KiCad.app to .tools/KiCad.app. The CLI hash must match the pinned binary. This workflow uses local project footprints, fresh KiCad settings, no network and an isolated working directory.

```sh
printf '%s\n' '{"task":"Idea","idea":"A 42 mm wide 3.3 V panel with a red LED and an amber LED, 3 mm walls"}' | /usr/bin/python3 -I desktop/studio.py --live
python3 -m unittest desktop.test_idea_native
```

The ZIP includes the board, local footprints, BOM, two STL solids, two editable KCL sources, layout, design, assembly notes, KiCad JSON and a verification receipt with per-file hashes. The [KiCad CLI](https://docs.kicad.org/10.0/ca/cli/cli.html) runs PCB DRC with all severities and all track errors. The workflow rejects open connections, DRC errors, warnings at release and nominal fit failures. Inspect ignored checks in drc.json. No schematic parity check is claimed. Fit reads back board geometry and the generated orthogonal solids, checks pocket, supports, nominal component envelopes, wire and solder clearances and access windows. Zoo measures and formats offline. This is an engineering draft. Actual parts, tolerances, lid retention, electrical behavior, print orientation and manufacturing suitability need independent review.

### Cross-platform geometry

The Rust mesh worker takes a bounded little-endian binary STL on stdin. It checks count, length, finite coordinates, extent limits and degenerate faces, recomputes normals and returns fixed-size triangle records. The Mac viewer launches it in a network and write denied subprocess. It accepts up to 100,000 triangles. This viewer cannot certify a manifold or printable part. The hardware generator's fit check is separate. The CPU thumbnails and legacy parametric plate viewer are also separate.

For a portability check, supply a trusted x86-64 Linux kernel with serial console and initramfs support, QEMU, Rust and its x86_64-unknown-linux-musl target. The test builds an offline disposable guest containing only the test binary and the chosen sample. It compares triangle counts and rolling checksums with the host, exercises malformed input, then decodes the valid mesh again. It does not run a Linux graphical desktop.

```sh
python3 desktop/test_mesh_linux.py "$LINUX_KERNEL" "$PRODUCT/base.stl" "$PRODUCT/lid.stl"
```
