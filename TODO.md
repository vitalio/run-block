# 🎯 [NEXT] B27: Recover run blocks prefixed by inline prose/backtick without matching inline or nested examples — *changes requested: prose if/for & s1 template swallowing, backticked quotes in prefix, Python escapes/comments in RUN_FIX*

- Bump: `PATCH`
- Update `extract_reply_block()` and `_find_outer_heredoc_end_detailed()` in `src/reply.py` so a `run <session>/<step> <<'RUN_BLOCK'` (or `--fix` / `RUN_FIX`) block prefixed on the same line by prose and/or an inline single backtick (e.g., ``Here is why it failed: `run s141/1 <<'RUN_BLOCK'``) is recovered instead of failing with `no executable ... block found`:
  - Require an explicit matching closing terminator (`RUN_BLOCK` / `RUN_FIX`, optionally with a trailing inline backtick or glued closing fence) when recovering an inline-prefixed header, move the leading prose before `run` into `reasoning`, strip any trailing single backtick after the terminator, and mark the block as repaired (`repaired` / protocol violation) so the step output emits the column-0 triple-backtick reminder.
  - Guard against false positives from inline or nested examples:
    - Ignore single-line closed inline code spans (such as `` `run s1/1 <<'RUN_BLOCK'` ``) and prose mentions without a matching body and closing terminator, especially when a properly formed `run` block follows later in the reply.
    - Inside an outer `RUN_BLOCK` / `RUN_FIX`, ensure `_find_outer_heredoc_end_detailed()` tracks nested `nested_delim_depth` for inline-prefixed example headers that have a paired inner terminator (`later_terms >= nested_delim_depth + 2`) while ignoring closed inline code mentions so nested examples inside a real block never prematurely close or split the outer block.
- Acceptance criteria:
  - Replies with leading prose and a single backtick before `run <session>/<step> <<'RUN_BLOCK'` (closed by `RUN_BLOCK` or ``RUN_BLOCK` ``) extract the executable script, preserve leading prose as `reasoning`, and record the formatting repair reminder.
  - Inline closed backtick examples (`` `run s1/1 <<'RUN_BLOCK'` ``) in prose before a real `run` block are ignored in favor of the real block, and prose mentions without a matching terminator are not executed.
  - Example `run` blocks embedded inside the body of a real outer `RUN_BLOCK` (both column-0 and inline-prefixed with a paired terminator, or closed inline backtick mentions) do not prematurely terminate or corrupt the outer block.
  - Add unit tests in `tests/test_reply.py` covering inline-prefixed `run` blocks, inline closed examples before a real block, and nested example blocks inside an outer `RUN_BLOCK`.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass cleanly.

- Review (aad81f1 — changes requested):
  - Delivered & verified:
    - Inline-prefixed `run <session>/<step> <<'RUN_BLOCK'` and `run --fix <session>/<step> <<'RUN_FIX'` blocks closed by `RUN_BLOCK` / `RUN_FIX` or a trailing single backtick (`_match_heredoc_terminator()`, `_match_inline_reply_cmd_header()`, `extract_reply_block()` in `src/reply.py`) are recovered, mark `repaired=True`, and emit the column-0 triple-backtick protocol reminder via `format_protocol_reminder_lines()`.
    - Single-line backtick-closed code spans and unterminated prose mentions without a matching terminator are rejected when followed by a simple single-terminator `run` block (`_inline_header_swallows_later_block()`), and basic nested examples in `tests/test_reply.py` pass (`python3 build.py --check` and 312 unit tests pass).
  - To fix:
    1. `src/reply.py` (`_find_outer_heredoc_end_detailed()`, `_inline_header_swallows_later_block()`, `_reassemble_split_payload_with_meta()`, and `extract_reply_block()` `next_hdr_idx` scan): prevent unpaired inline mentions or shell `#` comments inside an outer `RUN_BLOCK`/`RUN_FIX` from corrupting the outer block or swallowing trailing blocks. Currently `later_terms` counts `_is_heredoc_terminator()` across the entire remainder of `lines` without skipping inner non-`RUN_*` heredocs (`ANY_HEREDOC_OPEN_RE`, such as `<<'PY'` or `<<'EOF'`) and without bounding at outer block/fence boundaries, while `_match_inline_reply_cmd_header()` also matches `#` comment lines inside script bodies. As a result: (a) an outer `RUN_BLOCK` containing a `#` comment (or an unpaired string literal) with an unclosed inline `run s1/1 <<'RUN_BLOCK'` prefix before a `python3 - <<'PY'` heredoc that embeds `RUN_BLOCK` increments `nested_delim_depth` to `1`, skips the `PY` heredoc body without decrementing, consumes the real outer terminator, and either truncates the script mid-heredoc (because `next_hdr_idx` in `extract_reply_block()` also scans inside `ANY_HEREDOC_OPEN_RE` bodies) or leaves a literal trailing `RUN_BLOCK` line in `payload`; and (b) an outer `RUN_BLOCK` containing a `#` comment with an unclosed inline `run s1/1 <<'RUN_BLOCK'` prefix followed by a trailing hallucinated `run s141/2 <<'RUN_BLOCK'` block counts both blocks' terminators (`later_terms == 2`), treats step 1's terminator as inner, and swallows the intervening Markdown prose and step 2's body into step 1's executable `payload`. Ensure comment lines and unpaired mentions inside an outer block never consume the outer terminator or swallow subsequent blocks, skip inner non-`RUN_*` heredocs consistently when counting terminators and scanning `next_hdr_idx`, and add regression tests in `tests/test_reply.py` covering both cases.
    2. `src/reply.py` (`HEREDOC_RUN_TAIL_RE` and `_match_inline_reply_cmd_header()`): reject single- or double-quoted closed inline command mentions in prose such as `Do not write 'run s141/1 <<RUN_BLOCK'` or `"run s141/1 <<RUN_BLOCK"` at end of line. Because `HEREDOC_RUN_TAIL_RE` matches leading and trailing quotes around `RUN_BLOCK`/`RUN_FIX` independently, an unquoted `<<RUN_BLOCK` inside surrounding prose quotes consumes the closing prose quote as part of the heredoc token; if later prose mentions `RUN_BLOCK` on its own line before the real fenced block, `extract_reply_block()` executes the intervening prose as bash and discards the real block as trailing. Require balanced heredoc delimiter quoting (a trailing quote after `RUN_BLOCK`/`RUN_FIX` is only part of the heredoc operator when paired with the matching opening quote after `<<` / `<<-`) and reject closed quoted inline mentions in prose, adding unit tests in `tests/test_reply.py`.
    3. `src/reply.py` (`extract_reply_block()` and `_match_inline_reply_cmd_header()`): strip opening Markdown fence tokens from `reasoning` when recovering an inline-prefixed block. Currently `start_line` only steps back over a preceding `FENCE_OPEN_RE` line when `inline_prefix is None` (`src/reply.py:814`), and `_match_inline_reply_cmd_header()` strips trailing backticks but not a trailing inline opening fence token (such as prose followed by an opening `bash` fence and inline `run s141/1 <<'RUN_BLOCK'` on the same line), leaving raw opening fence lines/tokens inside `reasoning` (and `<step>/plan.md`) once `chosen_inline_prefix` is appended. Ensure preceding or inline opening Markdown fences are stripped cleanly from `reasoning` and covered in `tests/test_reply.py`.

