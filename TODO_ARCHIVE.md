### ✅ [DONE] F145: Require brief run-block intent in model reasoning (embedded rules)

> - **Note:** 2026-12-24, Review passed: both embedded rules carry the intent-in-reasoning requirement, covered by a unit test; build check and 386 tests pass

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

### ✅ [DONE] B49: Reject inapplicable execution flags on read-only inspection commands

> - **Note:** 2026-12-24, Verified: inspection commands reject -y/--yes/--headless/--sandbox forms before/after target; headless passed explicitly; tests pass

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

### ✅ [DONE] B48: Reject unknown options in run --retry and run --fix

> - **Note:** 2026-12-24, Review passed: dash-prefixed tokens rejected for --retry and --fix before lookup/stdin read; regression tests cover -x, --bogus, --, -; build check and 383 tests pass

- Affected files/symbols: `src/cli.py` (`_dispatch_cli()`).
- Problem: Unlike `--info`, `--done`, `--list`, `--bundle-plan`, and `--show`, `--retry` and `--fix` do not reject unknown dash-prefixed tokens before parsing session or block references.
- Evidence: Observed during `B47` review: `run --retry -x` and `run --retry --bogus` exit `1` with `run: no saved blocks found in ...`, and `run --fix -x` / `run --fix --bogus` exit `1` with `run: invalid block reference '-x'; expected <session>/<step> ...`, instead of printing their usage errors.
- Impact: Option typos produce misleading filesystem or reference errors rather than clear usage diagnostics.

- Acceptance criteria:
  - `run --retry` rejects unknown dash-prefixed tokens (such as `-x`, `--bogus`, `--`, `-`) with a non-zero exit code and the `--retry` usage error before looking up sessions or saved blocks.
  - `run --fix` rejects unknown dash-prefixed tokens (such as `-x`, `--bogus`, `--`, `-`) with a non-zero exit code and the `--fix` usage error before calling `sys.stdin.read()` or parsing block references.
  - Regression tests in `tests/test_cli.py` cover invalid dash-prefixed options for both `--retry` and `--fix` (without waiting on `stdin` for invalid `--fix` flags).

---

### ✅ [DONE] B47: Reject unknown options and duplicate scope/artifact flags in run --show

> - **Note:** 2026-12-24, verified 147e27d: unknown dash-prefixed options and duplicate --script/--out/--system/--user flags in run --show exit 1 with the --show usage error; regression tests, build.py --check, install parity, and 382 unit tests pass

- Bump: `PATCH`
- Affected files/symbols: `src/cli.py` (`_dispatch_cli()`).
- Problem: In `--show` argument parsing, unknown `-*` options (e.g., `run --show --bogus --system`, `run --show -x`) fall through into `show_rest` as a session name and fail with `bundle --bogus/0 not found` instead of a usage error, and duplicate `--script`, `--out`, `--system`, or `--user` flags (e.g., `run --show s1 --system --system`) exit `0` because `len(set(only_flags)) > 1` checks only distinct flag names.
- Evidence: Observed in read-only CLI checks during `F142` review (`--show --bogus --system` exited `1` with `run: bundle --bogus/0 not found (...)`; `--show bnd --system --system` exited `0`).
- Impact: Typos or repeated flags in `--show` invocations produce misleading filesystem errors or silently succeed instead of matching the explicit usage rejection of `--part`, `--info`, and `--run`.
- Acceptance criteria:
  - Unknown `-*` flags (`startswith("-")`) passed to `run --show` exit non-zero with the `--show` usage error.
  - Repeated `--script`, `--out`, `--system`, or `--user` flags exit non-zero with the `--show` usage error.
  - Regression unit tests in `tests/test_cli.py` / `tests/test_inspect_cmd.py` cover both cases.

---

### ✅ [DONE] F140: Expand inline cards to full terminal width by default with optional MAX_CARD_COLS cap

> - **Depends on:** `F139`
> - **Note:** 2026-12-24, verified: a792de1 full-width inline cards and 96d91b9 README.md/ADR 0004 sync pass build check and 381 tests; two non-blocking test style notes left as-is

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

- Review (a792de1 — changes requested):
  - Delivered & verified:
    - `src/ui.py` (`MAX_CARD_COLS: int | None = None`, `card_cols()`, `rule_cols()`, `format_safety_box()`) defaults inline cards to full terminal width (`max(1, cols)`) while preserving integer capping (`max(1, min(cols, MAX_CARD_COLS))`), keeping `RULE_COLS = 48` independent by passing raw `term_cols` to `_render_block()` (matching `format_clipboard_box()`), and leaving `card_min_cols` untouched.
    - `src/ui_prompt.py` (`_format_closing_status()`) replaces the `StopIteration` fallback from `MAX_CARD_COLS` to `80` so `MAX_CARD_COLS = None` never passes `None` into `card_cols()`.
    - `docs/adr/0004-two-card-tui-layout.md` (`Inline cards`) and `AGENTS.md` accurately document `MAX_CARD_COLS: int | None = None`, unchanged `RULE_COLS = 48`, open-right borders, and non-`SIGWINCH` inline prompt behavior.
    - `tests/test_ui.py` (`test_inline_card_open_right_borders_and_width_caps`, `test_step_cards_cap_width_and_render_phase_sections`), `tests/test_ui_prompt.py` (`test_closing_status_fallback_and_optional_card_cap`), and `tests/test_runner.py` (passing `term_cols=100` to `_assert_inline_status()`) cover both `MAX_CARD_COLS = None` and integer caps (`40`, `50`, `70`) plus `StopIteration` fallback.
    - Verification passed on Python 3.9.6: `bash -n install.sh`, `ast.parse` on modified Python files, `python3 build.py --check`, and `python3 -m unittest discover -s tests` (`Ran 381 tests in 26.438s`, `OK`). No `MAX_CARD_COLS` CLI flag, environment variable, or config key was added.
    - Manual checks confirmed `card_cols(120)`/`card_cols(30)`/`rule_cols(120)` across `MAX_CARD_COLS` values `None`, `70`, `40`, `0`, and `-5`, and confirmed `format_safety_box()`, `format_prompt_box()`, and `format_info_box()` expand up to `120` columns while keeping top/bottom rules at `48` columns.
  - To fix:
    1. **Medium — User-facing documentation drift in `README.md:178` (`Interactive TUI & Keyboard Shortcuts`):** `README.md` still states inline cards "wrap long lines at up to 70 columns behind an open-right `│ ` left bar (top and bottom rules are at most 48 columns wide; no right border is drawn)", left over from `739123e` (`F130`). `a792de1` reversed that default to full terminal width (`MAX_CARD_COLS: int | None = None`), so `README.md` directly contradicts the implemented behavior, `AGENTS.md`, and `docs/adr/0004-two-card-tui-layout.md`. Update `README.md:177-181` to state that inline TUI cards use the full terminal width by default (with optional in-code `MAX_CARD_COLS` cap in `src/ui.py`) while keeping `48`-column rules, open-right borders, and non-`SIGWINCH` behavior documented accurately, and re-run `python3 build.py --check`.
    2. **Informational (non-blocking notes):** `tests/test_ui.py:971` retains the method name `test_step_cards_cap_width_and_render_phase_sections` after changing its assertion to `160`; `tests/test_ui.py:1882-1883` has an extra blank line before `test_colorize_bundle_lines_styles_system_and_user_group_rows`; and `docs/adr/0004-two-card-tui-layout.md:4-5` still lists its prior revision metadata (`2026-12-12`, `F125`/`F128`/`F126`).

---

### ✅ [DONE] F141: Simplify shell_lex.py and fail-closed python -c risk scanning

> - **Depends on:** `F136`
> - **Note:** 2026-12-24, Verified remote-exec -c revert, AGENTS.md advisory boundaries, valid Bash 3.2 fail-closed fixtures (51/51 pass bash -n), negative echo/grep checks, build check, and 380 passing tests

- Bump: `PATCH`
- Affected files/symbols: `src/safety.py` (`RISK_RULES`), `tests/test_safety.py`, `AGENTS.md`.
- Context (already delivered and verified in `4374d20` and `43d5aa5`):
  - Removed the 14 legacy lexer/extractor symbols (`_extract_py_dash_c_from_shell()`, `_scan_embedded_cmd_subs_in_token()`, `_PY_EXEC_NAME_RE`, `_PY_SHORT_FLAGS_RE`, `_PY_SHORT_DASH_C_RE`, `_PY_ATTACHED_DASH_C_RE`, `_DP_CACHE`, `_populate_dp_run()`, `_scan_double_paren()`, `_is_subshell_double_paren()`, `_normalize_legacy_frame()`, `_decode_clean_shell_literal()`, `_unquote_dynamic_dash_c_token()`, `_iter_shell_cmd_subs()`), keeping `src/shell_lex.py` + `src/safety.py` at `3,064L` (below the pre-`B46` `3,315L` baseline).
  - Coarsened `_SHELL_EXEC_CMD_RE` (`src/safety.py:125-130`) to match `python` / `python3` / `python3.x` followed by `-<flags>c` without option/redirection grammar or trailing `\b` (catching quoted `-W`/`-X`/redirection args and attached redirections including `&>/dev/null`).
  - Excluded bare AST-scanned `python`/`python3 -c` stubs from unmasking unrelated trailing single-quoted segments (`src/safety.py:1232-1246`), while keeping trailing active commands and chained wrapped `python3 -c` calls detected.
  - Stopped `__RB_STEP__` markers after unclosed parameter expansions (`unclosed_param`) in `src/shell_lex.py:770-776` and `src/shell_lex.py:1617-1618`.
  - Preserved `summarize_script_actions()`, `_split_leading_env_prefix_details()`, heredoc AST analysis, `< 50 ms` deep-nesting scaling, and passing checks (`bash -n install.sh`, `python3 build.py --check`, `380` unit tests on Bash 3.2.57 / Python 3.9.6).
- Remaining work (explicit advisory-scanner boundary; no Bash grammar or backslash-escape emulation):
  1. **Revert `RISK_RULES` `remote-exec` attached-`-c` widening (`src/safety.py:57`):**
     - Restore `\b(?:eval|exec|__import__)\s*\(` (replacing `(?:\b|(?:^|[\s\\])-[{_PY_NONARG_FLAG_CHARS}]*c)`), so unrelated commands such as `echo -ceval('1')` and `grep -ceval(1) file.txt` stop triggering `remote-exec` while quoted forms (`python3 -c'eval(1)'`, `env FOO=1 python3 -BIRc'eval("1+1")'`) keep matching via `\b`.
  2. **Record explicit static-scanner boundary (`AGENTS.md`):**
     - In `Cross-File Invariants` (`Shell lexing & static risk triage vs OS sandbox`), state explicitly that `scan_script_risks()` does not guarantee detection of backslash-escaped Python code outside quotes (such as `python3 -cimport\ os\;os.remove\('/tmp/x'\)` or `python3 -ceval\('1+1'\)`) or quoted executable names (such as `'python3' -c '...'`), because runtime isolation is enforced by `src/sandbox.py`.
  3. **Fix invalid Bash fixtures and add negative regression checks (`tests/test_safety.py:1199-1206`):**
     - Remove or replace the 4 invalid Bash syntax test entries (`attached_dunder_import`, `attached_bc_dunder_import`, `attached_eval`, `attached_exec`, which fail `bash -n -c` with exit `2`).
     - Keep valid Bash 3.2 quoted/env/chained attached-flag fail-closed tests (and verify every added or edited shell fixture passes `bash -n -c`).
     - Add negative checks verifying `echo -ceval('1')` and `grep -ceval(1) file.txt` return `[]`, while quoted forms such as `python3 -c'eval(1)'` and `env FOO=1 python3 -BIRc'eval("1+1")'` remain detected.
- Out of scope (accepted advisory-scanner limitations; do not reopen `F141` for these):
  - Backslash-escaped Python calls outside quotes (e.g. `os.remove\(`, `eval\(`), quoted executable names (`'python3' -c`, `"python3" -c`), non-command-position mentions (`echo python3 -c 'rm -rf /tmp/x'`), and non-`-c` script flags (`python3 -m unittest -c '...'`, `python3 tool.py -c '...'`).
  - Pre-existing `_split_leading_env_prefix()` cleanup (tracked in `F143`) and `#` comments containing single-quoted risk text.
- Acceptance criteria:
  - `src/safety.py:57` uses `\b(?:eval|exec|__import__)\s*\(`; `echo -ceval('1')` and `grep -ceval(1) file.txt` return `[]`, and `python3 -c'eval(1)'` / `env FOO=1 python3 -BIRc'eval("1+1")'` remain flagged as `remote-exec`.
  - `AGENTS.md` documents the backslash-escaped out-of-quote Python and quoted-executable exclusions under `Shell lexing & static risk triage vs OS sandbox`.
  - All added or modified shell fixtures in `tests/test_safety.py` pass `bash -n -c` (exit `0`).
  - `src/shell_lex.py` unclosed `${...}` marker-stop behavior and bare-tail masking stay intact, and `bash -n install.sh`, `python3 build.py && python3 build.py --check`, and `python3 -m unittest discover -s tests` pass on Bash 3.2+.

---

### ✅ [DONE] F142: Add --system and --user bundle split output to run --show

> - **Note:** 2026-12-24, verified: split_bundle_by_scope() extracted to src/bundle_plan.py with default Bash-rule preservation and no EMBEDDED_RULE_API ref, split_bundle_for_api() delegates cleanly, run --show [<session>[/0]] --system|--user outputs raw scope text for active/archived sessions with help and README docs, build check and 380 tests pass (892d72b)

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

### ✅ [DONE] F136: Extract compact shell lexer and simplify static python -c risk scanning

> - **Depends on:** `B38`, `F135 -> F137 -> B44 -> B45 -> F139`
> - **Note:** 2026-12-23, Verified 375f8ea (Bash 3.2 case syntax test fix); 378 tests, build --check, and install.sh pass

