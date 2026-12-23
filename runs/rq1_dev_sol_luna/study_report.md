# Allfather RQ1 Multi-Baseline Study Report

- **Pair:** `gpt-6.2-sol` -> `gpt-6-luna` (`fsm_constrained`, `openai`)
- **Contracts:** 10 | **Matched Budget:** 45,000 tokens/contract

## Summary Table

| Method | Tokens | USD | Prose Bugs | Non-Prose Bugs | Total Bugs | Bugs/100k | Mean Cov% |
|---|---:|---:|---:|---:|---:|---:|---:|
| `Static-Eval` | 73,072 | $0.100 | 1 | 0 | **1** | 1.37 | 18.0% |
| `Random-Schema` | 420,547 | $0.563 | 3 | 0 | **3** | 0.71 | 42.0% |
| `One-Shot-LLM` | 355,152 | $0.743 | 2 | 0 | **2** | 0.56 | 45.0% |
| `Allfather-Tier1` | 425,900 | $0.529 | 4 | 1 | **5** | 1.17 | 82.3% |
| `Allfather-Hybrid` | 410,408 | $0.481 | 0 | 2 | **2** | 0.49 | 80.6% |

## Paired Statistical Significance (Wilcoxon & 10,000-Resample Bootstrap 95% CI)

| Reference vs. Baseline | Mean Diff (Bugs/Contract) | 95% Bootstrap CI | Wilcoxon p-value |
|---|---:|---:|---:|
| `Allfather-Hybrid` vs. `Static-Eval` | +0.100 | [+0.000, +0.300] | 1.0000 |
| `Allfather-Hybrid` vs. `Random-Schema` | -0.100 | [-0.300, +0.000] | 1.0000 |
| `Allfather-Hybrid` vs. `One-Shot-LLM` | +0.000 | [-0.300, +0.300] | 1.0000 |
| `Allfather-Hybrid` vs. `Allfather-Tier1` | -0.300 | [-0.600, +0.000] | 0.2500 |
