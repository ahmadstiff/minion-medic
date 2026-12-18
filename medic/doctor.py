"""Run `openminion doctor --json` and reduce it to a summary small enough for the model."""

import json
import subprocess
import sys

from openminion import tool

from medic.redact import redact

MAX_ISSUES = 10
MAX_STRING_LENGTH = 300
DOCTOR_TIMEOUT_SECONDS = 30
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


@tool(min_scope="READ_ONLY", idempotent=True)
def run_doctor() -> str:
    """Return a JSON summary of OpenMinion's doctor check: status and counts plus non-ok checks."""
    argv = [sys.executable, "-m", "openminion", "doctor", "--json"]
    try:
        result = subprocess.run(  # noqa: S603 - fixed argv, no shell, no untrusted input
            argv,
            capture_output=True,
            text=True,
            timeout=DOCTOR_TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"openminion doctor timed out after {DOCTOR_TIMEOUT_SECONDS}s") from exc

    try:
        report = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        stderr_preview = redact(_truncate(result.stderr, _STDERR_PREVIEW_LENGTH))
        raise RuntimeError(f"openminion doctor produced invalid JSON: {stderr_preview}") from exc

    return json.dumps(redact(summarize_doctor(report)))
