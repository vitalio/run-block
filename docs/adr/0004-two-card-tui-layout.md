# ADR 0004: Two-Card Fullscreen Layout with Top Bar and Content-Aware Sections

- **Status:** Accepted
- **Date:** 2026-12-03
- **Task:** F125 (revised by F128, 2026-12-05)

## Context

The step view stacked six full-width panels under a one-line artifact-path
title. Panels grew and shrank as `Log` or `Prompt` content appeared, so the
whole page scrolled (`ov_scroll`) and the dialogue moved on screen. The bulky
`Headers` table used the top third of the terminal, `Esc` and `q` left the TUI
without warning, and every keypress rebuilt and formatted all sections, which
stalled on multi-MB outputs. Terminal colors from the child were stripped
before the TUI could show them.

## Decision

1. Layout: a 2-line Top Bar (session pills, phase badge, context/token meter)
   above two rounded cards: `From Model · Input` (`Reasoning`, `Input` table,
   `Input Log`) and `To Model · Output` (`Output` table, `Output Log`,
   `Prompt`, `Actions`). Cards stack below 80 columns. Each card renders a
   header row above its box (`[<step>] <Card> · <size> · ~<tokens>`) and
   puts its first panel title into the top border, so there is no double top
   rule; only the focused panel title is accented, the border keeps the card
   color. `START SESSION` uses one full-width `To Model · Initial Bundle`
   card with real parts `#1..#N` (no `[total]` rows) above a `Bundle` /
   `Part` log. `Headers` opens only fullscreen (`h`).
2. Content-aware geometry: `allocate_section_rows()` fills each section up to
   its wrapped content, gives leftover rows to grow sections (logs,
   `Reasoning`, `Prompt`), and keeps `Actions` at exactly its button rows
   (shrunk last); each section scrolls internally with its `a-b/N` position
   on the divider.
3. Separation: `src/ui_layout.py` renders (theme, cards, pills, footer),
   `src/ui_sections.py` builds sections and runs the view loop, and
   `src/ui_dialogue.py` owns choices, confirmations, and phase transitions.
4. Actions: horizontal buttons move with `Left`/`Right`; `Up`/`Down` and the
   wheel (which arrives as arrow keys under `?1007h`) scroll the active log,
   because wheel and arrow input cannot be told apart.
5. Performance: sections are cached by `_sections_key()` (step file stats,
   live `revision`, log views, width); cards slice rows before formatting and
   fullscreen wrapping is cached per line list.
6. Colors: the runner keeps a line-aligned SGR-only `<step>/out.ansi` next to
   the clean `out`; the TUI shows it while it is not older than `out`.
7. Log tabs: `Input Log` `Script` / `Part` / `Raw` and `Output Log` `Term` /
   `Part` / `Raw`, kept per panel in `PanelState.log_view`. `Term` and `Part`
   share one `term_log_parts()` split of the full step log (operation headers,
   unindexed lines kept); `Raw` is the reply or the exact outbound payload.
   `L` cycles tabs, focusing the parts table selects `Part`, `Esc` restores.
8. Feedback channels: background progress lives in the Top Bar badge and the
   running card header; toasts sit on the Bottom Bar right and expire after
   `TOAST_TTL_S` by a monotonic deadline; modal confirmations take over the
   Bottom Bar with `Yes (y/Enter)` / `No (n/Esc)` buttons.

## Rejected Alternatives

- Fixed section heights (F125): short tables reserved blank rows while long
  `Reasoning` or `Prompt` text had to scroll.
- Keeping full-width stacked panels with a bigger cap: content still shifted
  the dialogue, and the scrolled page hid `Actions`.
- Mouse tracking to separate wheel from arrow keys: it breaks native text
  selection (see ADR 0002).
- Rendering ANSI directly from `out`: clipboard and `tool_result` payloads
  must stay clean, and a second source of truth would drift on edits.
- A third-party TUI toolkit: the project is standard-library only.

## Consequences

- Narrow terminals truncate section titles; positions stay visible on the
  divider and full text is one `Enter` (fullscreen) away.
- Any new per-frame input of `build_step_sections()` must join the cache key,
  or the view shows stale content.
- History tests read the phase badge and pills instead of the old title line.

## Inline cards

Inline cards (`START SESSION`, `START STEP`, `END STEP`, `END SESSION`,
`STEP ALREADY EXISTS`, `SESSION COMPLETED`, `CLEAN SESSIONS`, `NOT RUN`,
`SYNTAX ERROR`) use a simplified open-right layout, separate from the
fullscreen two-card view:

- Body, prompt, and status rows wrap to `min(term_cols, MAX_CARD_COLS) - 2`
  content columns (`MAX_CARD_COLS = 70`, so a row is at most 70 columns).
- Only the top and bottom rules and the left bar are drawn; there is never a
  right border, right corner, or right padding at any terminal width.
- Top and bottom rules are `min(term_cols, RULE_COLS)` columns wide
  (`RULE_COLS = 48`), independent of how wide the terminal is.
- Inline prompts do not watch `SIGWINCH` and do not redraw on resize. A card
  is redrawn only after an in-place artifact edit (`edited`). Fullscreen
  views (`src/ui_info.py`, `src/ui_pager.py`, `src/ui_sections.py`,
  `src/ui_editor.py`, `src/ui_viewers.py`) keep handling `"resize"`.

Rejected: redrawing the inline card in place on every resize. It needs
cursor math over wrapped rows and a `SIGWINCH` watcher in every prompt; a
capped, open-right card that does not depend on terminal width avoids both.
