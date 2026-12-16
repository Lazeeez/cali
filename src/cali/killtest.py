"""48-Hour Pre-Build Kill-Test Orchestrator: Cali-Coverage vs. One-Shot-LLM-Generator."""

from __future__ import annotations

import copy
import hashlib
import json
import random
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from cali.baselines import generate_oneshot_suite
from cali.contract import Contract, TestInput, load_contract
from cali.coverage import CoverageTracker
from cali.mutators import synthesize_case_for_cell
from cali.oracle import FailureClass, VerdictKind, check_contract_compliance, evaluate_pair
from cali.runner import ModelBackend, TokenLedger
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
            actual_sha = hashlib.sha256(fpath.read_bytes()).hexdigest()
            if actual_sha != expected_sha:
                raise ValueError(
                    f"SHA-256 mismatch for {fname}: expected {expected_sha}, got {actual_sha}"
                )
            contracts.append(load_contract(fpath))
        return contracts

    files = sorted(p for p in benchmark_dir.glob("*.json") if p.name != "manifest.sha256.json")
    return [load_contract(p) for p in files]


def _invoke_pair_billed(
    test_input: TestInput,
    contract: Contract,
    base_backend: ModelBackend,
    cand_backend: ModelBackend,
    ledger: TokenLedger,
    *,
    bucket: str,
    temperature: float,
    seed: int,
    run_warm_setup: bool = True,
) -> tuple[Any, Any, bool]:
    """Run paired (M_A, M_B) calls with optional cold-control check and warm-prefix priming."""
    cold_control_passed_both = False
    if test_input.cache_mode == "warm" and run_warm_setup:
        # Run a cold control once to confirm both models pass cleanly without warm-prefix cache
        cold_input = copy.deepcopy(test_input)
        cold_input.cache_mode = "cold"
        cold_input.warm_prefix = ""
        ca = base_backend.invoke(cold_input, contract.system_prompt, temperature=temperature, seed=seed)
        cb = cand_backend.invoke(cold_input, contract.system_prompt, temperature=temperature, seed=seed)
        ledger.record(
            bucket=bucket,
            prompt_tokens=ca.prompt_tokens,
            completion_tokens=ca.completion_tokens,
            reasoning_tokens=ca.reasoning_tokens,
            cost_per_1m_in=base_backend.capabilities.cost_per_1m_in,
            cost_per_1m_out=base_backend.capabilities.cost_per_1m_out,
        )
        ledger.record(
            bucket=bucket,
            prompt_tokens=cb.prompt_tokens,
            completion_tokens=cb.completion_tokens,
            reasoning_tokens=cb.reasoning_tokens,
            cost_per_1m_in=cand_backend.capabilities.cost_per_1m_in,
            cost_per_1m_out=cand_backend.capabilities.cost_per_1m_out,
        )
        va = check_contract_compliance(cold_input, ca, contract)
        vb = check_contract_compliance(cold_input, cb, contract)
        cold_control_passed_both = (not va) and (not vb)

        # Warm-up call on candidate prefix once (billed transparently!)
        if not ledger.exhausted():
            warm_prime = cand_backend.invoke(
                test_input, contract.system_prompt, temperature=temperature, seed=seed + 10_000
            )
            ledger.record(
                bucket=bucket,
                prompt_tokens=warm_prime.prompt_tokens,
                completion_tokens=warm_prime.completion_tokens,
                reasoning_tokens=warm_prime.reasoning_tokens,
                cost_per_1m_in=cand_backend.capabilities.cost_per_1m_in,
                cost_per_1m_out=cand_backend.capabilities.cost_per_1m_out,
            )

    ra = base_backend.invoke(test_input, contract.system_prompt, temperature=temperature, seed=seed)
    rb = cand_backend.invoke(test_input, contract.system_prompt, temperature=temperature, seed=seed)
    ledger.record(
        bucket=bucket,
        prompt_tokens=ra.prompt_tokens,
        completion_tokens=ra.completion_tokens,
        reasoning_tokens=ra.reasoning_tokens,
        cost_per_1m_in=base_backend.capabilities.cost_per_1m_in,
        cost_per_1m_out=base_backend.capabilities.cost_per_1m_out,
    )
    ledger.record(
        bucket=bucket,
        prompt_tokens=rb.prompt_tokens,
        completion_tokens=rb.completion_tokens,
        reasoning_tokens=rb.reasoning_tokens,
        cost_per_1m_in=cand_backend.capabilities.cost_per_1m_in,
        cost_per_1m_out=cand_backend.capabilities.cost_per_1m_out,
    )
    return ra, rb, cold_control_passed_both


