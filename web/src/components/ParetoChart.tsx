import React from "react";
import type { CaliDiffCertificate, CandidateSweepResult } from "../types";

interface ParetoChartProps {
  cert: CaliDiffCertificate;
  selectedCandidate: string | null;
  onSelectCandidate: (name: string) => void;
}

export const ParetoChart: React.FC<ParetoChartProps> = ({
  cert,
  selectedCandidate,
  onSelectCandidate,
}) => {
  const W = 560;
  const H = 260;
  const PAD = { top: 24, right: 32, bottom: 44, left: 56 };
  const plotW = W - PAD.left - PAD.right;
  const plotH = H - PAD.top - PAD.bottom;

  const allCosts = [
    cert.base_model.usd_per_1k_tasks,
    ...cert.candidates.map((c) => c.usd_per_1k_tasks),
  ];
  const maxCost = Math.max(0.25, ...allCosts) * 1.15;

  const allRisks = [0, ...cert.candidates.map((c) => c.regression_rate_ucb95 * 100)];
  const maxRisk = Math.min(100, Math.max(25, ...allRisks) * 1.18);

  const xScale = (usd: number) => PAD.left + (usd / maxCost) * plotW;
  const yScale = (riskPct: number) => PAD.top + plotH - (riskPct / maxRisk) * plotH;

  const paretoPts: Array<{ name: string; cost: number; risk: number }> = [
    { name: cert.base_model.name, cost: cert.base_model.usd_per_1k_tasks, risk: 0 },
    ...cert.candidates
      .filter((c) => c.pareto_optimal && c.verdict !== "INCONCLUSIVE")
      .map((c) => ({
        name: c.candidate_name,
        cost: c.usd_per_1k_tasks,
        risk: c.regression_rate_ucb95 * 100,
      })),
  ].sort((a, b) => a.cost - b.cost);

  const frontierPath = paretoPts
    .map((pt, i) => `${i === 0 ? "M" : "L"} ${xScale(pt.cost).toFixed(1)} ${yScale(pt.risk).toFixed(1)}`)
    .join(" ");

  const verdictColor = (c: CandidateSweepResult): string => {
    if (c.confirmed_regression_count > 0) return "#e11d48";
    if (c.verdict === "INCONCLUSIVE") return "#71717a";
    if (c.pareto_optimal) return "#10b981";
    return "#d97706";
  };

  return (
    <div className="cali-card p-5">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-bold text-zinc-950 dark:text-white">
            Pareto Frontier: Cost vs. Stage-1 95% Regression UCB
          </h3>
          <p className="text-xs text-zinc-500 dark:text-zinc-400">
            Bottom-left is optimal. Click any candidate node to inspect its counterexamples.
          </p>
        </div>
        <div className="flex items-center gap-3 text-[11px] text-zinc-500 dark:text-zinc-400">
          <span className="flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-blue-600" /> Base
          </span>
          <span className="flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-emerald-500" /> Safe Pareto
          </span>
          <span className="flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-rose-600" /> Regressed
          </span>
        </div>
      </div>

      <svg viewBox={`0 0 ${W} ${H}`} className="w-full overflow-visible">
        {[0, 0.25, 0.5, 0.75, 1].map((t) => {
          const y = PAD.top + plotH * (1 - t);
          const x = PAD.left + plotW * t;
          return (
            <g key={t}>
              <line
                x1={PAD.left}
                y1={y}
                x2={W - PAD.right}
                y2={y}
                className="stroke-zinc-200 dark:stroke-zinc-800"
                strokeDasharray="3 3"
              />
              <text x={PAD.left - 8} y={y + 4} textAnchor="end" className="fill-zinc-400 font-mono text-[10px]">
                {(maxRisk * t).toFixed(0)}%
              </text>
              <line
                x1={x}
                y1={PAD.top}
                x2={x}
                y2={PAD.top + plotH}
                className="stroke-zinc-200 dark:stroke-zinc-800"
                strokeDasharray="3 3"
              />
              <text x={x} y={H - 18} textAnchor="middle" className="fill-zinc-400 font-mono text-[10px]">
                ${(maxCost * t).toFixed(2)}
              </text>
            </g>
          );
        })}

        <text
          x={PAD.left + plotW / 2}
          y={H - 2}
          textAnchor="middle"
          className="fill-zinc-500 text-[11px] dark:fill-zinc-400"
        >
          Estimated Cost ($ / 1,000 Agent Tasks)
        </text>
        <text
          x={14}
          y={PAD.top + plotH / 2}
          textAnchor="middle"
          transform={`rotate(-90 14 ${PAD.top + plotH / 2})`}
          className="fill-zinc-500 text-[11px] dark:fill-zinc-400"
        >
          Stage-1 95% Regression UCB (%)
        </text>

        {paretoPts.length >= 2 && (
          <path
            d={frontierPath}
            fill="none"
            stroke="#10b981"
            strokeWidth="2"
            strokeDasharray="5 4"
            opacity="0.75"
          />
        )}

        <g>
          <circle
            cx={xScale(cert.base_model.usd_per_1k_tasks)}
            cy={yScale(0)}
            r={7}
            fill="#2563eb"
            className="stroke-white dark:stroke-zinc-900"
            strokeWidth="2"
          />
          <text
            x={xScale(cert.base_model.usd_per_1k_tasks) - 6}
            y={yScale(0) - 11}
            textAnchor="end"
            className="fill-blue-700 font-mono text-[11px] font-semibold dark:fill-blue-400"
          >
            {cert.base_model.name} (Base)
          </text>
        </g>

        {cert.candidates.map((c) => {
          const cx = xScale(c.usd_per_1k_tasks);
          const cy = yScale(c.regression_rate_ucb95 * 100);
          const isSelected = selectedCandidate === c.candidate_name;
          const color = verdictColor(c);
          return (
            <g
              key={c.candidate_name}
              role="button"
              tabIndex={0}
              aria-label={`Select candidate ${c.candidate_name}: ${c.verdict}, $${c.usd_per_1k_tasks.toFixed(3)} per 1k tasks, Stage-1 95% UCB ${(c.regression_rate_ucb95 * 100).toFixed(1)}%`}
              onClick={() => onSelectCandidate(c.candidate_name)}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  onSelectCandidate(c.candidate_name);
                }
              }}
              className="cursor-pointer focus:outline-none"
            >
              {isSelected && <circle cx={cx} cy={cy} r={14} fill={color} opacity="0.18" />}
              <circle
                cx={cx}
                cy={cy}
                r={isSelected ? 8.5 : 7}
                fill={color}
                className={isSelected ? "stroke-zinc-950 dark:stroke-white" : "stroke-white dark:stroke-surface"}
                strokeWidth="2"
              />
              <text
                x={cx + 10}
                y={cy + 4}
                className="fill-zinc-800 font-mono text-[11px] font-medium dark:fill-zinc-200"
              >
                {c.candidate_name}
                {c.pareto_optimal ? " ★" : ""}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
};
