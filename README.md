# Cali

**Coverage-Guided Differential Migration Fuzzer for Tool-Calling AI Agents.**

> Find agent regressions before you switch to a cheaper model, a new model, or a different reasoning effort.  
> Live Studio & 2027 Migration Observatory: **[https://lazeeez.github.io/cali/](https://lazeeez.github.io/cali/)**

---

## Why Cali?

When you migrate a production AI agent from `M_A` → `M_B` (model EOL, frontier-to-economy distillation, effort downgrade, or vLLM/AWQ/FP8 quantization), **FSM-constrained decoding (`strict: true`) only guarantees valid JSON syntax—not correct agent behavior**. Models still silently drop tool calls, swap write actions for redundant read-only lookups, corrupt numeric invariants, explode hidden reasoning tokens, or drift under warm prompt-cache prefixes.

**Cali** replaces noisy LLM-as-a-Judge vibes with:
- **Deterministic 2027 Two-Tier Oracle:** 7 Tier-A failure classes (`TOOL_OMISSION_FLIP`, `TOOL_SELECTION_DRIFT`, `SEMANTIC_ARG_CORRUPTION`, `THINKING_BUDGET_TRUNCATION`, `LEGACY_PROMPT_REFUSAL`, `CACHE_AMPLIFIED_DRIFT`, `COST_LATENCY_SLA_BREACH`) + strict Leapfrog-vs.-Drop separation.
- **UCB1 Multi-Surface Zero-Token Fuzzer:** Probes prose confusion pairs, tool-return JSON traps, warm prompt-cache prefixes, tight thinking-token cliffs, and legacy CoT prompts with **0 generator tokens**.
- **Statistical Confirmation:** Sample-split Stage-2 paired McNemar tests + Benjamini–Hochberg FDR ($\alpha = 0.05$) + `0/4` early futility stopping + a second look (up to 30 replicates) for failures that happen only sometimes + anytime-valid aGRAPA $e$-process.
- **Evidence-Based Verdicts:** API errors, an exhausted budget, low coverage, or untested suspects give `INCONCLUSIVE`, never a pass.
- **Prefix-Locked `ddmin` + `.calidiff.json` Certificates:** Minimizes counterexamples while locking warm cache prefixes, computes Cost–Risk–Latency Pareto frontiers, seals results with SHA-256 (plus an optional Ed25519 signature), and exports directly to **Pytest, Promptfoo, Inspect AI, JSONL, and standalone HTML**.

---

## 30-Second Quickstart

```bash
# `cali` on PyPI is an unrelated package. Install from this repository:
pip install -e ".[dev]"      # from a clone
# or: pip install "git+https://github.com/Lazeeez/cali"

# 1. Zero-API-key 3-second interactive showcase (Pareto sweep + HTML report + Pytest + SHA-256 check)
cali demo

# 2. Check environment, API keys & sealed MigBench-v1 manifests
cali doctor
```

### Capture a Real Production Agent in 1 Line

```python
import openai, cali

client = cali.wrap(openai.OpenAI(), out="cali.yaml")
# Use `client.responses.create(...)` or `client.chat.completions.create(...)` normally!
```

Or import directly from existing schemas/logs:

```bash
cali init --from-mcp mcp_tools.json --out cali.yaml
cali init --from-openapi openapi.yaml --out cali.yaml
cali init --from-traces prod_traces.jsonl --base-contract cali.yaml --out cali.yaml
```

### Sweep, Verify, Diff & Export

```bash
# 0-token 2027 pre-flight lint (catches legacy CoT refusal hazards)
cali preflight cali.yaml

# List every currently live model on any provider (18 built-in providers)
cali models --provider openai
cali models --provider anthropic

# Multi-candidate cross-provider Pareto sweep (OpenAI, Claude, Gemini, xAI, Mistral, DeepSeek, Qwen, OpenRouter, Groq, vLLM, Ollama)
cali sweep \
  --contract cali.yaml \
  --mode live \
  --base openai:gpt-6.2-sol \
  --cands anthropic:claude-sonnet-5-5,gemini:gemini-3.8-flash,xai:grok-4.7,deepseek:deepseek-flash \
  --max-usd 0.40 \
  --out migration.calidiff.json

# Check the file is intact, fail CI unless a candidate passed, and inspect diffs
cali verify migration.calidiff.json
cali gate migration.calidiff.json
cali diff migration.calidiff.json

# Optional: sign certificates so others can check who produced them
cali keygen --out-dir ~/.cali
cali sweep ... --sign-key ~/.cali/cali_signing_key.pem --out signed.calidiff.json
cali verify signed.calidiff.json --pubkey ~/.cali/cali_signing_key.pub

# Export confirmed counterexamples to permanent CI tests or shareable HTML report
cali export migration.calidiff.json --format pytest --out tests/test_migration.py
cali export migration.calidiff.json --format html --out migration_report.html
cali export migration.calidiff.json --format promptfoo --out promptfooconfig.yaml
```

### Drop-In GitHub Action Migration Gate

```yaml
- uses: Lazeeez/cali@main   # pin a commit SHA in production; no release tag exists yet
  with:
    contract: cali.yaml
    base-model: gpt-6.2-sol
    candidates: gpt-6.1-terra,gpt-6-luna
    max-usd: "0.40"
    fail-on-regression: "true"
    fail-on-inconclusive: "true"
  env:
    OPENAI_API_KEY: ${{ secrets.OPENAI_API_KEY }}
```

The step passes only if at least one candidate has a clean verdict backed by enough evidence. `INCONCLUSIVE` candidates are never recommended.

### What a verdict means

| Verdict | Meaning |
|---|---|
| `REGRESSIONS_DETECTED` | At least one regression was confirmed on fresh replicates (BH-FDR ≤ 0.05 per candidate). |
| `SAFE_RECOMMENDED` | Cheapest candidate with no confirmed regression and enough evidence. |
| `PASS_WITH_UCB` | No confirmed regression and enough evidence, but not the cheapest. |
| `INCONCLUSIVE` | Fewer than 10 usable cases, under 60% coverage, over 10% API errors, or suspects that could not be re-tested. |

A pass is not proof of equivalence. In a simulation on one contract (100 sweeps per rate, 120k-token budget), Cali confirmed a regression in 98% of sweeps when the candidate dropped 30% of its tool calls, 61% at a 20% drop rate, and 1% at 10%. Rare failures can still pass, so read the 95% upper bound and `unconfirmed_suspects` in the certificate.

---

## `MigBench-v1` Sealed Benchmark & Live Empirical Results

**`MigBench-v1`** comprises **40 multi-turn enterprise MCP contracts** (10 Dev + **30 hold-out Test domains with SHA-256 manifests**, 160 deterministic seeds, verified OpenAI `strict: true`).

### Matched-Budget RQ1 Results on All 30 Unseen Sealed Contracts (35k tokens/contract)

| Method | Regime 1: `gpt-4.1 → gpt-6-luna` (Cross-Gen EOL) | Regime 2: `gpt-6.2-sol → gpt-6-luna` (20× Cost Cut) | Mean Cov% |
|---|---:|---:|---:|
| `Static-Eval` | 4 bugs (\$0.22) | 1 bug (\$0.21) | 18.1% |
| `Random-Schema` | 4 bugs (\$1.06, `3.77 bugs/$`) | 1 bug (\$1.14, `0.88 bugs/$`) | 17.9% |
| `One-Shot-LLM` | 16 bugs (\$1.79, `8.96 bugs/$`) | 1 bug (\$1.94, `0.52 bugs/$`) | 43.6% |
| **`Cali-ProseOnly`** | **21 bugs** (\$1.19, **`17.66 bugs/$`**, **p=0.0052**) | **2 bugs** (\$1.15, **`1.74 bugs/$`**) | 44.9% |
| **`Cali` (Full 2027)** | 11 bugs (6 non-prose) | 0 bugs (93.9% coverage) | **91.0%** |

p-values are against `Static-Eval`/`Random-Schema`, Holm-adjusted over all 11 comparisons. What the study does and does not show:

- `Cali-ProseOnly` beats static and random testing. Its lead over `One-Shot-LLM` (21 vs. 16) is **not significant** (p = 0.35 before correction).
- Full `Cali` trades depth for breadth: it found **fewer** bugs than `Cali-ProseOnly` (11 vs. 21) and is not significantly better than any baseline. Its 6 non-prose bugs are suggestive only (p = 0.034 before correction, 0.27 after).
- In Regime 2, full `Cali` found nothing at 93.9% coverage while simpler methods found 1–2 bugs. **High coverage does not certify safety.**
- `ddmin` reconfirmed 10 of 11 shrunk cases, but removed only 6.6% of characters on average.
- All live results use OpenAI models. Quantized models are supported through vLLM, but **no quantization results exist yet**.
- The study used a fixed `K=10` single look; the current CLI default adds a second look.
- The raw results of the paper and development runs are in [`runs/`](runs/), and `python scripts/analyze_paper_results.py` rebuilds every table from them. The benchmark, protocol, and findings were committed together, so Git history cannot show that sealing came before evaluation. The [protocol](docs/paper_protocol.md) says how the next test set will be timestamped first.

- **RQ2 Real-World Null-FDR (`gpt-6-luna == gpt-6-luna`, 30 unseen contracts, 545 live checks):** Naive `n=1` emitted 6 false alarms (`1.10%`) → **Cali confirmed `0` false positives** (0 of 30 contracts, so the true rate could still be up to about 9.5%) while saving **`88.0%`** confirmation tokens vs. fixed `K=50` (\$0.11 total).
- **Observed Failure Mode — *Legacy CoT Tool-Paralysis*:** On `gpt-4.1 → gpt-6-luna`, 5 of the 6 non-prose bugs were triggered by `legacy_cot_prompt` with **8/10 to 10/10 reproducibility (`q ≤ 0.0039`)**, causing the native reasoning model to abandon write/action tools for redundant read-only lookups.

Full auto-generated statistical tables & case studies: [`docs/research_findings.md`](docs/research_findings.md) · [`docs/paper_tables_combined.tex`](docs/paper_tables_combined.tex) · [`paper/main.tex`](paper/main.tex).

---

## Zero-Backend Web Studio (`web/` → GitHub Pages)

Hosted on GitHub Pages at **[https://lazeeez.github.io/cali/](https://lazeeez.github.io/cali/)** via [`.github/workflows/pages.yml`](.github/workflows/pages.yml), or run locally:

```bash
cd web
npm install
npm run build
npm run dev
```

Features: Product Landing + Migration ROI Calculator, Browser-Direct BYOK Live Audit Sandbox, Drag-and-Drop `.calidiff.json` Certificate Studio with an in-browser SHA-256 integrity check & Pareto charts, and the Public 2027 Migration Observatory.

---

## License

MIT License — see [`LICENSE`](LICENSE).
