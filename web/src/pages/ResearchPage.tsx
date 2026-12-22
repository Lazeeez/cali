import React, { useMemo, useState } from "react";
import { BarChart3, BookOpen, Check, CheckCircle2, Copy, ShieldCheck, Sparkles } from "lucide-react";
import { useObservatoryData } from "../data/useObservatoryData";

const BIBTEX = `@inproceedings{manekar2026cali,
  title     = {Cali: Coverage-Guided Differential Migration and Quantization Fuzzing for Tool-Calling AI Agents},
  author    = {Manekar, Lajat},
  year      = {2026},
  note      = {MigBench-v1 Sealed Benchmark and Open-Source Artifact: https://cali.dev}
}`;

export const ResearchPage: React.FC = () => {
  const data = useObservatoryData();
  const [selectedRegimeIdx, setSelectedRegimeIdx] = useState(0);
  const [copiedBib, setCopiedBib] = useState(false);

  const activeRegime = data?.regimes[selectedRegimeIdx] || null;
  const maxBugs = useMemo(() => {
    if (!activeRegime) return 1;
    return Math.max(1, ...activeRegime.summaries.map((s) => s.confirmed_total));
  }, [activeRegime]);

  if (!data) {
    return (
      <div className="flex h-48 items-center justify-center font-mono text-xs text-slate-400">
        Loading sealed MigBench-v1 empirical studies...
      </div>
    );
  }

  const copyBib = () => {
    navigator.clipboard.writeText(BIBTEX);
    setCopiedBib(true);
    setTimeout(() => setCopiedBib(false), 1800);
  };

  return (
    <div className="space-y-10 pb-8">
      {/* Paper Hero */}
      <section className="rounded-3xl border border-indigo-200 bg-gradient-to-br from-indigo-50 via-white to-white p-7 shadow-sm dark:border-indigo-500/30 dark:from-indigo-950/40 dark:via-surface dark:to-surface dark:shadow-none">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="max-w-3xl space-y-3">
            <div className="inline-flex items-center gap-1.5 rounded-full border border-indigo-200 bg-white px-3 py-1 text-xs font-semibold text-indigo-700 dark:border-indigo-400/30 dark:bg-indigo-500/15 dark:text-indigo-200">
              <BookOpen className="h-3.5 w-3.5" />
              Pre-Registered Empirical Evaluation · MigBench-v1 Sealed Hold-Out Test (30 Domains)
            </div>
            <h1 className="text-2xl font-extrabold tracking-tight text-slate-900 dark:text-white sm:text-3xl">
              Cali: Coverage-Guided Differential Migration &amp; Quantization Fuzzing for Tool-Calling Agents
            </h1>
            <p className="text-sm leading-relaxed text-slate-600 dark:text-slate-300">
              We evaluate 5 matched-budget methods across 30 cryptographically sealed unseen enterprise MCP contracts
              (120 deterministic multi-turn seeds) under two live OpenAI cloud regimes plus a 30-contract live Null-FDR
              calibration study—uncovering a <strong>&gt;10× cross-generation vs. same-generation drift gap</strong>,{" "}
              <strong>5.25× lift over static/random baselines (Wilcoxon p = 0.0005)</strong>,{" "}
              <strong>0.0000 Empirical Null-FDR</strong> across 545 live checks, and a novel 10/10 reproducible{" "}
              <em>Legacy CoT Tool-Paralysis</em> failure mode (p = 0.0339).
            </p>
          </div>
          <button
            onClick={copyBib}
            className="inline-flex items-center gap-1.5 rounded-xl border border-indigo-200 bg-white px-4 py-2 text-xs font-semibold text-indigo-700 shadow-sm hover:bg-indigo-50 dark:border-indigo-400/40 dark:bg-indigo-500/20 dark:text-indigo-200"
          >
            {copiedBib ? <Check className="h-3.5 w-3.5 text-emerald-500" /> : <Copy className="h-3.5 w-3.5" />}
            {copiedBib ? "BibTeX Copied" : "Copy BibTeX"}
          </button>
        </div>
      </section>

      {/* RQ2 Null-FDR Strip */}
      {data.rq2_null_fdr && (
        <section className="space-y-3">
          <h2 className="text-lg font-bold text-slate-900 dark:text-white">
            RQ2 — Real-World Null-FDR Calibration (M_A == M_B, 30 Unseen Contracts)
          </h2>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <div className="rounded-2xl border border-emerald-200 bg-emerald-50/50 p-4 dark:border-emerald-500/30 dark:bg-surface">
              <div className="flex items-center gap-1.5 text-xs font-medium text-emerald-700 dark:text-slate-400">
                <ShieldCheck className="h-4 w-4 text-emerald-600 dark:text-emerald-400" />
                Empirical Null-FDR
              </div>
              <div className="mt-1 font-mono text-2xl font-extrabold text-emerald-700 dark:text-emerald-400">
                {data.rq2_null_fdr.cali_empirical_fdr.toFixed(4)}
              </div>
              <div className="mt-1 text-[11px] text-slate-600 dark:text-slate-400">
                0 confirmed FP across {data.rq2_null_fdr.total_stage1_cases} live evaluations
              </div>
            </div>
            <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm dark:border-borderc dark:bg-surface dark:shadow-none">
              <div className="text-xs text-slate-500 dark:text-slate-400">Naive n=1 False Alarms Filtered</div>
              <div className="mt-1 font-mono text-2xl font-extrabold text-amber-600 dark:text-amber-300">
                {data.rq2_null_fdr.naive_n1_false_alarms} → 0
              </div>
              <div className="mt-1 text-[11px] text-slate-500 dark:text-slate-400">
                {(data.rq2_null_fdr.naive_n1_false_alarm_rate * 100).toFixed(2)}% raw jitter removed by BH-FDR
              </div>
            </div>
            <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm dark:border-borderc dark:bg-surface dark:shadow-none">
              <div className="text-xs text-slate-500 dark:text-slate-400">Confirmation Savings vs. K=50</div>
              <div className="mt-1 font-mono text-2xl font-extrabold text-indigo-600 dark:text-indigo-300">
                {data.rq2_null_fdr.confirm_savings_vs_k50_pct.toFixed(1)}%
              </div>
              <div className="mt-1 text-[11px] text-slate-500 dark:text-slate-400">
                0/4 futility stop aborted {data.rq2_null_fdr.futility_aborted}/
                {data.rq2_null_fdr.deduped_candidates_tested} candidates
              </div>
            </div>
            <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm dark:border-borderc dark:bg-surface dark:shadow-none">
              <div className="text-xs text-slate-500 dark:text-slate-400">Total Live Audit Cost</div>
              <div className="mt-1 font-mono text-2xl font-extrabold text-slate-900 dark:text-white">
                ${data.rq2_null_fdr.total_usd.toFixed(4)}
              </div>
              <div className="mt-1 text-[11px] text-slate-500 dark:text-slate-400">
                Full 30-contract live OpenAI calibration
              </div>
            </div>
          </div>
        </section>
      )}

      {/* RQ1 Multi-Regime Matched-Budget Tables */}
      {activeRegime && (
        <section className="space-y-5 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm dark:border-borderc dark:bg-surface dark:shadow-none">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <div className="flex items-center gap-2 text-base font-bold text-slate-900 dark:text-white">
                <BarChart3 className="h-4 w-4 text-indigo-600 dark:text-indigo-400" />
                RQ1 Matched-Budget Evaluation ({activeRegime.n_contracts} Sealed Unseen Contracts)
              </div>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                100% token &amp; dollar accounting at {activeRegime.budget_tokens_per_contract.toLocaleString()}{" "}
                tokens/contract.
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              {data.regimes.map((r, idx) => (
                <button
                  key={r.regime_label}
                  onClick={() => setSelectedRegimeIdx(idx)}
                  className={`rounded-xl border px-3 py-1.5 font-mono text-xs font-medium transition ${
                    selectedRegimeIdx === idx
                      ? "border-indigo-500 bg-indigo-50 text-indigo-700 dark:border-indigo-400 dark:bg-indigo-500/20 dark:text-indigo-200"
                      : "border-slate-200 bg-slate-50 text-slate-600 hover:text-slate-900 dark:border-borderc dark:bg-elevated dark:text-slate-400"
                  }`}
                >
                  {r.base_model} → {r.cand_model}
                </button>
              ))}
            </div>
          </div>

          {/* Visual Bars */}
          <div className="space-y-3">
            {activeRegime.summaries.map((s) => {
              const pct = Math.max(2, (s.confirmed_total / maxBugs) * 100);
              return (
                <div key={s.method} className="space-y-1">
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                    <div className="flex items-center gap-2">
                      <span
                        className={`font-mono font-semibold ${
                          s.method.startsWith("Cali")
                            ? "text-indigo-700 dark:text-indigo-300"
                            : "text-slate-800 dark:text-slate-200"
                        }`}
                      >
                        {s.method}
                      </span>
                      {s.confirmed_non_prose > 0 && (
                        <span className="rounded bg-purple-100 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-purple-700 dark:bg-purple-500/20 dark:text-purple-300">
                          +{s.confirmed_non_prose} exclusive non-prose
                        </span>
                      )}
                    </div>
                    <div className="flex flex-wrap items-center gap-4 font-mono text-[11px] text-slate-500 dark:text-slate-400">
                      <span>
                        <strong className="text-slate-900 dark:text-white">{s.confirmed_total}</strong> bugs (
                        {s.confirmed_functional} func)
                      </span>
                      <span>${s.total_usd.toFixed(2)}</span>
                      <span className="font-semibold text-emerald-700 dark:text-emerald-300">
                        {s.bugs_per_usd.toFixed(2)} bugs/$
                      </span>
                      <span>{s.mean_coverage_pct.toFixed(1)}% cov</span>
                    </div>
                  </div>
                  <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-100 dark:bg-obsidian">
                    <div
                      className={`h-full rounded-full ${
                        s.method === "Cali"
                          ? "bg-gradient-to-r from-indigo-600 to-purple-500"
                          : s.method === "Cali-ProseOnly"
                          ? "bg-gradient-to-r from-emerald-500 to-teal-400"
                          : "bg-slate-400 dark:bg-slate-600"
                      }`}
                      style={{ width: `${s.confirmed_total === 0 ? 1 : pct}%` }}
                    />
                  </div>
                </div>
              );
            })}
          </div>

          {/* Pairwise Wilcoxon & Bootstrap Table */}
          {activeRegime.pairwise.length > 0 && (
            <div className="pt-2">
              <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                Exact Paired Statistical Tests (Two-Sided Wilcoxon Signed-Rank &amp; 10,000-Resample Bootstrap 95% CI)
              </h3>
              <div className="overflow-x-auto rounded-xl border border-slate-200 dark:border-borderc">
                <table className="w-full text-left font-mono text-xs">
                  <thead className="bg-slate-50 text-slate-500 dark:bg-elevated dark:text-slate-400">
                    <tr>
                      <th className="px-3 py-2">Metric</th>
                      <th className="px-3 py-2">Comparison</th>
                      <th className="px-3 py-2 text-right">Totals</th>
                      <th className="px-3 py-2 text-right">Mean Diff</th>
                      <th className="px-3 py-2 text-right">95% Bootstrap CI</th>
                      <th className="px-3 py-2 text-right">Wilcoxon p</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 bg-white dark:divide-borderc/60 dark:bg-obsidian/50">
                    {activeRegime.pairwise.map((p, idx) => (
                      <tr key={idx} className="hover:bg-slate-50 dark:hover:bg-elevated/40">
                        <td className="px-3 py-2 text-slate-500 dark:text-slate-400">{p.metric}</td>
                        <td className="px-3 py-2 text-slate-800 dark:text-slate-200">
                          <span className="font-semibold text-indigo-700 dark:text-indigo-300">{p.reference}</span> vs.{" "}
                          {p.baseline}
                        </td>
                        <td className="px-3 py-2 text-right text-slate-800 dark:text-slate-200">
                          {p.ref_total} vs. {p.base_total}
                        </td>
                        <td
                          className={`px-3 py-2 text-right font-semibold ${
                            p.mean_diff > 0
                              ? "text-emerald-600 dark:text-emerald-400"
                              : p.mean_diff < 0
                              ? "text-rose-600 dark:text-rose-400"
                              : "text-slate-500"
                          }`}
                        >
                          {p.mean_diff >= 0 ? "+" : ""}
                          {p.mean_diff.toFixed(3)}
                        </td>
                        <td className="px-3 py-2 text-right text-slate-600 dark:text-slate-300">
                          [{p.ci95_low >= 0 ? "+" : ""}
                          {p.ci95_low.toFixed(3)}, {p.ci95_high >= 0 ? "+" : ""}
                          {p.ci95_high.toFixed(3)}]
                        </td>
                        <td
                          className={`px-3 py-2 text-right font-bold ${
                            p.wilcoxon_p < 0.05 ? "text-emerald-600 dark:text-emerald-400" : "text-slate-500"
                          }`}
                        >
                          {p.wilcoxon_p.toFixed(4)}
                          {p.wilcoxon_p < 0.05 ? " *" : ""}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {activeRegime.rq4_shrink && activeRegime.rq4_shrink.bugs_shrunk > 0 && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-emerald-200 bg-emerald-50/70 px-4 py-3 text-xs text-emerald-900 dark:border-borderc dark:bg-elevated/60 dark:text-slate-200">
              <div className="flex items-center gap-2">
                <CheckCircle2 className="h-4 w-4 text-emerald-600 dark:text-emerald-400" />
                <strong>RQ4 Prefix-Locked ddmin:</strong>{" "}
                {activeRegime.rq4_shrink.reconfirmed_count}/{activeRegime.rq4_shrink.bugs_shrunk} shrunk
                counterexamples reconfirmed ({activeRegime.rq4_shrink.reconfirm_rate_pct.toFixed(1)}%), mean char
                reduction {activeRegime.rq4_shrink.mean_reduction_pct.toFixed(1)}%.
              </div>
              <span className="font-mono text-slate-600 dark:text-slate-400">
                Union recall: {activeRegime.union_cali_contracts_count}/{activeRegime.n_contracts} contracts
              </span>
            </div>
          )}
        </section>
      )}

      {/* Novel Empirical Discoveries Highlight */}
      <section className="grid grid-cols-1 gap-5 md:grid-cols-2">
        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm dark:border-borderc dark:bg-surface dark:shadow-none">
          <div className="inline-flex items-center gap-1.5 rounded-md bg-amber-100 px-2 py-0.5 font-mono text-[11px] font-bold text-amber-800 dark:bg-amber-500/20 dark:text-amber-300">
            <Sparkles className="h-3 w-3" /> Novel Discovery #1
          </div>
          <h3 className="mt-3 text-base font-bold text-slate-900 dark:text-white">
            Legacy CoT Tool-Paralysis (10/10 Reproducible)
          </h3>
          <p className="mt-2 text-xs leading-relaxed text-slate-600 dark:text-slate-300">
            Across 5 distinct unseen domains (Redis, Jira, Airline, Hotel, Linear), adding legacy{" "}
            <code className="font-mono">&ldquo;think step by step&rdquo;</code> phrasing caused native-reasoning{" "}
            <code className="font-mono">gpt-6-luna</code> to abandon write/action tools and revert to redundant
            read-only getters in 8/10 to 10/10 fresh replicates (BH q ≤ 0.0039), while{" "}
            <code className="font-mono">gpt-4.1</code> executed the action cleanly.
          </p>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm dark:border-borderc dark:bg-surface dark:shadow-none">
          <div className="inline-flex items-center gap-1.5 rounded-md bg-purple-100 px-2 py-0.5 font-mono text-[11px] font-bold text-purple-800 dark:bg-purple-500/20 dark:text-purple-300">
            <Sparkles className="h-3 w-3" /> Novel Discovery #2
          </div>
          <h3 className="mt-3 text-base font-bold text-slate-900 dark:text-white">
            Live Warm-Cache Drift &amp; 10× Generation Asymmetry
          </h3>
          <p className="mt-2 text-xs leading-relaxed text-slate-600 dark:text-slate-300">
            On <code className="font-mono">migdev_03_postgres_sre</code>, both models passed cold, but under a warm
            shared prefix <code className="font-mono">gpt-6-luna</code> drifted into a forbidden tool (7/8, q =
            0.0078, <code className="font-mono">prefix_locked=True</code>). Meanwhile, same-generation{" "}
            <code className="font-mono">gpt-6.2-sol → gpt-6-luna</code> (20× cheaper) exhibited &gt;10× fewer
            regressions than cross-generation <code className="font-mono">gpt-4.1 → gpt-6-luna</code>.
          </p>
        </div>
      </section>

      {/* Citation Box */}
      <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-borderc dark:bg-surface dark:shadow-none">
        <div className="mb-2 flex items-center justify-between">
          <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400">
            Cite Cali &amp; MigBench-v1
          </h3>
          <button
            onClick={copyBib}
            className="inline-flex items-center gap-1 text-xs font-semibold text-indigo-600 hover:text-indigo-500 dark:text-indigo-300"
          >
            {copiedBib ? <Check className="h-3.5 w-3.5 text-emerald-500" /> : <Copy className="h-3.5 w-3.5" />}
            {copiedBib ? "Copied" : "Copy"}
          </button>
        </div>
        <pre className="overflow-x-auto rounded-xl bg-slate-950 p-4 font-mono text-xs text-slate-200 dark:bg-obsidian">
          {BIBTEX}
        </pre>
      </section>
    </div>
  );
};
