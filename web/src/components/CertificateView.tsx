import React, { useEffect, useRef, useState } from "react";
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
import { sampleCertificateSource } from "../data/useObservatoryData";
import type { LosslessNode } from "../utils/losslessJson";
import { readCertificate } from "../utils/readCertificate";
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
  initialSampleIndex?: number;
}

export const CertificateView: React.FC<CertificateViewProps> = ({
  sampleCertificates,
  initialSampleIndex = 0,
}) => {
  const safeInitial =
    initialSampleIndex >= 0 && initialSampleIndex < sampleCertificates.length
      ? initialSampleIndex
      : 0;
  const [cert, setCert] = useState<CaliDiffCertificate | null>(
    sampleCertificates[safeInitial] || null
  );
  // Original text (or lossless parse) of the shown certificate: the hash covers exact number formatting.
  const [source, setSource] = useState<string | LosslessNode>(() =>
    sampleCertificateSource(safeInitial)
  );
  const [selectedCand, setSelectedCand] = useState<string | null>(
    sampleCertificates[safeInitial]?.candidates[0]?.candidate_name || null
  );
  const [verification, setVerification] = useState<VerificationOutcome | null>(null);
  const [trustedPubPem, setTrustedPubPem] = useState<string>("");
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [isDragging, setIsDragging] = useState(false);
  const selection = useRef(0);

  useEffect(() => {
    let active = true;
    setVerification(null);
    verifyCertificateSha256(source, trustedPubPem)
      .then((res) => {
        if (active) setVerification(res);
      })
      .catch((err) => {
        if (active) {
          setVerification({
            status: "error",
            signed: false,
            message: `Could not verify SHA-256: ${err instanceof Error ? err.message : String(err)}`,
          });
        }
      });
    return () => {
      active = false;
    };
  }, [source, trustedPubPem]);

  const loadFile = async (file: File) => {
    const request = ++selection.current;
    setUploadError(null);
    try {
      const text = await file.text();
      // A newer upload or sample selection wins even if this read finishes last.
      if (selection.current !== request) return;
      const { cert: parsed, source: original } = readCertificate(text);
      setCert(parsed);
      setSource(original);
      setSelectedCand(parsed.candidates[0]?.candidate_name || null);
    } catch (e) {
      if (selection.current === request) {
        const reason = e instanceof Error ? e.message : String(e);
        setUploadError(`Invalid file: ${reason} The selection is unchanged.`);
      }
    }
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
              ? "border-blue-500 bg-blue-50/70 dark:border-blue-400 dark:bg-blue-500/10"
              : "border-zinc-300 bg-white hover:border-zinc-400 dark:border-zinc-800 dark:bg-surface dark:hover:border-zinc-700"
          }`}
        >
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-zinc-100 text-zinc-700 dark:bg-zinc-800 dark:text-zinc-200">
            <Upload className="h-5 w-5" />
          </div>
          <div className="mt-3 text-sm font-bold text-zinc-950 dark:text-white">
            Drop a <span className="font-mono text-blue-600 dark:text-blue-400">.calidiff.json</span> Migration Certificate
          </div>
          <p className="mt-1 text-xs text-zinc-500 dark:text-zinc-400">
            The SHA-256 is checked in your browser. The file never leaves your device.
          </p>
          <label className="cali-btn-secondary mt-4 cursor-pointer px-4 py-1.5 text-xs">
            Choose Local File
            <input
              type="file"
              accept=".json,.calidiff.json"
              className="hidden"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) loadFile(f);
                e.target.value = "";
              }}
            />
          </label>
          {uploadError && (
            <div role="alert" className="mt-2.5 inline-flex items-center gap-1.5 text-xs text-rose-600 dark:text-rose-400">
              <AlertCircle className="h-3.5 w-3.5" /> {uploadError}
            </div>
          )}
        </div>

        <div className="cali-card space-y-2.5 p-5">
          <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-zinc-500 dark:text-zinc-400">
            <FileJson className="h-3.5 w-3.5" /> Sample Certificates
          </div>
          {sampleCertificates.map((sc, index) => {
            const active = cert?.certificate_sha256 === sc.certificate_sha256;
            return (
              <button
                key={sc.certificate_sha256}
                onClick={() => {
                  selection.current++;
                  setCert(sc);
                  setSource(sampleCertificateSource(index));
                  setSelectedCand(sc.candidates[0]?.candidate_name || null);
                  setUploadError(null);
                }}
                className={`w-full rounded-xl border p-3 text-left transition ${
                  active
                    ? "border-zinc-950 bg-zinc-950 text-white dark:border-white dark:bg-white dark:text-zinc-950"
                    : "border-zinc-200 bg-zinc-50 hover:border-zinc-300 dark:border-zinc-800 dark:bg-obsidian dark:hover:border-zinc-700"
                }`}
              >
                <div className="font-mono text-xs font-bold">{sc.contract.id}</div>
                <div
                  className={`mt-0.5 text-[11px] ${
                    active ? "text-zinc-300 dark:text-zinc-600" : "text-zinc-500 dark:text-zinc-400"
                  }`}
                >
                  Base: {sc.base_model.name} · {sc.candidates.length} candidates
                </div>
              </button>
            );
          })}
        </div>
      </div>

      {cert && (
        <>
          <div className="cali-card flex flex-wrap items-center justify-between gap-4 p-5">
            <div className="flex items-start gap-3">
              {!verification ? (
                <AlertCircle className="mt-0.5 h-5 w-5 text-zinc-400 dark:text-zinc-500" />
              ) : verification.status === "intact" ? (
                <ShieldCheck className="mt-0.5 h-5 w-5 text-emerald-600 dark:text-emerald-400" />
              ) : (
                <ShieldX className="mt-0.5 h-5 w-5 text-rose-600 dark:text-rose-400" />
              )}
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-display text-base font-bold text-zinc-950 dark:text-white">
                    {cert.contract.name}
                  </span>
                  <span
                    className={`rounded-full px-2.5 py-0.5 font-mono text-[10px] font-bold uppercase ${
                      !verification
                        ? "bg-zinc-100 text-zinc-600 dark:bg-zinc-800 dark:text-zinc-300"
                        : verification.status === "intact"
                        ? "bg-emerald-100 text-emerald-700 dark:bg-emerald-500/20 dark:text-emerald-300"
                        : "bg-rose-100 text-rose-700 dark:bg-rose-500/20 dark:text-rose-300"
                    }`}
                  >
                    {!verification
                      ? "Checking..."
                      : verification.status === "intact" && verification.signatureStatus === "verified"
                      ? "SHA-256 + Ed25519 verified"
                      : verification.status === "intact"
                      ? "Hash matches"
                      : verification.status === "mismatch" && verification.signatureStatus === "invalid"
                      ? "Invalid Ed25519 signature"
                      : verification.status === "mismatch"
                      ? "Hash mismatch"
                      : verification.status === "error"
                      ? "Verification error"
                      : "No hash"}
                  </span>
                </div>
                <div className="mt-0.5 break-all font-mono text-[11px] text-zinc-500 dark:text-zinc-400">
                  sha256={(cert.certificate_sha256 ?? "").slice(0, 24)}… · {cert.decoding_mode} · {cert.contract.tool_count} tools
                </div>
                {verification && (
                  <div className="mt-1 text-[11px] text-zinc-500 dark:text-zinc-400">{verification.message}</div>
                )}
                {verification?.signed && (
                  <details className="mt-2">
                    <summary className="cursor-pointer font-mono text-[11px] text-blue-600 dark:text-blue-400">
                      Pin trusted Ed25519 public key (PEM)
                    </summary>
                    <textarea
                      value={trustedPubPem}
                      onChange={(e) => setTrustedPubPem(e.target.value)}
                      rows={3}
                      placeholder="-----BEGIN PUBLIC KEY-----&#10;...&#10;-----END PUBLIC KEY-----"
                      className="mt-1.5 w-full max-w-md rounded-lg border border-zinc-300 bg-zinc-50 p-2 font-mono text-[11px] text-zinc-900 dark:border-zinc-700 dark:bg-obsidian dark:text-zinc-100"
                    />
                  </details>
                )}
              </div>
            </div>

            <div className="flex flex-wrap gap-2">
              <button
                onClick={() => downloadTextFile(`test_${cert.contract.id}_regressions.py`, exportCertToPytest(cert))}
                className="cali-btn-secondary px-3 py-1.5 text-xs"
              >
                <Download className="h-3.5 w-3.5 text-blue-600 dark:text-blue-400" /> Pytest
              </button>
              <button
                onClick={() => downloadTextFile(`promptfoo_${cert.contract.id}.yaml`, exportCertToPromptfoo(cert))}
                className="cali-btn-secondary px-3 py-1.5 text-xs"
              >
                <Download className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400" /> Promptfoo
              </button>
              <button
                onClick={() => downloadTextFile(`${cert.contract.id}_counterexamples.jsonl`, exportCertToJsonl(cert))}
                className="cali-btn-secondary px-3 py-1.5 text-xs"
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

            <div className="cali-card p-5">
              <h3 className="mb-3 text-sm font-bold text-zinc-950 dark:text-white">
                Candidate Certification Matrix
              </h3>
              <div className="overflow-x-auto">
                <table className="w-full text-left font-mono text-xs">
                  <thead className="border-b border-zinc-200 text-[11px] text-zinc-500 dark:border-zinc-800 dark:text-zinc-400">
                    <tr>
                      <th className="pb-2.5 pr-2">Candidate</th>
                      <th className="pb-2.5 pr-2">Verdict</th>
                      <th className="pb-2.5 pr-2 text-right">Bugs</th>
                      <th className="pb-2.5 pr-2 text-right">Stage-1 95% UCB</th>
                      <th className="pb-2.5 pr-2 text-right">$/1k</th>
                      <th className="pb-2.5 text-right">p95</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-zinc-100 dark:divide-zinc-800/70">
                    {cert.candidates.map((c) => {
                      const active = activeCandidate?.candidate_name === c.candidate_name;
                      return (
                        <tr
                          key={c.candidate_name}
                          onClick={() => setSelectedCand(c.candidate_name)}
                          className={`cursor-pointer transition ${
                            active
                              ? "bg-zinc-100/90 dark:bg-zinc-800/80"
                              : "hover:bg-zinc-50 dark:hover:bg-zinc-900/60"
                          }`}
                        >
                          <td className="py-2.5 pr-2 font-semibold text-zinc-950 dark:text-zinc-100">
                            {c.candidate_name}{" "}
                            {c.pareto_optimal ? <span className="text-emerald-600 dark:text-emerald-400">★</span> : ""}
                          </td>
                          <td className="py-2.5 pr-2">
                            <span
                              className={`rounded-md px-1.5 py-0.5 text-[10px] font-bold ${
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
                          <td className="py-2.5 pr-2 text-right text-zinc-800 dark:text-zinc-200">
                            {c.confirmed_regression_count}
                          </td>
                          <td className="py-2.5 pr-2 text-right text-zinc-600 dark:text-zinc-300">
                            {(c.regression_rate_ucb95 * 100).toFixed(1)}%
                          </td>
                          <td className="py-2.5 pr-2 text-right font-semibold text-emerald-700 dark:text-emerald-300">
                            ${c.usd_per_1k_tasks.toFixed(3)}
                          </td>
                          <td className="py-2.5 text-right text-zinc-500 dark:text-zinc-400">
                            {c.p95_latency_ms.toFixed(0)}ms
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>

              {activeCandidate && (
                <div className="mt-4 grid grid-cols-2 gap-2 rounded-xl border border-zinc-200/80 bg-zinc-50 p-3 font-mono text-[11px] sm:grid-cols-4 dark:border-zinc-800 dark:bg-obsidian">
                  <div>
                    <div className="text-zinc-500">{activeCandidate.contract_coverage_pct == null ? "Reported coverage" : "Contract coverage"}</div>
                    <div className="text-sm font-bold text-blue-600 dark:text-blue-400">
                      {(activeCandidate.contract_coverage_pct ?? activeCandidate.coverage_pct).toFixed(1)}%
                      {activeCandidate.contract_coverage_pct != null && (
                        <> ({activeCandidate.covered_cells}/{activeCandidate.total_cells})</>
                      )}
                    </div>
                    {activeCandidate.contract_coverage_pct != null && (
                      <div>Active {activeCandidate.coverage_pct.toFixed(1)}% ({activeCandidate.covered_cells}/{activeCandidate.active_cells})</div>
                    )}
                    {!!activeCandidate.pruned_surfaces?.length && (
                      <div className="break-words">Pruned {activeCandidate.pruned_surfaces.join(", ")}</div>
                    )}
                  </div>
                  <div>
                    <div className="text-zinc-500">Confirmed 95% UCB</div>
                    <div className="text-sm font-bold text-zinc-950 dark:text-zinc-100">
                      {activeCandidate.confirmed_regression_ucb95 != null
                        ? `${(activeCandidate.confirmed_regression_ucb95 * 100).toFixed(1)}%`
                        : "—"}
                    </div>
                  </div>
                  <div>
                    <div className="text-zinc-500">e-Process Max</div>
                    <div className="text-sm font-bold text-zinc-950 dark:text-zinc-100">
                      {activeCandidate.e_process_max.toFixed(2)}
                    </div>
                  </div>
                  <div>
                    <div className="text-zinc-500">Audit Spend</div>
                    <div className="text-sm font-bold text-emerald-600 dark:text-emerald-400">
                      ${activeCandidate.usd_spend.toFixed(4)}
                    </div>
                  </div>
                </div>
              )}
            </div>
          </div>

          {activeCandidate && (
            <div className="space-y-3">
              <h3 className="text-sm font-bold text-zinc-950 dark:text-white">
                Confirmed Counterexamples —{" "}
                <span className="font-mono text-blue-600 dark:text-blue-400">{activeCandidate.candidate_name}</span> (
                {activeCandidate.counterexamples.length})
              </h3>
              {activeCandidate.counterexamples.length === 0 && activeCandidate.verdict === "INCONCLUSIVE" ? (
                <div className="flex items-center gap-3 rounded-2xl border border-amber-200 bg-amber-50/70 p-5 text-sm text-amber-900 dark:border-amber-500/30 dark:bg-amber-950/15 dark:text-amber-200">
                  <AlertCircle className="h-5 w-5 shrink-0" />
                  Not enough evidence to call this safe: {(activeCandidate.verdict_reasons ?? []).join("; ")}.
                </div>
              ) : activeCandidate.counterexamples.length === 0 ? (
                <div className="flex items-center gap-3 rounded-2xl border border-emerald-200 bg-emerald-50/70 p-5 text-sm text-emerald-900 dark:border-emerald-500/30 dark:bg-emerald-950/15 dark:text-emerald-200">
                  <CheckCircle2 className="h-5 w-5 text-emerald-600 dark:text-emerald-400" />
                  No regressions confirmed across {activeCandidate.stage1_cases_run} Stage-1 probes (
                  {(activeCandidate.contract_coverage_pct ?? activeCandidate.coverage_pct).toFixed(1)}% {activeCandidate.contract_coverage_pct == null ? "reported" : "contract"} coverage, Stage-1 95% Clopper-Pearson UCB ={" "}
                  {(activeCandidate.regression_rate_ucb95 * 100).toFixed(1)}%
                  {activeCandidate.confirmed_regression_ucb95 != null
                    ? `, Confirmed 95% UCB = ${(activeCandidate.confirmed_regression_ucb95 * 100).toFixed(1)}%`
                    : ""}
                  ).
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
