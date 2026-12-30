# ADR 0004: Single-Card Inspector Laboratory with Held-Free Alternate Screen

- **Status:** Accepted (revised 2026-12-24 by D13; supersedes the multi-card ribbon, `Actions` dialogue, and held alternate screen of F125/F128/F126/F140; inline card frame revised 2026-12-28 by D15; `Esc` leave confirmation revised 2026-12-30 by F198)
- **Date:** 2026-12-03 (revised 2026-12-24)
- **Task:** D13

## Context

The fullscreen view grew into an agent TUI: a ribbon of several cards, an `Actions` dialogue (`Execute script`, `Copy`, `Paste from clipboard`, conflict `Append` / `Overwrite`), in-place execution, a held alternate screen, and queued pasted replies. After the `--json` extraction (`docs/adr/0005-json-runner-contract-and-api-client-extraction.md`) deciding and running belongs to the inline `START STEP` / `END STEP` cards and external frontends. The fullscreen view is needed for something else: studying what a bundle and a script are made of. It also felt angular: many concepts (slots, windows, two zoom levels, dialogue states) and a mouse mode that only turned wheel turns into arrow-key bursts.

## Decision

The inline card is the short overview; the fullscreen view is the **laboratory**: a microscope over the bundle, the script, and the output. It never executes, pastes, or resolves conflicts, but it can open any artifact in an external editor.

1. One card at a time. The session stays an ordered chain of cards (`Step 0`, then `Step #: Input` and `Step #: Output` per step), but exactly one is on screen. A **tab strip** in the top row shows the whole chain like a window list (`0:bundle | 1:in 1:out | 2:in 2:out | 2_1:in ...`), highlights the active card, dims the rest, and collapses to a window around the active card with `<` `>` markers on narrow terminals. `[` / `]` move to the neighbor, `{` / `}` and `Home` / `End` jump to the first and last card, and `g` opens a footer prompt `Go to:` accepting `0`, `3` (Input of step 3), `3o` (Output), and `2_1` (fix step); `Enter` jumps, `Esc` cancels. Digits no longer select slots. `card_min_cols` / `RUN_BLOCK_CARD_MIN_COLS`, the window and slot state, multi-card widths, and card-level zoom are removed; a stale `card_min_cols` key in `config.json` is ignored.
2. Panels and focus. A card keeps its panels: `Step 0` (`b(undle)`, `l(og)` `Bundle` / `Part`, `p(rompt)`), Input (`r(easoning)`, `s(cript)`, `l(og)` `Script` / `Part` / `Raw`), and Output (`r(esult)`, `l(og)` `Term` / `Part` / `Raw`, `p(rompt)`). `Tab` / `Shift+Tab` cycle panels, letters jump to a panel, `f` / `Enter` expand the focused panel to the whole screen, and `Esc` closes the expansion, search, or `g` prompt one layer at a time; at the top level it asks the leave confirmation of item 6 (revised by F198: `Esc` no longer stays silent there). Entering with `i` focuses the most informative panel: `b(undle)` on `Step 0`, `s(cript)` on Input, `r(esult)` on Output. There is no `Actions` panel.
3. Bundle under the microscope. Two orthogonal views toggled by `o`: **Tree** (by bundle `chain`, as before) and **Order** (by delivery: `[system]` -> Session -> `[user]`). `scope` is a per-part property independent of `chain`, so one tree node may hold both scopes; Tree therefore marks every part row with a `sys` / `usr` badge and every node with a `<n> sys / <n> usr` summary, while Order shows group headers with count and size (`system | 4 parts | 12K`). The Part log of a selected part shows scope, `chain`, and `line_start`..`line_end`. No new data model: the values come from `bundle_plan` and `classify_bundle_parts_for_api()`.
4. Script under the microscope. Script parts carry the `src/safety.py` findings in the margin, and the Part log shows the exact part text, its operations, and its risk.
5. Editing. Every editable artifact (a bundle part, the script, `Prompt`, `Reasoning`, the result) opens in the external `$EDITOR` through `_ExternalEditorScreen` (`e`; `m` opens `meta`); the built-in editor and `E` are removed. `*.orig` backups, re-validation (`bash -n`, findings), and the `edited` mark stay. There is no editing inside panels.
6. Alternate screen. `i` enters the alternate screen and leaving restores the main buffer; nothing is held across turns and inline card text is never swallowed. `alt_screen_enter()` / `alt_screen_release()` remain the only `?1049` switches. `q` / `Ctrl+C` and a top-level `Esc` share the `Leave fullscreen view?` confirmation (an accidental exit is worse than one keystroke): `y` / `Enter` leave and `Esc` or any other key stays, so a double `Esc` never exits (revised by F198); the large-copy confirmation stays; other modal prompts are removed with the dialogue.
7. Status. The workflow phase pill is removed. The card header shows `[<slot>] Step <n>[: <role>] [LATEST|DONE] · <status> · <size>`; the Session Panel keeps `edited`, `sandbox:<mode>`, and `context:` pills. `c` still copies the current file (`0` or the step result) to the clipboard and `Raw` shows the exact bytes.
8. Mouse (tmux-style). With `mouse` (`RUN_BLOCK_MOUSE`, default `on`) the view enables SGR tracking (`?1000h` + `?1006h`, no drag mode): the wheel scrolls the panel under the pointer, a click focuses a panel or selects a row, a double click expands a part, and a click on the tab strip jumps to the card. Text selection works with `Shift`+drag. Every frame records a hit map (rectangle -> target) used to resolve clicks. `off` restores Alternate Scroll (`?1007h`). Queued input (wheel bursts, key repeats) is coalesced into one redraw per frame.
9. Theme. A cool Nord-style palette on the terminal background (no screen-wide background paint): `text #d8dee9`, `muted #8c97ad`, `accent #88c0d0` (focus, headers), `ok #a3be8c`, `warn #ebcb8b`, `err #bf616a`, `sys #81a1c1`, `usr #a3be8c`, surfaces `pill #3b4252`, `row #353c4a`, `footer #2e3440`, `border #4c566a`, `dark #2e3440`; 256-color and 16-color fallbacks keep the existing `THEME_PALETTE` mapping, 16-color selection stays inverse video, and `NO_COLOR` stays plain.
10. Separation and caching are unchanged in spirit: `src/ui_layout.py` renders (including the tab strip and the hit map), `src/ui_ribbon.py` models the card chain and runs the loop, `src/ui_sections.py` builds sections, `_sections_key()` guards head sections, and per-label caches key on the files they read. `src/ui_dialogue.py` is deleted.

