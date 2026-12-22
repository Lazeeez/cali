import React, { useMemo, useState } from "react";
import { ArrowRight, Calculator, ExternalLink, Sparkles, TrendingDown } from "lucide-react";
import { MODELS_CATALOG, groupModelsByLab } from "../data/modelsCatalog";

interface RoiCalculatorProps {
  onLaunchStudio?: () => void;
}

export const RoiCalculator: React.FC<RoiCalculatorProps> = ({ onLaunchStudio }) => {
  const [monthlyTasksK, setMonthlyTasksK] = useState(500);
  const [baseId, setBaseId] = useState("claude-opus-5-6");
  const [candId, setCandId] = useState("muse-ember-1.1");

  const groups = useMemo(() => groupModelsByLab(), []);

  const base = MODELS_CATALOG.find((m) => m.id === baseId) || MODELS_CATALOG[0];
  const cand = MODELS_CATALOG.find((m) => m.id === candId) || MODELS_CATALOG[4];

  const tasks = monthlyTasksK * 1000;
  const baseMonthly = (tasks * 1400 * base.inPer1M + tasks * 220 * base.outPer1M) / 1_000_000;
  const candMonthly = (tasks * 1400 * cand.inPer1M + tasks * 220 * cand.outPer1M) / 1_000_000;
  const monthlySavings = Math.max(0, baseMonthly - candMonthly);
  const annualSavings = monthlySavings * 12;
  const pctCut = baseMonthly > 0 ? Math.max(0, ((baseMonthly - candMonthly) / baseMonthly) * 100) : 0;

  const isSameLab = base.lab === cand.lab;

  return (
    <section className="cali-card overflow-hidden p-6 sm:p-8">
      <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-1">
          <div className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-blue-600 dark:text-blue-400">
            <Calculator className="h-3.5 w-3.5" /> Migration Savings Estimator · {MODELS_CATALOG.length} Live Models
          </div>
          <h2 className="text-xl font-bold tracking-tight text-zinc-950 dark:text-white sm:text-2xl">
            Calculate your model switch ROI
          </h2>
          <p className="text-xs text-zinc-500 dark:text-zinc-400">
            Compare {MODELS_CATALOG.length} frontier, economy, and open-weights models across {groups.length} labs —
            pricing aligned with{" "}
            <a
              href="https://artificialanalysis.ai/"
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-0.5 font-medium text-blue-600 hover:underline dark:text-blue-400"
            >
              Artificial Analysis <ExternalLink className="h-2.5 w-2.5" />
            </a>
            .
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {cand.openWeights && (
            <span className="rounded-full border border-blue-200 bg-blue-50 px-2.5 py-1 font-mono text-[11px] font-semibold text-blue-700 dark:border-blue-500/30 dark:bg-blue-500/15 dark:text-blue-300">
              Open Weights
            </span>
          )}
          <span
            className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-semibold ${
              isSameLab
                ? "border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/15 dark:text-emerald-300"
                : "border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/15 dark:text-amber-300"
            }`}
          >
            <span className={`h-1.5 w-1.5 rounded-full ${isSameLab ? "bg-emerald-500" : "bg-amber-500"}`} />
            {isSameLab ? "Same lab · Lower drift risk" : "Cross-lab · High value to audit"}
          </span>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="space-y-5 lg:col-span-7">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label className="mb-1.5 block text-xs font-semibold text-zinc-700 dark:text-zinc-300">
                Current Production Model
              </label>
              <select
                value={baseId}
                onChange={(e) => setBaseId(e.target.value)}
                className="cali-input py-2.5 font-medium"
              >
                {groups.map((g) => (
                  <optgroup key={g.lab} label={g.lab}>
                    {g.models.map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.name} (${m.inPer1M} / ${m.outPer1M})
                      </option>
                    ))}
                  </optgroup>
                ))}
              </select>
            </div>
            <div>
              <label className="mb-1.5 block text-xs font-semibold text-zinc-700 dark:text-zinc-300">
                Target Candidate Model
              </label>
              <select
                value={candId}
                onChange={(e) => setCandId(e.target.value)}
                className="cali-input py-2.5 font-medium"
              >
                {groups.map((g) => (
                  <optgroup key={g.lab} label={g.lab}>
                    {g.models.map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.name} (${m.inPer1M} / ${m.outPer1M})
                      </option>
                    ))}
                  </optgroup>
                ))}
              </select>
            </div>
          </div>

          <div className="rounded-xl border border-zinc-200/80 bg-zinc-50/80 p-4 dark:border-zinc-800 dark:bg-zinc-900/50">
            <div className="mb-2.5 flex items-baseline justify-between">
              <span className="text-xs font-semibold text-zinc-700 dark:text-zinc-300">
                Monthly AI Agent Invocations
              </span>
              <span className="font-mono text-sm font-bold text-zinc-950 dark:text-white">
                {monthlyTasksK >= 1000
                  ? `${(monthlyTasksK / 1000).toFixed(1)}M / mo`
                  : `${monthlyTasksK.toLocaleString()}k / mo`}
              </span>
            </div>
            <input
              type="range"
              min={50}
              max={10000}
              step={50}
              value={monthlyTasksK}
              onChange={(e) => setMonthlyTasksK(Number(e.target.value))}
              className="cali-slider w-full"
            />
            <div className="mt-2 flex justify-between font-mono text-[10px] text-zinc-400">
              <span>50k</span>
              <span>2.5M</span>
              <span>5M</span>
              <span>10M</span>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3 text-xs">
            <div className="rounded-xl border border-zinc-200/80 bg-white p-3.5 dark:border-zinc-800 dark:bg-obsidian">
              <div className="truncate text-[11px] text-zinc-500 dark:text-zinc-400">
                {base.name} · {base.contextK >= 1000 ? `${base.contextK / 1000}M` : `${base.contextK}K`} ctx
              </div>
              <div className="mt-1 font-mono text-lg font-bold text-zinc-950 dark:text-white">
                ${baseMonthly.toLocaleString(undefined, { maximumFractionDigits: 0 })}
                <span className="text-xs font-normal text-zinc-400">/mo</span>
              </div>
            </div>
            <div className="rounded-xl border border-zinc-200/80 bg-white p-3.5 dark:border-zinc-800 dark:bg-obsidian">
              <div className="truncate text-[11px] text-zinc-500 dark:text-zinc-400">
                {cand.name} · {cand.contextK >= 1000 ? `${cand.contextK / 1000}M` : `${cand.contextK}K`} ctx
              </div>
              <div className="mt-1 font-mono text-lg font-bold text-emerald-600 dark:text-emerald-400">
                ${candMonthly.toLocaleString(undefined, { maximumFractionDigits: 0 })}
                <span className="text-xs font-normal text-zinc-400">/mo</span>
              </div>
            </div>
          </div>
        </div>

        <div className="flex flex-col justify-between rounded-2xl border border-zinc-900 bg-zinc-950 p-6 text-white dark:border-zinc-700/80 dark:bg-gradient-to-br dark:from-zinc-900 dark:to-obsidian lg:col-span-5">
          <div>
            <div className="flex items-center justify-between">
              <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-emerald-400">
                <TrendingDown className="h-4 w-4" /> Projected Annual Savings
              </span>
              <span className="rounded-full bg-emerald-500/15 px-2.5 py-0.5 font-mono text-[11px] font-bold text-emerald-300">
                -{pctCut.toFixed(0)}%
              </span>
            </div>

            <div className="mt-3 font-mono text-4xl font-extrabold tracking-tight text-white">
              ${annualSavings.toLocaleString(undefined, { maximumFractionDigits: 0 })}
              <span className="text-sm font-medium text-zinc-400"> / yr</span>
            </div>
            <p className="mt-1.5 text-xs text-zinc-400">
              Saves{" "}
              <strong className="text-zinc-200">
                ${monthlySavings.toLocaleString(undefined, { maximumFractionDigits: 0 })}/month
              </strong>{" "}
              at ~1.4k input + 220 output tokens per agent task.
            </p>
          </div>

          <div className="mt-6 space-y-3 border-t border-white/10 pt-4">
            <div className="flex items-center justify-between text-xs">
              <span className="inline-flex items-center gap-1.5 text-zinc-400">
                <Sparkles className="h-3.5 w-3.5 text-blue-400" /> Cali full safety audit cost
              </span>
              <span className="font-mono font-bold text-white">~$0.15</span>
            </div>
            {onLaunchStudio && (
              <button
                onClick={onLaunchStudio}
                className="flex w-full items-center justify-center gap-2 rounded-xl bg-white px-4 py-2.5 text-xs font-semibold text-zinc-950 transition hover:bg-zinc-200"
              >
                Test this migration in Studio <ArrowRight className="h-3.5 w-3.5" />
              </button>
            )}
          </div>
        </div>
      </div>
    </section>
  );
};
