def count_tokens(data: bytes) -> dict[str, int | bool]:
    text = data.decode("utf-8", "replace")
    chars = len(text)
    lines = text.count("\n") + (1 if text and not text.endswith("\n") else 0)
    gpt = math.ceil(chars / 4)
    return {
        "bytes": len(data),
        "chars": chars,
        "lines": lines,
        "claude": math.ceil(chars / 3.5),
        "gpt": gpt,
        "gpt_exact": False,
        "gemini": math.ceil(chars / 4),
    }


def _human_size(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    if num_bytes < 1024 * 1024 * 1024:
        return f"{num_bytes / (1024 * 1024):.1f} MB"
    return f"{num_bytes / (1024 * 1024 * 1024):.1f} GB"


def _human_tok(n: int) -> str:
    if n < 1000:
        return f"{n}"
    if n < 1_000_000:
        return f"{n / 1000:.1f}k"
    return f"{n / 1_000_000:.1f}M"


def _human_chars(num_chars: int, *, short: bool = False) -> str:
    n = max(0, int(num_chars))
    if short:
        return f"{_human_tok(n)} ch"
    if n < 1000:
        return f"{n} char{'s' if n != 1 else ''}"
    return f"{_human_tok(n)} chars"


def format_stats(data: bytes) -> str:
    s = count_tokens(data)
    sz = _human_chars(int(s["chars"]))
    lo = min(int(s["gpt"]), int(s["claude"]))
    hi = max(int(s["gpt"]), int(s["claude"]))
    tok_str = f"~{_human_tok(lo)}–{_human_tok(hi)} tokens" if lo != hi else f"~{_human_tok(lo)} tokens"
    return f"{sz} · {tok_str}"


def _stats_text(data: bytes) -> str | None:
    enabled, _ = get_setting("token_stats")
    if enabled == "false":
        return None
    try:
        return format_stats(data)
    except Exception:
        return None


def stats_line(path: Path) -> str | None:
    try:
        data = path.read_bytes()
    except OSError:
        return None
    return _stats_text(data)


ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
CR_LINE_RE = re.compile(r"^[^\n]*\r(?!\n)", re.MULTILINE)
SGR_RE = re.compile(r"\x1b\[[0-9;]*m")
_NON_SGR_RE = re.compile(r"\x1b\[(?![0-9;]*m)[0-9;?]*[A-Za-z]")


_KV_LINE_RE = re.compile(r"^([A-Za-z][A-Za-z0-9_-]*:)\s+(.*\S.*)$")
# Theme roles (THEME_PALETTE in ui_layout.py) of card titles, operation and bundle tags, and token grades.
_TITLE_ROLES = {
    "START SESSION": "accent",
    "START STEP": "warn",
    "END STEP": "ok",
    "SYNTAX ERROR": "err",
    "NOT RUN": "err",
    "SESSION COMPLETED": "warn",
    "END SESSION": "ok",
}
_KEY_COLOR = "\x1b[2m"
_TAG_ROLES = {"read": "sys", "write": "warn", "exec": "err", "git": "accent", "python": "ok"}
_BUNDLE_TAG_ROLES = {
    "total": "text",
    "system": "sys",
    "user": "usr",
    "session": "muted",
    "header": "muted",
    "bundle": "accent",
    "group": "accent",
    "rule": "sys",
    "rules": "sys",
    "cmd": _TAG_ROLES["exec"],
    "file": _TAG_ROLES["read"],
    "prompt": "warn",
    "section": "ok",
    "text": "ok",
    "body": "ok",
}
_ANSI_RESET = "\x1b[0m"
_STATS_TOK_LOW_MAX = 10_000
_STATS_TOK_MID_MAX = 50_000


def _block_colors(title: str, has_exit: bool = False) -> tuple[str, str]:
    """Bold title and regular border SGR of an inline card from its title role (err for a failed END STEP)."""
    clean_title = title.strip()
    role = "err" if clean_title == "END STEP" and has_exit else _TITLE_ROLES.get(clean_title, "accent")
    return theme_style(role, bold=True), theme_style(role)


def _supports_utf8(stream=None) -> bool:
    target = stream if stream is not None else sys.stdout
    enc = getattr(target, "encoding", None)
    if not enc:
        enc = sys.getdefaultencoding()
    return "utf" in str(enc).lower()


def _use_color(stream=None) -> bool:
    if os.environ.get("NO_COLOR", "") != "":
        return False
    if os.environ.get("TERM", "") == "dumb":
        return False
    target = stream if stream is not None else sys.stdout
    try:
        return bool(target.isatty())
    except Exception:
        return False


def _align_kv_lines(lines: list[str]) -> list[str]:
    out = list(lines)
    i = 0
    n = len(out)
    while i < n:
        m = _KV_LINE_RE.match(out[i])
        if not m:
            i += 1
            continue
        j = i
        entries: list[tuple[str, str, list[str]]] = []
        while j < n:
            mj = _KV_LINE_RE.match(out[j])
            if not mj:
                break
            k = mj.group(1)
            v = mj.group(2).lstrip()
            m_pfx = re.match(r"^[A-Za-z][A-Za-z0-9_-]*:\s+", out[j])
            conts: list[str] = []
            j += 1
            if m_pfx and v:
                indent = " " * len(m_pfx.group(0))
                while (
                    j < n
                    and "\x1b[" not in out[j]
                    and out[j].startswith(indent)
                    and len(out[j]) > len(indent)
                    and not out[j][len(indent)].isspace()
                    and not _KV_LINE_RE.match(out[j])
                ):
                    conts.append(out[j][len(indent) :])
                    j += 1
            entries.append((k, v, conts))
        if len(entries) >= 2:
            key_w = max(len(k) for k, _, _ in entries)
            cont_indent = " " * (key_w + 1)
            rebuilt: list[str] = []
            for k, v, conts in entries:
                rebuilt.append(f"{k.ljust(key_w)} {v}")
                for c_val in conts:
                    rebuilt.append(f"{cont_indent}{c_val}")
            out[i:j] = rebuilt
        i = j
    return out


def _is_same_cwd(wdir_val: str) -> bool:
    wdir_part = re.split(r"\s*\(cd ->", wdir_val, maxsplit=1)[0].strip()
    if not wdir_part:
        return False
    try:
        return Path(wdir_part).resolve() == Path(os.getcwd()).resolve()
    except OSError:
        return os.path.abspath(wdir_part) == os.path.abspath(os.getcwd())


def _is_same_cwd_parts(val: str, cont_vals: list[str] | None = None) -> bool:
    if not cont_vals:
        return _is_same_cwd(val)
    if _is_same_cwd(val + "".join(cont_vals)):
        return True
    return _is_same_cwd(" ".join([val, *cont_vals]))


_STATS_TOK_NUM_PAT = r"\d(?:\n?\d)*(?:\n?\.\n?\d(?:\n?\d)*)?(?:\n?[kKmM])?"
_STATS_TOK_SPAN_RE = re.compile(
    rf"(?<![A-Za-z0-9_])~\n?(?P<lo>{_STATS_TOK_NUM_PAT})"
    rf"(?:\n?[–-]\n?(?P<hi>{_STATS_TOK_NUM_PAT}))?"
    rf"[ \n]+t\n?o\n?k\n?e\n?n\n?s(?![A-Za-z0-9_])"
)


def _parse_stats_tok_estimate(raw_label: str) -> int:
    clean = raw_label.replace("\n", "")
    suffix = clean[-1] if clean and clean[-1] in "kKmM" else ""
    num_str = clean[:-1] if suffix else clean
    mult = 1_000 if suffix in ("k", "K") else (1_000_000 if suffix in ("m", "M") else 1)
    if mult == 1 and "." not in num_str:
        return int(num_str)
    return round(float(num_str) * mult)


def _stats_token_color(parsed_hi: int) -> str:
    if parsed_hi <= _STATS_TOK_LOW_MAX:
        return theme_style("ok", bold=True)
    return theme_style("warn" if parsed_hi <= _STATS_TOK_MID_MAX else "err", bold=True)


def _colorize_stats_segments(segments: list[str]) -> list[str]:
    if not segments:
        return []
    joined = "\n".join(segments)
    m = _STATS_TOK_SPAN_RE.search(joined)
    if not m:
        return list(segments)
    hi_label = m.group("hi") or m.group("lo")
    tok_sgr = _stats_token_color(_parse_stats_tok_estimate(hi_label))
    span_start, span_end = m.span()
    styled: list[str] = []
    seg_start = 0
    for seg in segments:
        seg_end = seg_start + len(seg)
        ov_start = max(span_start, seg_start) - seg_start
        ov_end = min(span_end, seg_end) - seg_start
        if ov_start < ov_end:
            styled.append(
                f"{seg[:ov_start]}{tok_sgr}{seg[ov_start:ov_end]}{_ANSI_RESET}{seg[ov_end:]}"
            )
        else:
            styled.append(seg)
        seg_start = seg_end + 1
    return styled


def _kv_line_colors(
    key: str, spaces: str, val: str, *, bright: bool = False, cont_vals: list[str] | None = None
) -> tuple[str, str]:
    if not _use_color():
        return f"{key}{spaces}{val}", ""
    hi, warn, err = (theme_style(role, bold=True) for role in ("accent", "warn", "err"))
    if bright:
        if key == "Workdir:" and not _is_same_cwd_parts(val, cont_vals):
            return f"{key}{spaces}{hi}{val}{_ANSI_RESET}", hi
        if key == "Exit:" and val.strip() != "0":
            return f"{key}{spaces}{err}{val}{_ANSI_RESET}", err
        if key == "Error:":
            return f"{key}{spaces}{err}{val}{_ANSI_RESET}", err
        return f"{key}{spaces}{val}", ""
    if key == "Workdir:":
        if _is_same_cwd_parts(val, cont_vals):
            return f"{_KEY_COLOR}{key}{spaces}{val}{_ANSI_RESET}", _KEY_COLOR
        return f"{_KEY_COLOR}{key}{_ANSI_RESET}{spaces}{hi}{val}{_ANSI_RESET}", hi
    if key == "Sandbox:" and val.strip() == "off":
        return f"{_KEY_COLOR}{key}{spaces}{val}{_ANSI_RESET}", _KEY_COLOR
    if key == "Exit:" and val.strip() != "0":
        return f"{_KEY_COLOR}{key}{_ANSI_RESET}{spaces}{err}{val}{_ANSI_RESET}", err
    if key == "Error:":
        return f"{_KEY_COLOR}{key}{_ANSI_RESET}{spaces}{err}{val}{_ANSI_RESET}", err
    if key == "Conflict:":
        return f"{_KEY_COLOR}{key}{_ANSI_RESET}{spaces}{warn}{val}{_ANSI_RESET}", warn
    if key in ("Fix:", "Output:"):
        return f"{_KEY_COLOR}{key}{spaces}{val}{_ANSI_RESET}", _KEY_COLOR
    if key == "Stats:":
        styled_val = _colorize_stats_segments([val, *(cont_vals or [])])[0]
        return f"{_KEY_COLOR}{key}{_ANSI_RESET}{spaces}{styled_val}", ""
    return f"{_KEY_COLOR}{key}{_ANSI_RESET}{spaces}{val}", ""


def _colorize_kv_line(line: str, *, bright: bool = False) -> str:
    if not _use_color():
        return line
    m = re.match(r"^([A-Za-z][A-Za-z0-9_-]*:)(\s+)(.*)$", line)
    if m:
        return _kv_line_colors(m.group(1), m.group(2), m.group(3), bright=bright)[0]
    return line


def _colorize_kv_lines(lines: list[str], *, bright: bool = False) -> list[str]:
    if not _use_color():
        return list(lines)
    out: list[str] = []
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        m = re.match(r"^([A-Za-z][A-Za-z0-9_-]*:)(\s+)(.*)$", line)
        if not m:
            out.append(line)
            i += 1
            continue
        key, spaces, val = m.group(1), m.group(2), m.group(3)
        indent = " " * (len(key) + len(spaces))
        cont_vals: list[str] = []
        j = i + 1
        while (
            j < n
            and "\x1b[" not in lines[j]
            and lines[j].startswith(indent)
            and len(lines[j]) > len(indent)
            and not lines[j][len(indent)].isspace()
        ):
            cont_vals.append(lines[j][len(indent) :])
            j += 1
        colored_head, val_sgr = _kv_line_colors(
            key, spaces, val, bright=bright, cont_vals=cont_vals
        )
        out.append(colored_head)
        if not bright and key == "Stats:" and cont_vals:
            for styled_cont in _colorize_stats_segments([val, *cont_vals])[1:]:
                out.append(f"{indent}{styled_cont}")
        else:
            for c_val in cont_vals:
                out.append(f"{indent}{val_sgr}{c_val}{_ANSI_RESET}" if val_sgr else f"{indent}{c_val}")
        i = j
    return out


def _colorize_python_op_rest(rest: str) -> str:
    py_col, write_col, read_col = (theme_style(_TAG_ROLES[tag]) for tag in ("python", "write", "read"))
    parts: list[str] = []
    pos = 0
    for m in re.finditer(r"\b(writes:|reads:)\s+([^;]+)", rest):
        if m.start() > pos:
            parts.append(f"{py_col}{rest[pos:m.start()]}{_ANSI_RESET}")
        kind, body = m.group(1), m.group(2)
        seg_col = read_col if kind == "reads:" else write_col
        parts.append(f"{seg_col}{kind} {body}{_ANSI_RESET}")
        pos = m.end()
    if pos < len(rest):
        parts.append(f"{py_col}{rest[pos:]}{_ANSI_RESET}")
    return "".join(parts)

_BOX_TREE_CONT_RE = re.compile(r"^(\s*(?:(?:│\s+|\|\s{2,}))+)(.*\S.*)$")
_OP_TAG_LINE_RE = re.compile(
    r"^(\s*)(\d+\.\s+|(?:(?:│  |\|  |   )*(?:├─|└─|\|-|`-)\s+))?(\[([a-z0-9_-]+)\])(\s+)(.*)$"
)


def _tree_continuation_indent(prefix: str) -> str:
    expanded = _expand_tabs(prefix)
    blanked = re.sub(r"\[[^\]]+\]", lambda m: " " * display_width(m.group(0)), expanded)
    for branch, trunk in (("├─", "│ "), ("|-", "| "), ("└─", "  "), ("`-", "  ")):
        blanked = blanked.replace(branch, trunk)
    return "".join(ch if ch in ("│", "|") else (" " * char_width(ch)) for ch in blanked)


def _style_tree_continuation_indent(indent: str) -> str:
    if "│" not in indent and "|" not in indent:
        return indent
    return re.sub(r"[│|]", lambda m: f"{_KEY_COLOR}{m.group(0)}{_ANSI_RESET}", indent)


def _colorize_operation_lines(lines: list[str]) -> list[str]:
    if not _use_color():
        return lines
    out: list[str] = []
    last_tag = ""
    last_tree_indent: str | None = None
    for line in lines:
        m = _OP_TAG_LINE_RE.match(line)
        if m:
            indent, num_part, tag_br, tag, spaces, rest = m.groups()
            num_str = num_part or ""
            tree_cand = _tree_continuation_indent(f"{indent}{num_str}{tag_br}{spaces}")
            has_trunk = ("│" in tree_cand) or ("|" in tree_cand)
            if num_str and num_str.lstrip().startswith(("│", "|", "├─", "└─", "|-", "`-")):
                num_str = f"{_KEY_COLOR}{num_str}{_ANSI_RESET}"
            if tag in _TAG_ROLES:
                last_tag = tag
                last_tree_indent = tree_cand if has_trunk else ""
                t_col = theme_style(_TAG_ROLES[tag], bold=True)
                if tag == "python":
                    out.append(f"{indent}{num_str}{t_col}{tag_br}{_ANSI_RESET}{spaces}{_colorize_python_op_rest(rest)}")
                else:
                    body_col = theme_style(_TAG_ROLES[tag])
                    out.append(f"{indent}{num_str}{t_col}{tag_br}{_ANSI_RESET}{spaces}{body_col}{rest}{_ANSI_RESET}")
            else:
                last_tag = ""
                last_tree_indent = ""
                out.append(line)
            continue
        cont_pfx = ""
        cont_rest = ""
        if last_tree_indent and line.startswith(last_tree_indent):
            cont_pfx = last_tree_indent
            cont_rest = line[len(last_tree_indent) :]
        elif last_tree_indent is None or last_tree_indent != "":
            m_tc = _BOX_TREE_CONT_RE.match(line)
            if m_tc:
                cont_pfx, cont_rest = m_tc.group(1), m_tc.group(2)
        if cont_pfx:
            styled_pfx = _style_tree_continuation_indent(cont_pfx)
            if last_tag == "python":
                out.append(f"{styled_pfx}{_colorize_python_op_rest(cont_rest)}")
            elif last_tag in _TAG_ROLES:
                body_col = theme_style(_TAG_ROLES[last_tag])
                out.append(f"{styled_pfx}{body_col}{cont_rest}{_ANSI_RESET}" if cont_rest else styled_pfx)
            else:
                out.append(f"{styled_pfx}{cont_rest}")
        elif line.startswith("  ") and not line.lstrip().startswith("[") and not line.rstrip().endswith(":"):
            if last_tag == "python":
                out.append(_colorize_python_op_rest(line))
            elif last_tag in _TAG_ROLES:
                body_col = theme_style(_TAG_ROLES[last_tag])
                out.append(f"{body_col}{line}{_ANSI_RESET}")
            else:
                out.append(line)
        else:
            last_tag = ""
            last_tree_indent = None
            out.append(line)
    return out
def _colorize_warning_lines(lines: list[str]) -> list[str]:
    if not _use_color():
        return lines
    out: list[str] = []
    for line in lines:
        m = re.match(r"^(\s*)(\[[^\]]+\])(\s+)(.*)$", line)
        if m:
            indent, tag_br, spaces, rest = m.groups()
            out.append(f"{indent}{theme_style('warn', bold=True)}{tag_br}{_ANSI_RESET}{spaces}{rest}")
        else:
            out.append(line)
    return out


_TABLE_HEADER_STYLE = "\x1b[1m"


def _color_scope_badge(text: str) -> str:
    """Color a leading sys/usr scope badge of a bundle table label with its same-named theme role."""
    m = SCOPE_BADGE_RE.match(text)
    if not m:
        return text
    return theme_paint(m.group(1), m.group(1), bold=True) + text[m.end(1):]


def _bundle_tag_color(tag: str) -> str:
    role = _BUNDLE_TAG_ROLES.get(tag) or _TAG_ROLES.get(tag)
    return theme_style(role, bold=True) if role else theme_style("accent")


def _colorize_bundle_lines(lines: list[str]) -> list[str]:
    if not _use_color():
        return lines
    out: list[str] = []
    tree_re = re.compile(r"^((?:│  |\|  |   )*(?:├─ |└─ |\|- |`- ))(.*)$")
    tab_re = re.compile(
        r"^(\s*)(\d+\s)?(\s*\S+%\s+\S+\s+\S+\s+" + TABLE_TIME_COL_PATTERN + r")(\[([a-z0-9_-]+)\])(\s+)(.*)$"
    )
    hdr_re = re.compile(
        r"^(\s{2})((?:#\s+|\s+)%\s+CHARS\s+" + re.escape(TABLE_TOKENS_HEADER) + r"\s+(?:TIME\s+)?KIND\s+SOURCE)\s*$"
    )
    heavy_colors = {level: theme_style(level, bold=True) for level in ("warn", "accent")}
    last_tree_indent: str | None = None
    for line in lines:
        m_hdr = hdr_re.match(line)
        if m_hdr:
            last_tree_indent = ""
            out.append(f"{m_hdr.group(1)}{_TABLE_HEADER_STYLE}{m_hdr.group(2)}{_ANSI_RESET}")
            continue
        m_tab = tab_re.match(line)
        if m_tab:
            lead_sp, row_num_part, metrics_prefix, tag_br, tag, spaces, rest = m_tab.groups()
            cols_w = display_width(f"{lead_sp}{row_num_part or ''}{metrics_prefix}{tag_br}{spaces}")
            num_col_s = f"{lead_sp}{_KEY_COLOR}{row_num_part}{_ANSI_RESET}" if row_num_part else lead_sp
            level = bundle_row_heavy_level(line)
            if level in heavy_colors:
                metrics_prefix = f"{heavy_colors[level]}{metrics_prefix}{_ANSI_RESET}"
            t_col = _bundle_tag_color(tag)
            m_tree = tree_re.match(rest)
            if m_tree:
                tree_cont = _tree_continuation_indent(m_tree.group(1))
                last_tree_indent = ((" " * cols_w) + tree_cont) if ("│" in tree_cont or "|" in tree_cont) else ""
                rest = f"{_KEY_COLOR}{m_tree.group(1)}{_ANSI_RESET}{_color_scope_badge(m_tree.group(2))}"
            else:
                last_tree_indent = ""
                rest = _color_scope_badge(rest)
            out.append(f"{num_col_s}{metrics_prefix}{t_col}{tag_br}{_ANSI_RESET}{spaces}{rest}")
            continue
        m = re.match(r"^(\s*)(\d+\.\s+)?(\[([a-z0-9_-]+)\])(\s+)(.*)$", line)
        if m:
            indent, num_part, tag_br, tag, spaces, rest = m.groups()
            num_str = num_part or ""
            cols_w = display_width(f"{indent}{num_str}{tag_br}{spaces}")
            t_col = _bundle_tag_color(tag)
            m_tree = tree_re.match(rest)
            if m_tree:
                tree_cont = _tree_continuation_indent(m_tree.group(1))
                last_tree_indent = ((" " * cols_w) + tree_cont) if ("│" in tree_cont or "|" in tree_cont) else ""
                rest = f"{_KEY_COLOR}{m_tree.group(1)}{_ANSI_RESET}{m_tree.group(2)}"
            else:
                last_tree_indent = ""
            out.append(f"{indent}{num_str}{t_col}{tag_br}{_ANSI_RESET}{spaces}{rest}")
            continue
        if last_tree_indent and line.startswith(last_tree_indent):
            cont_rest = line[len(last_tree_indent) :]
            out.append(f"{_style_tree_continuation_indent(last_tree_indent)}{cont_rest}")
            continue
        if last_tree_indent is None or last_tree_indent != "":
            m_tc = _BOX_TREE_CONT_RE.match(line)
            if m_tc:
                out.append(f"{_style_tree_continuation_indent(m_tc.group(1))}{m_tc.group(2)}")
                continue
        if not line.startswith("  "):
            last_tree_indent = None
        out.append(line)
    return out

def char_width(ch: str) -> int:
    if unicodedata.category(ch) in ("Mn", "Me", "Cf", "Cc"):
        return 0
    return 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1


def display_width(text: str) -> int:
    clean = ANSI_RE.sub("", text)
    col = 0
    for ch in clean:
        if ch == "\t":
            col += 8 - (col % 8)
        elif ch in ("\n", "\r"):
            continue
        else:
            col += char_width(ch)
    return col


def _expand_tabs(text: str, tabsize: int = 8) -> str:
    if "\t" not in text:
        return text
    out: list[str] = []
    col = 0
    pos = 0
    n = len(text)
    while pos < n:
        m_ansi = ANSI_RE.match(text, pos)
        if m_ansi:
            out.append(m_ansi.group(0))
            pos = m_ansi.end()
            continue
        ch = text[pos]
        if ch == "\t":
            spaces = tabsize - (col % tabsize)
            out.append(" " * spaces)
            col += spaces
        elif ch in ("\n", "\r"):
            out.append(ch)
            col = 0
        else:
            out.append(ch)
            col += char_width(ch)
        pos += 1
    return "".join(out)


def _term_size() -> tuple[int, int]:
    sz = shutil.get_terminal_size((80, 24))
    cols = max(40, sz.columns if sz.columns > 0 else 80)
    rows = max(6, sz.lines if sz.lines > 0 else 24)
    return cols, rows


def _hr_width() -> int:
    return _term_size()[0]


MAX_CARD_COLS: int | None = None
RULE_COLS = 48
STEP_CARD_TITLES = ("START STEP", "END STEP")
SECTION_PREVIEW_LINES = 6
STEP_PROMPT_FILE = "prompt.md"
STEP_RESULT_KINDS = ("END STEP", "NOT RUN", "SYNTAX ERROR")
# Step-result cards built from caller detail lines that still preview <step>/prompt.md.
PROMPT_DETAIL_KINDS = ("NOT RUN", "SYNTAX ERROR")
STEP_PLAN_FILE = "plan.md"
STEP_REPLY_RAW_FILE = "reply.raw"
STEP_OUT_ANSI_FILE = "out.ansi"


def card_cols(term_cols: int | None = None) -> int:
    cols = term_cols if term_cols is not None else _hr_width()
    if MAX_CARD_COLS is None:
        return max(1, cols)
    return max(1, min(cols, MAX_CARD_COLS))


def rule_cols(term_cols: int | None = None) -> int:
    cols = term_cols if term_cols is not None else _hr_width()
    return max(1, min(cols, RULE_COLS))


def card_content_cols(term_cols: int | None = None, *, full: bool | None = None) -> int:
    """Wrap width of inline card rows: card_cols minus the left bar (and the right border in full-frame mode)."""
    frame_full = card_frame_full() if full is None else full
    return max(1, card_cols(term_cols) - (4 if frame_full else 2))


def _term_rows() -> int:
    return _term_size()[1]


def _format_top_rule(
    title: str,
    width: int,
    title_color: str | None = None,
    border_color: str | None = None,
    closed: bool = False,
) -> str:
    clean_title = title.strip()
    hdr = clean_title
    right_len = max(1, width - 5 - display_width(hdr)) if closed else max(4, width - 4 - display_width(hdr))
    if _supports_utf8():
        left = "╭─ "
        fill = "─" * right_len + ("╮" if closed else "")
    else:
        left = "+- "
        fill = "-" * right_len + ("+" if closed else "")
    if _use_color():
        default_t, default_b = _block_colors(clean_title)
        t_col = title_color or default_t
        b_col = border_color or default_b
        return f"{b_col}{left}{_ANSI_RESET}{t_col}{hdr}{_ANSI_RESET} {b_col}{fill}{_ANSI_RESET}"
    return f"{left}{hdr} {fill}"


def _format_bottom_rule(width: int, border_color: str | None = None, closed: bool | None = None) -> str:
    """Bottom rule of an inline card; closed (default: card_frame=full) adds the right corner."""
    is_closed = card_frame_full() if closed is None else closed
    if is_closed:
        dash_len = max(1, width - 2)
        rule = f"╰{'─' * dash_len}╯" if _supports_utf8() else f"+{'-' * dash_len}+"
    else:
        dash_len = max(3, width - 1)
        rule = f"╰{'─' * dash_len}" if _supports_utf8() else f"+{'-' * dash_len}"
    if _use_color():
        b_col = border_color or theme_style("accent")
        return f"{b_col}{rule}{_ANSI_RESET}"
    return rule


def _prefix_block_line(line: str, border_color: str | None = None) -> str:
    bar = "│" if _supports_utf8() else "|"
    if _use_color():
        b_col = border_color or theme_style("accent")
        bar_str = f"{b_col}{bar}{_ANSI_RESET}"
        return f"{bar_str} {line}" if line else bar_str
    return f"{bar} {line}" if line else bar


def _close_block_row(row: str, width: int, border_color: str | None = None) -> str:
    """Pads a left-barred card row to `width` display columns and appends the right border."""
    pad = " " * max(0, width - 1 - display_width(row))
    bar = "│" if _supports_utf8() else "|"
    if _use_color():
        b_col = border_color or theme_style("accent")
        return f"{row}{_ANSI_RESET}{pad}{b_col}{bar}{_ANSI_RESET}"
    return f"{row}{pad}{bar}"


_BOX_TAG_ITEM_RE = re.compile(
    r"^(\s*(?:(?:\S+%\s+\S+\s+ch\s+~\S+\s+tok\s+)"
    r"|(?:(?:\d+\s+)?\s*\d+(?:\.\d+)?%\s+\S+\s+\S+\s+" + TABLE_TIME_COL_PATTERN + r"))?"
    r"(?:\d+\.\s+)?"
    r"(?:(?:│  |\|  |   )*(?:├─|└─|\|-|`-)\s+)?\[[^\]]+\]\s+"
    r"(?:(?:│  |\|  |   )*(?:├─ |└─ |\|- |`- ))?(?:\d+\.\s+)?)(.*)$"
)
_BOX_TREE_ITEM_RE = re.compile(
    r"^(\s*(?:(?:│  |\|  |   )*(?:├─ |└─ |\|- |`- )|\d+\.\s+|[-*•]\s+))(.*)$"
)
_BOX_PROMPT_ARROW_RE = re.compile(r"^(->\s+)(.*)$")
_BOX_WS_INDENT_RE = re.compile(r"^(\s+)(.*\S.*)$")


def _detect_box_hanging_indent(plain: str, max_width: int) -> tuple[int, str]:
    m_kv = _KV_LINE_RE.match(plain)
    if m_kv:
        m_prefix = re.match(r"^([A-Za-z][A-Za-z0-9_-]*:\s+)(.*)$", plain)
        if m_prefix:
            pfx = m_prefix.group(1)
            indent_w = display_width(pfx)
            sub = (" " * indent_w) if (max_width - indent_w >= 8) else "  "
            return len(pfx), sub
    m_pr = _BOX_PROMPT_ARROW_RE.match(plain)
    if m_pr:
        pfx = m_pr.group(1)
        indent_w = display_width(pfx)
        sub = (" " * indent_w) if (max_width - indent_w >= 8) else "  "
        return len(pfx), sub
    lead_ws = re.match(r"^\s*", plain).group(0)  # type: ignore[union-attr]
    lead_w = display_width(lead_ws)
    for pat in (_BOX_TAG_ITEM_RE, _BOX_TREE_ITEM_RE, _BOX_TREE_CONT_RE):
        m_it = pat.match(plain)
        if m_it:
            pfx = m_it.group(1)
            indent_w = display_width(pfx)
            if max_width - indent_w >= 8:
                return len(pfx), _tree_continuation_indent(pfx)
            if max_width - lead_w >= 8:
                return len(pfx), lead_ws
            return len(pfx), ("  " if max_width >= 10 else "")
    m_ws = _BOX_WS_INDENT_RE.match(plain)
    if m_ws:
        pfx = m_ws.group(1)
        if max_width - lead_w >= 8:
            return len(pfx), pfx
        return len(pfx), ("  " if max_width >= 10 else "")
    return 0, ""


def _split_ansi_prefix(line: str, visible_count: int) -> tuple[str, str, str]:
    if visible_count <= 0:
        return "", line, ""
    pos = 0
    seen = 0
    active_sgr = ""
    n = len(line)
    while pos < n and seen < visible_count:
        m_ansi = ANSI_RE.match(line, pos)
        if m_ansi:
            seq = m_ansi.group(0)
            if seq in ("\x1b[0m", "\x1b[m"):
                active_sgr = ""
            elif seq.endswith("m"):
                active_sgr += seq
            pos = m_ansi.end()
            continue
        seen += 1
        pos += 1
    while pos < n:
        if ANSI_RE.match(line, pos):
            break
        if char_width(line[pos]) == 0:
            pos += 1
            continue
        break
    return line[:pos], line[pos:], active_sgr


def _wrap_box_line(line: str, max_width: int, *, hang: tuple[int, str] | None = None) -> list[str]:
    if "\n" in line or "\r" in line:
        sublines = carry_sgr_lines(line.splitlines() or [""])
        if max_width <= 0:
            return [_expand_tabs(s) for s in sublines]
        out_multi: list[str] = []
        for idx_s, s in enumerate(sublines):
            if hang is None:
                out_multi.extend(_wrap_box_line(s, max_width))
            elif idx_s == 0:
                out_multi.extend(_wrap_box_line(s, max_width, hang=hang))
            elif s:
                cont_plain = ANSI_RE.sub("", hang[1])
                out_multi.extend(_wrap_box_line(hang[1] + s, max_width, hang=(len(cont_plain), hang[1])))
            else:
                out_multi.append("")
        return out_multi
    line = _expand_tabs(line)
    if max_width <= 0 or display_width(line) <= max_width:
        return [line]
    has_sgr = bool(SGR_RE.search(line))
    plain = ANSI_RE.sub("", line)
    if not plain.strip():
        return [line]
    if hang is not None:
        prefix_chars, sub_indent = hang
    else:
        prefix_chars, sub_indent = _detect_box_hanging_indent(plain, max_width)
    prefix_raw, body_raw, active_after_prefix = _split_ansi_prefix(line, prefix_chars)
    prefix_w = display_width(prefix_raw)
    if prefix_w >= max_width:
        if not prefix_raw.strip():
            prefix_raw = "  " if max_width >= 10 else ""
            sub_indent = prefix_raw
            prefix_w = display_width(prefix_raw)
        else:
            prefix_raw, body_raw, active_after_prefix = "", line, ""
            sub_indent = ""
            prefix_w = 0

    # Parse body_raw into visible char elements: (ch, width, ansi_before, sgr_after)
    elems: list[tuple[str, int, str, str]] = []
    pos = 0
    n = len(body_raw)
    pending_ansi = ""
    cur_sgr = active_after_prefix
    while pos < n:
        m_ansi = ANSI_RE.match(body_raw, pos)
        if m_ansi:
            seq = m_ansi.group(0)
            pending_ansi += seq
            if seq in ("\x1b[0m", "\x1b[m"):
                cur_sgr = ""
            elif seq.endswith("m"):
                cur_sgr += seq
            pos = m_ansi.end()
            continue
        ch = body_raw[pos]
        cw = display_width(ch)
        elems.append((ch, cw, pending_ansi, cur_sgr))
        pending_ansi = ""
        pos += 1
    tail_ansi = pending_ansi

    if not elems:
        return [line]

    # Group elements into whitespace runs and non-whitespace words
    tokens: list[tuple[bool, list[tuple[str, int, str, str]]]] = []
    cur_tok: list[tuple[str, int, str, str]] = []
    cur_is_ws: bool | None = None
    for el in elems:
        el_ws = el[0].isspace()
        if cur_is_ws is None or el_ws == cur_is_ws:
            cur_tok.append(el)
            cur_is_ws = el_ws
        else:
            tokens.append((cur_is_ws, cur_tok))
            cur_tok = [el]
            cur_is_ws = el_ws
    if cur_tok and cur_is_ws is not None:
        tokens.append((cur_is_ws, cur_tok))

    first_avail = max(1, max_width - prefix_w)
    cont_avail = max(1, max_width - display_width(sub_indent))
    wrapped_lines: list[tuple[list[tuple[str, int, str, str]], str]] = []
    cur_line: list[tuple[str, int, str, str]] = []
    cur_w = 0
    cur_avail = first_avail
    line_start_sgr = active_after_prefix

    def _flush_line(next_start_sgr: str) -> None:
        nonlocal cur_line, cur_w, cur_avail, line_start_sgr
        while cur_line and cur_line[-1][0].isspace():
            cur_line.pop()
        wrapped_lines.append((cur_line, line_start_sgr))
        cur_line = []
        cur_w = 0
        cur_avail = cont_avail
        line_start_sgr = next_start_sgr

    for is_ws, tok in tokens:
        tok_w = sum(e[1] for e in tok)
        if is_ws:
            if not cur_line:
                line_start_sgr = tok[-1][3]
                continue
            if cur_w + tok_w <= cur_avail:
                cur_line.extend(tok)
                cur_w += tok_w
            else:
                _flush_line(tok[-1][3])
            continue

        if cur_w + tok_w <= cur_avail:
            cur_line.extend(tok)
            cur_w += tok_w
        elif cur_line and tok_w <= cont_avail:
            prev_sgr = cur_line[-1][3]
            _flush_line(prev_sgr)
            cur_line.extend(tok)
            cur_w = tok_w
        else:
            for el in tok:
                if cur_line and cur_w + el[1] > cur_avail:
                    prev_sgr = cur_line[-1][3]
                    _flush_line(prev_sgr)
                cur_line.append(el)
                cur_w += el[1]

    if cur_line or not wrapped_lines:
        wrapped_lines.append((cur_line, line_start_sgr))

    cont_indent = (
        _style_tree_continuation_indent(sub_indent)
        if (has_sgr and "\x1b[" not in sub_indent)
        else sub_indent
    )
    out: list[str] = []
    last_idx = len(wrapped_lines) - 1
    for idx, (l_elems, start_sgr) in enumerate(wrapped_lines):
        body_str = "".join(e[2] + e[0] for e in l_elems)
        if idx == 0:
            row = prefix_raw + body_str
            end_sgr = l_elems[-1][3] if l_elems else active_after_prefix
        else:
            reopen = ""
            if start_sgr:
                first_ansi = l_elems[0][2] if l_elems else ""
                if not (first_ansi.startswith("\x1b[0m") or first_ansi.startswith("\x1b[m")):
                    reopen = start_sgr
            row = cont_indent + reopen + body_str
            end_sgr = l_elems[-1][3] if l_elems else start_sgr
        if idx == last_idx:
            row += tail_ansi
        elif end_sgr:
            row += _ANSI_RESET
        out.append(row)
    return out


_SECTION_HDR_RE = re.compile(
    r"^(?:(?:Reasoning|Script|Output|Prompt)(?: \(.*\))?:|Safety warnings(?: \(\d+\))?:|Analyzer:|Bundle warnings(?: \(\d+\))?:|Parts(?: \(\d+\))?:)$"
)


def _format_more_hint_row(hidden_count: int, indent: str = "  ", border_color: str | None = None) -> str:
    hint = f"{indent}... +{hidden_count} more"
    if _use_color():
        hint = f"{_KEY_COLOR}{hint}{_ANSI_RESET}"
    return _prefix_block_line(hint, border_color=border_color)


def _clamp_body_rows(
    body_rows: list[str],
    max_body_rows: int,
    border_color: str | None = None,
) -> list[str]:
    if max_body_rows <= 0:
        return []
    if len(body_rows) <= max_body_rows:
        return body_rows

    sep_row = _prefix_block_line("", border_color=border_color)
    groups: list[list[str]] = []
    cur: list[str] = []
    for row in body_rows:
        plain = ANSI_RE.sub("", row)
        content_part = plain[2:] if plain.startswith(("│ ", "| ")) else ("" if plain.strip() in ("│", "|") else plain)
        if not content_part.strip():
            if cur:
                groups.append(cur)
                cur = []
            continue
        if cur and _SECTION_HDR_RE.match(content_part.strip()):
            groups.append(cur)
            cur = [row]
            continue
        cur.append(row)
    if cur:
        groups.append(cur)

    if not groups:
        return [sep_row]

    n_seps = len(groups) - 1
    if max_body_rows <= n_seps + 1:
        kept = max(0, max_body_rows - 1)
        hidden = len(body_rows) - kept
        return [*body_rows[:kept], _format_more_hint_row(hidden, indent="", border_color=border_color)]

    avail = max_body_rows - n_seps
    n_groups = len(groups)
    alloc = [0] * n_groups
    if n_groups == 1:
        alloc[0] = min(len(groups[0]), avail)
    else:
        alloc[0] = min(len(groups[0]), max(2, avail // 2))
        for idx in range(1, n_groups):
            alloc[idx] = min(len(groups[idx]), 2)
        while sum(alloc) > avail:
            trimmed = False
            for idx in range(n_groups - 1, -1, -1):
                floor = 1 if idx == 0 else 0
                if alloc[idx] > floor:
                    alloc[idx] -= 1
                    trimmed = True
                    if sum(alloc) <= avail:
                        break
            if not trimmed:
                break
        rem = avail - sum(alloc)
        if rem > 0:
            for idx in range(n_groups):
                if rem <= 0:
                    break
                if len(groups[idx]) <= 5 and alloc[idx] < len(groups[idx]):
                    add = min(rem, len(groups[idx]) - alloc[idx])
                    alloc[idx] += add
                    rem -= add
            for idx in range(n_groups):
                if rem <= 0:
                    break
                if alloc[idx] < len(groups[idx]):
                    add = min(rem, len(groups[idx]) - alloc[idx])
                    alloc[idx] += add
                    rem -= add

    out: list[str] = []
    for idx, grp in enumerate(groups):
        take = alloc[idx]
        if take <= 0:
            continue
        if out:
            out.append(sep_row)
        if take >= len(grp):
            out.extend(grp)
        elif take == 1:
            plain_first = ANSI_RE.sub("", grp[0])
            c_first = plain_first[2:] if plain_first.startswith(("│ ", "| ")) else ""
            ind = "  " if c_first.startswith("  ") else ""
            out.append(_format_more_hint_row(len(grp), indent=ind, border_color=border_color))
        else:
            kept = take - 1
            hidden = len(grp) - kept
            plain_hidden = ANSI_RE.sub("", grp[kept])
            c_hidden = plain_hidden[2:] if plain_hidden.startswith(("│ ", "| ")) else ""
            ind = "  " if c_hidden.startswith("  ") else ""
            out.extend(grp[:kept])
            out.append(_format_more_hint_row(hidden, indent=ind, border_color=border_color))

    if len(out) > max_body_rows:
        kept = max(0, max_body_rows - 1)
        hidden = len(body_rows) - kept
        out = [*out[:kept], _format_more_hint_row(hidden, indent="", border_color=border_color)]
    return out


def _render_block(
    title: str,
    content_lines: list[str],
    prompt_line: str | None = None,
    term_cols: int | None = None,
    term_rows: int | None = None,
) -> tuple[str, int, int]:
    clean_title = title.strip()
    cols = card_cols(term_cols)
    rows_limit = term_rows if term_rows is not None else _term_rows()
    if prompt_line is None and term_rows is None:
        rows_limit = max(6, rows_limit - 1)
    full = card_frame_full()
    width = cols if full else rule_cols(term_cols)
    max_content_w = card_content_cols(term_cols, full=full)
    split_content: list[str] = []
    for ln in content_lines:
        if "\n" in ln or "\r" in ln:
            split_content.extend(carry_sgr_lines(ln.splitlines() or [""]))
        else:
            split_content.append(ln)
    expanded_content = [_expand_tabs(ln) for ln in split_content]
    aligned_lines = (
        expanded_content if clean_title in STEP_CARD_TITLES else _align_kv_lines(expanded_content)
    )
    has_exit = any(l.startswith("Exit:") for l in aligned_lines)
    title_color, border_color = _block_colors(clean_title, has_exit=has_exit)
    top = _format_top_rule(title, width, title_color=title_color, border_color=border_color, closed=full)
    bottom = _format_bottom_rule(width, border_color=border_color, closed=full)
    body_rows: list[str] = []
    for colored in _colorize_kv_lines(aligned_lines):
        for wline in _wrap_box_line(colored, max_content_w):
            body_rows.append(_prefix_block_line(wline, border_color=border_color))
    if not body_rows and prompt_line is None:
        body_rows = [_prefix_block_line("", border_color=border_color)]
    cursor_col_offset = 0
    prompt_rows: list[str] = []
    if prompt_line is not None:
        prompt_parts = (
            carry_sgr_lines(prompt_line.splitlines() or [""])
            if ("\n" in prompt_line or "\r" in prompt_line)
            else [prompt_line]
        )
        for ppart in prompt_parts:
            for wprompt in _wrap_box_line(_expand_tabs(ppart), max_content_w):
                prefixed_prompt = _prefix_block_line(wprompt, border_color=border_color)
                prompt_rows.append(prefixed_prompt)
                cursor_col_offset = display_width(prefixed_prompt)
    footer_rows = (1 + (1 if body_rows else 0) + len(prompt_rows)) if prompt_line is not None else 1
    max_body_rows = max(1, rows_limit - 1 - footer_rows)
    if len(body_rows) > max_body_rows:
        body_rows = _clamp_body_rows(body_rows, max_body_rows, border_color=border_color)
    rows: list[str] = list(body_rows)
    if prompt_line is not None:
        if body_rows:
            rows.append(_prefix_block_line("", border_color=border_color))
        rows.extend(prompt_rows)
    if full:
        rows = [_close_block_row(row, width, border_color=border_color) for row in rows]
    box = "\n".join([top, *rows, bottom])
    return box, width, cursor_col_offset


def _last_nonempty_line(path: Path, skip_prefixes: tuple[str, ...], max_len: int) -> str:
    try:
        if not path.is_file():
            return ""
        raw = path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return ""
    for line in reversed(raw.splitlines()):
        s = line.strip()
        if not s:
            continue
        if skip_prefixes and any(s.startswith(p) for p in skip_prefixes):
            continue
        if display_width(s) > max_len:
            budget = max(1, max_len - 3)
            acc: list[str] = []
            cur_w = 0
            for ch in s:
                cw = display_width(ch)
                if cur_w + cw > budget:
                    break
                acc.append(ch)
                cur_w += cw
            return "".join(acc).rstrip() + "..."
        return s
    return ""


_GENERIC_TAIL_RE = re.compile(r"^(?:FAILED\b|OK\b|Ran \d+ test|-{5,}$|={5,}$|make: |Error: Process completed)")
_TB_FRAME_RE = re.compile(r'^\s+File "([^"]+)", line (\d+)')
_ASSERT_MISSING_RE = re.compile(r"AssertionError: (['\"])(.+?)\1 not found in\s*(.*)$")


def _extract_haystack_candidates(haystack_raw: str) -> list[str]:
    text = haystack_raw.strip()
    if not text:
        return []
    try:
        val = ast.literal_eval(text)
        if isinstance(val, str):
            text = val
        elif isinstance(val, (list, tuple, set)):
            out: list[str] = []
            for item in val:
                s = str(item).strip()
                if s:
                    out.extend(ln.strip() for ln in s.splitlines() if ln.strip())
            return out
    except Exception:
        if len(text) >= 2 and text[0] == text[-1] and text[0] in ("'", '"'):
            text = text[1:-1]
        text = text.replace("\\n", "\n").replace("\\t", "\t")
    return [ln.strip() for ln in text.splitlines() if ln.strip()]


def _traceback_root_cause(raw: str) -> str:
    """Summarize the last Traceback in captured output as `Exc: msg (file:line)`."""
    lines = raw.splitlines()
    tb_idx = -1
    for i, ln in enumerate(lines):
        if ln.startswith("Traceback (most recent call last):"):
            tb_idx = i
    if tb_idx == -1:
        return ""
    loc = ""
    exc_line = ""
    exc_idx = -1
    for offset, ln in enumerate(lines[tb_idx + 1 :], start=tb_idx + 1):
        m = _TB_FRAME_RE.match(ln)
        if m:
            loc = f"{Path(m.group(1)).name}:{m.group(2)}"
            continue
        if ln.startswith((" ", "\t")) or not ln.strip():
            continue
        exc_line = ln.strip()
        exc_idx = offset
        break
    if not exc_line:
        return ""
    summary = f"{exc_line} ({loc})" if loc else exc_line
    m_miss = _ASSERT_MISSING_RE.search(exc_line)
    if m_miss:
        needle = m_miss.group(2)
        haystack_tail = [m_miss.group(3)] if m_miss.group(3) else []
        if exc_idx != -1:
            for extra_ln in lines[exc_idx + 1 :]:
                s_extra = extra_ln.strip()
                if not s_extra or _GENERIC_TAIL_RE.match(s_extra) or s_extra.startswith("["):
                    break
                haystack_tail.append(s_extra)
        pool = [ln.strip() for ln in lines[:tb_idx] if ln.strip()]
        for cand in _extract_haystack_candidates("\n".join(haystack_tail)):
            if cand and cand not in pool:
                pool.append(cand)
        close = difflib.get_close_matches(needle, pool, n=1, cutoff=0.6)
        if close:
            summary += f"; closest: {close[0]}"
    return summary


def _extract_last_error_line(out_path: Path, label: str | None = None, max_width: int | None = None) -> str:
    skip_prefixes: tuple[str, ...] = ()
    if label:
        skip_prefixes = (
            f"[{label}] START",
            f"[{label}] END",
            f"[{label}] STOP --fix",
            f"[{label}] <stdin> line ",
            f"[{label}] Note:",
            f"[{label}] patched ",
            f"[{label}] SECURITY WARNING:",
        )
    content_w = max_width if max_width is not None else max(24, _hr_width() - 2)
    max_len = max(24, 2 * content_w - 8)  # up to two card rows; the card wraps and truncates line 2
    last = _last_nonempty_line(out_path, skip_prefixes, max_len)
    if last and not _GENERIC_TAIL_RE.match(last):
        return last
    try:
        raw = out_path.read_text(encoding="utf-8", errors="replace") if out_path.is_file() else ""
    except OSError:
        raw = ""
    cause = _traceback_root_cause(raw)
    if not cause:
        return last
    if display_width(cause) > max_len:
        budget = max(1, max_len - 3)
        acc: list[str] = []
        cur_w = 0
        for ch in cause:
            cw = char_width(ch)
            if cur_w + cw > budget:
                break
            acc.append(ch)
            cur_w += cw
        cause = "".join(acc).rstrip() + "..."
    return cause


def _format_end_fix_status(label: str, resolved_sdir: Path | None) -> str:
    if "/" not in label:
        return ""
    sess, step = label.split("/", 1)
    base_step = step.split("_", 1)[0]
    try:
        max_attempts = int(get_setting("max_fix_attempts")[0])
    except Exception:
        max_attempts = 2
    used = 0
    if resolved_sdir is not None:
        try:
            used = int(_consecutive_failed_fixes(resolved_sdir, base_step))
        except Exception:
            used = 0
    if used >= max_attempts:
        next_hint = f"; emit a fresh {sess}/{int(base_step) + 1} block instead" if base_step.isdigit() else ""
        return f"STOP --fix ({used}/{max_attempts} failed attempts{next_hint})"
    return f"{prog_name()} --fix {label} ({used}/{max_attempts} failed attempts)"


def _step_failure_lines(
    err_src: Path, rc: int | None, label: str | None, sdir: Path | None, max_width: int | None
) -> list[str]:
    """Exit code, last error line, and --fix attempt status of a failed step (empty on success)."""
    if rc is None or rc == 0:
        return []
    lines = [f"Exit: {rc}"]
    last_err = _extract_last_error_line(err_src, label=label, max_width=max_width)
    if last_err:
        lines.append(f"Error: {last_err}")
    if label:
        fix_status = _format_end_fix_status(label, sdir)
        if fix_status:
            lines.append(f"Fix: {fix_status}")
    return lines


def _build_start_bundle_parts(
    sdir: Path | None,
    bundle_path: Path,
    *,
    details: bool = False,
    max_width: int | None = None,
    plan: dict[str, object] | None = None,
    edited: bool = False,
    totals: bool = True,
    mode: str = "tree",
    scopes: bool = False,
) -> tuple[list[str], list[str]]:
    if plan is None:
        loaded = load_session_bundle_plan(sdir, bundle_path)
        if isinstance(loaded, dict):
            plan = loaded
    if not isinstance(plan, dict):
        return [], []
    max_row_len = max_width if max_width is not None else max(24, _hr_width() - 2)
    breakdown: list[str] = []
    if details:
        part_lines = format_bundle_parts_lines(
            plan, max_width=max_row_len, edited=edited, totals=totals, mode=mode, scopes=scopes
        )
        if part_lines:
            breakdown.extend(_colorize_bundle_lines(part_lines))
    warnings_sec: list[str] = []
    warn_items = format_bundle_warning_items(plan)
    if warn_items:
        whdr = f"Bundle warnings ({len(warn_items)}):"
        warnings_sec.append(f"{theme_style('warn', bold=True)}{whdr}{_ANSI_RESET}" if _use_color() else whdr)
        warnings_sec.extend(_colorize_warning_lines(_wrap_labeled_items(warn_items, max_row_len, indent="  ", max_lines=2)))
    return breakdown, warnings_sec


def _read_bytes(path: Path | None) -> bytes:
    if path is None:
        return b""
    try:
        return path.read_bytes() if path.is_file() else b""
    except OSError:
        return b""


def step_prompt_path(step_file: Path) -> Path | None:
    """<step>/prompt.md for a step output or NOT RUN error file, else None."""
    return step_file.parent / STEP_PROMPT_FILE if step_file.name in ("out", "error") else None


def _key_text(text: str) -> str:
    return f"{_KEY_COLOR}{text}{_ANSI_RESET}" if _use_color() else text


def _section_label(name: str, data: bytes, *, show_stats: bool = True) -> str:
    stats = _stats_text(data) if (data and show_stats) else None
    return f"{name} ({stats}):" if stats else f"{name}:"


def _phase_stats_line(data: bytes, duration_str: str | None, edited: bool) -> str | None:
    items = [x for x in ((_stats_text(data) if data else None), duration_str) if x]
    if items:
        return "Stats: " + " · ".join(items) + (" (edited)" if edited else "")
    return "Stats: (edited)" if edited else None


def _preview_lines(
    text: str,
    max_width: int,
    max_lines: int = SECTION_PREVIEW_LINES,
) -> list[str]:
    avail = max(8, max_width - 2)
    fitted: list[str] = []
    for raw in text.splitlines():
        line = _expand_tabs(raw).rstrip()
        body = line.lstrip(" ")
        if not body:
            continue
        ind = line[: len(line) - len(body)]
        if display_width(ind) >= avail // 2:
            ind = ""
        fitted.append("  " + ind + _truncate_display_width(body, avail - display_width(ind)))
    if max_lines >= 2 and len(fitted) > max_lines:
        kept = max_lines - 1
        hint = _key_text(f"  ... +{len(fitted) - kept} more")
        fitted = [*fitted[:kept], hint]
    return fitted


def _step_output_text(out_path: Path, label: str | None) -> str:
    return _step_output_from_text(_read_bytes(out_path).decode("utf-8", errors="replace"), label)


def clean_terminal_text(text: str, *, keep_sgr: bool = False) -> str:
    """Drop terminal control sequences and carriage-return redraws; keep_sgr keeps SGR color/style codes."""
    cleaned = (_NON_SGR_RE if keep_sgr else ANSI_RE).sub("", text).replace("\r\n", "\n")
    if "\r" in cleaned:
        cleaned = CR_LINE_RE.sub("", cleaned)
    return cleaned


def carry_sgr_lines(lines: list[str]) -> list[str]:
    """Re-open the active SGR style at each line start and reset it at each end so lines render independently."""
    out: list[str] = []
    active = ""
    for line in lines:
        out.append(f"{active}{line}{_ANSI_RESET}" if active or "\x1b[" in line else line)
        for m in SGR_RE.finditer(line):
            params = m.group(0)[2:-1]
            if params.split(";", 1)[0] in ("", "0"):
                active = "" if params in ("", "0") else m.group(0)
            else:
                active += m.group(0)
    return out


def fresh_out_ansi_text(out_path: Path) -> str | None:
    """Raw <step>/out.ansi text while it is not older than <step>/out (an edited out wins)."""
    ansi = out_path.parent / STEP_OUT_ANSI_FILE
    try:
        if ansi.stat().st_mtime_ns < out_path.stat().st_mtime_ns:
            return None
    except OSError:
        return None
    return _read_bytes(ansi).decode("utf-8", errors="replace")


def _step_output_from_text(raw: str, label: str | None, *, keep_sgr: bool = False) -> str:
    """Step output for display: control codes (SGR too unless keep_sgr) and redraws removed, START/END dropped."""
    cleaned = clean_terminal_text(raw, keep_sgr=keep_sgr)
    markers = (f"[{label}] START", f"[{label}] END") if label else ()
    kept = [ln for ln in cleaned.splitlines() if not (markers and ln.strip().startswith(markers))]
    return "\n".join(kept)


def _format_output_operation_lines(
    out_path: Path,
    op_timings: list[dict[str, object]] | None,
    failed_step: int | None,
    width: int,
) -> list[str]:
    out_data = _read_bytes(out_path)
    ops = [op for op in (op_timings or []) if isinstance(op.get("step"), int)]
    if not ops:
        return ["  (no detected operations)" if out_data.strip() else "  (empty)"]
    out_lines = out_data.decode("utf-8", errors="replace").splitlines()
    items: list[tuple[str, str]] = []
    nums: list[int] = []
    for op in ops:
        start, end = op.get("out_line_start"), op.get("out_line_end")
        if isinstance(start, int) and isinstance(end, int) and 1 <= start <= end:
            chunk = "\n".join(out_lines[start - 1 : end]) + "\n"
            parts = [_stats_text(chunk.encode("utf-8"))]
        else:
            parts = ["(no output)"]
        try:
            dur_ms = max(0, int(op.get("duration_ms") or 0))
        except (TypeError, ValueError):
            dur_ms = 0
        parts.append(format_duration(dur_ms / 1000.0))
        text = " · ".join(parts)
        if failed_step is not None and op["step"] == failed_step:
            text += " (failed)"
        items.append((str(op.get("tag") or "exec"), text))
        nums.append(int(op["step"]))
    lines = _wrap_labeled_items(
        items, width, indent="  ", step_nums=nums, num_width=len(f"{max(nums)}."), max_lines=2
    )
    return _colorize_operation_lines(lines)


def _prompt_section_lines(prompt_bytes: bytes, width: int) -> list[str]:
    """Blank separator, `Prompt (<stats>):` label, and text preview; empty when no prompt."""
    if not prompt_bytes.strip():
        return []
    return [
        "",
        _key_text(_section_label("Prompt", prompt_bytes)),
        *_preview_lines(prompt_bytes.decode("utf-8", errors="replace"), width),
    ]


def _build_end_step_lines(
    out_path: Path,
    err_src: Path,
    rc: int | None,
    label: str | None,
    sdir: Path | None,
    edited: bool,
    duration_str: str | None,
    max_width: int | None,
    op_timings: list[dict[str, object]] | None = None,
    failed_step: int | None = None,
) -> list[str]:
    width = max_width if max_width is not None else max(24, card_content_cols())
    out_bytes = _read_bytes(out_path)
    prompt_bytes = _read_bytes(step_prompt_path(err_src))
    stats_ln = _phase_stats_line(out_bytes + prompt_bytes, duration_str, edited)
    lines = format_session_header_lines(
        label=label, sdir=sdir, max_width=width, include_session_headers=True, align=True,
        extra=[*([stats_ln] if stats_ln else []), *_step_failure_lines(err_src, rc, label, sdir, width)],
    )
    has_prompt = bool(prompt_bytes.strip())
    lines.extend(["", _key_text(_section_label("Output", out_bytes, show_stats=has_prompt))])
    lines.extend(_format_output_operation_lines(out_path, op_timings, failed_step, width))
    lines.extend(_prompt_section_lines(prompt_bytes, width))
    return lines


def build_box_body_lines(
    out_path: Path,
    rc: int | None = None,
    stats: str | None = None,
    extra_lines: list[str] | None = None,
    label: str | None = None,
    sdir: Path | None = None,
    edited: bool | None = None,
    error_source: Path | None = None,
    duration_s: float | None = None,
    op_timings: list[dict[str, object]] | None = None,
    failed_step: int | None = None,
    title_kind: str | None = None,
    bundle_details: bool = False,
    max_width: int | None = None,
) -> list[str]:
    err_src = error_source if error_source is not None else out_path
    resolved_sdir = sdir if sdir is not None else _resolve_session_dir(label, err_src)
    is_edited = _is_file_edited(err_src) if edited is None else edited
    is_bundle_box = bool(title_kind and title_kind.strip() == "START SESSION")
    bundle_plan_obj: dict[str, object] | None = None
    if is_bundle_box:
        loaded_plan = load_session_bundle_plan(resolved_sdir, err_src)
        if isinstance(loaded_plan, dict):
            bundle_plan_obj = loaded_plan
    if (duration_s is None or op_timings is None) and err_src.name == "out":
        step_meta = read_step_meta(err_src.parent)
        if duration_s is None and isinstance(step_meta.get("duration_ms"), (int, float)):
            duration_s = float(step_meta["duration_ms"]) / 1000.0
        if op_timings is None and isinstance(step_meta.get("operations"), list):
            op_timings = [x for x in step_meta["operations"] if isinstance(x, dict)]
        if failed_step is None and isinstance(step_meta.get("failed_step"), int):
            failed_step = int(step_meta["failed_step"])
    duration_str = format_duration(duration_s) if duration_s is not None else None
    if extra_lines is None and title_kind is not None and title_kind.strip() == "END STEP":
        return _build_end_step_lines(
            out_path,
            err_src,
            rc,
            label,
            resolved_sdir,
            is_edited,
            duration_str,
            max_width,
            op_timings=op_timings,
            failed_step=failed_step,
        )
    prompt_bytes = b""
    if extra_lines is not None and title_kind is not None and title_kind.strip() in PROMPT_DETAIL_KINDS:
        prompt_bytes = _read_bytes(step_prompt_path(err_src))
        if prompt_bytes.strip():
            stats = _stats_text(_read_bytes(out_path) + prompt_bytes)
        else:
            prompt_bytes = b""
    if extra_lines is not None:
        detail_lines = list(extra_lines)
    else:
        detail_lines = []
        detail_lines.extend(_step_failure_lines(err_src, rc, label, resolved_sdir, max_width))
        detail_lines.append(f"Output: {out_path}")
    if not any(line.startswith("Stats:") for line in detail_lines):
        stats_parts: list[str] = []
        if stats:
            stats_parts.append(stats)
        if duration_str:
            stats_parts.append(duration_str)
        if stats_parts:
            joined_stats = " · ".join(stats_parts)
            if is_bundle_box and isinstance(bundle_plan_obj, dict):
                p_cnt = int(bundle_plan_obj.get("part_count") or 0)
                if p_cnt > 0:
                    joined_stats += f" ({p_cnt} part{'s' if p_cnt != 1 else ''})"
            detail_lines.append(f"Stats: {joined_stats} (edited)" if is_edited else f"Stats: {joined_stats}")
        elif is_edited:
            detail_lines.append("Stats: (edited)")
    has_header = any(line.startswith(("Step:", "Block:", "Session:")) for line in detail_lines)
    if has_header or (label is None and sdir is None):
        base_lines = _align_kv_lines(detail_lines)
    else:
        base_lines = format_session_header_lines(
            label=label, sdir=resolved_sdir, clamp_width=max_width, extra=detail_lines
        )
    if is_bundle_box:
        has_stats_line = any(line.startswith("Stats:") for line in base_lines)
        b_breakdown, b_warnings = _build_start_bundle_parts(
            resolved_sdir,
            err_src,
            details=bundle_details,
            max_width=max_width,
            plan=bundle_plan_obj,
            edited=is_edited,
        )
        out_lines = list(base_lines)
        if b_breakdown:
            if out_lines and not has_stats_line:
                out_lines.append("")
            out_lines.extend(b_breakdown)
        if b_warnings:
            if out_lines:
                out_lines.append("")
            out_lines.extend(b_warnings)
        return out_lines
    if prompt_bytes:
        width = max_width if max_width is not None else max(24, card_content_cols())
        return [*base_lines, *_prompt_section_lines(prompt_bytes, width)]
    return base_lines


def _clipboard_prompt_line(
    title_kind: str, *, allow_repair: bool = False, allow_edit: bool = False, confirm: bool = False
) -> str:
    edit = "/e(dit)" if allow_edit or title_kind.strip() == "START SESSION" else ""
    if confirm:
        question = "Send output to model?" if handoff_tool() else "Copy to clipboard?"
        return f"-> {question} [Y/n] · p(rompt){edit}/i(nfo):"
    if handoff_tool():
        if allow_repair:
            return f"-> Send output to model? [Y/n] · p(rompt){edit}/r(epair)/i(nfo):"
        return f"-> Send output to model? [Y/n] · p(rompt){edit}/i(nfo):"
    if allow_repair:
        return f"-> Copy to clipboard? [Y/n] · p(rompt){edit}/r(epair)/i(nfo):"
    return f"-> Copy to clipboard? [Y/n] · p(rompt){edit}/i(nfo):"


def format_clipboard_box(
    label: str,
    out_path: Path,
    rc: int | None = None,
    stats: str | None = None,
    title_kind: str = "END STEP",
    extra_lines: list[str] | None = None,
    edited: bool | None = None,
    error_source: Path | None = None,
    duration_s: float | None = None,
    op_timings: list[dict[str, object]] | None = None,
    failed_step: int | None = None,
    bundle_details: bool = False,
    sdir: Path | None = None,
    term_cols: int | None = None,
    term_rows: int | None = None,
    *,
    allow_repair: bool = False,
    allow_edit: bool = False,
    confirm: bool = False,
) -> tuple[str, int, int]:
    if term_cols is None or term_rows is None:
        det_cols, det_rows = _term_size()
        if term_cols is None:
            term_cols = det_cols
        if term_rows is None:
            term_rows = det_rows
    body_lines = build_box_body_lines(
        out_path,
        rc=rc,
        stats=stats,
        extra_lines=extra_lines,
        label=label,
        sdir=sdir,
        edited=edited,
        error_source=error_source,
        duration_s=duration_s,
        op_timings=op_timings,
        failed_step=failed_step,
        title_kind=title_kind,
        bundle_details=bundle_details,
        max_width=max(24, card_content_cols(term_cols)),
    )
    prompt_line = _clipboard_prompt_line(
        title_kind, allow_repair=allow_repair, allow_edit=allow_edit, confirm=confirm
    )
    return _render_block(
        title_kind,
        body_lines,
        prompt_line=prompt_line,
        term_cols=term_cols,
        term_rows=term_rows,
    )


def _step_matches_group_item(
    st: dict[str, object],
    tag: str,
    desc: str,
    group_dir: str,
) -> bool:
    if str(st.get("tag") or "") != tag or str(st.get("dir") or "") != group_dir:
        return False
    st_desc = str(st.get("desc") or "")
    if not st_desc or st_desc == desc:
        return True
    if not group_dir:
        return False
    if st_desc.endswith(" " + desc):
        return True
    if tag == "git" and st_desc.startswith("git -C "):
        m_git_c = re.match(r"^git\s+-C\s+[^\s]+\s+(.+)$", st_desc)
        if m_git_c and f"git {m_git_c.group(1)}" == desc:
            return True
    short_ext = (
        st_desc.replace(f"{group_dir}/", "")
        .replace(f'"{group_dir}"', ".")
        .replace(f"'{group_dir}'", ".")
        .replace(group_dir, ".")
    )
    return short_ext == desc

def _match_operation_step_numbers(
    items: list[tuple[str, str]],
    operation_steps: list[dict[str, object]],
    *,
    operation_items: list[dict[str, object]] | None = None,
    group_dir: str | None = None,
    step_cursor: int = 0,
    allow_py_children: bool = False,
) -> tuple[list[int | None], list[bool], int]:
    if operation_items is not None and len(operation_items) == len(items):
        result: list[int | None] = []
        child_flags: list[bool] = []
        idx = step_cursor
        n_steps = len(operation_steps)
        for meta in operation_items:
            raw_step = meta.get("step")
            if not isinstance(raw_step, bool) and isinstance(raw_step, int) and raw_step > 0:
                result.append(raw_step)
                child_flags.append(False)
                if idx < n_steps:
                    idx += 1
            else:
                result.append(None)
                child_flags.append(bool(meta.get("child")) or str(meta.get("kind") or "") == "child")
        return result, child_flags, idx
    if not operation_steps:
        return [None] * len(items), [False] * len(items), step_cursor
    result = []
    child_flags = []
    idx = step_cursor
    n_steps = len(operation_steps)
    has_py_parent = allow_py_children
    for tag, desc in items:
        if idx < n_steps:
            st = operation_steps[idx]
            st_tag = str(st.get("tag") or "")
            st_desc = str(st.get("desc") or "")
            if group_dir is not None:
                matches = _step_matches_group_item(st, tag, desc, group_dir)
            else:
                matches = st_tag == tag and st_desc == desc
            if matches:
                result.append(int(st.get("step") or (idx + 1)))
                child_flags.append(False)
                has_py_parent = tag == "python"
                idx += 1
                continue
        result.append(None)
        is_child = has_py_parent and tag in ("write", "read")
        child_flags.append(is_child)
        if not is_child:
            has_py_parent = False
    return result, child_flags, idx


def _wrap_labeled_items(
    items: list[tuple[str, str]],
    max_width: int,
    indent: str = "  ",
    step_nums: list[int | None] | None = None,
    num_width: int | None = None,
    single_line: bool = False,
    max_lines: int | None = None,
    child_flags: list[bool] | None = None,
) -> list[str]:
    if not items:
        return []
    tag_w = max(len(f"[{k}]") for k, _ in items)
    nums = step_nums if step_nums is not None else [None] * len(items)
    has_nums = num_width is not None or any(n is not None for n in nums)
    if child_flags is not None:
        children = [
            bool(child_flags[i]) and nums[i] is None if i < len(child_flags) else False
            for i in range(len(items))
        ]
    elif step_nums is not None and has_nums:
        children = [n is None for n in nums]
    else:
        children = [False] * len(items)
    if has_nums:
        nw = num_width if num_width is not None else max(len(f"{n}.") for n in nums if n is not None)
    else:
        nw = 0
    utf8_ok = _supports_utf8()
    out: list[str] = []
    for idx, ((k, v), num, is_child) in enumerate(zip(items, nums, children)):
        num_prefix = ""
        sub_marker = ""
        if has_nums:
            if num is not None:
                num_prefix = f"{num}.".rjust(nw) + " "
            else:
                num_prefix = " " * (nw + 1)
        if is_child:
            is_last_sub = idx + 1 >= len(children) or not children[idx + 1]
            if utf8_ok:
                sub_marker = "└─ " if is_last_sub else "├─ "
            else:
                sub_marker = "`- " if is_last_sub else "|- "
        tag = f"[{k}]".ljust(tag_w)
        prefix = f"{indent}{num_prefix}{sub_marker}{tag}  "
        sub_indent = _tree_continuation_indent(prefix) if sub_marker else " " * len(prefix)
        avail = max(12, max_width - len(prefix))
        if single_line:
            out.append(prefix + _truncate_display_width(v, avail))
            continue
        wrapped = textwrap.wrap(v, width=avail, break_long_words=True, break_on_hyphens=False) or [v]
        if max_lines is not None and max_lines > 0 and len(wrapped) > max_lines:
            kept = wrapped[: max_lines - 1]
            tail = " ".join(wrapped[max_lines - 1 :])
            kept.append(_truncate_display_width(tail, avail))
            wrapped = kept
        out.append(prefix + wrapped[0])
        for cont in wrapped[1:]:
            out.append(sub_indent + cont)
    return out


def _group_operations_for_display(
    ops: list[tuple[str, str]],
    op_groups: list[tuple[str, list[tuple[str, str]]]],
    op_steps: list[dict[str, object]],
    op_items: list[dict[str, object]] | None = None,
) -> list[tuple[str | None, list[tuple[str, str]], list[int | None], list[bool]]]:
    flat_items = op_items if (op_items is not None and len(op_items) == len(ops)) else None
    if not op_groups:
        op_nums, op_children, _ = _match_operation_step_numbers(
            ops, op_steps, operation_items=flat_items
        )
        return [(None, list(ops), op_nums, op_children)]
    total_group_items = sum(len(g_items) for _, g_items in op_groups)
    group_items_meta = (
        op_items if (op_items is not None and len(op_items) == total_group_items) else None
    )
    if group_items_meta is not None:
        has_step_subdirs = any(
            bool(it.get("dir")) and not (bool(it.get("child")) or str(it.get("kind") or "") == "child")
            for it in group_items_meta
        )
    elif op_steps:
        has_step_subdirs = any(bool(s.get("dir")) for s in op_steps)
    else:
        has_step_subdirs = any(bool(g_dir) for g_dir, _ in op_groups)
    if not has_step_subdirs:
        op_nums, op_children, _ = _match_operation_step_numbers(
            ops, op_steps, operation_items=flat_items
        )
        return [(None, list(ops), op_nums, op_children)]
    merged: list[tuple[str, list[tuple[str, str]], list[int | None], list[bool]]] = []
    step_cursor = 0
    item_cursor = 0
    for g_dir, g_items in op_groups:
        g_meta = (
            group_items_meta[item_cursor : item_cursor + len(g_items)]
            if group_items_meta is not None
            else None
        )
        item_cursor += len(g_items)
        prev_can_have_children = bool(
            merged
            and merged[-1][1]
            and (merged[-1][1][-1][0] == "python" or merged[-1][3][-1])
        )
        g_nums, g_children, step_cursor = _match_operation_step_numbers(
            g_items,
            op_steps,
            operation_items=g_meta,
            group_dir=g_dir,
            step_cursor=step_cursor,
            allow_py_children=prev_can_have_children,
        )
        for (tag, desc), num, is_child in zip(g_items, g_nums, g_children):
            if is_child and merged:
                parent_dir, parent_items, parent_nums, parent_children = merged[-1]
                disp_desc = f"{g_dir}: {desc}" if (g_dir and g_dir != parent_dir) else desc
                parent_items.append((tag, disp_desc))
                parent_nums.append(None)
                parent_children.append(True)
            elif merged and merged[-1][0] == g_dir:
                merged[-1][1].append((tag, desc))
                merged[-1][2].append(num)
                merged[-1][3].append(is_child)
            else:
                merged.append((g_dir, [(tag, desc)], [num], [is_child]))
    return [(g_dir, items, nums, children) for g_dir, items, nums, children in merged]


def _is_step_meta_file(meta_path: Path) -> bool:
    try:
        data = json.loads(meta_path.read_text(encoding="utf-8", errors="replace"))
        if isinstance(data, dict):
            if "headers" in data or "bundle_plan" in data or "completed" in data:
                return False
            if "duration_ms" in data or "exit_code" in data or "operations" in data or "reasoning" in data or "outcome" in data:
                return True
    except (OSError, ValueError):
        pass
    return False


def _resolve_session_dir(label: str | None = None, path_hint: Path | None = None) -> Path | None:
    if path_hint is not None:
        ancestors = (path_hint.parent, path_hint.parent.parent)
        for anc in ancestors:
            if (anc / "0").is_file():
                return anc
        for anc in ancestors:
            meta_p = anc / "meta.json"
            if meta_p.is_file():
                if _is_step_meta_file(meta_p):
                    continue
                if re.fullmatch(r"\d+(?:_\d+)?", anc.name) and not (anc / "0").is_file():
                    continue
                return anc
    base = default_base_dir()
    if label:
        sess = label.split("/", 1)[0].strip()
        if sess and (base / sess).is_dir():
            return base / sess
    if path_hint is not None:
        for anc in (path_hint.parent, path_hint.parent.parent):
            if re.fullmatch(r"s\d+", anc.name):
                return anc
    if label:
        sess = label.split("/", 1)[0].strip()
        if sess:
            return base / sess
    return None


def _truncate_display_width(value: str, max_val_width: int) -> str:
    clean = re.sub(r"\s+", " ", value.strip())
    if max_val_width <= 0:
        return ""
    if display_width(clean) <= max_val_width:
        return clean
    ellipsis = "…" if _supports_utf8() else "..."
    ell_w = display_width(ellipsis)
    if max_val_width <= ell_w:
        return ellipsis[:max_val_width]
    budget = max_val_width - ell_w
    acc: list[str] = []
    cur_w = 0
    for ch in clean:
        ch_w = display_width(ch)
        if cur_w + ch_w > budget:
            break
        acc.append(ch)
        cur_w += ch_w
    trimmed = "".join(acc).rstrip()
    return f"{trimmed}{ellipsis}"


def format_session_header_lines(
    label: str | None = None,
    sdir: Path | None = None,
    work_dir: Path | str | None = None,
    sandbox_mode: str | None = None,
    cd_dirs: list[str] | None = None,
    max_width: int | None = None,
    clamp_width: int | None = None,
    include_session_headers: bool = True,
    align: bool = True,
    extra: list[str] | None = None,
) -> list[str]:
    resolved_sdir = sdir if sdir is not None else _resolve_session_dir(label)
    hdr_items = parse_bundle_header_items(resolved_sdir, include_transport=False)
    hdr_map = {k.lower(): v for k, v in hdr_items}

    lines: list[str] = []
    if label:
        if "/" in label:
            lines.append(f"Step: {label}")
        else:
            lines.append(f"Step: {label}/0")
    elif resolved_sdir is not None:
        sess = hdr_map.get("session") or resolved_sdir.name
        lines.append(f"Session: {sess}")

    if work_dir is not None and str(work_dir):
        wdir_str = str(work_dir)
    else:
        wdir_str = str(get_work_dir(resolved_sdir).resolve())
    wline = f"Workdir: {wdir_str}" + (f"  (cd -> {', '.join(cd_dirs)})" if cd_dirs else "")
    lines.append(wline)

    sb_val = sandbox_mode if (sandbox_mode is not None and str(sandbox_mode)) else get_sandbox_mode(resolved_sdir)
    norm_sb = normalize_sandbox_mode(sb_val)
    if norm_sb and norm_sb != "off":
        lines.append(f"Sandbox: {format_sandbox_header(sb_val, len(get_session_mounts(resolved_sdir)))}")

    exposed_indices: set[int] = set()
    for raw_k, val in (hdr_items if include_session_headers else []):
        if is_bundle_transport_header(raw_k) or raw_k.lower() in HIDDEN_SESSION_HEADER_KEYS or not val:
            continue
        exposed_indices.add(len(lines))
        lines.append(f"{raw_k}: {val}")

    for ln in (extra or []):
        if ln:
            if "\n" in ln or "\r" in ln:
                lines.extend(carry_sgr_lines(ln.splitlines()))
            else:
                lines.append(ln)
    aligned = _align_kv_lines(lines) if align else list(lines)
    eff_width = max_width if max_width is not None else clamp_width
    if eff_width is None:
        return aligned
    wrapped: list[str] = []
    for line in aligned:
        if display_width(line) <= eff_width:
            wrapped.append(line)
            continue
        parts = _wrap_box_line(line, eff_width)
        if len(parts) > 2:
            _, sub_indent = _detect_box_hanging_indent(line, eff_width)
            indent_w = display_width(sub_indent)
            tail = " ".join(p.strip() for p in parts[1:])
            parts = [parts[0], sub_indent + _truncate_display_width(tail, max(12, eff_width - indent_w))]
        wrapped.extend(parts)
    return wrapped


START_STEP_VIEW_KEYS = "e(dit)/i(nfo)"


def _safety_prompt_suffix(default_yes: bool, conflict: dict[str, object] | None = None) -> str:
    if conflict:
        copy = bool(conflict.get("copy_path"))
        actions = [
            *(["a(ppend)"] if copy else []),
            *(["o(verwrite)"] if conflict.get("allow_overwrite") else []),
            START_STEP_VIEW_KEYS,
        ]
        return f"[{'Y' if copy else 'y'}/n] · {'/'.join(actions)}:"
    return f"[{'Y' if default_yes else 'y'}/n] · {START_STEP_VIEW_KEYS}:"


def _safety_prompt_question(conflict: dict[str, object] | None = None) -> str:
    if not conflict:
        return "Execute this block?"
    if conflict.get("copy_path"):
        return "Copy existing output?"
    return f"Append as {conflict['append_label']}?"


def _format_reasoning_lines(
    reasoning: str,
    max_width: int,
    *,
    max_lines: int | None = SECTION_PREVIEW_LINES,
    header: str = "Reasoning:",
) -> list[str]:
    if not reasoning.strip():
        return []
    hdr = _key_text(header)
    wrapped = render_markdown_lines(reasoning, max(18, max_width))
    if max_lines is not None and max_lines > 0 and len(wrapped) > max_lines:
        kept = max(1, max_lines - 1)
        hidden = len(wrapped) - kept
        hint = f"  ... +{hidden} more"
        if _use_color():
            hint = f"{_KEY_COLOR}{hint}{_ANSI_RESET}"
        wrapped = [*wrapped[:kept], hint]
    return [hdr, *wrapped]


def _resolve_step_reasoning(
    reasoning: str | None = None,
    summary: dict[str, object] | None = None,
    script_path: Path | None = None,
    step_dir: Path | None = None,
) -> str:
    if reasoning and str(reasoning).strip():
        return str(reasoning).strip()
    if summary and isinstance(summary.get("reasoning"), str) and str(summary["reasoning"]).strip():
        return str(summary["reasoning"]).strip()
    target_dir = step_dir if step_dir is not None else (script_path.parent if script_path is not None else None)
    if target_dir is not None:
        meta = read_step_meta(target_dir)
        if isinstance(meta.get("reasoning"), str) and str(meta["reasoning"]).strip():
            return str(meta["reasoning"]).strip()
        plan_md = target_dir / STEP_PLAN_FILE
        if plan_md.is_file():
            try:
                txt = plan_md.read_text(encoding="utf-8", errors="replace").strip()
                if txt:
                    return txt
            except OSError:
                pass
    return ""


def format_safety_box(
    label: str,
    findings: list[dict[str, object]],
    default_yes: bool = False,
    summary: dict[str, object] | None = None,
    note: str = "",
    script_path: Path | None = None,
    edited: bool = False,
    term_cols: int | None = None,
    term_rows: int | None = None,
    reasoning: str | None = None,
    conflict: dict[str, object] | None = None,
) -> tuple[str, int, int]:
    title = " START STEP "
    prompt_line = f"-> {_safety_prompt_question(conflict)} {_safety_prompt_suffix(default_yes, conflict)}"
    if term_cols is None or term_rows is None:
        det_cols, det_rows = _term_size()
        if term_cols is None:
            term_cols = det_cols
        if term_rows is None:
            term_rows = det_rows
    max_row_len = max(24, card_content_cols(term_cols))

    sdir = _resolve_session_dir(label, script_path)
    wdir = str(summary.get("work_dir") or "") if summary else ""
    cd_dirs = list(summary.get("cd_dirs") or []) if summary else []
    sb_mode = str(summary.get("sandbox") or "") if summary else ""
    resolved_reasoning = _resolve_step_reasoning(reasoning, summary=summary, script_path=script_path)
    reasoning_bytes = resolved_reasoning.encode("utf-8") if resolved_reasoning else b""
    script_bytes = _read_bytes(script_path)
    stats_ln = _phase_stats_line(reasoning_bytes + script_bytes, None, edited)
    content_lines: list[str] = format_session_header_lines(
        label=label,
        sdir=sdir,
        work_dir=wdir or None,
        sandbox_mode=sb_mode or None,
        cd_dirs=cd_dirs,
        max_width=max_row_len,
        include_session_headers=True,
        align=True,
        extra=[stats_ln] if stats_ln else None,
    )
    if conflict:
        conflict_line = f"Conflict: {conflict['reason']}; a(ppend) -> {conflict['append_label']}"
        content_lines.insert(1 if content_lines else 0, conflict_line)
    if resolved_reasoning:
        content_lines.append("")
        content_lines.extend(
            _format_reasoning_lines(
                resolved_reasoning, max_row_len, header=_section_label("Reasoning", reasoning_bytes)
            )
        )
    if summary:
        content_lines.extend(
            ["", _key_text(_section_label("Script", script_bytes, show_stats=bool(resolved_reasoning)))]
        )
        ops = list(summary.get("operations") or [])
        op_groups = list(summary.get("operation_groups") or [])
        op_steps = list(summary.get("operation_steps") or [])
        raw_op_items = summary.get("operation_items")
        op_items = (
            [it for it in raw_op_items if isinstance(it, dict)]
            if isinstance(raw_op_items, list)
            else None
        )
        max_step_num = max((int(s.get("step") or 0) for s in op_steps), default=0)
        step_num_w = len(f"{max_step_num}.") if max_step_num > 0 else None
        if ops:
            op_lines: list[str] = []
            for g_dir, g_items, g_nums, g_children in _group_operations_for_display(
                ops, op_groups, op_steps, op_items
            ):
                if g_dir is not None:
                    dir_hdr = g_dir if g_dir else (wdir or ".")
                    op_lines.append(f"  {_truncate_display_width(dir_hdr, max_row_len - 3)}:")
                    item_indent = "    "
                else:
                    item_indent = "  "
                op_lines.extend(
                    _wrap_labeled_items(
                        g_items,
                        max_row_len,
                        indent=item_indent,
                        step_nums=g_nums,
                        num_width=step_num_w,
                        max_lines=2,
                        child_flags=g_children,
                    )
                )
            content_lines.extend(_colorize_operation_lines(op_lines))
        else:
            content_lines.append("  (no detected operations)")

    if findings:
        content_lines.append("")
        warn_hdr = f"Safety warnings ({len(findings)}):"
        content_lines.append(f"{theme_style('warn', bold=True)}{warn_hdr}{_ANSI_RESET}" if _use_color() else warn_hdr)
        warn_items = [(str(f["category"]), str(f["snippet"])) for f in findings]
        warn_lines = _wrap_labeled_items(warn_items, max_row_len, indent="  ", max_lines=2)
        content_lines.extend(_colorize_warning_lines(warn_lines))

    if note.strip():
        content_lines.extend(["", "Analyzer:"])
        for nline in note.strip().splitlines():
            content_lines.extend(
                textwrap.wrap(nline, width=max_row_len - 2, initial_indent="  ", subsequent_indent="  ")
                or [f"  {nline}"]
            )

    if (findings or conflict) and _use_color():
        prompt_line = f"{theme_style('warn', bold=True)}{prompt_line}{_ANSI_RESET}"
    return _render_block(
        title,
        content_lines,
        prompt_line=prompt_line,
        term_cols=term_cols,
        term_rows=term_rows,
    )


def format_info_box(title: str, content_lines: list[str]) -> str:
    box, _, _ = _render_block(title, content_lines)
    return box


def format_prompt_box(
    title: str,
    content_lines: list[str],
    prompt_line: str,
    term_cols: int | None = None,
    term_rows: int | None = None,
) -> tuple[str, int, int]:
    return _render_block(
        title,
        content_lines,
        prompt_line=prompt_line,
        term_cols=term_cols,
        term_rows=term_rows,
    )


def _shorten_home_path(path: Path | str | None) -> str:
    if path is None:
        return ""
    s = str(path)
    if not s:
        return ""
    try:
        home = str(Path.home())
    except Exception:
        home = os.path.expanduser("~")
    if home and home != "~":
        norm_home = home.rstrip("/\\")
        if norm_home:
            if s == norm_home:
                return "~"
            if s.startswith(norm_home + "/") or s.startswith(norm_home + "\\"):
                return "~" + s[len(norm_home) :]
            if os.path.isabs(s) and os.path.isabs(norm_home):
                try:
                    res_home = str(Path(norm_home).resolve()).rstrip("/\\")
                    res_s = str(Path(s).resolve()).rstrip("/\\")
                except Exception:
                    res_home = ""
                    res_s = ""
                if res_home and res_s:
                    if res_s == res_home:
                        return "~"
                    if res_s.startswith(res_home + "/") or res_s.startswith(res_home + "\\"):
                        return "~" + res_s[len(res_home) :]
    return s
