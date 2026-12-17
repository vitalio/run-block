# 🔎 [REVIEW] B27: Recover run blocks prefixed by inline prose/backtick without matching inline or nested examples — *simplified inline block recovery to two-pass end-of-reply fallback and removed prose/shell quote lexer*

- Bump: `PATCH`
- Simplify `B27` in `src/reply.py` and `tests/test_reply.py` to a clean, two-pass end-of-reply fallback for inline-prefixed `run` blocks, removing the ~1550-line multi-language prose/shell quote-and-apostrophe lexer introduced in `aad81f1..74bd450` so standard column-0 blocks never run prose heuristics:
  - **Pass 1 — Standard column-0 blocks and standalone `DONE` marker take strict precedence**:
    - Scan `lines` first using only standard column-0 headers (`_match_standard_reply_cmd_header()`, keeping `_STD_RUN_CMD_PREFIX` so single-word prose prefixes like `Now run ...` or `Never run ...` do not match as column-0 headers while interpreter/path wrappers like `python3 run ...`, `bash run ...`, `sh run ...`, `env run ...`, and `./run ...` continue to match).
    - Skip `#` comment lines and non-`RUN_*` inner shell heredocs (`<<'PY'`, `<<'EOF'`, etc. via `_find_inner_heredoc_close()`) when locating outer `RUN_BLOCK` / `RUN_FIX` terminators (`_find_outer_heredoc_end_detailed()`), split-fence terminators (`_reassemble_split_payload_with_meta()`, filtering outer terminator checks to `(delim,)` when `delim in ("RUN_BLOCK", "RUN_FIX")`), and `next_hdr_idx` / closing fences in `extract_reply_block()`, keeping standard column-0 nested block tracking intact without quote/apostrophe lexing.
    - If Pass 1 finds at least one non-empty standard column-0 block, or if `extract_done_marker()` matches a standalone `[<session>] DONE` line at the end of the reply, skip inline-prefix recovery altogether (still counting any hallucinated inline-prefixed block *after* a chosen column-0 block in `ignored_trailing_blocks` / `ignored_trailing_refs`).
  - **Pass 2 — Strict end-of-reply inline-prefixed fallback (only when Pass 1 finds no standard block and no `DONE` marker)**:
    - Match candidate inline-prefixed headers (`_match_inline_reply_cmd_header()`) on non-`#`-comment lines ending with balanced heredoc delimiter quoting (`HEREDOC_RUN_TAIL_RE`) and valid `run <session>/<step>` / `run --fix <session>/<target>` tokens, rejecting single-line closed backtick spans (e.g. `` `run s1/1 <<'RUN_BLOCK'` ``) and single-line quoted command mentions (e.g. `'run s141/1 <<RUN_BLOCK'`, `"run s141/1 <<RUN_BLOCK"`, or an unclosed quote before `run` paired with a quoted heredoc delimiter such as `Avoid 'inline run s141/1 <<'RUN_BLOCK'`, treating simple ASCII word-internal contractions `(?<=[A-Za-z])'(?=[A-Za-z])` as apostrophes on that header line).
    - Require an explicit matching closing terminator line for `delim` (`RUN_BLOCK` / `RUN_FIX`, optionally with a trailing inline backtick or glued closing Markdown fence) at the end of the reply (only blank lines and/or a closing Markdown fence line may follow that terminator, so mid-reply prose mentions followed by explanatory paragraphs are never executed).
    - Pair that end-of-reply terminator with the **last** matching inline-prefixed header for `delim` above it (outside `#` comments and non-`RUN_*` inner shell heredocs `<<'PY'` / `<<'EOF'`), so any earlier unterminated inline mention in preceding prose remains part of `reasoning` rather than swallowing the final block.
    - Move leading prose before `run` (stripped of any trailing opener backtick, inline opening fence token, or unmatched enclosing opening fence line via `_clean_reply_reasoning()`) into `reasoning`, strip any trailing inline backtick or glued fence from the terminator, and mark `repaired=True` so `format_protocol_reminder_lines()` emits the column-0 triple-backtick reminder.
  - **Remove obsolete quote/apostrophe/compound-shell lexer & prune brittle lexer tests**:
    - Delete `_has_valid_angle_placeholders()`, `_is_apostrophe_post_boundary()`, `_is_backtick_span_possessive()`, `_is_prose_apostrophe()`, `_scan_inline_prefix_quotes_and_code_spans()`, `_has_unclosed_quote_span()`, `_is_prose_quote_open_boundary()`, `_is_fenced_run_open()`, `_make_posix_line_balancer()`, `_posix_line_quotes_balanced()`, `_is_unclosed_shell_triple_quote()`, `_line_prefix_has_quoted_delim_or_header()`, `_record_multiline_quote_close()`, `_compute_shell_quote_closes()`, `_is_quoted_literal_terminator()`, `_inline_hdr_has_direct_terminator()`, `_strip_shell_line_comment()`, `_classify_shell_compound_step()`, `_shell_compound_straddles()`, `_inline_header_swallows_later_block()`, and `_infer_headerless_payload_delim()` from `src/reply.py`.
    - Replace the sprawling quote-lexer regression methods in `tests/test_reply.py` with focused unit tests covering the simplified two-pass contract.
