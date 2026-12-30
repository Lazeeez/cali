export interface CatalogModel {
  id: string;
  openRouterId: string;
  name: string;
  lab: string;
  providerId: string;
  inPer1M: number;
  outPer1M: number;
  contextK: number;
  openWeights: boolean;
  tier: "frontier" | "workhorse" | "economy";
}

export interface BrowserProviderPreset {
  id: string;
  label: string;
  endpoint: string;
  defaultBase: string;
  defaultCand: string;
  needsKey: boolean;
}

/**
 * Curated late-2026 model catalog & reference API pricing aligned with
 * Artificial Analysis (https://artificialanalysis.ai/).
 */
export const MODELS_CATALOG: CatalogModel[] = [
  // OpenAI
  { id: "gpt-6.3-astra", openRouterId: "openai/gpt-6.3-astra", name: "GPT-6.3 Astra", lab: "OpenAI", providerId: "openai", inPer1M: 8.0, outPer1M: 40.0, contextK: 1000, openWeights: false, tier: "frontier" },
  { id: "gpt-6.2-astra", openRouterId: "openai/gpt-6.2-astra", name: "GPT-6.2 Astra", lab: "OpenAI", providerId: "openai", inPer1M: 8.0, outPer1M: 40.0, contextK: 1000, openWeights: false, tier: "frontier" },
  { id: "gpt-6.2-sol", openRouterId: "openai/gpt-6.2-sol", name: "GPT-6.2 Sol", lab: "OpenAI", providerId: "openai", inPer1M: 2.0, outPer1M: 10.0, contextK: 1000, openWeights: false, tier: "workhorse" },
  { id: "gpt-6.1-terra", openRouterId: "openai/gpt-6.1-terra", name: "GPT-6.1 Terra", lab: "OpenAI", providerId: "openai", inPer1M: 1.0, outPer1M: 5.0, contextK: 1000, openWeights: false, tier: "workhorse" },
  { id: "gpt-6-luna", openRouterId: "openai/gpt-6-luna", name: "GPT-6 Luna", lab: "OpenAI", providerId: "openai", inPer1M: 0.1, outPer1M: 0.5, contextK: 400, openWeights: false, tier: "economy" },
  { id: "gpt-5.3-codex", openRouterId: "openai/gpt-5.3-codex", name: "GPT-5.3 Codex", lab: "OpenAI", providerId: "openai", inPer1M: 2.0, outPer1M: 10.0, contextK: 400, openWeights: false, tier: "workhorse" },
  { id: "gpt-4.1", openRouterId: "openai/gpt-4.1", name: "GPT-4.1 (Legacy)", lab: "OpenAI", providerId: "openai", inPer1M: 2.0, outPer1M: 8.0, contextK: 1000, openWeights: false, tier: "workhorse" },
  { id: "gpt-4.1-mini", openRouterId: "openai/gpt-4.1-mini", name: "GPT-4.1 Mini", lab: "OpenAI", providerId: "openai", inPer1M: 0.4, outPer1M: 1.6, contextK: 1000, openWeights: false, tier: "economy" },

  // Anthropic
  { id: "claude-fable-5-2", openRouterId: "anthropic/claude-fable-5.2", name: "Claude Fable 5.2", lab: "Anthropic", providerId: "openrouter", inPer1M: 8.0, outPer1M: 40.0, contextK: 1000, openWeights: false, tier: "frontier" },
  { id: "claude-opus-5-6", openRouterId: "anthropic/claude-opus-5.6", name: "Claude Opus 5.6", lab: "Anthropic", providerId: "openrouter", inPer1M: 4.0, outPer1M: 20.0, contextK: 1000, openWeights: false, tier: "frontier" },
  { id: "claude-opus-5-5", openRouterId: "anthropic/claude-opus-5.5", name: "Claude Opus 5.5", lab: "Anthropic", providerId: "openrouter", inPer1M: 4.0, outPer1M: 20.0, contextK: 1000, openWeights: false, tier: "frontier" },
  { id: "claude-sonnet-5-5", openRouterId: "anthropic/claude-sonnet-5.5", name: "Claude Sonnet 5.5", lab: "Anthropic", providerId: "openrouter", inPer1M: 2.0, outPer1M: 10.0, contextK: 1000, openWeights: false, tier: "workhorse" },
  { id: "claude-haiku-5-5", openRouterId: "anthropic/claude-haiku-5.5", name: "Claude Haiku 5.5", lab: "Anthropic", providerId: "openrouter", inPer1M: 0.1, outPer1M: 0.5, contextK: 1000, openWeights: false, tier: "economy" },

  // Google DeepMind
  { id: "gemini-4-carbon", openRouterId: "google/gemini-4-carbon", name: "Gemini 4 Carbon", lab: "Google DeepMind", providerId: "gemini", inPer1M: 4.0, outPer1M: 20.0, contextK: 1000, openWeights: false, tier: "frontier" },
  { id: "gemini-4-neon", openRouterId: "google/gemini-4-neon", name: "Gemini 4 Neon", lab: "Google DeepMind", providerId: "gemini", inPer1M: 3.0, outPer1M: 15.0, contextK: 1000, openWeights: false, tier: "frontier" },
  { id: "gemini-helium", openRouterId: "google/gemini-helium", name: "Gemini Helium", lab: "Google DeepMind", providerId: "gemini", inPer1M: 1.5, outPer1M: 7.5, contextK: 1000, openWeights: false, tier: "workhorse" },
  { id: "gemini-3.8-flash", openRouterId: "google/gemini-3.8-flash", name: "Gemini 3.8 Flash", lab: "Google DeepMind", providerId: "gemini", inPer1M: 0.75, outPer1M: 3.75, contextK: 1000, openWeights: false, tier: "economy" },
  { id: "gemini-3.6-flash", openRouterId: "google/gemini-3.6-flash", name: "Gemini 3.6 Flash", lab: "Google DeepMind", providerId: "gemini", inPer1M: 0.3, outPer1M: 2.5, contextK: 1000, openWeights: false, tier: "economy" },
  { id: "gemini-3.5-flash-lite", openRouterId: "google/gemini-3.5-flash-lite", name: "Gemini 3.5 Flash-Lite", lab: "Google DeepMind", providerId: "gemini", inPer1M: 0.1, outPer1M: 0.4, contextK: 1000, openWeights: false, tier: "economy" },

  // xAI
  { id: "grok-4.7", openRouterId: "x-ai/grok-4.7", name: "Grok 4.7", lab: "xAI", providerId: "xai", inPer1M: 2.0, outPer1M: 6.0, contextK: 256, openWeights: false, tier: "frontier" },
  { id: "grok-4.20", openRouterId: "x-ai/grok-4.20", name: "Grok 4.20", lab: "xAI", providerId: "xai", inPer1M: 2.0, outPer1M: 6.0, contextK: 256, openWeights: false, tier: "workhorse" },
  { id: "grok-3-mini", openRouterId: "x-ai/grok-3-mini", name: "Grok 3 Mini", lab: "xAI", providerId: "xai", inPer1M: 0.3, outPer1M: 0.5, contextK: 131, openWeights: false, tier: "economy" },

  // DeepSeek
  { id: "deepseek-v4-pro", openRouterId: "deepseek/deepseek-v4-pro", name: "DeepSeek V4 Pro", lab: "DeepSeek", providerId: "deepseek", inPer1M: 0.55, outPer1M: 2.19, contextK: 1000, openWeights: true, tier: "workhorse" },
  { id: "deepseek-flash", openRouterId: "deepseek/deepseek-v4.1-flash", name: "DeepSeek V4.1 Flash", lab: "DeepSeek", providerId: "deepseek", inPer1M: 0.14, outPer1M: 0.28, contextK: 1000, openWeights: true, tier: "economy" },
  { id: "deepseek-reasoner", openRouterId: "deepseek/deepseek-r1", name: "DeepSeek R1", lab: "DeepSeek", providerId: "deepseek", inPer1M: 0.55, outPer1M: 2.19, contextK: 128, openWeights: true, tier: "workhorse" },

  // Meta
  { id: "muse-ember-1.1", openRouterId: "meta-llama/muse-ember-1.1", name: "Meta Muse Ember 1.1", lab: "Meta", providerId: "openrouter", inPer1M: 0.07, outPer1M: 0.35, contextK: 1000, openWeights: false, tier: "economy" },
  { id: "llama-4-maverick", openRouterId: "meta-llama/llama-4-maverick", name: "Llama 4 Maverick", lab: "Meta", providerId: "groq", inPer1M: 0.2, outPer1M: 0.6, contextK: 1000, openWeights: true, tier: "economy" },
  { id: "llama-4-scout", openRouterId: "meta-llama/llama-4-scout", name: "Llama 4 Scout", lab: "Meta", providerId: "groq", inPer1M: 0.11, outPer1M: 0.34, contextK: 1000, openWeights: true, tier: "economy" },
  { id: "llama-3.3-70b-versatile", openRouterId: "meta-llama/llama-3.3-70b-instruct", name: "Llama 3.3 70B", lab: "Meta", providerId: "groq", inPer1M: 0.59, outPer1M: 0.79, contextK: 128, openWeights: true, tier: "economy" },

  // Mistral AI
  { id: "mistral-large-4", openRouterId: "mistralai/mistral-large-4", name: "Mistral Large 4", lab: "Mistral AI", providerId: "mistral", inPer1M: 0.7, outPer1M: 2.1, contextK: 1000, openWeights: false, tier: "workhorse" },
  { id: "mistral-small-4", openRouterId: "mistralai/mistral-small-4", name: "Mistral Small 4", lab: "Mistral AI", providerId: "mistral", inPer1M: 0.15, outPer1M: 0.45, contextK: 256, openWeights: true, tier: "economy" },
  { id: "mistral-5-flash", openRouterId: "mistralai/mistral-5-flash", name: "Mistral 5 Flash", lab: "Mistral AI", providerId: "mistral", inPer1M: 0.1, outPer1M: 0.3, contextK: 256, openWeights: true, tier: "economy" },
  { id: "mistral-5-nano", openRouterId: "mistralai/mistral-5-nano", name: "Mistral 5 Nano", lab: "Mistral AI", providerId: "mistral", inPer1M: 0.04, outPer1M: 0.12, contextK: 128, openWeights: true, tier: "economy" },

  // Alibaba Qwen
  { id: "qwen4-max", openRouterId: "qwen/qwen4-max", name: "Qwen4 Max", lab: "Alibaba Qwen", providerId: "qwen", inPer1M: 1.5, outPer1M: 4.5, contextK: 1000, openWeights: false, tier: "frontier" },
  { id: "qwen4-flash", openRouterId: "qwen/qwen4-35b-a3b", name: "Qwen4 Flash (35B-A3B)", lab: "Alibaba Qwen", providerId: "qwen", inPer1M: 0.15, outPer1M: 0.45, contextK: 1000, openWeights: true, tier: "economy" },
  { id: "qwen3.7-plus", openRouterId: "qwen/qwen3.7-plus", name: "Qwen3.7 Plus", lab: "Alibaba Qwen", providerId: "qwen", inPer1M: 0.4, outPer1M: 1.2, contextK: 1000, openWeights: false, tier: "workhorse" },

  // Z.ai (Zhipu GLM)
  { id: "glm-5.4", openRouterId: "z-ai/glm-5.4", name: "GLM-5.4", lab: "Z.ai (GLM)", providerId: "zai", inPer1M: 1.4, outPer1M: 5.08, contextK: 1000, openWeights: true, tier: "workhorse" },
  { id: "glm-5.3", openRouterId: "z-ai/glm-5.3", name: "GLM-5.3", lab: "Z.ai (GLM)", providerId: "zai", inPer1M: 1.2, outPer1M: 4.0, contextK: 1000, openWeights: true, tier: "workhorse" },
  { id: "glm-5-flash", openRouterId: "z-ai/glm-5-flash", name: "GLM-5 Flash", lab: "Z.ai (GLM)", providerId: "zai", inPer1M: 0.05, outPer1M: 0.2, contextK: 1000, openWeights: true, tier: "economy" },

  // Moonshot AI (Kimi)
  { id: "kimi-k3.1-pro", openRouterId: "moonshotai/kimi-k3.1-pro", name: "Kimi K3.1 Pro", lab: "Moonshot Kimi", providerId: "moonshot", inPer1M: 0.23, outPer1M: 8.0, contextK: 1000, openWeights: true, tier: "workhorse" },
  { id: "kimi-k3", openRouterId: "moonshotai/kimi-k3", name: "Kimi K3", lab: "Moonshot Kimi", providerId: "moonshot", inPer1M: 0.2, outPer1M: 2.5, contextK: 1000, openWeights: true, tier: "economy" },

  // MiniMax
  { id: "minimax-m4", openRouterId: "minimax/minimax-m4", name: "MiniMax M4", lab: "MiniMax", providerId: "minimax", inPer1M: 1.2, outPer1M: 3.1, contextK: 1000, openWeights: true, tier: "workhorse" },
  { id: "minimax-m3.1-flash", openRouterId: "minimax/minimax-m3.1-flash", name: "MiniMax M3.1 Flash", lab: "MiniMax", providerId: "minimax", inPer1M: 0.3, outPer1M: 1.2, contextK: 1000, openWeights: true, tier: "economy" },

  // NVIDIA Nemotron
  { id: "nemotron-3-ultra", openRouterId: "nvidia/nemotron-3-ultra", name: "Nemotron 3 Ultra", lab: "NVIDIA", providerId: "fireworks", inPer1M: 0.3, outPer1M: 0.9, contextK: 1000, openWeights: true, tier: "workhorse" },
  { id: "nemotron-3.5-lightning", openRouterId: "nvidia/nemotron-3.5-lightning", name: "Nemotron 3.5 Lightning (30B)", lab: "NVIDIA", providerId: "fireworks", inPer1M: 0.03, outPer1M: 0.15, contextK: 1000, openWeights: true, tier: "economy" },

  // Cohere & Amazon Nova
  { id: "command-a-plus", openRouterId: "cohere/command-a-plus", name: "Cohere Command A+", lab: "Cohere", providerId: "cohere", inPer1M: 0.15, outPer1M: 0.6, contextK: 256, openWeights: true, tier: "economy" },
  { id: "nova-pro", openRouterId: "amazon/nova-pro", name: "Amazon Nova Pro", lab: "Amazon Nova", providerId: "openrouter", inPer1M: 0.8, outPer1M: 3.2, contextK: 300, openWeights: false, tier: "workhorse" },
  { id: "nova-2-lite", openRouterId: "amazon/nova-2-lite", name: "Amazon Nova 2 Lite", lab: "Amazon Nova", providerId: "openrouter", inPer1M: 0.3, outPer1M: 1.2, contextK: 1000, openWeights: false, tier: "economy" },
  { id: "nova-micro", openRouterId: "amazon/nova-micro", name: "Amazon Nova Micro", lab: "Amazon Nova", providerId: "openrouter", inPer1M: 0.035, outPer1M: 0.14, contextK: 128, openWeights: false, tier: "economy" },

  // Self-Hosted Local Open Weights
  { id: "qwen3-32b-awq", openRouterId: "Qwen/Qwen3-32B-AWQ", name: "Self-Hosted Qwen3-32B 4-bit AWQ", lab: "Self-Hosted (vLLM/Ollama)", providerId: "vllm", inPer1M: 0.06, outPer1M: 0.12, contextK: 128, openWeights: true, tier: "economy" },
];

