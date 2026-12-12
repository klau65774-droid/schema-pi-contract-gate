# API Contract — schema-pi-contract-gate

## 1. Architecture & Ports
- **Backend Base URL**: `http://127.0.0.1:8000`
- **Frontend Dev URL**: `http://127.0.0.1:5173` (Vite proxies `/api` and `/health` -> `http://127.0.0.1:8000`)
- **OpenAPI Schema Export**: `backend/docs/openapi.json` (must match live `app.openapi()` byte-for-byte)
- **Runtime**: 100% CPU-local Python 3.12 + FastAPI + SQLite WAL (`synchronous=FULL`), zero GPU, zero Docker, zero Redis, zero external LLM APIs.
- **Target Hardware Budget**: Raspberry Pi 4B (4 GB RAM, Cortex-A72 ARM64), 4096 MB memory cap, 75°C throttle / 80°C thermal trip guard.

---

## 2. Endpoints (8 Routes)

### 2.1 `GET /health`
- **Response `200 OK`**:
```json
{
  "status": "ok",
  "service": "schema-pi-contract-gate",
  "version": "1.0.0",
  "upstream_commit": "310a1239b62f500284ce3bd91b7dabf70467f23e",
  "thermal_state": "NOMINAL",
  "ram_within_cap": true
}
```

### 2.2 `GET /api/system/telemetry`
- Returns live Raspberry Pi 4B resource guardrails, thermal state (`NOMINAL` < 75°C, `THROTTLED` 75–79.9°C, `TRIPPED` >= 80°C), SQLite WAL status, and upstream baseline SHA-256 verification status.
- **Response `200 OK`**:
```json
{
  "ram_cap_mb": 4096,
  "process_rss_mb": 48.2,
  "system_used_mb": 1420.5,
  "system_total_mb": 4096.0,
  "headroom_mb": 2675.5,
  "ram_within_cap": true,
  "thermal_c": 52.4,
  "thermal_warn_c": 75.0,
  "thermal_trip_c": 80.0,
  "thermal_state": "NOMINAL",
  "sqlite_wal_mode": "wal",
  "sqlite_synchronous": "FULL",
  "upstream_baseline_verified": true,
  "upstream_meta_sha256": "..."
}
```

### 2.3 `GET /api/contracts`
- Lists built-in edge AI contract presets (telemetry packet, SLM tool-call envelope, package manifest, JSON Schema draft-07 compiled contract, strict key-dispatch benchmark).
- **Response `200 OK`**:
```json
{
  "contracts": [
    {
      "id": "pi-telemetry-v1",
      "title": "Pi 4B Edge Telemetry Envelope",
      "description": "Validates Cortex-A72 sensor and inference telemetry frames.",
      "format": "json_schema",
      "contract_schema": {},
      "sample_payload": "",
      "adversarial_payload": ""
    }
  ]
}
```

### 2.4 `POST /api/validate`
- Validates a raw JSON text payload against either a named preset `contract_id` or an inline `contract_schema` (JSON Schema subset or contract definition).
- Enforces anti-pickle screening, strict RFC-8259 JSON admission (rejects `NaN`/`Infinity`, duplicate keys, BOM, trailing commas, unescaped control chars), AST depth/node budgets, ReDoS protection, O(1) literal key dispatch, and 15-class OOD credential redaction in all error diagnostics.
- **Request**:
```json
{
  "contract_id": "pi-telemetry-v1",
  "contract_schema": null,
  "payload_text": "{\"device_id\":\"pi4b-01\",\"temp_c\":54.2}",
  "mode": "compare",
  "max_depth": 64,
  "max_nodes": 25000,
  "redact_diagnostics": true,
  "record_audit": true
}
```
  - `mode`: `"hardened"` | `"upstream_baseline"` | `"compare"` (default `"compare"` runs both hardened gate and unmodified `keleshev/schema` baseline side by side).
