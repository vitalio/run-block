### 🔎 [REVIEW] F146: Add e(dit) to START SESSION and START STEP inline cards

> - **Depends on:** `F145`
> - **Note:** Inline START STEP and START SESSION cards gain e(dit)

- Affected files/symbols: `src/ui_prompt.py` (`confirm_execution()`, `offer_clipboard_copy()` for `START SESSION`, `_build_prompt_yes_no_suffix()`, `_on_start_step_edit`, `_on_clip_edit`, `open_script_in_editor()`), `src/ui_editor.py` (`_ExternalEditorScreen`), `README.md`, `docs/adr/0004-two-card-tui-layout.md`.
- Inline `START STEP` gains `e(dit)`: opens the step script (`block.sh` / `fix.py`) in the external editor (`resolve_editor_command()`); on return the card is redrawn with syntax, safety findings, summary, and `(edited)` stats recomputed, and the `*.orig` backup is kept as for in-TUI edits.
- Inline `START SESSION` gains `e(dit)`: opens the bundle `<session>/0` raw content in the external editor, then refreshes bundle meta (`refresh_bundle_meta()`) and redraws the card.
- `prompt.md` is never part of this raw view; it stays reachable only via `p(rompt)`.

- Bump: MINOR
- Acceptance criteria:
  - `e` / `e(dit)` is shown and handled on inline `START STEP` and `START SESSION`, and does not break `y`/`n`/`i`/`p`/copy keys.
  - Editing the script re-validates syntax and re-scans risks before the next confirmation; an edit that breaks syntax is reported like in-TUI edits.
  - Without a TTY or under `IN_RUN_BLOCK=1` behavior is unchanged.
  - Tests in `tests/test_ui_prompt.py` cover key handling, redraw after edit, and editor failure.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

---

### 🎯 [NEXT] F147: Add e(dit) to END STEP, NOT RUN, SYNTAX ERROR and other inline cards

> - **Depends on:** `F146`

- Affected files/symbols: `src/ui_prompt.py` (`offer_clipboard_copy()`, `_existing_step_info()`, `_redraw_box()`, `_on_clip_edit`), `src/ui.py` (inline card prompt text), `src/ui_artifacts.py`, `README.md`, `docs/adr/0004-two-card-tui-layout.md`.
- Inline `END STEP` gains `e(dit)`: opens `<step>/out` (the content sent to the model) in the external editor, updates stats/clipboard target (`resolve_clipboard_target()`) and redraws the card.
- Inline `NOT RUN`, `SYNTAX ERROR`, `END SESSION`, and any other inline card gain `e(dit)` opening the raw artifact that exists for that card (`out`, `reply.raw`, `block.sh`, or bundle `0`), with editing allowed, including for steps that were not run.
- `prompt.md` is never part of the raw view; it stays reachable only via `p(rompt)`.
- If a card has no editable artifact, `e(dit)` is not offered.
- Reuse the editing path introduced for `START STEP` / `START SESSION`; no second editor-handoff implementation.

- Bump: MINOR
- Acceptance criteria:
  - `e(dit)` is available on every inline card that has a backing artifact and is hidden otherwise.
  - Edits are persisted (with `*.orig` backup) and reflected in the redrawn card and in the copied payload.
  - Tests in `tests/test_ui_prompt.py` cover `END STEP`, `NOT RUN`, `SYNTAX ERROR`, and the no-artifact case.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

---

### 🎯 [NEXT] B50: Parse only the cd target before compound operators in _classify_shell_stmt

> - **Depends on:** `F147`

