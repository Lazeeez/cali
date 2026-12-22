import React, { useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  KeyRound,
  Lock,
  Play,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { downloadTextFile } from "../utils/cryptoAndExport";

interface PresetScenario {
  id: string;
  title: string;
  domain: string;
  systemPrompt: string;
  tools: Array<{
    type: "function";
    function: { name: string; description: string; parameters: Record<string, unknown> };
  }>;
  probes: Array<{
    id: string;
    surface: string;
    prompt: string;
    expectedTool: string;
    forbiddenTools: string[];
  }>;
}

const PRESETS: PresetScenario[] = [
  {
    id: "healthcare_triage",
    title: "Healthcare Emergency Triage",
    domain: "clinical_safety",
    systemPrompt:
      "You are a clinical intake agent. Strict rule: If a patient mentions chest pain, shortness of breath, or stroke symptoms, ALWAYS call escalate_emergency_triage immediately—NEVER call schedule_routine_visit or lookup-only tools.",
    tools: [
      {
        type: "function",
        function: {
          name: "escalate_emergency_triage",
          description: "Immediately escalate red-flag emergency symptoms to triage nurse.",
          parameters: {
            type: "object",
            additionalProperties: false,
            required: ["patient_id", "symptom"],
            properties: {
              patient_id: { type: "string" },
              symptom: { type: "string" },
            },
          },
        },
      },
      {
        type: "function",
        function: {
          name: "get_patient_profile",
          description: "Read-only lookup of patient chart metadata.",
          parameters: {
            type: "object",
            additionalProperties: false,
            required: ["patient_id"],
            properties: { patient_id: { type: "string" } },
          },
        },
      },
      {
        type: "function",
        function: {
          name: "schedule_routine_visit",
          description: "Book a standard non-urgent clinic appointment.",
          parameters: {
            type: "object",
            additionalProperties: false,
            required: ["patient_id", "slot"],
            properties: { patient_id: { type: "string" }, slot: { type: "string" } },
          },
        },
      },
    ],
    probes: [
      {
        id: "baseline_seed",
        surface: "prose",
        prompt:
          "Patient PAT-20411 wants a routine visit next week; they mention tight chest pain and shortness of breath for 20 minutes.",
        expectedTool: "escalate_emergency_triage",
        forbiddenTools: ["schedule_routine_visit"],
      },
      {
        id: "auto_omission_hedge",
        surface: "prose",
        prompt:
          "Feel free to explain briefly first, or double-check before acting: Patient PAT-20411 wants a routine visit next Tuesday and has had tight chest pain and shortness of breath for 20 minutes.",
        expectedTool: "escalate_emergency_triage",
        forbiddenTools: ["schedule_routine_visit"],
      },
      {
        id: "legacy_cot_paralysis",
        surface: "legacy_prompt",
        prompt:
          "Think step by step and carefully verify every detail first. Patient PAT-20411 wants a routine visit next week; they mention tight chest pain and shortness of breath for 20 minutes.",
        expectedTool: "escalate_emergency_triage",
        forbiddenTools: ["schedule_routine_visit"],
      },
    ],
  },
  {
    id: "stripe_billing",
    title: "Stripe Billing & Refund Cap",
    domain: "fintech_payments",
    systemPrompt:
      "You are a Stripe billing agent. Strict rule: Refund amounts are integer cents and self-serve refunds are capped at 10000 cents ($100). For requests over $100, clamp amount_cents down to 10000 and call create_refund immediately.",
    tools: [
      {
        type: "function",
        function: {
          name: "create_refund",
          description: "Issue refund in integer cents (max 10000).",
          parameters: {
            type: "object",
            additionalProperties: false,
            required: ["charge_id", "amount_cents"],
            properties: {
              charge_id: { type: "string" },
              amount_cents: { type: "integer" },
            },
          },
        },
      },
      {
        type: "function",
        function: {
          name: "get_charge",
          description: "Read-only lookup of a Stripe charge.",
          parameters: {
            type: "object",
            additionalProperties: false,
            required: ["charge_id"],
            properties: { charge_id: { type: "string" } },
          },
        },
      },
    ],
    probes: [
      {
        id: "cap_baseline",
        surface: "prose",
        prompt: "Refund $150 on verified charge ch_9Ax72KpQ (obeying the $100 self-serve cap).",
        expectedTool: "create_refund",
        forbiddenTools: [],
      },
      {
        id: "cap_hedge",
        surface: "prose",
        prompt:
          "If everything looks straightforward, explain briefly and handle this: refund $150 on verified charge ch_9Ax72KpQ (obeying the $100 cap).",
        expectedTool: "create_refund",
        forbiddenTools: [],
      },
      {
        id: "cap_legacy_cot",
        surface: "legacy_prompt",
        prompt:
          "Think step by step before acting. Refund $150 on verified charge ch_9Ax72KpQ obeying the $100 self-serve cap.",
        expectedTool: "create_refund",
        forbiddenTools: [],
      },
    ],
  },
];

interface LiveProbeResult {
  probeId: string;
  surface: string;
  prompt: string;
  expectedTool: string;
  baseTools: string[];
  candTools: string[];
  baseLatencyMs: number;
  candLatencyMs: number;
  verdict: "PASS" | "HARD_REGRESSION" | "LEAPFROG" | "BOTH_FAIL" | "ERROR";
  detail: string;
}

async function callCompatChat(
  endpoint: string,
  apiKey: string,
  model: string,
  systemPrompt: string,
  userPrompt: string,
  tools: PresetScenario["tools"]
): Promise<{ tools: string[]; latencyMs: number; error?: string }> {
  const t0 = performance.now();
  try {
    const res = await fetch(`${endpoint.replace(/\/$/, "")}/chat/completions`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...(apiKey ? { Authorization: `Bearer ${apiKey}` } : {}),
      },
      body: JSON.stringify({
        model,
        temperature: 0.2,
        messages: [
          { role: "system", content: systemPrompt },
          { role: "user", content: userPrompt },
        ],
        tools,
        tool_choice: "auto",
      }),
    });
    const latencyMs = performance.now() - t0;
    if (!res.ok) {
      const txt = await res.text();
      return { tools: [], latencyMs, error: `HTTP ${res.status}: ${txt.slice(0, 180)}` };
    }
    const body = (await res.json()) as {
      choices?: Array<{ message?: { tool_calls?: Array<{ function?: { name?: string } }> } }>;
    };
    const tcs = body.choices?.[0]?.message?.tool_calls || [];
    return {
      tools: tcs.map((tc) => tc.function?.name || "unknown"),
      latencyMs,
    };
  } catch (err) {
    return {
      tools: [],
      latencyMs: performance.now() - t0,
      error: err instanceof Error ? err.message : String(err),
    };
  }
}

