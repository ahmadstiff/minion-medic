"""Redact secrets and local paths from JSON-like values before they reach a model or output."""

import re
from pathlib import Path

JSONValue = dict[str, "JSONValue"] | list["JSONValue"] | str | int | float | bool | None

_SECRET_KEY_PATTERN = re.compile(r"api_key|token|secret|password|authorization", re.IGNORECASE)
_CREDENTIAL_TOKEN_PATTERN = re.compile(r"\b(?:gsk_|sk-|sk_)[A-Za-z0-9_\-]{8,}")
_BEARER_TOKEN_PATTERN = re.compile(r"Bearer\s+\S+")
_REDACTED = "[REDACTED]"

ENV_VAR_NAME_PATTERN = re.compile(r"^[A-Z_][A-Z0-9_]*$")


def _is_secret_key(key: str) -> bool:
    return bool(_SECRET_KEY_PATTERN.search(key)) and not key.lower().endswith("_env")


def _is_invalid_env_name_string(item: JSONValue) -> bool:
    return isinstance(item, str) and item != "" and not ENV_VAR_NAME_PATTERN.match(item)


def _redact_string(value: str) -> str:
    home = str(Path.home())
    if home not in ("", "/"):
        value = value.replace(home, "~")
    value = _CREDENTIAL_TOKEN_PATTERN.sub(_REDACTED, value)
    value = _BEARER_TOKEN_PATTERN.sub(_REDACTED, value)
    return value


def redact(value: JSONValue) -> JSONValue:
    """Return a deep copy of value with secret-like dict values and credential strings replaced."""
    if isinstance(value, dict):
        result: dict[str, JSONValue] = {}
        for key, item in value.items():
            if isinstance(key, str) and key.lower().endswith("_env"):
                result[key] = _REDACTED if _is_invalid_env_name_string(item) else redact(item)
            elif isinstance(key, str) and _is_secret_key(key) and item != "":
                result[key] = _REDACTED
            else:
                result[key] = redact(item)
        return result
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, str):
        return _redact_string(value)
    return value
