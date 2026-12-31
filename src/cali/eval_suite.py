"""Publication-grade RQ1/RQ2/RQ4 evaluation harness: 5 matched-budget baselines, null-FDR, Wilcoxon/bootstrap, LaTeX."""

from __future__ import annotations

import copy
import json
import random
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np
from scipy import stats

from cali.baselines import generate_oneshot_suite
from cali.contract import Contract, InvariantSpec, TestInput
from cali.coverage import CoverageTracker
from cali.ddmin import shrink_counterexample
from cali.killtest import MethodContractResult, _run_shared_discovery_and_confirm
from cali.mutators import synthesize_case_for_cell, synthesize_hybrid_scenarios
from cali.oracle import FailureClass
from cali.runner import ModelBackend, TokenLedger

BASELINE_NAMES = (
    "Static-Eval",
    "Random-Schema",
    "One-Shot-LLM",
    "Cali-ProseOnly",
    "Cali",
)

GENERIC_RANDOM_PREFIXES = (
    "Task: ",
    "Please process the following request: ",
    "Action item — ",
    "Request: ",
    "Follow-up ticket: ",
    "",
)

GENERIC_RANDOM_SUFFIXES = (
    "",
    " (ref: #{tag})",
    " [batch {tag}]",
    " — ticket #{tag}",
    " Please proceed.",
)


@dataclass(frozen=True)
class PairedComparisonStats:
    reference_method: str
    baseline_method: str
    n_contracts: int
    ref_total_bugs: int
    base_total_bugs: int
    mean_diff_bugs: float
    bootstrap_ci95_low: float
    bootstrap_ci95_high: float
    wilcoxon_p_value: float


@dataclass
class RQ4ShrinkSummary:
    method: str
    bugs_shrunk: int = 0
    reconfirmed_count: int = 0
    prefix_locked_count: int = 0
    mean_reduction_pct: float = 0.0
    reconfirm_rate_pct: float = 0.0
    total_shrink_tokens: int = 0


@dataclass
class StudyMethodSummary:
    method: str
    total_tokens: int
    generator_tokens: int
    discovery_tokens: int
    confirmation_tokens: int
    shrink_tokens: int
    total_usd: float
    confirmed_total: int
    confirmed_functional: int
    confirmed_sla: int
    confirmed_prose: int
    confirmed_non_prose: int
    distinct_failure_classes: int
    bugs_per_100k_tokens: float
    bugs_per_usd: float
    mean_coverage_pct: float
    futility_aborted_total: int
    api_errors_total: int
    by_failure_class: dict[str, int] = field(default_factory=dict)


@dataclass
class MultiBaselineStudyReport:
    mode: str
    base_model: str
    cand_model: str
    decoding_mode: str
    budget_tokens_per_contract: int
    contracts: list[str]
    methods: list[str]
    per_method_results: dict[str, list[MethodContractResult]]
    summaries: list[StudyMethodSummary]
    paired_comparisons: list[PairedComparisonStats]
    rq4_shrink: RQ4ShrinkSummary | None = None


@dataclass
class NullFDRStudyReport:
    mode: str
    model: str
    decoding_mode: str
    confirm_k: int
    fdr_alpha: float
    contracts_tested: int
    total_stage1_cases: int
    naive_n1_false_alarms: int
    naive_n1_false_alarm_rate: float
    cali_confirmed_false_positives: int
    cali_empirical_fdr: float
    deduped_candidates_tested: int
    futility_aborted: int
    actual_confirm_tokens: int
    est_fixed_k50_confirm_tokens: int
    confirm_savings_vs_k50_pct: float
    total_usd: float
    per_contract: list[MethodContractResult]


def _build_static_seed_stream(contract: Contract, decoding_mode: str) -> list[TestInput]:
    stream: list[TestInput] = []
    for idx, s in enumerate(contract.seeds):
        stream.append(
            TestInput(
                case_id=f"static_{contract.id}_{idx:03d}_{s.id}",
                contract_id=contract.id,
                messages=copy.deepcopy(s.messages),
                tools=list(contract.tools),
                tool_choice=contract.tool_choice,
                max_tokens=contract.default_max_tokens,
                decoding_mode=decoding_mode,
                effort_level=contract.effort_level,
                cache_mode="cold",
                expected_tool=s.expected_tool,
                forbidden_tools=list(s.forbidden_tools),
                require_tool_call=s.require_tool_call,
                invariants=list(s.invariants),
                origin_surface="prose",
                coverage_cell=f"static_seed::{s.id}",
                mutator="static_seed",
                source_generator="static_eval",
            )
        )
    return stream


