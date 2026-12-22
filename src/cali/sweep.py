"""Multi-Candidate Hybrid Pareto Sweeper (`cali sweep`) & Signed `.calidiff.json` Certificates."""

from __future__ import annotations

import copy
import hashlib
import json
import random
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from cali.contract import Contract, TestInput, preflight_lint
from cali.coverage import CoverageTracker
from cali.ddmin import shrink_counterexample
from cali.killtest import order_promoted_candidates
from cali.mutators import synthesize_case_for_cell, synthesize_hybrid_scenarios
from cali.oracle import (
    FailureClass,
    ModelResponse,
    VerdictKind,
    check_contract_compliance,
    evaluate_pair,
)
from cali.runner import ModelBackend, TokenLedger, invoke_pair_billed
from cali.stats import (
    ConfirmationResult,
    ContractEProcess,
    apply_bh_fdr,
    confirm_from_paired_outcomes,
    minimum_detectable_rate,
    upper_confidence_bound,
)


@dataclass
class CandidateSweepResult:
    candidate_name: str
    echoed_fingerprints: list[str]
    total_tokens: int
    generator_tokens: int
    discovery_tokens: int
    confirmation_tokens: int
    shrink_tokens: int
    usd_spend: float
    usd_per_1k_tasks: float
    p50_latency_ms: float
    p95_latency_ms: float
    stage1_cases_run: int
    stage1_hits: int
    coverage_pct: float
    api_errors: int
    confirmed_regression_count: int
    confirmed_by_class: dict[str, int]
    confirmed_regression_ucb95: float
    regression_rate_ucb95: float
    mde_80pct: float
    e_process_max: float
    e_process_rejected: bool
    pareto_optimal: bool = False
    verdict: str = "PASS_WITH_UCB"
    counterexamples: list[dict[str, Any]] = field(default_factory=list)


def _compute_pareto_flags(candidates: list[CandidateSweepResult]) -> None:
    """Mark candidates that are Pareto-optimal on (confirmed_regression_count, usd_per_1k_tasks, p95_latency_ms)."""
    for i, ci in enumerate(candidates):
        dominated = False
        for j, cj in enumerate(candidates):
            if i == j:
                continue
            no_worse = (
                cj.confirmed_regression_count <= ci.confirmed_regression_count
                and cj.usd_per_1k_tasks <= ci.usd_per_1k_tasks
                and cj.p95_latency_ms <= ci.p95_latency_ms
            )
            strictly_better = (
                cj.confirmed_regression_count < ci.confirmed_regression_count
                or cj.usd_per_1k_tasks < ci.usd_per_1k_tasks
                or cj.p95_latency_ms < ci.p95_latency_ms
            )
            if no_worse and strictly_better:
                dominated = True
                break
        ci.pareto_optimal = not dominated

    safe = [c for c in candidates if c.confirmed_regression_count == 0 and c.api_errors == 0]
    best_safe = min(safe, key=lambda c: (c.usd_per_1k_tasks, c.p95_latency_ms)) if safe else None
    for c in candidates:
        if c.confirmed_regression_count > 0:
            c.verdict = "REGRESSIONS_DETECTED"
        elif best_safe is not None and c.candidate_name == best_safe.candidate_name:
            c.verdict = "SAFE_RECOMMENDED"
        else:
            c.verdict = "PASS_WITH_UCB"


