import React, { useState } from "react";
import { ArrowRight, Calculator, Sparkles, TrendingDown } from "lucide-react";

interface ModelOption {
  id: string;
  label: string;
  shortName: string;
  inPer1M: number;
  outPer1M: number;
  family: string;
}

const BASE_MODELS: ModelOption[] = [
  { id: "claude-fable-5-2", shortName: "Claude Fable 5.2", label: "Claude Fable 5.2 ($8 / $40)", inPer1M: 8.0, outPer1M: 40.0, family: "claude" },
  { id: "claude-opus-5-5", shortName: "Claude Opus 5.5", label: "Claude Opus 5.5 ($4 / $20)", inPer1M: 4.0, outPer1M: 20.0, family: "claude" },
  { id: "gemini-4-carbon", shortName: "Gemini 4 Carbon", label: "Gemini 4 Carbon ($4 / $20)", inPer1M: 4.0, outPer1M: 20.0, family: "gemini" },
  { id: "gemini-4-neon", shortName: "Gemini 4 Neon", label: "Gemini 4 Neon ($3 / $15)", inPer1M: 3.0, outPer1M: 15.0, family: "gemini" },
  { id: "claude-sonnet-5-5", shortName: "Claude Sonnet 5.5", label: "Claude Sonnet 5.5 ($2 / $10)", inPer1M: 2.0, outPer1M: 10.0, family: "claude" },
  { id: "gpt-6.2-sol", shortName: "GPT-6.2-Sol", label: "OpenAI GPT-6.2-Sol ($2 / $10)", inPer1M: 2.0, outPer1M: 10.0, family: "gpt-6" },
  { id: "grok-4.7", shortName: "Grok 4.7", label: "xAI Grok 4.7 ($2 / $6)", inPer1M: 2.0, outPer1M: 6.0, family: "grok" },
  { id: "qwen4-max", shortName: "Qwen4-Max", label: "Alibaba Qwen4-Max ($1.45 / $4.35)", inPer1M: 1.45, outPer1M: 4.35, family: "qwen" },
  { id: "gpt-4.1", shortName: "GPT-4.1", label: "OpenAI GPT-4.1 ($2 / $8)", inPer1M: 2.0, outPer1M: 8.0, family: "gpt-4" },
];

const CAND_MODELS: ModelOption[] = [
  { id: "gpt-6-luna", shortName: "GPT-6-Luna", label: "OpenAI GPT-6-Luna ($0.10 / $0.50)", inPer1M: 0.1, outPer1M: 0.5, family: "gpt-6" },
  { id: "claude-haiku-5-5", shortName: "Claude Haiku 5.5", label: "Claude Haiku 5.5 ($0.10 / $0.50)", inPer1M: 0.1, outPer1M: 0.5, family: "claude" },
  { id: "deepseek-flash", shortName: "DeepSeek V4.1 Flash", label: "DeepSeek V4.1 Flash ($0.14 / $0.28)", inPer1M: 0.14, outPer1M: 0.28, family: "deepseek" },
  { id: "gemini-3.8-flash", shortName: "Gemini 3.8 Flash", label: "Gemini 3.8 Flash ($0.75 / $3.75)", inPer1M: 0.75, outPer1M: 3.75, family: "gemini" },
  { id: "mistral-large-4", shortName: "Mistral Large 4", label: "Mistral Large 4 ($0.70 / $2.10)", inPer1M: 0.7, outPer1M: 2.1, family: "mistral" },
  { id: "mistral-5-flash", shortName: "Mistral 5 Flash", label: "Mistral 5 Flash ($0.10 / $0.30)", inPer1M: 0.1, outPer1M: 0.3, family: "mistral" },
  { id: "llama-4-maverick", shortName: "Llama 4 Maverick", label: "Llama 4 Maverick on Groq ($0.20 / $0.60)", inPer1M: 0.2, outPer1M: 0.6, family: "llama" },
  { id: "qwen3-32b-awq", shortName: "Qwen3-32B AWQ", label: "Self-Hosted Qwen3-32B 4-bit (~$0.08)", inPer1M: 0.06, outPer1M: 0.12, family: "open" },
];

interface RoiCalculatorProps {
  onLaunchStudio?: () => void;
}