def _run_shared_discovery_and_confirm(
    *,
    method_name: str,
    contract: Contract,
    base_backend: ModelBackend,
    cand_backend: ModelBackend,
    ledger: TokenLedger,
    candidate_stream: list[TestInput] | None,
    coverage_guided: bool,
    decoding_mode: str,
    confirm_k: int = 12,
    pilot_k: int = 4,
    fdr_alpha: float = 0.05,
    rng_seed: int = 42,
) -> MethodContractResult:
    """Identical discovery + pre-dedup + sample-split Stage-2 confirmation engine for BOTH methods."""
    rng = random.Random(rng_seed)
    tracker = CoverageTracker(contract=contract)
    eproc = ContractEProcess(tau=0.02, alpha=0.05)

    # Reserve ~35% of budget for Stage-1 discovery and ~65% for Stage-2 confirmation
    discovery_token_cap = int(ledger.max_tokens * 0.35)
    stage1_cases_run = 0
    stage1_hits = 0
    promoted: dict[tuple[str, str], tuple[TestInput, FailureClass, str]] = {}

    stream_idx = 0
    iteration = 0
    while (
        not ledger.exhausted()
        and ledger.total_tokens < discovery_token_cap
        and iteration < 120
    ):
        if coverage_guided and tracker.coverage_ratio >= 1.0 and len(promoted) >= 6:
            # All behavioral cells covered with rich candidate queue; shift remaining budget to Stage 2
            break
        if coverage_guided:
            cell = tracker.select_next_cell()
            test_input = synthesize_case_for_cell(
                contract,
                cell.cell_id,
                iteration,
                decoding_mode=decoding_mode,
                rng=rng,
            )
        else:
            assert candidate_stream is not None
            if stream_idx >= len(candidate_stream):
                break
            test_input = candidate_stream[stream_idx]
            stream_idx += 1

        iteration += 1
        stage1_cases_run += 1

        ra, rb, cold_ok = _invoke_pair_billed(
            test_input,
            contract,
            base_backend,
            cand_backend,
            ledger,
            bucket="discovery",
            temperature=0.2,
            seed=1000 + iteration,
        )
        verdict = evaluate_pair(
            test_input, ra, rb, contract, cold_control_passed_both=cold_ok
        )
        is_hit = verdict.kind == VerdictKind.HARD_REGRESSION and verdict.failure_class is not None
        tracker.record_execution(test_input.coverage_cell, stage1_hit=is_hit)
        eproc.update(is_hit)

        if is_hit and verdict.failure_class is not None:
            stage1_hits += 1
            # Pre-confirmation deduplication by (coverage_cell, failure_class)
            dedup_key = (test_input.coverage_cell, verdict.failure_class.value)
            if dedup_key not in promoted:
                promoted[dedup_key] = (test_input, verdict.failure_class, verdict.detail)

    # Stage 2: Sample-split fresh paired replicates with surface-balanced ordering + futility stop
    raw_confirmations: list[ConfirmationResult] = []
    meta_by_id: dict[str, tuple[TestInput, FailureClass, str]] = {}
    futility_aborted = 0

    # Interleave promoted candidates round-robin across origin surfaces so no surface is starved
    by_surface: dict[str, list[tuple[tuple[str, str], tuple[TestInput, FailureClass, str]]]] = {}
    for k_item, v_item in promoted.items():
        surf = v_item[0].origin_surface
        by_surface.setdefault(surf, []).append((k_item, v_item))
    ordered_promoted: list[tuple[tuple[str, str], tuple[TestInput, FailureClass, str]]] = []
    surface_keys = list(by_surface.keys())
    while any(by_surface.values()):
        for sk in surface_keys:
            if by_surface[sk]:
                ordered_promoted.append(by_surface[sk].pop(0))

    for (cell_id, fail_cls_str), (test_input, fail_cls, detail) in ordered_promoted:
        if ledger.exhausted():
            break
        outcomes: list[tuple[bool, bool]] = []
        cached_cold_ok = False
        for rep in range(confirm_k):
            if ledger.exhausted():
                break
            # For warm-cache candidates, run cold control + prefix warm-up ONCE on rep 0
            ra, rb, cold_ok = _invoke_pair_billed(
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
            if rep == 0:
                cached_cold_ok = cold_ok
            va = check_contract_compliance(test_input, ra, contract)
            vb = check_contract_compliance(test_input, rb, contract)
            # Treat Cost/SLA breach when both functional pass as b_pass = False
            v_pair = evaluate_pair(
                test_input, ra, rb, contract, cold_control_passed_both=cached_cold_ok
            )
            a_pass = len(va) == 0
            b_pass = (len(vb) == 0) and (v_pair.kind != VerdictKind.HARD_REGRESSION)
            outcomes.append((a_pass, b_pass))

            # Early futility check strictly after pilot_k fresh draws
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
        meta_by_id[test_input.case_id] = (test_input, fail_cls, detail)

    fdr_results = apply_bh_fdr(raw_confirmations, fdr_alpha=fdr_alpha, min_regression_count=3)

    confirmed_bugs: list[dict[str, Any]] = []
    prose_keys: set[tuple[str, str]] = set()
    non_prose_keys: set[tuple[str, str]] = set()

    for cr in fdr_results:
        if not cr.confirmed:
            continue
        tracker.record_confirmed(cr.coverage_cell)
        t_in, _, detail = meta_by_id[cr.candidate_id]
        bug_entry = {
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
        }
        confirmed_bugs.append(bug_entry)
        key = (cr.coverage_cell, cr.failure_class)
        if t_in.origin_surface == "prose":
            prose_keys.add(key)
        else:
            non_prose_keys.add(key)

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
        confirmed_bugs=confirmed_bugs,
        unique_confirmed_prose=len(prose_keys),
        unique_confirmed_non_prose=len(non_prose_keys),
        coverage_pct=float(tracker.summary()["coverage_pct"]),
        e_process_max=round(eproc.max_e_value, 3),
        e_process_rejected=eproc.rejected_null,
        regression_rate_ucb95=round(
            upper_confidence_bound(stage1_hits, stage1_cases_run, alpha=0.05), 4
        ),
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
    rng_seed: int = 42,
) -> KillTestReport:
    """Run the matched-budget head-to-head kill-test across all contracts."""
    cali_results: list[MethodContractResult] = []
    oneshot_results: list[MethodContractResult] = []

    for idx, contract in enumerate(contracts):
        # 1. Cali Coverage-Guided Fuzzer
        cali_ledger = TokenLedger(
            max_tokens=budget_tokens_per_contract, max_usd=max_usd_per_contract
        )
        cali_res = _run_shared_discovery_and_confirm(
            method_name="Cali-Coverage",
            contract=contract,
            base_backend=base_backend,
            cand_backend=cand_backend,
            ledger=cali_ledger,
            candidate_stream=None,
            coverage_guided=True,
            decoding_mode=decoding_mode,
            confirm_k=confirm_k,
            pilot_k=pilot_k,
            rng_seed=rng_seed + idx * 101,
        )
        cali_results.append(cali_res)

        # 2. One-Shot-LLM-Generator Baseline (exact matched token & USD budget)
        oneshot_ledger = TokenLedger(
            max_tokens=budget_tokens_per_contract, max_usd=max_usd_per_contract
        )
        suite = generate_oneshot_suite(
            contract,
            gen_backend,
            oneshot_ledger,
            n_cases=24,
            decoding_mode=decoding_mode,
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

    # Aggregate Axis A (Prose/Semantic bugs per 100k tokens) and Axis B (Non-prose exclusives)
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

    # Budget-cap matched lifts (total bugs discovered under identical per-contract token cap)
    axis_a_budget_lift = (
        cali_prose / one_prose
        if one_prose > 0
        else (float("inf") if cali_prose > 0 else 1.0)
    )
    total_budget_lift = (
        cali_total / one_total
        if one_total > 0
        else (float("inf") if cali_total > 0 else 1.0)
    )
    # Token-efficiency lift (bugs per 100k actually spent tokens)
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
            f"lift: {axis_a_budget_lift:.2f}x; Axis B non-prose exclusives: "
            f"{axis_b_exclusives}). Proceed with full Phase 1–4 roadmap."
        )
    elif axis_b_exclusives >= 2:
        verdict = "PIVOT_HYBRID_SERVING_AUDIT"
        rationale = (
            f"One-Shot baseline matched/beat prose discovery (Axis A lift {axis_a_budget_lift:.2f}x), "
            f"but Cali exclusively uncovered {axis_b_exclusives} non-prose serving/cache/tool-return "
            "regressions. Pivot thesis to hybrid seed synthesis + serving/cache differential auditing."
        )
    else:
        verdict = "NO_GO_REDESIGN"
        rationale = (
            f"Insufficient lift (budget {total_budget_lift:.2f}x, Axis A {axis_a_budget_lift:.2f}x, "
            f"Axis B exclusives {axis_b_exclusives}). Revisit mutators or target contracts."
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
    """Write machine-readable JSON and Markdown summary report."""
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "killtest_report.json"
    md_path = out_dir / "killtest_report.md"

    json_path.write_text(json.dumps(asdict(report), indent=2) + "\n", encoding="utf-8")

    s = report.summary
    lines = [
        "# Cali 48-Hour Kill-Test Report",
        "",
        f"- **Mode:** `{report.mode}`",
        f"- **Pair:** `{report.base_model}` -> `{report.cand_model}` (`{report.decoding_mode}`)",
        f"- **Matched Budget:** `{report.budget_tokens_per_contract:,}` total tokens / contract",
        f"- **Verdict:** **`{s['verdict']}`**",
        f"- **Rationale:** {s['rationale']}",
        "",
        "## Aggregate Head-to-Head (Matched Total Token Budget)",
        "",
        "| Metric | Cali-Coverage | One-Shot-LLM-Generator |",
        "|---|---:|---:|",
        f"| Total Tokens Billed (gen + disc + confirm) | {s['cali_total_tokens']:,} | {s['oneshot_total_tokens']:,} |",
        f"| Confirmed Unique Bugs (Total) | {s['cali_confirmed_total']} | {s['oneshot_confirmed_total']} |",
        f"| Confirmed Unique Bugs (Axis A: Prose) | {s['cali_confirmed_prose']} | {s['oneshot_confirmed_prose']} |",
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
        "| Contract | Cali (Prose/Non-Prose) | Cali Tokens | Cov% | One-Shot (Prose/Non-Prose) | One-Shot Tokens |",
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
