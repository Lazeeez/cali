# Allfather RQ1 Multi-Baseline Study Report

- **Pair:** `gpt-6.2-sol` -> `gpt-6-luna` (`fsm_constrained`, `openai`)
- **Contracts:** 30 | **Matched Budget:** 35,000 tokens/contract

## Summary Table

| Method | Tokens | USD | Func | SLA | Non-Prose | Total | Classes | Bugs/$ | Mean Cov% |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `Static-Eval` | 154,960 | $0.207 | 1 | 0 | 0 | **1** | 1 | 4.82 | 18.1% |
| `Random-Schema` | 850,207 | $1.141 | 1 | 0 | 0 | **1** | 1 | 0.88 | 17.9% |
| `One-Shot-LLM` | 838,917 | $1.942 | 1 | 0 | 0 | **1** | 1 | 0.52 | 44.9% |
| `Allfather-ProseOnly` | 858,871 | $1.147 | 2 | 0 | 0 | **2** | 1 | 1.74 | 44.9% |
| `Allfather` | 859,165 | $1.080 | 0 | 0 | 0 | **0** | 0 | 0.00 | 93.9% |

## Paired Statistical Significance (Wilcoxon & 10,000-Resample Bootstrap 95% CI)

| Reference vs. Baseline | Mean Diff (Bugs/Contract) | 95% Bootstrap CI | Wilcoxon p-value |
|---|---:|---:|---:|
| `Allfather` vs. `Static-Eval` | -0.033 | [-0.100, +0.000] | 0.3173 |
| `Allfather` vs. `Random-Schema` | -0.033 | [-0.100, +0.000] | 0.3173 |
| `Allfather` vs. `One-Shot-LLM` | -0.033 | [-0.100, +0.000] | 0.3173 |
| `Allfather` vs. `Allfather-ProseOnly` | -0.067 | [-0.167, +0.000] | 0.1573 |

## RQ4 Counterexample Minimization (`ddmin`)

- **Bugs Shrunk:** 0 | **Mean Char Reduction:** 0.0% | **Reconfirmed:** 0.0% | **Prefix-Locked:** 0
