"""Monte Carlo validation of sample-split McNemar + BH FDR <= 0.05 and aGRAPA e-process."""

from __future__ import annotations

import random

from cali.stats import (
    ContractEProcess,
    apply_bh_fdr,
    confirm_from_paired_outcomes,
    minimum_detectable_rate,
    upper_confidence_bound,
)


def test_empirical_null_fdr_strictly_controlled_under_heavy_jitter() -> None:
    """When M_A == M_B with 25% stochastic jitter, empirical null FDR must stay <= 0.05."""
    rng = random.Random(12345)
    trials = 250
    candidates_per_trial = 20
    jitter = 0.25
    confirm_k = 12

    false_discovery_trials = 0
    futility_aborts = 0

    for t in range(trials):
        results = []
        for c in range(candidates_per_trial):
            outcomes = [(rng.random() >= jitter, rng.random() >= jitter) for _ in range(confirm_k)]
            res = confirm_from_paired_outcomes(
                candidate_id=f"t{t}_c{c}",
                coverage_cell=f"cell_{c}",
                failure_class="TOOL_OMISSION_FLIP",
                outcomes=outcomes,
                pilot_k=4,
            )
            if res.stopped_early_futility:
                futility_aborts += 1
            results.append(res)
        fdr_out = apply_bh_fdr(results, fdr_alpha=0.05, min_regression_count=3)
        if any(r.confirmed for r in fdr_out):
            false_discovery_trials += 1

    emp_fdr = false_discovery_trials / trials
    assert emp_fdr <= 0.05, f"Null empirical FDR violated: {emp_fdr:.4f} > 0.05"
    assert futility_aborts > 0, "Expected 0/4 early futility stop to save budget under null"


def test_power_on_planted_real_regressions() -> None:
    """Strong planted regressions (M_A passes 99%, M_B fails 80%) are reliably confirmed."""
    rng = random.Random(99)
    results = []
    # 5 true regressions + 15 null candidates
    for i in range(5):
        outcomes = [(rng.random() >= 0.01, rng.random() >= 0.85) for _ in range(12)]
        results.append(
            confirm_from_paired_outcomes(f"true_{i}", f"cell_t{i}", "SEMANTIC_ARG_CORRUPTION", outcomes)
        )
    for i in range(15):
        outcomes = [(rng.random() >= 0.15, rng.random() >= 0.15) for _ in range(12)]
        results.append(
            confirm_from_paired_outcomes(f"null_{i}", f"cell_n{i}", "TOOL_OMISSION_FLIP", outcomes)
        )

    fdr_out = apply_bh_fdr(results, fdr_alpha=0.05, min_regression_count=3)
    true_confirmed = sum(1 for r in fdr_out if r.candidate_id.startswith("true_") and r.confirmed)
    null_confirmed = sum(1 for r in fdr_out if r.candidate_id.startswith("null_") and r.confirmed)
    assert true_confirmed >= 4
    assert null_confirmed == 0


def test_agrapa_eprocess_controls_null_and_rejects_high_regression_rate() -> None:
    # Under true rate p = 0.01 <= tau = 0.02, false rejection rate across 200 sequences <= 0.05
    rng = random.Random(2026)
    null_rejections = 0
    for _ in range(200):
        ep = ContractEProcess(tau=0.02, alpha=0.05)
        for _step in range(150):
            ep.update(rng.random() < 0.01)
        if ep.rejected_null:
            null_rejections += 1
    assert null_rejections / 200 <= 0.05

    # Under true rate p = 0.18 >> tau = 0.02, rejects quickly
    ep_alt = ContractEProcess(tau=0.02, alpha=0.05)
    for _step in range(120):
        ep_alt.update(rng.random() < 0.18)
    assert ep_alt.rejected_null

    # Honest UCB & MDE sanity
    assert upper_confidence_bound(0, 200, alpha=0.05) < 0.016
    assert minimum_detectable_rate(200, power=0.80) < 0.01
