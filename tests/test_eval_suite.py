"""End-to-end tests for RQ1 multi-baseline study, UCB1 scheduler, checkpoint resume, RQ2 null-FDR, and RQ4 ddmin."""

from __future__ import annotations

from pathlib import Path

from cali.baselines import _extract_json_array
from cali.calibrate import load_benchmark_contracts
from cali.coverage import CoverageTracker
from cali.eval_suite import (
    paired_wilcoxon_and_bootstrap,
    run_multi_baseline_study,
    run_null_fdr_study,
    write_null_fdr_artifacts,
    write_study_artifacts,
)
from cali.runner import SyntheticProfile, SyntheticQuantBackend

MIGDEV_DIR = Path(__file__).resolve().parents[1] / "benchmarks" / "migbench_v1" / "dev"


def test_oneshot_json_extractor_handles_array_and_wrapped_object() -> None:
    raw_arr = '[{"user_prompt": "Refund order 1", "expected_tool": "issue_refund"}]'
    assert len(_extract_json_array(raw_arr)) == 1

    fenced = '```json\n{"cases": [{"user_prompt": "A"}, {"user_prompt": "B"}]}\n```'
    parsed = _extract_json_array(fenced)
    assert len(parsed) == 2
    assert parsed[1]["user_prompt"] == "B"

    wrapped_other = '{"items": [{"user_prompt": "C"}]}'
    assert _extract_json_array(wrapped_other)[0]["user_prompt"] == "C"

    assert _extract_json_array("not json at all") == []


def test_ucb1_coverage_scheduler_guarantees_breadth_and_deprioritizes_zero_yield_prior() -> None:
    contract = load_benchmark_contracts(MIGDEV_DIR)[0]
    # Fresh prior: first 5 picks must cover all 5 distinct surfaces
    tracker = CoverageTracker(contract=contract)
    first_five_surfaces = []
    for _ in range(5):
        cell = tracker.select_next_cell()
        first_five_surfaces.append(cell.surface)
        tracker.record_execution(cell.cell_id, stage1_hit=False)
    assert set(first_five_surfaces) == {
        "prose",
        "budget_pressure",
        "tool_return",
        "cache_state",
        "legacy_prompt",
    }

    # With a 0/6 zero-yield prior on legacy_prompt, Phase 1 skips legacy_prompt in initial 4 probes
    adapted = CoverageTracker(
        contract=contract,
        surface_prior={"legacy_prompt": (0, 6), "prose": (5, 20), "budget_pressure": (2, 8)},
    )
    first_four = []
    for _ in range(4):
        cell = adapted.select_next_cell()
        first_four.append(cell.surface)
        adapted.record_execution(cell.cell_id, stage1_hit=False)
    assert "legacy_prompt" not in first_four


def test_paired_wilcoxon_and_bootstrap_stats() -> None:
    res = paired_wilcoxon_and_bootstrap(
        ref_counts=[5, 4, 6, 5, 4, 7, 5, 6, 4, 5],
        base_counts=[1, 1, 2, 1, 0, 2, 1, 1, 1, 1],
        reference_method="Cali",
        baseline_method="One-Shot-LLM",
    )
    assert res.mean_diff_bugs > 3.0
    assert res.bootstrap_ci95_low > 2.5
    assert res.wilcoxon_p_value < 0.01

    zero = paired_wilcoxon_and_bootstrap(
        ref_counts=[1, 1, 1],
        base_counts=[1, 1, 1],
        reference_method="A",
        baseline_method="B",
    )
    assert zero.mean_diff_bugs == 0.0
    assert zero.wilcoxon_p_value == 1.0


