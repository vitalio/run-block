### 🔎 [REVIEW] B48: Reject unknown options in run --retry and run --fix

> - **Note:** Reject dash-prefixed tokens in --retry and --fix

- Affected files/symbols: `src/cli.py` (`_dispatch_cli()`).
- Problem: Unlike `--info`, `--done`, `--list`, `--bundle-plan`, and `--show`, `--retry` and `--fix` do not reject unknown dash-prefixed tokens before parsing session or block references.
- Evidence: Observed during `B47` review: `run --retry -x` and `run --retry --bogus` exit `1` with `run: no saved blocks found in ...`, and `run --fix -x` / `run --fix --bogus` exit `1` with `run: invalid block reference '-x'; expected <session>/<step> ...`, instead of printing their usage errors.
- Impact: Option typos produce misleading filesystem or reference errors rather than clear usage diagnostics.

- Acceptance criteria:
  - `run --retry` rejects unknown dash-prefixed tokens (such as `-x`, `--bogus`, `--`, `-`) with a non-zero exit code and the `--retry` usage error before looking up sessions or saved blocks.
  - `run --fix` rejects unknown dash-prefixed tokens (such as `-x`, `--bogus`, `--`, `-`) with a non-zero exit code and the `--fix` usage error before calling `sys.stdin.read()` or parsing block references.
  - Regression tests in `tests/test_cli.py` cover invalid dash-prefixed options for both `--retry` and `--fix` (without waiting on `stdin` for invalid `--fix` flags).

---

### 🎯 [NEXT] F145: Require brief run-block intent in model reasoning (embedded rules)

- Affected files/symbols: `agents/run.md`, `agents/run-api.md`, generated `run` (via `build.py`), `tests/` rule-content checks.
- Add a rule to both embedded rules: before the `{{cmd:run}}` block or tool call, the model states in 1-3 short sentences what the block will do and why (for `--fix` / `fix_target`, what is being corrected). This text is what `run` shows as reasoning in `START STEP` and saves to `<step>/plan.md`.
- Keep both rules scoped to the in-session execution protocol (no host operator flags), `<= 80` columns, and updated together.

- Bump: PATCH
- Acceptance criteria:
  - Both `agents/run.md` and `agents/run-api.md` contain the intent-in-reasoning rule with equivalent meaning (block form vs tool form).
  - `python3 build.py && python3 build.py --check` pass and the embedded rules in `run` match.
  - A unit test asserts both rules contain the intent requirement.
  - `python3 -m unittest discover -s tests` passes.

---

### 🎯 [NEXT] B49: Reject inapplicable execution flags on read-only inspection commands

- Affected files/symbols: `src/cli.py` (`main()`, `_dispatch_cli()`).
- Problem: `main()` pre-strips `-y`, `--yes`, `--headless`, and `--sandbox [MODE]` before dispatching subcommands, so read-only commands (`--show`, `--list`, `--info`) silently ignore them instead of rejecting them (unlike `--clean`, which rejects `--sandbox`).
- Evidence: Observed during `B47` review: `run --show s1 -y`, `run --show s1 --headless`, `run --show s1 --sandbox off`, `run --show s1 --sandbox=nonet`, `run --show --sandbox off s1`, and `run --list -y` exit `0` while silently ignoring those flags; `run --show -y` drops `-y` and fails with `no saved blocks found` instead of a usage error.
- Impact: Misplaced execution flags or typos on inspection commands either succeed silently or fail with misleading errors.

- Acceptance criteria:
  - Read-only inspection commands (`--show`, `--list`/`-l`, and `--info`/`-i`) reject `-y`, `--yes`, `--headless`, bare `--sandbox`, `--sandbox MODE`, and `--sandbox=MODE` with a non-zero exit code and a clear usage/error message, whether passed before or after the subcommand or target.
  - `main()` preserves whether `--headless` was passed when dispatching to `_dispatch_cli()` instead of folding it invisibly into `auto_yes`.
  - Existing valid inspection invocations (including under `IN_RUN_BLOCK=1`) and execution commands that accept `-y`/`--headless`/`--sandbox` remain unchanged.
  - Regression tests in `tests/test_cli.py` cover rejected execution flags on `--show`, `--list`/`-l`, and `--info`/`-i` (before and after the target, including bare `--sandbox`, `--sandbox off`, `--sandbox=nonet`, `-y`, `--yes`, and `--headless`).