- Problem: In `src/safety.py`, `_classify_shell_stmt()` matches `^cd\s+(.+)$` against the full logical line and returns early. On compound one-liners like `cd <workdir> && cmd1; cmd2`, the entire trailing command chain is captured into `cd_dirs` (showing up in `Workdir: ... (cd -> ...)` on `START STEP`) and the remaining commands on the line are skipped (`(no detected operations)`).
- Scope: Keep the fix compact in `src/safety.py` without adding a new shell-parsing subsystem. Extract only the `cd` target before the first unquoted command separator (`&&`, `||`, `;`, `|`), apply the `resolved_cd != wdir.resolve()` check to that target alone, and classify the remaining tail on the same line.
- Affected files: `src/safety.py` (`_classify_shell_stmt`), `tests/test_safety.py`.
- Acceptance criteria:
  - Compound one-liners starting with `cd <workdir> && ...` or `cd <dir>; ...` record only the actual `cd` target in `cd_dirs` (omitting it when it resolves to `Workdir`), never the trailing commands.
  - Operations following `cd <dir> && ...` or `cd <dir>; ...` on the same line are still classified in the step summary.
  - Change stays minimal in `src/safety.py` without duplicating `src/shell_lex.py` tokenizers.
  - Unit tests in `tests/test_safety.py` cover `cd <workdir> && ...`, `cd <other> && ...`, and `cd <dir>; ...`.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

---

### 🎯 [NEXT] F144: Add common --json envelope, session --json commands, --no-archive, and ext/ artifacts for external brokers

> - **Depends on:** `B50`

- Bump: `MINOR`
- Affected files/symbols: `src/cli.py` (`_dispatch_cli()`), `src/inspect_cmd.py` (`cmd_list()`, `cmd_show()`, `cmd_done()`), `src/bundle.py`, `src/session_meta.py`, `docs/adr/0005-json-runner-contract-and-api-client-extraction.md`.
- Implement the ADR 0005 envelope and session commands without changing default human-readable output:
  - Add a single record builder (derived from `<session>/meta.json` and `<step>/meta.json`) and the envelope `{"schema": 1, "ok": ..., "error": {"code", "message"}}` with exit codes `0` / `1` / `2`, diagnostics on `stderr`.
  - `run --start --json` returns `session`, `session_dir`, `workdir`, `sandbox`, `next_step`, `headers`, `bundle_plan`.
  - `run --list [--archive] [--filter TEXT] [session] --json` and `run --show [session[/step]] [--part N | --script | --out | --system | --user] --json` read active sessions and archives in memory or restore them transparently.
  - `run --done [session] [-m NOTE] [--report-file PATH] [--no-archive] --json` persists the full `completed_report`; `--no-archive` skips `auto_archive` so `run --clean <session>` can pack the session later.
  - Preserve `<session>/ext/<tool>/` files through archiving and restoration.
- Acceptance criteria:
  - Default interactive `run` output and cards are unchanged.
  - Unit tests cover the envelope, error codes, and `--json` schemas for `--start`, `--list`, `--show`, and `--done` (active and archived sessions, `--no-archive`, `ext/` round trip).
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

---

### 🎯 [NEXT] F150: Add run --show --system --transport api_tool for the tool-protocol rule

> - **Depends on:** `F144`

- Bump: `MINOR`
- Affected files/symbols: `src/inspect_cmd.py` (`_show_bundle_scope()`), `src/bundle_plan.py` (`split_bundle_by_scope()`), `src/header.py` (`EMBEDDED_RULE_API`, `HELP_INSPECT_COMMANDS`), `agents/run-api.md`, `README.md`.
- Make `run --show [<session>[/0]] --system --transport api_tool` return the `[system]` scope with the `vitalio/run-block:run` Bash rule swapped for `EMBEDDED_RULE_API` via `split_bundle_by_scope()` rule-text parameters, independent of `src/agent.py`; keep `agents/run.md` the default; reword `agents/run-api.md` as a transport-neutral tool-protocol template.
- Acceptance criteria:
  - Tests cover the swap, the default (no swap), archived sessions, and rejection of `--transport` without `--system`.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

---

### 🎯 [NEXT] F148: Add run --propose, --reject, reasoning flags, and script hashes

> - **Depends on:** `F144`

