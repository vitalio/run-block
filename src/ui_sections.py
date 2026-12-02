PANELS = (
    ("Headers", "headers", ("Session Headers", "Step Headers")),
    ("Reasoning", "reasoning", ("Reasoning",)),
    ("Script", "script", ("Script", "Output")),
    ("Log", "log", ("Log",)),
    ("Prompt", "prompt", ("Prompt",)),
    ("Actions", "actions", ("Actions",)),
)
PANEL_KEYS = {key: name for name, key, _ in PANELS}
PANEL_HOTKEYS_HINT = "/".join(key[0] for _, key, _ in PANELS)
FULLSCREEN_PANELS = frozenset(name for name, _, _ in PANELS if name != "Actions")
HEADER_SECTIONS = PANELS[0][2]
PARTS_PANEL = "Script"
SECTION_TITLES = {"Script": "Input"}
SECTION_OVERVIEW_ROW_DIVISOR = 3
SPLIT_PANEL_MIN_COLS = 80
_RULE_ACTIVE_STYLE = "\033[1m"
_PART_PEER_STYLE = "\033[2;7m"
_SESSION_COLUMN_KEYS = frozenset({
    "session", "next-block", "date", "created", "sandbox", "completed", "completed-note",
})
_STEP_COLUMN_KEYS = frozenset({
    "step", "started", "stats", "workdir", "renumbered", "exit", "error", "fix", "script", "script-orig",
    "output", "output-orig", "meta",
})

SECTION_MIN_ROWS = 2
LOG_PANEL = "Log"
LOG_VIEWS = (
    ("input", "Input", "(no script)"),
    ("output", "Output", "(no output)"),
    ("request", "Request", "(no model request recorded)"),
    ("response", "Response", "(no model reply recorded)"),
    ("thinking", "Thinking", "(no reasoning)"),
)
LOG_VIEW_ORDER = tuple(key for key, _, _ in LOG_VIEWS)
LOG_VIEW_KEYS = {f"log_{idx}": key for idx, key in enumerate(LOG_VIEW_ORDER, 1)}
LOG_VIEW_HINT = f"1-{len(LOG_VIEWS)} Left/Right: log view"
LOG_VIEW_ACTION = (
    f"1-{len(LOG_VIEWS)} Left/Right",
    "switch the Log view: " + "/".join(title for _, title, _ in LOG_VIEWS),
)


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
    """Step view focus: focused panel and column, per-panel scroll, shared part cursor, fullscreen and Log modes."""

    __slots__ = (
        "focus", "subs", "scroll", "cursor", "parts", "fullscreen", "full_view", "log_view", "log_part", "full_return",
    )

    def __init__(self) -> None:
        self.focus = "Actions"
        self.subs = {}
        self.scroll = {"Log": 10**9}
        self.cursor = 1
        self.parts = 0
        self.fullscreen = None
        self.full_view = False
        self.log_view: str | None = None
        self.log_part = False
        self.full_return: str | None = None

    def sub_index(self, panel: dict[str, object]) -> int:
        return max(0, min(len(panel["subs"]) - 1, self.subs.get(str(panel["name"]), 0)))


