"""Tests for anti-pickle admission, strict RFC-8259 JSON, and 15-class OOD redactor."""

from __future__ import annotations

import base64
import pickle

import pytest

from schema_pi_gate.admission import StrictJsonAdmissionError, admit_json_payload
from schema_pi_gate.redactor import SecretRedactor


def _synthesize_15_ood_secrets() -> dict[str, str]:
    """Programmatically assemble synthetic test keys with zero static token literals."""
    pem_hdr = "".join(["-----BEGIN ", "RSA PRIVATE ", "KEY-----"])
    pem_ftr = "".join(["-----END ", "RSA PRIVATE ", "KEY-----"])
    return {
        "PEM_PRIVATE_KEY": f"{pem_hdr}\nMIIEpAIBAAKCAQEAtokenSample0001\n{pem_ftr}",
        "ANTHROPIC_API_KEY": "-".join(["sk", "ant", "api03", "AlphaBetaGamma998877665544332211"]),
        "OPENAI_API_KEY": "-".join(["sk", "proj", "Zx9Yp2QwErTyUiOpAsDfGhJkLmNbVcXz1234"]),
        "GOOGLE_API_KEY": "".join(["AI", "za", "SyDemoKey9876543210AbCdEfGhIjKlMnOp"]),
        "GITHUB_PAT": "_".join(["ghp", "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"]),
        "AWS_ACCESS_KEY": "".join(["AK", "IA", "IOSFODNN7EXAMPLE"]),
        "SLACK_TOKEN": "-".join(["xoxb", "123456789012", "987654321098", "AbCdEfGhIjKlMnOpQrStUvWx"]),
        "STRIPE_KEY": "_".join(["sk", "live", "51Nx99AbCdEfGhIjKlMnOpQrStUvWxYz"]),
        "JWT_TOKEN": ".".join(
            [
                "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9",
                "eyJzdWIiOiJwaTRiLWVkZ2UtMDEiLCJyb2xlIjoiYWRtaW4ifQ",
                "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk",
            ]
        ),
        "DB_CONNECTION_URI": "".join(["postgres://", "edge_svc:", "P@ssw0rdSecret99", "@db.internal:5432/telemetry"]),
        "SENDGRID_TWILIO_KEY": ".".join(["SG", "AbCdEfGhIjKlMnOpQrStUvWx", "1234567890AbCdEfGhIjKlMnOpQrStUv"]),
        "HF_NPM_TOKEN": "_".join(["hf", "AbCdEfGhIjKlMnOpQrStUvWxYz0123456789"]),
        "AZURE_SAS_KEY": "=".join(["AccountKey", "Q29ubmVjdGlvblNlY3JldEtleTAxMjM0NTY3ODkwPQ=="]),
        "HTTP_BEARER_CREDENTIAL": " ".join(["Bearer", "tok_9988776655_aabbccddeeff_xyz123"]),
        "BASIC_AUTH_HEADER": " ".join(["Basic", "ZWRnZV91c2VyOnN1cGVyX3NlY3JldF9wYXNzMTIz"]),
    }


def _benign_decoys() -> list[str]:
    return [
        "uuid=550e8400-e29b-41d4-a716-446655440000",
        "sha256=e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        "timestamp=2026-12-12T05:00:00Z",
        "order_id=10049283741",
        "Use Bearer documentation header to pass credentials in OAuth2.",
        "Follow Basic tutorial steps for HTTP authentication.",
        "mac=b8:27:eb:12:34:56 ipv4=192.168.1.42",
        "ipv6=fe80::1ff:fe23:4567:890a",
        "git_short=310a1239",
        "semver=v1.4.2-rc1+arm64",
        "url=https://example.com/api/v1/telemetry?device=pi4b",
        "temp_c=54.8 ram_used_mb=1480",
        "model=cortex-a72-int4-quantized",
        "checksum=9f86d081884c7d659a2feaa0c55ad015",
        "Bearer authorization is documented in RFC 6750.",
        "invoice_ref=INV-2026-00019482",
    ]


def test_15_class_ood_redaction_exact_full_span_and_zero_benign_fpr() -> None:
    redactor = SecretRedactor()
    secrets = _synthesize_15_ood_secrets()
    assert len(secrets) == 15

    for cls_name, secret_val in secrets.items():
        text = f"telemetry error payload='{secret_val}' rejected at $.auth"
        redacted, spans = redactor.redact(text)
        assert len(spans) == 1, f"Expected 1 span for {cls_name}, got {spans}"
        assert spans[0].secret_class == cls_name
        assert text[spans[0].start : spans[0].end] == secret_val
        assert secret_val not in redacted
        assert f"[REDACTED:{cls_name}]" in redacted

    for decoy in _benign_decoys():
        redacted, spans = redactor.redact(decoy)
        assert spans == [], f"False positive on benign decoy '{decoy}': {spans}"
        assert redacted == decoy


def test_strict_rfc8259_and_anti_pickle_admission() -> None:
    # Valid strict RFC-8259 JSON passes
    res = admit_json_payload('{"device":"pi4b","temp":52.5}')
    assert res.data == {"device": "pi4b", "temp": 52.5}
    assert res.nodes_count == 3
    assert res.max_depth_seen == 2

    # Reject NaN / Infinity
    with pytest.raises(StrictJsonAdmissionError) as exc_nan:
        admit_json_payload('{"temp": NaN}')
    assert exc_nan.value.code == "RFC8259_NON_FINITE_CONSTANT"

    # Reject duplicate keys
    with pytest.raises(StrictJsonAdmissionError) as exc_dup:
        admit_json_payload('{"role":"user","role":"admin"}')
    assert exc_dup.value.code == "RFC8259_DUPLICATE_KEY"

    # Reject UTF-8 BOM
    with pytest.raises(StrictJsonAdmissionError) as exc_bom:
        admit_json_payload('\ufeff{"a":1}')
    assert exc_bom.value.code == "RFC8259_BOM_REJECTED"

    # Reject raw pickle binary and base64 pickle envelope
    raw_pickle = pickle.dumps({"evil": 1}, protocol=4).decode("latin1")
    with pytest.raises(StrictJsonAdmissionError) as exc_pkl:
        admit_json_payload(raw_pickle)
    assert exc_pkl.value.pickle_blocked is True

    b64_pickle = base64.b64encode(pickle.dumps({"evil": 1}, protocol=4)).decode("ascii")
    with pytest.raises(StrictJsonAdmissionError) as exc_b64:
        admit_json_payload(b64_pickle)
    assert exc_b64.value.pickle_blocked is True

    # Reject deep nesting DoS iteratively without RecursionError
    deep = "[" * 120 + "1" + "]" * 120
    with pytest.raises(StrictJsonAdmissionError) as exc_depth:
        admit_json_payload(deep, max_depth=64)
    assert exc_depth.value.code == "AST_MAX_DEPTH_EXCEEDED"
