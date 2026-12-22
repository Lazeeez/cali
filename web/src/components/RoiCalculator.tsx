import React, { useState } from "react";
import { Calculator, TrendingDown } from "lucide-react";

interface ModelOption {
  id: string;
  label: string;
  inPer1M: number;
  outPer1M: number;
  family: string;
}

const BASE_MODELS: ModelOption[] = [
  { id: "claude-fable-5-2", label: "Claude Fable 5.2 ($8 / $40 per 1M)", inPer1M: 8.0, outPer1M: 40.0, family: "claude" },
  { id: "claude-opus-5-5", label: "Claude Opus 5.5 ($4 / $20 per 1M)", inPer1M: 4.0, outPer1M: 20.0, family: "claude" },
  { id: "gemini-4-carbon", label: "Google Gemini 4 Carbon ($4 / $20 per 1M)", inPer1M: 4.0, outPer1M: 20.0, family: "gemini" },
  { id: "gemini-4-neon", label: "Google Gemini 4 Neon ($3 / $15 per 1M)", inPer1M: 3.0, outPer1M: 15.0, family: "gemini" },
  { id: "claude-sonnet-5-5", label: "Claude Sonnet 5.5 ($2 / $10 per 1M)", inPer1M: 2.0, outPer1M: 10.0, family: "claude" },
  { id: "gpt-6.2-sol", label: "OpenAI GPT-6.2-Sol ($2 / $10 per 1M)", inPer1M: 2.0, outPer1M: 10.0, family: "gpt-6" },
  { id: "grok-4.7", label: "xAI Grok 4.7 ($2 / $6 per 1M)", inPer1M: 2.0, outPer1M: 6.0, family: "grok" },
  { id: "qwen4-max", label: "Alibaba Qwen4-Max ($1.45 / $4.35 per 1M)", inPer1M: 1.45, outPer1M: 4.35, family: "qwen" },
  { id: "gpt-4.1", label: "OpenAI GPT-4.1 ($2 / $8 per 1M)", inPer1M: 2.0, outPer1M: 8.0, family: "gpt-4" },
];

const CAND_MODELS: ModelOption[] = [
  { id: "gpt-6-luna", label: "OpenAI GPT-6-Luna ($0.10 / $0.50 per 1M)", inPer1M: 0.1, outPer1M: 0.5, family: "gpt-6" },
  { id: "claude-haiku-5-5", label: "Claude Haiku 5.5 ($0.10 / $0.50 per 1M)", inPer1M: 0.1, outPer1M: 0.5, family: "claude" },
  { id: "deepseek-flash", label: "DeepSeek V4.1 Flash ($0.14 / $0.28 per 1M)", inPer1M: 0.14, outPer1M: 0.28, family: "deepseek" },
  { id: "gemini-3.8-flash", label: "Google Gemini 3.8 Flash ($0.75 / $3.75 per 1M)", inPer1M: 0.75, outPer1M: 3.75, family: "gemini" },
  { id: "mistral-large-4", label: "Mistral Large 4 ($0.70 / $2.10 per 1M)", inPer1M: 0.7, outPer1M: 2.1, family: "mistral" },
  { id: "mistral-5-flash", label: "Mistral 5 Flash ($0.10 / $0.30 per 1M)", inPer1M: 0.1, outPer1M: 0.3, family: "mistral" },
  { id: "llama-4-maverick", label: "Llama 4 Maverick on Groq ($0.20 / $0.60 per 1M)", inPer1M: 0.2, outPer1M: 0.6, family: "llama" },
  { id: "qwen3-32b-awq", label: "Self-Hosted Qwen3-32B 4-bit (~$0.08)", inPer1M: 0.06, outPer1M: 0.12, family: "open" },
];

