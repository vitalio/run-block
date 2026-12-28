def _parse_pager_line(line: str) -> str:
    if line == "":
        return "back"
    if line.startswith("\t"):
        return "tab"
    raw = line.strip()
    ans = raw.lower()
    if ans in ("tab", "parts"):
        return "tab"
    if ans in ("j", "down"):
        return "down"
    if ans in ("k", "up"):
        return "up"
    if ans in ("f", "expand"):
        return "expand"
    if ans in ("pgdn", "pagedown", "space"):
        return "pgdn"
    if ans in ("pgup", "pageup"):
        return "pgup"
    if ans in ("g", "goto"):
        return "goto"
    if ans in ("top", "bottom", "home", "end"):
        return ans
    if ans in HISTORY_KEYS:
        return HISTORY_KEYS[ans]
    if ans in ("left", "right"):
        return ans
    if raw == "\x1b[Z" or ans == "shift-tab":
        return "shift_tab"
    if ans in ("h", "headers"):
        return "headers"
    if ans in ("r", "reasoning"):
        return "reasoning"
    if ans in ("e", "edit"):
        return "edit"
    if ans in ("p", "prompt"):
        return "prompt"
    if ans in ("s", "script"):
        return "script"
    if ans == "order":
        return "order"
    if ans in ("o", "output"):
        return "output"
    if raw == "L":
        return "cycle_log"
    if ans in ("l", "log"):
        return "log"
    if ans in ("d", "delete"):
        return "delete"
    if ans in ("m", "meta"):
        return "meta"
    if raw == "N":
        return "prev_part"
    if ans == "n":
        return "next_part"
    if ans in ("/", "search"):
        return "search"
    if ans in ("", "enter"):
        return "enter"
    if ans in ("y", "yes", "c", "copy"):
        return "copy"
    if ans in ("esc", "\x1b"):
        return "esc"
    return "back"


_ALT_SCROLL_ON = "\033[?1007h"
_ALT_SCROLL_OFF = "\033[?1007l"
# SGR click and wheel tracking without drag reports, so Shift+drag keeps native text selection.
_MOUSE_ON = "\033[?1000h\033[?1006h"
_MOUSE_OFF = "\033[?1006l\033[?1000l"
_SCREEN_ENTER = "\033[?1049h\033[?25l"
_SCREEN_LEAVE = "\033[?25h\033[?1049l"
# Pointer mode chosen when the alternate screen was entered, the SIGTSTP handler the outermost enter
# replaced, and the alt_screen_enter nesting depth.
_SCREEN_STATE: dict[str, object] = {"mouse": False, "prev_tstp": None, "depth": 0}


def screen_input_on() -> str:
    """Pointer mode sequence of the active fullscreen view: SGR mouse tracking, else Alternate Scroll."""
    return _MOUSE_ON if _SCREEN_STATE["mouse"] else _ALT_SCROLL_ON


def screen_input_off() -> str:
    """Sequence that disables the pointer mode enabled by screen_input_on()."""
    return _MOUSE_OFF if _SCREEN_STATE["mouse"] else _ALT_SCROLL_OFF


def _install_suspend_handler(tty_w) -> None:
    """Leave the alternate screen and pointer mode around a job-control stop, then reclaim both on resume."""
    sig = getattr(signal, "SIGTSTP", None)
    if sig is None:
        return

    def on_suspend(signum, frame) -> None:
        tty_w.write(screen_input_off() + _SCREEN_LEAVE)
        tty_w.flush()
        signal.signal(sig, signal.SIG_DFL)
        os.kill(os.getpid(), sig)
        signal.signal(sig, on_suspend)
        tty_w.write(_SCREEN_ENTER + screen_input_on())
        tty_w.flush()

    try:
        prev = signal.signal(sig, on_suspend)
    except (ValueError, OSError):
        return
    if _SCREEN_STATE["prev_tstp"] is None:
        _SCREEN_STATE["prev_tstp"] = (sig, prev)


def _restore_suspend_handler() -> None:
    saved = _SCREEN_STATE["prev_tstp"]
    _SCREEN_STATE["prev_tstp"] = None
    if saved is None:
        return
    sig, prev = saved
    try:
        signal.signal(sig, prev if prev is not None else signal.SIG_DFL)
    except (ValueError, OSError):
        pass


