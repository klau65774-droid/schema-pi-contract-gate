# Topic Proposal — Raspberry Pi 4B Embedded AI Contract Gate

## 1. Selected Indie Upstream Library & Orthogonality

- **Project Slug**: `schema-pi-contract-gate`
- **Upstream Base**: [`keleshev/schema`](https://github.com/keleshev/schema) (Owner type: `User`, MIT License, ~399 KB repo size, active commit `310a1239b62f500284ce3bd91b7dabf70467f23e` pushed `2026-06-20`).
- **Orthogonality**: Fills the missing **Edge Payload & Schema Contract Gatekeeping** layer in the Raspberry Pi 4B (4 GB RAM, Cortex-A72 ARM64) embedded AI workflow stack—completely distinct from task queues (`huey`), safety FSMs (`statemachine`), retry loops (`tenacity`), LRU/TTL caches (`cachetools`), event buses (`pyee`), expression sandboxes (`simpleeval`), document stores (`tinydb`), and JWT auth (`pyjwt`).

## 2. Reproducible Upstream Bottlenecks & Security Gaps

1. **$O(K \times M)$ Quadratic Key Dispatch**: Unmodified `Schema.validate()` iterates over every schema key for every payload key and reconstructs sub-schemas inside nested loops (see the measured 220-key comparison in `docs/test_metrics.json`).
2. **Unbounded Recursion & DoS Risk**: Deeply nested arrays/objects hit Python `RecursionError` (`BASELINE_RECURSION_CRASH`), and `Regex` has no nested-quantifier ReDoS or input-length cap.
3. **No Strict RFC-8259 or Anti-Pickle Admission**: Accepts non-finite `NaN`/`Infinity`, duplicate shadowing keys, and lacks pre-parse pickle opcode blocking.
4. **Raw Secret Echoing in Exceptions**: `SchemaWrongKeyError` and `SchemaError` interpolate `%r` of the entire input payload, echoing raw API keys and tokens directly into exception strings and logs.

## 3. Hardened Architecture & CPU-Local Guarantees

- **100% CPU-Local**: Zero GPU, zero Docker, zero Redis, zero external LLM APIs.
- **Pi 4B Resource Guardrails**: Enforces 4096 MB RAM cap (`process_rss_mb` + host headroom) and 75°C throttle / 80°C thermal trip fail-closed `503`.
- **SQLite WAL (`synchronous=FULL`)**: Crash-safe audit persistence with redacted diagnostic previews.
- **15-Class OOD Credential Redactor** covers the generated test set with `100.0%` recall and `0.0%` benign decoy false positives.
- **External Permissive Benchmarks**: Evaluated against `json-schema-org/JSON-Schema-Test-Suite` (MIT), `nst/JSONTestSuite` (MIT), and `SchemaStore/schemastore` (Apache-2.0) stored strictly outside the repository.
