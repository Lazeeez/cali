# Cali

**Check that your tool-calling AI agent still works before you switch it to another model.**

[Live site and certificate viewer](https://lazeeez.github.io/cali/) · [Usage guide](https://github.com/Lazeeez/cali/blob/main/docs/usage.md) · [Study results](https://github.com/Lazeeez/cali/blob/main/docs/results.md) · [Changelog](https://github.com/Lazeeez/cali/blob/main/CHANGELOG.md)

When you move an agent to a cheaper or newer model, strict JSON output only guarantees that tool calls are *well
formed*. The new model can still skip a tool call, look something up instead of changing it, or pass the wrong number.

Cali runs your current model and each candidate on the same generated scenarios and compares what they do. Fixed rules
judge the tool calls, not another LLM. Anything that looks like a regression is run again on fresh samples and reported
only if a statistical test confirms it.

## Try it

You need Python 3.11 or newer. The package is called `cali-fuzz`; **`cali` on PyPI is an unrelated project**.

```bash
pip install cali-fuzz
cali demo      # simulated models: no API key, no cost, a few seconds
```

The demo writes a certificate, an HTML report and a Pytest file to `runs/cali_demo`.

## Check a real migration

**1. Describe your agent's tools** in a contract file. The quickest way is to record the calls your agent already makes:

```python
import openai, cali

client = cali.wrap(openai.OpenAI(), out_path="cali.yaml")
# Then use client.responses.create(...) or client.chat.completions.create(...) as usual.
```

You can also [import MCP tools, an OpenAPI file or saved traces](https://github.com/Lazeeez/cali/blob/main/docs/usage.md#create-a-contract).

**2. Compare models.** This calls the provider and costs money. Cali stops each candidate once reported spending reaches `--max-usd`. Requests already in flight can exceed that amount. For unlisted remote models, supply `--price MODEL=INPUT,OUTPUT` in USD per million tokens.

```bash
export OPENAI_API_KEY=...
cali sweep --contract cali.yaml --mode live \
  --base openai:gpt-6.2-sol --cands openai:gpt-6-luna \
  --max-usd 0.40 --out migration.calidiff.json
```

Without `--mode live`, `cali sweep` uses simulated models.

**3. Read, sign, and gate the result.**

```bash
cali diff migration.calidiff.json          # what each confirmed regression looks like
cali gate migration.calidiff.json          # exit code 1 unless a candidate passed
cali sign migration.calidiff.json --key-out cali.key  # Ed25519 sign + verify in CLI or Cali Studio
cali pr-comment migration.calidiff.json    # sticky GitHub PR summary with regression traces
cali export migration.calidiff.json --format pytest --out tests/test_migration.py
```

The [usage guide](https://github.com/Lazeeez/cali/blob/main/docs/usage.md) covers all 20 providers (including local `vllm`, `ollama`, `llamacpp`, and `sglang`), the GitHub Action (or generate a workflow visually in [Cali Studio](https://lazeeez.github.io/cali/)), Ed25519 signed certificates (verified client-side via WebCrypto in Cali Studio), and every export format.

### What a verdict means

| Verdict | Meaning |
|---|---|
| `REGRESSIONS_DETECTED` | At least one regression was confirmed on fresh samples (false discovery rate held at 5% per candidate). |
| `SAFE_RECOMMENDED` | The cheapest candidate with no confirmed regression and enough evidence. |
| `PASS_WITH_UCB` | No confirmed regression and enough evidence, but not the cheapest. |
| `INCONCLUSIVE` | Fewer than 10 usable cases, under 60% full-contract coverage, over 10% API errors, or suspects that could not be tested again. |

New sweep certificates report both **contract coverage** (executed cells divided by all
cells) and **active coverage** (executed cells divided by cells retained by the scheduler).
For example, exercising 9 of 18 cells with 9 active gives 50% contract coverage and
100% active coverage. The gate uses the full, unrounded fraction. If the active set
is exhausted below the minimum, the scheduler probes remaining cells within the
existing budget. The certificate preserves `coverage_pct` for active coverage and
adds `contract_coverage_pct`, `covered_cells`, `active_cells` and `total_cells`.
Older certificates retain their original reported coverage and verdict.

Use `cali sweep --require-clean-screen` when even a single screening failure
needs human review. A candidate with a screening hit and no confirmed regression
then receives `INCONCLUSIVE`. Confirmed regressions keep their existing verdict.
This option cannot catch a failure that never occurs during screening. Compare
intermittent tool omissions with `python scripts/scheduler_audit.py --probability 0.2`
and repeat with `--require-clean-screen` to measure the effect of this gate.

Token and dollar budgets are stopping thresholds. Cali records actual usage
after calls return, so the last calls can take a run over budget. For a local
comparison, run `python scripts/scheduler_audit.py` with Cali installed. It
reports detection, false alarms and token overruns for synthetic tool omissions
on the held-out contracts. Use provider-side limits for strict spending controls.

**A pass is not proof that two models behave the same.** Cali is good at finding frequent failures and poor at finding
rare ones. In a simulation on one contract (100 sweeps per rate, 120,000-token budget):

| The candidate drops this share of its tool calls | Sweeps in which Cali confirmed a regression |
|---:|---:|
| 30% | 98% |
| 20% | 61% |
| 10% | 1% |

Before you rely on a pass, read the 95% upper bound and `unconfirmed_suspects` in the certificate.

## What the study found

I compared five ways of testing on 30 held-out agent contracts, each with 35,000 tokens per contract:

| Method | `gpt-4.1` → `gpt-6-luna` | `gpt-6.2-sol` → `gpt-6-luna` | Mean coverage |
|---|---:|---:|---:|
| Fixed test cases | 4 | 1 | 18.1% |
| Random inputs | 4 | 1 | 17.9% |
| Test cases written by an LLM in one go | 16 | 1 | 43.6% |
| **Cali, varying the wording only** | **21** | **2** | 44.9% |
| Cali, all kinds of variation | 11 | 0 | **91.0%** |

The two middle columns count confirmed regressions.

- **Varying the wording beat fixed and random tests** (corrected p = 0.0052). Its lead over LLM-written cases, 21 to 16,
  is not statistically significant.
- **Full Cali covers more kinds of input but found fewer regressions**, and is not significantly better than any other
  method. In the second migration it found none at 93.9% coverage while every other method found one or two. High coverage
  does not mean a migration is safe.
- **No false alarms** when a model was compared with itself on 30 contracts. The true rate could still be up to about
  9.5%.
- **Only OpenAI models were tested live.** Cali can connect to 20 providers (including local `vllm`, `ollama`, `llamacpp`, and `sglang`), but there are no live hold-out results for those yet.

[All results, costs and limits](https://github.com/Lazeeez/cali/blob/main/docs/results.md) · [Study protocol](https://github.com/Lazeeez/cali/blob/main/docs/paper_protocol.md) · [Raw runs](https://github.com/Lazeeez/cali/tree/main/runs)

## Work on Cali

```bash
git clone https://github.com/Lazeeez/cali && cd cali
pip install -e ".[dev]"
pytest
```

The website in `web/` is a static page: `npm install`, then `npm run dev`. A push to `main` that changes it publishes it
to GitHub Pages.

## License

[MIT](https://github.com/Lazeeez/cali/blob/main/LICENSE)
