"""Built-in Raspberry Pi 4B edge AI contract presets."""

from __future__ import annotations

import json

from .models import ContractPreset


def _build_presets() -> tuple[ContractPreset, ...]:
    telemetry_schema = {
        "type": "object",
        "required": ["device_id", "temp_c", "ram_used_mb", "status"],
        "additionalProperties": False,
        "properties": {
            "device_id": {"type": "string", "pattern": "^pi4b-[a-z0-9-]{2,24}$"},
            "temp_c": {"type": "number", "minimum": 0.0, "maximum": 95.0},
            "ram_used_mb": {"type": "integer", "minimum": 32, "maximum": 4096},
            "status": {"type": "string", "enum": ["NOMINAL", "THROTTLED", "TRIPPED"]},
            "model_tag": {"type": "string", "minLength": 2, "maxLength": 64},
        },
    }
    telemetry_sample = json.dumps(
        {
            "device_id": "pi4b-edge-01",
            "temp_c": 54.8,
            "ram_used_mb": 1480,
            "status": "NOMINAL",
            "model_tag": "slm-int4-cpu",
        },
        indent=2,
    )
    telemetry_adv = json.dumps(
        {**json.loads(telemetry_sample), "auth": " ".join(("Bearer", "demo_" + "01ab" * 7))},
        indent=2,
    )

    tool_schema = {
        "type": "object",
        "required": ["tool_name", "call_id", "arguments"],
        "additionalProperties": False,
        "properties": {
            "tool_name": {"type": "string", "enum": ["read_sensor", "flush_wal", "route_intent"]},
            "call_id": {"type": "string", "pattern": "^call_[a-zA-Z0-9_-]{6,32}$"},
            "arguments": {
                "type": "object",
                "required": ["zone"],
                "additionalProperties": False,
                "properties": {
                    "zone": {"type": "string", "minLength": 2, "maxLength": 32},
                    "sample_hz": {"type": "integer", "minimum": 1, "maximum": 1000},
                },
            },
        },
    }
    tool_sample = json.dumps(
        {
            "tool_name": "read_sensor",
            "call_id": "call_pi4b_9012",
            "arguments": {"zone": "cortex-a72", "sample_hz": 50},
        },
        indent=2,
    )
    tool_adv = (
        '{"tool_name":"read_sensor","call_id":"call_pi4b_9012",'
        '"arguments":{"zone":"cortex-a72","zone":"override"}}'
    )

    wide_props = {
        f"sensor_ch_{i:03d}": {"type": "number", "minimum": -100.0, "maximum": 500.0}
        for i in range(64)
    }
    wide_schema = {
        "type": "object",
        "required": ["sensor_ch_000", "sensor_ch_031", "sensor_ch_063"],
        "additionalProperties": False,
        "properties": wide_props,
    }
    wide_sample = json.dumps(
        {f"sensor_ch_{i:03d}": round(21.5 + i * 0.25, 2) for i in range(64)}, indent=2
    )
    wide_adv = json.dumps(
        {f"sensor_ch_{i:03d}": 22.0 for i in range(63)} | {"rogue_key": "injected"}
    )

    return (
        ContractPreset(
            id="pi-telemetry-v1",
            title="Pi 4B Edge Telemetry Envelope",
            description="Validates Cortex-A72 sensor and inference telemetry frames.",
            format="json_schema",
            contract_schema=telemetry_schema,
            sample_payload=telemetry_sample,
            adversarial_payload=telemetry_adv,
        ),
        ContractPreset(
            id="slm-tool-call-v1",
            title="SLM Tool-Call Envelope",
            description="Validates local small-language-model tool invocations and blocks duplicate keys.",
            format="json_schema",
            contract_schema=tool_schema,
            sample_payload=tool_sample,
            adversarial_payload=tool_adv,
        ),
        ContractPreset(
            id="package-manifest-v1",
            title="Package Manifest",
            description="Checks package names, versions and dependency maps.",
            format="json_schema",
            contract_schema={
                "type": "object",
                "required": ["name", "version"],
                "properties": {
                    "name": {"type": "string", "minLength": 1},
                    "version": {"type": "string", "pattern": r"^\d+\.\d+\.\d+$"},
                    "dependencies": {"type": "object", "additionalProperties": {"type": "string"}},
                },
            },
            sample_payload=json.dumps({"name": "sensor-gate", "version": "1.0.0"}, indent=2),
            adversarial_payload=json.dumps({"name": "sensor-gate", "version": 1}),
        ),
        ContractPreset(
            id="draft-07-v1",
            title="Draft-07 Sensor Batch",
            description="Checks a bounded array using a local Draft-07 definition.",
            format="json_schema",
            contract_schema={
                "$schema": "http://json-schema.org/draft-07/schema#",
                "definitions": {"reading": {"type": "number", "minimum": 0}},
                "type": "array",
                "minItems": 1,
                "maxItems": 64,
                "items": {"$ref": "#/definitions/reading"},
            },
            sample_payload="[0, 12.5, 37]",
            adversarial_payload="[0, -1]",
        ),
        ContractPreset(
            id="wide-key-dispatch-v1",
            title="Wide 64-Channel Sensor Frame",
            description="Demonstrates O(1) hash key dispatch vs upstream O(K*M) quadratic key scan.",
            format="json_schema",
            contract_schema=wide_schema,
            sample_payload=wide_sample,
            adversarial_payload=wide_adv,
        ),
    )


PRESETS: tuple[ContractPreset, ...] = _build_presets()
PRESET_MAP: dict[str, ContractPreset] = {preset.id: preset for preset in PRESETS}
