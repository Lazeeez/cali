import React, { useState } from "react";
import { CALI_ACTION } from "../actionRef";
import {
  ArrowRight,
  Check,
  CheckCircle2,
  Copy,
  FileCode2,
  Layers,
  Play,
  Scissors,
  ShieldCheck,
  Terminal,
  XCircle,
} from "lucide-react";
import type { RouteId } from "./HomePage";

interface HowItWorksPageProps {
  onNavigate?: (route: RouteId) => void;
}

const BREAKAGE_MODES = [
  {
    title: "Skipping a Required Action",
    code: "TOOL_OMISSION_FLIP",
    desc: "Instead of invoking the required tool under auto mode, the new model replies with polite conversational prose and never executes the action.",
    baseOut: 'create_refund({ "charge_id": "ch_9Ax", "amount_cents": 10000 })',
    candOut: '"Sure! I can help process that refund for you right away..."',
  },
  {
    title: "Wrong Tool / Action Paralysis",
    code: "TOOL_SELECTION_DRIFT",
    desc: "The new model becomes overly hesitant and falls back to a read-only lookup tool—or invokes a forbidden high-risk action.",
    baseOut: 'escalate_emergency_triage({ "patient_id": "PAT-20411" })',
    candOut: 'get_patient_profile({ "patient_id": "PAT-20411" })',
  },
  {
    title: "Corrupted Values Inside Valid JSON",
    code: "SEMANTIC_ARG_CORRUPTION",
    desc: "JSON syntax passes strict schema decoding 100%, but the model hallucinates an ID, breaks a dollar cap, or copies a stale record.",
    baseOut: 'issue_credit({ "order_id": "ORD-882", "amount_usd": 150 })',
    candOut: 'issue_credit({ "order_id": "ORD-882", "amount_usd": 350 }) // exceeds $150 policy cap',
  },
  {
    title: "Thinking Budget Exhaustion",
    code: "THINKING_BUDGET_TRUNCATION",
    desc: "Reasoning models burn the entire max_tokens cap on hidden chain-of-thought tokens and return a truncated empty response.",
    baseOut: 'dispatch_alert({ "severity": "sev1", "service": "payments" })  // 42 tok',
    candOut: '(empty output — finish_reason="length", reasoning_tokens=256/256)',
  },
  {
    title: "Warm Prompt-Cache Drift",
    code: "CACHE_AMPLIFIED_DRIFT",
    desc: "Both models pass in a clean cold prompt, but the new model drifts into forbidden behavior when a long shared system prefix is cached.",
    baseOut: 'inspect_replication_lag({ "cluster": "replica-eu-02" })  // warm prefix OK',
    candOut: 'promote_standby_primary({ "cluster": "replica-eu-02" }) // failed 7/8 warm runs',
  },
  {
    title: "Legacy CoT Prompt Hazards",
    code: "LEGACY_PROMPT_REFUSAL",
    desc: "Older templates asking models to 'show your reasoning step by step' trigger refusals or tool paralysis on modern reasoning models.",
    baseOut: 'update_issue_status({ "issue_id": "ENG-412", "state": "in_progress" })',
    candOut: 'get_issue_details({ "issue_id": "ENG-412" }) // 10/10 paralyzed under CoT prompt',
  },
  {
    title: "Hidden Token & Cost Explosions",
    code: "COST_LATENCY_SLA_BREACH",
    desc: "The tool call is functionally correct, but hidden reasoning tokens spike 4×–7×—silently blowing up p95 latency and unit economics.",
    baseOut: 'apply_patch({ "file": "auth.py" })  // 64 total output tokens',
    candOut: 'apply_patch({ "file": "auth.py" })  // 474 tokens (7.4× spike)',
  },
];