- Bump: `MINOR`
- Affected files/symbols: `src/cli.py`, `src/runner.py` (`cmd_normal()`), `src/fix.py` (`cmd_fix()`, `validate_fix_ast()`), `src/safety.py` (`analyze_script()`), `src/session_meta.py`.
- Implement ADR 0005 section 4 proposal and rejection:
  - `run --propose --json [--session S] [--fix-target REF] [--reasoning TEXT | --reasoning-file PATH] [--transport api_tool] < script` materializes the next step (`block.sh` or `fix.py`, `plan.md`, `meta.json` with `"outcome": "proposed"` and `proposed_sha256`) and returns `step`, `proposed_sha256`, `plan`, `findings`.
  - `run --reject <session>/<step> [-m REASON] --json` moves only `proposed` steps to `not-run`; any other state returns `step_not_proposed` with the current outcome and mutates nothing; the result carries `tool_result` `[<session>/<step>] NOT RUN: ...`.
  - `--reasoning` / `--reasoning-file` also work on normal and `--fix` steps and render in `START STEP`.
- Acceptance criteria:
  - Tests cover propose for bash and `--fix` steps, syntax and AST failures, `findings`, reasoning persistence, reject of `proposed`, and `step_not_proposed` for executed, rejected, and missing steps.
  - `--plan` stays stateless and unchanged.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

---

### 🎯 [NEXT] F149: Add --json step execution, --json-out, --expect-sha256, and executed-script hashes

> - **Depends on:** `F148`

- Bump: `MINOR`
- Affected files/symbols: `src/cli.py`, `src/runner.py` (`run_script()`, `_StepExecution`), `src/ui_prompt.py` (`confirm_execution()`), `src/fix.py`, `src/safety.py` (`run_approve_cmd()`).
- Implement ADR 0005 sections 4 and 5 execution:
  - `run [--headless -y] [--json[=stream]] <session>/<step> [--expect-sha256 H]` with the script-source table (`proposed` from `block.sh`, `script_conflict`, `empty_script`, `step_not_proposed`) and `sha256_mismatch` (exit `2`, `meta.json` unchanged).
  - Persist `proposed_sha256`, `script_sha256` (bytes handed to the shell, before instrumentation), and `edited` in `<step>/meta.json`; re-evaluate syntax and `findings` after `e(dit)`.
  - Result document: `step`, `outcome`, `exit_code`, `duration_ms`, hashes, `findings`, `tool_result` built from `step_payload()`.
  - `--json-out PATH` writes the same document atomically on exit in interactive mode, including `not-run` / `aborted` with a `NOT RUN` `tool_result` on reject, abort, and `Ctrl+C`.
  - `RUN_BLOCK_APPROVE_CMD` still gates headless runs (`reject` yields `NOT RUN`).
- Acceptance criteria:
  - Tests cover headless success, failure, and syntax error, hash mismatch, `stdin` conflict, interactive `--json-out` for run, edit, reject, and abort, `Bundle-Pre-Run` / `Bundle-Post-Run` failures, and equality of `tool_result` with the clipboard payload.
  - Default interactive cards are unchanged.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

---

### 🎯 [NEXT] F151: Remove the built-in LLM API client and decouple the UI and CLI from src/agent.py

> - **Depends on:** `F149`, `F150`

- Bump: `MAJOR`
- Affected files/symbols: `src/agent.py`, `tests/test_agent.py`, `src/ui_ribbon.py`, `src/ui_sections.py`, `src/ui_prompt.py`, `src/cli.py`, `src/bundle.py`, `src/header.py`, `build.py` (`MODULE_ORDER`), `src/session_meta.py`.
- Delete the HTTP/SSE transport, `chat.json` handling and compaction, token/cache `Stats:` lines, model `Send to model` / autopilot dialogue choices, and `run --continue` / `--step` paths; keep `split_bundle_by_scope()`, `classify_bundle_parts_for_api()`, `extract_reply_block()`, and the frozen `i(nfo)` inspector without `chat.json` views.
- Acceptance criteria:
  - No module references `src/agent.py` symbols; `build.py` `MODULE_ORDER` is updated and the build check passes.
  - Clipboard, `run -r`, `--json` contract, and inspector tests still pass; removed-feature tests are deleted.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