## Rejected Alternatives

- Keeping the multi-card ribbon: it needed slots, windows, and two zoom levels, and the "tape" was not visible; a tab strip shows the chain explicitly while one card gets the whole screen.
- A read-only view: the owner wants to study and correct parts of a bundle and a script; the view stays a lab with external-editor handoff.
- Keeping the built-in editor: two editing paths, extra code (`src/ui_editor.py`), and a worse editor than `$EDITOR`.
- Editing inside panels: a text widget the standard-library-only rule does not justify.
- A single flat bundle list: loses the `chain` structure; a scope-grouped tree is impossible because scope and chain are independent, hence two views.
- Leaving the alternate screen on every turn, queueing inline cards while the screen is held, and a third-party TUI toolkit (flicker, stale boxes, standard-library-only rule); with the dialogue gone the hold is not needed at all.
- Painting the whole screen background: terminal themes and transparency stay in control.
- Mouse tracking was rejected in the previous revision because of text selection and clipboard payloads; it is accepted now because `Shift`+drag selects, copies come from `c` / `Raw`, wheel bursts under `?1007h` caused a redraw per synthetic arrow key, and `RUN_BLOCK_MOUSE=off` keeps the old mode.

## Consequences

- `docs/adr/0003-in-place-fullscreen-execution.md` and the dialogue parts of earlier revisions no longer apply; the clipboard `Paste from clipboard` choice and its `handoff=tool` probe disappear with them.
- Any new per-frame input of `build_step_sections()` must join `_sections_key()`, and card caches must key on the files they read.
- Raw `i` returns `info` from `_read_pager_key()`; line-mode input keeps its fallbacks.
- Mouse sequences must be parsed without consuming partial escape sequences, and tests need a fake pointer stream.

## Inline cards

Inline cards (`START SESSION`, `START STEP`, `END STEP`, `END SESSION`,
`STEP ALREADY EXISTS`, `SESSION COMPLETED`, `CLEAN SESSIONS`, `NOT RUN`,
`SYNTAX ERROR`) use a simplified layout, separate from the fullscreen
two-card view. The default is the open-right layout; an opt-in full-frame
mode encloses the card on all four sides:

- Body, prompt, and status rows wrap to `term_cols - 2` content columns by
  default (`MAX_CARD_COLS: int | None = None`). Setting `MAX_CARD_COLS` to a
  positive integer `N` restores a `min(term_cols, N) - 2` column cap.
- Default (open) mode: only the top and bottom rules and the left bar are
  drawn, with no right border, right corner, or right padding. Top and bottom
  rules are `min(term_cols, RULE_COLS)` columns wide (`RULE_COLS = 48`),
  independent of how wide the terminal is.
- Full-frame mode (opt-in): the card also gets a right border and right
  corners, and the top and bottom rules span the frame. The frame width is
  computed once from the terminal width at render time (capped by
  `MAX_CARD_COLS` when set); every row is padded to that display width, so
  wide characters, colored rows, clamped bodies, and prompt rows end at the
  same column. The mode affects only the terminal rendering: `<step>/out`,
  clipboard copies, and `tool_result` payloads are unchanged.
- In both modes inline prompts do not watch `SIGWINCH` and do not redraw on
  resize; an already printed full-frame card keeps the width it was rendered
  with, even if a later resize makes its right border wrap or float. A card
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
cursor math over wrapped rows and a `SIGWINCH` watcher in every prompt; the
default open-right card with fixed `RULE_COLS = 48` rules and optional
`MAX_CARD_COLS` cap avoids both, and the full-frame mode avoids them by
measuring the terminal once per render and accepting a stale right border
after a resize.

Rejected: making full frame the default. The open-right card has no right
edge to break on resize or on width miscounts of wide characters, and the
default output stays byte-identical for existing users.