export const BROWSER_PROVIDER_PRESETS: BrowserProviderPreset[] = [
  {
    id: "openrouter",
    label: "OpenRouter (45+ Models: Claude 5.6, GPT-6.3, Gemini 4, Kimi, GLM)",
    endpoint: "https://openrouter.ai/api/v1",
    defaultBase: "anthropic/claude-opus-5.6",
    defaultCand: "meta-llama/muse-ember-1.1",
    needsKey: true,
  },
  {
    id: "openai",
    label: "OpenAI (GPT-6.3 Astra / Sol / Luna / 4.1)",
    endpoint: "https://api.openai.com/v1",
    defaultBase: "gpt-6.2-sol",
    defaultCand: "gpt-6-luna",
    needsKey: true,
  },
  {
    id: "gemini",
    label: "Google Gemini (Gemini 4 Carbon / Neon / 3.8 Flash)",
    endpoint: "https://generativelanguage.googleapis.com/v1beta/openai",
    defaultBase: "gemini-4-neon",
    defaultCand: "gemini-3.8-flash",
    needsKey: true,
  },
  {
    id: "xai",
    label: "xAI (Grok 4.7 / 4.20 / 3 Mini)",
    endpoint: "https://api.x.ai/v1",
    defaultBase: "grok-4.7",
    defaultCand: "grok-3-mini",
    needsKey: true,
  },
  {
    id: "deepseek",
    label: "DeepSeek (V4 Pro / V4.1 Flash / R1)",
    endpoint: "https://api.deepseek.com/v1",
    defaultBase: "deepseek-v4-pro",
    defaultCand: "deepseek-flash",
    needsKey: true,
  },
  {
    id: "mistral",
    label: "Mistral AI (Large 4 / Small 4 / 5 Flash / Nano)",
    endpoint: "https://api.mistral.ai/v1",
    defaultBase: "mistral-large-4",
    defaultCand: "mistral-5-flash",
    needsKey: true,
  },
  {
    id: "qwen",
    label: "Alibaba Qwen (Qwen4-Max / Qwen4-Flash / 3.7-Plus)",
    endpoint: "https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
    defaultBase: "qwen4-max",
    defaultCand: "qwen4-flash",
    needsKey: true,
  },
  {
    id: "moonshot",
    label: "Moonshot AI (Kimi K3.1 Pro / Kimi K3)",
    endpoint: "https://api.moonshot.ai/v1",
    defaultBase: "kimi-k3.1-pro",
    defaultCand: "kimi-k3",
    needsKey: true,
  },
  {
    id: "zai",
    label: "Z.ai / Zhipu (GLM-5.4 / GLM-5.3 / GLM-5 Flash)",
    endpoint: "https://api.z.ai/api/paas/v4",
    defaultBase: "glm-5.4",
    defaultCand: "glm-5-flash",
    needsKey: true,
  },
  {
    id: "minimax",
    label: "MiniMax (M4 / M3.1 Flash / M3)",
    endpoint: "https://api.minimax.io/v1",
    defaultBase: "minimax-m4",
    defaultCand: "minimax-m3.1-flash",
    needsKey: true,
  },
  {
    id: "cohere",
    label: "Cohere (Command A+ / Command A)",
    endpoint: "https://api.cohere.ai/compatibility/v1",
    defaultBase: "command-a-plus",
    defaultCand: "command-a",
    needsKey: true,
  },
  {
    id: "fireworks",
    label: "Fireworks AI (Nemotron 3.5 / Qwen4 / DeepSeek)",
    endpoint: "https://api.fireworks.ai/inference/v1",
    defaultBase: "accounts/fireworks/models/nemotron-3-ultra",
    defaultCand: "accounts/fireworks/models/nemotron-3.5-lightning",
    needsKey: true,
  },
  {
    id: "cerebras",
    label: "Cerebras (Ultra-Fast Llama 4 / Qwen / GLM)",
    endpoint: "https://api.cerebras.ai/v1",
    defaultBase: "llama-4-maverick",
    defaultCand: "llama-4-scout",
    needsKey: true,
  },
  {
    id: "groq",
    label: "Groq (Llama 4 Maverick / Scout / 3.3 70B)",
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

const PROVIDER_SUGGESTED_MODELS: Record<string, string[]> = {
  cerebras: ["llama-4-maverick", "llama-4-scout", "llama-3.3-70b-versatile", "qwen3-32b"],
  ollama: ["qwen3:32b", "qwen3:14b", "llama3.3:70b"],
  vllm: ["Qwen/Qwen3-32B", "Qwen/Qwen3-32B-AWQ"],
};

export function suggestedModelsForProvider(providerId: string): string[] {
  if (providerId === "openrouter") {
    return MODELS_CATALOG.filter((m) => m.providerId !== "vllm").map((m) => m.openRouterId);
  }
  if (providerId in PROVIDER_SUGGESTED_MODELS) {
    return PROVIDER_SUGGESTED_MODELS[providerId];
  }
  const exact = MODELS_CATALOG.filter((m) => m.providerId === providerId).map((m) => m.id);
  if (exact.length > 0) return exact;
  return MODELS_CATALOG.map((m) => m.id);
}

export function groupModelsByLab(): Array<{ lab: string; models: CatalogModel[] }> {
  const order: string[] = [];
  const map = new Map<string, CatalogModel[]>();
  for (const m of MODELS_CATALOG) {
    if (!map.has(m.lab)) {
      order.push(m.lab);
      map.set(m.lab, []);
    }
    map.get(m.lab)!.push(m);
  }
  return order.map((lab) => ({ lab, models: map.get(lab)! }));
}