const PIPELINE_STEPS = [
  {
    num: "01",
    title: "Capture",
    icon: FileCode2,
    summary:
      "Wrap your SDK client in 1 line (`cali.wrap(client)`), or import an MCP tool list, OpenAPI spec, or staging traces.",
  },
  {
    num: "02",
    title: "Stress Test",
    icon: Layers,
    summary:
      "UCB1 coverage scheduling probes confusing tool pairs, tool-return traps, warm caches, tight token cliffs, and legacy prompts.",
  },
  {
    num: "03",
    title: "Verify",
    icon: ShieldCheck,
    summary:
      "Fresh paired replicates with McNemar + BH-FDR (α = 0.05) and 0/4 futility stopping filter out random jitter.",
  },
  {
    num: "04",
    title: "Shrink & Export",
    icon: Scissors,
    summary:
      "Prefix-locked ddmin minimizes failing traces, writes a hash-sealed .calidiff.json certificate, and exports Pytest, HTML, or CI gates.",
  },
];

const QUICKSTART_TABS = [
  {
    id: "capture",
    label: "1. Capture Agent",
    filename: "agent.py",
    code: `pip install cali-fuzz

import openai, cali

# Transparently record tools, prompts, and staging seeds into cali.yaml
client = cali.wrap(openai.OpenAI(), out="cali.yaml")

# Or import existing schemas directly:
# cali init --from-mcp mcp_tools.json --out cali.yaml
# cali init --from-openapi openapi.yaml --out cali.yaml`,
  },
  {
    id: "cloud",
    label: "2. Cross-Provider Sweep",
    filename: "terminal",
    code: `# Discover live models on any of the 18 built-in providers
cali models --provider openai
cali models --provider anthropic

# Compare your baseline against multiple providers in ONE sweep
cali sweep --contract cali.yaml --mode live \\
  --base openai:gpt-6.2-sol \\
  --cands anthropic:claude-sonnet-5-5,gemini:gemini-3.8-flash,xai:grok-4.7,deepseek:deepseek-flash \\
  --max-usd 0.40 --out report.calidiff.json

# Inspect bugs in terminal & export shareable HTML + Pytest suite
cali diff report.calidiff.json
cali export report.calidiff.json --format html --out report.html`,
  },
  {
    id: "local",
    label: "3. Local vLLM / Ollama ($0)",
    filename: "quantization_audit.sh",
    code: `# Audit full BF16 weights vs. 4-bit AWQ/FP8 quantized vLLM at $0 API cost
cali sweep --contract cali.yaml --mode live \\
  --base-url http://127.0.0.1:8001/v1 \\
  --cand-url http://127.0.0.1:8002/v1 \\
  --base vllm:Qwen/Qwen3-32B \\
  --cands vllm:Qwen/Qwen3-32B-AWQ \\
  --out quant_report.calidiff.json

# Or compare two local Ollama models directly
cali sweep --contract cali.yaml --mode live \\
  --base ollama:qwen3:32b --cands ollama:qwen3:14b --out ollama.calidiff.json`,
  },
  {
    id: "gha",
    label: "4. GitHub Action Gate",
    filename: ".github/workflows/model-gate.yml",
    code: `name: Cali Model Migration Gate
on: [pull_request]

jobs:
  verify-migration:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: ${CALI_ACTION}
        with:
          contract: cali.yaml
          base-model: openai:gpt-6.2-sol
          candidates: openai:gpt-6-luna,gemini:gemini-3.8-flash
          max-usd: "0.40"
          fail-on-regression: "true"
        env:
          OPENAI_API_KEY: \${{ secrets.OPENAI_API_KEY }}
          GEMINI_API_KEY: \${{ secrets.GEMINI_API_KEY }}`,
  },
];