- Review (1d04f88 — changes requested):
  - Delivered & verified:
    - Non-`RUN_*` inner shell heredocs (`_find_inner_heredoc_close()`) and `#` shell comments inside outer blocks are skipped when scanning terminators and `next_hdr_idx`, preventing truncation inside `<<'PY'` heredocs (`src/reply.py`, `tests/test_reply.py`).
    - Balanced heredoc delimiter quoting (`HEREDOC_RUN_TAIL_RE`) rejects closed quoted prose mentions where the quote immediately precedes `run` (e.g. `'run s141/1 <<RUN_BLOCK'`), and immediately preceding or same-line opening fence tokens are stripped from `reasoning` when `chosen_inline_prefix` is non-empty (`python3 build.py --check` and 312 unit tests pass).
  - To fix:
    1. `src/reply.py` (`_inline_header_swallows_later_block()`, `_count_available_delim_terminators()`, `_find_outer_heredoc_end_detailed()`, and `_reassemble_split_payload_with_meta()`): handle unpaired inline mentions outside `#` comments / inner heredocs (e.g. inside `: '...'` strings) and later inline-prefixed headers consistently:
       - When an inline-prefixed outer block contains an unpaired inline mention (such as `Here is why it failed: ` + backtick + `run s141/1 <<'RUN_BLOCK'` containing `: '\nUnpaired: ` + backtick + `run s1/1 <<"RUN_BLOCK"\n'`), `_inline_header_swallows_later_block()` matches the unpaired mention with `avail_before_end == 0 < 1` and rejects the real outer header; `extract_reply_block()` then matches the inner unpaired mention line itself (`session="s1"`, mid-script payload `"'\necho ...\n"`) or skips step 1 in favor of a trailing hallucinated `s141/2` block.
       - `_count_available_delim_terminators()` tracks `pending_standalone_hdrs` only for `_match_standard_reply_cmd_header(ln)`, ignoring `_match_inline_reply_cmd_header(ln)`. Consequently, an unfenced (or inline-prefixed) outer block with an unpaired mention followed by a trailing inline-prefixed hallucinated block counts step 2's terminator into `later_terms` (`2 >= 2`) and swallows intervening prose plus step 2's body into step 1's `payload`; and `_reassemble_split_payload_with_meta()` increments `nested_depth` twice when an unpaired mention precedes a paired inline-prefixed nested example, leaving a literal trailing delimiter line in the reassembled script. Ensure unpaired mentions never reject/corrupt an outer block, leave a trailing delimiter in split payloads, or swallow/activate trailing blocks, and cover these cases in `tests/test_reply.py`.
    2. `src/reply.py` (`REPLY_CMD_HEADER_RE`, `SPLIT_HEADER_RE`, `_match_standard_reply_cmd_header()`, and `extract_reply_block()`): prevent single-word leading prose before `run` (such as `Now run s141/1 <<'RUN_BLOCK'` or `Never run s141/2 <<'RUN_BLOCK'`) from matching `_match_standard_reply_cmd_header()` via `(?:[A-Za-z0-9_./-]+\s+)?run\b` with `inline_prefix = None`. Currently: (a) on a real block `Now run s141/1 <<'RUN_BLOCK'`, `"Now"` is dropped from `reasoning` and `repaired` stays `False`; (b) an unterminated prose mention `Never run s141/1 <<'RUN_BLOCK'\nwithout fences.` enters the `inline_prefix is None` unterminated fallback and returns `ok=True` with `payload="without fences.\n"`; and (c) `Never run s141/2 <<'RUN_BLOCK'` before a real fenced block swallows intervening prose and the real header into `payload`. Preserve legitimate shell/interpreter wrappers (such as `python3 run ...`, `bash run ...`, `sh run ...`, `env run ...`, or path-qualified executables) while treating prose words before `run` as inline prose prefixes requiring an explicit terminator, and add unit tests in `tests/test_reply.py`.
    3. `src/reply.py` (`_match_inline_reply_cmd_header()`): reject closed single-quoted inline prose mentions that contain tokens before `run` and single-quote the heredoc delimiter (such as `Avoid 'inline run s141/1 <<'RUN_BLOCK'` or `Do not write 'foo && run s141/1 <<'RUN_BLOCK'`). Currently double-quote parity is checked across `raw_prefix`, whereas single quotes are checked only immediately before `run`, allowing `HEREDOC_RUN_TAIL_RE` to pair the prose closing `'` with the delimiter's opening `'` and execute subsequent prose before a real fenced block if the delimiter word appears in prose. Reject unclosed non-apostrophe opening single-quote spans in `raw_prefix` (preserving English contractions like `It's` and `let's`) and cover in `tests/test_reply.py`.
    4. `src/reply.py` (`extract_reply_block()` and `_clean_reply_reasoning()`): prevent fence corruption and multi-line opening fence leaks in `reasoning` on inline-prefixed blocks:
       - When preceding prose ends with a closed fenced code block (e.g. `Expected output:` followed by a closed `text` fence) and the recovered header's stripped `inline_prefix` is empty (such as an opening `bash` fence + inline `run` on the same line, or `- ` + backtick + `run ...`), `_clean_reply_reasoning()` pops the prose block's closing fence via `FENCE_CLOSE_RE`, leaving an unclosed fenced block in `reasoning`.
       - When an unmatched opening fence line precedes one or more prose lines before the inline-prefixed `run` header line (e.g. an opening `bash` fence, `"First prose line."`, then `"Second: "` + backtick + `run s141/4 <<'RUN_BLOCK'`), `start_line` only checks `prev_nb` and leaves the unmatched opening fence line inside `reasoning`. Preserve balanced prose closing fences, strip enclosing unmatched opening fence lines from `reasoning`, and add regression tests in `tests/test_reply.py`.

- Review (a927c37 — changes requested):
  - Delivered & verified:
    - Single-word leading prose prefixes before `run` (`Now run ...`, `Never run ...`) vs legitimate shell/interpreter wrappers (`_STD_RUN_CMD_PREFIX` in `REPLY_CMD_HEADER_RE` and `SPLIT_HEADER_RE`), multi-token prose quotes (`_is_prose_apostrophe()`, `_has_unclosed_quote_span()`), and CommonMark fence / multi-line unmatched opening fence handling in `reasoning` (`_find_unmatched_open_fence()`, `_clean_reply_reasoning()`, `extract_reply_block()`) work as specified.
    - Quoted unpaired mentions inside bash `: '...'` and basic triple-quoted `RUN_FIX` blocks, adjacent quote closes (`q_end < limit`), and cross-delimiter examples inside `: '...'` / `if false; then ... fi` pass (`python3 build.py --check` and 312 unit tests pass).
  - To fix:
    1. `src/reply.py` (`_inline_header_swallows_later_block()` and `_shell_compound_straddles()`): prevent unterminated inline prose mentions from stealing a later block's terminator, executing prose as bash, and discarding the real block:
       - `_SHELL_COMPOUND_OPEN_RE` (`r"^\s*(if|for|while|until|case)\b"`) matches ordinary wrapped English prose lines starting with `if`, `for`, `while`, `until`, or `case` (without requiring shell compound syntax such as `then` / `do` / `in` or rejecting intervening Markdown fence lines), the post-`split_idx` scan (`for k in range(split_idx + 1, end_idx):`) checks `m_close.group(1) in active` without tracking compound blocks opened after `split_idx`, and `_inline_header_swallows_later_block()` bounds `_compute_shell_quote_closes(lines, body_start, end_idx)` at `end_idx` instead of `len(lines)` (leaving multiline quotes that close after `end_idx` absent from `quote_close`). As a result: (a) an unterminated inline prose mention (e.g. `Do not emit ` + backtick + `run s141/1 <<'RUN_BLOCK'`) followed by a prose line starting with `if` or `for` (e.g. `if you want clean fences.` or `for inline headers when recovering.`) and a real inline-prefixed `run s141/2 <<'RUN_BLOCK'` block containing `if ...; then ... fi` or `for ...; do ... done` pairs the prose word with step 2's own `fi`/`done` and executes the intervening prose plus step 2's header as step 1; and (b) an unterminated inline `RUN_BLOCK` mention followed by `if fences are missing.` and a fenced column-0 `run --fix s141/1 <<'RUN_FIX'` block containing `old = """\nfi\nRUN_BLOCK\n"""` pairs prose `if` with `fi` inside `old` and swallows the prose and `run --fix` header as a `normal` `RUN_BLOCK`.
       - At the fallthrough where `avail_before_end < len(nested_bounds) + 1` (meaning `end_idx` is `j`'s own direct terminator), `if outer_session not in (None, "s1") and parsed_j.get("session") == "s1": continue` unconditionally ignores `j`. Consequently, an unterminated active-session prose mention (e.g. `Earlier you wrote ` + backtick + `run s141/1 <<'RUN_BLOCK'`) followed by an inline-prefixed `s1/1` template example (closed by `RUN_BLOCK`) and a real `run s141/2 <<'RUN_BLOCK'` block steals `s1/1`'s terminator, executes the intervening prose as `s141/1`, and discards the real `s141/2` block as trailing. Ensure unterminated prose mentions never swallow a later `s1/1` example or subsequent real block while preserving genuine shell compound blocks inside an outer `RUN_BLOCK`, and add regression tests in `tests/test_reply.py`.
    2. `src/reply.py` (`_has_unclosed_quote_span()` and `_match_inline_reply_cmd_header()`): skip closed inline backtick code spans in `raw_prefix` when checking for unclosed prose quotes. Currently `_has_unclosed_quote_span()` scans inside closed Markdown code spans (such as `Handle ` + backtick + `'` + backtick + ` token: ` + backtick + `run s141/1 <<'RUN_BLOCK'`, `Handle ` + backtick + `"` + backtick + ` token: ...`, or multi-backtick spans wrapping a quote), treats the backticked quote character as opening an unclosed prose quote across `raw_prefix`, and rejects the block (`ok=False`). Ignore quotes inside closed backtick code spans in `raw_prefix` (keeping any unclosed trailing opener backtick before `run` intact and still rejecting prose-quoted mentions like `Avoid 'inline run s141/4 <<'RUN_BLOCK'`) and cover in `tests/test_reply.py`.
    3. `src/reply.py` (`_compute_shell_quote_closes()` and callers): handle Python backslash escapes inside single-quoted literals and `#` comments without leading shell delimiters in `RUN_FIX` payloads. Currently `_compute_shell_quote_closes()` only skips `\'` for ANSI-C single quotes and only starts inline `#` comments after `" \t;|&("`. In an inline-prefixed `run --fix s141/1 <<'RUN_FIX'` block containing Python `a = 'it\'s'`, `a = '\''`, or `x = 1# check 'quote` above a triple-quoted string `b = """\nUnpaired: ` + backtick + `run --fix s141/1 <<"RUN_FIX"\n"""` (or `b = """\nrun --fix s1/1 <<"RUN_FIX"\n"""`), the closing `'` of `'it\'s'` (or the comment's `'`) opens a phantom unclosed single-quoted span across the remainder of the script (`quote_close == {}`); `_inline_header_swallows_later_block()` then rejects the outer `s141/1` header and `extract_reply_block()` matches the inner mention line itself with truncated `payload='"""\ntext = ...\n'`. Support Python quote/comment lexical rules on `RUN_FIX` payloads without regressing POSIX shell single-quote rules on `RUN_BLOCK`, and add regression tests in `tests/test_reply.py`.

