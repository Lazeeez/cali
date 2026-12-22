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
      .filter((c) => c.pareto_optimal)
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
    if (c.pareto_optimal) return "#10b981";
    return "#d97706";
  };

  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-borderc dark:bg-surface dark:shadow-none">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
            Pareto Frontier: Cost vs. 95% Regression UCB
          </h3>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Bottom-left is optimal (lowest $/1k tasks, lowest statistical regression bound). Click a node to inspect.
          </p>
        </div>
        <div className="flex items-center gap-3 text-[11px] text-slate-500 dark:text-slate-400">
          <span className="flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-indigo-500" /> Base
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
                className="stroke-slate-200 dark:stroke-borderc"
                strokeDasharray="3 3"
              />
              <text
                x={PAD.left - 8}
                y={y + 4}
                textAnchor="end"
                className="fill-slate-500 font-mono text-[10px]"
              >
                {(maxRisk * t).toFixed(0)}%
              </text>
              <line
                x1={x}
                y1={PAD.top}
                x2={x}
                y2={PAD.top + plotH}
                className="stroke-slate-200 dark:stroke-borderc"
                strokeDasharray="3 3"
              />
              <text
                x={x}
                y={H - 18}
                textAnchor="middle"
                className="fill-slate-500 font-mono text-[10px]"
              >
                ${(maxCost * t).toFixed(2)}
              </text>
            </g>
          );
        })}

        <text x={PAD.left + plotW / 2} y={H - 2} textAnchor="middle" className="fill-slate-500 text-[11px] dark:fill-slate-400">
          Estimated Cost ($ / 1,000 Agent Tasks)
        </text>
        <text
          x={14}
          y={PAD.top + plotH / 2}
          textAnchor="middle"
          transform={`rotate(-90 14 ${PAD.top + plotH / 2})`}
          className="fill-slate-500 text-[11px] dark:fill-slate-400"
        >
          95% Regression UCB (%)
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
            fill="#6366f1"
            className="stroke-white dark:stroke-indigo-100"
            strokeWidth="2"
          />
          <text
            x={xScale(cert.base_model.usd_per_1k_tasks) - 6}
            y={yScale(0) - 11}
            textAnchor="end"
            className="fill-indigo-700 font-mono text-[11px] font-semibold dark:fill-indigo-300"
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
              onClick={() => onSelectCandidate(c.candidate_name)}
              className="cursor-pointer"
            >
              {isSelected && <circle cx={cx} cy={cy} r={13} fill={color} opacity="0.2" />}
              <circle
                cx={cx}
                cy={cy}
                r={isSelected ? 8.5 : 7}
                fill={color}
                className={isSelected ? "stroke-slate-900 dark:stroke-white" : "stroke-white dark:stroke-surface"}
                strokeWidth="2"
              />
              <text
                x={cx + 10}
                y={cy + 4}
                className="fill-slate-800 font-mono text-[11px] font-medium dark:fill-slate-200"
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
