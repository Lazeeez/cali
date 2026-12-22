import React, { useState } from "react";
import { FileCheck2, Play } from "lucide-react";
import { useObservatoryData } from "../data/useObservatoryData";
import { CertificateView } from "../components/CertificateView";
import { LiveAuditView } from "../components/LiveAuditView";

export const StudioPage: React.FC = () => {
  const data = useObservatoryData();
  // Default to the instant 1-click Live Tester so new visitors immediately understand & try Cali!
  const [mode, setMode] = useState<"live" | "certificate">("live");

  return (
    <div className="space-y-6 pb-12">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-3xl font-extrabold tracking-tight text-slate-900 dark:text-white">
            Try Cali Live
          </h1>
          <p className="mt-1.5 text-sm text-slate-600 dark:text-slate-400">
            Run a quick side-by-side model test right in your browser (or inspect a saved{" "}
            <code className="font-mono">.calidiff.json</code> report from the CLI).
          </p>
        </div>

        <div className="inline-flex rounded-xl border border-slate-200 bg-slate-100 p-1 dark:border-borderc dark:bg-surface">
          <button
            onClick={() => setMode("live")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-4 py-2 text-xs font-semibold transition ${
              mode === "live"
                ? "bg-white text-indigo-700 shadow-sm dark:bg-indigo-500/20 dark:text-indigo-200"
                : "text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-200"
            }`}
          >
            <Play className="h-3.5 w-3.5" /> 1. Instant Browser Test
          </button>
          <button
            onClick={() => setMode("certificate")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-4 py-2 text-xs font-semibold transition ${
              mode === "certificate"
                ? "bg-white text-indigo-700 shadow-sm dark:bg-indigo-500/20 dark:text-indigo-200"
                : "text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-200"
            }`}
          >
            <FileCheck2 className="h-3.5 w-3.5" /> 2. Open CLI Report (.calidiff.json)
          </button>
        </div>
      </div>

      {mode === "live" ? (
        <LiveAuditView />
      ) : data ? (
        <CertificateView sampleCertificates={data.sample_certificates} />
      ) : (
        <div className="flex h-48 items-center justify-center font-mono text-xs text-slate-400">
          Loading sample safety reports...
        </div>
      )}
    </div>
  );
};
