### 🔎 [REVIEW] B43: Clamp non-interactive NOT RUN and SYNTAX ERROR card headers to card width

> - **Depends on:** `B42`
> - **Note:** Clamped non-interactive NOT RUN and SYNTAX ERROR inline card headers via card_cols() max_width and added TestRunner path/height regression tests.

- Bump: `PATCH`
- Clamp non-interactive `NOT RUN` and `SYNTAX ERROR` inline card headers in `src/runner.py`:
  - Pass `title_kind="NOT RUN"` / `title_kind="SYNTAX ERROR"` and `max_width=max(24, card_cols() - 2)` to `build_box_body_lines(...)` in the non-interactive `NOT RUN` (`src/runner.py:240-242`) and `SYNTAX ERROR` (`src/runner.py:865-867`) branches, matching `format_clipboard_box()` (`src/ui.py:1505-1520`) and `render_start_session_card()` (`src/bundle.py:313-322`) so `format_session_header_lines()` clamps `Workdir:`, `Script:`, and `Output:` rows to at most 2 wrapped card rows ending with `…`.
  - Add regression tests in `TestRunner` (`tests/test_runner.py`) verifying that non-interactive `NOT RUN` and `SYNTAX ERROR` cards clamp >2-row `Workdir:` and `Output:` / `Script:` paths to 2 rows with `…` within `card_cols()` and stay within the 24-row inline card height budget.
- Acceptance criteria:
  - Non-interactive `NOT RUN` and `SYNTAX ERROR` cards clamp long header and detail paths to 2 wrapped rows with `…`, matching interactive `format_clipboard_box()` card rendering.
  - `bash -n install.sh`, `python3 build.py && python3 build.py --check`, and `python3 -m unittest discover -s tests` pass.

---

### 🎯 [NEXT] F135: Color-grade bold token counts in inline card Stats rows

> - **Depends on:** `F131`, `B40`, `B41`, `B42 -> B43`

- Bump: `MINOR`
- Update inline card `Stats:` token styling in `src/ui.py` (`_kv_line_colors()`, `_colorize_kv_line()`, `_colorize_kv_lines()`, `_build_end_step_lines()`) while keeping fullscreen `bright=True` header callers (`src/ui_info.py`, `src/ui_viewers.py`, `src/ui_sections.py`) unchanged:
  - **Key & non-token segments:** keep the `Stats:` header key dim (`_KEY_COLOR = "\x1b[2m"`) and render all non-token segments of the `Stats:` value (`<N> chars`, `<duration>`, `(<N> parts)`, `(edited)`, and ` · ` separators) in normal unbolded default foreground text across all inline cards (`START SESSION`, `START STEP`, `END STEP`, `SYNTAX ERROR`, `NOT RUN`).
  - **Remove large-output whole-row bolding:** remove `_bold_stats_header_lines()`, the now-unused `_BOLD_STYLE = "\x1b[1m"` constant, and the `len(out_bytes) > LARGE_OUTPUT_WARN_BYTES` call in `_build_end_step_lines()` (introduced in `F131`), keeping `LARGE_OUTPUT_WARN_BYTES = 100_000` solely for outbound large-output copy/send warnings and confirmations (`src/ui_dialogue.py`, `src/ui_prompt.py`, `src/ui_ribbon.py`).
  - **Always-bold color-graded token span:** when `_use_color()` is enabled (`bright=False`), render only the token span (`~<lo>–<hi> tokens` or `~<n> tokens`) always bold and color-graded by the parsed displayed upper token estimate (`parsed_hi` from `<hi>` or `<n>`, where `10.0k` parses to `10_000`, `10.1k` to `10_100`, `30.0k` to `30_000`, `1.0M` to `1_000_000`, so `_phase_stats_line()`, `stats_line()`, and preformatted `stats: str` callers of `build_box_body_lines()`, `format_clipboard_box()`, `format_info_box()`, `_colorize_kv_line()`, and `_colorize_kv_lines()` share a single render-time rule and displayed labels like `10.0k` or `30.0k` never mismatch their color):
    - `parsed_hi <= 10_000` (`<= 10.0k`; `_human_tok()` formats raw `10_000..10_049` as `10.0k`): bold green (`\x1b[1;32m`);
    - `10_000 < parsed_hi <= 30_000` (`10.1k .. 30.0k`; `_human_tok()` formats raw `10_050..30_049` in this band): bold yellow (`\x1b[1;33m`);
    - `parsed_hi > 30_000` (`>= 30.1k`; `_human_tok()` formats raw `>= 30_050` as `>= 30.1k`): bold red (`\x1b[1;31m`).
  - **Wrapped continuation lines:** handle both pre-wrapped `Stats:` continuation lines produced by `format_session_header_lines()` (`val` + `cont_vals` in `_colorize_kv_lines()`, including when `~... tokens` splits across lines) and post-colorization wrapping in `_wrap_box_line()` on narrow cards (`MAX_CARD_COLS = 70` or narrower terminals) so bold+color SGR applies strictly to the token span without bleeding into adjacent segments or dropping across line wraps, and emit zero ANSI codes when `_use_color()` is false (`NO_COLOR` or non-TTY).
