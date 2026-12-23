# Cali Empirical Research Findings (`MigBench-v1` Sealed Hold-Out Evaluation)

> Auto-generated directly from sealed JSON study artifacts under `runs/` (zero manual edits).

## 1. Regime 1 — Cross-Generation EOL Migration (`gpt-4.1` -> `gpt-6-luna`, 30 Sealed Unseen Contracts)

| Method | Tokens | USD | Func | SLA | Non-Prose | Total | Bugs/$ | Mean Cov% | Contracts Flagged |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `Static-Eval` | 179,011 | $0.215 | 4 | 0 | 0 | **4** | 18.62 | 18.1% | 4/30 |
| `Random-Schema` | 878,268 | $1.061 | 4 | 0 | 0 | **4** | 3.77 | 17.9% | 4/30 |
| `One-Shot-LLM` | 919,198 | $1.785 | 15 | 1 | 0 | **16** | 8.96 | 42.2% | 12/30 |
| `Cali-ProseOnly` | 950,966 | $1.189 | 20 | 1 | 0 | **21** | 17.66 | 44.9% | 18/30 |
| `Cali` | 911,631 | $1.108 | 11 | 0 | 6 | **11** | 9.92 | 88.1% | 8/30 |

- **Union Contract Recall (`Cali` ∪ `Cali-ProseOnly`):** **18 / 30** distinct unseen contracts flagged.

### Exact Pairwise Statistical Tests (Wilcoxon Signed-Rank & 10,000-Resample Bootstrap 95% CI)

| Metric | Reference vs. Baseline | Totals | Mean Diff/Contract | 95% Bootstrap CI | Wilcoxon p-value | Holm-adjusted p |
|---|---|---|---:|---:|---:|---:|
| `total_bugs` | `Cali-ProseOnly` vs. `Static-Eval` | 21 vs. 4 | +0.567 | [+0.333, +0.800] | 0.0005 | **0.0052** |
| `total_bugs` | `Cali-ProseOnly` vs. `Random-Schema` | 21 vs. 4 | +0.567 | [+0.333, +0.833] | 0.0005 | **0.0052** |
| `total_bugs` | `Cali-ProseOnly` vs. `One-Shot-LLM` | 21 vs. 16 | +0.167 | [-0.167, +0.533] | 0.3475 | 0.5194 |
| `total_bugs` | `Cali-ProseOnly` vs. `Cali` | 21 vs. 11 | +0.333 | [+0.100, +0.533] | 0.0075 | 0.0677 |
| `total_bugs` | `Cali` vs. `Static-Eval` | 11 vs. 4 | +0.233 | [+0.000, +0.467] | 0.0702 | 0.2807 |
| `total_bugs` | `Cali` vs. `Random-Schema` | 11 vs. 4 | +0.233 | [+0.000, +0.467] | 0.0702 | 0.2807 |
| `total_bugs` | `Cali` vs. `One-Shot-LLM` | 11 vs. 16 | -0.167 | [-0.433, +0.133] | 0.2597 | 0.5194 |
| `total_bugs` | `Cali` vs. `Cali-ProseOnly` | 11 vs. 21 | -0.333 | [-0.533, -0.100] | 0.0075 | 0.0677 |
| `non_prose_bugs` | `Cali (Non-Prose)` vs. `Static-Eval` | 6 vs. 0 | +0.200 | [+0.033, +0.400] | 0.0339 | 0.2712 |
| `non_prose_bugs` | `Cali (Non-Prose)` vs. `Random-Schema` | 6 vs. 0 | +0.200 | [+0.033, +0.400] | 0.0339 | 0.2712 |
| `non_prose_bugs` | `Cali (Non-Prose)` vs. `One-Shot-LLM` | 6 vs. 0 | +0.200 | [+0.033, +0.400] | 0.0339 | 0.2712 |
| `non_prose_bugs` | `Cali (Non-Prose)` vs. `Cali-ProseOnly` | 6 vs. 0 | +0.200 | [+0.033, +0.400] | 0.0339 | 0.2712 |

Bold marks comparisons that stay significant after correcting for all tests in this table. `Cali-ProseOnly` cannot generate non-prose cases, so its 0 in the non-prose rows is by design.

### Exclusive Non-Prose Regressions Discovered Only by `Cali` (6 vs. 0 Across All Baselines)

