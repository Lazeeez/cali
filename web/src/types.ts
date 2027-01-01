export interface ToolCallObj {
  name: string;
  arguments: Record<string, unknown>;
  parse_error?: string | null;
}

export interface CompactModelResponse {
  text?: string;
  tool_calls?: ToolCallObj[];
  finish_reason?: string;
  stop_reason?: string | null;
  refusal_category?: string | null;
  prompt_tokens?: number;
  completion_tokens?: number;
  reasoning_tokens?: number;
  latency_ms?: number;
  model_fingerprint?: string;
  error?: string | null;
}

export interface ChatMessage {
  role: string;
  content?: string;
  name?: string;
  tool_call_id?: string;
  tool_calls?: Array<{
    id?: string;
    type?: string;
    function?: { name: string; arguments: string };
  }>;
}

export interface DdminInfo {
  original_chars: number;
  shrunk_chars: number;
  reduction_pct: number;
  reconfirmed: boolean;
  prefix_locked: boolean;
}

export interface ContractToolSpec {
  name: string;
  description?: string;
  input_schema?: Record<string, unknown>;
  inputSchema?: Record<string, unknown>;
}

export interface InvariantRecord {
  kind: string;
  tool?: string | null;
  arg?: string | null;
  value?: unknown;
  description?: string;
}

export interface CounterexampleRecord {
  regime?: string;
  base_model?: string;
  cand_model?: string;
  method?: string;
  contract_id?: string;
  case_id: string;
  coverage_cell: string;
  origin_surface: string;
  mutator: string;
  failure_class: string;
  detail: string;
  replicates: number;
  regressions: number;
  leapfrogs?: number;
  p_value: number;
  bh_q_value: number;
  max_tokens?: number;
  cache_mode?: string;
  warm_prefix?: string;
  expected_tool?: string | null;
  forbidden_tools?: string[];
  require_tool_call?: boolean;
  invariants?: InvariantRecord[];
  messages: ChatMessage[];
  response_a: CompactModelResponse;
  response_b: CompactModelResponse;
  shrink?: (DdminInfo & { enabled: boolean }) | null;
  ddmin?: DdminInfo | null;
}

export interface CandidateSweepResult {
  candidate_name: string;
  echoed_fingerprints: string[];
  total_tokens: number;
  generator_tokens: number;
  discovery_tokens: number;
  confirmation_tokens: number;
  shrink_tokens: number;
  usd_spend: number;
  usd_per_1k_tasks: number;
  p50_latency_ms: number;
  p95_latency_ms: number;
  stage1_cases_run: number;
  stage1_hits: number;
  coverage_pct: number;
  contract_coverage_pct?: number;
  covered_cells?: number;
  active_cells?: number;
  total_cells?: number;
  pruned_surfaces?: string[];
  api_errors: number;
  confirmed_regression_count: number;
  confirmed_by_class: Record<string, number>;
  confirmed_regression_ucb95?: number;
  regression_rate_ucb95: number;
  mde_80pct: number;
  e_process_max: number;
  e_process_rejected: boolean;
  pareto_optimal: boolean;
  verdict: string;
  valid_cases?: number;
  verdict_reasons?: string[];
  counterexamples: CounterexampleRecord[];
}

export interface CaliDiffCertificate {
  schema_version: string;
  created_at_utc: string;
  decoding_mode: string;
  contract: {
    id: string;
    name: string;
    domain: string;
    source_sha256: string;
    tool_count: number;
    tool_choice?: string;
    tools?: ContractToolSpec[];
    system_prompt: string;
    preflight_findings: Array<{ code: string; severity: string; message: string }>;
  };
  base_model: {
    name: string;
    echoed_fingerprints: string[];
    usd_per_1k_tasks: number;
    p50_latency_ms: number;
    p95_latency_ms: number;
  };
  candidates: CandidateSweepResult[];
  certificate_sha256: string;
}

export interface MethodSummary {
  method: string;
  total_tokens: number;
  generator_tokens: number;
  discovery_tokens: number;
  confirmation_tokens: number;
  shrink_tokens: number;
  total_usd: number;
  confirmed_total: number;
  confirmed_functional: number;
  confirmed_sla: number;
  confirmed_prose: number;
  confirmed_non_prose: number;
  distinct_failure_classes: number;
  bugs_per_100k_tokens: number;
  bugs_per_usd: number;
  mean_coverage_pct: number;
  futility_aborted_total: number;
  api_errors_total: number;
  by_failure_class: Record<string, number>;
}

export interface PairwiseStat {
  metric: string;
  reference: string;
  baseline: string;
  n_contracts: number;
  ref_total: number;
  base_total: number;
  mean_diff: number;
  ci95_low: number;
  ci95_high: number;
  wilcoxon_p: number;
  holm_p: number;
}

export interface RegimeAnalysis {
  regime_label: string;
  base_model: string;
  cand_model: string;
  decoding_mode: string;
  budget_tokens_per_contract: number;
  n_contracts: number;
  summaries: MethodSummary[];
  pairwise: PairwiseStat[];
  contracts_flagged_count: Record<string, number>;
  union_cali_contracts_count: number;
  union_cali_contracts: string[];
  rq4_shrink: {
    method: string;
    bugs_shrunk: number;
    reconfirmed_count: number;
    prefix_locked_count: number;
    mean_reduction_pct: number;
    reconfirm_rate_pct: number;
    total_shrink_tokens: number;
  } | null;
  non_prose_bugs: CounterexampleRecord[];
  cali_bugs: CounterexampleRecord[];
  prose_only_bugs: CounterexampleRecord[];
}

export interface NullFdrReport {
  mode: string;
  model: string;
  decoding_mode: string;
  confirm_k: number;
  fdr_alpha: number;
  contracts_tested: number;
  total_stage1_cases: number;
  naive_n1_false_alarms: number;
  naive_n1_false_alarm_rate: number;
  cali_confirmed_false_positives: number;
  cali_empirical_fdr: number;
  deduped_candidates_tested: number;
  futility_aborted: number;
  actual_confirm_tokens: number;
  est_fixed_k50_confirm_tokens: number;
  confirm_savings_vs_k50_pct: number;
  total_usd: number;
  per_contract?: Array<{
    contract_id?: string;
    coverage_pct?: number;
  }>;
}

export interface MigBenchContractMeta {
  id: string;
  name: string;
  domain: string;
  tool_count: number;
  seed_count: number;
  tags: string[];
  filename: string;
}

export interface ObservatoryData {
  generated_from: string;
  migbench: {
    splits: {
      dev: MigBenchContractMeta[];
      test: MigBenchContractMeta[];
    };
    manifests: Record<string, { benchmark?: string; contract_count?: number; contracts?: Record<string, string> }>;
  };
  regimes: RegimeAnalysis[];
  rq2_null_fdr: NullFdrReport | null;
  featured_counterexamples: CounterexampleRecord[];
  sample_certificates: CaliDiffCertificate[];
}