- Acceptance criteria:
  - Inline card `Stats:` rows across `START SESSION`, `START STEP`, `END STEP`, `SYNTAX ERROR`, and `NOT RUN` keep `Stats:` dim gray, render non-token segments as normal unbolded default text (even when `END STEP` output exceeds `100_000` bytes), and render the `~... tokens` span always bold in green (`parsed_hi <= 10_000` / `<= 10.0k`), yellow (`10_000 < parsed_hi <= 30_000` / `10.1k..30.0k`), or red (`parsed_hi > 30_000` / `>= 30.1k`), including when wrapped across continuation lines.
  - Fullscreen `bright=True` `_colorize_kv_line()` rendering and `NO_COLOR` / non-TTY plain-text output remain unaffected, `_bold_stats_header_lines()` and `_BOLD_STYLE` are removed from `src/ui.py`, and `LARGE_OUTPUT_WARN_BYTES = 100_000` remains intact for outbound copy/send guards.
  - Existing colored `Stats:` assertions in `tests/test_ui.py` (`END STEP`, `SYNTAX ERROR`, `NOT RUN` KV color tests and the `F131` large-output `Stats:` test) are updated, and unit tests in `tests/test_ui.py` cover all three color thresholds (range and single-value token spans), all inline card kinds, `> 100_000`-byte `END STEP` output, wrapped `Stats:` continuation lines splitting the token span, `bright=True` invariance, and `NO_COLOR=1`, passing `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests`.

---

### 🎯 [NEXT] F137: Extract secret scanning, OS sandbox builder, and --fix AST validator from safety.py

> - **Depends on:** `B38`, `F135`

- Bump: `PATCH`
- Extract secret/credential scanning, child environment scrubbing, and OS sandbox command construction from `src/safety.py` into `src/sandbox.py` (placed immediately after `session_meta.py` and before `safety.py` in `MODULE_ORDER` in `build.py`):
  - Move `CREDENTIAL_PATH_PATTERN`, `CREDENTIAL_PATH_RE`, `SECRET_ENV_RE`, `CONTENT_SECRET_RULES`, `_SECRET_ASSIGN_RE`, `_SECRET_PLACEHOLDER_RE`, `scan_content_secrets()`, `scrub_child_env()`, `detect_sandbox_backend()`, `_sandbox_protected_subpaths()`, and `build_sandbox_exec()` into `src/sandbox.py`, keeping `CREDENTIAL_PATH_PATTERN` as the single source of truth shared with `RISK_RULES` (`"secrets-exposure"`) in `src/safety.py`.
- Relocate `--fix` Python AST validation and safe execution builtins from `src/safety.py` into `src/fix.py`:
  - Move `SAFE_FIX_BUILTINS`, `FORBIDDEN_FIX_CALLS`, and `validate_fix_ast()` into `src/fix.py` alongside `cmd_fix()`, preserving all top-level attributes on the assembled `./run` script.
- Split unit tests along the extracted module boundaries:
  - Add `tests/test_sandbox.py` covering `scan_content_secrets()`, `scrub_child_env()`, `detect_sandbox_backend()`, and `build_sandbox_exec()` (`bwrap` and `sandbox-exec` mount/mask ordering, moving `TestSandboxMounts` and sandbox/env-scrubbing assertions out of `tests/test_safety.py`).
  - Add direct unit tests for `validate_fix_ast()` and `SAFE_FIX_BUILTINS` in `tests/test_fix.py` (forbidding imports, `global`/`nonlocal`/class/`async def` statements, `_`/dunder attributes, dunder names, and `FORBIDDEN_FIX_CALLS`).
