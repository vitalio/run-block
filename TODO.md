### 🎯 [NEXT] F142: Add --system and --user bundle split output to run --show

- Bump: `PATCH`
- Affected files/symbols: `src/bundle_plan.py` (`_is_embedded_run_rule_part()`, `_slice_bundle_parts_with_gaps()`, `split_bundle_by_scope()`), `src/agent.py` (`split_bundle_for_api()`), `src/inspect_cmd.py` (`_show_bundle_scope()`, `cmd_show()`), `src/cli.py` (`_dispatch_cli()`), `src/header.py` (`HELP_INSPECT_COMMANDS`), `README.md`, `tests/test_bundle_plan.py`, `tests/test_inspect_cmd.py`, `tests/test_cli.py`, `tests/test_agent.py`.
- Extract lossless `system`/`user` bundle splitting into `src/bundle_plan.py` so external callers (such as `gwchat` in `todo | context | run --start && gwchat`) can read the two scopes directly without parsing `START SESSION` cards or relying on `src/agent.py` (which `D9` plans to remove):
  - **Shared split helper (`src/bundle_plan.py`, `src/agent.py`):**
    - Move `_is_embedded_run_rule_part()`, `_slice_bundle_parts_with_gaps()`, and the scope-splitting logic from `split_bundle_for_api()` (`src/agent.py`) into `src/bundle_plan.py` (ordered before `inspect_cmd.py` and `agent.py` in `build.py` `MODULE_ORDER`) as `split_bundle_by_scope()`.
    - Default `split_bundle_by_scope()` to leave the `vitalio/run-block:run` Bash rule (`agents/run.md`) untouched rather than referencing `EMBEDDED_RULE_API` from `src/bundle_plan.py`.
    - Have `split_bundle_for_api()` (`src/agent.py`) delegate to `split_bundle_by_scope()` while passing `bash_rule_text` and `api_rule_text` explicitly so built-in API-mode rule swapping and its return dict (`system`, `system_blocks`, `rules_text`, `agents_md_text`, `user`, `system_parts`, `user_parts`, `swapped_embedded_rule`) remain unchanged.
    - Keep `classify_bundle_parts_for_api()` semantics intact: `[system]` parts (rules, root `AGENTS.md`, or `scope: "system"`) go into `system`; `===== Session =====` and `[user]` parts go into `user`.
  - **CLI surface (`src/inspect_cmd.py`, `src/cli.py`, `src/header.py`, `README.md`):**
    - Add `run --show [<session>[/0]] --system` and `run --show [<session>[/0]] --user` (mutually exclusive with each other, `--part N`, `--script`, and `--out`).
    - Match `_show_bundle_part()` target resolution: default to the latest session's `<session>/0` bundle when `<ref>` is omitted, accept `<session>` or `<session>/0`, transparently restore archived sessions via `restore_archived_session()`, and exit non-zero for non-`0` steps or missing bundles.
    - Write only the selected scope text to `stdout` with no diagnostic banner header (trailing newline when non-empty, empty output when empty).
    - Keep `run --start` and `render_start_session_card()` interactive output unchanged.
    - Update `HELP_INSPECT_COMMANDS` (`src/header.py`) and the `--show` CLI reference (`README.md`).
  - **Tests (`tests/test_bundle_plan.py`, `tests/test_inspect_cmd.py`, `tests/test_cli.py`, `tests/test_agent.py`):**
    - Cover `split_bundle_by_scope()` default Bash-rule preservation, optional rule-swap parity with `split_bundle_for_api()`, missing `bundle_plan` fallback, empty `system`/`user` sections, and `Session` header placement in `user`.
    - Cover `--show --system` and `--show --user` for bare `<session>`, `<session>/0`, omitted `<ref>`, archived sessions, non-zero step rejection, and mutually exclusive flag errors (plus raw stdout without banners).
- Acceptance criteria:
  - `split_bundle_by_scope()` lives in `src/bundle_plan.py` without referencing `EMBEDDED_RULE_API`, preserves the Bash rule by default, and `split_bundle_for_api()` delegates to it with zero regressions in `tests/test_agent.py`.
  - `run --show [<session>[/0]] --system` and `--user` output clean raw scope text for active and archived sessions, default to latest session `/0` when omitted, reject non-`0` steps and conflicting flags, and leave `run --start` cards unchanged.
  - `HELP_INSPECT_COMMANDS` and `README.md` document `--show [<session>[/0]] --system|--user`.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

---

