"""FastAPI 8-route integration tests and byte-identical OpenAPI contract verification."""

from __future__ import annotations

import json
import pathlib
import tempfile

import pytest
from fastapi.testclient import TestClient

from schema_pi_gate.api import create_app

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
OPENAPI_PATH = REPO_ROOT / "backend" / "docs" / "openapi.json"


def _make_client(tmp_dir: str, metrics_file: pathlib.Path | None = None) -> TestClient:
    app = create_app(
        repo_root=REPO_ROOT,
        db_path=pathlib.Path(tmp_dir) / "api_test.sqlite3",
        metrics_path=metrics_file or (REPO_ROOT / "docs" / "test_metrics.json"),
    )
    return TestClient(app)


def test_8_routes_and_openapi_byte_parity() -> None:
    with tempfile.TemporaryDirectory() as tmp_dir:
        app = create_app(repo_root=REPO_ROOT, db_path=pathlib.Path(tmp_dir) / "openapi.sqlite3")
        app_routes = [
            route.path
            for route in app.routes
            if getattr(route, "include_in_schema", False)
        ]
        assert sorted(app_routes) == sorted(
            [
                "/health",
                "/api/system/telemetry",
                "/api/contracts",
                "/api/validate",
                "/api/validate/batch",
                "/api/redact",
                "/api/benchmarks/latest",
                "/api/audit/events",
            ]
        )
        assert len(app_routes) == 8

        assert OPENAPI_PATH.is_file(), "backend/docs/openapi.json must be exported"
        live_bytes = (json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n").encode("utf-8")
        disk_bytes = OPENAPI_PATH.read_bytes()
        assert live_bytes == disk_bytes


def test_end_to_end_routes_and_thermal_503(monkeypatch: pytest.MonkeyPatch) -> None:
    with tempfile.TemporaryDirectory() as tmp_dir:
        client = _make_client(tmp_dir)

        r_health = client.get("/health")
        assert r_health.status_code == 200
        assert r_health.json()["status"] == "ok"

        r_tel = client.get("/api/system/telemetry")
        assert r_tel.status_code == 200
        tel = r_tel.json()
        assert tel["ram_cap_mb"] == 4096
        assert tel["sqlite_wal_mode"] == "wal"
        assert tel["sqlite_synchronous"] == "FULL"
        assert tel["upstream_baseline_verified"] is True

        r_contracts = client.get("/api/contracts")
        assert r_contracts.status_code == 200
        presets = r_contracts.json()["contracts"]
        assert len(presets) >= 3

        r_val = client.post(
            "/api/validate",
            json={
                "contract_id": "pi-telemetry-v1",
                "payload_text": presets[0]["sample_payload"],
                "mode": "compare",
            },
        )
        assert r_val.status_code == 200
        val_data = r_val.json()
        assert val_data["hardened"]["status"] == "PASSED"
        assert val_data["baseline"]["status"] == "PASSED"

        r_batch = client.post(
            "/api/validate/batch",
            json={
                "contract_id": "pi-telemetry-v1",
                "payloads": [presets[0]["sample_payload"], '{"device_id":"bad","temp_c":NaN}'],
            },
        )
        assert r_batch.status_code == 200
        assert r_batch.json()["passed_count"] == 1
        assert r_batch.json()["failed_count"] == 1

        syn_jwt = ".".join(
            [
                "eyJhbGciOiJIUzI1NiJ9",
                "eyJzdWIiOiJwaTRiLXRlc3QifQ",
                "abc123def456ghi789jkl012",
            ]
        )
        r_redact = client.post("/api/redact", json={"text": f"token={syn_jwt}"})
        assert r_redact.status_code == 200
        assert r_redact.json()["total_redactions"] == 1
        assert r_redact.json()["classes_detected"] == ["JWT_TOKEN"]

        r_audit = client.get("/api/audit/events?limit=10")
        assert r_audit.status_code == 200
        assert r_audit.json()["total_events"] >= 2

        # Fail-closed 503 when thermal trip >= 80C
        monkeypatch.setenv("PI_SIMULATED_TEMP_C", "82.0")
        r_trip = client.post(
            "/api/validate",
            json={"contract_id": "pi-telemetry-v1", "payload_text": presets[0]["sample_payload"]},
        )
        assert r_trip.status_code == 503
        assert r_trip.json()["error_code"] == "THERMAL_OR_RAM_GUARD_TRIPPED"


def test_benchmark_provenance_fail_closed_on_missing_or_drift() -> None:
    with tempfile.TemporaryDirectory() as tmp_dir:
        bad_metrics = pathlib.Path(tmp_dir) / "drifted_metrics.json"
        bad_metrics.write_text(
            json.dumps({"evaluated_source_hashes": {"backend/src/schema_pi_gate/api.py": "0" * 64}}),
            encoding="utf-8",
        )
        client = _make_client(tmp_dir, metrics_file=bad_metrics)
        resp = client.get("/api/benchmarks/latest")
        assert resp.status_code == 200
        body = resp.json()
        assert body["provenance_verified"] is False
        assert body["drift_detected"] is True
        assert "backend/src/schema_pi_gate/api.py" in body["drifted_files"]