- Acceptance criteria:
  - `src/sandbox.py` owns secret scanning, `scrub_child_env()`, and OS sandbox construction (`MODULE_ORDER`: `session_meta.py -> sandbox.py -> safety.py`), and `src/fix.py` owns `SAFE_FIX_BUILTINS`, `FORBIDDEN_FIX_CALLS`, and `validate_fix_ast()`, with zero duplicate definitions across `src/`.
  - All top-level symbols on assembled `./run` and all CLI, sandbox, `--fix`, and secret-scanning behaviors remain backward-compatible.
  - `bash -n install.sh`, `python3 build.py && python3 build.py --check`, and `python3 -m unittest discover -s tests` pass.

---

### 🎯 [NEXT] F136: Extract shell lexer and unify compound/quote state machines in safety.py

> - **Depends on:** `B38`, `F135 -> F137`

- Bump: `PATCH`
- Extract Bash lexing, logical-line folding, pure variable/array assignment parsing, and progress marker instrumentation from `src/safety.py` into `src/shell_lex.py` (placed between `sandbox.py` and `safety.py` in `MODULE_ORDER` in `build.py`), unifying the parallel shell state machines:
  - **Unified Bash quote & compound scanner (`src/shell_lex.py`):** replace the separate tokenizers `_scan_quote_stack()`, `_skip_shell_atom()`, and `_scan_bash_compound_tokens()` with a single stack-based scanner sharing one grammar across top-level scripts, unquoted `$(...)`, double-quoted `"$(...)"`, `${...}`, and `$((...))`:
    - Quote and atomic expansion frames: `'...'`, `$'...'`, `"..."`, backticks, `${...}` (nested braces and inner quotes/substitutions), and `$((...))` (nested parentheses plus inner `$(...)`, `${...}`, double quotes, and backticks).
    - Command and compound frames: command substitutions `$(`, subshells and `<(` / `>(` process substitutions `(`, brace groups `{}`, arithmetic commands `(( ... ))` (`((:<depth>`), scalar and array-literal assignments (`name=rhs`, `name+=rhs`, `arr:<mode>:<depth>`), shell function declarations (`_FUNC_DECL_PAT` with `func:` frame tagging), declaration builtins (`local`, `declare`, `typeset`, `export`, `readonly`), and control-flow compounds (`if`/`then`/`elif`/`else`/`fi`, `for`/`while`/`until`/`select`/`do`/`done`, `case` header -> pattern -> body `;;`/`;&`/`;;&` -> `esac`), tracking command, declaration, argument, and assignment positions across single-line and multiline contexts.
    - Barrier-scoped frame recovery: prevent stray or unclosed inner compound closers (`fi`, `done`, `esac`, `}`) from popping frames across an enclosing quote, `${...}`, `$((...))`, `$(`, or `(` boundary, while allowing `)` to close unclosed inner compound frames up to its matching `(` or `$(`.
    - Keep `_advance_quote_state(line, state)` (quote-rooted when the stack is empty; full unified compound/quote tracking inside open quotes such as `"$(...)"`), `_bash_compound_delta(line, stack=None)` (compound-tracking mode where inline `$(...)` closed within the same scan contributes `0` net opens/closes while unclosed multiline `$(` persists on `stack`), and `_skip_shell_atom(s, i)` as thin wrappers over the unified scanner.
  - **Shell lexical helpers, pure assignment parsing, and progress instrumentation (`src/shell_lex.py`):** move shell grammar regexes and constants (`PY_HEREDOC_START_RE`, `PY_DASH_C_START_RE`, `SHELL_HEREDOC_START_RE`, `HEREDOC_REDIRECT_TARGET_RE`, `FOR_LOOP_RE`, `_DECL_BUILTIN_RE`, `_DECL_FLAG_RE`, `_IDENT_RE`, `_ASSIGN_HEAD_RE`, `_BASH_RESERVED_WORDS`, `_FUNC_NAME_PAT`, `_FUNC_DECL_PAT`, `_FUNC_HEADER_PAT`, `_FUNC_HEADER_RE`, `_FUNC_INLINE_BODY_RE`, `_COMPOUND_CLOSER_START_RE`, `CONTROL_FLOW_SKIP_RE`), line/comment/quote helpers (`_has_trailing_continuation()`, `_detect_heredoc_eof()`, `_iter_logical_lines()`, `_strip_unquoted_comment()`, `_split_unquoted_semicolons()`, `_strip_single_quoted_literals()`, `_has_unquoted_redirect()`), pure variable/array assignment parsing (`_consume_pure_assign_rhs()` reusing unified atom skipping while rejecting backticks and `$(...)`, `_parse_var_assignment()`, `_apply_var_assignments()`, `_parse_for_items()`, `_expand_sh_vars()`), and `instrument_script_for_progress()` into `src/shell_lex.py`.
  - **Focused static action & risk analyzer (`src/safety.py`):** retain `RISK_RULES`, `get_active_risk_rules()`, `_SHELL_EXEC_CMD_RE`, Python AST path/risk analysis (`_extract_py_path_expr()`, `_extract_py_iter_paths()`, `_analyze_python_ast()`, `_add_unique()`), `summarize_script_actions()`, `scan_script_risks()`, `check_script_syntax()`, `analyze_script()`, `run_approve_cmd()`, and `cmd_plan()` in `src/safety.py`, deduplicating the multiline array `sh_vars` tracking shared by `summarize_script_actions()` and `scan_script_risks()`.
  - **Tests & `AGENTS.md` invariant (`tests/test_shell_lex.py`, `tests/test_safety.py`, `AGENTS.md`):**
    - Add `tests/test_shell_lex.py` covering the unified scanner across top-level, unquoted `$(...)`, double-quoted `"$(...)"`, `${...}`, and `$(( $(cmd) ))` contexts (including brace groups, `if`/`for`/`while`/`case` arms, C-style `for (( ... ))`, array literals `arr=(case in)`, multiline quoted assignment RHS inside `$(...)`, barrier-scoped closer recovery, `_advance_quote_state()`, `_iter_logical_lines()`, `_bash_compound_delta()`, and `instrument_script_for_progress()`), moving lexer and progress-instrumentation tests out of `tests/test_safety.py`.
    - Record the unified Bash quote/compound state machine invariant (`src/shell_lex.py` vs `src/safety.py` and `src/sandbox.py`) in `AGENTS.md` under `Cross-File Invariants`.
