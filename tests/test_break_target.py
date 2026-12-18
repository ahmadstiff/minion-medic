import json

import pytest

from demo.break_target import break_config, main

_HEALTHY_CONFIG = {
    "agents": {
        "main": {
            "provider": "groq",
            "default_channel": "console",
            "model_connections": {
                "groq": {
                    "models": ["openai/gpt-oss-20b"],
                    "provider_config_overrides": {"api_key_env": "GROQ_API_KEY"},
                }
            },
        }
    }
}


def _agent(config):
    return next(iter(config["agents"].values()))


def _connection(config):
    return next(iter(_agent(config)["model_connections"].values()))


# break_config


def test_provider_scenario_changes_only_provider():
    broken = break_config(_HEALTHY_CONFIG, "provider")

    assert _agent(broken)["provider"] == "grok"
    assert _agent(broken)["default_channel"] == "console"
    assert _connection(broken) == _connection(_HEALTHY_CONFIG)


def test_channel_scenario_changes_only_default_channel():
    broken = break_config(_HEALTHY_CONFIG, "channel")

    assert _agent(broken)["default_channel"] == "telegram"
    assert _agent(broken)["provider"] == "groq"
    assert _connection(broken) == _connection(_HEALTHY_CONFIG)


def test_api_key_env_scenario_changes_only_api_key_env():
    broken = break_config(_HEALTHY_CONFIG, "api_key_env")

    assert _connection(broken)["provider_config_overrides"]["api_key_env"] == "GROQ_KEY_TYPO"
    assert _connection(broken)["models"] == ["openai/gpt-oss-20b"]
    assert _agent(broken)["provider"] == "groq"
    assert _agent(broken)["default_channel"] == "console"


def test_model_scenario_changes_only_models():
    broken = break_config(_HEALTHY_CONFIG, "model")

    assert _connection(broken)["models"] == ["llama-9-nonexistent"]
    assert _connection(broken)["provider_config_overrides"]["api_key_env"] == "GROQ_API_KEY"
    assert _agent(broken)["provider"] == "groq"
    assert _agent(broken)["default_channel"] == "console"


def test_break_config_does_not_mutate_input():
    break_config(_HEALTHY_CONFIG, "provider")

    assert _agent(_HEALTHY_CONFIG)["provider"] == "groq"


def test_break_config_rejects_unknown_scenario():
    with pytest.raises(ValueError, match="unknown scenario"):
        break_config(_HEALTHY_CONFIG, "nonsense")


# main


def test_main_applies_scenario_and_creates_dirs(tmp_path):
    source = tmp_path / "healthy.json"
    source.write_text(json.dumps(_HEALTHY_CONFIG))
    target_home = tmp_path / "target"

    exit_code = main(["--from", str(source), "--to", str(target_home), "--scenario", "provider"])

    assert exit_code == 0
    written = json.loads((target_home / ".openminion" / "agents.json").read_text())
    assert _agent(written)["provider"] == "grok"


def test_main_refuses_to_overwrite_source(tmp_path, capsys):
    target_home = tmp_path / "home"
    source = target_home / ".openminion" / "agents.json"
    source.parent.mkdir(parents=True)
    source.write_text(json.dumps(_HEALTHY_CONFIG))

    exit_code = main(["--from", str(source), "--to", str(target_home), "--scenario", "provider"])

    assert exit_code == 2
    assert "refusing to overwrite" in capsys.readouterr().err
    assert json.loads(source.read_text()) == _HEALTHY_CONFIG


def test_main_reports_missing_source(tmp_path, capsys):
    missing = tmp_path / "nope.json"
    target_home = tmp_path / "target"

    exit_code = main(["--from", str(missing), "--to", str(target_home), "--scenario", "provider"])

    assert exit_code == 2
    assert "cannot read" in capsys.readouterr().err


def test_main_reports_invalid_json_source(tmp_path, capsys):
    source = tmp_path / "healthy.json"
    source.write_text("not json")
    target_home = tmp_path / "target"

    exit_code = main(["--from", str(source), "--to", str(target_home), "--scenario", "provider"])

    assert exit_code == 2
    assert "not valid JSON" in capsys.readouterr().err


def test_main_rejects_unknown_scenario_via_argparse(tmp_path):
    source = tmp_path / "healthy.json"
    source.write_text(json.dumps(_HEALTHY_CONFIG))
    target_home = tmp_path / "target"

    with pytest.raises(SystemExit) as excinfo:
        main(["--from", str(source), "--to", str(target_home), "--scenario", "nonsense"])

    assert excinfo.value.code == 2


def test_main_reports_config_without_agents(tmp_path, capsys):
    source = tmp_path / "agents.json"
    source.write_text(json.dumps({"agents": {}}), encoding="utf-8")

    exit_code = main(["--from", str(source), "--to", str(tmp_path / "t"), "--scenario", "provider"])

    assert exit_code == 2
    assert "no agents" in capsys.readouterr().err
