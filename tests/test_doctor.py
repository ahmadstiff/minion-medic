import json
import subprocess
import sys
from pathlib import Path

import pytest

from medic.doctor import (
    CHECK_TURN_TIMEOUT_SECONDS,
    DOCTOR_TIMEOUT_SECONDS,
    MAX_ISSUES,
    MAX_STRING_LENGTH,
    doctor_tools,
    summarize_doctor,
)


def _check(id_, status, severity="warning", summary="summary text", **extra):
    return {"id": id_, "status": status, "severity": severity, "summary": summary, **extra}


def _report(checks, **summary_extra):
    return {
        "checks": checks,
        "summary": {
            "ok": False,
            "status": "fail",
            "counts": {"ok": 0, "warn": 0, "fail": 0},
            "provider": "groq",
            "agent": "medic",
            "default_channel": "cli",
            **summary_extra,
        },
    }


# summarize_doctor


def test_summarize_doctor_keeps_only_non_ok_and_orders_fail_before_warn():
    report = _report(
        [
            _check("a", "ok"),
            _check("b", "warn"),
            _check("c", "fail"),
            _check("d", "ok"),
        ]
    )

    result = summarize_doctor(report)

    assert [issue["id"] for issue in result["issues"]] == ["c", "b"]
    assert result["summary"] == {
        "status": "fail",
        "ok": False,
        "counts": {"ok": 0, "warn": 0, "fail": 0},
        "provider": "groq",
        "agent": "medic",
    }
    assert "default_channel" not in result["summary"]


def test_summarize_doctor_drops_details_and_recommended_actions():
    extra = {"recommended_actions": ["x"], "details": {"big": "x" * 1000}}
    report = _report([_check("a", "fail", remediation="fix it", **extra)])

    issue = summarize_doctor(report)["issues"][0]

    assert issue == {
        "id": "a",
        "status": "fail",
        "severity": "warning",
        "summary": "summary text",
        "remediation": "fix it",
    }


def test_summarize_doctor_rejects_non_object_report():
    with pytest.raises(ValueError, match="JSON object"):
        summarize_doctor(["not", "an", "object"])


def test_summarize_doctor_rejects_non_list_checks():
    with pytest.raises(ValueError, match="checks"):
        summarize_doctor({"checks": "nope", "summary": {}})


def test_summarize_doctor_rejects_non_object_check_element():
    report = _report(["not a check object"])

    with pytest.raises(ValueError, match="checks"):
        summarize_doctor(report)


def test_summarize_doctor_rejects_non_object_summary():
    report = _report([_check("a", "fail")])
    report["summary"] = ["not", "an", "object"]

    with pytest.raises(ValueError, match="summary"):
        summarize_doctor(report)


def test_summarize_doctor_allows_missing_summary():
    report = {"checks": [_check("a", "fail")]}

    result = summarize_doctor(report)

    assert result["summary"] == {
        "status": None,
        "ok": None,
        "counts": None,
        "provider": None,
        "agent": None,
    }


def test_summarize_doctor_handles_empty_checks():
    result = summarize_doctor(_report([]))

    assert result["issues"] == []


def test_summarize_doctor_tolerates_missing_optional_keys():
    report = _report([{"id": "a", "status": "warn", "severity": "warning", "summary": "s"}])

    issue = summarize_doctor(report)["issues"][0]

    assert "remediation" not in issue


def test_summarize_doctor_truncates_long_strings():
    long_summary = "x" * (MAX_STRING_LENGTH + 50)
    report = _report([_check("a", "fail", summary=long_summary)])

    issue = summarize_doctor(report)["issues"][0]

    assert len(issue["summary"]) == MAX_STRING_LENGTH + len("...")
    assert issue["summary"].endswith("...")


def test_summarize_doctor_does_not_truncate_string_at_exact_max_length():
    exact_summary = "x" * MAX_STRING_LENGTH
    report = _report([_check("a", "fail", summary=exact_summary)])

    issue = summarize_doctor(report)["issues"][0]

    assert issue["summary"] == exact_summary


def test_summarize_doctor_caps_number_of_issues():
    checks = [_check(f"id{i}", "fail") for i in range(MAX_ISSUES + 5)]
    report = _report(checks)

    result = summarize_doctor(report)

    assert len(result["issues"]) == MAX_ISSUES


# doctor_tools / run_doctor


class _FakeCompletedProcess:
    def __init__(self, stdout, stderr="", returncode=0):
        self.stdout = stdout
        self.stderr = stderr
        self.returncode = returncode


