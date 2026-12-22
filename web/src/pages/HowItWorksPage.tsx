import React, { useState } from "react";
import {
  Check,
  Copy,
  Cpu,
  FileCode2,
  GitBranch,
  Layers,
  Scissors,
  ShieldCheck,
  Terminal,
} from "lucide-react";

const BREAKAGE_MODES = [
  {
    title: "Skipping a Required Action",
    code: "TOOL_OMISSION_FLIP",
    desc: "Instead of calling the API tool, the new model just writes a polite text reply ('Sure, I can help with that!').",
    example: "Old model calls create_refund(). New model replies with plain text and never refunds the user.",
  },
  {
    title: "Calling the Wrong Tool (Action Paralysis)",
    code: "TOOL_SELECTION_DRIFT",
    desc: "The new model gets overly cautious and calls a read-only lookup instead of taking the required action—or calls a forbidden tool.",
    example: "Old model calls escalate_emergency_triage(). New model just calls get_patient_profile() (10/10 runs).",
  },
  {
    title: "Wrong Values Inside Valid JSON",
    code: "SEMANTIC_ARG_CORRUPTION",
    desc: "JSON syntax is 100% valid, so strict schema mode passes—but the model used a wrong ID, wrong dollar cap, or stale record.",
    example: "Issuing an uncapped $350 goodwill credit when company policy caps self-serve credits at $150.",
  },
  {
    title: "Running Out of Thinking Budget",
    code: "THINKING_BUDGET_TRUNCATION",
    desc: "Reasoning models burn the entire output token limit on hidden internal thoughts and return an empty response.",
    example: "Happens whenever latency-capped agents use tight max_tokens (128–256).",
  },
  {
    title: "Breaking Under Long Cached Chats",
    code: "CACHE_AMPLIFIED_DRIFT",
    desc: "Both models pass in a short test, but the new model drifts when a long shared conversation prefix is cached.",
    example: "Caught live on our Postgres SRE workflow: passed cold, broke 7/8 times with a warm cached prefix.",
  },
  {
    title: "Old 'Think Step-by-Step' Prompt Hazards",
    code: "LEGACY_PROMPT_REFUSAL",
    desc: "Older prompt templates asking models to 'show your chain of thought' trigger refusals or tool paralysis on newer reasoning models.",
    example: "Cali checks for these statically in 0 seconds before spending a single API token.",
  },
  {
    title: "Hidden Token & Bill Explosions",
    code: "COST_LATENCY_SLA_BREACH",
    desc: "The answer is correct, but the new model burns 4×–7× more hidden reasoning tokens—quietly wrecking latency and cost.",
    example: "Caught a 7.4× token spike (64 → 474 tokens) on our coding agent workflow.",
  },
];

const PIPELINE_STEPS = [
  {
    num: "1",
    title: "Connect your agent",
    icon: FileCode2,
    summary:
      "Wrap your existing OpenAI client with 1 line of Python (`cali.wrap(client)`), or import an MCP tool list or OpenAPI spec. Cali records your real tools and rules.",
  },
  {
    num: "2",
    title: "Run smart stress tests",
    icon: Layers,
    summary:
      "Instead of repeating happy-path prompts, Cali tests confusing tool pairs, weird API return values, long cached chats, tight token limits, and legacy prompts—with zero extra LLM cost.",
  },
  {
    num: "3",
    title: "Filter out random AI noise",
    icon: ShieldCheck,
    summary:
      "Whenever the new model fails a test that the old model passed, Cali re-runs both models side by side up to 10 times. Random one-off hiccups are discarded automatically (zero false alarms).",
  },
  {
    num: "4",
    title: "Shrink bugs & export CI tests",
    icon: Scissors,
    summary:
      "Cali trims bloated multi-turn chats down to the minimal failing prompt, signs a tamper-evident safety report, and exports ready-to-run Pytest, Promptfoo, HTML, or GitHub Action checks.",
  },
];

