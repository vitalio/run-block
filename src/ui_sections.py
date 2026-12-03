INPUT_LOG = "Input Log"
OUTPUT_LOG = "Output Log"
PANELS = (
    ("Headers", "headers", ("Session Headers", "Step Headers")),
    ("Reasoning", "reasoning", ("Reasoning",)),
    ("Script", "script", ("Script", "Output")),
    (INPUT_LOG, "log", (INPUT_LOG,)),
    (OUTPUT_LOG, "output_log", (OUTPUT_LOG,)),
    ("Prompt", "prompt_panel", ("Prompt",)),
    ("Actions", "actions", ("Actions",)),
)
PANEL_KEYS = {key: name for name, key, _ in PANELS}
PANEL_HOTKEYS_HINT = "h/r/s/o/l/a"
FULLSCREEN_PANELS = frozenset(name for name, _, _ in PANELS if name != "Actions")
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
PROMPT_ROWS = 3
ACTIONS_DIAG_ROWS = 2
LOG_VIEWS = (
    ("input", "Script", "(no script)"),
    ("thinking", "Thinking", "(no reasoning)"),
    ("response", "Raw Response", "(no model reply recorded)"),
    ("output", "Output", "(no output)"),
    ("request", "Request Payload", "(no model request recorded)"),
)
LOG_VIEW_ORDER = tuple(key for key, _, _ in LOG_VIEWS)
LOG_VIEW_KEYS = {f"log_{idx}": key for idx, key in enumerate(LOG_VIEW_ORDER, 1)}
LOG_PANELS = {INPUT_LOG: LOG_VIEW_ORDER[:3], OUTPUT_LOG: LOG_VIEW_ORDER[3:]}
LOG_VIEW_HINT = f"1-{len(LOG_VIEWS)} Left/Right: log view"
STEP_SECTION_NAMES = (*HEADER_SECTIONS, "Reasoning", "Script", "Output", INPUT_LOG, OUTPUT_LOG, "Prompt")
SCROLL_KEYS = frozenset({"up", "down", "pgup", "pgdn", "half_up", "half_down", "top", "bottom"})


