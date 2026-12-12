"""Regression tests for cross-mode admission, errors, masking and resource limits."""

import base64
import json
import pickle
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from schema_pi_gate.admission import StrictJsonAdmissionError, admit_json_payload
from schema_pi_gate.api import create_app
from schema_pi_gate.engine import HardenedContractEngine, RegexSafetyError, check_regex_safety
from schema_pi_gate.guards import PiResourceGuard
from schema_pi_gate.redactor import SecretRedactor
from schema_pi_gate.storage import WalAuditStore


def test_envelope_bounds_and_wildcard_cors(
    audit_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("schema_pi_gate.api._ENVELOPE_CAP", 32)
    monkeypatch.setenv("CONTRACT_GATE_CORS_ORIGINS", "*")
    restricted = TestClient(create_app(db_path=audit_dir / "restricted.db"))
    response = restricted.post(
        "/api/redact",
        content=iter([b'{"text":"', b"a" * 32, b'"}']),
        headers={"content-type": "application/json", "origin": "https://untrusted.invalid"},
    )
    assert response.status_code == 413
    assert response.json()["error_code"] == "PAYLOAD_BYTE_CAP_EXCEEDED"
    assert "access-control-allow-origin" not in response.headers


@pytest.fixture
def client(audit_dir: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("PI_SIMULATED_TEMP_C", "52")
    monkeypatch.delenv("CONTRACT_GATE_CORS_ORIGINS", raising=False)
    return TestClient(create_app(db_path=audit_dir / "api.db"), raise_server_exceptions=False)


@pytest.mark.parametrize("protocol", range(2, 6))
def test_short_pickle_envelopes(protocol: int) -> None:
    raw = pickle.dumps(None, protocol=protocol)
    for payload in (raw.decode("latin1"), base64.b64encode(raw).decode("ascii")):
        with pytest.raises(StrictJsonAdmissionError) as err:
            admit_json_payload(" " * 600 + payload)
        assert err.value.pickle_blocked
        with pytest.raises(StrictJsonAdmissionError) as quoted:
            admit_json_payload(json.dumps(payload))
        assert quoted.value.pickle_blocked
    assert admit_json_payload('"c__builtin__"').data == "c__builtin__"


@pytest.mark.parametrize(
    "payload",
    [
        "NaN",
        "Infinity",
        "-Infinity",
        "1e999",
        "9" * 5000,
        '"\\ud800"',
        '{"\\udfff":1}',
        '{"x":1,"\\u0078":2}',
        "\ufeff{}",
        "[0,]",
        '"\t"',
    ],
    ids=[
        "nan",
        "inf",
        "neg-inf",
        "overflow",
        "integer",
        "surrogate",
        "key",
        "duplicate",
        "bom",
        "comma",
        "tab",
    ],
)
def test_bad_json_never_reaches_baseline(client: TestClient, payload: str) -> None:
    for mode in ("upstream_baseline", "compare"):
        r = client.post(
            "/api/validate", json={"contract_schema": {}, "payload_text": payload, "mode": mode}
        )
        assert r.status_code == 200
        result = r.json()
        assert not result["rfc8259_admitted"]
        assert result["baseline"]["status"] == "SKIPPED"


def test_pickle_status_and_limits_all_modes(client: TestClient) -> None:
    for mode in ("hardened", "upstream_baseline", "compare"):
        text = base64.b64encode(pickle.dumps(None, protocol=5)).decode()
        body = {"contract_schema": {}, "payload_text": text, "mode": mode}
        response = client.post("/api/validate", json=body).json()
        assert response["pickle_blocked"] and not response["rfc8259_admitted"]
        if mode != "hardened":
            assert response["baseline"]["status"] == "SKIPPED"
        batch = client.post(
            "/api/validate/batch",
            json={
                "contract_schema": {},
                "mode": mode,
                "max_nodes": 10,
                "payloads": [text, json.dumps([0] * 10), json.dumps([0] * 9)],
            },
        ).json()
        assert batch["blocked_count"] == 2 and batch["passed_count"] == 1
        assert batch["p95_ms"] >= batch["p50_ms"]


def test_batch_modes_and_all_presets(client: TestClient) -> None:
    body = {"contract_schema": {"type": "integer", "minimum": 5}, "payloads": ["1", "6"]}
    for mode, expected in [("compare", 1), ("hardened", 1), ("upstream_baseline", 2)]:
        data = client.post("/api/validate/batch", json={**body, "mode": mode}).json()
        assert data["passed_count"] == expected
    presets = client.get("/api/contracts").json()["contracts"]
    assert len({item["id"] for item in presets}) >= 5
    for preset in presets:
        for key, expected_valid in [("sample_payload", True), ("adversarial_payload", False)]:
            result = client.post(
                "/api/validate",
                json={
                    "contract_id": preset["id"],
                    "payload_text": preset[key],
                },
            ).json()
            assert result["hardened"]["valid"] is expected_valid
            if expected_valid:
                assert result["baseline"]["valid"]


def test_diagnostic_scrubbing_covers_paths_ids_and_storage(
    client: TestClient, audit_dir: Path
) -> None:
    credential = "-".join(("sk", "proj", "ab2" * 55 + "-"))
    identifier = "_".join(("ghp", "2c" * 18))
    result = client.post(
        "/api/validate",
        json={
            "contract_id": identifier,
            "contract_schema": {
                "type": "object",
                "properties": {"item": {}},
                "additionalProperties": False,
            },
            "payload_text": json.dumps({credential: credential}),
            "redact_diagnostics": False,
        },
    )
    assert result.json()["baseline"]["leaked_secrets"]
    assert result.json()["baseline"]["error_code"] == "BASELINE_REJECTED"
    for value in (credential, identifier):
        assert value not in result.text
        assert value not in client.get("/api/audit/events").text
    store = WalAuditStore(audit_dir / "span.db")
    store.record_event(
        request_id="r",
        contract_id=credential,
        mode="compare",
        status="FAILED",
        error_code=None,
        latency_ms=0,
        redactions_count=0,
        diagnostic_preview="x" * 380 + " " + credential,
    )
    event = store.list_events()[1][0]
    assert credential[:15] not in event.model_dump_json()
    assert credential[:15].encode() not in store.db_path.read_bytes()


def test_header_spans_and_long_keys() -> None:
    redactor = SecretRedactor()
    auth = base64.b64encode(b"uid:pwd").decode()
    for sample in (
        " ".join(("Basic", auth)),
        " ".join(("Bearer", "Z" * 300)),
        "-".join(("sk", "proj", "q9" * 90 + "-")),
    ):
        clean, spans = redactor.redact(f"({sample})")
        assert clean.startswith("([REDACTED:") and clean.endswith("])")
        assert [(s.start, s.end) for s in spans] == [(1, len(sample) + 1)]
    assert not redactor.contains_secret("Basic documentation on authentication.")


@pytest.mark.parametrize("pattern", [r"^(a+)+$", r"^((a{1,3}))*$", r"^(?:a?b)+$"])
def test_nested_repeat_across_modes(pattern: str, client: TestClient) -> None:
    with pytest.raises(RegexSafetyError, match="Nested"):
        check_regex_safety(pattern)
    body = {"contract_schema": {"type": "string", "pattern": pattern}, "payload_text": '"a"'}
    result = client.post("/api/validate", json=body).json()
    assert result["hardened"]["error_code"] == "REDOS_NESTED_QUANTIFIER"
    assert result["baseline"]["status"] == "SKIPPED"
    only = client.post("/api/validate", json={**body, "mode": "upstream_baseline"}).json()
    assert only["baseline"]["status"] == "SKIPPED"


def test_branch_budget_and_schema_boolean_logic() -> None:
    engine = HardenedContractEngine()
    for schema in [
        {"not": {"$ref": "#"}},
        {"anyOf": [False] * 12 + [True]},
        {"oneOf": [False] * 12 + [True]},
    ]:
        result = engine.validate_hardened(schema_json=schema, payload_text="1", max_nodes=10)[2]
        assert result.status == "BLOCKED" and result.error_code == "SCHEMA_NODE_BUDGET_EXCEEDED"
    assert not engine.validate_hardened(
        schema_json={"type": "string", "__bool_schema__": True}, payload_text="42"
    )[2].valid
    for payload, valid in [
        ("[[true], [1]]", True),
        ('[{"a":1},{"a":1.0}]', False),
        ("[[],{}]", True),
    ]:
        assert (
            engine.validate_hardened(schema_json={"uniqueItems": True}, payload_text=payload)[
                2
            ].valid
            is valid
        )
    assert (
        engine.validate_hardened(
            schema_json={"patternProperties": {"x": True}},
            payload_text=json.dumps({"x" * 16385: 0}),
        )[2].status
        == "BLOCKED"
    )


def test_error_shape_and_cors(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    sentinel = "do-not-echo-this-value"
    for body, status in [
        ({"payload_text": sentinel}, 400),
        ({"mode": sentinel}, 422),
        ({"contract_id": sentinel, "payload_text": "{}"}, 404),
        ({"contract_schema": {"minLength": {}}, "payload_text": '""'}, 422),
    ]:
        r = client.post("/api/validate", json=body)
        assert r.status_code == status and set(r.json()) == {"detail", "error_code"}
        assert sentinel not in r.text and isinstance(r.json()["detail"], str)
    for raw in (b'{"text":"ok","text":"extra"}', b'{"text":NaN}', b"\xef\xbb\xbf{}"):
        r = client.post("/api/redact", content=raw, headers={"Content-Type": "application/json"})
        assert r.status_code == 400 and set(r.json()) == {"detail", "error_code"}
    for limit in (0, 201):
        assert client.get(f"/api/audit/events?limit={limit}").status_code == 422
    for origin in ("http://127.0.0.1:5173", "http://localhost:5173", "https://untrusted.invalid"):
        r = client.options(
            "/api/validate", headers={"Origin": origin, "Access-Control-Request-Method": "POST"}
        )
        assert r.headers.get("access-control-allow-origin") == (
            origin if origin.startswith("http:") else None
        )
        assert "access-control-allow-credentials" not in r.headers

    def faulty_store(*args: object, **kwargs: object) -> None:
        raise RuntimeError(sentinel)

    monkeypatch.setattr(WalAuditStore, "list_events", faulty_store)
    r = client.get("/api/audit/events")
    assert r.status_code == 500 and r.json()["error_code"] == "INTERNAL_ERROR"
    assert sentinel not in r.text and "Traceback" not in r.text


def test_thermal_and_ram_boundaries(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, audit_dir: Path
) -> None:
    payload = {"contract_schema": {}, "payloads": ["0"] * 250}
    monkeypatch.setenv("PI_SIMULATED_TEMP_C", "75")
    deep = "[" * 33 + "1" + "]" * 33
    r = client.post("/api/validate/batch", json={**payload, "payloads": [deep]})
    assert r.json()["blocked_count"] == 1
    assert client.post("/api/validate/batch", json=payload).status_code == 200
    payload["payloads"].append("0")
    assert client.post("/api/validate/batch", json=payload).status_code == 503
    monkeypatch.setenv("PI_SIMULATED_TEMP_C", "74.99")
    assert PiResourceGuard().snapshot().thermal_state == "NOMINAL"
    for size, status in ((500, 200), (501, 422)):
        assert (
            client.post(
                "/api/validate/batch", json={**payload, "payloads": ["0"] * size}
            ).status_code
            == status
        )
    for temperature in ("80", "NaN", "not-a-reading"):
        monkeypatch.setenv("PI_SIMULATED_TEMP_C", temperature)
        for path, data in [
            ("/api/validate", {"contract_schema": {}, "payload_text": "0"}),
            ("/api/validate/batch", payload),
            ("/api/redact", {"text": ""}),
        ]:
            r = client.post(path, json=data)
            assert r.status_code == 503 and r.json()["error_code"] == "THERMAL_OR_RAM_GUARD_TRIPPED"
    monkeypatch.setenv("PI_SIMULATED_TEMP_C", "42")
    monkeypatch.setenv("PI_MAX_RAM_MB", "1")
    limited = TestClient(create_app(db_path=audit_dir / "limited.db"))
    assert limited.post("/api/redact", json={"text": ""}).status_code == 503