def alt_screen_enter(tty_w) -> None:
    """Switch to the alternate screen, hide the cursor, and enable the configured pointer mode."""
    _SCREEN_STATE["mouse"] = mouse_enabled()
    tty_w.write(_SCREEN_ENTER + screen_input_on())
    tty_w.flush()
    _SCREEN_STATE["depth"] = int(_SCREEN_STATE.get("depth", 0)) + 1
    _install_suspend_handler(tty_w)


def alt_screen_release(tty_w) -> None:
    """Leave the alternate screen; the main buffer comes back untouched.

    Only the outermost release restores the SIGTSTP handler saved before the first enter.
    """
    depth = max(int(_SCREEN_STATE.get("depth", 0)) - 1, 0)
    _SCREEN_STATE["depth"] = depth
    if depth == 0:
        _restore_suspend_handler()
    tty_w.write(screen_input_off() + _SCREEN_LEAVE)
    tty_w.flush()


def tty_write(tty_w, text: str) -> None:
    """Write inline card text to the main screen."""
    tty_w.write(text)
    tty_w.flush()


_PAGER_ESC_KEYS = {
    b"[A": "up", b"OA": "up", b"[B": "down", b"OB": "down",
    b"[5~": "pgup", b"[6~": "pgdn",
    b"[C": "right", b"OC": "right", b"[D": "left", b"OD": "left", b"[Z": "shift_tab",
    b"[H": "home", b"OH": "home", b"[1~": "home", b"[7~": "home",
    b"[F": "end", b"OF": "end", b"[4~": "end", b"[8~": "end",
}
_ESC_SEQ_MAX = 24
_ESC_TAIL_S = 0.05
_SGR_MOUSE_RE = re.compile(rb"\[<(\d{1,4});(\d{1,5});(\d{1,5})([Mm])")
# One byte read ahead per TTY fd while telling a bare "[" key from an orphaned SGR mouse tail.
_PENDING_BYTE: dict[int, bytes] = {}


class MouseEvent:
    """One SGR mouse report: kind is wheel_up, wheel_down, press, or release; row and col are 0-based."""

    __slots__ = ("kind", "row", "col", "button")

    def __init__(self, kind: str, row: int, col: int, button: int = 0) -> None:
        self.kind, self.row, self.col, self.button = kind, row, col, button

    def _key(self) -> tuple[str, int, int, int]:
        return (self.kind, self.row, self.col, self.button)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, MouseEvent) and self._key() == other._key()

    def __hash__(self) -> int:
        return hash(self._key())

    def __repr__(self) -> str:
        return f"MouseEvent({self.kind!r}, {self.row}, {self.col}, {self.button})"


def parse_sgr_mouse(seq: bytes) -> MouseEvent | None:
    """Decode a CSI "[<b;x;yM" / "[<b;x;ym" report; motion, horizontal wheel, and malformed input give None."""
    m = _SGR_MOUSE_RE.fullmatch(seq)
    if m is None:
        return None
    code, col, row = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if col < 1 or row < 1 or code & 32:
        return None
    base = code & ~(4 | 8 | 16)
    if base & 64:
        if base not in (64, 65) or m.group(4) != b"M":
            return None
        return MouseEvent("wheel_up" if base == 64 else "wheel_down", row - 1, col - 1, base)
    if base & 128 or base == 3:
        return None
    return MouseEvent("press" if m.group(4) == b"M" else "release", row - 1, col - 1, base)


def _read_byte(fd: int) -> bytes:
    held = _PENDING_BYTE.pop(fd, None)
    return held if held is not None else os.read(fd, 1)


def _byte_ready(fd: int, timeout: float) -> bool:
    if fd in _PENDING_BYTE:
        return True
    try:
        rlist, _, _ = select.select([fd], [], [], timeout)
    except (InterruptedError, OSError):
        return False
    return bool(rlist)


