# Cali

**Coverage-Guided Differential Fuzzing & Migration Verification for LLMs, Effort Tiers, and Quantized Models**

- **Repository:** `https://github.com/Lazeeez/cali`
- **Hosted Studio & Observatory:** `https://allfather.dev`
- **Master Blueprint:** [`docs/blueprint.md`](docs/blueprint.md)

## Why Cali?

Aggregate benchmarks and perplexity/KL metrics miss item-level behavioral regressions when migrating models (`Model A -> Model B`), down-routing effort/thinking tiers (`high -> medium/low`), or quantizing weights (`BF16 -> FP8 / AWQ-INT4 / GPTQ / GGUF`)—even under strict FSM/JSON-schema decoding.

Cali discovers minimal, statistically confirmed migration counterexamples targeting 2027's actual failure surface:
- `TOOL_OMISSION_FLIP` (model skips required tool calls under `auto` mode)
- `SEMANTIC_ARG_CORRUPTION` (FSM-valid JSON with wrong enum, ID, sign, or invariant violation)
- `THINKING_BUDGET_TRUNCATION` (hidden thinking tokens exhausting `max_tokens`)
- `LEGACY_PROMPT_REFUSAL` (refusals triggered by legacy CoT prompts or schema terms like `internal_reasoning`)
- `CACHE_AMPLIFIED_DRIFT` (divergences triggered specifically under warm KV/host prefix cache vs. cold control)
- `COST_LATENCY_SLA_BREACH` (candidate succeeds semantically while exploding thinking/output tokens or p95 latency)

## Quickstart: 48-Hour Pre-Build Kill-Test

Before building the full 12-week platform, Cali includes a turnkey matched-budget kill-test pitting **Cali's coverage-guided mutator** against a strong **`One-Shot-LLM-Generator`** baseline across 5 sealed real-world MCP tool schemas (`benchmarks/killtest_mcp_v1/`).

### 1. Run Statistical Calibration & Local Dry-Run
```bash
# Verify empirical FDR <= 0.05 under null and detection power under planted regressions
cali validate-fdr

# Run pre-flight static compatibility lint across the 5 sealed MCP schemas
cali preflight benchmarks/killtest_mcp_v1

# Run full matched-budget kill-test using the deterministic synthetic simulator
cali killtest --mode synthetic --budget-tokens 80000 --out runs/killtest_synthetic
```

### 2. Run Live Against Any Two OpenAI-Compatible Endpoints (vLLM / SGLang / OpenRouter / OpenAI)
```bash
cali killtest \
  --mode openai \
  --base-url http://127.0.0.1:8000/v1 --base-model Qwen/Qwen3-32B \
  --cand-url http://127.0.0.1:8001/v1 --cand-model Qwen/Qwen3-32B-AWQ \
  --gen-url  http://127.0.0.1:8000/v1 --gen-model  Qwen/Qwen3-32B \
  --decoding-mode fsm_constrained \
  --budget-tokens 250000 \
  --max-usd 10.0 \
  --out runs/killtest_qwen3_awq
```

### 3. Run on Georgia Tech PACE GPUs (`Qwen3-32B BF16` vs. `AWQ-INT4`)
Copy `cluster/site.env.example` to `cluster/site.env`, fill in your Slurm account/partition/QoS, and submit:
```bash
sbatch cluster/killtest_pace.sbatch
```
All model downloads, caches, and logs stay strictly inside the allocated compute node's `/tmp` (per `cluster/AGENTS.md`), and bounded final JSON/Markdown artifacts are returned atomically to `~/cali-results` even on early Slurm termination.

## Pushing This Directory to `https://github.com/Lazeeez/cali`

From your local terminal inside `cali/`:
```bash
git init
git branch -M main
git remote add origin https://github.com/Lazeeez/cali.git
git add .
git commit -m "Initial Cali scaffold: finalized 2027 blueprint and 48-hour kill-test harness"
git push -u origin main
```
