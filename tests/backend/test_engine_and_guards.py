"""Tests for hardened engine, O(1) key dispatch, ReDoS guard, thermal/RAM guards, and SQLite WAL recovery."""

from __future__ import annotations

import json
import pathlib
import sqlite3
import tempfile
import time

import pytest

from schema_pi_gate.engine import HardenedContractEngine, RegexSafetyError, check_regex_safety
from schema_pi_gate.guards import PiResourceGuard, ResourceBudgetError
from schema_pi_gate.presets import PRESET_MAP
from schema_pi_gate.storage import WalAuditStore


def test_redos_nested_quantifier_blocked() -> None:
    with pytest.raises(RegexSafetyError) as exc:
        check_regex_safety(r"^(a+)+$")
    assert exc.value.code == "REDOS_NESTED_QUANTIFIER"

    # Safe pattern compiles cleanly
    compiled = check_regex_safety(r"^pi4b-[a-z0-9-]{2,24}$")
    assert compiled.search("pi4b-node-01") is not None


def test_hardened_redacts_secrets_while_upstream_leaks() -> None:
    engine = HardenedContractEngine()
    preset = PRESET_MAP["pi-telemetry-v1"]
    syn_key = "-".join(["sk", "proj", "SecretLeakDemoTokenValue1234567890"])
    payload = json.dumps(
        {
            "device_id": "pi4b-edge-01",
            "temp_c": 52.0,
            "ram_used_mb": 1024,
            "status": "NOMINAL",
            "unexpected_secret": syn_key,
        }
    )
    admitted, pickle_blocked, hardened = engine.validate_hardened(
        schema_json=preset.contract_schema,
        payload_text=payload,
    )
    assert admitted is True
    assert pickle_blocked is False
    assert hardened.status == "FAILED"
    assert hardened.redactions_count >= 1
    assert "OPENAI_API_KEY" in hardened.redacted_classes
    assert syn_key not in json.dumps([d.model_dump() for d in hardened.diagnostics])

    baseline = engine.validate_upstream_baseline(
        schema_json=preset.contract_schema,
        payload_text=payload,
    )
    assert baseline.status == "FAILED"
    assert baseline.leaked_secrets is True


def test_wide_key_o1_dispatch_faster_than_upstream() -> None:
    engine = HardenedContractEngine()
    props = {f"ch_{i:03d}": {"type": "integer"} for i in range(180)}
    schema = {
        "type": "object",
        "required": [f"ch_{i:03d}" for i in range(180)],
        "additionalProperties": False,
        "properties": props,
    }
    payload = json.dumps({f"ch_{i:03d}": i for i in range(180)})

    t0 = time.perf_counter()
    for _ in range(5):
        _adm, _pkl, out = engine.validate_hardened(schema_json=schema, payload_text=payload)
        assert out.valid is True
    hardened_ms = (time.perf_counter() - t0) * 1000.0

    t1 = time.perf_counter()
    for _ in range(5):
        base = engine.validate_upstream_baseline(schema_json=schema, payload_text=payload)
        assert base.valid is True
    baseline_ms = (time.perf_counter() - t1) * 1000.0

    assert hardened_ms < baseline_ms


def test_thermal_guard_throttle_and_trip(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PI_SIMULATED_TEMP_C", "77.0")
    guard = PiResourceGuard()
    snap = guard.enforce(requested_batch_size=100)
    assert snap.thermal_state == "THROTTLED"

    with pytest.raises(ResourceBudgetError) as exc_throttle:
        guard.enforce(requested_batch_size=300)
    assert exc_throttle.value.code == "THERMAL_THROTTLE_BATCH_CAP"

    monkeypatch.setenv("PI_SIMULATED_TEMP_C", "81.5")
    with pytest.raises(ResourceBudgetError) as exc_trip:
        guard.enforce(requested_batch_size=1)
    assert exc_trip.value.code == "THERMAL_OR_RAM_GUARD_TRIPPED"


def test_sqlite_wal_full_sync_and_crash_recovery() -> None:
    with tempfile.TemporaryDirectory() as tmp_dir:
        db_file = pathlib.Path(tmp_dir) / "wal_recovery.sqlite3"
        store = WalAuditStore(db_file)
        assert store.wal_mode == "wal"
        assert store.synchronous == "FULL"

        syn_secret = "_".join(["ghp", "1234567890abcdef1234567890abcdef1234"])
        row_id = store.record_event(
            request_id="req_wal_001",
            contract_id="pi-telemetry-v1",
            mode="compare",
            status="FAILED",
            error_code="WRONG_KEY_FORBIDDEN",
            latency_ms=0.25,
            redactions_count=1,
            diagnostic_preview=f"Secret {syn_secret} leaked in payload",
        )
        assert row_id == 1

        # Simulate uncheckpointed WAL write left in -wal file after abrupt process death
        raw_conn = sqlite3.connect(str(db_file), isolation_level=None)
        raw_conn.execute("PRAGMA journal_mode=WAL;")
        raw_conn.execute("PRAGMA synchronous=FULL;")
        raw_conn.execute("BEGIN IMMEDIATE;")
        raw_conn.execute(
            """
            INSERT INTO audit_events (
                created_at, request_id, contract_id, mode, status,
                error_code, latency_ms, redactions_count, diagnostic_preview
            ) VALUES ('2026-12-12T05:00:00+00:00', 'req_wal_002', 'pi-telemetry-v1', 'hardened', 'PASSED', NULL, 0.11, 0, 'Recovered frame');
            """
        )
        raw_conn.execute("COMMIT;")
        raw_conn.close()

        # Re-open store: WAL journal must transparently recover both rows with redacted secret
        recovered = WalAuditStore(db_file)
        recovered.checkpoint_truncate()
        total, events = recovered.list_events(limit=10)
        assert total == 2
        assert {e.request_id for e in events} == {"req_wal_001", "req_wal_002"}
        row1 = next(e for e in events if e.request_id == "req_wal_001")
        assert syn_secret not in row1.diagnostic_preview
        assert "[REDACTED:GITHUB_PAT]" in row1.diagnostic_preview
