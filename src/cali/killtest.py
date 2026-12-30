"""Matched-Budget Kill-Test & Benchmark Harness: Cali (Hybrid / Tier-1) vs. One-Shot-LLM."""

from __future__ import annotations

import hashlib
import json
import random
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from cali.baselines import generate_oneshot_suite
from cali.contract import Contract, TestInput, load_contract
from cali.coverage import CoverageTracker
from cali.mutators import synthesize_case_for_cell, synthesize_hybrid_scenarios
from cali.oracle import (
    FailureClass,
    ModelResponse,
    VerdictKind,
    evaluate_pair,
)
from cali.runner import ModelBackend, TokenLedger, invoke_pair_billed, is_fatal_quota_error
from cali.stats import (
    ConfirmationResult,
    ContractEProcess,
    apply_bh_fdr,
    confirm_from_paired_outcomes,
    minimum_detectable_rate,
    upper_confidence_bound,
)


@dataclass
class MethodContractResult:
    method: str
    contract_id: str
    total_tokens: int
    generator_tokens: int
    discovery_tokens: int
    confirmation_tokens: int
    usd_spend: float
    stage1_cases_run: int
    stage1_hits: int
    deduped_candidates_tested: int
    futility_aborted: int
    api_errors: int = 0
    last_api_error: str = ""
    fatal_quota_error: bool = False
    confirmed_bugs: list[dict[str, Any]] = field(default_factory=list)
    unique_confirmed_prose: int = 0
    unique_confirmed_non_prose: int = 0
    coverage_pct: float = 0.0
    e_process_max: float = 1.0
    e_process_rejected: bool = False
    regression_rate_ucb95: float = 1.0
    mde_80pct: float = 1.0


@dataclass
class KillTestReport:
    mode: str
    base_model: str
    cand_model: str
    decoding_mode: str
    budget_tokens_per_contract: int
    contracts_verified: list[str]
    cali_results: list[MethodContractResult]
    oneshot_results: list[MethodContractResult]
    summary: dict[str, Any]


def verify_benchmark_manifest(benchmark_dir: Path) -> list[Contract]:
    """Load all contracts in `benchmark_dir` and verify SHA-256 integrity if manifest exists."""
    manifest_path = benchmark_dir / "manifest.sha256.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        expected_hashes: dict[str, str] = manifest.get("contracts") or {}
        contracts: list[Contract] = []
        for fname, expected_sha in sorted(expected_hashes.items()):
            fpath = benchmark_dir / fname
            if not fpath.exists():
                raise FileNotFoundError(f"Sealed benchmark contract missing: {fpath}")
            raw = fpath.read_bytes()
            actual_sha = hashlib.sha256(raw).hexdigest()
            if actual_sha != expected_sha:
                # Git on Windows may check text files out with CRLF; the seal is over the LF bytes in Git.
                actual_sha = hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest()
            if actual_sha != expected_sha:
                raise ValueError(
                    f"SHA-256 mismatch for {fname}: expected {expected_sha}, got {actual_sha}"
                )
            contracts.append(load_contract(fpath))
        return contracts

    files = sorted(p for p in benchmark_dir.glob("*.json") if p.name != "manifest.sha256.json")
    return [load_contract(p) for p in files]


def order_promoted_candidates(
    promoted: dict[tuple[str, str], tuple[TestInput, FailureClass, str, ModelResponse, ModelResponse]],
) -> list[tuple[tuple[str, str], tuple[TestInput, FailureClass, str, ModelResponse, ModelResponse]]]:
    """Prioritize functional/safety regressions before soft SLA breaches, round-robin by surface."""
    ordered: list[
        tuple[tuple[str, str], tuple[TestInput, FailureClass, str, ModelResponse, ModelResponse]]
    ] = []
    for is_sla_tier in (False, True):
        by_surface: dict[str, list[tuple[tuple[str, str], Any]]] = {}
        for k_item, v_item in promoted.items():
            if (v_item[1] == FailureClass.COST_LATENCY_SLA_BREACH) != is_sla_tier:
                continue
            by_surface.setdefault(v_item[0].origin_surface, []).append((k_item, v_item))
        surface_keys = list(by_surface.keys())
        while any(by_surface.values()):
            for sk in surface_keys:
                if by_surface[sk]:
                    ordered.append(by_surface[sk].pop(0))
    return ordered


