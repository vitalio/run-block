# 🎯 [NEXT] B29: Match wrapped 70-column Workdir lines in inline card tests on macOS

- Depends on: F130
- Bump: `PATCH`
- Update `tests/test_ui.py` assertions that expect `Workdir:` on a single unwrapped line inside 70-column inline `START STEP` cards (`MAX_CARD_COLS = 70`), where longer macOS temporary paths (`/var/folders/...` and `/private/var/folders/...`) wrap onto a continuation line:
  - In `test_visual_hierarchy_border_colors_and_block_plan_highlights` (`tests/test_ui.py`), match the wrapped `Workdir:` line (with yellow ANSI highlight on `other_dir` across wrapped continuation lines or unwrapped visible text) instead of requiring an unwrapped single-line `f"\x1b[2mWorkdir:\x1b[0m \x1b[1;33m{other_dir}\x1b[0m"`.
  - In `test_end_not_run_syntax_error_headers_with_step_meta` (`tests/test_ui.py`), match `Workdir:` and `str(proj.resolve())` across wrapped card lines (`│            ...`) instead of `r"Workdir:\s+" + re.escape(str(proj.resolve()))`.
- Acceptance criteria:
  - Both `test_visual_hierarchy_border_colors_and_block_plan_highlights` and `test_end_not_run_syntax_error_headers_with_step_meta` pass on both Linux (`/tmp/...`) and macOS (`/var/folders/...`, `/private/var/folders/...`).
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass cleanly.

# 🎯 [NEXT] B28: Wrap inline card status lines to card width before closing bottom border

- Depends on: F130
- Bump: `PATCH`
- Wrap the closing `status_line` in inline confirmation and clipboard cards (`offer_clipboard_copy()`, `confirm_execution()`, and `_prompt_yes_no_box()` in `src/ui_prompt.py`) to `max(1, card_cols(term_cols) - 2)` via `_wrap_box_line()` before prefixing with `_prefix_block_line()` and drawing the bottom rule:
  - Currently `offer_clipboard_copy()` writes `\r\033[K{prefixed_status}\n\r\033[K{bottom}\n` without wrapping `status_line`, so long paths (e.g. `✓ Copied /Users/.../out to clipboard.`) overflow the terminal width, overwrite the `╰` character of the existing bottom border on the next row, and leave a duplicate `╰───` rule below.
  - Apply the same wrapped status rendering helper across `offer_clipboard_copy()`, `confirm_execution()`, and `_prompt_yes_no_box()` using current `_term_size()` width.
- Tests (`tests/test_ui.py`):
  - Add unit tests verifying that long `status_line` values in `offer_clipboard_copy()` and `confirm_execution()` wrap cleanly to `card_cols(term_cols) - 2` with `│` prefixes and a single intact `╰───` bottom border on narrow terminals.
- Acceptance criteria:
  - Confirming `offer_clipboard_copy()`, `confirm_execution()`, or `_prompt_yes_no_box()` with a path/status longer than `card_cols(term_cols)` wraps cleanly inside `│` borders without overwriting or duplicating the `╰───` bottom border.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass cleanly.

# 🎯 [NEXT] F126: Redesign fullscreen TUI into multi-card state ribbon with f/F panel zoom, modal bottom bar, and persistent fullscreen lifecycle — *changes requested: Session Panel colons, in-TUI DONE card & edited/fix in-place runs, unconfirmed y/c exits, run -i & q->y head card handoff, non-head card actions/state, legacy START SESSION cleanup*

- Depends on: F125 -> F128 -> F130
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

- Progress (WIP, uncommitted working tree):
  - Done: `card_min_cols` / `RUN_BLOCK_CARD_MIN_COLS` setting (project-allowlisted, README/help);
    pure ribbon geometry in `src/ui_layout.py` (K, widths, W/S clamp/shift/focus-last, card titles,
    Session Panel with numeric context, outer-frame/muted-divider border fix); new `src/ui_ribbon.py`
    (card model, hotkey panels `r(esult)` etc., content-fitted rows with empty-panel collapse and
    `f`/`F` zoom, step card rendering, ribbon `_run_sections` loop with per-step panel states,
    `1..9`/`Tab`/`[ ] { }` navigation, `Esc` hierarchy); canonical `format_step_status()`.
  - Next: Step 0 bundle card in the ribbon (START SESSION through `_run_sections`); dialogue
    action renames (`Execute script`, `Copy to clipboard`, `Paste from clipboard`, no `End
    session`); in-TUI paste materializing the next Input / DONE card; persistent `?1049h`
    lifecycle (`i` never exits, no inline START STEP leakage); conflict `Overwrite` / `Append`
    in place; `q -> y` handoff to the head inline card; ADR 0004 / README / AGENTS sync.