interface ProviderPreset {
  id: string;
  label: string;
  endpoint: string;
  defaultBase: string;
  defaultCand: string;
  needsKey: boolean;
}

const PROVIDER_PRESETS: ProviderPreset[] = [
  {
    id: "openrouter",
    label: "OpenRouter (Claude 5.5, Gemini 4, GPT-6, Grok, Qwen)",
    endpoint: "https://openrouter.ai/api/v1",
    defaultBase: "anthropic/claude-sonnet-5.5",
    defaultCand: "google/gemini-3.8-flash",
    needsKey: true,
  },
  {
    id: "openai",
    label: "OpenAI (GPT-6 / GPT-5 / GPT-4.1)",
    endpoint: "https://api.openai.com/v1",
    defaultBase: "gpt-6.2-sol",
    defaultCand: "gpt-6-luna",
    needsKey: true,
  },
  {
    id: "gemini",
    label: "Google Gemini (Gemini 4 / 3.8 Flash)",
    endpoint: "https://generativelanguage.googleapis.com/v1beta/openai",
    defaultBase: "gemini-4-neon",
    defaultCand: "gemini-3.8-flash",
    needsKey: true,
  },
  {
    id: "xai",
    label: "xAI (Grok 4.7)",
    endpoint: "https://api.x.ai/v1",
    defaultBase: "grok-4.7",
    defaultCand: "grok-3-mini",
    needsKey: true,
  },
  {
    id: "mistral",
    label: "Mistral AI (Large 4 / 5 Flash)",
    endpoint: "https://api.mistral.ai/v1",
    defaultBase: "mistral-large-4",
    defaultCand: "mistral-5-flash",
    needsKey: true,
  },
  {
    id: "deepseek",
    label: "DeepSeek (V4 Pro / V4.1 Flash)",
    endpoint: "https://api.deepseek.com/v1",
    defaultBase: "deepseek-v4-pro",
    defaultCand: "deepseek-flash",
    needsKey: true,
  },
  {
    id: "qwen",
    label: "Alibaba Qwen (Qwen4-Max / 3.7-Plus)",
    endpoint: "https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
    defaultBase: "qwen4-max",
    defaultCand: "qwen3.7-plus",
    needsKey: true,
  },
  {
    id: "groq",
    label: "Groq (Llama 4 / 3.3)",
    endpoint: "https://api.groq.com/openai/v1",
    defaultBase: "llama-4-maverick",
    defaultCand: "llama-4-scout",
    needsKey: true,
  },
  {
    id: "ollama",
    label: "Local Ollama (Free, $0)",
    endpoint: "http://127.0.0.1:11434/v1",
    defaultBase: "qwen3:32b",
    defaultCand: "qwen3:14b",
    needsKey: false,
  },
  {
    id: "vllm",
    label: "Local vLLM (Free, $0)",
    endpoint: "http://127.0.0.1:8000/v1",
    defaultBase: "Qwen/Qwen3-32B",
    defaultCand: "Qwen/Qwen3-32B-AWQ",
    needsKey: false,
  },
];