- Acceptance criteria:
  - Standard column-0 `run` blocks (including multiline single-quoted shell arguments, `python3 -c '''...'''` scripts, and `<<'PY'` inner heredocs) and replies ending with `[<session>] DONE` take precedence over any inline `run` mentions in preceding prose and execute without prose/quote-lexer heuristics or mid-script truncation.
  - When no standard column-0 block or `DONE` marker is present, an end-of-reply inline-prefixed `run <session>/<step> <<'RUN_BLOCK'` or `run --fix <session>/<target> <<'RUN_FIX'` block closed by `RUN_BLOCK` / `RUN_FIX` (optionally with trailing backtick or closing fence) is recovered with `repaired=True`, clean `reasoning` (without leaked opening fence tokens), and the column-0 formatting reminder.
  - Single-line closed backtick examples, quoted inline prose mentions, and mid-reply inline mentions without an end-of-reply terminator are rejected (`ok=False`).
  - `src/reply.py` drops the ~1550-line prose/shell quote lexer, and `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass cleanly.

# 🎯 [NEXT] B31: Fix SESSION COMPLETED prompt arrow, SYNTAX ERROR/NOT RUN info dialogue, stale out.ansi on --retry, Python 3.9 --fix EOL hint, and embedded run rule/doc sync

- Depends on: B27
- Bump: `PATCH`
- Consolidates `B24` and `B26`.
- Fix cross-component runtime defects, embedded rule clarifications, and documentation drift:
  - **Double `-> ->` prompt prefix in `_guard_completed_session()` (`src/runner.py:1525`)**: pass `"Reopen session {session}?"` (without a leading `"-> "`) to `prompt_yes_no_box()`, which already prepends `"-> "` (`src/ui_prompt.py:216`), so the terminal prompt renders `"-> Reopen session <session>? [y/N/i(nfo)]:"` instead of `"-> -> Reopen session <session>?"`.
  - **Missing `Actions` dialogue when opening `i(nfo)` from inline `SYNTAX ERROR` / `NOT RUN` cards (`src/ui_prompt.py:1146`)**: pass `dialogue="end"` whenever `not is_start_bundle` in `offer_clipboard_copy()` (matching `cmd_info_view()` in `src/inspect_cmd.py:336` and `_enter_end_step()` in `src/ui_dialogue.py:251`) so pressing `i` on `SYNTAX ERROR` or `NOT RUN` inline cards exposes `Copy to clipboard`, `Copy prompt only`, and `Paste from clipboard` on the `Step #: Output` card instead of `(no actions for this card)`.
  - **Stale `out.ansi` on `run --retry` (`src/runner.py:1762`)**: unlink `step_dir / STEP_OUT_ANSI_FILE` alongside `out`, `out.orig`, `meta.json`, `error`, and `aborted` in `cmd_retry()`.
  - **Python 3.9 `EOL` syntax error detection in `--fix` hint helper (`src/fix.py`, from `B24`)**: update `_fix_syntax_context()` to recognize Python 3.9's `"EOL while scanning string literal"` (`"EOL"`) alongside `"unterminated"`, `"continuation"`, `"unicode"`, `"unexpected character"`, and `"EOF"` in `SyntaxError.msg`, and add a unit test assertion in `tests/test_fix.py` (`test_fix_payload_shell_script_and_syntax_context`).
  - **Bounded single-step batching vs. multi-step splitting in `CRITICAL #1` (`agents/run.md`, `agents/run-api.md`)**: update item `1.` in both `agents/run.md` (`ONE BLOCK PER MESSAGE, ALWAYS AT THE VERY END`) and `agents/run-api.md` (`ONE {{cmd:run}} CALL PER TURN`) (`<= 80` cols) so batching related reads, edits, and checks into one block/call per turn is explicitly bounded by single-turn output budget — when an edit or generated payload is large or spans many files/hunks (roughly `> 150-200` script lines), split mutations across sequential `<session>/<step>` turns rather than emitting an oversized script that risks mid-block or mid-argument output token truncation — and cover the updated embedded rules in `tests/test_bundle.py` and `tests/test_agent.py`.
  - **Clarify persistent terminal availability after `[<session>] DONE` (`agents/run.md`, `agents/run-api.md`, from `B26`)**: update the `Session completion ([<session>] DONE)` bullet in both `agents/run.md` and `agents/run-api.md` (`<= 80` cols) to state that `[<session>] DONE` only concludes the current autonomous step chain, while the `{{cmd:run}}` block/tool protocol stays active across follow-up user turns (continuing sequentially from `<session>/<last_step + 1>` with `fix_target` unset), and update contract assertions in `tests/test_bundle.py` and `tests/test_agent.py`.
  - **Documentation & ADR sync (`README.md`, `docs/adr/0003-in-place-fullscreen-execution.md`)**:
    - Update `README.md` (`Boundary markers & hierarchical Parts table`) to remove the dropped `LINES` column from the `Parts` table description (`%`, `CHARS`, `~TOKENS`, `KIND`, `SOURCE`) and clarify that top/bottom `100.0%` `[total]` rows bracket `--bundle-plan` and inline `START SESSION` tables (`totals=False` in fullscreen `Step 0`).
    - Update `docs/adr/0003-in-place-fullscreen-execution.md` (`Decision` and `Rejected alternatives`) to match `AGENTS.md`, `README.md`, and `_execute_in_place()` (`src/runner.py:1395`), where scripts edited inside the fullscreen view are re-validated with `bash -n` and executed in place.
