"""Redact secrets and local paths from JSON-like values before they reach a model or output."""

import re
from pathlib import Path

_SECRET_KEY_PATTERN = re.compile(r"api_key|token|secret|password|authorization", re.IGNORECASE)
_CREDENTIAL_PREFIX_PATTERN = re.compile(r"gsk_|sk-|sk_|Bearer ")
_REDACTED = "[REDACTED]"


def _is_secret_key(key: str) -> bool:
    return bool(_SECRET_KEY_PATTERN.search(key)) and not key.lower().endswith("_env")


def _redact_string(value: str) -> str:
    home = str(Path.home())
    if home:
        value = value.replace(home, "~")
    if _CREDENTIAL_PREFIX_PATTERN.search(value):
        return _REDACTED
    return value


def redact(value):
    """Return a deep copy of value with secret-like dict values and credential strings replaced."""
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if isinstance(key, str) and _is_secret_key(key) and item != "":
                result[key] = _REDACTED
            else:
                result[key] = redact(item)
        return result
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, str):
        return _redact_string(value)
    return value
