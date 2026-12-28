def _info_table_rows(
    sdir: Path | None, bundle_path: Path | None, *, mode: str = "tree"
) -> tuple[dict[str, object] | None, list[dict[str, object]]]:
    if sdir is None or bundle_path is None or not bundle_path.is_file():
        return None, []
    plan = load_session_bundle_plan(sdir, bundle_path)
    if not isinstance(plan, dict):
        return None, []
    all_rows = _collect_bundle_rows(plan, mode=mode, scopes=True)
    numbered = [r for r in all_rows if isinstance(r, dict) and str(r.get("num_str") or "").isdigit()]
    return plan, numbered


def _find_selectable_part_rows(items: list[str]) -> list[tuple[int, int]]:
    found: list[tuple[int, int]] = []
    seen_parts: set[int] = set()
    for row_idx, raw_line in enumerate(items):
        plain = ANSI_RE.sub("", raw_line)
        m = _PART_ROW_NUM_RE.match(plain)
        if m:
            pno = int(m.group(1))
            if pno not in seen_parts:
                seen_parts.add(pno)
                found.append((pno, row_idx))
    return found


def _step_op_timings(
    op_timings: list[dict[str, object]] | None, script: Path | None
) -> list[dict[str, object]]:
    if op_timings is not None:
        return op_timings
    if script is None:
        return []
    ops_meta = read_step_meta(script.parent).get("operations")
    return [x for x in ops_meta if isinstance(x, dict)] if isinstance(ops_meta, list) else []


def _part_operation_rows(plan: dict[str, object], step: dict[str, object], pno: int) -> list[str]:
    """Operation rows of part pno (the step and its child operations), else the step's own tag and description."""
    ops = list(plan.get("operations") or [])
    items = list(plan.get("operation_items") or [])
    rows: list[str] = []
    if len(items) == len(ops):
        for it, op in zip(items, ops):
            if not isinstance(it, dict) or not isinstance(op, (list, tuple)) or len(op) < 2:
                continue
            if pno in (it.get("step"), it.get("parent_step")):
                rows.append(f"{'    ' if it.get('child') else '  '}[{op[0]}] {op[1]}")
    return rows or [f"  [{step.get('tag') or 'exec'}] {str(step.get('desc') or '').strip()}"]


def _part_detail_lines(
    plan: dict[str, object], step: dict[str, object], pno: int, hits: list[dict[str, object]]
) -> list[str]:
    """Operations and src/safety.py findings of one script part, findings led by their severity marker."""
    wdir = str(step.get("dir") or "")
    out = [f"Operations (in {wdir}):" if wdir else "Operations:", *_part_operation_rows(plan, step, pno)]
    if not hits:
        return [*out, "Findings: none"]
    allowed = auto_confirm_allow()
    out.append(f"Findings ({len(hits)}):")
    for f in hits:
        mark = finding_mark(finding_severity([f], allowed))
        out.append(f"  {mark} [{f.get('category') or 'warn'}] {f.get('snippet') or ''} · line {f.get('line')}")
    return out


def step_part_lines(
    label: str, sdir: Path | None, script: Path | None, part_no: int
) -> tuple[str, list[str], list[str]]:
    """Return (caption, text, details) of operation part_no: its exact script lines, operations, and findings."""
    caption = f"Part {part_no} input"
    plan = _info_script_plan(script, sdir, label)
    steps = _plan_operation_steps(plan)
    if script is None or plan is None or not 1 <= part_no <= len(steps):
        return caption, ["(no script)"], []
    step = steps[part_no - 1]
    line_no = int(step.get("line") or 0)
    end_no = int(step.get("end_line") or line_no)
    script_lines = _read_bytes(script).decode("utf-8", errors="replace").splitlines()
    pno = _part_number(step, part_no)
    hits = script_part_findings(steps, list(plan.get("findings") or [])).get(pno, [])
    return (
        f"{caption} · lines {line_no}-{end_no}",
        highlight_raw_lines(script_lines[max(0, line_no - 1) : end_no], script=True),
        _part_detail_lines(plan, step, pno, hits),
    )


