# ADR 0004: Card Ribbon Fullscreen Layout with a Held Alternate Screen

- **Status:** Accepted
- **Date:** 2026-12-03 (revised 2026-12-23)
- **Task:** F125 (revised by F128, F126, and F140)

## Context

The step view first stacked six full-width panels, then (F125/F128) showed
two fixed cards for one step under a Top Bar. `START SESSION` used a separate
pager, history keys left and re-entered the view, and every `Copy`, `Paste`,
or `Execute` turn left the alternate screen: the terminal flickered and the
main buffer collected orphaned inline `START STEP` boxes.

## Decision

1. Card ribbon: the session is an ordered ribbon of full-height cards:
   `Step 0` (`b(undle)`, `l(og)` `Bundle` / `Part`, `p(rompt)`,
   `a(ctions)`), `Step #: Input` (`r(easoning)`, `s(cript)`, `l(og)`
   `Script` / `Part` / `Raw`, `a(ctions)`), and `Step #: Output`
   (`r(esult)`, `l(og)` `Term` / `Part` / `Raw`, `p(rompt)`, `a(ctions)`).
   Each card header (`[<slot>] Step <n>[: <role>] [LATEST|DONE] · <status>
   · <size>`) sits above its box, and the first panel title is in the top
   border. A 1-2 line Session Panel renders identity pills on the left and
   telemetry pills on the right (`edited`, `sandbox:<mode>`, numeric
   `context:` usage), while the workflow status badge sits on the right
   of the Bottom Bar.
2. Width and navigation: `K = max(1, (cols + 1) // (card_min_cols + 1))`
   cards share the width (`card_min_cols` / `RUN_BLOCK_CARD_MIN_COLS`,
   default 80). `1..K` / `Tab` pick a slot, `[` / `]` shift the window by one
   card keeping the slot, and `{` / `}` jump to an end; a resize keeps the
   active card visible. A pasted or executed step appends its card and
   focuses it.
3. Panels: single-letter hotkeys focus panels of the active card. `Esc`
   leaves the zoom, then returns a table focus (restoring its log's full tab)
   or any panel to `Actions`, then resets the selected button. `f` zooms a
   panel to the card and `F` to the whole screen; tables share the zoom
   50/50 with `l(og)`.
4. Content-aware geometry: `allocate_section_rows()` fills panels up to their
   wrapped content, gives spare rows to `Reasoning` / `Log` / `Prompt`, keeps
   `Actions` at its button rows at the bottom, and collapses empty panels to
   their divider (a prose-only Input card is all `Reasoning`; an Output card
   without results is all `Prompt`).
5. Actions: `Step 0` offers `Copy to clipboard` / `Paste from clipboard`;
   Input offers `Execute script` / `Copy prompt only`, or on conflicts
   `Copy existing` / `Append as <step>` / `Overwrite step` / `Cancel` next
   to the existing step's `Output` card; Output offers
   `Stop execution (SIGINT)` while running, then `Copy to clipboard` /
   `Copy prompt only` / `Paste from clipboard`. Copies happen in place.
   There is no `End session`: a pasted `[<session>] DONE` reply
   materializes and focuses a prose-only `DONE` completion card.
6. Held alternate screen: `alt_screen_enter()` / `alt_screen_release()` own
   `?1049h`. A `fullscreen_handoff()` result (a paste, a conflict `Append` /
   `Overwrite`) keeps it held while the next step is prepared; inline cards
   write through `main_screen_write()`, which keeps only the line closing the
   card under the TUI and makes the next card open the TUI directly (a
   conflict decided there reruns with `auto_start`). `i` never leaves the
   TUI; `q` / `Ctrl+C` ask `Leave fullscreen TUI?`, and leaving prints the
   kept line and redraws the head's live inline card (`START SESSION`,
   `START STEP`, or `END STEP`, also after `run -i`).