export const HowItWorksPage: React.FC<HowItWorksPageProps> = ({ onNavigate }) => {
  const [activeModeIdx, setActiveModeIdx] = useState(0);
  const [activeTabId, setActiveTabId] = useState(QUICKSTART_TABS[0].id);
  const [copied, setCopied] = useState(false);

  const activeMode = BREAKAGE_MODES[activeModeIdx];
  const activeTab = QUICKSTART_TABS.find((t) => t.id === activeTabId) || QUICKSTART_TABS[0];

  const copyActiveCode = () => {
    navigator.clipboard.writeText(activeTab.code);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  return (
    <div className="space-y-20 pb-12">
      {/* Header */}
      <section className="mx-auto max-w-2xl text-center">
        <div className="inline-flex items-center gap-1.5 rounded-full border border-zinc-200 bg-white px-3 py-1 text-xs font-semibold text-zinc-600 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400">
          Architecture &amp; Workflow
        </div>
        <h1 className="mt-4 text-3xl font-extrabold tracking-tight text-zinc-950 dark:text-white sm:text-5xl">
          How Cali catches silent breakages
        </h1>
        <p className="mt-4 text-base leading-relaxed text-zinc-600 dark:text-zinc-400">
          Four deterministic stages turn any tool-calling agent into a repeatable migration
          gate—without relying on flaky LLM-as-a-Judge scores.
        </p>
      </section>

      {/* 4-Stage Pipeline */}
      <section className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-4">
        {PIPELINE_STEPS.map((s) => {
          const Icon = s.icon;
          return (
            <div key={s.num} className="cali-card flex flex-col justify-between p-6">
              <div>
                <div className="flex items-center justify-between">
                  <span className="font-mono text-xs font-bold text-zinc-400 dark:text-zinc-500">{s.num}</span>
                  <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-zinc-100 text-zinc-800 dark:bg-zinc-800 dark:text-zinc-200">
                    <Icon className="h-4 w-4" />
                  </div>
                </div>
                <h2 className="mt-5 text-base font-bold text-zinc-950 dark:text-white">{s.title}</h2>
                <p className="mt-2 text-xs leading-relaxed text-zinc-600 dark:text-zinc-400">{s.summary}</p>
              </div>
            </div>
          );
        })}
      </section>

      {/* Interactive 7 Failure Modes Console */}
      <section className="space-y-6">
        <div className="max-w-2xl">
          <div className="text-xs font-semibold uppercase tracking-wider text-blue-600 dark:text-blue-400">
            Deterministic Oracle
          </div>
          <h2 className="mt-1.5 text-2xl font-extrabold tracking-tight text-zinc-950 dark:text-white sm:text-3xl">
            7 ways agents break—even with valid JSON
          </h2>
          <p className="mt-2 text-sm text-zinc-600 dark:text-zinc-400">
            Select any failure class to see how the old model behaves versus what silently breaks on the new model.
          </p>
        </div>

        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          <div className="space-y-1.5 lg:col-span-5">
            {BREAKAGE_MODES.map((m, idx) => {
              const selected = activeModeIdx === idx;
              return (
                <button
                  key={m.code}
                  onClick={() => setActiveModeIdx(idx)}
                  className={`flex w-full items-center justify-between rounded-xl border px-4 py-3 text-left transition ${
                    selected
                      ? "border-zinc-950 bg-zinc-950 text-white shadow-sm dark:border-white dark:bg-white dark:text-zinc-950"
                      : "border-zinc-200/90 bg-white text-zinc-700 hover:border-zinc-300 dark:border-zinc-800 dark:bg-surface dark:text-zinc-300 dark:hover:border-zinc-700"
                  }`}
                >
                  <div>
                    <div className="text-sm font-semibold">{m.title}</div>
                    <div
                      className={`mt-0.5 font-mono text-[10px] ${
                        selected ? "text-zinc-300 dark:text-zinc-600" : "text-zinc-400 dark:text-zinc-500"
                      }`}
                    >
                      {m.code}
                    </div>
                  </div>
                  <ArrowRight className={`h-4 w-4 shrink-0 ${selected ? "opacity-100" : "opacity-30"}`} />
                </button>
              );
            })}
          </div>

          <div className="cali-card flex flex-col justify-between overflow-hidden lg:col-span-7">
            <div>
              <div className="flex items-center justify-between border-b border-zinc-200/80 bg-zinc-50/80 px-5 py-3.5 dark:border-zinc-800 dark:bg-zinc-900/60">
                <span className="font-display text-sm font-bold text-zinc-950 dark:text-white">
                  {activeMode.title}
                </span>
                <span className="rounded-md border border-zinc-200 bg-white px-2.5 py-0.5 font-mono text-[11px] font-semibold text-zinc-600 dark:border-zinc-700 dark:bg-obsidian dark:text-zinc-300">
                  {activeMode.code}
                </span>
              </div>

              <div className="space-y-5 p-6">
                <p className="text-sm leading-relaxed text-zinc-600 dark:text-zinc-300">{activeMode.desc}</p>

                <div className="space-y-3">
                  <div className="rounded-xl border border-emerald-200/80 bg-emerald-50/40 p-4 dark:border-emerald-500/25 dark:bg-emerald-950/15">
                    <div className="flex items-center gap-1.5 text-xs font-bold text-emerald-700 dark:text-emerald-300">
                      <CheckCircle2 className="h-3.5 w-3.5" /> Baseline Model (Expected)
                    </div>
                    <pre className="mt-2 overflow-x-auto rounded-lg bg-white p-2.5 font-mono text-xs text-emerald-800 dark:bg-obsidian dark:text-emerald-300">
                      {activeMode.baseOut}
                    </pre>
                  </div>

                  <div className="rounded-xl border border-rose-200/80 bg-rose-50/40 p-4 dark:border-rose-500/25 dark:bg-rose-950/15">
                    <div className="flex items-center gap-1.5 text-xs font-bold text-rose-700 dark:text-rose-300">
                      <XCircle className="h-3.5 w-3.5" /> Candidate Model (Caught by Cali)
                    </div>
                    <pre className="mt-2 overflow-x-auto rounded-lg bg-white p-2.5 font-mono text-xs text-rose-700 dark:bg-obsidian dark:text-rose-300">
                      {activeMode.candOut}
                    </pre>
                  </div>
                </div>
              </div>
            </div>

            <div className="border-t border-zinc-200/80 bg-zinc-50/60 px-6 py-3.5 text-xs text-zinc-500 dark:border-zinc-800 dark:bg-zinc-900/40 dark:text-zinc-400">
              Strict Leapfrog separation: if the candidate <em>fixes</em> a failure the old model made, Cali records an{" "}
              <strong className="font-semibold text-emerald-600 dark:text-emerald-400">Improvement</strong>—never a
              regression.
            </div>
          </div>
        </div>
      </section>

      {/* Tabbed Quickstart Terminal Workbench */}
      <section className="space-y-5">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <div className="text-xs font-semibold uppercase tracking-wider text-blue-600 dark:text-blue-400">
              Developer Quickstart
            </div>
            <h2 className="mt-1 text-2xl font-extrabold tracking-tight text-zinc-950 dark:text-white sm:text-3xl">
              Copy-paste into your workflow
            </h2>
          </div>
          {onNavigate && (
            <button onClick={() => onNavigate("studio")} className="cali-btn-primary text-xs">
              <Play className="h-3 w-3 fill-current" /> Or try in browser now
            </button>
          )}
        </div>

        <div className="overflow-hidden rounded-2xl border border-zinc-800 bg-zinc-950 shadow-xl">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-zinc-800 bg-zinc-900/90 px-4 py-2.5">
            <div className="flex flex-wrap items-center gap-1">
              {QUICKSTART_TABS.map((tab) => (
                <button
                  key={tab.id}
                  onClick={() => setActiveTabId(tab.id)}
                  className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                    activeTabId === tab.id
                      ? "bg-white text-zinc-950"
                      : "text-zinc-400 hover:bg-zinc-800 hover:text-zinc-100"
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>
            <div className="flex items-center gap-3">
              <span className="hidden items-center gap-1.5 font-mono text-[11px] text-zinc-500 sm:inline-flex">
                <Terminal className="h-3.5 w-3.5" /> {activeTab.filename}
              </span>
              <button
                onClick={copyActiveCode}
                className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-700 bg-zinc-800 px-3 py-1 text-xs font-semibold text-zinc-200 transition hover:border-zinc-500 hover:text-white"
              >
                {copied ? <Check className="h-3.5 w-3.5 text-emerald-400" /> : <Copy className="h-3.5 w-3.5" />}
                {copied ? "Copied" : "Copy"}
              </button>
            </div>
          </div>

          <pre className="overflow-x-auto p-6 font-mono text-xs leading-relaxed text-zinc-200">{activeTab.code}</pre>
        </div>
      </section>
    </div>
  );
};
