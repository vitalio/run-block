_STEP_INFO_KINDS = ("START STEP", "END STEP", "SYNTAX ERROR", "NOT RUN")
_RIBBON_INFO_KINDS = (*_STEP_INFO_KINDS, "START SESSION")


def _info_operation_steps(
    script_path: Path | None, sdir: Path | None, label: str | None = None
) -> list[dict[str, object]]:
    if script_path is None or not script_path.is_file():
        return []
    try:
        text = script_path.read_text(encoding="utf-8", errors="replace")
        plan = analyze_script(
            text, work_dir=get_work_dir(sdir), label=label or "", check_syntax=False, mounts=get_session_mounts(sdir)
        )
    except Exception:
        return []
    return [
        s for s in (plan.get("operation_steps") or []) if isinstance(s, dict) and int(s.get("line") or 0) > 0
    ]


def _info_meta_path(
    kind: str, sdir: Path | None, script: Path | None, out_path: Path | None
) -> Path | None:
    if kind == "START SESSION":
        cand = sdir / "meta.json" if sdir is not None else None
    else:
        step_dir = script.parent if script is not None else (out_path.parent if out_path is not None else None)
        cand = step_dir / "meta.json" if step_dir is not None else None
    return cand if cand is not None and cand.is_file() else None


def _resolve_info_step_script(
    label: str | None,
    resolved_sdir: Path | None,
    script_path: Path | None,
    out_path: Path | None,
) -> Path | None:
    if script_path is not None:
        return script_path
    if out_path is not None and out_path.name in ("out", "error"):
        cand = out_path.with_name("block.sh")
        if cand.is_file():
            return cand
    if label and "/" in label and resolved_sdir is not None:
        step = label.split("/", 1)[1].strip()
        if step and step != "0":
            cand = _find_step_script(resolved_sdir, step)
            if cand.is_file():
                return cand
    return None


def _format_info_header_lines(
    label: str | None = None,
    sdir: Path | None = None,
    work_dir: Path | str | None = None,
    sandbox_mode: str | None = None,
    cd_dirs: list[str] | None = None,
) -> list[str]:
    resolved_sdir = sdir if sdir is not None else _resolve_session_dir(label)
    hdr_items = parse_bundle_header_items(resolved_sdir, include_transport=True)
    hdr_map = {k.lower(): v for k, v in hdr_items}

    lines: list[str] = []
    if label:
        if "/" in label:
            sess, step = label.split("/", 1)
            if step == "0":
                lines.append(f"Session: {sess}")
                nxt = hdr_map.get("next-block") or f"{sess}/1"
                lines.append(f"Next-Block: {nxt}")
            else:
                lines.append(f"Step: {label}")
        else:
            lines.append(f"Session: {label}")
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
    lines.append(f"Sandbox: {format_sandbox_header(sb_val, len(get_session_mounts(resolved_sdir)))}")

    if hdr_map.get("date"):
        lines.append(f"Date: {hdr_map['date']}")

    for raw_k, val in hdr_items:
        if raw_k.lower() in HIDDEN_SESSION_HEADER_KEYS or not val:
            continue
        lines.append(f"{raw_k}: {val}")

    meta = read_session_meta(resolved_sdir)
    if meta.get("completed"):
        comp_at = str(meta.get("completed_at") or "").strip()
        lines.append(f"Completed: {comp_at}" if comp_at else "Completed: true")
        comp_note = str(meta.get("completed_note") or "").strip()
        if comp_note:
            lines.append(f"Completed-Note: {comp_note}")
    return lines


def _format_safety_warning_lines(findings: list[dict[str, object]], max_width: int) -> list[str]:
    if not findings:
        return []
    whdr = f"  Safety warnings ({len(findings)}):"
    out: list[str] = [f"{_WARN_COLOR}{whdr}{_ANSI_RESET}" if _use_color() else whdr]
    warn_items = [(str(f.get("category") or "warn"), str(f.get("snippet") or "")) for f in findings]
    out.extend(_colorize_warning_lines(_wrap_labeled_items(warn_items, max_width, indent="    ")))
    return out


