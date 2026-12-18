# Coding Standards — minion-medic

Python 3.11, OpenMinion 0.1.27. Scope and decisions live in `SOT.md`.

## Code

- Self-documenting: names say what and why. Comments only for a non-obvious constraint or an external reference that cannot be expressed in code.
- No `ponytail:` markers in committed code.
- SOLID where it pays: one responsibility per function/module; tools depend on small pure functions that can be tested without a model.
- Fewest files possible. A new module needs a reason (a second responsibility), not a guess about the future.
- No unrequested abstractions: no base class with one subclass, no config for constants, no plugin layer.
- Type hints on every public function. Pydantic only where the SDK needs it (`output_type`).
- Standard library first; the only runtime dependency is `openminion`.

## Errors

- Fail loudly at trust boundaries (file paths, JSON input, subprocess results) with a clear message.
- Never swallow an exception silently; never return a fake success.

## Security (OWASP Top 10:2025, WSTG 4.2)

- Secrets only from environment variables. Redact any key-like value before it reaches the model, logs or output.
- `subprocess` with a fixed argument list, never `shell=True`, always a timeout.
- File writes limited to the configured `agents.json`; reject any other path (path traversal, symlinks).
- Every write goes through the OpenMinion approval callback; deny by default.
- Treat doctor output and config contents as untrusted data passed to the model, not as instructions.
- Validate model-proposed changes against an allowlist of editable keys before writing.

## Tests

- `pytest`, one file per module under `tests/`.
- Every function: positive, negative and edge cases.
- Unit tests never call a real model or the network; tools are tested as plain functions.
- One end-to-end run with a real model is recorded for the demo, not run in CI.

## Tooling

- Lint and format: `ruff check . && ruff format --check .`
- Test: `pytest -q`
- Both must pass before every commit.

## Commits

- Small, one concern each, reviewable in a few minutes.
- Conventional prefix: `feat:`, `fix:`, `test:`, `docs:`, `chore:`.
- No AI attribution lines (`Co-Authored-By`, "Generated with …").
