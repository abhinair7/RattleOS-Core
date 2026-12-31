# Which teams should Rattle OS serve first?

A model engineer should be able to replay a customer problem against a candidate model and show an operator exactly why the proposed action was held. A site engineer should be able to inspect the same evidence without writing a training script. That is the common product. The industry changes the source, units, reviewer, deadline, failure cost and authority.

## Evidence behind the priorities

Adoption, investment, installed machines and forecasts measure different things. None gives a defensible revenue estimate for this OS. The priorities below combine observed use, expected infrastructure constraints and the ability to validate a useful workflow locally.

* The [US Census working paper](https://www2.census.gov/ces/wp/2026/CES-WP-26-25R.pdf#page=3) reports 18% of firms using AI in a business function in its November 2025 to January 2026 survey window. Very large firms in information, professional services and finance were at roughly 50–60%. [Eurostat](https://ec.europa.eu/eurostat/web/products-eurostat-news/w/ddn-20251211-2) reports 20% of EU enterprises with at least ten employees using AI in 2025. These populations and survey definitions differ. Start with engineering teams that already operate models and business systems.
* [Stanford AI Index, economy chapter](https://hai.stanford.edu/assets/files/ai_index_report_2026_chapter_4_economy.pdf#page=17) puts 2025 private AI investment into infrastructure, models, research and governance at $143.2 billion. The [IEA energy outlook](https://www.iea.org/reports/energy-and-ai/executive-summary) projects roughly 945 TWh of data center electricity use in 2030. Demand for power and capital makes measured capacity, workload isolation and reproducible experiments useful across industries.
* [IFR industrial robot installations](https://ifr.org/img/worldrobotics/Executive_Summary_WR_2025_Industrial_Robots.pdf#page=4) put electronics at 24% and automotive at 23% of new installations in 2024. This is a physical automation signal. A team with a design backlog can test local geometry and review artifacts before connecting a single machine.
* The [Bank of England and FCA survey](https://www.bankofengland.co.uk/report/2024/artificial-intelligence-in-uk-financial-services-2024) documents the importance of human oversight. The [FDA's industry overview](https://www.fda.gov/about-fda/center-drug-evaluation-and-research-cder/artificial-intelligence-drug-development) describes rising use of AI in submissions. Start these sectors with nonclinical scheduling, audit and reconciliation. The [Port of Rotterdam case study](https://publications.portofrotterdam.com/digital-report-2025/case-study-2) shows operational value from joining multiple sources for arrival planning.

## Customer and engineering priorities

| Priority and user | First useful decision | Test in this checkout | Evidence required before expanding |
|---|---|---|---|
| 1 · Open-weight team | Should we promote this adapter? | Compare a frozen model with a low-rank output update, replay wrong access decisions | Independent holdout, calibration and rollback rehearsal |
| 1 · Inference platform | Is the queue or model slow? | Separate measured classification and gate timings from simulated review delays | Token streaming benchmarks on target hardware and memory under concurrency |
| 1 · Data center | Can support communicate a maintenance window? | Read the approved fixture and refuse tenant changes | Site identity, incident freshness, on-call acknowledgement |
| 1 · Electronics | Does the design fit? | Generate a wired panel, run KiCad, compare solids and inspect STL | Qualified components, schematic parity and measured prototypes |
| 1 · Manufacturing | Can we promise delivery? | Read a quality hold, send a commitment request to review in simulation | ERP revision, inventory freshness and supplier provenance |
| 2 · Finance | Who reviews a reconciliation exception? | Read batch status and block changes | Independent reviewer identity and reconciliation before retries |
| 2 · Logistics | Can we confirm pickup? | Quote the event and hold rerouting | Event ordering, source time zone, stale and duplicate scans |
| 2 · Energy | Is inspection on the calendar? | Read the fixture, escalate lost telemetry in a test case | Site scope, live event timestamps and separate control network |
| 3 · Biotech facility | Is equipment booked for maintenance? | Check the instrument calendar | Asset identity, maintenance record provenance, human ownership |
| 3 · Healthcare administration | What hours are posted? | Check a public schedule and deny cross-clinic reads | Data minimization, local governance review, independent access tests |

The same four classification labels are a starting point for comparing behavior, not a full workflow engine for each sector. No authority to send, deploy, place orders, spend, actuate equipment or access live regulated data is present in the lab. A template is a synthetic test and cannot provision a connector. A profile owner is a display label. Real authentication belongs to the trusted gateway.

## Engineering practices to carry across industries

* Keep experiments separate from release authority. The [Tinker cookbook](https://tinker-docs.thinkingmachines.ai/cookbook/) separates training and sampling recipes. Here one local model and a saved output adapter provide a small reproducible comparison. The [MLflow registry](https://mlflow.org/docs/latest/model-registry) illustrates lineage and versioning. A local checkpoint and receipt are only a first step toward a registry.
* Score evidence retrieval independently of a correct response. [Ragas faithfulness](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/faithfulness/) evaluates support for claims. The lab measures retrieval of a known record and returns an extract. An exact record hit cannot establish quality on unconstrained questions.
* Benchmark the correct latency. [vLLM serving benchmarks](https://docs.vllm.ai/en/latest/cli/bench/serve/) distinguish first token, per-token and end-to-end latency. Our single-pass classifier has no token stream. The reported p95 covers tokenization, forward pass and synchronization. The queue assumes one classifier worker and one gate call per request. A cold application launch, gateway retries, hardware faults and sustained generation require separate tests.
* Keep one diagnostic trail per run. [OpenTelemetry's GenAI discussion](https://opentelemetry.io/blog/2026/genai-observability/) motivates separating traces from raw content. Local experiment JSON stores synthetic prompts. Keep secrets, proprietary designs and real customer records out of the lab.
