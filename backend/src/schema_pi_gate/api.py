"""FastAPI 8-route application for schema-pi-contract-gate."""

from __future__ import annotations

import math
import os
import pathlib
import statistics
import uuid
from collections.abc import Callable, Coroutine
from functools import lru_cache
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import Response

from .admission import StrictJsonAdmissionError, admit_json_payload
from .engine import HardenedContractEngine, check_inline_schema
from .guards import (
    PiResourceGuard,
    ResourceBudgetError,
    SystemSnapshot,
    baseline_path,
    verify_upstream_baseline,
)
from .models import (
    AuditEventsResponse,
    BaselineOutcome,
    BatchItemResult,
    BatchValidateRequest,
    BatchValidateResponse,
    BenchmarksLatestResponse,
    ContractsResponse,
    ErrorResponse,
    HardenedOutcome,
    HealthResponse,
    RedactionSpan,
    RedactRequest,
    RedactResponse,
    TelemetryResponse,
    ValidateRequest,
    ValidateResponse,
)
from .presets import PRESET_MAP, PRESETS
from .provenance import load_verified_benchmarks
from .redactor import SecretRedactor
from .storage import WalAuditStore

_SERVICE_VERSION = "1.0.0"


_ENVELOPE_CAP = 16 * 1024 * 1024
_POST_ERRORS: dict[int | str, dict[str, Any]] = {
    code: {"model": ErrorResponse} for code in (400, 413, 422, 503)
}
_VALIDATION_ERRORS: dict[int | str, dict[str, Any]] = {
    **_POST_ERRORS,
    404: {"model": ErrorResponse},
}


class _JsonRequest(Request):
    """Bound streamed bodies before FastAPI reads them and parse each envelope once."""

    async def body(self) -> bytes:
        if not hasattr(self, "_body"):
            data = bytearray()
            async for chunk in self.stream():
                if len(data) + len(chunk) > _ENVELOPE_CAP:
                    raise HTTPException(413)
                data.extend(chunk)
            self._body = bytes(data)
        return self._body

    async def json(self) -> Any:
        try:
            raw = (await self.body()).decode("utf-8")
            return admit_json_payload(
                raw, max_bytes=_ENVELOPE_CAP, max_nodes=25_000, max_depth=128
            ).data
        except (UnicodeDecodeError, StrictJsonAdmissionError) as exc:
            raise HTTPException(400) from exc


class _JsonRoute(APIRoute):
    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handler = super().get_route_handler()

        async def invoke(request: Request) -> Response:
            return await handler(_JsonRequest(request.scope, request.receive))

        return invoke


def _error(status: int, code: str, detail: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"detail": detail, "error_code": code})


def _validate_one(
    engine: HardenedContractEngine,
    schema: dict[str, Any],
    text: str,
    body: ValidateRequest | BatchValidateRequest,
    snap: SystemSnapshot,
) -> tuple[bool, bool, HardenedOutcome | None, BaselineOutcome | None]:
    throttled = snap.thermal_state == "THROTTLED"
    only_baseline = body.mode == "upstream_baseline"
    admitted, pickle_blocked, gate = engine.validate_hardened(
        schema_json={} if only_baseline else schema,
        payload_text=text,
        max_depth=min(body.max_depth, 32) if throttled else body.max_depth,
        max_nodes=min(body.max_nodes, 12_500) if throttled else body.max_nodes,
    )
    baseline = None
    if body.mode != "hardened":
        if not admitted or gate.status == "BLOCKED":
            baseline = BaselineOutcome(
                status="SKIPPED",
                valid=False,
                latency_ms=0.0,
                leaked_secrets=False,
                error_code="SKIPPED_PICKLE_BLOCKED" if pickle_blocked else gate.error_code,
                diagnostics=["Baseline skipped by the admission or schema safety policy."],
            )
        else:
            baseline = engine.validate_upstream_baseline(schema_json=schema, payload_text=text)
    return admitted, pickle_blocked, None if only_baseline else gate, baseline


def _default_repo_root() -> pathlib.Path:
    if (pathlib.Path(__file__).parent / "upstream_baseline").is_dir():
        return pathlib.Path.cwd()
    return pathlib.Path(__file__).resolve().parents[3]