def _split_widths(cols: int, split_pct: int = 50) -> tuple[int, int]:
    sep_w = display_width(" │ " if _supports_utf8() else " | ")
    left_w = max(1, (cols - sep_w) * split_pct // 100)
    return left_w, max(1, cols - sep_w - left_w)


def step_section_names(kind: str, has_prompt: bool, has_out: bool = False) -> list[str]:
    prompt = ["Prompt"] if has_prompt else []
    head = list(HEADER_SECTIONS)
    if kind == "START STEP":
        return [*head, "Reasoning", "Script", "Output", "Log", *(prompt if has_out else [])]
    if kind == "END STEP":
        return [*head, "Reasoning", "Script", "Output", "Log", *prompt]
    return [*head, "Script", "Output", "Log"]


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
        return f"{_PART_PEER_STYLE}{_fit_cell(plain, width)}{_ANSI_RESET}"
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
    columns = [
        [str(ln) for ln in (sec["full"] if full_view and isinstance(sec.get("full"), list) else sec["lines"])]
        for sec in subs
    ]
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
                body.extend(expand_section_lines({"lines": col}, cols))
            else:
                body.extend(_single_row(ln, cols) for ln in col)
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


def render_panels_overview(
    panels: list[dict[str, object]], cols: int, rows: int, state: PanelState, layout: SectionLayout
) -> tuple[list[str], dict[str, tuple[int, int]]]:
    items: list[str] = []
    spans: dict[str, tuple[int, int]] = {}
    for panel in panels:
        if items:
            items.append("")
        name = str(panel["name"])
        start = len(items)
        rule, body, _ = render_panel(
            panel, cols, state, height=layout.cap_for(name, rows), active=name == state.focus
        )
        items.append(rule)
        items.extend(body)
        spans[name] = (start, len(items))
    return items, spans


def _follow_span(top: int, span: tuple[int, int], viewport: int) -> int:
    start, end = span
    if start < top or end - start >= viewport:
        return start
    return max(top, end - viewport)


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
    log_view: str | None = None,
    live: object | None = None,
) -> list[dict[str, object]]:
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
    prompt_path = step_prompt_path(out_path) if has_out and out_path is not None else None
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
    header_columns = dict(zip(HEADER_SECTIONS, split_header_columns(hdr_kv, resolved_sdir)))
    sections: list[dict[str, object]] = []
    for name in step_section_names(kind, bool(prompt_bytes.strip()), has_out):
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
            empty = ["  (no operation timings)"] if has_out else ["  (no output)"]
            sections.append(_section(name, out_bytes, breakdown or empty, out_edit, out_lines, duration_s=run_s))
        elif name == "Log":
            sections.append(log_view_section(
                log_view or default_log_view(kind), label=label, sdir=resolved_sdir, step_dir=step_dir,
                script=script, out_path=out_edit, out_text=out_text, reasoning=reasoning,
            ))
        else:
            text = prompt_bytes.decode("utf-8", errors="replace")
            sections.append(_section(name, prompt_bytes, [f"  {ln}" for ln in text.splitlines()], prompt_path))
    return sections


def default_log_view(kind: str) -> str:
    return "input" if kind == "START STEP" else "output"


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
    mode: str,
    *,
    label: str,
    sdir: Path | None,
    step_dir: Path | None,
    script: Path | None,
    out_path: Path | None,
    out_text: str,
    reasoning: str,
) -> dict[str, object]:
    """Build the Log panel section for one raw view (input, output, request, response, thinking)."""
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
    lines = [f"  {ln}" for ln in data.decode("utf-8", errors="replace").splitlines()] or [f"  {empty}"]
    section = _section(LOG_PANEL, data, lines, edit)
    section["title"] = _section_label(f"Log · {title}", data).rstrip(":")
    return section


def part_log_section(view: InfoViewState, state: PanelState, script: Path | None) -> dict[str, object]:
    """Log panel section showing the selected Script part of the focused column."""
    source = "output" if state.subs.get(PARTS_PANEL, 0) == 1 else "script"
    caption, lines = step_part_lines(
        view.label, view.resolved_sdir, script, view.out_path, view.op_timings, state.cursor, source
    )
    edit = view.out_path if source == "output" else script
    body = [f"  {ln}" for ln in lines] or ["  (empty)"]
    return {"name": LOG_PANEL, "title": f"Log · {caption}", "lines": body, "edit": edit, "full": None}


def _set_log_view(state: PanelState, mode: str) -> None:
    """Switch Log to a raw view, leaving part view; Output starts at its tail."""
    state.log_view = mode
    state.log_part = False
    state.scroll[LOG_PANEL] = 10**9 if mode == "output" else 0


DIALOGUE_QUESTIONS = {"start": "Execute this block?", "running": "Block is running in place.", "end": "What next?"}
RUNNING_CHOICES = (("interrupt", "Interrupt (SIGINT)"),)
LIVE_TICK_S = 0.5
LIVE_PUMP_BUDGET_S = 0.05
LIVE_LEAVE_HINT = "Block is running; wait for it to finish or choose Interrupt (SIGINT)"
PROMPT_CHOICE = ("prompt", "Write / edit prompt")
END_STEP_CHOICES = (
    ("copy", "Copy to clipboard"),
    ("paste", "Paste from clipboard"),
    PROMPT_CHOICE,
    ("done", "Complete session (--done)"),
)
DIALOGUE_HINT = "Up/Down Enter: choose"
DONE_NOTE_PROMPT = "Completion note (optional; Enter: complete, Esc: cancel): "


