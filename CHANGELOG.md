# Changelog

## v0.2.1 (23 December 2026)
- **README:** installs with `pip install cali-fuzz`, and its links also work on the PyPI page.

## v0.2.0 (23 December 2026)
The first version on PyPI.

- **Raw results published:** the paper and development runs are in `runs/`, and a test checks that they reproduce the published tables.
- **Package name:** the distribution is now `cali-fuzz`, because `cali` belongs to another project on PyPI. The import and the command are still `cali`.
- **`INCONCLUSIVE` verdict:** candidates with API errors, no budget, too few usable cases, low coverage, or untested suspects no longer pass. Previously a model whose calls all failed was reported as `PASS_WITH_UCB`.
- **`cali gate`** replaces the inline script in `action.yml`; new inputs `fail-on-inconclusive`, `confirm-max-k`, and `signing-key`. Action inputs are passed as environment variables, not pasted into shell code. Certificates from older versions must be regenerated to pass the gate.
- **Second look for intermittent regressions** (`--confirm-max-k`, default 30). API errors during confirmation are no longer scored as regressions. The default token budget is now 120,000 per candidate; `--max-usd` is unchanged.
- **Optional Ed25519 signatures:** `cali keygen`, `--sign-key`, `cali verify --pubkey`. The SHA-256 alone never proved who produced a certificate.
- **Exports:** Pytest exports now import (they contained JSON `null`/`true`), and Studio exports contain real assertions.
- **Studio:** exact in-browser hash checks. Edited certificates containing whole-number floats were previously labelled "Signed".
- **Windows:** sealed manifests verify on CRLF checkouts, and the CLI no longer crashes on consoles that cannot print `★`.
- **`cali demo`** works from an installed package.
- **Docs and paper:** Holm-adjusted p-values, an upper bound for the null study, and unsupported claims about LLM-generated tests and quantization removed.

### Earlier work in v0.2.0
- **Sealed `MigBench-v1` Benchmark:** 10 Dev + 30 unseen Hold-Out Test enterprise MCP contracts (160 seeds, SHA-256 manifests, 100% OpenAI `strict: true`).
- **Completed Live 30-Contract Empirical Studies:** Regime 1 (`gpt-4.1 -> gpt-6-luna`), Regime 2 (`gpt-6.2-sol -> gpt-6-luna`), and RQ2 Null-FDR (`0.0000` Empirical FDR across 545 live checks, 88.0% confirmation token savings).
- **UCB1 Adaptive Multi-Surface Power Scheduling & Checkpointing:** Incremental `checkpoint.json` + `--resume` + instant safe abort on billing/quota 429s.
- **Consumer CLI & SDK Upgrades:** Added `cali demo`, `cali doctor`, `cali verify`, `cali diff`, `--provider` presets (`openai`, `openrouter`, `vllm`, `ollama`), `--cand-url` for dual local vLLM quantization sweeps, and standalone `--format html` executive report exporter.
- **Reusable GitHub Action & CI (`action.yml`, `.github/workflows/ci.yml`):** PR migration gate with `$GITHUB_STEP_SUMMARY` Pareto table.
- **Zero-Backend GitHub Pages Studio (`web/`):** Full product landing page, interactive Migration ROI Calculator, browser-direct BYOK Live Audit sandbox, drag-and-drop `.calidiff.json` Certificate Studio, and Public 2027 Observatory at `https://lazeeez.github.io/cali/`.
- **Paper Artifacts:** `paper/main.tex`, `paper/references.bib`, `docs/research_findings.md`, `docs/paper_tables_combined.tex`, and `cluster/pace_migbench_test30.sbatch`.