def _resolve_schema(
    *,
    contract_id: str | None,
    contract_schema: dict[str, Any] | None,
) -> tuple[str, dict[str, Any]]:
    if contract_schema is not None:
        try:
            check_inline_schema(contract_schema)
        except ValueError as exc:
            raise HTTPException(422, detail="INVALID_CONTRACT_SCHEMA") from exc
        return SecretRedactor().redact(contract_id or "inline-custom")[0], contract_schema
    if contract_id:
        preset = PRESET_MAP.get(contract_id)
        if preset is None:
            raise HTTPException(404, detail="UNKNOWN_CONTRACT")
        return preset.id, preset.contract_schema
    raise HTTPException(400, detail="MISSING_CONTRACT")


def create_app(
    *,
    repo_root: pathlib.Path | None = None,
    db_path: pathlib.Path | None = None,
    metrics_path: pathlib.Path | None = None,
) -> FastAPI:
    """Create configured FastAPI app with 8 deterministic CPU-local routes."""
    root = repo_root or _default_repo_root()
    baseline_dir = root / "backend" / "upstream_baseline" if repo_root else baseline_path()
    resolved_db = db_path or pathlib.Path(
        os.environ.get("CONTRACT_GATE_DB_PATH", str(root / "data" / "contract_gate.sqlite3"))
    )
    resolved_metrics = metrics_path or pathlib.Path(
        os.environ.get("CONTRACT_GATE_METRICS_PATH", str(root / "docs" / "test_metrics.json"))
    )

    guard = PiResourceGuard()
    engine = HardenedContractEngine(baseline_dir=baseline_dir)

    @lru_cache(maxsize=1)
    def audit_store() -> WalAuditStore:
        return WalAuditStore(resolved_db)

    redactor = SecretRedactor()

    app = FastAPI(
        title="schema-pi-contract-gate",
        version=_SERVICE_VERSION,
        responses={500: {"model": ErrorResponse}},
        description="Hardened CPU-local schema contract validation and credential redaction gate for Raspberry Pi 4B.",
    )

    app.router.route_class = _JsonRoute
    cors_raw = os.environ.get(
        "CONTRACT_GATE_CORS_ORIGINS",
        "http://127.0.0.1:5173,http://localhost:5173",
    )
    cors_origins = [
        origin.strip() for origin in cors_raw.split(",") if origin.strip() and origin.strip() != "*"
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_request: Request, _exc: RequestValidationError) -> JSONResponse:
        return _error(422, "INVALID_REQUEST", "Invalid request parameters.")

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        messages = {
            "MISSING_CONTRACT": "Either contract_id or contract_schema must be provided.",
            "UNKNOWN_CONTRACT": "Unknown contract_id.",
            "INVALID_CONTRACT_SCHEMA": "Invalid inline contract schema.",
        }
        if exc.detail in messages:
            return _error(exc.status_code, exc.detail, messages[exc.detail])
        if exc.status_code == 413:
            return _error(413, "PAYLOAD_BYTE_CAP_EXCEEDED", "Request exceeds the byte limit.")
        return _error(exc.status_code, "INVALID_REQUEST", "Request rejected.")

    @app.exception_handler(Exception)
    async def _internal_error(_request: Request, _exc: Exception) -> JSONResponse:
        return _error(500, "INTERNAL_ERROR", "Unable to complete request.")

    @app.exception_handler(ResourceBudgetError)
    async def _handle_budget_error(_request: Request, exc: ResourceBudgetError) -> JSONResponse:
        return JSONResponse(
            status_code=503,
            content={"detail": exc.message, "error_code": exc.code},
        )

    @app.get(
        "/health",
        response_model=HealthResponse,
        tags=["system"],
        responses={503: {"model": ErrorResponse}},
    )
    def health() -> HealthResponse:
        snap = guard.snapshot()
        _ok, _meta_sha, upstream_commit = verify_upstream_baseline(baseline_dir)
        return HealthResponse(
            status="ok",
            service="schema-pi-contract-gate",
            version=_SERVICE_VERSION,
            upstream_commit=upstream_commit if _ok else "",
            thermal_state=snap.thermal_state,
            ram_within_cap=snap.ram_within_cap,
        )

    @app.get(
        "/api/system/telemetry",
        response_model=TelemetryResponse,
        tags=["system"],
        responses={503: {"model": ErrorResponse}},
    )
    def system_telemetry() -> TelemetryResponse:
        snap = guard.snapshot()
        baseline_ok, meta_sha, _commit = verify_upstream_baseline(baseline_dir)
        return TelemetryResponse(
            ram_cap_mb=snap.ram_cap_mb,
            process_rss_mb=snap.process_rss_mb,
            system_used_mb=snap.system_used_mb,
            system_total_mb=snap.system_total_mb,
            headroom_mb=snap.headroom_mb,
            ram_within_cap=snap.ram_within_cap,
            thermal_c=snap.thermal_c,
            thermal_warn_c=snap.thermal_warn_c,
            thermal_trip_c=snap.thermal_trip_c,
            thermal_state=snap.thermal_state,
            sqlite_wal_mode=audit_store().wal_mode,
            sqlite_synchronous=audit_store().synchronous,
            upstream_baseline_verified=baseline_ok,
            upstream_meta_sha256=meta_sha,
        )

    @app.get("/api/contracts", response_model=ContractsResponse, tags=["contracts"])
    def list_contracts() -> ContractsResponse:
        return ContractsResponse(contracts=list(PRESETS))

    @app.post(
        "/api/validate",
        response_model=ValidateResponse,
        tags=["validation"],
        responses=_VALIDATION_ERRORS,
    )
    def validate_payload(body: ValidateRequest) -> ValidateResponse:
        snap = guard.enforce(requested_batch_size=1)
        resolved_id, schema_obj = _resolve_schema(
            contract_id=body.contract_id,
            contract_schema=body.contract_schema,
        )
        request_id = f"req_{uuid.uuid4().hex[:12]}"
        rfc_admitted, pickle_blocked, hardened_out, baseline_out = _validate_one(
            engine, schema_obj, body.payload_text, body, snap
        )

        if body.record_audit:
            audit_status: str
            if hardened_out is not None:
                audit_status = hardened_out.status
                audit_code = hardened_out.error_code
                audit_lat = hardened_out.latency_ms
                audit_redactions = max(
                    hardened_out.redactions_count,
                    int(bool(baseline_out and baseline_out.leaked_secrets)),
                )
                audit_preview = (
                    hardened_out.diagnostics[0].message
                    if hardened_out.diagnostics
                    else "Validation passed."
                )
            elif baseline_out is not None:
                audit_status = baseline_out.status
                audit_code = baseline_out.error_code
                audit_lat = baseline_out.latency_ms
                audit_redactions = int(baseline_out.leaked_secrets)
                audit_preview = (
                    baseline_out.diagnostics[0] if baseline_out.diagnostics else "Baseline passed."
                )
            else:
                audit_status = "FAILED"
                audit_code = "NO_MODE_EXECUTED"
                audit_lat = 0.0
                audit_redactions = 0
                audit_preview = "No mode executed."

            audit_store().record_event(
                request_id=request_id,
                contract_id=resolved_id,
                mode=body.mode,
                status=audit_status,
                error_code=audit_code,
                latency_ms=audit_lat,
                redactions_count=audit_redactions,
                diagnostic_preview=audit_preview,
            )

        return ValidateResponse(
            request_id=request_id,
            contract_id=resolved_id,
            mode=body.mode,
            rfc8259_admitted=rfc_admitted,
            pickle_blocked=pickle_blocked,
            thermal_state=snap.thermal_state,
            hardened=hardened_out,
            baseline=baseline_out,
        )

    @app.post(
        "/api/validate/batch",
        response_model=BatchValidateResponse,
        tags=["validation"],
        responses=_VALIDATION_ERRORS,
    )
    def validate_batch(body: BatchValidateRequest) -> BatchValidateResponse:
        snap = guard.enforce(requested_batch_size=len(body.payloads))
        resolved_id, schema_obj = _resolve_schema(
            contract_id=body.contract_id,
            contract_schema=body.contract_schema,
        )
        request_id = f"batch_{uuid.uuid4().hex[:12]}"
        results: list[BatchItemResult] = []
        latencies: list[float] = []
        passed_count = 0
        failed_count = 0
        blocked_count = 0
        total_redactions = 0

        for idx, item_text in enumerate(body.payloads):
            if idx:
                snap = guard.enforce(requested_batch_size=len(body.payloads))
            _, _, gate, baseline = _validate_one(engine, schema_obj, item_text, body, snap)
            # In compare mode the hardened outcome determines admission.
            if gate is not None:
                status = gate.status
                count = max(gate.redactions_count, int(bool(baseline and baseline.leaked_secrets)))
                code = gate.error_code
                latency = gate.latency_ms + (baseline.latency_ms if baseline else 0.0)
            elif baseline is not None:
                status = (
                    "BLOCKED"
                    if baseline.status == "SKIPPED"
                    else ("PASSED" if baseline.valid else "FAILED")
                )
                count = int(baseline.leaked_secrets)
                code = baseline.error_code
                latency = baseline.latency_ms
            else:
                raise RuntimeError("Missing validation outcome")
            latencies.append(latency)
            total_redactions += count
            if status == "PASSED":
                passed_count += 1
            elif status == "BLOCKED":
                blocked_count += 1
            else:
                failed_count += 1
            results.append(
                BatchItemResult(
                    index=idx,
                    status=status,
                    latency_ms=latency,
                    redactions_count=count,
                    error_code=code,
                )
            )

        sorted_lat = sorted(latencies)
        p50 = round(statistics.median(sorted_lat), 3) if sorted_lat else 0.0
        p95_idx = math.ceil(0.95 * len(sorted_lat)) - 1
        p95 = round(sorted_lat[p95_idx], 3) if sorted_lat else 0.0

        audit_store().record_event(
            request_id=request_id,
            contract_id=resolved_id,
            mode=f"batch:{body.mode}",
            status="PASSED" if failed_count == 0 and blocked_count == 0 else "FAILED",
            error_code=None
            if failed_count == 0 and blocked_count == 0
            else "BATCH_CONTAINS_REJECTIONS",
            latency_ms=p95,
            redactions_count=total_redactions,
            diagnostic_preview=f"Batch {len(body.payloads)} items: {passed_count} passed, {failed_count} failed, {blocked_count} blocked.",
        )

        return BatchValidateResponse(
            request_id=request_id,
            total_items=len(body.payloads),
            passed_count=passed_count,
            failed_count=failed_count,
            blocked_count=blocked_count,
            total_redactions=total_redactions,
            p50_ms=p50,
            p95_ms=p95,
            thermal_state=snap.thermal_state,
            results=results,
        )

    @app.post(
        "/api/redact", response_model=RedactResponse, tags=["security"], responses=_POST_ERRORS
    )
    def redact_text(body: RedactRequest) -> RedactResponse:
        guard.enforce(requested_batch_size=1)
        redacted, spans = redactor.redact(body.text)
        classes = sorted({s.secret_class for s in spans})
        return RedactResponse(
            redacted_text=redacted,
            total_redactions=len(spans),
            classes_detected=classes,
            spans=[
                RedactionSpan(
                    secret_class=s.secret_class,
                    start=s.start,
                    end=s.end,
                    length=s.end - s.start,
                    replacement=s.replacement,
                )
                for s in spans
            ],
        )

    @app.get("/api/benchmarks/latest", response_model=BenchmarksLatestResponse, tags=["benchmarks"])
    def latest_benchmarks() -> BenchmarksLatestResponse:
        provenance_ok, drift, drifted_files, passed, total, payload = load_verified_benchmarks(
            repo_root=root,
            metrics_path=resolved_metrics,
        )
        return BenchmarksLatestResponse(
            provenance_verified=provenance_ok,
            drift_detected=drift,
            drifted_files=drifted_files,
            ci_gates_passed=passed,
            ci_gates_total=total,
            metrics=payload,
        )

    @app.get(
        "/api/audit/events",
        response_model=AuditEventsResponse,
        tags=["audit"],
        responses={422: {"model": ErrorResponse}},
    )
    def audit_events(limit: int = Query(default=25, ge=1, le=200)) -> AuditEventsResponse:
        total, events = audit_store().list_events(limit=limit)
        return AuditEventsResponse(
            wal_mode=audit_store().wal_mode,
            synchronous=audit_store().synchronous,
            total_events=total,
            events=events,
        )

    return app


app = create_app()
