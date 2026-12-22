import React, { useEffect, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Download,
  FileJson,
  ShieldCheck,
  ShieldX,
  Upload,
} from "lucide-react";
import type { CaliDiffCertificate } from "../types";
import {
  downloadTextFile,
  exportCertToJsonl,
  exportCertToPromptfoo,
  exportCertToPytest,
  verifyCertificateSha256,
  type VerificationOutcome,
} from "../utils/cryptoAndExport";
import { DiffInspector } from "./DiffInspector";
import { ParetoChart } from "./ParetoChart";

interface CertificateViewProps {
  sampleCertificates: CaliDiffCertificate[];
}

export const CertificateView: React.FC<CertificateViewProps> = ({ sampleCertificates }) => {
  const [cert, setCert] = useState<CaliDiffCertificate | null>(sampleCertificates[0] || null);
  const [selectedCand, setSelectedCand] = useState<string | null>(
    sampleCertificates[0]?.candidates[0]?.candidate_name || null
  );
  const [verification, setVerification] = useState<VerificationOutcome | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [isDragging, setIsDragging] = useState(false);

  useEffect(() => {
    if (!cert) return;
    let active = true;
    verifyCertificateSha256(cert).then((res) => {
      if (active) setVerification(res);
    });
    return () => {
      active = false;
    };
  }, [cert]);

  const loadFile = (file: File) => {
    setUploadError(null);
    const reader = new FileReader();
    reader.onload = () => {
      try {
        const parsed = JSON.parse(String(reader.result)) as CaliDiffCertificate;
        if (!parsed.schema_version || !parsed.contract || !Array.isArray(parsed.candidates)) {
          setUploadError("Invalid file: expected an `calidiff/v1` certificate JSON.");
          return;
        }
        setCert(parsed);
        setSelectedCand(parsed.candidates[0]?.candidate_name || null);
      } catch (e) {
        setUploadError(`Failed to parse JSON: ${e instanceof Error ? e.message : String(e)}`);
      }
    };
    reader.readAsText(file);
  };

  const activeCandidate =
    cert?.candidates.find((c) => c.candidate_name === selectedCand) || cert?.candidates[0] || null;

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setIsDragging(true);
          }}
          onDragLeave={() => setIsDragging(false)}
          onDrop={(e) => {
            e.preventDefault();
            setIsDragging(false);
            const f = e.dataTransfer.files?.[0];
            if (f) loadFile(f);
          }}
          className={`flex flex-col items-center justify-center rounded-2xl border-2 border-dashed p-6 text-center transition lg:col-span-2 ${
            isDragging
              ? "border-indigo-500 bg-indigo-50 dark:border-indigo-400 dark:bg-indigo-500/10"
              : "border-slate-300 bg-white hover:border-indigo-400 dark:border-borderc dark:bg-surface dark:hover:border-slate-600"
          }`}
        >
          <Upload className="mb-2 h-6 w-6 text-indigo-600 dark:text-indigo-400" />
          <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">
            Drop any <span className="font-mono text-indigo-600 dark:text-indigo-300">.calidiff.json</span> Migration Certificate here
          </div>
          <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
            100% browser-local Web Crypto verification &amp; test export. Zero files ever leave your device.
          </p>
          <label className="mt-3 cursor-pointer rounded-xl border border-indigo-200 bg-indigo-50 px-4 py-1.5 text-xs font-semibold text-indigo-700 hover:bg-indigo-100 dark:border-indigo-400/40 dark:bg-indigo-500/15 dark:text-indigo-200 dark:hover:bg-indigo-500/25">
            Choose Local File
            <input
              type="file"
              accept=".json,.calidiff.json"
              className="hidden"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) loadFile(f);
              }}
            />
          </label>
          {uploadError && (
            <div className="mt-2 inline-flex items-center gap-1.5 text-xs text-rose-600 dark:text-rose-400">
              <AlertCircle className="h-3.5 w-3.5" /> {uploadError}
            </div>
          )}
        </div>

        <div className="space-y-2.5 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm dark:border-borderc dark:bg-surface dark:shadow-none">
          <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
            <FileJson className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400" />
            Preloaded Certificates
          </div>
          {sampleCertificates.map((sc) => (
            <button
              key={sc.certificate_sha256}
              onClick={() => {
                setCert(sc);
                setSelectedCand(sc.candidates[0]?.candidate_name || null);
                setUploadError(null);
              }}
              className={`w-full rounded-xl border p-3 text-left transition ${
                cert?.certificate_sha256 === sc.certificate_sha256
                  ? "border-indigo-500 bg-indigo-50/70 dark:border-indigo-400 dark:bg-indigo-500/15"
                  : "border-slate-200 bg-slate-50 hover:border-slate-300 dark:border-borderc dark:bg-elevated dark:hover:border-slate-600"
              }`}
            >
              <div className="font-mono text-xs font-semibold text-slate-900 dark:text-slate-100">{sc.contract.id}</div>
              <div className="mt-0.5 text-[11px] text-slate-500 dark:text-slate-400">
                Base: {sc.base_model.name} · {sc.candidates.length} candidates
              </div>
            </button>
          ))}
        </div>
      </div>

      {cert && (
        <>
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm dark:border-borderc dark:bg-surface dark:shadow-none">
            <div className="flex items-start gap-3">
              {verification?.status === "tampered" ? (
                <ShieldX className="mt-0.5 h-5 w-5 text-rose-600 dark:text-rose-400" />
              ) : (
                <ShieldCheck className="mt-0.5 h-5 w-5 text-emerald-600 dark:text-emerald-400" />
              )}
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-sm font-semibold text-slate-900 dark:text-white">
                    {cert.contract.name}
                  </span>
                  <span
                    className={`rounded-full px-2.5 py-0.5 font-mono text-[10px] font-semibold uppercase ${
                      verification?.status === "tampered"
                        ? "bg-rose-100 text-rose-700 dark:bg-rose-500/20 dark:text-rose-300"
                        : "bg-emerald-100 text-emerald-700 dark:bg-emerald-500/20 dark:text-emerald-300"
                    }`}
                  >
                    {verification?.status === "verified"
                      ? "SHA-256 Verified"
                      : verification?.status === "python_float_note"
                      ? "Signed calidiff/v1"
                      : verification?.status === "tampered"
                      ? "Hash Mismatch"
                      : "Checking..."}
                  </span>
                </div>
                <div className="mt-0.5 break-all font-mono text-[11px] text-slate-500 dark:text-slate-400">
                  sha256={cert.certificate_sha256} · {cert.decoding_mode} · {cert.contract.tool_count} MCP tools
                </div>
                {verification && <div className="mt-1 text-[11px] text-slate-500 dark:text-slate-400">{verification.message}</div>}
              </div>
            </div>

            <div className="flex flex-wrap gap-2">
              <button
                onClick={() =>
                  downloadTextFile(`test_${cert.contract.id}_regressions.py`, exportCertToPytest(cert))
                }
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700 hover:border-indigo-400 dark:border-borderc dark:bg-elevated dark:text-slate-200"
              >
                <Download className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400" /> Pytest
              </button>
              <button
                onClick={() =>
                  downloadTextFile(`promptfoo_${cert.contract.id}.yaml`, exportCertToPromptfoo(cert))
                }
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700 hover:border-indigo-400 dark:border-borderc dark:bg-elevated dark:text-slate-200"
              >
                <Download className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400" /> Promptfoo
              </button>
              <button
                onClick={() =>
                  downloadTextFile(`${cert.contract.id}_counterexamples.jsonl`, exportCertToJsonl(cert))
                }
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700 hover:border-indigo-400 dark:border-borderc dark:bg-elevated dark:text-slate-200"
              >
                <Download className="h-3.5 w-3.5 text-amber-600 dark:text-amber-400" /> JSONL
              </button>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
            <ParetoChart
              cert={cert}
              selectedCandidate={selectedCand}
              onSelectCandidate={(name) => setSelectedCand(name)}
            />

            <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-borderc dark:bg-surface dark:shadow-none">
              <h3 className="mb-3 text-sm font-semibold text-slate-900 dark:text-white">
                Candidate Certification Matrix
              </h3>
              <div className="overflow-x-auto">
                <table className="w-full text-left font-mono text-xs">
                  <thead className="border-b border-slate-200 text-slate-500 dark:border-borderc dark:text-slate-400">
                    <tr>
                      <th className="pb-2 pr-2">Candidate</th>
                      <th className="pb-2 pr-2">Verdict</th>
                      <th className="pb-2 pr-2 text-right">Bugs</th>
                      <th className="pb-2 pr-2 text-right">95% UCB</th>
                      <th className="pb-2 pr-2 text-right">$/1k</th>
                      <th className="pb-2 text-right">p95</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-borderc/60">
                    {cert.candidates.map((c) => {
                      const active = activeCandidate?.candidate_name === c.candidate_name;
                      return (
                        <tr
                          key={c.candidate_name}
                          onClick={() => setSelectedCand(c.candidate_name)}
                          className={`cursor-pointer transition ${
                            active
                              ? "bg-indigo-50/80 dark:bg-indigo-500/15"
                              : "hover:bg-slate-50 dark:hover:bg-elevated/60"
                          }`}
                        >
                          <td className="py-2.5 pr-2 font-semibold text-slate-900 dark:text-slate-100">
                            {c.candidate_name}{" "}
                            {c.pareto_optimal ? <span className="text-emerald-600 dark:text-emerald-400">★</span> : ""}
                          </td>
                          <td className="py-2.5 pr-2">
                            <span
                              className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                                c.confirmed_regression_count > 0
                                  ? "bg-rose-100 text-rose-700 dark:bg-rose-500/20 dark:text-rose-300"
                                  : c.verdict === "SAFE_RECOMMENDED"
                                  ? "bg-emerald-100 text-emerald-700 dark:bg-emerald-500/20 dark:text-emerald-300"
                                  : "bg-amber-100 text-amber-800 dark:bg-amber-500/20 dark:text-amber-300"
                              }`}
                            >
                              {c.verdict}
                            </span>
                          </td>
                          <td className="py-2.5 pr-2 text-right text-slate-800 dark:text-slate-200">
                            {c.confirmed_regression_count}
                          </td>
                          <td className="py-2.5 pr-2 text-right text-slate-600 dark:text-slate-300">
                            {(c.regression_rate_ucb95 * 100).toFixed(1)}%
                          </td>
                          <td className="py-2.5 pr-2 text-right text-emerald-700 dark:text-emerald-300">
                            ${c.usd_per_1k_tasks.toFixed(3)}
                          </td>
                          <td className="py-2.5 text-right text-slate-500 dark:text-slate-400">
                            {c.p95_latency_ms.toFixed(0)}ms
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>

              {activeCandidate && (
                <div className="mt-4 grid grid-cols-3 gap-2 rounded-xl border border-slate-200 bg-slate-50 p-3 font-mono text-[11px] dark:border-borderc dark:bg-obsidian/70">
                  <div>
                    <div className="text-slate-500">Coverage</div>
                    <div className="text-sm font-semibold text-indigo-600 dark:text-indigo-300">
                      {activeCandidate.coverage_pct.toFixed(1)}%
                    </div>
                  </div>
                  <div>
                    <div className="text-slate-500">e-Process Max</div>
                    <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                      {activeCandidate.e_process_max.toFixed(2)}
                    </div>
                  </div>
                  <div>
                    <div className="text-slate-500">Audit Spend</div>
                    <div className="text-sm font-semibold text-emerald-700 dark:text-emerald-300">
                      ${activeCandidate.usd_spend.toFixed(4)}
                    </div>
                  </div>
                </div>
              )}
            </div>
          </div>

          {activeCandidate && (
            <div className="space-y-3">
              <h3 className="text-sm font-semibold text-slate-900 dark:text-white">
                Confirmed Counterexamples —{" "}
                <span className="font-mono text-indigo-600 dark:text-indigo-300">{activeCandidate.candidate_name}</span>{" "}
                ({activeCandidate.counterexamples.length})
              </h3>
              {activeCandidate.counterexamples.length === 0 ? (
                <div className="flex items-center gap-3 rounded-2xl border border-emerald-200 bg-emerald-50 p-5 text-sm text-emerald-800 dark:border-emerald-500/30 dark:bg-emerald-950/15 dark:text-emerald-200">
                  <CheckCircle2 className="h-5 w-5 text-emerald-600 dark:text-emerald-400" />
                  Zero BH-FDR confirmed regressions across {activeCandidate.stage1_cases_run} Stage-1 probes (
                  {activeCandidate.coverage_pct.toFixed(1)}% behavioral coverage; 95% Clopper-Pearson UCB ={" "}
                  {(activeCandidate.regression_rate_ucb95 * 100).toFixed(1)}%).
                </div>
              ) : (
                activeCandidate.counterexamples.map((bug) => (
                  <DiffInspector
                    key={bug.case_id}
                    bug={{
                      ...bug,
                      base_model: cert.base_model.name,
                      cand_model: activeCandidate.candidate_name,
                      contract_id: cert.contract.id,
                    }}
                  />
                ))
              )}
            </div>
          )}
        </>
      )}
    </div>
  );
};
