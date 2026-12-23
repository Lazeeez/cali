import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import type { CaliDiffCertificate } from "../types";
import { exportCertToPromptfoo, exportCertToPytest, verifyCertificateSha256 } from "./cryptoAndExport.ts";
import { canonicalStringify, parseLossless, type LosslessNode } from "./losslessJson.ts";

const raw = readFileSync(new URL("../data/observatoryData.json", import.meta.url), "utf-8");
const root = parseLossless(raw) as Map<string, LosslessNode>;
const samples = root.get("sample_certificates") as Map<string, LosslessNode>[];
const certs = (JSON.parse(raw) as { sample_certificates: CaliDiffCertificate[] }).sample_certificates;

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

test("lossless parser accepts the JSON that JSON.parse accepts and rejects the rest", () => {
  for (const text of ['{"a": [1.0, -2e-07, "x\\n\\u00e9 }"], "b": {}}', "[]", " null "]) {
    assert.deepEqual(JSON.parse(canonicalStringify(parseLossless(text))), JSON.parse(text));
  }
  for (const text of ["", "{", "[1,]", '{"a" 1}', "01", "1 2", "'x'", "NaN"]) {
    assert.throws(() => JSON.parse(text));
    assert.throws(() => parseLossless(text), SyntaxError);
  }
});

test("exports are valid Python and YAML with real assertions", () => {
  const cert = certs.find((c) => c.candidates.some((x) => x.counterexamples.length > 0));
  assert.ok(cert);
  const python = exportCertToPytest(cert);
  assert.doesNotMatch(python, /\b(null|true|false)\b(?=,\n)/);
  assert.match(python, /assert case\["expected_tool"\] in called/);
  const exe = process.platform === "win32" ? "python" : "python3";
  execFileSync(exe, ["-c", "import ast,sys; ast.parse(sys.stdin.buffer.read())"], { input: python });
  assert.match(exportCertToPromptfoo(cert), /type: "(not-)?contains"/);
});