- Bump: `PATCH`
- Extract a compact, pure Bash quote/compound lexer, logical-line folder, pure assignment parser, and `depth == 0` progress instrumenter into `src/shell_lex.py` (placed between `sandbox.py` and `safety.py` in `MODULE_ORDER` in `build.py`), and simplify `src/safety.py` around a clean direct-AST + fail-closed `RISK_RULES` boundary:
  - **Compact pure Bash scanner (`src/shell_lex.py`):** replace the parallel tokenizers in `src/safety.py` with a single pure stack-based scanner (without consumer-specific callbacks embedded in the core loop or duplicate lookahead loops) covering `'...'`, ANSI-C single quotes, `"..."`, backticks, `${...}` (with barrier-scoped `_has_enclosing_dq()`), linear-time memoized double-paren arithmetic-vs-subshell spans (both dollar-prefixed and bare `((cmd1); cmd2)`, preserving single/ANSI-C quoting across single-line and unclosed multiline subshells), `$(`, `(`, `{}`, `if`, `for`/`while`/`until`/`select` (including C-style `for (( ... ))`), `case`, `arr=(...)`, declaration builtins, and `func:` headers, with barrier-scoped closer recovery. Implement `_advance_quote_state()`, `_bash_compound_delta()`, `_skip_shell_atom()`, `_find_unquoted_heredoc()`, `_strip_single_quoted_literals()`, `_iter_shell_cmd_subs()` / `_has_shell_cmd_sub()`, `_consume_shell_token_end()`, and `_fold_bash_line_continuations()` as thin consumers on top of this scanner, keeping `instrument_script_for_progress()` strictly at top-level `depth == 0`.
  - **Simplified direct-AST + fail-closed risk scanner (`src/safety.py`):**
    - Run `_analyze_python_ast()` on `python3 - <<'PY'` heredocs and direct, self-contained `[NAME=VAL ...] [env ...] python/python3 [flags] -c <literal>` invocations (across `;`, `&&`, `||`, `|`, subshells, brace groups, and `$(...)` command substitutions) whose decoded argument parses directly via `ast.parse()`, masking cleanly parsed literal `-c` arguments so Python string constants do not double-trigger shell regexes while preserving surrounding shell risks and embedded `$(...)` / backtick command substitutions.
    - Remove `env -S` / `--split-string` sub-shell emulation (`_classify_env_split_tokens()`), synthetic Python quote-lexer AST patching (`_advance_py_lex_state()`), and offset-mapped double-quoted backtick code splicing (`_unescape_bash_dq_with_map()`): unquote dynamic/interpolated `python -c` arguments and leave opaque wrappers (`env -S` / `--split-string`) unmasked so `RISK_RULES` (extended to cover destructive, process-exec, dynamic `eval`/`exec`/`__import__`, and network Python call patterns directly) flag risky operations fail-closed without false positives on inert expansion-scoped single quotes.
    - Deduplicate multiline array `sh_vars` tracking across `summarize_script_actions()` and `scan_script_risks()`.
  - **Tests & `AGENTS.md` (`tests/test_shell_lex.py`, `tests/test_safety.py`, `AGENTS.md`):**
    - Add `tests/test_shell_lex.py` covering the unified scanner across top-level, `$(...)`, `"$(...)"`, `${...}`, arithmetic vs subshell double-paren contexts (including C-style `for (( ... ))`, `arr=(case in)`, multiline quotes/subshells, barrier-scoped quote inheritance and closer recovery, linear-time deep nesting `< 50 ms` at depth `>= 25`, `_iter_logical_lines()`, and `depth == 0` `instrument_script_for_progress()`).
    - Simplify `tests/test_safety.py` to test direct `python -c` AST analysis, fail-closed `RISK_RULES` detection on dynamic/interpolated `python -c` and `env -S` invocations, and shared multiline array `sh_vars` resolution.
    - Document the unified `src/shell_lex.py` lexer and the static `src/safety.py` triage vs OS `src/sandbox.py` enforcement boundary in `AGENTS.md`.
- Acceptance criteria:
  - `src/shell_lex.py` and `src/safety.py` cut over `1,100` lines of accidental parser/decoder complexity relative to the ~4,962-line monolith, sharing a single pure Bash quote/compound state machine with zero duplicated quote/compound tokenizers, zero `env -S` sub-shell interpreter, and zero synthetic Python AST-patching lexer.
  - Cleanly parseable `python`/`python3` heredocs and direct/env-prefixed/chained `-c` literals undergo `_analyze_python_ast()` without false positives on inert Python strings, while dynamic/interpolated `-c` arguments, nested command substitutions, and `env -S` wrappers trigger `RISK_RULES` fail-closed.
  - `AGENTS.md` records the unified lexer and static-vs-sandbox boundary invariants, and `bash -n install.sh`, `python3 build.py && python3 build.py --check`, and `python3 -m unittest discover -s tests` pass.

- Review (`fd3cfcb` — changes requested):
  - **Delivered & verified:** `src/shell_lex.py` (2,114 lines) and `src/safety.py` (1,710 lines) total 3,824 lines (down from ~4,962 lines); `build.py` places `shell_lex.py` between `sandbox.py` and `safety.py`; `bash -n install.sh`, `python3 build.py --check`, and `todo --check` pass.
  - **To fix:**
    1. **Bash 3.2 syntax failure in `tests/test_shell_lex.py` (`test_unified_compound_parity_across_top_level_cmdsub_and_dq_cmdsub`, lines 753 and 777):** The `case_arms` subtest uses Bash 4.0+ fall-through operators `;&` and `;;&` and asserts `check_script_syntax(inst, self.tmp)` passes. On macOS system Bash (`GNU bash, version 3.2.57`), `bash -n` rejects `;&` and `;;&`, causing 4 test failures (`top_level`, `unquoted_cmdsub`, `dq_cmdsub`, `arith_cmdsub`). Separate Bash 4+ `;&`/`;;&` lexer/scanner assertions from the `check_script_syntax()` check (or use Bash 3.2-compatible `;;` arms for `check_script_syntax()`), and verify `bash -n install.sh`, `python3 build.py && python3 build.py --check`, and `python3 -m unittest discover -s tests` pass.

---

### ❌ [CANCELED] B46: Scan Python AST risks on env-prefixed and env-wrapped python -c commands

> - **Depends on:** `F136`
> - **Note:** 2026-12-23, Folded into F136 under simplified direct-AST + fail-closed RISK_RULES static scanner boundary

