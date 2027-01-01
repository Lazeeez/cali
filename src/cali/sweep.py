"""Multi-Candidate Hybrid Pareto Sweeper (`cali sweep`) & hash-sealed, optionally signed certificates."""

from __future__ import annotations

import base64
import copy
import hashlib
import json
import random
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from cali.contract import Contract, TestInput, preflight_lint
from cali.coverage import CoverageTracker
from cali.ddmin import shrink_counterexample
from cali.killtest import order_promoted_candidates
from cali.mutators import synthesize_case_for_cell, synthesize_hybrid_scenarios
from cali.oracle import (
    FailureClass,
    ModelResponse,
    VerdictKind,
    evaluate_pair,
)
from cali.runner import ModelBackend, TokenLedger, invoke_pair_billed
from cali.stats import (
    ConfirmationResult,
    ContractEProcess,
    apply_bh_fdr,
    combine_two_looks,
    confirm_from_paired_outcomes,
    minimum_detectable_rate,
    upper_confidence_bound,
)

VERDICT_REGRESSIONS = "REGRESSIONS_DETECTED"
VERDICT_INCONCLUSIVE = "INCONCLUSIVE"
VERDICT_SAFE = "SAFE_RECOMMENDED"
VERDICT_PASS = "PASS_WITH_UCB"
CLEAN_VERDICTS = (VERDICT_SAFE, VERDICT_PASS)

# Minimum evidence before "no confirmed regression" may be reported as a pass.
MIN_VALID_CASES = 10
MIN_COVERAGE_PCT = 60.0
MAX_API_ERROR_RATE = 0.10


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
    valid_cases: int = 0
    confirmation_errors: int = 0
    unresolved_suspects: int = 0
    unconfirmed_suspects: list[dict[str, Any]] = field(default_factory=list)
    pareto_optimal: bool = False
    verdict: str = VERDICT_INCONCLUSIVE
    verdict_reasons: list[str] = field(default_factory=list)
    counterexamples: list[dict[str, Any]] = field(default_factory=list)
    pruned_surfaces: list[str] = field(default_factory=list)
    covered_cells: int = 0
    active_cells: int = 0
    total_cells: int = 0
    contract_coverage_pct: float | None = None
    unprobed_surfaces: list[str] = field(default_factory=list)


def _insufficient_evidence(c: CandidateSweepResult, *, min_valid_cases: int, min_coverage_pct: float) -> list[str]:
    """Reasons why "no confirmed regression" must not be read as a pass."""
    reasons: list[str] = []
    if c.unprobed_surfaces:
        reasons.append("no probes ran on " + ", ".join(c.unprobed_surfaces))
    if c.valid_cases < min_valid_cases:
        reasons.append(
            f"only {c.valid_cases} case(s) ran without errors and passed on the base model; "
            f"at least {min_valid_cases} are required"
        )
    coverage = 100 * c.covered_cells / c.total_cells if c.total_cells else c.coverage_pct
    if coverage < min_coverage_pct:
        reasons.append(f"contract coverage is {coverage:.1f}%, below the required {min_coverage_pct:.1f}%")
    if c.stage1_cases_run and c.api_errors / c.stage1_cases_run > MAX_API_ERROR_RATE:
        reasons.append(f"{c.api_errors} of {c.stage1_cases_run} cases failed with API errors")
    if c.unresolved_suspects:
        reasons.append(
            f"{c.unresolved_suspects} suspected regression(s) could not be fully re-tested (budget or API errors)"
        )
    return reasons


def _assign_verdicts(
    candidates: list[CandidateSweepResult],
    *,
    require_clean_screen: bool = False,
    min_valid_cases: int = MIN_VALID_CASES,
    min_coverage_pct: float = MIN_COVERAGE_PCT,
) -> None:
    """Set verdicts, then mark Pareto-optimal candidates on (confirmed regressions, cost, p95 latency).

    Inconclusive candidates never enter the Pareto comparison: a model whose calls all fail costs $0 at 0 ms.
    """
    for c in candidates:
        c.pareto_optimal = False
        if c.confirmed_regression_count > 0:
            c.verdict = VERDICT_REGRESSIONS
            c.verdict_reasons = [f"{c.confirmed_regression_count} confirmed regression(s)"]
            continue
        c.verdict_reasons = _insufficient_evidence(
            c, min_valid_cases=min_valid_cases, min_coverage_pct=min_coverage_pct
        )
        if require_clean_screen and c.stage1_hits:
            c.verdict_reasons.append(
                f"{c.stage1_hits} unconfirmed screening hit(s) require review under the clean-screen policy"
            )
        c.verdict = VERDICT_INCONCLUSIVE if c.verdict_reasons else VERDICT_PASS

    ranked = [c for c in candidates if c.verdict != VERDICT_INCONCLUSIVE]
    for ci in ranked:
        dominated = False
        for cj in ranked:
            if ci is cj:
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

    clean = [c for c in ranked if c.verdict == VERDICT_PASS]
    if clean:
        min(clean, key=lambda c: (c.usd_per_1k_tasks, c.p95_latency_ms, c.candidate_name)).verdict = VERDICT_SAFE