def _format_info_plan_section(
    heading: str,
    plan_obj: dict[str, object],
    max_width: int,
) -> list[str]:
    out: list[str] = [f"{_KEY_COLOR}{heading}{_ANSI_RESET}" if _use_color() else heading]
    meta_str = str(plan_obj.get("meta") or "")
    if meta_str:
        out.append(f"  Script: {meta_str}")
    ops_raw = list(plan_obj.get("operations") or [])
    ops = [(str(op[0]), str(op[1])) for op in ops_raw if isinstance(op, (list, tuple)) and len(op) >= 2]
    op_groups_raw = list(plan_obj.get("operation_groups") or [])
    op_groups: list[tuple[str, list[tuple[str, str]]]] = []
    for grp in op_groups_raw:
        if isinstance(grp, (list, tuple)) and len(grp) >= 2:
            g_items = [
                (str(it[0]), str(it[1]))
                for it in (grp[1] or [])
                if isinstance(it, (list, tuple)) and len(it) >= 2
            ]
            op_groups.append((str(grp[0]), g_items))
    op_steps = [s for s in (plan_obj.get("operation_steps") or []) if isinstance(s, dict)]
    max_step_num = max((int(s.get("step") or 0) for s in op_steps), default=0)
    step_num_w = len(f"{max_step_num}.") if max_step_num > 0 else None
    wdir = str(plan_obj.get("work_dir") or ".")
    if ops:
        op_lines: list[str] = []
        display_groups = _group_operations_for_display(ops, op_groups, op_steps)
        for g_dir, g_items, g_nums in display_groups:
            if g_dir is not None:
                dir_hdr = g_dir if g_dir else wdir
                op_lines.append(f"  {dir_hdr}:")
                item_indent = "    "
            else:
                item_indent = "  "
            op_lines.extend(
                _wrap_labeled_items(
                    g_items, max_width, indent=item_indent, step_nums=g_nums, num_width=step_num_w
                )
            )
        out.extend(_colorize_operation_lines(op_lines))
    else:
        out.append("  (no detected operations)")
    findings = [f for f in (plan_obj.get("findings") or []) if isinstance(f, dict)]
    out.extend(_format_safety_warning_lines(findings, max_width))
    return out


def _total_stats_entry(data: bytes) -> dict[str, object]:
    s = count_tokens(data)
    return {k: int(s[k]) for k in ("lines", "chars", "gpt", "claude")}


def _render_operation_table(
    ops: list[dict[str, object]],
    total: dict[str, object],
    max_width: int,
    *,
    failed_step: int | None,
) -> list[str]:
    lines = _colorize_bundle_lines(
        format_operation_table_lines(ops, total, max_width=max_width, failed_step=failed_step)
    )
    if _use_color():
        lines = [ln.replace(" (failed)", f" {_WARN_COLOR}(failed){_ANSI_RESET}") for ln in lines]
    return lines


def _refresh_output_operations(
    op_timings: list[dict[str, object]],
    out_lines: list[str],
    total_chars: int,
    *,
    step_ops: list[dict[str, object]] | None = None,
    out_edited: bool = False,
    script_edited: bool = False,
) -> list[dict[str, object]]:
    raw_ops = [dict(op) for op in op_timings]
    if script_edited and step_ops:
        by_step = {int(op["step"]): op for op in raw_ops if isinstance(op.get("step"), int)}
        merged: list[dict[str, object]] = []
        for idx, st in enumerate(step_ops, 1):
            st_no = int(st.get("step") or idx)
            base = dict(by_step.get(st_no) or {})
            base["step"] = st_no
            base["tag"] = str(st.get("tag") or base.get("tag") or "exec")
            base["desc"] = str(st.get("desc") or base.get("desc") or "")
            base["line"] = int(st.get("line") or base.get("line") or 0)
            base["end_line"] = int(st.get("end_line") or base.get("end_line") or base["line"])
            merged.append(base)
        raw_ops = merged
    elif step_ops:
        st_by_no = {int(st.get("step") or i): st for i, st in enumerate(step_ops, 1)}
        for op in raw_ops:
            st_no = op.get("step")
            if isinstance(st_no, int) and st_no in st_by_no:
                st = st_by_no[st_no]
                if not op.get("line") and st.get("line"):
                    op["line"] = int(st["line"])
                if not op.get("end_line") and st.get("end_line"):
                    op["end_line"] = int(st["end_line"])

    total_lines = len(out_lines)
    refreshed: list[dict[str, object]] = []
    for op in raw_ops:
        out_start = op.get("out_line_start")
        out_end = op.get("out_line_end")
        if isinstance(out_start, int) and isinstance(out_end, int) and out_start >= 1 and out_end >= out_start:
            if out_start <= total_lines:
                clamped_end = min(total_lines, out_end)
                op["out_line_start"] = out_start
                op["out_line_end"] = clamped_end
                if out_edited or "chars" not in op or "lines" not in op:
                    chunk = "\n".join(out_lines[out_start - 1 : clamped_end]) + "\n"
                    s = count_tokens(chunk.encode("utf-8"))
                    op["lines"] = int(s["lines"])
                    op["chars"] = int(s["chars"])
                    op["bytes"] = int(s["bytes"])
                    op["gpt"] = int(s["gpt"])
                    op["claude"] = int(s["claude"])
            elif out_edited:
                op.pop("out_line_start", None)
                op.pop("out_line_end", None)
                op["lines"] = 0
                op["chars"] = 0
                op["bytes"] = 0
                op["gpt"] = 0
                op["claude"] = 0
        chars = max(0, int(op.get("chars") or 0))
        op["share_pct"] = round(100.0 * chars / total_chars, 1) if total_chars > 0 else 0.0
        refreshed.append(op)
    return refreshed