const SNIPPETS = [
  {
    id: "wrap",
    title: "Step 1 — Record your agent in 1 line",
    icon: Terminal,
    code: `pip install cali

import openai, cali
client = cali.wrap(openai.OpenAI(), out="cali.yaml")
# Use your OpenAI client normally — Cali saves your tools & examples automatically.`,
  },
  {
    id: "sweep",
    title: "Step 2 — Compare old vs. new model (Cloud or Local vLLM/Ollama)",
    icon: Cpu,
    code: `# List every live model available on your key (OpenAI, Claude, Gemini, xAI, Mistral, DeepSeek, Qwen, OpenRouter, Ollama)
cali models --provider openai
cali models --provider anthropic

# Cross-provider migration in ONE command (compare latest 2026 models side by side)
cali sweep --contract cali.yaml --mode live \\
  --base openai:gpt-6.2-sol \\
  --cands anthropic:claude-sonnet-5-5,gemini:gemini-3.8-flash,xai:grok-4.7,deepseek:deepseek-flash \\
  --max-usd 0.40 --out report.calidiff.json

# Or compare two local vLLM/Ollama models ($0 API cost: full BF16 vs 4-bit quantized)
cali sweep --contract cali.yaml --mode live \\
  --base-url http://127.0.0.1:8001/v1 --cand-url http://127.0.0.1:8002/v1 \\
  --base vllm:Qwen/Qwen3-32B --cands vllm:Qwen/Qwen3-32B-AWQ --out quant.calidiff.json

# View bugs in terminal or export a shareable HTML report + Pytest suite
cali diff report.calidiff.json
cali export report.calidiff.json --format html --out report.html`,
  },
  {
    id: "gha",
    title: "Step 3 — Automatically block bad upgrades in GitHub Pull Requests",
    icon: GitBranch,
    code: `name: AI Model Safety Check
on: [pull_request]
jobs:
  cali-gate:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: Lazeeez/cali@v1
        with:
          contract: cali.yaml
          base-model: gpt-6.2-sol
          candidates: gpt-6.1-terra,gpt-6-luna
          max-usd: "0.40"
          fail-on-regression: "true"
        env:
          OPENAI_API_KEY: \${{ secrets.OPENAI_API_KEY }}`,
  },
];

