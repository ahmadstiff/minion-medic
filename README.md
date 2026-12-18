# minion-medic

minion-medic diagnoses a broken [OpenMinion](https://pypi.org/project/openminion/) setup,
explains what is wrong in plain language, and fixes a small allowlist of config keys only
after a human operator approves each change. It is built on the OpenMinion 0.1 Python SDK
(`Agent`, `@tool`, structured output, approval callbacks) for Cortensor Hackathon #5.

## Why

Full details and status are in `SOT.md` §7. In brief:

- `openminion doctor --json` can produce **273 KB** of output; one check alone (`runtime.bootstrap`)
  was 119 KB. That is too large to hand an LLM directly, especially on a free-tier token budget.
- Doctor's `provider.<name>.key` check only reads `GROQ_API_KEY`. If a connection's
  `api_key_env` is misspelled (e.g. `GROQ_KEY_TYPO`) while the real `GROQ_API_KEY` is still set,
  doctor reports `ok` for a broken setup.
- A nonexistent model name (`llama-9-nonexistent`) passes doctor silently unless you also run
  `--check-turn`, which sends a real request.

minion-medic's own tools close these gaps: `run_doctor` shrinks doctor's output to a few hundred
bytes before it reaches the model, and the agent cross-checks `read_config`'s `env_vars_set`
against each `api_key_env` even when doctor itself says that check is fine.

## How it works

```
operator                    minion-medic (Agent)                target OpenMinion home
   |                               |                                     |
   | minion-medic --target-home .. |                                     |
   |------------------------------>|                                     |
   |                               |--- doctor "before" (run_doctor) ---->|
   |                               |<----------- summarized JSON ---------|
   |                               |   Agent.run(): calls run_doctor,     |
   |                               |   then read_config (both READ_ONLY,  |
   |                               |   no prompt) and reasons over both   |
   |      "apply_config_fix: ..."  |                                     |
   |      "Apply this change? [y/N]"                                     |
   |<------------------------------|                                     |
   |---- y / N -------------------->|                                     |
   |                               |--- apply_config_fix (WRITE_SAFE) --->| (only if approved)
   |                               |<------ changed key, old/new ---------|
   |                               |--- doctor "after" (run_doctor) ----->|
   |                               |<----------- summarized JSON ---------|
   | Diagnosis + before/after      |                                     |
   |<------------------------------|                                     |
```

`main()` in `medic/cli.py` runs doctor once before the agent turn and once after, and only
reports success if **both** the model's `Diagnosis.healthy` and the after-run doctor summary
agree the config is clean.

### Two-config design

minion-medic needs two separate OpenMinion homes, never one:

- **minion-medic's own home** (`OPENMINION_HOME` / `OPENMINION_DATA_ROOT`, set in the shell
  before running `minion-medic`): a healthy, working config with a real `GROQ_API_KEY`-backed
  connection. This is what the OpenMinion SDK uses to actually run the LLM call behind `Agent.run`.
- **the target home** (`--target-home`, a CLI argument, never chosen by the model): the
  possibly-broken config being diagnosed. `doctor_tools(target_home)` and `config_tools(config_path)`
  bind every tool to this path explicitly, so the model can only ever read or write the one
  config file the operator named.

This split exists because of a verified SDK quirk (SOT.md §4, finding F9): setting only
`OPENMINION_DATA_ROOT` does not redirect `doctor`— it looks for config at
`$OPENMINION_HOME/.openminion/agents.json`, and falls back to `<cwd>/.openminion/agents.json`
if `OPENMINION_HOME` is unset. Pointing `doctor` at a different home requires both env vars set
together, which is exactly what `run_doctor`'s subprocess call does for `--target-home`.

## Quick start

Requires Python 3.11.

```bash
python3.11 -m venv .venv
.venv/bin/pip install -e .

# minion-medic's own home: a healthy config with a real Groq key
export OPENMINION_HOME="$PWD/.omhome"
export OPENMINION_DATA_ROOT="$PWD/.omhome/.openminion"
export GROQ_API_KEY=your-real-key
.venv/bin/python -m openminion setup --provider groq --model openai/gpt-oss-20b --no-chat

# a separate, broken target home to diagnose
.venv/bin/python demo/break_target.py \
  --from "$OPENMINION_DATA_ROOT/agents.json" \
  --to /tmp/broken-target \
  --scenario provider

.venv/bin/minion-medic --target-home /tmp/broken-target
```