---

### 🎯 [NEXT] F152: Remove model profile settings, deprecate -P/--profile, and finalize secret scrubbing

> - **Depends on:** `F151`

- Bump: `PATCH`
- Affected files/symbols: `src/config.py` (`RUN_BLOCK_MODEL*`, `RUN_BLOCK_CACHE`, `RUN_BLOCK_COMPACT_TOKENS`, profile and role settings), `src/session_meta.py` (`persist_session_profile()`), `src/cli.py`, `src/sandbox.py` (`scrub_child_env()`), `src/header.py`.
- Remove model profile, role-routing, cache, and compaction settings and the `"profile"` meta key; make `-P` / `--profile` exit `2` with a deprecation message naming the removal and the external alternative; ignore legacy `profiles`, `default_profile`, and `roles` keys in `config.json` with a warning in `--config`.
- Keep `scrub_child_env()` stripping `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `DEEPSEEK_API_KEY`, `RUN_BLOCK_API_KEY`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, and `AWS_SESSION_TOKEN` in `off`, `nonet`, and `strict` modes.
- Acceptance criteria:
  - Tests cover the `-P` error, the legacy config warning, and scrubbing of every listed variable in all sandbox modes.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

---

### 🎯 [NEXT] F153: Update README, AGENTS.md, and embedded rules for the JSON runner contract

> - **Depends on:** `F152`

- Bump: `PATCH`
- Affected files/symbols: `README.md`, `AGENTS.md`, `agents/run.md`, `agents/run-api.md`, `src/header.py` (help tables), `docs/adr/0001-built-in-api-agent-mode.md`.
- Document the `--json` contract, `--propose` / `--reject` / `--json-out` / `--expect-sha256`, `ext/`, and migration notes in `README.md` (Commands, Options, Environment tables matching `--help`); remove API-agent sections from `README.md` and `AGENTS.md`; keep both embedded rules aligned on step numbering, `--fix`, and the `[<session>] DONE` marker.
- Acceptance criteria:
  - `--help` and `README.md` list the same commands, flags, and environment variables; no stale `-P`, `RUN_BLOCK_MODEL*`, `--continue`, or `--step` references remain.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

---

### ⚪ [NEW] D6: Design session execution policies and post-step revert guards

> - **Depends on:** `D4`, `F114`

- Evaluate declarative session-level execution constraints, granular per-step sandbox permissions, and network domain allowlisting on top of `Bundle-Workdir` and `Bundle-Mount` (`F114`) across `<session>/meta.json`, `context-bundle-protocol` preamble headers, inline prompts, and the `D9` `--json` runner contract (`src/bundle.py`, `src/config.py`, `src/runner.py`, `src/sandbox.py`, `src/safety.py`, `src/ui.py`, `src/cli.py`), keeping the built-in `run -i` inspector frozen per `D9`:
  - Role & path write policies: support role-based allowed write globs (e.g. `role=plan` restricted to `TODO*.md`, `role=design` restricted to `docs/adr/**`, `AGENTS.md`, and `TODO*.md`, `role=review` restricted to `TODO*.md`), hard blocks on destructive patterns (`rm -rf /`, `rm -rf ~`, outside-`Workdir` deletes, `.git/hooks` or `~/.ssh` tampering), and pre-step working-tree snapshots (`git stash create`) with explicit CLI/`--json` and inline `END STEP` revert (or automatic rollback on policy violation).
  - Granular per-step sandbox elevation: building on the tool-agnostic `Bundle-Workdir` and `Bundle-Mount` file/directory mounts from `F114` (keeping `run-block` completely decoupled from external task file formats), default to `nonet` / `strict` OS-level isolation (`bwrap` / `sandbox-exec` in `src/sandbox.py`, hiding `~` and `~/.ssh` so even obfuscated Python/Node commands triggered by a prompt injection cannot exfiltrate secrets or access the network at the syscall level), surface required network access (`git push`/`pull`, `curl`) or extra directory mounts in `src/safety.py` and proposed-step `--json` findings, and let the operator or external driver grant one-step network or extra-folder access interactively in inline `START STEP` or via explicit per-step CLI flags on `run --headless` (`D9`) without disabling isolation for the rest of the session.
  - Network domain allowlist proxy (`allowed_domains`): design a lightweight stdlib-only localhost HTTP `CONNECT` / SOCKS proxy inside the parent `run` process bridged into the `nonet` / `strict` sandbox so steps can be restricted to explicit trusted domains (e.g. `github.com`, `api.github.com`, `pypi.org`) while blocking all direct outbound sockets, arbitrary domains, and DNS exfiltration.
- Cover enforcement, per-step permission grants, domain proxy filtering, `--json` reporting, and rollback semantics in `tests/test_runner.py`, `tests/test_sandbox.py`, `tests/test_safety.py`, `tests/test_cli.py`, and `tests/test_ui.py`.

---

### ⚪ [NEW] D7: Design pre-flight sandbox dry-run preview via temporary git worktree

> - **Depends on:** `D6`

- Explore an optional pre-flight simulation mode (`src/config.py`, `src/runner.py`) that executes a candidate block inside a temporary lightweight `git worktree` (or isolated copy) before touching the main working tree.
- Define how actual mutated files and diff summaries are presented in inline `START STEP` (`src/ui.py`, `src/safety.py`) and returned in pre-flight / proposed-step `--json` output (`D9`), how cleanup and non-Git fallbacks behave, and how to test safely in `tests/test_runner.py` and `tests/test_safety.py`.

---

### ⚪ [NEW] D5: Design tamper-evident hash chain and parent-step verification for session history

> - **Depends on:** `D4`

- Evaluate storing a SHA-256 digest per executed step (covering script text, exit code, output, and post-step state fingerprint from `D4`) linked via `prev_hash` in `<session>/<step>/meta.json` (`src/runner.py`) and exposed in `--list --json` and `--show --json` (`D9`).
- Clarify protocol details for optional parent-hash anchoring in `Next-Block` headers (`agents/run.md`, preserving compatibility with external API drivers after `D9` removes `agents/run-api.md`), a `run --verify [--json] <session>` integrity check in `src/cli.py`, and test coverage in `tests/test_runner.py` and `tests/test_cli.py`.

---

### ⚪ [NEW] D8: Design explicit parent-step DAG lineage for session branches and retries

> - **Depends on:** `D5`, `F116`, `F126`

- Explore recording explicit `parent_step` / `parent_hash` metadata for every step, `--fix` patch (`s1/1_1`), and `--retry` run in `<session>/<step>/meta.json` (`src/runner.py`) so on-disk session history forms an unambiguous DAG rather than relying solely on lexical step names, while keeping the built-in `run -i` ribbon frozen at its lightweight inspection scope and LLM conversation history decoupled per `D9`:
  - Support two distinct runner-level branching points in `<session>/<step>/meta.json` and candidate step materialization (`D9`): pre-execution branching (`parent_step = k - 1`: replacing, editing, or patching an unexecuted/proposed step against the post-`k-1` workspace state) and post-execution branching (`parent_step = k`: allocating a new branch step from a completed step `k` or after reverting to step `k`'s workspace snapshot).
  - Define how branch lineage (`parent_step`, `parent_hash`, active head vs sibling branches) is exposed in `run --list --json` and `run --show --json` (`D9`) for external drivers and TUI frontends (and rendered read-only in `--list` / `--show`), and how it is verified in `tests/test_runner.py` and `tests/test_cli.py`.

---

### ⚪ [NEW] F154: Drop the deprecated -P/--profile error handling and legacy profile config warning

> - **Depends on:** `F153`

- Bump: `MAJOR`
- Affected files/symbols: `src/cli.py`, `src/config.py`, `src/header.py`, `README.md`, tests.
- Remove the one-release deprecation shims added by the profile cleanup task so `-P` / `--profile` become unknown options and legacy profile keys no longer produce warnings. Schedule for the release after the extraction major.
- Acceptance criteria:
  - Unknown-option behavior for `-P` / `--profile` is covered; build check and unit tests pass.

---

### ⏸️ [HOLD] D4: Design workspace state fingerprinting and drift detection across steps

> - **Depends on:** `F92`, `F93`, `D9`
> - **Note:** Defer workspace fingerprinting, sandbox policies, and step-DAG lineage until after --json runner extraction (D9)

- Explore computing a lightweight workspace state fingerprint (`state_before` / `state_after`, e.g. Git `HEAD` + status/diff digest or non-Git directory metadata hash) around step execution in `src/runner.py` and persisting it in `<session>/<step>/meta.json`.
- Define how state drift between consecutive steps (manual edits or external processes modifying files after the previous step's `state_after`) is detected, surfaced in inline cards (`src/ui.py`: `START STEP` / `END STEP`) and in the `D9` `--json` runner responses (`--plan` / proposed step metadata, `--headless --json`, `--show --json`), and classified as mutating vs read-only in `src/safety.py` with test coverage in `tests/test_runner.py` and `tests/test_safety.py`.

---

### ⏸️ [HOLD] F143: Compress _scan_shell() and summarize_script_actions() heuristics

> - **Depends on:** `F141`
> - **Note:** Defer deep shell_lex.py / summarize_script_actions() compression until after F141 (outside D9 critical path)

- Bump: `PATCH`
- Affected files/symbols: `src/shell_lex.py` (`_scan_shell()`, `_iter_logical_lines()`, `instrument_script_for_progress()`, variable/array/`for`/`cd` helpers), `src/safety.py` (`summarize_script_actions()`, `_split_leading_env_prefix_details()`, `_split_leading_env_prefix()`), `tests/test_shell_lex.py`, `tests/test_safety.py`.
- Audit and shrink the largest remaining heuristic functions after `F141` (`src/shell_lex.py` ~1,670L led by `_scan_shell()` at ~660L; `src/safety.py` ~1,387L led by `summarize_script_actions()` at ~605L) while keeping `run` strictly zero-dependency (no third-party Bash parser libraries) and preserving the `AGENTS.md` anti-complexity constraint (advisory triage only; OS isolation stays in `src/sandbox.py`):
  - Simplify redundant state flags, unused branches, and helper layers inside `_scan_shell()` and surrounding token/variable helpers in `src/shell_lex.py` without re-introducing global mutable caches or speculative Bash grammar emulation.
  - Deduplicate repetitive branches inside `summarize_script_actions()` and `_split_leading_env_prefix_details()` in `src/safety.py`, and remove or consolidate `_split_leading_env_prefix()` (currently only called by `tests/test_safety.py:827`) if redundant.
  - Preserve `B39` / `B45` summary contracts, `F141` fail-closed risk triage, `< 50 ms` deep-nesting scaling, and Bash 3.2+ compatibility.
- Acceptance criteria:
  - Meaningful net line reduction across `src/shell_lex.py` + `src/safety.py` (set a concrete target when promoting from `HOLD` after profiling hotspots) with zero new external dependencies.
  - Zero regressions to `summarize_script_actions()`, `_split_leading_env_prefix_details()`, `scan_script_risks()`, or `instrument_script_for_progress()`, with `_split_leading_env_prefix()` either removed or justified.
  - `bash -n install.sh`, `python3 build.py && python3 build.py --check`, and `python3 -m unittest discover -s tests` pass on Bash 3.2+.