def _build_operation_screen(
    label: str,
    op_no: int,
    total: int,
    step: dict[str, object],
    script_path: Path,
    script_lines: list[str],
    timing: dict[str, object] | None,
    failed: bool,
    cols: int,
    rows: int,
    scroll_top: int,
    *,
    can_edit: bool,
    out_path: Path | None = None,
    out_lines: list[str] | None = None,
    has_meta: bool = False,
    search: PagerSearch | None = None,
) -> tuple[str, int, int]:
    tag = str(step.get("tag") or "exec")
    desc = str(step.get("desc") or "").strip()
    line_no = int(step.get("line") or 0)
    end_no = int(step.get("end_line") or line_no)
    hdr = [f"Command: [{tag}] {desc}" if desc else f"Command: [{tag}]"]
    if step.get("dir"):
        hdr.append(f"Directory: {step['dir']}")
    if timing is not None:
        try:
            dur_ms = max(0, int(timing.get("duration_ms") or 0))
        except (TypeError, ValueError):
            dur_ms = 0
        hdr.append(f"Timing: {format_duration(dur_ms / 1000.0)}" + (" (failed)" if failed else ""))
    elif failed:
        hdr.append("Timing: (failed)")
    hdr.append(f"Script-Range: lines {line_no}-{end_no} of {_shorten_home_path(script_path)}")
    footer = ["n/N: next/prev operation"]
    if out_path is not None:
        body = list(out_lines or [])
        out_start = timing.get("out_line_start") if timing is not None else None
        out_end = timing.get("out_line_end") if timing is not None else None
        if isinstance(out_start, int) and isinstance(out_end, int) and out_end >= out_start:
            hdr.append(f"Range: lines {out_start}-{out_end} of {_shorten_home_path(out_path)}")
            body = body[max(0, out_start - 1) : out_end]
        else:
            hdr.append("Range: (no output)")
            body = ["(no output)"]
        shown_path = out_path
        footer.extend(["e(dit)/o(utput)", "s(cript)"])
    else:
        body = highlight_raw_lines(script_lines[max(0, line_no - 1) : end_no], script=True)
        shown_path = script_path
        footer.append("e(dit)/s(cript)" if can_edit else "")
    if has_meta:
        footer.append("m(eta)")
    footer.append("Esc: back")
    return _build_part_screen(
        label,
        op_no,
        total,
        None,
        body,
        cols,
        rows,
        scroll_top,
        can_edit=can_edit,
        title=f"PART {op_no}/{total} · {label} · {_shorten_home_path(shown_path)}",
        header_kv=hdr,
        footer_tail=[f for f in footer if f],
        search=search,
    )


def _highlight_selected_part_row(line: str, cols: int) -> str:
    plain = ANSI_RE.sub("", line)
    if _use_color():
        padded = _truncate_display_width(plain, cols) if display_width(plain) > cols else plain.ljust(cols)
        return f"{theme_row_highlight()}{padded}{_ANSI_RESET}"
    if plain[:1] in _MARGIN_MARKS and plain[1:2] == " ":
        return plain[0] + ">" + plain[2:]
    if plain.startswith("  "):
        return "> " + plain[2:]
    return ">" + plain


