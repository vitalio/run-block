# ADR 0005: Machine-Readable `--json` Runner Contract and Extraction of the Built-in LLM API Client

- **Status:** Accepted
- **Date:** 2026-12-24
- **Task:** D9
- **Supersedes:** `docs/adr/0001-built-in-api-agent-mode.md` sections 1 (HTTP/SSE client), 3 (model profiles and role routing), 4 (prompt caching and compaction), and 5 (`--step` supervisor mode and autopilot), plus model-invoked `run --done` inside `script` (section 2).

## Context

ADR 0001 put an LLM transport, profile routing, cache control, `chat.json` compaction, and an autopilot loop inside `run`. That made `src/agent.py` (about 1500 lines) and its UI coupling the largest non-core part of a tool whose durable value is different: a zero-dependency single-file session ledger, static risk scanner, OS sandbox executor, and clipboard handler. Rich frontends and provider loops now live outside (external frontends with a `tmux` two-window layout and a Unix-socket host broker). Those frontends currently have to scrape TUI frames or paste replies through `run -r`.

## Decision

### 1. Scope of `run`

`run` is: the session ledger (`<session>/0`, `<session>/<step>/`), the static risk scanner (`src/safety.py`, `src/shell_lex.py`), the OS sandbox executor (`src/sandbox.py`), the clipboard handler, and the fullscreen `i(nfo)` inspector laboratory for the bundle, script, and output. LLM API loops, model routing, autopilot, and rich frontends are external. Amended by D13: the `i(nfo)` inspector (`src/ui_ribbon.py`, `src/ui_info.py`, `src/ui_sections.py`) is no longer frozen; its scope is the laboratory defined in `docs/adr/0004-two-card-tui-layout.md` (single-card view, bundle `sys` / `usr` scope views, script findings, external-editor handoff, tmux-style mouse, muted green theme). It never executes steps, pastes replies, or resolves conflicts, and adds no LLM transport; deciding and running stays on the inline cards and `--json`. `run -r` / `-rc` and `extract_reply_block()` stay for web-chat workflows.

### 2. Common `--json` envelope

- Every command with `--json` prints exactly one JSON document to `stdout`: `{"schema": 1, "ok": true, ...}` or `{"schema": 1, "ok": false, "error": {"code": "...", "message": "..."}}`. Diagnostics go to `stderr`; the exit code is `0` for `ok: true`, `1` for a failed step or analysis result, and `2` for a contract error (nothing mutated).
- Step execution may emit NDJSON events (`step_start`, `step_end`) with `--json=stream`; the last event equals the single-document result.
- Field values derive from `<session>/meta.json` and `<step>/meta.json` through one record builder; no parallel schema is stored.

### 3. Session commands

- `run --start --json [-p TEXT] [--session NAME] [--sandbox MODE] [--force]` ingests a `Bundle-Protocol: 1` bundle (running `Bundle-Post-Run`, persisting `bundle_plan` with `"scope"` offsets) and returns `session`, `session_dir`, `workdir`, `sandbox`, `next_step`, `headers`, `bundle_plan`.
- `run --list [--archive] [--filter TEXT] [session] --json` and `run --show [session[/step]] [--part N | --script | --out | --system | --user] --json` read active sessions and archives (`<base_dir>/archive/<session>.tar.gz`) in memory; `--show` restores archives transparently as today.
- `run --done [session] [-m NOTE] [--report-file PATH] [--no-archive] --json` persists the full `completed_report` (models never call `--done`; the driver does so on a `[<session>] DONE` reply). With `--no-archive` the session stays unpacked so a frontend can flush files before `run --clean <session>` archives it; no new archive command exists.
- Files written by external tools belong under `<session>/ext/<tool>/`; archiving preserves them. `run` itself never reads or writes `chat.json` after the extraction.

### 4. Proposal, rejection, and execution

