export type ThermalState = 'NOMINAL' | 'THROTTLED' | 'TRIPPED';
export type ValidationMode = 'hardened' | 'upstream_baseline' | 'compare';

export interface TelemetryResponse {
  ram_cap_mb: number;
  process_rss_mb: number;
  system_used_mb: number;
  system_total_mb: number;
  headroom_mb: number;
  ram_within_cap: boolean;
  thermal_c: number;
  thermal_warn_c: number;
  thermal_trip_c: number;
  thermal_state: ThermalState;
  sqlite_wal_mode: string;
  sqlite_synchronous: string;
  upstream_baseline_verified: boolean;
  upstream_meta_sha256: string;
}

export interface ContractPreset {
  id: string;
  title: string;
  description: string;
  format: 'json_schema' | 'schema_dsl';
  contract_schema: Record<string, unknown>;
  sample_payload: string;
  adversarial_payload: string;
}

export interface ContractsResponse {
  contracts: ContractPreset[];
}

export interface DiagnosticEntry {
  path: string;
  code: string;
  message: string;
}

export interface HardenedOutcome {
  status: 'PASSED' | 'FAILED' | 'BLOCKED';
  valid: boolean;
  latency_ms: number;
  nodes_visited: number;
  max_depth_seen: number;
  redactions_count: number;
  redacted_classes: string[];
  error_code: string | null;
  diagnostics: DiagnosticEntry[];
  normalized_payload: unknown | null;
}

export interface BaselineOutcome {
  status: 'PASSED' | 'FAILED' | 'CRASHED' | 'SKIPPED';
  valid: boolean;
  latency_ms: number;
  leaked_secrets: boolean;
  error_code: string | null;
  diagnostics: string[];
}

export interface ValidateResponse {
  request_id: string;
  contract_id: string;
  mode: ValidationMode;
  rfc8259_admitted: boolean;
  pickle_blocked: boolean;
  thermal_state: ThermalState;
  hardened: HardenedOutcome | null;
  baseline: BaselineOutcome | null;
}

export interface RedactionSpan {
  secret_class: string;
  start: number;
  end: number;
  length: number;
  replacement: string;
}

export interface RedactResponse {
  redacted_text: string;
  total_redactions: number;
  classes_detected: string[];
  spans: RedactionSpan[];
}

export interface BenchmarksLatestResponse {
  provenance_verified: boolean;
  drift_detected: boolean;
  drifted_files: string[];
  ci_gates_passed: number;
  ci_gates_total: number;
  metrics: {
    tier1_domain_validation?: {
      draft7_total_cases: number;
      hardened_accuracy_pct: number;
      baseline_accuracy_pct: number;
      hardened_p50_ms: number;
      hardened_p95_ms: number;
      hardened_p99_ms: number;
      schemastore_cases: number;
      schemastore_hardened_pass: number;
      schemastore_baseline_pass: number;
      wide_key_220_hardened_ms: number;
      wide_key_220_baseline_ms: number;
      wide_key_speedup_x: number;
    };
    tier2_adversarial_rfc8259?: {
      json_test_suite_y_total: number;
      json_test_suite_y_admitted: number;
      json_test_suite_n_total: number;
      json_test_suite_n_rejected: number;
      rfc8259_reject_rate_pct: number;
      hardened_crashes: number;
      adversarial_total: number;
      adversarial_blocked: number;
      adversarial_block_rate_pct: number;
      baseline_crashes_or_unsafe_accepts: number;
    };
    tier3_redaction_and_guards?: {
      ood_secret_classes: number;
      ood_exact_full_span_hits: number;
      ood_recall_pct: number;
      benign_decoys_tested: number;
      benign_false_positives: number;
      benign_fpr_pct: number;
      hardened_diagnostic_secret_redacted: boolean;
      baseline_diagnostic_leaked_secret: boolean;
      ram_cap_mb: number;
      process_rss_mb: number;
      thermal_80c_fail_closed: boolean;
      sqlite_wal_full_sync: boolean;
    };
    ci_gates?: {
      checks?: Record<string, boolean>;
    };
  };
}

export interface AuditEvent {
  id: number;
  created_at: string;
  request_id: string;
  contract_id: string;
  mode: string;
  status: string;
  error_code: string | null;
  latency_ms: number;
  redactions_count: number;
  diagnostic_preview: string;
}

export interface AuditEventsResponse {
  wal_mode: string;
  synchronous: string;
  total_events: number;
  events: AuditEvent[];
}
