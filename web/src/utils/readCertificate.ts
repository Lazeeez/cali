import type { CaliDiffCertificate } from "../types";
import { parseLossless } from "./losslessJson.ts";

// Check the fields Studio renders or replays. Preserve extra fields from the CLI
// and allow older v1 certificates without the optional confirmation details.
type Check = (value: unknown, path: string) => void;

function invalid(path: string, expected: string): never {
  throw new TypeError(`${path} must be ${expected}.`);
}

const text: Check = (value, path) => {
  if (typeof value !== "string") invalid(path, "a string");
};
const number: Check = (value, path) => {
  if (!Number.isFinite(value)) invalid(path, "a finite number");
};
const flag: Check = (value, path) => {
  if (typeof value !== "boolean") invalid(path, "a boolean");
};
const optional = (check: Check): Check => (value, path) => {
  if (value != null) check(value, path);
};
const list = (check: Check): Check => (value, path) => {
  if (!Array.isArray(value)) invalid(path, "an array");
  value.forEach((item, index) => check(item, `${path}[${index}]`));
};
const record = (fields: Record<string, Check>): Check => (value, path) => {
  if (!value || typeof value !== "object" || Array.isArray(value)) invalid(path, "an object");
  for (const [key, check] of Object.entries(fields)) {
    check((value as Record<string, unknown>)[key], path ? `${path}.${key}` : key);
  }
};

const response = record({
  text: optional(text), model_fingerprint: optional(text), finish_reason: optional(text),
  latency_ms: optional(number), completion_tokens: optional(number), reasoning_tokens: optional(number),
  tool_calls: optional(list(record({ name: text }))),
});
const counterexample = record({
  case_id: text, coverage_cell: text, origin_surface: text, mutator: text, failure_class: text,
  detail: text, replicates: number, regressions: number, bh_q_value: number,
  max_tokens: optional(number), expected_tool: optional(text), forbidden_tools: optional(list(text)),
  cache_mode: optional(text), warm_prefix: optional(text), require_tool_call: optional(flag),
  invariants: optional(list(record({ kind: text }))),
  ddmin: optional(record({ reduction_pct: number, reconfirmed: flag })),
  shrink: optional(record({ enabled: flag, reduction_pct: number, reconfirmed: flag })),
  messages: list(record({
    role: text, content: optional(text), name: optional(text),
    tool_calls: optional(list(record({ function: optional(record({ name: text, arguments: text })) }))),
  })),
  response_a: response, response_b: response,
});
const certificate = record({
  schema_version: value => {
    if (value !== "calidiff/v1") invalid("schema_version", "calidiff/v1");
  },
  certificate_sha256: optional(text), decoding_mode: text,
  contract: record({
    id: text, name: text, tool_count: number, system_prompt: text,
    tools: optional(list(record({ name: text }))),
  }),
  base_model: record({ name: text, usd_per_1k_tasks: number }),
  candidates: list(record({
    candidate_name: text, verdict: text, verdict_reasons: optional(list(text)),
    usd_per_1k_tasks: number, usd_spend: number, p95_latency_ms: number, coverage_pct: number,
    contract_coverage_pct: optional(number), covered_cells: optional(number),
    active_cells: optional(number), total_cells: optional(number), pruned_surfaces: optional(list(text)),
    stage1_cases_run: number, confirmed_regression_count: number, regression_rate_ucb95: number,
    confirmed_regression_ucb95: optional(number), e_process_max: number, pareto_optimal: flag,
    counterexamples: list(counterexample),
  })),
});

export function readCertificate(raw: string) {
  const data: unknown = JSON.parse(raw);
  certificate(data, "");
  const cert = data as CaliDiffCertificate;
  const names = new Set<string>();
  for (const [index, candidate] of cert.candidates.entries()) {
    const name = candidate.candidate_name;
    const { covered_cells: covered, active_cells: active, total_cells: total } = candidate;
    if (candidate.contract_coverage_pct != null) {
      if (covered == null || active == null || total == null ||
          ![covered, active, total].every(Number.isSafeInteger) ||
          covered < 0 || covered > active || active > total || total < 1 ||
          Math.abs(100 * covered / total - candidate.contract_coverage_pct) > 0.050001 ||
          Math.abs((active ? 100 * covered / active : 0) - candidate.coverage_pct) > 0.050001) {
        invalid(`candidates[${index}].contract_coverage_pct`, "consistent coverage counts and percentages");
      }
    }
    if (!name.trim() || names.has(name)) invalid(`candidates[${index}].candidate_name`, "nonempty and unique");
    if (candidate.confirmed_regression_count !== candidate.counterexamples.length) {
      invalid(`candidates[${index}].confirmed_regression_count`, "equal to the number of counterexamples");
    }
    names.add(name);
  }
  // Check for repeated JSON keys before exposing the parsed values. Keep the
  // original numeric tokens for verification, even for whole-number floats.
  return { cert, source: parseLossless(raw) };
}