def _read_csi_tail(fd: int, seq: bytes) -> bytes:
    """Read a CSI sequence up to its final byte; a stalled or overlong one is consumed and returned partial."""
    while _byte_ready(fd, _ESC_TAIL_S):
        ch = _read_byte(fd)
        if not ch:
            break
        seq += ch
        if 0x40 <= ch[0] <= 0x7E:
            return seq
        if len(seq) >= _ESC_SEQ_MAX:
            for _ in range(256):
                if not _byte_ready(fd, 0):
                    break
                ch = _read_byte(fd)
                if not ch or 0x40 <= ch[0] <= 0x7E:
                    break
            break
    return seq


def _read_escape_seq(fd: int) -> bytes:
    """Read one CSI/SS3 sequence after ESC, leaving queued keys and mouse reports unread."""
    if not _byte_ready(fd, _ESC_TAIL_S):
        return b""
    seq = _read_byte(fd)
    if seq == b"O":
        return seq + (_read_byte(fd) if _byte_ready(fd, _ESC_TAIL_S) else b"")
    if seq != b"[":
        return seq
    return _read_csi_tail(fd, seq)


def _swallow_orphan_sgr(fd: int, ch: bytes) -> bool:
    """True after consuming the "[<b;x;yM" tail of a mouse report whose ESC was already taken as a bare Esc."""
    if ch != b"[" or not _byte_ready(fd, 0):
        return False
    nxt = _read_byte(fd)
    if nxt != b"<":
        if nxt:
            _PENDING_BYTE[fd] = nxt
        return False
    _read_csi_tail(fd, b"[<")
    return True


def tty_input_pending(tty_r) -> bool:
    """True when keys or mouse reports already wait on the TTY (checked in raw mode so partial lines count)."""
    with _RawTty(tty_r) as fd:
        return fd is not None and _byte_ready(fd, 0)


DOUBLE_CLICK_S = 0.4


class ClickTracker:
    """Counts presses: a press repeating the previous one on the same cell within DOUBLE_CLICK_S is a double."""

    __slots__ = ("_last",)

    def __init__(self) -> None:
        self._last: tuple[tuple[int, int, int], float] | None = None

    def count(self, ev: MouseEvent, now: float) -> int:
        cell = (ev.button, ev.row, ev.col)
        if self._last is not None and self._last[0] == cell and now - self._last[1] <= DOUBLE_CLICK_S:
            self._last = None
            return 2
        self._last = (cell, now)
        return 1


class _RawTty:
    """Switch a TTY reader into raw mode for a with-block; yields None without a usable TTY."""

    __slots__ = ("_tty_r", "_fd", "_attrs")

    def __init__(self, tty_r) -> None:
        self._tty_r = tty_r
        self._fd = None
        self._attrs = None

    def __enter__(self) -> int | None:
        if not HAS_PTY or termios is None or tty is None:
            return None
        try:
            fd = self._tty_r.fileno()
            attrs = termios.tcgetattr(fd)
        except Exception:
            return None
        try:
            tty.setraw(fd, termios.TCSANOW)
        except Exception:
            termios.tcsetattr(fd, termios.TCSADRAIN, attrs)
            raise
        self._fd, self._attrs = fd, attrs
        return fd

    def __exit__(self, *exc_info) -> None:
        if self._fd is None:
            return
        try:
            termios.tcsetattr(self._fd, termios.TCSADRAIN, self._attrs)
        except Exception:
            pass
        self._fd = None


