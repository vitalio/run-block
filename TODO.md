### 🎯 [NEXT] B45: Show executed command first in Script summaries for inline env assignments and env wrappers

> - **Depends on:** `F137 -> B44`
> - **Note:** changes requested: fix unquoted parameter expansion splitting, numeric FD redirection handling, and *_CWD / env -u edge cases in _split_leading_env_prefix

- Bump: `PATCH`
- Affected files/symbols: `src/safety.py` (`_split_leading_env_prefix()`, `summarize_script_actions()`), `tests/test_safety.py`, `tests/test_ui.py`.
- Show the actual executed command up front when summarizing shell statements with leading inline environment overrides or `env` wrappers:
  1. **Quote-aware leading env prefix & `env` wrapper parser (`src/safety.py`)**:
     - Add `_split_leading_env_prefix(stmt)` (reusing `_ASSIGN_HEAD_RE` and `_consume_pure_assign_rhs()` / shell atom scanning) to split a shell command statement into `(env_items, core_cmd)` whenever one or more leading `NAME=VALUE` / `NAME+=VALUE` inline assignments and/or an `env` command wrapper (`env`, `-i`, `--ignore-environment`, `-u NAME`, `--unset=NAME`, `NAME=VALUE`, `--`) precede a non-empty executed command `core_cmd`.
     - Keep standalone variable/array assignments with no trailing command (such as `tmp_dir="$(mktemp -d)"`) and `*_CWD=...` working-directory grouping in `_infer_op_dir()` intact.
  2. **Command-first tag classification & compact `(env: ...)` suffix (`src/safety.py`)**:
     - Classify operation tags (`git`, `write`, `read`, `python` heredoc / `python -c`, `exec`) in `summarize_script_actions()` against `core_cmd` so env-prefixed statements such as `GIT_PAGER=cat git diff`, `LC_ALL=C grep ...`, `PYTHONPATH=src python3 -c ...`, `env -u ZON_DIR node --test`, and multiline `XDG_DATA_HOME=... XDG_CACHE_HOME=... XDG_STATE_HOME=... context ...` receive accurate tags.
     - Format human-facing operation descriptions (`operations`, `operation_groups`, `operation_steps`) with `core_cmd` first followed by a compact `(env: ...)` suffix listing variable names and `env` flags without long RHS values (e.g. `context ticket_agent.ticket=100101 >/dev/null (env: XDG_DATA_HOME, XDG_CACHE_HOME, XDG_STATE_HOME)` and `node --test (env: -u ZON_DIR)`).
     - Keep `scan_script_risks()` scanning the full unstripped script and logical lines so risk rules on environment assignments (`LD_PRELOAD`, secrets, external paths) remain active.
- Acceptance criteria:
  - Single-line and `\`-continued statements with leading inline `NAME=VALUE` assignments or `env` wrappers place `core_cmd` first with a compact `(env: ...)` suffix in `summarize_script_actions()` and classify `[git]`, `[read]`, `[write]`, `[python]`, and `[exec]` from `core_cmd`.
  - Standalone assignments (`tmp_dir="$(mktemp -d)"`), `*_CWD=...` directory grouping, and `scan_script_risks()` full-line risk detection remain unchanged.
  - Covered by unit tests in `tests/test_safety.py` and `tests/test_ui.py` (verifying 70-column `START STEP` previews keep consecutive long `XDG_*=...` commands distinct and readable), and `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

