# Fullscreen TUI layout: theme colors (TrueColor, 256, 16, NO_COLOR), the 2-line top bar (session pills,
# phase badge, context/token meter), rounded cards with fixed section heights, Actions pill buttons, and the
# single-line footer. Pure rendering only; ui_sections.py owns view state, dialogue, and keys.
LAYOUT_SPLIT_MIN_COLS = 80
LAYOUT_TOP_ROWS = 2
LAYOUT_FOOTER_ROWS = 1
LAYOUT_METER_CELLS = 10
THEME_PALETTE = {
    "accent": ((97, 175, 239), 94),
    "muted": ((92, 99, 112), 90),
    "text": ((200, 204, 212), 37),
    "dark": ((21, 24, 30), 30),
    "pill": ((44, 49, 60), 30),
    "ok": ((152, 195, 121), 32),
    "warn": ((229, 192, 123), 33),
    "err": ((224, 108, 117), 31),
    "row": ((44, 49, 60), 30),
    "footer": ((33, 37, 43), 30),
}
_LAYOUT_TONES = {"ok": "ok", "warn": "warn", "err": "err", "info": "accent", "accent": "accent"}


def theme_color_depth() -> int:
    """Theme color depth: 0 (NO_COLOR or no TTY), 4 (16 colors), 8 (256 colors), or 24 (TrueColor)."""
    if not _use_color():
        return 0
    if os.environ.get("COLORTERM", "").lower() in ("truecolor", "24bit"):
        return 24
    return 8 if "256color" in os.environ.get("TERM", "") else 4


def _rgb_to_256(rgb: tuple[int, int, int]) -> int:
    r, g, b = (int(round(c / 255 * 5)) for c in rgb)
    return 16 + 36 * r + 6 * g + b


def theme_sgr(name: str, *, bg: bool = False) -> str:
    depth = theme_color_depth()
    if depth == 0:
        return ""
    rgb, basic = THEME_PALETTE[name]
    if depth == 24:
        return f"\x1b[{48 if bg else 38};2;{rgb[0]};{rgb[1]};{rgb[2]}m"
    if depth == 8:
        return f"\x1b[{48 if bg else 38};5;{_rgb_to_256(rgb)}m"
    return f"\x1b[{basic + 10 if bg else basic}m"


def theme_paint(text: str, fg: str | None = None, bg: str | None = None, *, bold: bool = False) -> str:
    if not text or theme_color_depth() == 0:
        return text
    sgr = ("\x1b[1m" if bold else "") + (theme_sgr(fg) if fg else "") + (theme_sgr(bg, bg=True) if bg else "")
    return f"{sgr}{text}{_ANSI_RESET}" if sgr else text


def theme_row_highlight() -> str:
    """Soft selected-row background; inverse video only on 16-color terminals."""
    depth = theme_color_depth()
    if depth == 0:
        return ""
    return "\x1b[7m" if depth == 4 else theme_sgr("row", bg=True)


def _vis_w(text: str) -> int:
    return display_width(ANSI_RE.sub("", text))


def layout_fit(text: str, width: int) -> str:
    """One row of exactly width columns: ANSI-aware truncation with an ellipsis, padding, and closed SGR."""
    if width <= 0:
        return ""
    line = _expand_tabs(text)
    row = line
    if _vis_w(line) > width:
        row = (_wrap_box_line(line, max(1, width - 1)) or [""])[0]
        while _vis_w(row) > width - 1 and row:
            row = row[:-1]
        row += "…" if _supports_utf8() else "~"
    if "\x1b[" in row:
        row += _ANSI_RESET
    return row + " " * max(0, width - _vis_w(row))


def allocate_section_rows(total: int, specs: list[tuple[str, int | None, int]]) -> dict[str, int]:
    """Split total rows: fixed sections get their wanted rows, the flex section (want None) the rest.

    When rows are short, fixed sections shrink toward their minimum (largest first), then toward 1 row.
    """
    rows = {name: (want if want is not None else minimum) for name, want, minimum in specs}
    flex = next((name for name, want, _ in specs if want is None), None)
    spare = total - sum(rows.values())
    if spare >= 0:
        if flex is not None:
            rows[flex] += spare
        return rows
    mins = {name: minimum for name, _, minimum in specs}
    for floor_of in (lambda name: mins[name], lambda name: 1):
        for name in sorted(rows, key=lambda n: -rows[n]):
            take = min(max(0, rows[name] - floor_of(name)), -spare)
            rows[name] -= take
            spare += take
            if spare >= 0:
                return rows
    return rows