- Acceptance criteria:
  - `_guard_completed_session()` renders a single `-> Reopen session <session>? [y/N/i(nfo)]:` prompt.
  - Opening `i(nfo)` from inline `SYNTAX ERROR` and `NOT RUN` cards binds `dialogue="end"` on the head `Output` card.
  - `cmd_retry()` removes stale `out.ansi` files before re-running.
  - `_fix_syntax_context()` emits the `RUN_FIX` heredoc escaping hint on Python 3.9 `"EOL"` syntax errors.
  - `agents/run.md` and `agents/run-api.md` (`<= 80` cols per line after `# Description:`) specify both bounded per-turn batching vs. sequential-step splitting on large scripts (`CRITICAL #1`) and persistent post-`DONE` terminal availability, covered by `tests/test_bundle.py` and `tests/test_agent.py`.
  - `README.md` and `docs/adr/0003-in-place-fullscreen-execution.md` match current protocol and execution behavior.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass cleanly.

# 🎯 [NEXT] B32: Remove dead legacy symbols, redundant globals() lookups, duplicate redraw code, and non-English literals across src/ and tests/

- Depends on: B27 -> B31
- Bump: `PATCH`
- Consolidates `B23`.
- Remove unused legacy definitions, redundant wrappers, dynamic `globals().get(...)` lookups, duplicated code, and remaining non-English test/comment literals across the repository:
  - **Dead top-level symbols and legacy aliases in `src/`**:
    - Remove unreferenced `HELP_COMMANDS` (`src/header.py:90`), `LOG_VIEW_ORDER` (`src/ui_sections.py:41`), `PANEL_HOTKEYS_HINT` (`src/ui_sections.py:13`), `_info_part_total()` (`src/ui_viewers.py:14`), `_prompt_yes_no_box` alias (`src/ui_prompt.py:316`), `_safety_prompt_prefix()` (`src/ui_prompt.py:457`), `_reassemble_split_payload()` wrapper (`src/reply.py:463`), `_char_display_width` alias (`src/ui.py:390`), and `_script_ext()` (`src/session_meta.py:1`), updating callers/tests to use the canonical functions directly (`prompt_yes_no_box`, `_reassemble_split_payload_with_meta`, `char_width`, `format_safety_box`).
    - Remove legacy `SectionLayout` class (`src/ui_sections.py:53`, whose `caps` dict is never mutated after `+/-` removal in `F125`/`F126`) and compute `max(3, rows // SECTION_OVERVIEW_ROW_DIVISOR)` directly in `_run_sections()` (`src/ui_ribbon.py:725`).
    - Remove unused `lines_cnt` parameter and `"lines_str"` key from `_make_table_row()` (`src/bundle_view.py:121,137`) and stale `\S+L\s+` token from `_BOX_TAG_ITEM_RE` (`src/ui.py:514`).
  - **Canonical function calls instead of `globals().get(...)` & duplicate wrappers**:
    - Replace `globals().get(...)` indirection across `src/bundle.py`, `src/safety.py`, `src/ui.py`, `src/ui_artifacts.py`, `src/ui_info.py`, `src/ui_prompt.py`, and `src/ui_viewers.py` with direct calls (adjusting `MODULE_ORDER` in `build.py` if needed so all callees precede callers or resolve directly at call time).
    - Reuse `classify_bundle_parts_for_api()` inside `split_bundle_for_api()` (`src/agent.py:261,345`) instead of duplicating the `[system]` / `[user]` part-classification loop, and add unit test coverage for `classify_bundle_parts_for_api()` and `append_user_reply_turn()` in `tests/test_agent.py`.
    - Deduplicate the 20-line inline card redraw block in `offer_clipboard_copy()` (`src/ui_prompt.py:1168-1187`) by calling the local `_redraw_box()` helper (`src/ui_prompt.py:1106`).
  - **English-only comments, test fixtures, and archive text (`src/reply.py`, `tests/`, `TODO_ARCHIVE.md`, from `B23`)**:
    - Replace remaining non-English comments, sample headers (such as `Chat-Lang`), and sample reply prose across `src/reply.py` (`_match_heredoc_terminator()` comment), `tests/test_bundle.py`, `tests/test_reply.py`, `tests/test_ui.py`, and `TODO_ARCHIVE.md` (`F104` example line) with English text, keeping neutral Unicode tokens (`café`, `日本語`) for multi-byte UTF-8 test cases.
