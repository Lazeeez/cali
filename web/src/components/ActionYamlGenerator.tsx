import React, { useState } from "react";
import { CALI_ACTION } from "../actionRef";
import { Check, Copy, ShieldCheck, Terminal } from "lucide-react";

const PROVIDERS = [
  { id: "openai", label: "OpenAI", baseUrl: "https://api.openai.com/v1", base: "gpt-6.2-sol", cands: "gpt-6.1-terra,gpt-6-luna" },
  { id: "anthropic", label: "Anthropic", baseUrl: "https://api.anthropic.com/v1", base: "claude-opus-4-6", cands: "claude-sonnet-4-6,claude-haiku-4-5" },
  { id: "gemini", label: "Google Gemini", baseUrl: "https://generativelanguage.googleapis.com/v1beta/openai", base: "gemini-2.5-pro", cands: "gemini-2.5-flash" },
  { id: "ollama", label: "Ollama (Local Quant)", baseUrl: "http://127.0.0.1:11434/v1", base: "qwen3:32b", cands: "qwen3:14b-q4_k_m,qwen3:8b-q8_0" },
  { id: "llamacpp", label: "llama.cpp Server", baseUrl: "http://127.0.0.1:8080/v1", base: "qwen3-32b-fp16", cands: "qwen3-32b-q4_k_m" },
  { id: "vllm", label: "vLLM", baseUrl: "http://127.0.0.1:8000/v1", base: "Qwen/Qwen3-32B", cands: "Qwen/Qwen3-32B-AWQ,Qwen/Qwen3-32B-FP8" },
  { id: "sglang", label: "SGLang", baseUrl: "http://127.0.0.1:30000/v1", base: "Qwen/Qwen3-32B", cands: "Qwen/Qwen3-32B-AWQ" },
];

