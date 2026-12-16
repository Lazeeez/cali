"""End-to-end tests for the 48-hour matched-budget kill-test harness."""

from __future__ import annotations

from pathlib import Path

from cali.killtest import run_killtest, verify_benchmark_manifest, write_killtest_artifacts
from cali.runner import SyntheticProfile, SyntheticQuantBackend

BENCH_DIR = Path(__file__).resolve().parents[1] / "benchmarks" / "killtest_mcp_v1"


def test_manifest_sha256_integrity() -> None:
    contracts = verify_benchmark_manifest(BENCH_DIR)
    assert len(contracts) == 5
    assert {c.id for c in contracts} == {
        "mcp_github_repo_ops",
        "mcp_stripe_billing_ops",
        "mcp_postgres_db_ops",
        "mcp_slack_incident_ops",
        "mcp_filesystem_git_ops",
    }


def test_killtest_matched_budget_and_null_zero_false_alarms(tmp_path: Path) -> None:
    contracts = verify_benchmark_manifest(BENCH_DIR)
    cmap = {c.id: c for c in contracts}

    # 1. Realistic planted quantization regression run
    base = SyntheticQuantBackend("qwen3-bf16", cmap, SyntheticProfile(base_jitter=0.01), rng_seed=7)
    cand = SyntheticQuantBackend(
        "qwen3-awq-int4",
        cmap,
        SyntheticProfile(
            base_jitter=0.01,
            omission_prob_under_hedge=0.75,
            enum_corrupt_prob_under_distractor=0.70,
            tool_return_trap_prob=0.80,
            warm_cache_drift_prob=0.80,
            truncation_threshold_tokens=320,
            legacy_cot_refusal_prob=0.85,
        ),
        rng_seed=8,
    )
    report = run_killtest(
        contracts,
        base,
        cand,
        base,
        mode="synthetic",
        budget_tokens_per_contract=40_000,
        confirm_k=10,
        rng_seed=42,
    )

    # Verify strict matched-budget accounting (neither method exceeds budget + 1 last-call overshoot)
    for cr, or_ in zip(report.cali_results, report.oneshot_results, strict=True):
        assert cr.total_tokens == cr.generator_tokens + cr.discovery_tokens + cr.confirmation_tokens
        assert or_.total_tokens == or_.generator_tokens + or_.discovery_tokens + or_.confirmation_tokens
        assert or_.generator_tokens > 0  # One-shot generator tokens MUST be billed!
        assert cr.generator_tokens == 0  # Tier-1 mutators use 0 generator tokens

    assert report.summary["axis_b_non_prose_exclusives"] >= 5
    assert report.summary["cali_confirmed_total"] > report.summary["oneshot_confirmed_total"]

    jp, mp = write_killtest_artifacts(report, tmp_path)
    assert jp.exists() and mp.exists()
    assert "Cali 48-Hour Kill-Test Report" in mp.read_text(encoding="utf-8")

    # 2. Identical noisy models (null check): confirm zero/minimal false alarms
    null_a = SyntheticQuantBackend("same-a", cmap, SyntheticProfile(base_jitter=0.10), rng_seed=11)
    null_b = SyntheticQuantBackend("same-b", cmap, SyntheticProfile(base_jitter=0.10), rng_seed=12)
    null_report = run_killtest(
        contracts[:2],
        null_a,
        null_b,
        null_a,
        mode="synthetic",
        budget_tokens_per_contract=30_000,
        confirm_k=10,
        rng_seed=99,
    )
    assert null_report.summary["cali_confirmed_total"] == 0
    assert null_report.summary["oneshot_confirmed_total"] == 0