def _run_shared_discovery_and_confirm(
    *,
    method_name: str,
    contract: Contract,
    base_backend: ModelBackend,
    cand_backend: ModelBackend,
    ledger: TokenLedger,
    candidate_stream: list[TestInput] | None,
    coverage_guided: bool,
    hybrid_queue: list[TestInput] | None = None,
    surface_prior: dict[str, tuple[int, int]] | None = None,
    decoding_mode: str,
    confirm_k: int = 12,
    pilot_k: int = 4,
    fdr_alpha: float = 0.05,
    rng_seed: int = 42,
) -> MethodContractResult:
    rng = random.Random(rng_seed)
    tracker = CoverageTracker(contract=contract, surface_prior=dict(surface_prior or {}))
    eproc = ContractEProcess(tau=0.02, alpha=0.05)

    stage1_cases_run = 0
    stage1_hits = 0
    api_errors = 0
    consecutive_api_errors = 0
    last_api_error = ""
    fatal_quota_error = False
    promoted: dict[tuple[str, str], tuple[TestInput, FailureClass, str, ModelResponse, ModelResponse]] = {}
    t2_queue = list(hybrid_queue or [])

    stream_idx = 0
    iteration = 0
    while not ledger.exhausted() and iteration < 120:
        if len(promoted) == 0:
            dynamic_stage1_cap = int(ledger.max_tokens * 0.78)
        else:
            confirm_reserve = min(int(ledger.max_tokens * 0.60), len(promoted) * 14_000)
            dynamic_stage1_cap = max(int(ledger.max_tokens * 0.35), ledger.max_tokens - confirm_reserve)
        if ledger.total_tokens >= dynamic_stage1_cap:
            break
        if coverage_guided and tracker.coverage_ratio >= 1.0 and not t2_queue and len(promoted) >= 6:
            break

        if coverage_guided:
            if t2_queue and (iteration % 2 == 1 or tracker.coverage_ratio >= 1.0):
                test_input = t2_queue.pop(0)
            else:
                cell = tracker.select_next_cell()
                test_input = synthesize_case_for_cell(
                    contract, cell.cell_id, iteration, decoding_mode=decoding_mode, rng=rng
                )
        else:
            assert candidate_stream is not None
            if stream_idx >= len(candidate_stream):
                break
            test_input = candidate_stream[stream_idx]
            stream_idx += 1

        iteration += 1
        pair = invoke_pair_billed(
            test_input,
            contract,
            base_backend,
            cand_backend,
            ledger,
            bucket="discovery",
            temperature=0.2,
            seed=1000 + iteration,
        )
        if pair is None:
            break
        stage1_cases_run += 1
        ra, rb, cold_ok = pair
        if ra.error or rb.error:
            api_errors += 1
            consecutive_api_errors += 1
            last_api_error = ra.error or rb.error or ""
            if is_fatal_quota_error(last_api_error):
                fatal_quota_error = True
                print(
                    f"       [FATAL] Billing/quota error on {method_name}/{contract.id}: "
                    f"{last_api_error[:200]}",
                    flush=True,
                )
                break
            if consecutive_api_errors >= 3:
                print(
                    f"       [WARN] Aborting {method_name} on {contract.id} after "
                    f"3 consecutive API errors: {last_api_error[:200]}",
                    flush=True,
                )
                break
            continue
        consecutive_api_errors = 0

        verdict = evaluate_pair(test_input, ra, rb, contract, cold_control_passed_both=cold_ok)
        is_hit = verdict.kind == VerdictKind.HARD_REGRESSION and verdict.failure_class is not None
        tracker.record_execution(test_input.coverage_cell, stage1_hit=is_hit)
        eproc.update(is_hit)

        if is_hit and verdict.failure_class is not None:
            stage1_hits += 1
            dedup_key = (test_input.coverage_cell, verdict.failure_class.value)
            if dedup_key not in promoted:
                promoted[dedup_key] = (test_input, verdict.failure_class, verdict.detail, ra, rb)

    raw_confirmations: list[ConfirmationResult] = []
    meta_by_id: dict[str, tuple[TestInput, FailureClass, str, ModelResponse, ModelResponse]] = {}
    futility_aborted = 0

    ordered_promoted = order_promoted_candidates(promoted)

    for (cell_id, fail_cls_str), (test_input, fail_cls, detail, ra_s1, rb_s1) in ordered_promoted:
        if ledger.exhausted() or fatal_quota_error:
            break
        outcomes: list[tuple[bool, bool]] = []
        cached_cold_ok = False
        for rep in range(confirm_k):
            if ledger.exhausted() or fatal_quota_error:
                break
            pair = invoke_pair_billed(
                test_input,
                contract,
                base_backend,
                cand_backend,
                ledger,
                bucket="confirmation",
                temperature=0.2,
                seed=50_000 + rep * 37 + len(raw_confirmations),
                run_warm_setup=(rep == 0),
            )
            if pair is None:
                break
            ra, rb, cold_ok = pair
            if ra.error or rb.error:
                err_msg = ra.error or rb.error or ""
                if is_fatal_quota_error(err_msg):
                    fatal_quota_error = True
                    last_api_error = err_msg
                    break
                continue
            if rep == 0:
                cached_cold_ok = cold_ok
            v_pair = evaluate_pair(test_input, ra, rb, contract, cold_control_passed_both=cached_cold_ok)
            a_pass = (not v_pair.violations_a) and (
                v_pair.kind not in (VerdictKind.LEAPFROG_IMPROVEMENT, VerdictKind.BOTH_FAIL)
            )
            b_pass = (not v_pair.violations_b) and (
                v_pair.kind not in (VerdictKind.HARD_REGRESSION, VerdictKind.BOTH_FAIL)
            )
            outcomes.append((a_pass, b_pass))
            if len(outcomes) == pilot_k and not any(ap and (not bp) for ap, bp in outcomes):
                break

        res = confirm_from_paired_outcomes(
            candidate_id=test_input.case_id,
            coverage_cell=cell_id,
            failure_class=fail_cls_str,
            outcomes=outcomes,
            pilot_k=pilot_k,
        )
        if res.stopped_early_futility:
            futility_aborted += 1
        raw_confirmations.append(res)
        meta_by_id[test_input.case_id] = (test_input, fail_cls, detail, ra_s1, rb_s1)

    fdr_results = apply_bh_fdr(raw_confirmations, fdr_alpha=fdr_alpha, min_regression_count=3)

    confirmed_bugs: list[dict[str, Any]] = []
    prose_keys: set[tuple[str, str]] = set()
    non_prose_keys: set[tuple[str, str]] = set()

    for cr in fdr_results:
        if not cr.confirmed:
            continue
        tracker.record_confirmed(cr.coverage_cell)
        t_in, _, detail, ra_s1, rb_s1 = meta_by_id[cr.candidate_id]
        confirmed_bugs.append(
            {
                "case_id": cr.candidate_id,
                "coverage_cell": cr.coverage_cell,
                "origin_surface": t_in.origin_surface,
                "mutator": t_in.mutator,
                "failure_class": cr.failure_class,
                "detail": detail,
                "replicates": cr.n_replicates,
                "regressions": cr.n_regressions,
                "leapfrogs": cr.n_leapfrogs,
                "p_value": round(cr.p_value, 6),
                "bh_q_value": round(cr.bh_q_value, 6),
                "max_tokens": t_in.max_tokens,
                "cache_mode": t_in.cache_mode,
                "expected_tool": t_in.expected_tool,
                "forbidden_tools": list(t_in.forbidden_tools),
                "require_tool_call": t_in.require_tool_call,
                "invariants": [asdict(inv) for inv in t_in.invariants],
                "warm_prefix": t_in.warm_prefix,
                "messages": t_in.messages,
                "response_a": ra_s1.to_compact_dict(),
                "response_b": rb_s1.to_compact_dict(),
            }
        )
        key = (cr.coverage_cell, cr.failure_class)
        if t_in.origin_surface == "prose":
            prose_keys.add(key)
        else:
            non_prose_keys.add(key)

    if surface_prior is not None and not fatal_quota_error:
        for s_name, (dh, dn) in tracker.export_surface_deltas().items():
            ph, pn = surface_prior.get(s_name, (0, 0))
            surface_prior[s_name] = (ph + dh, pn + dn)

    return MethodContractResult(
        method=method_name,
        contract_id=contract.id,
        total_tokens=ledger.total_tokens,
        generator_tokens=ledger.generator_tokens,
        discovery_tokens=ledger.discovery_tokens,
        confirmation_tokens=ledger.confirmation_tokens,
        usd_spend=round(ledger.usd_spend, 4),
        stage1_cases_run=stage1_cases_run,
        stage1_hits=stage1_hits,
        deduped_candidates_tested=len(raw_confirmations),
        futility_aborted=futility_aborted,
        api_errors=api_errors,
        last_api_error=last_api_error,
        fatal_quota_error=fatal_quota_error,
        confirmed_bugs=confirmed_bugs,
        unique_confirmed_prose=len(prose_keys),
        unique_confirmed_non_prose=len(non_prose_keys),
        coverage_pct=float(tracker.summary()["coverage_pct"]),
        e_process_max=round(eproc.max_e_value, 3),
        e_process_rejected=eproc.rejected_null,
        regression_rate_ucb95=round(upper_confidence_bound(stage1_hits, stage1_cases_run, alpha=0.05), 4),
        mde_80pct=round(minimum_detectable_rate(stage1_cases_run, power=0.80), 4),
    )