def dialogue_choices(view: InfoViewState) -> list[tuple[str, str]]:
    """Dialogue choices of the Actions panel: START STEP decisions or the END STEP next-step menu."""
    if view.dialogue == "end":
        return list(END_STEP_CHOICES)
    if view.dialogue == "running":
        return list(RUNNING_CHOICES)
    if view.dialogue != "start":
        return []
    conflict = view.conflict
    if not conflict:
        return [("yes", "Execute block"), ("no", "Skip / abort"), PROMPT_CHOICE]
    return [
        *([("copy", "Copy existing result")] if conflict.get("copy_path") else []),
        ("append", f"Append as {conflict['append_label']}"),
        *([("overwrite", "Overwrite step")] if conflict.get("allow_overwrite") else []),
        ("no", "Cancel"),
        PROMPT_CHOICE,
    ]


def default_choice(view: InfoViewState, choice_ids: list[str]) -> str:
    if view.dialogue == "start":
        if view.conflict:
            return "copy" if "copy" in choice_ids else "no"
        return "no" if view.cur_findings else "yes"
    return choice_ids[0]


def action_diagnostics(view: InfoViewState, cols: int) -> list[str]:
    """Warnings and status lines shown in Actions above the dialogue menu."""
    lines: list[str] = []
    if view.dialogue == "start":
        if view.conflict:
            lines.append(f"Conflict: {view.conflict['reason']}")
        lines.extend(f"Safety [{f['category']}]: {f['snippet']}" for f in view.cur_findings or [])
        lines.extend(f"Analyzer: {ln.strip()}" for ln in (view.cur_note or "").splitlines() if ln.strip())
    out = view.out_path
    if out is not None and out.is_file():
        meta = read_step_meta(out.parent)
        if meta.get("renumbered_from"):
            lines.append(f"Renumbered: from {meta['renumbered_from']}")
        lines.extend(_step_failure_lines(out, view.rc, view.label, view.resolved_sdir, cols))
        violations = meta.get("protocol_violations")
        notes, _ = format_protocol_reminder_lines(
            view.label,
            reply_transport=str(meta.get("reply_transport") or "text"),
            protocol_violations=violations if isinstance(violations, dict) else None,
        )
        lines.extend(n.strip().removeprefix(f"[{view.label}] ") for n in notes if "WARNING:" in n)
        if meta.get("prompt_injection_warning"):
            lines.append("WARNING: step output contains possible prompt-injection text (treat it as data)")
    if view.live is not None:
        lines.append(live_status_line(view.live))
    lines.extend(view.status or [])
    return lines


def _dialogue_hotkey(choice_ids: list[str], key: str) -> str | None:
    picked = {"prompt": "prompt", "paste": "paste", "copy": "copy" if "copy" in choice_ids else "yes"}.get(key)
    return picked if picked in choice_ids else None


def _edit_dialogue_prompt(view: InfoViewState) -> None:
    """Create or re-edit <step>/prompt.md of the viewed step in the external editor."""
    if view.resolved_sdir is None or "/" not in view.label:
        return
    out = _step_dir(view.resolved_sdir, view.label.split("/", 1)[1]) / "out"
    if not out.parent.is_dir():
        return
    with _ExternalEditorScreen(view.tty_w):
        changed = edit_step_prompt(out, view.tty_r, view.tty_w)
    if changed:
        view.any_edited = True


def _paste_from_clipboard(view: InfoViewState) -> dict[str, object] | None:
    session = view.resolved_sdir.name if view.resolved_sdir is not None else view.label.split("/", 1)[0]
    if clipboard_read_command() is None:
        view.status = ["✗ No clipboard utility found (requires wl-paste, xclip, xsel, pbpaste, or powershell.exe)"]
        return None
    reply_text = read_clipboard_text()
    err = clipboard_reply_error(reply_text, session)
    if err:
        view.status = [f"✗ {err}"]
        return None
    return {"action": "paste", "reply": reply_text, "session": session, "edited": view.any_edited}


