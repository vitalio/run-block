SECTION_HOTKEYS = {
    "headers": "Headers",
    "reasoning": "Reasoning",
    "script": "Script",
    "output": "Output",
    "log": "Log",
    "prompt": "Prompt",
}
SECTION_OVERVIEW_ROW_DIVISOR = 3
SPLIT_PANEL_MIN_COLS = 80
PARTS_SECTIONS = ("Script", "Output")
_SESSION_COLUMN_KEYS = frozenset({
    "session", "next-block", "date", "created", "sandbox", "completed", "completed-note",
})
_STEP_COLUMN_KEYS = frozenset({
    "step", "started", "stats", "workdir", "renumbered", "exit", "error", "fix", "script", "script-orig",
    "output", "output-orig", "meta",
})

SECTION_MIN_ROWS = 2
SPLIT_MIN_PCT = 20
SPLIT_MAX_PCT = 80
SPLIT_STEP_PCT = 5


class SectionLayout:
    """Overview pane geometry: per-section row caps, the Script │ Output split, and an active mouse drag."""

    __slots__ = ("caps", "split_pct", "drag")

    def __init__(self) -> None:
        self.caps = {}
        self.split_pct = 50
        self.drag = None

    def cap_for(self, name: str, rows: int) -> int:
        return self.caps.get(name, max(3, rows // SECTION_OVERVIEW_ROW_DIVISOR))

    def set_cap(self, name: str, cap: int, rows: int) -> None:
        self.caps[name] = max(SECTION_MIN_ROWS, min(max(SECTION_MIN_ROWS, rows - 2), cap))

    def move_split(self, delta: int) -> None:
        self.split_pct = max(SPLIT_MIN_PCT, min(SPLIT_MAX_PCT, self.split_pct + delta))

    def split_from_x(self, x: int, cols: int) -> None:
        self.split_pct = max(SPLIT_MIN_PCT, min(SPLIT_MAX_PCT, round(100 * x / max(1, cols))))


def _split_widths(cols: int, split_pct: int = 50) -> tuple[int, int]:
    sep_w = display_width(" │ " if _supports_utf8() else " | ")
    left_w = max(1, (cols - sep_w) * split_pct // 100)
    return left_w, max(1, cols - sep_w - left_w)


def step_section_names(kind: str, has_prompt: bool, has_out: bool = False) -> list[str]:
    prompt = ["Prompt"] if has_prompt else []
    if kind == "START STEP":
        return ["Headers", "Reasoning", "Script", *(["Output", "Log", *prompt] if has_out else [])]
    if kind == "END STEP":
        return ["Headers", "Reasoning", "Script", "Output", "Log", *prompt]
    return ["Headers", "Script", "Output", "Log"]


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


def render_header_columns(left: list[str], right: list[str], cols: int) -> list[str]:
    titles = ("Session Headers", "Step Headers")
    if cols < SPLIT_PANEL_MIN_COLS:
        out: list[str] = []
        for title, items in zip(titles, (left, right)):
            if out:
                out.append("")
            out.append(_key_text(title))
            out.extend(_colorize_kv_line(_fit_cell(ln, cols).rstrip(), bright=True) for ln in items or ["(none)"])
        return out
    sep = " │ " if _supports_utf8() else " | "
    left_need = max([display_width(titles[0]), *(display_width(ln) for ln in left)])
    left_w = min((cols - display_width(sep)) // 2, left_need)
    right_w = cols - display_width(sep) - left_w
    sep_txt = f"{_BORDER_COLOR}{sep}{_ANSI_RESET}" if _use_color() else sep
    out = [_key_text(_fit_cell(titles[0], left_w)) + sep_txt + _key_text(titles[1])]
    for idx in range(max(len(left), len(right), 1)):
        l_cell = _fit_cell(left[idx] if idx < len(left) else "", left_w)
        r_cell = _fit_cell(right[idx] if idx < len(right) else "", right_w).rstrip()
        out.append(_colorize_kv_line(l_cell, bright=True) + sep_txt + _colorize_kv_line(r_cell, bright=True))
    return out


def section_rule(title: str, cols: int, *, selected: bool) -> str:
    utf8 = _supports_utf8()
    ch = ("━" if selected else "─") if utf8 else ("=" if selected else "-")
    mark = ("▶ " if utf8 else "> ") if selected else ""
    head = f"{ch}{ch} {mark}{title} "
    if display_width(head) + 2 > cols:
        room = max(1, cols - 2 - display_width(f"{ch}{ch} {mark} "))
        head = f"{ch}{ch} {mark}{_fit_cell(title, room).rstrip()} "
    rule = head + ch * max(2, cols - display_width(head))
    if _use_color():
        color = _HIGHLIGHT_COLOR if selected else _BORDER_COLOR
        return f"{color}{rule}{_ANSI_RESET}"
    return rule


def _single_row(line: str, cols: int) -> str:
    parts = _wrap_box_line(_expand_tabs(line), max(1, cols - 1))
    if not parts:
        return ""
    return parts[0] + (_ellipsis() if len(parts) > 1 else "")


def _cap_section_lines(section: dict[str, object], cap: int) -> list[str]:
    lines = [str(ln) for ln in section["lines"]]
    if len(lines) <= cap:
        return lines
    kept = cap - 1
    hint = _key_text(f"  ... +{len(lines) - kept} more")
    return [hint, *lines[-kept:]] if section["name"] == "Log" else [*lines[:kept], hint]


def _panel_cell(line: str, width: int) -> str:
    cell = _single_row(line, width) if width > 0 else ""
    if _use_color() and "\x1b[" in cell:
        cell += _ANSI_RESET
    return cell + " " * max(0, width - display_width(cell))


def render_split_panels(
    left: dict[str, object],
    right: dict[str, object],
    cols: int,
    cap: int,
    *,
    selected: int | None,
    right_cap: int | None = None,
    split_pct: int = 50,
) -> list[str]:
    sep = " │ " if _supports_utf8() else " | "
    left_w, right_w = _split_widths(cols, split_pct)
    sep_txt = f"{_BORDER_COLOR}{sep}{_ANSI_RESET}" if _use_color() else sep
    out = [
        section_rule(str(left["title"]), left_w, selected=selected == 0)
        + sep_txt
        + section_rule(str(right["title"]), right_w, selected=selected == 1)
    ]
    l_lines = _cap_section_lines(left, cap)
    r_lines = _cap_section_lines(right, cap if right_cap is None else right_cap)
    for idx in range(max(len(l_lines), len(r_lines), 1)):
        l_cell = _panel_cell(l_lines[idx] if idx < len(l_lines) else "", left_w)
        r_cell = _panel_cell(r_lines[idx] if idx < len(r_lines) else "", right_w).rstrip()
        out.append(l_cell + sep_txt + r_cell)
    return out


def render_sections_overview(
    sections: list[dict[str, object]], selected: int, cols: int, rows: int, layout: SectionLayout | None = None
) -> tuple[list[str], list[int]]:
    lay = layout if layout is not None else SectionLayout()
    split = cols >= SPLIT_PANEL_MIN_COLS
    items: list[str] = []
    starts: list[int] = [0] * len(sections)
    idx = 0
    while idx < len(sections):
        if items:
            items.append("")
        sec = sections[idx]
        pair = idx + 1 < len(sections) and (sec["name"], sections[idx + 1]["name"]) == PARTS_SECTIONS
        if split and pair:
            starts[idx] = starts[idx + 1] = len(items)
            sel = selected - idx if selected in (idx, idx + 1) else None
            items.extend(
                render_split_panels(
                    sec,
                    sections[idx + 1],
                    cols,
                    lay.cap_for(str(sec["name"]), rows),
                    selected=sel,
                    right_cap=lay.cap_for(str(sections[idx + 1]["name"]), rows),
                    split_pct=lay.split_pct,
                )
            )
            idx += 2
            continue
        starts[idx] = len(items)
        items.append(section_rule(str(sec["title"]), cols, selected=idx == selected))
        items.extend(_single_row(ln, cols) for ln in _cap_section_lines(sec, lay.cap_for(str(sec["name"]), rows)))
        idx += 1
    return items, starts


def _overview_hit(starts: list[int], idx: int, x: int, cols: int, split_pct: int) -> tuple[int, bool] | None:
    if idx < 0:
        return None
    cand = [k for k, start in enumerate(starts) if start <= idx]
    if not cand:
        return None
    k = cand[-1]
    if k > 0 and starts[k - 1] == starts[k] and x <= _split_widths(cols, split_pct)[0] + 1:
        k -= 1
    return k, idx == starts[k]


def _overview_mouse(
    lay: SectionLayout,
    event: tuple[str, int, int],
    starts: list[int],
    names: list[str],
    ov_scroll: int,
    cols: int,
    rows: int,
) -> tuple[str, int] | None:
    kind, x, y = event
    if kind == "press":
        hit = _overview_hit(starts, ov_scroll + y - 2, x, cols, lay.split_pct) if 1 < y < rows else None
        lay.drag = {"kind": "click", "hit": hit, "moved": False, "y0": y}
        if hit is None:
            return None
        k, on_rule = hit
        paired = any(j != k and starts[j] == starts[k] for j in range(len(starts)))
        left_w = _split_widths(cols, lay.split_pct)[0]
        if paired and left_w < x <= left_w + 3:
            lay.drag["kind"] = "split"
        elif on_rule:
            above = [j for j, start in enumerate(starts) if start < starts[k]]
            if above:
                band = [j for j in above if starts[j] == starts[above[-1]]]
                lay.drag["kind"] = "height"
                lay.drag["caps0"] = {j: lay.cap_for(names[j], rows) for j in band}
        return None
    drag = lay.drag
    if drag is None:
        return None
    if kind == "drag":
        if drag["kind"] == "split":
            lay.split_from_x(x, cols)
            drag["moved"] = True
        elif drag["kind"] == "height" and y != drag["y0"]:
            for j, cap0 in drag["caps0"].items():
                lay.set_cap(names[j], cap0 + y - drag["y0"], rows)
            drag["moved"] = True
        return None
    if kind == "release":
        lay.drag = None
        if drag["moved"] or drag["hit"] is None:
            return None
        k, on_rule = drag["hit"]
        return ("expand" if on_rule else "select"), k
    return None


def expand_section_lines(section: dict[str, object], cols: int) -> list[str]:
    out: list[str] = []
    for line in section["lines"]:
        out.extend(_wrap_box_line(_expand_tabs(str(line)), max(1, cols)) or [""])
    return out


def _section(
    name: str, data: bytes, lines: list[str], edit_path: Path | None, full: list[str] | None = None
) -> dict[str, object]:
    title = name if name == "Headers" else _section_label(name, data).rstrip(":")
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
    out_lines = [f"  {ln}" for ln in out_text.splitlines()] or ["  (empty)"]
    out_edit = out_path if has_out else None
    sections: list[dict[str, object]] = []
    for name in step_section_names(kind, bool(prompt_bytes.strip()), has_out):
        if name == "Headers":
            left, right = split_header_columns(hdr_kv, resolved_sdir)
            sections.append(_section(name, b"", render_header_columns(left, right, cols), None))
        elif name == "Reasoning":
            lines = _format_reasoning_lines(reasoning, cols, max_lines=None)[1:] if reasoning else ["  (no reasoning)"]
            sections.append(_section(name, reasoning.encode("utf-8"), lines, None))
        elif name == "Script":
            script_text = script_bytes.decode("utf-8", errors="replace")
            full = [f"  {ln}" for ln in script_text.splitlines()] or ["  (no script)"]
            sections.append(_section(name, script_bytes, body or ["  (no script)"], script, full))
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
                edited=edited,
                max_width=cols,
            )
            empty = ["  (no operation timings)"] if has_out else ["  (no output)"]
            sections.append(_section(name, out_bytes, breakdown or empty, out_edit, out_lines))
        elif name == "Log":
            sections.append(_section(name, out_bytes, out_lines, out_edit))
        else:
            text = prompt_bytes.decode("utf-8", errors="replace")
            sections.append(_section(name, prompt_bytes, [f"  {ln}" for ln in text.splitlines()], prompt_path))
    return sections


def _common_tail(view: InfoViewState, meta_file: Path | None) -> list[str]:
    tail: list[str] = []
    if meta_file is not None:
        tail.append("m(eta)")
    if view.allow_copy:
        tail.append("y: copy")
    tail.append(HISTORY_HINT)
    return tail


def _reject(view: InfoViewState, cb: dict[str, object] | None) -> dict[str, object] | None:
    if cb and cb.get("reject_msg"):
        return {"action": "reject", "edited": view.any_edited, "reject_msg": cb["reject_msg"]}
    return None


def _run_sections(view: InfoViewState, focus: str | None) -> dict[str, object]:
    selected = 0
    expanded: int | None = None
    ov_scroll = 0
    sec_scroll = 0
    op_cursor: int | None = None
    full_view = False
    confirm_delete = False
    first = True
    search = PagerSearch()
    lay = SectionLayout()
    starts: list[int] = []
    while True:
        cols, rows = _term_size()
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
        )
        names = [str(s["name"]) for s in sections]
        if focus in names:
            expanded = names.index(focus)
            op_cursor = 1 if focus in PARTS_SECTIONS else None
        focus = None
        if expanded is not None and expanded >= len(sections):
            expanded = op_cursor = None
        if expanded is not None:
            selected = expanded
        selected = min(selected, len(sections) - 1)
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
        meta_file = _info_meta_path(view.kind, view.resolved_sdir, script_now, view.out_path)
        tail: list[str] = []
        selectable: list[tuple[int, int]] = []
        edit_path: Path | None = None
        cur_name: str | None = None
        has_full = False
        if expanded is None:
            items, starts = render_sections_overview(sections, selected, cols, rows, lay)
            hot = "/".join(k[0] for k, v in SECTION_HOTKEYS.items() if v in names)
            tail.append(f"Enter/{hot}: expand")
            if view.edit_target is not None and view.edit_target.is_file():
                edit_path = view.edit_target
                tail.append("e(dit)")
                if view.allow_copy and "Prompt" not in names:
                    tail.append("p(rompt)")
            tail.extend([*_common_tail(view, meta_file), "Esc: back"])
            frame, ov_scroll, vp_rows = _compose_pager_frame(
                [title_line], items, cols, rows, ov_scroll, tail, search=search
            )
        else:
            sec = sections[expanded]
            cur_name = str(sec["name"])
            full_lines = sec.get("full")
            has_full = isinstance(full_lines, list)
            show_full = full_view and has_full
            items = expand_section_lines({"lines": full_lines} if show_full else sec, cols)
            if cur_name in PARTS_SECTIONS and not show_full:
                selectable = _find_selectable_part_rows(items)
            sec_edit = sec["edit"]
            edit_path = sec_edit if isinstance(sec_edit, Path) and sec_edit.is_file() else None
            if op_cursor is not None and selectable:
                op_cursor = max(1, min(len(selectable), op_cursor))
                row_idx = selectable[op_cursor - 1][1]
                items[row_idx] = _highlight_selected_part_row(items[row_idx], cols)
                vp = max(1, rows - 3)
                if row_idx < sec_scroll:
                    sec_scroll = row_idx
                elif row_idx >= sec_scroll + vp:
                    sec_scroll = row_idx - vp + 1
                tail.append("Enter: open part")
            else:
                op_cursor = None
            if has_full:
                tail.append("Tab: parts" if show_full else "Tab: full")
            if edit_path is not None:
                tail.append("e(dit)")
                if cur_name == "Prompt":
                    tail.append("d(elete)")
            tail.extend([*_common_tail(view, meta_file), "Esc: overview"])
            if confirm_delete:
                tail = ["Delete prompt? [y/N]"]
            header = [title_line, section_rule(str(sec["title"]), cols, selected=True)]
            frame, sec_scroll, vp_rows = _compose_pager_frame(
                header,
                items,
                cols,
                rows,
                sec_scroll,
                tail,
                scroll_hint="Up/Down j/k: select part" if op_cursor is not None else "Up/Down j/k PgUp/PgDn: scroll",
                position_label=f"Part {op_cursor}/{len(selectable)}" if op_cursor is not None else None,
                always_hint=op_cursor is not None,
                search=search,
            )
        view.tty_w.write(frame)
        view.tty_w.flush()
        key = _read_pager_key(view.tty_r, flush=first)
        first = False
        if key == "resize":
            continue
        if confirm_delete:
            confirm_delete = False
            if key == "copy" and cur_name == "Prompt" and edit_path is not None:
                edit_path.unlink(missing_ok=True)
                view.any_edited = True
                expanded = op_cursor = None
            continue
        if _handle_search_key(search, key, view.tty_r, view.tty_w):
            continue
        mouse = _mouse_event(key)
        if mouse is not None:
            key = ""
            if expanded is None:
                act = _overview_mouse(lay, mouse, starts, names, ov_scroll, cols, rows)
                if act is not None:
                    selected = act[1]
                    key = "enter" if act[0] == "expand" else ""
            elif op_cursor is not None and mouse[0] == "press":
                idx = sec_scroll + mouse[2] - 3
                hit = next((n for n, (_, r_idx) in enumerate(selectable, 1) if r_idx == idx), None)
                if hit is not None:
                    op_cursor, key = hit, "enter"
            if not key:
                continue
        if expanded is None and key in ("grow", "shrink"):
            name = names[selected]
            lay.set_cap(name, lay.cap_for(name, rows) + (1 if key == "grow" else -1), rows)
            continue
        if expanded is None and key in ("split_left", "split_right"):
            lay.move_split(-SPLIT_STEP_PCT if key == "split_left" else SPLIT_STEP_PCT)
            continue
        if op_cursor is not None:
            if key in ("down", "up", "top", "bottom"):
                op_cursor = {"down": op_cursor + 1, "up": max(1, op_cursor - 1), "top": 1, "bottom": len(selectable)}[key]
                continue
            if key == "enter":
                source = "output" if cur_name == "Output" else "script"
                op_cursor, cb = _open_operation_viewer(view, op_cursor, source)
                rej = _reject(view, cb)
                if rej:
                    return rej
                continue
        if key in HISTORY_NAV:
            return {"action": "history", "nav": key, "edited": view.any_edited}
        target: int | None = None
        if key in SECTION_HOTKEYS and SECTION_HOTKEYS[key] in names:
            target = names.index(SECTION_HOTKEYS[key])
        elif expanded is None and key == "enter":
            target = selected
        if target is not None:
            selected = expanded = target
            sec_scroll = 0
            full_view = False
            op_cursor = 1 if names[target] in PARTS_SECTIONS else None
            continue
        if key == "prompt" and view.allow_copy and view.edit_target is not None and view.edit_target.is_file():
            rej = _reject(view, _prompt_artifact(view, view.edit_target))
            if rej:
                return rej
            continue
        if expanded is not None and key == "tab" and has_full:
            full_view = not full_view
            op_cursor = None if full_view else 1
            sec_scroll = 0
            continue
        if key == "delete" and cur_name == "Prompt" and edit_path is not None:
            confirm_delete = True
            continue
        new_scroll = _apply_pager_scroll(key, ov_scroll if expanded is None else sec_scroll, vp_rows)
        if new_scroll is not None:
            if expanded is None:
                ov_scroll = new_scroll
            else:
                sec_scroll = new_scroll
        elif key in ("edit", "edit_external") and edit_path is not None:
            rej = _reject(view, _edit_for_key(view, edit_path, key))
            if rej:
                return rej
        elif key == "meta":
            _open_meta(view, meta_file)
        elif key == "copy" and view.allow_copy:
            return {"action": "copy", "edited": view.any_edited}
        elif key in ("back", "esc"):
            if expanded is None:
                return {"action": "back", "edited": view.any_edited}
            expanded = op_cursor = None
            full_view = False
