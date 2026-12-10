"""Redaction: internal implementation behind the existing SMC launcher."""

from __future__ import annotations

import re
from typing import Any


_SENSITIVE_KEYWORDS = (
    "token",
    "code",
    "password",
    "secret",
    "credential",
    "access_key",
    "request_text",
)


def _redact_sensitive(value: Any, key: str = "") -> Any:
    """Redact CLI argument logs before they are written."""
    key_lower = key.lower()
    if any(word in key_lower for word in _SENSITIVE_KEYWORDS):
        if value in (None, ""):
            return value
        # 密码、令牌、密钥等敏感值必须完整脱敏。即使只保留末尾字符，
        # 对短密码或复用密码也可能构成有效泄露。
        return "***"
    if isinstance(value, dict):
        return {k: _redact_sensitive(v, k) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact_sensitive(item, key) for item in value]
    return value


_CLIENT_CONFIG_SECRET_KEYS = {
    "accesstokenid",
    "accesstokencode",
    "accesskeyid",
    "accesskeysecret",
    "password",
}


def _redact_client_config(value: Any) -> Any:
    """Filter only known credential fields in inspected client configuration."""
    if isinstance(value, dict):
        filtered = {}
        for key, child in value.items():
            normalized_key = re.sub(r"[^a-z0-9]", "", str(key).casefold())
            filtered[key] = (
                "***"
                if normalized_key in _CLIENT_CONFIG_SECRET_KEYS
                and child not in (None, "")
                else _redact_client_config(child)
            )
        return filtered
    if isinstance(value, list):
        return [_redact_client_config(item) for item in value]
    return value