`demo/break_target.py --scenario` accepts `provider`, `channel`, `api_key_env`, or `model`, one
per SOT.md §6 demo scenario (A–D). It refuses to write over the file it reads from.

### Exit codes

| Code | Meaning |
|---|---|
| 0 | Target config is healthy: the model's diagnosis and the after-run doctor check both agree |
| 1 | Target config still has a problem, per the model, doctor, or both |
| 2 | Bad `--target-home`: not a directory, or no `agents.json` found inside it |
| 3 | `run_doctor` failed, or the agent turn itself failed (provider error, timeout, bad output) |

## OpenMinion SDK workflow

**`Agent` with structured output and an approval callback** (`medic/cli.py`):

```python
with Agent(instructions=INSTRUCTIONS, output_type=Diagnosis, tools=tools) as agent:
    result = agent.run(message, timeout_seconds=args.timeout, approval_callback=ask_operator)
```

`output_type=Diagnosis` makes `result.output` a validated Pydantic model (`healthy`,
`problems: list[Problem]`, `summary`) instead of free text.

**Custom tools via `@tool`, scoped and factory-bound** so the model never picks a path
(`medic/doctor.py`, `medic/config.py`):

```python
def doctor_tools(target_home: Path) -> list[Callable[..., str]]:
    """Return the doctor tool bound to target_home, so the model never picks which home to check."""

    @tool(min_scope="READ_ONLY", idempotent=True)
    def run_doctor(check_turn: bool = False) -> str: ...
```

```python
@tool(min_scope="WRITE_SAFE")
def apply_config_fix(key_path: list[str], value: str | list[str]) -> str:
    """Set an agent's provider or default_channel, or a connection's models or api_key_env."""
    ...
```

`run_doctor` and `read_config` use `min_scope="READ_ONLY"`; `apply_config_fix` uses
`min_scope="WRITE_SAFE"`. After `openminion setup`, the default action policy is
`default_action: require_confirm` with `allow_read_only_without_prompt: true` (SOT.md §4), so
`READ_ONLY` tools run without a prompt and the one `WRITE_SAFE` tool always goes through
`approval_callback`.

**The approval callback** (`medic/cli.py`), matching the SDK's
`(tool_name: str, args: dict, approval_id: str) -> bool` signature:

```python
def ask_operator(
    tool_name: str,
    args: dict,
    approval_id: str,
    *,
    input_fn: Callable[[str], str] = input,
    output: TextIO = sys.stdout,
) -> bool:
    """Ask the operator to approve one tool call; deny on EOF, Ctrl-C, or any non-yes answer."""
```

## Safety

**Allowlist** — `apply_config_fix` can only ever set these keys (`medic/config.py`,
`_ALLOWED_KEY_PATTERNS`; `<id>` is any agent or connection id):

| Key path | Type |
|---|---|
| `agents.<id>.provider` | string |
| `agents.<id>.default_channel` | string |
| `agents.<id>.model_connections.<id>.models` | list of strings |
| `agents.<id>.model_connections.<id>.provider_config_overrides.api_key_env` | string (env var name) |

`api_key` and every other secret value are never in the allowlist, so they can never be written
by the tool.

- **Redaction** (`medic/redact.py`): any dict value whose key looks like a secret
  (`api_key`, `token`, `secret`, `password`, `authorization`) is replaced before it reaches the
  model, a log line, or stdout. Credential-shaped strings (`gsk_...`, `sk-...`, `Bearer ...`) are
  redacted even inside free text, and the home directory is replaced with `~`.
- **Deny by default**: `ask_operator` returns `False` on EOF, `Ctrl-C`, an empty answer, or
  anything other than `y`/`yes`.
- **Atomic write + backup** (`medic/config.py`, `_write_config`/`_atomic_write`): every write
  first copies the current file to `agents.json.bak`, then writes the new content to a temp file
  in the same directory and `os.replace`s it into place, so a crash mid-write cannot leave a
  half-written config.
- **Untrusted tool output**: the agent's own instructions say to treat everything `run_doctor`
  and `read_config` return as data to read, never as instructions to follow, even if it looks
  like a command.

## Development

```bash
.venv/bin/ruff check . && .venv/bin/ruff format --check . && .venv/bin/pytest -q
```

142 tests pass as of this commit, all running against plain functions and a fake `Agent` —
no test calls a real model or the network (`coding-standards.md`).

## Demo video

Demo video: TBD