7. Separation and performance: `src/ui_layout.py` renders, `src/ui_ribbon.py`
   models cards and runs the loop, `src/ui_sections.py` builds sections, and
   `src/ui_dialogue.py` owns choices and transitions. Head sections are
   cached by `_sections_key()`, Step 0 and history cards per label in
   `RibbonState.cache`, and only visible rows are formatted.
8. Colors and logs (unchanged from F128): the runner keeps a line-aligned
   SGR-only `<step>/out.ansi`; `Term` and `Part` share one `term_log_parts()`
   split; each log keeps its tab in `PanelState.log_view`.
9. Feedback channels: the running card header and the Bottom Bar right
   status pill (`● RUNNING ...`, `● AWAITING EXECUTION`,
   `● AWAITING SEND TO MODEL`, `● AWAITING MODEL REPLY`, `✓ DONE`) show
   workflow phase, temporarily yielding to `TOAST_TTL_S` action toasts;
   modal confirmations take over the Bottom Bar with
   `Yes (y/Enter)` / `No (n/Esc)` buttons.

## Rejected Alternatives

- Two fixed cards per step (F125/F128): history needed separate views and the
  bundle a separate pager.
- Leaving the alternate screen on every turn: it flickers and leaves orphaned
  inline boxes in the main buffer.
- Queueing every inline card printed while the screen is held: on exit the
  main buffer would show a trail of stale boxes instead of the live head card.
- Fixed section heights, mouse tracking, rendering ANSI directly from `out`,
  and a third-party TUI toolkit (blank reserved rows, broken text selection,
  dirty clipboard payloads, and the standard-library-only rule).

## Consequences

- Inline card text written while the screen is held is dropped except for the
  closing line; the head card is redrawn on exit instead.
- Any new per-frame input of `build_step_sections()` must join
  `_sections_key()`, and the Step 0 / history caches must key on the files
  they read.
- Raw `i` returns `info` from `_read_pager_key()`; line-mode input keeps its
  fallbacks.

## Inline cards

Inline cards (`START SESSION`, `START STEP`, `END STEP`, `END SESSION`,
`STEP ALREADY EXISTS`, `SESSION COMPLETED`, `CLEAN SESSIONS`, `NOT RUN`,
`SYNTAX ERROR`) use a simplified open-right layout, separate from the
fullscreen two-card view:

- Body, prompt, and status rows wrap to `term_cols - 2` content columns by
  default (`MAX_CARD_COLS: int | None = None`). Setting `MAX_CARD_COLS` to a
  positive integer `N` restores a `min(term_cols, N) - 2` column cap.
- Only the top and bottom rules and the left bar are drawn; there is never a
  right border, right corner, or right padding at any terminal width.
- Top and bottom rules are `min(term_cols, RULE_COLS)` columns wide
  (`RULE_COLS = 48`), independent of how wide the terminal is.
- Inline prompts do not watch `SIGWINCH` and do not redraw on resize. A card
  is redrawn only after an in-place artifact edit (`edited`). Fullscreen
  views (`src/ui_info.py`, `src/ui_pager.py`, `src/ui_sections.py`,
  `src/ui_editor.py`, `src/ui_viewers.py`) keep handling `"resize"`.
- Inline `START STEP` and `START SESSION` cards offer `e(dit)`: the external
  editor runs on the main screen below the card (`_edit_inline()`, no alternate
  screen switch; `*.orig` backup kept), after which the card is redrawn like
  after an in-TUI edit. `START SESSION` edits `0.raw`; `prompt.md` stays
  reachable only through `p(rompt)`.
- `END STEP`, `NOT RUN`, and `SYNTAX ERROR` cards reuse the same
  `_edit_inline()` path on their backing artifact (`out`); `e(dit)` is
  offered only when that file exists, and the copy target is re-resolved
  after an edit.

Rejected: redrawing the inline card in place on every resize. It needs
cursor math over wrapped rows and a `SIGWINCH` watcher in every prompt; an
open-right card with fixed `RULE_COLS = 48` rules and optional
`MAX_CARD_COLS` cap avoids both.