- `run --plan < script.sh` stays stateless (stdin-only analysis).
- `run --propose --json [--session S] [--fix-target REF] [--reasoning TEXT | --reasoning-file PATH] [--transport api_tool] < script` allocates the next step, writes `block.sh` (or `fix.py`), `plan.md` (reasoning), and `meta.json` with `"outcome": "proposed"`, validates syntax (or `validate_fix_ast()`), and returns `step`, `proposed_sha256`, `plan`, and `findings`. A valid candidate step is always materialized, so artifacts stay 1:1 with the driver's tool calls.
- `run --reject <session>/<step> [-m REASON] --json` moves only a step with `outcome: "proposed"` to `not-run`. Any other state, including an already rejected or executed step, returns `step_not_proposed` with the current outcome and mutates nothing. The result carries `tool_result` equal to `[<session>/<step>] NOT RUN: ...`.
- Hashes: `proposed_sha256` is fixed at propose time. `script_sha256` is the SHA-256 of the script bytes actually handed to the shell, taken at spawn time before any instrumentation (progress markers, `Bundle-Pre-Run`). `edited` is `script_sha256 != proposed_sha256`. All three are persisted in `<step>/meta.json` and returned in results. After an `e(dit)` change, syntax and `src/safety.py` findings are re-evaluated before execution.
- Script source for `run [--headless -y] [--json] <session>/<step> [--expect-sha256 H]`:
  - `proposed` step, empty or TTY `stdin`: run `block.sh` from disk.
  - `proposed` step, non-empty `stdin`: it must equal `block.sh` byte for byte, otherwise `script_conflict`.
  - Missing step, non-empty `stdin`: legacy behavior, `stdin` is the script.
  - Missing step, empty `stdin`: `empty_script`.
  - Existing non-`proposed` step: `step_not_proposed` (re-execution uses `--retry`).
- `--expect-sha256 H` is checked against the effective script, the one that will actually run. A mismatch aborts before execution with `sha256_mismatch` (`expected`, `actual`), exit `2`, and an unchanged `meta.json` (the step stays `proposed`). In interactive mode it checks the script loaded into `START STEP`; a later human `e(dit)` is deliberate approval and is reported via `edited`.
- Headless execution runs `Bundle-Pre-Run`, `scrub_child_env()`, and `Bundle-Post-Run`, persists `<step>/out` and `<step>/out.ansi`, and returns `step`, `outcome`, `exit_code`, `duration_ms`, `proposed_sha256`, `script_sha256`, `edited`, `findings`, `output` (`step_output_payload()`: output or attachment without `prompt.md`; the `NOT RUN` line for `not-run` / `aborted`), `prompt` (`prompt.md` text or `null`), and `tool_result` (the `step_payload()` text, i.e. `output` plus the prompt used for clipboard copies, so both paths agree byte for byte).
- Interrupted execution (amended by D16): a running step stopped by `SIGINT` yields `outcome: "interrupted"`, distinct from `failed` (the step ran to a non-zero exit) and `aborted` (the step never started). The step's `exit_code` is `130`, also when the step itself ended by `SIGINT`; the document is `ok: false` with `error.code: "interrupted"`, and `output` / `tool_result` carry the output captured so far, never a `NOT RUN` line. Headless `--json` exits `1` like any failed step result.
- `RUN_BLOCK_APPROVE_CMD` / `approve_cmd` stays a local, stateless pre-execution hook (no LLM, receives the `--plan` JSON on `stdin`). It also applies to headless runs; `reject` yields `NOT RUN`. Autopilot loops move to external tools.

### 5. Interactive broker handoff

An external broker runs `run [--expect-sha256 H] --json-out PATH <session>/<step>` on a TTY (for example in the `1:run` `tmux` window), so `START STEP` / `END STEP` cards, `src/safety.py` warnings, `e(dit)`, `i(nfo)`, and scrollback behave as usual. On exit `run` atomically writes the same result document as headless `--json` to `PATH`; reject, abort, and `Ctrl+C` or `SIGINT` at the `START STEP` or reopen card produce `outcome: "not-run"` or `"aborted"` with a `NOT RUN` `tool_result`. A step stopped by `SIGINT` while running produces the `interrupted` document from section 4 with the captured `output`, and `run` exits `130`. No screen scraping is required, and `stdout` stays the human card stream.

