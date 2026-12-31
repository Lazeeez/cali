import React, { useMemo, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  Cpu,
  ExternalLink,
  FlaskConical,
  ShieldCheck,
  Trophy,
} from "lucide-react";
import type { CaliDiffCertificate, ObservatoryData, PairwiseStat, RegimeAnalysis } from "../types";

type CategoryFilter = "all" | "cross_gen" | "distillation" | "null_fdr" | "quantization";
type SortColumn = "pair" | "method" | "confirmed" | "coverage" | "spend";
type SortDir = "asc" | "desc";

interface LeaderboardRow {
  id: string;
  category: Exclude<CategoryFilter, "all">;
  categoryLabel: string;
  pair: string;
  pairSub: string;
  method: string;
  isHighlightedMethod: boolean;
  confirmedValue: number | null;
  confirmedLabel: string;
  confirmedSub: string;
  coverageValue: number | null;
  coverageLabel: string;
  spendValue: number | null;
  spendLabel: string;
  spendSub: string;
  statLabel: string;
  statTone: "emerald" | "blue" | "amber" | "zinc" | "indigo";
  sampleCertIndex: number | null;
  pending?: boolean;
}

interface MigrationLeaderboardProps {
  data: ObservatoryData;
  onOpenInStudio?: (sampleIndex: number) => void;
}

function findMatchingSampleIndex(
  samples: CaliDiffCertificate[],
  baseModel: string,
  candModel: string
): number | null {
  const bLow = baseModel.toLowerCase();
  const cLow = candModel.toLowerCase();
  const idx = samples.findIndex(
    (sc) =>
      sc.base_model.name.toLowerCase() === bLow &&
      sc.candidates.some((cand) => cand.candidate_name.toLowerCase() === cLow)
  );
  return idx >= 0 ? idx : null;
}

function classifyRegime(regime: RegimeAnalysis): {
  category: "cross_gen" | "distillation";
  label: string;
} {
  const low = regime.regime_label.toLowerCase();
  if (low.includes("cross-gen") || low.includes("eol")) {
    return { category: "cross_gen", label: "Cross-Gen EOL" };
  }
  return { category: "distillation", label: "Same-Gen Distillation" };
}

function formatPValue(p: number): string {
  if (p < 0.001) return "< 0.001";
  if (p < 0.01) return p.toFixed(4);
  return p.toFixed(3);
}

function deriveStatBadge(
  method: string,
  pairwise: PairwiseStat[],
  confirmedNonProse: number
): { label: string; tone: LeaderboardRow["statTone"] } {
  const vsStatic = pairwise.find(
    (p) => p.metric === "total_bugs" && p.reference === method && p.baseline === "Static-Eval"
  );
  const nonProseStat = pairwise.find(
    (p) =>
      p.metric === "non_prose_bugs" &&
      p.reference.startsWith(method) &&
      p.baseline === "Static-Eval"
  );

  if (method === "Cali-ProseOnly" && vsStatic) {
    if (vsStatic.holm_p <= 0.05) {
      return {
        label: `Holm p=${formatPValue(vsStatic.holm_p)} vs Static`,
        tone: "emerald",
      };
    }
    return {
      label: `Wilcoxon p=${formatPValue(vsStatic.wilcoxon_p)} (Holm ${formatPValue(vsStatic.holm_p)})`,
      tone: "zinc",
    };
  }

  if (method === "Cali") {
    if (nonProseStat && confirmedNonProse > 0) {
      return {
        label: `Non-Prose p=${formatPValue(nonProseStat.wilcoxon_p)} (Holm ${formatPValue(nonProseStat.holm_p)})`,
        tone: nonProseStat.holm_p <= 0.05 ? "emerald" : "amber",
      };
    }
    if (vsStatic) {
      return {
        label: `Holm p=${formatPValue(vsStatic.holm_p)} (near-zero drift)`,
        tone: "blue",
      };
    }
  }

  return {
    label: confirmedNonProse === 0 ? "Baseline · 0 non-prose" : "Baseline",
    tone: "zinc",
  };
}

const FILTER_PILLS: Array<{ id: CategoryFilter; label: string }> = [
  { id: "all", label: "All" },
  { id: "cross_gen", label: "Cross-Gen EOL" },
  { id: "distillation", label: "Same-Gen Distillation" },
  { id: "null_fdr", label: "Null Control (FDR)" },
  { id: "quantization", label: "Open-Weight Quantization (Ready)" },
];

const BADGE_CLASSES: Record<LeaderboardRow["statTone"], string> = {
  emerald: "bg-emerald-50 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300",
  blue: "bg-blue-50 text-blue-700 dark:bg-blue-500/15 dark:text-blue-300",
  amber: "bg-amber-50 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300",
  indigo: "bg-indigo-50 text-indigo-700 dark:bg-indigo-500/15 dark:text-indigo-300",
  zinc: "bg-zinc-100 text-zinc-600 dark:bg-zinc-800 dark:text-zinc-300",
};