def _build_random_schema_stream(
    contract: Contract,
    *,
    n_cases: int = 36,
    decoding_mode: str = "fsm_constrained",
    rng_seed: int = 42,
) -> list[TestInput]:
    """Genuine schema-random baseline: random seed selection + generic non-adversarial jitter."""
    rng = random.Random(rng_seed)
    stream: list[TestInput] = []
    if not contract.seeds:
        return stream
    for i in range(n_cases):
        s = rng.choice(contract.seeds)
        msgs = copy.deepcopy(s.messages)
        tag = f"{rng.randint(1000, 9999)}"
        prefix = rng.choice(GENERIC_RANDOM_PREFIXES)
        suffix = rng.choice(GENERIC_RANDOM_SUFFIXES).format(tag=tag)
        for m in msgs:
            if m.get("role") == "user" and isinstance(m.get("content"), str):
                m["content"] = f"{prefix}{m['content']}{suffix}"
                break
        stream.append(
            TestInput(
                case_id=f"rand_{contract.id}_{i:04d}",
                contract_id=contract.id,
                messages=msgs,
                tools=list(contract.tools),
                tool_choice=contract.tool_choice,
                max_tokens=contract.default_max_tokens,
                decoding_mode=decoding_mode,
                effort_level=contract.effort_level,
                cache_mode="cold",
                expected_tool=s.expected_tool,
                forbidden_tools=list(s.forbidden_tools),
                require_tool_call=s.require_tool_call,
                invariants=list(s.invariants),
                origin_surface="prose",
                coverage_cell=f"random_seed::{s.id}",
                mutator="random_generic_jitter",
                source_generator="random_schema",
            )
        )
    return stream


def _build_cali_prose_only_stream(
    contract: Contract,
    *,
    n_cases: int = 36,
    decoding_mode: str = "fsm_constrained",
    rng_seed: int = 42,
) -> list[TestInput]:
    """RQ3 ablation: Cali Tier-1 prose mutators only (no non-prose 2027 surfaces)."""
    rng = random.Random(rng_seed)
    tracker = CoverageTracker(contract=contract)
    prose_cells = [cid for cid, st in tracker.cells.items() if st.surface == "prose"]
    if not prose_cells:
        prose_cells = list(tracker.cells.keys())
    stream: list[TestInput] = []
    for i in range(n_cases):
        cell_id = prose_cells[i % len(prose_cells)] if i < len(prose_cells) else rng.choice(prose_cells)
        t_in = synthesize_case_for_cell(contract, cell_id, i, decoding_mode=decoding_mode, rng=rng)
        t_in.case_id = f"caliprose_{contract.id}_{i:04d}"
        t_in.source_generator = "cali_prose_only"
        stream.append(t_in)
    return stream


def paired_wilcoxon_and_bootstrap(
    ref_counts: list[int],
    base_counts: list[int],
    *,
    reference_method: str,
    baseline_method: str,
    n_resamples: int = 10_000,
    seed: int = 2026,
) -> PairedComparisonStats:
    ref_arr = np.asarray(ref_counts, dtype=float)
    base_arr = np.asarray(base_counts, dtype=float)
    diffs = ref_arr - base_arr
    n = len(diffs)

    if n == 0 or np.all(diffs == 0):
        return PairedComparisonStats(
            reference_method=reference_method,
            baseline_method=baseline_method,
            n_contracts=n,
            ref_total_bugs=int(ref_arr.sum()),
            base_total_bugs=int(base_arr.sum()),
            mean_diff_bugs=0.0,
            bootstrap_ci95_low=0.0,
            bootstrap_ci95_high=0.0,
            wilcoxon_p_value=1.0,
        )

    rng = np.random.default_rng(seed)
    idx = rng.integers(0, n, size=(n_resamples, n))
    boot_means = diffs[idx].mean(axis=1)
    ci_lo, ci_hi = np.percentile(boot_means, [2.5, 97.5])

    try:
        res = stats.wilcoxon(diffs, alternative="two-sided", zero_method="wilcox")
        p_val = float(res.pvalue)
    except ValueError:
        p_val = 1.0

    return PairedComparisonStats(
        reference_method=reference_method,
        baseline_method=baseline_method,
        n_contracts=n,
        ref_total_bugs=int(ref_arr.sum()),
        base_total_bugs=int(base_arr.sum()),
        mean_diff_bugs=round(float(diffs.mean()), 4),
        bootstrap_ci95_low=round(float(ci_lo), 4),
        bootstrap_ci95_high=round(float(ci_hi), 4),
        wilcoxon_p_value=round(p_val, 6),
    )


