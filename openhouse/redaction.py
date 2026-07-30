"""Central redaction helpers for logs and structured operational events."""

from __future__ import annotations

import re
from typing import Any


REDACTED = "[REDACTED]"
_SENSITIVE_KEYS = {
    "api_key",
    "apikey",
    "authorization",
    "bot_token",
    "cookie",
    "cookies",
    "credential",
    "credentials",
    "password",
    "proxy_password",
    "secret",
    "session",
    "session_id",
    "signature",
    "token",
}
_USERINFO = re.compile(r"(?P<scheme>https?://)[^/\s:@]+:[^/\s@]+@")
_BEARER = re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]+", re.IGNORECASE)
_TELEGRAM_TOKEN = re.compile(r"\b\d{6,12}:[A-Za-z0-9_-]{20,}\b")
_NAMED_VALUE = re.compile(
    r"(?P<prefix>"
    r"(?:api[_-]?key|authorization|bot[_-]?token|cookie|password|secret|"
    r"session(?:_id)?|signature|token)"
    r"\s*(?:=|:)\s*"
    r")"
    r"(?P<quote>['\"]?)"
    r"(?P<value>[^'\"\s,&}]+)"
    r"(?P=quote)",
    re.IGNORECASE,
)


def redact_text(value: Any) -> str:
    """Return text with common credential and session representations removed."""

    text = str(value)
    text = _USERINFO.sub(r"\g<scheme>[REDACTED]@", text)
    text = _BEARER.sub(f"Bearer {REDACTED}", text)
    text = _TELEGRAM_TOKEN.sub(REDACTED, text)
    return _NAMED_VALUE.sub(
        lambda match: f"{match.group('prefix')}{REDACTED}",
        text,
    )


def redact_value(value: Any, key: str | None = None) -> Any:
    """Recursively redact structured values while preserving their shape."""

    normalized_key = (key or "").strip().lower().replace("-", "_")
    if normalized_key in _SENSITIVE_KEYS:
        return REDACTED
    if isinstance(value, dict):
        return {
            item_key: redact_value(item_value, str(item_key))
            for item_key, item_value in value.items()
        }
    if isinstance(value, list):
        return [redact_value(item) for item in value]
    if isinstance(value, tuple):
        return tuple(redact_value(item) for item in value)
    if isinstance(value, str):
        return redact_text(value)
    return value
