# 🎯 [NEXT] F128: Unify 80-col inline cards, add 3-tab terminal log with line wrapping, separate progress/toast/modal channels, and replace model --done with [<session>] DONE marker — *changes requested: fix modal Enter confirmation, Output Log Raw/Term/Part tabs, dynamic row allocation, 80-col card rule/header alignment, live progress fraction, and DONE report rendering*

- Depends on: F125
- Bump: `MINOR`
- Deliver unified 80-column inline cards, top-border first-panel card headers (eliminating double top rules), content-aware elastic panel heights, 3-tab terminal execution log with line wrapping, separated status/notification/confirmation channels, and the model session-completion marker `[<session>] DONE` in `src/ui.py`, `src/ui_layout.py`, `src/ui_sections.py`, `src/ui_dialogue.py`, `src/ui_info.py`, `src/ui_pager.py`, `src/ui_prompt.py`, `src/reply.py`, `src/runner.py`, `src/header.py`, `agents/run.md`, and `agents/run-api.md`:
  - **Model session completion marker `[<session>] DONE` (replacing model-invoked `run --done` blocks)**:
    - Update `agents/run.md` and `agents/run-api.md` (and rebuild `src/header.py` via `build.py`): instruct the model that once all changes, verification checks, and any required commits/pushes have succeeded in earlier steps and no further actions are planned unless requested by the user, it must NOT emit a final `run` code block or invoke the `run` tool to call `--done`; instead, it ends its final summary reply with a standalone line `[<session>] DONE` (or `[<session>] DONE: < concise note >`) at column 0. (Keep CLI `run --done [<session>]` as an operator command only).
    - Update `src/reply.py` (`extract_reply_block()`, `clipboard_reply_error()`, `cmd_run_reply()`), `src/runner.py`, and `src/ui_dialogue.py` (`_paste_from_clipboard()`): recognize a model reply ending with `[<session>] DONE` (with no runnable block), extract the preceding prose as the model's final completion report/reasoning, mark `<session>/meta.json` completed (`set_session_completed(sdir, note=...)`), and inform the user clearly (`✓ Model finished work in <session> (no further actions planned)`), rendering the `END SESSION` / completion summary card in CLI mode or showing the completion report and status badge in the fullscreen TUI (while still allowing the user to write a follow-up prompt or run a new block to continue the session).
  - **Unified 80-column inline cards (`START SESSION`, `START STEP`, `END STEP`) with hanging-indent wrapping (up to 2 lines per item)**:
    - Cap inline card width at `MAX_CARD_COLS = 80` columns (including the left border `│ `, with top `╭─ ... ───` and bottom `╰───────` rules spanning the full card width up to 80 columns).
    - Unify the header block across `START SESSION`, `START STEP`, and `END STEP`:
      - Always show `Step: <session>/0` in `START SESSION` (removing `Session:`, `Next-Block:`, and `Bundle:` lines) and `Step: <session>/<step>` in `START STEP` / `END STEP`.
      - Include `Workdir:`, `Sandbox:` (when not `off`), all custom session headers (`Role:`, `Task:`, `Title:`, etc.), and `Stats:` (char/byte size, `~tokens`, part count / duration, without `lines` count) directly inside the aligned header block of all three inline cards.
    - Remove `lines` counts from card headers, panel headers, and `bundle` / `script` / `result` part tables across TUI views (keeping share `%`, byte/char size, `~tokens`, and operation `time` for `result`).
    - Wrap long header values (`Title:`, `Workdir:`, `Error:`, `Fix:`) and list items (`Script:` operations, `Output:` operations, `Bundle warnings:`, `Safety warnings:`) at the 80-column card boundary with hanging indent aligned to the value/description column rather than truncating to a single line, allowing each wrapped item/value to span up to 2 full lines before truncating at the end of line 2 with `…`.
  - **Card header line above the box & first panel title integrated into `╭─ ... ─╮` (no double top rule) + dynamic content-aware panel heights with fixed `a(ctions)`**:
    - Render the card's own header (`[slot] <Card Title> · <size> · ~<tokens>`) on a 1-line header row directly above the card box (accent-highlighted when the card is active, muted when inactive) and use the card's top border rule `╭─ <first_panel_title> ─── <info> ─╮` directly as the header of the first panel inside the card (with subsequent panels separated by `├─ <panel_title> ─── <info> ─┤`), eliminating the visual clutter of two stacked horizontal border rules (`╭───╮` followed immediately by `├───┤`) at the top of a card.
    - Keep `a(ctions)` strictly fixed to the exact height of its action pill button rows (never elastic/padded) and anchored at the bottom of the card.
    - Allocate the remaining card rows dynamically from actual wrapped content line counts (`allocate_section_rows` in `src/ui_layout.py` / `src/ui_sections.py`) so panels with only a few lines (`Result` / `Script` tables, short `Reasoning`, or short `Prompt`) never reserve unused blank rows while sibling panels (`Log`, long `Reasoning`, or `Prompt`) require scrolling; distribute spare rows to content panels (`l(og)`, `p(rompt)`, `r(easoning)`) rather than `a(ctions)`.
  - **3-tab `l(og)` model (`Term` / `Part` / `Raw`, without `#0` dummy part rows), `L` log-tab cycling, & full horizontal line wrapping**:
    - List only real parts (`#1..#N`) in `b(undle)`, `s(cript)`, and `r(esult)` without a synthetic `#0 Full ...` row.
    - Provide explicit tabs in the `l(og)` panel header:
      - In output/result log:
        1. `Term` (default): full terminal-like execution log showing each operation's command/step header (`▸ [k/N] [<tag>] <desc>` / command lines and completion timing/status) interleaved before its output (with SGR colors from `out.ansi`, including commands that produce no stdout), matching the experience of running the script in a normal terminal while keeping `<step>/out` clean for model delivery.
        2. `Part`: command and output of the specific operation `#k` selected in the operations table.
        3. `Raw`: exact outbound payload sent to the model / copied to the clipboard (`clipboard_payload()`: `[<session>/<step>] START ... END` plus `<step>/prompt.md` when present).
      - In input/script log: `Script` (default full script), `Part` (selected operation `#k`), and `Raw` (raw model reply `reply.raw` / live `Thinking`).
      - In bundle log (`Step 0`): `Bundle` (default full `<session>/0` bundle payload) and `Part` (selected bundle fragment `#k`).
    - Focusing the parts table or moving its cursor with `Up`/`Down` automatically switches the `l(og)` panel to the `Part` tab to preview the highlighted part; pressing `Esc` inside the parts table switches `l(og)` back to its default full tab (`Term` / `Script` / `Bundle`) and returns focus to `Actions`.
    - Pressing `L` (`Shift+L`) from any panel in navigation mode cycles the active card's `l(og)` tabs (`Term/Script/Bundle -> Part -> Raw`) without changing panel focus; when `l(og)` itself is focused, `Left` / `Right` (as well as `L`) switch `l(og)` tabs.
    - Wrap lines exceeding the panel's inner width across all `l(og)` tabs, `Reasoning`, and `Prompt` in both overview and fullscreen modes preserving SGR colors and indentation (never truncating log lines horizontally with `…`).
  - **Strict separation of 3 status/feedback channels (Background Progress vs Ephemeral Toast Notifications vs Modal Confirmations)**:
    - **1. Background execution progress**: rendered in the running card header and in the right service area of the Top `Session Panel` (`● RUNNING <label> · <elapsed> · [k/N] [<tag>] <desc>`), never inside `Actions` and never competing with bottom-bar toasts or confirmations.
    - **2. Ephemeral toast notifications (`Bottom Bar` right)**: transient action feedback (`✓ Copied...`, `✓ Saved...`, `✓ Model finished work...`, `✗ ...`) displayed on the right side of the `Bottom Bar` (with context-sensitive key hints on the left) that automatically expires and clears after ~2.5-3 seconds without hiding background execution progress.
    - **3. Modal confirmation prompts (`Bottom Bar` full-width modal takeover)**: all user confirmations (`Execute` / `Overwrite` / `Append`, `q`/`Ctrl+C` leave, `SIGINT` stop, `>100KB` large output copy) temporarily take over the `Bottom Bar` with a high-contrast modal background (`warn`/`err`) and interactive `[ Yes (y/Enter) ]` / `[ No (n/Esc) ]` confirmation buttons, removing duplicate confirmation text from `Actions`.
