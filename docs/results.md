# Study results

[Project home](../README.md) · [Generated tables](research_findings.md) · [Protocol](paper_protocol.md) · [Paper source](../paper/main.tex) · [Raw runs](../runs/)

**In short:** varying the wording of a task finds more regressions than fixed or random tests at the same budget. Testing
more kinds of variation raises coverage but did not find more regressions.

## Setup

MigBench-v1 has 40 made-up business agents with several tools each: 10 for development and 30 held out for testing. Each
method got 35,000 tokens per contract, and every suspect was confirmed in the same way. The study covers two migrations,
both to `gpt-6-luna`.

## Regressions found on the 30 held-out contracts

| Method (name in the tables) | `gpt-4.1` → `gpt-6-luna` | Cost | `gpt-6.2-sol` → `gpt-6-luna` | Cost | Mean coverage |
|---|---:|---:|---:|---:|---:|
| Fixed test cases (`Static-Eval`) | 4 | $0.22 | 1 | $0.21 | 18.1% |
| Random inputs (`Random-Schema`) | 4 | $1.06 | 1 | $1.14 | 17.9% |
| LLM-written cases (`One-Shot-LLM`) | 16 | $1.79 | 1 | $1.94 | 43.6% |
| **Cali, wording only (`Cali-ProseOnly`)** | **21** | $1.19 | **2** | $1.15 | 44.9% |
| Cali, all variation (`Cali`) | 11 | $1.11 | 0 | $1.08 | **91.0%** |

- **Wording only against fixed and random tests:** 21 to 4, p = 0.0052 after Holm correction for all 11 comparisons.
- **Wording only against LLM-written cases:** 21 to 16, not significant (p = 0.35 before correction).
- **Full Cali against any other method:** not significantly better. Six of its 11 regressions came from variation the
  other methods do not try. That is only suggestive (p = 0.034 before correction, 0.27 after).
- **Coverage is not safety:** full Cali found nothing in the second migration at 93.9% coverage, while every other method
  found one or two regressions.

## A failure pattern

Five of those six regressions came from an old "think step by step" style prompt. With it, `gpt-6-luna` looked something
up instead of making the change it was asked for, in 8 to 10 of 10 repeats.

## False alarms

Comparing `gpt-6-luna` with itself on the 30 contracts (545 live checks) should find nothing. A single run per case raised
6 false alarms (1.10%). Cali confirmed none, and used 88.0% fewer confirmation tokens than a fixed 50 repeats. With 0 of
30 contracts, the true rate could still be up to about 9.5%.

## Limits

- **Only OpenAI models were tested.** Quantized models can be tested through vLLM, but no quantization results exist.
- **The contracts are made up**, not taken from production agents.
- **Shortening does little.** 10 of 11 shortened cases still failed, but on average only 6.6% of the characters went.
- **The study used one round of 10 confirmation samples.** The current default adds more for intermittent failures.
- **Sealing cannot be proved from the history.** The benchmark, protocol and findings were committed together, so Git does
  not show that the test set was fixed first. The [protocol](paper_protocol.md) says how the next one will be timestamped.

## Rebuild the tables

```bash
python scripts/analyze_paper_results.py
```

This reads the saved runs and calls no model. A test checks that the published tables match.
