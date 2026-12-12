# schema-pi-contract-gate

**English** | [中文](README.zh.md)

Hardened CPU-local schema contract validation, strict RFC-8259 JSON admission, and 15-class OOD credential redaction gateway engineered for **Raspberry Pi 4B (4 GB RAM, Cortex-A72 ARM64)** embedded AI workflows—built atop the unmodified [`keleshev/schema`](https://github.com/keleshev/schema) (MIT) baseline.

## Architecture

```mermaid
flowchart LR
    A[JSON / SLM Tool Payload] --> B[Pi 4B Guard: 4 GB RAM + 75C/80C Thermal]
    B --> C[Anti-Pickle & Strict RFC-8259 Gate]
    C --> D[O1 Literal Key Dispatch & ReDoS-Safe Validator]
    D --> E[15-Class OOD Secret Redactor]
    E --> F[(SQLite WAL synchronous=FULL)]
    D -.Side-by-Side Compare.-> G[Pinned keleshev/schema Baseline]
```

## Verified 3-Tier Benchmark Results

Evaluated 100% locally on CPU against outside-repo sealed external datasets (`docs/test_metrics.json`, **10/10 CI gates passing**, zero source drift):

| Tier & Dataset | Metric | Hardened Gate | Upstream Baseline (`keleshev/schema`) |
| :--- | :--- | :---: | :---: |
| **Tier 1** · `JSON-Schema-Test-Suite` (MIT, 707 cases) | Schema Accuracy | **96.89%** | 59.97% |
| **Tier 1** · `JSON-Schema-Test-Suite` | P50 / P95 / P99 Latency | **0.021 / 0.061 / 0.117 ms** | P95 0.012 ms |
| **Tier 1** · `SchemaStore` (Apache-2.0, 24 samples) | Production Schema Pass | **20 / 24** | 23 / 24 |
| **Tier 1** · Wide 220-Key Object Dispatch | Mean Validation Latency | **0.3243 ms** (**243.4x faster**) | 78.9354 ms |
| **Tier 2** · JSONTestSuite | Malformed inputs rejected | **188 / 188 (100.0%)** | Unmeasured |
| **Tier 2** · JSONTestSuite | Valid inputs admitted | **93 / 95** (2 contain duplicate keys) | Unmeasured |
| **Tier 2** · Adversarial probes | Unsafe inputs blocked | **6 / 6 (100.0%)**, 0 hardened parser crashes | 3 crashes or unsafe accepts combined |
| **Tier 3** · Generated credentials and decoys | Full-span recall / benign FPR | **15 / 15 (100.0%)**, **0 / 18 (0.0%)** | Exception contained a credential, masked before return |
| **Tier 3** · Pi 4B Guardrails & WAL | RSS / 80°C trip / WAL sync | **51.23 MB / 503 trip / FULL** | Unmeasured |

Measurements used a local CPU, the Pi memory budget and simulated temperature thresholds. Physical board performance remains unmeasured. The 707 unified cases include older draft semantics. The hardened subset rejected four SchemaStore positives due to unsupported patterns or an unresolved reference. The adapter maps a subset of constraints to the unchanged upstream library and uses a safe regex predicate. The speedup applies to the 220-key workload only. See the [release verdict](docs/AUDIT_AND_TEST_REPORT.md).

## Live Console (Apple HIG Light & Dark)

| Validator (1440 Light) | Adversarial Probe (1440 Dark) |
| :---: | :---: |
| ![Validator Desktop Light](docs/screenshots/01_desktop_1440_light_validator.png) | ![Adversarial Dark](docs/screenshots/02_desktop_1440_dark_validator_adv.png) |

| Benchmarks (1440 Light) | Redaction (1440 Dark) | Audit Log (1440 Light) |
| :---: | :---: | :---: |
| ![Benchmarks](docs/screenshots/03_desktop_1440_light_benchmarks.png) | ![Redaction](docs/screenshots/04_desktop_1440_dark_redaction.png) | ![Audit Log](docs/screenshots/05_desktop_1440_light_audit.png) |

| Tablet 768px (1-Row Pipeline) | Mobile 375px (2-Row Header) |
| :---: | :---: |
| ![Tablet 768](docs/screenshots/06_tablet_768_light_validator.png) | ![Mobile 375](docs/screenshots/07_mobile_375_dark_validator.png) |

## REST API Surface (8 Routes)

Full contract documented in [API_CONTRACT.md](docs/API_CONTRACT.md) with byte-identical OpenAPI export at [openapi.json](backend/docs/openapi.json).

| Method & Path | Purpose |
| :--- | :--- |
| `GET /health` | Service liveness, pinned upstream commit, thermal/RAM status |
| `GET /api/system/telemetry` | Live Pi 4B RSS/headroom, 75C/80C thermal guard, WAL mode, baseline SHA status |
| `GET /api/contracts` | Built-in edge telemetry, SLM tool-call, and wide-channel presets |
| `POST /api/validate` | Validate payload (`hardened`, `upstream_baseline`, or `compare`) |
| `POST /api/validate/batch` | Thermal-throttled batch validation with P50/P95 latency |
| `POST /api/redact` | 15-class OOD credential redaction with exact span offsets |
| `GET /api/benchmarks/latest` | Fail-closed benchmark provenance and 10/10 CI gate status |
| `GET /api/audit/events` | SQLite WAL (`synchronous=FULL`) redacted audit trail |

## 3-Step Quickstart

```bash
# 1. Backend environment & tests
uv venv .venv --python 3.12
uv pip install --python .venv/Scripts/python.exe -e ".[dev]"
.venv/Scripts/python.exe -B -m pytest tests/backend

# 2. Launch CPU-local API server
.venv/Scripts/python.exe -B -m uvicorn schema_pi_gate.api:app --host 127.0.0.1 --port 8000

# 3. Launch React 19 Apple HIG console
cd frontend && npm ci && npm run dev
```

## Documentation & Licensing

- [Usage Guide](docs/USAGE_GUIDE.md) · [API Contract](docs/API_CONTRACT.md) · [Topic Proposal](docs/01_TOPIC_PROPOSAL.md) · [Sealed Datasets](datasets/README.md) · [Audit Report](docs/AUDIT_AND_TEST_REPORT.md)
- Licensed under the **MIT License** ([LICENSE](LICENSE)), preserving the original copyright notice from [`keleshev/schema`](https://github.com/keleshev/schema) (pinned unmodified in `backend/upstream_baseline/`).
