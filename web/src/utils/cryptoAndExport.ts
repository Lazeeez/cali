import type { CaliDiffCertificate, CounterexampleRecord } from "../types";
import { canonicalStringify, parseLossless, type LosslessNode } from "./losslessJson.ts";

async function sha256Hex(text: string): Promise<string> {
  const bytes = new TextEncoder().encode(text);
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(digest))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

function base64ToBytes(b64: string): Uint8Array<ArrayBuffer> {
  const normalized = b64.replace(/-/g, "+").replace(/_/g, "/").replace(/\s+/g, "");
  const pad = normalized.length % 4 === 0 ? "" : "=".repeat(4 - (normalized.length % 4));
  const raw = atob(normalized + pad);
  const out = new Uint8Array(new ArrayBuffer(raw.length));
  for (let i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
  return out;
}

function pemToSpkiBytes(pem: string): Uint8Array<ArrayBuffer> {
  const stripped = pem
    .replace(/-----BEGIN PUBLIC KEY-----/g, "")
    .replace(/-----END PUBLIC KEY-----/g, "")
    .replace(/\s+/g, "");
  return base64ToBytes(stripped);
}

export interface VerificationOutcome {
  status: "intact" | "mismatch" | "missing" | "error";
  signed: boolean;
  signatureStatus?: "none" | "verified" | "invalid" | "unverified" | "unsupported";
  keyId?: string;
  message: string;
}

/** Check the embedded SHA-256 and optional Ed25519 signature via WebCrypto. */
export async function verifyCertificateSha256(
  source: string | LosslessNode,
  trustedPublicKeyPem?: string
): Promise<VerificationOutcome> {
  const node = typeof source === "string" ? parseLossless(source) : source;
  const expected = node instanceof Map ? node.get("certificate_sha256") : undefined;
  const sigMap = node instanceof Map && node.get("signature") instanceof Map ? (node.get("signature") as Map<string, LosslessNode>) : null;
  const signed = sigMap !== null;
  const keyId = sigMap && typeof sigMap.get("key_id") === "string" ? (sigMap.get("key_id") as string) : undefined;

  if (typeof expected !== "string" || expected.length !== 64) {
    return { status: "missing", signed, signatureStatus: signed ? "unverified" : "none", keyId, message: "This file has no SHA-256, so its contents cannot be checked." };
  }
  const canonical = canonicalStringify(node, ["certificate_sha256", "signature"]);
  const computed = await sha256Hex(canonical);
  if (computed !== expected) {
    return { status: "mismatch", signed, signatureStatus: signed ? "invalid" : "none", keyId, message: "The contents do not match the embedded SHA-256." };
  }
  if (!sigMap) {
    return {
      status: "intact",
      signed: false,
      signatureStatus: "none",
      message: "The contents match the hash. This certificate is not signed, so it does not show who made it.",
    };
  }

  const alg = sigMap.get("algorithm");
  const sigB64 = typeof sigMap.get("value") === "string" ? (sigMap.get("value") as string) : typeof sigMap.get("sig_b64") === "string" ? (sigMap.get("sig_b64") as string) : null;
  const embeddedPub = typeof sigMap.get("public_key_b64") === "string" ? (sigMap.get("public_key_b64") as string) : null;

  if (alg !== "ed25519" || !sigB64) {
    return { status: "mismatch", signed: true, signatureStatus: "invalid", keyId, message: "Malformed Ed25519 signature block." };
  }

  const pem = trustedPublicKeyPem?.trim();
  if (!pem && !embeddedPub) {
    return {
      status: "intact",
      signed: true,
      signatureStatus: "unverified",
      keyId,
      message: "SHA-256 intact. Paste a trusted Ed25519 public key PEM (or run `cali verify --pubkey`) to verify the signer.",
    };
  }

  try {
    const key = pem
      ? await crypto.subtle.importKey("spki", pemToSpkiBytes(pem), "Ed25519", false, ["verify"])
      : await crypto.subtle.importKey("raw", base64ToBytes(embeddedPub!), "Ed25519", false, ["verify"]);
    const valid = await crypto.subtle.verify(
      "Ed25519",
      key,
      base64ToBytes(sigB64),
      new TextEncoder().encode(canonical)
    );
    if (!valid) {
      return {
        status: "mismatch",
        signed: true,
        signatureStatus: "invalid",
        keyId,
        message: "SHA-256 matches, but the Ed25519 signature is INVALID for this key.",
      };
    }
    return {
      status: "intact",
      signed: true,
      signatureStatus: "verified",
      keyId,
      message: pem
        ? `SHA-256 intact & Ed25519 signature verified against your trusted public key (${keyId ?? "key"}).`
        : `SHA-256 intact & Ed25519 signature cryptographically valid (key_id=${keyId ?? "embedded"}). Paste your trusted PEM to pin signer identity.`,
    };
  } catch (err) {
    if (err instanceof DOMException && err.name === "NotSupportedError") {
      return {
        status: "intact",
        signed: true,
        signatureStatus: "unsupported",
        keyId,
        message: "SHA-256 intact. This browser does not support WebCrypto Ed25519; verify with `cali verify --pubkey`.",
      };
    }
    return {
      status: "mismatch",
      signed: true,
      signatureStatus: "invalid",
      keyId,
      message: `Ed25519 verification failed: ${err instanceof Error ? err.message : String(err)}`,
    };
  }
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

function safeDocstringText(value: unknown): string {
  return String(value ?? "")
    .replace(/[\r\n]+/g, " ")
    .replace(/\\/g, "\\\\")
    .replace(/"/g, "'");
}

/** Same live replay test as `cali export --format pytest`. */
export function exportCertToPytest(cert: CaliDiffCertificate): string {
  const contractTools = cert.contract.tools ?? [];
  const cases = collectCertificateCounterexamples(cert).map(({ candidate, bug }) => ({
    contract_id: cert.contract.id,
    system_prompt: cert.contract.system_prompt,
    tool_choice: cert.contract.tool_choice ?? "auto",
    candidate_model: candidate,
    case_id: bug.case_id,
    failure_class: bug.failure_class,
    messages: bug.messages,
    max_tokens: bug.max_tokens ?? 1024,
    cache_mode: bug.cache_mode ?? "cold",
    warm_prefix: bug.warm_prefix ?? "",
    expected_tool: bug.expected_tool ?? null,
    forbidden_tools: bug.forbidden_tools ?? [],
    require_tool_call: bug.require_tool_call ?? Boolean(bug.expected_tool),
    invariants: bug.invariants ?? [],
  }));
  const safeSha = safeDocstringText((cert.certificate_sha256 ?? "").slice(0, 12));
  const safeContractId = safeDocstringText(cert.contract.id);
  return `"""Exported by Cali Studio (cert=${safeSha}) for contract \`${safeContractId}\`.

Replays each confirmed regression against a live OpenAI-compatible model:
    CALI_TARGET_MODEL=your-model pytest this_file.py
"""

from __future__ import annotations

import os

import pytest

from cali.contract import Contract, InvariantSpec, TestInput, ToolSpec
from cali.oracle import check_contract_compliance
from cali.runner import OpenAICompatBackend, capabilities_for_endpoint

CONTRACT_TOOLS = ${toPythonLiteral(contractTools)}

REGRESSION_CASES = ${toPythonLiteral(cases)}


def _build_tools(case: dict) -> list[ToolSpec]:
    if CONTRACT_TOOLS:
        return [
            ToolSpec(
                name=str(t["name"]),
                description=str(t.get("description", "")),
                input_schema=dict(t.get("input_schema") or t.get("inputSchema") or {"type": "object"}),
            )
            for t in CONTRACT_TOOLS
        ]
    names: list[str] = []
    if case.get("expected_tool"):
        names.append(str(case["expected_tool"]))
    for forb in case.get("forbidden_tools") or []:
        if str(forb) not in names:
            names.append(str(forb))
    if not names:
        names.append("tool")
    return [ToolSpec(name=n, description="", input_schema={"type": "object"}) for n in names]


@pytest.mark.parametrize("case", REGRESSION_CASES, ids=[c["case_id"] for c in REGRESSION_CASES])
def test_cali_migration_regression(case: dict) -> None:
    model = os.environ.get("CALI_TARGET_MODEL")
    if not model:
        pytest.skip("Set CALI_TARGET_MODEL (and OPENAI_API_KEY) to execute live regression check.")

    base_url = os.environ.get("CALI_BASE_URL", "https://api.openai.com/v1")
    api_key = os.environ.get("CALI_API_KEY") or os.environ.get("OPENAI_API_KEY") or "EMPTY"
    tools = _build_tools(case)
    invariants = [
        InvariantSpec(
            kind=str(inv["kind"]),
            tool=inv.get("tool"),
            arg=inv.get("arg"),
            value=inv.get("value"),
            description=str(inv.get("description", "")),
        )
        for inv in (case.get("invariants") or [])
        if isinstance(inv, dict) and "kind" in inv
    ]
    contract = Contract(
        id=case["contract_id"],
        name=case["contract_id"],
        domain="exported",
        system_prompt=case.get("system_prompt", ""),
        tools=tools,
        tool_choice=str(case.get("tool_choice", "auto")),
        default_max_tokens=int(case.get("max_tokens", 1024)),
    )
    t_in = TestInput(
        case_id=case["case_id"],
        contract_id=case["contract_id"],
        messages=case["messages"],
        tools=tools,
        tool_choice=contract.tool_choice,
        max_tokens=int(case.get("max_tokens", 1024)),
        cache_mode=str(case.get("cache_mode", "cold")),
        warm_prefix=str(case.get("warm_prefix", "")),
        expected_tool=case.get("expected_tool"),
        forbidden_tools=list(case.get("forbidden_tools") or []),
        require_tool_call=bool(case.get("require_tool_call", bool(case.get("expected_tool")))),
        invariants=invariants,
    )
    with OpenAICompatBackend(
        base_url, model, api_key=api_key, capabilities=capabilities_for_endpoint(base_url, model)
    ) as backend:
        resp = backend.invoke(t_in, case.get("system_prompt", ""))
    assert not resp.error, f"API error: {resp.error}"
    violations = check_contract_compliance(t_in, resp, contract)
    assert violations == [], "; ".join(f"{v.failure_class}: {v.detail}" for v in violations)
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
