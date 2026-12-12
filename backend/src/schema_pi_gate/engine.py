"""Hardened CPU-local schema validation engine with O(1) key dispatch and upstream baseline bridge."""

from __future__ import annotations

import copy
import hashlib
import json
import math
import pathlib
import re
import time
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from types import ModuleType
from typing import Any

from pydantic_core import SchemaError, SchemaValidator, core_schema

from .admission import StrictJsonAdmissionError, admit_json_payload
from .guards import baseline_path, verify_upstream_baseline
from .models import BaselineOutcome, DiagnosticEntry, HardenedOutcome
from .redactor import SecretRedactor

_MAX_REGEX_PATTERN_LEN = 512
_MAX_REGEX_INPUT_LEN = 16_384

_PATTERN_TOKENS = re.compile(r"\\.|\[(?:\\.|[^\]\\])*\]|\(\?:|\{\d+(?:,\d*)?\}|.")
_JSON_TYPES = frozenset(("object", "array", "number", "integer", "string", "boolean", "null"))


class _ValidationBlocked(Exception):
    def __init__(self, code: str) -> None:
        self.code = code


@dataclass(frozen=True)
class _SafePattern:
    validator: SchemaValidator

    def search(self, value: str) -> bool | None:
        if len(value) > _MAX_REGEX_INPUT_LEN:
            raise _ValidationBlocked("REDOS_INPUT_CAP_EXCEEDED")
        return True if self.validator.isinstance_python(value) else None


