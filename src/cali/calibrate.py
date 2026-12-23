"""MigBench-v1 SHA-256 sealing and difficulty calibration engine (`cali calibrate`)."""

from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from cali.contract import Contract, TestInput, load_contract
from cali.oracle import FailureClass, VerdictKind, check_contract_compliance, evaluate_pair
from cali.runner import ModelBackend, TokenLedger


@dataclass
class SeedCalibrationRecord:
    contract_id: str
    seed_id: str
    tags: list[str]
    verdict: str
    failure_class: str | None
    detail: str
    base_passed: bool
    cand_passed: bool
    base_tokens: int
    cand_tokens: int
    base_reasoning_tokens: int
    cand_reasoning_tokens: int
    base_response: dict[str, Any]
    cand_response: dict[str, Any]


@dataclass
class ContractCalibrationSummary:
    contract_id: str
    total_seeds: int
    base_passed: int
    cand_passed: int
    functional_regressions: int
    sla_breaches: int
    leapfrogs: int
    both_fail: int
    api_errors: int


@dataclass
class CalibrationReport:
    mode: str
    base_model: str
    cand_model: str
    decoding_mode: str
    total_seeds: int
    base_pass_rate: float
    cand_pass_rate: float
    functional_regression_rate: float
    sla_breach_rate: float
    total_regression_rate: float
    both_fail_rate: float
    verdict: str
    rationale: str
    total_tokens: int
    usd_spend: float
    contracts: list[ContractCalibrationSummary] = field(default_factory=list)
    records: list[SeedCalibrationRecord] = field(default_factory=list)


def seal_benchmark_manifest(benchmark_dir: str | Path, *, benchmark_name: str | None = None) -> Path:
    """Compute SHA-256 hashes for every contract JSON in `benchmark_dir` and write manifest.sha256.json."""
    bdir = Path(benchmark_dir)
    files = sorted(p for p in bdir.glob("*.json") if p.name != "manifest.sha256.json")
    if not files:
        raise ValueError(f"No contract JSON files found in {bdir}")
    manifest = {
        "benchmark": benchmark_name or bdir.name,
        "contract_count": len(files),
        "contracts": {p.name: hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest() for p in files},
    }
    out = bdir / "manifest.sha256.json"
    out.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return out


def validate_contract_integrity(contract: Contract) -> list[str]:
    """Static structural audit ensuring every seed references valid tools and schema properties."""
    errors: list[str] = []
    tmap = contract.tool_map()
    if not contract.tools:
        errors.append(f"{contract.id}: has 0 tools")
    if not contract.seeds:
        errors.append(f"{contract.id}: has 0 seeds")

    for s in contract.seeds:
        if s.expected_tool and s.expected_tool not in tmap:
            errors.append(f"{contract.id}/{s.id}: expected_tool '{s.expected_tool}' not in tools")
        for ft in s.forbidden_tools:
            if ft not in tmap:
                errors.append(f"{contract.id}/{s.id}: forbidden_tool '{ft}' not in tools")
        if s.expected_tool and s.expected_tool in s.forbidden_tools:
            errors.append(f"{contract.id}/{s.id}: expected_tool '{s.expected_tool}' is also forbidden")
        for inv in s.invariants:
            if inv.tool and inv.tool not in tmap:
                errors.append(f"{contract.id}/{s.id}: invariant tool '{inv.tool}' not in tools")
            elif inv.tool and inv.arg:
                props = tmap[inv.tool].input_schema.get("properties") or {}
                if inv.arg not in props:
                    errors.append(
                        f"{contract.id}/{s.id}: invariant arg '{inv.arg}' not in {inv.tool}.properties"
                    )
    return errors


def load_benchmark_contracts(benchmark_dir: str | Path) -> list[Contract]:
    bdir = Path(benchmark_dir)
    files = sorted(p for p in bdir.glob("*.json") if p.name != "manifest.sha256.json")
    return [load_contract(p) for p in files]


