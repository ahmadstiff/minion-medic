"""Run `openminion doctor --json` against a target home and reduce it to a model-sized summary."""

import json
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from openminion import tool

from medic.redact import redact

MAX_ISSUES = 10
MAX_STRING_LENGTH = 300
DOCTOR_TIMEOUT_SECONDS = 30
CHECK_TURN_TIMEOUT_SECONDS = 120
_STDERR_PREVIEW_LENGTH = 500
_UNKNOWN_STATUS_SORTS_LAST = 2
_STATUS_SORT_ORDER = {"fail": 0, "warn": 1}


def _truncate(value, limit=MAX_STRING_LENGTH):
    if not isinstance(value, str) or len(value) <= limit:
        return value
    return value[:limit] + "..."


def summarize_doctor(report: dict) -> dict:
    """Reduce a parsed doctor report to its summary plus non-ok issues, truncated and capped."""
    if not isinstance(report, dict):
        raise ValueError(f"doctor report must be a JSON object, got {type(report).__name__}")

    checks = report.get("checks")
    if not isinstance(checks, list):
        raise ValueError(f"doctor report 'checks' must be a list, got {type(checks).__name__}")

    summary = report.get("summary")
    if summary is None:
        summary = {}
    elif not isinstance(summary, dict):
        raise ValueError(
            f"doctor report 'summary' must be a JSON object, got {type(summary).__name__}"
        )

    for index, check in enumerate(checks):
        if not isinstance(check, dict):
            raise ValueError(
                f"doctor report 'checks[{index}]' must be a JSON object, got {type(check).__name__}"
            )

    issues = [c for c in checks if c.get("status") != "ok"]
    issues.sort(key=lambda c: _STATUS_SORT_ORDER.get(c.get("status"), _UNKNOWN_STATUS_SORTS_LAST))

    reduced = []
    for check in issues[:MAX_ISSUES]:
        item = {
            "id": _truncate(check.get("id")),
            "status": check.get("status"),
            "severity": check.get("severity"),
            "summary": _truncate(check.get("summary")),
        }
        if "remediation" in check:
            item["remediation"] = _truncate(check.get("remediation"))
        reduced.append(item)

    return {
        "summary": {
            "status": summary.get("status"),
            "ok": summary.get("ok"),
            "counts": summary.get("counts"),
            "provider": summary.get("provider"),
            "agent": summary.get("agent"),
        },
        "issues": reduced,
    }


def doctor_tools(target_home: Path) -> list[Callable[..., str]]:
    """Return the doctor tool bound to target_home, so the model never picks which home to check."""

    @tool(min_scope="READ_ONLY", idempotent=True)
    def run_doctor(check_turn: bool = False) -> str:
        """Return a JSON summary of the target config's doctor check: status, counts, non-ok checks.

        Set check_turn=True to also send one real model request through the target config;
        this is the only way to catch a wrong model name, but it is slower and costs a call.
        """
        argv = [sys.executable, "-m", "openminion", "doctor", "--json"]
        if check_turn:
            argv.append("--check-turn")
        env = os.environ.copy()
        env["OPENMINION_HOME"] = str(target_home)
        env["OPENMINION_DATA_ROOT"] = str(target_home / ".openminion")
        timeout = CHECK_TURN_TIMEOUT_SECONDS if check_turn else DOCTOR_TIMEOUT_SECONDS

        try:
            result = subprocess.run(  # noqa: S603 - fixed argv, no shell, no untrusted input
                argv,
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
                env=env,
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f"openminion doctor timed out after {timeout}s") from exc

        try:
            report = json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            stderr_preview = redact(_truncate(result.stderr, _STDERR_PREVIEW_LENGTH))
            raise RuntimeError(
                f"openminion doctor produced invalid JSON: {stderr_preview}"
            ) from exc

        return json.dumps(redact(summarize_doctor(report)))

    return [run_doctor]