def _run_replicates(
    n: int,
    *,
    test_input: TestInput,
    contract: Contract,
    base_backend: ModelBackend,
    cand_backend: ModelBackend,
    ledger: TokenLedger,
    seed_offset: int,
    start_rep: int,
    cold_ok: bool,
    futility_at: int | None,
) -> tuple[list[tuple[bool, bool]], int, bool, int]:
    """Run up to `n` fresh paired replicates. Replicates with an API error are dropped, never scored."""
    outcomes: list[tuple[bool, bool]] = []
    errors = 0
    attempted = 0
    for i in range(n):
        if ledger.exhausted():
            break
        rep = start_rep + i
        pair = invoke_pair_billed(
            test_input,
            contract,
            base_backend,
            cand_backend,
            ledger,
            bucket="confirmation",
            seed=60_000 + rep * 29 + seed_offset,
            run_warm_setup=(rep == 0),
        )
        if pair is None:
            break
        attempted += 1
        ra, rb, cold = pair
        if rep == 0:
            cold_ok = cold
        if ra.error or rb.error:
            errors += 1
            if errors >= 3:
                break
            continue
        vp = evaluate_pair(test_input, ra, rb, contract, cold_control_passed_both=cold_ok)
        outcomes.append(vp.pass_flags)
        if futility_at and len(outcomes) == futility_at and not any(ap and not bp for ap, bp in outcomes):
            break
    return outcomes, errors, cold_ok, attempted


