"""Cali CLI: pre-flight 2027 contract lint, FDR validation, and 48-hour kill-test runner."""

from __future__ import annotations

import os
import random
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from cali.contract import load_contract, preflight_lint
from cali.killtest import run_killtest, verify_benchmark_manifest, write_killtest_artifacts
from cali.runner import (
    AdapterCapabilities,
    OpenAICompatBackend,
    SyntheticProfile,
    SyntheticQuantBackend,
)
from cali.stats import apply_bh_fdr, confirm_from_paired_outcomes

app = typer.Typer(
    name="cali",
    help="Cali: Coverage-guided differential fuzzing & migration verification for LLMs.",
    no_args_is_help=True,
)
console = Console()


@app.command()
def preflight(
    target: Path = typer.Argument(..., help="Contract JSON/YAML file or directory of contracts."),
) -> None:
    """Run 0-token static 2027 migration compatibility lint on MCP/Cali contracts."""
    paths = (
        sorted(p for p in target.glob("*.json") if p.name != "manifest.sha256.json")
        if target.is_dir()
        else [target]
    )
    table = Table(title="Cali 2027 Pre-Flight Static Compatibility Check")
    table.add_column("Contract")
    table.add_column("Severity")
    table.add_column("Code")
    table.add_column("Location")
    table.add_column("Message")

    total_findings = 0
    for p in paths:
        contract = load_contract(p)
        findings = preflight_lint(contract)
        if not findings:
            table.add_row(contract.id, "OK", "CLEAN", "-", "No static 2027 incompatibilities found.")
        for f in findings:
            total_findings += 1
            table.add_row(contract.id, f.severity, f.code, f.location, f.message)

    console.print(table)
    console.print(f"Checked {len(paths)} contract(s); {total_findings} finding(s).")


@app.command("validate-fdr")
def validate_fdr(
    trials: int = typer.Option(200, help="Number of Monte Carlo null simulation trials."),
    jitter_rate: float = typer.Option(0.20, help="Identical stochastic failure rate on M_A and M_B."),
    candidates_per_trial: int = typer.Option(25, help="Stage-1 promoted candidates per trial."),
    confirm_k: int = typer.Option(12, help="Fresh Stage-2 paired replicates per candidate."),
    fdr_alpha: float = typer.Option(0.05, help="Target Benjamini-Hochberg FDR level."),
    seed: int = typer.Option(7, help="Random seed."),
) -> None:
    """Empirically verify sample-split McNemar + BH FDR <= alpha under identical noisy models."""
    rng = random.Random(seed)
    false_discovery_trials = 0
    total_confirmed_false = 0
    total_futility_saved = 0

    for t in range(trials):
        results = []
        for c in range(candidates_per_trial):
            # Sample-split fresh outcomes drawn from IDENTICAL Bernoulli(1 - jitter_rate) models
            outcomes = [
                (rng.random() >= jitter_rate, rng.random() >= jitter_rate)
                for _ in range(confirm_k)
            ]
            res = confirm_from_paired_outcomes(
                candidate_id=f"t{t}_c{c}",
                coverage_cell=f"cell_{c}",
                failure_class="TOOL_OMISSION_FLIP",
                outcomes=outcomes,
                pilot_k=4,
            )
            if res.stopped_early_futility:
                total_futility_saved += confirm_k - res.n_replicates
            results.append(res)

        fdr_out = apply_bh_fdr(results, fdr_alpha=fdr_alpha, min_regression_count=3)
        n_false = sum(1 for r in fdr_out if r.confirmed)
        total_confirmed_false += n_false
        if n_false > 0:
            false_discovery_trials += 1

    emp_fdr = false_discovery_trials / max(1, trials)
    console.print(
        f"[bold]Monte Carlo Null FDR Calibration[/bold] "
        f"(trials={trials}, jitter={jitter_rate:.2f}, K={confirm_k}, alpha={fdr_alpha})"
    )
    console.print(f"  Empirical FWER / Null FDR: [cyan]{emp_fdr:.4f}[/cyan] (target <= {fdr_alpha})")
    console.print(f"  Total false positives across {trials * candidates_per_trial} tests: {total_confirmed_false}")
    console.print(f"  Replicates saved by 0/4 early futility stop: {total_futility_saved}")
    if emp_fdr > fdr_alpha + 0.02:
        raise typer.Exit(code=1)


