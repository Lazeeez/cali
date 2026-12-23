# Allfather RQ1 Multi-Baseline Study Report

- **Pair:** `gpt-4.1` -> `gpt-6-luna` (`fsm_constrained`, `openai`)
- **Contracts:** 10 | **Matched Budget:** 45,000 tokens/contract

## Summary Table

| Method | Tokens | USD | Prose | Non-Prose | Total | Classes | Bugs/$ | Mean Cov% |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `Static-Eval` | 102,868 | $0.127 | 3 | 0 | **3** | 2 | 23.66 | 18.0% |
| `Random-Schema` | 432,111 | $0.526 | 8 | 0 | **8** | 2 | 15.20 | 41.5% |
| `One-Shot-LLM` | 358,832 | $0.667 | 3 | 0 | **3** | 1 | 4.50 | 47.0% |
| `Allfather+SingleTurnLLM` | 430,793 | $0.467 | 3 | 0 | **3** | 1 | 6.42 | 85.5% |
| `Allfather` | 489,787 | $0.498 | 3 | 2 | **5** | 3 | 10.04 | 85.6% |

## Paired Statistical Significance (Wilcoxon & 10,000-Resample Bootstrap 95% CI)

| Reference vs. Baseline | Mean Diff (Bugs/Contract) | 95% Bootstrap CI | Wilcoxon p-value |
|---|---:|---:|---:|
| `Allfather` vs. `Static-Eval` | +0.200 | [-0.200, +0.600] | 0.6250 |
| `Allfather` vs. `Random-Schema` | -0.300 | [-0.700, +0.100] | 0.3750 |
| `Allfather` vs. `One-Shot-LLM` | +0.200 | [+0.000, +0.500] | 0.5000 |
| `Allfather` vs. `Allfather+SingleTurnLLM` | +0.200 | [-0.200, +0.600] | 0.6250 |

## RQ4 Counterexample Minimization (`ddmin`)

- **Bugs Shrunk:** 5 | **Mean Char Reduction:** 2.1% | **Reconfirmed:** 80.0% | **Prefix-Locked:** 1