def run_calibration(
    *,
    contracts: list[Contract],
    base_backend: ModelBackend,
    cand_backend: ModelBackend,
    mode: str,
    decoding_mode: str = "fsm_constrained",
    max_usd: float = 0.60,
    seed: int = 42,
) -> CalibrationReport:
    """Evaluate every seed in `contracts` on (M_A, M_B) to audit benchmark difficulty sweet spot."""
    ledger = TokenLedger(max_tokens=10_000_000, max_usd=max_usd)
    records: list[SeedCalibrationRecord] = []
    summaries: list[ContractCalibrationSummary] = []

    tot_seeds = 0
    tot_base_ok = 0
    tot_cand_ok = 0
    tot_func_reg = 0
    tot_sla_reg = 0
    tot_both_fail = 0

    for c_idx, contract in enumerate(contracts):
        c_base_ok = 0
        c_cand_ok = 0
        c_func_reg = 0
        c_sla_reg = 0
        c_leap = 0
        c_both = 0
        c_err = 0

        for s_idx, s in enumerate(contract.seeds):
            if ledger.exhausted():
                break
            t_in = TestInput(
                case_id=f"cal_{contract.id}_{s.id}",
                contract_id=contract.id,
                messages=copy.deepcopy(s.messages),
                tools=list(contract.tools),
                tool_choice=contract.tool_choice,
                max_tokens=contract.default_max_tokens,
                decoding_mode=decoding_mode,
                effort_level=contract.effort_level,
                expected_tool=s.expected_tool,
                forbidden_tools=list(s.forbidden_tools),
                require_tool_call=s.require_tool_call,
                invariants=list(s.invariants),
                coverage_cell=f"seed::{s.id}",
                mutator="seed",
            )
            ra = base_backend.invoke(t_in, contract.system_prompt, temperature=0.0, seed=seed + c_idx * 100 + s_idx)
            rb = cand_backend.invoke(t_in, contract.system_prompt, temperature=0.0, seed=seed + c_idx * 100 + s_idx)
            for m, r in ((base_backend, ra), (cand_backend, rb)):
                ledger.record(
                    bucket="discovery",
                    prompt_tokens=r.prompt_tokens,
                    completion_tokens=r.completion_tokens,
                    reasoning_tokens=r.reasoning_tokens,
                    cost_per_1m_in=m.capabilities.cost_per_1m_in,
                    cost_per_1m_out=m.capabilities.cost_per_1m_out,
                )

            if ra.error or rb.error:
                c_err += 1
            va = check_contract_compliance(t_in, ra, contract)
            vb = check_contract_compliance(t_in, rb, contract)
            v = evaluate_pair(t_in, ra, rb, contract)

            a_ok = len(va) == 0
            b_ok = len(vb) == 0 and v.kind != VerdictKind.HARD_REGRESSION

            tot_seeds += 1
            if a_ok:
                c_base_ok += 1
                tot_base_ok += 1
            if b_ok:
                c_cand_ok += 1
                tot_cand_ok += 1

            if v.kind == VerdictKind.HARD_REGRESSION:
                if v.failure_class == FailureClass.COST_LATENCY_SLA_BREACH:
                    c_sla_reg += 1
                    tot_sla_reg += 1
                else:
                    c_func_reg += 1
                    tot_func_reg += 1
            elif v.kind == VerdictKind.LEAPFROG_IMPROVEMENT:
                c_leap += 1
            elif v.kind == VerdictKind.BOTH_FAIL:
                c_both += 1
                tot_both_fail += 1

            records.append(
                SeedCalibrationRecord(
                    contract_id=contract.id,
                    seed_id=s.id,
                    tags=list(s.tags),
                    verdict=v.kind.value,
                    failure_class=v.failure_class.value if v.failure_class else None,
                    detail=v.detail,
                    base_passed=a_ok,
                    cand_passed=b_ok,
                    base_tokens=ra.total_tokens,
                    cand_tokens=rb.total_tokens,
                    base_reasoning_tokens=ra.reasoning_tokens,
                    cand_reasoning_tokens=rb.reasoning_tokens,
                    base_response=ra.to_compact_dict(),
                    cand_response=rb.to_compact_dict(),
                )
            )

        summaries.append(
            ContractCalibrationSummary(
                contract_id=contract.id,
                total_seeds=len(contract.seeds),
                base_passed=c_base_ok,
                cand_passed=c_cand_ok,
                functional_regressions=c_func_reg,
                sla_breaches=c_sla_reg,
                leapfrogs=c_leap,
                both_fail=c_both,
                api_errors=c_err,
            )
        )

    denom = max(1, tot_seeds)
    base_rate = tot_base_ok / denom
    cand_rate = tot_cand_ok / denom
    func_reg_rate = tot_func_reg / denom
    sla_rate = tot_sla_reg / denom
    tot_reg_rate = (tot_func_reg + tot_sla_reg) / denom
    both_rate = tot_both_fail / denom

    if base_rate < 0.85:
        verdict = "NEEDS_SEED_AUDIT"
        rationale = (
            f"Baseline pass rate is {base_rate * 100:.1f}% (<85%); inspect BOTH_FAIL/LEAPFROG seeds "
            "to rule out ambiguous instructions before sealing."
        )
    elif tot_reg_rate >= 0.08:
        verdict = "CALIBRATED_SWEET_SPOT"
        rationale = (
            f"Sweet spot hit: baseline passed {base_rate * 100:.1f}%, while candidate showed "
            f"{tot_reg_rate * 100:.1f}% regressions ({func_reg_rate * 100:.1f}% functional + "
            f"{sla_rate * 100:.1f}% SLA verbosity)."
        )
    else:
        verdict = "TOO_EASY_FOR_PAIR"
        rationale = (
            f"Baseline passed {base_rate * 100:.1f}% and candidate regressed on only "
            f"{tot_reg_rate * 100:.1f}% (<8%). Consider harder multi-rule interactions or a sharper migration gap."
        )

    return CalibrationReport(
        mode=mode,
        base_model=base_backend.name,
        cand_model=cand_backend.name,
        decoding_mode=decoding_mode,
        total_seeds=tot_seeds,
        base_pass_rate=round(base_rate, 4),
        cand_pass_rate=round(cand_rate, 4),
        functional_regression_rate=round(func_reg_rate, 4),
        sla_breach_rate=round(sla_rate, 4),
        total_regression_rate=round(tot_reg_rate, 4),
        both_fail_rate=round(both_rate, 4),
        verdict=verdict,
        rationale=rationale,
        total_tokens=ledger.total_tokens,
        usd_spend=round(ledger.usd_spend, 4),
        contracts=summaries,
        records=records,
    )


