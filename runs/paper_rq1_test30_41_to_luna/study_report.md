# Allfather RQ1 Multi-Baseline Study Report

- **Pair:** `gpt-4.1` -> `gpt-6-luna` (`fsm_constrained`, `openai`)
- **Contracts:** 30 | **Matched Budget:** 35,000 tokens/contract

## Summary Table

| Method | Tokens | USD | Func | SLA | Non-Prose | Total | Classes | Bugs/$ | Mean Cov% |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `Static-Eval` | 179,011 | $0.215 | 4 | 0 | 0 | **4** | 1 | 18.62 | 18.1% |
| `Random-Schema` | 878,268 | $1.061 | 4 | 0 | 0 | **4** | 1 | 3.77 | 17.9% |
| `One-Shot-LLM` | 919,198 | $1.785 | 15 | 1 | 0 | **16** | 2 | 8.96 | 42.2% |
| `Allfather-ProseOnly` | 950,966 | $1.189 | 20 | 1 | 0 | **21** | 2 | 17.66 | 44.9% |
| `Allfather` | 911,631 | $1.108 | 11 | 0 | 6 | **11** | 1 | 9.92 | 88.1% |

## Paired Statistical Significance (Wilcoxon & 10,000-Resample Bootstrap 95% CI)

| Reference vs. Baseline | Mean Diff (Bugs/Contract) | 95% Bootstrap CI | Wilcoxon p-value |
|---|---:|---:|---:|
| `Allfather` vs. `Static-Eval` | +0.233 | [+0.000, +0.467] | 0.0702 |
| `Allfather` vs. `Random-Schema` | +0.233 | [+0.000, +0.467] | 0.0702 |
| `Allfather` vs. `One-Shot-LLM` | -0.167 | [-0.433, +0.133] | 0.2597 |
| `Allfather` vs. `Allfather-ProseOnly` | -0.333 | [-0.533, -0.100] | 0.0075 |

## RQ4 Counterexample Minimization (`ddmin`)

- **Bugs Shrunk:** 11 | **Mean Char Reduction:** 6.6% | **Reconfirmed:** 90.9% | **Prefix-Locked:** 0
