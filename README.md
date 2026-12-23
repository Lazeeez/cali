# Cali

**Coverage-Guided Differential Migration & Quantization Fuzzer for Tool-Calling AI Agents.**

> Ship 20× cheaper LLM upgrades, reasoning-effort changes, and INT4/FP8 quantizations without silent agent regressions.  
> Live Studio & 2027 Migration Observatory: **[https://lazeeez.github.io/cali/](https://lazeeez.github.io/cali/)**

---

## Why Cali?

When you migrate a production AI agent from `M_A` → `M_B` (model EOL, frontier-to-economy distillation, effort downgrade, or vLLM/AWQ/FP8 quantization), **FSM-constrained decoding (`strict: true`) only guarantees valid JSON syntax—not correct agent behavior**. Models still silently drop tool calls, swap write actions for redundant read-only lookups, corrupt numeric invariants, explode hidden reasoning tokens, or drift under warm prompt-cache prefixes.

**Cali** replaces noisy LLM-as-a-Judge vibes with:
- **Deterministic 2027 Two-Tier Oracle:** 7 Tier-A failure classes (`TOOL_OMISSION_FLIP`, `TOOL_SELECTION_DRIFT`, `SEMANTIC_ARG_CORRUPTION`, `THINKING_BUDGET_TRUNCATION`, `LEGACY_PROMPT_REFUSAL`, `CACHE_AMPLIFIED_DRIFT`, `COST_LATENCY_SLA_BREACH`) + strict Leapfrog-vs.-Drop separation.
- **UCB1 Multi-Surface Zero-Token Fuzzer:** Probes prose confusion pairs, tool-return JSON traps, warm prompt-cache prefixes, tight thinking-token cliffs, and legacy CoT prompts with **0 generator tokens**.
- **Rigorous Statistical Confirmation (`0.0000` Null-FDR):** Sample-split Stage-2 paired McNemar tests + Benjamini–Hochberg FDR ($\alpha = 0.05$) + `0/4` early futility stopping (**88% confirmation savings vs. fixed `K=50`**) + anytime-valid aGRAPA $e$-process.
- **Prefix-Locked `ddmin` + Signed `.calidiff.json` Certificates:** Minimizes counterexamples while locking warm cache prefixes, computes Cost–Risk–Latency Pareto frontiers, signs SHA-256 certificates, and exports directly to **Pytest, Promptfoo, Inspect AI, JSONL, and standalone HTML**.

---

## 30-Second Quickstart

```bash
pip install -e ".[dev]"

# 1. Zero-API-key 3-second interactive showcase (Pareto sweep + HTML report + Pytest + SHA-256 verify)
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

# List every currently live model on any provider (12 built-in providers)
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

# Verify SHA-256 certificate integrity & inspect diffs in terminal
cali verify migration.calidiff.json
cali diff migration.calidiff.json

# Export confirmed counterexamples to permanent CI tests or shareable HTML report
cali export migration.calidiff.json --format pytest --out tests/test_migration.py
cali export migration.calidiff.json --format html --out migration_report.html
cali export migration.calidiff.json --format promptfoo --out promptfooconfig.yaml
```

### Drop-In GitHub Action Migration Gate

```yaml
- uses: Lazeeez/cali@v1
  with:
    contract: cali.yaml
    base-model: gpt-6.2-sol
    candidates: gpt-6.1-terra,gpt-6-luna
    max-usd: "0.40"
    fail-on-regression: "true"
  env:
    OPENAI_API_KEY: ${{ secrets.OPENAI_API_KEY }}
```

---

## `MigBench-v1` Sealed Benchmark & Live Empirical Results

**`MigBench-v1`** comprises **40 multi-turn enterprise MCP contracts** (10 Dev + **30 cryptographically sealed unseen Hold-Out Test domains**, 160 deterministic seeds, verified OpenAI `strict: true`).

### Matched-Budget RQ1 Results on All 30 Unseen Sealed Contracts (35k tokens/contract)

| Method | Regime 1: `gpt-4.1 → gpt-6-luna` (Cross-Gen EOL) | Regime 2: `gpt-6.2-sol → gpt-6-luna` (20× Cost Cut) | Mean Cov% |
|---|---:|---:|---:|
| `Static-Eval` | 4 bugs (\$0.22) | 1 bug (\$0.21) | 18.1% |
| `Random-Schema` | 4 bugs (\$1.06, `3.77 bugs/$`) | 1 bug (\$1.14, `0.88 bugs/$`) | 17.9% |
| `One-Shot-LLM` | 16 bugs (\$1.79, `8.96 bugs/$`) | 1 bug (\$1.94, `0.52 bugs/$`) | 43.6% |
| **`Cali-ProseOnly`** | **21 bugs** (\$1.19, **`17.66 bugs/$`**, **p=0.0005**) | **2 bugs** (\$1.15, **`1.74 bugs/$`**) | 44.9% |
| **`Cali` (Full 2027)** | 11 bugs (**6 exclusive non-prose, p=0.0339**, **90.9% `ddmin`**) | 0 bugs (**93.9% coverage certificate**) | **91.0%** |

- **RQ2 Real-World Null-FDR (`gpt-6-luna == gpt-6-luna`, 30 unseen contracts, 545 live checks):** Naive `n=1` emitted 6 false alarms (`1.10%`) → **Cali confirmed `0` false positives (`Empirical Null FDR = 0.0000`)** while saving **`88.0%`** confirmation tokens vs. fixed `K=50` (\$0.11 total).
- **Novel Empirical Finding — *Legacy CoT Tool-Paralysis*:** On `gpt-4.1 → gpt-6-luna`, 5 of 6 exclusive non-prose bugs were triggered by `legacy_cot_prompt` with **8/10 to 10/10 reproducibility (`q ≤ 0.0039`)**, causing the native reasoning model to abandon write/action tools for redundant read-only lookups.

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

Features: Product Landing + Migration ROI Calculator, Browser-Direct BYOK Live Audit Sandbox, Drag-and-Drop `.calidiff.json` Certificate Studio with Web Crypto SHA-256 verification & Pareto charts, and the Public 2027 Migration Observatory.

---

## License

MIT License — see [`LICENSE`](LICENSE).