def _format_output_breakdown(
    op_timings: list[dict[str, object]],
    out_path: Path,
    *,
    total_ms: int | None,
    failed_step: int | None,
    max_width: int,
    step_ops: list[dict[str, object]] | None = None,
    out_edited: bool | None = None,
    script_edited: bool = False,
) -> list[str]:
    try:
        data = out_path.read_bytes()
    except OSError:
        data = b""
    is_out_edited = _is_file_edited(out_path, _orig_file_backup_path(out_path)) if out_edited is None else out_edited
    return _format_breakdown_data(
        op_timings,
        data,
        total_ms=total_ms,
        failed_step=failed_step,
        max_width=max_width,
        step_ops=step_ops,
        out_edited=is_out_edited,
        script_edited=script_edited,
    )


def _format_breakdown_data(
    op_timings: list[dict[str, object]],
    data: bytes,
    *,
    total_ms: int | None,
    failed_step: int | None,
    max_width: int,
    step_ops: list[dict[str, object]] | None = None,
    out_edited: bool = False,
    script_edited: bool = False,
) -> list[str]:
    """Operation table for captured output bytes (a saved <step>/out or the live output of a running step)."""
    out_lines = data.decode("utf-8", "replace").splitlines()
    total = _total_stats_entry(data)
    ops = _refresh_output_operations(
        op_timings,
        out_lines,
        int(total.get("chars") or 0),
        step_ops=step_ops,
        out_edited=out_edited,
        script_edited=script_edited,
    )
    total["duration_ms"] = (
        total_ms if total_ms is not None else sum(max(0, int(op.get("duration_ms") or 0)) for op in ops)
    )
    return _render_operation_table(ops, total, max_width, failed_step=failed_step)


def _script_operation_metrics(steps: list[dict[str, object]], script_text: str) -> list[dict[str, object]]:
    script_lines = script_text.splitlines()
    total_chars = max(1, len(script_text))
    ops: list[dict[str, object]] = []
    for st in steps:
        first = int(st.get("line") or 0)
        last = int(st.get("end_line") or first)
        chunk = "\n".join(script_lines[max(0, first - 1) : last]) + "\n"
        s = count_tokens(chunk.encode("utf-8"))
        ops.append(
            {
                **st,
                "lines": int(s["lines"]),
                "chars": int(s["chars"]),
                "gpt": int(s["gpt"]),
                "claude": int(s["claude"]),
                "share_pct": round(100.0 * int(s["chars"]) / total_chars, 1),
            }
        )
    return ops


def _format_script_breakdown(
    steps: list[dict[str, object]], script_path: Path, *, max_width: int
) -> list[str]:
    try:
        data = script_path.read_bytes()
    except OSError:
        return []
    ops = _script_operation_metrics(steps, data.decode("utf-8", "replace"))
    return _render_operation_table(ops, _total_stats_entry(data), max_width, failed_step=None)


def _step_total_stats_line(
    out_path: Path | None,
    script_path: Path | None,
    step_dir: Path | None,
    summary: dict[str, object] | None,
    duration_s: float | None,
) -> str | None:
    if out_path is not None and out_path.is_file():
        data = _read_bytes(out_path) + _read_bytes(step_prompt_path(out_path))
    else:
        reasoning = _resolve_step_reasoning(summary=summary, script_path=script_path, step_dir=step_dir)
        data = reasoning.encode("utf-8") + _read_bytes(script_path)
    duration_str = format_duration(duration_s) if duration_s is not None else None
    return _phase_stats_line(data, duration_str, False)


def _info_step_dir(
    label: str, sdir: Path | None, script: Path | None, out_path: Path | None
) -> Path | None:
    if script is not None:
        return script.parent
    if out_path is not None and out_path.name in ("out", "error"):
        return out_path.parent
    if sdir is not None and "/" in label:
        st_name = label.split("/", 1)[1].strip()
        if st_name and st_name != "0":
            return _step_dir(sdir, st_name)
    return None


def _resolve_step_run(
    step_dir: Path | None,
    *,
    rc: int | None,
    duration_s: float | None,
    op_timings: list[dict[str, object]] | None,
    failed_step: int | None,
) -> tuple[dict[str, object], int | None, float | None, list[dict[str, object]] | None, int | None]:
    step_meta = read_step_meta(step_dir) if step_dir is not None else {}
    if duration_s is None and isinstance(step_meta.get("duration_ms"), (int, float)):
        duration_s = float(step_meta["duration_ms"]) / 1000.0
    if rc is None and isinstance(step_meta.get("exit_code"), int):
        rc = int(step_meta["exit_code"])
    if op_timings is None and isinstance(step_meta.get("operations"), list):
        op_timings = [x for x in step_meta["operations"] if isinstance(x, dict)]
    if failed_step is None and isinstance(step_meta.get("failed_step"), int):
        failed_step = int(step_meta["failed_step"])
    return step_meta, rc, duration_s, op_timings, failed_step