export const HowItWorksPage: React.FC = () => {
  const [activeIdx, setActiveIdx] = useState(0);
  const [copiedId, setCopiedId] = useState<string | null>(null);

  const copy = (id: string, text: string) => {
    navigator.clipboard.writeText(text);
    setCopiedId(id);
    setTimeout(() => setCopiedId(null), 1800);
  };

  const active = BREAKAGE_MODES[activeIdx];

  return (
    <div className="space-y-16 pb-12">
      <section className="mx-auto max-w-2xl text-center">
        <h1 className="text-3xl font-extrabold tracking-tight text-slate-900 dark:text-white sm:text-4xl">
          How Cali Works
        </h1>
        <p className="mt-3 text-base text-slate-600 dark:text-slate-300">
          Simple to run, impossible to fool. Here is how Cali catches real migration bugs without flooding you
          with false alarms.
        </p>
      </section>

      {/* 4 Clear Steps */}
      <section className="grid grid-cols-1 gap-5 md:grid-cols-2">
        {PIPELINE_STEPS.map((s) => {
          const Icon = s.icon;
          return (
            <div
              key={s.num}
              className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm dark:border-borderc dark:bg-surface dark:shadow-none"
            >
              <div className="flex items-center justify-between">
                <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-600 font-mono text-xs font-bold text-white">
                  {s.num}
                </span>
                <Icon className="h-5 w-5 text-indigo-600 dark:text-indigo-400" />
              </div>
              <h2 className="mt-4 text-base font-bold text-slate-900 dark:text-white">{s.title}</h2>
              <p className="mt-2 text-sm leading-relaxed text-slate-600 dark:text-slate-300">{s.summary}</p>
            </div>
          );
        })}
      </section>

      {/* 7 Real Ways Models Break */}
      <section className="space-y-5">
        <div>
          <h2 className="text-2xl font-bold text-slate-900 dark:text-white">
            7 Real Ways AI Agents Break When You Switch Models
          </h2>
          <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
            Click any failure type to see what goes wrong even when JSON formatting is 100% valid.
          </p>
        </div>

        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          <div className="space-y-2 lg:col-span-5">
            {BREAKAGE_MODES.map((m, idx) => (
              <button
                key={m.code}
                onClick={() => setActiveIdx(idx)}
                className={`flex w-full items-center justify-between rounded-xl border px-4 py-3 text-left text-sm font-semibold transition ${
                  activeIdx === idx
                    ? "border-indigo-500 bg-indigo-50 text-indigo-700 dark:border-indigo-400 dark:bg-indigo-500/15 dark:text-indigo-200"
                    : "border-slate-200 bg-white text-slate-700 hover:border-slate-300 dark:border-borderc dark:bg-surface dark:text-slate-300"
                }`}
              >
                <span>{m.title}</span>
                <span className="text-xs text-slate-400">→</span>
              </button>
            ))}
          </div>

          <div className="flex flex-col justify-between rounded-2xl border border-slate-200 bg-white p-6 shadow-sm dark:border-borderc dark:bg-surface dark:shadow-none lg:col-span-7">
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-lg font-bold text-slate-900 dark:text-white">{active.title}</h3>
                <span className="rounded-md bg-slate-100 px-2.5 py-1 font-mono text-[11px] font-semibold text-slate-600 dark:bg-elevated dark:text-slate-300">
                  {active.code}
                </span>
              </div>
              <p className="text-sm leading-relaxed text-slate-600 dark:text-slate-300">{active.desc}</p>
              <div className="rounded-xl border border-indigo-200 bg-indigo-50/50 p-4 text-sm text-slate-800 dark:border-indigo-500/30 dark:bg-obsidian dark:text-slate-200">
                <div className="mb-1 text-xs font-bold uppercase tracking-wider text-indigo-600 dark:text-indigo-400">
                  Example
                </div>
                {active.example}
              </div>
            </div>
            <p className="mt-5 border-t border-slate-200 pt-3 text-xs text-slate-500 dark:border-borderc dark:text-slate-400">
              Note: If the new model fixes a bug that the old model failed, Cali marks it as an{" "}
              <strong className="text-emerald-600 dark:text-emerald-400">Improvement</strong>—never a regression.
            </p>
          </div>
        </div>
      </section>

      {/* Copy-Paste Setup */}
      <section className="space-y-4">
        <h2 className="text-2xl font-bold text-slate-900 dark:text-white">Copy-Paste Setup</h2>
        <div className="space-y-4">
          {SNIPPETS.map((s) => {
            const Icon = s.icon;
            return (
              <div
                key={s.id}
                className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm dark:border-borderc dark:bg-surface dark:shadow-none"
              >
                <div className="flex items-center justify-between border-b border-slate-200 bg-slate-50 px-4 py-3 dark:border-borderc dark:bg-elevated/60">
                  <div className="flex items-center gap-2 text-xs font-bold text-slate-800 dark:text-slate-100">
                    <Icon className="h-4 w-4 text-indigo-600 dark:text-indigo-400" />
                    {s.title}
                  </div>
                  <button
                    onClick={() => copy(s.id, s.code)}
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium text-slate-600 hover:border-indigo-400 dark:border-borderc dark:bg-obsidian dark:text-slate-300"
                  >
                    {copiedId === s.id ? (
                      <>
                        <Check className="h-3 w-3 text-emerald-500" /> Copied
                      </>
                    ) : (
                      <>
                        <Copy className="h-3 w-3" /> Copy
                      </>
                    )}
                  </button>
                </div>
                <pre className="overflow-x-auto bg-slate-950 p-4 font-mono text-xs leading-relaxed text-slate-200 dark:bg-obsidian">
                  {s.code}
                </pre>
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
};
