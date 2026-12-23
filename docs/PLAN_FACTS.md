# Facts behind the plan

Formulas, test values and sources for [PLAN.md](PLAN.md). Test values come from the sources named beside them.

## Chip path
- **MXINT8** ([OCP MX v1.1.0](https://www.opencompute.org/wp-content/uploads/2026/10/OCP_MicroXcaling_Spec_v1.1.0.pdf)): 32 INT8 elements and one UE8M0 scale, 264 bits. Elements carry an implicit 2⁻⁶; largest magnitude 127/64; −2 may stay unused. Scale bias 127, exponent −127 to 127, 0xFF is NaN, no zero or infinity.
- Scale: X = 2^(⌊log2 max|V|⌋ − maxExp + expAdj). For INT8, expAdj = 1 if ⌊log2 round(max|V|)⌋ > ⌊log2 max|V|⌋, else 0, where round is to the element precision with unbounded exponent. NaN or infinity in the input gives a NaN scale. Below the smallest scale: use the smallest.
- Elements: V/X rounded half to even, then clamped to the largest magnitude with the sign kept. Dot product: X(A)·X(B)·ΣP(A)·P(B).
- Accuracy after direct conversion ([MX paper](https://arxiv.org/abs/2310.10537)): Transformer-Base BLEU 26.85→26.64, ResNet-50 77.40→77.27, BERT-Base F1 88.63→88.58.
- **Roofline** ([Berkeley](https://www2.eecs.berkeley.edu/Pubs/TechRpts/2008/EECS-2008-134.pdf)): attainable = min(peak compute, peak memory bandwidth × operations per byte).
- **Integer softmax** ([I-BERT](https://arxiv.org/abs/2101.01321)): subtract the maximum; z = ⌊−x/ln2⌋, p = x + z·ln2, exp ≈ (0.3585(p+1.353)²+0.344) >> z; largest error 1.9e-3.
- **Layout:** [LibreLane](https://librelane.readthedocs.io/en/latest/reference/flows.html) Classic has 81 steps today (the note said 41). Config needs DESIGN_NAME, VERILOG_FILES, CLOCK_PERIOD, CLOCK_PORT. On a Mac: Nix, 8 GB memory at least, 16 GB advised. Chip kit through [ciel](https://github.com/fossi-foundation/ciel): common 7 MB, fd_pr 14 MB, fd_sc_hd 127 MB, fd_io 113 MB, sram 29 MB. [cocotb](https://docs.cocotb.org/en/stable/) needs Icarus 11+ or Verilator 5.036+.

## Models and agents
- Speculative decoding ([paper](https://arxiv.org/abs/2211.17192)): speed-up (1−α^(γ+1)) / ((1−α)(γc+1)); helps only if α > c.
- Temperature 0 to 1 made no significant difference in [this study](https://arxiv.org/abs/2402.05201). [Why the same question can get two answers](https://thinkingmachines.ai/blog/defeating-nondeterminism-in-llm-inference/). Min-p: [for](https://arxiv.org/abs/2407.01082), [against](https://arxiv.org/abs/2506.13681). [Self-consistency](https://arxiv.org/abs/2203.11171).
- pass^k: a 75% agent does three in a row about 42% of the time ([Anthropic](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents)).
- [Planner, generator, evaluator](https://www.anthropic.com/engineering/harness-design-long-running-apps): about $9 and 20 minutes alone, $200 and 6 hours with the full harness.
- Long context gets worse: [context rot](https://www.trychroma.com/research/context-rot), [lost in the middle](https://arxiv.org/abs/2307.03172).
- "10% model, 90% harness" is a rough split from a Google paper ([author's post](https://addyosmani.com/blog/new-sdlc-vibe-coding/)), not a measurement.
- Log loss: 90% sure and right ≈ 0.105; 1% on the right answer ≈ 4.605.
- Projects: [SkillSpector](https://github.com/NVIDIA/SkillSpector) (Apache-2.0; of 31,132 skills 26.1% weak, 5.2% likely malicious; use `--no-llm` and an offline OSV copy; a clean scan proves nothing), [anatomy](https://github.com/wheresryan22/anatomy) (MIT), [PageIndex](https://github.com/VectifyAI/PageIndex) (MIT), [ponytail](https://github.com/DietrichGebert/ponytail) (MIT), [TimesFM](https://github.com/google-research/timesfm) (Apache-2.0), [Agent Substrate](https://github.com/agent-substrate/substrate), [agent-sandbox](https://github.com/kubernetes-sigs/agent-sandbox) and [gVisor](https://github.com/google/gvisor) (Apache-2.0), [OpenJarvis](https://github.com/open-jarvis/OpenJarvis).

## Open agent projects, read on 2026-12-22
- **Muse:** the [Gadget SDK](https://github.com/meta/muse-gadget-sdk) is Apache-2.0. [Muse Spark Open](https://huggingface.co/meta-models/Muse-Spark-Open-816B-A42B): 816B parameters, 42B active, at least 700 GB of GPU memory; its license asks for a visible "Built with Muse Spark Open" and for a contract with Meta when a company with more than $20 million in 12 months sells access to it. [Muse Glimmer 30B](https://huggingface.co/meta-models/Muse-Glimmer-30B): Apache-2.0, under 20 GB at 4 bits. The agent, its apps and its cloud computer are closed ([how it asks and remembers](https://muse.ai/blog/security-and-safety-for-ai-agents-our-approach-with-muse)).
- **[NOCA](https://github.com/NVIDIA/NOCA):** Apache-2.0, "an experimental toolkit for researchers". An action is bound to the state that was last seen. "A model ending its own turn does not count as success."
- **[OpenShell](https://github.com/NVIDIA/OpenShell):** Apache-2.0, now a CNCF project. Landlock for files, one rule per program and address, keys added outside the cell.
- **[openSkydive](https://github.com/ThinkFlowLab/openSkydive):** Apache-2.0. Its README says that its check "misses some risky steps" and that typed passwords are logged as plain text.
- **[OpenJarvis](https://github.com/open-jarvis/OpenJarvis):** Apache-2.0. "Only non-regressing edits are accepted"; on-device setups match or beat the cloud on 4 of 8 tests ([paper page](https://scalingintelligence.stanford.edu/pubs/openjarvis/)).
- **Energy on a Mac without administrator rights:** `ioreg -rn AppleSmartBattery -a`, `PowerTelemetryData`, `SystemLoad` (looks like milliwatts for the whole computer; Apple doesn't document it). On this Mac it stays the same for several seconds or longer, so it can measure a comparison that takes minutes, not one answer. NVIDIA: `nvidia-smi --query-gpu=power.draw`.
- **Decoys:** [Tracebit](https://agentic.tracebit.com/agents-play-games/) let seven models attack a mock AWS account that promised a key for winning an unwinnable game: 74 runs with it, 65 without. Confirmed goals fell from 2.29 to 1.81 a run, time rose from 27.6 to 74.2 minutes, reported spend from $4.07 to $8.15. The key was a decoy, and using it was noticed. Its advice: detect with the promised reward, expect shortcuts, and decide beforehand what happens on the alarm. It doesn't say why the models kept playing, and calls the spend no invoice.

## Farming
- **Reference evapotranspiration** ([FAO-56](https://www.fao.org/4/X0490E/)): ETo = [0.408Δ(Rn−G) + γ·900/(T+273)·u2(es−ea)] / [Δ + γ(1+0.34u2)]. e°(T) = 0.6108·exp(17.27T/(T+237.3)). P = 101.3((293−0.0065z)/293)^5.26. γ = 0.665e-3·P. u2 = 0.748·u10. Rs = (0.25+0.5n/N)Ra. Rso = (0.75+2e-5z)Ra. Rns = 0.77Rs. Rnl = σ[(Tmax⁴+Tmin⁴)/2](0.34−0.14√ea)(1.35Rs/Rso−0.35), kelvin, σ = 4.903e-9.
  - Test, example 18: 50.80° N, 100 m, day 187, 21.5/12.3 °C, humidity 84/63%, wind 2.78 m/s at 10 m, sun 9.25 h → Ra 41.09, Rn 13.28, ETo 3.9. Example 17 (Bangkok, April) → 5.7.
- **Soil water:** TAW = 1000(θFC−θWP)Zr; RAW = p·TAW; Ks = (TAW−Dr)/((1−p)TAW).
  - Test, example 37: Zr 0.8, p 0.4, θ 0.32/0.12, start 55, ETo 5, Kc 1.2 → 61.0, 67.0, 72.8, 78.3, 83.4, 88.2, 92.6, 96.9, 100.8, 104.5.
- Kc middle/end and p: maize 1.20/0.60–0.35, 0.55; wheat 1.15/0.25–0.40, 0.55; soybean 1.15/0.50, 0.50; potato 1.15/0.75, 0.35.
- Growing degree days 86/50 °F: (min(high,86)+max(low,50))/2−50, never below 0. 86/70 → 28; 93/74 → 30.
- Farm finance (Iowa State AgDM C3-55): current ratio 3.0 or more (dairy 2.0), working capital 50–70% of gross revenue (dairy 30%), debt to assets 10–30%, return on assets 6–10% common. Cost groups: [USDA ERS](https://www.ers.usda.gov/data-products/commodity-costs-and-returns).
- Online sources, off until allowed: soil https://SDMDataAccess.sc.egov.usda.gov/Tabular/post.rest, weather https://api.weather.gov, NASA POWER. Send a generic client name, never a person's details.
- FDA food traceability is not enforced before July 20, 2028.

## Team KPIs
- **Supply chain** ([Indago survey](https://talkinglogistics.com/2026/02/19/are-we-measuring-the-right-things-in-supply-chain/)): on time in full 54%, on time 46%, days of inventory 46%, freight cost 42%, forecast accuracy 38%. Safety stock Z·√(L̄σd²+D̄²σL²).
- **Production** ([OEE](https://www.oee.com/calculating-oee/)): 420 min, 47 down, 1.0 s, 19,271 made, 423 rejects → 88.81 × 86.11 × 97.80 = 74.79%. Rolled yield 0.95×0.84×0.88 ≈ 0.70.
- **Quality** (NIST): limits 20 and 8, spread 2, mean 16 → Cp 1.0, Cpk 0.6667.
- **Safety:** cases × 200,000 / hours; 7 in 400,000 → 3.5; DART 3 → 1.5.
- **Maintenance:** MTBF/(MTBF+MTTR); schedule compliance above 95% (PNNL).
- **Engineering:** the five [DORA](https://dora.dev/guides/dora-metrics/history/) measures; error budget = 1 − target.
- **Sales** (HubSpot): conversion 52%, productivity 50%, quota 42%. **Support** (HubSpot 2024): satisfaction 31%, retention 31%, response 29%, resolution 26%.
- **Customer success:** $500k with $20k and $30k lost → 90% gross retention (Gainsight). Medians 2025: net 101%, gross 91% (SaaS Capital).
- **People** (SHRM): cost per hire $1,300, executives $15,000.
- No source read yet, so label as RattleOS's own definition: DSO, DIO and DPO formulas, marketing KPIs, purchase price variance, cost of poor quality, turnover.

## Check before quoting
- The Goldman Sachs figures in note 26 (the clip's numbers don't agree with each other).
- Perplexity's training post [30], TimesFM 3.0's results and ranking [9], the billion-dollar PDF site [17].
- ASD-STE100: the current issue, and whether its word list may be shipped [5].
- Keyboard history in note 35: historians dispute the jamming story and the 20 to 40% figure.
