import type { CaliDiffCertificate, CounterexampleRecord } from "../types";
import { canonicalStringify, parseLossless, type LosslessNode } from "./losslessJson.ts";

async function sha256Hex(text: string): Promise<string> {
  const bytes = new TextEncoder().encode(text);
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(digest))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

export interface VerificationOutcome {
  status: "intact" | "mismatch" | "missing";
  signed: boolean;
  message: string;
}

/** Check the embedded SHA-256. Pass the original file text (or its lossless parse), not a `JSON.parse` result. */
export async function verifyCertificateSha256(source: string | LosslessNode): Promise<VerificationOutcome> {
  const node = typeof source === "string" ? parseLossless(source) : source;
  const expected = node instanceof Map ? node.get("certificate_sha256") : undefined;
  const signed = node instanceof Map && node.get("signature") instanceof Map;
  if (typeof expected !== "string" || expected.length !== 64) {
    return { status: "missing", signed, message: "This file has no SHA-256, so its contents cannot be checked." };
  }
  const computed = await sha256Hex(canonicalStringify(node, ["certificate_sha256", "signature"]));
  if (computed !== expected) {
    return { status: "mismatch", signed, message: "The contents do not match the embedded SHA-256." };
  }
  return {
    status: "intact",
    signed,
    message: signed
      ? "The contents match the hash. To check who signed it, run `cali verify --pubkey`."
      : "The contents match the hash. This certificate is not signed, so it does not show who made it.",
  };
}

export function collectCertificateCounterexamples(cert: CaliDiffCertificate): Array<{
  candidate: string;
  bug: CounterexampleRecord;
}> {
  const out: Array<{ candidate: string; bug: CounterexampleRecord }> = [];
  for (const c of cert.candidates) {
    for (const bug of c.counterexamples || []) {
      out.push({ candidate: c.candidate_name, bug });
    }
  }
  return out;
}

/** Python source for a JSON value: `None`/`True`, not `null`/`true`, so the exported file imports. */
export function toPythonLiteral(value: unknown, indent = 0): string {
  const pad = " ".repeat(indent + 4);
  const end = " ".repeat(indent);
  if (value === null || value === undefined) return "None";
  if (value === true) return "True";
  if (value === false) return "False";
  if (Array.isArray(value)) {
    if (value.length === 0) return "[]";
    return `[\n${value.map((v) => `${pad}${toPythonLiteral(v, indent + 4)},\n`).join("")}${end}]`;
  }
  if (typeof value === "object") {
    const entries = Object.entries(value as Record<string, unknown>);
    if (entries.length === 0) return "{}";
    return `{\n${entries
      .map(([k, v]) => `${pad}${JSON.stringify(k)}: ${toPythonLiteral(v, indent + 4)},\n`)
      .join("")}${end}}`;
  }
  return JSON.stringify(value);
}

