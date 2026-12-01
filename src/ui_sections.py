SECTION_HOTKEYS = {
    "headers": "Headers",
    "reasoning": "Reasoning",
    "script": "Script",
    "output": "Output",
    "prompt": "Prompt",
}
SECTION_OVERVIEW_ROW_DIVISOR = 3
HEADERS_SPLIT_MIN_COLS = 80
_SESSION_COLUMN_KEYS = frozenset({
    "session", "next-block", "date", "created", "sandbox", "completed", "completed-note",
})
_STEP_COLUMN_KEYS = frozenset({
    "step", "started", "stats", "workdir", "renumbered", "exit", "error", "fix", "script", "script-orig",
    "output", "output-orig", "meta",
})


def step_section_names(kind: str, has_prompt: bool, has_out: bool = False) -> list[str]:
    if kind == "START STEP":
        existing = ["Output", *(["Prompt"] if has_prompt else [])] if has_out else []
        return ["Headers", "Reasoning", "Script", *existing]
    if kind == "END STEP":
        return ["Headers", "Reasoning", "Script", "Output", *(["Prompt"] if has_prompt else [])]
    return ["Headers", "Script", "Output"]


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
    if cols < HEADERS_SPLIT_MIN_COLS:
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


def render_sections_overview(
    sections: list[dict[str, object]], selected: int, cols: int, rows: int
) -> tuple[list[str], list[int]]:
    cap = max(3, rows // SECTION_OVERVIEW_ROW_DIVISOR)
    items: list[str] = []
    starts: list[int] = []
    for idx, sec in enumerate(sections):
        starts.append(len(items))
        items.append(section_rule(str(sec["title"]), cols, selected=idx == selected))
        lines = [str(ln) for ln in sec["lines"]]
        if len(lines) > cap:
            kept = cap - 1
            hint = _key_text(f"  ... +{len(lines) - kept} more")
            lines = [hint, *lines[-kept:]] if sec["name"] == "Output" else [*lines[:kept], hint]
        items.extend(_single_row(ln, cols) for ln in lines)
    return items, starts


def expand_section_lines(section: dict[str, object], cols: int) -> list[str]:
    out: list[str] = []
    for line in section["lines"]:
        out.extend(_wrap_box_line(_expand_tabs(str(line)), max(1, cols)) or [""])
    return out


def _section(name: str, data: bytes, lines: list[str], edit_path: Path | None) -> dict[str, object]:
    title = name if name == "Headers" else _section_label(name, data).rstrip(":")
    return {"name": name, "title": title, "lines": lines, "edit": edit_path}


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
    sections: list[dict[str, object]] = []
    for name in step_section_names(kind, bool(prompt_bytes.strip()), has_out):
        if name == "Headers":
            left, right = split_header_columns(hdr_kv, resolved_sdir)
            sections.append(_section(name, b"", render_header_columns(left, right, cols), None))
        elif name == "Reasoning":
            lines = _format_reasoning_lines(reasoning, cols, max_lines=None)[1:] if reasoning else ["  (no reasoning)"]
            sections.append(_section(name, reasoning.encode("utf-8"), lines, None))
        elif name == "Script":
            sections.append(_section(name, _read_bytes(script), body or ["  (no script)"], script))
        elif name == "Output":
            text = _step_output_text(out_path, label) if has_out and out_path is not None else ""
            lines = [f"  {ln}" for ln in text.splitlines()] or ["  (empty)"]
            sections.append(_section(name, _read_bytes(out_path), lines, out_path if has_out else None))
        else:
            text = prompt_bytes.decode("utf-8", errors="replace")
            sections.append(_section(name, prompt_bytes, [f"  {ln}" for ln in text.splitlines()], prompt_path))
    return sections


def _common_tail(view: InfoViewState, meta_file: Path | None) -> list[str]:
    tail = ["v(iew)"]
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
    first = True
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
            selected = expanded = names.index(focus)
        focus = None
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
        starts: list[int] = []
        selectable: list[tuple[int, int]] = []
        edit_path: Path | None = None
        if expanded is None:
            items, starts = render_sections_overview(sections, selected, cols, rows)
            hot = "/".join(k[0] for k, v in SECTION_HOTKEYS.items() if v in names)
            tail.extend(["Tab: section", f"Enter/{hot}: expand"])
            if view.edit_target is not None and view.edit_target.is_file():
                edit_path = view.edit_target
                tail.append("e(dit)")
                if view.allow_copy and "Prompt" not in names:
                    tail.append("p(rompt)")
            tail.extend([*_common_tail(view, meta_file), "Esc: back"])
            frame, ov_scroll, vp_rows = _compose_pager_frame([title_line], items, cols, rows, ov_scroll, tail)
        else:
            sec = sections[expanded]
            items = expand_section_lines(sec, cols)
            selectable = _find_selectable_part_rows(items) if sec["name"] == "Script" else []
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
                tail.extend(["Enter: open part", "Tab/Esc: exit parts"])
            else:
                op_cursor = None
                if edit_path is not None:
                    tail.append("e(dit)")
                if selectable:
                    tail.append("Tab: parts")
                tail.extend([*_common_tail(view, meta_file), "Esc: overview"])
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
            )
        view.tty_w.write(frame)
        view.tty_w.flush()
        key = _read_pager_key(view.tty_r, flush=first)
        first = False
        if key == "resize":
            continue
        if op_cursor is not None:
            if key in ("tab", "esc", "back"):
                op_cursor = None
            elif key == "down":
                op_cursor += 1
            elif key == "up":
                op_cursor = max(1, op_cursor - 1)
            elif key == "top":
                op_cursor = 1
            elif key == "bottom":
                op_cursor = len(selectable)
            elif key == "enter":
                op_cursor, cb = _open_operation_viewer(view, op_cursor)
                rej = _reject(view, cb)
                if rej:
                    return rej
            continue
        if key in HISTORY_NAV:
            return {"action": "history", "nav": key, "edited": view.any_edited}
        if key in SECTION_HOTKEYS and SECTION_HOTKEYS[key] in names:
            selected = expanded = names.index(SECTION_HOTKEYS[key])
            sec_scroll = 0
            continue
        if key == "prompt" and view.allow_copy and view.edit_target is not None and view.edit_target.is_file():
            rej = _reject(view, _prompt_artifact(view, view.edit_target))
            if rej:
                return rej
            continue
        if expanded is None and key in ("tab", "backtab"):
            selected = (selected + (1 if key == "tab" else -1)) % len(sections)
            if not ov_scroll <= starts[selected] < ov_scroll + vp_rows:
                ov_scroll = starts[selected]
            continue
        if expanded is None and key == "enter":
            expanded = selected
            sec_scroll = 0
            continue
        if expanded is not None and key == "tab" and selectable:
            op_cursor = 1
            continue
        new_scroll = _apply_pager_scroll(key, ov_scroll if expanded is None else sec_scroll, vp_rows)
        if new_scroll is not None:
            if expanded is None:
                ov_scroll = new_scroll
            else:
                sec_scroll = new_scroll
        elif key == "edit" and edit_path is not None:
            rej = _reject(view, _edit_artifact(view, edit_path))
            if rej:
                return rej
        elif key == "meta":
            _open_meta(view, meta_file)
        elif key == "view":
            _open_plain_report(view, cols, script_now)
        elif key == "copy" and view.allow_copy:
            return {"action": "copy", "edited": view.any_edited}
        elif key in ("back", "esc"):
            if expanded is None:
                return {"action": "back", "edited": view.any_edited}
            expanded = None