def _run_doctor(target_home):
    (run_doctor,) = doctor_tools(target_home)
    return run_doctor


def test_run_doctor_returns_summary_json(monkeypatch, tmp_path):
    report = _report([_check("a", "fail"), _check("b", "ok")])
    captured = {}

    def fake_run(argv, **kwargs):
        captured["argv"] = argv
        captured["kwargs"] = kwargs
        return _FakeCompletedProcess(stdout=json.dumps(report))

    monkeypatch.setattr(subprocess, "run", fake_run)

    result = json.loads(_run_doctor(tmp_path)())

    assert result == summarize_doctor(report)
    assert captured["argv"] == [sys.executable, "-m", "openminion", "doctor", "--json"]
    assert "shell" not in captured["kwargs"]
    assert captured["kwargs"]["timeout"] == DOCTOR_TIMEOUT_SECONDS
    assert captured["kwargs"]["check"] is False


def test_run_doctor_sets_target_home_env_and_preserves_rest_of_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("GROQ_API_KEY", "real-value")
    captured = {}

    def fake_run(argv, **kwargs):
        captured["env"] = kwargs["env"]
        return _FakeCompletedProcess(stdout=json.dumps(_report([])))

    monkeypatch.setattr(subprocess, "run", fake_run)

    _run_doctor(tmp_path)()

    assert captured["env"]["OPENMINION_HOME"] == str(tmp_path)
    assert captured["env"]["OPENMINION_DATA_ROOT"] == str(tmp_path / ".openminion")
    assert captured["env"]["GROQ_API_KEY"] == "real-value"


def test_run_doctor_appends_check_turn_flag_only_when_asked(monkeypatch, tmp_path):
    captured = {}

    def fake_run(argv, **kwargs):
        captured["argv"] = argv
        captured["timeout"] = kwargs["timeout"]
        return _FakeCompletedProcess(stdout=json.dumps(_report([])))

    monkeypatch.setattr(subprocess, "run", fake_run)
    run_doctor = _run_doctor(tmp_path)

    run_doctor()
    assert "--check-turn" not in captured["argv"]
    assert captured["timeout"] == DOCTOR_TIMEOUT_SECONDS

    run_doctor(check_turn=True)
    assert captured["argv"][-1] == "--check-turn"
    assert captured["timeout"] == CHECK_TURN_TIMEOUT_SECONDS


def test_run_doctor_tolerates_non_zero_exit_code_with_valid_json(monkeypatch, tmp_path):
    report = _report([_check("a", "fail")])

    def fake_run(*_args, **_kwargs):
        return _FakeCompletedProcess(stdout=json.dumps(report), returncode=1)

    monkeypatch.setattr(subprocess, "run", fake_run)

    result = json.loads(_run_doctor(tmp_path)())

    assert result["issues"][0]["id"] == "a"


def test_run_doctor_raises_on_invalid_json_stdout(monkeypatch, tmp_path):
    monkeypatch.setattr(
        subprocess, "run", lambda *a, **k: _FakeCompletedProcess(stdout="not json", stderr="boom")
    )

    with pytest.raises(RuntimeError, match="invalid JSON"):
        _run_doctor(tmp_path)()


def test_run_doctor_redacts_credential_from_stderr_in_error_message(monkeypatch, tmp_path):
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **k: _FakeCompletedProcess(stdout="not json", stderr="key=gsk_realsecret"),
    )

    with pytest.raises(RuntimeError) as exc_info:
        _run_doctor(tmp_path)()

    assert "gsk_realsecret" not in str(exc_info.value)


def test_run_doctor_redacts_home_path_and_credential_from_summary(monkeypatch, tmp_path):
    report = _report(
        [_check("a", "fail", summary=f"config at {Path.home()}/.openminion, key gsk_realsecret")]
    )
    monkeypatch.setattr(
        subprocess, "run", lambda *a, **k: _FakeCompletedProcess(stdout=json.dumps(report))
    )

    result = _run_doctor(tmp_path)()

    assert str(Path.home()) not in result
    assert "gsk_realsecret" not in result


def test_run_doctor_raises_on_timeout(monkeypatch, tmp_path):
    def fake_run(argv, **kwargs):
        raise subprocess.TimeoutExpired(cmd=argv, timeout=kwargs["timeout"])

    monkeypatch.setattr(subprocess, "run", fake_run)

    with pytest.raises(RuntimeError, match="timed out"):
        _run_doctor(tmp_path)()