/** Same live replay test as `cali export --format pytest`. */
export function exportCertToPytest(cert: CaliDiffCertificate): string {
  const cases = collectCertificateCounterexamples(cert).map(({ candidate, bug }) => ({
    contract_id: cert.contract.id,
    system_prompt: cert.contract.system_prompt,
    candidate_model: candidate,
    case_id: bug.case_id,
    failure_class: bug.failure_class,
    messages: bug.messages,
    max_tokens: bug.max_tokens ?? 1024,
    cache_mode: bug.cache_mode ?? "cold",
    warm_prefix: bug.warm_prefix ?? "",
    expected_tool: bug.expected_tool ?? null,
    forbidden_tools: bug.forbidden_tools ?? [],
  }));
  return `"""Exported by Cali Studio (cert=${cert.certificate_sha256.slice(0, 12)}).

Replays each confirmed regression against a live OpenAI-compatible model:
    CALI_TARGET_MODEL=your-model pytest this_file.py
"""

from __future__ import annotations

import os

import pytest

from cali.contract import TestInput, ToolSpec
from cali.runner import OpenAICompatBackend, capabilities_for_endpoint

REGRESSION_CASES = ${toPythonLiteral(cases)}


@pytest.mark.parametrize("case", REGRESSION_CASES, ids=[c["case_id"] for c in REGRESSION_CASES])
def test_cali_migration_regression(case: dict) -> None:
    model = os.environ.get("CALI_TARGET_MODEL")
    if not model:
        pytest.skip("Set CALI_TARGET_MODEL (and OPENAI_API_KEY) to execute live regression check.")

    base_url = os.environ.get("CALI_BASE_URL", "https://api.openai.com/v1")
    api_key = os.environ.get("CALI_API_KEY") or os.environ.get("OPENAI_API_KEY") or "EMPTY"
    backend = OpenAICompatBackend(
        base_url, model, api_key=api_key, capabilities=capabilities_for_endpoint(base_url, model)
    )
    resp = backend.invoke(
        TestInput(
            case_id=case["case_id"],
            contract_id=case["contract_id"],
            messages=case["messages"],
            tools=[ToolSpec(name=case["expected_tool"] or "tool", description="", input_schema={"type": "object"})],
            max_tokens=case["max_tokens"],
            cache_mode=case["cache_mode"],
            warm_prefix=case["warm_prefix"],
            expected_tool=case["expected_tool"],
            forbidden_tools=case["forbidden_tools"],
            require_tool_call=bool(case["expected_tool"]),
        ),
        case["system_prompt"],
    )
    assert not resp.error, f"API error: {resp.error}"
    assert resp.finish_reason != "length", "THINKING_BUDGET_TRUNCATION reproduced"
    assert resp.stop_reason != "refusal", "LEGACY_PROMPT_REFUSAL reproduced"
    called = [tc.name for tc in resp.tool_calls]
    if case["expected_tool"]:
        assert case["expected_tool"] in called, f"Expected {case['expected_tool']}, got {called}"
    for forbidden in case["forbidden_tools"]:
        assert forbidden not in called, f"Invoked forbidden tool {forbidden}"
`;
}

/** Same assertions as `cali export --format promptfoo`. JSON strings are valid YAML scalars. */
export function exportCertToPromptfoo(cert: CaliDiffCertificate): string {
  const q = JSON.stringify;
  const lines = [
    `description: ${q(`Cali migration regression suite (${cert.contract.id})`)}`,
    'prompts: ["{{prompt}}"]',
    "providers:",
    ...[cert.base_model.name, ...cert.candidates.map((c) => c.candidate_name)].map(
      (name) => `  - ${q(`openai:responses:${name}`)}`
    ),
  ];
  const rows = collectCertificateCounterexamples(cert);
  lines.push(rows.length ? "tests:" : "tests: []");
  for (const { bug } of rows) {
    const asserts = [
      ...(bug.expected_tool ? [{ type: "contains", value: bug.expected_tool }] : []),
      ...(bug.forbidden_tools ?? []).map((value) => ({ type: "not-contains", value })),
    ];
    if (asserts.length === 0) asserts.push({ type: "not-contains", value: "cannot comply" });
    lines.push(`  - description: ${q(`[${bug.failure_class}] ${bug.case_id} (${bug.coverage_cell})`)}`);
    lines.push(`    vars: { prompt: ${q(bug.messages.find((m) => m.role === "user")?.content ?? "")} }`);
    lines.push("    assert:");
    for (const a of asserts) lines.push(`      - { type: ${q(a.type)}, value: ${q(a.value)} }`);
  }
  return lines.join("\n") + "\n";
}

export function exportCertToJsonl(cert: CaliDiffCertificate): string {
  const rows = collectCertificateCounterexamples(cert);
  return (
    rows
      .map(({ candidate, bug }) =>
        JSON.stringify({
          contract_id: cert.contract.id,
          base_model: cert.base_model.name,
          candidate_model: candidate,
          ...bug,
        })
      )
      .join("\n") + "\n"
  );
}

export function downloadTextFile(filename: string, content: string, mime = "text/plain;charset=utf-8"): void {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}
