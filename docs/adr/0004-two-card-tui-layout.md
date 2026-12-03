# ADR 0004: Two-Card Fullscreen Layout with Top Bar and Fixed Sections

- **Status:** Accepted
- **Date:** 2026-12-03
- **Task:** F125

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
   `Prompt`, `Actions`). Cards stack below 80 columns. `START SESSION` uses
   one full-width `To Model · Initial Bundle` card. `Headers` opens only
   fullscreen (`h`).
2. Fixed geometry: `allocate_section_rows()` gives fixed sections their rows
   and the logs the rest; positions never depend on content, and each section
   scrolls internally with its `a-b/N` position on the divider.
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

## Rejected Alternatives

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