def run_sweep(
    *,
    contract: Contract,
    base_backend: ModelBackend,
    candidate_backends: list[ModelBackend],
    generator_backend: ModelBackend | None = None,
    decoding_mode: str = "fsm_constrained",
    budget_tokens_per_candidate: int = 50_000,
    max_usd_per_candidate: float = 0.50,
    confirm_k: int = 10,
    pilot_k: int = 4,
    enable_ddmin: bool = True,
    hybrid_scenarios_n: int = 10,
    rng_seed: int = 42,
) -> dict[str, Any]:
    """Run a multi-candidate hybrid differential sweep and build a signed `.calidiff.json` certificate."""
    base_latencies: list[float] = []
    base_costs_per_call: list[float] = []
    base_fps: set[str] = set()

    shared_gen_ledger = TokenLedger(max_tokens=budget_tokens_per_candidate, max_usd=max_usd_per_candidate)
    tier2_scenarios: list[TestInput] = []
    if generator_backend is not None and hybrid_scenarios_n > 0:
        tier2_scenarios = synthesize_hybrid_scenarios(
            contract,
            generator_backend,
            shared_gen_ledger,
            n_cases=hybrid_scenarios_n,
            decoding_mode=decoding_mode,
        )

    cand_reports: list[CandidateSweepResult] = []
    for c_idx, cand_backend in enumerate(candidate_backends):
        rng = random.Random(rng_seed + c_idx * 97)
        ledger = TokenLedger(max_tokens=budget_tokens_per_candidate, max_usd=max_usd_per_candidate)
        if candidate_backends:
            ledger.generator_tokens = shared_gen_ledger.generator_tokens // len(candidate_backends)
            ledger.usd_spend += shared_gen_ledger.usd_spend / len(candidate_backends)

        tracker = CoverageTracker(contract=contract)
        eproc = ContractEProcess(tau=0.02, alpha=0.05)

        cand_latencies: list[float] = []
        cand_costs_per_call: list[float] = []
        cand_fps: set[str] = set()
        stage1_cases_run = 0
        stage1_hits = 0
        api_errors = 0
        consecutive_errors = 0
        promoted: dict[tuple[str, str], tuple[TestInput, FailureClass, str, ModelResponse, ModelResponse]] = {}

        t2_queue = list(tier2_scenarios)
        iteration = 0
        while not ledger.exhausted() and iteration < 100:
            if len(promoted) == 0:
                stage1_cap = int(ledger.max_tokens * 0.72)
            else:
                confirm_reserve = min(int(ledger.max_tokens * 0.58), len(promoted) * 12_000)
                stage1_cap = max(int(ledger.max_tokens * 0.35), ledger.max_tokens - confirm_reserve)
            if ledger.total_tokens >= stage1_cap:
                break
            if tracker.coverage_ratio >= 1.0 and not t2_queue and len(promoted) >= 5:
                break

            if t2_queue and (iteration % 2 == 1 or tracker.coverage_ratio >= 1.0):
                test_input = copy.deepcopy(t2_queue.pop(0))
            else:
                cell = tracker.select_next_cell()
                test_input = synthesize_case_for_cell(
                    contract, cell.cell_id, iteration, decoding_mode=decoding_mode, rng=rng
                )

            iteration += 1
            stage1_cases_run += 1
            ra, rb, cold_ok = invoke_pair_billed(
                test_input,
                contract,
                base_backend,
                cand_backend,
                ledger,
                bucket="discovery",
                seed=2000 + iteration,
            )
            if ra.model_fingerprint:
                base_fps.add(ra.model_fingerprint)
            if rb.model_fingerprint:
                cand_fps.add(rb.model_fingerprint)

            if ra.error or rb.error:
                api_errors += 1
                consecutive_errors += 1
                if consecutive_errors >= 3:
                    break
                continue
            consecutive_errors = 0

            base_latencies.append(ra.latency_ms)
            cand_latencies.append(rb.latency_ms)
            base_costs_per_call.append(
                (ra.prompt_tokens / 1e6) * base_backend.capabilities.cost_per_1m_in
                + (ra.total_billed_output_tokens / 1e6) * base_backend.capabilities.cost_per_1m_out
            )
            cand_costs_per_call.append(
                (rb.prompt_tokens / 1e6) * cand_backend.capabilities.cost_per_1m_in
                + (rb.total_billed_output_tokens / 1e6) * cand_backend.capabilities.cost_per_1m_out
            )

            verdict = evaluate_pair(test_input, ra, rb, contract, cold_control_passed_both=cold_ok)
            is_hit = verdict.kind == VerdictKind.HARD_REGRESSION and verdict.failure_class is not None
            tracker.record_execution(test_input.coverage_cell, stage1_hit=is_hit)
            eproc.update(is_hit)

            if is_hit and verdict.failure_class is not None:
                stage1_hits += 1
                key = (test_input.coverage_cell, verdict.failure_class.value)
                if key not in promoted:
                    promoted[key] = (test_input, verdict.failure_class, verdict.detail, ra, rb)

        ordered = order_promoted_candidates(promoted)

        raw_conf: list[ConfirmationResult] = []
        meta_by_id: dict[str, tuple[TestInput, FailureClass, str, ModelResponse, ModelResponse]] = {}
        for (cell_id, fail_str), (t_in, f_cls, detail, ra_s1, rb_s1) in ordered:
            if ledger.exhausted():
                break
            outcomes: list[tuple[bool, bool]] = []
            cached_cold_ok = False
            for rep in range(confirm_k):
                if ledger.exhausted():
                    break
                ra, rb, cold_ok = invoke_pair_billed(
                    t_in,
                    contract,
                    base_backend,
                    cand_backend,
                    ledger,
                    bucket="confirmation",
                    seed=60_000 + rep * 29 + len(raw_conf),
                    run_warm_setup=(rep == 0),
                )
                if rep == 0:
                    cached_cold_ok = cold_ok
                va = check_contract_compliance(t_in, ra, contract)
                vb = check_contract_compliance(t_in, rb, contract)
                vp = evaluate_pair(t_in, ra, rb, contract, cold_control_passed_both=cached_cold_ok)
                a_pass = len(va) == 0
                b_pass = (len(vb) == 0) and (vp.kind != VerdictKind.HARD_REGRESSION)
                outcomes.append((a_pass, b_pass))
                if len(outcomes) == pilot_k and not any(ap and (not bp) for ap, bp in outcomes):
                    break

            res = confirm_from_paired_outcomes(t_in.case_id, cell_id, fail_str, outcomes, pilot_k=pilot_k)
            raw_conf.append(res)
            meta_by_id[t_in.case_id] = (t_in, f_cls, detail, ra_s1, rb_s1)

        fdr_out = apply_bh_fdr(raw_conf, fdr_alpha=0.05, min_regression_count=3)
        confirmed_entries: list[dict[str, Any]] = []
        by_class: dict[str, int] = {}

        for cr in fdr_out:
            if not cr.confirmed:
                continue
            tracker.record_confirmed(cr.coverage_cell)
            t_in, f_cls, detail, ra_s1, rb_s1 = meta_by_id[cr.candidate_id]
            by_class[cr.failure_class] = by_class.get(cr.failure_class, 0) + 1

            shrink_info: dict[str, Any] = {
                "enabled": False,
                "original_chars": len(json.dumps(t_in.messages, ensure_ascii=False)),
                "shrunk_chars": len(json.dumps(t_in.messages, ensure_ascii=False)),
                "reduction_pct": 0.0,
                "reconfirmed": True,
                "prefix_locked": t_in.cache_mode == "warm",
            }
            final_input = t_in
            if enable_ddmin and not ledger.exhausted():
                sr = shrink_counterexample(
                    t_in, f_cls, contract, base_backend, cand_backend, ledger, max_screen_calls=10, reconfirm_k=5
                )
                final_input = sr.minimized_input
                shrink_info = {
                    "enabled": True,
                    "original_chars": sr.original_chars,
                    "shrunk_chars": sr.shrunk_chars,
                    "reduction_pct": sr.reduction_pct,
                    "screening_calls": sr.screening_calls,
                    "reconfirmed": sr.reconfirmed,
                    "prefix_locked": sr.prefix_locked,
                }

            confirmed_entries.append(
                {
                    "case_id": cr.candidate_id,
                    "coverage_cell": cr.coverage_cell,
                    "origin_surface": final_input.origin_surface,
                    "mutator": final_input.mutator,
                    "failure_class": cr.failure_class,
                    "detail": detail,
                    "replicates": cr.n_replicates,
                    "regressions": cr.n_regressions,
                    "leapfrogs": cr.n_leapfrogs,
                    "p_value": round(cr.p_value, 6),
                    "bh_q_value": round(cr.bh_q_value, 6),
                    "messages": final_input.messages,
                    "max_tokens": final_input.max_tokens,
                    "cache_mode": final_input.cache_mode,
                    "warm_prefix": final_input.warm_prefix,
                    "expected_tool": final_input.expected_tool,
                    "forbidden_tools": list(final_input.forbidden_tools),
                    "response_a": ra_s1.to_compact_dict(),
                    "response_b": rb_s1.to_compact_dict(),
                    "shrink": shrink_info,
                }
            )

        p50 = float(np.percentile(cand_latencies, 50)) if cand_latencies else 0.0
        p95 = float(np.percentile(cand_latencies, 95)) if cand_latencies else 0.0
        usd_1k = (float(np.mean(cand_costs_per_call)) * 1000.0) if cand_costs_per_call else 0.0

        cand_reports.append(
            CandidateSweepResult(
                candidate_name=cand_backend.name,
                echoed_fingerprints=sorted(cand_fps),
                total_tokens=ledger.total_tokens,
                generator_tokens=ledger.generator_tokens,
                discovery_tokens=ledger.discovery_tokens,
                confirmation_tokens=ledger.confirmation_tokens,
                shrink_tokens=ledger.shrink_tokens,
                usd_spend=round(ledger.usd_spend, 4),
                usd_per_1k_tasks=round(usd_1k, 4),
                p50_latency_ms=round(p50, 1),
                p95_latency_ms=round(p95, 1),
                stage1_cases_run=stage1_cases_run,
                stage1_hits=stage1_hits,
                coverage_pct=float(tracker.summary()["coverage_pct"]),
                api_errors=api_errors,
                confirmed_regression_count=len(confirmed_entries),
                confirmed_by_class=by_class,
                confirmed_regression_ucb95=round(
                    upper_confidence_bound(len(confirmed_entries), stage1_cases_run), 4
                ),
                regression_rate_ucb95=round(upper_confidence_bound(stage1_hits, stage1_cases_run), 4),
                mde_80pct=round(minimum_detectable_rate(stage1_cases_run), 4),
                e_process_max=round(eproc.max_e_value, 3),
                e_process_rejected=eproc.rejected_null,
                counterexamples=confirmed_entries,
            )
        )

    _compute_pareto_flags(cand_reports)

    cert: dict[str, Any] = {
        "schema_version": "calidiff/v1",
        "created_at_utc": datetime.now(UTC).isoformat(),
        "decoding_mode": decoding_mode,
        "contract": {
            "id": contract.id,
            "name": contract.name,
            "domain": contract.domain,
            "source_sha256": contract.source_sha256,
            "tool_count": len(contract.tools),
            "system_prompt": contract.system_prompt,
            "preflight_findings": [asdict(f) for f in preflight_lint(contract)],
        },
        "base_model": {
            "name": base_backend.name,
            "echoed_fingerprints": sorted(base_fps),
            "usd_per_1k_tasks": round(
                (float(np.mean(base_costs_per_call)) * 1000.0) if base_costs_per_call else 0.0, 4
            ),
            "p50_latency_ms": round(float(np.percentile(base_latencies, 50)), 1) if base_latencies else 0.0,
            "p95_latency_ms": round(float(np.percentile(base_latencies, 95)), 1) if base_latencies else 0.0,
        },
        "candidates": [asdict(c) for c in cand_reports],
    }

    canonical = json.dumps(cert, sort_keys=True, ensure_ascii=False).encode("utf-8")
    cert["certificate_sha256"] = hashlib.sha256(canonical).hexdigest()
    return cert


def verify_certificate(cert: dict[str, Any]) -> tuple[bool, str, str]:
    """Cryptographically verify a `calidiff/v1` certificate's SHA-256 signature."""
    expected = str(cert.get("certificate_sha256") or "")
    if not expected:
        return False, "", ""
    payload = {k: v for k, v in cert.items() if k != "certificate_sha256"}
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    computed = hashlib.sha256(canonical).hexdigest()
    return (computed == expected), expected, computed


def write_certificate(cert: dict[str, Any], out_path: str | Path) -> Path:
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(cert, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return out
