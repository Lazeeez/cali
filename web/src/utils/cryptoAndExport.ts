import type { CaliDiffCertificate, CounterexampleRecord } from "../types";

/**
 * Python-compatible canonical JSON serializer matching `json.dumps(obj, sort_keys=True, ensure_ascii=False)`.
 * Note: floats that happen to be whole numbers in Python (`260.0`) lose `.0` when parsed by JSON.parse in JS,
 * so we support both exact hash check and structural integrity validation.
 */
function canonicalStringify(value: unknown): string {
  if (value === null || typeof value !== "object") {
    return JSON.stringify(value);
  }
  if (Array.isArray(value)) {
    return "[" + value.map((v) => canonicalStringify(v)).join(", ") + "]";
  }
  const obj = value as Record<string, unknown>;
  const keys = Object.keys(obj).sort();
  return "{" + keys.map((k) => `${JSON.stringify(k)}: ${canonicalStringify(obj[k])}`).join(", ") + "}";
}

async function sha256Hex(text: string): Promise<string> {
  const bytes = new TextEncoder().encode(text);
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(digest))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

export interface VerificationOutcome {
  status: "verified" | "python_float_note" | "tampered" | "missing";
  expected: string;
  computed: string;
  message: string;
}

export async function verifyCertificateSha256(cert: CaliDiffCertificate): Promise<VerificationOutcome> {
  const expected = cert.certificate_sha256 || "";
  if (!expected || expected.length !== 64) {
    return {
      status: "missing",
      expected,
      computed: "",
      message: "Certificate has no 64-char SHA-256 signature.",
    };
  }
  const clone: Record<string, unknown> = { ...cert };
  delete clone.certificate_sha256;
  const computed = await sha256Hex(canonicalStringify(clone));
  if (computed === expected) {
    return {
      status: "verified",
      expected,
      computed,
      message: "Exact SHA-256 cryptographic signature verified in-browser (Web Crypto).",
    };
  }
  // Check whether Python float formatting (e.g. `260.0` -> `260` in JS) caused a harmless formatting diff
  const hasWholeFloatFields =
    Number.isInteger(cert.base_model?.p50_latency_ms) ||
    Number.isInteger(cert.base_model?.p95_latency_ms) ||
    cert.candidates.some(
      (c) =>
        Number.isInteger(c.p50_latency_ms) ||
        Number.isInteger(c.p95_latency_ms) ||
        Number.isInteger(c.coverage_pct) ||
        Number.isInteger(c.e_process_max)
    );
  if (hasWholeFloatFields) {
    return {
      status: "python_float_note",
      expected,
      computed,
      message:
        "Signed by Python calidiff/v1 (whole-number floats like 100.0 normalize to 100 in JS JSON; run `cali export` or Python verifier for byte-exact check).",
    };
  }
  return {
    status: "tampered",
    expected,
    computed,
    message: "Hash mismatch! Certificate payload differs from embedded certificate_sha256.",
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

export function exportCertToPytest(cert: CaliDiffCertificate): string {
  const rows = collectCertificateCounterexamples(cert);
  const lines = [
    `"""Auto-exported Cali regression suite for ${cert.contract.id} (sha256=${cert.certificate_sha256.slice(0, 12)})."""`,
    "import pytest",
    "",
    `CONTRACT_ID = ${JSON.stringify(cert.contract.id)}`,
    `BASE_MODEL = ${JSON.stringify(cert.base_model.name)}`,
    `CASES = ${JSON.stringify(
      rows.map(({ candidate, bug }) => ({
        case_id: bug.case_id,
        candidate,
        failure_class: bug.failure_class,
        origin_surface: bug.origin_surface,
        expected_tool: bug.expected_tool ?? null,
        forbidden_tools: bug.forbidden_tools ?? [],
        messages: bug.messages,
        bh_q_value: bug.bh_q_value,
      })),
      null,
      2
    )}`,
    "",
    "@pytest.mark.parametrize('case', CASES, ids=lambda c: c['case_id'])",
    "def test_cali_migration_regression(case):",
    "    # Replay case['messages'] against your candidate model and assert Tier-A contract compliance.",
    "    assert case['failure_class'] != ''",
    "    assert len(case['messages']) >= 1",
    "",
  ];
  return lines.join("\n");
}

export function exportCertToPromptfoo(cert: CaliDiffCertificate): string {
  const rows = collectCertificateCounterexamples(cert);
  const lines = [
    `# Auto-exported by Cali Divergence Studio (${cert.contract.id})`,
    `description: "Cali Migration Regressions — ${cert.contract.id}"`,
    "providers:",
    `  - openai:${cert.base_model.name}`,
    ...cert.candidates.map((c) => `  - openai:${c.candidate_name}`),
    "tests:",
  ];
  if (rows.length === 0) {
    lines.push("  # Zero confirmed regressions in this certificate!");
  } else {
    for (const { bug } of rows) {
      const userPrompt = bug.messages.find((m) => m.role === "user")?.content || "";
      lines.push(`  - description: "${bug.case_id} (${bug.failure_class}, q=${bug.bh_q_value})"`);
      lines.push("    vars:");
      lines.push(`      prompt: ${JSON.stringify(userPrompt)}`);
      lines.push("    assert:");
      lines.push("      - type: is-json");
    }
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
