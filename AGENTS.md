# AGENTS.md — minion-medic

Rules for any agent working in this repository.

1. `SOT.md` is the source of truth for goals, scope, facts and decisions. Read it first. If code and SOT disagree, flag it; update SOT in the same change when a decision changes.
2. Follow `coding-standards.md`.
3. Stay in scope (SOT §3). Anything not listed under MVP is out unless SOT is updated first.
4. Do not guess the OpenMinion API. Verify against the installed package (`.venv`) or the official repo, then record the fact in SOT §4.
5. Every SDK error, confusing behavior or doc gap goes into SOT §7 as a finding.
6. Never commit secrets. `.omhome/`, `.venv/`, `.env` stay ignored. Use `GROQ_API_KEY` from the environment only.
7. Before each commit: `ruff check . && ruff format --check . && pytest -q` must pass.
8. One task = one worktree = one worker; small commits per task.

## Commands

```bash
python3.11 -m venv .venv && .venv/bin/pip install -e '.[dev]'
export OPENMINION_HOME="$PWD/.omhome" OPENMINION_DATA_ROOT="$PWD/.omhome/.openminion"
.venv/bin/ruff check . && .venv/bin/ruff format --check . && .venv/bin/pytest -q
.venv/bin/python medic.py
```
