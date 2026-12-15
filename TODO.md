# 🎯 [NEXT] B29: Match wrapped 70-column Workdir lines and normalize macOS /private/var symlinks in UI tests — *changes requested: wrapped Workdir continuation lines lose ANSI highlight/cwd check in _render_block and _shorten_home_path resolves relative paths against cwd*

- Depends on: F130 -> F126
- Bump: `PATCH`
- Fix macOS `/var/folders/...` -> `/private/var/folders/...` path wrapping and symlink home-shortening across `src/ui.py` and `tests/test_ui.py` (includes `B25`):
  - **Wrapped 70-column `Workdir:` lines in inline `START STEP` card tests (`tests/test_ui.py`)**:
    - In `test_visual_hierarchy_border_colors_and_block_plan_highlights` (`tests/test_ui.py`), match the wrapped `Workdir:` line (with yellow ANSI highlight on `other_dir` across wrapped continuation lines or unwrapped visible text) instead of requiring an unwrapped single-line `f"\x1b[2mWorkdir:\x1b[0m \x1b[1;33m{other_dir}\x1b[0m"`.
    - In `test_end_not_run_syntax_error_headers_with_step_meta` (`tests/test_ui.py`), match `Workdir:` and `str(proj.resolve())` across wrapped card lines (`│            ...`) instead of `r"Workdir:\s+" + re.escape(str(proj.resolve()))`.
  - **Normalized macOS `/private/var` symlink in `_shorten_home_path()` (`src/ui.py`, `tests/test_ui.py`, folded from `B25`)**:
    - In `_shorten_home_path()` (`src/ui.py`), fall back to comparing resolved paths (`Path(home).resolve()` / `Path(s).resolve()`) when the raw string prefix does not match `home` directly so macOS `/var/folders/...` -> `/private/var/folders/...` shortens `Workdir` to `~`.
    - In `tests/test_ui.py`, add a unit test verifying `_shorten_home_path()` when `Path.home()` traverses a symlink (such as `/var/...` vs resolved `/private/var/...`) and ensure `test_borderless_info_home_shortened_title_prompt_and_tab_cursor` passes on macOS.
- Acceptance criteria:
  - Both `test_visual_hierarchy_border_colors_and_block_plan_highlights`, `test_end_not_run_syntax_error_headers_with_step_meta`, and `test_borderless_info_home_shortened_title_prompt_and_tab_cursor` pass on both Linux (`/tmp/...`) and macOS (`/var/folders/...`, `/private/var/folders/...`).
  - `_shorten_home_path()` shortens paths under `Path.home()` to `~` when either the input path or `Path.home()` traverses a symlink.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass cleanly.

- Review (39dddc6 — changes requested):
  - Delivered & verified:
    - `test_end_not_run_syntax_error_headers_with_step_meta` (`tests/test_ui.py`) unwraps 70-column card lines via `_unwrap_card()` before matching `Workdir:`.
    - `_shorten_home_path()` (`src/ui.py`) falls back to comparing `Path(norm_home).resolve()` and `Path(s).resolve()` for symlinked home paths, with symlink unit tests in `test_borderless_info_home_shortened_title_prompt_and_tab_cursor` (`tests/test_ui.py`).
  - To fix:
    1. `src/ui.py` (`_render_block()`, `_colorize_kv_line()`, `format_session_header_lines()`) and `tests/test_ui.py` (`test_visual_hierarchy_border_colors_and_block_plan_highlights`): `format_session_header_lines()` pre-wraps plain header rows at `max_row_len = 68` before `_render_block()` calls `_colorize_kv_line()`. When `Workdir:` wraps across two rows (as on macOS `/var/folders/xx/.../T/tmp.../other_workdir` or any path > ~58 chars), `_colorize_kv_line()` runs only on row 1 (passing a truncated path prefix to `_is_same_cwd()`, which misclassifies a wrapped same-`cwd` `Workdir:` as differing from `cwd`) and leaves the indented continuation row 2 completely uncolored (no `\x1b[1;33m...\x1b[0m` or `\x1b[2m...\x1b[0m`). As a result, `unwrapped_clean` in `test_visual_hierarchy_border_colors_and_block_plan_highlights` still fails with `AssertionError` whenever `other_dir` wraps. Evaluate `_is_same_cwd()` on the full `Workdir:` value and carry the KV value SGR highlight (`\x1b[1;33m` or `\x1b[2m`) across wrapped continuation lines (or colorize KV lines before wrapping in `_wrap_box_line()`), and test a long `other_dir` (> 70 columns) in `test_visual_hierarchy_border_colors_and_block_plan_highlights` so wrapped `Workdir:` highlighting is exercised on Linux as well as macOS.
    2. `src/ui.py` (`_shorten_home_path()`) and `tests/test_ui.py` (`test_borderless_info_home_shortened_title_prompt_and_tab_cursor`): `_shorten_home_path()` calls `Path(s).resolve()` even when `s` is a relative path, which resolves relative paths against `os.getcwd()` and turns `"foo/bar"` into `"~/.../foo/bar"` whenever `cwd` is under `Path.home()`. Guard the `.resolve()` fallback with `os.path.isabs(s)` (or `Path(s).is_absolute()`) and add a unit assertion that relative paths remain unchanged.