- Acceptance criteria:
  - Zero unused top-level symbols, `globals().get(...)` indirections, or non-English prose/language tags remain in `src/`, `tests/`, `TODO.md`, or `TODO_ARCHIVE.md`.
  - `split_bundle_for_api()` delegates part partitioning to `classify_bundle_parts_for_api()`, and both `classify_bundle_parts_for_api()` and `append_user_reply_turn()` are covered in `tests/test_agent.py`.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass cleanly.

# 🎯 [NEXT] B35: Split src/reply.py and tests/test_reply.py into modular block parser and reply dispatch layers

- Depends on: B27 -> B31 -> B32
- Bump: `PATCH`
- Decompose `src/reply.py` and `tests/test_reply.py` (after `B27` removes the obsolete quote lexer) via programmatic AST slicing (`ast.parse` `node.lineno`..`node.end_lineno`) into two cohesive, single-responsibility source modules (~550-750L each) and two mirrored unit-test modules (`<= ~1000L` each):
  - **`src/reply_parse.py` (fence/heredoc matchers, two-pass block extraction & split-fence reassembly layer)**:
    - Fence, heredoc, and command-header regexes/matchers (`_match_heredoc_terminator()`, `_is_heredoc_terminator()`, `_match_closing_fence_line()`, `_strip_orphan_fences_preserving_heredocs()`, `_parse_reply_cmd_tokens()`, `_match_standard_reply_cmd_header()`, `_match_inline_reply_cmd_header()`, `_find_inner_heredoc_close()`, `_is_inner_open_fence()`, `_strip_unclosed_trailing_backticks()`, `_strip_inline_prefix_fences()`).
    - Outer heredoc boundary detection, split-payload reassembly, reasoning/prose cleaners, `extract_done_marker()`, and two-pass `extract_reply_block()` (`_count_available_delim_terminators()`, `_find_outer_heredoc_end_detailed()`, `_clean_trailing_prose()`, `_reassemble_split_payload_with_meta()`, `_reassemble_split_payload()`, `_find_unmatched_open_fence()`, `_clean_reply_reasoning()`, `extract_done_marker()`, `extract_reply_block()`).
  - **`src/reply.py` (protocol diagnostics, clipboard/API normalization & session CLI dispatch layer)**:
    - Prompt-injection detection and protocol violation reminders (`_detect_output_prompt_injection_warning()`, `_format_discarded_refs_range()`, `format_protocol_reminder_lines()`).
    - Clipboard validation, API tool-script normalization, session/fix-target resolution, and `cmd_run_reply()` (`_candidate_session_tiers()`, `_is_non_reply_clipboard_artifact()`, `clipboard_reply_error()`, `normalize_api_tool_script()`, `_resolve_reply_session()`, `_resolve_latest_fix_target()`, `cmd_run_reply()`).
  - **Build & mirrored test modules (`build.py`, `tests/test_reply_parse.py`, `tests/test_reply.py`)**:
    - Update `MODULE_ORDER` in `build.py` to `..., "reply_parse.py", "reply.py", ...` preserving top-down single-file assembly without `globals().get(...)` indirection.
    - Split `tests/test_reply.py` into mirrored `tests/test_reply_parse.py` and `tests/test_reply.py` grouped by domain behavior without task-ID prefixes.
- Acceptance criteria:
  - Both `src/reply_parse.py` and `src/reply.py` have a single clear architectural responsibility and stay within ~500-800 lines.
  - Both `tests/test_reply_parse.py` and `tests/test_reply.py` mirror their corresponding `src/` modules and stay under ~1000 lines.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass cleanly with zero symbol drift.

# 🎯 [NEXT] B33: Align test suite with Python rules: safe_repr override, postponed annotations, in-process CLI checks, and mirrored test files

