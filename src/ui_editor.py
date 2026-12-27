# Explicit 1;1H keeps the bare ESC[H frame-start marker unique to pager and editor frames.
_EDITOR_HANDOFF_ENTER = _ALT_SCROLL_OFF + _ANSI_RESET + "\033[2J\033[1;1H\033[?25h"
_EDITOR_HANDOFF_EXIT = "\033[?1049h" + _ANSI_RESET + "\033[2J\033[?25l" + _ALT_SCROLL_ON
_LINE_ARG_EDITORS = frozenset({"vi", "vim", "nvim", "view", "nano", "emacs"})
_EDITOR_TAB_STOP = 8
_EDITOR_TICK_S = 1.0
_EDITOR_MOVE_KEYS = frozenset({"up", "down", "left", "right", "home", "end", "pgup", "pgdn"})
_EDITOR_CTRL_KEYS = {
    b"\x13": "save",
    b"\x05": "external",
    b"\x0b": "kill",
    b"\x01": "home",
    b"\x03": "esc",
    b"\r": "enter",
    b"\n": "enter",
    b"\x7f": "backspace",
    b"\x08": "backspace",
    b"\t": "\t",
}
_EDITOR_ESC_KEYS = {
    b"[A": "up", b"OA": "up", b"[B": "down", b"OB": "down",
    b"[C": "right", b"OC": "right", b"[D": "left", b"OD": "left",
    b"[H": "home", b"OH": "home", b"[1~": "home", b"[7~": "home",
    b"[F": "end", b"OF": "end", b"[4~": "end", b"[8~": "end",
    b"[3~": "delete", b"[5~": "pgup", b"[6~": "pgdn",
}


class _ExternalEditorScreen:
    """Hand the alternate screen to an external editor and reclaim it afterwards."""

    __slots__ = ("_tty_w",)

    def __init__(self, tty_w) -> None:
        self._tty_w = tty_w

    def __enter__(self) -> None:
        self._tty_w.write(_EDITOR_HANDOFF_ENTER)
        self._tty_w.flush()

    def __exit__(self, *exc_info) -> None:
        self._tty_w.write(_EDITOR_HANDOFF_EXIT)
        self._tty_w.flush()


def _editor_command_with_line(cmd: list[str], line: int | None) -> list[str]:
    if line and cmd and Path(cmd[0]).name in _LINE_ARG_EDITORS:
        return [*cmd, f"+{line}"]
    return list(cmd)


def _file_fingerprint(path: Path) -> tuple[int, int, str] | None:
    try:
        st = path.stat()
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None
    return st.st_mtime_ns, st.st_size, digest


def _disk_change(path: Path, baseline: tuple[int, int, str] | None) -> tuple[bool, tuple[int, int, str] | None]:
    try:
        st = path.stat()
    except OSError:
        return baseline is not None, None
    if baseline is not None and (st.st_mtime_ns, st.st_size) == baseline[:2]:
        return False, baseline
    fp = _file_fingerprint(path)
    if fp is None:
        return baseline is not None, None
    return baseline is None or fp[2] != baseline[2], fp


def _read_editor_text(path: Path) -> str:
    try:
        return path.read_bytes().decode("utf-8", errors="surrogateescape")
    except OSError:
        return ""


class EditorBuffer:
    """In-memory multiline text buffer with a character-indexed cursor."""

    __slots__ = ("lines", "row", "col", "dirty", "trailing_newline")

    def __init__(self, text: str) -> None:
        self.lines = [""]
        self.row = 0
        self.col = 0
        self.dirty = False
        self.trailing_newline = False
        self.load(text)

    def load(self, text: str, *, keep_cursor: bool = False) -> None:
        self.trailing_newline = text.endswith("\n") or text == ""
        self.lines = (text[:-1] if text.endswith("\n") else text).split("\n")
        if keep_cursor:
            self.row = min(self.row, len(self.lines) - 1)
            self.col = min(self.col, len(self.lines[self.row]))
        else:
            self.row = self.col = 0
        self.dirty = False

    def text(self) -> str:
        body = "\n".join(self.lines)
        return body + "\n" if self.trailing_newline and body else body

    def insert(self, text: str) -> None:
        for idx, part in enumerate(text.split("\n")):
            if idx:
                line = self.lines[self.row]
                self.lines[self.row] = line[: self.col]
                self.lines.insert(self.row + 1, line[self.col :])
                self.row += 1
                self.col = 0
            line = self.lines[self.row]
            self.lines[self.row] = line[: self.col] + part + line[self.col :]
            self.col += len(part)
        self.dirty = True

    def backspace(self) -> None:
        if self.col > 0:
            line = self.lines[self.row]
            self.lines[self.row] = line[: self.col - 1] + line[self.col :]
            self.col -= 1
        elif self.row > 0:
            prev = self.lines[self.row - 1]
            self.lines[self.row - 1] = prev + self.lines.pop(self.row)
            self.row -= 1
            self.col = len(prev)
        else:
            return
        self.dirty = True

    def delete(self) -> None:
        line = self.lines[self.row]
        if self.col < len(line):
            self.lines[self.row] = line[: self.col] + line[self.col + 1 :]
        elif self.row + 1 < len(self.lines):
            self.lines[self.row] = line + self.lines.pop(self.row + 1)
        else:
            return
        self.dirty = True

    def kill(self) -> None:
        line = self.lines[self.row]
        if self.col < len(line):
            self.lines[self.row] = line[: self.col]
            self.dirty = True
        else:
            self.delete()

    def move(self, key: str, page: int = 10) -> None:
        line_len = len(self.lines[self.row])
        if key == "left":
            if self.col > 0:
                self.col -= 1
            elif self.row > 0:
                self.row -= 1
                self.col = len(self.lines[self.row])
        elif key == "right":
            if self.col < line_len:
                self.col += 1
            elif self.row + 1 < len(self.lines):
                self.row += 1
                self.col = 0
        elif key in ("up", "down", "pgup", "pgdn"):
            delta = {"up": -1, "down": 1, "pgup": -max(1, page), "pgdn": max(1, page)}[key]
            self.row = max(0, min(len(self.lines) - 1, self.row + delta))
            self.col = min(self.col, len(self.lines[self.row]))
        elif key == "home":
            self.col = 0
        elif key == "end":
            self.col = line_len