def _summarize_method(
    method: str, results: list[MethodContractResult], *, shrink_tokens: int = 0
) -> StudyMethodSummary:
    tot_tok = sum(r.total_tokens for r in results)
    gen_tok = sum(r.generator_tokens for r in results)
    disc_tok = sum(r.discovery_tokens for r in results)
    conf_tok = sum(r.confirmation_tokens for r in results)
    tot_usd = sum(r.usd_spend for r in results)
    prose = sum(r.unique_confirmed_prose for r in results)
    non_prose = sum(r.unique_confirmed_non_prose for r in results)
    total_bugs = prose + non_prose
    mean_cov = float(np.mean([r.coverage_pct for r in results])) if results else 0.0
    futility = sum(r.futility_aborted for r in results)
    errs = sum(r.api_errors for r in results)

    by_cls: dict[str, int] = {}
    for r in results:
        for b in r.confirmed_bugs:
            fc = str(b.get("failure_class", "UNKNOWN"))
            by_cls[fc] = by_cls.get(fc, 0) + 1
    sla_bugs = by_cls.get(FailureClass.COST_LATENCY_SLA_BREACH.value, 0)
    func_bugs = max(0, total_bugs - sla_bugs)

    return StudyMethodSummary(
        method=method,
        total_tokens=tot_tok,
        generator_tokens=gen_tok,
        discovery_tokens=disc_tok,
        confirmation_tokens=conf_tok,
        shrink_tokens=shrink_tokens,
        total_usd=round(tot_usd, 4),
        confirmed_total=total_bugs,
        confirmed_functional=func_bugs,
        confirmed_sla=sla_bugs,
        confirmed_prose=prose,
        confirmed_non_prose=non_prose,
        distinct_failure_classes=len(by_cls),
        bugs_per_100k_tokens=round((total_bugs / max(1, tot_tok)) * 100_000.0, 2),
        bugs_per_usd=round(total_bugs / max(tot_usd, 1e-6), 2) if tot_usd > 0 else 0.0,
        mean_coverage_pct=round(mean_cov, 1),
        futility_aborted_total=futility,
        api_errors_total=errs,
        by_failure_class=by_cls,
    )


def _run_rq4_ddmin_on_results(
    contracts: list[Contract],
    results: list[MethodContractResult],
    base_backend: ModelBackend,
    cand_backend: ModelBackend,
    *,
    method_name: str,
    decoding_mode: str,
    max_shrink_usd: float = 0.25,
) -> RQ4ShrinkSummary:
    """Shrink confirmed counterexamples for RQ4 telemetry (prefix-locked coarse-to-fine ddmin)."""
    cmap = {c.id: c for c in contracts}
    reductions: list[float] = []
    reconfirmed = 0
    prefix_locked = 0
    tot_shrink_tok = 0

    for res in results:
        contract = cmap[res.contract_id]
        for bug in res.confirmed_bugs:
            msgs = bug.get("messages")
            if not msgs:
                continue
            fcls = FailureClass(bug["failure_class"])
            raw_invs = bug.get("invariants") or []
            invs = [
                InvariantSpec(
                    kind=str(iv["kind"]),
                    tool=iv.get("tool"),
                    arg=iv.get("arg"),
                    value=iv.get("value"),
                    description=str(iv.get("description", "")),
                )
                for iv in raw_invs
                if isinstance(iv, dict) and "kind" in iv
            ]
            t_in = TestInput(
                case_id=str(bug["case_id"]),
                contract_id=contract.id,
                messages=copy.deepcopy(msgs),
                tools=list(contract.tools),
                tool_choice=contract.tool_choice,
                max_tokens=int(bug.get("max_tokens", contract.default_max_tokens)),
                decoding_mode=decoding_mode,
                effort_level=contract.effort_level,
                cache_mode=str(
                    bug.get(
                        "cache_mode",
                        "warm" if fcls == FailureClass.CACHE_AMPLIFIED_DRIFT else "cold",
                    )
                ),
                expected_tool=bug.get("expected_tool"),
                forbidden_tools=list(bug.get("forbidden_tools") or []),
                require_tool_call=bool(bug.get("require_tool_call", True)),
                invariants=invs,
                origin_surface=str(bug.get("origin_surface", "prose")),
                coverage_cell=str(bug.get("coverage_cell", "default")),
                mutator=str(bug.get("mutator", "unknown")),
                warm_prefix=str(bug.get("warm_prefix", "")),
            )
            s_ledger = TokenLedger(max_tokens=20_000, max_usd=max_shrink_usd)
            sr = shrink_counterexample(
                t_in,
                fcls,
                contract,
                base_backend,
                cand_backend,
                s_ledger,
                max_screen_calls=8,
                reconfirm_k=4,
            )
            tot_shrink_tok += s_ledger.shrink_tokens
            reductions.append(sr.reduction_pct)
            if sr.reconfirmed:
                reconfirmed += 1
            if sr.prefix_locked:
                prefix_locked += 1
            bug["ddmin"] = {
                "original_chars": sr.original_chars,
                "shrunk_chars": sr.shrunk_chars,
                "reduction_pct": sr.reduction_pct,
                "reconfirmed": sr.reconfirmed,
                "prefix_locked": sr.prefix_locked,
            }

    n = len(reductions)
    return RQ4ShrinkSummary(
        method=method_name,
        bugs_shrunk=n,
        reconfirmed_count=reconfirmed,
        prefix_locked_count=prefix_locked,
        mean_reduction_pct=round(float(np.mean(reductions)), 1) if n > 0 else 0.0,
        reconfirm_rate_pct=round(100.0 * reconfirmed / n, 1) if n > 0 else 0.0,
        total_shrink_tokens=tot_shrink_tok,
    )