def _box_chars() -> dict[str, str]:
    if _supports_utf8():
        return {"tl": "╭", "tr": "╮", "bl": "╰", "br": "╯", "h": "─", "v": "│", "lt": "├", "rt": "┤", "bar": "┃"}
    return {"tl": "+", "tr": "+", "bl": "+", "br": "+", "h": "-", "v": "|", "lt": "+", "rt": "+", "bar": "|"}


def _card_rule(left: str, title: str, right: str, width: int, *, color: str, bold: bool, info: str = "") -> str:
    """Card border row with a left title and an optional right-aligned info label (such as 41-50/50)."""
    ch = _box_chars()
    inner = max(0, width - 2)
    tail = f" {info} {ch['h']}" if info else ""
    head = ""
    if title:
        head = f"{ch['h']} " + layout_fit(title, max(1, inner - 4 - _vis_w(tail))).rstrip() + " "
    fill = ch["h"] * max(0, inner - _vis_w(head) - _vis_w(tail))
    return theme_paint(left + head + fill + tail + right, color, bold=bold)


def render_card(title: str, sections: list[dict[str, object]], width: int, height: int, *, active: bool) -> list[str]:
    """Rounded card of exactly height rows by width columns.

    Each section is {"title", "info", "rows", "height", "active", "bar"}; rows are already windowed to the section
    height by the caller, so rendering stays O(viewport) however large the underlying text is.
    """
    ch = _box_chars()
    border = "accent" if active else "muted"
    edge = theme_paint(ch["v"], border)
    inner = max(1, width - 4)
    lines = [_card_rule(ch["tl"], title, ch["tr"], width, color=border, bold=active)]
    for sec in sections:
        sec_active = bool(sec.get("active"))
        sec_title = str(sec["title"])
        lines.append(_card_rule(
            ch["lt"], sec_title, ch["rt"], width, color="accent" if sec_active else "muted", bold=sec_active,
            info=str(sec.get("info") or ""),
        ))
        bar = theme_paint(ch["bar"], "accent") + " " if sec.get("bar") else ""
        body_w = inner - (2 if bar else 0)
        rows = [str(r) for r in sec.get("rows") or []]
        height_s = int(sec.get("height") or 0)
        for row in (rows + [""] * height_s)[:height_s]:
            lines.append(f"{edge} {bar}{layout_fit(row, body_w)} {edge}")
    lines = lines[: max(0, height - 1)]
    while len(lines) < height - 1:
        lines.append(f"{edge} {' ' * inner} {edge}")
    lines.append(_card_rule(ch["bl"], "", ch["br"], width, color=border, bold=False))
    return lines[:height]


def box_rows(title: str, rows: list[str], width: int, *, active: bool = True) -> list[str]:
    """A single-section rounded card around already windowed rows (pager views such as START SESSION)."""
    ch = _box_chars()
    border = "accent" if active else "muted"
    edge = theme_paint(ch["v"], border)
    return [
        _card_rule(ch["tl"], title, ch["tr"], width, color=border, bold=active),
        *(f"{edge} {layout_fit(row, max(1, width - 4))} {edge}" for row in rows),
        _card_rule(ch["bl"], "", ch["br"], width, color=border, bold=False),
    ]


def join_cards(left: list[str], right: list[str]) -> list[str]:
    """Place two equally tall cards side by side with a one-column gap."""
    return [f"{lft} {rgt}" for lft, rgt in zip(left, right)]


def pill_text(text: str, tone: str = "pill") -> str:
    """Badge: ' text ' on a colored background, or [text] without color."""
    if theme_color_depth() == 0:
        return f"[{text}]"
    if tone == "pill":
        return theme_paint(f" {text} ", "text", "pill")
    return theme_paint(f" {text} ", "dark", _LAYOUT_TONES.get(tone, "accent"), bold=True)