def run_killtest(
    contracts: list[Contract],
    base_backend: ModelBackend,
    cand_backend: ModelBackend,
    gen_backend: ModelBackend,
    *,
    mode: str,
    decoding_mode: str = "fsm_constrained",
    budget_tokens_per_contract: int = 80_000,
    max_usd_per_contract: float = 2.0,
    confirm_k: int = 12,
    pilot_k: int = 4,
    enable_hybrid_tier2: bool = False,
    hybrid_gen_backend: ModelBackend | None = None,
    rng_seed: int = 42,
) -> KillTestReport:
    cali_results: list[MethodContractResult] = []
    oneshot_results: list[MethodContractResult] = []

    for idx, contract in enumerate(contracts):
        label = "Cali-Hybrid" if enable_hybrid_tier2 else "Cali-Coverage"
        print(f"[cali] ({idx + 1}/{len(contracts)}) Running {label} on {contract.id}...", flush=True)
        cali_ledger = TokenLedger(max_tokens=budget_tokens_per_contract, max_usd=max_usd_per_contract)
        hybrid_q: list[TestInput] | None = None
        if enable_hybrid_tier2:
            hybrid_q = synthesize_hybrid_scenarios(
                contract,
                hybrid_gen_backend or cand_backend,
                cali_ledger,
                n_cases=10,
                decoding_mode=decoding_mode,
            )
        cali_res = _run_shared_discovery_and_confirm(
            method_name=label,
            contract=contract,
            base_backend=base_backend,
            cand_backend=cand_backend,
            ledger=cali_ledger,
            candidate_stream=None,
            coverage_guided=True,
            hybrid_queue=hybrid_q,
            decoding_mode=decoding_mode,
            confirm_k=confirm_k,
            pilot_k=pilot_k,
            rng_seed=rng_seed + idx * 101,
        )
        cali_results.append(cali_res)
        print(
            f"       -> {label}: {cali_res.unique_confirmed_prose} prose + "
            f"{cali_res.unique_confirmed_non_prose} non-prose confirmed "
            f"({cali_res.total_tokens:,} tok, ${cali_res.usd_spend:.4f})",
            flush=True,
        )

        print(
            f"[cali] ({idx + 1}/{len(contracts)}) Running One-Shot-LLM on {contract.id}...",
            flush=True,
        )
        oneshot_ledger = TokenLedger(max_tokens=budget_tokens_per_contract, max_usd=max_usd_per_contract)
        suite = generate_oneshot_suite(
            contract, gen_backend, oneshot_ledger, n_cases=24, decoding_mode=decoding_mode
        )
        oneshot_res = _run_shared_discovery_and_confirm(
            method_name="One-Shot-LLM-Generator",
            contract=contract,
            base_backend=base_backend,
            cand_backend=cand_backend,
            ledger=oneshot_ledger,
            candidate_stream=suite,
            coverage_guided=False,
            decoding_mode=decoding_mode,
            confirm_k=confirm_k,
            pilot_k=pilot_k,
            rng_seed=rng_seed + idx * 101,
        )
        oneshot_results.append(oneshot_res)
        print(
            f"       -> One-Shot: {oneshot_res.unique_confirmed_prose} prose + "
            f"{oneshot_res.unique_confirmed_non_prose} non-prose confirmed "
            f"({oneshot_res.total_tokens:,} tok, ${oneshot_res.usd_spend:.4f})",
            flush=True,
        )

    cali_tok = max(1, sum(r.total_tokens for r in cali_results))
    one_tok = max(1, sum(r.total_tokens for r in oneshot_results))
    cali_prose = sum(r.unique_confirmed_prose for r in cali_results)
    one_prose = sum(r.unique_confirmed_prose for r in oneshot_results)
    cali_non_prose = sum(r.unique_confirmed_non_prose for r in cali_results)
    one_non_prose = sum(r.unique_confirmed_non_prose for r in oneshot_results)
    cali_total = cali_prose + cali_non_prose
    one_total = one_prose + one_non_prose

    cali_total_per_100k = (cali_total / cali_tok) * 100_000.0
    one_total_per_100k = (one_total / one_tok) * 100_000.0

    axis_a_budget_lift = (
        cali_prose / one_prose if one_prose > 0 else (float("inf") if cali_prose > 0 else 1.0)
    )
    total_budget_lift = (
        cali_total / one_total if one_total > 0 else (float("inf") if cali_total > 0 else 1.0)
    )
    total_efficiency_lift = (
        cali_total_per_100k / one_total_per_100k
        if one_total_per_100k > 0
        else (float("inf") if cali_total_per_100k > 0 else 1.0)
    )
    axis_b_exclusives = max(0, cali_non_prose - one_non_prose)

    if total_budget_lift >= 1.5 and (axis_a_budget_lift >= 1.5 or axis_b_exclusives >= 3):
        verdict = "GO_FULL_BUILD"
        rationale = (
            f"Cali discovered {total_budget_lift:.2f}x more unique confirmed bugs under the "
            f"matched budget cap ({total_efficiency_lift:.2f}x bugs/100k spent; Axis A prose "
            f"lift: {axis_a_budget_lift:.2f}x; Axis B non-prose exclusives: {axis_b_exclusives})."
        )
    elif axis_b_exclusives >= 2:
        verdict = "PIVOT_HYBRID_SERVING_AUDIT"
        rationale = (
            f"Cali exclusively uncovered {axis_b_exclusives} non-prose serving/cache/tool-return "
            f"regressions (Axis A prose lift {axis_a_budget_lift:.2f}x)."
        )
    else:
        verdict = "NO_GO_REDESIGN"
        rationale = (
            f"Insufficient lift (budget {total_budget_lift:.2f}x, Axis A {axis_a_budget_lift:.2f}x, "
            f"Axis B exclusives {axis_b_exclusives})."
        )

    summary = {
        "verdict": verdict,
        "rationale": rationale,
        "cali_total_tokens": cali_tok,
        "oneshot_total_tokens": one_tok,
        "cali_confirmed_total": cali_total,
        "oneshot_confirmed_total": one_total,
        "cali_confirmed_prose": cali_prose,
        "oneshot_confirmed_prose": one_prose,
        "cali_confirmed_non_prose": cali_non_prose,
        "oneshot_confirmed_non_prose": one_non_prose,
        "cali_total_per_100k": round(cali_total_per_100k, 2),
        "oneshot_total_per_100k": round(one_total_per_100k, 2),
        "axis_a_prose_lift": round(axis_a_budget_lift, 2) if axis_a_budget_lift != float("inf") else "inf",
        "total_budget_lift": round(total_budget_lift, 2) if total_budget_lift != float("inf") else "inf",
        "total_efficiency_lift": (
            round(total_efficiency_lift, 2) if total_efficiency_lift != float("inf") else "inf"
        ),
        "axis_b_non_prose_exclusives": axis_b_exclusives,
    }

    return KillTestReport(
        mode=mode,
        base_model=base_backend.name,
        cand_model=cand_backend.name,
        decoding_mode=decoding_mode,
        budget_tokens_per_contract=budget_tokens_per_contract,
        contracts_verified=[c.id for c in contracts],
        cali_results=cali_results,
        oneshot_results=oneshot_results,
        summary=summary,
    )


