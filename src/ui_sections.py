INPUT_LOG = "Input Log"
OUTPUT_LOG = "Output Log"
BUNDLE_LOG = "Bundle Log"
PANELS = (
    ("Headers", "headers", ("Session Headers", "Step Headers")),
    ("Reasoning", "reasoning", ("Reasoning",)),
    ("Script", "script", ("Script", "Output")),
    (INPUT_LOG, "log", (INPUT_LOG,)),
    (OUTPUT_LOG, "output_log", (OUTPUT_LOG,)),
    ("Prompt", "prompt_panel", ("Prompt",)),
    ("Actions", "actions", ("Actions",)),
)
PANEL_HOTKEYS_HINT = "b/r/s/l/p/a"
FULLSCREEN_PANELS = frozenset({*(name for name, _, _ in PANELS if name != "Actions"), BUNDLE_LOG})
HEADER_SECTIONS = PANELS[0][2]
PARTS_PANEL = "Script"
SECTION_TITLES = {"Script": "Input"}
SECTION_OVERVIEW_ROW_DIVISOR = 3
SPLIT_PANEL_MIN_COLS = 80
_RULE_ACTIVE_STYLE = "\033[1m"
_SESSION_COLUMN_KEYS = frozenset({
    "session", "next-block", "date", "created", "sandbox", "completed", "completed-note",
})
_STEP_COLUMN_KEYS = frozenset({
    "step", "started", "stats", "workdir", "renumbered", "exit", "error", "fix", "script", "script-orig",
    "output", "output-orig", "meta",
})

SECTION_MIN_ROWS = 2
ACTIONS_DIAG_ROWS = 2
LOG_VIEWS = (
    ("input", "Script", "(no script)"),
    ("part_in", "Part", "(no part selected)"),
    ("response", "Raw", "(no model reply recorded)"),
    ("output", "Term", "(no output)"),
    ("part_out", "Part", "(no part selected)"),
    ("request", "Raw", "(no model request recorded)"),
    ("bundle", "Bundle", "(empty bundle)"),
    ("part_bundle", "Part", "(no part selected)"),
)
LOG_VIEW_ORDER = tuple(key for key, _, _ in LOG_VIEWS)
LOG_PANELS = {
    INPUT_LOG: ("input", "part_in", "response"),
    OUTPUT_LOG: ("output", "part_out", "request"),
    BUNDLE_LOG: ("bundle", "part_bundle"),
}
PART_LOG_MODES = frozenset(modes[1] for modes in LOG_PANELS.values())
LOG_VIEW_HINT = "L Left/Right: log tab"
STEP_SECTION_NAMES = (*HEADER_SECTIONS, "Reasoning", "Script", "Output", INPUT_LOG, OUTPUT_LOG, "Prompt")
SCROLL_KEYS = frozenset({"up", "down", "pgup", "pgdn", "half_up", "half_down", "top", "bottom"})


