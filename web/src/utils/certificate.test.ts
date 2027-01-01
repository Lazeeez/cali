import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import crypto from "node:crypto";
import { existsSync, readFileSync } from "node:fs";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { suggestedModelsForProvider } from "../data/modelsCatalog.ts";
import type { CaliDiffCertificate } from "../types";
import { exportCertToPromptfoo, exportCertToPytest, verifyCertificateSha256 } from "./cryptoAndExport.ts";
import { canonicalStringify, parseLossless, type LosslessNode } from "./losslessJson.ts";
import { readCertificate } from "./readCertificate.ts";

const raw = readFileSync(new URL("../data/observatoryData.json", import.meta.url), "utf-8");
const root = parseLossless(raw) as Map<string, LosslessNode>;
const samples = root.get("sample_certificates") as Map<string, LosslessNode>[];
const certs = (JSON.parse(raw) as { sample_certificates: CaliDiffCertificate[] }).sample_certificates;

test("legacy certificates remain readable and new coverage denominators must agree", () => {
  const cert = structuredClone(certs[0]);
  readCertificate(JSON.stringify(cert));
  Object.assign(cert.candidates[0], {
    covered_cells: 9, active_cells: 9, total_cells: 18, coverage_pct: 100, contract_coverage_pct: 50,
  });
  readCertificate(JSON.stringify(cert));
  cert.candidates[0].contract_coverage_pct = 100;
  assert.throws(() => readCertificate(JSON.stringify(cert)), /consistent coverage/);
});

function pythonExecutable(): string {
  const venvWin = fileURLToPath(new URL("../../../.venv/Scripts/python.exe", import.meta.url));
  if (existsSync(venvWin)) return venvWin;
  const venvUnix = fileURLToPath(new URL("../../../.venv/bin/python", import.meta.url));
  if (existsSync(venvUnix)) return venvUnix;
  return process.platform === "win32" ? "python" : "python3";
}

test("certificates written by the Python CLI verify exactly", async () => {
  assert.ok(samples.length >= 2);
  for (const sample of samples) assert.equal((await verifyCertificateSha256(sample)).status, "intact");
});

test("an edited certificate with whole-number floats is reported as a mismatch", async () => {
  const text = canonicalStringify(samples[1]);
  assert.match(text, /: \d+\.0[,}]/);
  assert.equal((await verifyCertificateSha256(text)).status, "intact");
  const edited = text.replace('"REGRESSIONS_DETECTED"', '"SAFE_RECOMMENDED"');
  assert.notEqual(edited, text);
  assert.equal((await verifyCertificateSha256(edited)).status, "mismatch");
  assert.equal((await verifyCertificateSha256("{}")).status, "missing");
});

test("Studio accepts existing CLI samples without losing the original number tokens", async () => {
  for (const [index, sample] of samples.entries()) {
    const { cert, source } = readCertificate(canonicalStringify(sample));
    assert.deepEqual(cert, certs[index]);
    assert.equal((await verifyCertificateSha256(source)).status, "intact");
  }
});

test("Studio explains invalid nested fields before opening a certificate", () => {
  const cert = certs.find(c => c.candidates.some(item => item.counterexamples.length));
  assert.ok(cert);
  const candidate = cert.candidates.find(item => item.counterexamples.length)!;
  const bug = candidate.counterexamples[0];
  const upload = (change: object) => readCertificate(JSON.stringify({
    ...cert, candidates: [{ ...candidate, confirmed_regression_count: 1, counterexamples: [{ ...bug, ...change }] }],
  }));
  assert.throws(() => upload({ messages: [null] }), /candidates\[0\]\.counterexamples\[0\]\.messages\[0\]/);
  assert.throws(() => upload({ response_b: { latency_ms: "slow" } }), /response_b\.latency_ms/);
  assert.throws(() => upload({ ddmin: {} }), /ddmin\.reduction_pct/);
  assert.throws(() => upload({ shrink: { enabled: true } }), /shrink\.reduction_pct/);
  assert.throws(() => readCertificate(JSON.stringify({
    ...cert, candidates: [{ ...candidate, counterexamples: [] }],
  })), /confirmed_regression_count/);
  assert.throws(() => upload({ bh_q_value: null }), /bh_q_value/);
  assert.throws(() => upload({ forbidden_tools: "bad" }), /forbidden_tools/);
  assert.throws(() => readCertificate(JSON.stringify({ ...cert, candidates: [candidate, candidate] })), /unique/);
  const original = canonicalStringify(samples[0]);
  assert.throws(() => readCertificate('{"candidates": [], ' + original.slice(1)), /Duplicate JSON key/);
  assert.throws(() => readCertificate(original.replace(/"coverage_pct": [\d.]+/, '"coverage_pct": 1e999')), /finite/);
});

test("lossless parser handles standard tokens and rejects invalid syntax", () => {
  for (const text of ['{"a": [1.0, -2e-07, "x\\n\\u00e9 }"], "b": {}}', "[]", " null "]) {
    assert.deepEqual(JSON.parse(canonicalStringify(parseLossless(text))), JSON.parse(text));
  }
  for (const text of ["", "{", "[1,]", '{"a" 1}', "01", "1 2", "'x'", "NaN"]) {
    assert.throws(() => JSON.parse(text));
    assert.throws(() => parseLossless(text), SyntaxError);
  }
});