def _editor_cells(line: str) -> list[tuple[str, int]]:
    cells: list[tuple[str, int]] = []
    x = 0
    for ch in line:
        if ch == "\t":
            width = _EDITOR_TAB_STOP - x % _EDITOR_TAB_STOP
            glyph = " " * width
        elif "\udc80" <= ch <= "\udcff":
            glyph, width = "?", 1
        elif ord(ch) < 0x20 or ch == "\x7f":
            glyph, width = "^" + chr((ord(ch) + 64) % 128), 2
        else:
            glyph, width = ch, char_width(ch)
        cells.append((glyph, width))
        x += width
    return cells


def _editor_slice(cells: list[tuple[str, int]], left: int, width: int) -> str:
    out: list[str] = []
    x = 0
    right = left + width
    for glyph, w in cells:
        if w == 0:
            if left <= x < right:
                out.append(glyph)
        elif x >= left and x + w <= right:
            out.append(glyph)
        elif x < left < x + w:
            out.append(" " * min(x + w - left, width))
        x += w
        if x >= right:
            break
    return "".join(out)


class InlineEditor:
    """Built-in editor session: buffer edits, saves, disk-change detection, and external-editor handoff."""

    __slots__ = (
        "path", "title", "buf", "baseline", "acked", "status", "prompt",
        "top", "left", "page_rows", "before_write", "backed_up", "saved",
    )

    def __init__(self, path: Path, title: str, before_write=None) -> None:
        self.path = path
        self.title = title
        self.buf = EditorBuffer(_read_editor_text(path))
        self.baseline = _file_fingerprint(path)
        self.acked = None
        self.status = ""
        self.prompt = None
        self.top = 0
        self.left = 0
        self.page_rows = 10
        self.before_write = before_write
        self.backed_up = False
        self.saved = False

    def _ensure_backup(self) -> None:
        if callable(self.before_write) and not self.backed_up:
            self.before_write()
            self.backed_up = True

    def _write(self) -> None:
        self._ensure_backup()
        self.path.write_bytes(self.buf.text().encode("utf-8", errors="surrogateescape"))
        self.baseline = _file_fingerprint(self.path)
        self.acked = None
        self.buf.dirty = False
        self.saved = True

    def _reload(self) -> None:
        self.buf.load(_read_editor_text(self.path), keep_cursor=True)
        self.baseline = _file_fingerprint(self.path)
        self.acked = None

    def _check_disk(self) -> bool:
        changed, fp = _disk_change(self.path, self.baseline)
        if not changed:
            if fp is not None:
                self.baseline = fp
            return False
        if self.acked == (fp,):
            return False
        if not self.buf.dirty:
            self._reload()
            self.status = "Reloaded: file changed on disk"
            return False
        self.prompt = "conflict"
        return True

    def _resolve_conflict(self, key: str) -> None:
        if key in ("o", "O"):
            self.prompt = None
            self._write()
            self.status = "Overwrote external changes"
        elif key in ("r", "R"):
            self.prompt = None
            self._reload()
            self.status = "Reloaded from disk"
        elif key == "esc":
            self.prompt = None
            self.acked = (_file_fingerprint(self.path),)
            self.status = "Kept buffer; Ctrl-S overwrites the file on disk"

    def handle(self, key: str, handoff=None) -> bool:
        if key == "eof":
            return True
        if self.prompt == "discard":
            if key in ("y", "Y"):
                self.prompt = None
                return True
            if key in ("n", "N", "esc"):
                self.prompt = None
            return False
        if self.prompt == "conflict":
            self._resolve_conflict(key)
            return False
        self.status = ""
        if self._check_disk():
            return False
        buf = self.buf
        if key == "esc":
            if not buf.dirty:
                return True
            self.prompt = "discard"
        elif key == "save":
            if buf.dirty:
                self._write()
                self.status = "Saved"
            else:
                self.status = "No changes"
        elif key == "external":
            if handoff is not None:
                if buf.dirty:
                    self._write()
                else:
                    self._ensure_backup()
                handoff(self.path, buf.row + 1)
                self._reload()
                self.status = "Reloaded after external editor"
        elif key in _EDITOR_MOVE_KEYS:
            buf.move(key, self.page_rows)
        elif key == "enter":
            buf.insert("\n")
        elif key == "backspace":
            buf.backspace()
        elif key == "delete":
            buf.delete()
        elif key == "kill":
            buf.kill()
        elif len(key) == 1 and (key.isprintable() or key == "\t"):
            buf.insert(key)
        return False


