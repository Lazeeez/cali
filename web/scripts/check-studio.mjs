// Upload the actual CLI output into a production build and compare the exported cases.
import assert from "node:assert/strict";
import { readFile, writeFile } from "node:fs/promises";
import { resolve } from "node:path";
import { chromium } from "playwright-core";
import { preview } from "vite";

const path = resolve(process.argv[2] ?? "../runs/cali_demo/demo_billing.calidiff.json");
const entry = await readFile("dist/index.html", "utf8");
for (const slug of ["studio", "examples", "benchmarks", "how-it-works", "research"]) {
  assert.equal(await readFile(`dist/${slug}/index.html`, "utf8"), entry, slug);
}
const certificate = JSON.parse(await readFile(path, "utf8"));
const expected = certificate.candidates.flatMap(candidate =>
  candidate.counterexamples.map(bug => ({
    contract_id: certificate.contract.id,
    base_model: certificate.base_model.name,
    candidate_model: candidate.candidate_name,
    ...bug,
  })),
);
assert(expected.length > 0, "Use the synthetic CLI demo with known regressions");
const server = await preview({ preview: { host: "127.0.0.1", port: 0 } });
let browser;
try {
  const origin = "http://127.0.0.1:" + server.httpServer.address().port;
  browser = await chromium.launch({ channel: "chrome" });
  const page = await browser.newPage();
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  await page.route("**/*", route => new URL(route.request().url()).origin === origin
    ? route.continue() : route.abort());
  const response = await page.goto(origin + server.config.base + "studio/");
  assert.equal(response.status(), 200);
  await page.getByText("CI Action YAML", { exact: false }).first().click();
  const provider = page.getByLabel("Provider Preset");
  const templates = {};
  for (const preset of ["openai", "anthropic", "gemini", "llamacpp", "sglang", "ollama", "vllm"]) {
    await provider.selectOption(preset);
    const yaml = await page.locator("pre").filter({ hasText: "migration-gate:" }).innerText();
    assert(yaml.includes(`provider: "${preset}"`));
    assert.match(yaml, /uses: Lazeeez\/cali@[a-f0-9]{40}/);
    templates[preset] = yaml;
  }
  if (process.env.CALI_TEMPLATE_OUTPUT) {
    await writeFile(process.env.CALI_TEMPLATE_OUTPUT, JSON.stringify(templates), "utf8");
  }
  for (const [preset, port] of [["llamacpp", 8080], ["sglang", 30000], ["ollama", 11434], ["vllm", 8000]]) {
    await provider.selectOption(preset);
    const yaml = await page.locator("pre").filter({ hasText: "migration-gate:" }).innerText();
    assert(yaml.includes("self-hosted, linux, cali-local"));
    assert(yaml.includes(`127.0.0.1:${port}/v1/models`));
    assert(yaml.includes(`secrets.${preset.toUpperCase()}_API_KEY`));
    assert(!yaml.includes("pull_request:"));
    assert(!yaml.includes("OPENAI_API_KEY"));
  }
  await provider.selectOption("openai");
  assert((await page.locator("pre").filter({ hasText: "migration-gate:" }).innerText()).includes("pull_request:"));
  await page.getByRole("button", { name: "Inspect Certificate" }).click();
  const input = page.locator('input[type="file"]');
  const upload = (name, obj) => input.setInputFiles({
    name, mimeType: "application/json", buffer: Buffer.from(JSON.stringify(obj)),
  });
  await upload("future.json", { ...certificate, schema_version: "calidiff/v999" });
  await page.getByText("Invalid file:", { exact: false }).waitFor();

  // A changed report must show its actual CLI reduction and lose the intact badge.
  const changed = structuredClone(certificate);
  const withCases = changed.candidates.find(c => c.counterexamples.length);
  changed.candidates = [withCases];
  Object.assign(withCases, {
    covered_cells: 9, active_cells: 9, total_cells: 18, coverage_pct: 100, contract_coverage_pct: 50,
  });
  withCases.counterexamples[0].shrink = {
    enabled: true, original_chars: 100, shrunk_chars: 63, reduction_pct: 37,
    reconfirmed: true, prefix_locked: false,
  };
  await upload("changed.json", changed);
  await page.getByText("50.0% (9/18)", { exact: true }).first().waitFor();
  await page.getByText("Active 100.0% (9/9)", { exact: true }).first().waitFor();
  await page.getByText("ddmin -37% (reconfirmed)", { exact: true }).first().waitFor();
  await page.getByText("The contents do not match", { exact: false }).waitFor();

  // Hold an older invalid read until the newer, valid certificate is on screen.
  await page.evaluate(() => {
    const read = File.prototype.text;
    File.prototype.text = function () {
      if (this.name !== "slow.json") return read.call(this);
      return new Promise(resolve => { window.finishRead = () => resolve("{}"); });
    };
  });
  await upload("slow.json", {});
  await page.waitForFunction(() => typeof window.finishRead === "function");
  await input.setInputFiles(path);
  await page.getByText("sha256=" + certificate.certificate_sha256.slice(0, 24)).waitFor();
  await page.getByText("Hash matches", { exact: true }).waitFor();
  await page.evaluate(() => window.finishRead());

  // A malformed trace must leave the previous, verified report usable for export.
  const invalid = structuredClone(certificate);
  const index = invalid.candidates.findIndex(c => c.counterexamples.length);
  invalid.candidates[index].counterexamples[0].messages = [null];
  await upload("broken-trace.json", invalid);
  const field = `candidates[${index}].counterexamples[0].messages[0]`;
  await page.getByRole("alert").filter({ hasText: field }).waitFor();
  await page.getByText("Hash matches", { exact: true }).waitFor();

  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "JSONL", exact: true }).click();
  const file = await download;
  const lines = (await readFile(await file.path(), "utf8")).trim().split("\n");
  assert.deepEqual(lines.map(line => JSON.parse(line)), expected);
  await input.setInputFiles(path);
  await page.getByRole("alert").waitFor({ state: "hidden" });
  await page.getByText("Hash matches", { exact: true }).waitFor();
  assert.equal(await page.getByText("Invalid file:", { exact: false }).count(), 0);

  // Verify the Model Migration Leaderboard on /examples/ (filtering + View in Studio jump)
  const exResp = await page.goto(origin + server.config.base + "examples/");
  assert.equal(exResp.status(), 200);
  await page.getByText("Model Migration Leaderboard", { exact: true }).waitFor();
  await page.getByRole("tab", { name: "Open-Weight Quantization (Ready)" }).click();
  await page.getByText("Qwen3-32B BF16 → AWQ-INT4 + FP8 KV", { exact: false }).first().waitFor();
  await page.getByRole("tab", { name: "Same-Gen Distillation" }).click();
  await page.getByRole("button", { name: "View in Studio" }).first().click();
  await page.getByText("Hash matches", { exact: true }).waitFor();

  assert.deepEqual(errors, []);
  console.log("Cali Studio round trip & leaderboard check passed for", expected.length, "counterexamples");
} finally {
  await browser?.close();
  await server.close();
}
