"""Read the OpenMinion agents.json config and apply allowlisted fixes to it."""

import contextlib
import json
import os
import re
import tempfile
from collections.abc import Callable
from pathlib import Path

from openminion import tool

from medic.redact import ENV_VAR_NAME_PATTERN, redact

_MAX_STRING_LENGTH = 200
_CONTROL_CHAR_PATTERN = re.compile(r"[\x00-\x1f\x7f]")


def _walk_env_keys(value, result: dict[str, bool]) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            if (
                isinstance(key, str)
                and key.lower().endswith("_env")
                and isinstance(item, str)
                and ENV_VAR_NAME_PATTERN.match(item)
            ):
                result[item] = bool(os.environ.get(item))
            _walk_env_keys(item, result)
    elif isinstance(value, list):
        for item in value:
            _walk_env_keys(item, result)


def env_var_status(config: dict) -> dict[str, bool]:
    """Return {env var name: is it set and non-empty} for every `*_env` value in config."""
    result: dict[str, bool] = {}
    _walk_env_keys(config, result)
    return result


def _valid_string(value: object) -> bool:
    return (
        isinstance(value, str)
        and 0 < len(value) <= _MAX_STRING_LENGTH
        and not _CONTROL_CHAR_PATTERN.search(value)
    )


def _validate_scalar_string(value: object) -> None:
    if not _valid_string(value):
        raise ValueError("value must be a non-empty string")


def _validate_models(value: object) -> None:
    if not isinstance(value, list) or not value or not all(_valid_string(v) for v in value):
        raise ValueError("models must be a non-empty list of non-empty strings")


def _validate_api_key_env(value: object) -> None:
    if not _valid_string(value) or not ENV_VAR_NAME_PATTERN.match(value):
        raise ValueError("api_key_env must be a valid environment variable name")


# Mirrors the allowlist in SOT.md §6: path pattern ("*" = any existing id) -> value validator.
_ALLOWED_KEY_PATTERNS: dict[tuple[str, ...], Callable[[object], None]] = {
    ("agents", "*", "provider"): _validate_scalar_string,
    ("agents", "*", "default_channel"): _validate_scalar_string,
    ("agents", "*", "model_connections", "*", "models"): _validate_models,
    (
        "agents",
        "*",
        "model_connections",
        "*",
        "provider_config_overrides",
        "api_key_env",
    ): _validate_api_key_env,
}


def _pattern_matches(pattern: tuple[str, ...], key_path: list[str]) -> bool:
    return len(pattern) == len(key_path) and all(
        p == "*" or p == k for p, k in zip(pattern, key_path, strict=True)
    )


def _find_validator(key_path: list[str]) -> Callable[[object], None] | None:
    for pattern, validator in _ALLOWED_KEY_PATTERNS.items():
        if _pattern_matches(pattern, key_path):
            return validator
    return None


def apply_fix(config: dict, key_path: list[str], value: object) -> dict:
    """Return a copy of config with the one allowlisted key at key_path set to value."""
    validator = _find_validator(key_path)
    if validator is None:
        raise ValueError("key path is not in the editable allowlist")
    validator(value)

    new_config = json.loads(json.dumps(config))
    node = new_config
    for segment in key_path[:-1]:
        if not isinstance(node, dict) or segment not in node or not isinstance(node[segment], dict):
            raise ValueError("parent path does not exist in config")
        node = node[segment]
    node[key_path[-1]] = value
    return new_config


def _load_config(config_path: Path) -> dict:
    if config_path.is_symlink():
        raise ValueError("config path must not be a symlink")
    try:
        raw = config_path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise ValueError("config file not found") from exc
    except UnicodeDecodeError as exc:
        raise ValueError("config file is not valid UTF-8") from exc
    except OSError as exc:
        raise ValueError("config file is not readable") from exc
    try:
        config = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError("config file is not valid JSON") from exc
    if not isinstance(config, dict):
        raise ValueError("config file must contain a JSON object")
    return config


def _get_path(config: dict, key_path: list[str]):
    node = config
    for segment in key_path:
        if not isinstance(node, dict) or segment not in node:
            return None
        node = node[segment]
    return node


def _redact_at_key(last_key: str, value: object) -> object:
    return redact({last_key: value})[last_key]


def _atomic_write(path: Path, content: str, mode: int) -> None:
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=path.name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as tmp_file:
            tmp_file.write(content)
        os.chmod(tmp_name, mode)
        os.replace(tmp_name, path)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp_name)
        raise


def _write_config(config_path: Path, new_config: dict) -> None:
    old_content = config_path.read_text(encoding="utf-8")
    mode = config_path.stat().st_mode
    _atomic_write(config_path.with_name(config_path.name + ".bak"), old_content, mode)
    _atomic_write(config_path, json.dumps(new_config, indent=2), mode)


def config_tools(config_path: Path) -> list[Callable[..., str]]:
    """Return the tools that operate on config_path, bound so the model never chooses a path."""

    @tool(min_scope="READ_ONLY", idempotent=True)
    def read_config() -> str:
        """Return the config with secrets redacted and which env vars it references are set."""
        config = _load_config(config_path)
        return json.dumps({"config": redact(config), "env_vars_set": env_var_status(config)})

    @tool(min_scope="WRITE_SAFE")
    def apply_config_fix(key_path: list[str], value: str | list[str]) -> str:
        """Set one allowed agents.json key: an agent's provider or default_channel, a model
        connection's models list, or its provider_config_overrides.api_key_env."""
        config = _load_config(config_path)
        old_value = _get_path(config, key_path)
        new_config = apply_fix(config, key_path, value)
        _write_config(config_path, new_config)
        return json.dumps(
            {
                "changed": ".".join(key_path),
                "old": _redact_at_key(key_path[-1], old_value),
                "new": _redact_at_key(key_path[-1], value),
            }
        )

    return [read_config, apply_config_fix]