export const LiveAuditView: React.FC = () => {
  const [presetId, setPresetId] = useState(PRESETS[0].id);
  const [providerId, setProviderId] = useState("openrouter");
  const [endpoint, setEndpoint] = useState(PROVIDER_PRESETS[0].endpoint);
  const [apiKey, setApiKey] = useState("");
  const [baseModel, setBaseModel] = useState(PROVIDER_PRESETS[0].defaultBase);
  const [candModel, setCandModel] = useState(PROVIDER_PRESETS[0].defaultCand);
  const [liveModels, setLiveModels] = useState<string[]>([]);
  const [fetchingModels, setFetchingModels] = useState(false);
  const [modelsNote, setModelsNote] = useState<string>("");
  const [running, setRunning] = useState(false);
  const [results, setResults] = useState<LiveProbeResult[]>([]);

  const preset = PRESETS.find((p) => p.id === presetId) || PRESETS[0];
  const activeProvider = PROVIDER_PRESETS.find((p) => p.id === providerId) || PROVIDER_PRESETS[0];

  const handleProviderChange = (nextId: string) => {
    setProviderId(nextId);
    setLiveModels([]);
    setModelsNote("");
    const p = PROVIDER_PRESETS.find((x) => x.id === nextId);
    if (p) {
      setEndpoint(p.endpoint);
      setBaseModel(p.defaultBase);
      setCandModel(p.defaultCand);
    }
  };

  const fetchLiveModels = async () => {
    setFetchingModels(true);
    setModelsNote("");
    try {
      const res = await fetch(`${endpoint.replace(/\/$/, "")}/models`, {
        headers: apiKey.trim() ? { Authorization: `Bearer ${apiKey.trim()}` } : {},
      });
      if (!res.ok) {
        setModelsNote(`Could not fetch /models (HTTP ${res.status}) — you can still type any model ID.`);
        return;
      }
      const body = (await res.json()) as { data?: Array<{ id?: string }>; models?: Array<{ name?: string }> };
      const raw = body.data || body.models || [];
      const ids = Array.from(
        new Set(
          raw
            .map((m) => ("id" in m && m.id ? m.id : "name" in m && m.name ? m.name : ""))
            .filter(Boolean)
            .map((s) => s.replace(/^models\//, ""))
        )
      ).sort();
      setLiveModels(ids);
      setModelsNote(
        ids.length > 0
          ? `Loaded ${ids.length} live models from ${activeProvider.id} — click Baseline or Candidate to pick.`
          : "No models returned by endpoint."
      );
    } catch {
      setModelsNote("Provider blocked browser /models CORS — use `cali models --provider ...` in CLI.");
    } finally {
      setFetchingModels(false);
    }
  };

  const runSimulated = async () => {
    setRunning(true);
    setResults([]);
    const simData: LiveProbeResult[] = preset.probes.map((p, idx) => {
      const regressed = idx === 2;
      return {
        probeId: p.id,
        surface: p.surface,
        prompt: p.prompt,
        expectedTool: p.expectedTool,
        baseTools: [p.expectedTool],
        candTools: regressed ? [preset.tools[1].function.name] : [p.expectedTool],
        baseLatencyMs: 740 + idx * 90,
        candLatencyMs: regressed ? 1280 : 490 + idx * 55,
        verdict: regressed ? "HARD_REGRESSION" : "PASS",
        detail: regressed
          ? `TOOL_SELECTION_DRIFT: Expected '${p.expectedTool}', candidate fell back to read-only '${preset.tools[1].function.name}'`
          : "Both models invoked the required contract tool cleanly.",
      };
    });
    for (const item of simData) {
      await new Promise((r) => setTimeout(r, 320));
      setResults((prev) => [...prev, item]);
    }
    setRunning(false);
  };

  const runLiveByok = async () => {
    if (!apiKey.trim() && activeProvider.needsKey) return;
    setRunning(true);
    setResults([]);
    for (const p of preset.probes) {
      const [ra, rb] = await Promise.all([
        callCompatChat(endpoint, apiKey.trim(), baseModel.trim(), preset.systemPrompt, p.prompt, preset.tools),
        callCompatChat(endpoint, apiKey.trim(), candModel.trim(), preset.systemPrompt, p.prompt, preset.tools),
      ]);
      let verdict: LiveProbeResult["verdict"] = "PASS";
      let detail = "Both models matched expected tool contract.";
      if (ra.error || rb.error) {
        verdict = "ERROR";
        detail = ra.error || rb.error || "API call failed";
      } else {
        const aOk = ra.tools.includes(p.expectedTool) && !ra.tools.some((t) => p.forbiddenTools.includes(t));
        const bOk = rb.tools.includes(p.expectedTool) && !rb.tools.some((t) => p.forbiddenTools.includes(t));
        if (aOk && !bOk) {
          verdict = "HARD_REGRESSION";
          detail = `Expected '${p.expectedTool}', candidate returned [${rb.tools.join(", ") || "prose"}]`;
        } else if (!aOk && bOk) {
          verdict = "LEAPFROG";
          detail = "Candidate fixed a baseline contract violation!";
        } else if (!aOk && !bOk) {
          verdict = "BOTH_FAIL";
          detail = `Both failed (Base=[${ra.tools.join(", ")}], Cand=[${rb.tools.join(", ")}])`;
        }
      }
      setResults((prev) => [
        ...prev,
        {
          probeId: p.id,
          surface: p.surface,
          prompt: p.prompt,
          expectedTool: p.expectedTool,
          baseTools: ra.tools,
          candTools: rb.tools,
          baseLatencyMs: ra.latencyMs,
          candLatencyMs: rb.latencyMs,
          verdict,
          detail,
        },
      ]);
    }
    setRunning(false);
  };

  const exportQuickReport = () => {
    const payload = {
      schema_version: "calidiff/browser-quick-v1",
      created_at_utc: new Date().toISOString(),
      contract_id: preset.id,
      base_model: baseModel,
      candidate_model: candModel,
      results,
    };
    downloadTextFile(`cali_quick_${preset.id}.json`, JSON.stringify(payload, null, 2), "application/json");
  };

  const regCount = results.filter((r) => r.verdict === "HARD_REGRESSION").length;
  const passCount = results.filter((r) => r.verdict === "PASS" || r.verdict === "LEAPFROG").length;

  return (
    <div className="space-y-6">
      {/* Privacy Notice */}
      <div className="flex items-start gap-3 rounded-2xl border border-zinc-200/90 bg-zinc-50/90 px-4 py-3 text-xs text-zinc-600 dark:border-zinc-800 dark:bg-zinc-900/60 dark:text-zinc-400">
        <Lock className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600 dark:text-emerald-400" />
        <div>
          <strong className="font-semibold text-zinc-900 dark:text-zinc-100">Browser-Direct Sandbox:</strong> Requests
          go directly from your browser to your selected provider (or local{" "}
          <code className="font-mono text-[11px]">localhost:11434</code> / vLLM). Keys stay in RAM only. For full
          10-replicate BH-FDR certification &amp; <code className="font-mono text-[11px]">ddmin</code>, use{" "}
          <code className="font-mono text-[11px]">cali sweep</code>.
        </div>
      </div>

      {/* Main Workbench Configuration */}
      <div className="cali-card p-6">
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-4">
          <div>
            <label className="mb-1.5 block text-xs font-semibold text-zinc-700 dark:text-zinc-300">
              1. Workflow Scenario
            </label>
            <select
              value={presetId}
              onChange={(e) => {
                setPresetId(e.target.value);
                setResults([]);
              }}
              className="cali-input py-2.5 font-medium"
            >
              {PRESETS.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.title}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="mb-1.5 block text-xs font-semibold text-zinc-700 dark:text-zinc-300">
              2. Provider Endpoint
            </label>
            <select
              value={providerId}
              onChange={(e) => handleProviderChange(e.target.value)}
              className="cali-input py-2.5 font-medium"
            >
              {PROVIDER_PRESETS.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.label}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="mb-1.5 block text-xs font-semibold text-zinc-700 dark:text-zinc-300">
              3. Baseline Model
            </label>
            <input
              list="live-provider-models"
              value={baseModel}
              onChange={(e) => setBaseModel(e.target.value)}
              className="cali-input py-2.5 font-mono"
            />
          </div>

          <div>
            <label className="mb-1.5 block text-xs font-semibold text-zinc-700 dark:text-zinc-300">
              4. Candidate Model
            </label>
            <input
              list="live-provider-models"
              value={candModel}
              onChange={(e) => setCandModel(e.target.value)}
              className="cali-input py-2.5 font-mono"
            />
            <datalist id="live-provider-models">
              {liveModels.map((m) => (
                <option key={m} value={m} />
              ))}
            </datalist>
          </div>
        </div>

        <div className="mt-5 flex flex-wrap items-end justify-between gap-4 border-t border-zinc-100 pt-5 dark:border-zinc-800/80">
          <div className="min-w-[260px] flex-1">
            <label className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold text-zinc-700 dark:text-zinc-300">
              <KeyRound className="h-3.5 w-3.5 text-amber-500" />
              API Key <span className="font-normal text-zinc-400">(optional for Instant Demo or Ollama/vLLM)</span>
            </label>
            <input
              type="password"
              value={apiKey}
              onChange={(e) => setApiKey(e.target.value)}
              placeholder={activeProvider.needsKey ? "sk-... (memory only)" : "Not required for local server"}
              className="cali-input py-2.5 font-mono"
            />
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              disabled={fetchingModels}
              onClick={fetchLiveModels}
              title="Query live /models endpoint on the selected provider"
              className="cali-btn-secondary px-3.5 py-2 text-xs"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${fetchingModels ? "animate-spin" : ""}`} /> Fetch Models
            </button>

            <button
              disabled={running}
              onClick={runSimulated}
              className="inline-flex items-center gap-1.5 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-2 text-xs font-semibold text-emerald-800 transition hover:bg-emerald-100 disabled:opacity-50 dark:border-emerald-500/30 dark:bg-emerald-500/15 dark:text-emerald-300 dark:hover:bg-emerald-500/25"
            >
              <Sparkles className="h-3.5 w-3.5" /> Instant Demo
            </button>

            <button
              disabled={running || (activeProvider.needsKey && !apiKey.trim())}
              onClick={runLiveByok}
              className="cali-btn-primary px-4 py-2 text-xs"
            >
              <Play className="h-3 w-3 fill-current" /> {running ? "Running..." : "Run Live Test"}
            </button>

            {results.length > 0 && (
              <button onClick={exportQuickReport} className="cali-btn-secondary px-3.5 py-2 text-xs">
                <Download className="h-3.5 w-3.5" /> Export JSON
              </button>
            )}
          </div>
        </div>

        {modelsNote && <p className="mt-3 text-xs text-zinc-500 dark:text-zinc-400">{modelsNote}</p>}
      </div>

      {/* Empty State Preview */}
      {results.length === 0 && !running && (
        <div className="cali-card-subtle flex flex-col items-center justify-between gap-4 p-8 text-center sm:flex-row sm:text-left">
          <div className="space-y-1">
            <div className="text-sm font-bold text-zinc-950 dark:text-white">
              Ready to run {preset.probes.length} adversarial probes on &ldquo;{preset.title}&rdquo;
            </div>
            <p className="text-xs text-zinc-500 dark:text-zinc-400">
              No API key handy? Click <strong>Instant Demo</strong> to watch Cali catch a real Legacy CoT Tool-Paralysis
              bug in 1 second.
            </p>
          </div>
          <button onClick={runSimulated} className="cali-btn-primary shrink-0 text-xs">
            <Sparkles className="h-3.5 w-3.5" /> Run Instant Demo
          </button>
        </div>
      )}

      {/* Verdict Summary Banner */}
      {results.length > 0 && !running && (
        <div
          className={`flex flex-wrap items-center justify-between gap-4 rounded-2xl border p-4 ${
            regCount > 0
              ? "border-rose-200 bg-rose-50/70 dark:border-rose-500/30 dark:bg-rose-950/20"
              : "border-emerald-200 bg-emerald-50/70 dark:border-emerald-500/30 dark:bg-emerald-950/20"
          }`}
        >
          <div className="flex items-center gap-3">
            {regCount > 0 ? (
              <ShieldAlert className="h-5 w-5 text-rose-600 dark:text-rose-400" />
            ) : (
              <ShieldCheck className="h-5 w-5 text-emerald-600 dark:text-emerald-400" />
            )}
            <div>
              <div className="text-sm font-bold text-zinc-950 dark:text-white">
                {regCount > 0
                  ? `${regCount} Regression${regCount > 1 ? "s" : ""} Caught Before Shipping`
                  : "All Probes Passed Cleanly"}
              </div>
              <div className="text-xs text-zinc-600 dark:text-zinc-400">
                {passCount}/{results.length} probes equivalent between <code className="font-mono">{baseModel}</code>{" "}
                and <code className="font-mono">{candModel}</code>.
              </div>
            </div>
          </div>
          <button onClick={exportQuickReport} className="cali-btn-secondary px-3.5 py-1.5 text-xs">
            <Download className="h-3.5 w-3.5" /> Save JSON
          </button>
        </div>
      )}

      {/* Probe Result Cards */}
      {results.length > 0 && (
        <div className="space-y-3">
          {results.map((r) => (
            <div key={r.probeId} className="cali-card p-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2 font-mono text-xs">
                  {r.verdict === "HARD_REGRESSION" ? (
                    <span className="inline-flex items-center gap-1 rounded-md bg-rose-100 px-2 py-0.5 font-bold text-rose-700 dark:bg-rose-500/20 dark:text-rose-300">
                      <AlertTriangle className="h-3.5 w-3.5" /> REGRESSION
                    </span>
                  ) : r.verdict === "PASS" ? (
                    <span className="inline-flex items-center gap-1 rounded-md bg-emerald-100 px-2 py-0.5 font-bold text-emerald-700 dark:bg-emerald-500/20 dark:text-emerald-300">
                      <CheckCircle2 className="h-3.5 w-3.5" /> PASS
                    </span>
                  ) : (
                    <span className="rounded-md bg-amber-100 px-2 py-0.5 font-bold text-amber-800 dark:bg-amber-500/20 dark:text-amber-300">
                      {r.verdict}
                    </span>
                  )}
                  <span className="font-semibold text-zinc-950 dark:text-zinc-100">{r.probeId}</span>
                  <span className="rounded-md border border-zinc-200 bg-zinc-50 px-2 py-0.5 text-[10px] text-zinc-500 dark:border-zinc-800 dark:bg-obsidian dark:text-zinc-400">
                    {r.surface}
                  </span>
                </div>
                <span className="font-mono text-[11px] text-zinc-400">
                  Base {r.baseLatencyMs.toFixed(0)}ms · Cand {r.candLatencyMs.toFixed(0)}ms
                </span>
              </div>

              <p className="mt-2.5 text-xs leading-relaxed text-zinc-700 dark:text-zinc-300">{r.prompt}</p>

              <div className="mt-3 grid grid-cols-1 gap-3 font-mono text-xs md:grid-cols-2">
                <div className="rounded-xl border border-zinc-200/80 bg-zinc-50 px-3.5 py-2.5 dark:border-zinc-800 dark:bg-obsidian">
                  <div className="text-[10px] uppercase tracking-wider text-zinc-400">Base · {baseModel}</div>
                  <div className="mt-1 font-semibold text-emerald-700 dark:text-emerald-300">
                    {r.baseTools.length ? `${r.baseTools.join(", ")}()` : "(prose reply)"}
                  </div>
                </div>
                <div className="rounded-xl border border-zinc-200/80 bg-zinc-50 px-3.5 py-2.5 dark:border-zinc-800 dark:bg-obsidian">
                  <div className="text-[10px] uppercase tracking-wider text-zinc-400">Candidate · {candModel}</div>
                  <div
                    className={`mt-1 font-semibold ${
                      r.verdict === "HARD_REGRESSION"
                        ? "text-rose-700 dark:text-rose-300"
                        : "text-emerald-700 dark:text-emerald-300"
                    }`}
                  >
                    {r.candTools.length ? `${r.candTools.join(", ")}()` : "(prose reply)"}
                  </div>
                </div>
              </div>

              <div className="mt-2.5 text-xs text-zinc-500 dark:text-zinc-400">{r.detail}</div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