def _collect_step_output_breakdown(
    *,
    label: str,
    sdir: Path | None,
    out_path: Path | None,
    script_path: Path | None,
    rc: int | None,
    duration_s: float | None,
    op_timings: list[dict[str, object]] | None,
    failed_step: int | None,
    max_width: int,
) -> list[str]:
    if out_path is None or not out_path.is_file():
        return []
    script = _resolve_info_step_script(label, sdir, script_path, out_path)
    step_dir = _info_step_dir(label, sdir, script, out_path)
    _, rc, duration_s, op_timings, failed_step = _resolve_step_run(
        step_dir, rc=rc, duration_s=duration_s, op_timings=op_timings, failed_step=failed_step
    )
    if not op_timings:
        return []
    script_edited = _is_file_edited(script, _orig_backup_path(script) if script is not None else None)
    out_edited = _is_file_edited(out_path, _orig_file_backup_path(out_path))
    return _format_output_breakdown(
        op_timings,
        out_path,
        total_ms=int(round(duration_s * 1000.0)) if duration_s is not None else None,
        failed_step=failed_step if (rc is not None and rc != 0) else None,
        max_width=max_width,
        step_ops=_info_operation_steps(script, sdir, label),
        out_edited=out_edited,
        script_edited=script_edited,
    )


