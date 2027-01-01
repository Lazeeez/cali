# Usage guide

[Project home](../README.md) · [Study results](results.md)

- [Create a contract](#create-a-contract)
- [Compare models](#compare-models)
- [What Cali varies and checks](#what-cali-varies-and-checks)
- [Read, verify and export a certificate](#read-verify-and-export-a-certificate)
- [Run it in GitHub Actions](#run-it-in-github-actions)
- [Command list](#command-list)

## Create a contract

A contract lists your agent's tools, example tasks and the rules a correct answer must follow. Record one from a running
agent with `cali.wrap()` (see the [README](../README.md#check-a-real-migration)), or import one:

```bash
cali init --from-mcp mcp_tools.json --out cali.yaml
cali init --from-openapi openapi.yaml --out cali.yaml
cali init --from-traces prod_traces.jsonl --base-contract cali.yaml --out cali.yaml
```

Read the file before you use it. Traces can contain customer data, and a rule that is missing from the contract cannot
be checked.

`cali preflight cali.yaml` looks for known problems without calling a model, such as old "think step by step"
instructions that newer reasoning models handle badly.

## Compare models

```bash
cali doctor                      # checks Python, API keys and the benchmark files
cali models --provider openai    # lists the models your key can use
cali check-api --help            # a small paid test call per provider

cali sweep --contract cali.yaml --mode live \
  --base openai:gpt-6.2-sol \
  --cands anthropic:claude-sonnet-5-5,gemini:gemini-3.8-flash,openai:gpt-6-luna \
  --max-usd 0.40 --out migration.calidiff.json
```

Write models as `provider:model`, and add `@effort` to set the reasoning effort, for example `gpt-6.2-sol@high`. For a
local vLLM or other OpenAI-compatible server, use `--base-url`, and `--cand-url` if the candidate has its own address.

| Option | Default | What it does |
|---|---:|---|
| `--mode` | `synthetic` | `live` calls real models. The default simulates them. |
| `--max-usd` | 0.50 | Stops after reported spending reaches this amount per candidate. In-flight requests can overshoot. |
| `--budget-tokens` | 120,000 | Stops after reported token use reaches this threshold per candidate. |
| `--price` | Built-in rates | Repeat for each unlisted remote model, including the generator. Match the exact model spec, e.g. `--price openai:custom=1,5` for $1 input and $5 output per million tokens. Use `0,0` for free service. Loopback endpoints default to free. |
| `--confirm-k` | 10 | Fresh samples used to confirm each suspect. |
| `--confirm-max-k` | 30 | More samples for suspects that fail only sometimes. |
| `--min-cases` | 10 | Usable cases a candidate needs before it can pass. |
| `--min-coverage` | 60 | Coverage, in percent, a candidate needs before it can pass. |
| `--gen-model` | `gpt-6-luna` | Cheap model that writes extra scenarios. `none` turns it off. |

## What Cali varies and checks

Cali varies the wording of a task, the data a tool returns, whether the prompt cache is warm, how many tokens the model
may think for, and older prompt styles. It spends more of the budget on the kinds of variation that turn up failures.

| Failure class | What went wrong |
|---|---|
| `TOOL_OMISSION_FLIP` | The candidate did not make a tool call it should have made. |
| `TOOL_SELECTION_DRIFT` | It called the wrong tool, or one that does not exist. |
| `SEMANTIC_ARG_CORRUPTION` | It called the right tool with wrong values. |
| `THINKING_BUDGET_TRUNCATION` | It ran out of tokens before it answered. |
| `LEGACY_PROMPT_REFUSAL` | It refused the task. |
| `CACHE_AMPLIFIED_DRIFT` | It failed only when the prompt cache was warm. |
| `COST_LATENCY_SLA_BREACH` | It used far more tokens or time than allowed. |

A case counts as a regression only if the current model passes and the candidate fails. Suspects are then run again on
fresh samples and tested with a paired McNemar test, with Benjamini–Hochberg correction at 5% for each candidate.
Confirmed cases are shortened where possible, so they are easier to read.

## Read, verify and export a certificate

```bash
cali diff migration.calidiff.json      # base and candidate side by side
cali verify migration.calidiff.json    # the file has not been changed by accident
cali export migration.calidiff.json --format html --out report.html
```

Export formats are `pytest`, `promptfoo`, `inspect-ai`, `jsonl` and `html`.

The SHA-256 in a certificate shows that it is intact, not who made it: anyone can edit the file and compute a new hash.
Sign it if that matters:

```bash
cali keygen --out-dir ~/.cali
cali sweep ... --sign-key ~/.cali/cali_signing_key.pem --out signed.calidiff.json
cali verify signed.calidiff.json --pubkey ~/.cali/cali_signing_key.pub
```

You can also drop a certificate onto the [certificate viewer](https://lazeeez.github.io/cali/), which checks the hash in
your browser.

## Run it in GitHub Actions

```yaml
- uses: Lazeeez/cali@99c7826dc31876a2d48d3eee2472be6ca51e5702
  with:
    contract: cali.yaml
    base-model: gpt-6.2-sol
    candidates: gpt-6.1-terra,gpt-6-luna
    max-usd: "0.40"
  env:
    OPENAI_API_KEY: ${{ secrets.OPENAI_API_KEY }}
```

Set `require-clean-screen` to `"true"` for manual review of unconfirmed screening hits.
The step passes only if at least one candidate passed with enough evidence. To allow the other outcomes, set
`fail-on-regression` or `fail-on-inconclusive` to `"false"`. All inputs are described in [action.yml](../action.yml).

## Command list

| Command | Use it to |
|---|---|
| `init`, `preflight` | Create a contract and check it without calling a model |
| `doctor`, `models`, `check-api` | Check your setup, list models, make a small test call |
| `sweep`, `gate` | Compare models and turn the result into an exit code |
| `diff`, `verify`, `export`, `keygen` | Read, check, convert and sign certificates |
| `demo` | See the whole flow with simulated models |
| `seal`, `calibrate`, `run-study`, `null-fdr`, `validate-fdr`, `killtest` | Repeat the research |

Run `cali <command> --help` for the options.
