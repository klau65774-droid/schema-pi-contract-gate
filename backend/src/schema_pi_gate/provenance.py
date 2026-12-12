"""Fail-closed source hash provenance verification for sealed benchmark metrics."""

from __future__ import annotations

import hashlib
import pathlib
from typing import Any

from .admission import admit_json_payload
from .guards import PINNED_COMMIT, PINNED_META_SHA256, verify_upstream_baseline

SEALED_SHA256 = "d1cf35572d2c81abcadb015aee9badf3919826aa8f1e0c2ba6e745a21959ff69"
SEALED_BUNDLE = "schema-pi-contract-gate-sealed-v1"


def compute_source_hashes(repo_root: pathlib.Path) -> dict[str, str]:
    """Compute canonical SHA-256 hashes over backend source and pinned upstream baseline files."""
    hashes: dict[str, str] = {}
    src_dir = repo_root / "backend" / "src" / "schema_pi_gate"
    if src_dir.is_dir():
        for py_file in sorted(src_dir.rglob("*.py")):
            rel = py_file.relative_to(repo_root).as_posix()
            raw = py_file.read_bytes().replace(b"\r\n", b"\n")
            hashes[rel] = hashlib.sha256(raw).hexdigest()

    baseline_dir = repo_root / "backend" / "upstream_baseline"
    if baseline_dir.is_dir():
        for f in sorted(baseline_dir.rglob("*")):
            if f.is_file() and not f.name.endswith(".pyc"):
                rel = f.relative_to(repo_root).as_posix()
                raw = f.read_bytes().replace(b"\r\n", b"\n")
                hashes[rel] = hashlib.sha256(raw).hexdigest()

    runner = repo_root / "benchmarks" / "run_sealed_benchmarks.py"
    if runner.is_file():
        hashes[runner.relative_to(repo_root).as_posix()] = hashlib.sha256(
            runner.read_bytes().replace(b"\r\n", b"\n")
        ).hexdigest()
    return hashes


def evaluate_gates(
    tier1: dict[str, Any],
    tier2: dict[str, Any],
    tier3: dict[str, Any],
    *,
    baseline_ok: bool,
    manifest_sha: str,
) -> dict[str, bool]:
    """Use the same checks for generation and readback. Empty suites cannot pass."""
    return {
        "upstream_baseline_immutable": baseline_ok,
        "sealed_manifest_sha256_verified": manifest_sha == SEALED_SHA256,
        "tier1_schema_suite_accuracy_ge_95pct": (
            tier1["draft7_total_cases"] > 0
            and tier1["schemastore_cases"] > 0
            and 95.0 <= tier1["hardened_accuracy_pct"] <= 100
        ),
        "tier1_wide_key_dispatch_speedup_gt_2x": (
            tier1["wide_key_220_hardened_ms"] > 0
            and tier1["wide_key_speedup_x"] > 2.0
            and round(tier1["wide_key_220_baseline_ms"] / tier1["wide_key_220_hardened_ms"], 2)
            == tier1["wide_key_speedup_x"]
        ),
        "tier2_rfc8259_strict_admission": (
            tier2["json_test_suite_y_admitted"] > 0
            and tier2["json_test_suite_n_total"] > 0
            and 90 <= tier2["rfc8259_reject_rate_pct"] <= 100
            and tier2["hardened_crashes"] == 0
            and round(
                100 * tier2["json_test_suite_n_rejected"] / tier2["json_test_suite_n_total"], 2
            )
            == tier2["rfc8259_reject_rate_pct"]
        ),
        "tier2_dos_pickle_redos_100pct_blocked": (
            tier2["adversarial_block_rate_pct"] == 100.0
            and 0 < tier2["adversarial_total"] == tier2["adversarial_blocked"]
        ),
        "tier3_15class_redaction_100pct_recall": (
            tier3["ood_recall_pct"] == 100.0
            and tier3["ood_exact_full_span_hits"] == tier3["ood_secret_classes"] == 15
            and tier3["hardened_diagnostic_secret_redacted"] is True
        ),
        "tier3_benign_decoy_0pct_fpr": (
            tier3["benign_decoys_tested"] > 0
            and tier3["benign_false_positives"] == 0
            and tier3["benign_fpr_pct"] == 0.0
        ),
        "pi4b_ram_and_thermal_guard_verified": (
            tier3["ram_cap_mb"] == 4096
            and 0 < tier3["process_rss_mb"] <= tier3["ram_cap_mb"]
            and tier3["ram_within_cap"] is True
            and tier3["thermal_80c_fail_closed"] is True
        ),
        "sqlite_wal_full_sync_verified": tier3["sqlite_wal_full_sync"] is True,
    }


def load_verified_benchmarks(
    *,
    repo_root: pathlib.Path,
    metrics_path: pathlib.Path,
) -> tuple[bool, bool, list[str], int, int, dict[str, Any]]:
    """Verify docs/test_metrics.json against live source hashes fail-closed."""
    if not metrics_path.is_file():
        return False, True, ["docs/test_metrics.json (missing)"], 0, 10, {}

    try:
        payload = admit_json_payload(metrics_path.read_text(encoding="utf-8")).data
        if not isinstance(payload, dict):
            raise ValueError
        recorded = payload.get("evaluated_source_hashes")
        if not isinstance(recorded, dict) or not recorded:
            return False, True, ["evaluated_source_hashes (missing)"], 0, 10, {}
        current = compute_source_hashes(repo_root)
        drifted = sorted(name for name, digest in current.items() if recorded.get(name) != digest)
        if recorded.keys() - current.keys():
            drifted.append("evaluated_source_hashes (unexpected entries)")
        if drifted:
            return False, True, drifted, 0, 10, {}

        gates = evaluate_gates(
            payload["tier1_domain_validation"],
            payload["tier2_adversarial_rfc8259"],
            payload["tier3_redaction_and_guards"],
            baseline_ok=verify_upstream_baseline(repo_root / "backend" / "upstream_baseline")[0],
            manifest_sha=payload["sealed_manifest_sha256"],
        )
        ci = payload["ci_gates"]
        passed = sum(gates.values())
        if (
            not isinstance(ci, dict)
            or not isinstance(ci.get("checks"), dict)
            or ci["checks"].keys() != gates.keys()
            or any(ci["checks"][key] is not value for key, value in gates.items())
            or ci.get("all_passed") is not (passed == 10)
            or type(ci.get("total")) is not int
            or type(ci.get("passed")) is not int
            or ci.get("total") != 10
            or ci.get("passed") != passed
            or payload.get("sealed_dataset_bundle") != SEALED_BUNDLE
            or payload.get("upstream_commit") != PINNED_COMMIT
            or payload.get("upstream_meta_sha256") != PINNED_META_SHA256
        ):
            raise ValueError
        return passed == 10, False, [], passed, 10, payload
    except (OSError, ValueError, TypeError, KeyError, ArithmeticError):
        return False, True, ["docs/test_metrics.json (invalid)"], 0, 10, {}