---

### 🎯 [NEXT] D9: Design machine-readable --json runner contract and extract built-in LLM API client

> - **Depends on:** `F79`, `F83`, `B27 -> B31 -> B32 -> B37 -> B35 -> B33 -> B34 -> B36 -> F106`, `F137 -> B44 -> B45 -> F139 -> F136 -> F141`, `F139 -> F140`, `F142`

- Author an ADR under `docs/adr/` (superseding the in-process LLM transport and model-invoked `--done` sections of `docs/adr/0001-built-in-api-agent-mode.md`) scoping `run` strictly as a zero-dependency single-file session ledger, static risk scanner (`src/safety.py`, `src/shell_lex.py`), OS sandbox executor (`bwrap` / `sandbox-exec` in `src/sandbox.py`), clipboard handler, and lightweight `i(nfo)` bundle/step inspector, while delegating LLM API loops and rich fullscreen TUI frontends to external tools (including the `external frontend` + `tmux` `select-window` + Unix-socket host broker tracked in `~/external/TODO.md`) over a machine-readable CLI and filesystem contract.
- Define the `--json` / NDJSON CLI contract across `src/cli.py`, `src/runner.py`, `src/bundle.py`, `src/session_meta.py`, `src/fix.py`, `src/sandbox.py`, `src/safety.py`, and `src/inspect_cmd.py`:
  - `run --start --json [-p TEXT] [--session NAME] [--sandbox MODE] [--force]`: ingest `Bundle-Protocol: 1` `stdin` into `<session>/0` (running `Bundle-Post-Run` and persisting `bundle_plan` `[system]`/`[user]` `"scope"` part offsets from `F106`) and emit JSON (`session`, `session_dir`, `workdir`, `sandbox`, `next_step`, `headers`, `bundle_plan`).
  - Pre-flight analysis vs candidate step materialization: keep stateless `run --plan < script.sh` intact for stdin-only JSON risk/syntax analysis, and define session-bound candidate step materialization (`"outcome": "proposed"` under `<session>/<step>/` with `block.sh` or `fix.py`, `plan.md` reasoning, syntax/`validate_fix_ast()` validation, and `src/safety.py` findings) for two-phase `propose -> approve/reject -> execute` control without parsing TUI frames.
  - Headless and interactive broker step execution (`<session>/<step>`, `--fix`, `--retry`): support `run --headless -y [--json] <session>/<step>` for non-interactive drivers (running `Bundle-Pre-Run`, `scrub_child_env()`, and `Bundle-Post-Run`, persisting `<step>/out` and `<step>/out.ansi`, and emitting structured JSON with `step`, `outcome`, `exit_code`, `duration_ms`, and formatted `[<session>/<step>]` LLM payload), AND define how an external host broker invokes an interactive `START STEP` / `END STEP` card (preserving `src/safety.py` warnings, `e(dit)`, `i(nfo)`, and terminal scrollback) while capturing a structured `tool_result` payload (`[<session>/<step>] START ... END` or explicit `NOT RUN` on reject/abort) without screen-scraping.
  - Archive-aware session inspection and completion (`F123`): define `run --list [--archive] [--filter TEXT] [session] --json`, `run --show [session[/step]] [--part N | --script | --out] --json` (reading or transparently restoring `<base_dir>/archive/<session>.tar.gz` archives), and `run --done [session] [-m NOTE] --json` supporting full `completed_report` persistence (for external drivers/brokers handling `[<session>] DONE` model replies, since models never invoke `--done` inside scripts) plus deferred/opt-out `auto_archive` control (`--no-archive` or explicit archive action) so external drivers and TUI frontends can flush final `<session>/chat.json` telemetry or keep an active view open before `<session>/` is packed into `archive/<session>.tar.gz`.