def _editor_footer(ed: InlineEditor) -> str:
    if ed.prompt == "conflict":
        return " File changed on disk: o(verwrite) · r(eload) · Esc: keep editing"
    if ed.prompt == "discard":
        return " Discard unsaved changes? [y/n]"
    parts = [f"Ln {ed.buf.row + 1}/{len(ed.buf.lines)} Col {ed.buf.col + 1}"]
    if ed.status:
        parts.append(ed.status)
    parts.extend(["Ctrl-S: save", "Esc: close", "Ctrl-E: external editor"])
    return " " + " · ".join(parts)


def _render_editor_frame(ed: InlineEditor, cols: int, rows: int) -> str:
    buf = ed.buf
    body_rows = max(1, rows - 2)
    ed.page_rows = body_rows
    if buf.row < ed.top:
        ed.top = buf.row
    elif buf.row >= ed.top + body_rows:
        ed.top = buf.row - body_rows + 1
    cur_x = sum(w for _, w in _editor_cells(buf.lines[buf.row])[: buf.col])
    if cur_x < ed.left:
        ed.left = cur_x
    elif cur_x >= ed.left + cols:
        ed.left = cur_x - cols + 1
    title = ed.title + (" [+]" if buf.dirty else "")
    title = _truncate_display_width(title, cols) if display_width(title) > cols else title
    color = _use_color()
    body = [_editor_slice(_editor_cells(ln), ed.left, cols) for ln in buf.lines[ed.top : ed.top + body_rows]]
    body.extend([""] * (body_rows - len(body)))
    foot = _editor_footer(ed)
    foot = _truncate_display_width(foot, cols) if display_width(foot) > cols else foot
    frame_lines = [
        f"{_HIGHLIGHT_COLOR}{title}{_ANSI_RESET}" if color else title,
        *body,
        f"\x1b[7m{foot.ljust(cols)}\x1b[0m" if color else foot,
    ]
    cursor = f"\033[{buf.row - ed.top + 2};{cur_x - ed.left + 1}H\033[?25h"
    return "\033[H" + "\r\n".join(f"{ln}\033[K" for ln in frame_lines) + cursor


def _read_editor_key(fd: int, win_fd: int | None = None, timeout: float = _EDITOR_TICK_S) -> str:
    watch = [fd] if win_fd is None else [fd, win_fd]
    try:
        rlist, _, _ = select.select(watch, [], [], timeout)
    except (InterruptedError, OSError):
        return "tick"
    if not rlist:
        return "tick"
    if win_fd is not None and win_fd in rlist:
        _drain_and_debounce_sigwinch(win_fd)
        return "resize"
    ch = os.read(fd, 1)
    if not ch:
        return "eof"
    if ch in _EDITOR_CTRL_KEYS:
        return _EDITOR_CTRL_KEYS[ch]
    if ch == b"\x1b":
        rlist, _, _ = select.select([fd], [], [], 0.05)
        if not rlist:
            return "esc"
        return _EDITOR_ESC_KEYS.get(_read_escape_seq(fd), "")
    if ch[0] < 0x20:
        return ""
    return _read_utf8_char(fd, ch)


def run_inline_editor(path: Path, tty_r, tty_w, *, title: str, before_write=None) -> bool | None:
    """Edit path in place on the alternate screen; returns None when no raw TTY is available."""
    raw = _RawTty(tty_r)
    with raw as fd:
        if fd is None:
            return None
        ed = InlineEditor(path, title, before_write)

        def handoff(target: Path, line: int) -> None:
            raw.suspend()
            try:
                with _ExternalEditorScreen(tty_w):
                    open_script_in_editor(target, tty_r, tty_w, line=line)
            finally:
                raw.resume()

        try:
            with _SigwinchWatcher() as win_fd:
                while True:
                    cols, rows = _term_size()
                    tty_w.write(_render_editor_frame(ed, cols, rows))
                    tty_w.flush()
                    if ed.handle(_read_editor_key(fd, win_fd), handoff):
                        return ed.saved
        finally:
            tty_w.write("\033[?25l")
            tty_w.flush()
