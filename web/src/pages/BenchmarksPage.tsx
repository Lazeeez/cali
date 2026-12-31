import React, { useMemo, useState } from "react";
import { Database, GitCompare, Layers, Search, ShieldCheck } from "lucide-react";
import { useObservatoryData } from "../data/useObservatoryData";
import { DiffInspector } from "../components/DiffInspector";
import { MigrationLeaderboard } from "../components/MigrationLeaderboard";

interface BenchmarksPageProps {
  onOpenInStudio?: (sampleIndex: number) => void;
}

function humanizeContract(id?: string): string {
  if (!id) return "Agent Workflow";
  return id
    .replace(/^mig(?:dev|test)_\d+_/, "")
    .split("_")
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(" ");
}

function humanizeSurface(s: string): string {
  if (s === "legacy_prompt") return "Legacy Prompt";
  if (s === "budget_pressure") return "Tight Token Limit";
  if (s === "cache_state") return "Long Cached Chat";
  if (s === "tool_return") return "Tricky API Response";
  return "User Prompt";
}

export const BenchmarksPage: React.FC<BenchmarksPageProps> = ({ onOpenInStudio }) => {
  const data = useObservatoryData();
  const [surfaceFilter, setSurfaceFilter] = useState<string>("all");
  const [selectedBugIdx, setSelectedBugIdx] = useState(0);
  const [splitTab, setSplitTab] = useState<"test" | "dev">("test");
  const [query, setQuery] = useState("");

  const filteredBugs = useMemo(() => {
    const list = data?.featured_counterexamples ?? [];
    if (surfaceFilter === "all") return list;
    if (surfaceFilter === "non_prose") {
      return list.filter((b) => b.origin_surface !== "prose");
    }
    return list.filter((b) => b.origin_surface === surfaceFilter);
  }, [data, surfaceFilter]);

  const activeBug = filteredBugs[selectedBugIdx] || filteredBugs[0] || null;

  const contractsList = useMemo(() => {
    const raw = data?.migbench.splits[splitTab] ?? [];
    const q = query.trim().toLowerCase();
    if (!q) return raw;
    return raw.filter(
      (c) =>
        c.id.toLowerCase().includes(q) ||
        c.name.toLowerCase().includes(q) ||
        c.domain.toLowerCase().includes(q)
    );
  }, [data, splitTab, query]);

  if (!data) {
    return (
      <div className="flex h-64 flex-col items-center justify-center gap-3">
        <div className="h-6 w-6 animate-spin rounded-full border-2 border-zinc-300 border-t-zinc-900 dark:border-zinc-700 dark:border-t-white" />
        <span className="font-mono text-xs text-zinc-400">Loading real-world catches...</span>
      </div>
    );
  }

  const totalContracts =
    (data.migbench.splits.dev?.length ?? 0) + (data.migbench.splits.test?.length ?? 0);

  return (
    <div className="space-y-16 pb-12">
      {/* Header + Summary Strip */}
      <section className="space-y-8">
        <div className="mx-auto max-w-2xl text-center">
          <div className="inline-flex items-center gap-1.5 rounded-full border border-zinc-200 bg-white px-3 py-1 text-xs font-semibold text-zinc-600 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400">
            Live Evidence · MigBench-v1
          </div>
          <h1 className="mt-4 text-3xl font-extrabold tracking-tight text-zinc-950 dark:text-white sm:text-5xl">
            Real regressions caught on live models
          </h1>
          <p className="mt-3 text-base text-zinc-600 dark:text-zinc-400">
            Every bug below was captured from live API calls and statistically confirmed across repeated runs—zero
            synthetic mockups.
          </p>
        </div>

        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {[
            { label: "Enterprise Workflows", value: `${totalContracts}`, sub: "10 Dev + 30 Hold-Out Test" },
            { label: "Featured Live Catches", value: `${data.featured_counterexamples.length}`, sub: "BH-FDR confirmed (q ≤ 0.05)" },
            { label: "Null-Study False Alarms", value: "0 / 30", sub: "Contracts; 95% upper bound 9.5%" },
            { label: "Non-Prose Bugs", value: "6 vs 0", sub: "Adjusted p = 0.27 (suggestive)" },
          ].map((k) => (
            <div key={k.label} className="cali-card p-4">
              <div className="text-[11px] font-medium text-zinc-500 dark:text-zinc-400">{k.label}</div>
              <div className="mt-1 font-mono text-2xl font-extrabold text-zinc-950 dark:text-white">{k.value}</div>
              <div className="mt-0.5 text-[11px] text-zinc-400 dark:text-zinc-500">{k.sub}</div>
            </div>
          ))}
        </div>
      </section>

      {/* Filterable & Sortable Model Migration Leaderboard */}
      <MigrationLeaderboard data={data} onOpenInStudio={onOpenInStudio} />

      {/* Master-Detail Live Bug Explorer */}
      <section className="space-y-4">
        <div className="cali-card flex flex-wrap items-center justify-between gap-3 p-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-zinc-100 text-zinc-700 dark:bg-zinc-800 dark:text-zinc-200">
              <GitCompare className="h-4 w-4" />
            </div>
            <div>
              <h2 className="text-sm font-bold text-zinc-950 dark:text-white">Interactive Diff Gallery</h2>
              <p className="text-xs text-zinc-500 dark:text-zinc-400">
                Showing {filteredBugs.length} verified regressions — click any row to inspect full trace &amp; token breakdown.
              </p>
            </div>
          </div>

          <div className="flex flex-wrap gap-1.5 rounded-xl border border-zinc-200 bg-zinc-100/70 p-1.5 dark:border-zinc-800 dark:bg-obsidian">
            {[
              { id: "all", label: "All" },
              { id: "non_prose", label: "Non-Prose" },
              { id: "cache_state", label: "Cache" },
              { id: "budget_pressure", label: "Budget" },
              { id: "legacy_prompt", label: "Legacy CoT" },
              { id: "prose", label: "Prose" },
            ].map((f) => (
              <button
                key={f.id}
                onClick={() => {
                  setSurfaceFilter(f.id);
                  setSelectedBugIdx(0);
                }}
                className={`min-h-[34px] rounded-lg px-3.5 py-1.5 text-xs font-semibold transition ${
                  surfaceFilter === f.id
                    ? "bg-white text-zinc-950 shadow-sm dark:bg-zinc-800 dark:text-white"
                    : "text-zinc-600 hover:text-zinc-950 dark:text-zinc-400 dark:hover:text-zinc-100"
                }`}
              >
                {f.label}
              </button>
            ))}
          </div>
        </div>

        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          <div className="relative z-0 max-h-[360px] space-y-3 overflow-x-hidden overflow-y-auto pr-1 lg:col-span-4 lg:max-h-[720px]">
            {filteredBugs.map((b, i) => {
              const selected = selectedBugIdx === i;
              return (
                <button
                  key={`${b.contract_id}-${b.case_id}-${i}`}
                  onClick={() => setSelectedBugIdx(i)}
                  className={`w-full rounded-xl border p-4 text-left transition ${
                    selected
                      ? "border-zinc-950 bg-zinc-950 text-white shadow-sm dark:border-white dark:bg-white dark:text-zinc-950"
                      : "border-zinc-200/90 bg-white hover:border-zinc-300 dark:border-zinc-800 dark:bg-surface dark:hover:border-zinc-700"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate text-xs font-bold">{humanizeContract(b.contract_id)}</span>
                    <span
                      className={`shrink-0 rounded-md px-1.5 py-0.5 font-mono text-[10px] font-bold ${
                        selected
                          ? "bg-rose-500/25 text-rose-200 dark:bg-rose-600/15 dark:text-rose-700"
                          : "bg-rose-50 text-rose-700 dark:bg-rose-500/15 dark:text-rose-300"
                      }`}
                    >
                      {b.regressions}/{b.replicates}
                    </span>
                  </div>
                  <div
                    className={`mt-1 text-[11px] font-medium ${
                      selected ? "text-zinc-300 dark:text-zinc-600" : "text-zinc-500 dark:text-zinc-400"
                    }`}
                  >
                    {humanizeSurface(b.origin_surface)} · {b.failure_class}
                  </div>
                  <div
                    className={`mt-1 truncate text-[11px] ${
                      selected ? "text-zinc-400 dark:text-zinc-500" : "text-zinc-400 dark:text-zinc-500"
                    }`}
                  >
                    {b.detail}
                  </div>
                </button>
              );
            })}
          </div>

          <div className="lg:col-span-8">
            {activeBug ? (
              <DiffInspector bug={activeBug} />
            ) : (
              <div className="cali-card p-10 text-center text-sm text-zinc-500 dark:text-zinc-400">
                No regressions match this filter.
              </div>
            )}
          </div>
        </div>
      </section>

      {/* 40-Domain Sealed MigBench-v1 Directory */}
      <section className="cali-card space-y-5 p-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-emerald-50 text-emerald-600 dark:bg-emerald-500/15 dark:text-emerald-400">
              <Database className="h-4 w-4" />
            </div>
            <div>
              <h2 className="text-base font-bold text-zinc-950 dark:text-white">
                MigBench-v1 Open-Source Benchmark ({totalContracts} Domains)
              </h2>
              <p className="text-xs text-zinc-500 dark:text-zinc-400">
                SHA-256 sealed multi-turn MCP contracts across fintech, healthcare, DevOps, SaaS, data, and travel.
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <Search className="pointer-events-none absolute left-3 top-2.5 h-3.5 w-3.5 text-zinc-400" />
              <input
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search domain or contract..."
                className="cali-input w-56 pl-8"
              />
            </div>

            <div className="inline-flex rounded-xl border border-zinc-200 bg-zinc-100/70 p-0.5 dark:border-zinc-800 dark:bg-obsidian">
              {(["test", "dev"] as const).map((sp) => (
                <button
                  key={sp}
                  onClick={() => setSplitTab(sp)}
                  className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                    splitTab === sp
                      ? "bg-white text-zinc-950 shadow-sm dark:bg-zinc-800 dark:text-white"
                      : "text-zinc-500 hover:text-zinc-900 dark:text-zinc-400 dark:hover:text-zinc-200"
                  }`}
                >
                  {sp === "test"
                    ? `Hold-Out Test (${data.migbench.splits.test?.length || 0})`
                    : `Dev (${data.migbench.splits.dev?.length || 0})`}
                </button>
              ))}
            </div>
          </div>
        </div>

        <div className="grid max-h-[420px] grid-cols-1 gap-3 overflow-y-auto pr-1 md:grid-cols-2 lg:grid-cols-3">
          {contractsList.map((c) => (
            <div
              key={c.id}
              className="rounded-xl border border-zinc-200/80 bg-zinc-50/70 p-4 transition hover:border-zinc-300 hover:bg-white dark:border-zinc-800/80 dark:bg-obsidian/70 dark:hover:border-zinc-700"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="truncate text-xs font-bold text-zinc-950 dark:text-zinc-100">
                  {humanizeContract(c.id)}
                </span>
                <span className="inline-flex shrink-0 items-center gap-1 rounded-md border border-zinc-200 bg-white px-1.5 py-0.5 font-mono text-[10px] font-medium text-zinc-600 dark:border-zinc-800 dark:bg-surface dark:text-zinc-300">
                  <Layers className="h-2.5 w-2.5" /> {c.tool_count} tools
                </span>
              </div>
              <div className="mt-1 truncate text-xs text-zinc-500 dark:text-zinc-400">{c.name}</div>
              <div className="mt-3 flex items-center justify-between">
                <span className="inline-flex items-center gap-1 rounded-md bg-emerald-50 px-2 py-0.5 font-mono text-[10px] font-semibold text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300">
                  <ShieldCheck className="h-2.5 w-2.5" /> {c.domain}
                </span>
                <span className="font-mono text-[10px] text-zinc-400">{c.seed_count} seeds</span>
              </div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
};