def _collect_info_report(
    *,
    title_kind: str,
    label: str,
    max_content_w: int,
    sdir: Path | None = None,
    out_path: Path | None = None,
    script_path: Path | None = None,
    rc: int | None = None,
    duration_s: float | None = None,
    op_timings: list[dict[str, object]] | None = None,
    failed_step: int | None = None,
    summary: dict[str, object] | None = None,
    findings: list[dict[str, object]] | None = None,
    note: str = "",
    sandbox_mode: str | None = None,
    extra_lines: list[str] | None = None,
    edited: bool | None = None,
    for_sections: bool = False,
) -> tuple[list[str], list[str]]:
    kind = title_kind.strip()
    resolved_sdir = sdir if sdir is not None else _resolve_session_dir(label, out_path or script_path)
    resolved_script = _resolve_info_step_script(label, resolved_sdir, script_path, out_path)
    step_dir = _info_step_dir(label, resolved_sdir, resolved_script, out_path)
    step_meta, rc, duration_s, op_timings, failed_step = _resolve_step_run(
        step_dir, rc=rc, duration_s=duration_s, op_timings=op_timings, failed_step=failed_step
    )

    wdir = str(summary.get("work_dir") or "") if summary else ""
    cd_dirs = list(summary.get("cd_dirs") or []) if summary else []
    sb_val = sandbox_mode or (str(summary.get("sandbox") or "") if summary else "") or None
    hdr_lines = _format_info_header_lines(
        label=label,
        sdir=resolved_sdir,
        work_dir=wdir or None,
        sandbox_mode=sb_val,
        cd_dirs=cd_dirs,
    )
    if step_meta.get("renumbered_from"):
        hdr_lines.append(f"Renumbered: from {step_meta['renumbered_from']}")
    created_at = read_session_meta(resolved_sdir).get("created_at")
    if created_at:
        hdr_lines.append(f"Created: {created_at}")
    if step_meta.get("started_at"):
        hdr_lines.append(f"Started: {step_meta['started_at']}")
    if kind != "START SESSION":
        total_stats = _step_total_stats_line(out_path, resolved_script, step_dir, summary, duration_s)
        if total_stats:
            hdr_lines.append(total_stats)

    meta_kv: list[str] = []
    if extra_lines:
        known_prefixes = ("Session:", "Next-Block:", "Step:", "Workdir:", "Sandbox:", "Date:", "Bundle:", "Script:", "Output:", "Stats:")
        for el in extra_lines:
            stripped = el.strip()
            if not stripped or stripped.startswith(known_prefixes):
                continue
            meta_kv.append(el)

    if kind == "START SESSION":
        bpath = out_path if out_path is not None else (resolved_sdir / "0" if resolved_sdir is not None else None)
        if bpath is not None:
            orig_b = _orig_file_backup_path(bpath)
            b_edited = _is_file_edited(bpath, orig_b) if edited is None else bool(edited)
            plan_obj = None
            fn_load = globals().get("load_session_bundle_plan")
            if callable(fn_load):
                loaded = fn_load(resolved_sdir, bpath)
                if isinstance(loaded, dict):
                    plan_obj = loaded
            body_sections: list[str] = []
            breakdown, warnings_sec = _build_start_bundle_parts(
                resolved_sdir,
                bpath,
                details=True,
                totals=False,
                max_width=max_content_w,
                plan=plan_obj,
                edited=b_edited,
            )
            if breakdown:
                body_sections.extend(breakdown)
            if warnings_sec:
                if body_sections:
                    body_sections.append("")
                body_sections.extend(warnings_sec)
            if not body_sections:
                body_sections = ["(no bundle parts)"]
            meta_kv.append(f"Bundle: {bpath}")
            if orig_b.is_file():
                meta_kv.append(f"Bundle-Orig: {orig_b}")
            if resolved_sdir is not None and (resolved_sdir / "meta.json").is_file():
                meta_kv.append(f"Meta: {resolved_sdir / 'meta.json'}")
            return _align_kv_lines([*hdr_lines, *meta_kv]), body_sections

    orig_script = _orig_backup_path(resolved_script) if resolved_script is not None else None
    orig_out = _orig_file_backup_path(out_path) if out_path is not None else None

    if kind != "START STEP" and rc is not None and rc != 0 and not any(ln.startswith("Exit:") for ln in meta_kv):
        meta_kv.append(f"Exit: {rc}")
        if out_path is not None and out_path.is_file():
            last_err = _extract_last_error_line(out_path, label=label, max_width=max_content_w)
            if last_err and not any(ln.startswith("Error:") for ln in meta_kv):
                meta_kv.append(f"Error: {last_err}")
        if kind == "END STEP" and label and not any(ln.startswith("Fix:") for ln in meta_kv):
            fix_st = _format_end_fix_status(label, resolved_sdir)
            if fix_st:
                meta_kv.append(f"Fix: {fix_st}")

    if resolved_script is not None and resolved_script.exists():
        meta_kv.append(f"Script: {resolved_script}")
        if orig_script is not None and orig_script.is_file():
            meta_kv.append(f"Script-Orig: {orig_script}")
    if out_path is not None and out_path.exists():
        meta_kv.append(f"Output: {out_path}")
        if orig_out is not None and orig_out.is_file():
            meta_kv.append(f"Output-Orig: {orig_out}")
    if step_dir is not None:
        smeta_file = step_dir / "meta.json"
        if smeta_file.is_file():
            meta_kv.append(f"Meta: {smeta_file}")
    if resolved_sdir is not None and kind == "SESSION COMPLETED":
        b0 = resolved_sdir / "0"
        if b0.is_file():
            meta_kv.append(f"Bundle: {b0}")
            orig0 = _orig_file_backup_path(b0)
            if orig0.is_file():
                meta_kv.append(f"Original: {orig0}")

    body_sections = []
    step_reasoning = _resolve_step_reasoning(summary=summary, script_path=resolved_script, step_dir=step_dir)
    if step_reasoning and not for_sections:
        body_sections.extend(_format_reasoning_lines(step_reasoning, max_content_w, max_lines=None))
    out_breakdown: list[str] = []
    if kind != "START STEP" and not for_sections:
        out_breakdown = _collect_step_output_breakdown(
            label=label,
            sdir=resolved_sdir,
            out_path=out_path,
            script_path=resolved_script,
            rc=rc,
            duration_s=duration_s,
            op_timings=op_timings,
            failed_step=failed_step,
            max_width=max_content_w,
        )
    step_ops = [] if out_breakdown else _info_operation_steps(resolved_script, resolved_sdir, label)
    if out_breakdown:
        if body_sections:
            body_sections.append("")
        body_sections.extend(out_breakdown)
    elif step_ops and resolved_script is not None:
        if body_sections:
            body_sections.append("")
        body_sections.extend(
            _format_script_breakdown(step_ops, resolved_script, max_width=max_content_w)
        )

    if kind == "START STEP":
        warn_lines = _format_safety_warning_lines(
            [f for f in (findings or []) if isinstance(f, dict)], max_content_w
        )
        if warn_lines:
            if body_sections:
                body_sections.append("")
            body_sections.extend(warn_lines)
        if note.strip():
            if body_sections:
                body_sections.append("")
            body_sections.append("Analyzer:")
            for nline in note.strip().splitlines():
                body_sections.append(f"  {nline}")
        if orig_script is not None and orig_script.is_file():
            try:
                orig_text = orig_script.read_text(encoding="utf-8", errors="replace")
                w_eff = Path(wdir) if wdir else get_work_dir(resolved_sdir)
                orig_plan = analyze_script(
                    orig_text, work_dir=w_eff, label=label, check_syntax=False,
                    mounts=get_session_mounts(resolved_sdir),
                )
                if body_sections:
                    body_sections.append("")
                body_sections.extend(
                    _format_info_plan_section(f"Original Plan ({orig_script.name}):", orig_plan, max_content_w)
                )
            except OSError:
                pass

    if for_sections:
        return _align_kv_lines([*hdr_lines, *meta_kv]), body_sections
    if not body_sections and resolved_sdir is not None and (resolved_sdir / "0").is_file():
        fn_load = globals().get("load_session_bundle_plan")
        if callable(fn_load):
            s_plan = fn_load(resolved_sdir, resolved_sdir / "0")
            if isinstance(s_plan, dict):
                fn_parts = globals().get("format_bundle_parts_lines")
                part_lines = fn_parts(s_plan, max_width=max_content_w, totals=False) if callable(fn_parts) else []
                if part_lines:
                    p_cnt = int(s_plan.get("part_count") or 0)
                    shdr = f"Session Bundle Parts ({p_cnt}):"
                    body_sections.append(f"{_KEY_COLOR}{shdr}{_ANSI_RESET}" if _use_color() else shdr)
                    body_sections.extend(_colorize_bundle_lines(part_lines))

    if not body_sections:
        body_sections = ["(no additional details)"]
    return _align_kv_lines([*hdr_lines, *meta_kv]), body_sections