def _read_pager_key(
    tty_r,
    *,
    flush: bool = False,
    timeout: float | None = None,
    quit_key: str = "back",
    mouse: bool = False,
) -> str | MouseEvent:
    """Read one pager key; "resize" on SIGWINCH, "tick" when timeout elapses.

    Raw q / Ctrl-C return ``quit_key`` so the fullscreen step views can confirm before leaving; i returns "info"
    (fullscreen views never exit on it) and end of input returns "back". With ``mouse`` presses and wheel
    notches come back as MouseEvent; otherwise a wheel notch reads as "up" / "down" and clicks are dropped.
    Malformed or partial escape and mouse sequences are consumed without producing a key.
    """
    if flush:
        flush_tty_input(tty_r)
    with _RawTty(tty_r) as fd:
        if fd is None:
            return _parse_pager_line(tty_r.readline())
        if flush:
            _PENDING_BYTE.pop(fd, None)
        with _SigwinchWatcher() as win_fd:
            waits = [x for x in (fd, win_fd) if x is not None]
            while True:
                if fd not in _PENDING_BYTE and (len(waits) > 1 or timeout is not None):
                    try:
                        rlist, _, _ = select.select(waits, [], [], timeout)
                    except (InterruptedError, OSError):
                        continue
                    if win_fd is not None and win_fd in rlist:
                        _drain_and_debounce_sigwinch(win_fd)
                        return "resize"
                    if fd not in rlist:
                        if not rlist:
                            return "tick"
                        continue
                ch = _read_byte(fd)
                if not ch:
                    return "back"
                if _swallow_orphan_sgr(fd, ch):
                    continue
                if ch == b"\t":
                    return "tab"
                if ch in (b"j", b"J", b"\x0e"):
                    return "down"
                if ch in (b"k", b"K", b"\x10"):
                    return "up"
                if ch in (b" ", b"\x06"):
                    return "pgdn"
                if ch == b"\x02":
                    return "pgup"
                if ch.decode("latin1").lower() in HISTORY_KEYS:
                    return HISTORY_KEYS[ch.decode("latin1").lower()]
                if ch == b"\x04":
                    return "half_down"
                if ch == b"\x15":
                    return "half_up"
                if ch == b"g":
                    return "goto"
                if ch == b"G":
                    return "bottom"
                if ch in (b"\r", b"\n"):
                    return "enter"
                if ch in (b"y", b"Y", b"c", b"C"):
                    return "copy"
                if ch in (b"h", b"H"):
                    return "headers"
                if ch in (b"r", b"R"):
                    return "reasoning"
                if ch == b"e":
                    return "edit"
                if ch in (b"p", b"P"):
                    return "prompt"
                if ch in (b"s", b"S"):
                    return "script"
                if ch in (b"o", b"O"):
                    return "output"
                if ch == b"l":
                    return "log"
                if ch == b"L":
                    return "cycle_log"
                if ch == b"f":
                    return "expand"
                if ch in (b"d", b"D"):
                    return "delete"
                if ch in (b"m", b"M"):
                    return "meta"
                if ch == b"/":
                    return "search"
                if ch == b"n":
                    return "next_part"
                if ch == b"N":
                    return "prev_part"
                if ch in (b"q", b"Q", b"\x03"):
                    return quit_key
                if ch in (b"i", b"I"):
                    return "info"
                if ch == b"\x1b":
                    if not _byte_ready(fd, _ESC_TAIL_S):
                        return "esc"
                    seq = _read_escape_seq(fd)
                    if seq in _PAGER_ESC_KEYS:
                        return _PAGER_ESC_KEYS[seq]
                    ev = parse_sgr_mouse(seq)
                    if ev is None or ev.kind == "release":
                        continue
                    if mouse:
                        return ev
                    if ev.kind in ("wheel_up", "wheel_down"):
                        return "up" if ev.kind == "wheel_up" else "down"