class SectionLayout:
    """Overview geometry: per-panel maximum row heights adjusted with +/-."""

    __slots__ = ("caps",)

    def __init__(self) -> None:
        self.caps = {}

    def cap_for(self, name: str, rows: int) -> int:
        return self.caps.get(name, max(3, rows // SECTION_OVERVIEW_ROW_DIVISOR))


class PanelState:
    """Step view focus: focused panel and column, per-section scroll and height, part cursor, fullscreen, Log views."""

    __slots__ = (
        "focus", "subs", "scroll", "heights", "cursor", "parts", "fullscreen", "full_view", "log_view",
        "full_return", "wrap_cache",
    )

    def __init__(self) -> None:
        self.focus = "Actions"
        self.subs = {}
        self.scroll = {OUTPUT_LOG: 10**9}
        self.heights: dict[str, int] = {}
        self.cursor = 1
        self.parts = 0
        self.fullscreen = None
        self.full_view = False
        self.log_view = {INPUT_LOG: "input", OUTPUT_LOG: "output", BUNDLE_LOG: "bundle"}
        self.full_return: str | None = None
        self.wrap_cache: dict[tuple[str, int], tuple[list[str], int, list[str]]] = {}

    def sub_index(self, panel: dict[str, object]) -> int:
        return max(0, min(len(panel["subs"]) - 1, self.subs.get(str(panel["name"]), 0)))


def _split_widths(cols: int, split_pct: int = 50) -> tuple[int, int]:
    sep_w = display_width(" │ " if _supports_utf8() else " | ")
    left_w = max(1, (cols - sep_w) * split_pct // 100)
    return left_w, max(1, cols - sep_w - left_w)


def split_header_columns(hdr_kv: list[str], sdir: Path | None) -> tuple[list[str], list[str]]:
    session_keys = set(_SESSION_COLUMN_KEYS)
    if sdir is not None:
        session_keys.update(k.lower() for k, _ in parse_bundle_header_items(sdir, include_transport=True))
    session_keys -= _STEP_COLUMN_KEYS
    left: list[str] = []
    right: list[str] = []
    for line in hdr_kv:
        m = _KV_LINE_RE.match(line)
        if not m:
            right.append(line)
            continue
        key = m.group(1)
        (left if key[:-1].lower() in session_keys else right).append(f"{key} {m.group(2).strip()}")
    return _align_kv_lines(left), _align_kv_lines(right)


def _ellipsis() -> str:
    return "…" if _supports_utf8() else "~"


def _fit_cell(text: str, width: int) -> str:
    if width <= 0:
        return ""
    if display_width(text) > width:
        acc: list[str] = []
        cur = 0
        for ch in text:
            ch_w = char_width(ch)
            if cur + ch_w > width - 1:
                break
            acc.append(ch)
            cur += ch_w
        text = "".join(acc) + _ellipsis()
    return text + " " * max(0, width - display_width(text))


def section_rule(title: str, cols: int, *, selected: bool) -> str:
    ch = "─" if _supports_utf8() else "-"
    head = f"{ch}{ch} {title} "
    if display_width(head) + 2 > cols:
        room = max(1, cols - 2 - display_width(f"{ch}{ch}  "))
        head = f"{ch}{ch} {_fit_cell(title, room).rstrip()} "
    rule = head + ch * max(2, cols - display_width(head))
    if _use_color():
        return f"{_BORDER_COLOR}{_RULE_ACTIVE_STYLE if selected else ''}{rule}{_ANSI_RESET}"
    return rule


def _single_row(line: str, cols: int) -> str:
    parts = _wrap_box_line(_expand_tabs(line), max(1, cols - 1))
    if not parts:
        return ""
    return parts[0] + (_ellipsis() if len(parts) > 1 else "")


def _close_sgr(row: str) -> str:
    """Reset SGR at the end of a styled row so colors never bleed into the next row."""
    return row + _ANSI_RESET if "\x1b[" in row and not row.endswith(_ANSI_RESET) else row


def _panel_cell(line: str, width: int) -> str:
    cell = _single_row(line, width) if width > 0 else ""
    if _use_color() and "\x1b[" in cell:
        cell += _ANSI_RESET
    return cell + " " * max(0, width - display_width(cell))


def _column_sep() -> str:
    sep = " │ " if _supports_utf8() else " | "
    return f"{_BORDER_COLOR}{sep}{_ANSI_RESET}" if _use_color() else sep


def _dim_part_row(line: str, width: int) -> str:
    plain = ANSI_RE.sub("", line)
    if _use_color():
        return f"\033[2m{theme_row_highlight()}{_fit_cell(plain, width)}{_ANSI_RESET}"
    mark = "· " if _supports_utf8() else ". "
    return mark + (plain[2:] if plain.startswith("  ") else plain)


def _part_row_span(col_lines: list[str], col_rows: list[tuple[int, int]], pos: int) -> int | tuple[int, int]:
    """Row index or (start_row, end_row) span of table entry pos including wrapped continuation lines."""
    start_row = col_rows[pos][1]
    limit = col_rows[pos + 1][1] if pos + 1 < len(col_rows) else len(col_lines)
    end_row = start_row
    for r in range(start_row + 1, limit):
        plain = ANSI_RE.sub("", col_lines[r])
        if not plain.strip() or _TABLE_ROW_RE.match(plain):
            break
        end_row = r
    return (start_row, end_row) if end_row > start_row else start_row


def _mark_parts(
    columns: list[list[str]], focus_sub: int, state: PanelState, widths: tuple[int, int], *,
    active: bool, follow: bool = False,
) -> tuple[int | tuple[int, int] | None, int | tuple[int, int] | None]:
    """Highlight the cursor part in the focused column, dim the peer column, and return (row, peer) spans."""
    found = [_find_selectable_part_rows(col) for col in columns]
    rows_here = found[focus_sub] if focus_sub < len(found) else []
    state.parts = len(rows_here)
    if not rows_here or (not active and not follow):
        return None, None
    state.cursor = max(1, min(len(rows_here), state.cursor))
    pos = state.cursor - 1
    pno, row_start = rows_here[pos]
    row = _part_row_span(columns[focus_sub], rows_here, pos)
    if active:
        columns[focus_sub][row_start] = _highlight_selected_part_row(
            columns[focus_sub][row_start], max(1, widths[focus_sub] - 1)
        )
    peer: int | tuple[int, int] | None = None
    for idx, col_rows in enumerate(found):
        if idx == focus_sub:
            continue
        peer_pos = next((i for i, (p, _) in enumerate(col_rows) if p == pno), None)
        if peer_pos is not None:
            peer_start = col_rows[peer_pos][1]
            peer = _part_row_span(columns[idx], col_rows, peer_pos)
            if active:
                columns[idx][peer_start] = _dim_part_row(columns[idx][peer_start], max(1, widths[idx] - 1))
    return row, peer


def _follow_row(top: int, row: int | tuple[int, int] | None, height: int, total: int) -> int:
    top = max(0, min(top, max(0, total - height)))
    if row is not None and height > 0:
        lo, hi = row if isinstance(row, tuple) else (row, row)
        if hi >= top + height:
            top = hi - height + 1
        if lo < top:
            top = lo
    return max(0, min(top, max(0, total - height)))


def _wrapped_rows(state: PanelState, key: tuple[str, int], source: list[str], cols: int) -> list[str]:
    """Wrapped rows of a section, reused while the section's line list and the width stay the same."""
    hit = state.wrap_cache.get(key)
    if hit is not None and hit[0] is source and hit[1] == cols:
        return hit[2]
    rows = [_close_sgr(row) for row in expand_section_lines({"lines": source}, cols)]
    state.wrap_cache[key] = (source, cols, rows)
    return rows


def render_panel(
    panel: dict[str, object],
    cols: int,
    state: PanelState,
    *,
    height: int | None = None,
    active: bool = False,
    wrap: bool = False,
) -> tuple[str, list[str], int | None]:
    """Render a panel as (rule row, body rows, selected part row); height windows the body at its scroll."""
    name = str(panel["name"])
    subs = list(panel["subs"])
    focus_sub = state.sub_index(panel)
    full_view = state.full_view and state.fullscreen == name
    sources = [sec["full"] if full_view and isinstance(sec.get("full"), list) else sec["lines"] for sec in subs]
    columns = [[str(ln) for ln in src] for src in sources] if name == PARTS_PANEL or len(subs) == 2 else sources
    split = len(subs) == 2 and cols >= SPLIT_PANEL_MIN_COLS
    widths = _split_widths(cols, 50) if split else (cols, cols)
    sel: int | tuple[int, int] | None = None
    if name == PARTS_PANEL:
        state.parts = 0
        if not full_view:
            sel, _ = _mark_parts(columns, focus_sub, state, widths, active=active)
    elif len(subs) == 1 and isinstance(subs[0].get("sel"), int):
        sel = int(subs[0]["sel"])
    titles = [str(sec["title"]) for sec in subs]
    if height is not None and not wrap and not split and len(columns) == 1 and sel is None:
        source = columns[0]
        top = _follow_row(state.scroll.get(name, 0), None, height, len(source))
        state.scroll[name] = top
        shown = [_close_sgr(_single_row(ln, cols)) for ln in source[top : top + height]]
        if len(source) > height:
            titles[0] = f"{titles[0]} · {top + 1}-{top + len(shown)}/{len(source)}"
        return section_rule(titles[0], cols, selected=active and focus_sub == 0), shown, None
    sep_txt = _column_sep()
    body: list[str] = []
    if split:
        for idx in range(max(len(columns[0]), len(columns[1]), 1)):
            left = columns[0][idx] if idx < len(columns[0]) else ""
            right = columns[1][idx] if idx < len(columns[1]) else ""
            body.append(_panel_cell(left, widths[0]) + sep_txt + _panel_cell(right, widths[1]).rstrip())
    else:
        for idx, col in enumerate(columns):
            if idx:
                body.append(section_rule(titles[idx], cols, selected=active and idx == focus_sub))
            if idx == focus_sub and sel is not None:
                offset = len(body)
                sel = (sel[0] + offset, sel[1] + offset) if isinstance(sel, tuple) else sel + offset
            if wrap and name != PARTS_PANEL:
                body.extend(_wrapped_rows(state, (name, idx), sources[idx], cols))
            else:
                body.extend(_close_sgr(_single_row(ln, cols)) for ln in col)
    shown = body
    if height is not None:
        top = _follow_row(state.scroll.get(name, 0), sel, height, len(body))
        state.scroll[name] = top
        shown = body[top : top + height]
        if len(body) > height:
            pos = 1 if split else 0
            titles[pos] = f"{titles[pos]} · {top + 1}-{top + len(shown)}/{len(body)}"
    if split:
        rule = (
            section_rule(titles[0], widths[0], selected=active and focus_sub == 0)
            + sep_txt
            + section_rule(titles[1], widths[1], selected=active and focus_sub == 1)
        )
    else:
        rule = section_rule(titles[0], cols, selected=active and focus_sub == 0)
    return rule, shown, (sel[0] if isinstance(sel, tuple) else sel)


def _card_section(
    state: PanelState,
    name: str,
    title: str,
    lines: list[str],
    height: int,
    *,
    active: bool,
    sel: int | tuple[int, int] | None = None,
    bar: bool = False,
    wrap_w: int | None = None,
) -> dict[str, object]:
    """Window one card section at its scroll (following sel); wraps lines when wrap_w is set."""
    src = _wrapped_rows(state, (f"ov:{name}", 0), lines, wrap_w) if wrap_w is not None else lines
    top = _follow_row(state.scroll.get(name, 0), sel, height, len(src))
    state.scroll[name] = top
    state.heights[name] = height
    shown = src[top : top + height]
    info = f"{top + 1}-{top + len(shown)}/{len(src)}" if 0 < height < len(src) else ""
    return {"title": title, "info": info, "rows": shown, "height": height, "active": active, "bar": bar}


def _compact_rows(lines: list[str], count: int, width: int) -> list[str]:
    """Fit diagnostics into count rows: a single line wraps; more lines keep the first ones and the last one
    (prefixed with the number of hidden lines), each truncated to one row by the card."""
    if len(lines) == 1:
        rows = (_wrap_box_line(lines[0], max(1, width)) or [""])[:count]
    elif len(lines) <= count:
        rows = list(lines)
    else:
        rows = [*lines[: count - 1], f"(+{len(lines) - count}) {lines[-1]}"]
    return rows + [""] * (count - len(rows))


def step_panels(sections: list[dict[str, object]]) -> list[dict[str, object]]:
    by_name = {str(s["name"]): s for s in sections}
    panels: list[dict[str, object]] = []
    for name, key, subs in PANELS:
        present = [by_name[n] for n in subs if n in by_name]
        if present:
            panels.append({"name": name, "key": key, "subs": present})
    return panels


def expand_section_lines(section: dict[str, object], cols: int) -> list[str]:
    out: list[str] = []
    for line in section["lines"]:
        out.extend(_wrap_box_line(_expand_tabs(str(line)), max(1, cols)) or [""])
    return out


def _section(
    name: str,
    data: bytes,
    lines: list[str],
    edit_path: Path | None,
    full: list[str] | None = None,
    *,
    duration_s: float | None = None,
) -> dict[str, object]:
    title = name if name in HEADER_SECTIONS else _section_label(SECTION_TITLES.get(name, name), data).rstrip(":")
    if duration_s is not None:
        dur = format_duration(duration_s).replace(" ", "")
        title = f"{title[:-1]} · {dur})" if title.endswith(")") else f"{title} ({dur})"
    return {"name": name, "title": title, "lines": lines, "edit": edit_path, "full": full, "empty": not data}


def build_step_sections(
    *,
    kind: str,
    label: str,
    cols: int,
    sdir: Path | None,
    out_path: Path | None,
    script_path: Path | None,
    rc: int | None,
    duration_s: float | None,
    op_timings: list[dict[str, object]] | None,
    failed_step: int | None,
    summary: dict[str, object] | None,
    findings: list[dict[str, object]] | None,
    note: str,
    sandbox_mode: str | None,
    extra_lines: list[str] | None,
    edited: bool | None,
    log_view: dict[str, str] | str | None = None,
    live: object | None = None,
) -> list[dict[str, object]]:
    """Sections of a step view; log_view maps each Log panel to its view (a single view name selects its panel)."""
    resolved_sdir = sdir if sdir is not None else _resolve_session_dir(label, out_path or script_path)
    hdr_kv, body = _collect_info_report(
        title_kind=kind,
        label=label,
        max_content_w=cols,
        sdir=resolved_sdir,
        out_path=out_path,
        script_path=script_path,
        rc=rc,
        duration_s=duration_s,
        op_timings=op_timings,
        failed_step=failed_step,
        summary=summary,
        findings=findings,
        note=note,
        sandbox_mode=sandbox_mode,
        extra_lines=extra_lines,
        edited=edited,
        for_sections=True,
    )
    script = _resolve_info_step_script(label, resolved_sdir, script_path, out_path)
    has_out = out_path is not None and out_path.is_file()
    step_dir = out_path.parent if has_out and out_path is not None else _info_step_dir(label, resolved_sdir, script, out_path)
    reasoning = _resolve_step_reasoning(summary=summary, script_path=script, step_dir=step_dir)
    if not reasoning and script is None and not has_out and is_session_completed(resolved_sdir):
        sess_meta = read_session_meta(resolved_sdir)
        reasoning = str(sess_meta.get("completed_report") or sess_meta.get("completed_note") or "").strip()
    prompt_path = step_dir / STEP_PROMPT_FILE if step_dir is not None else None
    prompt_bytes = _read_bytes(prompt_path)
    script_bytes = _read_bytes(script)
    out_bytes = _read_bytes(out_path) if has_out else b""
    out_text = _step_output_text(out_path, label) if has_out and out_path is not None else ""
    live_data = live.live_text().encode("utf-8") if live is not None else None
    if live_data is not None:
        out_text = _step_output_from_text(live_data.decode("utf-8"), label)
    out_lines = [f"  {ln}" for ln in out_text.splitlines()] or ["  (empty)"]
    out_edit = out_path if has_out else None
    _, _, run_s, run_ops, _ = _resolve_step_run(
        step_dir, rc=rc, duration_s=duration_s, op_timings=op_timings, failed_step=failed_step
    )
    if run_s is None and run_ops:
        run_s = sum(max(0, int(op.get("duration_ms") or 0)) for op in run_ops) / 1000.0
    if isinstance(log_view, dict):
        views = dict(log_view)
    else:
        views = {_log_panel_of(log_view): log_view} if log_view else {}
    header_columns = dict(zip(HEADER_SECTIONS, split_header_columns(hdr_kv, resolved_sdir)))
    sections: list[dict[str, object]] = []
    for name in STEP_SECTION_NAMES:
        if name in header_columns:
            lines = [_colorize_kv_line(ln, bright=True) for ln in header_columns[name]] or ["(none)"]
            sections.append(_section(name, b"", lines, None))
        elif name == "Reasoning":
            lines = _format_reasoning_lines(reasoning, cols, max_lines=None)[1:] if reasoning else ["  (no reasoning)"]
            sections.append(_section(name, reasoning.encode("utf-8"), lines, None))
        elif name == "Script":
            script_text = script_bytes.decode("utf-8", errors="replace")
            full = [f"  {ln}" for ln in script_text.splitlines()] or ["  (no script)"]
            sec = _section(name, script_bytes, body or ["  (no script)"], script, full)
            in_bytes = reasoning.encode("utf-8") + script_bytes
            sections.append({**sec, "stats": (_stats_text(in_bytes) or "") if in_bytes else ""})
        elif name == "Output" and live_data is not None:
            live_lines = _format_breakdown_data(
                live.live_operations(), live_data, total_ms=None, failed_step=None, max_width=cols
            )
            running = ["  (running; no operation has finished yet)"]
            sec = _section(name, live_data, live_lines or running, None, out_lines, duration_s=live.elapsed())
            sections.append({**sec, "stats": (_stats_text(live_data) or "") if live_data else ""})
        elif name == "Output":
            breakdown = _collect_step_output_breakdown(
                label=label,
                sdir=resolved_sdir,
                out_path=out_edit,
                script_path=script,
                rc=rc,
                duration_s=duration_s,
                op_timings=op_timings,
                failed_step=failed_step,
                max_width=cols,
            )
            if has_out:
                empty = ["  (no operation timings)"]
            else:
                empty = ["  (awaiting execution)"] if kind == "START STEP" else ["  (no output)"]
            sec = _section(name, out_bytes, breakdown or empty, out_edit, out_lines, duration_s=run_s)
            out_card_bytes = out_bytes + prompt_bytes
            sections.append({**sec, "stats": (_stats_text(out_card_bytes) or "") if out_card_bytes else ""})
        elif name in LOG_PANELS:
            sections.append(log_view_section(
                name, views.get(name) or LOG_PANELS[name][0], label=label, sdir=resolved_sdir, step_dir=step_dir,
                script=script, out_path=out_edit, out_text=out_text, reasoning=reasoning,
                op_timings=op_timings, failed_step=failed_step, live=live,
            ))
        else:
            text = prompt_bytes.decode("utf-8", errors="replace")
            lines = [f"  {ln}" for ln in text.splitlines()] or ["  (empty · e: write prompt)"]
            sections.append(_section(name, prompt_bytes, lines, prompt_path))
    return sections


def _chat_step_turn(sdir: Path | None, label: str) -> tuple[dict[str, object], int | None]:
    """Locate the API assistant turn that proposed this step in <session>/chat.json."""
    if sdir is None or "/" not in label or not chat_file_path(sdir).is_file():
        return {}, None
    chat = read_session_chat(sdir)
    messages = chat.get("messages") if isinstance(chat, dict) else None
    step = label.split("/", 1)[1]
    if isinstance(messages, list):
        for idx, msg in enumerate(messages):
            if isinstance(msg, dict) and msg.get("role") == "assistant" and str(msg.get("step") or "") == step:
                return chat, idx
    return (chat if isinstance(chat, dict) else {}), None


def model_response_text(sdir: Path | None, label: str, step_dir: Path | None) -> str:
    raw = step_dir / STEP_REPLY_RAW_FILE if step_dir is not None else None
    if raw is not None and raw.is_file():
        return _read_bytes(raw).decode("utf-8", errors="replace")
    chat, idx = _chat_step_turn(sdir, label)
    return json.dumps(chat["messages"][idx], indent=2, ensure_ascii=False) + "\n" if idx is not None else ""


def model_thinking_text(sdir: Path | None, label: str, reasoning: str) -> str:
    chat, idx = _chat_step_turn(sdir, label)
    thinking = chat["messages"][idx].get("thinking") if idx is not None else None
    if isinstance(thinking, dict) and str(thinking.get("thinking") or "").strip():
        return str(thinking["thinking"])
    return reasoning


def _step_log_lines(out_path: Path | None, live: object | None) -> tuple[list[str], list[str] | None]:
    """Full cleaned step log lines (START/END kept, so operation line ranges index them) and their SGR twin."""
    color_raw: str | None = None
    if live is not None:
        plain = live.live_text().splitlines()
        color_raw = live.live_ansi_text() if _use_color() else None
    elif out_path is not None and out_path.is_file():
        plain = clean_terminal_text(_read_bytes(out_path).decode("utf-8", errors="replace")).splitlines()
        color_raw = fresh_out_ansi_text(out_path) if _use_color() else None
    else:
        return [], None
    color = clean_terminal_text(color_raw, keep_sgr=True).splitlines() if color_raw is not None else None
    if color is None or len(color) != len(plain):
        return plain, None
    return plain, carry_sgr_lines(color)


def _term_op_header(op: dict[str, object], total: int, *, failed: bool, running: bool) -> str:
    """Term log operation header: ▸ [k/N] [tag] desc · ✓|✗ <duration> (or · running)."""
    utf8 = _supports_utf8()
    step_no = op.get("step")
    frac = f"[{step_no}/{total}]" if total else f"[{step_no}]"
    desc = str(op.get("desc") or "").replace("\n", " ").strip()
    head = " ".join(p for p in ("▸" if utf8 else ">", frac, f"[{op.get('tag') or 'exec'}]", desc) if p)
    if running:
        status = "running"
    else:
        mark = ("✗" if failed else "✓") if utf8 else ("x" if failed else "+")
        dur_ms = op.get("duration_ms")
        status = f"{mark} {format_duration(max(0.0, float(dur_ms)) / 1000.0)}" if isinstance(dur_ms, (int, float)) else mark
    text = f"{head} · {status}"
    return theme_paint(text, "muted") if _use_color() else text


def term_log_parts(
    label: str,
    sdir: Path | None,
    script: Path | None,
    out_path: Path | None,
    *,
    op_timings: list[dict[str, object]] | None,
    failed_step: int | None,
    live: object | None,
) -> tuple[list[str], list[tuple[int, str, list[str]]], list[str]]:
    """Split the step log into (pre, [(op, header, lines)], post) for the Term and Part Log tabs.

    Operation ranges index the full log; lines between ranges stay with the preceding operation, trailing
    lines go to the running operation (live) or to post, so no output (diagnostics, errors) is dropped.
    """
    plain, color = _step_log_lines(out_path, live)
    shown = color if color is not None else plain
    active: dict[str, object] | None = None
    total = 0
    failed: int | None = None
    if live is not None:
        done = [x for x in live.live_operations() if isinstance(x, dict)]
        active = live.active_operation()
        total = int(active.get("total") or 0) if active else 0
    else:
        step_dir = script.parent if script is not None else (out_path.parent if out_path is not None else None)
        _, _, _, ops, failed = _resolve_step_run(
            step_dir, rc=None, duration_s=None, op_timings=op_timings, failed_step=failed_step
        )
        done = [x for x in (ops or []) if isinstance(x, dict)]
    if script is not None:
        total = max(total, len(_info_operation_steps(script, sdir, label)))
    total = max(total, len(done))
    markers = (f"[{label}] START", f"[{label}] END")

    def take(lo: int, hi: int) -> list[str]:
        return [shown[i] for i in range(lo, min(hi, len(plain))) if not plain[i].strip().startswith(markers)]

    pre: list[str] = []
    blocks: list[tuple[int, str, list[str]]] = []
    cursor = 0
    for idx, op in enumerate(done, 1):
        start, end = op.get("out_line_start"), op.get("out_line_end")
        rng = (start - 1, end) if isinstance(start, int) and isinstance(end, int) and 1 <= start <= end else None
        if rng is not None and rng[0] > cursor:
            (blocks[-1][2] if blocks else pre).extend(take(cursor, rng[0]))
        body = take(*rng) if rng is not None else []
        if rng is not None:
            cursor = max(cursor, rng[1])
        step_no = int(op.get("step") or idx)
        blocks.append((step_no, _term_op_header(op, total, failed=step_no == failed, running=False), body))
    rest = take(cursor, len(plain))
    if active is not None:
        step_no = int(active.get("step") or len(blocks) + 1)
        blocks.append((step_no, _term_op_header(active, total, failed=False, running=True), rest))
        rest = []
    return pre, blocks, rest


def term_log_lines(
    label: str,
    sdir: Path | None,
    script: Path | None,
    out_path: Path | None,
    *,
    op_timings: list[dict[str, object]] | None,
    failed_step: int | None,
    live: object | None,
) -> list[str]:
    """Term Log tab: each operation header followed by its output, like the script run in a terminal."""
    pre, blocks, post = term_log_parts(
        label, sdir, script, out_path, op_timings=op_timings, failed_step=failed_step, live=live
    )
    return [*pre, *(ln for _, hdr, body in blocks for ln in (hdr, *body)), *post]


def _log_tabs_title(panel: str, active_mode: str, data: bytes) -> str:
    labels = {k: t for k, t, _ in LOG_VIEWS}
    tabs = []
    for m in LOG_PANELS[panel]:
        lbl = labels[m]
        tabs.append(f"[{lbl}]" if m == active_mode else lbl)
    stats = _stats_text(data) if data else None
    tab_str = " ".join(tabs)
    return f"{panel} · {tab_str} ({stats})" if stats else f"{panel} · {tab_str}"


def log_view_section(
    panel: str,
    mode: str,
    *,
    label: str,
    sdir: Path | None,
    step_dir: Path | None,
    script: Path | None,
    out_path: Path | None,
    out_text: str,
    reasoning: str,
    op_timings: list[dict[str, object]] | None = None,
    failed_step: int | None = None,
    live: object | None = None,
) -> dict[str, object]:
    """Build a Log panel section for one tab: Script/Raw reply (Input Log) or Term/Raw payload (Output Log).

    Term interleaves operation headers with the child's output (SGR colors from a fresh out.ansi); Script and
    Raw reply get line highlighting in color terminals. The section data (stats, search, editing) stays plain.
    """
    edit: Path | None = None
    if mode == "input":
        fix_py = step_dir / "fix.py" if step_dir is not None else None
        src = fix_py if fix_py is not None and fix_py.is_file() else script
        data = _read_bytes(src)
        edit = script if src is script and script is not None and script.is_file() else None
    elif mode == "output":
        data = out_text.encode("utf-8")
        edit = out_path
    elif mode == "request":
        data = step_payload(out_path) if out_path is not None and out_path.is_file() else b""
    else:
        data = (model_response_text(sdir, label, step_dir) or model_thinking_text(sdir, label, reasoning)).encode("utf-8")
    titles = {key: (title, empty) for key, title, empty in LOG_VIEWS}
    title, empty = titles[mode]
    if mode == "output":
        if out_path is not None or live is not None:
            empty = "(empty)"
        raw_lines = term_log_lines(
            label, sdir, script, out_path, op_timings=op_timings, failed_step=failed_step, live=live
        )
    else:
        raw_lines = data.decode("utf-8", errors="replace").splitlines()
        if mode in ("input", "response") and _use_color():
            raw_lines = highlight_raw_lines(raw_lines, script=mode == "input")
    lines = [f"  {ln}" for ln in raw_lines] or [f"  {empty}"]
    section = _section(panel, data, lines, edit)
    section["title"] = _log_tabs_title(panel, mode, data)
    if panel == INPUT_LOG:
        fix_py = step_dir / "fix.py" if step_dir is not None else None
        full_src = fix_py if fix_py is not None and fix_py.is_file() else script
        full_data = data if mode == "input" else _read_bytes(full_src)
        full_raw = full_data.decode("utf-8", errors="replace").splitlines() if mode != "input" else raw_lines
        section["want_lines"] = [f"  {ln}" for ln in full_raw] or ["  (no script)"]
        section["full_empty"] = not full_data
    elif panel == OUTPUT_LOG:
        full_raw = raw_lines if mode == "output" else term_log_lines(
            label, sdir, script, out_path, op_timings=op_timings, failed_step=failed_step, live=live
        )
        section["want_lines"] = [f"  {ln}" for ln in full_raw] or ["  (empty)"]
        section["full_empty"] = not (out_text or live is not None)
    return section


def part_log_section(view: InfoViewState, state: PanelState, script: Path | None, panel: str) -> dict[str, object]:
    """Part Log tab of the selected part: its script lines (Input Log) or its Term block (Output Log)."""
    if panel == OUTPUT_LOG:
        _, blocks, _ = term_log_parts(
            view.label, view.resolved_sdir, script, view.out_path,
            op_timings=view.op_timings, failed_step=view.failed_step, live=view.live,
        )
        found = next((b for b in blocks if b[0] == state.cursor), None)
        lines = [found[1], *found[2]] if found is not None else [f"(operation #{state.cursor} has not run)"]
        edit = view.out_path
    else:
        _, lines = step_part_lines(view.label, view.resolved_sdir, script, state.cursor)
        edit = script
    plain = "\n".join(ANSI_RE.sub("", ln) for ln in lines)
    body = [f"  {ln}" for ln in lines] or ["  (empty)"]
    title = _log_tabs_title(panel, LOG_PANELS[panel][1], plain.encode("utf-8"))
    return {"name": panel, "title": f"{title} · #{state.cursor}", "lines": body, "edit": edit, "full": None}


def _log_panel_of(mode: str) -> str:
    return next((panel for panel, modes in LOG_PANELS.items() if mode in modes), INPUT_LOG)


def _set_log_view(state: PanelState, mode: str, *, tail: bool = True) -> None:
    """Switch the owning Log panel to a raw view, leaving part view; Output starts at its tail unless switching tabs."""
    panel = _log_panel_of(mode)
    state.log_view[panel] = mode
    state.scroll[panel] = 10**9 if (mode == "output" and tail) else 0


def _set_log_part(state: PanelState, panel: str) -> None:
    """Switch one Log panel to its Part tab (the other card keeps its own tab)."""
    state.log_view[panel] = LOG_PANELS[panel][1]
    state.scroll[panel] = 0


def _cycle_log_tab(state: PanelState, panel: str, step: int) -> None:
    """Move one Log panel to its next/previous tab (Script|Term -> Part -> Raw)."""
    modes = LOG_PANELS[panel]
    cur = state.log_view.get(panel, modes[0])
    nxt = modes[((modes.index(cur) if cur in modes else 0) + step) % len(modes)]
    if nxt in PART_LOG_MODES:
        _set_log_part(state, panel)
    else:
        _set_log_view(state, nxt, tail=False)


def _action_items(
    view: InfoViewState, sec_name: str | None, edit_path: Path | None, meta_file: Path | None, has_prompt: bool
) -> list[tuple[str, str]]:
    items: list[tuple[str, str]] = []
    if edit_path is not None:
        items.append(("e(dit)", f"edit {edit_path.name} (E: external editor)"))
        if sec_name == "Prompt":
            items.append(("d(elete)", "delete the saved prompt"))
    if not has_prompt and view.resolved_sdir is not None:
        items.append(("p(rompt)", "write a prompt for the next reply"))
    if meta_file is not None:
        items.append(("m(eta)", f"open {meta_file.name}"))
    if view.allow_copy and not view.dialogue:
        items.append(("y: copy", "copy the step result and exit"))
    items.append((HISTORY_HINT, "browse the session steps"))
    return items


def actions_section(*, diagnostics: list[str] | None = None) -> dict[str, object]:
    """Actions diagnostics (warnings, status, confirmations); the choice buttons are drawn by the layout."""
    lines = list(diagnostics or [])
    if lines and _use_color():
        lines = highlight_raw_lines(lines, script=False)
    return _section("Actions", b"", lines, None)


def _reject(view: InfoViewState, cb: dict[str, object] | None) -> dict[str, object] | None:
    if cb and cb.get("reject_msg"):
        return {"action": "reject", "edited": view.any_edited, "reject_msg": cb["reject_msg"]}
    return None


def _focus_from_section(state: PanelState, panels: list[dict[str, object]], section: str) -> None:
    section = {"Log": OUTPUT_LOG}.get(section, section)
    for panel in panels:
        names = [str(s["name"]) for s in panel["subs"]]
        if section != panel["name"] and section not in names:
            continue
        state.focus = str(panel["name"])
        if section in names:
            state.subs[state.focus] = names.index(section)
        state.fullscreen = state.focus if state.focus in FULLSCREEN_PANELS else None
        return


def _select_panel(state: PanelState, name: str, sub: int | None = None) -> None:
    """Focus a panel; selecting the focused panel again toggles fullscreen (Headers opens only fullscreen)."""
    if name == "Headers":
        state.focus = state.fullscreen = name
    elif name == state.focus and sub is None:
        state.fullscreen = None if state.fullscreen == name or name not in FULLSCREEN_PANELS else name
    else:
        state.full_return = state.fullscreen if name in LOG_PANELS and state.fullscreen == PARTS_PANEL else None
        state.focus = name
        if state.fullscreen is not None:
            state.fullscreen = name if name in FULLSCREEN_PANELS else None
    if sub is not None:
        state.subs[name] = sub
    state.full_view = False


_TOP_BAR_SKIP_KEYS = frozenset({
    "session", "next-block", "date", "created", "workdir", "sandbox", "completed", "completed-note",
})


def _text_tokens(path: Path | None) -> int:
    data = _read_bytes(path)
    return int(count_tokens(data)["gpt"]) if data else 0


def step_token_flow(step_dir: Path | None) -> tuple[int, int]:
    """(~tokens in from the model: its reply or the script, ~tokens out to the model: output plus prompt)."""
    if step_dir is None or not step_dir.is_dir():
        return 0, 0
    reply = step_dir / STEP_REPLY_RAW_FILE
    src = reply if reply.is_file() else next(
        (step_dir / name for name in ("fix.py", "block.sh") if (step_dir / name).is_file()), None
    )
    out = step_dir / "out"
    return _text_tokens(src), (payload_stats(out)[1] if out.is_file() else 0)


def session_context_tokens(sdir: Path | None) -> int:
    """Estimated context size: the API chat when present, else the bundle plus each step's reply and payload."""
    if sdir is None:
        return 0
    if chat_file_path(sdir).is_file():
        return estimate_chat_tokens(read_session_chat(sdir))
    total = _text_tokens(sdir / "0")
    for hist_label in session_history_labels(sdir):
        step = hist_label.split("/", 1)[1]
        if step != "0":
            total += sum(step_token_flow(_step_dir(sdir, step)))
    return total


def _top_bar_pills(view: InfoViewState, *, edited: bool = False) -> list[tuple[str, str]]:
    """Session, step, workdir, sandbox (and edited) pills, then every other non-transport preamble header."""
    sdir = view.resolved_sdir
    session, _, step = view.label.partition("/")
    pills = [(sdir.name if sdir is not None else session, "accent")]
    if sdir is not None and is_session_completed(sdir):
        pills.append(("done", "ok"))
    if step and step != "0":
        pills.append((f"step {step}", "pill"))
    items = parse_bundle_header_items(sdir, include_transport=False) if sdir is not None else []
    heads = {k.lower(): v for k, v in items}
    if heads.get("workdir"):
        pills.append((_shorten_home_path(Path(heads["workdir"])), "pill"))
    pills.append((f"sandbox:{view.sandbox_mode or heads.get('sandbox') or 'off'}", "pill"))
    if edited:
        pills.append(("edited", "warn"))
    pills.extend((f"{k} {v}", "pill") for k, v in items if v and k.lower() not in _TOP_BAR_SKIP_KEYS)
    return pills


def _meter_line(view: InfoViewState) -> str:
    sdir = view.resolved_sdir
    step = view.label.partition("/")[2]
    step = "" if step == "0" else step
    tok_in, tok_out = step_token_flow(_step_dir(sdir, step) if sdir is not None and step else None)
    stats = read_session_meta(sdir).get("stats") if sdir is not None else None
    stats = stats if isinstance(stats, dict) else {}
    return context_meter_text(
        used=session_context_tokens(sdir),
        limit=_effective_compact_threshold(),
        step=step or None,
        tok_in=tok_in,
        tok_out=tok_out,
        steps=stat_int(stats, "steps"),
        total_s=stat_int(stats, "duration_ms") / 1000.0,
    )


def _dir_sig(path: Path | None) -> tuple[tuple[str, int, int], ...]:
    """(name, mtime_ns, size) of every file in a directory: a cheap change marker for a step's artifacts."""
    if path is None or not path.is_dir():
        return ()
    entries: list[tuple[str, int, int]] = []
    try:
        with os.scandir(path) as it:
            for entry in it:
                if entry.is_file():
                    st = entry.stat()
                    entries.append((entry.name, st.st_mtime_ns, st.st_size))
    except OSError:
        return ()
    return tuple(sorted(entries))


def _sections_key(view: InfoViewState, state: PanelState, script: Path | None, content_w: int) -> tuple[object, ...]:
    """Cache key of the built step sections: view inputs, Log views, step files, and live output progress."""
    step_dir = script.parent if script is not None else (view.out_path.parent if view.out_path is not None else None)
    sdir = view.resolved_sdir
    session_files = (sdir / "0", sdir / "meta.json", chat_file_path(sdir)) if sdir is not None else ()
    live_mark: object = None
    if view.live is not None:
        rev = getattr(view.live, "revision", None)
        live_mark = (rev, int(view.live.elapsed())) if rev is not None else object()
    return (
        view.kind, view.label, content_w, _use_color(), tuple(sorted(state.log_view.items())),
        state.cursor if any(m in PART_LOG_MODES for m in state.log_view.values()) else None, view.rc, view.duration_s, id(view.cur_summary),
        id(view.cur_findings), view.cur_note, view.cur_edited, view.any_edited, str(script), str(view.out_path),
        live_mark, _dir_sig(step_dir), tuple(_stat_sig(f) for f in session_files),
    )


def _scroll_name(state: PanelState, cur: dict[str, object]) -> str:
    if state.fullscreen is None and state.focus == PARTS_PANEL and state.sub_index(cur) == 1:
        return "Output"
    return state.focus


def _build_view_sections(
    view: InfoViewState, state: PanelState, script_now: Path | None, content_w: int
) -> list[dict[str, object]]:
    """Build the step sections, swapping a Log for the selected part when a part log is open."""
    sections = build_step_sections(
        kind=view.kind,
        label=view.label,
        cols=content_w,
        sdir=view.resolved_sdir,
        out_path=view.out_path,
        script_path=script_now,
        rc=view.rc,
        duration_s=view.duration_s,
        op_timings=view.op_timings,
        failed_step=view.failed_step,
        summary=view.cur_summary,
        findings=view.cur_findings,
        note=view.cur_note,
        sandbox_mode=view.sandbox_mode,
        extra_lines=view.extra_lines,
        edited=view.cur_edited,
        log_view={p: (LOG_PANELS[p][0] if m in PART_LOG_MODES else m) for p, m in state.log_view.items()},
        live=view.live,
    )
    part_panels = {p for p, m in state.log_view.items() if m in PART_LOG_MODES}
    return [
        {
            **part_log_section(view, state, script_now, str(s["name"])),
            "want_lines": s.get("want_lines", s["lines"]),
            "full_empty": s.get("full_empty", s.get("empty", True)),
        }
        if s["name"] in part_panels else s
        for s in sections
    ]