def _info_title_line(
    kind: str,
    label: str,
    *,
    sdir: Path | None,
    out_path: Path | None,
    script_path: Path | None,
    edit_target: Path | None,
    rc: int | None,
    edited: bool | None,
) -> tuple[str, str, bool]:
    title_col, border_col = _block_colors(kind, has_exit=(rc is not None and rc != 0))
    if kind == "START SESSION":
        primary_path = out_path if out_path is not None else (edit_target if edit_target is not None else (sdir / "0" if sdir is not None else None))
        is_edited = _is_file_edited(primary_path, _orig_file_backup_path(primary_path)) if (edited is None and primary_path is not None) else bool(edited)
    else:
        primary_path = out_path if (out_path is not None and out_path.exists()) else (edit_target if (edit_target is not None and edit_target.exists()) else script_path)
        if primary_path is None and sdir is not None and (sdir / "0").is_file():
            primary_path = sdir / "0"
        orig_sc = _orig_backup_path(script_path) if script_path is not None else None
        orig_o = _orig_file_backup_path(out_path) if out_path is not None else None
        is_edited = bool(edited if edited is not None else (_is_file_edited(out_path, orig_o) or _is_file_edited(script_path, orig_sc)))
    base_title = f"{kind} · {label}" if (label and label != kind) else kind
    short_path = _shorten_home_path(primary_path) if primary_path is not None else ""
    panel_title = f"{base_title} · {short_path}" if short_path else base_title
    if is_edited:
        panel_title += " (edited)"
    title_line = f"{title_col}{panel_title}{_ANSI_RESET}" if _use_color() else panel_title
    return title_line, border_col, is_edited


INFO_BOX_TITLES = {"START SESSION": "To Model · Initial Bundle", "END SESSION": "Session Summary"}


