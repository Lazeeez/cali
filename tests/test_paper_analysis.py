"""Unit tests for the read-only paper analysis & Observatory data generator."""

from __future__ import annotations

import importlib.util
import shutil
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = REPO_ROOT / "scripts" / "analyze_paper_results.py"


def _load_analyzer():
    spec = importlib.util.spec_from_file_location("analyze_paper_results", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_paper_analyzer_computes_pairwise_stats_and_latex() -> None:
    mod = _load_analyzer()
    fake_study = {
        "base_model": "gpt-4.1",
        "cand_model": "gpt-6-luna",
        "decoding_mode": "fsm_constrained",
        "budget_tokens_per_contract": 35000,
        "contracts": ["c1", "c2", "c3", "c4", "c5", "c6"],
        "methods": ["Static-Eval", "One-Shot-LLM", "Cali-ProseOnly", "Cali"],
        "per_method_results": {
            "Static-Eval": [
                {"contract_id": f"c{i}", "unique_confirmed_prose": 0, "unique_confirmed_non_prose": 0}
                for i in range(1, 7)
            ],
            "One-Shot-LLM": [
                {"contract_id": f"c{i}", "unique_confirmed_prose": int(i <= 2), "unique_confirmed_non_prose": 0}
                for i in range(1, 7)
            ],
            "Cali-ProseOnly": [
                {"contract_id": f"c{i}", "unique_confirmed_prose": 1, "unique_confirmed_non_prose": 0}
                for i in range(1, 7)
            ],
            "Cali": [
                {
                    "contract_id": f"c{i}",
                    "unique_confirmed_prose": 0,
                    "unique_confirmed_non_prose": 1,
                    "confirmed_bugs": [
                        {
                            "case_id": f"af_{i}",
                            "origin_surface": "budget_pressure",
                            "mutator": "tight_cliff",
                            "failure_class": "TOOL_SELECTION_DRIFT",
                            "detail": "Dropped triage",
                            "replicates": 10,
                            "regressions": 8,
                            "bh_q_value": 0.008,
                            "response_a": {"tool_calls": [{"name": "escalate"}]},
                            "response_b": {"tool_calls": [{"name": "lookup"}]},
                        }
                    ],
                }
                for i in range(1, 7)
            ],
        },
        "summaries": [
            {
                "method": "Static-Eval",
                "total_tokens": 10000,
                "total_usd": 0.05,
                "confirmed_functional": 0,
                "confirmed_sla": 0,
                "confirmed_non_prose": 0,
                "confirmed_total": 0,
                "bugs_per_usd": 0.0,
                "mean_coverage_pct": 18.0,
            },
            {
                "method": "One-Shot-LLM",
                "total_tokens": 60000,
                "total_usd": 0.40,
                "confirmed_functional": 2,
                "confirmed_sla": 0,
                "confirmed_non_prose": 0,
                "confirmed_total": 2,
                "bugs_per_usd": 5.0,
                "mean_coverage_pct": 42.0,
            },
            {
                "method": "Cali-ProseOnly",
                "total_tokens": 60000,
                "total_usd": 0.25,
                "confirmed_functional": 6,
                "confirmed_sla": 0,
                "confirmed_non_prose": 0,
                "confirmed_total": 6,
                "bugs_per_usd": 24.0,
                "mean_coverage_pct": 45.0,
            },
            {
                "method": "Cali",
                "total_tokens": 60000,
                "total_usd": 0.24,
                "confirmed_functional": 6,
                "confirmed_sla": 0,
                "confirmed_non_prose": 6,
                "confirmed_total": 6,
                "bugs_per_usd": 25.0,
                "mean_coverage_pct": 90.0,
            },
        ],
        "rq4_shrink": {
            "method": "Cali",
            "bugs_shrunk": 6,
            "mean_reduction_pct": 12.5,
            "reconfirm_rate_pct": 100.0,
            "total_shrink_tokens": 12000,
        },
    }

    res = mod.compute_regime_analysis(fake_study, "Regime Test")
    assert res["union_cali_contracts_count"] == 6
    assert len(res["non_prose_bugs"]) == 6
    prose_vs_static = next(
        p
        for p in res["pairwise"]
        if p["metric"] == "total_bugs"
        and p["reference"] == "Cali-ProseOnly"
        and p["baseline"] == "Static-Eval"
    )
    assert prose_vs_static["wilcoxon_p"] < 0.05

    np_vs_oneshot = next(
        p
        for p in res["pairwise"]
        if p["metric"] == "non_prose_bugs" and p["baseline"] == "One-Shot-LLM"
    )
    assert np_vs_oneshot["ref_total"] == 6 and np_vs_oneshot["base_total"] == 0
    assert np_vs_oneshot["wilcoxon_p"] < 0.05

    tex = mod.render_combined_latex(
        res,
        res,
        {
            "contracts_tested": 30,
            "total_stage1_cases": 545,
            "naive_n1_false_alarms": 6,
            "naive_n1_false_alarm_rate": 0.011,
            "cali_confirmed_false_positives": 0,
            "cali_empirical_fdr": 0.0,
            "futility_aborted": 4,
            "deduped_candidates_tested": 6,
            "confirm_savings_vs_k50_pct": 88.0,
            "total_usd": 0.1128,
        },
    )
    assert r"\label{tab:rq1-combined}" in tex
    assert r"\label{tab:rq2-null-fdr}" in tex
    assert r"\label{tab:rq4-ddmin-test30}" in tex


def test_holm_adjustment_counts_mirrored_pairs_once() -> None:
    mod = _load_analyzer()
    rows = [
        {"metric": "total", "reference": "A", "baseline": "B", "wilcoxon_p": 0.01},
        {"metric": "total", "reference": "B", "baseline": "A", "wilcoxon_p": 0.01},
        {"metric": "total", "reference": "A", "baseline": "C", "wilcoxon_p": 0.02},
        {"metric": "other", "reference": "A", "baseline": "C", "wilcoxon_p": 0.90},
    ]
    assert mod.holm_adjusted(rows) == [0.03, 0.03, 0.04, 0.9]
    assert abs(mod.zero_event_upper_bound(30) - 0.095) < 0.001


def test_published_tables_match_the_raw_runs(tmp_path) -> None:
    """The committed tables must be exactly what the committed raw results give."""
    for folder in ("runs", "benchmarks"):
        shutil.copytree(REPO_ROOT / folder, tmp_path / folder)
    for folder in ("docs", "web/src/data"):
        (tmp_path / folder).mkdir(parents=True)
    _load_analyzer().generate_all_artifacts(tmp_path)
    for name in ("docs/paper_tables_combined.tex", "docs/research_findings.md", "web/src/data/observatoryData.json"):
        assert (tmp_path / name).read_text(encoding="utf-8") == (REPO_ROOT / name).read_text(encoding="utf-8"), name
