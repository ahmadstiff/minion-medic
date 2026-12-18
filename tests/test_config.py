import json
import os
import stat

import pytest

from medic.config import apply_fix, config_tools, env_var_status

# env_var_status


def test_env_var_status_true_when_env_var_set(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "real-value")

    assert env_var_status({"api_key_env": "GROQ_API_KEY"}) == {"GROQ_API_KEY": True}


def test_env_var_status_false_when_env_var_unset(monkeypatch):
    monkeypatch.delenv("GROQ_KEY_TYPO", raising=False)

    assert env_var_status({"api_key_env": "GROQ_KEY_TYPO"}) == {"GROQ_KEY_TYPO": False}


def test_env_var_status_false_when_env_var_set_but_empty(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "")

    assert env_var_status({"api_key_env": "GROQ_API_KEY"}) == {"GROQ_API_KEY": False}


def test_env_var_status_finds_key_nested_in_connection(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "real-value")
    config = {
        "agents": {
            "main": {
                "model_connections": {
                    "groq": {"provider_config_overrides": {"api_key_env": "GROQ_API_KEY"}}
                }
            }
        }
    }

    assert env_var_status(config) == {"GROQ_API_KEY": True}


def test_env_var_status_walks_lists():
    config = {"agents": [{"api_key_env": "X"}, {"api_key_env": "Y"}]}

    assert env_var_status(config) == {"X": False, "Y": False}


def test_env_var_status_ignores_non_env_keys():
    assert env_var_status({"api_key": "literal-secret", "model": "x"}) == {}


def test_env_var_status_drops_env_field_that_is_not_a_valid_var_name():
    config = {"api_key_env": "gsk_realsecretvalue"}

    result = env_var_status(config)

    assert result == {}
    assert "gsk_realsecretvalue" not in result


def test_env_var_status_ignores_non_string_env_value():
    assert env_var_status({"api_key_env": 123}) == {}


def test_env_var_status_never_returns_the_value_itself(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "super-secret-value")

    result = env_var_status({"api_key_env": "GROQ_API_KEY"})

    assert "super-secret-value" not in str(result)


def test_env_var_status_handles_empty_config():
    assert env_var_status({}) == {}


# config_tools / read_config


def _write_config(tmp_path, data):
    path = tmp_path / "agents.json"
    path.write_text(json.dumps(data))
    return path


def test_read_config_returns_redacted_config_and_env_var_status(tmp_path, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "real-value")
    config_path = _write_config(
        tmp_path,
        {
            "provider": "groq",
            "model_connections": {
                "groq": {
                    "api_key": "literal-secret",
                    "provider_config_overrides": {"api_key_env": "GROQ_API_KEY"},
                }
            },
        },
    )
    read_config, _ = config_tools(config_path)

    result = json.loads(read_config())

    assert result["config"]["model_connections"]["groq"]["api_key"] == "[REDACTED]"
    assert (
        result["config"]["model_connections"]["groq"]["provider_config_overrides"]["api_key_env"]
        == "GROQ_API_KEY"
    )
    assert result["env_vars_set"] == {"GROQ_API_KEY": True}


def test_read_config_does_not_leak_a_secret_pasted_into_an_env_name_field(tmp_path):
    config_path = _write_config(tmp_path, {"api_key_env": "gsk_realsecretvalue"})
    read_config, _ = config_tools(config_path)

    raw_result = read_config()

    assert "gsk_realsecretvalue" not in raw_result


def test_read_config_raises_on_missing_file(tmp_path):
    read_config, _ = config_tools(tmp_path / "missing.json")

    with pytest.raises(ValueError, match="not found"):
        read_config()


def test_read_config_raises_on_invalid_json(tmp_path):
    config_path = tmp_path / "agents.json"
    config_path.write_text("{not valid json")
    read_config, _ = config_tools(config_path)

    with pytest.raises(ValueError, match="valid JSON"):
        read_config()