Phase reporting (amendment): a broker that marks its terminal as waiting
for the operator or running also needs the current card phase, which the
result document only gives on exit. With `RUN_BLOCK_PHASE_FD=N` in the
environment, `run` writes one NDJSON line per transition to the inherited
descriptor `N`:
`{"schema": 1, "event": "phase", "phase": "<phase>", "card": "<card>", "ref": "<ref>"}`.
Phases are `waiting` (`card`: `start`, `end`, `reopen`, `session`; `card`
appears only here), `running`, and an explicit final `done`; EOF without
`done` also means completion. `ref` is the step ref for step runs (also at
their reopen card) and the session name for `--reopen` and
`--start --confirm`. Only cards that really wait emit `waiting`: modals, the
prompt editor, and `i(nfo)` stay inside it, and auto-confirmed cards emit
none. `SIGINT` while running leads to `waiting` `end`, and a cancelled card to
`done`; the interrupted outcome stays in the result document. The channel is
best effort: an invalid, closed, or broken descriptor never changes the step
or exit code, and the first write error disables it. The variable is read from
the environment only, removed before any child starts, and the descriptor is
not inherited. There is no version marker; an older `run` writes nothing.

### 6. Tool protocol rule

`agents/run-api.md` (`EMBEDDED_RULE_API`) stays embedded as the single tool-protocol template. `run --show [<session>[/0]] --system --transport api_tool` returns the `[system]` scope with the Bash rule swapped for it via `split_bundle_by_scope()` (already parameterized), so external clients do not duplicate the text. `agents/run.md` remains the default.

### 7. Extraction and compatibility

- Remove `src/agent.py`, `tests/test_agent.py`, the HTTP/SSE transport, `RUN_BLOCK_MODEL*`, `RUN_BLOCK_CACHE`, `RUN_BLOCK_COMPACT_TOKENS`, `persist_session_profile()`, `chat.json` compaction, and token/cache `Stats:` lines.
- Keep `split_bundle_by_scope()` / `classify_bundle_parts_for_api()` (`"scope"` classification), and keep `scrub_child_env()` stripping `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `DEEPSEEK_API_KEY`, `RUN_BLOCK_API_KEY`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, and `AWS_SESSION_TOKEN` in every sandbox mode.
- The removal shipped as a breaking `MINOR` release, since the project stays on `0.x` (see `AGENTS.md`). The `-P` / `--profile` shims are removed: the flag is now an unknown option, and the legacy `profiles`, `default_profile`, and `roles` keys are no longer special-cased.
- The frontend extension, the Unix-socket broker, and `tmux` window switching live outside this repository.

## Rejected Alternatives

- **Keeping the API client behind an optional build flag:** it still needs maintenance, tests, and UI coupling for a path that external tools now own.
- **Extending `--plan` with state:** it would break the stateless stdin-only analysis; `--propose` makes materialization explicit.
- **JSON result on `stdout` for interactive steps:** `stdout` carries the card stream; a separate `--json-out` file avoids interleaving.
- **Reading `chat.json` in `i(nfo)`:** ties the frozen inspector to a transcript format that `run` no longer writes.
- **A phase state file or a phase hook command:** polling a file misses short phases, and a hook spawns a process per transition and would need the hook allowlist; the inherited descriptor needs neither.

## Consequences

- External drivers get a stable propose, approve or reject, execute contract over files and JSON without parsing frames.
- `run` shrinks and loses its largest dependency surface; session artifacts remain the shared ledger.
- Follow-up tasks `D4`-`D8` extend this contract (`state_before`/`state_after`, hash chain, `parent_step`) through the same record builder.
