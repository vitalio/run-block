# Terminal Markdown rendering for model reasoning (cards and i(nfo) views).
# Raw Markdown stays untouched on disk; only the displayed lines are styled.
# Style kinds: (theme role or None, SGR attribute); roles resolve at render time so the color depth applies.
_MD_STYLES = {
    "heading": ("accent", "1"), "code": ("sys", ""), "bold": (None, "1"), "italic": (None, "3"),
    "link": ("accent", "4"), "key": ("muted", ""), "marker": ("accent", "1"),
    "ok": ("ok", ""), "err": ("err", ""), "warn": ("warn", ""), "hunk": ("sys", ""),
}
_MD_MIN_WRAP_COLS = 8

_MD_FENCE_RE = re.compile(r"^(`{3,}|~{3,})")
_MD_RULE_RE = re.compile(r"^(?:(?:-[ \t]*){3,}|(?:\*[ \t]*){3,}|(?:_[ \t]*){3,})$")
_MD_HEADING_RE = re.compile(r"^#{1,6}[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*$")
_MD_QUOTE_RE = re.compile(r"^((?:>[ \t]?)+)(.*)$")
_MD_BULLET_RE = re.compile(r"^[-*+][ \t]+(.*)$")
_MD_ORDERED_RE = re.compile(r"^(\d{1,9}[.)])[ \t]+(.*)$")
_MD_INLINE_RE = re.compile(
    r"(?P<tick>`+)(?P<code>.+?)(?P=tick)"
    r"|\*\*(?=\S)(?P<bold>.+?)(?<=\S)\*\*"
    r"|(?<!\w)__(?=\S)(?P<ubold>.+?)(?<=\S)__(?!\w)"
    r"|\[(?P<label>[^\]\n]+)\]\((?P<url>[^)\s]+)\)"
    r"|(?<![\w*])\*(?=[^\s*])(?P<em>.+?)(?<=[^\s*])\*(?![\w*])"
    r"|(?<!\w)_(?=[^\s_])(?P<uem>.+?)(?<=[^\s_])_(?!\w)"
)


def _md_sgr(kind: str) -> str:
    role, attr = _MD_STYLES[kind]
    return (f"\x1b[{attr}m" if attr else "") + (theme_style(role) if role else "")


def _md_style(text: str, kind: str) -> str:
    if not text:
        return text
    sgr = _md_sgr(kind)
    return f"{sgr}{text.replace(_ANSI_RESET, _ANSI_RESET + sgr)}{_ANSI_RESET}"


def render_markdown_inline(text: str, *, color: bool) -> str:
    out: list[str] = []
    pos = 0
    for m in _MD_INLINE_RE.finditer(text):
        out.append(text[pos:m.start()])
        pos = m.end()
        if m.group("code") is not None:
            body = m.group("code")
            out.append(_md_style(body, "code") if color else f"`{body}`")
        elif m.group("label") is not None:
            label = render_markdown_inline(m.group("label"), color=color)
            url = m.group("url")
            if color:
                out.append(_md_style(label, "link") + " " + _md_style(f"({url})", "key"))
            else:
                out.append(f"{label} ({url})")
        else:
            inner_raw, kind = m.group("bold") or m.group("ubold"), "bold"
            if inner_raw is None:
                inner_raw, kind = m.group("em") or m.group("uem") or "", "italic"
            inner = render_markdown_inline(inner_raw, color=color)
            out.append(_md_style(inner, kind) if color else inner)
    out.append(text[pos:])
    return "".join(out)