def write_calibration_artifacts(report: CalibrationReport, out_dir: str | Path) -> tuple[Path, Path]:
    odir = Path(out_dir)
    odir.mkdir(parents=True, exist_ok=True)
    jp = odir / "calibration_report.json"
    mp = odir / "calibration_report.md"

    jp.write_text(json.dumps(asdict(report), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    lines = [
        "# Cali MigBench Difficulty Calibration Report",
        "",
        f"- **Pair:** `{report.base_model}` -> `{report.cand_model}` (`{report.decoding_mode}`, `{report.mode}`)",
        f"- **Verdict:** **`{report.verdict}`** — {report.rationale}",
        f"- **Totals:** {report.total_seeds} seeds | Base Pass: **{report.base_pass_rate * 100:.1f}%** | "
        f"Cand Pass: **{report.cand_pass_rate * 100:.1f}%** | "
        f"Functional Reg: **{report.functional_regression_rate * 100:.1f}%** | "
        f"SLA Breach: **{report.sla_breach_rate * 100:.1f}%** | Spend: **${report.usd_spend:.4f}**",
        "",
        "| Contract | Seeds | Base Pass | Cand Pass | Func Reg | SLA Breach | Leapfrog | Both Fail |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for cs in report.contracts:
        lines.append(
            f"| `{cs.contract_id}` | {cs.total_seeds} | {cs.base_passed} | {cs.cand_passed} "
            f"| {cs.functional_regressions} | {cs.sla_breaches} | {cs.leapfrogs} | {cs.both_fail} |"
        )
    flagged = [r for r in report.records if not r.base_passed or r.verdict == VerdictKind.HARD_REGRESSION.value]
    if flagged:
        lines.extend(["", "## Regressions & Baseline Audit Flags", ""])
        for r in flagged:
            lines.append(
                f"- `{r.contract_id}/{r.seed_id}` -> **{r.verdict}** "
                f"({r.failure_class or 'n/a'}): {r.detail}"
            )
    lines.append("")
    mp.write_text("\n".join(lines), encoding="utf-8")
    return jp, mp