def _build_info_screen(
    title_kind: str,
    label: str,
    cols: int,
    rows: int,
    scroll_top: int,
    *,
    sdir: Path | None = None,
    out_path: Path | None = None,
    script_path: Path | None = None,
    edit_target: Path | None = None,
    rc: int | None = None,
    duration_s: float | None = None,
    op_timings: list[dict[str, object]] | None = None,
    failed_step: int | None = None,
    summary: dict[str, object] | None = None,
    findings: list[dict[str, object]] | None = None,
    note: str = "",
    sandbox_mode: str | None = None,
    extra_lines: list[str] | None = None,
    edited: bool | None = None,
    allow_copy: bool = False,
    part_cursor: int | None = None,
    search: PagerSearch | None = None,
    modal: tuple[str, str] | None = None,
    top_pills: list[tuple[str, str]] | None = None,
    meter: str = "",
) -> tuple[str, int, int]:
    kind = title_kind.strip()
    resolved_sdir = sdir if sdir is not None else _resolve_session_dir(label, out_path or script_path or edit_target)
    resolved_script = _resolve_info_step_script(label, resolved_sdir, script_path, out_path)
    title_line, border_col, is_edited = _info_title_line(
        kind,
        label,
        sdir=resolved_sdir,
        out_path=out_path,
        script_path=resolved_script,
        edit_target=edit_target,
        rc=rc,
        edited=edited,
    )
    max_content_w = max(1, cols - 4)

    hdr_kv, raw_body = _collect_info_report(
        title_kind=kind,
        label=label,
        max_content_w=max_content_w,
        sdir=sdir,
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
        edited=is_edited,
    )
    if top_pills is not None:
        pills = [*top_pills, *([("edited", "warn")] if is_edited else [])]
        badge = phase_badge(kind, rc=rc, duration_s=duration_s, running_s=None)
        header_rows = top_bar_lines(pills, badge, meter, cols)
    else:
        header_rows = [title_line]
    lead: list[str] = []
    for hline in hdr_kv:
        colored = _colorize_kv_line(_expand_tabs(hline), bright=True)
        lead.extend(_wrap_box_line(colored, max_content_w))
    div_char = "─" if _supports_utf8() else "-"
    div_line = div_char * max(8, max_content_w)
    lead.append(f"{border_col}{div_line}{_ANSI_RESET}" if _use_color() else div_line)

    body_items: list[str] = []
    for bline in raw_body:
        body_items.extend(_wrap_box_line(_expand_tabs(bline), max_content_w))
    all_items = [*lead, *body_items]

    is_table_view = kind == "START SESSION"
    selectable = [(p, r + len(lead)) for p, r in _find_selectable_part_rows(body_items)] if is_table_view else []
    selected_row_idx: int | None = None
    if part_cursor is not None and selectable:
        for pno, r_idx in selectable:
            if pno == part_cursor:
                selected_row_idx = r_idx
                break
        if selected_row_idx is None:
            selected_row_idx = selectable[0][1]
        all_items[selected_row_idx] = _highlight_selected_part_row(all_items[selected_row_idx], max_content_w)
    if is_table_view and out_path is not None and out_path.is_file():
        all_items.extend(bundle_log_rows(resolved_sdir, out_path, part_cursor, max_content_w))

    has_script = resolved_script is not None and resolved_script.is_file()
    has_output = kind != "START SESSION" and out_path is not None and out_path.is_file()
    has_edit = edit_target is not None and edit_target.is_file()

    footer_tail: list[str] = []
    meta_file = _info_meta_path(kind, resolved_sdir, resolved_script, out_path)
    if selected_row_idx is not None:
        scroll_hint = "Up/Down j/k: select part"
        footer_tail.append("Enter: open part")
        footer_tail.append("Tab/Esc: exit parts")
    else:
        scroll_hint = "Up/Down j/k PgUp/PgDn: scroll"
        if has_edit:
            footer_tail.append("e(dit)")
        if allow_copy and has_edit:
            footer_tail.append("p(rompt)")
        if has_script:
            footer_tail.append("s(cript)")
        if has_output:
            footer_tail.append("o(utput)")
        if meta_file is not None:
            footer_tail.append("m(eta)")
        if selectable or (kind == "START SESSION" and _info_part_total(resolved_sdir, out_path) > 0):
            footer_tail.append("Tab: parts")
        if allow_copy:
            footer_tail.append("Enter: copy")
        footer_tail.extend([HISTORY_HINT, "q: quit"])

    viewport_rows = max(1, rows - len(header_rows) - 3)
    if selected_row_idx is not None:
        if selected_row_idx < scroll_top:
            scroll_top = selected_row_idx
        elif selected_row_idx >= scroll_top + viewport_rows:
            scroll_top = selected_row_idx - viewport_rows + 1

    return _compose_pager_frame(
        header_rows,
        all_items,
        cols,
        rows,
        scroll_top,
        footer_tail,
        scroll_hint=scroll_hint,
        position_label=f"Part {part_cursor}/{len(selectable)}" if selected_row_idx is not None else None,
        always_hint=selected_row_idx is not None,
        search=search,
        box_title=INFO_BOX_TITLES.get(kind, kind),
        modal=modal,
    )


