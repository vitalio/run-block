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
    if ans in ("pgdn", "pagedown", "f", "space"):
        return "pgdn"
    if ans in ("pgup", "pageup"):
        return "pgup"
    if ans in ("g", "top"):
        return "top"
    if ans == "bottom":
        return "bottom"
    if ans in HISTORY_KEYS:
        return HISTORY_KEYS[ans]
    if raw == "\x1b[Z" or ans in ("btab", "backtab"):
        return "backtab"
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
    if ans in ("o", "output"):
        return "output"
    if ans in ("v", "view"):
        return "view"
    if ans in ("m", "meta"):
        return "meta"
    if ans == "n":
        return "next_part"
    if raw == "N":
        return "prev_part"
    if ans in ("", "enter"):
        return "enter"
    if ans in ("y", "yes", "copy"):
        return "copy"
    if ans in ("esc", "\x1b"):
        return "esc"
    return "back"


def _read_pager_key(tty_r, *, flush: bool = False) -> str:
    if flush:
        flush_tty_input(tty_r)
    if not HAS_PTY or termios is None or tty is None:
        return _parse_pager_line(tty_r.readline())
    try:
        fd = tty_r.fileno()
        old_attrs = termios.tcgetattr(fd)
    except Exception:
        return _parse_pager_line(tty_r.readline())
    try:
        tty.setraw(fd, termios.TCSANOW)
        with _SigwinchWatcher() as win_fd:
            while True:
                if win_fd is not None:
                    try:
                        rlist, _, _ = select.select([fd, win_fd], [], [])
                    except (InterruptedError, OSError):
                        continue
                    if win_fd in rlist:
                        _drain_and_debounce_sigwinch(win_fd)
                        return "resize"
                    if fd not in rlist:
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
                if ch in (b"y", b"Y"):
                    return "copy"
                if ch in (b"h", b"H"):
                    return "headers"
                if ch in (b"r", b"R"):
                    return "reasoning"
                if ch in (b"e", b"E"):
                    return "edit"
                if ch in (b"p", b"P"):
                    return "prompt"
                if ch in (b"s", b"S"):
                    return "script"
                if ch in (b"o", b"O"):
                    return "output"
                if ch in (b"v", b"V"):
                    return "view"
                if ch in (b"m", b"M"):
                    return "meta"
                if ch == b"n":
                    return "next_part"
                if ch == b"N":
                    return "prev_part"
                if ch in (b"q", b"Q", b"d", b"D", b"i", b"I", b"\x03"):
                    return "back"
                if ch == b"\x1b":
                    rlist, _, _ = select.select([fd], [], [], 0.05)
                    if not rlist:
                        return "esc"
                    seq = os.read(fd, 32)
                    if seq in (b"[A", b"OA"):
                        return "up"
                    if seq in (b"[B", b"OB"):
                        return "down"
                    if seq == b"[5~":
                        return "pgup"
                    if seq == b"[6~":
                        return "pgdn"
                    if ESCAPE_KEY_NAMES.get(seq) in HISTORY_KEYS:
                        return HISTORY_KEYS[ESCAPE_KEY_NAMES[seq]]
                    if seq == b"[Z":
                        return "backtab"
    finally:
        try:
            termios.tcsetattr(fd, termios.TCSADRAIN, old_attrs)
        except Exception:
            pass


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
) -> tuple[str, int, int]:
    viewport_rows = max(1, rows - len(header_rows) - 1)
    max_scroll = max(0, len(all_items) - viewport_rows)
    clamped_scroll = max(0, min(scroll_top, max_scroll))
    visible = list(all_items[clamped_scroll : clamped_scroll + viewport_rows])
    while len(visible) < viewport_rows:
        visible.append("")

    total_items = len(all_items)
    overflow = total_items > viewport_rows
    footer_parts: list[str] = []
    if position_label:
        footer_parts.append(position_label)
    elif overflow:
        footer_parts.append(f"Lines {clamped_scroll + 1}-{min(total_items, clamped_scroll + viewport_rows)}/{total_items}")
    if overflow or always_hint:
        footer_parts.append(scroll_hint)
    footer_parts.extend(footer_tail)
    footer_raw = " " + " · ".join(footer_parts)
    footer_txt = _truncate_display_width(footer_raw, cols) if display_width(footer_raw) > cols else footer_raw
    if _use_color():
        footer_bar = f"\x1b[7m{footer_txt.ljust(cols)}\x1b[0m"
    else:
        footer_bar = footer_txt

    frame_lines = [*header_rows, *visible, footer_bar]
    frame = "\033[H" + "\r\n".join(f"{ln}\033[K" for ln in frame_lines)
    return frame, clamped_scroll, viewport_rows
