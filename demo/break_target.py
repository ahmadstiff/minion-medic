"""Copy a healthy OpenMinion config into a target home and apply one SOT.md §6 break."""

import argparse
import json
import sys
from pathlib import Path

_SCENARIOS = ("provider", "channel", "api_key_env", "model")


def _first_agent(config: dict) -> dict:
    agents = config.get("agents")
    if not isinstance(agents, dict) or not agents:
        raise ValueError("config has no agents")
    return next(iter(agents.values()))


def _first_model_connection(agent: dict) -> dict:
    connections = agent.get("model_connections")
    if not isinstance(connections, dict) or not connections:
        raise ValueError("agent has no model_connections")
    return next(iter(connections.values()))


def break_config(config: dict, scenario: str) -> dict:
    """Return a copy of config with exactly one SOT.md §6 break applied."""
    broken = json.loads(json.dumps(config))
    agent = _first_agent(broken)

    if scenario == "provider":
        agent["provider"] = "grok"
    elif scenario == "channel":
        agent["default_channel"] = "telegram"
    elif scenario == "api_key_env":
        connection = _first_model_connection(agent)
        connection.setdefault("provider_config_overrides", {})["api_key_env"] = "GROQ_KEY_TYPO"
    elif scenario == "model":
        _first_model_connection(agent)["models"] = ["llama-9-nonexistent"]
    else:
        raise ValueError(f"unknown scenario: {scenario}")

    return broken


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="break_target.py")
    parser.add_argument("--from", dest="source", required=True, type=Path)
    parser.add_argument("--to", dest="target_home", required=True, type=Path)
    parser.add_argument("--scenario", required=True, choices=_SCENARIOS)
    args = parser.parse_args(argv)

    target_config = args.target_home / ".openminion" / "agents.json"
    if args.source.resolve() == target_config.resolve():
        print("break_target: refusing to overwrite the source config", file=sys.stderr)
        return 2

    try:
        config = json.loads(args.source.read_text(encoding="utf-8"))
    except OSError as exc:
        print(f"break_target: cannot read {args.source}: {exc}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as exc:
        print(f"break_target: {args.source} is not valid JSON: {exc}", file=sys.stderr)
        return 2

    try:
        broken = break_config(config, args.scenario)
    except ValueError as exc:
        print(f"break_target: {exc}", file=sys.stderr)
        return 2

    target_config.parent.mkdir(parents=True, exist_ok=True)
    target_config.write_text(json.dumps(broken, indent=2), encoding="utf-8")
    print(f"break_target: wrote {args.scenario} break to {target_config}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