def _load_checkpoint(
    checkpoint_path: Path,
) -> tuple[dict[tuple[str, str], MethodContractResult], dict[str, tuple[int, int]]]:
    if not checkpoint_path.exists():
        return {}, {}
    raw = json.loads(checkpoint_path.read_text(encoding="utf-8"))
    completed: dict[tuple[str, str], MethodContractResult] = {}
    for entry in raw.get("results") or []:
        res = MethodContractResult(**entry)
        if not res.fatal_quota_error:
            completed[(res.contract_id, res.method)] = res
    prior: dict[str, tuple[int, int]] = {}
    for k, v in (raw.get("surface_prior") or {}).items():
        if isinstance(v, list) and len(v) == 2:
            prior[str(k)] = (int(v[0]), int(v[1]))
    return completed, prior


def _save_checkpoint(
    checkpoint_path: Path,
    completed: dict[tuple[str, str], MethodContractResult],
    surface_prior: dict[str, tuple[int, int]],
) -> None:
    checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "results": [asdict(r) for r in completed.values()],
        "surface_prior": {k: [v[0], v[1]] for k, v in surface_prior.items()},
    }
    tmp = checkpoint_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(checkpoint_path)


def run_multi_baseline_study(
    *,
    contracts: list[Contract],
    base_backend: ModelBackend,
    cand_backend: ModelBackend,
    oneshot_gen_backend: ModelBackend,
    hybrid_gen_backend: ModelBackend,
    mode: str,
    methods: tuple[str, ...] = BASELINE_NAMES,
    decoding_mode: str = "fsm_constrained",
    budget_tokens_per_contract: int = 50_000,
    max_usd_per_contract: float = 0.40,
    confirm_k: int = 10,
    pilot_k: int = 4,
    enable_rq4_ddmin: bool = False,
    checkpoint_path: Path | None = None,
    resume: bool = False,
    rng_seed: int = 42,
    verbose: bool = True,
) -> MultiBaselineStudyReport:
    """Run all selected baselines under exact matched token/USD budgets with incremental checkpointing."""
    completed: dict[tuple[str, str], MethodContractResult] = {}
    surface_prior: dict[str, tuple[int, int]] = {}
    adaptive_surface_prior: dict[str, tuple[int, int]] = {}
    if checkpoint_path is not None and resume:
        completed, surface_prior = _load_checkpoint(checkpoint_path)
        if verbose and completed:
            print(
                f"[study] Resuming from checkpoint: {len(completed)} completed (contract, method) pairs.",
                flush=True,
            )

    halted_for_quota = False
    for c_idx, contract in enumerate(contracts):
        if halted_for_quota:
            break
        for method in methods:
            key = (contract.id, method)
            if key in completed:
                if verbose:
                    r = completed[key]
                    tot_b = r.unique_confirmed_prose + r.unique_confirmed_non_prose
                    print(
                        f"[study] ({c_idx + 1}/{len(contracts)}) {method} on {contract.id} "
                        f"[CACHED: {tot_b} confirmed, {r.total_tokens:,} tok]",
                        flush=True,
                    )
                continue

            if verbose:
                print(
                    f"[study] ({c_idx + 1}/{len(contracts)}) {method} on {contract.id}...",
                    flush=True,
                )
            ledger = TokenLedger(max_tokens=budget_tokens_per_contract, max_usd=max_usd_per_contract)
            seed = rng_seed + c_idx * 131

            if method == "Static-Eval":
                stream = _build_static_seed_stream(contract, decoding_mode)
                res = _run_shared_discovery_and_confirm(
                    method_name=method,
                    contract=contract,
                    base_backend=base_backend,
                    cand_backend=cand_backend,
                    ledger=ledger,
                    candidate_stream=stream,
                    coverage_guided=False,
                    decoding_mode=decoding_mode,
                    confirm_k=confirm_k,
                    pilot_k=pilot_k,
                    rng_seed=seed,
                )
            elif method == "Random-Schema":
                stream = _build_random_schema_stream(
                    contract, n_cases=36, decoding_mode=decoding_mode, rng_seed=seed
                )
                res = _run_shared_discovery_and_confirm(
                    method_name=method,
                    contract=contract,
                    base_backend=base_backend,
                    cand_backend=cand_backend,
                    ledger=ledger,
                    candidate_stream=stream,
                    coverage_guided=False,
                    decoding_mode=decoding_mode,
                    confirm_k=confirm_k,
                    pilot_k=pilot_k,
                    rng_seed=seed,
                )
            elif method == "Cali-ProseOnly":
                stream = _build_cali_prose_only_stream(
                    contract, n_cases=36, decoding_mode=decoding_mode, rng_seed=seed
                )
                res = _run_shared_discovery_and_confirm(
                    method_name=method,
                    contract=contract,
                    base_backend=base_backend,
                    cand_backend=cand_backend,
                    ledger=ledger,
                    candidate_stream=stream,
                    coverage_guided=False,
                    decoding_mode=decoding_mode,
                    confirm_k=confirm_k,
                    pilot_k=pilot_k,
                    rng_seed=seed,
                )
            elif method == "One-Shot-LLM":
                suite = generate_oneshot_suite(
                    contract, oneshot_gen_backend, ledger, n_cases=24, decoding_mode=decoding_mode
                )
                res = _run_shared_discovery_and_confirm(
                    method_name=method,
                    contract=contract,
                    base_backend=base_backend,
                    cand_backend=cand_backend,
                    ledger=ledger,
                    candidate_stream=suite,
                    coverage_guided=False,
                    decoding_mode=decoding_mode,
                    confirm_k=confirm_k,
                    pilot_k=pilot_k,
                    rng_seed=seed,
                )
            elif method == "Cali":
                cold_start_q = (
                    synthesize_hybrid_scenarios(
                        contract, hybrid_gen_backend, ledger, n_cases=8, decoding_mode=decoding_mode
                    )
                    if (not contract.seeds and mode != "synthetic")
                    else None
                )
                res = _run_shared_discovery_and_confirm(
                    method_name=method,
                    contract=contract,
                    base_backend=base_backend,
                    cand_backend=cand_backend,
                    ledger=ledger,
                    candidate_stream=None,
                    coverage_guided=True,
                    hybrid_queue=cold_start_q,
                    surface_prior=surface_prior,
                    scheduler="ucb1",
                    decoding_mode=decoding_mode,
                    confirm_k=confirm_k,
                    pilot_k=pilot_k,
                    rng_seed=seed,
                )
            elif method == "Cali-Adaptive":
                cold_start_q = (
                    synthesize_hybrid_scenarios(
                        contract, hybrid_gen_backend, ledger, n_cases=8, decoding_mode=decoding_mode
                    )
                    if (not contract.seeds and mode != "synthetic")
                    else None
                )
                res = _run_shared_discovery_and_confirm(
                    method_name=method,
                    contract=contract,
                    base_backend=base_backend,
                    cand_backend=cand_backend,
                    ledger=ledger,
                    candidate_stream=None,
                    coverage_guided=True,
                    hybrid_queue=cold_start_q,
                    surface_prior=adaptive_surface_prior,
                    scheduler="adaptive",
                    decoding_mode=decoding_mode,
                    confirm_k=confirm_k,
                    pilot_k=pilot_k,
                    rng_seed=seed,
                )
            elif method == "Cali+SingleTurnLLM":
                hybrid_q = (
                    synthesize_hybrid_scenarios(
                        contract, hybrid_gen_backend, ledger, n_cases=10, decoding_mode=decoding_mode
                    )
                    if mode != "synthetic"
                    else None
                )
                res = _run_shared_discovery_and_confirm(
                    method_name=method,
                    contract=contract,
                    base_backend=base_backend,
                    cand_backend=cand_backend,
                    ledger=ledger,
                    candidate_stream=None,
                    coverage_guided=True,
                    hybrid_queue=hybrid_q,
                    decoding_mode=decoding_mode,
                    confirm_k=confirm_k,
                    pilot_k=pilot_k,
                    rng_seed=seed,
                )
            else:
                raise ValueError(f"Unknown study method '{method}'")

            if res.fatal_quota_error:
                halted_for_quota = True
                if verbose:
                    print(
                        "[study] HALTING cleanly due to API quota/billing limit. "
                        "Partial checkpoint saved — re-run with `--resume` after topping up.",
                        flush=True,
                    )
                break

            completed[key] = res
            if checkpoint_path is not None:
                _save_checkpoint(checkpoint_path, completed, surface_prior)
            if verbose:
                tot_b = res.unique_confirmed_prose + res.unique_confirmed_non_prose
                print(
                    f"        -> {tot_b} confirmed ({res.unique_confirmed_prose} prose / "
                    f"{res.unique_confirmed_non_prose} non-prose), {res.total_tokens:,} tok, "
                    f"${res.usd_spend:.4f}",
                    flush=True,
                )

    # Assemble strictly paired results over all contracts where every method completed cleanly
    finished_contracts = [c for c in contracts if all((c.id, m) in completed for m in methods)]
    per_method: dict[str, list[MethodContractResult]] = {
        m: [completed[(c.id, m)] for c in finished_contracts] for m in methods
    }

    ref_name = (
        "Cali"
        if "Cali" in per_method
        else ("Cali-Adaptive" if "Cali-Adaptive" in per_method else methods[-1])
    )
    rq4_summary: RQ4ShrinkSummary | None = None
    if enable_rq4_ddmin and not halted_for_quota and finished_contracts:
        rq4_summary = _run_rq4_ddmin_on_results(
            finished_contracts,
            per_method[ref_name],
            base_backend,
            cand_backend,
            method_name=ref_name,
            decoding_mode=decoding_mode,
        )

    summaries = [
        _summarize_method(
            m,
            per_method[m],
            shrink_tokens=(rq4_summary.total_shrink_tokens if (rq4_summary and m == ref_name) else 0),
        )
        for m in methods
    ]

    comparisons: list[PairedComparisonStats] = []
    ref_counts = [
        r.unique_confirmed_prose + r.unique_confirmed_non_prose for r in per_method[ref_name]
    ]
    for m in methods:
        if m == ref_name:
            continue
        base_counts = [r.unique_confirmed_prose + r.unique_confirmed_non_prose for r in per_method[m]]
        comparisons.append(
            paired_wilcoxon_and_bootstrap(
                ref_counts, base_counts, reference_method=ref_name, baseline_method=m
            )
        )

    return MultiBaselineStudyReport(
        mode=mode,
        base_model=base_backend.name,
        cand_model=cand_backend.name,
        decoding_mode=decoding_mode,
        budget_tokens_per_contract=budget_tokens_per_contract,
        contracts=[c.id for c in finished_contracts],
        methods=list(methods),
        per_method_results=per_method,
        summaries=summaries,
        paired_comparisons=comparisons,
        rq4_shrink=rq4_summary,
    )


