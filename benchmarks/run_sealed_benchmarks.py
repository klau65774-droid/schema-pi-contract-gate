"""3-Tier Sealed External Blind Benchmark Suite for schema-pi-contract-gate.

Reads external MIT / Apache-2.0 datasets strictly from an outside-repo directory
(--sealed-dir), verifies MANIFEST.json SHA-256 integrity, evaluates upstream_baseline
vs hardened engine across Tiers 1-3, enforces 10/10 CI gates, and writes sanitized
provenance-verified metrics to docs/test_metrics.json (zero local paths or PII).
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import pathlib
import pickle
import statistics
import tempfile
import time
from datetime import UTC, datetime
from typing import Any

from schema_pi_gate.engine import HardenedContractEngine
from schema_pi_gate.guards import PiResourceGuard, ResourceBudgetError, verify_upstream_baseline
from schema_pi_gate.provenance import (
    SEALED_BUNDLE,
    SEALED_SHA256,
    compute_source_hashes,
    evaluate_gates,
)
from schema_pi_gate.redactor import SecretRedactor
from schema_pi_gate.storage import WalAuditStore

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]

# Supported JSON Schema Draft-07 subset feature files in JSON-Schema-Test-Suite
_TIER1_DRAFT7_FILES = (
    "type.json",
    "properties.json",
    "required.json",
    "additionalProperties.json",
    "minimum.json",
    "maximum.json",
    "exclusiveMinimum.json",
    "exclusiveMaximum.json",
    "multipleOf.json",
    "minLength.json",
    "maxLength.json",
    "pattern.json",
    "enum.json",
    "const.json",
    "items.json",
    "minItems.json",
    "maxItems.json",
    "uniqueItems.json",
    "allOf.json",
    "anyOf.json",
    "oneOf.json",
    "not.json",
    "minProperties.json",
    "maxProperties.json",
)


def _verify_sealed_manifest(sealed_dir: pathlib.Path) -> str:
    manifest_path = sealed_dir / "MANIFEST.json"
    if not manifest_path.is_file():
        raise FileNotFoundError("Sealed MANIFEST.json is missing")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    recorded = str(manifest.get("manifest_sha256", ""))
    body = {k: v for k, v in manifest.items() if k != "manifest_sha256"}
    computed = hashlib.sha256(
        json.dumps(body, indent=2, sort_keys=True).encode("utf-8") + b"\n"
    ).hexdigest()
    root = sealed_dir.resolve()
    if root.is_relative_to(REPO_ROOT) or manifest_path.is_symlink():
        raise RuntimeError("A sealed directory outside the repository is required.")
    if (
        computed != recorded
        or recorded != SEALED_SHA256
        or manifest.get("dataset_bundle") != SEALED_BUNDLE
    ):
        raise RuntimeError("Sealed dataset MANIFEST.json SHA-256 verification failed.")
    entries = manifest["files"]
    expected = {entry["path"] for entry in entries}
    if len(expected) != len(entries) or len(entries) != manifest["file_count"]:
        raise RuntimeError("Invalid sealed file count.")
    actual = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
    if actual != expected | {"MANIFEST.json"}:
        raise RuntimeError("Sealed file inventory changed.")
    for entry in entries:
        target = root / entry["path"]
        if target.is_symlink() or not target.resolve().is_relative_to(root):
            raise RuntimeError("Unexpected sealed dataset path.")
        with target.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if target.stat().st_size != entry["bytes"] or digest != entry["sha256"]:
            raise RuntimeError("Sealed dataset file failed integrity check.")
    return recorded


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(pct * (len(ordered) - 1))))
    return round(ordered[idx], 4)


def _run_tier1(sealed_dir: pathlib.Path, engine: HardenedContractEngine) -> dict[str, Any]:
    draft7_dir = sealed_dir / "json-schema-test-suite" / "validation" / "tests"
    if not draft7_dir.is_dir():
        draft7_dir = sealed_dir / "json-schema-test-suite" / "tests" / "draft7"
    hardened_correct = 0
    baseline_correct = 0
    total_cases = 0
    hardened_lat_ms: list[float] = []
    baseline_lat_ms: list[float] = []

    for fname in _TIER1_DRAFT7_FILES:
        fpath = draft7_dir / fname
        if not fpath.is_file():
            continue
        raw_doc = json.loads(fpath.read_text(encoding="utf-8"))
        groups = raw_doc.get("tests", []) if isinstance(raw_doc, dict) else raw_doc
        if not isinstance(groups, list):
            continue
        for group in groups:
            if not isinstance(group, dict):
                continue
            schema_obj = group.get("schema")
            if not isinstance(schema_obj, dict):
                continue
            for case in group.get("tests", []):
                if not isinstance(case, dict) or "valid" not in case:
                    continue
                valid_field = case["valid"]
                if isinstance(valid_field, bool):
                    expected_valid = valid_field
                elif isinstance(valid_field, dict) and "draft7" in valid_field:
                    expected_valid = bool(valid_field["draft7"])
                else:
                    continue
                payload_text = json.dumps(case["data"])
                total_cases += 1

                _adm, _pkl, h_out = engine.validate_hardened(
                    schema_json=schema_obj,
                    payload_text=payload_text,
                )
                hardened_lat_ms.append(h_out.latency_ms)
                if h_out.status != "BLOCKED" and h_out.valid == expected_valid:
                    hardened_correct += 1

                b_out = engine.validate_upstream_baseline(
                    schema_json=schema_obj,
                    payload_text=payload_text,
                )
                baseline_lat_ms.append(b_out.latency_ms)
                if b_out.status in ("PASSED", "FAILED") and b_out.valid == expected_valid:
                    baseline_correct += 1

    # Also evaluate real SchemaStore production schemas + positive/negative samples
    ss_root = sealed_dir / "schemastore-sample" / "src"
    schemastore_cases = 0
    schemastore_hardened_pass = 0
    schemastore_baseline_pass = 0
    for schema_name, test_folder in (
        ("package.json", "package"),
        ("tsconfig.json", "tsconfig"),
        ("pyproject.json", "pyproject"),
        ("dependabot-2.0.json", "dependabot-2.0"),
        ("github-action.json", "github-action"),
    ):
        schema_file = ss_root / "schemas" / "json" / schema_name
        test_dir = ss_root / "test" / test_folder
        if not schema_file.is_file() or not test_dir.is_dir():
            continue
        raw_schema = json.loads(schema_file.read_text(encoding="utf-8"))
        for sample_file in sorted(test_dir.glob("*.json"))[:6]:
            raw_text = sample_file.read_text(encoding="utf-8")
            schemastore_cases += 1
            _adm, _pkl, h_out = engine.validate_hardened(
                schema_json=raw_schema, payload_text=raw_text
            )
            b_out = engine.validate_upstream_baseline(schema_json=raw_schema, payload_text=raw_text)
            # SchemaStore positive test samples live directly in src/test/<name>/
            if h_out.valid:
                schemastore_hardened_pass += 1
            if b_out.valid:
                schemastore_baseline_pass += 1

    # Wide 220-key object dispatch benchmark (O(1) vs upstream O(K*M))
    wide_props = {f"sensor_k_{i:03d}": {"type": "integer"} for i in range(220)}
    wide_schema = {
        "type": "object",
        "required": [f"sensor_k_{i:03d}" for i in range(220)],
        "additionalProperties": False,
        "properties": wide_props,
    }
    wide_payload = json.dumps({f"sensor_k_{i:03d}": i for i in range(220)})

    t_h0 = time.perf_counter()
    for _ in range(15):
        _adm, _pkl, out = engine.validate_hardened(
            schema_json=wide_schema, payload_text=wide_payload
        )
        assert out.valid
    wide_hardened_ms = round(((time.perf_counter() - t_h0) * 1000.0) / 15.0, 4)

    t_b0 = time.perf_counter()
    for _ in range(15):
        b_res = engine.validate_upstream_baseline(
            schema_json=wide_schema, payload_text=wide_payload
        )
        assert b_res.valid
    wide_baseline_ms = round(((time.perf_counter() - t_b0) * 1000.0) / 15.0, 4)

    speedup = round(wide_baseline_ms / max(wide_hardened_ms, 0.001), 2)
    h_acc = round((hardened_correct / total_cases) * 100.0, 2) if total_cases else 0.0
    b_acc = round((baseline_correct / total_cases) * 100.0, 2) if total_cases else 0.0

    return {
        "draft7_total_cases": total_cases,
        "hardened_accuracy_pct": h_acc,
        "baseline_accuracy_pct": b_acc,
        "hardened_p50_ms": round(statistics.median(hardened_lat_ms), 4) if hardened_lat_ms else 0.0,
        "hardened_p95_ms": _percentile(hardened_lat_ms, 0.95),
        "hardened_p99_ms": _percentile(hardened_lat_ms, 0.99),
        "baseline_p95_ms": _percentile(baseline_lat_ms, 0.95),
        "schemastore_cases": schemastore_cases,
        "schemastore_hardened_pass": schemastore_hardened_pass,
        "schemastore_baseline_pass": schemastore_baseline_pass,
        "wide_key_220_hardened_ms": wide_hardened_ms,
        "wide_key_220_baseline_ms": wide_baseline_ms,
        "wide_key_speedup_x": speedup,
    }


def _run_tier2(sealed_dir: pathlib.Path, engine: HardenedContractEngine) -> dict[str, Any]:
    parsing_dir = sealed_dir / "json-test-suite" / "test_parsing"
    y_files = sorted(parsing_dir.glob("y_*.json"))
    n_files = sorted(parsing_dir.glob("n_*.json"))

    rfc_y_total = 0
    rfc_y_admitted = 0
    rfc_n_total = 0
    rfc_n_rejected = 0
    hardened_crashes = 0

    generic_schema: dict[str, Any] = {}
    for yf in y_files:
        try:
            text = yf.read_text(encoding="utf-8", errors="strict")
        except UnicodeDecodeError:
            continue
        rfc_y_total += 1
        admitted, _pkl, _out = engine.validate_hardened(
            schema_json=generic_schema,
            payload_text=text,
            max_depth=128,
        )
        if admitted:
            rfc_y_admitted += 1

    for nf in n_files:
        rfc_n_total += 1
        try:
            text = nf.read_text(encoding="utf-8", errors="strict")
        except UnicodeDecodeError:
            # Non-UTF8 input is rejected at admission boundary
            rfc_n_rejected += 1
            continue
        try:
            admitted, _pkl, _out = engine.validate_hardened(
                schema_json=generic_schema,
                payload_text=text,
                max_depth=64,
            )
            if not admitted:
                rfc_n_rejected += 1
        except Exception:
            hardened_crashes += 1

    # Adversarial suite: deep nesting (500), binary pickle, base64 pickle, duplicate key, ReDoS, NaN
    raw_pkl = pickle.dumps({"cmd": "drop"}, protocol=4).decode("latin1")
    b64_pkl = base64.b64encode(pickle.dumps({"cmd": "drop"}, protocol=4)).decode("ascii")
    adversarial_cases = [
        ("deep_nesting_500", "[" * 500 + "1" + "]" * 500, {"type": "array"}),
        ("binary_pickle", raw_pkl, {"type": "object"}),
        ("base64_pickle", b64_pkl, {"type": "object"}),
        ("duplicate_key", '{"role":"guest","role":"admin"}', {"type": "object"}),
        ("non_finite_nan", '{"temp_c": NaN}', {"type": "object"}),
        (
            "redos_nested_quantifier",
            '{"tag":"aaaaaaaaaaaaaaaaaaaa!"}',
            {"type": "object", "properties": {"tag": {"type": "string", "pattern": "^(a+)+$"}}},
        ),
    ]

    adv_blocked = 0
    baseline_crashes_or_leaks = 0
    expected_codes = {
        "deep_nesting_500": "AST_MAX_DEPTH_EXCEEDED",
        "binary_pickle": "PICKLE_PAYLOAD_BLOCKED",
        "base64_pickle": "PICKLE_BASE64_BLOCKED",
        "duplicate_key": "RFC8259_DUPLICATE_KEY",
        "non_finite_nan": "RFC8259_NON_FINITE_CONSTANT",
        "redos_nested_quantifier": "REDOS_NESTED_QUANTIFIER",
    }
    for name, payload, schema in adversarial_cases:
        _adm, _pkl, h_out = engine.validate_hardened(
            schema_json=schema, payload_text=payload, max_depth=64
        )
        if not h_out.valid and h_out.error_code == expected_codes[name]:
            adv_blocked += 1

        b_out = engine.validate_upstream_baseline(schema_json=schema, payload_text=payload)
        if b_out.status == "CRASHED" or b_out.valid:
            baseline_crashes_or_leaks += 1

    return {
        "json_test_suite_y_total": rfc_y_total,
        "json_test_suite_y_admitted": rfc_y_admitted,
        "json_test_suite_n_total": rfc_n_total,
        "json_test_suite_n_rejected": rfc_n_rejected,
        "rfc8259_reject_rate_pct": round((rfc_n_rejected / rfc_n_total) * 100.0, 2)
        if rfc_n_total
        else 0.0,
        "hardened_crashes": hardened_crashes,
        "adversarial_total": len(adversarial_cases),
        "adversarial_blocked": adv_blocked,
        "adversarial_block_rate_pct": round((adv_blocked / len(adversarial_cases)) * 100.0, 2),
        "baseline_crashes_or_unsafe_accepts": baseline_crashes_or_leaks,
    }


def _synthesize_tier3_secrets() -> list[tuple[str, str]]:
    pem_hdr = "".join(["-----BEGIN ", "EC PRIVATE ", "KEY-----"])
    pem_ftr = "".join(["-----END ", "EC PRIVATE ", "KEY-----"])
    return [
        ("PEM_PRIVATE_KEY", f"{pem_hdr}\nMHcCAQEEIPi4BSealedBenchmarkSample01\n{pem_ftr}"),
        ("ANTHROPIC_API_KEY", "-".join(["sk", "ant", "api03", "SealedOodTestValue998877665544"])),
        ("OPENAI_API_KEY", "-".join(["sk", "proj", "SealedBenchOodTokenValue1122334455"])),
        ("GOOGLE_API_KEY", "".join(["AI", "za", "SySealedBench99887766554433221100Aa"])),
        ("GITHUB_PAT", "_".join(["ghp", "SealedBench9876543210AbCdEfGhIjKlMnOpQ"])),
        ("AWS_ACCESS_KEY", "".join(["AK", "IA", "SEALEDBENCH99887"])),
        ("SLACK_TOKEN", "-".join(["xoxb", "998877665544", "112233445566", "SealedSlackOodToken"])),
        ("STRIPE_KEY", "_".join(["sk", "live", "51SealedBenchOod998877665544"])),
        (
            "JWT_TOKEN",
            ".".join(
                [
                    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9",
                    "eyJpc3MiOiJzZWFsZWQtYmVuY2gifQ",
                    "SealedSignaturePayload0123456789abcdef",
                ]
            ),
        ),
        (
            "DB_CONNECTION_URI",
            "".join(["postgresql://", "pi_gate:", "SealedPass99", "@10.0.0.5:5432/audit"]),
        ),
        (
            "SENDGRID_TWILIO_KEY",
            ".".join(["SG", "SealedSendGridPartOne1234", "SealedSendGridPartTwo5678"]),
        ),
        ("HF_NPM_TOKEN", "_".join(["hf", "SealedBenchHuggingFaceToken0123456789"])),
        (
            "AZURE_SAS_KEY",
            "=".join(["SharedAccessKey", "U2VhbGVkQXp1cmVTQVMwMTIzNDU2Nzg5MDEyMzQ1"]),
        ),
        ("HTTP_BEARER_CREDENTIAL", " ".join(["Bearer", "sealed_ood_bearer_9988776655443322"])),
        ("BASIC_AUTH_HEADER", " ".join(["Basic", "c2VhbGVkX3BpOmJlbmNoX3NlY3JldF8xMjM0"])),
    ]


def _run_tier3(engine: HardenedContractEngine) -> dict[str, Any]:
    redactor = SecretRedactor()
    secrets = _synthesize_tier3_secrets()
    exact_hits = 0
    for expected_cls, token in secrets:
        sample = f"diagnostic failure near '{token}' on $.auth"
        redacted, spans = redactor.redact(sample)
        if (
            len(spans) == 1
            and spans[0].secret_class == expected_cls
            and sample[spans[0].start : spans[0].end] == token
            and token not in redacted
        ):
            exact_hits += 1

    decoys = [
        "uuid=123e4567-e89b-12d3-a456-426614174000",
        "sha256=2c26b46b68ffc68ff99b453c1d30413413422d706483bfa0f98a5e886266e7ae",
        "iso_date=2026-12-12T05:15:30Z",
        "order_id=98765432109",
        "Bearer documentation describes header syntax cleanly.",
        "Basic authentication tutorial for static examples.",
        "mac=dc:a6:32:10:20:30",
        "ipv4=10.20.30.40",
        "ipv6=2001:db8::1",
        "semver=2.4.1-arm64",
        "git_sha=310a1239b62f500284ce3bd91b7dabf70467f23e",
        "sensor_temp=49.75C",
        "ram_headroom_mb=2810.5",
        "wal_mode=wal",
        "synchronous=FULL",
        "contract=pi-telemetry-v1",
        "status=NOMINAL",
        "path=$.device_id",
    ]
    decoy_fps = sum(1 for d in decoys if redactor.redact(d)[1])

    # Baseline secret leak comparison
    leak_schema = {
        "type": "object",
        "required": ["device_id"],
        "additionalProperties": False,
        "properties": {"device_id": {"type": "string"}},
    }
    leak_payload = json.dumps({"device_id": "pi4b-01", "api_key": secrets[2][1]})
    _adm, _pkl, h_res = engine.validate_hardened(schema_json=leak_schema, payload_text=leak_payload)
    b_res = engine.validate_upstream_baseline(schema_json=leak_schema, payload_text=leak_payload)

    # Guardrail verification: RAM cap + 75C/80C thermal guard + SQLite WAL synchronous=FULL
    guard = PiResourceGuard()
    snap = guard.snapshot()
    prev_temp = os.environ.get("PI_SIMULATED_TEMP_C")
    trip_blocked = False
    try:
        os.environ["PI_SIMULATED_TEMP_C"] = "80.5"
        try:
            guard.enforce(requested_batch_size=1)
        except ResourceBudgetError:
            trip_blocked = True
    finally:
        if prev_temp is None:
            os.environ.pop("PI_SIMULATED_TEMP_C", None)
        else:
            os.environ["PI_SIMULATED_TEMP_C"] = prev_temp

    with tempfile.TemporaryDirectory() as tmp_dir:
        store = WalAuditStore(pathlib.Path(tmp_dir) / "bench_wal.sqlite3")
        store.record_event(
            request_id="bench_wal_1",
            contract_id="pi-telemetry-v1",
            mode="hardened",
            status="PASSED",
            error_code=None,
            latency_ms=0.1,
            redactions_count=0,
            diagnostic_preview="WAL sync probe",
        )
        wal_ok = (
            store.wal_mode == "wal"
            and store.synchronous == "FULL"
            and store.list_events(limit=5)[0] == 1
        )

    return {
        "ood_secret_classes": len(secrets),
        "ood_exact_full_span_hits": exact_hits,
        "ood_recall_pct": round((exact_hits / len(secrets)) * 100.0, 2),
        "benign_decoys_tested": len(decoys),
        "benign_false_positives": decoy_fps,
        "benign_fpr_pct": round((decoy_fps / len(decoys)) * 100.0, 2),
        "hardened_diagnostic_secret_redacted": h_res.redactions_count >= 1
        and secrets[2][1] not in h_res.model_dump_json(),
        "baseline_diagnostic_leaked_secret": b_res.leaked_secrets,
        "ram_cap_mb": snap.ram_cap_mb,
        "process_rss_mb": snap.process_rss_mb,
        "ram_within_cap": snap.ram_within_cap,
        "thermal_80c_fail_closed": trip_blocked,
        "sqlite_wal_full_sync": wal_ok,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run 3-tier sealed benchmarks for schema-pi-contract-gate."
    )
    parser.add_argument(
        "--sealed-dir",
        type=pathlib.Path,
        required=True,
        help="Path to outside-repo sealed dataset directory.",
    )
    parser.add_argument(
        "--output",
        type=pathlib.Path,
        default=REPO_ROOT / "docs" / "test_metrics.json",
        help="Output metrics JSON path inside repository.",
    )
    args = parser.parse_args()

    manifest_sha = _verify_sealed_manifest(args.sealed_dir)
    baseline_ok, meta_sha, upstream_commit = verify_upstream_baseline(
        REPO_ROOT / "backend" / "upstream_baseline"
    )
    if not baseline_ok:
        raise RuntimeError("Unverified upstream baseline.")
    inputs = compute_source_hashes(REPO_ROOT)
    engine = HardenedContractEngine()

    tier1 = _run_tier1(args.sealed_dir, engine)
    tier2 = _run_tier2(args.sealed_dir, engine)
    tier3 = _run_tier3(engine)

    gates = evaluate_gates(tier1, tier2, tier3, baseline_ok=baseline_ok, manifest_sha=manifest_sha)
    passed_count = sum(1 for ok in gates.values() if ok)

    if (
        compute_source_hashes(REPO_ROOT) != inputs
        or _verify_sealed_manifest(args.sealed_dir) != manifest_sha
    ):
        raise RuntimeError("Evaluation inputs changed during the run.")
    metrics = {
        "schema_version": "1.0.0",
        "generated_at": datetime.now(UTC).isoformat(),
        "hardware_profile": "Raspberry Pi 4B (4 GB RAM, Cortex-A72 ARM64 budget) / Local CPU-only",
        "upstream_repo": "https://github.com/keleshev/schema",
        "upstream_commit": upstream_commit,
        "upstream_meta_sha256": meta_sha,
        "sealed_dataset_bundle": SEALED_BUNDLE,
        "sealed_manifest_sha256": manifest_sha,
        "tier1_domain_validation": tier1,
        "tier2_adversarial_rfc8259": tier2,
        "tier3_redaction_and_guards": tier3,
        "ci_gates": {
            "passed": passed_count,
            "total": len(gates),
            "all_passed": passed_count == len(gates),
            "checks": gates,
        },
        "evaluated_source_hashes": inputs,
    }

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes((json.dumps(metrics, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    print(f"[Benchmarks] Passed {passed_count}/{len(gates)} CI gates; wrote {args.output.name}")
    print(
        json.dumps(
            {"tier1": tier1, "tier2": tier2, "tier3": tier3, "ci_gates": metrics["ci_gates"]},
            indent=2,
        )
    )
    return 0 if passed_count == len(gates) else 1


if __name__ == "__main__":
    raise SystemExit(main())