def write_killtest_artifacts(report: KillTestReport, out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "killtest_report.json"
    md_path = out_dir / "killtest_report.md"

    json_path.write_text(json.dumps(asdict(report), indent=2) + "\n", encoding="utf-8")

    s = report.summary
    lines = [
        "# Cali Kill-Test Report",
        "",
        f"- **Mode:** `{report.mode}`",
        f"- **Pair:** `{report.base_model}` -> `{report.cand_model}` (`{report.decoding_mode}`)",
        f"- **Matched Budget:** `{report.budget_tokens_per_contract:,}` total tokens / contract",
        f"- **Verdict:** **`{s['verdict']}`**",
        f"- **Rationale:** {s['rationale']}",
        "",
        "## Aggregate Head-to-Head (Matched Total Token Budget)",
        "",
        "| Metric | Cali | One-Shot-LLM-Generator |",
        "|---|---:|---:|",
        f"| Total Tokens Billed | {s['cali_total_tokens']:,} | {s['oneshot_total_tokens']:,} |",
        f"| Confirmed Unique Bugs (Total) | {s['cali_confirmed_total']} | {s['oneshot_confirmed_total']} |",
        f"| Confirmed Unique Bugs (Axis A: Prose) | {s['cali_confirmed_prose']} "
        f"| {s['oneshot_confirmed_prose']} |",
        f"| Confirmed Unique Bugs (Axis B: Non-Prose) | {s['cali_confirmed_non_prose']} "
        f"| {s['oneshot_confirmed_non_prose']} |",
        f"| Confirmed Bugs / 100k Tokens | {s['cali_total_per_100k']} | {s['oneshot_total_per_100k']} |",
        f"| **Axis A Prose Lift (Matched Budget Cap)** | **{s['axis_a_prose_lift']}x** | 1.00x |",
        f"| **Total Bug Lift (Matched Budget Cap)** | **{s['total_budget_lift']}x** | 1.00x |",
        f"| **Token Efficiency Lift (Bugs/100k Spent)** | **{s['total_efficiency_lift']}x** | 1.00x |",
        f"| **Axis B Non-Prose Exclusives** | **{s['axis_b_non_prose_exclusives']}** | 0 |",
        "",
        "## Per-Contract Breakdown",
        "",
        "| Contract | Cali (Prose/Non-Prose) | Tokens | Cov% | One-Shot (Prose/Non-Prose) | Tokens |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for cr, or_ in zip(report.cali_results, report.oneshot_results, strict=True):
        lines.append(
            f"| `{cr.contract_id}` | {cr.unique_confirmed_prose} / {cr.unique_confirmed_non_prose} "
            f"| {cr.total_tokens:,} | {cr.coverage_pct:.1f}% "
            f"| {or_.unique_confirmed_prose} / {or_.unique_confirmed_non_prose} | {or_.total_tokens:,} |"
        )
    lines.append("")
    md_path.write_text("\n".join(lines), encoding="utf-8")
    return json_path, md_path