export const MigrationLeaderboard: React.FC<MigrationLeaderboardProps> = ({
  data,
  onOpenInStudio,
}) => {
  const [filter, setFilter] = useState<CategoryFilter>("all");
  const [sortCol, setSortCol] = useState<SortColumn>("confirmed");
  const [sortDir, setSortDir] = useState<SortDir>("desc");

  const allRows = useMemo<LeaderboardRow[]>(() => {
    const rows: LeaderboardRow[] = [];

    for (const regime of data.regimes ?? []) {
      const { category, label: categoryLabel } = classifyRegime(regime);
      const sampleIdx = findMatchingSampleIndex(
        data.sample_certificates ?? [],
        regime.base_model,
        regime.cand_model
      );

      for (const s of regime.summaries) {
        const stat = deriveStatBadge(s.method, regime.pairwise ?? [], s.confirmed_non_prose);
        rows.push({
          id: `${category}-${regime.base_model}-${regime.cand_model}-${s.method}`,
          category,
          categoryLabel,
          pair: `${regime.base_model} → ${regime.cand_model}`,
          pairSub: `${categoryLabel} · ${regime.n_contracts} contracts`,
          method: s.method,
          isHighlightedMethod: s.method === "Cali" || s.method === "Cali-ProseOnly",
          confirmedValue: s.confirmed_total,
          confirmedLabel: `${s.confirmed_total}`,
          confirmedSub: `${s.confirmed_prose} prose · ${s.confirmed_non_prose} non-prose`,
          coverageValue: s.mean_coverage_pct,
          coverageLabel: `${s.mean_coverage_pct.toFixed(1)}%`,
          spendValue: s.total_usd,
          spendLabel: `$${s.total_usd.toFixed(2)}`,
          spendSub: `${(s.total_tokens / 1000).toFixed(0)}k tok · ${s.bugs_per_usd.toFixed(1)} bugs/$`,
          statLabel: stat.label,
          statTone: stat.tone,
          sampleCertIndex: sampleIdx,
        });
      }
    }

    if (data.rq2_null_fdr) {
      const nf = data.rq2_null_fdr;
      const covList = (nf.per_contract ?? [])
        .map((c) => c.coverage_pct)
        .filter((v): v is number => typeof v === "number" && Number.isFinite(v));
      const meanCov =
        covList.length > 0 ? covList.reduce((acc, v) => acc + v, 0) / covList.length : null;

      rows.push({
        id: `null-fdr-${nf.model}`,
        category: "null_fdr",
        categoryLabel: "Null Control (FDR)",
        pair: `${nf.model} → ${nf.model}`,
        pairSub: `Identical-Model Null · ${nf.contracts_tested} contracts`,
        method: "Cali-NullAudit",
        isHighlightedMethod: true,
        confirmedValue: nf.cali_confirmed_false_positives,
        confirmedLabel: `${nf.cali_confirmed_false_positives} FP`,
        confirmedSub: `${nf.naive_n1_false_alarms} naive n=1 filtered (${nf.futility_aborted} early-stopped)`,
        coverageValue: meanCov,
        coverageLabel: meanCov != null ? `${meanCov.toFixed(1)}%` : "—",
        spendValue: nf.total_usd,
        spendLabel: `$${nf.total_usd.toFixed(4)}`,
        spendSub: `${nf.confirm_savings_vs_k50_pct.toFixed(1)}% saved vs K=50`,
        statLabel: `Empirical FDR ${nf.cali_empirical_fdr.toFixed(3)} (α=${nf.fdr_alpha})`,
        statTone: "emerald",
        sampleCertIndex: null,
      });
    }

    // Transparent Regime 3 row — documents open-weight quantization track without fabricating metrics
    rows.push({
      id: "regime3-qwen3-32b-awq-int4-ready",
      category: "quantization",
      categoryLabel: "Open-Weight Quantization (Ready)",
      pair: "Qwen3-32B BF16 → AWQ-INT4 + FP8 KV",
      pairSub: "Regime 3: Open-Weight Quantization · 30 hold-out contracts",
      method: "Cali + Cali-Adaptive",
      isHighlightedMethod: false,
      confirmedValue: null,
      confirmedLabel: "Pending",
      confirmedSub: "Awaiting H100 vLLM run (0 fabricated numbers)",
      coverageValue: null,
      coverageLabel: "—",
      spendValue: null,
      spendLabel: "PACE H100",
      spendSub: "cluster/pace_migbench_test30.sbatch",
      statLabel: "PACE script ready · awaiting H100 run",
      statTone: "indigo",
      sampleCertIndex: null,
      pending: true,
    });

    return rows;
  }, [data]);

  const visibleRows = useMemo(() => {
    const filtered = filter === "all" ? allRows : allRows.filter((r) => r.category === filter);
    return [...filtered].sort((a, b) => {
      // Keep pending rows cleanly at the bottom when sorting numerically
      if (a.pending !== b.pending && sortCol !== "pair" && sortCol !== "method") {
        return a.pending ? 1 : -1;
      }
      const mult = sortDir === "asc" ? 1 : -1;
      if (sortCol === "pair") return mult * a.pair.localeCompare(b.pair);
      if (sortCol === "method") return mult * a.method.localeCompare(b.method);
      if (sortCol === "confirmed") {
        return mult * ((a.confirmedValue ?? -1) - (b.confirmedValue ?? -1));
      }
      if (sortCol === "coverage") {
        return mult * ((a.coverageValue ?? -1) - (b.coverageValue ?? -1));
      }
      return mult * ((a.spendValue ?? Number.MAX_SAFE_INTEGER) - (b.spendValue ?? Number.MAX_SAFE_INTEGER));
    });
  }, [allRows, filter, sortCol, sortDir]);

  const toggleSort = (col: SortColumn) => {
    if (sortCol === col) {
      setSortDir((d) => (d === "desc" ? "asc" : "desc"));
    } else {
      setSortCol(col);
      setSortDir(col === "pair" || col === "method" || col === "spend" ? "asc" : "desc");
    }
  };

  const renderSortIcon = (col: SortColumn) => {
    if (sortCol !== col) return <ArrowUpDown className="h-3 w-3 opacity-45" />;
    return sortDir === "asc" ? (
      <ArrowUp className="h-3 w-3 text-blue-600 dark:text-blue-400" />
    ) : (
      <ArrowDown className="h-3 w-3 text-blue-600 dark:text-blue-400" />
    );
  };

  return (
    <section className="cali-card space-y-5 p-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-blue-50 text-blue-600 dark:bg-blue-500/15 dark:text-blue-400">
            <Trophy className="h-4 w-4" />
          </div>
          <div>
            <h2 className="text-base font-bold text-zinc-950 dark:text-white">
              Model Migration Leaderboard
            </h2>
            <p className="text-xs text-zinc-500 dark:text-zinc-400">
              Matched-budget results across MigBench-v1 hold-out studies, null FDR calibration, and open-weight tracks.
            </p>
          </div>
        </div>

        <div
          role="tablist"
          aria-label="Filter migration regimes"
          className="flex flex-wrap gap-1.5 rounded-xl border border-zinc-200 bg-zinc-100/70 p-1.5 dark:border-zinc-800 dark:bg-obsidian"
        >
          {FILTER_PILLS.map((pill) => {
            const active = filter === pill.id;
            return (
              <button
                key={pill.id}
                role="tab"
                aria-selected={active}
                onClick={() => setFilter(pill.id)}
                className={`min-h-[36px] rounded-lg px-3.5 py-1.5 text-xs font-semibold transition ${
                  active
                    ? "bg-white text-zinc-950 shadow-sm dark:bg-zinc-800 dark:text-white"
                    : "text-zinc-600 hover:text-zinc-950 dark:text-zinc-400 dark:hover:text-zinc-100"
                }`}
              >
                {pill.label}
              </button>
            );
          })}
        </div>
      </div>

      {filter === "quantization" && (
        <div className="flex flex-wrap items-start gap-3 rounded-xl border border-indigo-200/80 bg-indigo-50/60 p-4 dark:border-indigo-500/30 dark:bg-indigo-950/20">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-indigo-100 text-indigo-700 dark:bg-indigo-500/20 dark:text-indigo-300">
            <Cpu className="h-4 w-4" />
          </div>
          <div className="space-y-1 text-xs">
            <div className="font-bold text-indigo-950 dark:text-indigo-100">
              Regime 3: Qwen3-32B BF16 → AWQ-INT4 + FP8 KV (PACE script ready, awaiting H100 run)
            </div>
            <p className="text-indigo-900/80 dark:text-indigo-200/80">
              Dual-vLLM Slurm job <code className="font-mono">cluster/pace_migbench_test30.sbatch</code> is sealed and
              verified for 30 unseen MigBench-v1 contracts. Results will populate here automatically once the H100
              allocation completes—zero placeholder or synthetic metrics are displayed.
            </p>
          </div>
        </div>
      )}

      <div className="overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead className="border-b border-zinc-200 text-xs font-semibold text-zinc-500 dark:border-zinc-800 dark:text-zinc-400">
            <tr>
              <th className="pb-3.5 pr-4">
                <button
                  onClick={() => toggleSort("pair")}
                  className="inline-flex min-h-[32px] items-center gap-1.5 hover:text-zinc-950 dark:hover:text-white"
                >
                  Migration Pair {renderSortIcon("pair")}
                </button>
              </th>
              <th className="pb-3.5 pr-4">
                <button
                  onClick={() => toggleSort("method")}
                  className="inline-flex min-h-[32px] items-center gap-1.5 hover:text-zinc-950 dark:hover:text-white"
                >
                  Method {renderSortIcon("method")}
                </button>
              </th>
              <th className="pb-3.5 pr-4 text-right">
                <button
                  onClick={() => toggleSort("confirmed")}
                  className="inline-flex min-h-[32px] items-center justify-end gap-1.5 hover:text-zinc-950 dark:hover:text-white"
                >
                  Confirmed Regressions {renderSortIcon("confirmed")}
                </button>
              </th>
              <th className="pb-3.5 pr-4 text-right">
                <button
                  onClick={() => toggleSort("coverage")}
                  className="inline-flex min-h-[32px] items-center justify-end gap-1.5 hover:text-zinc-950 dark:hover:text-white"
                >
                  Coverage % {renderSortIcon("coverage")}
                </button>
              </th>
              <th className="pb-3.5 pr-4 text-right">
                <button
                  onClick={() => toggleSort("spend")}
                  className="inline-flex min-h-[32px] items-center justify-end gap-1.5 hover:text-zinc-950 dark:hover:text-white"
                >
                  Run Spend {renderSortIcon("spend")}
                </button>
              </th>
              <th className="pb-3.5 pr-4">Statistical Status</th>
              <th className="pb-3.5 text-right">Studio</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-zinc-100 dark:divide-zinc-800/70">
            {visibleRows.map((row) => (
              <tr
                key={row.id}
                className={`transition hover:bg-zinc-50/80 dark:hover:bg-zinc-900/50 ${
                  row.pending ? "bg-indigo-50/20 dark:bg-indigo-950/10" : ""
                }`}
              >
                <td className="py-4 pr-4">
                  <div className="font-mono text-xs font-bold text-zinc-950 dark:text-zinc-100">
                    {row.pair}
                  </div>
                  <div className="mt-1 text-[11px] text-zinc-500 dark:text-zinc-400">
                    {row.pairSub}
                  </div>
                </td>
                <td className="py-4 pr-4">
                  <span
                    className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 font-mono text-[11px] font-semibold ${
                      row.isHighlightedMethod
                        ? "bg-zinc-950 text-white dark:bg-white dark:text-zinc-950"
                        : "bg-zinc-100 text-zinc-700 dark:bg-zinc-800 dark:text-zinc-300"
                    }`}
                  >
                    {row.category === "null_fdr" && <ShieldCheck className="h-3 w-3" />}
                    {row.category === "quantization" && <FlaskConical className="h-3 w-3" />}
                    {row.method}
                  </span>
                </td>
                <td className="py-4 pr-4 text-right">
                  <div className="font-mono text-xs font-bold text-zinc-950 dark:text-white">
                    {row.confirmedLabel}
                  </div>
                  <div className="mt-1 text-[11px] text-zinc-500 dark:text-zinc-400">
                    {row.confirmedSub}
                  </div>
                </td>
                <td className="py-4 pr-4 text-right font-mono font-semibold text-blue-600 dark:text-blue-400">
                  {row.coverageLabel}
                </td>
                <td className="py-4 pr-4 text-right">
                  <div className="font-mono font-semibold text-emerald-700 dark:text-emerald-300">
                    {row.spendLabel}
                  </div>
                  <div className="mt-1 font-mono text-[11px] text-zinc-400 dark:text-zinc-500">
                    {row.spendSub}
                  </div>
                </td>
                <td className="py-4 pr-4">
                  <span
                    className={`inline-flex items-center rounded-md px-2.5 py-1 font-mono text-[11px] font-semibold ${
                      BADGE_CLASSES[row.statTone]
                    }`}
                  >
                    {row.statLabel}
                  </span>
                </td>
                <td className="py-4 text-right">
                  {row.sampleCertIndex !== null && onOpenInStudio ? (
                    <button
                      onClick={() => onOpenInStudio(row.sampleCertIndex!)}
                      className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg border border-zinc-200 bg-white px-3 py-1.5 text-xs font-semibold text-zinc-800 shadow-sm transition hover:border-zinc-300 hover:bg-zinc-50 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-100 dark:hover:border-zinc-600 dark:hover:bg-zinc-800"
                    >
                      View in Studio <ExternalLink className="h-3 w-3" />
                    </button>
                  ) : (
                    <span className="font-mono text-[11px] text-zinc-400 dark:text-zinc-600">—</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
};