def _complete_session(view: InfoViewState) -> dict[str, object] | None:
    sdir = view.resolved_sdir
    if sdir is None:
        return None
    if is_session_completed(sdir):
        view.status = [f"✓ Session {sdir.name} is already completed"]
        return None
    note = _prompt_footer_input(view.tty_r, view.tty_w, prefix=DONE_NOTE_PROMPT)
    if note is None:
        view.status = ["✗ Session completion canceled"]
        return None
    set_session_completed(sdir, note=note.strip() or None)
    return {"action": "done", "session": sdir.name, "edited": view.any_edited}


def _activate_choice(view: InfoViewState, choice: str) -> dict[str, object] | None:
    """Run a dialogue choice; returns the view result when the choice leaves the step view."""
    if choice == "prompt":
        _edit_dialogue_prompt(view)
        return None
    if view.dialogue == "running":
        if choice == "interrupt" and view.live is not None:
            view.live.interrupt()
            view.status = ["✗ Interrupt (SIGINT) sent to the running block"]
        return None
    if view.dialogue == "start":
        return {"action": "decision", "decision": choice, "edited": view.any_edited}
    if choice == "copy":
        if view.out_path is not None:
            view.status = [copy_step_result(view.out_path)]
        view.choice = "paste"
        return None
    if choice == "paste":
        return _paste_from_clipboard(view)
    if choice == "done":
        return _complete_session(view)
    return None


def live_status_line(live) -> str:
    """Actions status of a running step: elapsed time and the operation in progress."""
    line = f"Running: {format_duration(live.elapsed())}"
    op = live.active_operation()
    if op:
        tag = str(op.get("tag") or "")
        desc = str(op.get("desc") or "").replace("\n", " ").strip()
        line += f" · operation {op.get('step')}" + (f" [{tag}]" if tag else "") + (f" {desc}" if desc else "")
    return line


def _pump_live(live) -> None:
    """Read the child output that is ready now, time-boxed so keys and resizes stay responsive."""
    deadline = time.monotonic() + LIVE_PUMP_BUDGET_S
    while live.read_chunk() and time.monotonic() < deadline:
        fd = live.fileno()
        if fd is None:
            return
        try:
            ready, _, _ = select.select([fd], [], [], 0)
        except (InterruptedError, OSError):
            return
        if not ready:
            return


def _begin_live(view: InfoViewState, state: PanelState) -> bool:
    """Start the approved step in place (script executing); False when the executor defers to the inline run."""
    live = view.executor() if view.executor is not None else None
    view.executor = None
    if live is None:
        return False
    view.live = live
    view.dialogue = "running"
    view.choice = None
    view.status = []
    state.focus = "Actions"
    state.fullscreen = None
    _set_log_view(state, "output")
    return True


def _finish_live(view: InfoViewState, state: PanelState) -> None:
    """Turn the finished in-place run into END STEP (step overview) with the Copy/Paste dialogue on Copy."""
    live = view.live
    view.live = None
    live.finish()
    out = live.out_path
    view.kind = "END STEP"
    view.out_path = view.edit_target = out
    view.rc, view.duration_s = live.rc, live.duration_s
    view.op_timings, view.failed_step = live.op_timings, live.failed_step
    view.cur_summary, view.cur_findings, view.cur_note, view.cur_edited = None, None, "", None
    view.allow_copy = True
    view.on_edit_callback = None
    view.dialogue = "end"
    view.choice = "copy"
    view.status = []
    view.reopen = {
        "title_kind": "END STEP",
        "label": view.label,
        "sdir": view.resolved_sdir,
        "out_path": out,
        "script_path": view.script_path,
        "edit_target": out,
        "rc": live.rc,
        "duration_s": live.duration_s,
        "op_timings": live.op_timings,
        "failed_step": live.failed_step,
        "allow_copy": True,
        "dialogue": "end",
    }
    state.focus = "Actions"
    state.fullscreen = None
    state.full_view = False
    state.log_part = False
    _set_log_view(state, "output")


def _action_items(
    view: InfoViewState, sec_name: str | None, edit_path: Path | None, meta_file: Path | None, has_prompt: bool
) -> list[tuple[str, str]]:
    items: list[tuple[str, str]] = []
    if edit_path is not None:
        items.append(("e(dit)", f"edit {edit_path.name} (E: external editor)"))
        if sec_name == "Prompt":
            items.append(("d(elete)", "delete the saved prompt"))
    if view.allow_copy and not has_prompt and view.edit_target is not None and view.edit_target.is_file():
        items.append(("p(rompt)", "write a prompt for the next reply"))
    if meta_file is not None:
        items.append(("m(eta)", f"open {meta_file.name}"))
    if view.allow_copy and not view.dialogue:
        items.append(("y: copy", "copy the step result and exit"))
    items.append((HISTORY_HINT, "browse the session steps"))
    return items


