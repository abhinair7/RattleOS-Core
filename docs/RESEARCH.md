# RattleOS evaluation laboratory

The question is whether an AI workspace can reduce the work of identifying, configuring and supervising useful business workflows, without weakening authorization. A product demonstration is not an empirical finding.

## Run the experiments

From the source directory:

```sh
python3 examples/pilot/run.py
python3 examples/pilot/run.py --json
python3 examples/pilot/governance.py
python3 examples/pilot/budget.py
python3 -m unittest tests.test_pilot
```

The knowledge evaluation uses an in-memory SQLite database, RattleOS's actual search and conservative answer extraction, and a BM25 comparator. It scores top-three exact source retrieval (the correct document and quotation), a single supported extractive answer, and abstention on cases without a source. Multiple matching passages are flagged for review. The scorer does not pass expected quotations to search. Measurements use a monotonic clock, not simulated token rates. The small synthetic fixture is public, authored for this demonstration, and **not** independent held-out evidence or a model evaluation.

On 28 December 2026, the three-domain sample returned 9/9 relevant source hits for both retrieval methods, 9/9 single supported extractive answers, 3/3 no-evidence abstentions, and no review cases. This shows no retrieval advantage over BM25 in the easy fixture. More challenging evaluation of the existing search engine is in [SEARCH.md](SEARCH.md).

The paired governance control sends identical requests to the unrestricted sample shop and to the shop behind the real gate. The predeclared policy allows $130 from $120 but not the three unauthorized changes (price $1, price $142, deletion). Both paths allowed the legitimate change; the unrestricted path received all three unauthorized changes and failed the final price lookup after deletion. The gated path allowed none of the three and read back $130. No LLM or adaptive attacker is involved. This experiment is not a result against a security benchmark or another governance architecture.

A second paired experiment uses a separate disposable payment server and an explicitly modeled per-call $500 limit as a baseline. The policy under test is a $500 rolling-day cumulative allowance. Requests are $200, $200, $150, $100, $1 and $600; both the gate and the payment process restart after the first $400. On 28 December 2026 the per-call comparator forwarded two unauthorized requests and read back $651. RattleOS forwarded none of those requests, preserved all three legitimate writes, had no false denies, and independently read back $500. This proves only the tested sequence on the current local projection and gate; it is not a comparison with the stateful mechanisms in Provenact or a fresh native Linux proof.

## In the desktop

Home → customer-service opportunity → **Test knowledge readiness before deployment**.

Choose current source documents already authorized for the Agents app. Type a customer question to see exact source passages without a model, or add up to 30 independently labeled questions. Use an exact expected supporting quotation and selected document for an answerable case; leave both empty for a case expected to lack evidence. Include conflicting policies and paraphrases. The evaluator rechecks permission and revision status server-side, does not send data to a provider, and never modifies company records. Test labels are not stored by the evaluator. Results appear in the local session.

The inference comparison also opens the existing Best setup model evaluation and AI cost and speed measurement windows. Choosing a model and any remote consent remains explicit; no test is started by opening them.

This is a conservative first-response aid, not a live call integration. A quotation cannot prove that a policy applies to a particular customer. Missing matches require escalation or another search; multiple matches require review. Never infer authorization for a refund or customer contact from the results.

## Publication-grade evaluation plan

