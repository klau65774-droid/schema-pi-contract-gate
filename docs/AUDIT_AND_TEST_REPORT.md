# Independent Audit and Test Report

**Project** — `schema-pi-contract-gate`  
**Audit date** — 2026-12-12  
**Mode** — Independent Audit-and-Fix (`gpt-6.3-astra`, `max` reasoning) + Post-Audit Coordinator Acceptance  
**Final release verdict** — **PASS (All Release Gates Verified)**

## 1. Scope and methodology

The audit covered the entire candidate working tree, including untracked files on the branch with no commits.

The review included:

- Python admission, schema validation, credential redaction, resource guards and SQLite storage.
- The original upstream snapshot and its comparison adapter.
- All eight documented HTTP operations and the exported OpenAPI schema.
- The sealed benchmark runner, source provenance and bilingual documentation.
- React console behavior, accessibility, responsive layouts and reduced motion.
- Regression tests, package construction, browser verification, and online dependency audit.

Verified defects were corrected outside the protected upstream snapshot. The live OpenAPI export and sealed benchmark results were regenerated after backend changes.

Testing used Python 3.12.15, Node 24.14.0 and a local CPU. Raspberry Pi memory budgets and thermal thresholds were exercised through deterministic resource checks and simulated temperature conditions. Physical board performance and electrical power-loss testing remain outside local hardware scope.

## 2. Findings and severity

| ID | Severity | Finding | Remediation | Status |
|---|---|---|---|---|
| SEC-01 | High | Baseline-only validation bypassed strict admission. Short binary and Base64 pickle envelopes were inconsistently classified. | Applied admission before mode dispatch. Added protocol 2–5 detection, quoted-envelope handling and baseline skipping for unsafe inputs. | Fixed |
| SEC-02 | High | Numeric overflow, oversized integers, isolated Unicode surrogates and malformed JSON could produce invalid acceptance or server errors. | Enforced finite numeric values, Unicode validation, duplicate-key rejection, bounded streamed request bodies and per-item structural budgets. | Fixed |
| SEC-03 | High | Nested regex quantifiers, property-name matching and comparison-mode regex processing exposed excessive execution risk. | Added nested-repeat checks, non-backtracking matching, regex input limits and bounded comparison work. | Fixed |
| SEC-04 | High | Failed logical schema branches could escape node accounting or turn budget exhaustion into successful validation. | Shared work budgets across logical probes, propagated safety failures and rejected unresolved references. | Fixed |
| SEC-05 | High | Credentials could appear in diagnostic paths, inline identifiers, baseline exception text and truncated audit previews. | Enforced mandatory masking before truncation and persistence. Preserved the baseline leak indicator without returning exposed credentials. | Fixed |
| SEC-06 | High | Credential patterns missed long tokens, trailing characters, overlapping spans and some authentication headers. | Improved span selection and header parsing. Replaced the static demonstration credential with runtime generation. | Fixed |
| SEC-07 | High | Invalid sensor readings could appear nominal. Batch resource enforcement differed from single-request enforcement. | Validated guard settings, rejected invalid readings, enforced target sensor failure handling and rechecked resource limits during batch execution. | Fixed |
| SEC-08 | High | SQLite durability settings were requested without sufficient enforcement. Recovery tests did not cover abrupt process exit. | Verified WAL and FULL synchronization on connections, protected rollback handling and added a genuine abrupt-exit recovery regression. | Fixed |
| BEN-01 | High | The manifest verifier checked existence for only the first 60 dataset entries. | Pinned the original manifest digest and verified the complete inventory, path containment, sizes and SHA-256 before and after evaluation. | Fixed |
| BEN-02 | High | Contradictory benchmark gate totals and self-consistent replacement metadata could appear trustworthy. | Recomputed gate conditions, pinned upstream metadata, validated provenance structures and included the benchmark runner in evaluated source hashes. | Fixed |
| BEN-03 | Medium | Incorrect rejection reasons and comparison crashes could receive misleading benchmark credit. | Required the intended adversarial rejection codes and excluded blocked or crashed outcomes from schema accuracy credit. | Fixed |
| API-01 | Medium | HTTP error bodies lacked stable error codes and could disclose caller-supplied information. | Added typed sanitized errors, explicit validation-error handling and restricted CORS configuration. | Fixed |
| API-02 | Medium | Batch mode was ignored, two documented presets were absent and small-batch P95 could fall below the median. | Added mode-aware batch execution, package and Draft-07 presets, nearest-rank P95 and shared resource enforcement. | Fixed |
| API-03 | Medium | OpenAPI comparison normalized line endings and could conceal byte differences. | Added atomic LF export, explicit Git attributes and strict byte equality. | Fixed |
| ENG-01 | Medium | Scalar comparison validators crashed. An internal boolean marker and shared mutable defaults could compromise validation correctness. | Wrapped root validators, removed the boolean-marker shortcut, copied mutable defaults and implemented hashed JSON equality checks for unique items. | Fixed |
| PKG-01 | Medium | The original wheel omitted the upstream comparison resources and application import initialized storage unnecessarily. | Bundled all eight upstream files, verified pinned source before loading and deferred database initialization. | Fixed |
| UX-01 | Medium | Stale responses, absent benchmark evidence and unsafe baseline accepts could display misleading success indicators. | Cancelled stale requests, cleared obsolete results, gated success states and separated benchmark denominators. | Fixed |
| UX-02 | Medium | Mobile tables overflowed and interactive controls needed stronger focus and motion behavior. | Improved responsive wrapping, touch targets, focus indicators and runtime reduced-motion handling. Refreshed seven screenshots. | Fixed |
| DOC-01 | Medium | Published benchmark figures no longer represented the corrected implementation. | Regenerated metrics and synchronized the English and Chinese READMEs. Preserved required upstream attribution in `LICENSE` and `backend/upstream_baseline/LICENSE-MIT`. | Fixed |
| REL-01 | Release blocker | Sandbox blocked online npm dependency audit (`EACCES`). | Completed outside Codex sandbox during coordinator post-Codex acceptance: `npm audit --registry=https://registry.npmjs.org` returned `found 0 vulnerabilities`. | Fixed & Verified |