- Define the extraction and cleanup sequence to decompose into follow-up `F*`/`B*` tasks in `TODO.md` once the ADR is approved:
  - Remove built-in HTTP/SSE LLM provider transport, model profile/role routing (`-P`/`--profile`, `RUN_BLOCK_MODEL*`, `RUN_BLOCK_CACHE`, `RUN_BLOCK_COMPACT_TOKENS`, `persist_session_profile()`), and `chat.json` compaction code (`src/agent.py`, `tests/test_agent.py`, and model profile/compaction settings in `src/config.py`), explicitly decide whether to retain `agents/run-api.md` / `EMBEDDED_RULE_API` (or a standalone tool-protocol template) and expose it via `split_bundle_by_scope()` / `run --show [<session>[/0]] --system` so external tool-calling clients such as `external frontend` do not duplicate the protocol text, decide whether `RUN_BLOCK_APPROVE_CMD` / `approve_cmd` remains a local `START STEP` pre-execution hook or moves out with external autopilot loops (`src/config.py`, `src/ui_prompt.py`), and decouple `src/ui_ribbon.py`, `src/ui_sections.py`, `src/ui_prompt.py`, `src/cli.py`, `src/bundle.py`, `src/header.py`, `AGENTS.md`, and `README.md` from `src/agent.py` while retaining pure `Bundle-Protocol: 1` `"scope"` `[system]`/`[user]` part classification in `src/bundle_plan.py` and `src/bundle_view.py` (`F106`), optional zero-dependency read-only `<session>/chat.json` inspection if kept for `i(nfo)`, and `scrub_child_env()` (`src/sandbox.py`) stripping provider and cloud secret environment variables (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `DEEPSEEK_API_KEY`, `RUN_BLOCK_API_KEY`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN`).
  - Freeze the built-in `run -i` / `i(nfo)` fullscreen inspector (`src/ui_ribbon.py`, `src/ui_info.py`, `src/ui_sections.py`) at its current lightweight zero-dependency bundle, step, and output inspection scope.
- Reuse `split_bundle_by_scope()` in `src/bundle_plan.py` and `run --show [<session>[/0]] --system|--user` from `F142` after removing `src/agent.py`; keep the `external frontend` extension, Unix-socket host broker, and `tmux` two-window `select-window` switching (`0:pi` <-> `1:run` with persistent inline card scrollback) in `~/external`, leaving `F143` separate.

---

### 🎯 [NEXT] F146: Add e(dit) to START SESSION and START STEP inline cards

> - **Depends on:** `F145`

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

### ⚪ [NEW] F144: Add --reasoning/--transport flags, --no-archive, and minimal --json output for external brokers

> - **Depends on:** `D9`

- Bump: `MINOR`
- Affected files/symbols: `src/cli.py` (`_dispatch_cli()`), `src/runner.py` (`cmd_normal()`), `src/fix.py` (`cmd_fix()`), `src/inspect_cmd.py` (`cmd_list()`, `cmd_show()`, `cmd_done()`).
- Add opt-in external-broker integration flags without changing default interactive behavior:
  - Pass `--reasoning TEXT` / `--reasoning-file PATH` and `--transport api_tool` into `cmd_normal()` and `cmd_fix()` so `START STEP` renders `reasoning` and persists `<step>/plan.md` without wrapping scripts in synthetic `run -r` heredocs.
  - Add `--no-archive` to `run --done` so a host broker can inspect or flush session artifacts before packing `<base_dir>/archive/<session>.tar.gz`.
  - Add minimal `--json` output on `--start`, `--show`, `--list`, and `--done` (session, step, outcome, exit_code, paths) while keeping human-readable output as the default.
- Acceptance criteria:
  - Default interactive `run` workflows and `START STEP` / `END STEP` cards remain unchanged.
  - Unit tests cover `--reasoning` on normal and `--fix` steps, `--no-archive` on `--done`, and `--json` schemas across `--start`, `--show`, `--list`, and `--done`.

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
