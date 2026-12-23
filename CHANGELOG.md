# Changelog

## v0.2.0 — Research Complete & Consumer Launch Release
- **Sealed `MigBench-v1` Benchmark:** 10 Dev + 30 unseen Hold-Out Test enterprise MCP contracts (160 seeds, SHA-256 manifests, 100% OpenAI `strict: true`).
- **Completed Live 30-Contract Empirical Studies:** Regime 1 (`gpt-4.1 -> gpt-6-luna`), Regime 2 (`gpt-6.2-sol -> gpt-6-luna`), and RQ2 Null-FDR (`0.0000` Empirical FDR across 545 live checks, 88.0% confirmation token savings).
- **UCB1 Adaptive Multi-Surface Power Scheduling & Checkpointing:** Incremental `checkpoint.json` + `--resume` + instant safe abort on billing/quota 429s.
- **Consumer CLI & SDK Upgrades:** Added `cali demo`, `cali doctor`, `cali verify`, `cali diff`, `--provider` presets (`openai`, `openrouter`, `vllm`, `ollama`), `--cand-url` for dual local vLLM quantization sweeps, and standalone `--format html` executive report exporter.
- **Reusable GitHub Action & CI (`action.yml`, `.github/workflows/ci.yml`):** PR migration gate with `$GITHUB_STEP_SUMMARY` Pareto table.
- **Zero-Backend GitHub Pages Studio (`web/`):** Full product landing page, interactive Migration ROI Calculator, browser-direct BYOK Live Audit sandbox, drag-and-drop `.calidiff.json` Certificate Studio, and Public 2027 Observatory at `https://lazeeez.github.io/cali/`.
- **Paper Artifacts:** `paper/main.tex`, `paper/references.bib`, `docs/research_findings.md`, `docs/paper_tables_combined.tex`, and `cluster/pace_migbench_test30.sbatch`.