def _apply_pager_scroll(key: str, scroll_top: int, viewport_rows: int) -> int | None:
    if key == "down":
        return scroll_top + 1
    if key == "up":
        return max(0, scroll_top - 1)
    if key == "pgdn":
        return scroll_top + max(1, viewport_rows - 1)
    if key == "pgup":
        return max(0, scroll_top - max(1, viewport_rows - 1))
    if key == "half_down":
        return scroll_top + max(1, viewport_rows // 2)
    if key == "half_up":
        return max(0, scroll_top - max(1, viewport_rows // 2))
    if key in ("top", "home", "goto"):
        return 0
    if key in ("bottom", "end"):
        return 10**9
    return None


_SEARCH_MATCH_STYLE = "\x1b[7m"


def _search_current_style() -> str:
    return theme_style("warn", bg=True) + theme_style("dark")


class PagerSearch:
    """Pager search state: active query, current match index, and a pending n/N jump (+1/-1)."""

    __slots__ = ("query", "index", "pending")

    def __init__(self) -> None:
        self.query = ""
        self.index = None
        self.pending = 0


def _search_matches(items: list[str], query: str) -> list[tuple[int, int, int]]:
    if not query:
        return []
    flags = 0 if any(ch.isupper() for ch in query) else re.IGNORECASE
    pattern = re.compile(re.escape(query), flags)
    found: list[tuple[int, int, int]] = []
    for row, line in enumerate(items):
        plain = ANSI_RE.sub("", line) if "\x1b" in line else line
        found.extend((row, m.start(), m.end()) for m in pattern.finditer(plain))
    return found


def _resolve_search_jump(
    matches: list[tuple[int, int, int]], index: int | None, pending: int, scroll_top: int, viewport_rows: int
) -> tuple[int | None, int]:
    if not matches:
        return None, scroll_top
    if index is None or index >= len(matches):
        if pending == 0:
            return None, scroll_top
        if pending > 0:
            index = next((i for i, m in enumerate(matches) if m[0] >= scroll_top), 0)
        else:
            bottom = scroll_top + viewport_rows - 1
            index = next((i for i in range(len(matches) - 1, -1, -1) if matches[i][0] <= bottom), len(matches) - 1)
    elif pending:
        index = (index + (1 if pending > 0 else -1)) % len(matches)
    row = matches[index][0]
    if row < scroll_top or row >= scroll_top + viewport_rows:
        scroll_top = max(0, row - viewport_rows // 3)
    return index, scroll_top


def _highlight_line_spans(line: str, spans: list[tuple[int, int, str]]) -> str:
    if not spans:
        return line
    style_at = {start: style for start, _, style in spans}
    end_at = {end for _, end, _ in spans}
    out: list[str] = []
    active = ""
    cur_style = ""
    plain_i = 0
    pos = 0
    while pos < len(line):
        m = ANSI_RE.match(line, pos)
        if m:
            tok = m.group(0)
            out.append(tok)
            if tok.endswith("m"):
                active = "" if tok in ("\x1b[0m", "\x1b[m") else active + tok
                if cur_style:
                    out.append(cur_style)
            pos = m.end()
            continue
        if cur_style and plain_i in end_at:
            out.append(_ANSI_RESET + active)
            cur_style = ""
        if plain_i in style_at:
            cur_style = style_at[plain_i]
            out.append(cur_style)
        out.append(line[pos])
        pos += 1
        plain_i += 1
    if cur_style:
        out.append(_ANSI_RESET + active)
    return "".join(out)


def _highlight_search_rows(
    lines: list[str], offset: int, matches: list[tuple[int, int, int]], current: int | None
) -> list[str]:
    by_row: dict[int, list[tuple[int, int, str]]] = {}
    last = offset + len(lines)
    for idx, (row, start, end) in enumerate(matches):
        if offset <= row < last:
            style = _search_current_style() if idx == current else _SEARCH_MATCH_STYLE
            by_row.setdefault(row, []).append((start, end, style))
    return [_highlight_line_spans(ln, by_row.get(offset + i, [])) for i, ln in enumerate(lines)]


def _search_footer_parts(search: PagerSearch, total: int) -> list[str]:
    if total == 0:
        return [f"/{search.query}: no matches"]
    if search.index is None:
        return [f"/{search.query}: {total} matches", "n/N: match"]
    return [f"/{search.query} {search.index + 1}/{total}", "n/N: match"]


def _compose_pager_frame(
    header_rows: list[str],
    all_items: list[str],
    cols: int,
    rows: int,
    scroll_top: int,
    footer_tail: list[str],
    *,
    scroll_hint: str = "Up/Down j/k PgUp/PgDn: scroll",
    position_label: str | None = None,
    always_hint: bool = False,
    search: PagerSearch | None = None,
    box_title: str | None = None,
    toast: tuple[str, str] | None = None,
    modal: tuple[str, str] | None = None,
) -> tuple[str, int, int]:
    viewport_rows = max(1, rows - len(header_rows) - 1 - (2 if box_title is not None else 0))
    max_scroll = max(0, len(all_items) - viewport_rows)
    matches: list[tuple[int, int, int]] = []
    if search is not None and search.query:
        matches = _search_matches(all_items, search.query)
        search.index, scroll_top = _resolve_search_jump(
            matches, search.index, search.pending, scroll_top, viewport_rows
        )
        search.pending = 0
    clamped_scroll = max(0, min(scroll_top, max_scroll))
    visible = list(all_items[clamped_scroll : clamped_scroll + viewport_rows])
    if matches and search is not None and _use_color():
        visible = _highlight_search_rows(visible, clamped_scroll, matches, search.index)
    while len(visible) < viewport_rows:
        visible.append("")
    if box_title is not None:
        visible = box_rows(box_title, visible, cols)

    total_items = len(all_items)
    overflow = total_items > viewport_rows
    footer_parts: list[str] = []
    if position_label:
        footer_parts.append(position_label)
    elif overflow:
        footer_parts.append(f"Lines {clamped_scroll + 1}-{min(total_items, clamped_scroll + viewport_rows)}/{total_items}")
    if search is not None and search.query:
        footer_parts.extend(_search_footer_parts(search, len(matches)))
    if overflow or always_hint:
        footer_parts.append(scroll_hint)
        if search is not None and not search.query:
            footer_parts.append("/: search")
    footer_parts.extend(footer_tail)
    footer_bar = footer_line(footer_parts, cols, toast=toast, modal=modal)

    frame_lines = [*header_rows, *visible, footer_bar]
    frame = "\033[H" + "\r\n".join(f"{ln}\033[K" for ln in frame_lines)
    return frame, clamped_scroll, viewport_rows


def _read_utf8_char(fd: int, first: bytes) -> str:
    lead = first[0]
    if lead < 0x80:
        return first.decode("ascii")
    need = 2 if lead >> 5 == 0b110 else 3 if lead >> 4 == 0b1110 else 4 if lead >> 3 == 0b11110 else 0
    data = first
    while 0 < len(data) < need:
        chunk = os.read(fd, need - len(data))
        if not chunk:
            break
        data += chunk
    return data.decode("utf-8", errors="ignore")


def _read_text_key(fd: int) -> str:
    ch = _read_byte(fd)
    if _swallow_orphan_sgr(fd, ch):
        return ""
    if not ch or ch == b"\x03":
        return "esc"
    if ch in (b"\r", b"\n"):
        return "enter"
    if ch in (b"\x7f", b"\x08"):
        return "backspace"
    if ch == b"\x15":
        return "kill"
    if ch == b"\x1b":
        if not _byte_ready(fd, _ESC_TAIL_S):
            return "esc"
        _read_escape_seq(fd)
        return ""
    if ch[0] < 0x20:
        return ""
    return _read_utf8_char(fd, ch)


def _apply_query_key(buf: str, key: str) -> tuple[str, str | None]:
    if key == "enter":
        return buf, "accept"
    if key == "esc":
        return buf, "cancel"
    if key == "backspace":
        return buf[:-1], None
    if key == "kill":
        return "", None
    if len(key) == 1 and key.isprintable():
        return buf + key, None
    return buf, None


def _draw_footer_input(tty_w, buf: str, cols: int, rows: int, prefix: str) -> None:
    while buf and display_width(prefix + buf) > cols - 1:
        buf = buf[1:]
    tty_w.write(f"\033[{rows};1H\033[2K{prefix}{buf}")
    tty_w.flush()


def _prompt_footer_input(tty_r, tty_w, initial: str = "", *, prefix: str = "/") -> str | None:
    """Read one line in the footer row after prefix: Enter returns it (or initial when empty), Esc returns None."""
    cols, rows = _term_size()
    buf = ""
    with _RawTty(tty_r) as fd:
        if fd is None:
            _draw_footer_input(tty_w, buf, cols, rows, prefix)
            line = tty_r.readline()
            if not line:
                return None
            return line.rstrip("\r\n") or initial
        tty_w.write("\033[?25h")
        try:
            while True:
                _draw_footer_input(tty_w, buf, cols, rows, prefix)
                buf, outcome = _apply_query_key(buf, _read_text_key(fd))
                if outcome == "accept":
                    return buf or initial
                if outcome == "cancel":
                    return None
        finally:
            tty_w.write("\033[?25l")
            tty_w.flush()


def _handle_search_key(search: PagerSearch | None, key: str, tty_r, tty_w) -> bool:
    if search is None:
        return False
    if key == "search":
        query = _prompt_footer_input(tty_r, tty_w, search.query)
        if query:
            search.query, search.index, search.pending = query, None, 1
        return True
    if search.query and key in ("next_part", "prev_part"):
        search.pending = 1 if key == "next_part" else -1
        return True
    if search.query and key == "esc":
        search.query, search.index, search.pending = "", None, 0
        return True
    return False