- Depends on: B27 -> B31 -> B32 -> B35
- Bump: `PATCH`
- Bring `tests/` and `src/header.py` into full compliance with `vitalio/agents-rules:lang/python` and testing layout rules:
  - **Bounded `safe_repr` diagnostics (`tests/helpers.py`)**: override `unittest.case.safe_repr = lambda obj, short=True: unittest.util.safe_repr(obj, short=short)` in `tests/helpers.py` so failed `assertIn` / `assertNotIn` assertions truncate large buffers instead of dumping full text with `short=False`.
  - **Postponed annotations rule (`from __future__ import annotations`)**: remove unnecessary `from __future__ import annotations` from files that have no annotations (`src/header.py`, `tests/test_config.py`, `tests/test_inspect_cmd.py`, `tests/test_ui_markdown.py`, `tests/test_ui_ribbon.py`) or only Python 3.9-compatible annotations (`tests/test_agent.py`, `tests/test_bundle.py`, `tests/test_cli.py`, `tests/test_fix.py`, `tests/test_reply.py`, `tests/test_safety.py`, `tests/test_ui.py`, `tests/test_ui_dialogue.py`, `tests/test_ui_history.py`, `tests/test_ui_sections.py`), keeping it only in files whose annotations use `X | Y` or forward references.
  - **In-process CLI tests (`tests/test_cli.py`)**: replace redundant `self._run_subprocess([str(SCRIPT), "-h"])` calls in `test_help_layout_width_and_alignment`, `test_help_lists_session_inspection_flags`, and `test_done_cli_flags_and_help` with in-process `self._run(...)` (keeping a single process-boundary smoke test in `test_help_and_version`), and test `build.main(["-h"])` / `build.main(["--check"])` in-process instead of spawning `subprocess.run([sys.executable, str(ROOT / "build.py"), ...])`.
  - **Mirrored modular test files (`tests/test_*.py`)**: split oversized `tests/test_bundle.py` (2498L) and `tests/test_ui.py` (2447L) into mirrored test modules matching `src/` (`tests/test_bundle_parse.py`, `tests/test_bundle_plan.py`, `tests/test_bundle_view.py`, `tests/test_ui_info.py`, `tests/test_ui_prompt.py`).
- Acceptance criteria:
  - `tests/helpers.py` overrides `unittest.case.safe_repr` to default `short=True`.
  - Only files using Python 3.10+ annotation syntax (`|`) or forward references import `from __future__ import annotations`.
  - Every `src/<module>.py` (except `header.py`) has a corresponding `tests/test_<module>.py`, and no test file exceeds ~1200 lines.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass cleanly.

# 🎯 [NEXT] B34: Mark generated single-file run executable as -diff in .gitattributes

- Depends on: B27 -> B31 -> B32 -> B35 -> B33
- Bump: `PATCH`
- Add `.gitattributes` at the repository root marking the generated standalone executable `run -diff` so `git diff`, `git show`, and `git log -p` omit duplicated multi-thousand-line text patches from the built artifact while preserving `--stat` summaries and explicit `git diff --text` inspection.
- Acceptance criteria:
  - `.gitattributes` marks `run -diff` so default `git log -p -1 -- run` omits the generated text patch while `git diff --text` remains available.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass cleanly.

# 🎯 [NEXT] B36: Normalize inline progress command width, whitespace, and multiline span suffix

- Depends on: B27 -> B31 -> B32 -> B35 -> B33 -> B34
- Bump: `PATCH`
- Unify single-line operation description formatting across `_ProgressLineFilter._format_step_banner()` and `_ProgressLineFilter._format_step_done()` in `src/runner.py`:
  - **Whitespace collapsing**: normalize `info["desc"]` runs of whitespace, tabs, and indentation across newlines via `re.sub(r"\s+", " ", raw_desc).strip()` instead of `.replace("\n", " ")` so multiline commands (`node -e`, `jq`, `awk`, `curl`) do not waste terminal columns on leading indentation.
  - **Display-width single-row invariant**: size `_format_step_banner()` strictly against `_hr_width()` (accounting for the leading `▸ ` / `> ` arrow prefix) and truncate via `display_width()` / `_truncate_width()` instead of `max(40, _hr_width() - 4)` and `len(desc)`, preventing multi-row terminal wrapping on narrow terminals (`< 44` columns) or wide Unicode tokens (such as `café` or `日本語`) so `\033[1A\r\033[2K` in `_format_step_done(..., collapsed=True)` always clears the entire banner cleanly.
  - **Multiline `(<N> lines)` truncation suffix**: when a truncated operation spans multiple script lines (`end_line > line` in `step_map[step_num]`, `N = end_line - line + 1 >= 2`) and its `desc` does not already include a line-count summary (`python` / heredoc `N lines`), preserve a trailing `... (<N> lines)` suffix whenever the available column budget fits both a non-empty command prefix and the suffix (falling back to standard `...` truncation on very narrow widths) across both `_format_step_banner()` and collapsed `_format_step_done()`.