- **Response `200 OK`**:
```json
{
  "request_id": "req_...",
  "contract_id": "pi-telemetry-v1",
  "mode": "compare",
  "rfc8259_admitted": true,
  "pickle_blocked": false,
  "thermal_state": "NOMINAL",
  "hardened": {
    "status": "PASSED",
    "valid": true,
    "latency_ms": 0.14,
    "nodes_visited": 12,
    "max_depth_seen": 3,
    "redactions_count": 0,
    "redacted_classes": [],
    "error_code": null,
    "diagnostics": [],
    "normalized_payload": {}
  },
  "baseline": {
    "status": "FAILED",
    "valid": false,
    "latency_ms": 0.42,
    "leaked_secrets": false,
    "error_code": "BASELINE_REJECTED",
    "diagnostics": []
  }
}
```
- **Error Responses**:
  - `400 Bad Request` / `422 Unprocessable Entity`: Invalid mode or missing both `contract_id` and `contract_schema` (`{"detail": "...", "error_code": "..."}`).
  - `503 Service Unavailable`: Thermal guard `TRIPPED` (`>= 80.0°C`) or RAM cap exceeded (`{"detail": "...", "error_code": "THERMAL_OR_RAM_GUARD_TRIPPED"}`).

### 2.5 `POST /api/validate/batch`
- Validates up to `500` JSON payload items (`250` when `thermal_state == "THROTTLED"`) in one request, returning aggregate pass/fail counts, P50/P95 latency, redaction totals, and per-item outcomes.
- **Request**:
```json
{
  "contract_id": "pi-telemetry-v1",
  "contract_schema": null,
  "payloads": ["{\"device_id\":\"pi4b-01\"}"],
  "mode": "hardened"
}
```
- **Response `200 OK`**:
```json
{
  "request_id": "batch_...",
  "total_items": 1,
  "passed_count": 1,
  "failed_count": 0,
  "blocked_count": 0,
  "total_redactions": 0,
  "p50_ms": 0.12,
  "p95_ms": 0.12,
  "thermal_state": "NOMINAL",
  "results": []
}
```

### 2.6 `POST /api/redact`
- Executes the 15-class OOD credential & secret redactor on arbitrary diagnostic or log text.
- **Request**:
```json
{
  "text": "Sample text to inspect for leaked credentials"
}
```
- **Response `200 OK`**:
```json
{
  "redacted_text": "Sample text to inspect for leaked credentials",
  "total_redactions": 0,
  "classes_detected": [],
  "spans": []
}
```

### 2.7 `GET /api/benchmarks/latest`
- Reads verified `docs/test_metrics.json` generated by `benchmarks/run_sealed_benchmarks.py` and checks `evaluated_source_hashes` against current backend source files on disk (fail-closed provenance).
- **Response `200 OK`**:
```json
{
  "provenance_verified": true,
  "drift_detected": false,
  "drifted_files": [],
  "ci_gates_passed": 10,
  "ci_gates_total": 10,
  "metrics": {}
}
```

### 2.8 `GET /api/audit/events`
- Queries recent contract validation & security admission audit records from SQLite WAL (`synchronous=FULL`). All stored diagnostic previews are redacted before persistence.
- **Query Params**: `limit` (int, default `25`, range `1..200`)
- **Response `200 OK`**:
```json
{
  "wal_mode": "wal",
  "synchronous": "FULL",
  "total_events": 0,
  "events": []
}
```

---

## 3. Environment Variables (`.env.example`)
- `PI_MAX_RAM_MB=4096`
- `PI_THERMAL_WARN_C=75.0`
- `PI_THERMAL_TRIP_C=80.0`
- `PI_SIMULATED_TEMP_C=` (optional test override; leave blank on live hardware)
- `CONTRACT_GATE_DB_PATH=data/contract_gate.sqlite3`
- `CONTRACT_GATE_METRICS_PATH=docs/test_metrics.json`
- `CONTRACT_GATE_CORS_ORIGINS=http://127.0.0.1:5173,http://localhost:5173`