def render_markdown_lines(
    text: str,
    width: int,
    *,
    indent: str = "  ",
    color: bool | None = None,
    utf8: bool | None = None,
) -> list[str]:
    use_color = _use_color() if color is None else color
    use_utf8 = _supports_utf8() if utf8 is None else utf8
    bullet = "•" if use_utf8 else "-"
    bar = "│ " if use_utf8 else "| "
    rule_ch = "─" if use_utf8 else "-"
    out: list[str] = []

    def styled(s: str, kind: str) -> str:
        return _md_style(s, kind) if use_color else s

    def inline(s: str) -> str:
        return render_markdown_inline(s, color=use_color)

    def emit(prefix: str, cont: str, body: str) -> None:
        if not body:
            out.append(prefix)
            return
        if width - display_width(cont) < _MD_MIN_WRAP_COLS:
            cont = indent
        visible = len(ANSI_RE.sub("", prefix))
        out.extend(_wrap_box_line(prefix + body, width, hang=(visible, cont)))

    fence = ""
    for raw in _expand_tabs(text).splitlines():
        line = raw.rstrip()
        stripped = line.lstrip()
        lead = line[: len(line) - len(stripped)]
        if fence:
            if stripped and set(stripped) == {fence[0]} and len(stripped) >= len(fence):
                fence = ""
            elif stripped:
                pfx = indent + "  " + lead
                emit(pfx, pfx, styled(stripped, "code"))
            elif out and out[-1]:
                out.append("")
            continue
        m_fence = _MD_FENCE_RE.match(stripped)
        if m_fence:
            fence = m_fence.group(1)
            continue
        if not stripped:
            if out and out[-1]:
                out.append("")
            continue
        base = indent + lead
        if _MD_RULE_RE.match(stripped):
            out.append(base + styled(rule_ch * max(1, width - display_width(base)), "key"))
            continue
        m_head = _MD_HEADING_RE.match(stripped)
        if m_head:
            emit(base, base, styled(inline(m_head.group(1)), "heading"))
            continue
        m_quote = _MD_QUOTE_RE.match(stripped)
        if m_quote:
            pfx = base + styled(bar * m_quote.group(1).count(">"), "key")
            emit(pfx, pfx, inline(m_quote.group(2).strip()))
            continue
        m_bullet = _MD_BULLET_RE.match(stripped)
        m_num = None if m_bullet else _MD_ORDERED_RE.match(stripped)
        if m_bullet is not None:
            marker, item = bullet, m_bullet.group(1)
        elif m_num is not None:
            marker, item = m_num.group(1), m_num.group(2)
        else:
            emit(base, base, inline(stripped))
            continue
        cont = " " * (display_width(base) + display_width(marker) + 1)
        emit(base + styled(marker, "marker") + " ", cont, inline(item.strip()))
    while out and not out[-1]:
        out.pop()
    return out


_HL_ERR_RE = re.compile(r"✗|\bTraceback\b|\bERROR\b|\bFAIL(?:ED)?\b|\bfatal:")
_HL_WARN_RE = re.compile(r"⚠|\bWARNING\b")
_HL_OK_RE = re.compile(r"✓|\bOK\b")


def _raw_line_style(line: str, *, script: bool, diff: bool) -> str:
    stripped = line.lstrip()
    if diff and stripped.startswith("@@"):
        return "hunk"
    if diff and line.startswith("+") and not line.startswith("+++"):
        return "ok"
    if diff and line.startswith("-") and not line.startswith("---"):
        return "err"
    if script and stripped.startswith("#") and not stripped.startswith("#!"):
        return "key"
    if not script and _MD_HEADING_RE.match(stripped):
        return "heading"
    if _HL_ERR_RE.search(line):
        return "err"
    if _HL_WARN_RE.search(line):
        return "warn"
    return "ok" if _HL_OK_RE.search(line) else ""


def highlight_raw_lines(lines: list[str], *, script: bool) -> list[str]:
    """Color raw Log lines without changing their text: fences, headings or comments, diffs, and status words."""
    diff = any(ln.startswith(("diff --git ", "@@ ")) for ln in lines)
    fence = ""
    out: list[str] = []
    for line in lines:
        stripped = line.lstrip()
        if fence:
            closing = bool(stripped) and set(stripped) == {fence[0]} and len(stripped) >= len(fence)
            style = "key" if closing else "code"
            fence = "" if closing else fence
        else:
            m_fence = None if script else _MD_FENCE_RE.match(stripped)
            fence = m_fence.group(1) if m_fence else ""
            style = "key" if m_fence else _raw_line_style(line, script=script, diff=diff)
        out.append(_md_style(line, style) if style else line)
    return out