def _build_part_screen(
    label: str,
    part_no: int,
    total: int,
    entry: dict[str, object] | None,
    body_lines: list[str],
    cols: int,
    rows: int,
    scroll_top: int,
    *,
    can_edit: bool,
    error: str = "",
    folder_row: dict[str, object] | None = None,
    folder_entries: list[dict[str, object]] | None = None,
    title: str | None = None,
    header_kv: list[str] | None = None,
    footer_tail: list[str] | None = None,
    has_meta: bool = False,
    search: PagerSearch | None = None,
) -> tuple[str, int, int]:
    title_col, border_col = _block_colors("START SESSION", has_exit=False)
    is_folder = folder_row is not None and folder_entries is not None and len(folder_entries) > 1
    if is_folder:
        panel_title = f"BUNDLE {part_no}/{total} · {label}" if label else f"BUNDLE {part_no}/{total}"
    else:
        panel_title = f"PART {part_no}/{total} · {label}" if label else f"PART {part_no}/{total}"
    if title is not None:
        panel_title = title
    max_content_w = max(1, cols)
    title_line = f"{title_col}{panel_title}{_ANSI_RESET}" if _use_color() else panel_title

    hdr_kv: list[str] = []
    if header_kv is not None:
        hdr_kv.extend(header_kv)
    elif is_folder and folder_row is not None and folder_entries:
        f_desc = str(folder_row.get("desc") or "bundle")
        f_kind = str(folder_row.get("kind") or "bundle")
        hdr_kv.append(f"Source: {f_desc} ({f_kind})")
        starts = [int(e["line_start"]) for e in folder_entries if isinstance(e.get("line_start"), int)]
        ends = [int(e["line_end"]) for e in folder_entries if isinstance(e.get("line_end"), int)]
        idxs = [int(e["index"]) for e in folder_entries if isinstance(e.get("index"), int)]
        if starts and ends:
            p_span = f"parts {idxs[0]}..{idxs[-1]}, " if len(idxs) >= 2 else ""
            hdr_kv.append(f"Range: {p_span}lines {min(starts)}-{max(ends)} of {label}")
    elif entry is not None:
        hdr_kv.append(f"Source: {_part_label(entry)} ({entry.get('kind') or 'part'})")
        hdr_kv.append(f"Range: lines {entry.get('line_start')}-{entry.get('line_end')} of {label}")
    header_rows: list[str] = [title_line]
    for hline in hdr_kv:
        colored = _colorize_kv_line(_expand_tabs(hline), bright=True)
        for wline in _wrap_box_line(colored, max_content_w):
            header_rows.append(wline)
    div_char = "─" if _supports_utf8() else "-"
    div_line = div_char * max(8, max_content_w)
    header_rows.append(f"{border_col}{div_line}{_ANSI_RESET}" if _use_color() else div_line)

    all_items: list[str] = []
    for bline in ([error] if error else body_lines):
        for wline in _wrap_box_line(_expand_tabs(bline), max_content_w):
            all_items.append(wline)

    tail = list(footer_tail) if footer_tail is not None else ["n/N: next/prev part"]
    if footer_tail is None:
        if can_edit:
            tail.append("e(dit) bundle")
        if has_meta:
            tail.append("m(eta)")
        tail.append("Esc: back")
    return _compose_pager_frame(header_rows, all_items, cols, rows, scroll_top, tail, search=search)


def _bundle_chunk_lines(entry: dict[str, object], chunk: str) -> list[str]:
    """Display lines of one bundle part: shell parts get token highlighting, others the Markdown/raw path."""
    lines = chunk.splitlines()
    name = str(entry.get("name") or entry.get("id") or "")
    return highlight_raw_lines(lines, script=is_shell_source(name, lines))


def bundle_row_part(
    sdir: Path | None, bundle_path: Path | None, row_no: int, *, mode: str = "tree"
) -> dict[str, object]:
    """Text of numbered bundle table row row_no: one fragment, or each fragment of a folder row with delimiters."""
    plan, numbered_rows = _info_table_rows(sdir, bundle_path, mode=mode)
    res: dict[str, object] = {
        "entry": None, "folder_entries": [], "lines": [], "error": "", "row": None, "indices": [],
        "total_rows": len(numbered_rows), "total_parts": 0, "details": "",
    }
    if not isinstance(plan, dict) or bundle_path is None or not numbered_rows:
        res["total_rows"] = 0
        return res
    total_parts = len([p for p in (plan.get("parts") or []) if isinstance(p, dict)])
    cur_row = numbered_rows[max(1, min(len(numbered_rows), row_no)) - 1]
    p_indices = [int(i) for i in (cur_row.get("part_indices") or []) if isinstance(i, int) and i > 0]
    if not p_indices and row_no <= total_parts:
        p_indices = [row_no]
    res.update(row=cur_row, indices=p_indices, total_parts=total_parts)
    body_lines: list[str] = []
    folder_entries: list[dict[str, object]] = []
    try:
        bundle_txt = bundle_path.read_text(encoding="utf-8", errors="replace")
        if len(p_indices) == 1:
            res["details"] = bundle_part_details(plan, p_indices[0])
            entry, chunk = extract_bundle_part(plan, bundle_txt, p_indices[0])
            res["entry"] = entry
            body_lines = _bundle_chunk_lines(entry, chunk)
        else:
            for idx_pos, p_idx in enumerate(p_indices):
                p_entry, p_chunk = extract_bundle_part(plan, bundle_txt, p_idx)
                folder_entries.append(p_entry)
                if idx_pos > 0:
                    body_lines.append("")
                p_kind = str(p_entry.get("kind") or "part")
                p_src = _part_label(p_entry)
                p_ls = p_entry.get("line_start")
                p_le = p_entry.get("line_end")
                delim = f"===== [part {p_idx}/{total_parts}] [{p_kind}] {p_src} (lines {p_ls}-{p_le}) ====="
                body_lines.append(f"{_KEY_COLOR}{delim}{_ANSI_RESET}" if _use_color() else delim)
                body_lines.extend(_bundle_chunk_lines(p_entry, p_chunk))
    except (ValueError, OSError) as exc:
        res["error"] = str(exc)
    res.update(lines=body_lines, folder_entries=folder_entries)
    return res


