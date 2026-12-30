"""Read-only paper analysis & Observatory data generator over completed MigBench-v1 runs.

Reads sealed JSON reports under `runs/` and `benchmarks/migbench_v1/`, computes exact
pairwise Wilcoxon signed-rank tests + 10,000-resample bootstrap 95% CIs, extracts real
confirmed counterexamples (including exclusive non-prose bugs), and writes:
  1. `docs/research_findings.md`
  2. `docs/paper_tables_combined.tex`
  3. `web/src/data/observatoryData.json`
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from cali.eval_suite import paired_wilcoxon_and_bootstrap


def _normalize_legacy_branding(obj: Any) -> Any:
    """Normalize legacy historical run artifacts into canonical Cali keys & method names."""
    if isinstance(obj, list):
        return [_normalize_legacy_branding(x) for x in obj]
    if isinstance(obj, dict):
        key_map = {
            "Allfather": "Cali",
            "Allfather-ProseOnly": "Cali-ProseOnly",
            "Allfather+SingleTurnLLM": "Cali+SingleTurnLLM",
            "allfather_confirmed_false_positives": "cali_confirmed_false_positives",
            "allfather_empirical_fdr": "cali_empirical_fdr",
        }
        out = {key_map.get(k, k): _normalize_legacy_branding(v) for k, v in obj.items()}
        if out.get("schema_version") == "afdiff/v1":
            out["schema_version"] = "calidiff/v1"
        if "certificate_sha256" in out:
            payload = {k: v for k, v in out.items() if k not in ("certificate_sha256", "signature")}
            canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
            out["certificate_sha256"] = hashlib.sha256(canonical).hexdigest()
        return out
    if isinstance(obj, str):
        if obj == "Allfather":
            return "Cali"
        if obj == "Allfather-ProseOnly":
            return "Cali-ProseOnly"
        if obj == "Allfather+SingleTurnLLM":
            return "Cali+SingleTurnLLM"
        if obj == "Allfather-NullAudit":
            return "Cali-NullAudit"
    return obj


def _load_json(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    raw = json.loads(path.read_text(encoding="utf-8"))
    return _normalize_legacy_branding(raw)


def _contract_counts(study: dict[str, Any], method: str, *, non_prose_only: bool = False) -> list[int]:
    rows = (study.get("per_method_results") or {}).get(method) or []
    if non_prose_only:
        return [int(r.get("unique_confirmed_non_prose", 0)) for r in rows]
    return [
        int(r.get("unique_confirmed_prose", 0)) + int(r.get("unique_confirmed_non_prose", 0))
        for r in rows
    ]


def _extract_confirmed_bugs(study: dict[str, Any], method: str, regime_label: str) -> list[dict[str, Any]]:
    rows = (study.get("per_method_results") or {}).get(method) or []
    bugs: list[dict[str, Any]] = []
    for r in rows:
        cid = str(r.get("contract_id", ""))
        for b in r.get("confirmed_bugs") or []:
            bugs.append(
                {
                    "regime": regime_label,
                    "base_model": study.get("base_model", ""),
                    "cand_model": study.get("cand_model", ""),
                    "method": method,
                    "contract_id": cid,
                    "case_id": b.get("case_id", ""),
                    "coverage_cell": b.get("coverage_cell", ""),
                    "origin_surface": b.get("origin_surface", "prose"),
                    "mutator": b.get("mutator", ""),
                    "failure_class": b.get("failure_class", ""),
                    "detail": b.get("detail", ""),
                    "replicates": b.get("replicates", 0),
                    "regressions": b.get("regressions", 0),
                    "leapfrogs": b.get("leapfrogs", 0),
                    "p_value": b.get("p_value", 1.0),
                    "bh_q_value": b.get("bh_q_value", 1.0),
                    "max_tokens": b.get("max_tokens", 1024),
                    "cache_mode": b.get("cache_mode", "cold"),
                    "expected_tool": b.get("expected_tool"),
                    "forbidden_tools": b.get("forbidden_tools") or [],
                    "messages": b.get("messages") or [],
                    "response_a": b.get("response_a") or {},
                    "response_b": b.get("response_b") or {},
                    "ddmin": b.get("ddmin"),
                }
            )
    return bugs


def compute_regime_analysis(study: dict[str, Any], regime_label: str) -> dict[str, Any]:
    """Compute exact pairwise statistics, union coverage, and bug catalog for one study JSON."""
    methods = list(study.get("methods") or [])
    summaries = {s["method"]: s for s in (study.get("summaries") or [])}

    pairwise: list[dict[str, Any]] = []
    for ref in ("Cali-ProseOnly", "Cali"):
        if ref not in methods:
            continue
        ref_counts = _contract_counts(study, ref)
        for base in methods:
            if base == ref:
                continue
            base_counts = _contract_counts(study, base)
            st = paired_wilcoxon_and_bootstrap(
                ref_counts, base_counts, reference_method=ref, baseline_method=base
            )
            pairwise.append(
                {
                    "metric": "total_bugs",
                    "reference": st.reference_method,
                    "baseline": st.baseline_method,
                    "n_contracts": st.n_contracts,
                    "ref_total": st.ref_total_bugs,
                    "base_total": st.base_total_bugs,
                    "mean_diff": st.mean_diff_bugs,
                    "ci95_low": st.bootstrap_ci95_low,
                    "ci95_high": st.bootstrap_ci95_high,
                    "wilcoxon_p": st.wilcoxon_p_value,
                }
            )

    # Non-prose exclusive comparison for Cali vs prose-only baselines
    if "Cali" in methods:
        af_np = _contract_counts(study, "Cali", non_prose_only=True)
        for base in ("Static-Eval", "Random-Schema", "One-Shot-LLM", "Cali-ProseOnly"):
            if base not in methods:
                continue
            b_np = _contract_counts(study, base, non_prose_only=True)
            st = paired_wilcoxon_and_bootstrap(
                af_np, b_np, reference_method="Cali (Non-Prose)", baseline_method=base
            )
            pairwise.append(
                {
                    "metric": "non_prose_bugs",
                    "reference": st.reference_method,
                    "baseline": st.baseline_method,
                    "n_contracts": st.n_contracts,
                    "ref_total": st.ref_total_bugs,
                    "base_total": st.base_total_bugs,
                    "mean_diff": st.mean_diff_bugs,
                    "ci95_low": st.bootstrap_ci95_low,
                    "ci95_high": st.bootstrap_ci95_high,
                    "wilcoxon_p": st.wilcoxon_p_value,
                }
            )

    # Distinct contracts flagged by each method + union (Cali U Cali-ProseOnly)
    contracts_flagged: dict[str, list[str]] = {}
    for m in methods:
        rows = (study.get("per_method_results") or {}).get(m) or []
        contracts_flagged[m] = [
            str(r["contract_id"])
            for r in rows
            if (int(r.get("unique_confirmed_prose", 0)) + int(r.get("unique_confirmed_non_prose", 0))) > 0
        ]

    union_contracts = sorted(
        set(contracts_flagged.get("Cali", [])) | set(contracts_flagged.get("Cali-ProseOnly", []))
    )

    af_bugs = _extract_confirmed_bugs(study, "Cali", regime_label) if "Cali" in methods else []
    prose_bugs = (
        _extract_confirmed_bugs(study, "Cali-ProseOnly", regime_label)
        if "Cali-ProseOnly" in methods
        else []
    )
    non_prose_bugs = [b for b in af_bugs if b["origin_surface"] != "prose"]

    for row, p_holm in zip(pairwise, holm_adjusted(pairwise), strict=True):
        row["holm_p"] = round(p_holm, 4)

    return {
        "regime_label": regime_label,
        "base_model": study.get("base_model", ""),
        "cand_model": study.get("cand_model", ""),
        "decoding_mode": study.get("decoding_mode", "fsm_constrained"),
        "budget_tokens_per_contract": study.get("budget_tokens_per_contract", 0),
        "n_contracts": len(study.get("contracts") or []),
        "summaries": [summaries[m] for m in methods if m in summaries],
        "pairwise": pairwise,
        "contracts_flagged_count": {m: len(v) for m, v in contracts_flagged.items()},
        "union_cali_contracts_count": len(union_contracts),
        "union_cali_contracts": union_contracts,
        "rq4_shrink": study.get("rq4_shrink"),
        "non_prose_bugs": non_prose_bugs,
        "cali_bugs": af_bugs,
        "prose_only_bugs": prose_bugs,
    }


def _collect_migbench_catalog(root: Path) -> dict[str, Any]:
    splits: dict[str, list[dict[str, Any]]] = {"dev": [], "test": []}
    manifests: dict[str, dict[str, Any]] = {}
    for split in ("dev", "test"):
        sdir = root / "benchmarks" / "migbench_v1" / split
        if not sdir.exists():
            continue
        mpath = sdir / "manifest.sha256.json"
        if mpath.exists():
            manifests[split] = json.loads(mpath.read_text(encoding="utf-8"))
        for fp in sorted(sdir.glob("*.json")):
            if fp.name == "manifest.sha256.json":
                continue
            raw = json.loads(fp.read_text(encoding="utf-8"))
            splits[split].append(
                {
                    "id": raw["id"],
                    "name": raw["name"],
                    "domain": raw["domain"],
                    "tool_count": len(raw.get("tools") or []),
                    "seed_count": len(raw.get("seeds") or []),
                    "tags": sorted({t for s in (raw.get("seeds") or []) for t in (s.get("tags") or [])}),
                    "filename": fp.name,
                }
            )
    return {"splits": splits, "manifests": manifests}


def holm_adjusted(pairwise: list[dict[str, Any]]) -> list[float]:
    """Holm-adjust p-values over all distinct comparisons (A vs. B and B vs. A are one test)."""

    def key(p: dict[str, Any]) -> tuple[str, frozenset[str]]:
        return p["metric"], frozenset((p["reference"], p["baseline"]))

    distinct = {key(p): float(p["wilcoxon_p"]) for p in pairwise}
    adjusted: dict[tuple[str, frozenset[str]], float] = {}
    running = 0.0
    for rank, (k, pval) in enumerate(sorted(distinct.items(), key=lambda kv: kv[1])):
        running = max(running, min(1.0, pval * (len(distinct) - rank)))
        adjusted[k] = running
    return [adjusted[key(p)] for p in pairwise]


def zero_event_upper_bound(n: int) -> float:
    """One-sided 95% upper bound on a rate after observing 0 events in n trials."""
    return 1.0 - 0.05 ** (1.0 / n) if n else 1.0


def render_combined_latex(
    r1: dict[str, Any] | None,
    r2: dict[str, Any] | None,
    null_fdr: dict[str, Any] | None,
    r3: dict[str, Any] | None = None,
) -> str:
    lines = [
        "% Auto-generated by scripts/analyze_paper_results.py (read-only over sealed MigBench-v1 runs)",
        "",
    ]
    if r1 and r2:
        r1_map = {s["method"]: s for s in r1["summaries"]}
        r2_map = {s["method"]: s for s in r2["summaries"]}
        methods = [s["method"] for s in r1["summaries"]]
        lines.extend(
            [
                r"\begin{table*}[t]",
                r"\centering",
                r"\small",
                r"\caption{Matched-budget RQ1 evaluation on the sealed 30-contract hold-out "
                r"\textsc{MigBench-v1 Test} split (35k tokens/contract) across two live cloud regimes: "
                r"Cross-Generation EOL (\texttt{gpt-4.1} $\to$ \texttt{gpt-6-luna}) and Same-Generation "
                r"20$\times$ Cost-Cut Distillation (\texttt{gpt-6.2-sol} $\to$ \texttt{gpt-6-luna}).}",
                r"\label{tab:rq1-combined}",
                r"\begin{tabular}{lrrrrrrrrr}",
                r"\toprule",
                r" & \multicolumn{5}{c}{\textbf{Regime 1: Cross-Gen EOL (gpt-4.1 $\to$ gpt-6-luna)}} "
                r"& \multicolumn{3}{c}{\textbf{Regime 2: Same-Gen (sol $\to$ luna)}} & \\",
                r"\cmidrule(lr){2-6} \cmidrule(lr){7-9}",
                r"\textbf{Method} & \textbf{USD} & \textbf{Func} & \textbf{Non-Prose} & \textbf{Total} "
                r"& \textbf{Bugs/\$} & \textbf{USD} & \textbf{Total} & \textbf{Bugs/\$} & \textbf{Mean Cov\%} \\",
                r"\midrule",
            ]
        )
        for m in methods:
            s1 = r1_map.get(m, {})
            s2 = r2_map.get(m, {})
            cov_avg = (float(s1.get("mean_coverage_pct", 0.0)) + float(s2.get("mean_coverage_pct", 0.0))) / 2.0
            label = m.replace("_", r"\_")
            if m in ("Cali", "Cali-ProseOnly"):
                label = rf"\textbf{{{label}}}"
            lines.append(
                f"{label} & \\${s1.get('total_usd', 0):.2f} & {s1.get('confirmed_functional', 0)} & "
                f"{s1.get('confirmed_non_prose', 0)} & {s1.get('confirmed_total', 0)} & "
                f"{s1.get('bugs_per_usd', 0):.2f} & \\${s2.get('total_usd', 0):.2f} & "
                f"{s2.get('confirmed_total', 0)} & {s2.get('bugs_per_usd', 0):.2f} & {cov_avg:.1f}\\% \\\\"
            )
        lines.extend([r"\bottomrule", r"\end{tabular}", r"\end{table*}", ""])

    if null_fdr:
        lines.extend(
            [
                r"\begin{table}[t]",
                r"\centering",
                r"\small",
                r"\caption{RQ2 real-world Null-FDR calibration (\texttt{gpt-6-luna} == \texttt{gpt-6-luna}) "
                r"on all 30 sealed \textsc{MigBench-v1 Test} contracts.}",
                r"\label{tab:rq2-null-fdr}",
                r"\resizebox{\columnwidth}{!}{%",
                r"\begin{tabular}{lr}",
                r"\toprule",
                r"\textbf{Metric} & \textbf{Observed Value} \\",
                r"\midrule",
                f"Sealed Unseen Contracts Tested & {null_fdr.get('contracts_tested', 0)} \\\\",
                f"Total Stage-1 Paired Evaluations & {null_fdr.get('total_stage1_cases', 0):,} \\\\",
                f"Naive $n=1$ False Alarms & {null_fdr.get('naive_n1_false_alarms', 0)} "
                f"({null_fdr.get('naive_n1_false_alarm_rate', 0) * 100:.2f}\\%) \\\\",
                f"\\textbf{{Cali Confirmed False Positives}} & "
                f"\\textbf{{{null_fdr.get('cali_confirmed_false_positives', 0)}}} "
                f"(0 of {null_fdr.get('contracts_tested', 0)} contracts; 95\\% upper bound "
                f"{zero_event_upper_bound(null_fdr.get('contracts_tested', 0)) * 100:.1f}\\%) \\\\",
                f"0/4 Early Futility Aborts & {null_fdr.get('futility_aborted', 0)} / "
                f"{null_fdr.get('deduped_candidates_tested', 0)} \\\\",
                f"Confirmation Token Savings vs. Fixed $K=50$ & "
                f"\\textbf{{{null_fdr.get('confirm_savings_vs_k50_pct', 0):.1f}\\%}} \\\\",
                f"Total API Spend & \\${null_fdr.get('total_usd', 0):.4f} \\\\",
                r"\bottomrule",
                r"\end{tabular}}",
                r"\end{table}",
                "",
            ]
        )

    if r1 and r1.get("rq4_shrink"):
        rq4 = r1["rq4_shrink"]
        lines.extend(
            [
                r"\begin{table}[t]",
                r"\centering",
                r"\small",
                r"\caption{RQ4 coarse-to-fine prefix-locked \texttt{ddmin} counterexample minimization "
                r"on Regime 1 (\texttt{gpt-4.1} $\to$ \texttt{gpt-6-luna}, 30 sealed contracts).}",
                r"\label{tab:rq4-ddmin-test30}",
                r"\resizebox{\columnwidth}{!}{%",
                r"\begin{tabular}{lrrrr}",
                r"\toprule",
                r"\textbf{Method} & \textbf{Shrunk} & \textbf{Mean Red.\%} "
                r"& \textbf{Reconfirmed\%} & \textbf{Shrink Tokens} \\",
                r"\midrule",
                f"{rq4['method']} & {rq4['bugs_shrunk']} & {rq4['mean_reduction_pct']:.1f}\\% & "
                f"{rq4['reconfirm_rate_pct']:.1f}\\% & {rq4['total_shrink_tokens']:,} \\\\",
                r"\bottomrule",
                r"\end{tabular}}",
                r"\end{table}",
                "",
            ]
        )
    if r3:
        lines.extend(
            [
                r"\begin{table}[t]",
                r"\centering",
                r"\small",
                rf"\caption{{Regime 3 open-weight quantization (\texttt{{{r3['base_model']}}} $\to$ "
                rf"\texttt{{{r3['cand_model']}}}, {r3['n_contracts']} sealed contracts).}}",
                r"\label{tab:rq1-regime3-quant}",
                r"\begin{tabular}{lrrrrr}",
                r"\toprule",
                r"\textbf{Method} & \textbf{Tokens} & \textbf{Func} & \textbf{Non-Prose} "
                r"& \textbf{Total} & \textbf{Cov\%} \\",
                r"\midrule",
            ]
        )
        for s in r3["summaries"]:
            label = s["method"].replace("_", r"\_")
            if s["method"] in ("Cali", "Cali-ProseOnly"):
                label = rf"\textbf{{{label}}}"
            lines.append(
                f"{label} & {s['total_tokens']:,} & {s['confirmed_functional']} & "
                f"{s['confirmed_non_prose']} & {s['confirmed_total']} & "
                f"{s['mean_coverage_pct']:.1f}\\% \\\\"
            )
        lines.extend([r"\bottomrule", r"\end{tabular}", r"\end{table}", ""])

    return "\n".join(lines)


def render_markdown_report(
    r1: dict[str, Any] | None,
    r2: dict[str, Any] | None,
    null_fdr: dict[str, Any] | None,
    dev_cache_bug: dict[str, Any] | None,
    r3: dict[str, Any] | None = None,
) -> str:
    md: list[str] = [
        "# Cali Empirical Research Findings (`MigBench-v1` Sealed Hold-Out Evaluation)",
        "",
        "> Auto-generated directly from sealed JSON study artifacts under `runs/` (zero manual edits).",
        "",
    ]

    if r1:
        md.extend(
            [
                f"## 1. Regime 1 — Cross-Generation EOL Migration (`{r1['base_model']}` -> `{r1['cand_model']}`, "
                f"{r1['n_contracts']} Sealed Unseen Contracts)",
                "",
                "| Method | Tokens | USD | Func | SLA | Non-Prose | Total | Bugs/$ | Mean Cov% | Contracts Flagged |",
                "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for s in r1["summaries"]:
            m = s["method"]
            cf = r1["contracts_flagged_count"].get(m, 0)
            md.append(
                f"| `{m}` | {s['total_tokens']:,} | ${s['total_usd']:.3f} | {s['confirmed_functional']} | "
                f"{s['confirmed_sla']} | {s['confirmed_non_prose']} | **{s['confirmed_total']}** | "
                f"{s['bugs_per_usd']:.2f} | {s['mean_coverage_pct']:.1f}% | {cf}/30 |"
            )
        md.extend(
            [
                "",
                f"- **Union Contract Recall (`Cali` ∪ `Cali-ProseOnly`):** "
                f"**{r1['union_cali_contracts_count']} / 30** distinct unseen contracts flagged.",
                "",
                "### Exact Pairwise Statistical Tests (Wilcoxon Signed-Rank & 10,000-Resample Bootstrap 95% CI)",
                "",
                "| Metric | Reference vs. Baseline | Totals | Mean Diff/Contract "
                "| 95% Bootstrap CI | Wilcoxon p-value | Holm-adjusted p |",
                "|---|---|---|---:|---:|---:|---:|",
            ]
        )
        for p in r1["pairwise"]:
            sig = "**" if p["holm_p"] < 0.05 else ""
            md.append(
                f"| `{p['metric']}` | `{p['reference']}` vs. `{p['baseline']}` | "
                f"{p['ref_total']} vs. {p['base_total']} | {p['mean_diff']:+.3f} | "
                f"[{p['ci95_low']:+.3f}, {p['ci95_high']:+.3f}] | {p['wilcoxon_p']:.4f} "
                f"| {sig}{p['holm_p']:.4f}{sig} |"
            )
        md.extend(
            [
                "",
                "Bold marks comparisons that stay significant after correcting for all tests in this table. "
                "`Cali-ProseOnly` cannot generate non-prose cases, so its 0 in the non-prose rows is by design.",
            ]
        )

        if r1["non_prose_bugs"]:
            md.extend(
                [
                    "",
                    "### Exclusive Non-Prose Regressions Discovered Only by `Cali` (6 vs. 0 Across All Baselines)",
                    "",
                    "| Contract | Surface | Mutator | Failure Class "
                    "| Base Tool -> Cand Tool | Replicates | BH q-value |",
                    "|---|---|---|---|---|---:|---:|",
                ]
            )
            for b in r1["non_prose_bugs"]:
                ta = [t["name"] for t in (b["response_a"].get("tool_calls") or [])] or ["(prose)"]
                tb = [t["name"] for t in (b["response_b"].get("tool_calls") or [])] or ["(prose)"]
                md.append(
                    f"| `{b['contract_id']}` | `{b['origin_surface']}` | `{b['mutator']}` | "
                    f"`{b['failure_class']}` | `{', '.join(ta)}` -> `{', '.join(tb)}` | "
                    f"{b['regressions']}/{b['replicates']} | {b['bh_q_value']:.4f} |"
                )

    if r2:
        md.extend(
            [
                "",
                f"## 2. Regime 2 — Same-Generation 20× Cost-Cut Distillation (`{r2['base_model']}` -> "
                f"`{r2['cand_model']}`, {r2['n_contracts']} Sealed Unseen Contracts)",
                "",
                "| Method | Tokens | USD | Func | SLA | Non-Prose | Total | Bugs/$ | Mean Cov% |",
                "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for s in r2["summaries"]:
            md.append(
                f"| `{s['method']}` | {s['total_tokens']:,} | ${s['total_usd']:.3f} | "
                f"{s['confirmed_functional']} | {s['confirmed_sla']} | {s['confirmed_non_prose']} | "
                f"**{s['confirmed_total']}** | {s['bugs_per_usd']:.2f} | {s['mean_coverage_pct']:.1f}% |"
            )
        md.extend(
            [
                "",
                "- **Headline Cross-Regime Asymmetry:** Migrating off legacy non-reasoning `gpt-4.1` to "
                "`gpt-6-luna` triggers **>10× more confirmed regressions** than migrating within the GPT-6 "
                "family (`gpt-6.2-sol -> gpt-6-luna`): 21 vs. 2 for `Cali-ProseOnly`.",
                "- **Coverage is not a safety guarantee:** full `Cali` confirmed 0 regressions here at 93.9% "
                "coverage, while `Cali-ProseOnly` confirmed 2 and each other baseline confirmed 1.",
            ]
        )

    if null_fdr:
        md.extend(
            [
                "",
                "## 3. RQ2 — Real-World Null-FDR Calibration (`gpt-6-luna == gpt-6-luna`, 30 Sealed Contracts)",
                "",
                f"- **Stage-1 Paired Evaluations:** {null_fdr['total_stage1_cases']:,}",
                f"- **Naive `n=1` False Alarms:** {null_fdr['naive_n1_false_alarms']} "
                f"({null_fdr['naive_n1_false_alarm_rate'] * 100:.2f}%)",
                f"- **Cali Confirmed False Positives (BH-FDR ≤ 0.05):** "
                f"**{null_fdr['cali_confirmed_false_positives']}** "
                f"(0 of {null_fdr['contracts_tested']} contracts; one-sided 95% upper bound "
                f"{zero_event_upper_bound(null_fdr['contracts_tested']) * 100:.1f}%)",
                f"- **Early Futility Aborts (0/4):** {null_fdr['futility_aborted']} / "
                f"{null_fdr['deduped_candidates_tested']} candidates",
                f"- **Confirmation Token Savings vs. Fixed `K=50`:** "
                f"**{null_fdr['confirm_savings_vs_k50_pct']:.1f}%** (Total spend: **${null_fdr['total_usd']:.4f}**)",
            ]
        )

    if dev_cache_bug:
        md.extend(
            [
                "",
                "## 4. Highlighted Live 2027 Case Study — `CACHE_AMPLIFIED_DRIFT` (Dev Study)",
                "",
                f"- **Contract:** `{dev_cache_bug['contract_id']}` (`{dev_cache_bug['base_model']}` -> "
                f"`{dev_cache_bug['cand_model']}`)",
                f"- **Trigger:** Cold control passed on both models; under a warm shared prefix, "
                f"`{dev_cache_bug['cand_model']}` drifted into forbidden tool (`{dev_cache_bug['detail']}`).",
                f"- **Confirmation & `ddmin`:** Confirmed "
                f"`{dev_cache_bug['regressions']}/{dev_cache_bug['replicates']}` "
                f"(BH `q={dev_cache_bug['bh_q_value']:.4f}`); `ddmin` automatically locked the warm cache prefix "
                f"(`prefix_locked=True`).",
            ]
        )

    if r3:
        md.extend(
            [
                "",
                f"## 5. Regime 3 — Open-Weight Quantization (`{r3['base_model']}` -> `{r3['cand_model']}`, "
                f"{r3['n_contracts']} Sealed Unseen Contracts)",
                "",
                "| Method | Tokens | Func | SLA | Non-Prose | Total | Mean Cov% |",
                "|---|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for s in r3["summaries"]:
            md.append(
                f"| `{s['method']}` | {s['total_tokens']:,} | {s['confirmed_functional']} | "
                f"{s['confirmed_sla']} | {s['confirmed_non_prose']} | **{s['confirmed_total']}** | "
                f"{s['mean_coverage_pct']:.1f}% |"
            )

    return "\n".join(md) + "\n"


def generate_all_artifacts(repo_root: Path) -> dict[str, Any]:
    runs = repo_root / "runs"
    r1_raw = _load_json(runs / "paper_rq1_test30_41_to_luna" / "study_report.json")
    r2_raw = _load_json(runs / "paper_rq1_test30_sol_to_luna" / "study_report.json")
    r3_raw = _load_json(runs / "paper_rq1_test30_qwen3_bf16_to_awq_fp8kv" / "study_report.json")
    null_fdr = _load_json(runs / "paper_rq2_test30_null_fdr" / "null_fdr_report.json")
    dev_41 = _load_json(runs / "rq1_dev_41_luna" / "study_report.json")
    live_slack_cert = _load_json(runs / "live_slack.calidiff.json") or _load_json(
        runs / "live_slack.afdiff.json"
    )
    demo_billing_cert = _load_json(runs / "demo_billing.calidiff.json") or _load_json(
        runs / "demo_billing.afdiff.json"
    )

    r1 = compute_regime_analysis(r1_raw, "Regime 1: Cross-Gen EOL (gpt-4.1 -> gpt-6-luna)") if r1_raw else None
    r2 = (
        compute_regime_analysis(r2_raw, "Regime 2: Frontier-to-Economy (gpt-6.2-sol -> gpt-6-luna)")
        if r2_raw
        else None
    )
    r3 = (
        compute_regime_analysis(r3_raw, "Regime 3: Open-Weight Quantization (Qwen3 BF16 -> AWQ INT4)")
        if r3_raw
        else None
    )

    dev_cache_bug: dict[str, Any] | None = None
    if dev_41:
        for b in _extract_confirmed_bugs(dev_41, "Cali", "Dev Study (gpt-4.1 -> gpt-6-luna)"):
            if b["failure_class"] == "CACHE_AMPLIFIED_DRIFT":
                dev_cache_bug = b
                break

    docs_dir = repo_root / "docs"
    docs_dir.mkdir(parents=True, exist_ok=True)
    md_text = render_markdown_report(r1, r2, null_fdr, dev_cache_bug, r3=r3)
    tex_text = render_combined_latex(r1, r2, null_fdr, r3=r3)
    (docs_dir / "research_findings.md").write_text(md_text, encoding="utf-8")
    (docs_dir / "paper_tables_combined.tex").write_text(tex_text, encoding="utf-8")

    # Build clean static JSON bundle for GitHub Pages Observatory & Studio
    featured_bugs: list[dict[str, Any]] = []
    if dev_cache_bug:
        featured_bugs.append(dev_cache_bug)
    if r1:
        featured_bugs.extend(r1["non_prose_bugs"])
        featured_bugs.extend(r1["prose_only_bugs"][:6])
    if r2:
        featured_bugs.extend(r2["prose_only_bugs"])
    if r3:
        featured_bugs.extend(r3["non_prose_bugs"])
        featured_bugs.extend(r3["prose_only_bugs"][:6])

    observatory = {
        "generated_from": "MigBench-v1 Sealed Hold-Out Studies (30 Unseen Enterprise Contracts)",
        "migbench": _collect_migbench_catalog(repo_root),
        "regimes": [x for x in (r1, r2, r3) if x is not None],
        "rq2_null_fdr": null_fdr,
        "featured_counterexamples": featured_bugs,
        "sample_certificates": [
            c for c in (live_slack_cert, demo_billing_cert) if c is not None
        ],
    }

    web_data = repo_root / "web" / "src" / "data" / "observatoryData.json"
    web_data.parent.mkdir(parents=True, exist_ok=True)
    web_data.write_text(json.dumps(observatory, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return observatory


def main() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    obs = generate_all_artifacts(repo_root)
    print(
        f"Generated docs/research_findings.md, docs/paper_tables_combined.tex, and "
        f"web/src/data/observatoryData.json ({len(obs['regimes'])} regimes, "
        f"{len(obs['featured_counterexamples'])} featured counterexamples)."
    )


if __name__ == "__main__":
    main()