- Add unit tests in `tests/test_runner.py` (and update progress expectations in `tests/test_ui.py` if needed) covering multiline indentation collapsing, `... (<N> lines)` suffix preservation and narrow-width fallback, wide Unicode `display_width()` truncation, and strict `<= _hr_width()` single-row bounds.
- Acceptance criteria:
  - Both `_format_step_banner()` and collapsed `_format_step_done()` collapse internal whitespace runs and never exceed `_hr_width()` display columns across narrow terminals and wide Unicode characters.
  - Truncated multiline non-`python`/non-heredoc operations append `... (<N> lines)` when width permits and omit the suffix when the command fits without truncation or when `desc` already reports line count.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass cleanly.

# 🎯 [NEXT] F106: Add model-order (system/user) view mode and interactive toggle to --bundle-plan and START SESSION info

- Depends on: F102
- Depends on: F108
- Depends on: F126
- Depends on: B27 -> B31 -> B32 -> B35 -> B33 -> B34 -> B36
- Bump: `MINOR`
- Move the dynamic session preamble below the static `[system]` prefix in `<session>/0` and add an explicit model-delivery order view mode alongside the source-chain tree in `src/bundle.py`, `src/bundle_plan.py`, `src/bundle_view.py`, `src/ui_ribbon.py`, `src/ui_info.py`, `src/ui_sections.py`, `src/header.py`, and `README.md`:
  - **Cache-friendly `<session>/0` prefix ordering (`src/bundle.py`, `src/bundle_plan.py`, `src/agent.py`)**:
    - Move the dynamic session preamble (`Session`, `Next-Block`, `Workdir`, `Sandbox`, `Date`, `Role`, `Task`, `Title`) in `<session>/0` (`format_start_bundle()` and `reconcile_bundle_plan()`) below the static `===== Rules =====` (and root `AGENTS.md`) prefix and immediately above dynamic `cmd` / `file` sections and `===== Prompt =====`, so flat text/clipboard chat sessions share the exact same byte-identical `[system]` -> `[user]` cache-friendly prefix order from token 0 as built-in API mode (`split_bundle_for_api()`) and `--bundle-plan --order`.
    - Keep `_update_bundle_text_header()` and preamble header parsing working cleanly when the session header block sits after the static `[system]` prefix.
  - **Model-delivery order view (`--bundle-plan --order` and `Step 0` `b(undle)` panel toggle in `src/bundle_view.py`, `src/ui_ribbon.py`, `src/ui_info.py`, `src/ui_sections.py`, `src/header.py`)**:
    - Support `--order` (and `--tree`, default `--tree`) on `run --bundle-plan [<session>] [--order | --tree] [--json]`.
    - In `order` mode, render bundle parts strictly in their stitched prompt delivery order grouped under the two API message containers defined in `docs/adr/0001-built-in-api-agent-mode.md`: `[system]` (all `kind == "rule"` parts in exact `===== Rules =====` order plus root `AGENTS.md` `kind == "file"`) and `[user]` (`kind == "header"` session preamble followed by `cmd`, remaining `file`, and `prompt` parts in exact `line_start..line_end` order), displaying each part's canonical part index (without `lines` column per `F126`).
    - In the `Step 0` card's `b(undle)` panel in the fullscreen TUI, bind hotkey `o` (`o(rder): model/tree` in the bottom bar) to toggle live between the collapsible source-chain tree and the model-delivery order table while keeping part selection (`#1..#N`) synchronized with the `l(og)` panel (`Bundle` / `Part` tabs).
- Add unit tests in `tests/test_bundle.py`, `tests/test_bundle_plan.py`, `tests/test_bundle_view.py`, `tests/test_agent.py`, `tests/test_ui_ribbon.py`, `tests/test_ui_info.py`, and `tests/test_ui.py` covering cache-first `<session>/0` preamble placement, `--bundle-plan --order`, `[system]`/`[user]` grouping metrics, and interactive `o` mode toggling in `Step 0`.

# 🎯 [NEXT] D9: Design machine-readable --json runner contract and extract built-in LLM API client