- Review (`1eefc8f` — changes requested):
  - **Delivered & verified:** Quote-aware `_split_leading_env_prefix()` / `_split_leading_env_prefix_details()` and `_format_env_op_desc()` in `src/safety.py`, core-command tag classification (`git`, `read`, `write`, `python` heredoc / `python -c`, `exec`) with compact `(env: ...)` suffixes in `summarize_script_actions()`, `*_CWD` directory grouping in `_infer_op_dir()`, full-line risk scanning in `scan_script_risks()`, and unit tests in `tests/test_safety.py` and `tests/test_ui.py` (`python3 build.py --check` and 371 unit tests passing).
  - **To fix:**
    1. **Unquoted parameter expansions in `src/safety.py` (`_consume_shell_token()`, `_split_leading_env_prefix()`)**: `_consume_shell_token(s, allow_empty=True)` short-circuits through `_consume_pure_assign_rhs(s)`, which does not recognize
       `${...}`
       atoms and stops at inner whitespace. As a result, valid unquoted parameter expansions with spaces such as
       `FOO=${BAR:-default value} git status -sb`
       split mid-atom into `(['FOO'], 'value} git status -sb')` (misclassifying `[git]` as `[exec] value} git status -sb (env: FOO)`), while unclosed
       `FOO=${BAR git status -sb`
       returns `(['FOO'], 'git status -sb')` instead of leaving the malformed statement unchanged `([], orig)`. Scan parameter-expansion atoms consistently so closed unquoted expansions preserve `core_cmd` and unclosed expansions return `([], orig)`.
    2. **Standalone assignments with numeric FD redirections in `src/safety.py` (`_is_valid_core_cmd()`, `_split_leading_env_prefix_details()`)**: while `FOO=1 > out.txt` and `FOO=1 &>/dev/null` remain unchanged, bare numeric FD redirections without a command (`FOO=1 2>&1`, `FOO=1 2> err.txt`, `FOO=1 1>/dev/null`) pass `_is_valid_core_cmd()` because they start with a digit, returning `(['FOO'], '2>&1')` and summarizing `2>&1 (env: FOO)` as an executed command. Leave assignments followed only by numeric FD redirections unchanged (`([], orig)`), consistent with `FOO=1 > out.txt`.
    3. **`*_CWD` continuation/unset handling and `env -u` identifier validation in `src/safety.py` (`_extract_assign_scalar()`, `_split_leading_env_prefix_details()`)**:
       - Clear `cwd_assign` when a later `env` option in the same prefix clears the environment (`-i`, `--ignore-environment`, `-`, `-iu`) or unsets that `*_CWD` variable (`-u`, `--unset`, `--unset=`), so `OTHER_CWD=/path/to/repo env -u OTHER_CWD pytest -q` and `OTHER_CWD=/path/to/repo env -i pytest -q` do not group under `/path/to/repo`.
       - Fold Bash backslash-newline line continuations outside single quotes in `_extract_assign_scalar()` so continued `*_CWD` values do not retain literal newline or backslash-newline sequences in `cwd_assign`.
       - Validate `-u` / `--unset` targets against `_IDENT_RE` so flag-like or invalid operands (`env -u -i git status`, `env --unset=123bad git status`) roll back the `env` wrapper parse instead of recording `-u -i` or `-u 123bad`.
    4. **Regression tests in `tests/test_safety.py` (`TestLeadingEnvPrefixSummaries`)**: cover unquoted
       `${VAR:-default value}`
       and unclosed
       `${VAR`
       inline assignments, standalone assignments with numeric FD redirections (`FOO=1 2>&1`, `FOO=1 2> err.txt`), `*_CWD` cleared by `env -u` / `env -i` and folded across backslash-newline continuations, and invalid `env -u` / `--unset` operands, with `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` passing.

---

### 🎯 [NEXT] F139: Raise inline Stats yellow-to-red token color threshold from 30k to 50k

> - **Depends on:** `F135`, `F137 -> B44 -> B45`

- Bump: `PATCH`
- Affected files/symbols: `src/ui.py` (`_STATS_TOK_LOW_MAX`, `_STATS_TOK_MID_MAX`, `_stats_token_color()`), `tests/test_ui.py` (`test_stats_token_color_grading_across_cards_and_wraps()`).
- Raise the inline card `Stats:` yellow-to-red token threshold `_STATS_TOK_MID_MAX` in `src/ui.py` from `30_000` to `50_000` while keeping `_STATS_TOK_LOW_MAX = 10_000`:
  1. **Token color-grading bands (`src/ui.py`)**:
     - Keep `parsed_hi <= 10_000` (`<= 10.0k`) bold green (`_STATS_TOK_LOW_COLOR = "\x1b[1;32m"`).
     - Expand bold yellow (`_STATS_TOK_MID_COLOR = "\x1b[1;33m"`) to `10_000 < parsed_hi <= 50_000` (`10.1k .. 50.0k`).
     - Render bold red (`_STATS_TOK_HIGH_COLOR = "\x1b[1;31m"`) for `parsed_hi > 50_000` (`>= 50.1k`).
     - Keep `LARGE_OUTPUT_WARN_BYTES = 100_000` (outbound clipboard copy warnings/confirmations), `Parts` table fragment highlight thresholds (`HEAVY_ACCENT_TOK = 3000`, `HEAVY_WARN_TOK = 10000` in `src/bundle_view.py`), fullscreen `bright=True` `_colorize_kv_line()` / `_colorize_kv_lines()` invariance, and `NO_COLOR` / non-TTY plain-text output unchanged.
  2. **Unit tests (`tests/test_ui.py`)**:
     - Update `test_stats_token_color_grading_across_cards_and_wraps()` for the `50_000` (`50.0k` / `50.1k`) yellow-to-red cutoff across single-value and range spans, exact `_phase_stats_line()` byte-length rounding boundaries around `10.0k`/`10.1k` and `50.0k`/`50.1k`, wrapped continuation splits (`mid_range`), `NOT RUN` red-tier fixture (`> 50.0k` tokens), and `> 100_000`-byte `END STEP` outputs (verifying `100_001`-byte and `120_000`-byte outputs grade yellow while `> 50.0k`-token outputs grade red, including narrow 40-column wraps).