class SectionLayout:
    """Overview geometry: per-panel maximum row heights adjusted with +/-."""

    __slots__ = ("caps",)

    def __init__(self) -> None:
        self.caps = {}

    def cap_for(self, name: str, rows: int) -> int:
        return self.caps.get(name, max(3, rows // SECTION_OVERVIEW_ROW_DIVISOR))

    def set_cap(self, name: str, cap: int, rows: int) -> None:
        self.caps[name] = max(SECTION_MIN_ROWS, min(max(SECTION_MIN_ROWS, rows - 2), cap))


class PanelState:
    """Step view focus: focused panel and column, per-section scroll and height, part cursor, fullscreen, Log views."""

    __slots__ = (
        "focus", "subs", "scroll", "heights", "cursor", "parts", "fullscreen", "full_view", "log_view", "log_part",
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
        self.log_view = {INPUT_LOG: "input", OUTPUT_LOG: "output"}
        self.log_part: str | None = None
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


def _mark_parts(
    columns: list[list[str]], focus_sub: int, state: PanelState, widths: tuple[int, int], *, active: bool
) -> int | None:
    """Highlight the cursor part in the focused column and dim the same part number in the other column."""
    found = [_find_selectable_part_rows(col) for col in columns]
    rows_here = found[focus_sub]
    state.parts = len(rows_here)
    if not rows_here or not active:
        return None
    state.cursor = max(1, min(len(rows_here), state.cursor))
    pno, row = rows_here[state.cursor - 1]
    columns[focus_sub][row] = _highlight_selected_part_row(columns[focus_sub][row], max(1, widths[focus_sub] - 1))
    for idx, col_rows in enumerate(found):
        peer = next((r for p, r in col_rows if p == pno), None) if idx != focus_sub else None
        if peer is not None:
            columns[idx][peer] = _dim_part_row(columns[idx][peer], max(1, widths[idx] - 1))
    return row


def _follow_row(top: int, row: int | None, height: int, total: int) -> int:
    top = max(0, min(top, max(0, total - height)))
    if row is not None:
        if row < top:
            top = row
        elif row >= top + height:
            top = row - height + 1
    return top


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
    sel: int | None = None
    if name == PARTS_PANEL:
        state.parts = 0
        if not full_view:
            sel = _mark_parts(columns, focus_sub, state, widths, active=active)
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
                sel += len(body)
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
    return rule, shown, sel


def _card_section(
    state: PanelState,
    name: str,
    title: str,
    lines: list[str],
    height: int,
    *,
    active: bool,
    sel: int | None = None,
    bar: bool = False,
) -> dict[str, object]:
    """Window one card section at its scroll (following sel) so only the visible rows get formatted."""
    top = _follow_row(state.scroll.get(name, 0), sel, height, len(lines))
    state.scroll[name] = top
    state.heights[name] = height
    shown = lines[top : top + height]
    info = f"{top + 1}-{top + len(shown)}/{len(lines)}" if len(lines) > height else ""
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


def overview_geometry(cols: int, rows: int) -> tuple[bool, int, int, int, int]:
    """(split, left width, right width, left height, right height) of the two step cards."""
    body_h = max(8, rows - LAYOUT_TOP_ROWS - LAYOUT_FOOTER_ROWS)
    split = cols >= LAYOUT_SPLIT_MIN_COLS
    lw = (cols - 1) // 2 if split else cols
    rw = cols - 1 - lw if split else cols
    lh, rh = (body_h, body_h) if split else (body_h // 2, body_h - body_h // 2)
    return split, lw, rw, lh, rh


def render_overview(
    view: InfoViewState,
    state: PanelState,
    lay: SectionLayout,
    by_name: dict[str, dict[str, object]],
    choices: list[tuple[str, str]],
    cols: int,
    rows: int,
) -> list[str]:
    """From Model (Reasoning, Input table, Input Log) and To Model (Output table, Output Log, Prompt, Actions)."""
    split, lw, rw, lh, rh = overview_geometry(cols, rows)
    focus = state.focus
    in_sec, out_sec = by_name[PARTS_PANEL]["subs"]
    columns = [[str(ln) for ln in in_sec["lines"]], [str(ln) for ln in out_sec["lines"]]]
    sub = state.sub_index(by_name[PARTS_PANEL])
    sel = _mark_parts(columns, sub, state, (lw - 4, rw - 4), active=focus == PARTS_PANEL)
    table_want = max(SECTION_MIN_ROWS, min(max(len(c) for c in columns), (lh - 5) // 3))
    table_h = lay.caps.get(PARTS_PANEL, table_want)
    left_rows = allocate_section_rows(
        lh - 5, [("Reasoning", lay.caps.get("Reasoning", 3), 1), (PARTS_PANEL, table_h, 1), (INPUT_LOG, None, 2)]
    )
    pills = action_pill_rows(choices, view.choice, rw - 4) or ["History view (no step dialogue)"]
    diag = [str(ln) for ln in by_name["Actions"]["subs"][0]["lines"]]
    actions_rows = [*_compact_rows(diag, ACTIONS_DIAG_ROWS, rw - 4), *pills]
    right_rows = allocate_section_rows(rh - 6, [
        ("Output", table_h, 1), (OUTPUT_LOG, None, 2), ("Prompt", lay.caps.get("Prompt", PROMPT_ROWS), 1),
        ("Actions", len(actions_rows), 2),
    ])

    def one(name: str) -> tuple[str, list[str]]:
        sec = by_name[name]["subs"][0]
        return str(sec["title"]), sec["lines"]

    left_active = focus in ("Reasoning", INPUT_LOG) or (focus == PARTS_PANEL and sub == 0)
    left = [
        _card_section(state, "Reasoning", *one("Reasoning"), left_rows["Reasoning"], active=focus == "Reasoning"),
        _card_section(state, PARTS_PANEL, str(in_sec["title"]), columns[0], left_rows[PARTS_PANEL],
                      active=focus == PARTS_PANEL and sub == 0, sel=sel if sub == 0 else None),
        _card_section(state, INPUT_LOG, *one(INPUT_LOG), left_rows[INPUT_LOG], active=focus == INPUT_LOG),
    ]
    right = [
        _card_section(state, "Output", str(out_sec["title"]), columns[1], right_rows["Output"],
                      active=focus == PARTS_PANEL and sub == 1, sel=sel if sub == 1 else None),
        _card_section(state, OUTPUT_LOG, *one(OUTPUT_LOG), right_rows[OUTPUT_LOG], active=focus == OUTPUT_LOG),
        _card_section(state, "Prompt", *one("Prompt"), right_rows["Prompt"], active=focus == "Prompt", bar=True),
        _card_section(state, "Actions", "Actions", actions_rows, right_rows["Actions"], active=focus == "Actions"),
    ]
    left_card = render_card("From Model · Input", left, lw, lh, active=left_active)
    right_card = render_card("To Model · Output", right, rw, rh, active=not left_active)
    return join_cards(left_card, right_card) if split else [*left_card, *right_card]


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
    return {"name": name, "title": title, "lines": lines, "edit": edit_path, "full": full}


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
    step_dir = script.parent if script is not None else (out_path.parent if has_out and out_path is not None else None)
    reasoning = _resolve_step_reasoning(summary=summary, script_path=script, step_dir=step_dir)
    prompt_path = step_dir / STEP_PROMPT_FILE if step_dir is not None else None
    prompt_bytes = _read_bytes(prompt_path)
    script_bytes = _read_bytes(script)
    out_bytes = _read_bytes(out_path) if has_out else b""
    out_text = _step_output_text(out_path, label) if has_out and out_path is not None else ""
    live_data = live.live_text().encode("utf-8") if live is not None else None
    if live_data is not None:
        out_text = _step_output_from_text(live_data.decode("utf-8"), label)
    out_color: str | None = None
    if _use_color():
        if live is not None:
            out_color = _step_output_from_text(live.live_ansi_text(), label, keep_sgr=True)
        elif has_out and out_path is not None:
            out_color = step_output_ansi_text(out_path, label)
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
            sections.append(_section(name, script_bytes, body or ["  (no script)"], script, full))
        elif name == "Output" and live_data is not None:
            live_lines = _format_breakdown_data(
                live.live_operations(), live_data, total_ms=None, failed_step=None, max_width=cols
            )
            running = ["  (running; no operation has finished yet)"]
            sections.append(_section(name, live_data, live_lines or running, None, out_lines, duration_s=live.elapsed()))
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
            sections.append(_section(name, out_bytes, breakdown or empty, out_edit, out_lines, duration_s=run_s))
        elif name in LOG_PANELS:
            sections.append(log_view_section(
                name, views.get(name) or LOG_PANELS[name][0], label=label, sdir=resolved_sdir, step_dir=step_dir,
                script=script, out_path=out_edit, out_text=out_text, reasoning=reasoning, out_color=out_color,
            ))
        else:
            text = prompt_bytes.decode("utf-8", errors="replace")
            lines = [f"  {ln}" for ln in text.splitlines()] or ["  (empty · p: write prompt)"]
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


def model_request_text(sdir: Path | None, label: str) -> str:
    """Exact payload behind this step: API messages before its turn, else the previous step's clipboard copy."""
    chat, idx = _chat_step_turn(sdir, label)
    if idx is not None:
        payload = {"system": chat.get("system"), "messages": list(chat["messages"])[:idx]}
        return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    if sdir is None:
        return ""
    labels = session_history_labels(sdir)
    prior = labels[: labels.index(label)] if label in labels else labels
    if not prior:
        return ""
    prev = prior[-1].split("/", 1)[1]
    if prev == "0":
        return _read_bytes(sdir / "0").decode("utf-8", errors="replace")
    out = _step_dir(sdir, prev) / "out"
    if not out.is_file():
        return ""
    target = resolve_clipboard_target(out, _read_bytes(out).decode("utf-8", errors="replace"))
    prompt = _step_dir(sdir, prev) / STEP_PROMPT_FILE
    extra = [prompt] if prompt.is_file() else []
    return clipboard_payload(target, *extra).decode("utf-8", errors="replace")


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
    out_color: str | None = None,
) -> dict[str, object]:
    """Build a Log panel section for one raw view (input, thinking, response, output, request).

    Output shows the child's SGR colors from out_color when given; Input, Response, and Thinking get line
    highlighting in color terminals. The section data (stats, search, editing) always stays plain text.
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
        data = model_request_text(sdir, label).encode("utf-8")
    elif mode == "response":
        data = model_response_text(sdir, label, step_dir).encode("utf-8")
    else:
        data = model_thinking_text(sdir, label, reasoning).encode("utf-8")
    titles = {key: (title, empty) for key, title, empty in LOG_VIEWS}
    title, empty = titles[mode]
    if mode == "output" and out_path is not None:
        empty = "(empty)"
    raw_lines = data.decode("utf-8", errors="replace").splitlines()
    if mode == "output" and out_color is not None:
        raw_lines = carry_sgr_lines(out_color.splitlines())
    elif mode in ("input", "response", "thinking") and _use_color():
        raw_lines = highlight_raw_lines(raw_lines, script=mode == "input")
    lines = [f"  {ln}" for ln in raw_lines] or [f"  {empty}"]
    section = _section(panel, data, lines, edit)
    num = LOG_VIEW_ORDER.index(mode) + 1
    section["title"] = _section_label(f"{panel} · {num}:{title}", data).rstrip(":")
    return section


def part_log_section(view: InfoViewState, state: PanelState, script: Path | None, source: str) -> dict[str, object]:
    """Log section showing the selected Script part: Input Log for script parts, Output Log for output parts."""
    caption, lines = step_part_lines(
        view.label, view.resolved_sdir, script, view.out_path, view.op_timings, state.cursor, source
    )
    edit = view.out_path if source == "output" else script
    panel = OUTPUT_LOG if source == "output" else INPUT_LOG
    body = [f"  {ln}" for ln in lines] or ["  (empty)"]
    return {"name": panel, "title": f"{panel} · {caption}", "lines": body, "edit": edit, "full": None}


def _log_panel_of(mode: str) -> str:
    return OUTPUT_LOG if mode in LOG_PANELS[OUTPUT_LOG] else INPUT_LOG


def _active_log(view: InfoViewState) -> str:
    """Log panel that Actions scrolls: Input Log while a START STEP awaits execution, Output Log otherwise."""
    return INPUT_LOG if view.kind == "START STEP" and view.live is None else OUTPUT_LOG


def _set_log_view(state: PanelState, mode: str) -> None:
    """Switch the owning Log panel to a raw view, leaving part view; Output starts at its tail."""
    panel = _log_panel_of(mode)
    state.log_view[panel] = mode
    if state.log_part == panel:
        state.log_part = None
    state.scroll[panel] = 10**9 if mode == "output" else 0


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


def _cycle_focus(state: PanelState, order: list[str], step: int) -> None:
    idx = order.index(state.focus) if state.focus in order else 0
    state.focus = order[(idx + step) % len(order)]
    if state.fullscreen is not None:
        state.fullscreen = state.focus if state.focus in FULLSCREEN_PANELS else None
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
        view.kind, view.label, content_w, _use_color(), tuple(sorted(state.log_view.items())), state.log_part,
        state.cursor if state.log_part is not None else None, view.rc, view.duration_s, id(view.cur_summary),
        id(view.cur_findings), view.cur_note, view.cur_edited, view.any_edited, str(script), str(view.out_path),
        live_mark, _dir_sig(step_dir), tuple(_stat_sig(f) for f in session_files),
    )


def _scroll_name(state: PanelState, cur: dict[str, object]) -> str:
    if state.fullscreen is None and state.focus == PARTS_PANEL and state.sub_index(cur) == 1:
        return "Output"
    return state.focus


def _overview_tail(
    view: InfoViewState, state: PanelState, choices: list[tuple[str, str]], actions: list[tuple[str, str]], parts_on: bool
) -> list[str]:
    """Overview footer hints, most important first since the footer is truncated to the terminal width."""
    if view.confirm is not None:
        return [view.confirm[1]]
    tail: list[str] = []
    if state.focus == "Actions" and choices:
        tail.extend([DIALOGUE_HINT, "Up/Down: scroll log"])
    elif parts_on:
        tail.extend([f"Part {state.cursor}/{state.parts}", "Up/Down: select part", "Enter: open part", "Left/Right: column"])
    elif state.focus in LOG_PANELS:
        tail.extend([LOG_VIEW_HINT, "Enter: fullscreen"])
    elif state.focus in FULLSCREEN_PANELS:
        tail.append("Enter: fullscreen")
    if view.live is None:
        tail.append("q: quit")
    tail.append(f"Tab/{PANEL_HOTKEYS_HINT}: panel")
    tail.extend(hint for hint, _ in actions if hint != HISTORY_HINT)
    tail.append(HISTORY_HINT)
    return tail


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
        log_view=dict(state.log_view),
        live=view.live,
    )
    if state.log_part is not None:
        source = "output" if state.log_part == OUTPUT_LOG else "script"
        sections = [
            part_log_section(view, state, script_now, source) if s["name"] == state.log_part else s
            for s in sections
        ]
    return sections


def _run_sections(view: InfoViewState, focus: str | None) -> dict[str, object]:
    state = PanelState()
    lay = SectionLayout()
    search = PagerSearch()
    first = True
    follow_log = False
    meter_sig: tuple[object, ...] | None = None
    meter = ""
    is_edited = False
    sections_key: tuple[object, ...] | None = None
    cached_sections: list[dict[str, object]] = []
    if view.status is None:
        view.status = []
    while True:
        if view.live is not None and view.live.fileno() is None:
            _finish_live(view, state)
            follow_log = False
        if view.live is not None and follow_log:
            state.scroll[OUTPUT_LOG] = 10**9
        cols, rows = _term_size()
        overview = state.fullscreen is None
        content_w = max(20, overview_geometry(cols, rows)[1] - 4) if overview else cols
        script_now = _resolve_info_step_script(view.label, view.resolved_sdir, view.script_path, view.out_path)
        key_now = _sections_key(view, state, script_now, content_w)
        if key_now != sections_key:
            sections_key = key_now
            cached_sections = _build_view_sections(view, state, script_now, content_w)
        sections = list(cached_sections)
        panels = step_panels(sections)
        if focus is not None:
            _focus_from_section(state, panels, focus)
            focus = None
        by_name = {str(p["name"]): p for p in panels}
        cur_sec = by_name[state.focus]["subs"][state.sub_index(by_name[state.focus])] if state.focus in by_name else None
        sec_name = str(cur_sec["name"]) if cur_sec is not None else None
        sec_edit = cur_sec.get("edit") if cur_sec is not None else None
        target = view.edit_target if view.edit_target is not None and view.edit_target.is_file() else None
        edit_path = (sec_edit if sec_edit.is_file() else None) if isinstance(sec_edit, Path) else target
        meta_file = _info_meta_path(view.kind, view.resolved_sdir, script_now, view.out_path)
        prompt_file = _dialogue_prompt_path(view)
        has_prompt = prompt_file is not None and bool(_read_bytes(prompt_file).strip())
        actions = _action_items(view, sec_name, edit_path, meta_file, has_prompt)
        choices = dialogue_choices(view)
        choice_ids = [cid for cid, _ in choices]
        if choice_ids and view.choice not in choice_ids:
            view.choice = default_choice(view, choice_ids)
        panels.append({"name": "Actions", "key": "actions", "subs": [actions_section(diagnostics=action_diagnostics(view, content_w))]})
        by_name["Actions"] = panels[-1]
        if state.focus not in by_name:
            state.focus = "Actions"
        order = [str(p["name"]) for p in panels if p["name"] != "Headers"]
        cur = by_name[state.focus]
        if state.fullscreen is not None and (state.fullscreen != state.focus or state.fullscreen not in by_name):
            state.fullscreen = None
        if state.fullscreen is None:
            state.full_view = False
        sig = (
            view.kind, str(view.out_path), view.live is None, view.any_edited, view.cur_edited,
            *(_stat_sig(f) if f is not None else None for f in (prompt_file, view.out_path, script_now)),
        )
        if sig != meter_sig:
            meter_sig, meter = sig, _meter_line(view)
            is_edited = _info_title_line(
                view.kind, view.label, sdir=view.resolved_sdir, out_path=view.out_path, script_path=script_now,
                edit_target=view.edit_target, rc=view.rc, edited=view.cur_edited,
            )[2]
        badge = phase_badge(
            view.kind, rc=view.rc, duration_s=view.duration_s,
            running_s=view.live.elapsed() if view.live is not None else None,
        )
        top = top_bar_lines(_top_bar_pills(view, edited=is_edited), badge, meter, cols)
        split_focus = len(cur["subs"]) == 2
        has_full = state.fullscreen == PARTS_PANEL and any(isinstance(s.get("full"), list) for s in cur["subs"])
        if state.fullscreen is None:
            body = render_overview(view, state, lay, by_name, choices, cols, rows)
            parts_on = state.focus == PARTS_PANEL and state.parts > 0
            tail = _overview_tail(view, state, choices, actions, parts_on)
            frame = "\033[H" + "\r\n".join(f"{ln}\033[K" for ln in [*top, *body, footer_line(tail, cols)])
            height = state.heights.get(_scroll_name(state, cur), 1)
        else:
            rule, items, sel = render_panel(cur, cols, state, active=True, wrap=True)
            parts_on = state.focus == PARTS_PANEL and state.parts > 0
            tail = ["Esc: overview", *(["Enter: open part"] if parts_on else [])]
            tail.append(("Tab: parts" if state.full_view else "Tab: full") if has_full else f"Tab/{PANEL_HOTKEYS_HINT}: panel")
            if split_focus:
                tail.append("Left/Right: column")
            elif state.focus in LOG_PANELS:
                tail.append(LOG_VIEW_HINT)
            tail.extend(hint for hint, _ in actions)
            if view.confirm is not None:
                tail = [view.confirm[1]]
            frame_kw = {
                "scroll_hint": "Up/Down j/k: select part" if parts_on else "Up/Down j/k PgUp/PgDn: scroll",
                "position_label": f"Part {state.cursor}/{state.parts}" if parts_on else None,
                "always_hint": parts_on,
            }
            header = [*top, rule]
            split_h: int | None = None
            if state.fullscreen == PARTS_PANEL:
                log_name = INPUT_LOG if state.sub_index(cur) == 0 else OUTPUT_LOG
                _, _, vp_probe = _compose_pager_frame(header, [], cols, rows, 0, tail, **frame_kw)
                log_h = max(SECTION_MIN_ROWS, min(lay.cap_for(log_name, rows), vp_probe // 2))
                split_h = max(1, vp_probe - log_h - 1)
                rule, top_rows, _ = render_panel(cur, cols, state, height=split_h, active=True, wrap=True)
                header = [*top, rule]
                log_rule, log_rows, _ = render_panel(by_name[log_name], cols, state, height=log_h, wrap=True)
                items = [*top_rows, *[""] * (split_h - len(top_rows)), log_rule, *log_rows]
                sel = None
            if split_h is not None:
                scroll = 0
            else:
                scroll = _follow_row(state.scroll.get(state.focus, 0), sel, max(1, rows - len(header) - 1), len(items))
            frame, scroll, vp_rows = _compose_pager_frame(header, items, cols, rows, scroll, tail, **frame_kw, search=search)
            if split_h is not None:
                height = split_h
            else:
                state.scroll[state.focus] = scroll
                height = vp_rows
        view.tty_w.write(frame)
        view.tty_w.flush()
        live_fd = view.live.fileno() if view.live is not None else None
        key = _read_pager_key(
            view.tty_r, flush=first, wake_fd=live_fd, timeout=LIVE_TICK_S if view.live is not None else None,
            quit_key="quit",
        )
        first = False
        if key in ("resize", "tick", "wake"):
            if key == "wake" and view.live is not None:
                _pump_live(view.live)
            continue
        if view.confirm is not None:
            pending, view.confirm = view.confirm[0], None
            if key != "copy":
                continue
            if pending == "delete" and sec_name == "Prompt" and edit_path is not None:
                edit_path.unlink(missing_ok=True)
                view.any_edited = True
            elif pending == "leave":
                return {"action": "back", "edited": view.any_edited}
            elif pending == "safety":
                if not _begin_live(view, state):
                    return {"action": "decision", "decision": "yes", "edited": view.any_edited}
                follow_log = True
            else:
                _confirm_choice(view, pending)
            continue
        if state.fullscreen is not None and _handle_search_key(search, key, view.tty_r, view.tty_w):
            continue
        if key == "search":
            state.focus = state.focus if state.focus in FULLSCREEN_PANELS else _active_log(view)
            state.fullscreen = state.focus
            state.full_view = False
            _handle_search_key(search, key, view.tty_r, view.tty_w)
            continue
        if view.live is not None and (key in HISTORY_NAV or key in ("back", "quit")):
            view.status = [LIVE_LEAVE_HINT]
            continue
        if key in HISTORY_NAV:
            return {"action": "history", "nav": key, "edited": view.any_edited}
        actions_focus = state.focus == "Actions"
        if choices and actions_focus and key in ("left", "right"):
            idx = choice_ids.index(str(view.choice))
            view.choice = choice_ids[(idx + (1 if key == "right" else -1)) % len(choice_ids)]
            continue
        picked = _dialogue_hotkey(choice_ids, key) if choices else None
        if picked is None and choices and actions_focus and key == "enter":
            picked = str(view.choice)
        if picked is not None:
            if picked == "yes" and view.dialogue == "start":
                if view.cur_findings:
                    view.confirm = ("safety", SAFETY_CONFIRM)
                elif _begin_live(view, state):
                    follow_log = True
                else:
                    return {"action": "decision", "decision": "yes", "edited": view.any_edited}
                continue
            if picked == "prompt_only" and view.dialogue == "start":
                _skip_with_prompt(view, state)
                continue
            res = _activate_choice(view, picked)
            if res is not None:
                return res
            continue
        if actions_focus and key in SCROLL_KEYS:
            log_name = _active_log(view)
            new_scroll = _apply_pager_scroll(key, state.scroll.get(log_name, 0), state.heights.get(log_name, 1))
            if new_scroll is not None:
                state.scroll[log_name] = new_scroll
                if log_name == OUTPUT_LOG:
                    follow_log = key == "bottom"
            continue
        parts_log = INPUT_LOG if state.sub_index(cur) == 0 else OUTPUT_LOG
        if parts_on and key in ("down", "up", "top", "bottom"):
            state.cursor = {"down": state.cursor + 1, "up": max(1, state.cursor - 1), "top": 1, "bottom": state.parts}[key]
            state.scroll[parts_log] = 0
            continue
        if parts_on and key == "enter" and state.log_part != parts_log:
            state.log_part = parts_log
            state.scroll[parts_log] = 0
            continue
        if parts_on and key == "enter":
            source = "output" if state.sub_index(cur) == 1 else "script"
            state.cursor, cb = _open_operation_viewer(view, state.cursor, source)
            rej = _reject(view, cb)
            if rej:
                return rej
            continue
        if key in LOG_VIEW_KEYS:
            _set_log_view(state, LOG_VIEW_KEYS[key])
            continue
        if key in ("left", "right") and state.focus in LOG_PANELS:
            modes = LOG_PANELS[state.focus]
            cur_mode = state.log_view.get(state.focus)
            idx = modes.index(cur_mode) if cur_mode in modes else 0
            _set_log_view(state, modes[(idx + (1 if key == "right" else -1)) % len(modes)])
            continue
        if key == "log":
            _select_panel(state, OUTPUT_LOG if state.focus == INPUT_LOG else INPUT_LOG)
            continue
        if key == "prompt":
            _edit_dialogue_prompt(view)
            continue
        if key in PANEL_KEYS or key == "output":
            name = PANEL_KEYS.get(key, PARTS_PANEL)
            if name in by_name:
                _select_panel(state, name, 1 if key == "output" else None)
                continue
        if key == "tab" and has_full:
            state.full_view = not state.full_view
            state.scroll[state.focus] = 0
            continue
        if key in ("tab", "shift_tab"):
            _cycle_focus(state, order, 1 if key == "tab" else -1)
            continue
        if key in ("left", "right"):
            if split_focus:
                state.subs[state.focus] = 0 if key == "left" else 1
            continue
        if key == "enter" and state.fullscreen is None and state.focus in FULLSCREEN_PANELS:
            state.fullscreen = state.focus
            continue
        if state.fullscreen is None and key in ("grow", "shrink"):
            if state.focus in ("Reasoning", PARTS_PANEL, "Prompt"):
                grown = state.heights.get(_scroll_name(state, cur), 1) + (1 if key == "grow" else -1)
                lay.set_cap(state.focus, grown, rows)
            continue
        if key == "delete" and sec_name == "Prompt" and edit_path is not None:
            view.confirm = ("delete", DELETE_CONFIRM)
            continue
        scroll_name = _scroll_name(state, cur)
        new_scroll = _apply_pager_scroll(key, state.scroll.get(scroll_name, 0), height)
        if new_scroll is not None:
            state.scroll[scroll_name] = new_scroll
            if scroll_name == OUTPUT_LOG:
                follow_log = key == "bottom"
        elif key in ("edit", "edit_external") and edit_path is not None:
            rej = _reject(view, _edit_for_key(view, edit_path, key))
            if rej:
                return rej
        elif key == "meta":
            _open_meta(view, meta_file)
        elif key == "copy" and view.allow_copy:
            return {"action": "copy", "edited": view.any_edited}
        elif key == "quit":
            view.confirm = ("leave", LEAVE_CONFIRM)
        elif key == "back" and state.fullscreen is None:
            return {"action": "back", "edited": view.any_edited}
        elif key in ("back", "esc") and state.fullscreen is not None:
            if state.fullscreen in LOG_PANELS and state.full_return in by_name:
                state.focus = state.fullscreen = str(state.full_return)
            else:
                state.fullscreen = None
                if state.focus == "Headers":
                    state.focus = "Actions"
            state.full_return = None
            state.full_view = False
