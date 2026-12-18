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


def test_redact_keeps_empty_env_field_as_empty_string():
    assert redact({"api_key_env": ""}) == {"api_key_env": ""}


def test_redact_redacts_env_field_holding_a_literal_secret_instead_of_a_name():
    assert redact({"api_key_env": "gsk_realsecretvalue"}) == {"api_key_env": "[REDACTED]"}


def test_redact_redacts_env_field_with_lowercase_value_that_is_not_a_var_name():
    assert redact({"api_key_env": "not-a-var-name"}) == {"api_key_env": "[REDACTED]"}


def test_redact_keeps_empty_string_secret_as_empty_string():
    assert redact({"api_key": ""}) == {"api_key": ""}


def test_redact_redacts_non_string_secret_value():
    assert redact({"password": 12345}) == {"password": "[REDACTED]"}


# credential-looking strings, independent of key name


def test_redact_replaces_gsk_prefixed_string():
    assert redact({"note": "gsk_abcdefgh"}) == {"note": "[REDACTED]"}


def test_redact_replaces_sk_dash_prefixed_string():
    assert redact({"note": "sk-abcdefgh"}) == {"note": "[REDACTED]"}


def test_redact_replaces_sk_underscore_prefixed_string():
    assert redact({"note": "sk_abcdefgh"}) == {"note": "[REDACTED]"}


def test_redact_replaces_bearer_prefixed_string():
    assert redact({"note": "Bearer abcdefg"}) == {"note": "[REDACTED]"}


def test_redact_leaves_plain_string_untouched():
    assert redact({"note": "just some text"}) == {"note": "just some text"}


def test_redact_redacts_credential_string_in_list():
    assert redact(["gsk_abcdefgh", "fine"]) == ["[REDACTED]", "fine"]


def test_redact_leaves_ordinary_hyphenated_word_untouched():
    assert redact({"note": "task-runner"}) == {"note": "task-runner"}


def test_redact_leaves_other_ordinary_hyphenated_word_untouched():
    assert redact({"note": "disk-usage"}) == {"note": "disk-usage"}


def test_redact_replaces_only_credential_token_keeping_surrounding_text():
    result = redact({"note": "key is gsk_abcdefgh12345 here"})
    assert result == {"note": "key is [REDACTED] here"}


def test_redact_replaces_bearer_token_keeping_surrounding_text():
    result = redact({"note": "Authorization: Bearer gsk_abcdefgh12345 end"})
    assert result == {"note": "Authorization: [REDACTED] end"}


# home directory prefix


def test_redact_replaces_home_prefix_in_string():
    home = str(Path.home())
    result = redact({"path": f"{home}/.openminion/agents.json"})
    assert result == {"path": "~/.openminion/agents.json"}


def test_redact_leaves_string_without_home_prefix_untouched():
    assert redact({"path": "/etc/hosts"}) == {"path": "/etc/hosts"}


def test_redact_skips_home_replacement_when_home_is_root(monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: Path("/"))

    assert redact({"path": "/etc/hosts"}) == {"path": "/etc/hosts"}


def test_redact_skips_home_replacement_when_home_is_empty(monkeypatch):
    class _EmptyHome:
        def __str__(self):
            return ""

    monkeypatch.setattr(Path, "home", lambda: _EmptyHome())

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
