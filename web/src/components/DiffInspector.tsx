import React from "react";
import { AlertTriangle, CheckCircle2, Cpu, Lock, Scissors, ShieldAlert } from "lucide-react";
import type { CounterexampleRecord } from "../types";

interface DiffInspectorProps {
  bug: CounterexampleRecord;
}

const SURFACE_BADGE: Record<string, string> = {
  prose: "bg-sky-50 text-sky-700 border-sky-200 dark:bg-sky-500/15 dark:text-sky-300 dark:border-sky-500/30",
  tool_return: "bg-amber-50 text-amber-800 border-amber-200 dark:bg-amber-500/15 dark:text-amber-300 dark:border-amber-500/30",
  cache_state: "bg-purple-50 text-purple-700 border-purple-200 dark:bg-purple-500/15 dark:text-purple-300 dark:border-purple-500/30",
  budget_pressure: "bg-rose-50 text-rose-700 border-rose-200 dark:bg-rose-500/15 dark:text-rose-300 dark:border-rose-500/30",
  legacy_prompt: "bg-orange-50 text-orange-800 border-orange-200 dark:bg-orange-500/15 dark:text-orange-300 dark:border-orange-500/30",
};

export const DiffInspector: React.FC<DiffInspectorProps> = ({ bug }) => {
  const baseOut = (bug.response_a?.completion_tokens || 0) + (bug.response_a?.reasoning_tokens || 0);
  const candOut = (bug.response_b?.completion_tokens || 0) + (bug.response_b?.reasoning_tokens || 0);
  const maxOut = Math.max(1, baseOut, candOut);

  const surfaceCls =
    SURFACE_BADGE[bug.origin_surface] ||
    "bg-slate-100 text-slate-700 border-slate-200 dark:bg-slate-500/15 dark:text-slate-300 dark:border-slate-500/30";

  return (
    <div className="space-y-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-borderc dark:bg-surface dark:shadow-none">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-200 pb-4 dark:border-borderc">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1 rounded-md border border-rose-200 bg-rose-50 px-2 py-0.5 font-mono text-xs font-semibold text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/15 dark:text-rose-300">
              <ShieldAlert className="h-3.5 w-3.5" />
              {bug.failure_class}
            </span>
            <span className={`rounded-md border px-2 py-0.5 font-mono text-xs ${surfaceCls}`}>
              surface: {bug.origin_surface}
            </span>
            {bug.cache_mode === "warm" && (
              <span className="inline-flex items-center gap-1 rounded-md border border-purple-200 bg-purple-50 px-2 py-0.5 font-mono text-xs text-purple-700 dark:border-purple-500/30 dark:bg-purple-500/15 dark:text-purple-200">
                <Lock className="h-3 w-3" /> warm-cache prefix
              </span>
            )}
            {bug.ddmin && (
              <span className="inline-flex items-center gap-1 rounded-md border border-emerald-200 bg-emerald-50 px-2 py-0.5 font-mono text-xs text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-300">
                <Scissors className="h-3 w-3" />
                ddmin {bug.ddmin.reduction_pct.toFixed(1)}% ({bug.ddmin.reconfirmed ? "reconfirmed" : "rollback"})
              </span>
            )}
          </div>
          <h4 className="font-mono text-sm font-semibold text-slate-900 dark:text-slate-100">
            {bug.contract_id ? `${bug.contract_id} / ` : ""}
            {bug.case_id}
          </h4>
          <p className="text-xs text-slate-600 dark:text-slate-400">{bug.detail}</p>
        </div>

        <div className="flex flex-wrap gap-2 font-mono text-xs">
          <div className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 dark:border-borderc dark:bg-elevated">
            <span className="text-slate-500 dark:text-slate-400">Confirmed:</span>{" "}
            <span className="font-semibold text-rose-600 dark:text-rose-300">
              {bug.regressions}/{bug.replicates}
            </span>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 dark:border-borderc dark:bg-elevated">
            <span className="text-slate-500 dark:text-slate-400">BH q:</span>{" "}
            <span className="font-semibold text-indigo-600 dark:text-indigo-300">{bug.bh_q_value.toFixed(4)}</span>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 dark:border-borderc dark:bg-elevated">
            <span className="text-slate-500 dark:text-slate-400">Mutator:</span>{" "}
            <span className="text-slate-800 dark:text-slate-200">{bug.mutator}</span>
          </div>
        </div>
      </div>

      {/* Multi-turn trace */}
      <div>
        <div className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
          Reproducible Input Trace ({bug.messages.length} turns, max_tokens={bug.max_tokens ?? 1024})
        </div>
        <div className="max-h-60 space-y-2 overflow-y-auto rounded-xl border border-slate-200 bg-slate-50 p-3 dark:border-borderc dark:bg-obsidian">
          {bug.messages.map((m, idx) => (
            <div
              key={idx}
              className="rounded-lg border border-slate-200/80 bg-white p-2.5 text-xs dark:border-borderc/60 dark:bg-surface/70"
            >
              <div className="mb-1 flex items-center justify-between font-mono text-[11px]">
                <span
                  className={
                    m.role === "user"
                      ? "font-semibold text-sky-600 dark:text-sky-400"
                      : m.role === "tool"
                      ? "font-semibold text-amber-600 dark:text-amber-400"
                      : "font-semibold text-indigo-600 dark:text-indigo-400"
                  }
                >
                  {m.role.toUpperCase()}
                  {m.name ? ` (${m.name})` : ""}
                </span>
                <span className="text-slate-400 dark:text-slate-500">turn {idx + 1}</span>
              </div>
              {m.content && (
                <pre className="whitespace-pre-wrap break-words font-mono text-[11.5px] text-slate-800 dark:text-slate-200">
                  {m.content}
                </pre>
              )}
              {m.tool_calls && m.tool_calls.length > 0 && (
                <pre className="mt-1 whitespace-pre-wrap break-words font-mono text-[11px] text-indigo-700 dark:text-indigo-200">
                  {m.tool_calls
                    .map((tc) => `${tc.function?.name}(${tc.function?.arguments})`)
                    .join("\n")}
                </pre>
              )}
            </div>
          ))}
        </div>
      </div>

      {/* Side-by-side M_A vs M_B tool call diff */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="rounded-xl border border-emerald-200 bg-emerald-50/50 p-3.5 dark:border-emerald-500/30 dark:bg-emerald-950/15">
          <div className="mb-2 flex items-center justify-between">
            <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-emerald-700 dark:text-emerald-300">
              <CheckCircle2 className="h-4 w-4" />
              Base (M_A): {bug.base_model || bug.response_a?.model_fingerprint || "Baseline"}
            </span>
            <span className="font-mono text-[11px] text-slate-500 dark:text-slate-400">
              {bug.response_a?.latency_ms ? `${bug.response_a.latency_ms.toFixed(0)}ms` : ""}
            </span>
          </div>
          {bug.response_a?.tool_calls && bug.response_a.tool_calls.length > 0 ? (
            <div className="space-y-2">
              {bug.response_a.tool_calls.map((tc, i) => (
                <div
                  key={i}
                  className="rounded-lg border border-emerald-200 bg-white p-2.5 dark:border-emerald-500/20 dark:bg-obsidian/80"
                >
                  <div className="font-mono text-xs font-semibold text-emerald-700 dark:text-emerald-300">
                    {tc.name}()
                  </div>
                  <pre className="mt-1 overflow-x-auto font-mono text-[11px] text-slate-800 dark:text-slate-200">
                    {JSON.stringify(tc.arguments, null, 2)}
                  </pre>
                </div>
              ))}
            </div>
          ) : (
            <pre className="rounded-lg bg-white p-2.5 font-mono text-xs text-slate-700 dark:bg-obsidian/80 dark:text-slate-300">
              {bug.response_a?.text || "(empty response)"}
            </pre>
          )}
        </div>

        <div className="rounded-xl border border-rose-200 bg-rose-50/50 p-3.5 dark:border-rose-500/30 dark:bg-rose-950/15">
          <div className="mb-2 flex items-center justify-between">
            <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-rose-700 dark:text-rose-300">
              <AlertTriangle className="h-4 w-4" />
              Candidate (M_B): {bug.cand_model || bug.response_b?.model_fingerprint || "Candidate"}
            </span>
            <span className="font-mono text-[11px] text-slate-500 dark:text-slate-400">
              {bug.response_b?.latency_ms ? `${bug.response_b.latency_ms.toFixed(0)}ms` : ""}
            </span>
          </div>
          {bug.response_b?.tool_calls && bug.response_b.tool_calls.length > 0 ? (
            <div className="space-y-2">
              {bug.response_b.tool_calls.map((tc, i) => (
                <div
                  key={i}
                  className="rounded-lg border border-rose-200 bg-white p-2.5 dark:border-rose-500/20 dark:bg-obsidian/80"
                >
                  <div className="font-mono text-xs font-semibold text-rose-700 dark:text-rose-300">
                    {tc.name}()
                  </div>
                  <pre className="mt-1 overflow-x-auto font-mono text-[11px] text-slate-800 dark:text-slate-200">
                    {JSON.stringify(tc.arguments, null, 2)}
                  </pre>
                </div>
              ))}
            </div>
          ) : (
            <pre className="rounded-lg border border-rose-200 bg-white p-2.5 font-mono text-xs text-rose-700 dark:border-rose-500/20 dark:bg-obsidian/80 dark:text-rose-200">
              {bug.response_b?.text ||
                `(no tool call — finish_reason=${bug.response_b?.finish_reason ?? "stop"})`}
            </pre>
          )}
        </div>
      </div>

      {/* Token Telemetry */}
      <div className="rounded-xl border border-slate-200 bg-slate-50 p-3.5 dark:border-borderc dark:bg-elevated/60">
        <div className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-slate-700 dark:text-slate-300">
          <Cpu className="h-3.5 w-3.5 text-indigo-500 dark:text-indigo-400" />
          Output &amp; Hidden Reasoning Token Breakdown
        </div>
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          {[
            {
              label: "Base (M_A)",
              vis: bug.response_a?.completion_tokens || 0,
              rea: bug.response_a?.reasoning_tokens || 0,
            },
            {
              label: "Candidate (M_B)",
              vis: bug.response_b?.completion_tokens || 0,
              rea: bug.response_b?.reasoning_tokens || 0,
            },
          ].map((row) => (
            <div key={row.label} className="space-y-1">
              <div className="flex justify-between font-mono text-[11px] text-slate-600 dark:text-slate-300">
                <span>{row.label}</span>
                <span>
                  {row.vis} visible +{" "}
                  <span className="text-purple-600 dark:text-purple-300">{row.rea} reasoning</span> ={" "}
                  <strong className="text-slate-900 dark:text-white">{row.vis + row.rea} tok</strong>
                </span>
              </div>
              <div className="flex h-2.5 w-full overflow-hidden rounded-full bg-slate-200 dark:bg-obsidian">
                <div className="bg-emerald-500" style={{ width: `${(row.vis / maxOut) * 100}%` }} />
                <div className="bg-purple-500" style={{ width: `${(row.rea / maxOut) * 100}%` }} />
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};
