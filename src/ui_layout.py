# Fullscreen TUI layout: theme colors (TrueColor, 256, 16, NO_COLOR), the Session Panel and top bar, card
# ribbon geometry (visible slots, widths, window/slot), rounded cards with content-fitted panels, Actions
# pill buttons, and the single-line footer. Pure rendering only; ui_ribbon.py owns the view loop and keys,
# ui_sections.py builds sections, and ui_dialogue.py owns the dialogue.
LAYOUT_FOOTER_ROWS = 1
LAYOUT_METER_CELLS = 10
THEME_PALETTE = {
    "accent": ((0, 215, 95), 92),
    "muted": ((92, 99, 112), 90),
    "text": ((200, 204, 212), 37),
    "dark": ((16, 20, 18), 30),
    "pill": ((36, 46, 40), 30),
    "ok": ((80, 200, 120), 32),
    "warn": ((229, 192, 123), 33),
    "err": ((224, 108, 117), 31),
    "row": ((36, 52, 42), 30),
    "footer": ((24, 30, 27), 30),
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


def allocate_section_rows(total: int, specs: list[tuple]) -> dict[str, int]:
    """Split total rows by content: specs are (name, want, minimum[, grow]) with want=None for unbounded.

    Sections start at their minimum and fill up to their wanted (wrapped content) rows round-robin; rows left
    once every want is met go to grow sections (want=None implies grow). A section whose want equals its
    minimum and that does not grow (e.g. Actions) is fixed: it never grows and shrinks only after all others.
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
        elif seg.startswith(("exit ", "syntax-error", "not-run", "aborted")):
            out += theme_paint(seg, "err", bold=True)
        elif seg.startswith("RUNNING"):
            out += theme_paint(seg, "accent", bold=True)
        else:
            out += theme_paint(seg, "text")
    return out + pad


def render_card(title: str, sections: list[dict[str, object]], width: int, height: int, *, active: bool) -> list[str]:
    """Rounded card of exactly height rows by width columns.

    Row 0 is the 1-line card header above the box; the first section title is integrated directly into the
    top border rule so there is never a double top horizontal rule. The outer frame (top, sides, divider
    T-junctions, bottom) takes the card color, inactive internal divider rules stay muted, and the active
    panel highlights both its title badge and its divider rule in accent; a section of height 0 collapses.
    """
    ch = _box_chars()
    border = "accent" if active else "muted"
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
        lines.append(_card_rule(
            left_ch, sec_title, right_ch, width, color=border, bold=sec_active,
            info=str(sec.get("info") or ""), title_color="accent" if sec_active else "muted",
            fill_color="accent" if sec_active else (None if idx == 0 else "muted"),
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


def join_card_row(cards: list[list[str]]) -> list[str]:
    """Place equally tall cards side by side with one-column gaps."""
    return [" ".join(row) for row in zip(*cards)]


def ribbon_visible_count(cols: int, card_min_cols: int) -> int:
    """Side-by-side card slots K = max(1, (cols + 1) // (card_min_cols + 1)) (one gap column per card)."""
    return max(1, (max(0, cols) + 1) // (max(1, card_min_cols) + 1))


def ribbon_card_widths(cols: int, count: int) -> list[int]:
    """Widths of count cards spanning cols with one-column gaps; the leftmost cards take the remainder."""
    count = max(1, count)
    base, extra = divmod(max(count, cols - (count - 1)), count)
    return [base + (1 if idx < extra else 0) for idx in range(count)]


def ribbon_clamp(total: int, visible: int, window_start: int, active_slot: int) -> tuple[int, int]:
    """(window_start W, active_slot S) clamped so the active card A = W + S exists and stays on screen.

    Used after a resize or ribbon change: W moves only as far as needed to keep A among the shown cards.
    """
    if total <= 0:
        return 0, 0
    shown = max(1, min(visible, total))
    active = max(0, min(total - 1, window_start + active_slot))
    start = max(active - shown + 1, min(active, max(0, min(window_start, total - shown))))
    return start, active - start


def ribbon_shift(total: int, visible: int, window_start: int, active_slot: int, delta: int) -> tuple[int, int]:
    """Shift the window by delta cards keeping the active slot S; stops at either end ({ / } pass -/+total)."""
    if total <= 0:
        return 0, 0
    shown = max(1, min(visible, total))
    start = max(0, min(total - shown, window_start + delta))
    return start, max(0, min(shown - 1, active_slot))


def ribbon_card_title(slot: int, step: str, role: str = "", stats: str = "", mark: str = "") -> str:
    """Card header row text: [<slot>] Step <step>[: <role>][ [<mark>]][ · <stats>]."""
    text = f"[{slot}] Step {step}" + (f": {role}" if role else "")
    text += f" [{mark}]" if mark else ""
    return text + (f" · {stats}" if stats else "")


def pill_text(text: str, tone: str = "pill") -> str:
    """Badge: ' text ' on a colored background, or [text] without color."""
    if theme_color_depth() == 0:
        return f"[{text}]"
    if tone == "pill":
        return theme_paint(f" {text} ", "text", "pill")
    return theme_paint(f" {text} ", "dark", _LAYOUT_TONES.get(tone, "accent"), bold=True)


def phase_badge(
    kind: str,
    *,
    rc: int | None,
    duration_s: float | None,
    running_s: float | None,
    running_detail: str = "",
    running_label: str = "",
) -> tuple[str, str]:
    """Phase badge text and tone: START STEP, RUNNING [<label> ·] <elapsed> [· detail], END STEP · ok|exit <rc>."""
    dot = "●" if _supports_utf8() else "*"
    if running_s is not None:
        suffix = f" · {running_detail}" if running_detail else ""
        lead = f"{running_label} · " if running_label else ""
        return f"{dot} RUNNING {lead}{format_duration(running_s)}{suffix}", "info"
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


def action_pill_rows(
    choices: list[tuple[str, str]], selected: str | None, width: int, *, focused: bool = True
) -> list[str]:
    """Horizontal Actions buttons wrapped to width; the selected button is accented only when Actions holds focus."""
    mark = "›" if _supports_utf8() else ">"
    rows: list[str] = []
    cur: list[str] = []
    cur_w = 0
    for cid, text in choices:
        is_sel = cid == selected
        if theme_color_depth() == 0:
            cell = f"[{mark if is_sel else ' '} {text} ]"
        elif is_sel and focused:
            cell = theme_paint(f" {mark} {text} ", "dark", "accent", bold=True)
        elif is_sel:
            cell = theme_paint(f" {mark} {text} ", "text", "pill")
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
