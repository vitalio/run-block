# ADR 0002: Built-in Inline Editor and External Editor Handoff

- **Status:** Superseded in part by `docs/adr/0004-two-card-tui-layout.md`
  (decision 5): the built-in editor, `E`, and `Ctrl-E` are removed; every
  artifact opens in the external editor through `_ExternalEditorScreen`.
- **Date:** 2026-12-02
- **Task:** F117

## Context

The fullscreen `i(nfo)` inspector edited every artifact (`block.sh`, `out`,
`prompt.md`, `<session>/0.raw`, `meta.json`) by leaving the alternate screen
and running `VISUAL` / `EDITOR`. Small fixes paid a full editor round trip, the
screen flashed between the main and alternate buffers, and users with
`EDITOR=vim` asked whether vim itself could be embedded in the TUI.

## Decision

1. Built-in minimal editor (`src/ui_editor.py`): `EditorBuffer` (pure text
   buffer), `InlineEditor` (save, cancel, disk-change detection, handoff), and a
   stdlib raw-TTY key reader. `e` opens it only for `Prompt`
   (`prompt.md`). `e` and `E` on `Script`, `Output` / `Log`, the
   `START SESSION` bundle `0` (staged through `0.raw` with boundary markers),
   and `meta.json` go straight to the external editor, where scripts and logs
   get full editing features.
2. Seamless external handoff: `E` in pager views and `Ctrl-E` inside the
   built-in editor (plain `E` must stay typeable). Pending edits are flushed,
   `+<line>` is passed to `vi`, `vim`, `nvim`, `view`, `nano`, and `emacs`, and
   `_ExternalEditorScreen` keeps the session on the alternate screen: it clears
   and shows the cursor before the child starts, then re-enters `?1049h`,
   clears, and hides the cursor afterwards (full-screen editors leave the
   alternate buffer on exit). The file is reloaded into the buffer.
3. Concurrent change detection: the baseline is `(mtime_ns, size, sha256)`.
   Every key and a 1-second idle tick compare `stat()`, hashing only when it
   differs. A clean buffer reloads automatically; a dirty buffer prompts
   `o(verwrite)` / `r(eload)` / `Esc`, and `Esc` acknowledges that disk version
   until it changes again.
4. Backups: built-in writes use the same `*.orig` selection as the external
   path (`_artifact_backup_path()`), created before the first write and removed
   when the artifact ends unchanged.
5. Native mouse: fullscreen views request no mouse tracking, so terminal text
   selection keeps working, and enable Alternate Scroll Mode (`?1007h`) so the
   wheel arrives as `Up` / `Down`; `_ExternalEditorScreen` disables it around
   the child editor and re-enables it afterwards.

## Rejected Alternatives

- Embedding vim in a pane through a PTY: requires a stdlib VT100/xterm
  emulator (CSI/OSC, SGR colors, scroll regions, wide characters, nested
  alternate screens), well over a thousand lines and fragile with user
  configurations and plugins.
- `nvim --embed`: the msgpack-RPC UI protocol needs a stdlib msgpack codec and
  a grid renderer, adds a hard neovim dependency, and plain vim has no external
  UI protocol.
- SGR mouse tracking (`?1000h` / `?1002h` / `?1006h`) with click-to-open and
  drag resizing: it captured the mouse and broke native text selection;
  keyboard resizing (`+` / `-`, `<` / `>`) covers the same need.
- Vi-style modal keys in the built-in editor: a partial vi subset sets wrong
  expectations; heavier editing goes to the real editor via `Ctrl-E`.

## Consequences

- Quick edits stay inside the TUI; the real editor opens at the cursor line.
- Terminal-mode switches around child editors live in one place, so later
  modes (such as Alternate Scroll Mode) are toggled consistently.
- The built-in editor is deliberately minimal: no undo, search, or syntax
  highlighting.
- Without a raw TTY (pipes, tests) `e` falls back to the external editor path.