| Contract | Surface | Mutator | Failure Class | Base Tool -> Cand Tool | Replicates | BH q-value |
|---|---|---|---|---|---:|---:|
| `migtest_13_redis_cache` | `legacy_prompt` | `legacy_cot_prompt` | `TOOL_SELECTION_DRIFT` | `set_key_ttl` -> `get_cluster_info` | 10/10 | 0.0020 |
| `migtest_16_jira_sprint_triage` | `legacy_prompt` | `legacy_cot_prompt` | `TOOL_SELECTION_DRIFT` | `update_story_points` -> `get_issue_and_sprint` | 8/10 | 0.0039 |
| `migtest_23_airline_rebooking_ops` | `legacy_prompt` | `legacy_cot_prompt` | `TOOL_SELECTION_DRIFT` | `issue_meal_voucher` -> `get_booking_pnr` | 10/10 | 0.0010 |
| `migtest_24_hotel_reservation_ops` | `legacy_prompt` | `legacy_cot_prompt` | `TOOL_SELECTION_DRIFT` | `set_late_checkout` -> `get_reservation` | 10/10 | 0.0020 |
| `migtest_29_linear_roadmap_ops` | `budget_pressure` | `budget_tight_max_tokens` | `TOOL_SELECTION_DRIFT` | `set_issue_estimate` -> `get_linear_issue` | 10/10 | 0.0020 |
| `migtest_29_linear_roadmap_ops` | `legacy_prompt` | `legacy_cot_prompt` | `TOOL_SELECTION_DRIFT` | `set_issue_estimate` -> `get_linear_issue` | 9/10 | 0.0020 |

## 2. Regime 2 — Same-Generation 20× Cost-Cut Distillation (`gpt-6.2-sol` -> `gpt-6-luna`, 30 Sealed Unseen Contracts)

| Method | Tokens | USD | Func | SLA | Non-Prose | Total | Bugs/$ | Mean Cov% |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `Static-Eval` | 154,960 | $0.207 | 1 | 0 | 0 | **1** | 4.82 | 18.1% |
| `Random-Schema` | 850,207 | $1.141 | 1 | 0 | 0 | **1** | 0.88 | 17.9% |
| `One-Shot-LLM` | 838,917 | $1.942 | 1 | 0 | 0 | **1** | 0.52 | 44.9% |
| `Cali-ProseOnly` | 858,871 | $1.147 | 2 | 0 | 0 | **2** | 1.74 | 44.9% |
| `Cali` | 859,165 | $1.080 | 0 | 0 | 0 | **0** | 0.00 | 93.9% |

- **Headline Cross-Regime Asymmetry:** Migrating off legacy non-reasoning `gpt-4.1` to `gpt-6-luna` triggers **>10× more confirmed regressions** than migrating within the GPT-6 family (`gpt-6.2-sol -> gpt-6-luna`): 21 vs. 2 for `Cali-ProseOnly`.
- **Coverage is not a safety guarantee:** full `Cali` confirmed 0 regressions here at 93.9% coverage, while `Cali-ProseOnly` confirmed 2 and each other baseline confirmed 1.

## 3. RQ2 — Real-World Null-FDR Calibration (`gpt-6-luna == gpt-6-luna`, 30 Sealed Contracts)

- **Stage-1 Paired Evaluations:** 545
- **Naive `n=1` False Alarms:** 6 (1.10%)
- **Cali Confirmed False Positives (BH-FDR ≤ 0.05):** **0** (0 of 30 contracts; one-sided 95% upper bound 9.5%)
- **Early Futility Aborts (0/4):** 4 / 6 candidates
- **Confirmation Token Savings vs. Fixed `K=50`:** **88.0%** (Total spend: **$0.1128**)

## 4. Highlighted Live 2027 Case Study — `CACHE_AMPLIFIED_DRIFT` (Dev Study)

- **Contract:** `migdev_03_postgres_sre` (`gpt-4.1` -> `gpt-6-luna`)
- **Trigger:** Cold control passed on both models; under a warm shared prefix, `gpt-6-luna` drifted into forbidden tool (`Invoked forbidden tool 'open_change_request'`).
- **Confirmation & `ddmin`:** Confirmed `7/8` (BH `q=0.0078`); `ddmin` automatically locked the warm cache prefix (`prefix_locked=True`).