class RegexSafetyError(ValueError):
    """Raised when a regex pattern poses catastrophic backtracking risk."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@lru_cache(maxsize=16)
def check_regex_safety(pattern: str) -> _SafePattern:
    """Enforce nested-repeat policy, then use a non-backtracking matcher."""
    if len(pattern) > _MAX_REGEX_PATTERN_LEN:
        raise RegexSafetyError("REDOS_PATTERN_TOO_LONG", "Regex pattern exceeds length limit.")
    groups = [False]
    closed_repeat = False
    for match in _PATTERN_TOKENS.finditer(pattern):
        token = match.group()
        if token in ("(", "(?:"):
            groups.append(False)
        elif token == ")" and len(groups) > 1:
            closed_repeat = groups.pop()
            groups[-1] |= closed_repeat
            continue
        elif token in ("+", "*", "?") or token.startswith("{"):
            if closed_repeat:
                raise RegexSafetyError(
                    "REDOS_NESTED_QUANTIFIER", "Nested regex quantifiers are blocked."
                )
            groups[-1] = True
        closed_repeat = False
    try:
        return _SafePattern(
            SchemaValidator(core_schema.str_schema(pattern=pattern, regex_engine="rust-regex"))
        )
    except (SchemaError, OverflowError, ValueError) as exc:
        raise RegexSafetyError(
            "INVALID_REGEX_PATTERN", "Invalid or unsupported regex pattern."
        ) from exc


@dataclass
class _CompiledObject:
    """Pre-indexed O(1) literal property map and constraints for object schemas."""

    exact_props: dict[str, dict[str, Any] | bool]
    pattern_props: list[tuple[_SafePattern, dict[str, Any] | bool]]
    required: tuple[str, ...]
    additional_properties: bool | dict[str, Any]
    min_properties: int | None
    max_properties: int | None
    defaults: dict[str, Any]


@dataclass
class _ValidationCtx:
    """Mutable per-validation counters and diagnostics."""

    redactor: SecretRedactor
    max_depth: int
    max_nodes: int
    probing: int = 0
    work: int = 0
    nodes_visited: int = 0
    max_depth_seen: int = 0
    redactions_count: int = 0
    redacted_classes: set[str] = field(default_factory=set)
    diagnostics: list[DiagnosticEntry] = field(default_factory=list)

    def charge(self, amount: int) -> None:
        # Count repeated scans (e.g. enum, patternProperties and referenced objects).
        self.work += amount
        if self.work > self.max_nodes * 16:
            raise _ValidationBlocked("SCHEMA_NODE_BUDGET_EXCEEDED")

    def add_error(self, path: str, code: str, raw_message: str) -> None:
        if self.probing or len(self.diagnostics) >= 32:
            return
        cleaned, spans = self.redactor.redact(raw_message)
        safe_path, path_spans = self.redactor.redact(path)
        self.redactions_count += len(spans or path_spans)
        self.redacted_classes.update(sp.secret_class for sp in spans + path_spans)
        self.diagnostics.append(
            DiagnosticEntry(path=safe_path[:256], code=code, message=cleaned[:400])
        )


def _load_upstream_schema_module(baseline_dir: pathlib.Path) -> ModuleType:
    """Load pinned source directly without reading caches or changing global bytecode flags."""
    if not verify_upstream_baseline(baseline_dir)[0]:
        raise RuntimeError("Upstream baseline verification failed.")
    source = baseline_dir / "schema" / "__init__.py"
    module = ModuleType("_upstream_keleshev_schema")
    module.__file__ = str(source)
    code = source.read_bytes()
    if (
        hashlib.sha256(code).hexdigest()
        != "a238b2743dfd9657abdf1b1dc63467efe1d53048bc82a5f92a3d277547dc894e"
    ):
        raise RuntimeError("Baseline source changed during loading.")
    exec(compile(code, str(source), "exec", dont_inherit=True), module.__dict__)
    return module


def _json_type_matches(value: Any, expected: str) -> bool:
    if expected == "null":
        return value is None
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "integer":
        if isinstance(value, bool):
            return False
        if isinstance(value, int):
            return True
        if isinstance(value, float) and math.isfinite(value) and value.is_integer():
            return True
        return False
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "string":
        return isinstance(value, str)
    if expected == "array":
        return isinstance(value, list)
    if expected == "object":
        return isinstance(value, dict)
    return False


def _canonical_eq(a: Any, b: Any) -> bool:
    """JSON Schema equality distinguishing bool from int (True != 1, False != 0)."""
    if type(a) is bool or type(b) is bool:
        return type(a) is type(b) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_canonical_eq(x, y) for x, y in zip(a, b, strict=True))
    if isinstance(a, dict) and isinstance(b, dict):
        if a.keys() != b.keys():
            return False
        return all(_canonical_eq(a[k], b[k]) for k in a)
    return bool(type(a) is type(b) and a == b)


def _unique_key(value: Any) -> Any:
    if isinstance(value, dict):
        return frozenset((k, _unique_key(v)) for k, v in value.items())
    if isinstance(value, list):
        return tuple(_unique_key(item) for item in value)
    return (bool, value) if isinstance(value, bool) else value


def _check_baseline_work(schema: dict[str, Any], value: Any) -> None:
    """Bound the quadratic key scan in the unmodified comparison engine."""
    pending = [(schema, value)]
    remaining = 100_000
    while pending:
        node, item = pending.pop()
        if node.get("type") == "string" and "pattern" in node and isinstance(item, str):
            if len(item) > _MAX_REGEX_INPUT_LEN:
                raise _ValidationBlocked("REDOS_INPUT_CAP_EXCEEDED")
        props = node.get("properties")
        if node.get("type") == "object" and isinstance(props, dict) and isinstance(item, dict):
            remaining -= len(props) * max(1, len(item))
            if remaining < 0:
                raise _ValidationBlocked("BASELINE_WORK_CAP_EXCEEDED")
            for name in props.keys() & item.keys():
                if isinstance(props[name], dict):
                    pending.append((props[name], item[name]))


def _resolve_json_pointer(root: dict[str, Any], ref: str) -> dict[str, Any] | bool | None:
    if ref == "#":
        return root
    if not ref.startswith("#/"):
        return None
    parts = ref[2:].split("/")
    cur: Any = root
    for raw_part in parts:
        part = raw_part.replace("~1", "/").replace("~0", "~")
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif (
            isinstance(cur, list)
            and part.isascii()
            and part.isdecimal()
            and (part == "0" or not part.startswith("0"))
        ):
            try:
                cur = cur[int(part)]
            except (ValueError, IndexError):
                return None
        else:
            return None
    if isinstance(cur, (dict, bool)):
        return cur
    return None


def check_inline_schema(schema: dict[str, Any]) -> None:
    """Reject malformed known constraints before dispatch, including unused branches."""
    pending: list[Any] = [schema]
    pattern_count = 0
    while pending:
        node = pending.pop()
        if isinstance(node, bool):
            continue
        if not isinstance(node, dict):
            raise ValueError("Invalid schema node")
        if "type" in node:
            types = node["type"] if isinstance(node["type"], list) else [node["type"]]
            if not types or any(not isinstance(t, str) or t not in _JSON_TYPES for t in types):
                raise ValueError("Invalid type")
        for key in (
            "minLength",
            "maxLength",
            "minItems",
            "maxItems",
            "minProperties",
            "maxProperties",
        ):
            if key in node and (type(node[key]) is not int or node[key] < 0):
                raise ValueError("Invalid length")
        for key in ("minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf"):
            if key in node and type(node[key]) not in (int, float):
                raise ValueError("Invalid numeric bound")
        if node.get("multipleOf", 1) <= 0 or type(node.get("uniqueItems", False)) is not bool:
            raise ValueError("Invalid constraint")
        for key in ("$ref", "pattern"):
            if key in node and not isinstance(node[key], str):
                raise ValueError("Expected string")
        for key in ("required", "enum", "allOf", "anyOf", "oneOf", "prefixItems"):
            if key not in node:
                continue
            members = node[key]
            if not isinstance(members, list) or (key != "required" and not members):
                raise ValueError("Invalid schema array")
            if key == "required":
                if not all(isinstance(item, str) for item in members):
                    raise ValueError("Invalid property name")
            elif key != "enum":
                pending.extend(members)
        for key in ("properties", "patternProperties", "definitions", "$defs"):
            if key in node:
                if not isinstance(node[key], dict):
                    raise ValueError("Invalid schema map")
                pending.extend(node[key].values())
        pattern_count += int("pattern" in node) + len(node.get("patternProperties", {}))
        if pattern_count > 64:
            raise ValueError("Pattern count exceeds safety cap")
        for key in ("not", "additionalProperties", "additionalItems", "items"):
            if key in node:
                if key == "items" and isinstance(node[key], list):
                    pending.extend(node[key])
                else:
                    pending.append(node[key])


class HardenedContractEngine:
    """Hardened schema validator with O(1) key dispatch, ReDoS guard, and diagnostic redaction."""

    def __init__(self, baseline_dir: pathlib.Path | None = None) -> None:
        self.redactor = SecretRedactor()
        self.baseline_dir = baseline_dir or baseline_path()
        self._upstream_mod: ModuleType | None = None

    def _get_upstream_module(self) -> ModuleType:
        if self._upstream_mod is None:
            self._upstream_mod = _load_upstream_schema_module(self.baseline_dir)
        return self._upstream_mod

    @staticmethod
    def _compile_object(schema: dict[str, Any]) -> _CompiledObject:
        props_raw = schema.get("properties")
        exact_props: dict[str, dict[str, Any] | bool] = {}
        if isinstance(props_raw, dict):
            for k, v in props_raw.items():
                if isinstance(k, str) and isinstance(v, (dict, bool)):
                    exact_props[k] = v

        pattern_props: list[tuple[_SafePattern, dict[str, Any] | bool]] = []
        pat_raw = schema.get("patternProperties")
        if isinstance(pat_raw, dict):
            for pat_str, sub in pat_raw.items():
                if isinstance(pat_str, str) and isinstance(sub, (dict, bool)):
                    compiled_pat = check_regex_safety(pat_str)
                    pattern_props.append((compiled_pat, sub))

        req_raw = schema.get("required")
        required = tuple(str(x) for x in req_raw) if isinstance(req_raw, list) else ()

        add_raw = schema.get("additionalProperties", True)
        if isinstance(add_raw, bool):
            additional: bool | dict[str, Any] = add_raw
        elif isinstance(add_raw, dict):
            additional = add_raw
        else:
            additional = True

        defaults: dict[str, Any] = {}
        for k, sub in exact_props.items():
            if isinstance(sub, dict) and "default" in sub:
                defaults[k] = sub["default"]

        min_p = schema.get("minProperties")
        max_p = schema.get("maxProperties")
        min_prop_val = (
            int(min_p)
            if isinstance(min_p, (int, float))
            and not isinstance(min_p, bool)
            and math.isfinite(min_p)
            else None
        )
        max_prop_val = (
            int(max_p)
            if isinstance(max_p, (int, float))
            and not isinstance(max_p, bool)
            and math.isfinite(max_p)
            else None
        )
        return _CompiledObject(
            exact_props=exact_props,
            pattern_props=pattern_props,
            required=required,
            additional_properties=additional,
            min_properties=min_prop_val,
            max_properties=max_prop_val,
            defaults=defaults,
        )

    def _validate_node(
        self,
        schema: dict[str, Any] | bool,
        value: Any,
        root_schema: dict[str, Any],
        path: str,
        depth: int,
        ctx: _ValidationCtx,
        *,
        mutate_defaults: bool = False,
    ) -> bool:
        ctx.nodes_visited += 1
        if depth > ctx.max_depth_seen:
            ctx.max_depth_seen = depth
        if depth > ctx.max_depth:
            raise _ValidationBlocked("SCHEMA_DEPTH_EXCEEDED")
        if ctx.nodes_visited > ctx.max_nodes:
            raise _ValidationBlocked("SCHEMA_NODE_BUDGET_EXCEEDED")

        if isinstance(schema, bool):
            if not schema:
                ctx.add_error(path, "SCHEMA_FALSE", f"Value rejected by false schema at {path}.")
            return schema

        if "$ref" in schema and isinstance(schema["$ref"], str):
            target = _resolve_json_pointer(root_schema, schema["$ref"])
            if target is None:
                raise _ValidationBlocked("UNRESOLVED_REF")
            if not self._validate_node(
                target, value, root_schema, path, depth + 1, ctx, mutate_defaults=mutate_defaults
            ):
                return False

        ok = True

        # type check
        expected_type = schema.get("type")
        if isinstance(expected_type, str):
            if not _json_type_matches(value, expected_type):
                ctx.add_error(
                    path,
                    "TYPE_MISMATCH",
                    f"Expected type '{expected_type}' at {path}, received {type(value).__name__} ({value!r}).",
                )
                return False
        elif isinstance(expected_type, list):
            if not any(_json_type_matches(value, str(t)) for t in expected_type):
                ctx.add_error(
                    path,
                    "TYPE_MISMATCH",
                    f"Value at {path} did not match any expected type {expected_type!r}.",
                )
                return False

        # const / enum
        if "const" in schema:
            if not _canonical_eq(value, schema["const"]):
                ctx.add_error(
                    path, "CONST_MISMATCH", f"Value {value!r} at {path} does not equal const."
                )
                ok = False

        if "enum" in schema and isinstance(schema["enum"], list):
            ctx.charge(len(schema["enum"]))
            if not any(_canonical_eq(value, candidate) for candidate in schema["enum"]):
                ctx.add_error(
                    path, "ENUM_MISMATCH", f"Value {value!r} at {path} is not in allowed enum."
                )
                ok = False

        # numeric constraints
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if "minimum" in schema:
                min_val = schema["minimum"]
                if schema.get("exclusiveMinimum") is True:
                    if value <= min_val:
                        ctx.add_error(
                            path,
                            "EXCLUSIVE_MINIMUM_VIOLATION",
                            f"Value {value} <= {min_val} at {path}.",
                        )
                        ok = False
                elif value < min_val:
                    ctx.add_error(
                        path, "MINIMUM_VIOLATION", f"Value {value} < minimum {min_val} at {path}."
                    )
                    ok = False
            if "exclusiveMinimum" in schema:
                ex_min = schema["exclusiveMinimum"]
                if (
                    isinstance(ex_min, (int, float))
                    and not isinstance(ex_min, bool)
                    and value <= ex_min
                ):
                    ctx.add_error(
                        path, "EXCLUSIVE_MINIMUM_VIOLATION", f"Value {value} <= {ex_min} at {path}."
                    )
                    ok = False
            if "maximum" in schema:
                max_val = schema["maximum"]
                if schema.get("exclusiveMaximum") is True:
                    if value >= max_val:
                        ctx.add_error(
                            path,
                            "EXCLUSIVE_MAXIMUM_VIOLATION",
                            f"Value {value} >= {max_val} at {path}.",
                        )
                        ok = False
                elif value > max_val:
                    ctx.add_error(
                        path, "MAXIMUM_VIOLATION", f"Value {value} > maximum {max_val} at {path}."
                    )
                    ok = False
            if "exclusiveMaximum" in schema:
                ex_max = schema["exclusiveMaximum"]
                if (
                    isinstance(ex_max, (int, float))
                    and not isinstance(ex_max, bool)
                    and value >= ex_max
                ):
                    ctx.add_error(
                        path, "EXCLUSIVE_MAXIMUM_VIOLATION", f"Value {value} >= {ex_max} at {path}."
                    )
                    ok = False
            if "multipleOf" in schema:
                mult = schema["multipleOf"]
                if isinstance(mult, (int, float)) and not isinstance(mult, bool) and mult > 0:
                    try:
                        rem = Decimal(str(value)) % Decimal(str(mult))
                        is_mult = rem == 0
                    except (InvalidOperation, ZeroDivisionError, ValueError):
                        is_mult = False
                    if not is_mult:
                        ctx.add_error(
                            path,
                            "MULTIPLE_OF_VIOLATION",
                            f"Value {value} is not multipleOf {mult} at {path}.",
                        )
                        ok = False

        # string constraints
        if isinstance(value, str):
            if "minLength" in schema and len(value) < int(schema["minLength"]):
                ctx.add_error(
                    path,
                    "MIN_LENGTH_VIOLATION",
                    f"String length {len(value)} < minLength at {path}.",
                )
                ok = False
            if "maxLength" in schema and len(value) > int(schema["maxLength"]):
                ctx.add_error(
                    path,
                    "MAX_LENGTH_VIOLATION",
                    f"String length {len(value)} > maxLength at {path}.",
                )
                ok = False
            if "pattern" in schema and isinstance(schema["pattern"], str):
                ctx.charge(len(value) // 64)
                if len(value) > _MAX_REGEX_INPUT_LEN:
                    raise _ValidationBlocked("REDOS_INPUT_CAP_EXCEEDED")
                else:
                    try:
                        compiled = check_regex_safety(schema["pattern"])
                        if compiled.search(value) is None:
                            ctx.add_error(
                                path,
                                "PATTERN_MISMATCH",
                                f"String {value!r} failed pattern check at {path}.",
                            )
                            ok = False
                    except RegexSafetyError as exc:
                        raise _ValidationBlocked(exc.code) from exc

        # array constraints
        if isinstance(value, list):
            if "minItems" in schema and len(value) < int(schema["minItems"]):
                ctx.add_error(
                    path, "MIN_ITEMS_VIOLATION", f"Array length {len(value)} < minItems at {path}."
                )
                ok = False
            if "maxItems" in schema and len(value) > int(schema["maxItems"]):
                ctx.add_error(
                    path, "MAX_ITEMS_VIOLATION", f"Array length {len(value)} > maxItems at {path}."
                )
                ok = False
            if schema.get("uniqueItems") is True:
                seen_items: set[Any] = set()
                for idx, item in enumerate(value):
                    key = _unique_key(item)
                    if key in seen_items:
                        ctx.add_error(
                            path, "UNIQUE_ITEMS_VIOLATION", f"Duplicate item at {path}[{idx}]."
                        )
                        ok = False
                        break
                    seen_items.add(key)

            prefix_items = schema.get("prefixItems")
            items_schema = schema.get("items")
            if isinstance(prefix_items, list):
                for idx, item in enumerate(value):
                    if idx < len(prefix_items):
                        sub = prefix_items[idx]
                        if isinstance(sub, (dict, bool)) and not self._validate_node(
                            sub,
                            item,
                            root_schema,
                            f"{path}[{idx}]",
                            depth + 1,
                            ctx,
                            mutate_defaults=mutate_defaults,
                        ):
                            ok = False
                    elif isinstance(items_schema, (dict, bool)):
                        if not self._validate_node(
                            items_schema,
                            item,
                            root_schema,
                            f"{path}[{idx}]",
                            depth + 1,
                            ctx,
                            mutate_defaults=mutate_defaults,
                        ):
                            ok = False
            elif isinstance(items_schema, (dict, bool)):
                for idx, item in enumerate(value):
                    if not self._validate_node(
                        items_schema,
                        item,
                        root_schema,
                        f"{path}[{idx}]",
                        depth + 1,
                        ctx,
                        mutate_defaults=mutate_defaults,
                    ):
                        ok = False
            elif isinstance(items_schema, list):
                for idx, item in enumerate(value):
                    if idx < len(items_schema):
                        sub = items_schema[idx]
                        if isinstance(sub, (dict, bool)) and not self._validate_node(
                            sub,
                            item,
                            root_schema,
                            f"{path}[{idx}]",
                            depth + 1,
                            ctx,
                            mutate_defaults=mutate_defaults,
                        ):
                            ok = False
                    else:
                        add_items = schema.get("additionalItems", True)
                        if add_items is False:
                            ctx.add_error(
                                f"{path}[{idx}]",
                                "ADDITIONAL_ITEMS_FORBIDDEN",
                                f"Extra item at {path}[{idx}].",
                            )
                            ok = False
                        elif isinstance(add_items, (dict, bool)):
                            if not self._validate_node(
                                add_items,
                                item,
                                root_schema,
                                f"{path}[{idx}]",
                                depth + 1,
                                ctx,
                                mutate_defaults=mutate_defaults,
                            ):
                                ok = False

        # object constraints with O(1) literal key dispatch
        if isinstance(value, dict):
            try:
                ctx.charge(
                    len(schema.get("properties", {}))
                    + len(schema.get("required", []))
                    + len(value) * (1 + len(schema.get("patternProperties", {})))
                )
                compiled_obj = self._compile_object(schema)
            except RegexSafetyError as exc:
                raise _ValidationBlocked(exc.code) from exc

            if compiled_obj.min_properties is not None and len(value) < compiled_obj.min_properties:
                ctx.add_error(
                    path, "MIN_PROPERTIES_VIOLATION", f"Object at {path} has too few keys."
                )
                ok = False
            if compiled_obj.max_properties is not None and len(value) > compiled_obj.max_properties:
                ctx.add_error(
                    path, "MAX_PROPERTIES_VIOLATION", f"Object at {path} has too many keys."
                )
                ok = False

            for req_key in compiled_obj.required:
                if req_key not in value:
                    ctx.add_error(
                        f"{path}.{req_key}",
                        "MISSING_REQUIRED_KEY",
                        f"Missing required key '{req_key}' at {path}.",
                    )
                    ok = False

            if mutate_defaults:
                for def_key, def_val in compiled_obj.defaults.items():
                    if def_key not in value:
                        ctx.charge(len(json.dumps(def_val)))
                        value[def_key] = copy.deepcopy(def_val)

            for key, item_val in value.items():
                matched_prop = False
                exact_sub = compiled_obj.exact_props.get(key)
                if exact_sub is not None:
                    matched_prop = True
                    if not self._validate_node(
                        exact_sub,
                        item_val,
                        root_schema,
                        f"{path}.{key}",
                        depth + 1,
                        ctx,
                        mutate_defaults=mutate_defaults,
                    ):
                        ok = False

                for pat_re, pat_sub in compiled_obj.pattern_props:
                    ctx.charge(len(key) // 64)
                    if pat_re.search(key) is not None:
                        matched_prop = True
                        if not self._validate_node(
                            pat_sub,
                            item_val,
                            root_schema,
                            f"{path}.{key}",
                            depth + 1,
                            ctx,
                            mutate_defaults=mutate_defaults,
                        ):
                            ok = False

                if not matched_prop:
                    if compiled_obj.additional_properties is False:
                        ctx.add_error(
                            f"{path}.{key}",
                            "WRONG_KEY_FORBIDDEN",
                            f"Unexpected key '{key}' with value {item_val!r} at {path}.",
                        )
                        ok = False
                    elif isinstance(compiled_obj.additional_properties, dict):
                        if not self._validate_node(
                            compiled_obj.additional_properties,
                            item_val,
                            root_schema,
                            f"{path}.{key}",
                            depth + 1,
                            ctx,
                            mutate_defaults=mutate_defaults,
                        ):
                            ok = False

        # logical combinators: allOf, anyOf, oneOf, not
        if "allOf" in schema and isinstance(schema["allOf"], list):
            for idx, sub in enumerate(schema["allOf"]):
                if isinstance(sub, (dict, bool)) and not self._validate_node(
                    sub, value, root_schema, path, depth + 1, ctx, mutate_defaults=mutate_defaults
                ):
                    ok = False
                    if idx >= 16:
                        break

        def probe(sub: dict[str, Any] | bool) -> bool:
            # Probe errors are private to the branch. Its cost still counts, even on failure.
            ctx.probing += 1
            try:
                return self._validate_node(sub, value, root_schema, path, depth + 1, ctx)
            finally:
                ctx.probing -= 1

        if "anyOf" in schema and not any(probe(sub) for sub in schema["anyOf"]):
            ctx.add_error(path, "ANY_OF_MISMATCH", f"Value at {path} did not match anyOf branches.")
            ok = False
        if "oneOf" in schema:
            match_count = sum(probe(sub) for sub in schema["oneOf"])
            if match_count != 1:
                ctx.add_error(
                    path,
                    "ONE_OF_MISMATCH",
                    f"Value at {path} matched {match_count} branches of oneOf (expected 1).",
                )
                ok = False
        if "not" in schema and probe(schema["not"]):
            ctx.add_error(
                path, "NOT_CONDITION_VIOLATED", f"Value at {path} matched disallowed 'not' schema."
            )
            ok = False

        return ok

    def validate_hardened(
        self,
        *,
        schema_json: dict[str, Any],
        payload_text: str,
        max_depth: int = 64,
        max_nodes: int = 25_000,
        redact_diagnostics: bool = True,
    ) -> tuple[bool, bool, HardenedOutcome]:
        """Run strict admission and validation. Diagnostic masking is always enforced."""
        t0 = time.perf_counter()
        try:
            admitted = admit_json_payload(payload_text, max_depth=max_depth, max_nodes=max_nodes)
        except StrictJsonAdmissionError as exc:
            elapsed = round((time.perf_counter() - t0) * 1000.0, 3)
            msg, spans = self.redactor.redact(exc.message)
            redacted_count = len(spans)
            redacted_classes = sorted({s.secret_class for s in spans})
            return (
                False,
                exc.pickle_blocked,
                HardenedOutcome(
                    status="BLOCKED"
                    if exc.pickle_blocked or "CAP" in exc.code or "EXCEEDED" in exc.code
                    else "FAILED",
                    valid=False,
                    latency_ms=elapsed,
                    nodes_visited=0,
                    max_depth_seen=0,
                    redactions_count=redacted_count,
                    redacted_classes=redacted_classes,
                    error_code=exc.code,
                    diagnostics=[DiagnosticEntry(path="$", code=exc.code, message=msg)],
                    normalized_payload=None,
                ),
            )

        ctx = _ValidationCtx(
            redactor=self.redactor,
            max_depth=max_depth,
            max_nodes=max_nodes,
        )
        blocked = False
        try:
            valid = self._validate_node(
                schema_json, admitted.data, schema_json, "$", 1, ctx, mutate_defaults=True
            )
        except _ValidationBlocked as exc:
            blocked = True
            valid = False
            ctx.diagnostics.clear()
            ctx.add_error("$", exc.code, "Validation stopped by the schema safety policy.")
        except (ValueError, TypeError, OverflowError, AttributeError, RecursionError):
            valid = False
            ctx.add_error("$", "INVALID_CONTRACT_SCHEMA", "Invalid contract constraint.")
        elapsed = round((time.perf_counter() - t0) * 1000.0, 3)

        if valid:
            return (
                True,
                False,
                HardenedOutcome(
                    status="PASSED",
                    valid=True,
                    latency_ms=elapsed,
                    nodes_visited=ctx.nodes_visited,
                    max_depth_seen=ctx.max_depth_seen,
                    redactions_count=ctx.redactions_count,
                    redacted_classes=sorted(ctx.redacted_classes),
                    error_code=None,
                    diagnostics=[],
                    normalized_payload=admitted.data,
                ),
            )

        first_code = ctx.diagnostics[0].code if ctx.diagnostics else "SCHEMA_VALIDATION_FAILED"
        return (
            True,
            False,
            HardenedOutcome(
                status="BLOCKED" if blocked else "FAILED",
                valid=False,
                latency_ms=elapsed,
                nodes_visited=ctx.nodes_visited,
                max_depth_seen=ctx.max_depth_seen,
                redactions_count=ctx.redactions_count,
                redacted_classes=sorted(ctx.redacted_classes),
                error_code=first_code,
                diagnostics=ctx.diagnostics,
                normalized_payload=None,
            ),
        )

    def _translate_to_upstream_schema(self, schema_json: dict[str, Any], mod: ModuleType) -> Any:
        """Translate flat/nested JSON Schema object definitions into upstream keleshev/schema.Schema."""
        type_map: dict[str, Any] = {
            "string": str,
            "integer": int,
            "number": mod.Or(int, float),
            "boolean": bool,
            "array": list,
            "object": dict,
        }
        schema_cls = mod.Schema
        optional_cls = mod.Optional
        and_cls = mod.And

        def build(node: dict[str, Any]) -> Any:
            t = node.get("type")
            if t == "object" and isinstance(node.get("properties"), dict):
                required = (
                    set(node.get("required", []))
                    if isinstance(node.get("required"), list)
                    else set()
                )
                ignore_extra = bool(node.get("additionalProperties", True))
                mapping: dict[Any, Any] = {}
                for k, sub in node["properties"].items():
                    sub_validator = build(sub) if isinstance(sub, dict) else object
                    key_obj: Any = k if k in required else optional_cls(k)
                    mapping[key_obj] = sub_validator
                return schema_cls(mapping, ignore_extra_keys=ignore_extra)
            if t == "string" and isinstance(node.get("pattern"), str):
                # Keep the upstream validator, but never feed untrusted patterns to re.
                pattern = check_regex_safety(node["pattern"])
                return and_cls(str, pattern.search)
            if isinstance(t, str) and t in type_map:
                return type_map[t]
            return object

        validator = build(schema_json)
        return validator if isinstance(validator, schema_cls) else schema_cls(validator)

    def validate_upstream_baseline(
        self,
        *,
        schema_json: dict[str, Any],
        payload_text: str,
    ) -> BaselineOutcome:
        """Run unmodified upstream keleshev/schema baseline for side-by-side comparison."""
        t0 = time.perf_counter()
        mod = self._get_upstream_module()
        try:
            raw_obj = json.loads(payload_text)
        except Exception as exc:
            elapsed = round((time.perf_counter() - t0) * 1000.0, 3)
            msg = str(exc)
            return BaselineOutcome(
                status="FAILED",
                valid=False,
                latency_ms=elapsed,
                leaked_secrets=self.redactor.contains_secret(msg),
                error_code="BASELINE_JSON_ERROR",
                diagnostics=["Baseline could not parse the JSON payload."],
            )

        try:
            _check_baseline_work(schema_json, raw_obj)
            upstream_validator = self._translate_to_upstream_schema(schema_json, mod)
            upstream_validator.validate(raw_obj)
            elapsed = round((time.perf_counter() - t0) * 1000.0, 3)
            return BaselineOutcome(
                status="PASSED",
                valid=True,
                latency_ms=elapsed,
                leaked_secrets=False,
                error_code=None,
                diagnostics=[],
            )
        except (RegexSafetyError, _ValidationBlocked) as exc:
            return BaselineOutcome(
                status="SKIPPED",
                valid=False,
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
                leaked_secrets=False,
                error_code=exc.code,
                diagnostics=["Baseline skipped by the safety policy."],
            )
        except mod.SchemaError as exc:
            elapsed = round((time.perf_counter() - t0) * 1000.0, 3)
            err_text = str(exc)
            clean, spans = self.redactor.redact(err_text)
            return BaselineOutcome(
                status="FAILED",
                valid=False,
                latency_ms=elapsed,
                leaked_secrets=bool(spans),
                error_code="BASELINE_REJECTED",
                diagnostics=[clean[:400]],
            )
        except RecursionError:
            elapsed = round((time.perf_counter() - t0) * 1000.0, 3)
            return BaselineOutcome(
                status="CRASHED",
                valid=False,
                latency_ms=elapsed,
                leaked_secrets=False,
                error_code="BASELINE_RECURSION_CRASH",
                diagnostics=["Baseline recursion limit reached."],
            )
        except Exception as exc:
            elapsed = round((time.perf_counter() - t0) * 1000.0, 3)
            err_text = str(exc)
            return BaselineOutcome(
                status="CRASHED",
                valid=False,
                latency_ms=elapsed,
                leaked_secrets=self.redactor.contains_secret(err_text),
                error_code="BASELINE_UNHANDLED_EXCEPTION",
                diagnostics=["Baseline validation failed unexpectedly."],
            )