def run_sweep(
    *,
    contract: Contract,
    base_backend: ModelBackend,
    candidate_backends: list[ModelBackend],
    generator_backend: ModelBackend | None = None,
    decoding_mode: str = "fsm_constrained",
    scheduler: str = "adaptive",
    budget_tokens_per_candidate: int = 50_000,
    max_usd_per_candidate: float = 0.50,
    confirm_k: int = 10,
    confirm_max_k: int = 30,
    pilot_k: int = 4,
    min_valid_cases: int = MIN_VALID_CASES,
    min_coverage_pct: float = MIN_COVERAGE_PCT,
    require_clean_screen: bool = False,
    enable_ddmin: bool = True,
    hybrid_scenarios_n: int = 10,
    rng_seed: int = 42,
) -> dict[str, Any]:
    """Run a multi-candidate hybrid differential sweep and build a hash-sealed `.calidiff.json` certificate.

    Suspects that show some regressions in the first `confirm_k` replicates without reaching significance get
    a second look of up to `confirm_max_k` replicates, which is what makes intermittent failures detectable.
    Set `confirm_max_k <= confirm_k` for the single-look procedure used in the published study.
    """
    participants = [base_backend, *candidate_backends]
    if generator_backend is not None and hybrid_scenarios_n > 0:
        participants.append(generator_backend)
    unknown = [m.name for m in participants if not m.capabilities.pricing_known]
    if unknown:
        raise ValueError("Missing model pricing for " + ", ".join(unknown) + ". Supply --price MODEL=INPUT,OUTPUT.")
    base_latencies: list[float] = []
    base_costs_per_call: list[float] = []
    base_fps: set[str] = set()

    shared_gen_ledger = TokenLedger(max_tokens=budget_tokens_per_candidate, max_usd=max_usd_per_candidate)
    tier2_scenarios: list[TestInput] = []
    if generator_backend is not None and hybrid_scenarios_n > 0 and not shared_gen_ledger.exhausted():
        tier2_scenarios = synthesize_hybrid_scenarios(
            contract,
            generator_backend,
            shared_gen_ledger,
            n_cases=hybrid_scenarios_n,
            decoding_mode=decoding_mode,
        )

    cand_reports: list[CandidateSweepResult] = []
    for cand_backend in candidate_backends:
        # Give every candidate the same starting scenarios. Later coverage can
        # diverge when a candidate exposes a new regression.
        rng = random.Random(rng_seed)
        ledger = TokenLedger(max_tokens=budget_tokens_per_candidate, max_usd=max_usd_per_candidate)
        if candidate_backends:
            ledger.generator_tokens = shared_gen_ledger.generator_tokens // len(candidate_backends)
            ledger.usd_spend += shared_gen_ledger.usd_spend / len(candidate_backends)

        tracker = CoverageTracker(contract=contract, scheduler=scheduler)
        eproc = ContractEProcess(tau=0.02, alpha=0.05)

        cand_latencies: list[float] = []
        cand_costs_per_call: list[float] = []
        cand_fps: set[str] = set()
        stage1_cases_run = 0
        stage1_hits = 0
        api_errors = 0
        informative_cases = 0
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
            if (tracker.coverage_ratio >= 1.0 and not tracker.needs_exploration(min_coverage_pct)
                    and not t2_queue and len(promoted) >= 5):
                break

            if t2_queue and (iteration % 2 == 1 or tracker.coverage_ratio >= 1.0):
                test_input = copy.deepcopy(t2_queue.pop(0))
            else:
                cell = tracker.select_sweep_cell(min_coverage_pct)
                test_input = synthesize_case_for_cell(
                    contract, cell.cell_id, iteration, decoding_mode=decoding_mode, rng=rng
                )

            iteration += 1
            pair = invoke_pair_billed(
                test_input,
                contract,
                base_backend,
                cand_backend,
                ledger,
                bucket="discovery",
                seed=2000 + iteration,
            )
            if pair is None:
                break
            stage1_cases_run += 1
            ra, rb, cold_ok = pair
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
            # When the base model fails too, the case cannot show whether the candidate regressed.
            informative_cases += verdict.kind not in (VerdictKind.BOTH_FAIL, VerdictKind.LEAPFROG_IMPROVEMENT)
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
        confirmation_errors = 0
        unresolved: set[str] = set()
        looks: list[tuple[str, str, TestInput, list[tuple[bool, bool]], bool, int]] = []
        for (cell_id, fail_str), (t_in, f_cls, detail, ra_s1, rb_s1) in ordered:
            if ledger.exhausted():
                unresolved.add(f"{cell_id}|{fail_str}")
                continue
            outcomes, errs, cold_ok, attempted = _run_replicates(
                confirm_k,
                test_input=t_in,
                contract=contract,
                base_backend=base_backend,
                cand_backend=cand_backend,
                ledger=ledger,
                seed_offset=len(looks),
                start_rep=0,
                cold_ok=False,
                futility_at=pilot_k,
            )
            confirmation_errors += errs
            looks.append((cell_id, fail_str, t_in, outcomes, cold_ok, attempted))
            meta_by_id[t_in.case_id] = (t_in, f_cls, detail, ra_s1, rb_s1)

        first = [
            confirm_from_paired_outcomes(t.case_id, cell, fail, outs, pilot_k=pilot_k)
            for cell, fail, t, outs, _, _ in looks
        ]
        two_look = confirm_max_k > confirm_k
        # Most promising suspects first, so a limited budget goes where it can change the verdict.
        second_pass = sorted(range(len(looks)), key=lambda i: first[i].p_value) if two_look else []
        final = list(first)
        for i in second_pass:
            r1 = first[i]
            cell, fail, t_in, outs, cold_ok, attempted_so_far = looks[i]
            if r1.n_regressions == 0 or combine_two_looks(r1.p_value, 1.0) * len(looks) <= 0.05:
                continue
            needed = max(0, confirm_max_k - len(outs))
            if needed <= 0:
                continue
            more, errs, _, _ = _run_replicates(
                needed,
                test_input=t_in,
                contract=contract,
                base_backend=base_backend,
                cand_backend=cand_backend,
                ledger=ledger,
                seed_offset=i,
                start_rep=attempted_so_far,
                cold_ok=cold_ok,
                futility_at=None,
            )
            confirmation_errors += errs
            outs.extend(more)
            final[i] = confirm_from_paired_outcomes(t_in.case_id, cell, fail, outs, pilot_k=pilot_k)

        for i, (r1, r2) in enumerate(zip(first, final, strict=True)):
            cell, fail, _, outs, _, _ = looks[i]
            if two_look:
                r2 = replace(r2, p_value=combine_two_looks(r1.p_value, r2.p_value))
            raw_conf.append(r2)
            planned = confirm_max_k if two_look and r1.n_regressions > 0 else confirm_k
            # Fewer replicates than planned, and not stopped by the 0-in-pilot rule: the question is still open.
            if not r2.stopped_early_futility and len(outs) < max(pilot_k, int(planned * 0.8)):
                unresolved.add(f"{cell}|{fail}")

        fdr_out = apply_bh_fdr(raw_conf, fdr_alpha=0.05, min_regression_count=3)
        for cr in fdr_out:
            if cr.confirmed:
                unresolved.discard(f"{cr.coverage_cell}|{cr.failure_class}")
        suspects = [
            {
                "coverage_cell": cr.coverage_cell,
                "failure_class": cr.failure_class,
                "regressions": cr.n_regressions,
                "leapfrogs": cr.n_leapfrogs,
                "replicates": cr.n_replicates,
                "bh_q_value": round(cr.bh_q_value, 6),
            }
            for cr in fdr_out
            if not cr.confirmed and cr.n_regressions > 0
        ]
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
                    "require_tool_call": final_input.require_tool_call,
                    "invariants": [asdict(inv) for inv in final_input.invariants],
                    "response_a": ra_s1.to_compact_dict(),
                    "response_b": rb_s1.to_compact_dict(),
                    "shrink": shrink_info,
                }
            )

        p50 = float(np.percentile(cand_latencies, 50)) if cand_latencies else 0.0
        p95 = float(np.percentile(cand_latencies, 95)) if cand_latencies else 0.0
        valid_cases = informative_cases
        usd_1k = (float(np.mean(cand_costs_per_call)) * 1000.0) if cand_costs_per_call else 0.0

        tracker_summary = tracker.summary()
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
                coverage_pct=float(tracker_summary["coverage_pct"]),
                contract_coverage_pct=float(tracker_summary["contract_coverage_pct"]),
                covered_cells=tracker_summary["covered_cells"],
                active_cells=tracker_summary["active_cells"],
                total_cells=tracker_summary["total_cells"],
                api_errors=api_errors,
                confirmed_regression_count=len(confirmed_entries),
                confirmed_by_class=by_class,
                confirmed_regression_ucb95=round(
                    upper_confidence_bound(len(confirmed_entries), valid_cases), 4
                ),
                regression_rate_ucb95=round(upper_confidence_bound(stage1_hits, valid_cases), 4),
                mde_80pct=round(minimum_detectable_rate(valid_cases), 4),
                e_process_max=round(eproc.max_e_value, 3),
                e_process_rejected=eproc.rejected_null,
                counterexamples=confirmed_entries,
                valid_cases=valid_cases,
                confirmation_errors=confirmation_errors,
                unresolved_suspects=len(unresolved),
                unconfirmed_suspects=suspects,
                pruned_surfaces=list(tracker_summary["pruned_surfaces"]),
                unprobed_surfaces=list(tracker_summary["unprobed_surfaces"]),
            )
        )

    _assign_verdicts(cand_reports, min_valid_cases=min_valid_cases, min_coverage_pct=min_coverage_pct,
                     require_clean_screen=require_clean_screen)

    cert: dict[str, Any] = {
        "schema_version": "calidiff/v1",
        "created_at_utc": datetime.now(UTC).isoformat(),
        "decoding_mode": decoding_mode,
        "procedure": {
            "scheduler": scheduler,
            "confirm_k": confirm_k,
            "confirm_max_k": max(confirm_k, confirm_max_k),
            "pilot_k": pilot_k,
            "min_valid_cases": min_valid_cases,
            "min_coverage_pct": min_coverage_pct,
            "require_clean_screen": require_clean_screen,
            "fdr_scope": "per candidate",
        },
        "contract": {
            "id": contract.id,
            "name": contract.name,
            "domain": contract.domain,
            "source_sha256": contract.source_sha256,
            "tool_count": len(contract.tools),
            "tool_choice": contract.tool_choice,
            "tools": [
                {
                    "name": t.name,
                    "description": t.description,
                    "input_schema": t.input_schema,
                }
                for t in contract.tools
            ],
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

    cert["certificate_sha256"] = hashlib.sha256(_canonical_bytes(cert)).hexdigest()
    return cert


def _canonical_bytes(cert: dict[str, Any]) -> bytes:
    payload = {k: v for k, v in cert.items() if k not in ("certificate_sha256", "signature")}
    return json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")


def verify_certificate(cert: dict[str, Any]) -> tuple[bool, str, str]:
    """Check a certificate's embedded SHA-256.

    This detects accidental or careless edits only: anyone can edit the file and recompute the hash.
    Use `verify_signature` with a public key you trust to check who produced it.
    """
    expected = str(cert.get("certificate_sha256") or "")
    if not expected:
        return False, "", ""
    computed = hashlib.sha256(_canonical_bytes(cert)).hexdigest()
    return (computed == expected), expected, computed


def generate_keypair() -> tuple[str, str]:
    """Return a new (private PEM, public PEM) Ed25519 pair for signing certificates."""
    key = Ed25519PrivateKey.generate()
    private = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    public = key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return private.decode("ascii"), public.decode("ascii")


def sign_certificate(cert: dict[str, Any], private_key_pem: str) -> dict[str, Any]:
    """Add an Ed25519 signature over the certificate payload (in place) and return the certificate."""
    key = serialization.load_pem_private_key(private_key_pem.encode("utf-8"), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("The signing key must be an Ed25519 private key in PEM format (see `cali keygen`).")
    raw_public = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    cert["signature"] = {
        "algorithm": "ed25519",
        "key_id": hashlib.sha256(raw_public).hexdigest()[:16],
        "public_key_b64": base64.b64encode(raw_public).decode("ascii"),
        "value": base64.b64encode(key.sign(_canonical_bytes(cert))).decode("ascii"),
    }
    return cert


def verify_signature(cert: dict[str, Any], public_key_pem: str) -> tuple[bool, str]:
    """Verify the certificate was signed by the holder of `public_key_pem`'s private key."""
    sig = cert.get("signature")
    if not isinstance(sig, dict) or not sig.get("value"):
        return False, "certificate is not signed"
    try:
        key = serialization.load_pem_public_key(public_key_pem.encode("utf-8"))
    except (ValueError, TypeError):
        return False, "the supplied public key is not a valid PEM key"
    if not isinstance(key, Ed25519PublicKey):
        return False, "the supplied public key is not an Ed25519 key"
    try:
        key.verify(base64.b64decode(str(sig["value"]), validate=True), _canonical_bytes(cert))
    except (InvalidSignature, ValueError):
        return False, "signature does not match this certificate and public key"
    return True, "signature is valid"


@dataclass(frozen=True)
class GateDecision:
    passed: bool
    recommended: str
    message: str


def gate_certificate(
    cert: dict[str, Any],
    *,
    fail_on_regression: bool = True,
    fail_on_inconclusive: bool = True,
    public_key_pem: str | None = None,
) -> GateDecision:
    """Decide whether a CI step should pass. At least one candidate must have a clean, evidenced verdict."""
    ok, _, _ = verify_certificate(cert)
    if not ok:
        return GateDecision(False, "", "certificate hash is missing or does not match its contents")
    if public_key_pem is not None:
        sig_ok, sig_detail = verify_signature(cert, public_key_pem)
        if not sig_ok:
            return GateDecision(False, "", f"certificate signature invalid: {sig_detail}")
    cands = cert.get("candidates") or []
    # Certificates written before `valid_cases` existed could report a pass without evidence.
    evidenced = [c for c in cands if "valid_cases" in c]
    clean = [c for c in evidenced if c.get("verdict") in CLEAN_VERDICTS]
    recommended = next((c["candidate_name"] for c in clean if c["verdict"] == VERDICT_SAFE), "")
    if clean:
        return GateDecision(True, recommended, f"{len(clean)} of {len(cands)} candidate(s) passed")
    regressed = [c for c in cands if c.get("confirmed_regression_count", 0) > 0]
    inconclusive = len(cands) - len(regressed)
    message = f"no candidate passed: {len(regressed)} with confirmed regressions, {inconclusive} inconclusive"
    blocked = (bool(regressed) and fail_on_regression) or (
        (inconclusive > 0 or not cands) and fail_on_inconclusive
    )
    return GateDecision(not blocked, "", message)


def write_certificate(cert: dict[str, Any], out_path: str | Path) -> Path:
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(cert, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return out