## 3. Verification commands and outcomes

### 3.1 Backend, packaging, and provenance (Codex + Coordinator Post-Audit)

| Command | Observed result |
|---|---|
| `ruff check backend/src tests/backend benchmarks` | **PASS** — all checks passed |
| `mypy --strict backend/src/schema_pi_gate` | **PASS** — 11 source files, 0 issues |
| `pytest tests/backend` | **PASS** — 44 passed |
| `pytest -p no:cacheprovider test_schema.py` (isolated upstream copy, `PYTHONDONTWRITEBYTECODE=1`) | **PASS** — 120 passed |
| `benchmarks/run_sealed_benchmarks.py --sealed-dir <SEALED_DIR>` | **PASS** — 1,560/1,560 external files verified, 10/10 CI gates, 20/20 source hashes matched (0 drift) |
| Live OpenAPI byte parity vs `backend/docs/openapi.json` | **PASS** — 8/8 routes, exact 36,133-byte match (`ab153d53ca16cb7aececbd2f705d665a00571958848f43834b8a16dd1e365f70`) |
| `python -B -m build` (wheel & sdist parity) | **PASS** — 11 package modules + 8 upstream baseline files identical in wheel & sdist, 0 `.pyc` |

### 3.2 Frontend, visual audit, and dependency security (Coordinator Post-Codex)

| Command / Check | Observed result |
|---|---|
| `cd frontend && npx vitest --run` | **PASS** — 11/11 tests across 2 files (`contract.test.ts`, `App.test.tsx`) |
| `cd frontend && npx tsc --noEmit` | **PASS** — exit 0 |
| `cd frontend && npx vite build` | **PASS** — 1,592 modules, clean production assets |
| `cd frontend && npm audit --registry=https://registry.npmjs.org` | **PASS** — `found 0 vulnerabilities` |
| Independent read-only visual audit (`docs/screenshots/*.png`) | **PASS** — 7/7 screenshots (`1440`/`768`/`375`, light & dark, no false greens, zero scrollbars/clipping) |

## 4. Upstream baseline immutability & privacy audit

- Pinned upstream commit: `310a1239b62f500284ce3bd91b7dabf70467f23e` (`backend/upstream_baseline/`).
- Canonical LF bytes, exact byte lengths, SHA-256, and Git blob SHA-1 verified 7/7; `UPSTREAM_META.json` `meta_sha256` matches `c3ae31ec9199d3e6e51dba590404cefd1e7101109f553420ad84a51c13709f43`; `0` `.pyc` files.
- Sealed dataset manifest SHA-256: `d1cf35572d2c81abcadb015aee9badf3919826aa8f1e0c2ba6e745a21959ff69`.
- `docs/test_metrics.json` SHA-256: `f642cf76a6f09eb9001d14a5055fe71b916fc4b0587c9248626b52cfbcb8ee74`.
- Temporary `.cache/audit/` confirmed absent (`False`); zero static credential literals, local drive paths, home paths, personal emails/phones, or proxy ports leaked.

## 5. Final release verdict

**PASS** — All backend, frontend, packaging, 10/10 sealed benchmark provenance, 7/7 visual audit, `npm audit` (0 vulnerabilities), and privacy hygiene checks passed.