export const RoiCalculator: React.FC<RoiCalculatorProps> = ({ onLaunchStudio }) => {
  const [monthlyTasksK, setMonthlyTasksK] = useState(500);
  const [baseId, setBaseId] = useState("claude-opus-5-5");
  const [candId, setCandId] = useState("claude-haiku-5-5");

  const base = BASE_MODELS.find((m) => m.id === baseId) || BASE_MODELS[0];
  const cand = CAND_MODELS.find((m) => m.id === candId) || CAND_MODELS[0];

  const tasks = monthlyTasksK * 1000;
  const baseMonthly = (tasks * 1400 * base.inPer1M + tasks * 220 * base.outPer1M) / 1_000_000;
  const candMonthly = (tasks * 1400 * cand.inPer1M + tasks * 220 * cand.outPer1M) / 1_000_000;
  const monthlySavings = Math.max(0, baseMonthly - candMonthly);
  const annualSavings = monthlySavings * 12;
  const pctCut = baseMonthly > 0 ? Math.max(0, ((baseMonthly - candMonthly) / baseMonthly) * 100) : 0;

  const isSameFamily = base.family === cand.family;

  return (
    <section className="cali-card overflow-hidden p-6 sm:p-8">
      <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-1">
          <div className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-blue-600 dark:text-blue-400">
            <Calculator className="h-3.5 w-3.5" /> Migration Savings Estimator
          </div>
          <h2 className="text-xl font-bold tracking-tight text-zinc-950 dark:text-white sm:text-2xl">
            Calculate your model switch ROI
          </h2>
          <p className="text-xs text-zinc-500 dark:text-zinc-400">
            Compare OpenAI GPT-6, Claude 5.5, Gemini 4, Grok 4.7, DeepSeek V4.1, Mistral 4, Qwen4, or local 4-bit models.
          </p>
        </div>

        <span
          className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-semibold ${
            isSameFamily
              ? "border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/15 dark:text-emerald-300"
              : "border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/15 dark:text-amber-300"
          }`}
        >
          <span className={`h-1.5 w-1.5 rounded-full ${isSameFamily ? "bg-emerald-500" : "bg-amber-500"}`} />
          {isSameFamily ? "Same family · Lower drift risk" : "Cross-provider · High value to audit"}
        </span>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="space-y-5 lg:col-span-7">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label className="mb-1.5 block text-xs font-semibold text-zinc-700 dark:text-zinc-300">
                Current Production Model
              </label>
              <select value={baseId} onChange={(e) => setBaseId(e.target.value)} className="cali-input py-2.5 font-medium">
                {BASE_MODELS.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.label}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="mb-1.5 block text-xs font-semibold text-zinc-700 dark:text-zinc-300">
                Target Cheaper Model
              </label>
              <select value={candId} onChange={(e) => setCandId(e.target.value)} className="cali-input py-2.5 font-medium">
                {CAND_MODELS.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.label}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="rounded-xl border border-zinc-200/80 bg-zinc-50/80 p-4 dark:border-zinc-800 dark:bg-zinc-900/50">
            <div className="mb-2.5 flex items-baseline justify-between">
              <span className="text-xs font-semibold text-zinc-700 dark:text-zinc-300">
                Monthly AI Agent Invocations
              </span>
              <span className="font-mono text-sm font-bold text-zinc-950 dark:text-white">
                {monthlyTasksK >= 1000
                  ? `${(monthlyTasksK / 1000).toFixed(1)}M / mo`
                  : `${monthlyTasksK.toLocaleString()}k / mo`}
              </span>
            </div>
            <input
              type="range"
              min={50}
              max={10000}
              step={50}
              value={monthlyTasksK}
              onChange={(e) => setMonthlyTasksK(Number(e.target.value))}
              className="cali-slider w-full"
            />
            <div className="mt-2 flex justify-between font-mono text-[10px] text-zinc-400">
              <span>50k</span>
              <span>2.5M</span>
              <span>5M</span>
              <span>10M</span>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3 text-xs">
            <div className="rounded-xl border border-zinc-200/80 bg-white p-3.5 dark:border-zinc-800 dark:bg-obsidian">
              <div className="text-[11px] text-zinc-500 dark:text-zinc-400">Current ({base.shortName})</div>
              <div className="mt-1 font-mono text-lg font-bold text-zinc-950 dark:text-white">
                ${baseMonthly.toLocaleString(undefined, { maximumFractionDigits: 0 })}
                <span className="text-xs font-normal text-zinc-400">/mo</span>
              </div>
            </div>
            <div className="rounded-xl border border-zinc-200/80 bg-white p-3.5 dark:border-zinc-800 dark:bg-obsidian">
              <div className="text-[11px] text-zinc-500 dark:text-zinc-400">Target ({cand.shortName})</div>
              <div className="mt-1 font-mono text-lg font-bold text-emerald-600 dark:text-emerald-400">
                ${candMonthly.toLocaleString(undefined, { maximumFractionDigits: 0 })}
                <span className="text-xs font-normal text-zinc-400">/mo</span>
              </div>
            </div>
          </div>
        </div>

        <div className="flex flex-col justify-between rounded-2xl border border-zinc-900 bg-zinc-950 p-6 text-white dark:border-zinc-700/80 dark:bg-gradient-to-br dark:from-zinc-900 dark:to-obsidian lg:col-span-5">
          <div>
            <div className="flex items-center justify-between">
              <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-emerald-400">
                <TrendingDown className="h-4 w-4" /> Projected Annual Savings
              </span>
              <span className="rounded-full bg-emerald-500/15 px-2.5 py-0.5 font-mono text-[11px] font-bold text-emerald-300">
                -{pctCut.toFixed(0)}%
              </span>
            </div>

            <div className="mt-3 font-mono text-4xl font-extrabold tracking-tight text-white">
              ${annualSavings.toLocaleString(undefined, { maximumFractionDigits: 0 })}
              <span className="text-sm font-medium text-zinc-400"> / yr</span>
            </div>
            <p className="mt-1.5 text-xs text-zinc-400">
              Saves <strong className="text-zinc-200">${monthlySavings.toLocaleString(undefined, { maximumFractionDigits: 0 })}/month</strong>{" "}
              at ~1.4k input + 220 output tokens per task.
            </p>
          </div>

          <div className="mt-6 space-y-3 border-t border-white/10 pt-4">
            <div className="flex items-center justify-between text-xs">
              <span className="inline-flex items-center gap-1.5 text-zinc-400">
                <Sparkles className="h-3.5 w-3.5 text-blue-400" /> Cali full safety audit cost
              </span>
              <span className="font-mono font-bold text-white">~$0.15</span>
            </div>
            {onLaunchStudio && (
              <button
                onClick={onLaunchStudio}
                className="flex w-full items-center justify-center gap-2 rounded-xl bg-white px-4 py-2.5 text-xs font-semibold text-zinc-950 transition hover:bg-zinc-200"
              >
                Test this migration in Studio <ArrowRight className="h-3.5 w-3.5" />
              </button>
            )}
          </div>
        </div>
      </div>
    </section>
  );
};
