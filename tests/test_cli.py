import io
import json
import subprocess

import pytest
from openminion import ProviderError
from pydantic import ValidationError

import medic.cli as cli_module
from medic.cli import Diagnosis, Problem, ask_operator, main

# ask_operator


def _ask(answer_or_exc, args=None):
    output = io.StringIO()
    if isinstance(answer_or_exc, BaseException):

        def input_fn(_prompt):
            raise answer_or_exc
    else:

        def input_fn(_prompt):
            return answer_or_exc

    result = ask_operator(
        "apply_config_fix",
        args or {"key_path": ["x"]},
        "approval-1",
        input_fn=input_fn,
        output=output,
    )
    return result, output.getvalue()


def test_ask_operator_accepts_lowercase_y():
    assert _ask("y")[0] is True


def test_ask_operator_accepts_yes_with_whitespace_and_case():
    assert _ask(" YES ")[0] is True


def test_ask_operator_denies_n():
    assert _ask("n")[0] is False


def test_ask_operator_denies_empty_answer():
    assert _ask("")[0] is False


def test_ask_operator_denies_other_text():
    assert _ask("maybe")[0] is False


def test_ask_operator_denies_on_eof():
    assert _ask(EOFError())[0] is False


def test_ask_operator_denies_on_keyboard_interrupt():
    assert _ask(KeyboardInterrupt())[0] is False


def test_ask_operator_prints_tool_name_and_redacts_credential_in_args():
    result, printed = _ask("n", args={"value": "gsk_realsecrettoken"})

    assert result is False
    assert "gsk_realsecrettoken" not in printed
    assert "apply_config_fix" in printed


# target validation (via main)


def test_main_rejects_missing_target_home(tmp_path, capsys):
    missing = tmp_path / "nope"

    assert main(["--target-home", str(missing)]) == 2
    assert "does not exist" in capsys.readouterr().err


def test_main_rejects_file_as_target_home(tmp_path, capsys):
    target = tmp_path / "somefile"
    target.write_text("not a directory")

    assert main(["--target-home", str(target)]) == 2
    assert "does not exist" in capsys.readouterr().err


def test_main_rejects_target_home_without_config(tmp_path, capsys):
    target = tmp_path / "home"
    target.mkdir()

    assert main(["--target-home", str(target)]) == 2
    assert "no OpenMinion config found" in capsys.readouterr().err


# main with a fake Agent


def _make_target_home(tmp_path):
    target = tmp_path / "target"
    (target / ".openminion").mkdir(parents=True)
    (target / ".openminion" / "agents.json").write_text("{}")
    return target


class _FakeCompletedProcess:
    def __init__(self, stdout):
        self.stdout = stdout
        self.stderr = ""
        self.returncode = 0


_HEALTHY_REPORT = {
    "checks": [],
    "summary": {
        "ok": True,
        "status": "ok",
        "counts": {"ok": 1, "warn": 0, "fail": 0},
        "provider": "groq",
        "agent": "medic",
    },
}


class _FakeAgentResult:
    def __init__(self, output):
        self.output = output


def _fake_agent_class(run_result=None, run_error=None):
    class _FakeAgent:
        def __init__(self, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def run(self, *_args, **_kwargs):
            if run_error is not None:
                raise run_error
            return run_result

    return _FakeAgent


def test_main_returns_0_when_diagnosis_is_healthy(tmp_path, monkeypatch):
    target = _make_target_home(tmp_path)
    monkeypatch.setattr(
        subprocess, "run", lambda *a, **k: _FakeCompletedProcess(json.dumps(_HEALTHY_REPORT))
    )
    diagnosis = Diagnosis(healthy=True, problems=[], summary="all good")
    monkeypatch.setattr(cli_module, "Agent", _fake_agent_class(_FakeAgentResult(diagnosis)))

    assert main(["--target-home", str(target)]) == 0


def test_main_returns_1_when_problems_remain(tmp_path, monkeypatch):
    target = _make_target_home(tmp_path)
    monkeypatch.setattr(
        subprocess, "run", lambda *a, **k: _FakeCompletedProcess(json.dumps(_HEALTHY_REPORT))
    )
    problem = Problem(check_id="provider.supported", cause="typo", fix="set groq", applied=False)
    diagnosis = Diagnosis(healthy=False, problems=[problem], summary="found one problem")
    monkeypatch.setattr(cli_module, "Agent", _fake_agent_class(_FakeAgentResult(diagnosis)))

    assert main(["--target-home", str(target)]) == 1


def test_main_returns_3_on_provider_error_without_traceback(tmp_path, monkeypatch, capsys):
    target = _make_target_home(tmp_path)
    monkeypatch.setattr(
        subprocess, "run", lambda *a, **k: _FakeCompletedProcess(json.dumps(_HEALTHY_REPORT))
    )
    monkeypatch.setattr(
        cli_module, "Agent", _fake_agent_class(run_error=ProviderError("boom", code="rate_limited"))
    )

    exit_code = main(["--target-home", str(target)])

    err = capsys.readouterr().err
    assert exit_code == 3
    assert "Traceback" not in err
    assert "boom" in err


# R2: direct run_doctor() failures must not crash main with a traceback


def test_main_returns_3_when_doctor_before_run_fails(tmp_path, monkeypatch, capsys):
    target = _make_target_home(tmp_path)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: _FakeCompletedProcess("not json"))

    exit_code = main(["--target-home", str(target)])

    err = capsys.readouterr().err
    assert exit_code == 3
    assert "Traceback" not in err
    assert "medic: doctor error:" in err


