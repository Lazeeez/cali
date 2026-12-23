# Cali: 2027-Ready Literature Review, Kill-Test Decision & Product Blueprint

> **Historical plan, December 2026.** Written before Cali was built and kept as a record. Some of what it proposes was not built or did not work out. For what Cali does and what was measured, see the [usage guide](usage.md) and [study results](results.md).

**Prepared:** December 16–17, 2026  
**Product & Studio Domain:** `https://lazeeez.github.io/cali/`  
**Scope:** Independent literature audit, 2027 frontier failure-mode analysis, empirical pre-build kill-test decision record, hybrid technical architecture, and execution roadmap  
**Target:** Top-tier systems/SE publication (ICSE / FSE / MLSys / ICLR) + high-adoption developer product (`cali` CLI + `lazeeez.github.io/cali`)

---

## 0. Empirical Pre-Build Kill-Test Decision Record (Dec 17, 2026)

Before committing to Phase 1, we executed Section 8's pre-build kill-test live on OpenAI's `/v1/responses` API (`strict: true`, 5 sealed real-world MCP contracts, \$1.80 total API spend) comparing deterministic coverage-guided templates against a strong `One-Shot-LLM-Generator` under identical token budgets and the exact same Stage-2 sample-split McNemar + BH FDR ≤ 0.05 confirmer:

| Live OpenAI Pair | Confirmed Bugs (Templates vs. One-Shot) | Concrete Confirmed Findings | Decision Impact |
|---|---|---|---|
| `gpt-6.2-sol` → `gpt-6-luna` (v1/v2) | 1 vs. 1 (tie) | Both runs confirmed 4.3×–7.5× hidden thinking-token explosions (`31→134` `p=0.0078`, `31→233` `p=0.0039`, `25→121` `p=0.0156`); 0 functional errors on clean 3-seed prose. | Proves `COST_LATENCY_SLA_BREACH` (hidden reasoning-token blowups) is a real 2027 down-routing failure mode; simple wrappers over static seeds do not break GPT-6 functionally. |
| `gpt-4.1` → `gpt-6-luna` (Jan 14 EOL) | 1 vs. 1 (tie) | **One-Shot** caught a **10/10 (`p=0.00098`) `TOOL_OMISSION_FLIP`** via a novel synthesized `Makefile` scenario; **Cali** exclusively caught a **10/10 (`p=0.00098`) `COST_LATENCY_SLA_BREACH`** (`27→114` tokens) via `tool_return::conflicting_metadata`. | **Locked Pivot (Hybrid Architecture):** Combine cheap-LLM (`gpt-6-luna`, 20× cheaper) coverage-targeted scenario synthesis for prose breadth WITH deterministic non-prose agent/serving/cache/effort perturbations + `cali.wrap()` + `cali sweep` Cost–Risk–Latency Pareto. |

---

## 1. Executive Verdict: Novelty, Saturation & the 2027 Shift