def _show_info_view(
    *,
    title_kind: str,
    label: str,
    tty_r,
    tty_w,
    sdir: Path | None = None,
    out_path: Path | None = None,
    script_path: Path | None = None,
    edit_target: Path | None = None,
    rc: int | None = None,
    duration_s: float | None = None,
    op_timings: list[dict[str, object]] | None = None,
    failed_step: int | None = None,
    summary: dict[str, object] | None = None,
    findings: list[dict[str, object]] | None = None,
    note: str = "",
    sandbox_mode: str | None = None,
    extra_lines: list[str] | None = None,
    edited: bool | None = None,
    allow_copy: bool = False,
    on_edit_callback=None,
    focus_section: str | None = None,
    dialogue: str | None = None,
    conflict: dict[str, object] | None = None,
    choice: str | None = None,
    executor=None,
    autostart: bool = False,
) -> dict[str, object]:
    kind = title_kind.strip()
    scroll_top = 0
    part_cursor: int | None = None
    search = PagerSearch()
    resolved_sdir = sdir if sdir is not None else _resolve_session_dir(label, out_path or script_path or edit_target)
    view = InfoViewState(
        kind=kind,
        label=label,
        tty_r=tty_r,
        tty_w=tty_w,
        resolved_sdir=resolved_sdir,
        out_path=out_path,
        script_path=script_path,
        edit_target=edit_target,
        rc=rc,
        duration_s=duration_s,
        op_timings=op_timings,
        failed_step=failed_step,
        sandbox_mode=sandbox_mode,
        extra_lines=extra_lines,
        allow_copy=allow_copy,
        on_edit_callback=on_edit_callback,
        any_edited=False,
        cur_summary=summary,
        cur_findings=findings,
        cur_note=note,
        cur_edited=edited,
        dialogue=dialogue,
        conflict=conflict,
        choice=choice,
        status=[],
        executor=executor,
        autostart=autostart,
    )

    alt_screen_enter(tty_w)
    handoff = False
    try:
        if kind in _RIBBON_INFO_KINDS:
            res = _run_sections(view, focus_section)
            handoff = fullscreen_handoff(res)
            return {**res, "reopen": view.reopen} if view.reopen is not None else res
        first_read = True
        leave_pending = False
        meter_sig: tuple[object, ...] | None = None
        meter = ""
        while True:
            cols, rows = _term_size()
            sig = (view.any_edited, _stat_sig(resolved_sdir / "0") if resolved_sdir is not None else None)
            if sig != meter_sig:
                meter_sig, meter = sig, _meter_line(view)
            resolved_script = _resolve_info_step_script(label, resolved_sdir, script_path, out_path)
            has_script = resolved_script is not None and resolved_script.is_file()
            has_output = kind != "START SESSION" and out_path is not None and out_path.is_file()
            part_total = _info_part_total(resolved_sdir, out_path) if kind == "START SESSION" else 0
            if part_cursor is not None:
                if part_total < 1:
                    part_cursor = None
                else:
                    part_cursor = max(1, min(part_total, part_cursor))
            frame, scroll_top, viewport_rows = _build_info_screen(
                kind,
                label,
                cols,
                rows,
                scroll_top,
                sdir=resolved_sdir,
                out_path=out_path,
                script_path=resolved_script,
                edit_target=edit_target,
                rc=rc,
                duration_s=duration_s,
                op_timings=op_timings,
                failed_step=failed_step,
                summary=view.cur_summary,
                findings=view.cur_findings,
                note=view.cur_note,
                sandbox_mode=sandbox_mode,
                extra_lines=extra_lines,
                edited=view.cur_edited,
                allow_copy=allow_copy,
                part_cursor=part_cursor,
                search=search,
                modal=(LEAVE_CONFIRM, "warn") if leave_pending else None,
                top_pills=_top_bar_pills(view),
                meter=meter,
            )
            tty_w.write(frame)
            tty_w.flush()
            key = _read_pager_key(tty_r, flush=first_read, quit_key="quit")
            first_read = False
            if key == "resize" or _handle_search_key(search, key, tty_r, tty_w):
                continue
            if key == "enter":
                key = "copy"
            if leave_pending:
                leave_pending = False
                if key == "copy":
                    return {"action": "back", "edited": view.any_edited}
                continue
            if key in HISTORY_NAV:
                return {"action": "history", "nav": key, "edited": view.any_edited}
            if part_cursor is not None:
                if key in ("tab", "esc"):
                    part_cursor = None
                    continue
                if key == "down":
                    part_cursor = min(part_total, part_cursor + 1)
                    continue
                if key == "up":
                    part_cursor = max(1, part_cursor - 1)
                    continue
                if key == "top":
                    part_cursor = 1
                    continue
                if key == "bottom":
                    part_cursor = part_total
                    continue
                if key == "copy":
                    part_cursor, cb = _open_part_viewer(view, part_cursor)
                    if cb and cb.get("reject_msg"):
                        return {"action": "reject", "edited": view.any_edited, "reject_msg": cb["reject_msg"]}
                    continue
            if key == "tab" and part_total > 0:
                part_cursor = 1
                continue
            new_scroll = _apply_pager_scroll(key, scroll_top, viewport_rows)
            if new_scroll is not None:
                scroll_top = new_scroll
            elif key in ("edit", "edit_external") and edit_target is not None and edit_target.is_file():
                cb = _edit_for_key(view, edit_target, key)
                if cb and cb.get("reject_msg"):
                    return {"action": "reject", "edited": view.any_edited, "reject_msg": cb["reject_msg"]}
            elif key == "prompt" and allow_copy and edit_target is not None and edit_target.is_file():
                cb = _prompt_artifact(view, edit_target)
                if cb and cb.get("reject_msg"):
                    return {"action": "reject", "edited": view.any_edited, "reject_msg": cb["reject_msg"]}
            elif key == "script" and has_script and resolved_script is not None:
                cb = _edit_artifact(view, resolved_script)
                if cb and cb.get("reject_msg"):
                    return {"action": "reject", "edited": view.any_edited, "reject_msg": cb["reject_msg"]}
            elif key == "output" and has_output and out_path is not None:
                _edit_artifact(view, out_path)
            elif key == "meta":
                _open_meta(view, _info_meta_path(kind, resolved_sdir, resolved_script, out_path))
            elif key == "copy" and allow_copy:
                return {"action": "copy", "edited": view.any_edited}
            elif key == "quit":
                leave_pending = True
            elif key == "back":
                return {"action": "back", "edited": view.any_edited}
    finally:
        if not handoff:
            alt_screen_release(tty_w)