# 🎯 [NEXT] B23: Replace remaining non-English text and language tags in code, tests, and archive

- Bump: `PATCH`
- Replace all remaining non-English text, comments, test fixtures, and non-English language tags across `src/reply.py` (comment on `_match_heredoc_terminator()`), `tests/test_bundle.py`, `tests/test_reply.py`, `tests/test_ui.py`, and the `F104` example line in `TODO_ARCHIVE.md`:
  - Rewrite non-English comments, sample headers (such as `Chat-Lang`), and sample reply prose to English.
  - Keep multi-byte UTF-8 test cases using short neutral Unicode tokens (for example `café` or `日本語`) rather than non-English prose.
  - Rebuild `run` via `python3 build.py && python3 build.py --check`.
- Acceptance criteria:
  - No non-English prose or non-English language tags remain in `src/`, `run`, `tests/`, `README.md`, `docs/`, `agents/`, `AGENTS.md`, `TODO.md`, or `TODO_ARCHIVE.md`.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass cleanly.

# 🎯 [NEXT] D4: Design workspace state fingerprinting and drift detection across steps

- Depends on: F92, F93
- Explore computing a lightweight workspace state fingerprint (`state_before` / `state_after`, e.g. Git `HEAD` + status/diff digest or non-Git directory metadata hash) around step execution in `src/runner.py`.
- Define how state drift between consecutive steps (manual edits or external processes modifying files after the previous step's `state_after`) is detected, surfaced in `src/ui.py` (`START STEP` / `END STEP`), and classified as mutating vs read-only in `src/safety.py` and `tests/test_runner.py` and `tests/test_safety.py`.

# 🎯 [NEXT] F106: Add model-order (system/user) view mode and interactive toggle to --bundle-plan and START SESSION info

- Depends on: F102
- Depends on: F108
- Depends on: F126
- Bump: `MINOR`
- Move the dynamic session preamble below the static `[system]` prefix in `<session>/0` and add an explicit model-delivery order view mode alongside the source-chain tree in `src/bundle.py`, `src/bundle_plan.py`, `src/bundle_view.py`, `src/ui_ribbon.py`, `src/ui_info.py`, `src/ui_sections.py`, `src/header.py`, and `README.md`:
  - **Cache-friendly `<session>/0` prefix ordering (`src/bundle.py`, `src/bundle_plan.py`, `src/agent.py`)**:
    - Move the dynamic session preamble (`Session`, `Next-Block`, `Workdir`, `Sandbox`, `Date`, `Role`, `Task`, `Title`) in `<session>/0` (`format_start_bundle()` and `reconcile_bundle_plan()`) below the static `===== Rules =====` (and root `AGENTS.md`) prefix and immediately above dynamic `cmd` / `file` sections and `===== Prompt =====`, so flat text/clipboard chat sessions share the exact same byte-identical `[system]` -> `[user]` cache-friendly prefix order from token 0 as built-in API mode (`split_bundle_for_api()`) and `--bundle-plan --order`.
    - Keep `_update_bundle_text_header()` and preamble header parsing working cleanly when the session header block sits after the static `[system]` prefix.
  - **Model-delivery order view (`--bundle-plan --order` and `Step 0` `b(undle)` panel toggle in `src/bundle_view.py`, `src/ui_ribbon.py`, `src/ui_info.py`, `src/ui_sections.py`, `src/header.py`)**:
    - Support `--order` (and `--tree`, default `--tree`) on `run --bundle-plan [<session>] [--order | --tree] [--json]`.
    - In `order` mode, render bundle parts strictly in their stitched prompt delivery order grouped under the two API message containers defined in `docs/adr/0001-built-in-api-agent-mode.md`: `[system]` (all `kind == "rule"` parts in exact `===== Rules =====` order plus root `AGENTS.md` `kind == "file"`) and `[user]` (`kind == "header"` session preamble followed by `cmd`, remaining `file`, and `prompt` parts in exact `line_start..line_end` order), displaying each part's canonical part index (without `lines` column per `F126`).
    - In the `Step 0` card's `b(undle)` panel in the fullscreen TUI, bind hotkey `o` (`o(rder): model/tree` in the bottom bar) to toggle live between the collapsible source-chain tree and the model-delivery order table while keeping part selection (`#1..#N`) synchronized with the `l(og)` panel (`Bundle` / `Part` tabs).
- Add unit tests in `tests/test_bundle.py`, `tests/test_agent.py`, `tests/test_ui_ribbon.py`, and `tests/test_ui.py` covering cache-first `<session>/0` preamble placement, `--bundle-plan --order`, `[system]`/`[user]` grouping metrics, and interactive `o` mode toggling in `Step 0`.

# 🎯 [NEXT] F127: Add in-panel Prompt editor, external editor handoff with Orig log tab (including Result editing), and mc-style SGR mouse support

- Depends on: F126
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

# 🎯 [NEXT] B28: Wrap inline card status lines to card width before closing bottom border

- Depends on: F130 -> F126 -> B29
- Depends on: B30
- Bump: `PATCH`
- Wrap the closing `status_line` in inline confirmation and clipboard cards (`offer_clipboard_copy()`, `confirm_execution()`, and `_prompt_yes_no_box()` in `src/ui_prompt.py`) to `max(1, card_cols(term_cols) - 2)` via `_wrap_box_line()` before prefixing with `_prefix_block_line()` and drawing the bottom rule:
  - Currently `offer_clipboard_copy()` writes `\r\033[K{prefixed_status}\n\r\033[K{bottom}\n` without wrapping `status_line`, so long paths (e.g. `✓ Copied /Users/.../out to clipboard.`) overflow the terminal width, overwrite the `╰` character of the existing bottom border on the next row, and leave a duplicate `╰───` rule below.
  - Apply the same wrapped status rendering helper across `offer_clipboard_copy()`, `confirm_execution()`, and `_prompt_yes_no_box()` using current `_term_size()` width.
- Tests (`tests/test_ui.py`):
  - Add unit tests verifying that long `status_line` values in `offer_clipboard_copy()` and `confirm_execution()` wrap cleanly to `card_cols(term_cols) - 2` with `│` prefixes and a single intact `╰───` bottom border on narrow terminals.
- Acceptance criteria:
  - Confirming `offer_clipboard_copy()`, `confirm_execution()`, or `_prompt_yes_no_box()` with a path/status longer than `card_cols(term_cols)` wraps cleanly inside `│` borders without overwriting or duplicating the `╰───` bottom border.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass cleanly.

# 🎯 [NEXT] F131: Bold Stats line in inline END STEP cards when output exceeds 100k chars

- Depends on: B28
- Bump: `PATCH`
- Highlight the `Stats:` line in bold (`\x1b[1m`) in inline `END STEP` cards (`_build_end_step_lines()` / `_colorize_kv_line()` in `src/ui.py`, rendered via `format_clipboard_box()` and `format_info_box("END STEP", ...)`) whenever the step output exceeds `100_000` characters/bytes (`LARGE_OUTPUT_WARN_BYTES`):
  - **Single threshold constant (`src/ui.py` & `src/ui_prompt.py`):** Move `LARGE_OUTPUT_WARN_BYTES = 100_000` into `src/ui.py` (earlier in `build.py` `MODULE_ORDER`) and reuse it in `src/ui_prompt.py` so both inline cards and the fullscreen TUI large-output guard share one source of truth.
  - **Bold `Stats:` row on large `END STEP` output (`src/ui.py`):** When building `END STEP` inline card body lines (`_build_end_step_lines()`) and step output exceeds `LARGE_OUTPUT_WARN_BYTES`, render the entire `Stats:` row (key and value, including wrapped continuation rows via `_wrap_box_line()`) in bold (`\x1b[1m`) when terminal colors are enabled, leaving `Stats:` styling unchanged when output is `<= LARGE_OUTPUT_WARN_BYTES` or `NO_COLOR` is active.
  - **Tests (`tests/test_ui.py`):** Add unit tests covering inline `END STEP` cards with output `<= 100_000` (not bold), `> 100_000` (bold `Stats:` row, including wrapped lines), and `NO_COLOR=1` (no ANSI codes).
- Acceptance criteria:
  - `LARGE_OUTPUT_WARN_BYTES` is defined once in `src/ui.py` and referenced by `src/ui_prompt.py`.
  - In inline `END STEP` cards, the `Stats:` line is rendered in bold (`\x1b[1m`) when step output exceeds `100_000` chars/bytes and color is enabled, and is not bold at or below `100_000` or when `NO_COLOR` is set.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass cleanly.

# 🎯 [NEXT] B27: Recover run blocks prefixed by inline prose/backtick without matching inline or nested examples

- Depends on: B23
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

# 🎯 [NEXT] B24: Detect Python 3.9 EOL syntax errors in --fix hint helper

- Depends on: B23 -> B27
- Bump: `PATCH`
- Update `_fix_syntax_context()` in `src/fix.py` to recognize Python 3.9's `"EOL while scanning string literal"` (`"EOL"`) alongside `"unterminated"`, `"continuation"`, `"unicode"`, `"unexpected character"`, and `"EOF"` in `SyntaxError.msg`, so the `RUN_FIX` heredoc escaping hint is emitted consistently across Python 3.9 and 3.10+.
- Acceptance criteria:
  - `_fix_syntax_context()` emits the `Hint: the RUN_FIX heredoc passes text literally...` line when `SyntaxError.msg` contains `"EOL"` (Python 3.9) as well as `"unterminated"` (Python 3.10+).
  - Add an explicit unit test assertion in `tests/test_fix.py` (`test_fix_payload_shell_script_and_syntax_context`) verifying `_fix_syntax_context()` hint detection across both Python 3.9 and 3.10+ syntax error messages.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass cleanly.

# 🎯 [NEXT] B26: Clarify in agents/run.md and run-api.md that terminal blocks stay active after DONE

- Depends on: B23 -> B27 -> B24
- Bump: `PATCH`
- Update the `Session completion ([<session>] DONE)` section in both `agents/run.md` and `agents/run-api.md` (injected into `./run` via `build.py`) so models do not treat `[<session>] DONE` as disabling terminal access for subsequent user turns in the same conversation:
  - Clarify that `[<session>] DONE` only concludes the current autonomous chain of steps (omitting a `{{cmd:run}}` block/tool call in that final reply).
  - Explicitly state that the `{{cmd:run}}` block/tool protocol remains active across all follow-up user messages in the chat: if a later user message requires shell/file actions and does not include a fresh `Next-Block:` header, continue sequential step numbering from `<session>/<last_step + 1>` (leaving `fix_target` unset for normal sequential steps in API mode).
- Acceptance criteria:
  - `agents/run.md` and `agents/run-api.md` stay aligned (`<= 80` columns) and clearly distinguish ending the current step chain via `[<session>] DONE` from persistent terminal block availability across follow-up turns.
  - Update contract tests in `tests/test_bundle.py` and `tests/test_agent.py` to verify the follow-up terminal availability rule after `[<session>] DONE` while preserving the ``- Session completion (`[<session>] DONE`):`` prefix.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass cleanly.

# 🎯 [NEXT] F103: Add proposed step state machine, safe autopilot, and supervisor-session CLI (run --step)

- Depends on: F93
- Depends on: F101 -> F102 -> B20
- Depends on: L1 -> F104
- Depends on: B17
- Depends on: F128
- Depends on: B23 -> B27 -> B24 -> B26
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