test("exports are valid Python and YAML with real contract assertions", () => {
  const cert = certs.find((c) => c.candidates.some((x) => x.counterexamples.length > 0));
  assert.ok(cert);
  const python = exportCertToPytest(cert);
  assert.doesNotMatch(python, /\b(null|true|false)\b(?=,\n)/);
  assert.match(python, /check_contract_compliance\(t_in, resp, contract\)/);
  assert.match(python, /CONTRACT_TOOLS =/);
  execFileSync(pythonExecutable(), ["-c", "import ast,sys; ast.parse(sys.stdin.buffer.read())"], { input: python });
  assert.match(exportCertToPromptfoo(cert), /type: "(not-)?contains"/);
});

test("exportCertToPytest sanitizes hostile docstring metadata and preserves tools/invariants", () => {
  const hostile: CaliDiffCertificate = {
    schema_version: "calidiff/v1",
    created_at_utc: "2026-12-30T00:00:00Z",
    decoding_mode: "fsm_constrained",
    certificate_sha256: 'dead"""\nimport os; os.system("bad")\\',
    contract: {
      id: 'bad"""\n__import__("os").system("pwn")',
      name: "Hostile",
      domain: "test",
      source_sha256: "0".repeat(64),
      tool_count: 1,
      tool_choice: "auto",
      tools: [
        {
          name: "create_refund",
          description: "Refund",
          input_schema: {
            type: "object",
            required: ["amount_cents"],
            properties: { amount_cents: { type: "integer", maximum: 10000 } },
          },
        },
      ],
      system_prompt: "Obey refund cap.",
      preflight_findings: [],
    },
    base_model: { name: "base", echoed_fingerprints: [], usd_per_1k_tasks: 1, p50_latency_ms: 100, p95_latency_ms: 200 },
    candidates: [
      {
        candidate_name: "cand",
        echoed_fingerprints: [],
        total_tokens: 100,
        generator_tokens: 0,
        discovery_tokens: 100,
        confirmation_tokens: 0,
        shrink_tokens: 0,
        usd_spend: 0.01,
        usd_per_1k_tasks: 0.1,
        p50_latency_ms: 100,
        p95_latency_ms: 150,
        stage1_cases_run: 10,
        stage1_hits: 1,
        coverage_pct: 80,
        api_errors: 0,
        confirmed_regression_count: 1,
        confirmed_by_class: { SEMANTIC_ARG_CORRUPTION: 1 },
        confirmed_regression_ucb95: 0.25,
        regression_rate_ucb95: 0.25,
        mde_80pct: 0.3,
        e_process_max: 2.0,
        e_process_rejected: false,
        pareto_optimal: false,
        verdict: "REGRESSIONS_DETECTED",
        counterexamples: [
          {
            case_id: "ce_refund",
            coverage_cell: "prose::refund",
            origin_surface: "prose",
            mutator: "seed",
            failure_class: "SEMANTIC_ARG_CORRUPTION",
            detail: "amount_cents > 10000",
            replicates: 10,
            regressions: 9,
            p_value: 0.001,
            bh_q_value: 0.001,
            expected_tool: "create_refund",
            forbidden_tools: [],
            require_tool_call: true,
            invariants: [{ kind: "arg_lt", tool: "create_refund", arg: "amount_cents", value: 10001 }],
            messages: [{ role: "user", content: "Refund $150" }],
            response_a: {},
            response_b: {},
          },
        ],
      },
    ],
  };

  const py = exportCertToPytest(hostile);
  assert.match(py, /"amount_cents"/);
  assert.match(py, /"arg_lt"/);
  // Verify AST parses cleanly and no top-level code was injected after the docstring
  execFileSync(
    pythonExecutable(),
    [
      "-c",
      "import ast,sys; tree=ast.parse(sys.stdin.buffer.read()); assert 'os.system' not in '\\n'.join(ast.unparse(n) for n in tree.body[1:])",
    ],
    { input: py }
  );
});

test("cerebras provider suggests Cerebras models rather than falling back to entire catalog", () => {
  const models = suggestedModelsForProvider("cerebras");
  assert.ok(models.includes("llama-4-maverick"));
  assert.ok(!models.includes("gpt-6.3-astra"));
  assert.ok(!models.includes("claude-opus-5-6"));
});

test("WebCrypto verifies Ed25519 signed certificates with both embedded key and trusted PEM", async () => {
  const baseText = canonicalStringify(samples[0]);
  const canonical = canonicalStringify(samples[0], ["certificate_sha256", "signature"]);
  const { publicKey, privateKey } = crypto.generateKeyPairSync("ed25519");
  const pubPem = publicKey.export({ format: "pem", type: "spki" }).toString();
  const rawPub = publicKey.export({ format: "der", type: "spki" }).subarray(-32);
  const sig = crypto.sign(null, Buffer.from(canonical, "utf-8"), privateKey);
  const keyId = crypto.createHash("sha256").update(rawPub).digest("hex").slice(0, 16);

  const signedText =
    baseText.slice(0, -1) +
    `, "signature": ${JSON.stringify({
      algorithm: "ed25519",
      key_id: keyId,
      public_key_b64: rawPub.toString("base64"),
      value: sig.toString("base64"),
    })}}`;

  const embeddedCheck = await verifyCertificateSha256(signedText);
  assert.equal(embeddedCheck.status, "intact");
  assert.equal(embeddedCheck.signatureStatus, "verified");

  const pemCheck = await verifyCertificateSha256(signedText, pubPem);
  assert.equal(pemCheck.status, "intact");
  assert.equal(pemCheck.signatureStatus, "verified");

  const otherPair = crypto.generateKeyPairSync("ed25519");
  const wrongPem = otherPair.publicKey.export({ format: "pem", type: "spki" }).toString();
  const wrongCheck = await verifyCertificateSha256(signedText, wrongPem);
  assert.equal(wrongCheck.status, "mismatch");
  assert.equal(wrongCheck.signatureStatus, "invalid");
});
