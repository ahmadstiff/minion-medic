from pathlib import Path

from medic.redact import redact

# secret-named keys


def test_redact_replaces_value_of_key_containing_api_key():
    assert redact({"api_key": "gsk_real_value"}) == {"api_key": "[REDACTED]"}


def test_redact_replaces_value_of_key_containing_token_case_insensitive():
    assert redact({"AccessToken": "abc123"}) == {"AccessToken": "[REDACTED]"}


def test_redact_replaces_value_of_key_containing_secret():
    assert redact({"client_secret": "abc123"}) == {"client_secret": "[REDACTED]"}


def test_redact_replaces_value_of_key_containing_password():
    assert redact({"password": "hunter2"}) == {"password": "[REDACTED]"}


def test_redact_replaces_value_of_key_containing_authorization():
    assert redact({"authorization": "abc123"}) == {"authorization": "[REDACTED]"}


def test_redact_leaves_non_secret_key_untouched():
    assert redact({"model": "openai/gpt-oss-20b"}) == {"model": "openai/gpt-oss-20b"}


def test_redact_keeps_env_var_name_keys_visible():
    config = {"api_key_env": "GROQ_API_KEY", "TOKEN_ENV": "SOME_VAR"}

    assert redact(config) == config


def test_redact_keeps_empty_string_secret_as_empty_string():
    assert redact({"api_key": ""}) == {"api_key": ""}


def test_redact_redacts_non_string_secret_value():
    assert redact({"password": 12345}) == {"password": "[REDACTED]"}


# credential-looking strings, independent of key name


def test_redact_replaces_gsk_prefixed_string():
    assert redact({"note": "gsk_abcdefg"}) == {"note": "[REDACTED]"}


def test_redact_replaces_sk_dash_prefixed_string():
    assert redact({"note": "sk-abcdefg"}) == {"note": "[REDACTED]"}


def test_redact_replaces_sk_underscore_prefixed_string():
    assert redact({"note": "sk_abcdefg"}) == {"note": "[REDACTED]"}


def test_redact_replaces_bearer_prefixed_string():
    assert redact({"note": "Bearer abcdefg"}) == {"note": "[REDACTED]"}


def test_redact_leaves_plain_string_untouched():
    assert redact({"note": "just some text"}) == {"note": "just some text"}


def test_redact_redacts_credential_string_in_list():
    assert redact(["gsk_abcdefg", "fine"]) == ["[REDACTED]", "fine"]


# home directory prefix


def test_redact_replaces_home_prefix_in_string():
    home = str(Path.home())
    result = redact({"path": f"{home}/.openminion/agents.json"})
    assert result == {"path": "~/.openminion/agents.json"}


def test_redact_leaves_string_without_home_prefix_untouched():
    assert redact({"path": "/etc/hosts"}) == {"path": "/etc/hosts"}


# structure: nesting, non-string types, non-mutation


def test_redact_handles_nested_dict_inside_list():
    config = {"connections": [{"api_key": "secretvalue", "model": "x"}]}

    assert redact(config) == {"connections": [{"api_key": "[REDACTED]", "model": "x"}]}


def test_redact_leaves_non_string_values_untouched():
    assert redact({"count": 3, "enabled": True, "missing": None}) == {
        "count": 3,
        "enabled": True,
        "missing": None,
    }


def test_redact_does_not_mutate_input():
    original = {"api_key": "secretvalue", "nested": {"token": "abc"}}
    copy_for_comparison = {"api_key": "secretvalue", "nested": {"token": "abc"}}

    redact(original)

    assert original == copy_for_comparison


def test_redact_passes_through_scalars():
    assert redact("plain") == "plain"
    assert redact(42) == 42
    assert redact(None) is None
