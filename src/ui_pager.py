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
    if raw == "F":
        return "zoom_full"
    if ans in ("f", "zoom"):
        return "zoom"
    if ans in ("pgdn", "pagedown", "space"):
        return "pgdn"
    if ans in ("pgup", "pageup"):
        return "pgup"
    if ans in ("g", "top", "home"):
        return "top"
    if ans in ("bottom", "end"):
        return "bottom"
    if ans in HISTORY_KEYS:
        return HISTORY_KEYS[ans]
    if ans in ("a", "actions"):
        return "actions"
    if ans in ("left", "right"):
        return ans
    if raw == "\x1b[Z" or ans == "shift-tab":
        return "shift_tab"
    if ans in ("h", "headers"):
        return "headers"
    if ans in ("r", "reasoning"):
        return "reasoning"
    if raw == "E":
        return "edit_external"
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
    if len(ans) == 1 and ans in "123456789":
        return f"slot_{ans}"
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
    if ans in ("v", "paste"):
        return "paste"
    if ans in ("esc", "\x1b"):
        return "esc"
    return "back"


_ALT_SCROLL_ON = "\033[?1007h"
_ALT_SCROLL_OFF = "\033[?1007l"
_ALT_SCREEN: dict[str, object] = {"held": False, "closer": None}


def alt_screen_enter(tty_w) -> None:
    """Switch to the alternate screen unless a fullscreen view already holds it (Paste turns keep it)."""
    if not _ALT_SCREEN["held"]:
        tty_w.write("\033[?1049h\033[?25l" + _ALT_SCROLL_ON)
        tty_w.flush()
    _ALT_SCREEN["held"] = True


def alt_screen_release(tty_w=None) -> None:
    """Leave a held alternate screen, then close the inline card left open under it (no-op when not held)."""
    if not _ALT_SCREEN["held"]:
        return
    text = _ALT_SCROLL_OFF + "\033[?25h\033[?1049l" + str(_ALT_SCREEN["closer"] or "")
    _ALT_SCREEN.update(held=False, closer=None)
    if tty_w is not None and not getattr(tty_w, "closed", False):
        tty_w.write(text)
        tty_w.flush()
        return
    try:
        w, r = open_tty()
    except OSError:
        return
    with w, r:
        w.write(text)
        w.flush()


def alt_screen_held() -> bool:
    """True while a fullscreen view holds the alternate screen (also across Paste / conflict handoffs)."""
    return bool(_ALT_SCREEN["held"])


def main_screen_write(tty_w, text: str) -> bool:
    """Write inline card text to the main screen; False while fullscreen is held, keeping only the first write
    (the status line closing the card under the TUI) for alt_screen_release()."""
    if _ALT_SCREEN["held"]:
        if _ALT_SCREEN["closer"] is None:
            _ALT_SCREEN["closer"] = text
        return False
    tty_w.write(text)
    tty_w.flush()
    return True


_PAGER_ESC_KEYS = {
    b"[A": "up", b"OA": "up", b"[B": "down", b"OB": "down",
    b"[5~": "pgup", b"[6~": "pgdn",
    b"[C": "right", b"OC": "right", b"[D": "left", b"OD": "left", b"[Z": "shift_tab",
    b"[H": "top", b"OH": "top", b"[1~": "top", b"[7~": "top",
    b"[F": "bottom", b"OF": "bottom", b"[4~": "bottom", b"[8~": "bottom",
}
_ESC_SEQ_MAX = 16


def _read_escape_seq(fd: int) -> bytes:
    """Read one CSI/SS3 sequence after ESC, leaving queued keys (wheel bursts under ?1007h) unread."""
    seq = os.read(fd, 1)
    if seq == b"O":
        return seq + os.read(fd, 1)
    if seq != b"[":
        return seq
    while len(seq) < _ESC_SEQ_MAX:
        ch = os.read(fd, 1)
        if not ch:
            break
        seq += ch
        if 0x40 <= ch[0] <= 0x7E:
            break
    return seq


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

    def suspend(self) -> None:
        if self._fd is not None:
            try:
                termios.tcsetattr(self._fd, termios.TCSADRAIN, self._attrs)
            except Exception:
                pass

    def resume(self) -> None:
        if self._fd is not None:
            try:
                tty.setraw(self._fd, termios.TCSANOW)
            except Exception:
                pass


def _read_pager_key(
    tty_r,
    *,
    flush: bool = False,
    wake_fd: int | None = None,
    timeout: float | None = None,
    quit_key: str = "back",
) -> str:
    """Read one pager key; "resize" on SIGWINCH, "wake" when wake_fd is readable, "tick" when timeout elapses.

    Raw q / Ctrl-C return ``quit_key`` so the fullscreen step views can confirm before leaving; i returns "info"
    (fullscreen views never exit on it) and end of input returns "back".
    """
    if flush:
        flush_tty_input(tty_r)
    with _RawTty(tty_r) as fd:
        if fd is None:
            return _parse_pager_line(tty_r.readline())
        with _SigwinchWatcher() as win_fd:
            waits = [x for x in (fd, win_fd, wake_fd) if x is not None]
            while True:
                if len(waits) > 1 or timeout is not None:
                    try:
                        rlist, _, _ = select.select(waits, [], [], timeout)
                    except (InterruptedError, OSError):
                        continue
                    if win_fd is not None and win_fd in rlist:
                        _drain_and_debounce_sigwinch(win_fd)
                        return "resize"
                    if fd not in rlist:
                        if wake_fd is not None and wake_fd in rlist:
                            return "wake"
                        if not rlist:
                            return "tick"
                        continue
                ch = os.read(fd, 1)
                if not ch:
                    return "back"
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
                    return "top"
                if ch == b"G":
                    return "bottom"
                if ch in (b"\r", b"\n"):
                    return "enter"
                if ch in (b"y", b"Y", b"c", b"C"):
                    return "copy"
                if ch in (b"v", b"V"):
                    return "paste"
                if ch in (b"a", b"A"):
                    return "actions"
                if ch in (b"h", b"H"):
                    return "headers"
                if ch in (b"r", b"R"):
                    return "reasoning"
                if ch == b"e":
                    return "edit"
                if ch == b"E":
                    return "edit_external"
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
                if b"1" <= ch <= b"9":
                    return "slot_" + ch.decode("ascii")
                if ch == b"f":
                    return "zoom"
                if ch == b"F":
                    return "zoom_full"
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
                    rlist, _, _ = select.select([fd], [], [], 0.05)
                    if not rlist:
                        return "esc"
                    seq = _read_escape_seq(fd)
                    if seq in _PAGER_ESC_KEYS:
                        return _PAGER_ESC_KEYS[seq]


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
    if key == "top":
        return 0
    if key == "bottom":
        return 10**9
    return None


_SEARCH_MATCH_STYLE = "\x1b[7m"
_SEARCH_CURRENT_STYLE = "\x1b[30;43m"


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
            style = _SEARCH_CURRENT_STYLE if idx == current else _SEARCH_MATCH_STYLE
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
    ch = os.read(fd, 1)
    if not ch or ch == b"\x03":
        return "esc"
    if ch in (b"\r", b"\n"):
        return "enter"
    if ch in (b"\x7f", b"\x08"):
        return "backspace"
    if ch == b"\x15":
        return "kill"
    if ch == b"\x1b":
        rlist, _, _ = select.select([fd], [], [], 0.05)
        if not rlist:
            return "esc"
        os.read(fd, 32)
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