- Depends on: F79
- Depends on: F83
- Depends on: B27 -> B31 -> B32 -> B35 -> B33 -> B34 -> B36 -> F106
- Author an ADR under `docs/adr/` (superseding the in-process LLM transport sections of `docs/adr/0001-built-in-api-agent-mode.md`) scoping `run` strictly as a zero-dependency single-file session ledger, static risk scanner (`src/safety.py`), OS sandbox executor (`bwrap` / `sandbox-exec`), clipboard handler, and lightweight `i(nfo)` bundle/step inspector, while delegating LLM API loops and rich fullscreen TUI frontends to external tools over a machine-readable CLI and filesystem contract.
- Define the `--json` / NDJSON CLI contract across `src/cli.py`, `src/runner.py`, `src/bundle.py`, `src/fix.py`, `src/safety.py`, and `src/inspect_cmd.py`:
  - `run --start --json [-p TEXT] [--session NAME] [--sandbox MODE]`: ingest `Bundle-Protocol: 1` `stdin` into `<session>/0` (running `Bundle-Post-Run` and persisting `bundle_plan` `[system]`/`[user]` part offsets from `F106`) and emit JSON (`session`, `session_dir`, `workdir`, `sandbox`, `next_step`, `headers`, `bundle_plan`).
  - `run --plan --json` and candidate step materialization (`"outcome": "proposed"` under `<session>/<step>/` with `block.sh` or `fix.py`, `plan.md` reasoning, syntax validation, and `src/safety.py` findings) for two-phase `plan -> approve -> execute` control without parsing TUI frames.
  - `run --headless -y [--json] <session>/<step>` (plus `--fix` and `--retry`): execute inside the isolated subshell/sandbox (`Bundle-Pre-Run`, `scrub_child_env()`, `Bundle-Post-Run`), persist `<step>/out` and `<step>/out.ansi`, and emit structured step completion JSON (`step`, `outcome`, `exit_code`, `duration_ms`, and formatted `[<session>/<step>]` LLM payload).
  - `run --done --json`, `run --list --json`, and `run --show --json` for external session inspection and lifecycle closure.
