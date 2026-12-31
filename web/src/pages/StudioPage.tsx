import React, { useEffect, useState } from "react";
import { FileCheck2, Play, Terminal } from "lucide-react";
import { useObservatoryData } from "../data/useObservatoryData";
import { ActionYamlGenerator } from "../components/ActionYamlGenerator";
import { CertificateView } from "../components/CertificateView";
import { LiveAuditView } from "../components/LiveAuditView";

interface StudioPageProps {
  initialMode?: "live" | "certificate" | "ci";
  initialSampleIndex?: number;
}

export const StudioPage: React.FC<StudioPageProps> = ({
  initialMode = "live",
  initialSampleIndex = 0,
}) => {
  const data = useObservatoryData();
  const [mode, setMode] = useState<"live" | "certificate" | "ci">(initialMode);

  useEffect(() => {
    setMode(initialMode);
  }, [initialMode, initialSampleIndex]);

  return (
    <div className="space-y-8 pb-12">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-zinc-200/80 pb-6 dark:border-zinc-800/80">
        <div>
          <div className="inline-flex items-center gap-1.5 rounded-full border border-zinc-200 bg-white px-2.5 py-0.5 text-[11px] font-semibold text-zinc-600 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400">
            <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" /> Zero-Backend Browser Workbench
          </div>
          <h1 className="mt-2.5 text-3xl font-extrabold tracking-tight text-zinc-950 dark:text-white sm:text-4xl">
            Cali Studio
          </h1>
          <p className="mt-1.5 text-sm text-zinc-600 dark:text-zinc-400">
            Test models side by side directly from your browser, or check and export{" "}
            <code className="font-mono text-xs">.calidiff.json</code> CLI certificates.
          </p>
        </div>

        <div className="inline-flex flex-wrap gap-1.5 rounded-xl border border-zinc-200 bg-zinc-100/80 p-1.5 dark:border-zinc-800 dark:bg-zinc-900">
          <button
            onClick={() => setMode("live")}
            className={`inline-flex min-h-[40px] items-center gap-2 rounded-lg px-4 py-2 text-xs font-semibold transition sm:text-sm ${
              mode === "live"
                ? "bg-white text-zinc-950 shadow-sm dark:bg-zinc-800 dark:text-white"
                : "text-zinc-600 hover:text-zinc-950 dark:text-zinc-400 dark:hover:text-zinc-100"
            }`}
          >
            <Play className="h-3.5 w-3.5" /> Live Workbench
          </button>
          <button
            onClick={() => setMode("certificate")}
            className={`inline-flex min-h-[40px] items-center gap-2 rounded-lg px-4 py-2 text-xs font-semibold transition sm:text-sm ${
              mode === "certificate"
                ? "bg-white text-zinc-950 shadow-sm dark:bg-zinc-800 dark:text-white"
                : "text-zinc-600 hover:text-zinc-950 dark:text-zinc-400 dark:hover:text-zinc-100"
            }`}
          >
            <FileCheck2 className="h-3.5 w-3.5" /> Inspect Certificate
          </button>
          <button
            onClick={() => setMode("ci")}
            className={`inline-flex min-h-[40px] items-center gap-2 rounded-lg px-4 py-2 text-xs font-semibold transition sm:text-sm ${
              mode === "ci"
                ? "bg-white text-zinc-950 shadow-sm dark:bg-zinc-800 dark:text-white"
                : "text-zinc-600 hover:text-zinc-950 dark:text-zinc-400 dark:hover:text-zinc-100"
            }`}
          >
            <Terminal className="h-3.5 w-3.5" /> CI Action YAML
          </button>
        </div>
      </div>

      {mode === "live" ? (
        <LiveAuditView />
      ) : mode === "ci" ? (
        <ActionYamlGenerator />
      ) : data ? (
        <CertificateView
          key={`sample-${initialSampleIndex}`}
          sampleCertificates={data.sample_certificates}
          initialSampleIndex={initialSampleIndex}
        />
      ) : (
        <div className="flex h-64 flex-col items-center justify-center gap-3">
          <div className="h-6 w-6 animate-spin rounded-full border-2 border-zinc-300 border-t-zinc-900 dark:border-zinc-700 dark:border-t-white" />
          <span className="font-mono text-xs text-zinc-400">Loading sample certificates...</span>
        </div>
      )}
    </div>
  );
};
