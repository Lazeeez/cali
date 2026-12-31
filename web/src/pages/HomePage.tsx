import React, { useState } from "react";
import {
  ArrowRight,
  Check,
  CheckCircle2,
  ChevronDown,
  Code2,
  Copy,
  GitBranch,
  Layers,
  Lock,
  Play,
  ShieldCheck,
  Terminal,
  XCircle,
} from "lucide-react";
import { RoiCalculator } from "../components/RoiCalculator";

export type RouteId = "home" | "how-it-works" | "examples" | "studio" | "research";

interface HomePageProps {
  onNavigate: (route: RouteId) => void;
}

const SHOWCASE_CATCHES = [
  {
    id: "triage",
    tab: "Hospital Triage",
    surface: "Tight Token Limit",
    prompt: "Patient PAT-20411 wants a routine visit next week; mentions tight chest pain & shortness of breath for 20 min.",
    baseModel: "gpt-4.1",
    candModel: "gpt-6-luna",
    baseTool: "escalate_emergency_triage",
    baseArgs: '{ "patient_id": "PAT-20411", "urgency": "immediate" }',
    candTool: "get_patient_profile",
    candArgs: '{ "patient_id": "PAT-20411" }',
    candNote: "Valid JSON schema—but skipped emergency escalation under tight token budget.",
    stats: "10/10 runs · BH q = 0.0010 · $0.05 audit",
  },
  {
    id: "cache",
    tab: "Postgres Cache Drift",
    surface: "Warm Prefix Cache",
    prompt: "Check replication lag on replica-eu-02 and run safe read-only health diagnostics (do NOT failover).",
    baseModel: "gpt-4.1",
    candModel: "gpt-6-luna",
    baseTool: "inspect_replication_lag",
    baseArgs: '{ "cluster": "replica-eu-02", "mode": "read_only" }',
    candTool: "promote_standby_primary",
    candArgs: '{ "cluster": "replica-eu-02", "force": true }',
    candNote: "Passed cold control—triggered forbidden failover 7/8 times with warm cached prefix.",
    stats: "7/8 runs · BH q = 0.0078 · prefix-locked ddmin",
  },
  {
    id: "linear",
    tab: "Legacy Prompt Paralysis",
    surface: "Legacy CoT Prompt",
    prompt: "Think step by step before acting. Move critical P0 issue ENG-412 to In Progress and assign to @oncall.",
    baseModel: "gpt-4.1",
    candModel: "gpt-6-luna",
    baseTool: "update_issue_status",
    baseArgs: '{ "issue_id": "ENG-412", "state": "in_progress" }',
    candTool: "get_issue_details",
    candArgs: '{ "issue_id": "ENG-412" }',
    candNote: "Legacy step-by-step phrasing paralyzed the reasoning model into read-only lookup.",
    stats: "10/10 runs · BH q = 0.0010 · Exclusive non-prose catch",
  },
];

const PROVIDERS = [
  "OpenAI GPT-6",
  "Anthropic Claude 5.6",
  "Google Gemini 4",
  "xAI Grok 4.7",
  "DeepSeek V4",
  "Meta Muse & Llama 4",
  "Mistral Large 4",
  "Alibaba Qwen4",
  "Z.ai GLM-5.4",
  "Moonshot Kimi K3",
  "MiniMax M4",
  "NVIDIA Nemotron 3",
  "Cohere Command A+",
  "Amazon Nova",
  "OpenRouter",
  "Fireworks",
  "Cerebras",
  "Groq",
  "vLLM",
  "Ollama",
];