- Define the extraction and cleanup sequence to decompose into follow-up `F*`/`B*` tasks in `TODO.md` once the ADR is approved:
  - Remove built-in HTTP/SSE LLM provider transport, model profile/role routing, and `chat.json` compaction code (`src/agent.py`, `tests/test_agent.py`, `agents/run-api.md`, `EMBEDDED_RULE_API` in `src/header.py` and `build.py`, and model profile settings in `src/config.py`), while retaining pure `Bundle-Protocol: 1` `[system]`/`[user]` part classification in `src/bundle_plan.py` and `src/bundle_view.py` (`F106`) and keeping `scrub_child_env()` stripping provider and cloud secret environment variables (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `DEEPSEEK_API_KEY`, `RUN_BLOCK_API_KEY`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN`).
  - Freeze the built-in `run -i` / `i(nfo)` fullscreen inspector (`src/ui_ribbon.py`, `src/ui_info.py`, `src/ui_sections.py`) at its current lightweight zero-dependency bundle, step, and output inspection scope.

# 🎯 [NEXT] D6: Design session execution policies and post-step revert guards

- Depends on: D4, F114
- Evaluate declarative session-level execution constraints, granular per-step sandbox permissions, and network domain allowlisting on top of `Bundle-Workdir` and `Bundle-Mount` (`F114`) in `meta.json` / `context-bundle-protocol` preamble headers (`src/bundle.py`, `src/config.py`, `src/runner.py`, `src/safety.py`, `src/ui.py`, `src/ui_ribbon.py`, `src/ui_dialogue.py`):
  - Role & path write policies: support role-based allowed write globs (e.g. `role=plan` restricted to `TODO*.md`, `role=design` restricted to `docs/adr/**`, `AGENTS.md`, and `TODO*.md`, `role=review` restricted to `TODO*.md`), hard blocks on destructive patterns (`rm -rf /`, `rm -rf ~`, outside-`Workdir` deletes, `.git/hooks` or `~/.ssh` tampering), and pre-step working-tree snapshots (`git stash create`) with one-key revert in `END STEP` / `Step #: Output` `a(ctions)` (or automatic rollback on policy violation).
  - Granular per-step sandbox elevation in `START STEP` / `Step #: Input`: building on the tool-agnostic `Bundle-Workdir` and `Bundle-Mount` file/directory mounts from `F114` (keeping `run-block` completely decoupled from `todo-md` file formats), default to `nonet` / `strict` OS-level isolation (`bwrap` / `sandbox-exec`, hiding `~` and `~/.ssh` so even obfuscated Python/Node commands triggered by a prompt injection cannot exfiltrate secrets or access the network at the syscall level), detect when a step requires network access (`git push`/`pull`, `curl`) or extra directory mounts in `src/safety.py`, and let the user grant one-step network or extra-folder access interactively in `START STEP` (`s(andbox)` in inline cards, or an `a(ctions)` choice / non-conflicting hotkey in the fullscreen `Step #: Input` card where `s` focuses `s(cript)`) without disabling isolation for the rest of the session.
  - Network domain allowlist proxy (`allowed_domains`): design a lightweight stdlib-only localhost HTTP `CONNECT` / SOCKS proxy inside the parent `run` process bridged into the `nonet` / `strict` sandbox so steps can be restricted to explicit trusted domains (e.g. `github.com`, `api.github.com`, `pypi.org`) while blocking all direct outbound sockets, arbitrary domains, and DNS exfiltration.
- Cover enforcement, per-step permission prompts, domain proxy filtering, and rollback semantics in `tests/test_runner.py`, `tests/test_safety.py`, and `tests/test_ui.py`.

# 🎯 [NEXT] D7: Design pre-flight sandbox dry-run preview via temporary git worktree

- Depends on: D6
- Explore an optional pre-flight simulation mode (`src/config.py`, `src/runner.py`) that executes a candidate block inside a temporary lightweight `git worktree` (or isolated copy) before touching the main working tree.
- Define how actual mutated files and diff summaries are presented in `START STEP` (`src/ui.py`, `src/safety.py`), how cleanup and non-Git fallbacks behave, and how to test safely in `tests/test_runner.py` and `tests/test_safety.py`.

# 🎯 [NEXT] D5: Design tamper-evident hash chain and parent-step verification for session history

- Depends on: D4
- Evaluate storing a SHA-256 digest per executed step (covering script text, exit code, output, and post-step state fingerprint) linked via `prev_hash` in `src/runner.py`.
- Clarify protocol details for optional parent-hash anchoring in `Next-Block` headers (`agents/run.md`), a `run --verify <session>` integrity check in `src/cli.py`, and test coverage in `tests/test_runner.py` and `tests/test_cli.py`.

# 🎯 [NEXT] D8: Design explicit parent-step DAG lineage for session branches and retries

- Depends on: D5
- Depends on: F116
- Depends on: F126
- Explore recording explicit `parent_step` / `parent_hash` metadata for every step, `--fix` patch (`s1/1_1`), and `--retry` run in `src/runner.py` so session history forms an unambiguous DAG rather than relying solely on lexical step names.
- Align the parent-step DAG and time-travel model with the multi-card state ribbon (`Step 0`, `Step #: Input`, `Step #: Output`) from `F126`:
  - Support two distinct branching points on the card ribbon: pre-execution branching from `Step #: Input` (`parent_step = k - 1`: re-generating, editing, or patching a proposed `Reasoning` + `Script` reply against the post-`k-1` workspace state) and post-execution branching from `Step #: Output` (`parent_step = k`: forking from a completed step `k`'s `Result`/`Output` by editing or adding a user `Prompt` in `p(rompt)` or reverting the workspace snapshot).
  - Define how branch lineage is inspected in `--list` / `--show` and navigated via `[`/`]` and `{`/`}` across the card ribbon in the TUI, and how it is verified in `tests/test_runner.py` and `tests/test_cli.py`.

# 🎯 [NEXT] F123: Add session archiving to run --clean (with --purge for deletion) and auto-archiving on session completion

- Depends on: F126
- Depends on: B27 -> B31 -> B32 -> B35 -> B33 -> B34
- Bump: `MINOR`
- Scope: session archiving, `--clean` / `--purge`, and auto-archive on completion (`src/inspect_cmd.py`, `src/session_meta.py`, `src/config.py`, `src/cli.py`, `src/header.py`, `README.md`).
- **Archive-by-default in `run --clean` with explicit `--purge` for deletion**:
  - Update `run --clean [--keep N | --older-than DAYS | --max-size MB | --all] [--purge] [--yes] [session...]` so that by default it packs target session directories (including `<step>/reply.raw` and `<session>/chat.json`) into `<base_dir>/archive/<session>.tar.gz` and removes the unpacked directory from active `<base_dir>/`, while `--purge` permanently deletes target sessions (and/or matching archives).
- **Auto-archiving on session completion (`--done` and fullscreen TUI completion)**:
  - Automatically archive completed sessions upon `run --done` (or fullscreen TUI session completion), controlled by `auto_archive` / `RUN_BLOCK_AUTO_ARCHIVE`.
- **Archive listing & transparent restoration**:
  - Surface archived sessions in `run --list` (or `run --list --archive`) and transparently unpack/read archived sessions when accessed via `run -i <session>`, `run --show <session>`, or `run --retry <session>`.
- Add unit tests in `tests/test_inspect_cmd.py` and `tests/test_cli.py`.

# ⏸️ [HOLD] D4: Design workspace state fingerprinting and drift detection across steps — *Defer workspace fingerprinting, sandbox policies, and step-DAG lineage until after --json runner extraction (D9)*

- Depends on: F92, F93
- Explore computing a lightweight workspace state fingerprint (`state_before` / `state_after`, e.g. Git `HEAD` + status/diff digest or non-Git directory metadata hash) around step execution in `src/runner.py`.
- Define how state drift between consecutive steps (manual edits or external processes modifying files after the previous step's `state_after`) is detected, surfaced in `src/ui.py` (`START STEP` / `END STEP`), and classified as mutating vs read-only in `src/safety.py` and `tests/test_runner.py` and `tests/test_safety.py`.