def phase_badge(kind: str, *, rc: int | None, duration_s: float | None, running_s: float | None) -> tuple[str, str]:
    """Phase badge text and tone: START STEP, RUNNING <elapsed>, END STEP · ok|exit <rc> <duration>."""
    dot = "●" if _supports_utf8() else "*"
    if running_s is not None:
        return f"{dot} RUNNING {format_duration(running_s)}", "info"
    if kind == "END STEP":
        status = "ok" if rc == 0 else (f"exit {rc}" if rc is not None else "done")
        dur = f" {format_duration(duration_s)}" if duration_s is not None else ""
        return f"{dot} END STEP · {status}{dur}", "ok" if rc == 0 else "err"
    tone = {"START STEP": "warn", "NOT RUN": "err", "SYNTAX ERROR": "err"}.get(kind, "info")
    return f"{dot} {kind}", tone


def top_bar_lines(pills: list[tuple[str, str]], badge: tuple[str, str], meter: str, width: int) -> list[str]:
    """Top bar: identity pills left-aligned with the phase badge on the right, then the meter line."""
    right = pill_text(*badge)
    room = max(0, width - _vis_w(right) - 1)
    rendered = [pill_text(text, tone) for text, tone in pills]
    while len(rendered) > 1 and _vis_w(" ".join(rendered)) > room:
        rendered.pop()
    left = " ".join(rendered)
    if _vis_w(left) > room:
        left = layout_fit(left, room).rstrip()
    line1 = left + " " * max(1, width - _vis_w(left) - _vis_w(right)) + right
    return [layout_fit(line1, width), layout_fit(meter, width)]


def context_meter_text(
    *, used: int, limit: int, step: str | None, tok_in: int, tok_out: int, steps: int, total_s: float
) -> str:
    """Context usage bar, the viewed step's incoming/outgoing tokens, and session step totals."""
    utf8 = _supports_utf8()
    if limit > 0:
        pct = int(round(used * 100 / limit))
        filled = max(0, min(LAYOUT_METER_CELLS, pct * LAYOUT_METER_CELLS // 100))
        on, off = ("▰", "▱") if utf8 else ("#", "-")
        tone = "ok" if pct < 60 else ("warn" if pct < 85 else "err")
        bar = theme_paint(on * filled, tone) + theme_paint(off * (LAYOUT_METER_CELLS - filled), "muted")
        parts = [f"Context {bar} ~{_human_tok(used)} / {_human_tok(limit)} ({pct}%)"]
    else:
        parts = [f"Context ~{_human_tok(used)}"]
    if step:
        down, up = ("↓", "↑") if utf8 else ("v", "^")
        parts.append(f"Step {step}: {down}~{_human_tok(tok_in)} tok (in)  {up}~{_human_tok(tok_out)} tok (out)")
    parts.append(f"Steps: {steps} · Total: {format_duration(total_s)}")
    return "   ".join(parts)


def action_pill_rows(choices: list[tuple[str, str]], selected: str | None, width: int) -> list[str]:
    """Horizontal Actions buttons wrapped to width; the selected button is marked and accented."""
    mark = "›" if _supports_utf8() else ">"
    rows: list[str] = []
    cur: list[str] = []
    cur_w = 0
    for cid, text in choices:
        is_sel = cid == selected
        if theme_color_depth() == 0:
            cell = f"[{mark if is_sel else ' '} {text} ]"
        elif is_sel:
            cell = theme_paint(f" {mark} {text} ", "dark", "accent", bold=True)
        else:
            cell = theme_paint(f"   {text} ", "text", "pill")
        cell_w = _vis_w(cell)
        if cur and cur_w + 1 + cell_w > width:
            rows.append(" ".join(cur))
            cur, cur_w = [], 0
        cur.append(cell)
        cur_w += cell_w + (1 if cur_w else 0)
    if cur:
        rows.append(" ".join(cur))
    return rows


def footer_line(parts: list[str], width: int) -> str:
    """Single-line key hint footer on a soft background (inverse video only on 16-color terminals)."""
    row = ANSI_RE.sub("", layout_fit(" " + " · ".join(p for p in parts if p), width))
    depth = theme_color_depth()
    if depth == 0:
        return row
    style = "\x1b[7m" if depth == 4 else theme_sgr("footer", bg=True) + theme_sgr("text")
    return f"{style}{row}{_ANSI_RESET}"