# 🎯 [NEXT] D4: Design workspace state fingerprinting and drift detection across steps

- Depends on: F92, F93
- Explore computing a lightweight workspace state fingerprint (`state_before` / `state_after`, e.g. Git `HEAD` + status/diff digest or non-Git directory metadata hash) around step execution in `src/runner.py`.
- Define how state drift between consecutive steps (manual edits or external processes modifying files after the previous step's `state_after`) is detected, surfaced in `src/ui.py` (`START STEP` / `END STEP`), and classified as mutating vs read-only in `src/safety.py` and `tests/test_runner.py` and `tests/test_safety.py`.

# 🎯 [NEXT] B31: Fix SESSION COMPLETED prompt arrow, SYNTAX ERROR/NOT RUN info dialogue, stale out.ansi on --retry, Python 3.9 --fix EOL hint, and post-DONE rule/doc sync

- Depends on: B27
- Bump: `PATCH`
- Consolidates `B24` and `B26`.
- Fix cross-component runtime defects, embedded rule clarifications, and documentation drift:
  - **Double `-> ->` prompt prefix in `_guard_completed_session()` (`src/runner.py:1525`)**: pass `"Reopen session {session}?"` (without a leading `"-> "`) to `prompt_yes_no_box()`, which already prepends `"-> "` (`src/ui_prompt.py:216`), so the terminal prompt renders `"-> Reopen session <session>? [y/N/i(nfo)]:"` instead of `"-> -> Reopen session <session>?"`.
  - **Missing `Actions` dialogue when opening `i(nfo)` from inline `SYNTAX ERROR` / `NOT RUN` cards (`src/ui_prompt.py:1146`)**: pass `dialogue="end"` whenever `not is_start_bundle` in `offer_clipboard_copy()` (matching `cmd_info_view()` in `src/inspect_cmd.py:336` and `_enter_end_step()` in `src/ui_dialogue.py:251`) so pressing `i` on `SYNTAX ERROR` or `NOT RUN` inline cards exposes `Copy to clipboard`, `Copy prompt only`, and `Paste from clipboard` on the `Step #: Output` card instead of `(no actions for this card)`.
  - **Stale `out.ansi` on `run --retry` (`src/runner.py:1762`)**: unlink `step_dir / STEP_OUT_ANSI_FILE` alongside `out`, `out.orig`, `meta.json`, `error`, and `aborted` in `cmd_retry()`.
  - **Python 3.9 `EOL` syntax error detection in `--fix` hint helper (`src/fix.py`, from `B24`)**: update `_fix_syntax_context()` to recognize Python 3.9's `"EOL while scanning string literal"` (`"EOL"`) alongside `"unterminated"`, `"continuation"`, `"unicode"`, `"unexpected character"`, and `"EOF"` in `SyntaxError.msg`, and add a unit test assertion in `tests/test_fix.py` (`test_fix_payload_shell_script_and_syntax_context`).
  - **Clarify persistent terminal availability after `[<session>] DONE` (`agents/run.md`, `agents/run-api.md`, from `B26`)**: update the `Session completion ([<session>] DONE)` bullet in both `agents/run.md` and `agents/run-api.md` (`<= 80` cols) to state that `[<session>] DONE` only concludes the current autonomous step chain, while the `{{cmd:run}}` block/tool protocol stays active across follow-up user turns (continuing sequentially from `<session>/<last_step + 1>` with `fix_target` unset), and update contract assertions in `tests/test_bundle.py` and `tests/test_agent.py`.
  - **Documentation & ADR sync (`README.md`, `docs/adr/0003-in-place-fullscreen-execution.md`)**:
    - Update `README.md` (`Boundary markers & hierarchical Parts table`) to remove the dropped `LINES` column from the `Parts` table description (`%`, `CHARS`, `~TOKENS`, `KIND`, `SOURCE`) and clarify that top/bottom `100.0%` `[total]` rows bracket `--bundle-plan` and inline `START SESSION` tables (`totals=False` in fullscreen `Step 0`).
    - Update `docs/adr/0003-in-place-fullscreen-execution.md` (`Decision` and `Rejected alternatives`) to match `AGENTS.md`, `README.md`, and `_execute_in_place()` (`src/runner.py:1395`), where scripts edited inside the fullscreen view are re-validated with `bash -n` and executed in place.
- Acceptance criteria:
  - `_guard_completed_session()` renders a single `-> Reopen session <session>? [y/N/i(nfo)]:` prompt.
  - Opening `i(nfo)` from inline `SYNTAX ERROR` and `NOT RUN` cards binds `dialogue="end"` on the head `Output` card.
  - `cmd_retry()` removes stale `out.ansi` files before re-running.
  - `_fix_syntax_context()` emits the `RUN_FIX` heredoc escaping hint on Python 3.9 `"EOL"` syntax errors.
  - `agents/run.md`, `agents/run-api.md`, `README.md`, and `docs/adr/0003-in-place-fullscreen-execution.md` match current protocol and execution behavior.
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

# 🎯 [NEXT] B33: Align test suite with Python rules: safe_repr override, postponed annotations, in-process CLI checks, and mirrored test files

- Depends on: B27 -> B31 -> B32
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

# 🎯 [NEXT] F134: Color-grade bold token counts in inline Stats rows, add fullscreen panel padding, and adopt muted green TUI palette

- Depends on: F126
- Depends on: F131
- Depends on: B27 -> B31 -> B32 -> B33
- Bump: `MINOR`
- Update inline card `Stats:` token styling (`src/ui.py`), fullscreen TUI panel vertical content padding and active header badge styling (`src/ui_layout.py`, `src/ui_ribbon.py`, `src/ui_sections.py`, `src/ui_pager.py`, `docs/adr/0004-two-card-tui-layout.md`), and the fullscreen TUI color palette (`src/ui_layout.py`, `src/ui_sections.py`):
  - **Inline card `Stats:` bold color-graded token span (`src/ui.py`)**:
    - Keep the `Stats:` header key dim/gray (`_KEY_COLOR = "\x1b[2m"`) and render all non-token segments of the `Stats:` value (`<N> chars`, `<duration>`, `(<N> parts)`, `(edited)`, and ` · ` separators) in normal unbolded default foreground text across all inline cards (`START SESSION`, `START STEP`, `END STEP`, `END SESSION`, `SYNTAX ERROR`, `NOT RUN`).
    - Remove whole-row bolding of `Stats:` above `LARGE_OUTPUT_WARN_BYTES` (`_bold_stats_header_lines()` from `F131`), keeping `LARGE_OUTPUT_WARN_BYTES = 100_000` solely for outbound large-output copy/send warnings and confirmations.
    - Render only the token span (`~<lo>–<hi> tokens` or `~<n> tokens`) always bold and color-graded by the upper token estimate (`hi`):
      - `<= 10_000` tokens: bold green (`\x1b[1;32m`);
      - `10_001 .. 30_000` tokens: bold yellow (`\x1b[1;33m`);
      - `> 30_000` tokens: bold red (`\x1b[1;31m`).
    - Handle wrapped `Stats:` continuation lines (`_colorize_kv_lines()` and `_wrap_box_line()`) when `~... tokens` wraps across lines on narrow cards (`MAX_CARD_COLS = 70` or narrower terminals) so bold+color SGR applies strictly to the token span without bleeding into surrounding fields or dropping across wraps.
  - **Fullscreen TUI vertical content padding inside panels & distinct header badge fill (`src/ui_layout.py`, `src/ui_ribbon.py`, `src/ui_sections.py`, `src/ui_pager.py`, `docs/adr/0004-two-card-tui-layout.md`)**:
    - Add `1` blank top padding row and `1` blank bottom padding row inside every non-collapsed card panel (`height > 0`: `Bundle`, `Reasoning`, `Script`, `Result`, `Log`, `Prompt`, `Actions`) in `render_card()` / `_card_section()` / `ribbon_panel_rows()` so panel content and `a(ctions)` pill buttons do not stick directly to horizontal divider rules (`╭─ ... ─╮`, `├─ ... ─┤`) or the card bottom border (`╰───╯`):
      - Keep collapsed panels (`height == 0`) at `0` body rows (single divider rule only).
      - Include the `+2` vertical padding rows in each non-collapsed panel's wanted row budget (including `Actions`: `len(actions) + 2`), degrading padding gracefully when terminal height squeezes a panel below `3` rows (`height == 2`: `1` top padding row + `1` content row; `height == 1`: `1` content row with `0` padding) so content is never hidden before padding collapses.
      - Size `state.heights[name]`, scroll clamping (`_follow_row`), and the right-aligned scroll range indicator (`1-N/M` in `_card_section`) strictly to visible content rows (`content_h`, excluding blank padding rows).
      - Maintain matching `1`-row top and bottom content padding in `F` full-screen panel zoom (`render_panel` / `_compose_pager_frame`) and `box_rows()`.
    - Keep the active panel title in `_card_rule()` (`├─ a(ctions) ───┤`) highlighted with a background fill badge, using a dedicated `"header"` badge fill in `THEME_PALETTE` distinct from the focused selected button fill (`bg="accent"` in `action_pill_rows()`): deeper muted forest-green fill (`bg="header"`, bold light `fg="text"`) on the active panel header badge versus lighter sage-accent fill (`bg="accent"`, bold `fg="dark"`) on the selected interactive action button.
  - **Muted sage/forest green fullscreen TUI palette (`src/ui_layout.py`, `src/ui_sections.py`)**:
    - Replace the neon `#00d75f` `(0, 215, 95)` (`ansi 92`) accent and cold blue-slate `muted`/`text` tones in `THEME_PALETTE` with an eye-friendly, desaturated sage/forest green theme across TrueColor (`24`-bit), `256`-color, and `16`-color terminals:
      - `accent`: muted sage green (around `(120, 173, 133)` / `#78ad85`, `256`-color `108`, `16`-color `32` instead of bright neon `92`);
      - `header` (active panel title badge background) and calmer active frame borders so full-height card frames and active panel badges remain comfortable on the eyes without neon glare;
      - `muted` (warm sage-gray around `(98, 112, 102)`) and `text` (soft warm off-white around `(204, 212, 206)`);
      - Harmonized muted semantic colors for `ok` (soft sage green), `warn` (warm sand/amber), and `err` (muted terracotta/coral), plus accurate dark `256`-color indices (`234..238` / dark sage) for `dark`, `pill`, `row`, `header`, and `footer` surfaces instead of quantizing dark RGB surfaces to mid-gray `59` (`#5f5f5f`);
      - Replace legacy bright cyan `_BORDER_COLOR` (`\x1b[96m`) in `section_rule()` and `_column_sep()` (`src/ui_sections.py`) with `THEME_PALETTE` `accent` / `muted` styling so `F`-zoomed views share the same muted green palette.
- Acceptance criteria:
  - Inline card `Stats:` rows across all card kinds keep `Stats:` dim gray, non-token fields normal default text (even when output exceeds `100 KB`), and the `~... tokens` span always bold with green (`<= 10k`), yellow (`10k..30k`), and red (`> 30k`) grading (including across wrapped lines).
  - Non-collapsed fullscreen card panels (including `a(ctions)`) and `F`-zoomed panels render `1` top and `1` bottom blank padding row around content (degrading cleanly below `3` rows, keeping collapsed panels at `0` rows, and preserving exact scroll/range math).
  - Active panel headers keep a filled background badge (`header`) visually distinct from the focused selected button fill (`accent`), and the fullscreen TUI uses a cohesive muted sage/forest green palette across TrueColor, `256`-color, and `16`-color modes without legacy cyan dividers.
  - Unit tests in `tests/test_ui.py`, `tests/test_ui_layout.py`, `tests/test_ui_ribbon.py`, and `tests/test_ui_sections.py` and `docs/adr/0004-two-card-tui-layout.md` are updated and pass cleanly with `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests`.

# 🎯 [NEXT] B34: Mark generated single-file run executable as -diff in .gitattributes

- Depends on: B27 -> B31 -> B32 -> B33
- Bump: `PATCH`
- Add `.gitattributes` at the repository root marking the generated standalone executable `run -diff` so `git diff`, `git show`, and `git log -p` omit duplicated multi-thousand-line text patches from the built artifact while preserving `--stat` summaries and explicit `git diff --text` inspection.
- Acceptance criteria:
  - `.gitattributes` marks `run -diff` so default `git log -p -1 -- run` omits the generated text patch while `git diff --text` remains available.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass cleanly.

# 🎯 [NEXT] F127: Add in-panel Prompt editor, external editor handoff with Orig log tab (including Result editing), and mc-style SGR mouse support

- Depends on: F126 -> F134
- Depends on: B27 -> B31 -> B32 -> B33 -> F134
- Bump: `MINOR`
- Enhance the multi-card fullscreen TUI (`src/ui_ribbon.py`, `src/ui_editor.py`, `src/ui_artifacts.py`, `src/ui_sections.py`, `src/ui_layout.py`, `src/ui_pager.py`, `docs/adr/0002-inline-editor-and-editor-handoff.md`, `docs/adr/0004-two-card-tui-layout.md`) with direct in-panel `Prompt` editing, universal external editor handoff (`e`) with original artifact comparison, and `mc`-style SGR mouse support (cursor-targeted wheel scrolling and in-panel drag text selection):
  - **Direct in-panel `p(rompt)` editing with strict modal key isolation**:
    - Focusing `p(rompt)` in `Step 0` or `Step #: Output` enters text-editing mode with the text cursor directly inside the `Prompt` panel in place (across normal, `f` full-card, and `F` full-screen modes) without switching to a separate screen.
    - While editing inside `p(rompt)`, disable all single-key navigation and panel hotkeys (`1..K`, `Tab`, `[`/`]`, `f`/`F`, `L`, `b`/`r`/`s`/`l`/`a`, `q`) so all printable keys and cursor movement keys operate exclusively on the prompt text buffer; only `Esc` (auto-save `<step>/prompt.md` or `<session>/0` prompt section and return focus to `a(ctions)` in navigation mode) and `Ctrl+E` (hand off to external `$EDITOR`) act as control shortcuts, shown in the bottom bar while `Prompt` is focused.
  - **External editor (`e`) for all panels (Read-Write with `Orig` tab vs Read-Only temp file)**:
    - Pressing `e` in navigation mode (or `Ctrl+E` inside `Prompt`) opens the focused panel's content in the external editor via `_ExternalEditorScreen`:
      - **Editable panels (`Prompt`, `Script`, `Result` `<step>/out`, `Bundle` `<session>/0`)**: create the `*.orig` backup (`block.orig.sh`, `fix.orig.py`, `out.orig`, `0.orig`) before the first mutation so users can edit scripts or trim oversized `<step>/out` results before copying/sending to the model. When an artifact differs from its `*.orig` backup, mark `(edited)` in the card/panel header, refresh part tables and token/byte metrics, and expose an `Orig` tab in `l(og)` to inspect the original unmodified content.
      - **Read-only panels (`Reasoning`, `Log` part slices)**: stage content to a temporary read-only file (`0400`) so external editor saves do not mutate session artifacts.
  - **SGR mouse tracking (`?1002h` + `?1006h`), cursor-targeted wheel scrolling, & panel-scoped drag text selection**:
    - Enable button-event SGR mouse tracking (`\033[?1002h\033[?1006h` alongside `?1007h` fallback) in the fullscreen TUI and disable/restore it cleanly in `_ExternalEditorScreen` (`Shift+mouse` remains available for terminal-level fallback).
    - **Cursor-targeted mouse wheel scrolling**: route mouse wheel up/down events at `(col, row)` strictly to scroll the panel directly under the mouse cursor, regardless of which card or panel currently holds keyboard focus.
    - **Panel-scoped mouse drag text selection**:
      - Pressing and dragging the left mouse button inside any content panel (`Reasoning`, `Bundle`, `Script`, `Result`, `Log`, `Prompt`) selects text strictly clamped to that panel's content rectangle `(x_min..x_max, y_min..y_max)` (never spanning across card borders `│` or adjacent side-by-side cards/panels), auto-scrolling the panel when dragging at its top or bottom edge and highlighting the selected lines/columns in the panel.
      - Releasing the left mouse button at the end of a drag automatically copies the clean selected text from that panel (stripped of ANSI codes and box borders) to the system clipboard (with OSC 52 fallback) and shows an ephemeral toast notification (`✓ Copied selection (<N> chars)`) on the right side of the `Bottom Bar`; a single click or `Esc` clears the active selection highlight.
    - **Click actions (press + release without drag)**:
      - Activate the clicked card and focus the clicked panel (or expand/collapse a panel header in `f` mode).
      - Select a clicked row in `bundle`/`script`/`result` (switching `l(og)` to `Part`), click tab labels in the `l(og)` header (`Term`/`Script`/`Bundle`, `Part`, `Raw`, `Orig`) to switch `l(og)` tabs directly, or position the text cursor inside `Prompt`.
      - Click pill buttons in `a(ctions)` to trigger the action directly (opening the modal bottom-bar confirmation for `Execute script`, `Send to model`, `Stop execution`, or `>100KB` copy/send).
      - Click the `[ Yes ]` / `[ No ]` confirmation buttons directly inside the modal `Bottom Bar` to confirm or cancel the pending action with the mouse.
- Add unit tests in `tests/test_ui_ribbon.py`, `tests/test_ui_editor.py`, `tests/test_ui_artifacts.py`, `tests/test_ui_sections.py`, and `tests/test_ui.py`.

# 🎯 [NEXT] F106: Add model-order (system/user) view mode and interactive toggle to --bundle-plan and START SESSION info

- Depends on: F102
- Depends on: F108
- Depends on: F126
- Depends on: B27 -> B31 -> B32 -> B33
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

# 🎯 [NEXT] F103: Add proposed step state machine, safe autopilot, and supervisor-session CLI (run --step)

- Depends on: F93
- Depends on: F101 -> F102 -> B20
- Depends on: L1 -> F104
- Depends on: B17
- Depends on: F128
- Depends on: B27 -> B31 -> B32 -> B33
- Bump: `MINOR`
- Implement the step proposal state machine (`outcome: "proposed"`), `[<session>] DONE` model completion handling vs strict `awaiting_reply` handling, session continuation (`--continue`), safe autopilot, and supervisor-session CLI in `src/agent.py`, `src/runner.py`, `src/cli.py`, and `docs/adr/0001-built-in-api-agent-mode.md`:
  - Normalize tool-call `run(script, fix_target?)` (`reply_transport="api_tool"`) and plain-text fallback replies (`reply_transport="text"`) via `extract_reply_block()` (stripping accidental fence/heredoc wrappers, passing the transport mode to step execution so `api_tool` steps only emit the API wrapper reminder if `script` was wrapped in fences/heredocs while plain-text fallback uses the text-block reminder from `F104`, and converting misplaced shell scripts in `fix_target` to sequential steps).
  - When the model returns plain prose without a `run` tool call or runnable block:
    - If the reply ends with the session completion marker `[<session>] DONE` (from `F128`), record the turn as model-completed (`set_session_completed(sdir, note=...)`), save the completion report, and inform the user that the model has finished its work in `<session>` without spawning a dummy bash step.
    - Otherwise (no `run` block/tool call and no `[<session>] DONE` marker), record `outcome: "awaiting_reply"` rather than auto-closing the session via heuristics.
  - Persist all valid candidate steps under `<session>/<step>/` (`block.sh` or `fix.py`, `plan.md` reasoning, and `meta.json` with `"outcome": "proposed"`, keeping declined `aborted` / `not-run` steps materialized on disk so filesystem artifacts stay 1:1 synchronized with `tool_use` / `tool_result` turns in `<session>/chat.json`).
  - Add `run --continue [session]` (keeping `-c` exclusively for `--clipboard`) to resume an open API session directly from `<session>/chat.json` (opening `START STEP` if a step is `proposed`, sending pending `<step>/out` `tool_result` if completed but unsent, or prompting on `awaiting_reply` / completed state).
  - Add `run --step <target_session> --propose | --approve [--propose] | --reject "<reason>" [--propose] | --reply "<message>" [--propose] | --autopilot` (and `--profile <name>` / `-P`, `--autopilot` CLI flags) allowing a supervisor session (`IN_RUN_BLOCK=1`, when `<target_session>` is a distinct worker session initialized outside `IN_RUN_BLOCK=1`) or external orchestrator to inspect, approve, reject, reply to, or autopilot a worker session (surfacing `awaiting_reply` distinctly from `[<session>] DONE` `completed`).
  - Implement safe autopilot pausing automatically whenever `src/safety.py` reports risk findings, `RUN_BLOCK_APPROVE_CMD` prompts/rejects, the model enters `awaiting_reply`, the model reports `[<session>] DONE`, or `max_steps` / consecutive failure limits are reached.
  - Add unit tests in `tests/test_agent.py` and `tests/test_runner.py` covering `proposed`, `[<session>] DONE` completion, and `awaiting_reply` lifecycle, 1:1 `chat.json` step materialization, `--continue`, supervisor `--step` commands, active-session guards, and safe autopilot pause triggers.

# 🎯 [NEXT] F129: Add embeddable session Terminal card (t) to fullscreen TUI ribbon

- Depends on: F126 -> F127
- Bump: `MINOR`
- Add a persistent, session-wide interactive `Terminal` card that embeds directly into the fullscreen TUI card ribbon (`src/ui_ribbon.py`, `src/ui_sections.py`, `src/ui_layout.py`, `src/ui_pager.py`, `src/ui_editor.py`, `docs/adr/0004-two-card-tui-layout.md`):
  - **Single session-wide `Terminal` instance & 3 ribbon states (`off-ribbon`, `on-ribbon off-screen`, `on-ribbon on-screen`)**:
    - Maintain one shared terminal instance per fullscreen TUI session (preserving its shell process / working directory, scrollback history, and any running command across the entire session whether the card is visible or hidden).
    - **State 1 (`off-ribbon`)**: initially not in the card ribbon. Pressing `t` in navigation mode inserts the `Terminal` card into the ribbon adjacent to the currently active card $A$ so that when $K \ge 2$ both card $A$ and the `Terminal` card remain visible on screen (or when $K = 1$, shifts the 1-card viewport to `Terminal` right next to $A$) and immediately focuses the `Terminal` card.
    - **State 2 (`on-ribbon off-screen`)**: scrolling the ribbon (`[` / `]`, `{` / `}`) moves the `Terminal` card along the ribbon by the same rules as step cards; when scrolled off screen, the terminal continues running in the background. The user can either scroll the ribbon back to it or press `t` in navigation mode to re-embed (move) the `Terminal` card next to the currently visible active card $A$ and focus it.
    - **State 3 (`on-ribbon on-screen`)**: while the `Terminal` card is visible anywhere on screen (whether focused or unfocused in a neighboring slot), pressing `t` in navigation mode removes the `Terminal` card from the ribbon (returning it to State 1 while keeping its session state alive in the background).
    - Clicking anywhere inside the `Terminal` card with the mouse (or pressing its slot key `1..K` / `Tab`) activates the `Terminal` card.
  - **Unified single-pane terminal card UI (no split `log` / `command` sub-panels) & modal input isolation**:
    - Render the `Terminal` card (`Terminal · <workdir>`) as a single full-height terminal viewport spanning the entire card interior from top border to bottom border (no internal `log` vs `command` divider), with the shell prompt and cursor inline in the output stream just like a normal terminal.
    - When the `Terminal` card is active in input mode, route keys directly to the terminal session (command input, `Enter`, `Backspace`, `Up`/`Down` history, `Ctrl+C` interrupt, `Ctrl+L` clear) while disabling TUI single-key navigation hotkeys (`1..K`, `[`/`]`, `t`, `f`/`F`, `q`).
    - Pressing `Esc` exits terminal input mode into TUI card navigation mode (allowing `t` to hide the terminal card, `F` to zoom the terminal card full-screen, `1..K` / `Tab` to switch cards, or `[`/`]` to scroll the ribbon); pressing `Enter` or `i` or clicking inside the `Terminal` card re-enters terminal input mode.
    - Support cursor-targeted mouse wheel scrollback and panel-scoped mouse drag text selection (with automatic clipboard copy) inside the `Terminal` card.
- Add unit tests in `tests/test_ui_ribbon.py`, `tests/test_ui_sections.py`, and `tests/test_ui.py` covering the 3 ribbon states of the `Terminal` card (`off-ribbon`, `on-ribbon off-screen`, `on-ribbon on-screen`), `t` toggle/re-embed behavior across $K=1$ and $K \ge 2$, mouse activation, and modal input isolation.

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

# 🎯 [NEXT] F88: Integrate interactive TUI API agent loop, live awaiting_reply SSE streaming, and provider cache stats

- Depends on: F103
- Depends on: F126 -> F127
- Bump: `MINOR`
- Connect the built-in API agent loop (`F103`) and token/cache telemetry to the multi-card fullscreen TUI ribbon (`F126`, `F127`) and inline cards (`src/ui.py`, `src/ui_ribbon.py`, `src/ui_info.py`, `src/ui_sections.py`, `src/ui_dialogue.py`, `src/ui_prompt.py`, `src/cli.py`, `src/header.py`, `README.md`) per `docs/adr/0001-built-in-api-agent-mode.md`:
  - **Global `Clipboard` / `API` mode & model profile switcher in TUI**:
    - Provide an in-TUI mode/profile switcher to toggle between `Clipboard` mode and `API` mode and select the active model profile for the session (displaying the active profile in the right service area of the top `Session Panel`).
  - **API send (`Send to model` / `Send prompt only` alongside `Copy to clipboard` / `Copy prompt only`) & live streaming into a new `Step #: Input` card**:
    - When `API` mode (or a model profile) is active, present `Send to model` and `Send prompt only` (sending `[<session>/<step>] Output omitted (<size>); see user prompt below.` + `<step>/prompt.md`, or `[<session>/<step>] NOT RUN: skipped by user; see prompt below.` + `<step>/prompt.md`) in the `a(ctions)` panel of `Step 0` and `Step #: Output` cards alongside `Copy to clipboard` and `Paste from clipboard` (and `Send to model (<profile>)? [Y/n/a(uto)/c(opy)]` in inline cards).
    - Require a modal `Bottom Bar` confirmation (confirmable via keyboard `y`/`Enter` or mouse click on `[ Yes ]` in the bottom bar, including the 100 KB large-output warning when applicable) before dispatching `Send to model` / `Send prompt only`.
    - Upon confirmation, append the new `Step #+1: Input` card to the ribbon, shift the ribbon to make it active, show live request/streaming progress in the `Bottom Bar`, and stream incoming model reasoning and thinking live into the `r(easoning)` and `l(og)` (`Thinking`) panels of the new `Step #+1: Input` card, transitioning its `a(ctions)` panel to `Execute script` once the tool call / runnable block arrives.
    - When the model replies with prose only (`outcome: "awaiting_reply"`), `s(cript)` and `l(og)` auto-collapse in `Step #+1: Input` so `r(easoning)` fills the card, and the paired `Step #+1: Output` card auto-collapses `r(esult)` and `l(og)` so `p(rompt)` fills the card above `a(ctions)` for writing and sending the user's reply.
  - **Provider token & cache telemetry in the top `Session Panel`**:
    - Display exact provider token usage (`input / output / cached` tokens), cache hit percentage, and remaining Anthropic cache TTL in the numeric `context:` summary on the right side of the top `Session Panel` and on inline `END STEP` / `END SESSION` cards while keeping fast offline `count_tokens()` estimation for pre-flight steps.
  - Document `--profile` / `-P`, `--continue`, `--autopilot`, `--step`, and fullscreen TUI controls in `src/header.py` (`--help`), `agents/run.md`, and `README.md`, and add unit tests in `tests/test_ui_ribbon.py`, `tests/test_ui.py`, `tests/test_ui_sections.py`, and `tests/test_cli.py`.

# 🎯 [NEXT] F123: Add session archiving to run --clean (with --purge for deletion) and auto-archiving on session completion

- Depends on: F103
- Depends on: F126
- Bump: `MINOR`
- Scope: session archiving, `--clean` / `--purge`, and auto-archive on completion (`src/inspect_cmd.py`, `src/session_meta.py`, `src/config.py`, `src/cli.py`, `src/header.py`, `README.md`).
- **Archive-by-default in `run --clean` with explicit `--purge` for deletion**:
  - Update `run --clean [--keep N | --older-than DAYS | --max-size MB | --all] [--purge] [--yes] [session...]` so that by default it packs target session directories (including `<step>/reply.raw` and `<session>/chat.json`) into `<base_dir>/archive/<session>.tar.gz` and removes the unpacked directory from active `<base_dir>/`, while `--purge` permanently deletes target sessions (and/or matching archives).
- **Auto-archiving on session completion (`--done` and fullscreen TUI completion)**:
  - Automatically archive completed sessions upon `run --done` (or fullscreen TUI session completion), controlled by `auto_archive` / `RUN_BLOCK_AUTO_ARCHIVE`.
- **Archive listing & transparent restoration**:
  - Surface archived sessions in `run --list` (or `run --list --archive`) and transparently unpack/read archived sessions when accessed via `run -i <session>`, `run --show <session>`, or `run --retry <session>`.
- Add unit tests in `tests/test_inspect_cmd.py` and `tests/test_cli.py`.

# 🎯 [NEXT] D12: Design mc-style fullscreen session catalog and session browser

- Depends on: F127
- Depends on: F123
- Depends on: F129
- Design an interactive Midnight Commander-style fullscreen session catalog (`run -i` / `run --list` interactive mode in `src/inspect_cmd.py`, `src/ui_ribbon.py`, `src/ui_info.py`, `src/ui_layout.py`) for browsing active and archived (`F123`) sessions:
  - Two-panel session browser layout: filterable/sortable session list table on the left (session ID, date, workdir, role, task/title, step count, status/completed badge, total tokens/size) and live session preview / step list on the right.
  - Seamless drill-down: pressing `Enter` on any session opens its full-screen Card Ribbon (`Step 0`, `Step #: Input`, `Step #: Output`) to inspect history or resume/continue execution from any step, and returning from the session ribbon goes back to the session catalog.
  - Management actions in the catalog: archive/unarchive, clean/delete with bottom-bar modal confirmation, search/filter (`/`), and sort by recency/size/project.

# ⏸️ [HOLD] D9: Design machine-readable runner contract (--json step output and plan/execute handshake) — *Defer external machine-readable runner contract until an external client is needed; built-in API agent mode (D10) runs in-process*

- Depends on: F79, F83, F88
- Design contract to let an external API/TUI/IDE client drive `run` cleanly without parsing TUI frames or overloading `-y`/`--yes`.
- Align with `F83` step outcome metadata in `<session>/<step>/meta.json` (`outcome`: `ok`/`failed`/`syntax-error`/`not-run`/`aborted`/`saved`, `exit_code`, `duration_ms`, `reason`, `fix_target`) and `D10`/`F88` in-process step structures to evaluate structured `--json` execution output for `<session>/<step>` (including safety findings, auto-repair/renumber notes, and clean `[sN/k]` LLM payload) and a two-phase `plan -> approve -> execute` CLI handshake for external clients.
- Coordinate with `F42` (`--done` completion state) and `F46` (`bundle_plan` metadata).
