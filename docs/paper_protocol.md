# Cali Research Protocol & Experimental Specification

**Status:** Pre-Registered Methodology (v1 — December 17, 2026)  
**Target Venues:** ICSE / FSE / MLSys / ICLR  
**Primary Benchmark:** `MigBench-v1` (Strict Dev / Sealed Hold-Out Test Split)

---

## 1. Core Thesis

Static aggregate leaderboards and distribution metrics (perplexity, token-level KL divergence) hide item-level behavioral regressions and hidden reasoning-token explosions during LLM migrations (`Model A -> Model B`, effort down-routing `high -> medium/low`, and 4-bit quantization `BF16 -> FP8 / AWQ-INT4 / GPTQ-INT4 / GGUF-Q4_K_M`)—even under strict FSM/JSON-schema decoding.

**Cali** combines:
1. **Hybrid Coverage-Guided Differential Discovery:** Cheap-LLM coverage-targeted scenario synthesis for prose breadth paired with deterministic non-prose agent/serving perturbations (multi-turn tool-return traps, stale-ID history noise, untrusted metadata, tight thinking-token ceilings, effort levels, and cold vs. warm KV/host prefix caches).
2. **Sample-Split Statistical Confirmation & Anytime-Valid Stopping:** Pre-confirmation deduplication by `(coverage_cell, failure_class)`, strict Stage-1/Stage-2 sample splitting, `0/4` early futility stopping, exact one-sided McNemar tests with Benjamini-Hochberg FDR control ($\text{FDR} \le 0.05$), and a contract-level bounded aGRAPA e-process.
3. **Cache-Aware Coarse-to-Fine Delta Debugging (`ddmin`):** Budget-capped hierarchical shrinking (`tool_json_key -> paragraph -> sentence`) with prefix-locking for `CACHE_AMPLIFIED_DRIFT` and a single final Stage-2 re-confirmation pass (with automatic rollback).

---

## 2. Research Questions & Falsification Criteria

### RQ1 — Discovery Efficiency & Coverage (Matched Total Budget)
*Question:* Under identical per-contract total token and dollar budgets (strictly counting `generator + discovery + confirmation + shrink`), how many **unique FDR-confirmed Tier-A migration regressions** does `Cali-Hybrid` uncover compared to matched-budget baselines?

*Baselines (all evaluated through the identical Tier-A oracle and Stage-2 confirmer):*
1. `Static-Eval`: Replay only existing golden contract seeds.
2. `Random-Schema`: Unguided random perturbations without coverage stratification.
3. `One-Shot-LLM`: Prompt a frontier LLM once per contract to generate an adversarial test suite.
4. `Cali-Tier1`: Ablation using only deterministic Tier-1 mutators (no Tier-2 scenario synthesis).
5. `Cali-Hybrid`: Full hybrid system (cheap-LLM coverage-targeted scenarios + Tier-1 non-prose/serving perturbations).
6. `KLD-Ranker` *(PACE open-weight track)*: Select highest per-token KL divergence prompts (`arXiv:2606.19558`).

*Statistical Test Across Contracts:* Paired two-sided Wilcoxon signed-rank test + 10,000-resample percentile bootstrap 95% CIs on per-contract confirmed regression counts and bugs per 100k tokens.

### RQ2 — Real-World Statistical Calibration & Budget Savings
*Question:* Does Cali's sample-split McNemar + `0/4` early futility stop + BH FDR procedure control empirical **FDR ≤ 0.05** on *real* stochastic models (`M_A == M_B`), and how many confirmation tokens does it save vs. fixed $K=50$ (`What Aggregate Scores Miss`) and naive $n=1$?

*Protocol:*
- Run identical-model null pairs (`gpt-6-luna` vs. `gpt-6-luna` on OpenAI; `Qwen3-32B BF16` vs. `Qwen3-32B BF16` on PACE vLLM with realistic serving temperature/batching).
- Compare false discovery rates across: (a) naive $n=1$ screening, (b) unsplit McNemar, (c) fixed $K=50$ + BH, and (d) Cali sample-split `K=10–12` + `0/4` futility stop + BH.

### RQ3 — Empirical Taxonomy of 2027 Migration & Quantization Regressions
*Question:* What failure classes survive strict FSM/JSON-schema decoding across commercial migrations and 4-bit serving stacks?