def actions_section(
    items: list[tuple[str, str]],
    *,
    diagnostics: list[str] | None = None,
    question: str | None = None,
    choices: list[tuple[str, str]] | None = None,
    selected: str | None = None,
) -> dict[str, object]:
    """Actions panel: diagnostics, then the dialogue question and choices (selected row marked), then key hints."""
    lines = [f"  {ln}" for ln in diagnostics or []]
    sel: int | None = None
    if question and choices:
        if lines:
            lines.append("")
        lines.append(f"  {_key_text(question)}")
        mark = "›" if _supports_utf8() else ">"
        for cid, text in choices:
            if cid == selected:
                sel = len(lines)
                row = f"  {mark} {text}"
                lines.append(f"\033[7m{row}{_ANSI_RESET}" if _use_color() else row)
            else:
                lines.append(f"    {text}")
        lines.append("")
    rows = [*items, LOG_VIEW_ACTION, ("+/-", "grow or shrink the focused panel")]
    width = max(display_width(hint) for hint, _ in rows)
    lines.extend(f"  {_key_text(hint + ' ' * (width - display_width(hint)))}  {desc}" for hint, desc in rows)
    section = _section("Actions", b"", lines, None)
    section["sel"] = sel
    return section


def _reject(view: InfoViewState, cb: dict[str, object] | None) -> dict[str, object] | None:
    if cb and cb.get("reject_msg"):
        return {"action": "reject", "edited": view.any_edited, "reject_msg": cb["reject_msg"]}
    return None


def _focus_from_section(state: PanelState, panels: list[dict[str, object]], section: str) -> None:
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
    """Focus a panel; selecting the focused panel again toggles its fullscreen mode when supported."""
    if name == state.focus and sub is None:
        state.fullscreen = None if state.fullscreen == name or name not in FULLSCREEN_PANELS else name
    else:
        state.full_return = state.fullscreen if name == LOG_PANEL and state.fullscreen == PARTS_PANEL else None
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