### 🎯 [NEXT] F141: Simplify shell_lex.py and fail-closed python -c risk scanning

> - **Depends on:** `F136`
> - **Note:** changes requested: _SHELL_EXEC_CMD_RE bypasses valid Bash python3 -c forms

- Bump: `PATCH`
- Affected files/symbols: `src/safety.py` (`_SHELL_EXEC_CMD_RE`, `_PY_DASH_C_HEAD_RE`, `scan_script_risks()`, `RISK_RULES`, `_analyze_python_ast()`), `src/shell_lex.py` (`_scan_shell()`, `_scan_shell_atom()`, `_has_shell_cmd_sub()`, `_find_unquoted_heredoc()`, `_strip_single_quoted_literals()`, `_fold_bash_line_continuations()`, `instrument_script_for_progress()`), `tests/test_safety.py`, `tests/test_shell_lex.py`, `AGENTS.md`.
- Reduce parser and static-scanner complexity after `F136` by moving wrapped, chained, and interpolated `python -c` commands to the existing fail-closed `_SHELL_EXEC_CMD_RE` + `RISK_RULES` path while retaining OS-level isolation in `src/sandbox.py`:
  - **Fail-closed `python -c` triage (`src/safety.py`):**
    - Remove `_extract_py_dash_c_from_shell()`, `_scan_embedded_cmd_subs_in_token()`, `_PY_EXEC_NAME_RE`, `_PY_SHORT_FLAGS_RE`, `_PY_SHORT_DASH_C_RE`, and `_PY_ATTACHED_DASH_C_RE` (keeping `_PY_DASH_C_HEAD_RE`, `RISK_RULES`, `_analyze_python_ast()`, `summarize_script_actions()`, and `_split_leading_env_prefix_details()` intact for `B39` and `B45` summary contracts).
    - Extend `_SHELL_EXEC_CMD_RE` to match `python` / `python3` / `python3.x` `-c` invocations (including attached short flags using `_PY_NONARG_FLAG_CHARS`, such as `-Bc`, `-Ic`, `-Rc`), so wrapped (`NAME=VAL`, `env`, `env -S`), chained (`;`, `&&`, `||`, `|`), subshell, or interpolated `-c` lines keep their single-quoted bodies visible to `RISK_RULES` fail-closed.
    - Keep `_analyze_python_ast()` for `python3 - <<'PY'` heredocs and a small bare-command fast path (~20-30 lines) matching standalone `python`/`python3` `-c` literals via `_PY_DASH_C_HEAD_RE` and `_scan_shell_atom()` only when no shell substitutions (`$(`, `` ` ``, parameter/arithmetic expansion) are present in the literal; mask only the decoded literal span so trailing redirections, pipes, or chained commands on the same line still pass through `RISK_RULES`.
  - **Remove bare `((` subshell disambiguation and `_DP_CACHE` (`src/shell_lex.py`):**
    - Remove `_DP_CACHE`, `_populate_dp_run()`, `_scan_double_paren()`, `_is_subshell_double_paren()`, `_normalize_legacy_frame()`, `_decode_clean_shell_literal()`, `_unquote_dynamic_dash_c_token()`, and the offset-range collector `_iter_shell_cmd_subs()` (keeping `_skip_bs_newlines()` where used by `_scan_shell()`, `_escape_bash_dq_backtick()` where used by `_strip_single_quoted_literals()`, `PY_DASH_C_START_RE` for `instrument_script_for_progress()`, and a lightweight `_has_shell_cmd_sub()` helper for `_consume_pure_assign_rhs()`, `_parse_pure_for_header()`, and `_parse_standalone_cd_target()`).
    - Simplify `_scan_shell()` and `_scan_shell_atom()` to drop speculative bare-`((` vs arithmetic disambiguation and legacy frame normalization while preserving single/ANSI-C/double-quote/backtick/`${...}` barrier tracking (`_has_enclosing_dq()`), `_find_unquoted_heredoc()`, `_strip_single_quoted_literals()`, `_fold_bash_line_continuations()`, linear-time scanning on deeply nested expansions without global mutable caching, and strict `depth == 0` safe degradation in `instrument_script_for_progress()` (stop emitting `__RB_STEP__` markers if an ambiguous nested `((` or unclosed construct is encountered).
  - **Tests & `AGENTS.md` (`tests/test_safety.py`, `tests/test_shell_lex.py`, `AGENTS.md`):**
    - Trim the `B46`-derived edge-case suites in `tests/test_safety.py` and `tests/test_shell_lex.py` to match the simplified contract: keep heredoc AST tests, bare simple `python3 -c` literal AST + trailing-tail risk tests, fail-closed `RISK_RULES` tests for env-prefixed/`env`/`env -S`/chained/interpolated/subshell `python -c` invocations, `for`/`cd` bypass regression tests, quote/heredoc/`${...}` barrier tests, deep-nesting linear-time checks (`< 50 ms` at depth `>= 25`), and `depth == 0` `instrument_script_for_progress()` checks (including graceful skip on ambiguous nested `((` constructs).
    - Update `AGENTS.md` under `Cross-File Invariants` (`Shell lexing & static risk triage vs OS sandbox`) to describe the simplified `src/shell_lex.py` lexer, bare-literal + heredoc AST fast path, fail-closed `_SHELL_EXEC_CMD_RE` routing for wrapped/dynamic `python -c`, and removal of `_DP_CACHE` / bare-`((` disambiguation.
- Acceptance criteria:
  - `_extract_py_dash_c_from_shell()`, `_scan_embedded_cmd_subs_in_token()`, `_DP_CACHE`, `_populate_dp_run()`, `_scan_double_paren()`, `_is_subshell_double_paren()`, `_normalize_legacy_frame()`, `_decode_clean_shell_literal()`, `_unquote_dynamic_dash_c_token()`, and `_iter_shell_cmd_subs()` are removed from `src/`, with `src/shell_lex.py` + `src/safety.py` meaningfully below the pre-`B46` `3,315`-line baseline (target `~2,850-3,050` lines) and zero regressions to `summarize_script_actions()` / `_split_leading_env_prefix_details()` (`B39`, `B45`).
  - `python3 - <<'PY'` heredocs and simple bare `python`/`python3 -c` literals without substitutions undergo `_analyze_python_ast()` without false positives on inert Python strings (while preserving `RISK_RULES` on trailing tails after the literal), and wrapped, chained, interpolated, or subshell `python -c` invocations trigger `RISK_RULES` fail-closed.
  - `instrument_script_for_progress()` emits markers only at top-level `depth == 0` and degrades safely without emitting broken Bash syntax on ambiguous nested `((` or unclosed constructs.
  - `AGENTS.md` matches the updated invariants, and `bash -n install.sh`, `python3 build.py && python3 build.py --check`, and `python3 -m unittest discover -s tests` pass on Bash 3.2+.

- Review (4374d20 — changes requested):
  - Delivered & verified:
    - Removed `_extract_py_dash_c_from_shell()`, `_scan_embedded_cmd_subs_in_token()`, `_PY_EXEC_NAME_RE`, `_PY_SHORT_FLAGS_RE`, `_PY_SHORT_DASH_C_RE`, `_PY_ATTACHED_DASH_C_RE`, `_DP_CACHE`, `_populate_dp_run()`, `_scan_double_paren()`, `_is_subshell_double_paren()`, `_normalize_legacy_frame()`, `_decode_clean_shell_literal()`, `_unquote_dynamic_dash_c_token()`, and `_iter_shell_cmd_subs()` with zero leftover references outside `TODO*.md` and the rebuilt `run` binary (`src/shell_lex.py` 1,670L + `src/safety.py` 1,387L = 3,057L, well below the pre-`B46` 3,315L baseline and ~7L above the 3,050L soft target).
    - Preserved `summarize_script_actions()`, `_split_leading_env_prefix_details()`, heredoc AST analysis, bare substitution-free `python`/`python3 -c` AST analysis (including `python3 - <<'PY'`, multiline bare quotes, trailing tails after the masked literal, and deep-nesting `< 50 ms` performance).
    - Verified `bash -n install.sh`, `python3 build.py --check`, `todo --check` (203 tasks), and `python3 -m unittest discover -s tests` (`377 tests in 25.986s, OK`) on Bash 3.2.57 and Python 3.9.6 (`shellcheck` returned unavailable or warning).
    - Verified `AGENTS.md` reflects the simplified `src/shell_lex.py` / `src/safety.py` invariants; verified `instrument_script_for_progress()` keeps valid Bash 3.2 syntax across ambiguous `((` constructs and stops markers on unclosed `$(`, backtick, quotes, `(`, `{`, `if`, `$((`, and `((`.
  - To fix:
    1. **High — `_SHELL_EXEC_CMD_RE` bypasses fail-closed `RISK_RULES` for Bash-valid quoted option/redirection arguments and attached redirections (`src/safety.py:125-133`):** `-[WX]\s*[^\s;|&()]+`, `--check-hash-based-pycs(?:=|\s+)[^\s;|&()]+`, and the redirection branch reject quoted whitespace, and `(?:\s+...)*` requires whitespace before redirections directly attached to `python3`. Compared against `219d638` and executed in Bash 3.2 (`rc=0`), these now return `[]` in `scan_script_risks()`:
       - `python3 -W "ignore default" -c 'import os; os.remove("/tmp/x")'` (`old=['fs-destructive']`), plus `-W"ignore default"`, `-X "warn default"`, `-X"warn default"`, and `FOO=1` / `&&`-chained variants.
       - `python3 2>"/tmp/a b" -c 'import os; os.remove("/tmp/x")'` (`old=['fs-destructive']`) and `FOO=1` variant.
       - `python3>/dev/null -c 'import os; os.remove("/tmp/x")'`, `python3</dev/null -c ...`, `python3>>/dev/null -c ...`, `FOO=1 python3>/dev/null -c ...`, `2>/dev/null python3>/dev/null -c ...` (`old=['fs-destructive']`), and `python3&>/dev/null -c ...` (Bash `rc=0`, `cur=[]`, `old=[]`).
       - Fix `_SHELL_EXEC_CMD_RE` (or reuse a shared quoted-token pattern) so quoted `-W`/`-X`/redirection arguments and redirections attached directly to `python[3]` route to `RISK_RULES` fail-closed, and add regression tests in `tests/test_safety.py`.
    2. **Medium — Trailing `\b` in `_SHELL_EXEC_CMD_RE` misses attached `-c<code>` payloads starting with a word character (`src/safety.py:132`):** Because `rf"\s+-[{_PY_NONARG_FLAG_CHARS}]*c\b"` requires a word boundary after `c`, Bash-valid escaped invocations bypass `RISK_RULES` and return `[]`:
       - `python3 -cimport\ os\;os.remove\(\"/tmp/x\"\)` (regression: `old=['fs-destructive']`, `cur=[]`), `python3 -cimport\ os\;os.remove\('/tmp/x'\)`, `python3 -Bcimport\ os\;os.remove\('/tmp/x'\)`, `FOO=1 python3 -cimport\ os\;os.remove\('/tmp/x'\)`, and `python3 -c__import__\(\'os\'\).system\(\'id\'\)` (Bash 3.2 executes `python3 -cimport\ sys\;print\(1\)`, `python3 -Bcimport\ sys\;print\(1\)`, and `python3 -c__import__\(\'sys\'\).exit\(0\)` with `rc=0`).
       - Update the `-c` matcher to cover attached code payloads (while preserving negative checks for non-`-c` options or flags) and add tests in `tests/test_safety.py`.
    3. **Medium — Bare literal masking still triggers `_SHELL_EXEC_CMD_RE` on the same line, exposing inert single-quoted tails as false positives (`src/safety.py:1244-1258`):** After `_match_bare_py_dash_c()` masks the literal to `''`/`""`, `python3 -c ''` remains in `cmd_view`, setting `has_sq_shell_exec=True` and scanning unrelated single-quoted segments on the line. Regressions vs `219d638`: `python3 -c 'print("ok")'; echo 'rm -rf /tmp/x'` and `python3 -c 'print("ok")' > '/tmp/rm -rf x'` now return `['fs-destructive']` (`old=[]`). Restrict the `_SHELL_EXEC_CMD_RE` check so an already-AST-scanned bare `python`/`python3 -c` command does not unmask unrelated trailing commands' single-quoted literals (while still scanning those trailing commands through normal `RISK_RULES`), and verify with tests in `tests/test_safety.py`.
    4. **Low — `instrument_script_for_progress()` emits subsequent markers after an unclosed `${...` parameter expansion (`src/shell_lex.py:779-782`, `src/shell_lex.py:1604-1666`):** On `echo 1` / `echo ${FOO:-bar` / `echo 2`, `_advance_quote_state()` (`quote_rooted=True`) returns `None` and `_bash_compound_delta()` leaves `compound_stack=[]`, so `__RB_STEP__:3` is still emitted inside the unclosed expansion. Stop emitting markers after unclosed parameter expansions as well, and add a regression case in `tests/test_shell_lex.py`.
    5. **Informational (non-blocking notes):** `_SHELL_EXEC_CMD_RE` matches `python3 -c` outside command position (for example, `echo python3 -c 'rm -rf /tmp/x'` and `grep -n python3 -c 'rm -rf /tmp/x' src/safety.py` now flag `fs-destructive` vs `old=[]`), which is an acceptable fail-closed simplicity trade-off if documented/intended. Also `_split_leading_env_prefix()` (`src/safety.py:519`) is pre-existing and only called by `tests/test_safety.py:827`.

---

### 🎯 [NEXT] F140: Expand inline cards to full terminal width by default with optional MAX_CARD_COLS cap

> - **Depends on:** `F139`

- Bump: `PATCH`
- Affected files/symbols: `src/ui.py` (`MAX_CARD_COLS`, `card_cols()`, `rule_cols()`, `format_safety_box()`), `src/ui_prompt.py` (`_format_closing_status()`), `docs/adr/0004-two-card-tui-layout.md`, `AGENTS.md`, `tests/test_ui.py`, `tests/test_ui_prompt.py`.
- Use full terminal width by default for inline cards (`START SESSION`, `START STEP`, `END STEP`, `END SESSION`, `STEP ALREADY EXISTS`, `SESSION COMPLETED`, `CLEAN SESSIONS`, `NOT RUN`, `SYNTAX ERROR`) while allowing a quick in-code fixed-width cap via `MAX_CARD_COLS`:
  - Change `MAX_CARD_COLS: int | None = None` in `src/ui.py` (default `None` for full terminal width; setting a positive integer such as `70` restores a fixed column cap) without adding new CLI flags, environment variables, or user config keys, and leave fullscreen TUI `card_min_cols` untouched.
  - Update `card_cols(term_cols)` in `src/ui.py` to return `max(1, cols)` when `MAX_CARD_COLS is None` and `max(1, min(cols, MAX_CARD_COLS))` when `MAX_CARD_COLS` is an integer.
  - Keep `RULE_COLS = 48` and `rule_cols()` unchanged for top and bottom horizontal rules, and pass raw `term_cols` (rather than `card_cols(term_cols)`) from `format_safety_box()` into `_render_block()` (matching `format_clipboard_box()`) so `rule_cols()` stays independent of `MAX_CARD_COLS`.
  - Replace the `cols = MAX_CARD_COLS` fallback on `StopIteration` in `_format_closing_status()` (`src/ui_prompt.py`) with `80` (matching `_term_size()`) so `MAX_CARD_COLS = None` never passes `None` into `card_cols()`.
  - Sync `docs/adr/0004-two-card-tui-layout.md` (`Inline cards`) and `AGENTS.md` to document `MAX_CARD_COLS: int | None = None` alongside unchanged `RULE_COLS = 48`, open-right borders, and non-`SIGWINCH` inline prompt behavior.
- Acceptance criteria:
  - With default `MAX_CARD_COLS = None`, inline cards wrap body, prompt, and closing status rows to `term_cols - 2` content columns across wide terminals instead of capping at `70` columns, while top and bottom rules remain `min(term_cols, RULE_COLS)` (`48`) and open-right borders draw no right wall or right corners.
  - When `MAX_CARD_COLS` is set to a positive integer `N` (e.g. `70`) in `src/ui.py`, `card_cols(term_cols)` caps inline card width at `min(term_cols, N)` while `rule_cols(term_cols)` continues using `min(term_cols, RULE_COLS)`.
  - `_format_closing_status()` handles `term_cols=None` fallback cleanly when `MAX_CARD_COLS` is `None`.
  - Covered by unit tests in `tests/test_ui.py` and `tests/test_ui_prompt.py` (testing both `MAX_CARD_COLS = None` and integer `MAX_CARD_COLS` override), `AGENTS.md` and `docs/adr/0004-two-card-tui-layout.md` are updated, and `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

---

### 🎯 [NEXT] D9: Design machine-readable --json runner contract and extract built-in LLM API client

> - **Depends on:** `F79`, `F83`, `B27 -> B31 -> B32 -> B37 -> B35 -> B33 -> B34 -> B36 -> F106`, `F137 -> B44 -> B45 -> F139 -> F136 -> F141`, `F139 -> F140`, `F142`

- Author an ADR under `docs/adr/` (superseding the in-process LLM transport and model-invoked `--done` sections of `docs/adr/0001-built-in-api-agent-mode.md`) scoping `run` strictly as a zero-dependency single-file session ledger, static risk scanner (`src/safety.py`, `src/shell_lex.py`), OS sandbox executor (`bwrap` / `sandbox-exec` in `src/sandbox.py`), clipboard handler, and lightweight `i(nfo)` bundle/step inspector, while delegating LLM API loops and rich fullscreen TUI frontends to external tools over a machine-readable CLI and filesystem contract.
- Define the `--json` / NDJSON CLI contract across `src/cli.py`, `src/runner.py`, `src/bundle.py`, `src/session_meta.py`, `src/fix.py`, `src/sandbox.py`, `src/safety.py`, and `src/inspect_cmd.py`:
  - `run --start --json [-p TEXT] [--session NAME] [--sandbox MODE] [--force]`: ingest `Bundle-Protocol: 1` `stdin` into `<session>/0` (running `Bundle-Post-Run` and persisting `bundle_plan` `[system]`/`[user]` `"scope"` part offsets from `F106`) and emit JSON (`session`, `session_dir`, `workdir`, `sandbox`, `next_step`, `headers`, `bundle_plan`).
  - Pre-flight analysis vs candidate step materialization: keep stateless `run --plan < script.sh` intact for stdin-only JSON risk/syntax analysis, and define session-bound candidate step materialization (`"outcome": "proposed"` under `<session>/<step>/` with `block.sh` or `fix.py`, `plan.md` reasoning, syntax/`validate_fix_ast()` validation, and `src/safety.py` findings) for two-phase `propose -> approve/reject -> execute` control without parsing TUI frames.
  - `run --headless -y [--json] <session>/<step>` (plus `--fix` and `--retry`): execute inside the isolated subshell/sandbox (`Bundle-Pre-Run`, `scrub_child_env()`, `Bundle-Post-Run`), persist `<step>/out` and `<step>/out.ansi`, and emit structured step completion JSON (`step`, `outcome`, `exit_code`, `duration_ms`, and formatted `[<session>/<step>]` LLM payload).
  - Archive-aware session inspection and completion (`F123`): define `run --list [--archive] [--filter TEXT] [session] --json`, `run --show [session[/step]] [--part N | --script | --out] --json` (reading or transparently restoring `<base_dir>/archive/<session>.tar.gz` archives), and `run --done [session] [-m NOTE] --json` supporting full `completed_report` persistence (for external drivers handling `[<session>] DONE` model replies, since models never invoke `--done` inside scripts) plus deferred/opt-out `auto_archive` control (`--no-archive` or explicit archive action) so external drivers and TUI frontends can flush final `<session>/chat.json` telemetry or keep an active view open before `<session>/` is packed into `archive/<session>.tar.gz`.
- Define the extraction and cleanup sequence to decompose into follow-up `F*`/`B*` tasks in `TODO.md` once the ADR is approved:
  - Remove built-in HTTP/SSE LLM provider transport, model profile/role routing (`-P`/`--profile`, `RUN_BLOCK_MODEL*`, `RUN_BLOCK_CACHE`, `RUN_BLOCK_COMPACT_TOKENS`, `persist_session_profile()`), and `chat.json` compaction code (`src/agent.py`, `tests/test_agent.py`, `agents/run-api.md`, `EMBEDDED_RULE_API` in `src/header.py` and `build.py`, and model profile/compaction settings in `src/config.py`), decide whether `RUN_BLOCK_APPROVE_CMD` / `approve_cmd` remains a local `START STEP` pre-execution hook or moves out with external autopilot loops (`src/config.py`, `src/ui_prompt.py`), and decouple `src/ui_ribbon.py`, `src/ui_sections.py`, `src/ui_prompt.py`, `src/cli.py`, `src/bundle.py`, `src/header.py`, `AGENTS.md`, and `README.md` from `src/agent.py` while retaining pure `Bundle-Protocol: 1` `"scope"` `[system]`/`[user]` part classification in `src/bundle_plan.py` and `src/bundle_view.py` (`F106`), optional zero-dependency read-only `<session>/chat.json` inspection if kept for `i(nfo)`, and `scrub_child_env()` (`src/sandbox.py`) stripping provider and cloud secret environment variables (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `DEEPSEEK_API_KEY`, `RUN_BLOCK_API_KEY`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN`).
  - Freeze the built-in `run -i` / `i(nfo)` fullscreen inspector (`src/ui_ribbon.py`, `src/ui_info.py`, `src/ui_sections.py`) at its current lightweight zero-dependency bundle, step, and output inspection scope.

- Reuse `split_bundle_by_scope()` in `src/bundle_plan.py` and `run --show [<session>[/0]] --system|--user` from `F142` after removing `src/agent.py`.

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