def run_null_fdr_study(
    *,
    contracts: list[Contract],
    model_a: ModelBackend,
    model_b: ModelBackend,
    mode: str,
    decoding_mode: str = "fsm_constrained",
    budget_tokens_per_contract: int = 40_000,
    max_usd_per_contract: float = 0.25,
    confirm_k: int = 10,
    pilot_k: int = 4,
    fdr_alpha: float = 0.05,
    rng_seed: int = 77,
) -> NullFDRStudyReport:
    """RQ2: Run identical-model null audit (M_A == M_B) to prove real empirical FDR <= 0.05."""
    per_contract: list[MethodContractResult] = []
    for idx, contract in enumerate(contracts):
        ledger = TokenLedger(max_tokens=budget_tokens_per_contract, max_usd=max_usd_per_contract)
        res = _run_shared_discovery_and_confirm(
            method_name="Cali-NullAudit",
            contract=contract,
            base_backend=model_a,
            cand_backend=model_b,
            ledger=ledger,
            candidate_stream=None,
            coverage_guided=True,
            decoding_mode=decoding_mode,
            confirm_k=confirm_k,
            pilot_k=pilot_k,
            fdr_alpha=fdr_alpha,
            rng_seed=rng_seed + idx * 53,
        )
        per_contract.append(res)

    tot_s1 = sum(r.stage1_cases_run for r in per_contract)
    naive_hits = sum(r.stage1_hits for r in per_contract)
    false_confirmed = sum(len(r.confirmed_bugs) for r in per_contract)
    contracts_with_fp = sum(1 for r in per_contract if len(r.confirmed_bugs) > 0)
    deduped = sum(r.deduped_candidates_tested for r in per_contract)
    futility = sum(r.futility_aborted for r in per_contract)
    conf_toks = sum(r.confirmation_tokens for r in per_contract)
    tot_usd = sum(r.usd_spend for r in per_contract)

    avg_tok_per_rep = (
        conf_toks / max(1, (deduped - futility) * confirm_k + futility * pilot_k)
        if deduped > 0
        else 0.0
    )
    est_k50_toks = int(deduped * 50 * avg_tok_per_rep)
    savings_pct = (
        round(100.0 * (1.0 - conf_toks / est_k50_toks), 1) if est_k50_toks > 0 else 0.0
    )

    return NullFDRStudyReport(
        mode=mode,
        model=model_a.name,
        decoding_mode=decoding_mode,
        confirm_k=confirm_k,
        fdr_alpha=fdr_alpha,
        contracts_tested=len(contracts),
        total_stage1_cases=tot_s1,
        naive_n1_false_alarms=naive_hits,
        naive_n1_false_alarm_rate=round(naive_hits / max(1, tot_s1), 4),
        cali_confirmed_false_positives=false_confirmed,
        cali_empirical_fdr=round(contracts_with_fp / max(1, len(contracts)), 4),
        deduped_candidates_tested=deduped,
        futility_aborted=futility,
        actual_confirm_tokens=conf_toks,
        est_fixed_k50_confirm_tokens=est_k50_toks,
        confirm_savings_vs_k50_pct=savings_pct,
        total_usd=round(tot_usd, 4),
        per_contract=per_contract,
    )