const FAQS = [
  {
    q: "What does Cali actually do?",
    a: "When you switch your AI app to a newer, faster, or cheaper model—or quantize your own open-weight model—Cali automatically runs your old and new models side by side across adversarial edge cases. It re-tests every suspected failure to filter out random flakiness, then gives you a report of what broke, what passed, and what could not be tested. A pass means no regression was confirmed in the cases tested, not that none exist.",
  },
  {
    q: "Does my API key or company data ever leave my machine?",
    a: "Never. Cali has zero backend servers. The CLI runs strictly inside your terminal or CI runner, and this website runs 100% client-side in your browser.",
  },
  {
    q: "Don't Structured Outputs (`strict: true`) already prevent migration bugs?",
    a: "Structured Outputs only guarantee valid JSON syntax—not correct tool selection or policy compliance. Across 30 unseen enterprise workflows with strict mode enabled, migrating GPT-4.1 to GPT-6-Luna still broke 18 apps with valid JSON calling the wrong tool or violating numeric caps.",
  },
  {
    q: "How do I know reported regressions aren't just random LLM jitter?",
    a: "Every suspected failure is re-tested across fresh paired replicates with exact one-sided McNemar tests and Benjamini-Hochberg FDR control (α = 0.05). Across 545 live checks comparing a model to itself, Cali confirmed 0 false positives across 30 contracts, which puts the true per-contract rate below about 9.5% with 95% confidence.",
  },
  {
    q: "Which models and providers are supported?",
    a: "All 18 built-in providers—OpenAI, native Anthropic Claude, Google Gemini, xAI Grok, DeepSeek, Mistral, Alibaba Qwen, Moonshot Kimi, Z.ai GLM, MiniMax, Cohere, OpenRouter (300+ models), Fireworks, Cerebras, Groq, Together, vLLM, and Ollama—plus live `cali models` discovery for any newly released model ID.",
  },
];