def test_read_config_raises_on_non_utf8_file(tmp_path):
    config_path = tmp_path / "agents.json"
    config_path.write_bytes(b"\xff\xfe\x00secret bytes")
    read_config, _ = config_tools(config_path)

    with pytest.raises(ValueError, match="UTF-8") as exc_info:
        read_config()
    assert "secret bytes" not in str(exc_info.value)


def test_read_config_raises_on_empty_file(tmp_path):
    config_path = tmp_path / "agents.json"
    config_path.write_text("")
    read_config, _ = config_tools(config_path)

    with pytest.raises(ValueError, match="valid JSON"):
        read_config()


def test_read_config_raises_on_non_object_top_level(tmp_path):
    config_path = _write_config(tmp_path, ["not", "an", "object"])
    read_config, _ = config_tools(config_path)

    with pytest.raises(ValueError, match="JSON object"):
        read_config()


def test_read_config_raises_on_symlink(tmp_path):
    real_path = _write_config(tmp_path, {"provider": "groq"})
    symlink_path = tmp_path / "agents_link.json"
    symlink_path.symlink_to(real_path)
    read_config, _ = config_tools(symlink_path)

    with pytest.raises(ValueError, match="symlink"):
        read_config()


def test_read_config_error_messages_contain_no_secret_or_file_content(tmp_path):
    config_path = tmp_path / "agents.json"
    config_path.write_text("gsk_realsecret but not valid json")
    read_config, _ = config_tools(config_path)

    with pytest.raises(ValueError) as exc_info:
        read_config()

    assert "gsk_realsecret" not in str(exc_info.value)
    assert "not valid json" not in str(exc_info.value)


def test_read_config_raises_on_unreadable_file(tmp_path):
    config_path = _write_config(tmp_path, {"provider": "groq"})
    config_path.chmod(0o000)
    read_config, _ = config_tools(config_path)

    try:
        if os.access(config_path, os.R_OK):
            pytest.skip("running as a user that bypasses file permissions")
        with pytest.raises(ValueError, match="not readable"):
            read_config()
    finally:
        config_path.chmod(0o644)


# apply_fix


def _sample_config():
    return {
        "agents": {
            "main": {
                "provider": "grok",
                "default_channel": "telegram",
                "model_connections": {
                    "groq": {
                        "api_key": "literal-secret",
                        "base_url": "https://api.groq.com",
                        "models": ["old-model"],
                        "provider_config_overrides": {"api_key_env": "GROQ_KEY_TYPO"},
                    }
                },
            }
        }
    }


def test_apply_fix_sets_provider():
    result = apply_fix(_sample_config(), ["agents", "main", "provider"], "groq")

    assert result["agents"]["main"]["provider"] == "groq"


def test_apply_fix_sets_default_channel():
    result = apply_fix(_sample_config(), ["agents", "main", "default_channel"], "console")

    assert result["agents"]["main"]["default_channel"] == "console"


def test_apply_fix_sets_models():
    result = apply_fix(
        _sample_config(), ["agents", "main", "model_connections", "groq", "models"], ["new-model"]
    )

    assert result["agents"]["main"]["model_connections"]["groq"]["models"] == ["new-model"]


def test_apply_fix_sets_api_key_env():
    path = [
        "agents",
        "main",
        "model_connections",
        "groq",
        "provider_config_overrides",
        "api_key_env",
    ]

    result = apply_fix(_sample_config(), path, "GROQ_API_KEY")

    overrides = result["agents"]["main"]["model_connections"]["groq"]["provider_config_overrides"]
    assert overrides["api_key_env"] == "GROQ_API_KEY"


def test_apply_fix_does_not_mutate_input():
    config = _sample_config()

    apply_fix(config, ["agents", "main", "provider"], "groq")

    assert config["agents"]["main"]["provider"] == "grok"


def test_apply_fix_edge_sets_key_that_did_not_exist_yet():
    config = {"agents": {"main": {"provider": "groq"}}}

    result = apply_fix(config, ["agents", "main", "default_channel"], "console")

    assert result["agents"]["main"]["default_channel"] == "console"


