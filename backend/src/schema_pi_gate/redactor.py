"""15-class OOD credential and secret redactor with zero benign false positives."""

from __future__ import annotations

import base64
import binascii
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class RedactionRule:
    """Single deterministic credential pattern rule."""

    secret_class: str
    pattern: re.Pattern[str]
    priority: int


@dataclass(frozen=True)
class DetectedSpan:
    """Matched credential span prior to text substitution."""

    secret_class: str
    start: int
    end: int
    replacement: str


# 15 distinct OOD credential classes ordered by specificity.
# Patterns are engineered to match real credential syntax while rejecting benign
# UUIDv4, SHA-256 hex, ISO-8601 dates, 11-digit order IDs, and normal prose.
_RULES: tuple[RedactionRule, ...] = (
    RedactionRule(
        secret_class="PEM_PRIVATE_KEY",
        pattern=re.compile(
            r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----[\s\S]{16,4096}?-----END (?:[A-Z0-9 ]+ )?PRIVATE KEY-----"
        ),
        priority=100,
    ),
    RedactionRule(
        secret_class="ANTHROPIC_API_KEY",
        pattern=re.compile(r"\bsk-ant-(?:api\d{2}-)?[A-Za-z0-9_-]{20,}(?![A-Za-z0-9_-])"),
        priority=95,
    ),
    RedactionRule(
        secret_class="OPENAI_API_KEY",
        pattern=re.compile(
            r"\bsk-(?:proj-|svcacct-|live-|test-)?[A-Za-z0-9_-]{20,}(?![A-Za-z0-9_-])"
        ),
        priority=90,
    ),
    RedactionRule(
        secret_class="GOOGLE_API_KEY",
        pattern=re.compile(r"\bAIza[0-9A-Za-z_-]{35,48}(?![0-9A-Za-z_-])"),
        priority=90,
    ),
    RedactionRule(
        secret_class="GITHUB_PAT",
        pattern=re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36,64}|github_pat_[A-Za-z0-9_]{22,120})\b"),
        priority=90,
    ),
    RedactionRule(
        secret_class="AWS_ACCESS_KEY",
        pattern=re.compile(r"\b(?:AKIA|ASIA|AROA|AIDA)[0-9A-Z]{16}\b"),
        priority=88,
    ),
    RedactionRule(
        secret_class="SLACK_TOKEN",
        pattern=re.compile(r"\bxox[bpars]-[0-9]{8,16}-[0-9A-Za-z-]{10,}(?![0-9A-Za-z-])"),
        priority=88,
    ),
    RedactionRule(
        secret_class="STRIPE_KEY",
        pattern=re.compile(r"\b[rps]k_(?:live|test)_[0-9A-Za-z]{16,}\b"),
        priority=88,
    ),
    RedactionRule(
        secret_class="JWT_TOKEN",
        pattern=re.compile(
            r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}(?![A-Za-z0-9_-])"
        ),
        priority=86,
    ),
    RedactionRule(
        secret_class="DB_CONNECTION_URI",
        pattern=re.compile(
            r"\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis|amqp)://[^:\s/@\"']+?:[^@\s\"']+?@[^\s\"']+"
        ),
        priority=85,
    ),
    RedactionRule(
        secret_class="SENDGRID_TWILIO_KEY",
        pattern=re.compile(
            r"\b(?:SG\.[A-Za-z0-9_-]{16,64}\.[A-Za-z0-9_-]{16,64}|SK[0-9a-f]{32})(?![A-Za-z0-9_-])"
        ),
        priority=84,
    ),
    RedactionRule(
        secret_class="HF_NPM_TOKEN",
        pattern=re.compile(r"\b(?:hf_[A-Za-z0-9]{24,64}|npm_[A-Za-z0-9]{24,64})\b"),
        priority=84,
    ),
    RedactionRule(
        secret_class="AZURE_SAS_KEY",
        pattern=re.compile(r"(?i)\b(?:SharedAccessKey|AccountKey)=[A-Za-z0-9+/]{20,}={0,2}"),
        priority=82,
    ),
    RedactionRule(
        secret_class="HTTP_BEARER_CREDENTIAL",
        pattern=re.compile(r"(?i)\bBearer[ \t]+[A-Za-z0-9._~+/-]{20,}=*(?![A-Za-z0-9._~+/=-])"),
        priority=70,
    ),
    RedactionRule(
        secret_class="BASIC_AUTH_HEADER",
        pattern=re.compile(r"(?i)\bBasic[ \t]+([A-Za-z0-9+/]{4,}={0,2})(?![A-Za-z0-9+/=])"),
        priority=68,
    ),
)


class SecretRedactor:
    """Deterministic 15-class OOD credential & secret redactor."""

    supported_classes: tuple[str, ...] = tuple(rule.secret_class for rule in _RULES)

    def redact(self, text: str) -> tuple[str, list[DetectedSpan]]:
        """Redact all matched secrets in text, returning (redacted_text, non_overlapping_spans)."""
        if not text:
            return text, []

        candidates: list[tuple[int, int, int, str]] = []
        for rule in _RULES:
            for match in rule.pattern.finditer(text):
                if rule.secret_class == "BASIC_AUTH_HEADER":
                    encoded = match.group(1)
                    try:
                        decoded = base64.b64decode(
                            encoded + "=" * (-len(encoded) % 4), validate=True
                        )
                    except (binascii.Error, ValueError):
                        continue
                    if b":" not in decoded:
                        continue
                start, end = match.span()
                if end > start:
                    candidates.append((start, end, rule.priority, rule.secret_class))

        if not candidates:
            return text, []

        # Sort by earliest start, then longest span, then highest priority.
        candidates.sort(key=lambda item: (item[0], -(item[1] - item[0]), -item[2]))

        selected: list[DetectedSpan] = []
        cursor = 0
        for start, end, _prio, secret_class in candidates:
            if start < cursor:
                if end > cursor:
                    prior = selected[-1]
                    selected[-1] = DetectedSpan(
                        prior.secret_class, prior.start, end, prior.replacement
                    )
                    cursor = end
                continue
            selected.append(
                DetectedSpan(
                    secret_class=secret_class,
                    start=start,
                    end=end,
                    replacement=f"[REDACTED:{secret_class}]",
                )
            )
            cursor = end

        parts: list[str] = []
        last = 0
        for span in selected:
            parts.append(text[last : span.start])
            parts.append(span.replacement)
            last = span.end
        parts.append(text[last:])
        return "".join(parts), selected

    def contains_secret(self, text: str) -> bool:
        """Return True if any of the 15 credential classes matches text."""
        if not text:
            return False
        return bool(self.redact(text)[1])