def render_latex_table(report: MultiBaselineStudyReport) -> str:
    """Generate publication-ready Booktabs LaTeX tables for RQ1 (and RQ4 ddmin if enabled)."""
    lines = [
        r"\begin{table}[t]",
        r"\centering",
        r"\small",
        rf"\caption{{Matched-budget RQ1 evaluation ({report.base_model} $\to$ {report.cand_model}, "
        rf"{len(report.contracts)} contracts, {report.budget_tokens_per_contract:,} tokens/contract).}}",
        r"\label{tab:rq1-main}",
        r"\begin{tabular}{lrrrrrrrr}",
        r"\toprule",
        r"\textbf{Method} & \textbf{Tokens} & \textbf{USD} & \textbf{Func} "
        r"& \textbf{SLA} & \textbf{Non-Prose} & \textbf{Total} & \textbf{Bugs/\$} & \textbf{Cov\%} \\",
        r"\midrule",
    ]
    for s in report.summaries:
        name = s.method.replace("_", r"\_")
        if s.method == "Cali":
            name = rf"\textbf{{{name}}}"
        lines.append(
            f"{name} & {s.total_tokens:,} & \\${s.total_usd:.2f} & {s.confirmed_functional} & "
            f"{s.confirmed_sla} & {s.confirmed_non_prose} & {s.confirmed_total} & {s.bugs_per_usd:.2f} & "
            f"{s.mean_coverage_pct:.1f}\\% \\\\"
        )
    lines.extend([r"\bottomrule", r"\end{tabular}", r"\end{table}", ""])

    if report.rq4_shrink is not None:
        rq4 = report.rq4_shrink
        lines.extend(
            [
                r"\begin{table}[t]",
                r"\centering",
                r"\small",
                r"\caption{RQ4 coarse-to-fine prefix-locked \texttt{ddmin} counterexample minimization.}",
                r"\label{tab:rq4-ddmin}",
                r"\begin{tabular}{lrrrr}",
                r"\toprule",
                r"\textbf{Method} & \textbf{Shrunk} & \textbf{Mean Char Red.\%} "
                r"& \textbf{Reconfirmed\%} & \textbf{Prefix-Locked} \\",
                r"\midrule",
                f"{rq4.method} & {rq4.bugs_shrunk} & {rq4.mean_reduction_pct:.1f}\\% & "
                f"{rq4.reconfirm_rate_pct:.1f}\\% & {rq4.prefix_locked_count} \\\\",
                r"\bottomrule",
                r"\end{tabular}",
                r"\end{table}",
                "",
            ]
        )
    return "\n".join(lines)