- Bump: `PATCH`
- Affected files/symbols: `src/safety.py` (`scan_script_risks()`), `tests/test_safety.py`.
- Extend `scan_script_risks()` so Python AST analysis (`_analyze_python_ast()`) and shell `RISK_RULES` both apply to env-prefixed, `env`-wrapped, and chained `python -c` / `python3 -c` commands:
  - Detect `python -c` / `python3 -c` invocations preceded by inline environment assignments (`NAME=VALUE`, `NAME+=VALUE`, including `\`-continued prefixes), `env` / `/usr/bin/env` wrappers (including self-contained `env -S` / `--split-string` strings), or chained shell operators (`;`, `&&`, `||`, `|`, subshells/groups), across single-line and multiline `'...'` and `"..."` arguments (including `\"`-escaped code and commands followed by trailing redirections or arguments).
  - Keep shell `RISK_RULES` active on the surrounding statement (env-prefix secrets such as `KEY_FILE=~/.ssh/id_rsa`, embedded double-quoted command substitutions, and trailing redirections/pipes) without duplicating findings already reported by `_analyze_python_ast()` on double-quoted `-c "..."` code.
- Non-goals (static pre-execution scanner boundary; enforced by runtime `sandbox`):
  - Shell flag obfuscation or unconventional flag quoting (such as ANSI-C quoted flags `$'-c'` or quoted attached flag+code tokens `"-c..."`, `"-Bc..."`, `'-c...'`), splitting a single option and its argument across an `env -S` / `--split-string` boundary and outer shell tokens (such as `env -S "FOO=1 python3 -c" '...'` or `env -S "-i -u" VAR ...`), and indirect command invocation via shell variables.
- Acceptance criteria:
  - `scan_script_risks()` flags Python AST risks (`fs-destructive`, `remote-exec`, `net-write`) on canonical, unobfuscated bare, env-prefixed, `env`-wrapped (including self-contained `env -S "..."`), and chained `python -c` / `python3 -c` commands across single-line and multiline `'...'` / `"..."` forms without swallowing subsequent lines when trailing redirections or arguments follow the closing quote.
  - Surrounding shell risks and Python AST risks on the same statement are both reported (never masking out `$(...)` or backtick command substitutions at any expansion nesting depth), with no duplicate findings on double-quoted `-c "..."` bodies.
  - Covered by unit tests in `tests/test_safety.py`, and `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

- Review (`c39dc02` — changes requested):
  - **Delivered & verified:** `_extract_py_dash_c_from_shell()` and `_decode_py_dash_c_token()` in `src/safety.py` extract single-line and multiline `'...'`, `"..."`, and ANSI-C `python`/`python3` `-c` arguments across unquoted inline env prefixes (`NAME=VAL`, `NAME+=VAL`, `\`-continuations), basic `env`/`/usr/bin/env` flags, `;`/`&&`/`||`/`|` chains, subshells, brace groups, and command substitutions; mask parsed `-c` bodies from duplicate shell `RISK_RULES` matches while preserving trailing redirections and subsequent lines; extend `remote-exec` pipe matching for env prefixes/wrappers; and pass `python3 build.py --check` and all 373 unit tests.
  - **To fix:**
    1. **Heredoc detection regression after parameter/arithmetic expansions (`src/safety.py`, `_find_unquoted_heredoc()`):** When `${...}` or `$((...))` appears unquoted or inside double quotes before a heredoc operator (`FOO=${BAR:-x} python3 - <<'PY'`, `FOO="${BAR}" python3 - <<'PY'`, `DIR=${TMPDIR:-/tmp} cat <<'EOF'`), `_find_unquoted_heredoc()` falls through to `_scan_quote_stack(line, i, stack, stop_when_empty=False)` and `else: break` (`src/safety.py:1126-1130`), aborting heredoc detection for the rest of the line (skipping `_analyze_python_ast()` on Python heredocs and scanning inert `cat <<'EOF'` bodies as live shell lines). Advance past the active `${...}` / `$((...))` frame and resume scanning the remainder of the line so unquoted `<<` / `<<-` operators after expansions are detected.
    2. **Missing CPython short flags `-B` and `-I` (and `-R`) (`src/safety.py`, `_PY_SHORT_FLAGS_RE`, `_PY_SHORT_DASH_C_RE`, `_PY_ATTACHED_DASH_C_RE`, `_find_unquoted_heredoc()`):** `src/safety.py:1039` and `src/safety.py:3181-3183` hardcode `[ubEiOqsSvdbPtx]` (duplicating `b` while omitting uppercase `B`, `I`, and `R`). Bare and env-prefixed/wrapped invocations such as `python3 -B -c '...'`, `python3 -I -c '...'`, `FOO=1 python3 -Bc '...'`, and `FOO=1 python3 -Ic '...'` fail to extract `-c` and return `[]` findings (regressing bare `python3 -B -c` / `python3 -I -c` relative to `PY_DASH_C_START_RE`). Include all valid CPython non-argument short flags (`B`, `I`, `R`) across the flag and attached-`-c` patterns.
    3. **Quote-context-unaware shell expansion fallback in `-c` decoding (`src/safety.py`, `_decode_py_dash_c_token()`):** `_decode_py_dash_c_token()` unconditionally replaces every shell expansion in `ast_parts` with `'"_sh_"' + nl_pad` regardless of surrounding Python string-quote state. When an expansion sits inside an already-open Python string literal (`FOO=1 python3 -c "import subprocess; p = \"$(dirname "$TARGET")\"; subprocess.run(['id'])"`, `p = \"${TARGET:-"default"}\"`, `FOO=1 python3 -c "import subprocess; x = $A; d = \"$B\"; subprocess.run(['id'])"`, POSIX quote concatenation `FOO=1 python3 -c 'import subprocess; x = '"$COUNT"'; p = "'"$DIR"'"; subprocess.run(["id"])'`, or multiline `$(...)` inside a single-line Python `'...'`/`"..."` literal), both `py_code` and `fallback_code` fail `ast.parse()` with `SyntaxError`, skipping `_analyze_python_ast()` and returning `[]`. Track Python single/double/triple-quote context while building `fallback_code` (emitting safe in-string text without unescaped quotes or raw newlines inside single-line Python strings, and `"_sh_"` outside Python strings) so `ast.parse()` succeeds.
    4. **Quoted `NAME=VALUE` operands and `-S` / `--split-string` on `env` wrappers (`src/safety.py`, `_extract_py_dash_c_from_shell()`):** In `env_mode` (`src/safety.py:3514-3545`), quoted assignment arguments passed to `env` / `/usr/bin/env` (`env "PYTHONPATH=src" python3 -c '...'`, `env 'FOO=bar baz' python3 -c '...'`) do not match `_ASSIGN_HEAD_RE.match(tok_raw)` and drop `cmd_pos = False`, and `-S` / `--split-string` (`env -S PYTHONPATH=src python3 -c '...'`, `env -S "FOO=1 python3 -c '...'"`, `env --split-string=...`) are rejected as unknown options. Recognize `_ASSIGN_HEAD_RE` on unquoted `tok_val` inside `env_mode` (closing `env_opts_open` after assignment operands) and support `env -S` / `--split-string`.
    5. **One-line `for` loop and `cd` command-substitution early-`continue` bypasses (`src/safety.py`, `FOR_LOOP_RE`, `_parse_standalone_cd_target()`, `scan_script_risks()`):** `FOR_LOOP_RE` (`src/safety.py:125`) matches entire single-line `for d in a b; do FOO=1 python3 -c '...'; done` statements and command-substituted headers `for x in $(FOO=1 python3 -c '...'); do`, hitting `continue` at `src/safety.py:3848` before `_extract_py_dash_c_from_shell()` and `RISK_RULES`; similarly, `_parse_standalone_cd_target()` (`src/safety.py:3757-3771`) accepts `cd "$(FOO=1 python3 -c '...')"` and hits `continue` at `src/safety.py:3871`. Restrict early `continue` on `for` headers and standalone `cd` to pure headers/targets without trailing loop-body commands or embedded command substitutions.
    6. **Double-quoted backtick masking corrupts outer quote parity (`src/safety.py`, `_scan_embedded_cmd_subs_in_token()`):** When `in_dq` is `True` (`src/safety.py:3394-3400`), `sub_masked` from `_unescape_bash_dq_python()` is spliced directly back into the outer double-quoted token without re-escaping `"` (and `inner_s + off` adds an unescaped-string offset to a raw-string index), breaking outer quote parity on `` `...\"...` `` inside `"..."` (e.g. `` OUT="`FOO=\"it's\" python3 -c '...'`"; echo 'rm -rf /tmp/safe_sq' `` falsely flags `fs-destructive` on the trailing single-quoted `echo`). Re-escape double-quote-sensitive characters when splicing `sub_masked` back inside `in_dq` and add unit tests in `tests/test_safety.py` covering items 1-6, verifying `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

- Review (`13ad1e5` — changes requested):
  - **Delivered & verified:** `13ad1e5` fixes heredoc detection after unquoted and double-quoted `${...}` and `$((...))` expansions in `_find_unquoted_heredoc()`; adds CPython `-B`, `-I`, and `-R` short flags (`_PY_NONARG_FLAG_CHARS`); tracks Python single-, double-, and triple-quote plus comment lexical state (`_advance_py_lex_state()`) when constructing `fallback_code` in `_decode_py_dash_c_token()`; supports quoted `NAME=VALUE` operands and self-contained `env -S` / `--split-string` strings in `_extract_py_dash_c_from_shell()`; restricts early `continue` on pure `for` headers (`_parse_pure_for_header()`) and standalone `cd` (`_parse_standalone_cd_target()`); re-escapes double-quoted backtick edits with raw offset mapping (`_unescape_bash_dq_with_map()`, `_escape_bash_dq_backtick()`); and passes `python3 build.py --check` and all 374 unit tests in `tests/test_safety.py`.
  - **To fix:**
    1. **Command substitutions inside `${...}` and `$((...))` in `-c` arguments are dropped and masked out (`src/safety.py`, `_decode_py_dash_c_token()`, `_handle_dash_c_code_span()`):** At `src/safety.py:3367-3371` and `3407-3411`, `_decode_py_dash_c_token()` skips `${...}` and `$((...))` via `_skip_shell_atom()` without collecting inner `$(...)` or backtick command substitutions into `cmd_subs`, and `_handle_dash_c_code_span()` (`src/safety.py:3716-3725`) replaces the entire `-c` argument with `""` when `cmd_subs` is empty. Valid Bash commands such as `python3 -c "print('${FOO:-$(rm -rf /tmp/x)}')"`, `FOO=1 python3 -c 'x = '${FOO:-$(rm -rf /tmp/x)}'; print(x)'`, `FOO=1 python3 -c "print('${FOO:-$(BAR=1 python3 -c 'import subprocess; subprocess.run([\"id\"])')}')"`, and `python3 -c "print($(( 1 + $(rm -rf /tmp/x; echo 1) )))"` return `[]` findings (silencing both shell `RISK_RULES` and nested Python AST analysis). Extract embedded `$(...)` and backtick command substitutions from `${...}` and `$((...))` expansions inside `-c` tokens so both nested `python -c` AST risks and surrounding shell risks are reported without duplicate AST findings.
    2. **Flat `in_dq` toggling corrupts quote parity across nested `"${...}"` double quotes (`src/safety.py`, `_has_shell_cmd_sub()`, `_scan_embedded_cmd_subs_in_token()`):** Both `_has_shell_cmd_sub()` (`src/safety.py:3469-3486`) and `_scan_embedded_cmd_subs_in_token()` (`src/safety.py:3509-3527`) toggle a single boolean `in_dq = not in_dq` on `"` without descending into `${...}` parameter-expansion frames. On valid Bash tokens with nested double quotes and an apostrophe inside `"${...}"` — such as `cd "${DIR:-"it's $(FOO=1 python3 -c 'import shutil; shutil.rmtree(\"/tmp/x\")')"}"`, `for x in "${ITEMS:-"it's $(FOO=1 python3 -c 'import shutil; shutil.rmtree(\"/tmp/x\")')"}"; do`, `echo "${MSG:-"it's $(FOO=1 python3 -c 'import subprocess; subprocess.run([\"id\"])')"}"`, and `echo "${MSG:-"'"}$(FOO=1 python3 -c 'import subprocess; subprocess.run(["id"])')"` — the inner opening `"` flips `in_dq` to `False` and `'` jumps past `$(...)`, re-opening the `cd`/`for` early-`continue` bypass and missing embedded `python -c` invocations (`[]` findings). Track `${...}` nesting and inner quote frames properly in `_has_shell_cmd_sub()` and `_scan_embedded_cmd_subs_in_token()`.
    3. **`_find_unquoted_heredoc()` leaks `span_start` and mis-tracks subshells across `"$(...)"` before heredocs (`src/safety.py`, `_find_unquoted_heredoc()`):** Closing `)` on a command-substitution frame at `src/safety.py:1080-1083` pops `stack` without flushing `unquoted_spans` and resetting `span_start = None` (unlike backticks at `src/safety.py:1046-1049`), while `src/safety.py:1113` treats `"$(("` unconditionally as arithmetic even on subshell command substitutions such as `FOO="$((echo "hi"); echo "bye")" python3 - <<'PY'` (and `_in_cmd_context()` at `src/safety.py:1022-1085` never pushes nested `(` subshells). Double-quoted text after `)` therefore leaks into `last_clause`: `FOO="$(echo x) python3 - " sh <<'EOF'` misclassifies `sh <<'EOF'` as `is_py = True` and misses `rm -rf` in the shell heredoc; `FOO="$(echo x) sh" cat <<'EOF'` sets `sh_scan_body = True` and falsely flags inert `cat` heredoc text; and `FOO="$((echo "hi"); echo "bye")" python3 - <<'PY'` aborts heredoc detection (`[]` findings). Flush `span_start` when leaving command context and handle subshells inside `"$(...)"` so heredoc detection and `is_py`/`last_clause` classification inspect only unquoted command text, and add unit tests in `tests/test_safety.py` covering items 1-3, verifying `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

- Review (`0dbe217` — changes requested):
  - **Delivered & verified:** `0dbe217` extracts embedded `$(...)` and backtick command substitutions from `${...}` and `$((...))` inside `python`/`python3` `-c` arguments (`_iter_shell_cmd_subs()`, `_decode_py_dash_c_token()`, `_handle_dash_c_code_span()`); tracks nested quote and `${...}` frames in `_has_shell_cmd_sub()`, `_scan_embedded_cmd_subs_in_token()`, `_strip_single_quoted_literals()`, and `_consume_pure_assign_rhs()`; isolates command-substitution and subshell spans via `spans_stack` in `_find_unquoted_heredoc()`; and passes `python3 build.py --check` and all 375 unit tests.
  - **To fix:**
    1. **Unscoped `'"' in stack` leaks double-quote mode across command-substitution boundaries (`src/safety.py`, `_scan_quote_stack()`, `_find_unquoted_heredoc()`):** At `src/safety.py:873` (`sq_in_dq=('"' in stack)`) and `src/safety.py:1429` (`in_outer_dq = '"' in stack`), scanning the entire `stack` for `'"'` ignores intervening command-substitution and compound frames (`$(`, `(`, backticks, `((:`, `arr:`, `case:`), even though Bash opens a fresh unquoted command context inside `$(...)` and backticks (while preserving outer `"` across `${...}` and `$((...))`). On valid Bash commands containing unquoted `${...}` inside `"$(...)"` or double-quoted backticks — such as `X="$(echo ${FOO:-$'it\'s'})" python3 -c 'import shutil; shutil.rmtree("/tmp/x")'`, `X=${A:-"$(echo ${B:-$'it\'s'})"} python3 -c 'import shutil; shutil.rmtree("/tmp/x")'`, multiline `X="$(echo ${FOO:-$'it\'s'})"` followed by `python3 -c "import subprocess; subprocess.run([\"id\"])"`, `X="$(echo ${FOO:-$'it\'s'})" python3 - <<'PY'`, double-quoted backticks before `python3 - <<'PY'`, and single-quoted literals containing literal backticks, `$(`, or `${` inside `"$(echo ${FOO:-'...'})"` — `$'...'` and `'...'` are misclassified as `sq_dq`, leaving an unclosed frame on `stack` that swallows the rest of the line, Python heredoc, or subsequent lines (`[]` findings). Scope outer-double-quote inheritance on `stack` so it stops at the nearest enclosing command-substitution/compound barrier while continuing to inherit `"` / `sq_dq` across `${...}` and `$((...))`.
    2. **Exponential `O(2^N)` re-scanning in `_is_subshell_cmd_sub()` on nested `$((` expressions (`src/safety.py`, `_is_subshell_cmd_sub()`, `_scan_quote_stack()`, `_scan_bash_compound_tokens()`):** When `_is_subshell_cmd_sub(s, pos)` (`src/safety.py:626-696`) encounters a nested `$((` at `j` (`src/safety.py:665-675`), it calls `_is_subshell_cmd_sub(s, j)` and then calls `_scan_quote_stack()` or `_scan_bash_compound_tokens()` on `s[j:]`, which re-invokes `_is_subshell_cmd_sub()` on every inner `$((` span. Runtime doubles with each nesting level (`4.8 ms` at depth 8 -> `80.9 ms` at depth 12 -> `268.7 ms` at depth 14 -> `508 s` at depth 25 on a ~135-byte `echo $((...))` line), hanging `scan_script_risks()` and `run --plan`. Eliminate redundant nested `$((` rescanning so deeply nested `$((...))` arithmetic and `$((cmd1); cmd2)` subshell expressions scan in linear time (`< 50 ms` at depth `>= 25`), and add unit tests in `tests/test_safety.py` covering items 1-2, verifying `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

- Review (`00fd37c` — changes requested):
  - **Delivered & verified:** `00fd37c` scopes outer double-quote stack inheritance via `_has_enclosing_dq()` to stop at `$(...)`, backtick, and compound barriers while preserving inheritance across `${...}` and `$((...))`; memoizes `$((` span classification in `_scan_dollar_double_paren()` (`_DDP_CACHE`) with slice-free token scanning (`_consume_shell_token_end()`, `_extract_py_dash_c_from_shell(line, start, end)`) so depth-30 nested `$((...))` and `$((cmd1); cmd2)` expressions scan in `< 50 ms`; and passes `python3 build.py --check` and all 376 unit tests.
  - **To fix:**
    1. **Nested subshells starting with `((` are misclassified as `(( ... ))` arithmetic commands (`src/safety.py`, `_extract_py_dash_c_from_shell()`, `_scan_quote_stack()`, `_scan_bash_compound_tokens()`, `_find_unquoted_heredoc()`):** Unlike `$((`, which disambiguates `$(( arith ))` from `$((cmd1); cmd2)` via `_scan_dollar_double_paren()`, bare `((` at `src/safety.py:4414`, `1161`, `1402`, and `3353` unconditionally pushes `"((:0"` (which ignores single quotes via `allow_sq=False` and only closes on `))`). On valid Bash nested subshells `( (...) ... )` written without whitespace between the opening parentheses, direct `python`/`python3 -c` invocations, inline env-prefix command substitutions, `-c` arguments, and trailing heredocs fail: `((python3 -c 'import subprocess; subprocess.run(["id"])'); echo ok)`, `((FOO=1 python3 -c 'import subprocess; subprocess.run(["id"])'); echo ok)`, `((echo 1) && FOO=1 python3 -c 'import urllib.request; urllib.request.urlopen("https://example.com")')`, `FOO=$( ((echo 1); echo 2) ) python3 -c 'import subprocess; subprocess.run(["id"])'`, `FOO="$( ((echo 1); echo 2) )" python3 -c 'import subprocess; subprocess.run(["id"])'`, `FOO=1 python3 -c "import urllib.request; x = '$( ((printf 1); printf 2) )'; urllib.request.urlopen('https://example.com')"`, and `X="$( ((echo 'a"b'); echo 2) )"` followed by `FOO=1 python3 -c '...'` all return `[]` findings, while `((echo hi); echo ok) && python3 - <<'PY'` misses Python heredoc AST risks (`[]`) and `((echo hi); echo ok) && cat <<'EOF'` falsely scans inert `cat` heredoc lines as shell code. Disambiguate `((` nested subshells from `(( ... ))` arithmetic commands across shell/compound/quote/heredoc scanning (keeping nested `((` classification linear-time on deeply nested expressions just like `$((`).
    2. **Multiline `"$((..."` subshell command substitutions containing `'...'` or `$'...'` corrupt `quote_state` via `$((:0` (`src/safety.py`, `_scan_dollar_double_paren()`, `_scan_quote_stack()`):** When `_advance_quote_state()` scans an opening physical line with an unclosed `"$((..."` subshell (`_iter_logical_lines()`), `_scan_dollar_double_paren()` reaches end-of-line before the matching `)` and returns `(False, n, False)` (`src/safety.py:746`), causing `_scan_quote_stack()` (`src/safety.py:796-804`, `873-882`) to push `$((:0` and scan the remainder of that line with `allow_sq=False` (`src/safety.py:900`). Any single-quoted or ANSI-C-quoted literal containing `"` on the opening line of a multiline subshell — such as `X="$((echo 'a"b'\necho 2); echo 3)"` or `X="$((echo $'it\'s "unclosed'\necho 2); echo 3)"` — opens a bogus `"` frame on `stack` that leaves `('"', '$((:0')` stuck open after line 2, gluing subsequent lines into the logical line: a following `python3 - <<'PY'` with `urllib.request.urlopen(...)` or `subprocess.run(...)` returns `[]`, a following `cat <<'EOF'` with `rm -rf` produces a false-positive `fs-destructive` finding, and a following standalone `cd /tmp/sub_target` loses directory tracking on subsequent `python3 -c` findings. Handle `'...'` and `$'...'` quotes cleanly across unclosed multiline `$((` scans without breaking valid `$(( ... ))` arithmetic, and add unit tests in `tests/test_safety.py` covering items 1-2, verifying `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

---

### ❌ [CANCELED] F138: Instrument unredirected linear compound bodies for step progress markers

> - **Depends on:** `F136 -> B46`
> - **Note:** 2026-12-23, Keep progress marker injection strictly at top-level depth 0; injecting printf inside compound bodies is fragile across exit codes, pipelines, and redirections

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

### ✅ [DONE] F139: Raise inline Stats yellow-to-red token color threshold from 30k to 50k

> - **Depends on:** `F135`, `F137 -> B44 -> B45`
> - **Note:** 2026-12-22, Verified 50k yellow-to-red inline Stats token color threshold (_STATS_TOK_MID_MAX = 50_000), preserved LARGE_OUTPUT_WARN_BYTES, Parts, bright=True, and NO_COLOR/non-TTY invariants, and passed 372 unit tests and build check.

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

### ✅ [DONE] B45: Show executed command first in Script summaries for inline env assignments and env wrappers

> - **Depends on:** `F137 -> B44`
> - **Note:** 2026-12-22, verified quote-aware leading env/wrapper splitting, unquoted parameter expansions, numeric/named FD redirection guards, *_CWD continuations/unsets, env -u identifier validation, core-command summary tags, and 372 passing unit tests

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

### ✅ [DONE] B44: Fix NOT RUN clipboard handoff, multiline box wrapping, and --fix backslash-anchor diagnostics

> - **Depends on:** `F137`
> - **Note:** 2026-12-22, verified a3f30c1: single-card NOT RUN clipboard handoff with optional r(epair) in cmd_fix and resolvable-session cmd_run_reply split_err routing, embedded newline splitting across inline box rendering and line-by-line anchor previews, and --fix backslash-collapse guard with raw-string hints

- Bump: `PATCH`
- Affected files/symbols: `src/ui.py` (`_render_block()`, `_wrap_box_line()`, `_clipboard_prompt_line()`, `format_clipboard_box()`), `src/fix.py` (`_propose_anchor_repair()`, `_is_backslash_escape_mismatch()`, `_fix_anchor_hints()`, `cmd_fix()`), `src/ui_prompt.py` (`read_clipboard_key()`, `offer_clipboard_copy()`), `src/reply.py` (`cmd_run_reply()`), `tests/test_ui.py`, `tests/test_fix.py`, `tests/test_reply.py`.
- Fix three bugs in `NOT RUN` and `--fix` interactive anchor handling:
  1. **Multiline string splitting in inline boxes & anchor diff previews (`src/ui.py`, `src/fix.py`)**:
     - Split embedded `\n` across `content_lines` and `prompt_line` in `_render_block()` (and guard `_wrap_box_line()` so `\n` is never kept as a zero-width whitespace token inside a single wrapped row), ensuring every rendered line carries the left `│ ` border and accurate display-width wrapping.
     - Format multiline anchor diff previews line-by-line (`- <line>` for each line of `old` and `+ <line>` for each line of `window`) instead of embedding raw `\n` inside single strings.
  2. **Backslash-unescaping mismatch guard & raw-string hints (`src/fix.py`)**:
     - Detect when a missing `--fix` anchor `old` differs from the target script or closest match `window` due to collapsed backslashes (`\\` -> `\`, e.g. non-raw `'...\\/...'` in `RUN_FIX` patching a script containing literal `\\/`): suppress anchor auto-repair so `cmd_fix()` never patches `old` alone while leaving `new` with unescaped single backslashes, and emit an explicit `Hint:` in `_fix_anchor_hints()` to use raw Python string literals (`r'...'` / `r'''...'''`) for both `old` and `new` in `RUN_FIX`.
  3. **Unified single-card `NOT RUN` clipboard handoff (`src/fix.py`, `src/ui_prompt.py`, `src/ui.py`, `src/reply.py`)**:
     - Replace the standalone `prompt_yes_no_box('NOT RUN', ...)` repair prompt (which defaulted `Enter` to `N -> ✗ Canceled by user.` and exited `2` without calling `offer_clipboard_copy()`) with the standard `NOT RUN` clipboard flow: persist `<step>/out`, `<step>/fix.py`, and `meta.json` (`outcome: 'not-run'`) and call `offer_clipboard_copy()` so `clipboard=auto` copies immediately and interactive `clipboard=prompt` copies `<step>/out` on `Enter`/`y` by default while exposing an optional `r(epair)` key (`[Y/n/p(rompt)/r(epair)] · i(nfo):`) when an unambiguous, non-backslash-collapsed closest match exists (selecting `r` cleans up the `not-run` artifacts and re-runs `cmd_fix` with the repaired anchor).
     - In `cmd_run_reply()`, when `_reassemble_split_payload_with_meta()` returns `split_err` (such as an unclosed `RUN_BLOCK` or `RUN_FIX` heredoc) and a target session can be resolved, route the error through `not_run_exit()` on the target/next step instead of printing only to `stderr`, persisting and offering clipboard copy on the first `run -rc` invocation.
- Acceptance criteria:
  - `_render_block()` and `_wrap_box_line()` never emit unprefixed continuation lines when input strings contain `\n`, and multiline anchor previews prefix every line with `- ` / `+ ` inside the left border.
  - Backslash-collapsed `--fix` anchors (`\/` vs `\\/`) never offer `old`-only auto-repair and emit a dedicated raw-string (`r'...'` / `r'''...'''`) hint in `<step>/out`.
  - Every `NOT RUN` outcome in `cmd_fix()` and resolvable-session `cmd_run_reply()` passes through `offer_clipboard_copy()` (`clipboard=auto` copies immediately; `clipboard=prompt` copies on `Enter`/`y` and supports `r(epair)` when safe).
  - Covered by unit tests in `tests/test_ui.py`, `tests/test_fix.py`, and `tests/test_reply.py`, and `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass.

---

### ✅ [DONE] F137: Extract secret scanning, OS sandbox builder, and --fix AST validator from safety.py

> - **Depends on:** `B38`, `F135`
> - **Note:** 2026-12-22, verified b6a17f1: secret scanning, scrub_child_env, and OS sandbox builder extracted into src/sandbox.py; --fix AST validation and SAFE_FIX_BUILTINS moved into src/fix.py; 366 tests pass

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

### ✅ [DONE] F135: Color-grade bold token counts in inline card Stats rows

> - **Depends on:** `F131`, `B40`, `B41`, `B42 -> B43`
> - **Note:** 2026-12-22, Verified inline card Stats: bold color-graded token spans across thresholds and wraps, removal of whole-row large-output bolding, bright=True invariance, and unit test coverage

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

### ✅ [DONE] B43: Clamp non-interactive NOT RUN and SYNTAX ERROR card headers to card width

> - **Depends on:** `B42`
> - **Note:** 2026-12-22, Verified non-interactive NOT RUN and SYNTAX ERROR inline card header clamping via card_cols() max_width and TestRunner path/height parity regression tests.

- Bump: `PATCH`
- Clamp non-interactive `NOT RUN` and `SYNTAX ERROR` inline card headers in `src/runner.py`:
  - Pass `title_kind="NOT RUN"` / `title_kind="SYNTAX ERROR"` and `max_width=max(24, card_cols() - 2)` to `build_box_body_lines(...)` in the non-interactive `NOT RUN` (`src/runner.py:240-242`) and `SYNTAX ERROR` (`src/runner.py:865-867`) branches, matching `format_clipboard_box()` (`src/ui.py:1505-1520`) and `render_start_session_card()` (`src/bundle.py:313-322`) so `format_session_header_lines()` clamps `Workdir:`, `Script:`, and `Output:` rows to at most 2 wrapped card rows ending with `…`.
  - Add regression tests in `TestRunner` (`tests/test_runner.py`) verifying that non-interactive `NOT RUN` and `SYNTAX ERROR` cards clamp >2-row `Workdir:` and `Output:` / `Script:` paths to 2 rows with `…` within `card_cols()` and stay within the 24-row inline card height budget.
- Acceptance criteria:
  - Non-interactive `NOT RUN` and `SYNTAX ERROR` cards clamp long header and detail paths to 2 wrapped rows with `…`, matching interactive `format_clipboard_box()` card rendering.
  - `bash -n install.sh`, `python3 build.py && python3 build.py --check`, and `python3 -m unittest discover -s tests` pass.

---

### ✅ [DONE] B42: Close urllib.error.HTTPError in fetch_remote_script on --update HTTP failures

> - **Note:** 2026-12-22, Verified lazy urllib.error import, HTTPError stream closure in fetch_remote_script(), and offline HTTP 4xx/5xx ResourceWarning regression tests in TestCli.

- Bump: `PATCH`
- Close `urllib.error.HTTPError` response streams in `fetch_remote_script()` (`src/cli.py:14-30`):
  - Lazy-import `urllib.error` alongside `urllib.request` inside `fetch_remote_script()` (keeping `urllib.*` out of `src/header.py` so `TestCli.test_help_and_version`'s lazy-import check passes), catch `urllib.error.HTTPError` around `urllib.request.urlopen(req, timeout=15)`, and close the error stream via `try: exc.close() except Exception: pass` in a `finally:` block before re-raising (matching `_open_sse_request()` in `src/agent.py:1207-1208, 1217-1228`), so `cmd_check_update()` (`src/cli.py:33-45`) and `cmd_update()` (`src/cli.py:48-75`) never leak unclosed HTTP 4xx/5xx error streams or emit `ResourceWarning` on Python 3.14+/3.15.
  - Add offline HTTP 4xx/5xx regression coverage in `TestCli` (`tests/test_cli.py`, mocking `urllib.request.urlopen` following `test_http_error_wrapped_in_agent_api_error` in `tests/test_agent.py:808-840` across both non-`None` error streams and `fp=None`) for both `--update --check` and `--update`, asserting exit code `1`, `stderr` failure diagnostics, an untouched target binary on failed `--update`, deterministic `exc.close()` cleanup, and zero `ResourceWarning` warnings after `gc.collect()`.
- Acceptance criteria:
  - Failed `--update --check` and `--update` HTTP responses return exit code `1` with diagnostics on `stderr`, leave the installed binary untouched, and close the `HTTPError` stream without `ResourceWarning`.
  - `bash -n install.sh`, `python3 build.py && python3 build.py --check`, and `python3 -W error::ResourceWarning -m unittest discover -s tests` pass.

---

### ✅ [DONE] B41: Fix macOS CI test failures (TMPDIR paths, Bash 3.2 cmdsub comments) and HTTPError cleanup

> - **Note:** 2026-12-22, Verified macOS symlinked/long TMPDIR path bounding, START SESSION card clamping and KV continuation alignment, Bash 3.2 cmdsub comment compatibility, and HTTPError cleanup

- Bump: `PATCH`
- Resolve all 9 `macos-latest` unit test failures plus the Python 3.15 `HTTPError` `ResourceWarning`:
  1. **Canonical resolved `self.tmp` (`tests/helpers.py`)**: resolve `self.tmp = Path(tempfile.mkdtemp(prefix="rb_test_")).resolve()` in `RunBlockTestCase.setUp()` (`tests/helpers.py:106`) so `self.tmp` matches canonical `.resolve()` paths produced by `format_start_bundle()` (`src/bundle.py:30`) and `analyze_script()` on macOS (`/var` -> `/private/var`), fixing `test_headerless_body_fragments_and_session_loader_fallbacks_ignore_embedded_session_decoys` (`tests/test_bundle_plan.py:534`) and `test_info_plan_section_disambiguates_function_bodies_and_python_subitems` (`tests/test_ui_info.py:500`).
  2. **Wrapped inline closing status & clamped 80-col fullscreen toast assertions (`tests/test_bundle.py`, `tests/test_runner.py`, `tests/test_ui_prompt.py`)**: `_format_closing_status()` (`src/ui_prompt.py:208-213`) wraps `✓ Copied <path>[ + prompt.md] to clipboard.` across multiple `│ ...` rows at `card_cols(cols) - 2` (`68` columns), and `footer_line()` (`src/ui_layout.py:434-440`) clamps fullscreen toasts via `layout_fit()` to terminal `width` (`80` columns in `test_ui_prompt.py:464`). Update the assertions in `tests/test_bundle.py:239`, `tests/test_runner.py:140`, and `tests/test_ui_prompt.py:473, 932, 936, 1058` so inline card status checks unwrap `│ `-prefixed continuation rows and the `80`-column fullscreen toast check accounts for `layout_fit()` truncation on long `TMPDIR` paths.
  3. **2-row `Workdir:` wrapping vs `> 2`-row truncation in `START STEP` (`tests/test_ui.py`)**: in `test_visual_hierarchy_border_colors_and_block_plan_highlights` (`tests/test_ui.py:221-249`), size `other_dir` relative to `len(str(self.tmp))` so `"Workdir: <path>"` spans strictly 2 wrapped card rows (`70..120` display columns regardless of `TMPDIR` length) without hitting the `len(parts) > 2` `…` truncation in `_build_session_kv_lines()` (`src/ui.py`), and add a separate assertion covering `> 2`-row `Workdir:` truncation with `…`.
  4. **macOS `/bin/bash` 3.2 command-substitution `#` comment compatibility (`tests/test_safety.py`)**: in `test_double_quoted_cmdsub_case_backticks_and_comments` (`tests/test_safety.py:1189-1238`), macOS `/bin/bash` 3.2.57 fails `bash -n` with `syntax error near unexpected token ')'` when a `#` comment inside double-quoted command substitution contains unbalanced `)` and `"`. Keep the pure-Python quote/logical-line/summarizer/instrumentation assertions testing `)` and `"` inside command-substitution `#` comments unconditionally, while using a Bash-3.2-compatible script (or gating the Bash-4+-only comment syntax execution check on `BASH_VERSINFO[0] >= 4`) when invoking host `bash -n` (`check_script_syntax()`) and `bash -c`.
  5. **Close `urllib.error.HTTPError` wrapper (`src/agent.py`, `tests/test_agent.py`)**: close `exc` (`exc.close()` in a `finally:` block) after reading `exc.fp` in `src/agent.py:1217-1229` to eliminate `ResourceWarning: Implicitly cleaning up <HTTPError 401: 'Unauthorized'>` on Python 3.15, and assert zero `ResourceWarning` warnings in `test_http_error_wrapped_in_agent_api_error` (`tests/test_agent.py`).
- Acceptance criteria:
  - `bash -n install.sh`, `python3 build.py && python3 build.py --check`, and `python3 -W error::ResourceWarning -m unittest discover -s tests` pass cleanly, including when `TMPDIR` points to a 70+-character symlinked directory path.

- Review (6c81178 — changes requested):
  - Delivered & verified:
    - Canonical `self.tmp = Path(tempfile.mkdtemp(prefix="rb_test_")).resolve()` in `RunBlockTestCase.setUp()` (`tests/helpers.py:106`) and wrapped inline closing status helper `RunBlockTestCase._assert_inline_status()` (`tests/helpers.py:146-164`).
    - Wrapped inline closing status and `layout_fit()`-clamped fullscreen toast assertions in `tests/test_bundle.py:239`, `tests/test_runner.py:140`, `tests/test_ui_dialogue.py:158-160`, and `tests/test_ui_prompt.py:473-475, 937, 1059`, plus `> 2`-row `Workdir:` `…` truncation coverage in `tests/test_ui.py:262-273`.
    - Bash 3.2 command-substitution `#` comment compatibility in `test_double_quoted_cmdsub_case_backticks_and_comments` (`tests/test_safety.py:1226-1276`) while keeping pure-Python quote, logical-line, summarizer, and instrumentation assertions on unbalanced `)` and `"` comments unconditional.
    - `exc.close()` cleanup in `_open_sse_request()` (`src/agent.py:1224-1228`) and `ResourceWarning`-free verification for both non-empty and `None` error streams in `test_http_error_wrapped_in_agent_api_error` (`tests/test_agent.py:808-840`).
  - To fix:
    1. **`tests/test_ui.py` (`TestUi.test_visual_hierarchy_border_colors_and_block_plan_highlights`, lines `221-234`)**: `other_dir` is constructed under `self.tmp` in both branches, so when resolved `TMPDIR` is `>= 93` chars (`len(str(self.tmp)) >= 110`), `rem_len = max(1, 120 - base_w_cols - 1)` clamps to `1` and `len(f"Workdir: {other_dir}")` is `>= 121` (failing `self.assertLessEqual(..., 120)` at line `234` and hitting `…` truncation at `len(str(self.tmp)) >= 117`), violating Item 3's `70..120` display-column invariant regardless of `TMPDIR` length. Anchor or bound `other_dir` (with cleanup if outside `self.tmp`) so `f"Workdir: {other_dir}"` stays strictly within `70..120` display columns and 2 wrapped card rows across arbitrary `TMPDIR` lengths (`93..140+` chars).
    2. **`src/bundle.py` (`render_start_session_card`, lines `313-316`) & `tests/test_bundle_view.py` (`TestBundleView.test_bundle_diagnostics_details_view_and_cli`, lines `120-138`)**: unlike `format_clipboard_box()` (`src/ui.py:1497`), `render_start_session_card()` calls `build_box_body_lines(...)` without `max_width=max(24, card_cols() - 2)`, leaving `Bundle: <sessions>/s1/0` unclamped by `format_session_header_lines()` (`src/ui.py:1429-1431, 1836-1850`). When resolved `TMPDIR` is `>= 84` chars, `Bundle:` wraps onto a 3rd row in `format_info_box()`, pushing the 6th warning `[token_budget]` off the default 24-row inline card height budget (`│   ... +2 more`) and failing `self.assertIn("[token_budget]", r_start.stdout)` at `tests/test_bundle_view.py:138`. Pass consistent card width clamping in `render_start_session_card()` so `START SESSION` clamps header/extra rows to 2 lines like `format_clipboard_box()` and `test_bundle_diagnostics_details_view_and_cli` passes on `84..140+`-char symlinked `TMPDIR` paths.
    3. **`tests/test_ui_prompt.py` (`TestUiPrompt.test_end_not_run_syntax_error_headers_with_step_meta`, lines `150, 176-245`)**: `proj = self.tmp / "b10_proj"` aligned alongside 11-column `Component: ` has a 2-row inline card capacity of `2 * (68 - 11) = 114` path columns; when resolved `TMPDIR` is `>= 89` chars (`len(str(proj)) >= 115`), `format_session_header_lines()` (`src/ui.py:1845-1849`) truncates row 2 of `Workdir:` with `…`, failing `self.assertRegex(_unwrap_card(...), workdir_re)` at lines `187, 204, 213, 229, 245`. Bound the test `proj` path or match the 2-row clamped `Workdir:` rendering so all 5 card checks pass on `89..140+`-char symlinked `TMPDIR` paths, and verify `TMPDIR=<100+-char symlink> python3 -W error::ResourceWarning -m unittest discover -s tests` passes all 355 tests cleanly.

---

### ✅ [DONE] B40: Preserve vertical tree continuation bars across wrapped multi-line rows

> - **Depends on:** `B39`
> - **Note:** 2026-12-21, Verified vertical tree continuation bars and dim SGR styling across wrapped operation, box, and bundle table rows

- Bump: `PATCH`
- Fix missing vertical tree trunk connectors (`│` in UTF-8, `|` in ASCII fallback) on wrapped 2-line and multi-line tree rows across `src/ui.py` and `src/bundle_view.py`:
  - **Problem**: `_wrap_labeled_items()` in `src/ui.py` computes `sub_indent = " " * len(prefix)` for all items, replacing non-final child branch markers (`├─ ` / `|- `) with spaces on continuation rows (`wrapped[1:]`). When a non-final sub-operation wraps onto a second (or subsequent) line in inline `START STEP` (`format_safety_box()`, `max_lines=2`) or fullscreen `i(nfo)` / `Script` plan previews (`_format_info_plan_section()` in `src/ui_info.py`), the vertical trunk `│` (`|`) disappears between sibling `├─` / `└─` nodes. Direct tree-row wrapping in `_detect_box_hanging_indent()` / `_wrap_box_line()` (`src/ui.py`) and narrow bundle-table wrapping in `_render_bundle_table()` (`src/bundle_view.py`) likewise replace active tree connectors with spaces, and `_colorize_operation_lines()` / `_colorize_bundle_lines()` do not style continuation trunk bars with `_KEY_COLOR`.
  - **`_wrap_labeled_items()` (`src/ui.py`)**: when `sub_marker` is `"├─ "` or `"|- "` (`is_last_sub == False`), emit `"│  "` or `"|  "` in the `sub_marker` column of `sub_indent` across all continuation lines while keeping pure spaces for final children (`"└─ "` / `"\x60- "`) and non-tree items (`sub_marker == ""`).
  - **`_detect_box_hanging_indent()` & `_wrap_box_line()` (`src/ui.py`)**: for tree rows matched by `_BOX_TAG_ITEM_RE`, `_BOX_TREE_ITEM_RE`, or pre-wrapped continuation rows with leading `│` / `|` trunk columns, build `sub_indent` of matching display width by preserving existing `│` / `|` trunk columns, converting `├─` -> `│ ` and `|-` -> `| `, and converting `└─` / `"\x60- "` and non-tree prefix tokens (step numbers, `[tag]`, table metrics) to spaces (styling continuation bars with `_KEY_COLOR` only when the input line already carries ANSI SGR, and preserving narrow-width fallbacks when `max_width - indent_w < 8`).
  - **`_render_bundle_table()` (`src/bundle_view.py`)**: when a row carries a non-empty `tree_prefix` (`_tree_connector()`), preserve active ancestor `│  ` / `|  ` columns and convert `├─ ` -> `│  ` (`|- ` -> `|  `, `└─ ` / `"\x60- "` -> `"   "`) in the `tree_prefix` portion of `sub_indent` after blanking `cols_prefix` to spaces so wrapped `SOURCE` descriptions in `format_bundle_parts_lines()`, `START SESSION`, and `--bundle-plan` keep unbroken tree trunks.
  - **ANSI coloring (`src/ui.py`: `_colorize_operation_lines()`, `_colorize_bundle_lines()`)**: on wrapped continuation rows containing vertical tree trunk bars (`│` / `|`), style the trunk bar(s) with `_KEY_COLOR` (`\x1b[2m`) matching first-line `├─ ` / `└─ ` connectors, apply the tag's regular `body_col` (or `_colorize_python_op_rest()` for `[python]`) strictly to the continuation description text, preserve existing plain-space continuation coloring for non-tree rows, and emit zero ANSI codes when `_use_color()` is false (`NO_COLOR` or non-TTY).
- Acceptance criteria:
  - 2-line and multi-line `├─` (`|-`) child operations in `START STEP` (`format_safety_box()`) and `i(nfo)` (`_format_info_plan_section()`, `build_step_sections()`) render `│` (`|`) aligned beneath `├─` (`|-`) on every continuation line, while `└─` (`"\x60- "`) final children and top-level numbered steps indent continuation lines with spaces only.
  - Direct `_wrap_box_line()` wrapping of tree rows (including re-wrapping continuation rows and updating existing tree hanging-indent assertions in `tests/test_ui.py`) and narrow `format_bundle_parts_lines()` tree rows preserve active `│` (`|`) trunk columns across wrapped lines without exceeding `max_width`.
  - With color enabled, continuation `│` (`|`) bars render in `_KEY_COLOR` (`\x1b[2m`) without bleeding tag `body_col` onto the trunk or dropping tag tint on the continuation description; with `NO_COLOR=1` or non-TTY output, zero ANSI escapes are emitted.
  - Unit tests in `tests/test_ui.py` and `tests/test_bundle_plan.py` (or `tests/test_bundle_view.py`) cover 2-line and >2-line `├─` vs `└─` items, UTF-8 and ASCII fallback modes, ANSI coloring (`[read]`, `[write]`, `[python]`) and `NO_COLOR=1`, `_wrap_box_line()` tree wrapping, and narrow wrapped bundle tree rows, passing `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests`.

---

### ✅ [DONE] B39: Disambiguate unnumbered function-body operations in START STEP preview numbering

> - **Depends on:** `B38`
> - **Note:** 2026-12-21, Verified operation_items step/child classification, non-tree function-body rendering and directory grouping across START STEP and i(nfo), and unit test coverage (330224c)

- Bump: `PATCH`
- Disambiguate top-level step operations, Python AST child sub-items, and unnumbered shell function-body operations across `src/safety.py`, `src/ui.py`, and `src/ui_info.py`:
  - **Problem**: `summarize_script_actions()` in `src/safety.py` records both multi-path/external Python AST child items (`_emit_py_op()`) and shell function-body commands (`in_func=True` / `include_step=False`) in `operations` and `operation_groups` without entries in `operation_steps`. `_match_operation_step_numbers()`, `_group_operations_for_display()`, and `_wrap_labeled_items()` in `src/ui.py` match `operation_steps` greedily by `(tag, desc)` text alone and treat every `num is None` item (when `has_nums` is true) as a `├─ ` / `└─ ` (`|- ` / backtick-dash) tree child of the preceding step, allowing a function-body command to steal the step number of a matching top-level command below or render false tree connectors (even before step `1.` or merged into an unrelated preceding directory group).
  - **Explicit step linkage & item kind (`src/safety.py`)**: propagate explicit per-operation step linkage and child-sub-item classification from `summarize_script_actions()` / `analyze_script()` alongside `operations`, `operation_groups`, and `operation_steps` (preserving backward-compatible `run --plan` JSON fields `operations`, `operation_groups`, and `operation_steps`) so UI callers know exact step numbers and whether an unnumbered entry is a genuine AST child sub-item vs a standalone unnumbered function-body operation.
  - **Preview grouping & tree connector rendering (`src/ui.py`, `src/ui_info.py`)**: update `_match_operation_step_numbers()`, `_group_operations_for_display()`, `_wrap_labeled_items()`, `format_safety_box()`, and `_format_info_plan_section()` so step numbers bind strictly to the top-level operations that produced `operation_steps`, `├─ ` / `└─ ` tree connectors and parent-group merging apply strictly to genuine child sub-items (such as `[read]` / `[write]` AST items under `[python]`), and unnumbered shell function-body operations render at aligned non-tree indentation without stealing top-level step numbers or collapsing into unrelated preceding directory groups.
- Acceptance criteria:
  - Helper functions whose body commands share `(tag, desc)` with later top-level commands never steal top-level step numbers in inline `START STEP` (`format_safety_box()`) or fullscreen `i(nfo)` (`_format_info_plan_section()`).
  - Unnumbered shell function-body operations (defined before step `1.` or between numbered top-level steps, including across `cd` / external-repo `operation_groups`) render without `├─ ` / `└─ ` tree connectors and without merging into unrelated preceding directory buckets, while multi-file/external `[python]` AST `[read]` / `[write]` sub-items keep `├─ ` / `└─ ` tree rendering.
  - Unit tests in `tests/test_safety.py`, `tests/test_ui.py`, and `tests/test_ui_info.py` cover shared-`(tag, desc)` helper functions, leading and mid-script helper functions, `[python]` AST sub-items (top-level and inside functions), and multi-directory groups, passing `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests`.

---

- ✅ [DONE] B38: Skip shell function bodies and compound blocks in progress instrumentation — *2026-12-21, Verified array-literal compound depth tracking, double-quoted cmdsub case/backtick/comment lexing, += and multi-assign sh_vars resolution, post-run _pre_text filtering, and dead-symbol cleanup (4b48595)*
- ✅ [DONE] F106: Add model-order (system/user) view mode and interactive toggle to --bundle-plan and START SESSION info — *2026-12-20, verified: scope-ordered <session>/0 assembly with ===== Session ===== anchoring, clean-bundle streaming and headerless body decoy guards, --bundle-plan --order/--tree CLI, and Step 0 o(rder) live toggle with synchronized Part log and viewer navigation* · depends: `F102`, `F108`, `F126`, `B27 -> B31 -> B32 -> B37 -> B35 -> B33 -> B34 -> B36`
- ✅ [DONE] B36: Normalize inline progress command width, whitespace, and multiline span suffix — *2026-12-18, 7c1a8ff: verified inline progress whitespace collapsing, strict _hr_width display-width bounds, and multiline (... lines) truncation suffix* · depends: `B27 -> B31 -> B32 -> B37 -> B35 -> B33 -> B34`
- ✅ [DONE] F123: Add session archiving to run --clean (with --purge for deletion) and auto-archiving on session completion — *2026-12-18, Verified session archiving in --clean/--purge, auto_archive on completion and fullscreen TUI exit, in-memory --list [--archive] and --sandbox inspection, and transparent archive restoration (9b41248)* · depends: `F126`, `B27 -> B31 -> B32 -> B37 -> B35 -> B33 -> B34`
- ✅ [DONE] B33: Align test suite with Python rules: safe_repr override, postponed annotations, in-process CLI checks, and mirrored test files — *2026-12-18, Verified safe_repr short=True override, postponed annotations in src/header.py and tests, in-process CLI and build.py checks, unused import cleanup, and 27 mirrored test modules (320 tests passing)* · depends: `B27 -> B31 -> B32 -> B37 -> B35`
- ✅ [DONE] B34: Mark generated single-file run executable as -diff in .gitattributes — *2026-12-18, 2243d22: verified .gitattributes run -diff rule and isolated git diff/log/show unit tests* · depends: `B27 -> B31 -> B32 -> B37 -> B35 -> B33`
- ✅ [DONE] B35: Split src/reply.py and tests/test_reply.py into modular block parser and reply dispatch layers — *2026-12-18, 2924d69: verified AST split of src/reply_parse.py and src/reply.py with mirrored test_reply_parse.py and test_reply.py suites* · depends: `B27 -> B31 -> B32 -> B37`
- ✅ [DONE] B37: Preserve unfenced --fix target in normalize_api_tool_script and strip indented bullet prefixes in inline headers — *2026-12-18, 55e5ba5: verified unfenced --fix target preservation in normalize_api_tool_script and indented list-marker stripping in inline headers* · depends: `B27 -> B31 -> B32`
- ✅ [DONE] B32: Remove dead legacy symbols, redundant globals() lookups, duplicate redraw code, and non-English literals across src/ and tests/ — *2026-12-17, Verified dead symbol removal, direct function calls without globals(), redraw deduplication, API part classification reuse, and English-only literals* · depends: `B27 -> B31`
- ✅ [DONE] B31: Fix SESSION COMPLETED prompt arrow, SYNTAX ERROR/NOT RUN info dialogue, stale out.ansi on --retry, Python 3.9 --fix EOL hint, and embedded run rule/doc sync — *2026-12-17, Verified SESSION COMPLETED prompt arrow, SYNTAX ERROR/NOT RUN info dialogue, retry out.ansi cleanup, Python 3.9 --fix EOL hint, and embedded rule/doc sync* · depends: `B27`
- ✅ [DONE] B27: Recover run blocks prefixed by inline prose/backtick without matching inline or nested examples — *2026-12-17, verified: two-pass end-of-reply inline block fallback, Pass 1 column-0/DONE precedence, and removal of prose/shell quote lexer*
- ❌ [CANCELED] F103: Add proposed step state machine, safe autopilot, and supervisor-session CLI (run --step) — *2026-12-16, Superseded by standalone external terminal LLM agent client driving run over D9 --json contract* · depends: `F93`, `F101 -> F102 -> B20`, `L1 -> F104`, `B17`, `F128`, `B27 -> B31 -> B32 -> B33`
- ❌ [CANCELED] F134: Color-grade bold token counts in inline Stats rows, add fullscreen panel padding, and adopt muted green TUI palette — *2026-12-16, Superseded by standalone external fullscreen TUI client; built-in i(nfo) stays frozen as lightweight inspector* · depends: `F126`, `F131`, `B27 -> B31 -> B32 -> B33`
- ❌ [CANCELED] F127: Add in-panel Prompt editor, external editor handoff with Orig log tab (including Result editing), and mc-style SGR mouse support — *2026-12-16, Superseded by standalone external fullscreen TUI client over D9 --json contract* · depends: `F126 -> F134`, `B27 -> B31 -> B32 -> B33 -> F134`
- ❌ [CANCELED] F88: Integrate interactive TUI API agent loop, live awaiting_reply SSE streaming, and provider cache stats — *2026-12-16, Superseded by standalone external LLM agent and fullscreen TUI clients over D9 --json contract* · depends: `F103`, `F126 -> F127`
- ❌ [CANCELED] F129: Add embeddable session Terminal card (t) to fullscreen TUI ribbon — *2026-12-16, Superseded by standalone external fullscreen TUI client over D9 --json contract* · depends: `F126 -> F127`
- ❌ [CANCELED] D12: Design mc-style fullscreen session catalog and session browser — *2026-12-16, Superseded by standalone external fullscreen TUI client over D9 --json contract* · depends: `F127`, `F123`, `F129`
- ❌ [CANCELED] B26: Clarify in agents/run.md and run-api.md that terminal blocks stay active after DONE — *2026-12-15, Consolidated into B31* · depends: `B23 -> B27 -> B24`
- ❌ [CANCELED] B24: Detect Python 3.9 EOL syntax errors in --fix hint helper — *2026-12-15, Consolidated into B31* · depends: `B23 -> B27`
- ❌ [CANCELED] B23: Replace remaining non-English text and language tags in code, tests, and archive — *2026-12-15, Consolidated into B32*
- ✅ [DONE] F131: Bold Stats line in inline END STEP cards when output exceeds 100k chars — *2026-12-15, verified: LARGE_OUTPUT_WARN_BYTES in src/ui.py, bold Stats row on END STEP output > 100k bytes, and unit tests in tests/test_ui.py* · depends: `B28`
- ✅ [DONE] B28: Wrap inline card status lines to card width before closing bottom border — *2026-12-15, Verified inline card closing status wrapping to card_cols(term_cols) - 2 via _format_closing_status across offer_clipboard_copy, confirm_execution, and prompt_yes_no_box with terminal grid simulation tests.* · depends: `F130 -> F126 -> B29`, `B30`
- ✅ [DONE] B29: Match wrapped 70-column Workdir lines and normalize macOS /private/var symlinks in UI tests — *2026-12-15, verified wrapped Workdir KV SGR continuation, full cwd comparison, and absolute-only symlink resolution in _shorten_home_path* · depends: `F130 -> F126`
- ✅ [DONE] B30: Fail fast on empty piped stdin in cmd_start_session without creating a session — *2026-12-15, Verified: cmd_start rejects empty piped stdin before start_session while preserving TTY rule-only sessions and explicit stdin_text callers*
- ✅ [DONE] F126: Redesign fullscreen TUI into multi-card state ribbon with f/F panel zoom, modal bottom bar, and persistent fullscreen lifecycle — *2026-12-15, verified multi-card ribbon fullscreen TUI, all 12 remediation items, and 309 unit tests* · depends: `F125 -> F128 -> F130`
- ✅ [DONE] F132: Add Bundle-Pre-Run shell prologue hook and Bundle-Post-Run output filter hook for sessions and steps — *2026-12-15, verified: Bundle-Pre-Run shell prologue hook and Bundle-Post-Run fail-closed output filter hook for sessions and steps*
- ❌ [CANCELED] B25: Normalize macOS /private/var symlink in Top Bar home-shortening test — *2026-12-14, Merged into B29*
- ❌ [CANCELED] F133: Remove legacy START SESSION pager paths left after the card ribbon — *2026-12-12, folded into F126 review remediation*
- ✅ [DONE] B20: Fix buffered SSE streaming, OpenAI cached prompt token double-counting, and AI gateway/Vertex endpoint & header support — *2026-12-12, Verified live SSE streaming with on_thinking, cache-aware prompt context token accounting, Vertex /openapi resolution, and profile headers/auth_header* · depends: `F102`, `F118 -> F125`
- ✅ [DONE] F130: Limit inline cards to 70 columns with open-right 48-col borders and no inline resize redraw — *2026-12-12, Verified 70-col inline card cap, open-right 48-col rules, no right borders, and no inline SIGWINCH resize redraw* · depends: `F128`
- ✅ [DONE] F128: Unify 80-col inline cards, add 3-tab terminal log with line wrapping, separate progress/toast/modal channels, and replace model --done with [<session>] DONE marker — *2026-12-05, verified 80-col unified cards, 3-tab Term/Part/Raw logs with Step 0 Bundle/Part, content-aware panel rows, separated progress/toast/modal channels, and [<session>] DONE completion report* · depends: `F125`
- ✅ [DONE] F125: Redesign fullscreen TUI into fixed Input/Output split columns with Top Bar, Context/Step stats, 100KB output guard, and exit confirmation — *2026-12-03, verified 2-card fullscreen TUI, Top Bar + Context Meter, out.ansi colors, 100KB output guard, and exit/interrupt confirmations* · depends: `F118`
- ✅ [DONE] F118: Add in-place fullscreen script execution with live Script Output parts and Log streaming — *2026-12-02, verified in a648e7f: in-place fullscreen execution via _StepExecution(live=True), live Actions status/Interrupt, Script Output operation timings, Log tail streaming, and END STEP transition* · depends: `F124`
- ✅ [DONE] F124: Add quest-dialogue Actions menu, compact START STEP prompt cleanup, in-TUI clipboard copy/paste with session check, and run -i — *2026-12-02, verified: Actions step dialogue (START STEP decisions, END STEP copy/paste/prompt/--done) with diagnostics, strict clipboard session validation and queued paste runs, compact START STEP prompt, and run -i* · depends: `F122`
- ✅ [DONE] F122: Add multi-mode Log panel (part view, raw input/output, model request/response with reply.raw) and Script+Log split fullscreen — *2026-12-02, verified: multi-mode Log panel (Input/Output/Request/Response/Thinking + Script part preview), Script+Log split fullscreen with l/Esc round-trip, and verbatim <step>/reply.raw persistence* · depends: `F121`
- ✅ [DONE] F121: Restructure step view into 6 fixed-height horizontal panels with 50/50 Headers and Script (Input | Output) splits — *2026-12-02, verified: 6 focusable fixed-height horizontal panels, 50/50 Headers and Script (Input | Output) splits, fullscreen toggles, and synchronized part cursor* · depends: `F120`
- ✅ [DONE] F120: Restore native mouse selection (?1007h wheel scroll), []{} history keys, Prompt-only inline editor, and clean part table columns — *2026-12-02, Verified in d997437: native mouse selection with ?1007h wheel scroll, []{}b-only history keys, Prompt-only inline editor, and LINES/CHARS/~TOKENS part tables without operation totals*
- ❌ [CANCELED] B22: Remove unused subprocess import from tests/test_bundle.py — *2026-12-02, Consolidated into F120 (which already updates tests/test_bundle.py) to save a standalone session turn*
- ✅ [DONE] F117: Add in-TUI pager search, minimalist inline text editor with $EDITOR handoff, and SGR mouse/pane resize — *2026-12-02, Verified in 2431f9e; follow-up 6-panel TUI architecture, native mouse selection with wheel scroll, multi-mode Log, and Actions lifecycle scoped in F119 and F118* · depends: `F113`
- ✅ [DONE] F113: Render terminal Markdown in Reasoning section on START STEP cards and fullscreen info — *2026-12-01, verified terminal Markdown rendering in Reasoning across START STEP cards and fullscreen info views* · depends: `F116`
- ✅ [DONE] F116: Separate fullscreen Script/Output/Log sections, side-by-side split, default Parts cursor, and Prompt deletion — *2026-12-01, Verified 5 fullscreen step sections (Headers, Reasoning, Script | Output, Log, Prompt) with blank separators, side-by-side Script | Output at >= 80 cols, direct h/r/s/o/l/p hotkeys, Parts-first Script/Output navigation with Tab full toggle, separate script vs output operation viewers, and confirmed d-to-delete Prompt; 168 tests pass* · depends: `F115`
- ❌ [CANCELED] B21: Drop dead v(iew) aliases from inline card prompt parsers — *2026-12-01, Merged into F118 (including dead e/edit and v/view cleanup in src/ui_prompt.py)*
- ❌ [CANCELED] F119: Mirror ui_pager and ui_viewers unit tests into dedicated test modules — *2026-12-01, Merged into F117 to avoid a standalone test-move session*
- ✅ [DONE] F115: Split src/ui_info.py pager, viewers, and step section loop into focused modules — *2026-12-01, Verified pure structural split of src/ui_info.py into src/ui_pager.py, src/ui_artifacts.py, src/ui_viewers.py, and src/ui_sections.py via explicit InfoViewState; 167 tests pass* · depends: `F109`
- ✅ [DONE] F114: Support Bundle-Workdir and Bundle-Mount file/directory sandbox mounts in bwrap, Seatbelt, and safety checks — *2026-12-01, verified in 1bc82f8: Bundle-Workdir resolution, validated Bundle-Mount file/directory mounts in bwrap/Seatbelt, mount-aware safety analysis, and legacy header cleanup*
- ✅ [DONE] F109: Fix START/END STEP card symmetry, non-dimmed Stats, conflict C(opy) default, and session/step timestamps — *2026-12-01, Verified symmetric START/END STEP cards with per-operation Output, non-dimmed Stats, conflict C(opy) default with existing Output in i(nfo), session/step ISO-8601 UTC timestamps, and bold-underlined Parts table header.* · depends: `F93`
- ✅ [DONE] F112: Remove remaining legacy step artifact, bundle plan bytes, and runner step-header fallbacks — *2026-12-01, Verified removal of legacy step artifact parsing, bundle_plan bytes fallback, runner _block header fallback, and config migrate parameter.* · depends: `F110`
- ✅ [DONE] L4: Forbid wrapping commands in python3 subprocess/os.system inside run blocks in agents/run.md and agents/run-api.md — *2026-11-30, Required direct top-level bash execution without python3 subprocess/os.system wrapping in agents/run.md and agents/run-api.md (v0.42.5)*
- ✅ [DONE] F110: Remove legacy run_block, .agents_bundle, and models.json migration shims — *2026-11-28, Verified legacy run_block, .agents_bundle, and models.json shim removal, tests/test_config.py extraction, and AGENTS.md compaction* · depends: `F108`, `F93`
- ✅ [DONE] F93: Split src/runner.py into src/reply.py, src/fix.py, src/inspect_cmd.py, and src/runner.py — *2026-11-28* · depends: `F94`, `B15`, `B16`, `D11`, `F101`, `F104`, `F108`, `F107`
- ❌ [CANCELED] F111: Move TestConfigSettings from tests/test_runner.py into tests/test_config.py — *2026-11-28, Consolidated into F110*
- ✅ [DONE] F107: Extract session and step metadata persistence from src/config.py into src/session_meta.py — *2026-11-28, Extracted session and step metadata persistence from src/config.py into src/session_meta.py.* · depends: `F101`, `D11`, `F108`
- ✅ [DONE] F108: Simplify CLI flags, remove in-step child-session handoff, and group run -h commands into thematic sections — *2026-11-28, Simplified CLI flags, removed in-step child-session handoff, and grouped run -h into thematic command sections (v0.42.0).* · depends: `D11`
- ✅ [DONE] F102: Add Bundle-Protocol v1 cache-prefix splitter, stdlib HTTP/SSE clients, and chat.json transcript — *2026-11-28, Added src/agent.py, agents/run-api.md (EMBEDDED_RULE_API), Bundle-Protocol v1 cache-prefix splitter, stdlib Anthropic/OpenAI SSE clients, chat.json transcript/compaction, and tests/test_agent.py.* · depends: `F101`, `L3`
- ✅ [DONE] D11: Audit run-block CLI commands, flags, settings, and TUI workflows for simplicity and user value — *2026-11-27, 2026-11-28, audited CLI flags, removed in-step child-session handoff, defined F107/F93 module split, and designed symmetric START/END STEP cards, multi-section fullscreen info, editor prompts, and history navigation*
- ✅ [DONE] B19: Fix quadratic regex backtracking in CR_LINE_RE and _clean_out_text on long single-line output — *2026-11-27, Anchored CR_LINE_RE with re.MULTILINE, guarded CR_LINE_RE in _clean_out_text after CRLF normalization, and reused captured_child_text in run_script.*
- ✅ [DONE] F104: Repair glued RUN_BLOCK/fence lines and inject mode-aware protocol reminders into step output — *2026-11-27, Repaired glued RUN_BLOCK/fence lines, added transport-aware protocol reminders, and added output prompt-injection warnings.* · depends: `B16`, `L1`, `L2`, `L3`
- ✅ [DONE] L3: Trim host CLI flags, child-session handoff instructions, and duplicate glued-fence prose in agents/run.md — *2026-11-26, Trimmed duplicate glued-fence parenthetical, host CLI flags, and child-session handoff instructions in agents/run.md and wrapped prose at 80 columns*
- ✅ [DONE] L2: Forbid fenced code blocks and triple backticks inside internal thinking in agents/run.md — *2026-11-26, Forbade fenced code blocks, triple backticks, and standalone RUN_BLOCK/RUN_FIX lines inside internal thinking in agents/run.md (v0.40.1).*
- ✅ [DONE] F101: Add unified config.json settings loader, model/role profile resolution, and unconditional child env API key scrubbing — *2026-11-26, config.json/.run-block.json settings, model profiles and roles, --config, -P/--profile, unconditional provider key scrubbing* · depends: `D10`, `F85`
- ✅ [DONE] L1: Codify terminal execution boundaries and untrusted output framing in agents/run.md — *2026-11-26, Codified terminal execution boundary, untrusted output framing, and glued/trailing fence rules in agents/run.md*
- ✅ [DONE] B18: Resolve repository audit findings across CLI help alignment, CI tag guard, state dir resolution, dead code, and docs — *2026-11-25, Resolved audit findings across help column alignment, CI tag guard, state dir resolution, dead code removal, and documentation sync*
- ✅ [DONE] B17: Guard --fix and run -r/-rc against duplicate slot allocation on repeated runs — *2026-11-25, Guarded --fix and run -r/-rc against duplicate slot allocation on repeated runs*
- ✅ [DONE] F105: Add clipboard ingestion for run -r (run -rc / --clipboard) and pre-allocation reply validation — *2026-11-24, Added clipboard ingestion for run -r (run -rc / --clipboard), read_clipboard_text(), and pre-allocation reply validation.* · depends: `B16`
- ✅ [DONE] F100: Refine README.md progressive disclosure, add Options table, and update producer chain example — *2026-11-24, Refined README.md progressive disclosure, added Options table under CLI Reference, and updated producer chain example to vitalio/todo-md*
- ✅ [DONE] D10: Design built-in API agent mode in run-block (single run tool, reasoning in BLOCK PLAN, prompt caching, and key isolation) — *2026-11-24, Designed built-in API agent mode, prompt caching, and supervisor-session orchestration in docs/adr/0001-built-in-api-agent-mode.md* · depends: `F86`, `F89`, `F82`, `F74`, `F95`
- ✅ [DONE] F85: Export non-interactive pager defaults in child step execution environment — *2026-11-24* · depends: `D3`
- ✅ [DONE] B16: Fix run -r session resolution override and audit full-reply block extraction edge cases — *2026-11-23, Fixed run -r session resolution override, multi-candidate template filtering, unfenced glued-fence extraction, and double-pass nested heredoc preservation* · depends: `F84`, `B15`
- ✅ [DONE] B15: Fix --fix anchor repair quoting/prompt flow, shell-in-fix AST bypass, headless-header split payload truncation, and AssertionError root-cause hints — *2026-11-23, Fixed --fix anchor repair quoting/prompt flow, shell-in-fix AST bypass, headless-header split payload truncation, AssertionError root-cause hints, and decoupled -y/--yes from --headless* · depends: `F74`
- ✅ [DONE] F94: Show standard session headers and clean step/duration summary in END SESSION and SESSION COMPLETED cards — *2026-11-23, Show standard session headers and clean step/duration summary in END SESSION and SESSION COMPLETED cards* · depends: `B14`
- ✅ [DONE] F84: Add run -r / --run [session] full-reply editor mode with automatic block extraction, repair, and step inference — *2026-11-23, Added run -r / --run [session] full-reply editor/stdin mode with block extraction, repair, step inference, and reasoning display* · depends: `F83`, `F74 -> B14 -> F92`
- ✅ [DONE] F92: Split src/ui.py into focused TUI card, fullscreen inspector, and clipboard/prompt modules and remove ticket prefixes from unit tests — *2026-11-23, Split src/ui.py into src/ui.py, src/ui_info.py, and src/ui_prompt.py and renamed ticket-prefixed unit tests* · depends: `B14`
- ✅ [DONE] F99: Update stale run_block and agents/blocks/bash.md references across open tasks in TODO.md — *2026-11-23, Updated legacy run_block, agents/blocks/bash.md, todo_md, and agents_bundle references across open tasks in TODO.md*
- ✅ [DONE] F72: Rename project to run-block and cut over CLI entrypoint from run_block to run — *2026-11-23, Renamed project to run-block, switched build output and CLI entrypoint to run, removed legacy run_block binary on install/update, and cut over GitHub repository to vitalio/run-block.* · depends: `F98`
- ✅ [DONE] F98: Prepare run-block state migration, dual run/run_block parsing, agents/run.md, and --uninstall — *2026-11-23, Prepared run-block state migration with live-step symlink fallback, dual run/run_block parsing, agents/run.md, workdir hyphen/underscore fallback, and --uninstall [--purge]* · depends: `F89`, `F95`, `F97`
- ✅ [DONE] F97: Remove transitional Bundle-Expose/Bundle-Hide headers and legacy fragment kind aliases — *2026-11-23* · depends: `F95`, `F96`
- ✅ [DONE] B14: Fix fullscreen i(nfo) meta hotkey in START SESSION part viewer, END STEP table refresh on out edit, and progress line range edge cases — *2026-11-23* · depends: `F86 -> F74`
- ✅ [DONE] F96: Align context-bundle-protocol parser and prompt-note merger with canonical 4 fragment kinds (rule, file, cmd, prompt) — *2026-11-23, Normalized context-bundle-protocol fragment kinds to rule/file/cmd/prompt, checked fragment_empty on prompt parts, and distinguished upstream chain prompt fragments from root user Prompt parts during dedup and note merging* · depends: `F95`
- ✅ [DONE] F95: Drop Windows and PowerShell support (install.ps1, agents/blocks/pwsh.md, windows-latest CI) and accept export-driven preamble headers — *2026-11-22, Dropped Windows/PowerShell support (install.ps1, agents/blocks/pwsh.md, pwsh/nt branches) and enabled export-driven preamble headers by default with Bundle-Name transport recognition.* · depends: `F82`
- ❌ [CANCELED] F70: Support model-aware token counting once model API integration is added — *Consolidated provider API token/cache usage accounting into D10 and F88* · depends: `D10`
- ✅ [DONE] F74: Diagnose broken blocks, root-cause errors, and interactively repair --fix anchors — *2026-11-22* · depends: `F57`, `B8`, `F81`, `F86`
- ✅ [DONE] F86: Unify fullscreen i(nfo) inspector with END STEP output breakdown table, step-output slice viewer, and artifact hotkeys — *2026-11-22* · depends: `F81`, `B8`, `F87`, `B13`, `F89`, `F90`
- ✅ [DONE] F90: Always render full Parts table in --bundle-plan (remove Summary/--full) and wrap --help to 100 columns — *2026-11-22* · depends: `F89`
- ✅ [DONE] F91: Refresh stale Target files symbol slices in F90 and F86 after the bundle_plan.py split — *2026-11-22, Removed stale src/bundle_plan.py symbol slices from F90 and F86 after F89 split*
- ✅ [DONE] F89: Split bundle_plan.py by responsibility into bundle_parse.py, bundle_plan.py, and bundle_view.py — *2026-11-22* · depends: `F87`, `B13`
- ✅ [DONE] B13: Keep <session>/0 free of raw boundary markers during and after START SESSION editor (_edit_artifact) — *2026-11-22*
- ✅ [DONE] F87: Deduplicate identical or contained bundle fragments and warn on partial text overlaps in bundle plan — *2026-11-22*
- ✅ [DONE] F20: Enhance session management CLI for searching, inspecting headers/bundles/blocks, and retrying steps — *2026-11-22* · depends: `F83`, `F82`
- ✅ [DONE] B8: Preserve stdout/stderr interleaving order in captured out after separate stderr capture — *2026-11-22* · depends: `B12`, `F80`
- ✅ [DONE] F82: Support Bundle-Protocol: 1, task/context fragment kinds, and RUN_BLOCK_STEP_STDOUT_INO — *2026-11-21*
- ✅ [DONE] F83: Implement session lifecycle states, step outcome labels, and run_block -l display — *2026-11-21, Implemented session lifecycle states, structured step outcomes, and next/last display in run_block -l* · depends: `D1`
- ✅ [DONE] D3: Prevent unintended interactive pagers during block execution — *2026-11-21, Designed non-interactive child pager defaults (CHILD_PAGER_ENV_VARS and RUN_BLOCK_PAGER) in AGENTS.md and created F85*
- ✅ [DONE] D1: Design session lifecycle states, step outcome labels, and run_block -l display — *2026-11-21, Designed session lifecycle states (bundle-only/active/done), structured step outcomes (ok, exit <rc>, syntax-error, not-run, aborted, saved), and run_block -l next/last formatting in AGENTS.md and F83* · depends: `F42`
- ✅ [DONE] F81: Add Tab operation/part cursor and Enter slice viewer in block i(nfo) inspector — *2026-11-21* · depends: `F69`, `F80`
- ✅ [DONE] F80: Restructure README.md with Quick Start workflow, TUI shortcut table, and scannable feature sections — *2026-11-21, Restructured README.md with Key Features, Quick Start workflow, TUI shortcut tables, and scannable feature sections*
- ✅ [DONE] B12: Stabilize flaky test_f56_progress_alignment_colors_and_silent_collapse (stdout/stderr ordering in live progress output) — *2026-11-21, Use single-threaded select loop prioritizing stdout before stderr in _iter_child_streams*
- ✅ [DONE] F69: Sequential dim bundle table row numbers, folder/part Tab cursor viewer, preserve boundary markup on e(dit), and omit Sandbox: off — *2026-11-21, Sequential dim bundle table row numbers without # header, folder/part Tab cursor viewer, boundary markup preservation on e(dit), and Sandbox: off omission from session bundle preamble* · depends: `F77`
- ✅ [DONE] F79: Defer nested END SESSION and START SESSION cards until after outer END STEP and guard nested step execution — *2026-11-21, Deferred nested END SESSION and START SESSION cards after outer END STEP, linked parent/child session meta, and guarded nested step execution* · depends: `D2`
- ✅ [DONE] D2: Design nested run_block contract (IN_RUN_BLOCK=1) for session initialization and subcommand guards — *2026-11-21, Designed nested run_block contract, subcommand guards, and post-END STEP deferred END SESSION / START SESSION cards in F79* · depends: `F42`
- ✅ [DONE] F77: Unify p(rompt), borderless fullscreen i(nfo) with Tab part cursor, numbered in-order parts, hierarchical %, and [total] rows — *2026-11-21, Unified p(rompt), borderless fullscreen i(nfo) with Tab part cursor, numbered in-order parts (#1 [header]), hierarchical % column, and top/bottom [total] rows* · depends: `F57`
- ✅ [DONE] F57: Add a(ppend) prompt editor action across clipboard TUI cards (START SESSION, END STEP, SYNTAX ERROR, NOT RUN) — *2026-11-21*
- ✅ [DONE] F42: Support marking sessions as completed (--done) with confirmation before reopening — *2026-11-21*
- ❌ [CANCELED] F48: Design machine-readable runner contract (--json step output and plan/execute handshake) — *Re-prefixed as D9 per ADR 0001* · depends: `F42`, `D2`
- ❌ [CANCELED] F38: Design explicit parent-step DAG lineage for session branches and retries — *Re-prefixed as D8 per ADR 0001* · depends: `F35`
- ❌ [CANCELED] F36: Design pre-flight sandbox dry-run preview via temporary git worktree — *Re-prefixed as D7 per ADR 0001* · depends: `F37`
- ❌ [CANCELED] F37: Design session execution policies and post-step revert guards — *Re-prefixed as D6 per ADR 0001* · depends: `F34`
- ❌ [CANCELED] F35: Design tamper-evident hash chain and parent-step verification for session history — *Re-prefixed as D5 per ADR 0001* · depends: `F34`
- ❌ [CANCELED] F34: Design workspace state fingerprinting and drift detection across steps — *Re-prefixed as D4 per ADR 0001*
- ❌ [CANCELED] F16: Prevent unintended interactive pagers during block execution — *Re-prefixed as D3 per ADR 0001*
- ✅ [DONE] F15: Forbid trailing prose after closing fence in block rules — *2026-11-20, Already enforced in Rule 1 of src/rules/blocks/bash.md and pwsh.md*
- ✅ [DONE] F78: Speed up test suite and CLI startup (remove tiktoken, lazy urllib, in-process runner) and split test_run_block.py into modular tests/test_*.py — *2026-11-20, Removed tiktoken, made urllib.request lazy, split tests/ into modular files with in-process runner, and fixed test_f59 SIGWINCH race*
- ✅ [DONE] F73: Support -p/--prompt flag to embed prompt text into session bundle — *2026-11-20, Added repeatable -p/--prompt flag to embed prompt text into session bundle across TTY and piped start modes* · depends: `F66`
- ✅ [DONE] F64: Record part line ranges and support viewing individual parts by number in Details and CLI — *2026-11-19* · depends: `F63`, `F54`, `F68`
- ✅ [DONE] F68: Redesign bundle breakdown table in top style, fix header/kind attribution, and highlight heavy parts — *2026-11-19* · depends: `F54`
- ✅ [DONE] F76: Show only Parts without duplicate Summary in START SESSION i(nfo) — *2026-11-19*
- ✅ [DONE] F75: Require explicit choice on safety warnings without default N — *2026-11-20*
- ✅ [DONE] F54: Remove Steps from END box and add hybrid i(nfo) metadata viewer across TUI blocks — *2026-11-20, Remove Steps from END STEP box and unify fullscreen i(nfo) viewer across TUI prompts* · depends: `B11`
- ✅ [DONE] F71: Rename TUI boxes to START SESSION / START STEP / END STEP, unify [Y/n] prompts, and improve renumber UX — *2026-11-19, v0.23.2*
- ✅ [DONE] B11: Fix TUI box height overflow, header duplication on redraw, and keep inline boxes minimal — *2026-11-19*
- ✅ [DONE] F67: Remove obsolete src/bundles/run_block.bundle export and bundle references — *2026-11-19* · depends: `F66`
- ✅ [DONE] F66: Embed terminal block rules in run_block and start rule-only session on bare invocation — *2026-11-19, Embed bash/pwsh terminal block rules in built run_block, inject/deduplicate into session bundles, and start rule-only sessions on bare TTY invocation.*
- ✅ [DONE] F56: Align operation progress lines, update status colors, and collapse silent steps — *2026-11-19*
- ✅ [DONE] F58: Wrap long lines inside all TUI boxes while preserving hanging indents — *2026-11-18, Enforced terminal-width wrapping with hanging indents across all TUI boxes*
- ✅ [DONE] F59: Redraw active TUI box in place on terminal resize (SIGWINCH) — *2026-11-18, Redraw active TUI box in place on terminal resize (SIGWINCH)*
- ✅ [DONE] F61: Auto-detect existing step number collisions in run_block and offer interactive renumbering to the next free step — *2026-11-18, Offer interactive r(enumber) to next free step on step number collision*
- ✅ [DONE] F62: Colorize full PLAN operation lines with bold tags and regular body tint — *2026-11-18*
- ✅ [DONE] F63: Unify Stats and hierarchical tabular bundle Summary/Details with char sizes and clean Preamble — *2026-11-18, Unify Stats/Summary/Details with char sizes, neutral chain hierarchy, and header reconciliation*
- ✅ [DONE] F65: Rename TUI box titles START BUNDLE to BUNDLE and BLOCK PLAN to PLAN — *2026-11-18, Renamed START BUNDLE to BUNDLE and BLOCK PLAN to PLAN across UI, bundle start, help, docs, and tests; rebuilt standalone run_block.*
- ✅ [DONE] B10: Forward all session headers into END and fix session dir resolution — *2026-11-18, Fixed _resolve_session_dir(), passed sdir into offer_clipboard_copy(), added regression tests, and rebuilt run_block.*
- ✅ [DONE] F60: Unify [python] operation tree expansion in BLOCK PLAN — *2026-11-18, Unified [python] operation tree expansion in BLOCK PLAN*
- ✅ [DONE] F55: Hide Bundle-* transport headers from TUI boxes and clamp long Title headers — *2026-11-18, Exclude Bundle-\* transport headers from TUI boxes and clamp long exposed headers* · depends: `F46`
- ✅ [DONE] F47: Add bundle diagnostics, START BUNDLE details view, and --bundle-plan CLI — *2026-11-18* · depends: `F46`
- ✅ [DONE] F46: Implement Bundle Input Protocol header filtering and fragment marker parser — *2026-11-18*
- ✅ [DONE] F53: Hide Sandbox: off in TUI boxes and show Sandbox only when enabled — *2026-11-18, Omit Sandbox: off in TUI boxes while keeping it in session bundles and --sandbox status*
- ✅ [DONE] F43: Brighten Error line, title and border colors, and keep confirmation prompt distinct from Safety warnings — *2026-11-17, Brighten Error, title, and border colors and keep confirmation prompt distinct from safety warnings*
- ✅ [DONE] F49: Record and display execution duration for blocks and numbered operations — *2026-11-17, Record block/operation durations and nest AST sub-items in BLOCK PLAN*
- ✅ [DONE] F52: Support e(dit) on END output (and 0.orig on START BUNDLE) with original backup and stats recalculation — *2026-11-17*
- ✅ [DONE] F51: Support e(dit) on BLOCK PLAN script with original backup and plan/token recalculation — *2026-11-17*
- ✅ [DONE] B9: Fix false-positive [exec] and [remote-exec] on quoted variable assignments and --exclude-dir=eval flags — *2026-11-17, Fix false-positive [exec] and [remote-exec] on quoted variable assignments and --exclude-dir=eval flags*
- ✅ [DONE] F50: Recalculate and redraw bundle statistics after e(dit) in START BUNDLE — *2026-11-17, Recalculate bundle statistics and redraw full START BUNDLE box after edit*
- ✅ [DONE] F45: Prefer Workdir from the piped bundle header over the current directory — *2026-11-17, Prefer existing Workdir from stdin preamble when RUN_BLOCK_CWD is auto; synced docs, help, rules, and tests.*
- ✅ [DONE] F44: Connect python-stdlib and python-annotations rules in .agents_bundle — *2026-11-16, Connected stack/python-stdlib and stack/python-annotations rules in .agents_bundle*
- ✅ [DONE] B7: Capture child stderr separately to extract accurate Error lines in END box — *2026-11-16*
- ✅ [DONE] B6: Track multiline quoted strings in BLOCK PLAN analyzer and step instrumentation — *2026-11-16, Track multiline single, ANSI-C, and double-quoted strings in _iter_logical_lines and instrument_script_for_progress*
- ✅ [DONE] F40: Assign distinct non-overlapping ANSI tag colors to all BLOCK PLAN operation types — *2026-11-16*
- ✅ [DONE] F41: Highlight Exit and Error values and dim Fix, Output, and Stats in status boxes — *2026-11-16, Highlight non-zero Exit in bold red, Error in red, and dim Fix/Output/Stats in status boxes*
- ✅ [DONE] F39: Omit redundant Esc label in yes/no confirmation prompt suffixes — *2026-11-16*
- ✅ [DONE] F30: Display plan step numbers in BLOCK PLAN and live progress markers during execution — *2026-11-16, Numbered BLOCK PLAN operations and added live progress markers during interactive execution* · depends: `F29`
- ✅ [DONE] F31: Render read operations in neutral foreground instead of dim gray in BLOCK PLAN — *2026-11-16*
- ✅ [DONE] F32: Unify Esc cancel prompts across interactive TUI boxes — *2026-11-16, Unify Esc cancel prompts across interactive TUI boxes, README, and unit tests*
- ✅ [DONE] F29: Track operation start lines and build instrumented script copies for plan progress — *2026-11-16*
- ✅ [DONE] F33: Replace v(iew) with e(dit) in START BUNDLE to edit session bundle in default editor — *2026-11-16*
- ✅ [DONE] F28: Parse stdin header preamble into session metadata and exclude from session 0 bundle — *2026-11-16*
- ✅ [DONE] F27: Improve BLOCK PLAN and TUI block visual hierarchy and colors — *2026-11-16, Removed brackets around block titles, matched dim border colors to titles, and added BLOCK PLAN color hierarchy for Workdir, Sandbox, Operations, and Safety warnings.*
- ✅ [DONE] F23: Format session bundle Date header in UTC (YYYY-MM-DD HH:MM UTC) — *2026-11-16*
- ✅ [DONE] F26: Refine TUI block borders, key-value alignment, and TTY status colors — *2026-11-16*
- ✅ [DONE] F24: Remove blank lines between directory groups in BLOCK PLAN Operations — *2026-11-16*
- ✅ [DONE] F25: Add # prefix and compact # borders around TUI blocks — *2026-11-16, Rendered all TUI blocks with compact # borders and # line prefixes*
- ✅ [DONE] F22: Replace box-drawing horizontal rules with plain [TITLE] section headers — *2026-11-15, Replaced box-drawing horizontal rules with plain [TITLE] section headers and simplified in-place prompt redraws.*
- ✅ [DONE] F17: Limit --fix to small targeted patches rather than full-block replacements — *2026-11-15*
- ✅ [DONE] B3: Keep subproject working directory when initializing session from subdir — *2026-11-15, Keep subproject working directory when initializing session from subdir*
- ✅ [DONE] F11: Per-step directory layout and extensionless session/output artifacts — *2026-11-15, Implemented per-step directory layout (<session>/<step>/{block.sh|block.ps1,fix.py,out,error,aborted}) and extensionless <session>/0 bundle.*
- ✅ [DONE] F21: Replace bordered TUI boxes with full-width horizontal rule separators — *2026-11-15, Replaced full-perimeter TUI box borders with full-width horizontal rule separators in v0.19.2*
- ✅ [DONE] B5: Resolve Python <stdin> traceback lines on failure and enrich END/NOT RUN TUI cards — *2026-11-15, Resolve Python <stdin> traceback lines on failure and enrich END/NOT RUN TUI cards*
- ✅ [DONE] F19: Store sessions in persistent state directory (~/.local/state/run_block) and add size/prune controls — *2026-11-15, Store sessions in XDG/LocalAppData state directory and add size/prune controls*
- ✅ [DONE] B2: Fix BLOCK PLAN analyzer for backslash continuations, external paths, quoted echo, and multi-dir Python AST — *2026-11-15, Handled shell line continuations, quoted redirects in echo/printf, external paths and \*_CWD prefixes, and multi-directory Python AST loop/deletion grouping*
- ✅ [DONE] F18: Reassemble split run_block payloads caused by inner triple backticks on paste/stdin — *2026-11-15, Implemented _reassemble_split_payload in src/runner.py and added unit tests*
- ✅ [DONE] B4: Add --fix diagnostics, non-overwriting fix slots, and max-attempts loop guard — *2026-11-15, Implemented rich --fix exception diagnostics, non-overwriting fix slot allocation with chain fallback, RUN_BLOCK_MAX_FIX_ATTEMPTS loop guard, and updated bash/pwsh block rules.*
- ✅ [DONE] F1: Native PowerShell (`pwsh`) block execution mode on Windows — *15f24a8*
- ✅ [DONE] F2: Custom user-defined safety rules in config — *15f24a8*
- ✅ [DONE] F3: Session cleanup command (`--clean`) — *15f24a8*
- ✅ [DONE] F4: Smart budget-aware repository map (--tree) — *15f24a8*
- ✅ [DONE] F5: Modular agent rules knowledge base (--rules) — *f618c65*
- ✅ [DONE] F6: Modularize run_block source into src/ with build.py single-file bundler — *83863e7*
- ✅ [DONE] F8: Extract context bundler and engineering rules catalog into standalone agents_bundle project — *99bc5e1*
- ✅ [DONE] F7: Plugin architecture (pre/post hooks, LLM block analyzer, and headless stdout mode) — *412de9c*
- ✅ [DONE] F9: Audit run_block and todo_md architecture against unix-philosophy.md — *412de9c*
- ✅ [DONE] F12: Standardize minimalist TUI box titles and Key: Value body fields; suppress duplicate boxes on interactive decline — *2026-11-14, Release v0.16.3*
- ✅ [DONE] F10: Prompt injection defenses, safe --fix AST validator, and session Sandbox contract — *2026-11-14*
- ✅ [DONE] B1: Parse multiline python3 -c in BLOCK PLAN and prevent RUN_BLOCK closing-fence concatenation — *2026-11-14, fd3d533*
- ✅ [DONE] F13: Add src/bundles/run_block.bundle and remove --agents CLI flag — *2026-11-14*
- ✅ [DONE] F14: Unify TUI box titles and render session headers (Block/Session, Workdir, Sandbox, Role, Task) inside every box — *2026-11-15, Unify TUI box titles and render session headers in every box*