def test_apply_fix_rejects_api_key():
    with pytest.raises(ValueError, match="allowlist"):
        apply_fix(_sample_config(), ["agents", "main", "model_connections", "groq", "api_key"], "x")


def test_apply_fix_rejects_base_url():
    with pytest.raises(ValueError, match="allowlist"):
        apply_fix(
            _sample_config(),
            ["agents", "main", "model_connections", "groq", "base_url"],
            "https://x",
        )


def test_apply_fix_rejects_top_level_key():
    with pytest.raises(ValueError, match="allowlist"):
        apply_fix(_sample_config(), ["provider"], "groq")


def test_apply_fix_rejects_unknown_agent_id():
    with pytest.raises(ValueError, match="does not exist"):
        apply_fix(_sample_config(), ["agents", "ghost", "provider"], "groq")


def test_apply_fix_rejects_unknown_connection_id():
    with pytest.raises(ValueError, match="does not exist"):
        apply_fix(
            _sample_config(), ["agents", "main", "model_connections", "ghost", "models"], ["x"]
        )


def test_apply_fix_rejects_parent_that_is_not_a_dict():
    config = {"agents": {"main": {"model_connections": "not-a-dict"}}}
    with pytest.raises(ValueError, match="does not exist"):
        apply_fix(config, ["agents", "main", "model_connections", "groq", "models"], ["x"])


def test_apply_fix_rejects_wrong_type_for_provider():
    with pytest.raises(ValueError):
        apply_fix(_sample_config(), ["agents", "main", "provider"], ["groq"])


def test_apply_fix_rejects_wrong_type_for_models():
    with pytest.raises(ValueError):
        apply_fix(
            _sample_config(),
            ["agents", "main", "model_connections", "groq", "models"],
            "not-a-list",
        )


def test_apply_fix_rejects_invalid_env_var_name():
    path = [
        "agents",
        "main",
        "model_connections",
        "groq",
        "provider_config_overrides",
        "api_key_env",
    ]

    with pytest.raises(ValueError, match="environment variable"):
        apply_fix(_sample_config(), path, "not valid!")


def test_apply_fix_rejects_too_long_string():
    with pytest.raises(ValueError):
        apply_fix(_sample_config(), ["agents", "main", "provider"], "x" * 201)


def test_apply_fix_rejects_control_characters():
    with pytest.raises(ValueError):
        apply_fix(_sample_config(), ["agents", "main", "provider"], "groq\n")


def test_apply_fix_rejects_empty_string_value():
    with pytest.raises(ValueError):
        apply_fix(_sample_config(), ["agents", "main", "provider"], "")


def test_apply_fix_rejects_empty_list_for_models():
    with pytest.raises(ValueError):
        apply_fix(_sample_config(), ["agents", "main", "model_connections", "groq", "models"], [])


def test_apply_fix_rejects_empty_string_item_in_models():
    with pytest.raises(ValueError):
        apply_fix(
            _sample_config(),
            ["agents", "main", "model_connections", "groq", "models"],
            ["ok", ""],
        )


# config_tools / apply_config_fix


def test_apply_config_fix_updates_provider_on_disk(tmp_path):
    config_path = _write_config(tmp_path, _sample_config())
    _, apply_config_fix = config_tools(config_path)

    result = json.loads(apply_config_fix(["agents", "main", "provider"], "groq"))

    assert result == {"changed": "agents.main.provider", "old": "grok", "new": "groq"}
    assert json.loads(config_path.read_text())["agents"]["main"]["provider"] == "groq"


def test_apply_config_fix_updates_default_channel_on_disk(tmp_path):
    config_path = _write_config(tmp_path, _sample_config())
    _, apply_config_fix = config_tools(config_path)

    apply_config_fix(["agents", "main", "default_channel"], "console")

    assert json.loads(config_path.read_text())["agents"]["main"]["default_channel"] == "console"


