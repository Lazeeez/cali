import React, { useMemo, useState } from "react";
import { Database, GitCompare, Layers, Search, ShieldCheck } from "lucide-react";
import { useObservatoryData } from "../data/useObservatoryData";
import { DiffInspector } from "../components/DiffInspector";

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
  return "Confusing User Prompt";
}

export const BenchmarksPage: React.FC = () => {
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
      <div className="flex h-48 items-center justify-center font-mono text-xs text-slate-400">
        Loading real-world examples...
      </div>
    );
  }

  return (
    <div className="space-y-14 pb-12">
      <section className="mx-auto max-w-2xl text-center">
        <h1 className="text-3xl font-extrabold tracking-tight text-slate-900 dark:text-white sm:text-4xl">
          Real Bugs Caught on Live Models
        </h1>
        <p className="mt-3 text-base text-slate-600 dark:text-slate-300">
          Every example below is a real regression caught on live OpenAI API calls and verified across repeated runs so
          you know it isn&apos;t random noise.
        </p>
      </section>

      {/* Interactive Real Bug Gallery */}
      <section className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm dark:border-borderc dark:bg-surface dark:shadow-none">
          <div className="flex items-center gap-2.5">
            <GitCompare className="h-5 w-5 text-indigo-600 dark:text-indigo-400" />
            <div>
              <h2 className="text-sm font-bold text-slate-900 dark:text-white">
                Click any example to compare Old Model vs. New Model
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Showing {filteredBugs.length} verified regressions from our 30-domain live test suite.
              </p>
            </div>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {[
              { id: "all", label: "All Bugs" },
              { id: "non_prose", label: "Hidden Edge Cases" },
              { id: "cache_state", label: "Cached Chat" },
              { id: "budget_pressure", label: "Token Limit" },
              { id: "legacy_prompt", label: "Legacy Prompt" },
              { id: "prose", label: "User Prompt" },
            ].map((f) => (
              <button
                key={f.id}
                onClick={() => {
                  setSurfaceFilter(f.id);
                  setSelectedBugIdx(0);
                }}
                className={`rounded-lg border px-3 py-1 text-xs font-medium transition ${
                  surfaceFilter === f.id
                    ? "border-indigo-500 bg-indigo-50 text-indigo-700 dark:border-indigo-400 dark:bg-indigo-500/20 dark:text-indigo-200"
                    : "border-slate-200 bg-slate-50 text-slate-600 hover:text-slate-900 dark:border-borderc dark:bg-elevated dark:text-slate-400"
                }`}
              >
                {f.label}
              </button>
            ))}
          </div>
        </div>

        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          <div className="max-h-[680px] space-y-2 overflow-y-auto pr-1 lg:col-span-4">
            {filteredBugs.map((b, i) => (
              <button
                key={`${b.contract_id}-${b.case_id}-${i}`}
                onClick={() => setSelectedBugIdx(i)}
                className={`w-full rounded-xl border p-3.5 text-left transition ${
                  selectedBugIdx === i
                    ? "border-indigo-500 bg-indigo-50/80 dark:border-indigo-400 dark:bg-indigo-500/15"
                    : "border-slate-200 bg-white hover:border-slate-300 dark:border-borderc dark:bg-surface dark:hover:border-slate-600"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-bold text-slate-900 dark:text-white">
                    {humanizeContract(b.contract_id)}
                  </span>
                  <span className="rounded bg-rose-100 px-1.5 py-0.5 font-mono text-[10px] font-bold text-rose-700 dark:bg-rose-500/20 dark:text-rose-300">
                    {b.regressions}/{b.replicates} failed
                  </span>
                </div>
                <div className="mt-1 text-xs text-slate-600 dark:text-slate-400">
                  Trigger: <strong className="font-medium text-slate-800 dark:text-slate-200">{humanizeSurface(b.origin_surface)}</strong>
                </div>
                <div className="mt-1 truncate text-[11px] text-slate-500 dark:text-slate-400">{b.detail}</div>
              </button>
            ))}
          </div>

          <div className="lg:col-span-8">
            {activeBug ? (
              <DiffInspector bug={activeBug} />
            ) : (
              <div className="rounded-2xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500 dark:border-borderc dark:bg-surface dark:text-slate-400">
                No examples match this filter.
              </div>
            )}
          </div>
        </div>
      </section>

      {/* 40-Domain Benchmark Catalog */}
      <section className="space-y-4 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm dark:border-borderc dark:bg-surface dark:shadow-none">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <Database className="h-5 w-5 text-emerald-600 dark:text-emerald-400" />
            <div>
              <h2 className="text-base font-bold text-slate-900 dark:text-white">
                40 Open-Source Test Workflows (MigBench-v1)
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Realistic multi-turn enterprise agent apps across fintech, DevOps, healthcare, SaaS, and travel.
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-400" />
              <input
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search workflows..."
                className="rounded-xl border border-slate-300 bg-slate-50 py-1.5 pl-8 pr-3 text-xs text-slate-900 placeholder-slate-400 focus:border-indigo-500 focus:outline-none dark:border-borderc dark:bg-obsidian dark:text-slate-100"
              />
            </div>
            {(["test", "dev"] as const).map((sp) => (
              <button
                key={sp}
                onClick={() => setSplitTab(sp)}
                className={`rounded-xl border px-3 py-1.5 text-xs font-semibold uppercase transition ${
                  splitTab === sp
                    ? "border-emerald-500 bg-emerald-50 text-emerald-700 dark:border-emerald-500/40 dark:bg-emerald-500/15 dark:text-emerald-300"
                    : "border-slate-200 bg-slate-50 text-slate-600 hover:text-slate-900 dark:border-borderc dark:bg-elevated dark:text-slate-400"
                }`}
              >
                {sp === "test" ? `Hold-Out Test (${data.migbench.splits.test?.length || 0})` : `Dev (${data.migbench.splits.dev?.length || 0})`}
              </button>
            ))}
          </div>
        </div>

        <div className="grid max-h-96 grid-cols-1 gap-3 overflow-y-auto pr-1 md:grid-cols-2 lg:grid-cols-3">
          {contractsList.map((c) => (
            <div
              key={c.id}
              className="rounded-xl border border-slate-200 bg-slate-50/70 p-3.5 transition hover:border-indigo-400 dark:border-borderc/80 dark:bg-obsidian/70 dark:hover:border-indigo-500/40"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="truncate text-xs font-bold text-slate-900 dark:text-slate-100">
                  {humanizeContract(c.id)}
                </span>
                <span className="inline-flex items-center gap-1 rounded bg-white px-1.5 py-0.5 font-mono text-[10px] text-slate-600 shadow-sm dark:bg-elevated dark:text-slate-300 dark:shadow-none">
                  <Layers className="h-3 w-3" /> {c.tool_count} tools
                </span>
              </div>
              <div className="mt-1 truncate text-xs text-slate-600 dark:text-slate-400">{c.name}</div>
              <div className="mt-2 flex items-center gap-1.5">
                <span className="inline-flex items-center gap-1 rounded bg-emerald-100/80 px-1.5 py-0.5 font-mono text-[10px] font-medium text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300">
                  <ShieldCheck className="h-2.5 w-2.5" /> {c.domain}
                </span>
              </div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
};