def _remap_bundle_cursor(
    sdir: Path | None, bundle_path: Path | None, cursor: int, old_mode: str, new_mode: str
) -> int:
    cur_info = bundle_row_part(sdir, bundle_path, cursor, mode=old_mode)
    indices = list(cur_info.get("indices") or [])  # type: ignore[arg-type]
    _, new_rows = _info_table_rows(sdir, bundle_path, mode=new_mode)
    if not new_rows:
        return 1
    if indices:
        target = int(indices[0])
        for pos, row in enumerate(new_rows, 1):
            if row.get("part_indices") == [target]:
                return pos
        for pos, row in enumerate(new_rows, 1):
            r_idx = row.get("part_indices")
            if isinstance(r_idx, list) and target in r_idx:
                return pos
    return max(1, min(len(new_rows), cursor))


def _open_part_viewer(
    view: InfoViewState, initial_row_no: int, *, mode: str = "tree"
) -> tuple[int, dict[str, object] | None]:
    if view.resolved_sdir is None or view.out_path is None:
        return initial_row_no, None
    total_rows = int(bundle_row_part(view.resolved_sdir, view.out_path, initial_row_no, mode=mode)["total_rows"])
    if total_rows < 1:
        return initial_row_no, None
    meta_file = _info_meta_path("START SESSION", view.resolved_sdir, None, view.out_path)
    row_no = max(1, min(total_rows, initial_row_no))
    part_scroll = 0
    search = PagerSearch()
    while True:
        part = bundle_row_part(view.resolved_sdir, view.out_path, row_no, mode=mode)
        p_indices = list(part["indices"])
        is_single = len(p_indices) == 1
        disp_no = p_indices[0] if is_single else row_no
        disp_total = int(part["total_parts"]) if is_single else total_rows
        cols, rows = _term_size()
        frame, part_scroll, vp_rows = _build_part_screen(
            view.label,
            disp_no,
            disp_total,
            part["entry"],
            list(part["lines"]),
            cols,
            rows,
            part_scroll,
            can_edit=view.edit_target is not None and view.edit_target.is_file(),
            error=str(part["error"]),
            folder_row=None if is_single else part["row"],
            folder_entries=None if is_single else list(part["folder_entries"]),
            has_meta=meta_file is not None,
            search=search,
        )
        view.tty_w.write(frame)
        view.tty_w.flush()
        key = _read_pager_key(view.tty_r)
        if key == "resize" or _handle_search_key(search, key, view.tty_r, view.tty_w):
            continue
        new_scroll = _apply_pager_scroll(key, part_scroll, vp_rows)
        if new_scroll is not None:
            part_scroll = new_scroll
        elif key == "next_part":
            row_no = min(total_rows, row_no + 1)
            part_scroll = 0
        elif key == "prev_part":
            row_no = max(1, row_no - 1)
            part_scroll = 0
        elif key == "meta":
            _open_meta(view, meta_file)
        elif key == "edit" and view.edit_target is not None and view.edit_target.is_file():
            return row_no, _edit_artifact(view, view.edit_target)
        elif key in ("back", "esc", "tab"):
            return row_no, None


def bundle_log_source(
    sdir: Path | None, bundle_path: Path | None, part_cursor: int | None, *, mode: str = "tree"
) -> tuple[list[str], bytes]:
    """Step 0 Log text and plain bytes: the full <session>/0 payload, or the fragments of table row part_cursor."""
    if part_cursor is None:
        data = _read_bytes(bundle_path)
        return data.decode("utf-8", errors="replace").splitlines(), data
    part = bundle_row_part(sdir, bundle_path, part_cursor, mode=mode)
    lines = list(part["lines"]) or [str(part["error"] or "(empty part)")]
    return lines, "\n".join(ANSI_RE.sub("", ln) for ln in lines).encode("utf-8")