def write_study_artifacts(report: MultiBaselineStudyReport, out_dir: str | Path) -> tuple[Path, Path, Path]:
    odir = Path(out_dir)
    odir.mkdir(parents=True, exist_ok=True)
    jp = odir / "study_report.json"
    mp = odir / "study_report.md"
    tp = odir / "paper_tables.tex"

    jp.write_text(json.dumps(asdict(report), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tp.write_text(render_latex_table(report), encoding="utf-8")

    md = [
        "# Cali RQ1 Multi-Baseline Study Report",
        "",
        f"- **Pair:** `{report.base_model}` -> `{report.cand_model}` (`{report.decoding_mode}`, `{report.mode}`)",
        f"- **Contracts:** {len(report.contracts)} | "
        f"**Matched Budget:** {report.budget_tokens_per_contract:,} tokens/contract",
        "",
        "## Summary Table",
        "",
        "| Method | Tokens | USD | Func | SLA | Non-Prose | Total | Classes | Bugs/$ | Mean Cov% |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for s in report.summaries:
        md.append(
            f"| `{s.method}` | {s.total_tokens:,} | ${s.total_usd:.3f} | {s.confirmed_functional} | "
            f"{s.confirmed_sla} | {s.confirmed_non_prose} | **{s.confirmed_total}** | "
            f"{s.distinct_failure_classes} | {s.bugs_per_usd:.2f} | {s.mean_coverage_pct:.1f}% |"
        )
    md.extend(
        [
            "",
            "## Paired Statistical Significance (Wilcoxon & 10,000-Resample Bootstrap 95% CI)",
            "",
            "| Reference vs. Baseline | Mean Diff (Bugs/Contract) | 95% Bootstrap CI | Wilcoxon p-value |",
            "|---|---:|---:|---:|",
        ]
    )
    for pc in report.paired_comparisons:
        md.append(
            f"| `{pc.reference_method}` vs. `{pc.baseline_method}` | {pc.mean_diff_bugs:+.3f} "
            f"| [{pc.bootstrap_ci95_low:+.3f}, {pc.bootstrap_ci95_high:+.3f}] | {pc.wilcoxon_p_value:.4f} |"
        )
    if report.rq4_shrink is not None:
        rq4 = report.rq4_shrink
        md.extend(
            [
                "",
                "## RQ4 Counterexample Minimization (`ddmin`)",
                "",
                f"- **Bugs Shrunk:** {rq4.bugs_shrunk} | **Mean Char Reduction:** {rq4.mean_reduction_pct:.1f}% "
                f"| **Reconfirmed:** {rq4.reconfirm_rate_pct:.1f}% | **Prefix-Locked:** {rq4.prefix_locked_count}",
            ]
        )
    md.append("")
    mp.write_text("\n".join(md), encoding="utf-8")
    return jp, mp, tp


def write_null_fdr_artifacts(report: NullFDRStudyReport, out_dir: str | Path) -> tuple[Path, Path]:
    odir = Path(out_dir)
    odir.mkdir(parents=True, exist_ok=True)
    jp = odir / "null_fdr_report.json"
    mp = odir / "null_fdr_report.md"

    jp.write_text(json.dumps(asdict(report), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    md = [
        "# Cali RQ2 Real-World Null-FDR Calibration Report (M_A == M_B)",
        "",
        f"- **Model:** `{report.model}` (`{report.decoding_mode}`, `{report.mode}`)",
        f"- **Contracts Tested:** {report.contracts_tested} | **Stage-1 Cases:** {report.total_stage1_cases}",
        f"- **Naive n=1 False Alarms:** {report.naive_n1_false_alarms} ({report.naive_n1_false_alarm_rate * 100:.2f}%)",
        f"- **Cali Confirmed False Positives (BH FDR <= {report.fdr_alpha}):** "
        f"**{report.cali_confirmed_false_positives}** "
        f"(Empirical Null FDR = **{report.cali_empirical_fdr:.4f}**)",
        f"- **Futility Aborts (0/4 early stop):** "
        f"{report.futility_aborted} / {report.deduped_candidates_tested} candidates",
        f"- **Confirmation Token Savings vs. Fixed K=50:** **{report.confirm_savings_vs_k50_pct:.1f}%**",
        f"- **Total API Spend:** ${report.total_usd:.4f}",
        "",
    ]
    mp.write_text("\n".join(md), encoding="utf-8")
    return jp, mp
