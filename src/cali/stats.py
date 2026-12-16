"""Sample-Split Statistical Confirmer, Anytime-Valid aGRAPA E-Process & BH FDR Control."""

from __future__ import annotations

import math
from dataclasses import dataclass

from scipy import stats


@dataclass
class ContractEProcess:
    """Anytime-valid bounded aGRAPA e-process across sequentially fuzzed inputs.

    Tests H0: p_reg <= tau against H1: p_reg > tau, guaranteeing P_{H0}(sup_t E_t >= 1/alpha) <= alpha.
    """

    tau: float = 0.02
    alpha: float = 0.05
    e_value: float = 1.0
    max_e_value: float = 1.0
    n_obs: int = 0
    n_regressions: int = 0

    def update(self, is_regression: bool) -> float:
        """Observe a new independent input's regression indicator X_t in {0, 1}."""
        # Predictable betting fraction lambda_t computed strictly from past n_obs draws
        # Empirical Bayes shrinkage estimate of p_hat prevents extreme early bets
        prior_alpha = 0.5
        prior_beta = max(1.0, (1.0 - self.tau) / max(self.tau, 1e-4) * 0.5)
        p_hat = (self.n_regressions + prior_alpha) / (self.n_obs + prior_alpha + prior_beta)

        if p_hat <= self.tau:
            lam = 0.0
        else:
            # GRAPA/Kelly optimal bet for Bernoulli(p_hat) vs tau:
            # maximize E[log(1 + lam * (X - tau))] -> lam* = (p_hat - tau) / (tau * (1 - tau))
            lam_star = (p_hat - self.tau) / max(self.tau * (1.0 - self.tau), 1e-6)
            # Clip strictly below 1 / tau so multiplier 1 - lam * tau stays strictly positive
            lam_max = 0.5 / max(self.tau, 1e-4)
            lam = min(max(0.0, lam_star), lam_max)

        x = 1.0 if is_regression else 0.0
        factor = 1.0 + lam * (x - self.tau)
        self.e_value *= max(factor, 1e-12)
        self.max_e_value = max(self.max_e_value, self.e_value)
        self.n_obs += 1
        if is_regression:
            self.n_regressions += 1
        return self.e_value

    @property
    def threshold(self) -> float:
        return 1.0 / self.alpha

    @property
    def rejected_null(self) -> bool:
        return self.max_e_value >= self.threshold


def upper_confidence_bound(k: int, n: int, alpha: float = 0.05) -> float:
    """Exact one-sided Clopper-Pearson upper confidence bound on true regression rate."""
    if n <= 0:
        return 1.0
    if k >= n:
        return 1.0
    return float(stats.beta.ppf(1.0 - alpha, k + 1, n - k))


def minimum_detectable_rate(n: int, alpha: float = 0.05, power: float = 0.80) -> float:
    """Minimum true regression rate detectable with given power when observing >=1 hit in n draws."""
    if n <= 0:
        return 1.0
    # P(X >= 1) = 1 - (1 - p)^n >= power  =>  p >= 1 - (1 - power)^(1/n)
    return float(1.0 - (1.0 - power) ** (1.0 / n))


@dataclass(frozen=True)
class ConfirmationResult:
    candidate_id: str
    coverage_cell: str
    failure_class: str
    n_replicates: int
    n_regressions: int  # Discordant pairs: M_A passed, M_B failed
    n_leapfrogs: int  # Discordant pairs: M_A failed, M_B passed
    p_value: float
    stopped_early_futility: bool
    bh_q_value: float = 1.0
    confirmed: bool = False


def exact_mcnemar_one_sided_pvalue(n_regressions: int, n_leapfrogs: int) -> float:
    """Exact one-sided McNemar test for H0: P(A pass, B fail) <= P(A fail, B pass).

    Controls Type-I error <= alpha for ANY unknown base jitter rate under exchangeability (M_A == M_B).
    """
    discordant = n_regressions + n_leapfrogs
    if discordant == 0:
        return 1.0
    return float(stats.binomtest(n_regressions, discordant, p=0.5, alternative="greater").pvalue)


def confirm_from_paired_outcomes(
    candidate_id: str,
    coverage_cell: str,
    failure_class: str,
    outcomes: list[tuple[bool, bool]],
    *,
    pilot_k: int = 4,
) -> ConfirmationResult:
    """Compute sample-split confirmation result from fresh paired (a_passed, b_passed) outcomes.

    Note: Stage-1 screening draw MUST NOT be included in `outcomes`.
    If the first `pilot_k` fresh draws contain 0 regressions, stops early for futility.
    """
    n_reg = 0
    n_leap = 0
    used = 0
    stopped_early = False

    for idx, (a_pass, b_pass) in enumerate(outcomes, start=1):
        used = idx
        if a_pass and not b_pass:
            n_reg += 1
        elif (not a_pass) and b_pass:
            n_leap += 1

        if idx == pilot_k and n_reg == 0:
            stopped_early = True
            break

    p_val = 1.0 if stopped_early else exact_mcnemar_one_sided_pvalue(n_reg, n_leap)
    return ConfirmationResult(
        candidate_id=candidate_id,
        coverage_cell=coverage_cell,
        failure_class=failure_class,
        n_replicates=used,
        n_regressions=n_reg,
        n_leapfrogs=n_leap,
        p_value=p_val,
        stopped_early_futility=stopped_early,
    )


def apply_bh_fdr(
    results: list[ConfirmationResult],
    *,
    fdr_alpha: float = 0.05,
    min_regression_count: int = 3,
) -> list[ConfirmationResult]:
    """Apply Benjamini-Hochberg FDR control across all Stage-2 tested candidates."""
    m = len(results)
    if m == 0:
        return []

    indexed = sorted(enumerate(results), key=lambda pair: pair[1].p_value)
    raw_q = [1.0] * m
    running_min = 1.0

    for rank_idx in range(m - 1, -1, -1):
        orig_idx, res = indexed[rank_idx]
        rank = rank_idx + 1
        q = min(running_min, (res.p_value * m) / rank)
        q = min(1.0, max(0.0, q))
        running_min = q
        raw_q[orig_idx] = q

    updated: list[ConfirmationResult] = []
    for orig_idx, res in enumerate(results):
        q = raw_q[orig_idx]
        is_confirmed = (
            (not res.stopped_early_futility)
            and q <= fdr_alpha
            and res.n_regressions >= min_regression_count
        )
        updated.append(
            ConfirmationResult(
                candidate_id=res.candidate_id,
                coverage_cell=res.coverage_cell,
                failure_class=res.failure_class,
                n_replicates=res.n_replicates,
                n_regressions=res.n_regressions,
                n_leapfrogs=res.n_leapfrogs,
                p_value=res.p_value,
                stopped_early_futility=res.stopped_early_futility,
                bh_q_value=q,
                confirmed=is_confirmed,
            )
        )
    return updated


def wilson_interval(k: int, n: int, z: float = 1.959963984540054) -> tuple[float, float]:
    """Two-sided 95% Wilson score interval for proportions."""
    if n <= 0:
        return (0.0, 1.0)
    p = k / n
    denom = 1.0 + (z * z) / n
    center = (p + (z * z) / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * n)) / n)) / denom
    return (max(0.0, center - half), min(1.0, center + half))
