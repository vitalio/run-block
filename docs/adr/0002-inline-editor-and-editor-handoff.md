# ADR 0002: Built-in Inline Editor and External Editor Handoff

- **Status:** Accepted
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
   stdlib raw-TTY key reader. `e` opens it for `Script`, `Output`, `Log`, and
   `Prompt` artifacts. The `START SESSION` bundle `0` stays on the external
   editor because it is staged through `0.raw` with boundary markers.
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

## Rejected Alternatives

- Embedding vim in a pane through a PTY: requires a stdlib VT100/xterm
  emulator (CSI/OSC, SGR colors, scroll regions, wide characters, nested
  alternate screens), well over a thousand lines and fragile with user
  configurations and plugins.
- `nvim --embed`: the msgpack-RPC UI protocol needs a stdlib msgpack codec and
  a grid renderer, adds a hard neovim dependency, and plain vim has no external
  UI protocol.
- Vi-style modal keys in the built-in editor: a partial vi subset sets wrong
  expectations; heavier editing goes to the real editor via `Ctrl-E`.

## Consequences

- Quick edits stay inside the TUI; the real editor opens at the cursor line.
- Terminal-mode switches around child editors live in one place, so later
  modes (such as mouse tracking) are toggled consistently.
- The built-in editor is deliberately minimal: no undo, search, or syntax
  highlighting.
- Without a raw TTY (pipes, tests) `e` falls back to the external editor path.
