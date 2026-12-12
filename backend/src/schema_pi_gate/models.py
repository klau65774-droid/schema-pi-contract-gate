"""Pydantic v2 models matching docs/API_CONTRACT.md."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class ErrorResponse(BaseModel):
    """Sanitized machine-readable API error."""

    detail: str
    error_code: str


class HealthResponse(BaseModel):
    """Service liveness and guardrail summary."""

    status: Literal["ok"]
    service: str
    version: str
    upstream_commit: str
    thermal_state: Literal["NOMINAL", "THROTTLED", "TRIPPED"]
    ram_within_cap: bool


class TelemetryResponse(BaseModel):
    """Live Raspberry Pi 4B RAM, thermal, SQLite WAL, and baseline integrity status."""

    ram_cap_mb: int
    process_rss_mb: float
    system_used_mb: float
    system_total_mb: float
    headroom_mb: float
    ram_within_cap: bool
    thermal_c: float
    thermal_warn_c: float
    thermal_trip_c: float
    thermal_state: Literal["NOMINAL", "THROTTLED", "TRIPPED"]
    sqlite_wal_mode: str
    sqlite_synchronous: str
    upstream_baseline_verified: bool
    upstream_meta_sha256: str


class ContractPreset(BaseModel):
    """Built-in edge AI validation contract preset."""

    id: str
    title: str
    description: str
    format: Literal["json_schema", "schema_dsl"]
    contract_schema: dict[str, Any]
    sample_payload: str
    adversarial_payload: str


class ContractsResponse(BaseModel):
    """Collection of built-in contract presets."""

    contracts: list[ContractPreset]


class ValidateRequest(BaseModel):
    """Payload validation request."""

    contract_id: str | None = Field(default=None, max_length=128)
    contract_schema: dict[str, Any] | None = None
    payload_text: str = Field(..., min_length=1, max_length=2_097_152)
    mode: Literal["hardened", "upstream_baseline", "compare"] = "compare"
    max_depth: int = Field(default=64, ge=4, le=128)
    max_nodes: int = Field(default=25_000, ge=10, le=100_000)
    redact_diagnostics: bool = Field(
        default=True, description="Credential masking is mandatory in diagnostics."
    )
    record_audit: bool = True


class DiagnosticEntry(BaseModel):
    """Single validation diagnostic entry."""

    path: str
    code: str
    message: str


class HardenedOutcome(BaseModel):
    """Result from the hardened contract validation engine."""

    status: Literal["PASSED", "FAILED", "BLOCKED"]
    valid: bool
    latency_ms: float
    nodes_visited: int
    max_depth_seen: int
    redactions_count: int
    redacted_classes: list[str]
    error_code: str | None = None
    diagnostics: list[DiagnosticEntry]
    normalized_payload: Any | None = None


class BaselineOutcome(BaseModel):
    """Result from the unmodified upstream keleshev/schema baseline."""

    status: Literal["PASSED", "FAILED", "CRASHED", "SKIPPED"]
    valid: bool
    latency_ms: float
    leaked_secrets: bool
    error_code: str | None = None
    diagnostics: list[str]


class ValidateResponse(BaseModel):
    """Combined single-payload validation response."""

    request_id: str
    contract_id: str
    mode: Literal["hardened", "upstream_baseline", "compare"]
    rfc8259_admitted: bool
    pickle_blocked: bool
    thermal_state: Literal["NOMINAL", "THROTTLED", "TRIPPED"]
    hardened: HardenedOutcome | None = None
    baseline: BaselineOutcome | None = None


class BatchValidateRequest(BaseModel):
    """Batch payload validation request."""

    contract_id: str | None = Field(default=None, max_length=128)
    contract_schema: dict[str, Any] | None = None
    payloads: list[str] = Field(..., min_length=1, max_length=500)
    mode: Literal["hardened", "upstream_baseline", "compare"] = "hardened"
    max_depth: int = Field(default=64, ge=4, le=128)
    max_nodes: int = Field(default=25_000, ge=10, le=100_000)


class BatchItemResult(BaseModel):
    """Per-item summary in a batch validation response."""

    index: int
    status: Literal["PASSED", "FAILED", "BLOCKED"]
    latency_ms: float
    redactions_count: int
    error_code: str | None = None


class BatchValidateResponse(BaseModel):
    """Aggregate batch validation response."""

    request_id: str
    total_items: int
    passed_count: int
    failed_count: int
    blocked_count: int
    total_redactions: int
    p50_ms: float
    p95_ms: float
    thermal_state: Literal["NOMINAL", "THROTTLED", "TRIPPED"]
    results: list[BatchItemResult]


class RedactRequest(BaseModel):
    """Direct credential redaction request."""

    text: str = Field(..., max_length=1_048_576)


class RedactionSpan(BaseModel):
    """Exact detected secret span."""

    secret_class: str
    start: int
    end: int
    length: int
    replacement: str


class RedactResponse(BaseModel):
    """Credential redaction output."""

    redacted_text: str
    total_redactions: int
    classes_detected: list[str]
    spans: list[RedactionSpan]


class BenchmarksLatestResponse(BaseModel):
    """Fail-closed benchmark metrics and source provenance status."""

    provenance_verified: bool
    drift_detected: bool
    drifted_files: list[str]
    ci_gates_passed: int
    ci_gates_total: int
    metrics: dict[str, Any]


class AuditEvent(BaseModel):
    """Single SQLite WAL audit trail record."""

    id: int
    created_at: str
    request_id: str
    contract_id: str
    mode: str
    status: str
    error_code: str | None
    latency_ms: float
    redactions_count: int
    diagnostic_preview: str


class AuditEventsResponse(BaseModel):
    """Recent SQLite WAL audit events response."""

    wal_mode: str
    synchronous: str
    total_events: int
    events: list[AuditEvent]