- Acceptance criteria:
  - Inline card `Stats:` token spans across `START SESSION`, `START STEP`, `END STEP`, `SYNTAX ERROR`, and `NOT RUN` render bold green for `parsed_hi <= 10_000` (`<= 10.0k`), bold yellow for `10_000 < parsed_hi <= 50_000` (`10.1k..50.0k`), and bold red for `parsed_hi > 50_000` (`>= 50.1k`), including when wrapped across continuation lines.
  - `LARGE_OUTPUT_WARN_BYTES = 100_000`, `Parts` table thresholds, fullscreen `bright=True` rendering, and `NO_COLOR` / non-TTY plain-text output remain unchanged.
  - Updated unit tests in `tests/test_ui.py` cover all three threshold bands, exact rounding boundaries, wrapped token spans, and `> 100_000`-byte `END STEP` yellow and red outputs, and `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

---

### 🎯 [NEXT] F136: Extract shell lexer and unify compound/quote state machines in safety.py

> - **Depends on:** `B38`, `F135 -> F137 -> B44 -> B45 -> F139`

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

### 🎯 [NEXT] F138: Instrument unredirected linear compound bodies for step progress markers

> - **Depends on:** `F136`

- Bump: `PATCH`
- Affected files/symbols: `src/shell_lex.py` (unified compound scanner frames, `_COMPOUND_CLOSER_START_RE`, `instrument_script_for_progress()`), `src/safety.py` (`CONTROL_FLOW_SKIP_RE`, `summarize_script_actions()`), `tests/test_shell_lex.py`, `tests/test_safety.py`, `tests/test_runner.py`, `AGENTS.md`.
- Extend `instrument_script_for_progress()` (on top of `F136`'s unified Bash scanner in `src/shell_lex.py`) to emit `__RB_STEP__:<N>` markers inside unredirected single-pass compound bodies while guaranteeing at-most-once, non-duplicated step numbers:
  1. **Single-pass linear compound-body frame eligibility (`src/shell_lex.py`)**:
     - Distinguish process substitutions `<(` / `>(` (`proc:(`) from command subshells `(`, and split `if` frames into condition headers (`if:cond` after `if` or `elif`) vs branch bodies (`if:body` after `then` or `else`, popped on `fi`) alongside `case:head*` -> `case:pat:*` -> `case:body`.
     - Allow marker injection ahead of a statement line when **every** enclosing frame on `compound_stack` from root to top (including nested combinations such as `if` inside `( ... )`) is an eligible single-pass body frame: command subshell `(`, command brace group `{}` (excluding `func:{}`), conditional branch body `if:body`, or `case` arm body `case:body`.
     - Keep loops (`for`/`while`/`until`/`select` -> `loop`), shell function declarations (`func:*`), compounds nested inside loops or functions, command/process substitutions (`$(`, backticks, `proc:(`), array literals (`arr:*`), arithmetic (`((:*`), parameter/arithmetic expansions, quotes, and unclosed compound blocks as strict non-instrumented barriers so no step marker can execute multiple times or duplicate step numbers.
  2. **Two-pass `stdout` redirection, pipeline, and background `&` safety pre-scan (`src/shell_lex.py`)**:
     - Pre-scan compound frame lifetimes and mark an eligible `(`, `{}`, `if`, or `case` frame unsafe (suppressing all markers inside it) whenever:
       - tokens immediately following its closing delimiter (`)`, `}`, `fi`, `esac`) in the same command tail attach a pipe (`|`, `|&`), a background operator (single `&`, preventing concurrent interleaved markers and split `operation_timings()` segments), or a `stdout`-affecting redirection (`>`, `>>`, `>|`, `&>`, `&>>`, `>&`, `<>`, `1>`, `1>>`, `1>&`, `1<>`; whereas `stderr`-only `2>...` and `stdin` `<`/`<<`/`<<<` leave `fd 1` eligible); or
       - an earlier statement in that scope or an enclosing active scope executes a commandless `exec` redirecting `stdout` (`exec >...`, `exec >>...`, `exec 1>...`, `exec &>...`, `exec >&...`).
  3. **Statement-boundary, operator-continuation, exit-status, and `case` numbering guards (`src/shell_lex.py`, `src/safety.py`)**:
     - Track `used_steps` in `instrument_script_for_progress()` so each step integer is injected at most once across the entire script.
     - Suppress standalone `printf` injection immediately after a logical line ending with an unquoted list or pipeline continuation operator (`&&`, `||`, `|`, `|&`), before lines starting with `then` or `do` (`_COMPOUND_CLOSER_START_RE`), and before statements reading the shell exit-status variable (`$?` or braced exit-status expansion outside single quotes and comments).
     - Skip bare `case` pattern headers (`pat)`) and `case` arm terminators (`;;`, `;&`, `;;&`) in `summarize_script_actions()` (`src/safety.py`), preserving `B39` lockstep alignment across `operations`, `operation_groups`, `operation_items`, and `operation_steps` so `START STEP` numbers and runtime banners match without phantom gaps or duplicate step numbers.
- Acceptance criteria:
  - Multiline `( cd dir; cmd1; cmd2 )`, `{ cmd1; cmd2; }`, `if`/`elif`/`else`/`fi`, and `case` arm bodies without `stdout` redirection, piping, or background `&` emit `__RB_STEP__:<N>` markers in monotonic at-most-once order, producing `[1/N]..[N/N]` live progress banners and per-operation `END STEP` `Output:` / TUI `Term` and `Part` slices.
  - Loops (`for`/`while`/`until`/`select`), function bodies (`func:*`), subshells/branches nested inside loops or functions, command/process substitutions, redirected/piped compounds (`{ ... } > file`, `( ... ) | cmd`), backgrounded compounds (`( ... ) &`), and scopes after `exec >...` emit zero inner markers, never corrupt redirected files/pipes, and never duplicate step numbers in live banners or `operation_timings()`.
  - Multiline `cmd1 &&\n cmd2`, `cmd1 ||\n cmd2`, and `cmd1 |\n cmd2` chains preserve short-circuit and pipeline behavior, statements reading `$?` keep the prior exit code, and bare `case` pattern lines / `;;` terminators allocate no phantom `operation_steps`.
  - Covered by unit tests in `tests/test_shell_lex.py`, `tests/test_safety.py`, and `tests/test_runner.py` (preserving Bash 3.2 compatibility without extra file descriptors) with `AGENTS.md` updated; `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

---

### 🎯 [NEXT] D9: Design machine-readable --json runner contract and extract built-in LLM API client

> - **Depends on:** `F79`, `F83`, `B27 -> B31 -> B32 -> B37 -> B35 -> B33 -> B34 -> B36 -> F106`, `F137 -> B44 -> B45 -> F139 -> F136 -> F138`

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

### ⚪ [NEW] B46: Scan Python AST risks on env-prefixed and env-wrapped python -c commands

- Affected files/symbols: `src/safety.py` (`scan_script_risks()`), `tests/test_safety.py`.
- Problem & evidence: `scan_script_risks()` only runs `_analyze_python_ast()` on `python -c` / `python3 -c` lines when `PY_DASH_C_START_RE.match(stripped)` matches at the start of the line (`src/safety.py:3061`), and otherwise strips single-quoted literals via `_strip_single_quoted_literals(stripped)` (`src/safety.py:3082`) before matching shell `RISK_RULES`. When `python3 -c '...'` is preceded by an inline environment assignment or `env` wrapper (such as `PYTHONPATH=src python3 -c 'import shutil; shutil.rmtree("/tmp/x")'` or `env -u FOO python3 -c 'import subprocess; subprocess.run("sudo id", shell=True)'`), `PY_DASH_C_START_RE` does not match and `_strip_single_quoted_literals()` erases the single-quoted Python code, returning `[]` findings where bare `python3 -c '...'` flags `fs-destructive` / `privilege-system`.
- Impact: Destructive or privileged Python AST calls inside single-quoted env-prefixed or `env`-wrapped `python3 -c` invocations bypass `scan_script_risks()` pre-execution warnings while `summarize_script_actions()` classifies the same commands as `[python]`. Both full-line shell risk rules on the prefix (e.g. `KEY_FILE=~/.ssh/id_rsa python3 -c ...`) and `_analyze_python_ast()` on the `python -c` code body must remain active.

---

### ⏸️ [HOLD] D4: Design workspace state fingerprinting and drift detection across steps

> - **Depends on:** `F92`, `F93`, `D9`
> - **Note:** Defer workspace fingerprinting, sandbox policies, and step-DAG lineage until after --json runner extraction (D9)

- Explore computing a lightweight workspace state fingerprint (`state_before` / `state_after`, e.g. Git `HEAD` + status/diff digest or non-Git directory metadata hash) around step execution in `src/runner.py` and persisting it in `<session>/<step>/meta.json`.
- Define how state drift between consecutive steps (manual edits or external processes modifying files after the previous step's `state_after`) is detected, surfaced in inline cards (`src/ui.py`: `START STEP` / `END STEP`) and in the `D9` `--json` runner responses (`--plan` / proposed step metadata, `--headless --json`, `--show --json`), and classified as mutating vs read-only in `src/safety.py` with test coverage in `tests/test_runner.py` and `tests/test_safety.py`.