- Add unit tests in `tests/test_ui.py`, `tests/test_ui_layout.py`, `tests/test_ui_sections.py`, `tests/test_ui_dialogue.py`, and `tests/test_reply.py`.

- Review (uncommitted worktree — changes requested):
  - Delivered & verified:
    - Updated `agents/run.md`, `agents/run-api.md`, and rebuilt `run` with `[<session>] DONE` session completion instructions (`<= 80` cols).
    - Added `DONE_MARKER_RE` and `extract_done_marker()` in `src/reply.py` and wired basic `kind == "done"` handling in `extract_reply_block()`, `clipboard_reply_error()`, `cmd_run_reply()`, and `_paste_from_clipboard()` (`src/ui_dialogue.py`).
    - Set `MAX_CARD_COLS = 80`, updated `format_stats()` to omit `lines`, and removed the `LINES` column from `_render_bundle_table()` (`src/bundle_view.py`), `_colorize_bundle_lines()` (`src/ui.py`), and `_PART_ROW_NUM_RE` (`src/ui_viewers.py`).
    - Updated `render_card()` (`src/ui_layout.py`) to render a 1-line card header above the card box and integrate the first section title directly into the top border rule `╭─ ... ─╮`.
    - Added `toast` and `modal` rendering channels to `footer_line()` (`src/ui_layout.py`), `L` (`cycle_log`) key parsing in `src/ui_pager.py`, and line wrapping (`wrap_w`) in `_card_section()` (`src/ui_sections.py`).
  - To fix:
    1. **Modal confirmation `Enter` key & full-screen/Step-0 coverage (`src/ui_sections.py`, `src/ui_info.py`, `src/ui_pager.py`, `src/ui_dialogue.py`)**:
       - `footer_line()` renders `[ Yes (y/Enter) ] [ No (n/Esc) ]`, but `_run_sections()` (`src/ui_sections.py:1105`) checks `if key != "copy": continue`, whereas pressing `Enter` returns `key == "enter"`, which silently cancels the confirmation instead of confirming `Yes`. Accept both `"copy"` (`y`/`Y`) and `"enter"` as `Yes` in `_run_sections()` and in `_show_info_view()` (`src/ui_info.py:930-934`, where `if key == "enter": key = "copy"` is placed after `if leave_pending:`).
       - Pass `toast=toast_msg` and `modal=modal_msg` through `_compose_pager_frame()` (`src/ui_pager.py:387-434`) so fullscreen panel views (`state.fullscreen is not None` in `src/ui_sections.py:1049-1081`) and `START SESSION` (`src/ui_info.py:920`) render the modal bottom-bar takeover and toast channel consistently, and remove the dead `if view.confirm is not None: return [view.confirm[1]]` fallback in `_overview_tail()` (`src/ui_sections.py:906-907`).
       - Strip trailing `[y/N]` from modal confirmation strings (`LEAVE_CONFIRM`, `SAFETY_CONFIRM`, `INTERRUPT_CONFIRM`, `DELETE_CONFIRM`, `large_copy_prompt`) when rendered alongside `[ Yes (y/Enter) ] [ No (n/Esc) ]`, and gate `Overwrite step` / `Append` on `START STEP` conflicts (or safety findings) through `view.confirm`.
       - Track toast expiration via a monotonic timestamp (`toast_until`) rather than `if key == "tick" and view.live is None`, so toasts also expire after `TOAST_TTL_S` (~2.5-3s) while a step is running (`view.live is not None`) or while the user presses navigation keys.
    2. **3-tab `l(og)` model (`Term` / `Part` / `Raw`, `Bundle` / `Part`) & automatic `Part` preview (`src/ui_sections.py`, `src/ui_viewers.py`, `src/ui_info.py`, `src/bundle_view.py`)**:
       - In `Output Log`, the `Raw` tab (`mode == "request"` in `log_view_section()`, `src/ui_sections.py:670-671`) currently calls `model_request_text(sdir, label)`, which returns the *previous* step's payload (`s1/0` on step 1) instead of the current step's outbound payload (`clipboard_payload()` / `step_payload(out_path)`: `[<session>/<step>] START ... END` plus `<step>/prompt.md` when present).
       - In `Output Log`, the `Term` tab (`_format_term_log_lines()`, `src/ui_sections.py:599-629`) is called from `log_view_section()` without passing `op_timings`, `live.live_operations()`, `rc`, or `failed_step`: during live execution `<step>/meta.json` does not exist yet so no `▸ [k/N] [<tag>] <desc>` headers render; for commands with no output or unindexed trailing error lines (e.g. `stdin_diag_lines`), ensure command lines / failure status and any trailing output lines outside operation ranges are preserved.
       - In `Output Log`, the `Part` tab (`step_part_lines(..., source="output")`, `src/ui_viewers.py:59-67`) currently shows only the raw output slice (or `(no output)`) without the operation's command header (`▸ [k/N] [<tag>] <desc>`) or SGR colors from `out.ansi`.
       - Store the active tab per panel (`INPUT_LOG` and `OUTPUT_LOG`) rather than a single shared `state.log_part: str | None`, so switching one card's log to `Part` does not reset the other card's log tab; remove dead `model_thinking_text()` or use it as fallback when `reply.raw` is absent.
       - Automatically switch the owning card's log panel to `Part` whenever the parts table (`PARTS_PANEL`) is focused (`_select_panel`, `_cycle_focus`, `Left`/`Right` column switch) as well as on `Up`/`Down`, and ensure `Esc` (and `"back"` in line mode) inside the parts table restores the default full tab (`Term` / `Script` / `Bundle`) and returns focus to `Actions`.
       - Omit synthetic `[total]` summary rows (`_collect_hierarchy_rows` in `src/bundle_view.py:300`) when rendering part tables so only real parts `#1..#N` appear, and support `[Bundle] Part` / `Bundle [Part]` log tabs on `Step 0` (`START SESSION`).
    3. **Background execution progress format & live operation total (`src/runner.py`, `src/ui_dialogue.py`, `src/ui_layout.py`, `src/ui_sections.py`)**:
       - In `src/runner.py:886-895`, `live.live_operations()` returns only *completed* operations (`snapshot_operations`), so `len(live.live_operations())` in `live_status_line()` (`src/ui_dialogue.py:245`) produces `[1]` on op 1 and `[2/1]` on op 2. Expose `self.progress.total` in `active_operation()` (e.g. `"total": self.progress.total`) and use it for `[k/N]`.
       - Include the step label and active operation detail (`● RUNNING <label> · <elapsed> · [k/N] [<tag>] <desc>`) in the Top Bar `phase_badge()` and in the running card's header (`render_overview()` in `src/ui_sections.py:388`), and include card slot and size/token stats (`[slot] <Card Title> · <size> · ~<tokens>`) in card headers.
    4. **Dynamic content-aware panel row allocation & protected `Actions` (`src/ui_sections.py`, `src/ui_layout.py`)**:
       - In `render_overview()` (`src/ui_sections.py:356-371`), `Reasoning` is capped at `(lh - 5) // 3` and `Prompt` at `PROMPT_ROWS = 3` while `INPUT_LOG` / `OUTPUT_LOG` are the sole `want=None` flex panels, so a 1-line `Script`/`Term` log receives 10+ blank rows while a 15-line `Reasoning` or 8-line `Prompt` is forced to scroll. Distribute spare rows across content panels that need them (`Log`, `Reasoning`, `Prompt`) based on their actual wrapped line counts, and protect `Actions` (`want == minimum`) from shrinking in `allocate_section_rows()` (`src/ui_layout.py:99-105`).
       - Keep outer card border T-junctions (`├`, `┤`) painted in `border` (`accent` when card is active) while highlighting only the focused panel's title in bold `accent` (`render_card()` in `src/ui_layout.py:145-149`).
    5. **Unified 80-col inline cards (`START SESSION`, `START STEP`, `END STEP`) (`src/ui.py`, `src/inspect_cmd.py`)**:
       - In `_render_block()` (`src/ui.py:795`), `width = max(min(cols, 48), display_width(hdr) + 8)` caps top `╭─ ... ───` and bottom `╰───────` rules at 48 columns instead of spanning the card width up to `MAX_CARD_COLS = 80`.
       - Unify the aligned header block across all three inline cards so `Stats:`, `Exit:`, `Error:`, and `Fix:` are aligned with `Step:`, `Workdir:`, `Sandbox:`, `Role:`, `Task:`, `Title:` inside one header block without a blank separator line before `Stats:` in `START SESSION` (`build_box_body_lines()` in `src/ui.py:1284`) and without unaligned `Stats:`/`Exit:`/`Error:`/`Fix:` appended after `format_session_header_lines()` in `START STEP` / `END STEP` (`src/ui.py:1190-1198, 1727-1745`).
       - Stop pre-truncating `Error:` to a single line in `_extract_last_error_line()` (`src/ui.py:945-946`) before card wrapping so `Error:` and `Fix:` wrap up to 2 lines with hanging indent aligned to the value column before truncating at the end of line 2 with `…`.
       - Remove the remaining `lines` count from `_session_stats_lines()` / `render_end_session_card()` if any, and ensure `END SESSION` uses unified header formatting.
    6. **`[<session>] DONE` completion report & TUI status badge (`src/reply.py`, `src/inspect_cmd.py`, `src/ui_dialogue.py`, `src/ui_layout.py`, `src/agent.py`)**:
       - Preserve and render `extracted["reasoning"]` (the model's final completion summary preceding `[<session>] DONE`) in CLI mode (`cmd_run_reply()` / `render_end_session_card()`) and in the fullscreen TUI (`_paste_from_clipboard()`), and display a completion status badge (`DONE` / `COMPLETED`) in the fullscreen TUI when `is_session_completed(sdir)` is true.
       - In `normalize_tool_call_to_reply()` (`src/agent.py:610`), check `m_inner.get("kind") != "done"` before unwrapping `m_inner.get("payload")`.
    7. **Documentation sync (`AGENTS.md`, `README.md`, `docs/adr/0004-two-card-tui-layout.md`)**:
       - Update stale references to `100-column START STEP preview card` and model `--done` in `AGENTS.md`, and update `README.md` / `docs/adr/0004-two-card-tui-layout.md` to reflect the 3-tab `Log` (`Script`/`Term`, `Part`, `Raw` cycled with `L`), auto-`Part` preview on table focus, card header row above `╭─ <first_panel> ─╮`, dynamic section heights, and the 3 separated progress/toast/modal channels.

# 🎯 [NEXT] D4: Design workspace state fingerprinting and drift detection across steps

- Depends on: F92, F93
- Explore computing a lightweight workspace state fingerprint (`state_before` / `state_after`, e.g. Git `HEAD` + status/diff digest or non-Git directory metadata hash) around step execution in `src/runner.py`.
- Define how state drift between consecutive steps (manual edits or external processes modifying files after the previous step's `state_after`) is detected, surfaced in `src/ui.py` (`START STEP` / `END STEP`), and classified as mutating vs read-only in `src/safety.py` and `tests/test_runner.py` and `tests/test_safety.py`.

# 🎯 [NEXT] B20: Fix buffered SSE streaming, OpenAI cached prompt token double-counting, and AI gateway/Vertex endpoint & header support

- Depends on: F102
- Depends on: F118 -> F125
- Bump: `PATCH`
- Fix `F102` review findings, add incremental `on_thinking` streaming callbacks, and add cloud/enterprise AI gateway compatibility in `src/agent.py` and `src/config.py`:
  - **Incremental SSE streaming & `on_thinking` callback (`iter_sse_events`, `_open_sse_request`, `stream_anthropic_messages`, `stream_openai_chat`, `request_model_turn`):** Yield `(event_name, data_str)` tuples incrementally as lines arrive from the HTTP response stream inside the `with` context instead of buffering the entire response into a `list` before returning from `_open_sse_request()`, so `on_text` and `on_thinking` (for Anthropic `thinking_delta` / initial `thinking` and OpenAI `reasoning_content` / `reasoning` deltas) callbacks fire live during streaming.
  - **Accurate total input context tokens across Anthropic and OpenAI-compatible providers (`normalize_usage_dict`, `_accumulate_usage`, `_reported_prompt_tokens`, `append_assistant_turn`):** Account for provider semantics where Anthropic `input_tokens` excludes `cache_read_input_tokens + cache_creation_input_tokens` whereas OpenAI-compatible `prompt_tokens` already includes `cached_tokens` (copied to `cache_read_input_tokens`), avoiding double-counting cached tokens when checking `RUN_BLOCK_COMPACT_TOKENS` and recording `last_input_tokens`.
  - **Cloud & enterprise AI gateway compatibility (`resolve_provider_endpoint`, profile `headers` / `auth_header`):** Recognize `/openapi` (e.g. GCP Vertex AI `.../endpoints/openapi`) alongside `/v1` and `/openai` in `resolve_provider_endpoint()` so it appends `/chat/completions` rather than `/v1/chat/completions`, and support optional profile `headers` (dict of custom HTTP headers) and `auth_header` (`"bearer"` or `"x-api-key"`) so Anthropic/OpenAI enterprise gateways (such as `claude-appgw`, LiteLLM, Cloudflare, Portkey, or Vertex proxies) can authenticate with either `x-api-key` or `Authorization: Bearer`.
- Add unit tests in `tests/test_agent.py` verifying incremental `on_text` and `on_thinking` emission before stream completion, OpenAI vs Anthropic compaction threshold token accounting, `/endpoints/openapi` URL resolution, and custom gateway headers.

# 🎯 [NEXT] F126: Redesign fullscreen TUI into multi-card state ribbon with f/F panel zoom, modal bottom bar, and persistent fullscreen lifecycle

- Depends on: F125 -> F128
- Bump: `MINOR`
- Redesign the fullscreen TUI (`src/ui_layout.py`, `src/ui_sections.py`, `src/ui_dialogue.py`, `src/ui_info.py`, `src/ui_pager.py`, `src/ui_history.py`, `src/ui_viewers.py`, `src/ui_prompt.py`, `src/config.py`, `src/runner.py`, `src/inspect_cmd.py`, `docs/adr/0004-two-card-tui-layout.md`) into a unified multi-card state ribbon (`Step 0`, `Step #: Input`, `Step #: Output`) with a persistent alternate-screen lifecycle:
  - **Persistent fullscreen lifecycle, no unconfirmed exits, & interactive inline card handoff on exit**:
    - Hold `\033[?1049h` and raw TTY mode across the entire fullscreen session so actions (`Copy`, `Paste`, `Execute`, conflict resolution, and in-place transitions) never flash or drop back to the main terminal buffer.
    - Remove all unconfirmed fullscreen exits: `i` inside the TUI never exits; `Enter`/`y`/`c` in `Step 0` (`START SESSION`) copies to clipboard in place and stays in fullscreen; `Paste from clipboard` parses and materializes the next `Step #: Input` card (or the model's `[<session>] DONE` final completion card) directly inside the TUI without leaving `\033[?1049h`; only `q` or `Ctrl+C` (outside text editing) triggers the modal exit confirmation (`Leave fullscreen TUI? [y/N]`) in the bottom bar.
    - Eliminate main-screen terminal leakage and flicker during fullscreen sessions: never print inline `START STEP` boxes to the normal terminal buffer before `open_info` or between fullscreen `Paste` / `Execute` turns (keep the normal terminal buffer untouched while inside `\033[?1049h`, instead of leaving a trail of orphaned `START STEP` boxes with `✓ Pasted the next ...` and no `END STEP`).
    - Fix `STEP ALREADY EXISTS` in-TUI execution and output visibility: resolve `step_dir` for output breakdown from the existing `<sdir>/<step>` (`out_path.parent`) rather than `.pending-<step>`, display the existing step's `Step #: Output` card alongside the candidate `Step #: Input` card, and execute `Overwrite step` / `Append as sN/k` (and scripts edited in TUI after syntax re-validation) directly in place inside the fullscreen ribbon.
    - **Seamless exit into a live interactive inline card (round-trip `i(nfo)` <-> `q -> y`)**:
      - Whenever the user confirms exiting fullscreen (`q` -> `y`), never drop abruptly to a bare shell prompt if the session was entered from an inline card or via `run -i`: transition to the live interactive inline card representing the session's current head state on the ribbon:
        1. If the session head is `Step 0`, render/return to the interactive `START SESSION` inline card (`[Y/n/p(rompt)/i(nfo)]`).
        2. If the session head is an unexecuted `Step #: Input` (including a newly pasted step in TUI), render the interactive `START STEP` inline card for that head step (`[Y/n/i(nfo)]`) so the user can execute/cancel it in normal mode or press `i` to re-enter fullscreen.
        3. If the session head is a finished `Step #: Output` (even if fullscreen was originally entered from `START STEP` before in-place execution, or opened via `run -i`), close any prior `START STEP` inline box with its execution status line and immediately open the interactive `END STEP` inline card (`offer_clipboard_copy`: `[Y/n/p(rompt)/i(nfo)]`) for the latest step so the user can continue in normal mode or press `i` to return to fullscreen at any time.
  - **Compact 1-2 line Top `Session Panel`**:
    - Render session identity on the left (`<session>   <workdir>   Role: <role>   Task: <task>   Title: <title>`) and service telemetry on the right (`● RUNNING ...` or `✓ DONE` badge, `sandbox:<mode>   context: ~<used> / <limit> (<pct>%)` or `context: ~<used>`) using numeric values only (no `▰▰▱▱` bar graph), fitting on 1 line on wide terminals and wrapping to at most 2 lines on narrow terminals.
  - **Card Ribbon model (`Step 0`, `Step #: Input`, `Step #: Output`), configurable `card_min_cols` (default 80), resize (`SIGWINCH`), & dynamic content-fitted panel heights**:
    - Model the session as an ordered ribbon of full-height state cards, where each card renders its header (`[slot] Step 0` / `[slot] Step #: Input` / `[slot] Step #: Output [LATEST]` with status, total size, and `~tokens`) on the row directly above its top border `╭─ <first_panel> ───╮` (per `F128`):
      - `Step 0` (initial bundle `<session>/0`): panels `b(undle)`, `l(og)` (`Bundle` / `Part`), `p(rompt)`, `a(ctions)` (`Copy to clipboard`, `Paste from clipboard`).
      - `Step #: Input` (from model): panels `r(easoning)` (rendered terminal Markdown), `s(cript)` (operation parts `#1..#N`), `l(og)` (`Script` / `Part` / `Raw`), `a(ctions)` (`Execute script`, or conflict choices `Append as sN/k`, `Overwrite step`, `Copy existing`).
      - `Step #: Output` (execution result / user reply): panels `r(esult)` (operation result parts `#1..#N` with timings/status), `l(og)` (`Term` / `Part` / `Raw`), `p(rompt)`, `a(ctions)` (`Stop execution (SIGINT)` while running; `Copy to clipboard`, `Copy prompt only`, `Paste from clipboard` when finished). Omit standalone `End session` action from card `Actions` and mark the last card on the ribbon explicitly as the latest/head card (or `DONE` / `COMPLETED` when the model reported `[<session>] DONE`).
    - **Dynamic content-aware panel heights, auto-collapse of empty panels, & fixed bottom-anchored `a(ctions)`**:
      - Keep `a(ctions)` strictly fixed in height to its action button rows (never elastic) and anchored at the very bottom of every card.
      - Size content panels dynamically from their wrapped content row counts so no panel displays empty blank padding rows while another panel in the same card requires scrolling (e.g. a 2-row `Result` or `Script` table takes only 2 rows, handing all remaining rows to `l(og)`, `p(rompt)`, or `r(easoning)`).
      - Automatically collapse empty panels to their 1-line header divider (`╭─ ... ─╮` or `├─ ... ─┤` with 0 body rows) in both `Step #: Input` and `Step #: Output`:
        - In `Step #: Input`: if `r(easoning)` is empty, collapse `r(easoning)` so `s(cript)` and `l(og)` get the space; if `s(cript)` is empty (prose-only model reply or `[<session>] DONE` completion summary without a command block, where `l(og)` is also empty unless live API `Thinking` is streaming), automatically collapse both `s(cript)` and `l(og)` to 1-line headers so `r(easoning)` expands to fill the entire card height above the fixed `a(ctions)` panel.
        - In `Step #: Output`: if no script was run (or `r(esult)` and `l(og)` are empty, e.g. replying with a prompt to a prose-only turn, after `[<session>] DONE`, or prompt-only skip), automatically collapse `r(esult)` and `l(og)` to 1-line headers so `p(rompt)` expands to fill the entire card height above the fixed `a(ctions)` panel.
    - **Configurable minimum card width (`card_min_cols` / `RUN_BLOCK_CARD_MIN_COLS`, default `80`) & `mc`-style live terminal resize (`SIGWINCH`)**:
      - Compute the number of side-by-side visible cards as $K = \max(1, (\text{cols} + 1) // (\text{card\_min\_cols} + 1))$ where `card_min_cols` defaults to `80` and is configurable via `config.json` / `.run-block.json` (`card_min_cols`) and `RUN_BLOCK_CARD_MIN_COLS`, distributing the full terminal width `cols` evenly across the $K$ visible cards.
      - On terminal resize (`SIGWINCH`), recompute $K$, card widths, panel row allocations, and wrapped text lines immediately while adjusting `(window_start W, active_slot S)` so the currently active card $A = W + S$ always remains visible and focused on screen when $K$ shrinks or grows.
    - Ribbon navigation (`window_start` $W$, `active_slot` $S \in [0, K-1]$) — available at all times including while a step is executing in the background:
      - Number keys `1..K` select the active visible card slot $S$ directly; `Tab` / `Shift+Tab` cycle the active card slot left-to-right across visible cards on screen without moving the ribbon.
      - `]` and `[` shift the ribbon window $W$ right/left by 1 card while preserving the active screen slot $S$ (`3 [4] 5` -> `4 [5] 6`, `[3] 4 5` -> `[4] 5 6`, `3 4 [5]` -> `4 5 [6]`), doing nothing when the ribbon hits either end; `{` and `}` jump the ribbon window to the start or end.
      - Starting script execution or pasting a new reply appends the new card, shifts the ribbon by 1 card, and focuses the new card.
  - **Card border fix, panel focus hotkeys, `Esc` hierarchy, and `f` / `F` zoom modes**:
    - Fix active card border rendering in `render_card()`: keep the entire outer frame of the active card (including top `╭─...─╮`, left `├` and right `┤` T-junctions on internal panel dividers, and bottom `╰─...─╯`) painted in blue (`accent`), internal horizontal divider rules in grey (`muted`), and highlight only the active panel's title in bold blue (`accent`).
    - Focus panels inside the active card via their single-letter header hotkeys (`b`, `r`, `s`, `l`, `p`, `a`); pressing the lowercase hotkey of the already focused panel is a no-op.
    - Hierarchical `Esc` behavior: active card always has an active panel (default `a(ctions)`). `Esc` exits `F` / `f` zoom first; inside `bundle`/`script`/`result`, `Esc` switches `l(og)` back to its default full tab (`Term` / `Script` / `Bundle`) and returns focus to `a(ctions)`; inside any other panel `Esc` returns focus to `a(ctions)`; inside `a(ctions)` `Esc` resets selection to the first button.
    - Three panel display modes: normal card layout, `f` (full-card zoom: collapses other panels in the active card to 1-line headers, preserving full-card zoom when switching panels; for `bundle`/`script`/`result`, `f` splits the card ~50/50 with `l(og)` so `l(og)` never collapses), and `F` (full-screen zoom across the entire terminal width between `Session Panel` and `Bottom Bar`, also pairing `bundle`/`script`/`result` 50/50 with `l(og)`).
- Add unit tests in `tests/test_ui.py`, `tests/test_ui_layout.py`, `tests/test_ui_sections.py`, `tests/test_ui_dialogue.py`, `tests/test_ui_history.py`, and `tests/test_config.py`.

# 🎯 [NEXT] F106: Add model-order (system/user) view mode and interactive toggle to --bundle-plan and START SESSION info

- Depends on: F102
- Depends on: F108
- Depends on: F126
- Bump: `MINOR`
- Move the dynamic session preamble below the static `[system]` prefix in `<session>/0` and add an explicit model-delivery order view mode alongside the source-chain tree in `src/bundle.py`, `src/bundle_plan.py`, `src/bundle_view.py`, `src/ui_info.py`, `src/ui_sections.py`, `src/header.py`, and `README.md`:
  - **Cache-friendly `<session>/0` prefix ordering (`src/bundle.py`, `src/bundle_plan.py`, `src/agent.py`)**:
    - Move the dynamic session preamble (`Session`, `Next-Block`, `Workdir`, `Sandbox`, `Date`, `Role`, `Task`, `Title`) in `<session>/0` (`format_start_bundle()` and `reconcile_bundle_plan()`) below the static `===== Rules =====` (and root `AGENTS.md`) prefix and immediately above dynamic `cmd` / `file` sections and `===== Prompt =====`, so flat text/clipboard chat sessions share the exact same byte-identical `[system]` -> `[user]` cache-friendly prefix order from token 0 as built-in API mode (`split_bundle_for_api()`) and `--bundle-plan --order`.
    - Keep `_update_bundle_text_header()` and preamble header parsing working cleanly when the session header block sits after the static `[system]` prefix.
  - **Model-delivery order view (`--bundle-plan --order` and `Step 0` `b(undle)` panel toggle in `src/bundle_view.py`, `src/ui_info.py`, `src/ui_sections.py`, `src/header.py`)**:
    - Support `--order` (and `--tree`, default `--tree`) on `run --bundle-plan [<session>] [--order | --tree] [--json]`.
    - In `order` mode, render bundle parts strictly in their stitched prompt delivery order grouped under the two API message containers defined in `docs/adr/0001-built-in-api-agent-mode.md`: `[system]` (all `kind == "rule"` parts in exact `===== Rules =====` order plus root `AGENTS.md` `kind == "file"`) and `[user]` (`kind == "header"` session preamble followed by `cmd`, remaining `file`, and `prompt` parts in exact `line_start..line_end` order), displaying each part's canonical part index (without `lines` column per `F126`).
    - In the `Step 0` card's `b(undle)` panel in the fullscreen TUI, bind hotkey `o` (`o(rder): model/tree` in the bottom bar) to toggle live between the collapsible source-chain tree and the model-delivery order table while keeping part selection (`#1..#N`) synchronized with the `l(og)` panel (`Bundle` / `Part` tabs).
- Add unit tests in `tests/test_bundle.py`, `tests/test_agent.py`, and `tests/test_ui.py` covering cache-first `<session>/0` preamble placement, `--bundle-plan --order`, `[system]`/`[user]` grouping metrics, and interactive `o` mode toggling in `Step 0`.

# 🎯 [NEXT] F127: Add in-panel Prompt editor, external editor handoff with Orig log tab (including Result editing), and mc-style SGR mouse support

- Depends on: F126
- Bump: `MINOR`
- Enhance the multi-card fullscreen TUI (`src/ui_editor.py`, `src/ui_artifacts.py`, `src/ui_sections.py`, `src/ui_layout.py`, `src/ui_pager.py`, `docs/adr/0002-inline-editor-and-editor-handoff.md`, `docs/adr/0004-two-card-tui-layout.md`) with direct in-panel `Prompt` editing, universal external editor handoff (`e`) with original artifact comparison, and `mc`-style SGR mouse support (cursor-targeted wheel scrolling and in-panel drag text selection):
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
- Add unit tests in `tests/test_ui_editor.py`, `tests/test_ui_artifacts.py`, `tests/test_ui_sections.py`, and `tests/test_ui.py`.

# 🎯 [NEXT] F129: Add embeddable session Terminal card (t) to fullscreen TUI ribbon

- Depends on: F126 -> F127
- Bump: `MINOR`
- Add a persistent, session-wide interactive `Terminal` card that embeds directly into the fullscreen TUI card ribbon (`src/ui_sections.py`, `src/ui_layout.py`, `src/ui_pager.py`, `src/ui_editor.py`, `docs/adr/0004-two-card-tui-layout.md`):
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
- Add unit tests in `tests/test_ui_sections.py` and `tests/test_ui.py` covering the 3 ribbon states of the `Terminal` card (`off-ribbon`, `on-ribbon off-screen`, `on-ribbon on-screen`), `t` toggle/re-embed behavior across $K=1$ and $K \ge 2$, mouse activation, and modal input isolation.

# 🎯 [NEXT] D6: Design session execution policies and post-step revert guards

- Depends on: D4, F114
- Evaluate declarative session-level execution constraints, granular per-step sandbox permissions, and network domain allowlisting on top of `Bundle-Workdir` and `Bundle-Mount` (`F114`) in `meta.json` / `context-bundle-protocol` preamble headers (`src/bundle.py`, `src/config.py`, `src/runner.py`, `src/safety.py`, `src/ui.py`):
  - Role & path write policies: support role-based allowed write globs (e.g. `role=plan` restricted to `TODO*.md`, `role=design` restricted to `docs/adr/**`, `AGENTS.md`, and `TODO*.md`, `role=review` restricted to `TODO*.md`), hard blocks on destructive patterns (`rm -rf /`, `rm -rf ~`, outside-`Workdir` deletes, `.git/hooks` or `~/.ssh` tampering), and pre-step working-tree snapshots (`git stash create`) with one-key `r(evert)` in `END STEP` (or automatic rollback on policy violation).
  - Granular per-step sandbox elevation in `START STEP`: building on the tool-agnostic `Bundle-Workdir` and `Bundle-Mount` file/directory mounts from `F114` (keeping `run-block` completely decoupled from `todo-md` file formats), default to `nonet` / `strict` OS-level isolation (`bwrap` / `sandbox-exec`, hiding `~` and `~/.ssh` so even obfuscated Python/Node commands triggered by a prompt injection cannot exfiltrate secrets or access the network at the syscall level), detect when a step requires network access (`git push`/`pull`, `curl`) or extra directory mounts in `src/safety.py`, and let the user grant one-step network or extra-folder access interactively in `START STEP` via `s(andbox)` without disabling isolation for the rest of the session.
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

# 🎯 [NEXT] F103: Add proposed step state machine, safe autopilot, and supervisor-session CLI (run --step)

- Depends on: F93
- Depends on: F101 -> F102 -> B20
- Depends on: L1 -> F104
- Depends on: B17
- Depends on: F128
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

# 🎯 [NEXT] F88: Integrate interactive TUI API agent loop, live awaiting_reply SSE streaming, and provider cache stats

- Depends on: F103
- Depends on: F126 -> F127
- Bump: `MINOR`
- Connect the built-in API agent loop (`F103`) and token/cache telemetry to the multi-card fullscreen TUI ribbon (`F126`, `F127`) and inline cards (`src/ui.py`, `src/ui_info.py`, `src/ui_sections.py`, `src/ui_dialogue.py`, `src/ui_prompt.py`, `src/cli.py`, `src/header.py`, `README.md`) per `docs/adr/0001-built-in-api-agent-mode.md`:
  - **Global `Clipboard` / `API` mode & model profile switcher in TUI**:
    - Provide an in-TUI mode/profile switcher to toggle between `Clipboard` mode and `API` mode and select the active model profile for the session (displaying the active profile in the right service area of the top `Session Panel`).
  - **API send (`Send to model` / `Send prompt only` alongside `Copy to clipboard` / `Copy prompt only`) & live streaming into a new `Step #: Input` card**:
    - When `API` mode (or a model profile) is active, present `Send to model` and `Send prompt only` (sending `[<session>/<step>] Output omitted (<size>); see user prompt below.` + `<step>/prompt.md`, or `[<session>/<step>] NOT RUN: skipped by user; see prompt below.` + `<step>/prompt.md`) in the `a(ctions)` panel of `Step 0` and `Step #: Output` cards alongside `Copy to clipboard` and `Paste from clipboard` (and `Send to model (<profile>)? [Y/n/a(uto)/c(opy)]` in inline cards).
    - Require a modal `Bottom Bar` confirmation (confirmable via keyboard `y`/`Enter` or mouse click on `[ Yes ]` in the bottom bar, including the 100 KB large-output warning when applicable) before dispatching `Send to model` / `Send prompt only`.
    - Upon confirmation, append the new `Step #+1: Input` card to the ribbon, shift the ribbon to make it active, show live request/streaming progress in the `Bottom Bar`, and stream incoming model reasoning and thinking live into the `r(easoning)` and `l(og)` (`Thinking`) panels of the new `Step #+1: Input` card, transitioning its `a(ctions)` panel to `Execute script` once the tool call / runnable block arrives.
    - When the model replies with prose only (`outcome: "awaiting_reply"`), `s(cript)` and `l(og)` auto-collapse in `Step #+1: Input` so `r(easoning)` fills the card, and the paired `Step #+1: Output` card auto-collapses `r(esult)` and `l(og)` so `p(rompt)` fills the card above `a(ctions)` for writing and sending the user's reply.
  - **Provider token & cache telemetry in the top `Session Panel`**:
    - Display exact provider token usage (`input / output / cached` tokens), cache hit percentage, and remaining Anthropic cache TTL in the numeric `context:` summary on the right side of the top `Session Panel` and on inline `END STEP` / `END SESSION` cards while keeping fast offline `count_tokens()` estimation for pre-flight steps.
  - Document `--profile` / `-P`, `--continue`, `--autopilot`, `--step`, and fullscreen TUI controls in `src/header.py` (`--help`), `agents/run.md`, and `README.md`, and add unit tests in `tests/test_ui.py`, `tests/test_ui_sections.py`, and `tests/test_cli.py`.

# 🎯 [NEXT] F123: Add session archiving to run --clean (with --purge for deletion) and auto-archiving on session completion

- Depends on: F88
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
- Design an interactive Midnight Commander-style fullscreen session catalog (`run -i` / `run --list` interactive mode in `src/inspect_cmd.py`, `src/ui_info.py`, `src/ui_layout.py`) for browsing active and archived (`F123`) sessions:
  - Two-panel session browser layout: filterable/sortable session list table on the left (session ID, date, workdir, role, task/title, step count, status/completed badge, total tokens/size) and live session preview / step list on the right.
  - Seamless drill-down: pressing `Enter` on any session opens its full-screen Card Ribbon (`Step 0`, `Step #: Input`, `Step #: Output`) to inspect history or resume/continue execution from any step, and returning from the session ribbon goes back to the session catalog.
  - Management actions in the catalog: archive/unarchive, clean/delete with bottom-bar modal confirmation, search/filter (`/`), and sort by recency/size/project.

# ⏸️ [HOLD] D9: Design machine-readable runner contract (--json step output and plan/execute handshake) — *Defer external machine-readable runner contract until an external client is needed; built-in API agent mode (D10) runs in-process*

- Depends on: F79, F83, F88
- Design contract to let an external API/TUI/IDE client drive `run` cleanly without parsing TUI frames or overloading `-y`/`--yes`.
- Align with `F83` step outcome metadata in `<session>/<step>/meta.json` (`outcome`: `ok`/`failed`/`syntax-error`/`not-run`/`aborted`/`saved`, `exit_code`, `duration_ms`, `reason`, `fix_target`) and `D10`/`F88` in-process step structures to evaluate structured `--json` execution output for `<session>/<step>` (including safety findings, auto-repair/renumber notes, and clean `[sN/k]` LLM payload) and a two-phase `plan -> approve -> execute` CLI handshake for external clients.
- Coordinate with `F42` (`--done` completion state) and `F46` (`bundle_plan` metadata).