export const ActionYamlGenerator: React.FC = () => {
  const [provider, setProvider] = useState(PROVIDERS[0].id);
  const [contract, setContract] = useState("contracts/billing_ops.yaml");
  const [baseModel, setBaseModel] = useState(PROVIDERS[0].base);
  const [candidates, setCandidates] = useState(PROVIDERS[0].cands);
  const [postComment, setPostComment] = useState(true);
  const [signCert, setSignCert] = useState(true);
  const [copied, setCopied] = useState(false);

  const selected = PROVIDERS.find((p) => p.id === provider) ?? PROVIDERS[0];
  const local = selected.baseUrl.startsWith("http://127.0.0.1:");
  const key = provider.toUpperCase() + "_API_KEY";
  const keyValue = "${{ secrets." + key + (local ? " || 'EMPTY'" : "") + " }}";
  const comment = postComment && !local;
  const localPrices = [baseModel, ...candidates.split(",")].map(s => s.trim()).filter(Boolean)
    .map(s => s + "=0,0").join(";");

  const onProviderChange = (nextId: string) => {
    setProvider(nextId);
    const p = PROVIDERS.find((item) => item.id === nextId);
    if (p) {
      setBaseModel(p.base);
      setCandidates(p.cands);
    }
  };

  const yaml = [
    "name: Cali LLM Migration Gate",
    "",
    "on:",
    ...(local ? [] : [
    "  pull_request:",
    "    paths:",
    `      - ${JSON.stringify(contract)}`,
    '      - "prompts/**"',
    ]),
    "  workflow_dispatch:",
    "",
    "permissions:",
    "  contents: read",
    ...(comment ? ["  pull-requests: write"] : []),
    "",
    "jobs:",
    "  migration-gate:",
    local ? "    runs-on: [self-hosted, linux, cali-local]" : "    runs-on: ubuntu-latest",
    "    steps:",
    "      - uses: actions/checkout@v4",
    ...(local ? [
      "      - name: Check local model server",
      "        env:",
      `          API_KEY: ${keyValue}`,
      "        run: |",
      "          auth=()",
      '          if [[ "$API_KEY" != EMPTY ]]; then auth=(-H "Authorization: Bearer $API_KEY"); fi',
      `          curl -fsS --max-time 10 "\${auth[@]}" ${selected.baseUrl}/models > /dev/null`,
    ] : []),
    "      - name: Run Cali Differential Migration Gate",
    `        uses: ${CALI_ACTION}`,
    "        env:",
    `          ${key}: ${keyValue}`,
    "        with:",
    `          contract: ${JSON.stringify(contract)}`,
    `          provider: "${provider}"`,
    `          base-url: "${selected.baseUrl}"`,
    `          base-model: ${JSON.stringify(baseModel)}`,
    `          candidates: ${JSON.stringify(candidates)}`,
    ...(local ? [`          price: ${JSON.stringify(localPrices)}`] : []),
    '          budget-tokens: "120000"',
    '          max-usd: "0.40"',
    ...(signCert ? ['          signing-key: "${{ secrets.CALI_ED25519_PRIVATE_KEY }}"'] : []),
    ...(comment
      ? [
          '          post-pr-comment: "true"',
          '          github-token: "${{ secrets.GITHUB_TOKEN }}"',
        ]
      : []),
    '          certificate-out: "cali-certificate.calidiff.json"',
    "      - uses: actions/upload-artifact@v4",
    "        if: always()",
    "        with:",
    "          name: cali-migration-certificate",
    "          path: cali-certificate.calidiff.json",
  ].join("\n");

  const copyYaml = async () => {
    try {
      await navigator.clipboard.writeText(yaml);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      /* clipboard blocked */
    }
  };

  return (
    <div className="grid grid-cols-1 gap-7 lg:grid-cols-12">
      <div className="cali-card space-y-5 p-6 sm:p-7 lg:col-span-5">
        <div className="flex items-center gap-2.5 text-base font-bold text-zinc-950 dark:text-white">
          <Terminal className="h-4 w-4 text-blue-600 dark:text-blue-400" />
          Configure GitHub Action Gate
        </div>

        <label className="block space-y-2 text-xs sm:text-sm">
          <span className="font-semibold text-zinc-700 dark:text-zinc-300">Provider Preset</span>
          <select
            value={provider}
            onChange={(e) => onProviderChange(e.target.value)}
            className="cali-input w-full"
          >
            {PROVIDERS.map((p) => (
              <option key={p.id} value={p.id}>
                {p.label}
              </option>
            ))}
          </select>
        </label>

        <label className="block space-y-2 text-xs sm:text-sm">
          <span className="font-semibold text-zinc-700 dark:text-zinc-300">Contract Path</span>
          <input
            type="text"
            value={contract}
            onChange={(e) => setContract(e.target.value)}
            className="cali-input w-full font-mono text-xs sm:text-sm"
          />
        </label>

        <label className="block space-y-2 text-xs sm:text-sm">
          <span className="font-semibold text-zinc-700 dark:text-zinc-300">Baseline Model</span>
          <input
            type="text"
            value={baseModel}
            onChange={(e) => setBaseModel(e.target.value)}
            className="cali-input w-full font-mono text-xs sm:text-sm"
          />
        </label>

        <label className="block space-y-2 text-xs sm:text-sm">
          <span className="font-semibold text-zinc-700 dark:text-zinc-300">Candidate Models (comma-separated)</span>
          <input
            type="text"
            value={candidates}
            onChange={(e) => setCandidates(e.target.value)}
            className="cali-input w-full font-mono text-xs sm:text-sm"
          />
        </label>

        <div className="space-y-3 pt-1 text-xs text-zinc-700 dark:text-zinc-300 sm:text-sm">
          <label className="flex cursor-pointer items-center gap-2.5 py-0.5">
            <input
              type="checkbox"
              disabled={local}
              checked={comment}
              onChange={(e) => setPostComment(e.target.checked)}
              className="h-4 w-4 rounded border-zinc-300"
            />
            Post sticky migration scorecard comment on PRs
          </label>
          {local && (
            <p>Run manually on a trusted Linux runner labeled <code>cali-local</code> with the model server
              already running. Set <code>{key}</code> if required. Local prices assume zero API fees.
              Replace them with measured costs before comparing spend.</p>
          )}
          <label className="flex cursor-pointer items-center gap-2.5 py-0.5">
            <input
              type="checkbox"
              checked={signCert}
              onChange={(e) => setSignCert(e.target.checked)}
              className="h-4 w-4 rounded border-zinc-300"
            />
            Sign <code className="font-mono text-xs">.calidiff.json</code> with Ed25519 (<code className="font-mono text-xs">cali keygen</code>)
          </label>
        </div>

        <div className="rounded-xl border border-emerald-200/80 bg-emerald-50/60 p-4 text-xs leading-relaxed text-emerald-900 dark:border-emerald-500/20 dark:bg-emerald-500/10 dark:text-emerald-200">
          <div className="mb-1 flex items-center gap-1.5 font-semibold">
            <ShieldCheck className="h-4 w-4" /> Signed certificates verify offline
          </div>
          Drop the uploaded artifact into Cali Studio or run{" "}
          <code className="font-mono">cali verify --pubkey cali.pub</code>.
        </div>
      </div>

      <div className="cali-card flex flex-col overflow-hidden lg:col-span-7">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-zinc-200 px-5 py-4 dark:border-zinc-800">
          <span className="font-mono text-xs font-semibold text-zinc-700 dark:text-zinc-300 sm:text-sm">
            .github/workflows/cali-migration-gate.yml
          </span>
          <button
            type="button"
            onClick={copyYaml}
            className="cali-btn-secondary px-4 py-2 text-xs sm:text-sm"
          >
            {copied ? <Check className="h-3.5 w-3.5 text-emerald-600" /> : <Copy className="h-3.5 w-3.5" />}
            {copied ? "Copied YAML" : "Copy Workflow YAML"}
          </button>
        </div>
        <pre className="flex-1 overflow-x-auto bg-zinc-950 p-5 font-mono text-xs leading-relaxed text-zinc-100 sm:p-6 sm:text-[13px]">
          <code>{yaml}</code>
        </pre>
      </div>
    </div>
  );
};