def test_apply_config_fix_updates_models_on_disk(tmp_path):
    config_path = _write_config(tmp_path, _sample_config())
    _, apply_config_fix = config_tools(config_path)

    apply_config_fix(["agents", "main", "model_connections", "groq", "models"], ["new-model"])

    updated = json.loads(config_path.read_text())
    assert updated["agents"]["main"]["model_connections"]["groq"]["models"] == ["new-model"]


def test_apply_config_fix_updates_api_key_env_on_disk(tmp_path):
    config_path = _write_config(tmp_path, _sample_config())
    _, apply_config_fix = config_tools(config_path)
    path = [
        "agents",
        "main",
        "model_connections",
        "groq",
        "provider_config_overrides",
        "api_key_env",
    ]

    result = json.loads(apply_config_fix(path, "GROQ_API_KEY"))

    assert result["old"] == "GROQ_KEY_TYPO"
    assert result["new"] == "GROQ_API_KEY"
    updated = json.loads(config_path.read_text())
    overrides = updated["agents"]["main"]["model_connections"]["groq"]["provider_config_overrides"]
    assert overrides["api_key_env"] == "GROQ_API_KEY"


def test_apply_config_fix_redacts_old_value_when_it_was_a_literal_secret(tmp_path):
    config = _sample_config()
    config["agents"]["main"]["model_connections"]["groq"]["provider_config_overrides"][
        "api_key_env"
    ] = "not-a-valid-env-name"
    config_path = _write_config(tmp_path, config)
    _, apply_config_fix = config_tools(config_path)
    path = [
        "agents",
        "main",
        "model_connections",
        "groq",
        "provider_config_overrides",
        "api_key_env",
    ]

    result = json.loads(apply_config_fix(path, "GROQ_API_KEY"))

    assert result["old"] == "[REDACTED]"


def test_apply_config_fix_rejects_non_allowlisted_key(tmp_path):
    config_path = _write_config(tmp_path, _sample_config())
    _, apply_config_fix = config_tools(config_path)
    original = config_path.read_text()

    with pytest.raises(ValueError, match="allowlist"):
        apply_config_fix(["agents", "main", "model_connections", "groq", "api_key"], "new-secret")

    assert config_path.read_text() == original


def test_apply_config_fix_rejects_top_level_key(tmp_path):
    config_path = _write_config(tmp_path, _sample_config())
    _, apply_config_fix = config_tools(config_path)
    original = config_path.read_text()

    with pytest.raises(ValueError):
        apply_config_fix(["provider"], "groq")

    assert config_path.read_text() == original


def test_apply_config_fix_rejects_unknown_agent_id(tmp_path):
    config_path = _write_config(tmp_path, _sample_config())
    _, apply_config_fix = config_tools(config_path)
    original = config_path.read_text()

    with pytest.raises(ValueError):
        apply_config_fix(["agents", "ghost", "provider"], "groq")

    assert config_path.read_text() == original


def test_apply_config_fix_rejects_wrong_value_type(tmp_path):
    config_path = _write_config(tmp_path, _sample_config())
    _, apply_config_fix = config_tools(config_path)
    original = config_path.read_text()

    with pytest.raises(ValueError):
        apply_config_fix(["agents", "main", "provider"], ["groq"])

    assert config_path.read_text() == original


def test_apply_config_fix_rejects_invalid_env_var_name(tmp_path):
    config_path = _write_config(tmp_path, _sample_config())
    _, apply_config_fix = config_tools(config_path)
    original = config_path.read_text()
    path = [
        "agents",
        "main",
        "model_connections",
        "groq",
        "provider_config_overrides",
        "api_key_env",
    ]

    with pytest.raises(ValueError):
        apply_config_fix(path, "not valid")

    assert config_path.read_text() == original


def test_apply_config_fix_rejects_too_long_string(tmp_path):
    config_path = _write_config(tmp_path, _sample_config())
    _, apply_config_fix = config_tools(config_path)
    original = config_path.read_text()

    with pytest.raises(ValueError):
        apply_config_fix(["agents", "main", "provider"], "x" * 201)

    assert config_path.read_text() == original