- Review (720cdd5 — changes requested):
  - Delivered & verified:
    - `card_min_cols` / `RUN_BLOCK_CARD_MIN_COLS` configuration setting (`CARD_MIN_COLS_FLOOR = 20`, project config allowlist, `--help` and `README.md` tables).
    - Ribbon geometry and card border rendering in `src/ui_layout.py` (`ribbon_visible_count()`, `ribbon_card_widths()`, `ribbon_clamp()`, `ribbon_shift()`, `ribbon_card_title()`, `context_usage_text()`, `session_panel_lines()`, and `render_card()` outer accent frame with muted internal dividers).
    - Multi-card ribbon model and loop in `src/ui_ribbon.py` (`Step 0`, `Step #: Input`, `Step #: Output`, content-fitted panel row allocation with empty-panel collapse, `f`/`F` zoom modes, `1..9`/`Tab`/`[ ] { }` navigation, and `Esc` hierarchy) plus held alternate screen helpers in `src/ui_pager.py` (`alt_screen_enter()`, `alt_screen_release()`, `alt_screen_held()`, `main_screen_write()`).
  - To fix:
    1. `src/ui_ribbon.py` (`session_panel_fields()`): format preamble header items on the left of the `Session Panel` with colons (`f"{k}: {v}"`, producing `Role: <role>   Task: <task>   Title: <title>`) instead of `f"{k} {v}"` (`Role <role>`).
    2. `src/ui_dialogue.py` (`_paste_from_clipboard()`), `src/ui_sections.py` (`build_step_sections()`), `src/ui_ribbon.py` (`render_ribbon()`), `src/ui_history.py` (`session_history_labels()`): when `Paste from clipboard` receives a model reply ending with `[<session>] DONE`, materialize and focus the completion card on the ribbon (showing the model's full `completed_report` reasoning with empty `s(cript)` and `l(og)` collapsed to 1-line headers above `a(ctions)`) rather than staying on the previous `Output` card with only the truncated first line in `action_diagnostics()`; compute card header `stats` from the card's actual content (including `reasoning` on prose-only / `DONE` `Input` cards and `prompt.md` on prompt-only `Output` cards).
    3. `src/runner.py` (`run_script()`, `_execute_in_place()`), `src/fix.py` (`cmd_fix()`), `AGENTS.md`, `README.md`: re-validate syntax and execute scripts edited inside the TUI (`e(dit)`) directly in place inside the fullscreen ribbon instead of returning `None` from `_execute_in_place()`, dropping `\033[?1049h` without confirmation, and running inline; in `cmd_fix()`, check `alt_screen_held()` after conflict resolution (`Overwrite step` / `Append as sN/k_m`) and pass `auto_start=True` to `run_script()` (matching `cmd_normal()`) so `--fix` conflicts resolved in TUI run in place rather than printing inline output over the held alternate screen.
    4. `src/ui_ribbon.py` (`_run_sections()`), `README.md`: remove the unconfirmed fullscreen exit on `elif key == "copy" and view.allow_copy: return {"action": "copy", ...}` when a non-head card is focused or `view.dialogue` is `None`; `y` / `c` inside the TUI must copy in place with a toast and keep `\033[?1049h` active so only `q` or `Ctrl+C` (outside text editing) can trigger `Leave fullscreen TUI? [y/N]`.
    5. `src/inspect_cmd.py` (`cmd_info_view()`, `_offer_head_card()`), `src/ui_prompt.py` (`_existing_step_info()`, `confirm_execution()`), `src/runner.py` (`run_script()`):
       - In `cmd_info_view()`, always bind the active dialogue to the session's true head card (`dialogue="session"` when head is `Step 0`, `dialogue="start"` when head is an unexecuted `Step #: Input`, `dialogue="end"` when head is a finished `Step #: Output`, focusing the requested `ref` card on entry when a specific non-head `<session>/<step>` was passed) and populate `duration_s`, `op_timings`, `failed_step`, and `title_kind` from `<step>/meta.json` in `_existing_step_info()`.
       - In `_offer_head_card()` and `confirm_execution()` / `run_script()`, ensure `q -> y` always transitions cleanly to the live interactive inline card of the current head state (`START SESSION` for `Step 0`, `START STEP` for an unexecuted `Step #: Input`, or `END STEP` / `NOT RUN` `offer_clipboard_copy` for a finished or prompt-only-skipped step) without printing an inline `START STEP` box to the main screen for a pasted step that was already executed or skipped in place inside the TUI.
    6. `src/ui_ribbon.py` (`RibbonState`, `_run_sections()`, `render_ribbon()`):
       - Allow `Enter` on `b(undle)` / `s(cript)` / `r(esult)` (`_open_part_viewer()` / `_open_operation_viewer()`), `e(dit)` on `Step 0` `p(rompt)` and bundle artifacts (calling `refresh_bundle_meta()`), and `m(eta)` on `Step 0` and history cards even when `act_label != view.label` (`not is_head_label`).
       - Key `RibbonState.states` by card `(label, role)` (or isolate per-role focus/cursor state) so switching between `Step N: Input` and `Step N: Output` via `Tab` / `Shift+Tab` / `1..K` preserves each card's focused panel (`Reasoning`, `Prompt`, etc.) and does not auto-focus `s(cript)` or flip `Input Log` to `Part` when moving from `r(esult)` on `Output` to `Input`; ignore `f` (card-level zoom) when `a(ctions)` is focused so `Esc` is not consumed by a no-op zoom state.
    7. `src/ui_info.py` (`_show_info_view()`, `_build_info_screen()`), `src/ui_viewers.py` (`bundle_log_rows()`), `src/ui_sections.py` (`SectionLayout.set_cap()`): remove the dead legacy `START SESSION` pager branches, `bundle_log_rows()`, and `SectionLayout.set_cap()` left behind after moving `Step 0` to `_run_sections()` (folded from canceled `F133`) and update unit tests to exercise the live ribbon paths.

8. `src/ui_ribbon.py` (`render_step_card()`, `ribbon_history_panels()`, `_run_sections()`), `src/ui_sections.py` (`_build_view_sections()`, `_mark_parts()`):
       - Clamp `state.cursor` on `down` to `min(state.parts, state.cursor + 1)` in `_run_sections()` before `_set_log_part()` / `_build_view_sections()` runs, so pressing `Down` on the last operation `N` (e.g. item 8 of 8) never builds `part_log_section()` for an out-of-range phantom item `N + 1` (item 9 with empty content) before `_mark_parts()` clamps `state.cursor` during rendering.
       - Keep panel heights stable while stepping through `b(undle)` / `s(cript)` / `r(esult)` rows or switching `Log` tabs: size `Log` from the step's full log (or lock card panel row allocations across cursor/tab changes) so panel heights only change on explicit `f` / `F` zoom, terminal resize (`SIGWINCH`), artifact edits, or lifecycle transitions (paste / execution start / execution finish).
       - Keep `s(cript)` and `r(esult)` cursor and table scrolling synchronized across a step's `Step N: Input` and `Step N: Output` cards, switch both `Input Log` and `Output Log` of that step to their `Part` tab together when browsing either `s(cript)` or `r(esult)` (including on history steps in `ribbon_history_panels()`, which currently strips `PART_LOG_MODES`), and on `Esc` restore both `Input Log` (`Script`) and `Output Log` (`Term`) to their full tab together.

9. `src/ui_sections.py` (`_card_section()`, `_follow_row()`, `_mark_parts()`, `PanelState`), `src/ui_ribbon.py` (`render_step_card()`, `_run_sections()`):
       - Fix panel scrolling and synchronized table scrolling:
         - Return both the active column's selected row and the peer column's matching row (`(row, peer)`) from `_mark_parts()` / `step_table_columns()` and pass each column's own selected row to `_card_section()` so `s(cript)` and `r(esult)` actually scroll together when either table overflows.
         - Include wrapped continuation lines of the selected table entry (from `_render_bundle_table()`) when following the cursor so selecting the last item (e.g. item 8 with a wrapped description) scrolls its continuation lines into view.
         - Reset `state.scroll[log_name] = 0` whenever the `Part` cursor changes or a `Log` tab switches, so selecting a part always shows the top of that part (`1-k/M`, starting at its `▸ [k/N]` header) instead of inheriting `10**9` or a previous bottom scroll offset.
         - Support `PgUp` / `PgDn` when `b(undle)` / `s(cript)` / `r(esult)` is focused by moving `state.cursor` by page step instead of mutating `state.scroll` only to have `_follow_row()` snap back to the unchanged `sel`.
    10. `src/ui_layout.py` (`THEME_PALETTE`, `_card_rule()`, `render_card()`, `pill_text()`, `session_panel_lines()`, `action_pill_rows()`, `footer_line()`), `src/ui_ribbon.py` (`session_panel_fields()`, `render_step_card()`, `ribbon_footer_tail()`), `src/ui_sections.py` (`_term_op_header()`), `src/ui_editor.py` (`_EDITOR_HANDOFF_ENTER`):
       - **Matrix-green accent theme**: switch primary `accent` in `THEME_PALETTE` from blue to Matrix green (and adjust `ok` / secondary tones so active borders, badges, and highlights share a cohesive green palette).
       - **Pill-styled Top `Session Panel`**: render `Session Panel` identity and telemetry items (`<session>`, `<workdir>`, `Role: <role>`, `Task: <task>`, `Title: <title>`, `sandbox:<mode>`, `context: ~<used> / <limit> (<pct>%)`) as background-filled pills (`pill_text()`, with the session pill accented) so item boundaries are immediately visible like in the previous Top Bar.
       - **Active vs inactive card & panel visual hierarchy**:
         - On the active panel of the active card, highlight both the panel title (bold with a distinct background pill/badge) AND its horizontal divider line (`╭─...─╮` or `├─...─┤`) in the accent color, and style header metadata (`stats`, scroll position `a-b/N`, card slot/step/status/mark) with distinct weights/colors so active headers never blend into log content.
         - Remove the vertical accent bar (`┃`, `bar=name == "Prompt"`) from the `p(rompt)` panel, and keep inactive cards strictly muted (no accented headers, no colored operation headers `▸ [k/N]` in inactive cards or conflicting with panel header styling).
         - In `a(ctions)` (`action_pill_rows()`), highlight the selected button with the active accent background only when `a(ctions)` is actually focused on the active card; render buttons in their unselected/muted pill style when another panel (`b`, `r`, `s`, `l`, `p`) holds focus.
       - **Bottom Bar toast & hint cleanup**:
         - Render `ok` / copy toasts (`✓ Copied ...`) in `footer_line()` as a prominent green background pill (`bg="ok"`, `fg="dark"`, bold) on the right of the Bottom Bar.
         - Remove the redundant `b/r/s/l/p/a: panel` hint from `ribbon_footer_tail()` since panel hotkeys are already shown in every panel title (`b(undle)`, `r(easoning)`, `s(cript)`, `r(esult)`, `l(og)`, `p(rompt)`, `a(ctions)`).
       - **External editor handoff (`m(eta)` / `e(dit)`)**: include `\033[0m` (`_ANSI_RESET`) before `\033[2J` in `_EDITOR_HANDOFF_ENTER` (and switch out of `?1049h` cleanly or reset terminal background attributes before clearing) so opening `meta.json` or artifacts in `$VISUAL`/`$EDITOR` does not paint the editor over a leftover dark SGR background.

11. `src/ui_ribbon.py` (`session_panel_fields()`, `_run_sections()`), `src/ui_layout.py` (`footer_line()`), `src/ui_dialogue.py`:
       - Move the live session workflow status badge out of `session_panel_fields()` (where `● RUNNING ...` sits wedged between a long `Title:` and `sandbox:<mode>   context: ...` and shifts the Top `Session Panel` between 1 and 2 lines as operation descriptions change) into the right side of the `Bottom Bar` (`footer_line()`):
         - Keep the Top `Session Panel` strictly for stable session identity pills on the left and `edited` / `sandbox:<mode>` / `context: ...` pills on the right.
         - On the right side of the `Bottom Bar`, display a clear status pill reflecting the current session phase (temporarily yielded to 3-second action toasts such as `✓ Copied ...` when active):
           - `● RUNNING <step> · <elapsed> [· [k/N] [<tag>] <desc>]` while a script is executing;
           - `● AWAITING EXECUTION` when the head is an unexecuted `Step #: Input`;
           - `● AWAITING SEND TO MODEL` on `Step 0` / `Step #: Output` before the bundle/output is copied or sent, switching to `● AWAITING MODEL REPLY` once copied to clipboard (`view.choice == "paste"`) or while awaiting a model reply;
           - `✓ DONE` once the session is completed.

12. `tests/test_ui.py` (`test_height_clamping_altscreen_details_and_display_width`):
       - Update the `l(og)` scroll-range assertion on the 14-row terminal `Step 0` ribbon card from `" 2-3/"` to `" 2-2/"` (matching the 1-line `l(og)` viewport height under the card ribbon layout).

# 🎯 [NEXT] F132: Add Bundle-Pre-Run shell prologue hook and Bundle-Post-Run output filter hook for sessions and steps

- Bump: `MINOR`
- Support the `Bundle-Pre-Run: <shell_cmd>` pre-execution shell prologue hook and `Bundle-Post-Run: <shell_cmd>` output post-processing filter hook from `context-bundle-protocol` across `src/session_meta.py`, `src/bundle.py`, `src/runner.py`, `README.md`, and `AGENTS.md`:
  - **Session metadata & header extraction (`src/session_meta.py`)**:
    - Define `BUNDLE_PRE_RUN_HEADER = "bundle-pre-run"` and `BUNDLE_POST_RUN_HEADER = "bundle-post-run"` and add helpers `get_session_pre_run(sdir: Path | None = None, *, headers: list[tuple[str, str]] | None = None) -> str | None` and `get_session_post_run(sdir: Path | None = None, *, headers: list[tuple[str, str]] | None = None) -> str | None` reading `Bundle-Pre-Run` and `Bundle-Post-Run` from `stdin_headers` or `<session>/meta.json` `headers` (keeping both hidden from `<session>/0` exposed headers as `Bundle-*` transport/system headers).
  - **`Bundle-Pre-Run` shell prologue execution (`src/runner.py`)**:
    - When `get_session_pre_run(self.sdir)` is configured, execute the `Bundle-Pre-Run` command inside the step's shell process in `work_dir` before running the step's script commands so environment exports (`export BUILD=APP`), sourced shell libraries (`source /usr/local/bin/jtools_functions.sh && sb 1`), and shell options persist across all operations in the step.
    - Suppress routine `stdout` produced by `Bundle-Pre-Run` (`>/dev/null`) so environment setup chatter does not clutter operation output, while capturing `stderr` and failing fast (`[<session>/<step>] PRE-RUN ERROR (exit <rc>)`) if `Bundle-Pre-Run` exits with a non-zero status.
  - **`Bundle-Post-Run` filter execution helper & fail-closed safety (`src/runner.py` / `src/bundle.py`)**:
    - Run the `Bundle-Post-Run` command via `[shell_bin, "-c", post_run_cmd]` with `cwd=work_dir`, `stdin` fed with the UTF-8 text to filter, merged `stdout` captured, `stderr` captured for diagnostics, and environment scrubbed via `scrub_child_env()`.
    - **Fail-closed behavior**: if the `Bundle-Post-Run` command exits with a non-zero status or raises an `OSError`, never write or expose the unfiltered text; replace the filtered payload with a diagnostic error notice (`[<label>] POST-RUN ERROR (exit <rc>): output suppressed by Bundle-Post-Run (<stderr_summary>)`) so secrets cannot leak when a filter fails.
  - **Start bundle (`<session>/0`) post-run filtering (`src/bundle.py`)**:
    - In `format_start_bundle()`, when `Bundle-Post-Run` is present in `stdin_headers`, pass `clean_body` (and fragment payload lines before `reconcile_bundle_plan()` / token counting) through the `Bundle-Post-Run` hook before assembling `full_text` (`<session>/0`), computing `total_lines` / `total_chars` / `total_tokens`, scanning for warnings, or copying/sending `<session>/0` to the model.
  - **Step output (`<session>/<step>/out` & `<step>/out.ansi`) post-run filtering (`src/runner.py`)**:
    - In `_StepExecution.finish()`, when `get_session_post_run(self.sdir)` is configured, pass the captured child output through the `Bundle-Post-Run` hook before wrapping with `[<session>/<step>] START` / `END`, writing `<step>/out` and `<step>/out.ansi`, and constructing the clipboard / API `tool_result` payload.
- Add unit tests in `tests/test_bundle.py` and `tests/test_runner.py` verifying `Bundle-Pre-Run` environment/function persistence and non-zero fail-fast behavior, `Bundle-Post-Run` secret redaction/line removal in `<session>/0` and `<step>/out`, `<step>/out.ansi` consistency, `meta.json` persistence across steps, and fail-closed suppression on non-zero filter exit codes.

# 🎯 [NEXT] B25: Normalize macOS /private/var symlink in Top Bar home-shortening test

- Bump: `PATCH`
- Normalize resolved symlink paths in `_shorten_home_path()` (`src/ui.py`) and `test_borderless_info_home_shortened_title_prompt_and_tab_cursor` (`tests/test_ui.py`) so macOS `/var/folders/...` -> `/private/var/folders/...` symlink resolution in `format_start_bundle()` (`Workdir: {work_dir.resolve()}`) matches `Path.home()` and shortens `Workdir` to `~`:
  - In `_shorten_home_path()` (`src/ui.py`), fall back to comparing resolved paths (`Path(home).resolve()` / `Path(s).resolve()`) when the raw string prefix does not match `home` directly.
  - In `tests/test_ui.py`, add a unit test verifying `_shorten_home_path()` when `Path.home()` is a symlinked path (such as `/var/...` vs resolved `/private/var/...`) and ensure `test_borderless_info_home_shortened_title_prompt_and_tab_cursor` passes on macOS.
- Acceptance criteria:
  - `_shorten_home_path()` shortens paths under `Path.home()` to `~` even when either the input path or `Path.home()` traverses a symlink (such as macOS `/var` -> `/private/var`).
  - `test_borderless_info_home_shortened_title_prompt_and_tab_cursor` in `tests/test_ui.py` keeps `[edited]` visible in the 100-column Top Bar on both Linux and macOS.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass cleanly.

# 🎯 [NEXT] B24: Detect Python 3.9 EOL syntax errors in --fix hint helper

- Bump: `PATCH`
- Update `_fix_syntax_context()` in `src/fix.py` to recognize Python 3.9's `"EOL while scanning string literal"` (`"EOL"`) alongside `"unterminated"`, `"continuation"`, `"unicode"`, `"unexpected character"`, and `"EOF"` in `SyntaxError.msg`, so the `RUN_FIX` heredoc escaping hint is emitted consistently across Python 3.9 and 3.10+.
- Acceptance criteria:
  - `_fix_syntax_context()` emits the `Hint: the RUN_FIX heredoc passes text literally...` line when `SyntaxError.msg` contains `"EOL"` (Python 3.9) as well as `"unterminated"` (Python 3.10+).
  - Add an explicit unit test assertion in `tests/test_fix.py` (`test_fix_payload_shell_script_and_syntax_context`) verifying `_fix_syntax_context()` hint detection across both Python 3.9 and 3.10+ syntax error messages.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass cleanly.

# 🎯 [NEXT] B26: Clarify in agents/run.md and run-api.md that terminal blocks stay active after DONE

- Bump: `PATCH`
- Update the `Session completion ([<session>] DONE)` section in both `agents/run.md` and `agents/run-api.md` (injected into `./run` via `build.py`) so models do not treat `[<session>] DONE` as disabling terminal access for subsequent user turns in the same conversation:
  - Clarify that `[<session>] DONE` only concludes the current autonomous chain of steps (omitting a `{{cmd:run}}` block/tool call in that final reply).
  - Explicitly state that the `{{cmd:run}}` block/tool protocol remains active across all follow-up user messages in the chat: if a later user message requires shell/file actions and does not include a fresh `Next-Block:` header, continue sequential step numbering from `<session>/<last_step + 1>` (leaving `fix_target` unset for normal sequential steps in API mode).
- Acceptance criteria:
  - `agents/run.md` and `agents/run-api.md` stay aligned (`<= 80` columns) and clearly distinguish ending the current step chain via `[<session>] DONE` from persistent terminal block availability across follow-up turns.
  - Update contract tests in `tests/test_bundle.py` and `tests/test_agent.py` to verify the follow-up terminal availability rule after `[<session>] DONE` while preserving the ``- Session completion (`[<session>] DONE`):`` prefix.
  - `python3 build.py && python3 build.py --check` and `python3 -m unittest discover -s tests` pass cleanly.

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