@app.command()
def killtest(
    benchmarks: Path = typer.Option(
        Path("benchmarks/killtest_mcp_v1"), help="Directory of sealed MCP benchmark contracts."
    ),
    mode: str = typer.Option("synthetic", help="Backend mode: 'synthetic' or 'openai'."),
    base_url: str = typer.Option("http://127.0.0.1:8000/v1", help="Base model OpenAI-compat URL."),
    base_model: str = typer.Option("Qwen/Qwen3-32B", help="Baseline model ID (M_A)."),
    cand_url: str = typer.Option("http://127.0.0.1:8001/v1", help="Candidate model OpenAI-compat URL."),
    cand_model: str = typer.Option("Qwen/Qwen3-32B-AWQ", help="Candidate model ID (M_B)."),
    gen_url: str = typer.Option("", help="Generator LLM URL for One-Shot baseline (defaults to base_url)."),
    gen_model: str = typer.Option("", help="Generator LLM model ID (defaults to base_model)."),
    decoding_mode: str = typer.Option("fsm_constrained", help="unconstrained | fsm_constrained"),
    budget_tokens: int = typer.Option(80_000, help="Matched total token budget per contract."),
    max_usd: float = typer.Option(2.0, help="Hard USD circuit breaker per contract."),
    confirm_k: int = typer.Option(12, help="Fresh Stage-2 replicates per deduped candidate."),
    out: Path = typer.Option(Path("runs/killtest"), help="Output directory for JSON/MD report."),
    seed: int = typer.Option(42, help="Random seed."),
) -> None:
    """Run the 48-hour matched-budget kill-test: Cali-Coverage vs. One-Shot-LLM-Generator."""
    contracts = verify_benchmark_manifest(benchmarks)
    contract_map = {c.id: c for c in contracts}

    if mode == "synthetic":
        base_backend = SyntheticQuantBackend(
            name=f"{base_model} [synthetic-bf16]",
            contracts=contract_map,
            profile=SyntheticProfile(base_jitter=0.01),
            rng_seed=seed,
        )
        cand_backend = SyntheticQuantBackend(
            name=f"{cand_model} [synthetic-awq-int4]",
            contracts=contract_map,
            profile=SyntheticProfile(
                base_jitter=0.01,
                omission_prob_under_hedge=0.72,
                enum_corrupt_prob_under_distractor=0.68,
                tool_return_trap_prob=0.80,
                warm_cache_drift_prob=0.75,
                truncation_threshold_tokens=320,
                legacy_cot_refusal_prob=0.85,
            ),
            rng_seed=seed + 1,
        )
        gen_backend = base_backend
    elif mode == "openai":
        api_key = os.environ.get("CALI_API_KEY", os.environ.get("OPENAI_API_KEY", "EMPTY"))
        base_backend = OpenAICompatBackend(
            base_url=base_url,
            model=base_model,
            api_key=api_key,
            capabilities=AdapterCapabilities(supports_fsm_strict=True),
        )
        cand_backend = OpenAICompatBackend(
            base_url=cand_url,
            model=cand_model,
            api_key=api_key,
            capabilities=AdapterCapabilities(supports_fsm_strict=True),
        )
        gen_backend = OpenAICompatBackend(
            base_url=gen_url or base_url,
            model=gen_model or base_model,
            api_key=api_key,
            capabilities=AdapterCapabilities(supports_fsm_strict=False),
        )
    else:
        raise typer.BadParameter("mode must be 'synthetic' or 'openai'")

    report = run_killtest(
        contracts=contracts,
        base_backend=base_backend,
        cand_backend=cand_backend,
        gen_backend=gen_backend,
        mode=mode,
        decoding_mode=decoding_mode,
        budget_tokens_per_contract=budget_tokens,
        max_usd_per_contract=max_usd,
        confirm_k=confirm_k,
        rng_seed=seed,
    )
    json_path, md_path = write_killtest_artifacts(report, out)

    s = report.summary
    console.print(f"\n[bold green]Verdict: {s['verdict']}[/bold green]")
    console.print(f"{s['rationale']}\n")
    console.print(f"JSON report: {json_path}")
    console.print(f"Markdown report: {md_path}")


if __name__ == "__main__":
    app()
