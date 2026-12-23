import React, { useMemo, useState } from "react";
import { ArrowUpRight, BarChart3, BookOpen, Check, CheckCircle2, Copy, ShieldCheck, Sparkles } from "lucide-react";
import { useObservatoryData } from "../data/useObservatoryData";

const BIBTEX = `@inproceedings{manekar2026cali,
  title     = {Cali: Coverage-Guided Differential Migration Fuzzing for Tool-Calling AI Agents},
  author    = {Manekar, Lajat},
  year      = {2026},
  note      = {MigBench-v1 Sealed Benchmark and Open-Source Artifact: https://github.com/Lazeeez/cali}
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
      <div className="flex h-64 flex-col items-center justify-center gap-3">
        <div className="h-6 w-6 animate-spin rounded-full border-2 border-zinc-300 border-t-zinc-900 dark:border-zinc-700 dark:border-t-white" />
        <span className="font-mono text-xs text-zinc-400">Loading sealed MigBench-v1 empirical studies...</span>
      </div>
    );
  }

  const copyBib = () => {
    navigator.clipboard.writeText(BIBTEX);
    setCopiedBib(true);
    setTimeout(() => setCopiedBib(false), 1800);
  };

  return (
    <div className="space-y-12 pb-12">
      {/* Editorial Paper Header */}
      <section className="cali-card relative overflow-hidden p-7 sm:p-10">
        <div className="flex flex-wrap items-start justify-between gap-6">
          <div className="max-w-3xl space-y-4">
            <div className="inline-flex items-center gap-1.5 rounded-full border border-zinc-200 bg-zinc-50 px-3 py-1 text-xs font-semibold text-zinc-700 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-300">
              <BookOpen className="h-3.5 w-3.5 text-blue-600 dark:text-blue-400" />
              MigBench-v1 Hold-Out Test (30 Domains)
            </div>
            <h1 className="text-2xl font-extrabold leading-tight tracking-tight text-zinc-950 dark:text-white sm:text-4xl">
              Cali: Coverage-Guided Differential Migration Fuzzing for Tool-Calling Agents
            </h1>
            <p className="text-sm leading-relaxed text-zinc-600 dark:text-zinc-400">
              We evaluate 5 matched-budget methods across 30 held-out enterprise MCP contracts
              (120 deterministic multi-turn seeds) under two live cloud regimes plus a 30-contract live Null-FDR
              calibration study—uncovering a{" "}
              <strong className="font-semibold text-zinc-900 dark:text-zinc-100">
                &gt;10× cross-generation vs. same-generation drift gap
              </strong>
              ,{" "}
              <strong className="font-semibold text-zinc-900 dark:text-zinc-100">
                5.25× lift over static/random baselines for the prose-only variant (Holm-adjusted p = 0.0052)
              </strong>
              ,{" "}
              <strong className="font-semibold text-zinc-900 dark:text-zinc-100">0 of 30 contracts with a false positive</strong>{" "}
              (95% upper bound 9.5%), and a reproducible <em>Legacy CoT Tool-Paralysis</em> failure mode. The lead over
              one-shot LLM-generated tests is not significant (p = 0.35), and no quantized models have been tested yet.
            </p>
          </div>

          <div className="flex flex-wrap gap-2">
            <button onClick={copyBib} className="cali-btn-primary px-4 py-2 text-xs">
              {copiedBib ? <Check className="h-3.5 w-3.5 text-emerald-400" /> : <Copy className="h-3.5 w-3.5" />}
              {copiedBib ? "BibTeX Copied" : "Copy BibTeX"}
            </button>
            <a
              href="https://github.com/Lazeeez/cali/blob/main/paper/main.tex"
              target="_blank"
              rel="noreferrer"
              className="cali-btn-secondary px-4 py-2 text-xs"
            >
              LaTeX Source <ArrowUpRight className="h-3.5 w-3.5" />
            </a>
          </div>
        </div>
      </section>

      {/* RQ2 Null-FDR Strip */}
      {data.rq2_null_fdr && (
        <section className="space-y-4">
          <div>
            <div className="text-xs font-semibold uppercase tracking-wider text-blue-600 dark:text-blue-400">
              Statistical Rigor
            </div>
            <h2 className="mt-1 text-xl font-extrabold tracking-tight text-zinc-950 dark:text-white">
              RQ2 — Real-World Null-FDR Calibration (M_A == M_B, 30 Unseen Contracts)
            </h2>
          </div>

          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <div className="cali-card p-5">
              <div className="flex items-center gap-1.5 text-xs font-semibold text-emerald-700 dark:text-emerald-400">
                <ShieldCheck className="h-4 w-4" /> Contracts With a False Alarm
              </div>
              <div className="mt-2 font-mono text-3xl font-extrabold text-emerald-600 dark:text-emerald-400">
                0 / {data.rq2_null_fdr.contracts_tested}
              </div>
              <div className="mt-1 text-[11px] text-zinc-500">
                0 confirmed FP across {data.rq2_null_fdr.total_stage1_cases} live evaluations
              </div>
            </div>

            <div className="cali-card p-5">
              <div className="text-xs font-medium text-zinc-500 dark:text-zinc-400">Naive n=1 Noise Filtered</div>
              <div className="mt-2 font-mono text-3xl font-extrabold text-amber-600 dark:text-amber-400">
                {data.rq2_null_fdr.naive_n1_false_alarms} → 0
              </div>
              <div className="mt-1 text-[11px] text-zinc-500">
                {(data.rq2_null_fdr.naive_n1_false_alarm_rate * 100).toFixed(2)}% raw jitter removed by BH-FDR
              </div>
            </div>

            <div className="cali-card p-5">
              <div className="text-xs font-medium text-zinc-500 dark:text-zinc-400">Token Savings vs. K=50</div>
              <div className="mt-2 font-mono text-3xl font-extrabold text-blue-600 dark:text-blue-400">
                {data.rq2_null_fdr.confirm_savings_vs_k50_pct.toFixed(1)}%
              </div>
              <div className="mt-1 text-[11px] text-zinc-500">
                0/4 futility aborted {data.rq2_null_fdr.futility_aborted}/{data.rq2_null_fdr.deduped_candidates_tested}
              </div>
            </div>

            <div className="cali-card p-5">
              <div className="text-xs font-medium text-zinc-500 dark:text-zinc-400">Total Live Audit Cost</div>
              <div className="mt-2 font-mono text-3xl font-extrabold text-zinc-950 dark:text-white">
                ${data.rq2_null_fdr.total_usd.toFixed(4)}
              </div>
              <div className="mt-1 text-[11px] text-zinc-500">Full 30-contract live calibration</div>
            </div>
          </div>
        </section>
      )}

      {/* RQ1 Multi-Regime Matched-Budget Tables */}
      {activeRegime && (
        <section className="cali-card space-y-6 p-6 sm:p-7">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <div className="flex items-center gap-2 text-base font-bold text-zinc-950 dark:text-white">
                <BarChart3 className="h-4 w-4 text-blue-600 dark:text-blue-400" />
                RQ1 Matched-Budget Evaluation ({activeRegime.n_contracts} Sealed Unseen Contracts)
              </div>
              <p className="mt-0.5 text-xs text-zinc-500 dark:text-zinc-400">
                100% token &amp; dollar accounting capped at{" "}
                {activeRegime.budget_tokens_per_contract.toLocaleString()} tokens/contract.
              </p>
            </div>

            <div className="inline-flex flex-wrap gap-1 rounded-xl border border-zinc-200 bg-zinc-100/80 p-1 dark:border-zinc-800 dark:bg-obsidian">
              {data.regimes.map((r, idx) => (
                <button
                  key={r.regime_label}
                  onClick={() => setSelectedRegimeIdx(idx)}
                  className={`rounded-lg px-3 py-1.5 font-mono text-xs font-semibold transition ${
                    selectedRegimeIdx === idx
                      ? "bg-white text-zinc-950 shadow-sm dark:bg-zinc-800 dark:text-white"
                      : "text-zinc-500 hover:text-zinc-900 dark:text-zinc-400 dark:hover:text-zinc-100"
                  }`}
                >
                  {r.base_model} → {r.cand_model}
                </button>
              ))}
            </div>
          </div>

          {/* Horizontal Comparison Bars */}
          <div className="space-y-3.5">
            {activeRegime.summaries.map((s) => {
              const pct = Math.max(2, (s.confirmed_total / maxBugs) * 100);
              return (
                <div key={s.method} className="space-y-1.5">
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                    <div className="flex items-center gap-2">
                      <span
                        className={`font-mono font-bold ${
                          s.method.startsWith("Cali")
                            ? "text-zinc-950 dark:text-white"
                            : "text-zinc-600 dark:text-zinc-400"
                        }`}
                      >
                        {s.method}
                      </span>
                      {s.confirmed_non_prose > 0 && (
                        <span className="rounded-md bg-purple-100 px-1.5 py-0.5 font-mono text-[10px] font-bold text-purple-700 dark:bg-purple-500/20 dark:text-purple-300">
                          +{s.confirmed_non_prose} exclusive non-prose
                        </span>
                      )}
                    </div>
                    <div className="flex flex-wrap items-center gap-4 font-mono text-[11px] text-zinc-500 dark:text-zinc-400">
                      <span>
                        <strong className="text-zinc-950 dark:text-white">{s.confirmed_total}</strong> bugs (
                        {s.confirmed_functional} func)
                      </span>
                      <span>${s.total_usd.toFixed(2)}</span>
                      <span className="font-bold text-emerald-700 dark:text-emerald-400">
                        {s.bugs_per_usd.toFixed(2)} bugs/$
                      </span>
                      <span>{s.mean_coverage_pct.toFixed(1)}% cov</span>
                    </div>
                  </div>
                  <div className="h-2.5 w-full overflow-hidden rounded-full bg-zinc-100 dark:bg-obsidian">
                    <div
                      className={`h-full rounded-full transition-all duration-500 ${
                        s.method === "Cali"
                          ? "bg-gradient-to-r from-blue-600 to-purple-500"
                          : s.method === "Cali-ProseOnly"
                          ? "bg-gradient-to-r from-emerald-500 to-teal-400"
                          : "bg-zinc-400 dark:bg-zinc-700"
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
              <h3 className="mb-2.5 text-[11px] font-semibold uppercase tracking-wider text-zinc-500 dark:text-zinc-400">
                Paired Tests (Two-Sided Wilcoxon With Holm Correction &amp; Bootstrap 95% CI)
              </h3>
              <div className="overflow-x-auto rounded-xl border border-zinc-200/90 dark:border-zinc-800">
                <table className="w-full text-left font-mono text-xs">
                  <thead className="bg-zinc-50 text-[11px] text-zinc-500 dark:bg-zinc-900 dark:text-zinc-400">
                    <tr>
                      <th className="px-3.5 py-2.5">Metric</th>
                      <th className="px-3.5 py-2.5">Comparison</th>
                      <th className="px-3.5 py-2.5 text-right">Totals</th>
                      <th className="px-3.5 py-2.5 text-right">Mean Diff</th>
                      <th className="px-3.5 py-2.5 text-right">95% Bootstrap CI</th>
                      <th className="px-3.5 py-2.5 text-right">Wilcoxon p</th>
                      <th className="px-3.5 py-2.5 text-right">Holm-adjusted p</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-zinc-100 bg-white dark:divide-zinc-800/70 dark:bg-obsidian/60">
                    {activeRegime.pairwise.map((p, idx) => (
                      <tr key={idx} className="hover:bg-zinc-50 dark:hover:bg-zinc-900/50">
                        <td className="px-3.5 py-2.5 text-zinc-500">{p.metric}</td>
                        <td className="px-3.5 py-2.5 text-zinc-800 dark:text-zinc-200">
                          <span className="font-bold text-blue-600 dark:text-blue-400">{p.reference}</span> vs.{" "}
                          {p.baseline}
                        </td>
                        <td className="px-3.5 py-2.5 text-right text-zinc-800 dark:text-zinc-200">
                          {p.ref_total} vs. {p.base_total}
                        </td>
                        <td
                          className={`px-3.5 py-2.5 text-right font-bold ${
                            p.mean_diff > 0
                              ? "text-emerald-600 dark:text-emerald-400"
                              : p.mean_diff < 0
                              ? "text-rose-600 dark:text-rose-400"
                              : "text-zinc-500"
                          }`}
                        >
                          {p.mean_diff >= 0 ? "+" : ""}
                          {p.mean_diff.toFixed(3)}
                        </td>
                        <td className="px-3.5 py-2.5 text-right text-zinc-600 dark:text-zinc-300">
                          [{p.ci95_low >= 0 ? "+" : ""}
                          {p.ci95_low.toFixed(3)}, {p.ci95_high >= 0 ? "+" : ""}
                          {p.ci95_high.toFixed(3)}]
                        </td>
                        <td className="px-3.5 py-2.5 text-right text-zinc-500">{p.wilcoxon_p.toFixed(4)}</td>
                        <td
                          className={`px-3.5 py-2.5 text-right font-bold ${
                            p.holm_p < 0.05 ? "text-emerald-600 dark:text-emerald-400" : "text-zinc-500"
                          }`}
                        >
                          {p.holm_p.toFixed(4)}
                          {p.holm_p < 0.05 ? " *" : ""}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {activeRegime.rq4_shrink && activeRegime.rq4_shrink.bugs_shrunk > 0 && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-emerald-200/80 bg-emerald-50/50 px-4 py-3 text-xs text-emerald-950 dark:border-emerald-500/25 dark:bg-emerald-950/15 dark:text-emerald-200">
              <div className="flex items-center gap-2">
                <CheckCircle2 className="h-4 w-4 text-emerald-600 dark:text-emerald-400" />
                <strong>RQ4 Prefix-Locked ddmin:</strong> {activeRegime.rq4_shrink.reconfirmed_count}/
                {activeRegime.rq4_shrink.bugs_shrunk} shrunk counterexamples reconfirmed (
                {activeRegime.rq4_shrink.reconfirm_rate_pct.toFixed(1)}%), mean char reduction{" "}
                {activeRegime.rq4_shrink.mean_reduction_pct.toFixed(1)}%.
              </div>
              <span className="font-mono text-zinc-600 dark:text-zinc-400">
                Union recall: {activeRegime.union_cali_contracts_count}/{activeRegime.n_contracts} contracts
              </span>
            </div>
          )}
        </section>
      )}

      {/* Novel Empirical Discoveries */}
      <section className="grid grid-cols-1 gap-5 md:grid-cols-2">
        <div className="cali-card p-6">
          <div className="inline-flex items-center gap-1.5 rounded-md bg-amber-100 px-2 py-0.5 font-mono text-[11px] font-bold text-amber-800 dark:bg-amber-500/20 dark:text-amber-300">
            <Sparkles className="h-3 w-3" /> Discovery #1
          </div>
          <h3 className="mt-3 text-base font-bold text-zinc-950 dark:text-white">
            Legacy CoT Tool-Paralysis (10/10 Reproducible)
          </h3>
          <p className="mt-2 text-xs leading-relaxed text-zinc-600 dark:text-zinc-400">
            Across 5 unseen enterprise domains (Redis, Jira, Airline, Hotel, Linear), legacy{" "}
            <code className="font-mono">&ldquo;think step by step&rdquo;</code> phrasing caused native-reasoning{" "}
            <code className="font-mono">gpt-6-luna</code> to abandon write/action tools and revert to read-only getters
            in 8/10 to 10/10 replicates (BH q ≤ 0.0039), while <code className="font-mono">gpt-4.1</code> executed
            cleanly.
          </p>
        </div>

        <div className="cali-card p-6">
          <div className="inline-flex items-center gap-1.5 rounded-md bg-purple-100 px-2 py-0.5 font-mono text-[11px] font-bold text-purple-800 dark:bg-purple-500/20 dark:text-purple-300">
            <Sparkles className="h-3 w-3" /> Discovery #2
          </div>
          <h3 className="mt-3 text-base font-bold text-zinc-950 dark:text-white">
            Warm-Cache Drift &amp; 10× Generation Asymmetry
          </h3>
          <p className="mt-2 text-xs leading-relaxed text-zinc-600 dark:text-zinc-400">
            On <code className="font-mono">migdev_03_postgres_sre</code>, both models passed cold, but under a warm
            shared prefix <code className="font-mono">gpt-6-luna</code> drifted into a forbidden tool (7/8, q = 0.0078,{" "}
            <code className="font-mono">prefix_locked=True</code>). Same-generation{" "}
            <code className="font-mono">gpt-6.2-sol → gpt-6-luna</code> (20× cheaper) showed &gt;10× fewer regressions
            than cross-generation <code className="font-mono">gpt-4.1 → gpt-6-luna</code>.
          </p>
        </div>
      </section>

      {/* Citation Box */}
      <section className="cali-card p-6">
        <div className="mb-3 flex items-center justify-between">
          <h3 className="text-xs font-bold uppercase tracking-wider text-zinc-500 dark:text-zinc-400">
            Cite Cali &amp; MigBench-v1
          </h3>
          <button
            onClick={copyBib}
            className="inline-flex items-center gap-1 text-xs font-semibold text-blue-600 hover:text-blue-500 dark:text-blue-400"
          >
            {copiedBib ? <Check className="h-3.5 w-3.5 text-emerald-500" /> : <Copy className="h-3.5 w-3.5" />}
            {copiedBib ? "Copied" : "Copy BibTeX"}
          </button>
        </div>
        <pre className="overflow-x-auto rounded-xl border border-zinc-800 bg-zinc-950 p-4 font-mono text-xs text-zinc-200">
          {BIBTEX}
        </pre>
      </section>
    </div>
  );
};