export const RoiCalculator: React.FC = () => {
  const [monthlyTasksK, setMonthlyTasksK] = useState(500);
  const [baseId, setBaseId] = useState("claude-opus-5-5");
  const [candId, setCandId] = useState("claude-haiku-5-5");

  const base = BASE_MODELS.find((m) => m.id === baseId) || BASE_MODELS[0];
  const cand = CAND_MODELS.find((m) => m.id === candId) || CAND_MODELS[0];

  const tasks = monthlyTasksK * 1000;
  const baseMonthly = (tasks * 1400 * base.inPer1M + tasks * 220 * base.outPer1M) / 1_000_000;
  const candMonthly = (tasks * 1400 * cand.inPer1M + tasks * 220 * cand.outPer1M) / 1_000_000;
  const annualSavings = Math.max(0, (baseMonthly - candMonthly) * 12);
  const pctCut = baseMonthly > 0 ? Math.max(0, ((baseMonthly - candMonthly) / baseMonthly) * 100) : 0;

  const isSameFamily = base.family === cand.family;
  const riskLabel = isSameFamily
    ? "Same provider family · Lower expected drift"
    : "Cross-provider switch · Test tool calls first";

  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm dark:border-borderc dark:bg-surface dark:shadow-none">
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex items-center gap-2 text-base font-bold text-slate-900 dark:text-white">
            <Calculator className="h-4 w-4 text-emerald-600 dark:text-emerald-400" />
            How much can you save by switching models or providers?
          </div>
          <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
            Compare OpenAI GPT-6, Claude 5.5 / Fable, Gemini 4, Grok 4.7, DeepSeek V4.1, Mistral 4, Qwen4, or local 4-bit models.
          </p>
        </div>
        <span
          className={`rounded-full border px-3 py-1 text-xs font-semibold ${
            isSameFamily
              ? "border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/15 dark:text-emerald-300"
              : "border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/15 dark:text-amber-300"
          }`}
        >
          {riskLabel}
        </span>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="space-y-4 lg:col-span-7">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1.5 block text-xs font-semibold text-slate-600 dark:text-slate-400">
                Current Model
              </label>
              <select
                value={baseId}
                onChange={(e) => setBaseId(e.target.value)}
                className="w-full rounded-xl border border-slate-300 bg-slate-50 px-3 py-2.5 text-xs font-medium text-slate-900 focus:border-indigo-500 focus:outline-none dark:border-borderc dark:bg-obsidian dark:text-slate-100"
              >
                {BASE_MODELS.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.label}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="mb-1.5 block text-xs font-semibold text-slate-600 dark:text-slate-400">
                Cheaper Target Model
              </label>
              <select
                value={candId}
                onChange={(e) => setCandId(e.target.value)}
                className="w-full rounded-xl border border-slate-300 bg-slate-50 px-3 py-2.5 text-xs font-medium text-slate-900 focus:border-indigo-500 focus:outline-none dark:border-borderc dark:bg-obsidian dark:text-slate-100"
              >
                {CAND_MODELS.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.label}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div>
            <div className="mb-1.5 flex justify-between text-xs">
              <span className="font-medium text-slate-600 dark:text-slate-400">Monthly AI Agent Tasks</span>
              <span className="font-mono font-bold text-indigo-600 dark:text-indigo-300">
                {monthlyTasksK >= 1000
                  ? `${(monthlyTasksK / 1000).toFixed(1)}M / month`
                  : `${monthlyTasksK}k / month`}
              </span>
            </div>
            <input
              type="range"
              min={50}
              max={10000}
              step={50}
              value={monthlyTasksK}
              onChange={(e) => setMonthlyTasksK(Number(e.target.value))}
              className="w-full accent-indigo-600 dark:accent-indigo-500"
            />
          </div>
        </div>

        <div className="flex flex-col justify-between rounded-xl border border-emerald-200 bg-gradient-to-br from-emerald-50 to-white p-5 dark:border-emerald-500/25 dark:from-emerald-950/30 dark:to-obsidian lg:col-span-5">
          <div>
            <div className="flex items-center gap-1.5 text-xs font-semibold text-emerald-700 dark:text-emerald-300">
              <TrendingDown className="h-4 w-4" />
              Estimated Yearly Savings
            </div>
            <div className="mt-1 font-mono text-3xl font-extrabold text-slate-900 dark:text-white">
              ${annualSavings.toLocaleString(undefined, { maximumFractionDigits: 0 })}
              <span className="text-sm font-normal text-slate-500 dark:text-slate-400"> / year</span>
            </div>
            <div className="mt-1 text-xs font-semibold text-emerald-700 dark:text-emerald-400">
              {pctCut.toFixed(0)}% cheaper (${baseMonthly.toFixed(0)}/mo → ${candMonthly.toFixed(0)}/mo)
            </div>
          </div>
          <div className="mt-4 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs text-slate-600 dark:border-borderc dark:bg-surface/80 dark:text-slate-300">
            Cost to verify safely with Cali: <strong className="text-indigo-600 dark:text-indigo-300">~$0.15</strong>
          </div>
        </div>
      </div>
    </div>
  );
};
