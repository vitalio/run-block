# Fullscreen TUI layout: theme colors (TrueColor, 256, 16, NO_COLOR), the Session Panel and top bar, the card
# chain tab strip, rounded cards with content-fitted panels, and the single-line footer. Pure rendering only;
# ui_ribbon.py owns the view loop and keys, ui_sections.py builds sections.
LAYOUT_FOOTER_ROWS = 1
# Cool Nord-style roles: TrueColor hex, then the 16-color SGR fallback (256 colors derive from hex).
THEME_PALETTE = {
    "text": ("#d8dee9", 37),
    "muted": ("#8c97ad", 90),
    "accent": ("#88c0d0", 92),
    "ok": ("#a3be8c", 32),
    "warn": ("#ebcb8b", 33),
    "err": ("#bf616a", 31),
    "sys": ("#81a1c1", 36),
    "usr": ("#a3be8c", 32),
    "pill": ("#3b4252", 30),
    "row": ("#353c4a", 30),
    "footer": ("#2e3440", 30),
    "border": ("#4c566a", 90),
    "dark": ("#2e3440", 30),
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


def _theme_sgr_at(name: str, depth: int, bg: bool) -> str:
    hex_rgb, basic = THEME_PALETTE[name]
    rgb = tuple(int(hex_rgb[i:i + 2], 16) for i in (1, 3, 5))
    if depth == 24:
        return f"\x1b[{48 if bg else 38};2;{rgb[0]};{rgb[1]};{rgb[2]}m"
    if depth == 8:
        return f"\x1b[{48 if bg else 38};5;{_rgb_to_256(rgb)}m"
    return f"\x1b[{basic + 10 if bg else basic}m"


def theme_sgr(name: str, *, bg: bool = False) -> str:
    depth = theme_color_depth()
    return _theme_sgr_at(name, depth, bg) if depth else ""


def theme_style(name: str, *, bg: bool = False, bold: bool = False) -> str:
    """Role SGR for text its caller already chose to color: 16-color codes when the depth reports no color."""
    sgr = _theme_sgr_at(name, theme_color_depth() or 4, bg)
    return "\x1b[1;" + sgr[2:] if bold else sgr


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


def allocate_section_rows(total: int, specs: list[tuple]) -> dict[str, int]:
    """Split total rows by content: specs are (name, want, minimum[, grow]) with want=None for unbounded.

    Sections start at their minimum and fill up to their wanted (wrapped content) rows round-robin; rows left
    once every want is met go to grow sections (want=None implies grow). A section whose want equals its
    minimum and that does not grow is fixed: it never grows and shrinks only after all others.
    """
    norm = [(s[0], s[1], s[2], bool(s[3]) if len(s) > 3 else s[1] is None) for s in specs]
    fixed = {name for name, want, low, grow in norm if want is not None and want == low and not grow}
    rows = {name: low for name, _, low, _ in norm}
    spare = total - sum(rows.values())
    if spare < 0:
        for pool in ([n for n in rows if n not in fixed], [n for n in rows if n in fixed]):
            while spare < 0:
                cands = [n for n in pool if rows[n] > 1]
                if not cands:
                    break
                big = max(cands, key=lambda n: rows[n])
                rows[big] -= 1
                spare += 1
        return rows
    while spare > 0:
        hungry = [name for name, want, _, _ in norm if name not in fixed and (want is None or rows[name] < want)]
        if not hungry:
            break
        for name in hungry:
            if spare == 0:
                break
            rows[name] += 1
            spare -= 1
    growers = [name for name, _, _, grow in norm if grow and name not in fixed]
    for idx in range(spare if growers else 0):
        rows[growers[idx % len(growers)]] += 1
    return rows


def _box_chars() -> dict[str, str]:
    if _supports_utf8():
        return {"tl": "╭", "tr": "╮", "bl": "╰", "br": "╯", "h": "─", "v": "│", "lt": "├", "rt": "┤", "bar": "┃"}
    return {"tl": "+", "tr": "+", "bl": "+", "br": "+", "h": "-", "v": "|", "lt": "+", "rt": "+", "bar": "|"}


def _card_rule(
    left: str, title: str, right: str, width: int, *, color: str, bold: bool, info: str = "",
    title_color: str | None = None, fill_color: str | None = None,
) -> str:
    """Card border row with a left title and an optional right-aligned info label (such as 41-50/50).

    The frame ends (corners and T-junctions) keep color; fill_color paints the horizontal rule between them,
    and an active panel highlights its title as a bold accent badge with distinct metadata styling.
    """
    ch = _box_chars()
    inner = max(0, width - 2)
    tail = f" {info} {ch['h']}" if info else ""
    fitted = layout_fit(title, max(1, inner - 4 - _vis_w(tail))).rstrip() if title else ""
    head = f"{ch['h']} {fitted} " if title else ""
    fill = ch["h"] * max(0, inner - _vis_w(head) - _vis_w(tail))
    rule_color = fill_color or color
    if rule_color == color and (not fitted or title_color is None):
        return theme_paint(left + head + fill + tail + right, color, bold=bold)
    if not fitted:
        return theme_paint(left, color) + theme_paint(head + fill + tail, rule_color) + theme_paint(right, color)
    tail_sgr = (
        theme_paint(" ", rule_color)
        + theme_paint(info, "text" if bold else "muted", bold=bold)
        + theme_paint(f" {ch['h']}", rule_color, bold=bold)
        if info else ""
    )
    if bold and title_color == "accent":
        lbl, _, meta = fitted.partition(" ")
        title_sgr = theme_paint(f" {lbl} ", "dark", "accent", bold=True)
        if meta:
            title_sgr += theme_paint(f"{meta} ", "text", bold=True)
        return (
            theme_paint(left, color, bold=True)
            + theme_paint(ch["h"], rule_color, bold=True)
            + title_sgr
            + theme_paint(fill, rule_color, bold=True)
            + tail_sgr
            + theme_paint(right, color, bold=True)
        )
    return (
        theme_paint(left, color)
        + theme_paint(f"{ch['h']} ", rule_color)
        + theme_paint(fitted, title_color or rule_color, bold=bold)
        + theme_paint(f" {fill}", rule_color)
        + tail_sgr
        + theme_paint(right, color)
    )


def _paint_card_header(title: str, width: int, *, active: bool) -> str:
    fitted = layout_fit(f" {title}", width)
    if not active or theme_color_depth() == 0:
        return theme_paint(fitted, "muted", bold=False)
    body = fitted.rstrip(" ")
    pad = fitted[len(body):]
    parts = body.split(" · ")
    head = parts[0]
    m_mark = re.search(r"\s+(\[(?:DONE|LATEST)\])$", head)
    if m_mark:
        lead = head[:m_mark.start()]
        gap = head[m_mark.start():m_mark.start(1)]
        mark = m_mark.group(1)
        mark_col = "ok" if mark == "[DONE]" else "accent"
        out = theme_paint(lead, "accent", bold=True) + gap + theme_paint(mark, mark_col, bold=True)
    else:
        out = theme_paint(head, "accent", bold=True)
    for seg in parts[1:]:
        out += theme_paint(" · ", "muted")
        if seg.startswith("ok"):
            out += theme_paint(seg, "ok", bold=True)
        elif seg.startswith(("exit ", "interrupted", "syntax-error", "not-run", "aborted")):
            out += theme_paint(seg, "err", bold=True)
        else:
            out += theme_paint(seg, "text")
    return out + pad


class HitMap:
    """Click targets of one frame: screen rectangles (0-based row and column) mapped to targets; later rectangles win."""

    __slots__ = ("_rects",)

    def __init__(self) -> None:
        self._rects: list[tuple[int, int, int, int, object]] = []

    def add(self, row: int, col: int, height: int, width: int, target: object) -> None:
        if height > 0 and width > 0:
            self._rects.append((row, col, height, width, target))

    def at(self, row: int, col: int) -> tuple[object, int, int] | None:
        """(target, row offset, column offset) of the topmost rectangle containing the cell, else None."""
        for top, left, height, width, target in reversed(self._rects):
            if top <= row < top + height and left <= col < left + width:
                return target, row - top, col - left
        return None


def render_card(
    title: str,
    sections: list[dict[str, object]],
    width: int,
    height: int,
    *,
    active: bool,
    hits: HitMap | None = None,
    origin: tuple[int, int] = (0, 0),
) -> list[str]:
    """Rounded card of exactly height rows by width columns.

    Row 0 is the 1-line card header above the box; the first section title is integrated directly into the
    top border rule so there is never a double top horizontal rule. The outer frame (top, sides, divider
    T-junctions, bottom) takes the card color, inactive internal divider rules stay muted, and the active
    panel highlights both its title badge and its divider rule in accent; a section of height 0 collapses.
    With hits, each section carrying a "target" records its title rule plus visible body rows at origin.
    """
    ch = _box_chars()
    border = "accent" if active else "border"
    edge = theme_paint(ch["v"], border)
    inner = max(1, width - 4)
    hdr_line = _paint_card_header(title, width, active=active)
    lines = [hdr_line]
    if not sections:
        lines.append(_card_rule(ch["tl"], "", ch["tr"], width, color=border, bold=active))
    for idx, sec in enumerate(sections):
        sec_active = active and bool(sec.get("active"))
        sec_title = str(sec["title"])
        left_ch, right_ch = (ch["tl"], ch["tr"]) if idx == 0 else (ch["lt"], ch["rt"])
        sec_row = len(lines)
        lines.append(_card_rule(
            left_ch, sec_title, right_ch, width, color=border, bold=sec_active,
            info=str(sec.get("info") or ""), title_color="accent" if sec_active else "muted",
            fill_color="accent" if sec_active else (None if idx == 0 else "border"),
        ))
        bar = theme_paint(ch["bar"], "accent") + " " if sec.get("bar") else ""
        body_w = inner - (2 if bar else 0)
        rows = [str(r) for r in sec.get("rows") or []]
        height_s = int(sec.get("height") or 0)
        for row in (rows + [""] * height_s)[:height_s]:
            lines.append(f"{edge} {bar}{layout_fit(row, body_w)} {edge}")
        if hits is not None and sec.get("target") is not None:
            shown_h = max(0, min(1 + height_s, height - 1 - sec_row))
            hits.add(origin[0] + sec_row, origin[1], shown_h, width, sec["target"])
    lines = lines[: max(0, height - 1)]
    while len(lines) < height - 1:
        lines.append(f"{edge} {' ' * inner} {edge}")
    lines.append(_card_rule(ch["bl"], "", ch["br"], width, color=border, bold=False))
    return lines[:height]


def box_rows(title: str, rows: list[str], width: int, *, active: bool = True) -> list[str]:
    """A single-section rounded card around already windowed rows (pager views such as START SESSION)."""
    ch = _box_chars()
    border = "accent" if active else "border"
    edge = theme_paint(ch["v"], border)
    return [
        _card_rule(ch["tl"], title, ch["tr"], width, color=border, bold=active),
        *(f"{edge} {layout_fit(row, max(1, width - 4))} {edge}" for row in rows),
        _card_rule(ch["bl"], "", ch["br"], width, color=border, bold=False),
    ]


def ribbon_card_title(slot: int, step: str, role: str = "", stats: str = "", mark: str = "") -> str:
    """Card header row text: [<slot>] Step <step>[: <role>][ [<mark>]][ · <stats>]."""
    text = f"[{slot}] Step {step}" + (f": {role}" if role else "")
    text += f" [{mark}]" if mark else ""
    return text + (f" · {stats}" if stats else "")


def tab_strip_line(
    tabs: list[tuple[str, str]], active: int, width: int, *, hits: HitMap | None = None, row: int = 0
) -> str:
    """Tab strip row of width columns over (text, group) tabs: " | " separates groups and " " tabs of one group.

    The active tab is highlighted (bracketed without color) and the rest dimmed; when the chain does not fit,
    a window around the active tab is shown with "< " / " >" markers on the cut sides. With hits, every shown
    tab records a ("tab", index) target on screen row ``row``.
    """
    if not tabs or width <= 0:
        return layout_fit("", width)
    total = len(tabs)
    active = max(0, min(total - 1, active))
    plain = theme_color_depth() == 0
    texts = [
        (f"[{text}]" if plain else f" {text} ") if idx == active else text for idx, (text, _) in enumerate(tabs)
    ]
    seps = ["" if idx == 0 else (" | " if tabs[idx][1] != tabs[idx - 1][1] else " ") for idx in range(total)]

    def cost(lo: int, hi: int, body: int) -> int:
        return body + (2 if lo > 0 else 0) + (2 if hi < total - 1 else 0)

    lo = hi = active
    body = _vis_w(texts[active])
    grow_right = True
    while lo > 0 or hi < total - 1:
        moved = False
        for side in ((True, False) if grow_right else (False, True)):
            if side and hi < total - 1:
                extra = len(seps[hi + 1]) + _vis_w(texts[hi + 1])
                if cost(lo, hi + 1, body + extra) <= width:
                    hi, body, moved = hi + 1, body + extra, True
                    break
            elif not side and lo > 0:
                extra = len(seps[lo]) + _vis_w(texts[lo - 1])
                if cost(lo - 1, hi, body + extra) <= width:
                    lo, body, moved = lo - 1, body + extra, True
                    break
        if not moved:
            break
        grow_right = not grow_right
    line = theme_paint("< ", "muted") if lo > 0 else ""
    col = 2 if lo > 0 else 0
    for idx in range(lo, hi + 1):
        if idx > lo:
            line += theme_paint(seps[idx], "muted")
            col += len(seps[idx])
        if idx == active:
            line += theme_paint(texts[idx], "dark", "accent", bold=True)
        else:
            line += theme_paint(texts[idx], "muted")
        tab_w = _vis_w(texts[idx])
        if hits is not None:
            hits.add(row, col, 1, min(tab_w, width - col), ("tab", idx))
        col += tab_w
    line += theme_paint(" >", "muted") if hi < total - 1 else ""
    return layout_fit(line, width)


def pill_text(text: str, tone: str = "pill") -> str:
    """Badge: ' text ' on a colored background, or [text] without color."""
    if theme_color_depth() == 0:
        return f"[{text}]"
    if tone == "pill":
        return theme_paint(f" {text} ", "text", "pill")
    return theme_paint(f" {text} ", "dark", _LAYOUT_TONES.get(tone, "accent"), bold=True)


def top_bar_lines(pills: list[tuple[str, str]], meter: str, width: int) -> list[str]:
    """Top bar: identity pills left-aligned, then the meter line."""
    rendered = [pill_text(text, tone) for text, tone in pills]
    while len(rendered) > 1 and _vis_w(" ".join(rendered)) > width:
        rendered.pop()
    left = " ".join(rendered)
    return [layout_fit(left, width), layout_fit(meter, width)]


def context_usage_text(used: int, limit: int) -> str:
    """Numeric context usage for the Session Panel: context: ~<used> / <limit> (<pct>%) or context: ~<used>."""
    if limit > 0:
        return f"context: ~{_human_tok(used)} / {_human_tok(limit)} ({int(round(used * 100 / limit))}%)"
    return f"context: ~{_human_tok(used)}"


def session_panel_lines(identity: list[str], telemetry: list[str], width: int) -> list[str]:
    """Session Panel: identity fields left and telemetry right on one row, wrapping to at most 2 rows."""
    gap = "   "
    left = gap.join(p for p in identity if p)
    right = gap.join(p for p in telemetry if p)
    pad = width - _vis_w(left) - _vis_w(right)
    if pad >= len(gap) or not right:
        return [layout_fit(left + " " * max(0, pad) + right, width)]
    return [layout_fit(left, width), layout_fit(" " * max(0, width - _vis_w(right)) + right, width)]


def context_meter_text(
    *, used: int, step: str | None, tok_in: int, tok_out: int, steps: int, total_s: float
) -> str:
    """Context token estimate, the viewed step's incoming/outgoing tokens, and session step totals."""
    utf8 = _supports_utf8()
    parts = [f"Context ~{_human_tok(used)}"]
    if step:
        down, up = ("↓", "↑") if utf8 else ("v", "^")
        parts.append(f"Step {step}: {down}~{_human_tok(tok_in)} tok (in)  {up}~{_human_tok(tok_out)} tok (out)")
    parts.append(f"Steps: {steps} · Total: {format_duration(total_s)}")
    return "   ".join(parts)


def footer_line(
    parts: list[str],
    width: int,
    *,
    toast: tuple[str, str] | None = None,
    modal: tuple[str, str] | None = None,
) -> str:
    """Single-line footer: full-width modal confirmation, or left key hints + right ephemeral toast."""
    depth = theme_color_depth()
    if modal is not None:
        msg, tone = modal
        btns = "[ Yes (y/Enter) ] [ No (n/Esc) ]"
        text = f" {msg}  {btns} "
        row = ANSI_RE.sub("", layout_fit(text, width))
        if depth == 0:
            return row
        bg_name = "err" if tone == "err" else "warn"
        style = "\x1b[7m" if depth == 4 else theme_sgr(bg_name, bg=True) + theme_sgr("dark") + "\x1b[1m"
        return f"{style}{row}{_ANSI_RESET}"
    left_raw = " " + " · ".join(p for p in parts if p)
    if toast is not None and toast[0]:
        t_msg, t_tone = toast
        t_str = f"[{t_msg}]" if depth == 0 else f" {t_msg} "
        t_w = _vis_w(t_str)
        left_w = max(0, width - t_w)
        left_plain = ANSI_RE.sub("", layout_fit(left_raw, left_w))
        t_plain = ANSI_RE.sub("", layout_fit(t_str, min(width, t_w)))
        if depth == 0:
            return layout_fit(left_plain + t_plain, width)
        l_style = "\x1b[7m" if depth == 4 else theme_sgr("footer", bg=True) + theme_sgr("text")
        bg_name = _LAYOUT_TONES.get(t_tone, "ok")
        r_style = "\x1b[7m" if depth == 4 else theme_sgr(bg_name, bg=True) + theme_sgr("dark") + "\x1b[1m"
        return f"{l_style}{left_plain}{r_style}{t_plain}{_ANSI_RESET}"
    row = ANSI_RE.sub("", layout_fit(left_raw, width))
    if depth == 0:
        return row
    style = "\x1b[7m" if depth == 4 else theme_sgr("footer", bg=True) + theme_sgr("text")
    return f"{style}{row}{_ANSI_RESET}"