def bundle_prompt_lines(sdir: Path | None, bundle_path: Path | None) -> list[str]:
    """Lines of the trailing root user Prompt fragment of <session>/0 (chain [], name "Prompt"), or []."""
    plan, _ = _info_table_rows(sdir, bundle_path)
    if not isinstance(plan, dict) or bundle_path is None:
        return []
    parts = list(plan.get("parts") or [])
    idx = next(
        (i for i in range(len(parts), 0, -1)
         if isinstance(parts[i - 1], dict) and parts[i - 1].get("name") == "Prompt" and not parts[i - 1].get("chain")),
        None,
    )
    if idx is None:
        return []
    try:
        _, chunk = extract_bundle_part(plan, bundle_path.read_text(encoding="utf-8", errors="replace"), idx)
    except (ValueError, OSError):
        return []
    return chunk.splitlines()


def _open_operation_viewer(
    view: InfoViewState, initial_no: int, source: str
) -> tuple[int, dict[str, object] | None]:
    script = _resolve_info_step_script(view.label, view.resolved_sdir, view.script_path, view.out_path)
    if script is None or not script.is_file():
        return initial_no, None
    raw_timings = _step_op_timings(view.op_timings, script)
    use_out = source == "output" and view.out_path is not None and view.out_path.is_file()
    meta_file = _info_meta_path(view.kind, view.resolved_sdir, script, view.out_path)
    op_no = initial_no
    op_scroll = 0
    search = PagerSearch()
    while True:
        steps = _info_operation_steps(script, view.resolved_sdir, view.label)
        try:
            script_lines = script.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            script_lines = []
        out_lines: list[str] | None = None
        out_total_chars = 0
        if use_out and view.out_path is not None:
            try:
                out_text = view.out_path.read_text(encoding="utf-8", errors="replace")
                out_total_chars = len(out_text)
                out_lines = out_text.splitlines()
            except OSError:
                out_lines = []
        script_edited = _is_file_edited(script, _orig_backup_path(script))
        out_edited = _is_file_edited(view.out_path, _orig_file_backup_path(view.out_path)) if view.out_path is not None else False
        refreshed_timings = (
            _refresh_output_operations(
                raw_timings,
                out_lines or [],
                out_total_chars,
                step_ops=steps,
                out_edited=out_edited,
                script_edited=script_edited,
            )
            if (use_out and raw_timings)
            else raw_timings
        )
        timing_by_step = {
            int(t["step"]): t for t in refreshed_timings if isinstance(t.get("step"), int)
        }
        if use_out and refreshed_timings and not (script_edited and steps):
            st_by_no = {int(st.get("step") or i): st for i, st in enumerate(steps, 1)}
            view_steps = [
                {**st_by_no.get(int(t.get("step") or i), {}), **t}
                for i, t in enumerate(refreshed_timings, 1)
            ]
        else:
            view_steps = steps
        if not view_steps:
            return initial_no, None
        total = len(view_steps)
        op_no = max(1, min(total, op_no))
        cur_step = view_steps[op_no - 1]
        cur_step_no = int(cur_step.get("step") or op_no)
        cols, rows = _term_size()
        is_failed = view.rc is not None and view.rc != 0 and view.failed_step == cur_step_no
        frame, op_scroll, vp_rows = _build_operation_screen(
            view.label,
            op_no,
            total,
            cur_step,
            script,
            script_lines,
            timing_by_step.get(cur_step_no),
            is_failed,
            cols,
            rows,
            op_scroll,
            can_edit=True,
            out_path=view.out_path if use_out else None,
            out_lines=out_lines,
            has_meta=meta_file is not None,
            search=search,
        )
        view.tty_w.write(frame)
        view.tty_w.flush()
        key = _read_pager_key(view.tty_r)
        if key == "resize" or _handle_search_key(search, key, view.tty_r, view.tty_w):
            continue
        new_scroll = _apply_pager_scroll(key, op_scroll, vp_rows)
        if new_scroll is not None:
            op_scroll = new_scroll
        elif key == "next_part":
            op_no = min(total, op_no + 1)
            op_scroll = 0
        elif key == "prev_part":
            op_no = max(1, op_no - 1)
            op_scroll = 0
        elif key == "meta":
            _open_meta(view, meta_file)
        elif key in ("edit", "output", "script"):
            to_out = use_out and key in ("edit", "output") and view.out_path is not None
            target = view.out_path if to_out and view.out_path is not None else script
            cb_edit = _edit_artifact(view, target)
            op_scroll = 0
            if cb_edit and cb_edit.get("reject_msg"):
                return op_no, cb_edit
        elif key in ("back", "esc", "tab"):
            return op_no, None
