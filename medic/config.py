"""Read the OpenMinion agents.json config: redacted, with which referenced env vars are set."""

import json
import os
import re
from collections.abc import Callable
from pathlib import Path

from openminion import tool

from medic.redact import redact

_ENV_VAR_NAME_PATTERN = re.compile(r"^[A-Z_][A-Z0-9_]*$")


def _walk_env_keys(value, result: dict[str, bool]) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            if (
                isinstance(key, str)
                and key.lower().endswith("_env")
                and isinstance(item, str)
                and _ENV_VAR_NAME_PATTERN.match(item)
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


def config_tools(config_path: Path) -> list[Callable[[], str]]:
    """Return the tools that operate on config_path, bound so the model never chooses a path."""

    @tool(min_scope="READ_ONLY", idempotent=True)
    def read_config() -> str:
        """Return the config with secrets redacted and which env vars it references are set."""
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
        return json.dumps({"config": redact(config), "env_vars_set": env_var_status(config)})

    return [read_config]