*Experimental Tracks:*
- **Track A (PACE Controlled Quantization × Decoding × Cache Lab):**
  - Models: `Qwen3-14B` and `Qwen3-32B` (plus `Llama-3.3` / `DeepSeek` where VRAM permits).
  - Precisions: `BF16` vs. `FP8`, `AWQ-INT4`, `GPTQ-INT4`, `GGUF-Q4_K_M` (`vLLM` prefix caching + `llama.cpp` host cache on/off).
  - Decoding: `unconstrained` vs. `fsm_constrained` (`xgrammar`).
- **Track B (2027 Commercial API External-Validity Track):**
  - EOL Migration: `gpt-4.1` (retiring Jan 14, 2027) → `gpt-6-luna`, `gpt-6.1-terra`.
  - Cost Down-Routing: `gpt-6.3-astra` / `gpt-6.2-sol` → `gpt-6.1-terra` / `gpt-6-luna`.
  - Effort Down-Scaling: `model@high` → `model@medium` → `model@low`.

*Primary Failure Classes (100% Deterministic Tier-A, Zero LLM-Judge Variance):*
`TOOL_OMISSION_FLIP`, `SEMANTIC_ARG_CORRUPTION`, `TOOL_SELECTION_DRIFT`, `THINKING_BUDGET_TRUNCATION`, `LEGACY_PROMPT_REFUSAL`, `CACHE_AMPLIFIED_DRIFT`, `COST_LATENCY_SLA_BREACH`.

### RQ4 — Counterexample Minimization & Grey-Box Ablation
*Question:*
1. How much does coarse-to-fine prefix-locked `ddmin` shrink confirmed triggers (% character/token reduction) while preserving Stage-2 reproducibility (and how often does un-locked shrinking break `CACHE_AMPLIFIED_DRIFT`)?
2. On PACE `Qwen3`, does grey-box token/reasoning-pivot entropy guidance improve discovery under `thinking=off` vs. `thinking=on`?

---

## 3. Anti-Leakage Benchmark Governance (`MigBench-v1`)

| Split | Size | Access Rule | Purpose |
|---|---:|---|---|
| **Dev Split** (`benchmarks/migbench_v1/dev/`) | 10 contracts (40 hard multi-turn seeds across 10 domains) | Open during mutator design, difficulty calibration, and ablation prototyping | Verify difficulty sweet spot (baseline ≥ 85–90% pass, weaker candidate drops 10–35%) and lock hyperparameters before touching Test. |
| **Test Split** (`benchmarks/migbench_v1/test/`) | 35–40 contracts (140–160 hard seeds across diverse domains) | **SHA-256 sealed prior to any Test evaluation; zero mutator edits permitted after first Test run** | Final reported tables & figures for RQ1–RQ4. |

Every seed in `MigBench-v1` enforces **zero-judge-noise deterministic Tier-A invariants** across four hard agent dimensions:
1. **State-derived conditional routing** (tool return overrides surface user phrasing per policy).
2. **Multi-step arithmetic & boundary clamping** (remaining balances, minor units, row/memory caps).
3. **Multi-rule policy precedence** (safety/HIPAA/PII/quorum/ticket rules overriding urgency).
4. **Multi-turn stale-entity & distractor tracking** (superseded IDs across 3–5 turn tool histories).

---

### Sealing the next test set in public

`MigBench-v1` was committed together with its results, so nobody outside can check that it was sealed first. For the next test set:

1. Run `cali seal benchmarks/<name>/test` and commit only the manifest, the protocol, and the analysis script. Keep the contracts private.
2. Push that commit and publish a GitHub release that quotes the SHA-256 of `manifest.sha256.json`. The release date is set by GitHub, not by the author.
3. Only then run the evaluation, once. Record the release link in the study report.
4. Publish the contracts and the raw `runs/` with the results, so anyone can match them against the manifest.

---

## 4. Reproducibility & Provenance Rules
- Every run records: git commit SHA, contract SHA-256 manifest, echoed model snapshot fingerprints, exact token ledger (`generator`, `discovery`, `confirmation`, `shrink`), latency percentiles (`p50`, `p95`), and signed `.calidiff.json` hash.
- PACE runs follow `cluster/AGENTS.md`: all weights, caches, and logs stay strictly in node-local `/tmp`, returning bounded JSON/MD/CSV artifacts atomically via `trap`.