- Acceptance criteria:
  - `_scan_quote_stack()`, `_skip_shell_atom()`, and `_scan_bash_compound_tokens()` are unified into a single Bash quote/compound state machine in `src/shell_lex.py` with zero duplicated quote or compound tokenizers across `src/shell_lex.py` and `src/safety.py`.
  - Both `src/shell_lex.py` and `src/safety.py` (as well as `tests/test_shell_lex.py` and `tests/test_safety.py`) stay cohesive and within ~1,000 lines each, preserving `_advance_quote_state()`, `_iter_logical_lines()`, `_bash_compound_delta()`, `instrument_script_for_progress()`, `summarize_script_actions()`, `scan_script_risks()`, `analyze_script()`, and `cmd_plan()` contracts on assembled `./run`.
  - Unit tests verify `$(( $(cmd) ))`, `{ ...; }` / `if` / `loop` / `case` / `arr=(...)` parity across top-level, `$(...)`, and `"$(...)"`, barrier-scoped closer recovery, and shared multiline array `sh_vars` resolution in both `summarize_script_actions()` and `scan_script_risks()`.
  - `AGENTS.md` documents the unified shell lexer invariant, and `bash -n install.sh`, `python3 build.py && python3 build.py --check`, and `python3 -m unittest discover -s tests` pass.

---

### 🎯 [NEXT] D9: Design machine-readable --json runner contract and extract built-in LLM API client

> - **Depends on:** `F79`, `F83`, `B27 -> B31 -> B32 -> B37 -> B35 -> B33 -> B34 -> B36 -> F106`, `F137 -> F136`

