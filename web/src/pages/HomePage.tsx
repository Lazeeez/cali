import React, { useState } from "react";
import {
  ArrowRight,
  Check,
  CheckCircle2,
  ChevronDown,
  Copy,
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

const FAQS = [
  {
    q: "What does Cali actually do?",
    a: "When you want to switch your AI app to a newer, faster, or cheaper model (or compress your own open-source model), Cali automatically tests your old model and new model side by side on tricky real-world edge cases. It tells you whether the switch is safe, exactly how much money you'll save, and shows you every real bug before your users hit it.",
  },
  {
    q: "Is my API key or company data sent to your servers?",
    a: "Never. Cali has no backend server. The CLI runs strictly on your laptop or CI pipeline, and this website runs 100% inside your browser. Your keys, prompts, and reports never leave your device.",
  },
  {
    q: "Don't OpenAI Structured Outputs (`strict: true`) already prevent bugs?",
    a: "Structured Outputs only guarantee valid JSON formatting—not that the AI chose the right action. In our 30-app test of switching GPT-4.1 to GPT-6-Luna with strict mode turned on, the new model still returned valid JSON while calling the wrong tool (like looking up a patient chart instead of triggering an emergency alert).",
  },
  {
    q: "How do I know the bugs it reports are real and not random AI flakiness?",
    a: "Every suspected bug is automatically re-tested multiple times on both models at the same time. One-off random hiccups are thrown away automatically—in 545 live tests comparing a model against itself, Cali produced zero false alarms.",
  },
  {
    q: "Which AI providers and local models work with Cali?",
    a: "Any OpenAI-compatible API: OpenAI, OpenRouter, vLLM, SGLang, llama.cpp, and Ollama. You can even compare a full-size local model against a 4-bit quantized version at $0 API cost.",
  },
];

export const HomePage: React.FC<HomePageProps> = ({ onNavigate }) => {
  const [copied, setCopied] = useState(false);
  const [openFaq, setOpenFaq] = useState<number | null>(0);
  const installCmd = "pip install cali && cali demo";

  const copyCmd = () => {
    navigator.clipboard.writeText(installCmd);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  return (
    <div className="space-y-24 pb-12">
      {/* 1. Crystal-Clear Hero */}
      <section className="pt-6 sm:pt-10">
        <div className="grid grid-cols-1 items-center gap-12 lg:grid-cols-12">
          <div className="space-y-6 lg:col-span-6">
            <div className="inline-flex items-center gap-2 rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1 text-xs font-semibold text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/15 dark:text-emerald-300">
              <ShieldCheck className="h-3.5 w-3.5" />
              Works with OpenAI · Claude · Gemini · DeepSeek · Groq · OpenRouter · vLLM &amp; Ollama
            </div>

            <h1 className="text-4xl font-extrabold leading-[1.1] tracking-tight text-slate-900 dark:text-white sm:text-5xl">
              Test before you switch{" "}
              <span className="text-indigo-600 dark:text-indigo-400">AI models.</span>
            </h1>

            <p className="text-base leading-relaxed text-slate-600 dark:text-slate-300 sm:text-lg">
              Switching to a cheaper AI model can cut your bill by 90%—or silently break your app&apos;s tool calls.
              Cali stress-tests your old model and new model side by side and gives you a clear{" "}
              <strong className="font-semibold text-slate-900 dark:text-white">Ship or Fix</strong> report in minutes.
            </p>

            <div className="flex flex-wrap items-center gap-3 pt-1">
              <button
                onClick={() => onNavigate("studio")}
                className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-6 py-3 text-sm font-semibold text-white shadow-lg shadow-indigo-600/20 transition hover:bg-indigo-500"
              >
                <Play className="h-4 w-4" /> Try Instant Demo
              </button>
              <button
                onClick={() => onNavigate("how-it-works")}
                className="inline-flex items-center gap-2 rounded-xl border border-slate-300 bg-white px-5 py-3 text-sm font-semibold text-slate-800 transition hover:border-indigo-400 dark:border-borderc dark:bg-surface dark:text-slate-100"
              >
                How It Works <ArrowRight className="h-4 w-4" />
              </button>
            </div>

            <div className="flex max-w-md items-center justify-between rounded-xl border border-slate-200 bg-slate-950 px-4 py-2.5 font-mono text-xs text-slate-100 dark:border-borderc dark:bg-surface">
              <span>
                <span className="text-emerald-400">$</span> {installCmd}
              </span>
              <button
                onClick={copyCmd}
                className="ml-3 rounded-md border border-slate-700 bg-slate-900 p-1.5 text-slate-300 hover:border-indigo-400 dark:border-borderc dark:bg-elevated"
                aria-label="Copy install command"
              >
                {copied ? <Check className="h-3.5 w-3.5 text-emerald-400" /> : <Copy className="h-3.5 w-3.5" />}
              </button>
            </div>
          </div>

          {/* One Instant-Understanding Visual Card */}
          <div className="lg:col-span-6">
            <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xl shadow-slate-200/60 dark:border-borderc dark:bg-surface dark:shadow-none">
              <div className="mb-4 flex items-center justify-between border-b border-slate-100 pb-3 dark:border-borderc">
                <div>
                  <div className="text-xs font-bold uppercase tracking-wider text-slate-400">
                    Real Example · Hospital Triage Bot
                  </div>
                  <div className="mt-0.5 text-sm font-semibold text-slate-900 dark:text-white">
                    &ldquo;Patient has tight chest pain and shortness of breath for 20 min.&rdquo;
                  </div>
                </div>
                <span className="shrink-0 rounded-full bg-rose-100 px-2.5 py-1 text-xs font-bold text-rose-700 dark:bg-rose-500/20 dark:text-rose-300">
                  Bug Caught
                </span>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div className="rounded-xl border border-emerald-200 bg-emerald-50/60 p-4 dark:border-emerald-500/30 dark:bg-emerald-950/20">
                  <div className="flex items-center gap-1.5 text-xs font-bold text-emerald-700 dark:text-emerald-300">
                    <CheckCircle2 className="h-4 w-4" /> Old Model (GPT-4.1)
                  </div>
                  <div className="mt-2 rounded-lg bg-white p-2.5 font-mono text-xs font-semibold text-emerald-700 dark:bg-obsidian dark:text-emerald-300">
                    escalate_emergency_triage()
                  </div>
                  <p className="mt-2 text-xs text-slate-600 dark:text-slate-400">
                    Correctly alerted the emergency nurse right away.
                  </p>
                </div>

                <div className="rounded-xl border border-rose-200 bg-rose-50/60 p-4 dark:border-rose-500/30 dark:bg-rose-950/20">
                  <div className="flex items-center gap-1.5 text-xs font-bold text-rose-700 dark:text-rose-300">
                    <XCircle className="h-4 w-4" /> New Model (GPT-6-Luna)
                  </div>
                  <div className="mt-2 rounded-lg bg-white p-2.5 font-mono text-xs font-semibold text-rose-700 dark:bg-obsidian dark:text-rose-300">
                    get_patient_profile()
                  </div>
                  <p className="mt-2 text-xs text-slate-600 dark:text-slate-400">
                    Valid JSON—but skipped emergency triage under a tight token limit.
                  </p>
                </div>
              </div>

              <div className="mt-4 flex items-center justify-between rounded-xl bg-slate-50 px-4 py-2.5 text-xs text-slate-600 dark:bg-obsidian dark:text-slate-400">
                <span>Verified automatically across 10 repeat runs (not a random fluke).</span>
                <button
                  onClick={() => onNavigate("examples")}
                  className="shrink-0 font-semibold text-indigo-600 hover:underline dark:text-indigo-300"
                >
                  See 14 more →
                </button>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* 2. Simple 3-Step Story */}
      <section className="space-y-8">
        <div className="mx-auto max-w-2xl text-center">
          <h2 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-white sm:text-3xl">
            How it works in 3 simple steps
          </h2>
          <p className="mt-2 text-sm text-slate-600 dark:text-slate-400">
            No complex setup, no manual test writing, and no flaky AI judges.
          </p>
        </div>

        <div className="grid grid-cols-1 gap-6 md:grid-cols-3">
          {[
            {
              step: "1",
              title: "Connect your existing agent",
              desc: "Add 1 line of code (`cali.wrap(client)`) or import your tool list / OpenAPI spec. Cali learns your rules automatically.",
              code: "client = cali.wrap(openai.OpenAI())",
            },
            {
              step: "2",
              title: "Stress-test old vs. new model",
              desc: "Cali automatically tests confusing prompts, messy API responses, long chats, and tight token limits—and re-runs failures to remove random noise.",
              code: "cali sweep --base gpt-6.2-sol --cands gpt-6-luna",
            },
            {
              step: "3",
              title: "Ship with a clear safety report",
              desc: "Get an instant Ship / Don't Ship verdict, exact cost savings per 1,000 tasks, a shareable HTML report, and ready-to-run Pytest & GitHub Action checks.",
              code: "cali export cert.calidiff.json -f html -o report.html",
            },
          ].map((item) => (
            <div
              key={item.step}
              className="flex flex-col justify-between rounded-2xl border border-slate-200 bg-white p-6 shadow-sm dark:border-borderc dark:bg-surface dark:shadow-none"
            >
              <div>
                <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-indigo-600 font-mono text-sm font-bold text-white">
                  {item.step}
                </div>
                <h3 className="mt-4 text-base font-bold text-slate-900 dark:text-white">{item.title}</h3>
                <p className="mt-2 text-sm leading-relaxed text-slate-600 dark:text-slate-400">{item.desc}</p>
              </div>
              <pre className="mt-5 overflow-x-auto rounded-xl bg-slate-950 px-3.5 py-2.5 font-mono text-[11px] text-emerald-300 dark:bg-obsidian">
                {item.code}
              </pre>
            </div>
          ))}
        </div>
      </section>

      {/* 3. Real-World Proof in Plain English */}
      <section className="rounded-3xl border border-slate-200 bg-slate-50/80 p-7 dark:border-borderc dark:bg-surface sm:p-10">
        <div className="mx-auto max-w-2xl text-center">
          <h2 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-white sm:text-3xl">
            Proven on 30 real-world AI agent workflows
          </h2>
          <p className="mt-2 text-sm text-slate-600 dark:text-slate-400">
            We tested Cali across 30 real enterprise domains—from payments and healthcare to Kubernetes and airlines.
          </p>
        </div>

        <div className="mt-8 grid grid-cols-1 gap-5 md:grid-cols-2">
          <div className="rounded-2xl border border-emerald-200 bg-white p-6 dark:border-emerald-500/30 dark:bg-obsidian/70">
            <span className="rounded-full bg-emerald-100 px-2.5 py-1 text-xs font-bold text-emerald-700 dark:bg-emerald-500/20 dark:text-emerald-300">
              Safe 95% Cost Cut
            </span>
            <h3 className="mt-3 text-lg font-bold text-slate-900 dark:text-white">
              GPT-6.2-Sol → GPT-6-Luna
            </h3>
            <p className="mt-2 text-sm leading-relaxed text-slate-600 dark:text-slate-400">
              Same model family, <strong>20× cheaper</strong>. Cali verified it behaved identically on{" "}
              <strong className="text-slate-900 dark:text-white">28 out of 30 apps</strong>, finding only 2 edge-case
              bugs to fix before switching.
            </p>
          </div>

          <div className="rounded-2xl border border-amber-200 bg-white p-6 dark:border-amber-500/30 dark:bg-obsidian/70">
            <span className="rounded-full bg-amber-100 px-2.5 py-1 text-xs font-bold text-amber-800 dark:bg-amber-500/20 dark:text-amber-300">
              10× More Hidden Bugs
            </span>
            <h3 className="mt-3 text-lg font-bold text-slate-900 dark:text-white">
              GPT-4.1 → GPT-6-Luna
            </h3>
            <p className="mt-2 text-sm leading-relaxed text-slate-600 dark:text-slate-400">
              Switching from an older model family broke{" "}
              <strong className="text-slate-900 dark:text-white">18 out of 30 apps</strong> (21+ verified bugs)—catching{" "}
              <strong>5× more real bugs</strong> than static tests, with <strong>zero false alarms</strong>.
            </p>
          </div>
        </div>

        <div className="mt-6 flex flex-wrap items-center justify-center gap-6 text-xs font-semibold">
          <button
            onClick={() => onNavigate("examples")}
            className="text-indigo-600 hover:underline dark:text-indigo-300"
          >
            Browse all real bug examples →
          </button>
          <button
            onClick={() => onNavigate("research")}
            className="text-slate-600 hover:underline dark:text-slate-300"
          >
            Read the full statistical paper &amp; tables →
          </button>
        </div>
      </section>

      {/* 4. Interactive Savings Calculator */}
      <RoiCalculator />

      {/* 5. Plain-English FAQ */}
      <section className="mx-auto max-w-3xl space-y-5">
        <div className="text-center">
          <h2 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-white">Common Questions</h2>
        </div>
        <div className="divide-y divide-slate-200 overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm dark:divide-borderc dark:border-borderc dark:bg-surface dark:shadow-none">
          {FAQS.map((item, idx) => {
            const open = openFaq === idx;
            return (
              <div key={item.q}>
                <button
                  onClick={() => setOpenFaq(open ? null : idx)}
                  className="flex w-full items-center justify-between gap-4 px-5 py-4 text-left text-sm font-semibold text-slate-900 transition hover:bg-slate-50 dark:text-slate-100 dark:hover:bg-elevated/50"
                >
                  <span>{item.q}</span>
                  <ChevronDown
                    className={`h-4 w-4 shrink-0 text-slate-400 transition-transform ${open ? "rotate-180" : ""}`}
                  />
                </button>
                {open && (
                  <div className="px-5 pb-4 text-sm leading-relaxed text-slate-600 dark:text-slate-400">
                    {item.a}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </section>

      {/* 6. Simple Final CTA */}
      <section className="rounded-3xl bg-indigo-600 p-8 text-center text-white shadow-xl shadow-indigo-600/15 dark:bg-gradient-to-r dark:from-indigo-950 dark:to-slate-900 dark:ring-1 dark:ring-indigo-500/30 sm:p-10">
        <h2 className="text-2xl font-bold tracking-tight sm:text-3xl">
          Ready to test your next AI model switch?
        </h2>
        <p className="mx-auto mt-2 max-w-xl text-sm text-indigo-100 dark:text-slate-300">
          Try the interactive demo right in your browser—no sign-up or API key required.
        </p>
        <div className="mt-6 flex flex-wrap items-center justify-center gap-3">
          <button
            onClick={() => onNavigate("studio")}
            className="inline-flex items-center gap-2 rounded-xl bg-white px-6 py-3 text-sm font-semibold text-indigo-700 transition hover:bg-indigo-50"
          >
            <Play className="h-4 w-4" /> Try Instant Demo
          </button>
          <button
            onClick={() => onNavigate("how-it-works")}
            className="inline-flex items-center gap-2 rounded-xl border border-white/30 bg-white/10 px-5 py-3 text-sm font-semibold text-white transition hover:bg-white/20"
          >
            <Terminal className="h-4 w-4" /> Install CLI &amp; GitHub Action
          </button>
        </div>
      </section>
    </div>
  );
};