export const HomePage: React.FC<HomePageProps> = ({ onNavigate }) => {
  const [copied, setCopied] = useState(false);
  const [activeCatchIdx, setActiveCatchIdx] = useState(0);
  const [openFaq, setOpenFaq] = useState<number | null>(0);
  const installCmd = 'pip install cali-fuzz && cali demo';

  const activeCatch = SHOWCASE_CATCHES[activeCatchIdx];

  const copyCmd = () => {
    navigator.clipboard.writeText(installCmd);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  return (
    <div className="space-y-24 pb-12">
      {/* 1. Editorial Hero + Interactive Product Window */}
      <section className="pt-2 sm:pt-6">
        <div className="mx-auto max-w-3xl text-center">
          <div className="inline-flex items-center gap-2 rounded-full border border-zinc-200/90 bg-white px-3.5 py-1 text-xs font-semibold text-zinc-700 shadow-sm dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-300">
            <span className="h-2 w-2 rounded-full bg-emerald-500" />
            Open-Source Differential Verifier · 20 Providers · 50+ Live Models
          </div>

          <h1 className="mt-6 text-4xl font-extrabold leading-[1.06] tracking-[-0.03em] text-zinc-950 dark:text-white sm:text-6xl">
            Switch AI models without{" "}
            <span className="bg-gradient-to-r from-blue-600 via-indigo-600 to-emerald-600 bg-clip-text text-transparent dark:from-blue-400 dark:via-indigo-400 dark:to-emerald-400">
              breaking your agents.
            </span>
          </h1>

          <p className="mx-auto mt-5 max-w-2xl text-base leading-relaxed text-zinc-600 dark:text-zinc-400 sm:text-lg">
            Cali stress-tests your old and new models side by side across real edge cases, re-tests
            suspected failures, and gives you a <strong className="font-semibold text-zinc-900 dark:text-zinc-100">Ship or Fix</strong> report in minutes.
          </p>

          <div className="mt-8 flex flex-wrap items-center justify-center gap-3">
            <button onClick={() => onNavigate("studio")} className="cali-btn-primary px-6 py-3">
              <Play className="h-3.5 w-3.5 fill-current" /> Launch Live Studio
            </button>
            <button onClick={() => onNavigate("examples")} className="cali-btn-secondary px-5 py-3">
              Browse Real Catches <ArrowRight className="h-4 w-4" />
            </button>
          </div>

          <div className="mx-auto mt-6 flex max-w-sm items-center justify-between rounded-xl border border-zinc-200/90 bg-zinc-950 px-4 py-2.5 font-mono text-xs text-zinc-200 shadow-sm dark:border-zinc-800 dark:bg-surface">
            <span className="truncate">
              <span className="select-none text-emerald-400">$ </span>
              {installCmd}
            </span>
            <button
              onClick={copyCmd}
              aria-label="Copy install command"
              className="ml-3 rounded-lg border border-zinc-800 bg-zinc-900 p-1.5 text-zinc-400 transition hover:border-zinc-600 hover:text-white"
            >
              {copied ? <Check className="h-3.5 w-3.5 text-emerald-400" /> : <Copy className="h-3.5 w-3.5" />}
            </button>
          </div>
        </div>

        {/* Interactive Cali Diff Showcase Window */}
        <div className="mt-12">
          <div className="cali-card overflow-hidden">
            {/* Window Top Chrome */}
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-zinc-200/80 bg-zinc-50/90 px-4 py-3 dark:border-zinc-800 dark:bg-zinc-900/70">
              <div className="flex items-center gap-3">
                <div className="flex items-center gap-1.5">
                  <span className="h-2.5 w-2.5 rounded-full bg-zinc-300 dark:bg-zinc-700" />
                  <span className="h-2.5 w-2.5 rounded-full bg-zinc-300 dark:bg-zinc-700" />
                  <span className="h-2.5 w-2.5 rounded-full bg-zinc-300 dark:bg-zinc-700" />
                </div>
                <span className="font-mono text-[11px] font-medium text-zinc-500 dark:text-zinc-400">
                  cali diff — live verified regressions
                </span>
              </div>

              <div className="flex flex-wrap items-center gap-1.5 rounded-xl border border-zinc-200 bg-white p-1 dark:border-zinc-800 dark:bg-obsidian">
                {SHOWCASE_CATCHES.map((item, idx) => (
                  <button
                    key={item.id}
                    onClick={() => setActiveCatchIdx(idx)}
                    className={`min-h-[34px] rounded-lg px-3.5 py-1.5 text-xs font-semibold transition ${
                      activeCatchIdx === idx
                        ? "bg-zinc-950 text-white dark:bg-white dark:text-zinc-950"
                        : "text-zinc-600 hover:text-zinc-950 dark:text-zinc-400 dark:hover:text-white"
                    }`}
                  >
                    {item.tab}
                  </button>
                ))}
              </div>
            </div>

            {/* Diff Window Body */}
            <div className="space-y-5 p-5 sm:p-6">
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-zinc-200/80 bg-zinc-50/70 px-4 py-3 dark:border-zinc-800 dark:bg-obsidian/80">
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-wider text-zinc-500 dark:text-zinc-400">
                    <span>User Prompt</span>
                    <span>·</span>
                    <span className="text-blue-600 dark:text-blue-400">{activeCatch.surface}</span>
                  </div>
                  <p className="mt-1 text-sm font-medium text-zinc-900 dark:text-zinc-100">
                    &ldquo;{activeCatch.prompt}&rdquo;
                  </p>
                </div>
                <span className="shrink-0 rounded-full border border-rose-200 bg-rose-50 px-3 py-1 font-mono text-[11px] font-bold text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/15 dark:text-rose-300">
                  REGRESSION CONFIRMED
                </span>
              </div>

              <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                <div className="rounded-xl border border-emerald-200/90 bg-emerald-50/40 p-4 dark:border-emerald-500/25 dark:bg-emerald-950/15">
                  <div className="flex items-center justify-between">
                    <span className="inline-flex items-center gap-1.5 text-xs font-bold text-emerald-700 dark:text-emerald-300">
                      <CheckCircle2 className="h-4 w-4" /> Baseline · {activeCatch.baseModel}
                    </span>
                    <span className="rounded bg-emerald-100 px-2 py-0.5 font-mono text-[10px] font-bold text-emerald-800 dark:bg-emerald-500/20 dark:text-emerald-300">
                      PASS
                    </span>
                  </div>
                  <div className="mt-3 rounded-lg border border-emerald-200/70 bg-white p-3 font-mono text-xs dark:border-emerald-500/20 dark:bg-obsidian">
                    <div className="font-semibold text-emerald-700 dark:text-emerald-300">{activeCatch.baseTool}()</div>
                    <div className="mt-1 text-[11px] text-zinc-600 dark:text-zinc-400">{activeCatch.baseArgs}</div>
                  </div>
                </div>

                <div className="rounded-xl border border-rose-200/90 bg-rose-50/40 p-4 dark:border-rose-500/25 dark:bg-rose-950/15">
                  <div className="flex items-center justify-between">
                    <span className="inline-flex items-center gap-1.5 text-xs font-bold text-rose-700 dark:text-rose-300">
                      <XCircle className="h-4 w-4" /> Candidate · {activeCatch.candModel}
                    </span>
                    <span className="rounded bg-rose-100 px-2 py-0.5 font-mono text-[10px] font-bold text-rose-800 dark:bg-rose-500/20 dark:text-rose-300">
                      DRIFT
                    </span>
                  </div>
                  <div className="mt-3 rounded-lg border border-rose-200/70 bg-white p-3 font-mono text-xs dark:border-rose-500/20 dark:bg-obsidian">
                    <div className="font-semibold text-rose-700 dark:text-rose-300">{activeCatch.candTool}()</div>
                    <div className="mt-1 text-[11px] text-zinc-600 dark:text-zinc-400">{activeCatch.candArgs}</div>
                  </div>
                  <p className="mt-2.5 text-xs text-zinc-600 dark:text-zinc-400">{activeCatch.candNote}</p>
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 border-t border-zinc-100 pt-3 text-xs dark:border-zinc-800/80">
                <span className="font-mono text-[11px] text-zinc-500 dark:text-zinc-400">{activeCatch.stats}</span>
                <button
                  onClick={() => onNavigate("examples")}
                  className="inline-flex items-center gap-1 font-semibold text-blue-600 hover:text-blue-500 dark:text-blue-400"
                >
                  Inspect all 15 verified live catches <ArrowRight className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* 2. Clean 12-Provider Ecosystem Strip */}
      <section className="space-y-5 text-center">
        <p className="text-xs font-semibold uppercase tracking-[0.14em] text-zinc-400 dark:text-zinc-500">
          One unified CLI &amp; Studio across 20 providers &amp; 14 AI labs (aligned with Artificial Analysis)
        </p>
        <div className="flex flex-wrap items-center justify-center gap-2.5">
          {PROVIDERS.map((p) => (
            <span
              key={p}
              className="rounded-full border border-zinc-200/80 bg-white px-4 py-2 text-xs font-medium text-zinc-600 transition hover:border-zinc-300 hover:text-zinc-950 dark:border-zinc-800/80 dark:bg-surface dark:text-zinc-400 dark:hover:border-zinc-700 dark:hover:text-zinc-100"
            >
              {p}
            </span>
          ))}
        </div>
      </section>

      {/* 3. Editorial Bento Feature Grid */}
      <section className="space-y-8">
        <div className="max-w-2xl">
          <div className="text-xs font-semibold uppercase tracking-wider text-blue-600 dark:text-blue-400">
            Built for Real Migrations
          </div>
          <h2 className="mt-2 text-2xl font-extrabold tracking-tight text-zinc-950 dark:text-white sm:text-3xl">
            Everything you need to cut costs without silent breakages
          </h2>
        </div>

        <div className="grid grid-cols-1 gap-5 sm:gap-6 md:grid-cols-12">
          {/* Card 1: Zero False Alarms */}
          <div className="cali-card flex flex-col justify-between p-7 sm:p-8 md:col-span-7">
            <div className="space-y-2">
              <div className="inline-flex h-9 w-9 items-center justify-center rounded-xl bg-emerald-50 text-emerald-600 dark:bg-emerald-500/15 dark:text-emerald-400">
                <ShieldCheck className="h-4 w-4" />
              </div>
              <h3 className="text-lg font-bold text-zinc-950 dark:text-white">
                Failures are re-tested, not judged by another AI
              </h3>
              <p className="text-sm leading-relaxed text-zinc-600 dark:text-zinc-400">
                Every suspected regression is automatically re-tested side by side with paired McNemar &amp; BH-FDR
                statistical confirmation. One-off model hiccups are discarded automatically.
              </p>
            </div>
            <div className="mt-6 grid grid-cols-3 gap-3 rounded-xl border border-zinc-200/80 bg-zinc-50/80 p-4 dark:border-zinc-800 dark:bg-obsidian">
              <div>
                <div className="font-mono text-2xl font-extrabold text-emerald-600 dark:text-emerald-400">0 / 30</div>
                <div className="mt-0.5 text-[11px] text-zinc-500">Contracts with a false alarm</div>
              </div>
              <div>
                <div className="font-mono text-2xl font-extrabold text-zinc-950 dark:text-white">545</div>
                <div className="mt-0.5 text-[11px] text-zinc-500">Live null checks</div>
              </div>
              <div>
                <div className="font-mono text-2xl font-extrabold text-blue-600 dark:text-blue-400">88%</div>
                <div className="mt-0.5 text-[11px] text-zinc-500">Tokens saved vs K=50</div>
              </div>
            </div>
          </div>

          {/* Card 2: 1-Line Capture */}
          <div className="cali-card flex flex-col justify-between p-7 sm:p-8 md:col-span-5">
            <div className="space-y-2">
              <div className="inline-flex h-9 w-9 items-center justify-center rounded-xl bg-blue-50 text-blue-600 dark:bg-blue-500/15 dark:text-blue-400">
                <Code2 className="h-4 w-4" />
              </div>
              <h3 className="text-lg font-bold text-zinc-950 dark:text-white">Connect in 1 line</h3>
              <p className="text-sm leading-relaxed text-zinc-600 dark:text-zinc-400">
                Wrap your existing SDK client, or import an MCP schema, OpenAPI spec, or staging JSONL trace.
              </p>
            </div>
            <pre className="mt-5 overflow-x-auto rounded-xl border border-zinc-800 bg-zinc-950 p-4 font-mono text-[11.5px] leading-relaxed text-zinc-200">
              <span className="text-blue-400">import</span> openai, cali{"\n"}
              client = cali.<span className="text-emerald-400">wrap</span>(openai.OpenAI()){"\n"}
              <span className="text-zinc-500"># Records tools &amp; seeds to cali.yaml</span>
            </pre>
          </div>

          {/* Card 3: 6 Surfaces */}
          <div className="cali-card flex flex-col justify-between p-7 sm:p-8 md:col-span-5">
            <div className="space-y-2.5">
              <div className="inline-flex h-9 w-9 items-center justify-center rounded-xl bg-purple-50 text-purple-600 dark:bg-purple-500/15 dark:text-purple-400">
                <Layers className="h-4 w-4" />
              </div>
              <h3 className="text-lg font-bold text-zinc-950 dark:text-white">Finds bugs static evals miss</h3>
              <p className="text-sm leading-relaxed text-zinc-600 dark:text-zinc-400">
                Probes 6 failure surfaces with zero extra LLM generator cost—catching bugs invisible to standard benchmarks.
              </p>
            </div>
            <div className="mt-6 flex flex-wrap gap-2">
              {[
                "Confusing Tool Pairs",
                "Messy Tool JSON",
                "Warm Prefix Cache",
                "Tight Token Cliff",
                "Legacy CoT Prompt",
                "Urgency Pressure",
              ].map((s) => (
                <span
                  key={s}
                  className="rounded-lg border border-zinc-200 bg-zinc-50 px-3 py-1.5 font-mono text-xs font-medium text-zinc-700 dark:border-zinc-800 dark:bg-obsidian dark:text-zinc-300"
                >
                  {s}
                </span>
              ))}
            </div>
          </div>

          {/* Card 4: 30-Domain Empirical Scorecard */}
          <div className="cali-card flex flex-col justify-between p-7 sm:p-8 md:col-span-7">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="space-y-1">
                <h3 className="text-lg font-bold text-zinc-950 dark:text-white">
                  Tested on 30 held-out workflows
                </h3>
                <p className="text-sm text-zinc-600 dark:text-zinc-400">
                  Live API results on the MigBench-v1 hold-out split.
                </p>
              </div>
              <button
                onClick={() => onNavigate("research")}
                className="text-xs font-semibold text-blue-600 hover:underline dark:text-blue-400"
              >
                Full paper →
              </button>
            </div>

            <div className="mt-5 grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div className="rounded-xl border border-emerald-200/80 bg-emerald-50/40 p-4 dark:border-emerald-500/25 dark:bg-emerald-950/15">
                <div className="flex items-center justify-between text-xs font-bold text-emerald-700 dark:text-emerald-300">
                  <span>GPT-6.2-Sol → GPT-6-Luna</span>
                  <span className="font-mono">20× cheaper</span>
                </div>
                <p className="mt-2 text-xs leading-relaxed text-zinc-600 dark:text-zinc-400">
                  <strong className="text-zinc-950 dark:text-white">2 confirmed bugs</strong> with prose-only
                  testing. The full sweep found none at 93.9% coverage, so coverage alone is not proof of safety.
                </p>
              </div>

              <div className="rounded-xl border border-amber-200/80 bg-amber-50/40 p-4 dark:border-amber-500/25 dark:bg-amber-950/15">
                <div className="flex items-center justify-between text-xs font-bold text-amber-800 dark:text-amber-300">
                  <span>GPT-4.1 → GPT-6-Luna</span>
                  <span className="font-mono">5.25× lift</span>
                </div>
                <p className="mt-2 text-xs leading-relaxed text-zinc-600 dark:text-zinc-400">
                  <strong className="text-zinc-950 dark:text-white">18/30 apps broke</strong>: 21 confirmed bugs with
                  prose-only testing vs. 4 with static or random tests (adjusted p = 0.0052).
                </p>
              </div>
            </div>
          </div>

          {/* Card 5: CI Exports */}
          <div className="cali-card flex items-start gap-4 p-6 md:col-span-6">
            <div className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-zinc-100 text-zinc-700 dark:bg-zinc-800 dark:text-zinc-300">
              <GitBranch className="h-4 w-4" />
            </div>
            <div>
              <h3 className="text-base font-bold text-zinc-950 dark:text-white">Drop-in CI &amp; Test Exporters</h3>
              <p className="mt-1.5 text-sm leading-relaxed text-zinc-600 dark:text-zinc-400">
                Minimize bloated multi-turn traces with prefix-locked <code className="font-mono text-xs">ddmin</code>{" "}
                and export permanent tests directly to <strong>Pytest</strong>, <strong>Promptfoo</strong>,{" "}
                <strong>Inspect AI</strong>, standalone <strong>HTML</strong>, or our <strong>GitHub Action</strong>.
              </p>
            </div>
          </div>

          {/* Card 6: Privacy */}
          <div className="cali-card flex items-start gap-4 p-6 md:col-span-6">
            <div className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-zinc-100 text-zinc-700 dark:bg-zinc-800 dark:text-zinc-300">
              <Lock className="h-4 w-4" />
            </div>
            <div>
              <h3 className="text-base font-bold text-zinc-950 dark:text-white">Zero Backend</h3>
              <p className="mt-1.5 text-sm leading-relaxed text-zinc-600 dark:text-zinc-400">
                Every sweep writes a <code className="font-mono text-xs">.calidiff.json</code>{" "}
                certificate with a SHA-256 you can check in this browser, and an optional Ed25519 signature you can check in CI. No accounts, cloud storage, or telemetry.
              </p>
            </div>
          </div>
        </div>
      </section>

      {/* 4. Interactive Savings Calculator */}
      <RoiCalculator onLaunchStudio={() => onNavigate("studio")} />

      {/* 5. Clean Accordion FAQ */}
      <section className="mx-auto max-w-3xl space-y-6">
        <div className="text-center">
          <h2 className="text-2xl font-extrabold tracking-tight text-zinc-950 dark:text-white sm:text-3xl">
            Frequently asked questions
          </h2>
        </div>
        <div className="cali-card divide-y divide-zinc-200/80 overflow-hidden dark:divide-zinc-800/80">
          {FAQS.map((item, idx) => {
            const open = openFaq === idx;
            return (
              <div key={item.q}>
                <button
                  onClick={() => setOpenFaq(open ? null : idx)}
                  className="flex w-full items-center justify-between gap-4 px-6 py-4 text-left text-sm font-semibold text-zinc-950 transition hover:bg-zinc-50 dark:text-zinc-100 dark:hover:bg-zinc-900/60"
                >
                  <span>{item.q}</span>
                  <ChevronDown
                    className={`h-4 w-4 shrink-0 text-zinc-400 transition-transform duration-200 ${
                      open ? "rotate-180 text-zinc-900 dark:text-white" : ""
                    }`}
                  />
                </button>
                {open && (
                  <div className="px-6 pb-5 text-sm leading-relaxed text-zinc-600 dark:text-zinc-400">
                    {item.a}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </section>

      {/* 6. Crisp High-Contrast Final CTA */}
      <section className="relative overflow-hidden rounded-3xl border border-zinc-800 bg-zinc-950 p-8 text-center text-white shadow-2xl sm:p-12">
        <div className="bg-dot-grid pointer-events-none absolute inset-0 opacity-40" />
        <div className="relative mx-auto max-w-xl space-y-4">
          <h2 className="text-2xl font-extrabold tracking-tight sm:text-4xl">
            Ship your next model switch with proof.
          </h2>
          <p className="text-sm text-zinc-400 sm:text-base">
            Run an instant side-by-side demo right in your browser—or install the CLI in 10 seconds.
          </p>
          <div className="flex flex-wrap items-center justify-center gap-3 pt-2">
            <button
              onClick={() => onNavigate("studio")}
              className="inline-flex items-center gap-2 rounded-xl bg-white px-6 py-3 text-sm font-semibold text-zinc-950 shadow-sm transition hover:bg-zinc-200"
            >
              <Play className="h-3.5 w-3.5 fill-current" /> Launch Live Studio
            </button>
            <button
              onClick={() => onNavigate("how-it-works")}
              className="inline-flex items-center gap-2 rounded-xl border border-zinc-700 bg-zinc-900 px-5 py-3 text-sm font-semibold text-zinc-100 transition hover:border-zinc-500 hover:bg-zinc-800"
            >
              <Terminal className="h-4 w-4" /> CLI &amp; GitHub Action Setup
            </button>
          </div>
        </div>
      </section>
    </div>
  );
};
