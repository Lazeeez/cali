import React, { useEffect, useRef, useState } from "react";
import { AlertTriangle, Check, CheckCircle2, Copy, Cpu, Lock, Scissors, ShieldAlert } from "lucide-react";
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
  const [copiedTrace, setCopiedTrace] = useState(false);
  const copyTimerRef = useRef<number | null>(null);
  // Current CLI certificates use shrink. Earlier Studio exports used ddmin.
  const reduction = bug.shrink ? (bug.shrink.enabled ? bug.shrink : null) : bug.ddmin;

  useEffect(() => {
    return () => {
      if (copyTimerRef.current !== null) {
        window.clearTimeout(copyTimerRef.current);
      }
    };
  }, []);

  const baseOut = (bug.response_a?.completion_tokens || 0) + (bug.response_a?.reasoning_tokens || 0);
  const candOut = (bug.response_b?.completion_tokens || 0) + (bug.response_b?.reasoning_tokens || 0);
  const maxOut = Math.max(1, baseOut, candOut);

  const surfaceCls =
    SURFACE_BADGE[bug.origin_surface] ||
    "bg-zinc-100 text-zinc-700 border-zinc-200 dark:bg-zinc-800 dark:text-zinc-300 dark:border-zinc-700";

  const copyTrace = async () => {
    try {
      await navigator.clipboard.writeText(JSON.stringify(bug.messages, null, 2));
      setCopiedTrace(true);
      if (copyTimerRef.current !== null) {
        window.clearTimeout(copyTimerRef.current);
      }
      copyTimerRef.current = window.setTimeout(() => {
        setCopiedTrace(false);
        copyTimerRef.current = null;
      }, 1800);
    } catch {
      setCopiedTrace(false);
    }
  };

  return (
    <div className="cali-card space-y-6 p-6 sm:p-7">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-4 border-b border-zinc-200/80 pb-5 dark:border-zinc-800/80">
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1 rounded-md border border-rose-200 bg-rose-50 px-2.5 py-1 font-mono text-xs font-bold text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/15 dark:text-rose-300">
              <ShieldAlert className="h-3.5 w-3.5" />
              {bug.failure_class}
            </span>
            <span className={`rounded-md border px-2.5 py-1 font-mono text-xs font-medium ${surfaceCls}`}>
              {bug.origin_surface}
            </span>
            {bug.cache_mode === "warm" && (
              <span className="inline-flex items-center gap-1 rounded-md border border-purple-200 bg-purple-50 px-2.5 py-1 font-mono text-xs text-purple-700 dark:border-purple-500/30 dark:bg-purple-500/15 dark:text-purple-200">
                <Lock className="h-3 w-3" /> warm-cache
              </span>
            )}
            {reduction && (
              <span className="inline-flex items-center gap-1 rounded-md border border-emerald-200 bg-emerald-50 px-2.5 py-1 font-mono text-xs text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-300">
                <Scissors className="h-3 w-3" />
                ddmin -{reduction.reduction_pct.toFixed(0)}% ({reduction.reconfirmed ? "reconfirmed" : "rollback"})
              </span>
            )}
          </div>

          <h4 className="font-mono text-sm font-bold text-zinc-950 dark:text-zinc-100 sm:text-base">
            {bug.contract_id ? `${bug.contract_id} / ` : ""}
            {bug.case_id}
          </h4>
          <p className="text-xs leading-relaxed text-zinc-600 dark:text-zinc-400 sm:text-sm">{bug.detail}</p>
        </div>

        <div className="flex flex-wrap gap-2 font-mono text-xs">
          <div className="rounded-lg border border-zinc-200 bg-zinc-50 px-3 py-1.5 dark:border-zinc-800 dark:bg-obsidian">
            <span className="text-zinc-500">Runs:</span>{" "}
            <span className="font-bold text-rose-600 dark:text-rose-300">
              {bug.regressions}/{bug.replicates}
            </span>
          </div>
          <div className="rounded-lg border border-zinc-200 bg-zinc-50 px-3 py-1.5 dark:border-zinc-800 dark:bg-obsidian">
            <span className="text-zinc-500">q:</span>{" "}
            <span className="font-bold text-blue-600 dark:text-blue-400">{bug.bh_q_value.toFixed(4)}</span>
          </div>
          <div className="rounded-lg border border-zinc-200 bg-zinc-50 px-3 py-1.5 dark:border-zinc-800 dark:bg-obsidian">
            <span className="text-zinc-500">Mutator:</span>{" "}
            <span className="text-zinc-800 dark:text-zinc-200">{bug.mutator}</span>
          </div>
        </div>
      </div>

      {/* Reproducible Multi-Turn Trace */}
      <div>
        <div className="mb-2.5 flex items-center justify-between gap-2">
          <span className="text-xs font-semibold uppercase tracking-wider text-zinc-500 dark:text-zinc-400">
            Reproducible Input Trace ({bug.messages.length} turn{bug.messages.length > 1 ? "s" : ""}, max_tokens=
            {bug.max_tokens ?? 1024})
          </span>
          <button
            onClick={copyTrace}
            className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg border border-zinc-200 px-3 py-1 text-xs font-semibold text-zinc-600 transition hover:bg-zinc-100 hover:text-zinc-900 dark:border-zinc-800 dark:text-zinc-400 dark:hover:bg-zinc-800 dark:hover:text-white"
          >
            {copiedTrace ? <Check className="h-3.5 w-3.5 text-emerald-500" /> : <Copy className="h-3.5 w-3.5" />}
            {copiedTrace ? "Copied" : "Copy JSON"}
          </button>
        </div>

        <div className="max-h-72 space-y-3 overflow-y-auto rounded-xl border border-zinc-200/80 bg-zinc-50/80 p-4 dark:border-zinc-800 dark:bg-obsidian">
          {bug.messages.map((m, idx) => (
            <div
              key={idx}
              className="rounded-lg border border-zinc-200/80 bg-white p-3.5 text-xs dark:border-zinc-800/80 dark:bg-surface"
            >
              <div className="mb-1 flex items-center justify-between font-mono text-[10px]">
                <span
                  className={
                    m.role === "user"
                      ? "font-bold text-blue-600 dark:text-blue-400"
                      : m.role === "tool"
                      ? "font-bold text-amber-600 dark:text-amber-400"
                      : "font-bold text-purple-600 dark:text-purple-400"
                  }
                >
                  {m.role.toUpperCase()}
                  {m.name ? ` · ${m.name}` : ""}
                </span>
                <span className="text-zinc-400">turn {idx + 1}</span>
              </div>
              {m.content && (
                <pre className="whitespace-pre-wrap break-words font-mono text-[11.5px] leading-relaxed text-zinc-800 dark:text-zinc-200">
                  {m.content}
                </pre>
              )}
              {m.tool_calls && m.tool_calls.length > 0 && (
                <pre className="mt-1 whitespace-pre-wrap break-words font-mono text-[11px] text-blue-700 dark:text-blue-300">
                  {m.tool_calls.map((tc) => `${tc.function?.name}(${tc.function?.arguments})`).join("\n")}
                </pre>
              )}
            </div>
          ))}
        </div>
      </div>

      {/* Side-by-Side Tool Call Diff */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="rounded-xl border border-emerald-200/90 bg-emerald-50/40 p-4 dark:border-emerald-500/25 dark:bg-emerald-950/15">
          <div className="mb-2.5 flex items-center justify-between">
            <span className="inline-flex items-center gap-1.5 text-xs font-bold text-emerald-700 dark:text-emerald-300">
              <CheckCircle2 className="h-4 w-4" />
              Base: {bug.base_model || bug.response_a?.model_fingerprint || "Baseline"}
            </span>
            <span className="font-mono text-[11px] text-zinc-500">
              {bug.response_a?.latency_ms ? `${bug.response_a.latency_ms.toFixed(0)}ms` : ""}
            </span>
          </div>
          {bug.response_a?.tool_calls && bug.response_a.tool_calls.length > 0 ? (
            <div className="space-y-2">
              {bug.response_a.tool_calls.map((tc, i) => (
                <div
                  key={i}
                  className="rounded-lg border border-emerald-200/70 bg-white p-3 dark:border-emerald-500/20 dark:bg-obsidian"
                >
                  <div className="font-mono text-xs font-bold text-emerald-700 dark:text-emerald-300">
                    {tc.name}()
                  </div>
                  <pre className="mt-1 overflow-x-auto font-mono text-[11px] text-zinc-800 dark:text-zinc-200">
                    {JSON.stringify(tc.arguments, null, 2)}
                  </pre>
                </div>
              ))}
            </div>
          ) : (
            <pre className="rounded-lg bg-white p-3 font-mono text-xs text-zinc-700 dark:bg-obsidian dark:text-zinc-300">
              {bug.response_a?.text || "(empty response)"}
            </pre>
          )}
        </div>

        <div className="rounded-xl border border-rose-200/90 bg-rose-50/40 p-4 dark:border-rose-500/25 dark:bg-rose-950/15">
          <div className="mb-2.5 flex items-center justify-between">
            <span className="inline-flex items-center gap-1.5 text-xs font-bold text-rose-700 dark:text-rose-300">
              <AlertTriangle className="h-4 w-4" />
              Cand: {bug.cand_model || bug.response_b?.model_fingerprint || "Candidate"}
            </span>
            <span className="font-mono text-[11px] text-zinc-500">
              {bug.response_b?.latency_ms ? `${bug.response_b.latency_ms.toFixed(0)}ms` : ""}
            </span>
          </div>
          {bug.response_b?.tool_calls && bug.response_b.tool_calls.length > 0 ? (
            <div className="space-y-2">
              {bug.response_b.tool_calls.map((tc, i) => (
                <div
                  key={i}
                  className="rounded-lg border border-rose-200/70 bg-white p-3 dark:border-rose-500/20 dark:bg-obsidian"
                >
                  <div className="font-mono text-xs font-bold text-rose-700 dark:text-rose-300">{tc.name}()</div>
                  <pre className="mt-1 overflow-x-auto font-mono text-[11px] text-zinc-800 dark:text-zinc-200">
                    {JSON.stringify(tc.arguments, null, 2)}
                  </pre>
                </div>
              ))}
            </div>
          ) : (
            <pre className="rounded-lg border border-rose-200/70 bg-white p-3 font-mono text-xs text-rose-700 dark:border-rose-500/20 dark:bg-obsidian dark:text-rose-200">
              {bug.response_b?.text ||
                `(no tool call — finish_reason=${bug.response_b?.finish_reason ?? "stop"})`}
            </pre>
          )}
        </div>
      </div>

      {/* Token Telemetry */}
      <div className="rounded-xl border border-zinc-200/80 bg-zinc-50/80 p-4 dark:border-zinc-800 dark:bg-obsidian/80">
        <div className="mb-2.5 flex items-center gap-1.5 text-xs font-bold text-zinc-700 dark:text-zinc-300">
          <Cpu className="h-3.5 w-3.5 text-blue-600 dark:text-blue-400" />
          Visible vs. Hidden Reasoning Tokens
        </div>
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {[
            {
              label: "Base",
              vis: bug.response_a?.completion_tokens || 0,
              rea: bug.response_a?.reasoning_tokens || 0,
            },
            {
              label: "Candidate",
              vis: bug.response_b?.completion_tokens || 0,
              rea: bug.response_b?.reasoning_tokens || 0,
            },
          ].map((row) => (
            <div key={row.label} className="space-y-1.5">
              <div className="flex justify-between font-mono text-[11px] text-zinc-600 dark:text-zinc-400">
                <span>{row.label}</span>
                <span>
                  {row.vis} visible +{" "}
                  <span className="text-purple-600 dark:text-purple-400">{row.rea} reasoning</span> ={" "}
                  <strong className="text-zinc-950 dark:text-white">{row.vis + row.rea}</strong>
                </span>
              </div>
              <div className="flex h-2 w-full overflow-hidden rounded-full bg-zinc-200 dark:bg-zinc-800">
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