As of December 2026, Cali targets a **genuinely unsaturated, rapidly escalating problem**. Model lifecycles have compressed to 6–12 months ([When the Model Retires](https://arxiv.org/abs/2609.31288), which finds that **82% of open-source migrations happen *after* shutdown** and **94% hard-code model IDs**): OpenAI retired `gpt-5` and `o3` on Dec 11, 2026, scheduled `gpt-4o`/`4.1` for Jan 14, 2027 and `gpt-5.1`/`5.3-codex` for Apr 1, 2027 ([OpenAI Model Shutdown Schedule](https://cloudinsight.cc/en/blog/openai-model-shutdown-schedule)), Anthropic retired `Claude Sonnet 4.5` on Nov 30, 2026 on 61 days' notice, and Google began auto-routing `gemini-4-argon` to `gemini-4-carbon` on Dec 15, 2026 ([Gemini 4 Enterprise Comparison](https://sysart.consulting/insights/gemini-4-models-enterprise/)). Meanwhile, OpenAI shut down its own Evals dashboard and API on Nov 30, 2026—opening even more room for independent verification tooling.

However, the space is **no longer an empty greenfield**, and **2024–2025 framing ("broken JSON syntax") is already obsolete**. Across 2025–2026, standalone papers have appeared for nearly every individual building block in the original blueprint:

* **Precision-induced differential testing** now has a white-box precedent ([PrecisionDiff](https://arxiv.org/abs/2604.19790), Apr 2026).
* **Item-level migration regression auditing** now has a rigorous static-benchmark precedent ([What Aggregate Scores Miss](https://arxiv.org/abs/2608.17719), Aug 2026).
* **Delta debugging (`ddmin`) on LLM prompts** has a published precedent ([DDOR](https://arxiv.org/abs/2606.03601), Jun 2026).
* **Schema-aware, coverage-guided tool fuzzing** has a published precedent ([ToFu](https://arxiv.org/abs/2610.13651), Oct 2026).
* **Anytime-valid sequential LLM evaluation** has multiple recent papers ([Anytime-Valid LLM Evaluation](https://arxiv.org/abs/2612.17256), Dec 2026; [ConSol](https://www.alphaxiv.org/abs/2503.17587), Mar 2025).

### 1.1 Why 2027 Developer Pain Is Different from 2024–2025

Recent late-2026 frontier releases—**GPT-6.3 Astra** (Dec 11, 2026), **Claude Opus 5.5** (Sep 22, 2026), and **Gemini 4 Carbon / Neon / Hydrogen** (Nov 2026)—demonstrate that smarter models do not eliminate migration regressions; they **change the failure surface**:

| Dimension | 2024–2025 Migration Pain (Largely Solved) | 2027 Migration Pain (Unsolved & Growing) |
|---|---|---|
| **Output Structure** | Malformed JSON syntax, missing braces, markdown fences. | **Semantic corruption inside valid FSM-constrained JSON** (wrong enum, swapped fields, hallucinated defaults, verbosity/truncation cliffs). |
| **Tool Calling** | Basic single-tool selection failures. | **Tool-call omissions under `auto` mode** (e.g., Opus 5.5 returning `400` on forced `tool_choice`, forcing `auto` where calls are not guaranteed) and multi-tool/parallel vs. sequential drift. |
| **Reasoning & Effort** | Optional CoT prompting ("think step by step"). | **Always-on thinking, effort-tier sensitivity, and silent truncation** (e.g., Opus 5.5 disabling `thinking: disabled`, dropping default effort `high -> medium`, counting hidden thinking tokens against `max_tokens`; Gemini 4's 4 thinking levels `low/medium/high/xhigh`). |
| **Refusals & Policy** | Crude safety over-refusals on obvious keywords. | **Legacy-prompt & schema-field refusal traps** (e.g., Opus 5.5 returning HTTP 200 empty-body `stop_reason: refusal` / `reasoning_extraction` on *"show your reasoning"* or tool JSON fields like `internal_reasoning`; GPT-6.3 Astra behavioral regressions vs. 6.2). |
| **Cost & Serving** | Single-model API calls. | **Multi-tier cost down-routing & 4-bit serving cliffs** (migrating from \$4–\$8/\$20–\$40 flagships like Astra/Carbon/Opus 5.5 down to Sol/Neon/Hydrogen/Haiku or self-hosted FP8/AWQ/GGUF, where verbosity explodes or KV-cache × quantization drift hits silently). |

### 1.2 The Unoccupied 2027 White Space Cali Can Own

No existing academic system or developer tool unifies **gradient-free (black/grey-box) differential fuzzing** across **models, thinking/effort tiers, and quantization/serving stacks** with **contract-derived behavioral coverage** and **statistically valid regression confirmation**—specifically targeting 2027's semantic, tool-omission, effort-sensitivity, refusal, truncation, SLA-cost, and cache-drift regressions.

---

## 2. Comprehensive Literature Review (2025–2026)

### 2.1 Quantization Fidelity & Serving-Stack Nondeterminism

| Work | Date / Venue | Key Technical Finding | Gap Cali Closes |
|---|---|---|---|
| [Displacement Is Not Direction](https://arxiv.org/abs/2606.19558) (`arXiv:2606.19558`) | Jun 2026 | Decomposes quantized score changes into *volume* (leapfrogs + drops) and *direction*. Proves per-token KLD tracks volume ($\rho = +0.94$ on Qwen) but loses ranking power in the near-baseline "silent zone" and fails per-prompt routing (50.6–57.7% error). | Replaces aggregate KLD with active, contract-grounded behavioral divergence discovery in the silent zone. |
| [Quantization Degradation: A Signal–Noise Perspective](https://arxiv.org/abs/2608.08188) (Zhou et al., `arXiv:2608.08188`) | Aug 2026 | Analyzes quantization degradation through signal-to-noise ratio across layers and task complexity, showing why perplexity hides sharp behavioral collapse on narrow decision boundaries. | Directly tests contract decision boundaries under realistic quantized serving stacks. |
| [Same Request, Different Answer](https://arxiv.org/abs/2609.04748) (`arXiv:2609.04748`) | Sep 2026 | Proves weight quantization amplifies KV-cache divergence. Isolates `llama.cpp`'s default 8192 MiB host-memory prompt cache (shifting divergence from 1.2% to 38.8%) and shows cold vs. warm paths are individually deterministic yet disagree on 14/40 items. | Treats cache-state perturbation (cold vs. warm prefix, host-cache flags) as a first-class fuzzing dimension and experimental control. |
| [Defeating Nondeterminism in LLM Inference](https://thinkingmachines.ai/blog/defeating-nondeterminism-in-llm-inference/) (He et al., Thinking Machines Lab) | Sep 2025 | Proves LLM serving nondeterminism stems from **batch-size-dependent floating-point reduction order** in RMSNorm, matmul, and attention kernels—not merely GPU concurrency. | Explains why $T=0$ single-draw differential testing emits false positives on shared servers; motivates batch-size and serving-stack controls. |
| [Auditing Model Substitution in LLM APIs](https://arxiv.org/abs/2504.04715) (Cai et al., `arXiv:2504.04715`) | NeurIPS 2025 | Formalizes black-box detection of silent provider model/quantization substitution via MMD two-sample tests; proves greedy decoding fails under realistic backend nondeterminism. | Informs statistical separation of genuine model/quantization drift from serving jitter. |
| [QDA: Closed-Loop LLM Quantization Design with Agents](https://arxiv.org/abs/2611.23388) (`arXiv:2611.23388`) | Nov 2026 | Agentic search over quantization recipes guided by KLD on isolated traces. | Still relies on static traces and KLD rather than adversarial behavioral fuzzing. |
| [A First Look at Bugs in LLM Inference Engines](https://www.semanticscholar.org/paper/a731f2776e73dbc498054714fd731e48c1e5c6fa) | TOSEM 2026 | Mines 929 real-world bugs across 5 LLM inference engines into 6 symptom types and 28 root causes. | Motivates testing *model + serving engine* pairs (vLLM vs. SGLang vs. `llama.cpp`), not just weights in isolation. |

### 2.2 Differential Testing, Agent Fuzzing & Prompt Minimization

| Work | Date / Venue | Key Technical Finding | Gap Cali Closes |
|---|---|---|---|
| [PrecisionDiff](https://arxiv.org/abs/2604.19790) (`arXiv:2604.19790`) | Apr 2026 | Automated differential testing framework for precision-induced LLM disagreements using dual-precision joint-loss GCG gradients to optimize adversarial suffixes for safety jailbreaks. | **Cali's direct contrast:** PrecisionDiff requires white-box gradients on identical architectures, outputs gibberish suffixes, and targets jailbreaks. Cali is gradient-free, works across frontier APIs (`Astra`/`Neon`/`Opus`), GGUF/AWQ serving, and distinct model families, and generates realistic contract-valid inputs. |
| [FLARE](https://arxiv.org/abs/2604.05289) (`arXiv:2604.05289`) | Apr 2026 | Coverage-guided fuzzing for multi-agent systems (Specification Agent + Space Agent + intra/inter-agent coverage + dual-agent Failure/Judge oracle). | Single-system testing; does not perform differential `Model A vs. Model B` migration equivalence. |
| [ToFu](https://arxiv.org/abs/2610.13651) (`arXiv:2610.13651`) | Oct 2026 | Schema-aware, coverage-guided fuzzing of the LLM–Orchestrator–Tool trust boundary across 273 MCP servers (3,405 tools), finding 253 semantic/security bugs. | Fuzzes *downstream tool implementations* for security bugs, not differential LLM decision boundaries. |
| [DDOR](https://arxiv.org/abs/2606.03601) (`arXiv:2606.03601`) | Jun 2026 | Applies **delta debugging (`ddmin`)** to LLM prompts to localize minimal refusal-triggering fragments, composes them into diverse test suites, and repairs overrefusal prompts. | Single-model overrefusal only; Cali extends `ddmin` to differential, cache-sensitive, multi-turn tool-calling counterexamples. |
| [Kaizen](https://arxiv.org/abs/2607.04058) (`arXiv:2607.04058`) & LLM Refactoring Diff Fuzzing (`arXiv:2602.15761`) | Feb / Jul 2026 | Differential fuzzing of *LLM-generated code* (HPC translations and refactorings) to catch semantic divergences missed by unit tests. | Fuzzes generated source code rather than LLM behavioral contracts. |
| [Diff Mining](https://arxiv.org/abs/2608.26462) (`arXiv:2608.26462`) | Aug 2026 | Logit-difference model diffing (`diffing-toolkit`) to audit finetuning objectives. | Passive weight/logit inspection rather than active counterexample synthesis. |

### 2.3 Model Migration, EOL Retirements & Item-Level Regressions

| Work | Date / Venue | Key Technical Finding | Gap Cali Closes |
|---|---|---|---|
| [What Aggregate Scores Miss](https://arxiv.org/abs/2608.17719) (Xu & Wu, `arXiv:2608.17719`) | Aug 2026 | Measures commercial API migrations (e.g., GPT-5.4 → 5.6 Sol). Even when aggregate scores rise, reliable item-level regressions coexist with improvements, and loose scoring hides strict-scoring regressions. Uses repeated sampling + BH FDR control ($K=50$ replicates). | Evaluates *static public benchmarks* passively at high replicate cost ($K=50$). Cali actively *discovers* regressions on arbitrary user contracts under tight query budgets. |
| [When the Model Retires](https://arxiv.org/abs/2609.31288) (`arXiv:2609.31288`) | Sep 2026 | Empirical study of open-source GitHub migrations during 2024–2026 retirements: 82% migrate post-shutdown, 94% hard-code model IDs, only 8% switch providers. | Provides hard empirical motivation for automated CI migration gating. |
| [When Your LLM Reaches End-of-Life](https://arxiv.org/abs/2604.27082) (Casey et al., Verint Systems) | Apr 2026 | Industrial case study (5.3M monthly interactions) using Bayesian metric calibration against human judgments for EOL migrations. | Relies on static production logs and offline calibration; no coverage-guided fuzzing. |
| [Prompt Migration](https://arxiv.org/abs/2507.05573) (Tripathi et al., Tursio) & [PromptBridge](https://arxiv.org/abs/2512.01420) (`arXiv:2512.01420`) | Jul / Dec 2025 | Automates cross-model prompt transfer to counter "Model Drifting" across GPT, Llama, Qwen, and Gemma. | Assumes labeled eval datasets already exist; cannot discover unknown tail regressions. |

### 2.4 Statistical Foundations for Stochastic LLM Evaluation

* [**Anytime-Valid LLM Evaluation with Cost-Aware Adaptive Generation Depth**](https://arxiv.org/abs/2612.17256) (Bielakova, Dec 2026): Formulates sequential bounded paired model comparison using task-level **aGRAPA** e-processes, proving that generations within a prompt exhibit strong **intracluster correlation (ICC 0.3–0.7)** and must be treated as clustered units rather than independent draws.
* [**ConSol**](https://www.alphaxiv.org/abs/2503.17587) (Mar 2025): Uses mixture Sequential Probability Ratio Testing (mSPRT) to dynamically stop self-consistency sampling when categorical mode separation is confident.

---

## 3. Existing Architectures & Tooling Ecosystem

| System / Tool | Category | Core Architecture | Key Strengths | Structural Limitation |
|---|---|---|---|---|
| **PrecisionDiff** | Academic (White-Box Diff) | Dual-precision weight loading -> aggregated GCG coordinate gradients -> joint opposing loss -> safety classifier oracle. | High precision-flip discovery rate on open aligned weights. | Requires backprop on identical weights; fails on black-box APIs (`Astra`, `Neon`, `Opus`), GGUF/AWQ serving, and cross-family swaps; produces unnatural suffixes. |
| **FLARE** | Academic (MAS Fuzzer) | Spec & Space Agents -> coverage-guided topology/config mutation loop -> dual-agent Failure/Judge oracle. | High intra/inter-agent coverage; mitigates single-judge hallucination. | Single-system testing; no differential oracle or stochastic error control. |
| **ToFu** | Academic (Tool Fuzzer) | Tool-schema parser -> sanitizer instantiation -> LLM + seed-bank generator -> Atheris edge-coverage loop over structured args. | Keeps inputs schema-valid; avoids byte-level corruption. | Fuzzes downstream tool code, not LLM-to-LLM behavioral regressions. |
| **DDOR** | Academic (Prompt `ddmin`) | Fragment-level `ddmin` -> domain-coherent LLM test composition -> multi-model CoT oracle -> prompt repair. | Clean minimal trigger localization on natural language. | Single-model overrefusal only; no cache-state awareness or differential stats. |
| **Google PAIR `llm-comparator`** | OSS Visual Diff | 3-stage Python runner (paired outputs -> LLM judge rationales -> embedding rationale clustering) -> static JSON -> client-side web UI. | Zero-backend local visualization; great qualitative slice inspection. | Strictly passive over user-supplied static prompts; no CI gating or fuzzing. |
| **Promptfoo / DeepEval / Inspect AI / Langfuse / Braintrust** | Production / OSS Eval | Declarative YAML matrices, deterministic JSON/tool assertions, order-swapped pairwise judges, McNemar stats, trace-linked dataset diffs. | Mature CI/PR workflows, broad provider adapters, strong adoption (OpenAI recommends Promptfoo post-Evals shutdown). | Strictly passive: relies on hand-written golden sets (50–150 cases) or slow live canaries; cannot actively discover unknown edge-case regressions pre-deployment. |

---

## 4. Seven Core Technical Designs (2027-Ready)

### 4.1 Sample-Split, Budget-Safe Statistical Confirmer
Decouple two distinct statistical questions while enforcing **strict total-token accounting** (`discovery + confirmation + shrinking + judge`) across all methods:

1. **Contract-Level Migration Gate (Anytime-Valid E-Process *Across* Inputs):** Maintain a single bounded aGRAPA e-process across sequentially fuzzed inputs $x_1, \dots, x_t$ to test whether the contract's overall hard-regression rate exceeds a user threshold $\tau$ (e.g., $\tau = 2\%$).
2. **Per-Counterexample Confirmation (Sample-Split Paired Test + Budget Guards + FDR Control):**
   * **Pre-Confirmation Deduplication:** Deduplicate Stage-1 hits by `(coverage_cell, failure_class)` before committing confirmation draws so duplicate hits in the same broken tool cell do not drain the token budget.
   * **Strict Sample Splitting:** Discard the Stage-1 screening draw before confirmation.
   * **Early Futility Stopping:** Evaluate an initial pilot block (e.g., 4 fresh paired replicates); if 0/4 show the target asymmetric regression, abort confirmation immediately (conservative for Type-I error; strictly reduces false alarms and cost).
   * **Full Confirmation & Multiple-Testing Control:** For surviving candidates, draw $K \in [10, 20]$ total fresh paired replicates under explicit serving controls (separating temperature jitter at $T > 0$ from cache/batch perturbation at $T = 0$), run an **exact McNemar / binomial discordant-pair test**, and apply **Benjamini-Hochberg FDR control** across all promoted candidates to guarantee $\text{FDR} \le 0.05$.

### 4.2 Two-Tier 2027 Behavioral Oracle & Pre-Flight Static Lint
Run a **0-token pre-flight static lint pass** first to flag known 2027 breaking contract patterns (`tool_choice` forced mode incompatible with Opus 5.5, `thinking: disabled`, schema property names/descriptions matching `reasoning_extraction` triggers such as `internal_reasoning`). Then split runtime differential checking into two tiers:

* **Tier A — Hard Asymmetric Regressions (Deterministic, Zero Judge Noise; Primary Metric for RQ1–RQ3):** $\mathcal{M}_A$ satisfies contract $\mathcal{C}$ while $\mathcal{M}_B$ violates it:
  * `TOOL_OMISSION_FLIP`: $\mathcal{M}_A$ invokes a required tool; $\mathcal{M}_B$ skips tool calling under `auto` mode and replies with prose.
  * `SEMANTIC_ARG_CORRUPTION`: Valid JSON (even under FSM decoding), but wrong enum, hallucinated ID, swapped argument, missing required key, or business invariant violation.
  * `THINKING_BUDGET_TRUNCATION`: Hidden thinking tokens exhaust `max_tokens`, truncating output (`finish_reason == "length"`) or omitting the final structured payload.
  * `LEGACY_PROMPT_REFUSAL`: $\mathcal{M}_B$ emits a refusal (`stop_reason == "refusal"`, empty output, or refusal phrasing) triggered by legacy CoT prompts or schema property names on a benign input $\mathcal{M}_A$ handled cleanly.
  * `CACHE_AMPLIFIED_DRIFT`: Confirmed divergence triggered specifically under warm prefix/host cache vs. cold control.
  * `COST_LATENCY_SLA_BREACH`: Candidate succeeds semantically but explodes total billed tokens (including hidden thinking tokens) or latency beyond user-configured SLA multipliers (e.g., $> 3\times$ baseline cost/tokens or $> \text{p95 SLA}$).
* **Tier B — Valid Behavioral Shifts (Review / Cross-Family Judge Assisted):** Both models satisfy $\mathcal{C}$ with different choices. Canonicalize arguments first (case/whitespace/numeric tolerance/set equality), then classify remaining diffs with an **order-swapped pairwise judge from a strictly disjoint model family** (marking order-sensitive flips `INCONCLUSIVE`) into `LIKELY_REGRESSION`, `LEAPFROG_IMPROVEMENT`, or `BENIGN_EQUIVALENCE`.

### 4.3 Grammar-Constrained Decoding & Effort/Thinking Tiers
* Make `decoding_mode ∈ {unconstrained, fsm_constrained}` and `effort_level ∈ {low, medium, high, xhigh}` first-class dimensions in both CLI and PACE sweeps.
* Proving that quantization (`BF16 -> AWQ-INT4 / GGUF-Q4_K_M`) and effort down-scaling (`high -> medium/low`) trigger **tool omissions and semantic argument corruption even under strict FSM JSON-schema enforcement** is a centerpiece 2027 result.

### 4.4 Grey-Box Guidance Scoped for Thinking Models
* Scope grey-box logprob guidance explicitly to **self-hosted quantization labs** (`vLLM` / `SGLang` / `llama.cpp`).
* For thinking models (`Qwen3`), measure uncertainty via **reasoning-trace entropy spikes / decision-pivot tokens** and run an explicit `thinking=off` vs. `thinking=on` ablation in RQ4.

### 4.5 Structured-Slot + Context-Envelope Mutator Stack
* **Tier-1 Deterministic Slot & Context Mutators (0 generator tokens):** Mutate typed fields inside **multi-turn tool-return JSON payloads** (where `null`, `0`, `1e18`, empty arrays, negative IDs, and deep nesting occur naturally in real agents), tool-definition order, legacy system-prompt patterns (*"show your reasoning"*), `max_tokens`/context-length pressure, and KV-cache prefix states (cold vs. warm).
* **Tier-2 Fluency-Preserving Semantic Mutators (Optional Small Local LLM):** Synthesize natural, domain-valid user requests targeting uncovered tool-confusion pairs $\mathcal{B}_{\text{pair}}$, `auto`-mode tool-omission boundaries, and policy-conflict cells $\mathcal{B}_{\text{rule}}$.

### 4.6 Budget-Safe, Cache-Aware Delta Debugging (`ddmin`)
* **Coarse-to-Fine Semantic Hierarchy:** Shrink `turns -> tool-output JSON keys -> paragraphs -> clauses`, capped at 15–20 screening calls.
* **Cheap Shrink, Single Re-Confirm:** Screen intermediate shrink steps at $n=1$ and run full Stage-2 confirmation **once** on the final minimized trigger (rolling back on failure).
* **Prefix-Locking for Cache Bugs:** Lock the shared cache prefix when shrinking `CACHE_AMPLIFIED_DRIFT` triggers so the warm-cache path remains intact.

### 4.7 Strict v1 vs. v2 Scope Discipline
* **v1 (Weeks 1–10):** Core detection engine + Statistical Rigor + Prefix-Locked `ddmin` + `cali.wrap()` lightweight SDK capture + MCP/OpenAPI/trace importers + **`cali sweep`** multi-candidate Pareto runner + `MigBench-v1` + `lazeeez.github.io/cali` Divergence Studio & Public 2027 Observatory + `pytest`/Promptfoo/Inspect AI exporters + GitHub Action gate (RQ1–RQ4).
* **v2 (Post-Launch):** Full MITM local HTTP `cali proxy` + verified minimal prompt/schema patch synthesis.

---

## 5. Product Blueprint (`cali` CLI + `lazeeez.github.io/cali`)

### 5.1 Frictionless Onboarding
1. **`cali init --from-mcp <cmd/url>` & `--from-openapi <spec.yaml>` (v1):** Extracts tool schemas, enums, invariants, and confusion pairs in 5 seconds, and runs the 0-token 2027 compatibility pre-flight lint.
2. **`cali.wrap(client)` Lightweight SDK Hook (v1):** ~100-line drop-in Python/TS wrapper around OpenAI/Anthropic/Gemini clients that records 10–20 real staging calls into a grounded `cali.yaml` contract and real seed corpus in under 2 minutes.
3. **Trace Importers (v1):** Direct import from Langfuse, LangSmith, OpenTelemetry, or Promptfoo JSONL logs.
4. **`cali proxy --port 8787` (v2):** Full local HTTP Record-and-Diff proxy for zero-code multi-service capture.

### 5.2 The 2027 Killer Use Case: "Find the Cheapest Safe Model + Effort Tier"
* **Multi-Tier Pareto Sweep (`cali sweep`, v1):** One command (`cali sweep --base gemini:4-carbon@high --cands gemini:4-neon@high,gemini:4-neon@medium,gemini:4-hydrogen@high,vllm:qwen3-32b-awq`) fuzzes all candidates against the same contract under a unified `--max-usd` cap.
* **Cost–Risk–Latency Pareto Frontier on `lazeeez.github.io/cali`:** Interactive chart plotting **\$/task** (including hidden thinking tokens and verbosity) vs. **Confirmed Critical Regression Rate (95% Upper Bound)** vs. **p95 Latency**.
* **Deprecation & Silent Auto-Route Guard:** Logs echoed model snapshots/fingerprints on every call to catch silent alias routing (e.g., `gemini-4-argon -> gemini-4-carbon`) and emits signed `.calidiff.json` Migration Certificates.

### 5.3 Seamless CI Interoperability & Public 2027 Observatory
* **Upstream Bug Generator (`cali export --format pytest | promptfoo | inspect-ai | jsonl`):** Converts every confirmed, shrunk counterexample into a permanent regression test (\$0.05/run on normal PRs).
* **GitHub Action (`cali-migration-gate`):** Triggered only when PRs touch model IDs, effort tiers, `max_tokens`, quantization flags, or tool schemas.
* **Public 2027 Model-Drop & Quantization Observatory (`lazeeez.github.io/cali/observatory/<migration>`):** Static pre-computed JSON on Cloudflare (\$0/month) published within 24–48 hours of major frontier releases and quantization drops.

---

## 6. Revised 2027 System Architecture

```mermaid
flowchart TB
    subgraph ingest["Zero-Friction Contract Ingestion"]
        WRAP["cali.wrap() (v1) / cali proxy (v2)<br/>Captures real prompts, tools, effort configs & traffic"]
        AUTO["Auto-Importers & Pre-Flight Lint<br/>MCP tools/list, OpenAPI, Langfuse, OTel, YAML"]
    end

    subgraph engine["Cali Differential Fuzzing Engine"]
        COV["2027 Behavioral Coverage Tracker<br/>Tool pairs, auto-omission edges, effort tiers, rule conflicts, cache states"]
        MUT["Hybrid Mutator Stack<br/>Tier-1 Slot/Tool-Return/Cache/Budget Mutators + Tier-2 Fluency Mutator"]
        RUN["Serving & Effort-Aware Runner<br/>Unconstrained vs FSM | Effort Tiers | Cold vs Warm Cache | Snapshot Audit"]
        ORACLE["Two-Tier Behavioral Oracle<br/>Tier A: Omission, Semantic Arg, Truncation, Refusal, Cache, Cost/SLA | Tier B: Cross-Family Triage"]
        STAT["Sample-Split Statistical Engine<br/>Contract aGRAPA E-Process + Dedup + Futility Stop + McNemar/BH FDR <= 0.05"]
        MIN["Cache-Aware Coarse-to-Fine ddmin<br/>Budget-capped shrinking + prefix lock + final re-confirmation"]
    end

    subgraph outputs["Developer & Research Artifacts"]
        CERT[".calidiff.json Migration Certificate<br/>Signed provenance, Cost-Risk-Latency Pareto, 95% UCB & MDE, shrunk reproducers"]
        EXP["One-Click Test Exporters<br/>pytest, Promptfoo, Inspect AI, GitHub PR Gate"]
    end

    subgraph web["lazeeez.github.io/cali (Static Cloudflare + Client-Side WASM/TS)"]
        STUDIO["Divergence Studio (100% Local Browser)<br/>Cost-Risk Pareto, Coverage Heatmap, Side-by-Side Diff"]
        OBS["Public 2027 Model-Drop & Quantization Observatory<br/>Frontier Effort/Tier Swaps + PACE BF16/FP8/AWQ/GGUF x FSM x Cache"]
    end

    WRAP --> COV
    AUTO --> COV
    COV --> MUT --> RUN --> ORACLE --> STAT
    STAT -->|coverage + failure-boundary feedback| COV
    STAT -->|FDR-confirmed regressions| MIN
    MIN --> CERT
    MIN --> EXP
    CERT -->|drag-and-drop, zero backend| STUDIO
    CERT -->|PACE + API benchmark sweeps| OBS
```

---

## 7. Focused Execution Roadmap

### Phase 0 (48 Hours — Gate): Pre-Build Kill-Test
* Run `cali killtest` on **5 sealed real-world MCP schemas** (`benchmarks/killtest_mcp_v1/`) pitting Cali's coverage-guided mutator against a strong `One-Shot-LLM-Generator` on `Qwen3-32B BF16` vs. `AWQ-INT4` (PACE GPUs, FSM decoding) at exact matched total token budget (generator + target execution) using the identical Stage-2 confirmer.
* Evaluate both **Axis A** (unique confirmed semantic/tool-omission failures per 100k tokens; Go threshold ≥ 1.5×) and **Axis B** (exclusive discovery of non-prose surface failures: `CACHE_AMPLIFIED_DRIFT`, tool-return JSON traps, `max_tokens` cliffs).

### Phase 1: Core Engine, Statistical Rigor & CLI (Weeks 1–3)
* Productionize `Contract` ingestion (YAML + MCP + OpenAPI + `cali.wrap()`), `cali sweep`, two-tier 2027 oracle, sample-split statistical engine (empirical FDR ≤ 0.05 validated), hybrid mutators, and prefix-locked `ddmin`.

### Phase 2: `MigBench-v1` & Controlled PACE + Frontier Sweeps (Weeks 4–6)
* Curate and SHA-256-seal `MigBench-v1` (50–80 real contracts; strict Dev/Test split).
* Run controlled PACE GPU sweeps (`L40S / A100 / H100`, node-local `/tmp` per `cluster/AGENTS.md`) across precision (`BF16` vs. `FP8`, `AWQ-INT4`, `GPTQ-INT4`, `GGUF-Q4_K_M`), decoding (`unconstrained` vs. `fsm_constrained`), cache (`cold` vs. `warm`, `llama.cpp` host-cache on/off), and reasoning (`thinking=off` vs. `thinking=on`).
* Run bounded 2027 Frontier Cost-Tier & Point-Release external-validity sweeps (`Astra 6.2 -> 6.3`, `Astra -> Sol`, `Carbon -> Neon -> Hydrogen`, `Opus 5 -> 5.5`).
* Benchmark against matched-budget baselines: `Static-Eval`, `Random-Schema`, `KLD-Ranker` (`arXiv:2606.19558`), `One-Shot-LLM-Generator`, `Cali-BlackBox`, `Cali-GreyBox`.

### Phase 3: `lazeeez.github.io/cali` Studio, Observatory & Developer Launch (Weeks 7–8)
* Ship zero-backend Preact + TypeScript Divergence Studio on `lazeeez.github.io/cali` (Cost–Risk–Latency Pareto, Coverage Heatmap, Delta-Shrink playback), initial public 2027 Observatory dossiers, PyPI release (`cali`), exporters (`pytest` / Promptfoo / Inspect AI), and GitHub Action gate.

### Phase 4: Paper Submission & v2 Expansion (Weeks 9–12)
* Finalize ICSE / FSE / MLSys submission (RQ1–RQ4 + full PACE reproducibility artifacts).
* Ship v2 differentiators: full local HTTP `cali proxy` and verified minimal prompt/schema patch synthesis.

---

## 8. Limitations, Caveats & Concrete Mitigation Playbook

| Risk / Caveat | Severity | Primary Impact | Concrete Mitigation |
|---|---|---|---|
| One-shot LLM generator beats coverage loop | **Critical** | Paper novelty (RQ1) | Run 48-hour kill-test on 5 hold-out MCP schemas at exact matched total token budget (generator + target) before full build; pivot core contribution if Axis A < 1.5× and Axis B shows no exclusive surface lift. |
| Frontier thinking-token cost explosion | **High** | CI adoption & API spend | Enforce `--max-usd` circuit breaker (counting hidden thinking tokens), pre-confirmation dedup + 0/4 early futility stop, Batch/Flex mode, and exported cheap PR test suites. |
| Synthetic realism gap | **High** | Developer trust | Ground seeds in real traffic (`cali.wrap()` / traces) + In-Distribution Realism Score (`IN_DISTRIBUTION_HIGH_PRIORITY` vs. `TAIL_EDGE_CASE`). |
| Stateful 15-turn agent blind spot | **Medium** | Scope / expectations | Scope v1 explicitly to decision-step & cassette/VCR trajectory replay. |
| Closed-API nondeterminism | **Medium** | Statistical noise | Anchor paper rigor on PACE GPUs; report self-jitter bands & echoed snapshot hashes on commercial APIs. |
| Judge self-preference bias | **Medium** | Evaluation validity | Use deterministic Tier-A checks as primary RQ1–RQ3 metric; enforce disjoint model family for Tier-B order-swapped pairwise judge. |
| Certifying "safe" vs. proving "broken" | **Medium** | Statistical honesty | Never claim formal equivalence; report Coverage %, 95% Upper Confidence Bound on regression rate, and Minimum Detectable Effect (MDE) on every certificate. |
| Cold-start YAML friction | **Medium** | Early GitHub/CLI adoption | Ship lightweight `cali.wrap()` capture hook + MCP/OpenAPI auto-importers in v1. |
| 12-week timeline & PACE queue delays | **Medium** | Execution / deadlines | Stage PACE weights/containers in Week 1 inside node-local `/tmp`; cap v1 `MigBench-v1` at 50 sealed contracts if needed. |