def test_main_returns_3_when_doctor_after_run_fails(tmp_path, monkeypatch, capsys):
    target = _make_target_home(tmp_path)
    calls = {"count": 0}

    def fake_run(*_a, **_k):
        calls["count"] += 1
        if calls["count"] == 1:
            return _FakeCompletedProcess(json.dumps(_HEALTHY_REPORT))
        return _FakeCompletedProcess("not json")

    monkeypatch.setattr(subprocess, "run", fake_run)
    diagnosis = Diagnosis(healthy=True, problems=[], summary="all good")
    monkeypatch.setattr(cli_module, "Agent", _fake_agent_class(_FakeAgentResult(diagnosis)))

    exit_code = main(["--target-home", str(target)])

    err = capsys.readouterr().err
    assert exit_code == 3
    assert "Traceback" not in err
    assert "medic: doctor error:" in err


# R5: before/after lines, printed in order, from a fake doctor


def test_main_prints_doctor_before_and_after_lines_in_order(tmp_path, monkeypatch, capsys):
    target = _make_target_home(tmp_path)
    before_report = {
        "checks": [],
        "summary": {"ok": False, "status": "fail", "counts": {"ok": 0, "warn": 0, "fail": 1}},
    }
    after_report = {
        "checks": [],
        "summary": {"ok": True, "status": "ok", "counts": {"ok": 1, "warn": 0, "fail": 0}},
    }
    calls = {"count": 0}

    def fake_run(*_a, **_k):
        calls["count"] += 1
        report = before_report if calls["count"] == 1 else after_report
        return _FakeCompletedProcess(json.dumps(report))

    monkeypatch.setattr(subprocess, "run", fake_run)
    diagnosis = Diagnosis(healthy=True, problems=[], summary="all good")
    monkeypatch.setattr(cli_module, "Agent", _fake_agent_class(_FakeAgentResult(diagnosis)))

    main(["--target-home", str(target)])

    out = capsys.readouterr().out
    before_index = out.index("doctor before: fail (fail=1 warn=0)")
    after_index = out.index("doctor after: ok (fail=0 warn=0)")
    assert before_index < after_index


# R3: exit code must require both the model's and the doctor's say-so


def test_main_returns_1_when_model_says_healthy_but_doctor_disagrees(tmp_path, monkeypatch):
    target = _make_target_home(tmp_path)
    unhealthy_report = {
        "checks": [],
        "summary": {"ok": False, "status": "fail", "counts": {"ok": 0, "warn": 0, "fail": 1}},
    }
    monkeypatch.setattr(
        subprocess, "run", lambda *a, **k: _FakeCompletedProcess(json.dumps(unhealthy_report))
    )
    diagnosis = Diagnosis(healthy=True, problems=[], summary="claims all good")
    monkeypatch.setattr(cli_module, "Agent", _fake_agent_class(_FakeAgentResult(diagnosis)))

    assert main(["--target-home", str(target)]) == 1


def test_main_returns_1_when_doctor_says_healthy_but_model_disagrees(tmp_path, monkeypatch):
    target = _make_target_home(tmp_path)
    monkeypatch.setattr(
        subprocess, "run", lambda *a, **k: _FakeCompletedProcess(json.dumps(_HEALTHY_REPORT))
    )
    problem = Problem(check_id="x", cause="c", fix="f", applied=False)
    diagnosis = Diagnosis(healthy=False, problems=[problem], summary="found one problem")
    monkeypatch.setattr(cli_module, "Agent", _fake_agent_class(_FakeAgentResult(diagnosis)))

    assert main(["--target-home", str(target)]) == 1


# R4: the after-run check must pass through --check-turn


def test_main_passes_check_turn_to_after_run_doctor_call(tmp_path, monkeypatch):
    target = _make_target_home(tmp_path)
    captured = []

    def fake_run(argv, **kwargs):
        captured.append(argv)
        return _FakeCompletedProcess(json.dumps(_HEALTHY_REPORT))

    monkeypatch.setattr(subprocess, "run", fake_run)
    diagnosis = Diagnosis(healthy=True, problems=[], summary="all good")
    monkeypatch.setattr(cli_module, "Agent", _fake_agent_class(_FakeAgentResult(diagnosis)))

    main(["--target-home", str(target), "--check-turn"])

    assert "--check-turn" not in captured[0]
    assert "--check-turn" in captured[1]


# Diagnosis validation


def test_diagnosis_rejects_wrong_shape():
    with pytest.raises(ValidationError):
        Diagnosis(healthy=True, problems=[{"check_id": "x"}], summary="s")