- Author an ADR under `docs/adr/` (superseding the in-process LLM transport and model-invoked `--done` sections of `docs/adr/0001-built-in-api-agent-mode.md`) scoping `run` strictly as a zero-dependency single-file session ledger, static risk scanner (`src/safety.py`, `src/shell_lex.py`), OS sandbox executor (`bwrap` / `sandbox-exec` in `src/sandbox.py`), clipboard handler, and lightweight `i(nfo)` bundle/step inspector, while delegating LLM API loops and rich fullscreen TUI frontends to external tools over a machine-readable CLI and filesystem contract.
- Define the `--json` / NDJSON CLI contract across `src/cli.py`, `src/runner.py`, `src/bundle.py`, `src/session_meta.py`, `src/fix.py`, `src/sandbox.py`, `src/safety.py`, and `src/inspect_cmd.py`:
  - `run --start --json [-p TEXT] [--session NAME] [--sandbox MODE] [--force]`: ingest `Bundle-Protocol: 1` `stdin` into `<session>/0` (running `Bundle-Post-Run` and persisting `bundle_plan` `[system]`/`[user]` `"scope"` part offsets from `F106`) and emit JSON (`session`, `session_dir`, `workdir`, `sandbox`, `next_step`, `headers`, `bundle_plan`).
  - Pre-flight analysis vs candidate step materialization: keep stateless `run --plan < script.sh` intact for stdin-only JSON risk/syntax analysis, and define session-bound candidate step materialization (`"outcome": "proposed"` under `<session>/<step>/` with `block.sh` or `fix.py`, `plan.md` reasoning, syntax/`validate_fix_ast()` validation, and `src/safety.py` findings) for two-phase `propose -> approve/reject -> execute` control without parsing TUI frames.
  - `run --headless -y [--json] <session>/<step>` (plus `--fix` and `--retry`): execute inside the isolated subshell/sandbox (`Bundle-Pre-Run`, `scrub_child_env()`, `Bundle-Post-Run`), persist `<step>/out` and `<step>/out.ansi`, and emit structured step completion JSON (`step`, `outcome`, `exit_code`, `duration_ms`, and formatted `[<session>/<step>]` LLM payload).
  - Archive-aware session inspection and completion (`F123`): define `run --list [--archive] [--filter TEXT] [session] --json`, `run --show [session[/step]] [--part N | --script | --out] --json` (reading or transparently restoring `<base_dir>/archive/<session>.tar.gz` archives), and `run --done [session] [-m NOTE] --json` supporting full `completed_report` persistence (for external drivers handling `[<session>] DONE` model replies, since models never invoke `--done` inside scripts) plus deferred/opt-out `auto_archive` control (`--no-archive` or explicit archive action) so external drivers and TUI frontends can flush final `<session>/chat.json` telemetry or keep an active view open before `<session>/` is packed into `archive/<session>.tar.gz`.
- Define the extraction and cleanup sequence to decompose into follow-up `F*`/`B*` tasks in `TODO.md` once the ADR is approved:
  - Remove built-in HTTP/SSE LLM provider transport, model profile/role routing (`-P`/`--profile`, `RUN_BLOCK_MODEL*`, `RUN_BLOCK_CACHE`, `RUN_BLOCK_COMPACT_TOKENS`, `persist_session_profile()`), and `chat.json` compaction code (`src/agent.py`, `tests/test_agent.py`, `agents/run-api.md`, `EMBEDDED_RULE_API` in `src/header.py` and `build.py`, and model profile/compaction settings in `src/config.py`), decide whether `RUN_BLOCK_APPROVE_CMD` / `approve_cmd` remains a local `START STEP` pre-execution hook or moves out with external autopilot loops (`src/config.py`, `src/ui_prompt.py`), and decouple `src/ui_ribbon.py`, `src/ui_sections.py`, `src/ui_prompt.py`, `src/cli.py`, `src/bundle.py`, `src/header.py`, `AGENTS.md`, and `README.md` from `src/agent.py` while retaining pure `Bundle-Protocol: 1` `"scope"` `[system]`/`[user]` part classification in `src/bundle_plan.py` and `src/bundle_view.py` (`F106`), optional zero-dependency read-only `<session>/chat.json` inspection if kept for `i(nfo)`, and `scrub_child_env()` (`src/sandbox.py`) stripping provider and cloud secret environment variables (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `DEEPSEEK_API_KEY`, `RUN_BLOCK_API_KEY`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN`).
  - Freeze the built-in `run -i` / `i(nfo)` fullscreen inspector (`src/ui_ribbon.py`, `src/ui_info.py`, `src/ui_sections.py`) at its current lightweight zero-dependency bundle, step, and output inspection scope.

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
