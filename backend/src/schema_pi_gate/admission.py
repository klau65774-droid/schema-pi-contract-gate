"""Anti-pickle and strict RFC-8259 JSON admission gate."""

from __future__ import annotations

import base64
import binascii
import json
import math
from dataclasses import dataclass
from typing import Any

_PICKLE_OPCODES = (
    b"\x80\x02",
    b"\x80\x03",
    b"\x80\x04",
    b"\x80\x05",
    b"c__builtin__",
    b"cbuiltins\n",
    b"cos\nsystem",
    b"cposix\nsystem",
    b"csubprocess\n",
)


class StrictJsonAdmissionError(ValueError):
    """Raised when input violates anti-pickle or RFC-8259 admission rules."""

    def __init__(self, code: str, message: str, *, pickle_blocked: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.pickle_blocked = pickle_blocked


@dataclass(frozen=True)
class AdmissionResult:
    """Validated JSON object together with structural metrics."""

    data: Any
    byte_length: int
    nodes_count: int
    max_depth_seen: int


def _looks_like_base64_pickle(text: str) -> bool:
    stripped = text.strip()
    if len(stripped) < 4 or not stripped.startswith("g"):
        return False
    # The third base64 character also depends on the first opcode after PROTO.
    compact = "".join(stripped.split())
    try:
        prefix = base64.b64decode(compact[:4], altchars=b"-_", validate=True)
        if not prefix.startswith(_PICKLE_OPCODES[:4]):
            return False
        decoded = base64.b64decode(
            compact + "=" * (-len(compact) % 4), altchars=b"-_", validate=True
        )
    except (binascii.Error, ValueError):
        return False
    return decoded.endswith(b".")


def _check_anti_pickle(raw_text: str) -> None:
    if raw_text.startswith("\ufeff"):
        raise StrictJsonAdmissionError(
            "RFC8259_BOM_REJECTED", "UTF-8 BOM is rejected under strict RFC-8259 admission."
        )

    envelope = raw_text.lstrip(" \t\r\n")
    for sig in _PICKLE_OPCODES:
        if envelope.startswith(sig.decode("latin1")):
            raise StrictJsonAdmissionError(
                "PICKLE_PAYLOAD_BLOCKED",
                "Unsafe Python pickle opcode signature blocked before parsing.",
                pickle_blocked=True,
            )

    if _looks_like_base64_pickle(raw_text):
        raise StrictJsonAdmissionError(
            "PICKLE_BASE64_BLOCKED",
            "Base64-encoded Python pickle envelope blocked before parsing.",
            pickle_blocked=True,
        )


def _reject_non_rfc8259_constant(token: str) -> Any:
    raise StrictJsonAdmissionError(
        "RFC8259_NON_FINITE_CONSTANT",
        f"Non-RFC-8259 numeric constant '{token}' is rejected.",
    )


def _finite_float(token: str) -> float:
    number = float(token)
    if not math.isfinite(number):
        raise StrictJsonAdmissionError(
            "RFC8259_NON_FINITE_CONSTANT", "Number exceeds finite range."
        )
    return number


def _check_unicode(value: str) -> None:
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise StrictJsonAdmissionError(
            "RFC8259_INVALID_UTF8", "Unpaired surrogate in JSON."
        ) from exc


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, value in pairs:
        _check_unicode(key)
        if key in obj:
            raise StrictJsonAdmissionError(
                "RFC8259_DUPLICATE_KEY",
                "Duplicate JSON object key is rejected under strict RFC-8259.",
            )
        obj[key] = value
    return obj


def _measure_structure_iteratively(root: Any, *, max_depth: int, max_nodes: int) -> tuple[int, int]:
    """Iteratively inspect depth and node count without risking Python RecursionError."""
    stack: list[tuple[Any, int]] = [(root, 1)]
    nodes = 0
    deepest = 0

    while stack:
        current, depth = stack.pop()
        nodes += 1
        if depth > deepest:
            deepest = depth
        if depth > max_depth:
            raise StrictJsonAdmissionError(
                "AST_MAX_DEPTH_EXCEEDED",
                f"Payload nesting depth {depth} exceeds limit {max_depth}.",
            )
        if nodes > max_nodes:
            raise StrictJsonAdmissionError(
                "AST_MAX_NODES_EXCEEDED",
                f"Payload AST node count exceeds limit {max_nodes}.",
            )

        if isinstance(current, str):
            _check_unicode(current)
        elif isinstance(current, (dict, list)):
            if nodes + len(stack) + len(current) > max_nodes:
                raise StrictJsonAdmissionError(
                    "AST_MAX_NODES_EXCEEDED", f"Payload AST node count exceeds limit {max_nodes}."
                )
            for item in current.values() if isinstance(current, dict) else current:
                stack.append((item, depth + 1))

    return nodes, deepest


def admit_json_payload(
    raw_text: str,
    *,
    max_bytes: int = 2_097_152,
    max_depth: int = 64,
    max_nodes: int = 25_000,
) -> AdmissionResult:
    """Validate raw text against anti-pickle and strict RFC-8259 JSON admission rules."""
    if not isinstance(raw_text, str):
        raise StrictJsonAdmissionError("RFC8259_INVALID_TYPE", "Payload must be a UTF-8 string.")

    try:
        encoded = raw_text.encode("utf-8", errors="strict")
    except UnicodeEncodeError as exc:
        raise StrictJsonAdmissionError(
            "RFC8259_INVALID_UTF8", "Invalid UTF-8 surrogate sequence."
        ) from exc

    byte_len = len(encoded)
    if byte_len == 0:
        raise StrictJsonAdmissionError("RFC8259_EMPTY_PAYLOAD", "Payload must not be empty.")
    if byte_len > max_bytes:
        raise StrictJsonAdmissionError(
            "PAYLOAD_BYTE_CAP_EXCEEDED",
            f"Payload byte size {byte_len} exceeds cap {max_bytes}.",
        )

    _check_anti_pickle(raw_text)
    try:
        parsed = json.loads(
            raw_text,
            parse_float=_finite_float,
            parse_constant=_reject_non_rfc8259_constant,
            object_pairs_hook=_reject_duplicate_keys,
        )
    except StrictJsonAdmissionError:
        raise
    except RecursionError as exc:
        raise StrictJsonAdmissionError(
            "AST_MAX_DEPTH_EXCEEDED",
            f"Payload nesting depth exceeds parser limit {max_depth}.",
        ) from exc
    except json.JSONDecodeError as exc:
        raise StrictJsonAdmissionError(
            "RFC8259_SYNTAX_ERROR",
            f"Invalid RFC-8259 JSON at line {exc.lineno}, column {exc.colno}: {exc.msg}.",
        ) from exc
    except ValueError as exc:
        raise StrictJsonAdmissionError(
            "RFC8259_NUMBER_RANGE", "Integer exceeds parser limit."
        ) from exc

    # A JSON string can itself be a transport envelope. Do not scan arbitrary
    # JSON subfields or deserialize any suspected pickle.
    if isinstance(parsed, str) and _looks_like_base64_pickle(parsed):
        raise StrictJsonAdmissionError(
            "PICKLE_BASE64_BLOCKED", "Base64 pickle envelope blocked.", pickle_blocked=True
        )
    if isinstance(parsed, str) and parsed.endswith(".") and parsed.startswith("\x80"):
        _check_anti_pickle(parsed)

    nodes_count, max_depth_seen = _measure_structure_iteratively(
        parsed,
        max_depth=max_depth,
        max_nodes=max_nodes,
    )
    return AdmissionResult(
        data=parsed,
        byte_length=byte_len,
        nodes_count=nodes_count,
        max_depth_seen=max_depth_seen,
    )