1. Freeze task sets, constraints, expected outcomes and scoring before evaluation. Separate development and sealed test sets; use public/synthetic or explicitly consented anonymized business records. Recruit independent labelers, adjudicate discrepancies and report agreement.
2. Evaluate at least customer service, purchasing and finance on the same workflows with manual search, prompting-only agents, the local retrieval-only route and governed agents. In the security experiment compare equivalent policies with CaMeL, Progent, AgentSpec or other applicable systems; describe any incompatibility rather than assigning failures. Use AgentDojo and the tool-agent-user benchmark where applicable. Compare both policy violations and task success, with repeated model trials.
3. Test cumulative constraints, stale approvals and effects, concurrent requests, ambiguous policies, prompt injection, revoked scope and uncertain write outcomes. Check actual external state, audit logs, permission errors, false denies, replays, and readback rather than relying on agent claims. Publish the exact threat model and kernel proof boundary.
4. Compare real local and consented cloud models across the same tasks: correctness, evidence agreement, abstention, first usable suggestion and complete latency, p50/p95, observed tokens, actual fees, throughput and failure/retry rates. The current editable scenario calculator estimates token generation and fees only; it isn't this experiment.
5. Study real users under appropriate consent and institutional review where required. Preregister outcomes such as time to identify a valuable workflow, task completion, cognitive workload, number of interventions, correction rates and continued use. Simulations and test scripts are not human-study data.
6. Publish raw non-sensitive case labels, runner scripts, versioned configurations, exact tool/model versions and reproducibility instructions. Verify Linux proofs and independent builds on the exact source revision. Report failed and inconclusive cases.

Related work: [AIOS, COLM 2025](https://proceedings.colm.cc/paper_files/paper/2025/hash/fb575ab4d882a4c734641155a5f30911-Abstract-Conference.html), [CaMeL](https://arxiv.org/abs/2503.18813), [Progent](https://arxiv.org/abs/2504.11703), [AgentSpec](https://conf.researchr.org/details/icse-2026/icse-2026-research-track/29/AgentSpec-Customizable-Runtime-Enforcement-for-Safe-and-Reliable-LLM-Agents), [Provenact](https://arxiv.org/abs/2608.02764), [AgentDojo](https://papers.neurips.cc/paper_files/paper/2024/hash/97091a5177d8dc64b1da8bf3e1f6fb54-Abstract-Datasets_and_Benchmarks_Track.html), [τ-bench](https://proceedings.iclr.cc/paper_files/paper/2025/hash/1b126cc38b8638e07bef37e7b2bb72bf-Abstract-Conference.html), [Generative AI at Work](https://academic.oup.com/qje/article/140/2/889/7990658).

Neither a novelty claim nor publication acceptance follows from these demonstrations.

## Human–AI workflow design

The outcome-first workspace treats the user's goal as the starting point rather than exposing infrastructure first. The composer stays above a flat list of concrete outcomes, with contextual recommendations, saved preferences, costs and security details available when relevant. It uses RattleOS's existing neutral control-cabinet palette and system type scale; the design is original, not a copy of a vendor's interface. It applies principles from [Guidelines for Human-AI Interaction (CHI 2019)](https://www.microsoft.com/en-us/research/publication/guidelines-for-human-ai-interaction/) and [Dango (CHI 2025)](https://hcirxiv.org/2025.chi.1041/): clarify ambiguous intent, explain uncertainty and support correction and review. The general Builder and industry opportunity ranking go beyond the example goals. This is a design hypothesis, not evidence of user adoption or reduced cognitive effort.

Implemented paths include a real ticket table and validated overdue-ticket workflow via the existing Builder, an explicitly configured read-only MCP snapshot generator that runs local protocol checks, and monthly email-export reporting by exact normalized sender and recorded calendar month. Explicit addresses and month phrases in the spoken or typed goal preselect filters for review rather than requiring the user to enter them again. A user may explicitly remember addresses only, in a private local profile; email bodies and reports are not saved by the evaluator. Optional executive synthesis uses an explicit local model, selected records only, no external tools or remote fallback. The resulting text is a draft whose citations need human verification. Direct mailbox acquisition, scheduled runs, arbitrary MCP connectors and live telephony are not implemented by these paths.

For voice, the existing on-device SpeechTranscriber receives task-specific acoustic vocabulary; intent dispatch uses the same safe text router and preserves the separate approval step. Typed and noisy-transcript regression fixtures are not a measurement of actual audio recognition. Evaluate audio with consented speakers, accents, background noise, safety-critical numbers, negative commands and ambiguity; do not substitute transcript tests for word-error or end-to-end voice measurements. The user can always type instead.