def test_rq1_multi_baseline_study_checkpoint_resume_and_rq4_ddmin_latex_e2e(tmp_path: Path) -> None:
    contracts = load_benchmark_contracts(MIGDEV_DIR)[:4]
    cmap = {c.id: c for c in contracts}

    base = SyntheticQuantBackend(
        "qwen3-bf16",
        cmap,
        SyntheticProfile(base_jitter=0.01, cost_per_1m_in=2.0, cost_per_1m_out=10.0),
        rng_seed=10,
    )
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
            cost_per_1m_in=0.10,
            cost_per_1m_out=0.50,
        ),
        rng_seed=11,
    )

    ckpt = tmp_path / "rq1" / "checkpoint.json"
    # Phase 1: run first 2 contracts with checkpointing enabled
    partial = run_multi_baseline_study(
        contracts=contracts[:2],
        base_backend=base,
        cand_backend=cand,
        oneshot_gen_backend=base,
        hybrid_gen_backend=cand,
        mode="synthetic",
        budget_tokens_per_contract=60_000,
        confirm_k=8,
        checkpoint_path=ckpt,
        resume=False,
        verbose=False,
    )
    assert ckpt.exists()
    assert len(partial.contracts) == 2

    # Phase 2: resume across all 4 contracts + run RQ4 ddmin
    report = run_multi_baseline_study(
        contracts=contracts,
        base_backend=base,
        cand_backend=cand,
        oneshot_gen_backend=base,
        hybrid_gen_backend=cand,
        mode="synthetic",
        budget_tokens_per_contract=60_000,
        confirm_k=8,
        enable_rq4_ddmin=True,
        checkpoint_path=ckpt,
        resume=True,
        verbose=False,
    )
    assert len(report.contracts) == 4
    assert len(report.summaries) == 5
    by_method = {s.method: s for s in report.summaries}
    assert "Cali" in by_method
    assert "Cali-ProseOnly" in by_method
    assert by_method["Cali"].confirmed_non_prose >= 6
    assert by_method["Cali-ProseOnly"].confirmed_non_prose == 0
    assert by_method["One-Shot-LLM"].confirmed_non_prose == 0
    assert by_method["Random-Schema"].confirmed_non_prose == 0
    assert by_method["Cali"].confirmed_total > by_method["Static-Eval"].confirmed_total
    assert by_method["Cali"].confirmed_total > by_method["Random-Schema"].confirmed_total
    assert by_method["Cali"].confirmed_total > by_method["One-Shot-LLM"].confirmed_total
    assert by_method["Cali"].distinct_failure_classes > by_method["One-Shot-LLM"].distinct_failure_classes
    assert by_method["Cali"].mean_coverage_pct > by_method["One-Shot-LLM"].mean_coverage_pct

    assert len(report.paired_comparisons) == 4
    assert all(pc.reference_method == "Cali" for pc in report.paired_comparisons)

    assert report.rq4_shrink is not None
    assert report.rq4_shrink.method == "Cali"
    assert report.rq4_shrink.bugs_shrunk == by_method["Cali"].confirmed_total
    assert report.rq4_shrink.reconfirm_rate_pct > 50.0

    jp, mp, tp = write_study_artifacts(report, tmp_path / "rq1")
    assert jp.exists() and mp.exists() and tp.exists()
    tex = tp.read_text(encoding="utf-8")
    assert r"\begin{table}[t]" in tex
    assert r"\textbf{Cali}" in tex
    assert r"\label{tab:rq4-ddmin}" in tex


def test_rq2_null_fdr_study_controls_false_positives_under_heavy_jitter(tmp_path: Path) -> None:
    contracts = load_benchmark_contracts(MIGDEV_DIR)[:5]
    cmap = {c.id: c for c in contracts}

    ma = SyntheticQuantBackend("same-noisy", cmap, SyntheticProfile(base_jitter=0.18), rng_seed=31)
    mb = SyntheticQuantBackend("same-noisy", cmap, SyntheticProfile(base_jitter=0.18), rng_seed=32)

    rep = run_null_fdr_study(
        contracts=contracts,
        model_a=ma,
        model_b=mb,
        mode="synthetic",
        budget_tokens_per_contract=30_000,
        confirm_k=10,
    )
    assert rep.naive_n1_false_alarms > 0
    assert rep.cali_confirmed_false_positives == 0
    assert rep.cali_empirical_fdr == 0.0
    assert rep.confirm_savings_vs_k50_pct > 50.0

    jp, mp = write_null_fdr_artifacts(rep, tmp_path / "rq2")
    assert jp.exists() and mp.exists()
    assert "Empirical Null FDR" in mp.read_text(encoding="utf-8")