def _run_sections(view: InfoViewState, focus: str | None) -> dict[str, object]:
    state = PanelState()
    lay = SectionLayout()
    search = PagerSearch()
    ov_scroll = 0
    followed: tuple[str, tuple[int, int]] | None = None
    confirm_delete = False
    first = True
    follow_log = False
    if view.status is None:
        view.status = []
    while True:
        if view.live is not None and view.live.fileno() is None:
            _finish_live(view, state)
            follow_log = False
        if view.live is not None and follow_log:
            state.scroll[LOG_PANEL] = 10**9
        cols, rows = _term_size()
        if state.log_view is None:
            _set_log_view(state, default_log_view(view.kind))
        script_now = _resolve_info_step_script(view.label, view.resolved_sdir, view.script_path, view.out_path)
        sections = build_step_sections(
            kind=view.kind,
            label=view.label,
            cols=cols,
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
            log_view=state.log_view,
            live=view.live,
        )
        if state.log_part:
            sections = [part_log_section(view, state, script_now) if s["name"] == LOG_PANEL else s for s in sections]
        panels = step_panels(sections)
        if focus is not None:
            _focus_from_section(state, panels, focus)
            focus = None
        by_name = {str(p["name"]): p for p in panels}
        if state.focus not in by_name:
            state.focus = "Actions"
        cur_sec = by_name[state.focus]["subs"][state.sub_index(by_name[state.focus])] if state.focus in by_name else None
        sec_name = str(cur_sec["name"]) if cur_sec is not None else None
        sec_edit = cur_sec.get("edit") if cur_sec is not None else None
        target = view.edit_target if view.edit_target is not None and view.edit_target.is_file() else None
        edit_path = (sec_edit if sec_edit.is_file() else None) if isinstance(sec_edit, Path) else target
        meta_file = _info_meta_path(view.kind, view.resolved_sdir, script_now, view.out_path)
        actions = _action_items(view, sec_name, edit_path, meta_file, "Prompt" in by_name)
        choices = dialogue_choices(view)
        choice_ids = [cid for cid, _ in choices]
        if choice_ids and view.choice not in choice_ids:
            view.choice = default_choice(view, choice_ids)
        actions_sec = actions_section(
            actions,
            diagnostics=action_diagnostics(view, cols),
            question=DIALOGUE_QUESTIONS.get(str(view.dialogue)),
            choices=choices,
            selected=view.choice,
        )
        panels.append({"name": "Actions", "key": "actions", "subs": [actions_sec]})
        by_name["Actions"] = panels[-1]
        order = [str(p["name"]) for p in panels]
        cur = by_name[state.focus]
        if state.fullscreen != state.focus or state.fullscreen not in by_name:
            state.fullscreen = None
        if state.fullscreen is None:
            state.full_view = False
        title_line, _, _ = _info_title_line(
            view.kind,
            view.label,
            sdir=view.resolved_sdir,
            out_path=view.out_path,
            script_path=script_now,
            edit_target=view.edit_target,
            rc=view.rc,
            edited=view.cur_edited,
        )
        split_focus = len(cur["subs"]) == 2
        has_full = state.fullscreen == PARTS_PANEL and any(isinstance(s.get("full"), list) for s in cur["subs"])
        if state.fullscreen is None:
            items, spans = render_panels_overview(panels, cols, rows, state, lay)
            if followed != (state.focus, spans[state.focus]):
                followed = (state.focus, spans[state.focus])
                ov_scroll = _follow_span(ov_scroll, spans[state.focus], max(1, rows - 2))
            header = [title_line]
            sel = None
        else:
            rule, items, sel = render_panel(cur, cols, state, active=True, wrap=True)
            header = [title_line, rule]
        parts_on = state.focus == PARTS_PANEL and state.parts > 0
        tail = ["Enter: open part"] if parts_on else []
        if not parts_on and state.fullscreen is None and state.focus in FULLSCREEN_PANELS:
            tail.append("Enter: fullscreen")
        tail.append(("Tab: parts" if state.full_view else "Tab: full") if has_full else f"Tab/{PANEL_HOTKEYS_HINT}: panel")
        if split_focus:
            tail.append("Left/Right: column")
        if state.focus == LOG_PANEL and state.fullscreen is None:
            tail.append(LOG_VIEW_HINT)
        if choices and state.focus == "Actions":
            tail.append(DIALOGUE_HINT)
        if state.fullscreen is None:
            tail.extend([] if view.live is not None else ["Esc: back"])
        else:
            tail.extend([*(hint for hint, _ in actions), "Esc: overview"])
        if confirm_delete:
            tail = ["Delete prompt? [y/N]"]
        frame_kw = {
            "scroll_hint": "Up/Down j/k: select part" if parts_on else "Up/Down j/k PgUp/PgDn: scroll",
            "position_label": f"Part {state.cursor}/{state.parts}" if parts_on else None,
            "always_hint": parts_on,
        }
        split_h: int | None = None
        if state.fullscreen == PARTS_PANEL and LOG_PANEL in by_name:
            _, _, vp_probe = _compose_pager_frame(header, [], cols, rows, 0, tail, **frame_kw)
            log_h = max(SECTION_MIN_ROWS, min(lay.cap_for(LOG_PANEL, rows), vp_probe // 2))
            split_h = max(1, vp_probe - log_h - 1)
            rule, top_rows, _ = render_panel(cur, cols, state, height=split_h, active=True, wrap=True)
            header = [title_line, rule]
            log_rule, log_rows, _ = render_panel(by_name[LOG_PANEL], cols, state, height=log_h, wrap=True)
            items = [*top_rows, *[""] * (split_h - len(top_rows)), log_rule, *log_rows]
            sel = None
        if state.fullscreen is None:
            scroll = ov_scroll
        elif split_h is not None:
            scroll = 0
        else:
            scroll = _follow_row(state.scroll.get(state.focus, 0), sel, max(1, rows - len(header) - 1), len(items))
        frame, scroll, vp_rows = _compose_pager_frame(
            header, items, cols, rows, scroll, tail, **frame_kw, search=search
        )
        if state.fullscreen is None:
            ov_scroll = scroll
            height = lay.cap_for(state.focus, rows)
        elif split_h is not None:
            height = split_h
        else:
            state.scroll[state.focus] = scroll
            height = vp_rows
        view.tty_w.write(frame)
        view.tty_w.flush()
        live_fd = view.live.fileno() if view.live is not None else None
        key = _read_pager_key(
            view.tty_r, flush=first, wake_fd=live_fd, timeout=LIVE_TICK_S if view.live is not None else None
        )
        first = False
        if key in ("resize", "tick", "wake"):
            if key == "wake" and view.live is not None:
                _pump_live(view.live)
            continue
        if confirm_delete:
            confirm_delete = False
            if key == "copy" and sec_name == "Prompt" and edit_path is not None:
                edit_path.unlink(missing_ok=True)
                view.any_edited = True
            continue
        if _handle_search_key(search, key, view.tty_r, view.tty_w):
            continue
        if view.live is not None and (key in HISTORY_NAV or (key in ("back", "esc") and state.fullscreen is None)):
            view.status = [LIVE_LEAVE_HINT]
            continue
        if key in HISTORY_NAV:
            return {"action": "history", "nav": key, "edited": view.any_edited}
        if choices and state.focus == "Actions" and key in ("up", "down"):
            idx = choice_ids.index(str(view.choice))
            view.choice = choice_ids[(idx + (1 if key == "down" else -1)) % len(choice_ids)]
            continue
        picked = _dialogue_hotkey(choice_ids, key) if choices else None
        if picked is None and choices and state.focus == "Actions" and key == "enter":
            picked = str(view.choice)
        if picked is not None:
            if picked == "yes" and view.dialogue == "start" and _begin_live(view, state):
                follow_log = True
                continue
            res = _activate_choice(view, picked)
            if res is not None:
                return res
            continue
        if parts_on and key in ("down", "up", "top", "bottom"):
            state.cursor = {"down": state.cursor + 1, "up": max(1, state.cursor - 1), "top": 1, "bottom": state.parts}[key]
            state.scroll[LOG_PANEL] = 0
            continue
        if parts_on and key == "enter" and not state.log_part:
            state.log_part = True
            state.scroll[LOG_PANEL] = 0
            continue
        if parts_on and key == "enter":
            source = "output" if state.sub_index(cur) == 1 else "script"
            state.cursor, cb = _open_operation_viewer(view, state.cursor, source)
            rej = _reject(view, cb)
            if rej:
                return rej
            continue
        if key in LOG_VIEW_KEYS or (key in ("left", "right") and state.focus == LOG_PANEL):
            idx = LOG_VIEW_ORDER.index(state.log_view) if state.log_view in LOG_VIEW_ORDER else 0
            shift = 1 if key == "right" else -1
            _set_log_view(state, LOG_VIEW_KEYS.get(key) or LOG_VIEW_ORDER[(idx + shift) % len(LOG_VIEW_ORDER)])
            continue
        if key in PANEL_KEYS or key == "output":
            name = PANEL_KEYS.get(key, PARTS_PANEL)
            if name in by_name:
                _select_panel(state, name, 1 if key == "output" else None)
                continue
        if key == "prompt" and view.allow_copy and target is not None:
            rej = _reject(view, _prompt_artifact(view, target))
            if rej:
                return rej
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
            lay.set_cap(state.focus, lay.cap_for(state.focus, rows) + (1 if key == "grow" else -1), rows)
            continue
        if key == "delete" and sec_name == "Prompt" and edit_path is not None:
            confirm_delete = True
            continue
        new_scroll = _apply_pager_scroll(key, state.scroll.get(state.focus, 0), height)
        if new_scroll is not None:
            state.scroll[state.focus] = new_scroll
            if state.focus == LOG_PANEL:
                follow_log = key == "bottom"
        elif key in ("edit", "edit_external") and edit_path is not None:
            rej = _reject(view, _edit_for_key(view, edit_path, key))
            if rej:
                return rej
        elif key == "meta":
            _open_meta(view, meta_file)
        elif key == "copy" and view.allow_copy:
            return {"action": "copy", "edited": view.any_edited}
        elif key in ("back", "esc"):
            if state.fullscreen is None:
                return {"action": "back", "edited": view.any_edited}
            if state.fullscreen == LOG_PANEL and state.full_return in by_name:
                state.focus = state.fullscreen = str(state.full_return)
            else:
                state.fullscreen = None
            state.full_return = None
            state.full_view = False