def test_apply_config_fix_rejects_control_characters(tmp_path):
    config_path = _write_config(tmp_path, _sample_config())
    _, apply_config_fix = config_tools(config_path)
    original = config_path.read_text()

    with pytest.raises(ValueError):
        apply_config_fix(["agents", "main", "provider"], "groq\n")

    assert config_path.read_text() == original


def test_apply_config_fix_rejects_empty_list(tmp_path):
    config_path = _write_config(tmp_path, _sample_config())
    _, apply_config_fix = config_tools(config_path)
    original = config_path.read_text()

    with pytest.raises(ValueError):
        apply_config_fix(["agents", "main", "model_connections", "groq", "models"], [])

    assert config_path.read_text() == original


def test_apply_config_fix_rejects_symlink(tmp_path):
    real_path = _write_config(tmp_path, _sample_config())
    symlink_path = tmp_path / "agents_link.json"
    symlink_path.symlink_to(real_path)
    _, apply_config_fix = config_tools(symlink_path)

    with pytest.raises(ValueError, match="symlink"):
        apply_config_fix(["agents", "main", "provider"], "groq")


def test_apply_config_fix_edge_last_key_absent_but_parent_present(tmp_path):
    config_path = _write_config(tmp_path, {"agents": {"main": {"provider": "groq"}}})
    _, apply_config_fix = config_tools(config_path)

    apply_config_fix(["agents", "main", "default_channel"], "console")

    assert json.loads(config_path.read_text())["agents"]["main"]["default_channel"] == "console"


def test_apply_config_fix_writes_backup_with_old_content(tmp_path):
    config_path = _write_config(tmp_path, _sample_config())
    original = config_path.read_text()
    _, apply_config_fix = config_tools(config_path)

    apply_config_fix(["agents", "main", "provider"], "groq")

    backup_path = tmp_path / "agents.json.bak"
    assert backup_path.read_text() == original


def test_apply_config_fix_does_not_follow_a_symlinked_backup_path(tmp_path):
    config_path = _write_config(tmp_path, _sample_config())
    original = config_path.read_text()
    outside_target = tmp_path.parent / "outside-target.txt"
    outside_target.write_text("do not overwrite me")
    backup_path = tmp_path / "agents.json.bak"
    backup_path.symlink_to(outside_target)
    _, apply_config_fix = config_tools(config_path)

    apply_config_fix(["agents", "main", "provider"], "groq")

    assert outside_target.read_text() == "do not overwrite me"
    assert not backup_path.is_symlink()
    assert backup_path.read_text() == original


def test_apply_config_fix_overwrites_single_backup_each_time(tmp_path):
    config_path = _write_config(tmp_path, _sample_config())
    _, apply_config_fix = config_tools(config_path)

    apply_config_fix(["agents", "main", "provider"], "groq")
    after_first_fix = config_path.read_text()
    apply_config_fix(["agents", "main", "default_channel"], "console")

    backup_path = tmp_path / "agents.json.bak"
    assert backup_path.read_text() == after_first_fix
    assert len(list(tmp_path.glob("*.bak"))) == 1


def test_apply_config_fix_preserves_file_mode(tmp_path):
    config_path = _write_config(tmp_path, _sample_config())
    config_path.chmod(0o640)
    _, apply_config_fix = config_tools(config_path)

    apply_config_fix(["agents", "main", "provider"], "groq")

    assert stat.S_IMODE(config_path.stat().st_mode) == 0o640


def test_apply_config_fix_leaves_original_untouched_if_write_fails(tmp_path, monkeypatch):
    config_path = _write_config(tmp_path, _sample_config())
    original = config_path.read_text()
    _, apply_config_fix = config_tools(config_path)

    def _boom(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", _boom)

    with pytest.raises(OSError):
        apply_config_fix(["agents", "main", "provider"], "groq")

    assert config_path.read_text() == original
