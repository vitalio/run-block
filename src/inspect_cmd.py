def _archive_mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def _done_badge(sdir: Path) -> str:
    if is_session_cancelled(sdir):
        return " [CANCELLED]"
    return " [DONE]" if is_session_completed(sdir) else ""


def _parse_iso_utc(ts: object) -> float | None:
    if not isinstance(ts, str) or not ts.strip():
        return None
    raw = ts.strip()
    try:
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        return datetime.fromisoformat(raw).timestamp()
    except ValueError:
        return None


def _session_stats_lines(meta: dict[str, object]) -> list[str]:
    stats = _session_stats(meta)
    total = stat_int(stats, "steps")
    outcomes = [
        f"{count} {label}"
        for key, label in (("ok", "ok"), ("failed", "failed"))
        if (count := stat_int(stats, key)) > 0
    ]
    modifiers = [
        f"{count} {label}"
        for key, label in (("fix", "fix"), ("renumbered", "renumbered"))
        if (count := stat_int(stats, key)) > 0
    ]
    groups = [", ".join(g) for g in (outcomes, modifiers) if g]
    steps_line = f"Steps: {total} ({' · '.join(groups)})" if groups else f"Steps: {total}"

    exec_dur = format_duration(stat_int(stats, "duration_ms") / 1000.0)
    started_at = stats.get("started_at")
    completed_at = meta.get("completed_at") or stats.get("completed_at")
    start_ts = _parse_iso_utc(started_at)
    end_ts = _parse_iso_utc(completed_at)
    if start_ts is not None and end_ts is not None and end_ts > start_ts:
        wall_dur = format_duration(end_ts - start_ts)
        dur_line = f"Duration: {wall_dur} ({exec_dur} exec)"
    else:
        dur_line = f"Duration: {exec_dur}"

    lines = [steps_line, dur_line]
    if started_at:
        lines.append(f"Started: {started_at}")
    if completed_at:
        lines.append(f"Completed: {completed_at}")
    if meta.get("completed_note"):
        lines.append(f"Note: {meta['completed_note']}")
    return lines


def render_end_session_card(sdir: Path, *, headless: bool = False) -> None:
    name = sdir.name
    meta = read_session_meta(sdir)
    lines = format_session_header_lines(
        label=name, sdir=sdir, clamp_width=card_cols() - 2, extra=_session_stats_lines(meta)
    )
    report = str(meta.get("completed_report") or "").strip()
    if report:
        lines.extend(["", "Report:", *(f"  {ln}" for ln in report.splitlines())])
    if headless:
        body = [
            ln
            for ln in lines
            if ln.strip() and not re.match(r"^Session:\s+", ln)
        ]
        sys.stdout.write(f"[{name}] END SESSION\n" + "".join(f"{ln}\n" for ln in body))
    else:
        sys.stdout.write(format_info_box("END SESSION", lines) + "\n")
    sys.stdout.flush()


def _done_resolve(base: Path, session: str | None) -> tuple[Path | None, str, str | None]:
    """Resolve the session to complete; returns (dir, name, completed_when) with a time when already done."""
    prog = prog_name()
    if session:
        if not is_valid_session_name(session):
            raise SystemExit(f"{prog}: session {session!r} not found in {base}")
        sdir: Path | None = base / session
        if not sdir.is_dir():
            arch_path = session_archive_path(base, session)
            if not arch_path.is_file():
                raise SystemExit(f"{prog}: session {session!r} not found in {base}")
            arch_meta = _read_archived_meta(arch_path, session)
            if arch_meta.get("completed"):
                return None, session, str(arch_meta.get("completed_at") or "unknown time")
            sdir = restore_archived_session(base, session)
    else:
        parent_ref = parent_run_block_ref()
        if parent_ref is not None and (base / parent_ref[0]).is_dir():
            sdir = base / parent_ref[0]
        else:
            sdir = _find_latest_session_dir()
            if sdir is None:
                archives = sorted(
                    iter_session_archives(base),
                    key=lambda item: (_archive_mtime(item[1]), item[0]),
                )
                if not archives:
                    raise SystemExit(f"{prog}: no sessions found in {base}")
                arch_name, arch_path = archives[-1]
                arch_meta = _read_archived_meta(arch_path, arch_name)
                if arch_meta.get("completed"):
                    return None, arch_name, str(arch_meta.get("completed_at") or "unknown time")
                sdir = restore_archived_session(base, arch_name)
                if sdir is None:
                    raise SystemExit(f"{prog}: no sessions found in {base}")
    if sdir is None:
        raise SystemExit(f"{prog}: session {session!r} not found in {base}")
    if is_session_completed(sdir):
        return sdir, sdir.name, str(read_session_meta(sdir).get("completed_at") or "unknown time")
    return sdir, sdir.name, None


def cmd_done(
    session: str | None = None,
    note: str | None = None,
    auto_yes: bool = False,
    *,
    report: str | None = None,
    no_archive: bool = False,
) -> int:
    headless = auto_yes or os.environ.get("RUN_BLOCK_HEADLESS") == "1"
    sdir, name, when = _done_resolve(ensure_base(), session)
    if when is not None:
        sys.stdout.write(f"{prog_name()}: session {name} is already marked as completed ({when})\n")
        return 0
    assert sdir is not None
    set_session_completed(sdir, note=note, report=report)
    if in_run_block() and append_deferred_card("end_session", session=name):
        sys.stdout.write(f"{prog_name()}: session {name} marked completed\n")
        sys.stdout.flush()
        return 0
    render_end_session_card(sdir, headless=headless)
    if not no_archive:
        maybe_auto_archive_session(sdir)
    return 0


def _step_sort_key(stem: str) -> tuple[int, int]:
    if "_" in stem:
        b, s = stem.split("_", 1)
        return (int(b) if b.isdigit() else 0, int(s) if s.isdigit() else 0)
    return (int(stem) if stem.isdigit() else 0, 0)


def _meta_int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _step_outcome_from_meta(meta: dict[str, object]) -> dict[str, object]:
    recorded = meta.get("outcome")
    duration_ms = _meta_int(meta.get("duration_ms"))
    return {
        "outcome": recorded if recorded in STEP_OUTCOMES else "saved",
        "exit_code": _meta_int(meta.get("exit_code")),
        "duration_ms": duration_ms,
        "duration": format_duration(duration_ms / 1000.0) if isinstance(duration_ms, int) else None,
        "reason": meta.get("reason") or None,
        "fix_target": meta.get("fix_target") or None,
    }


def _step_status_from_meta(meta: dict[str, object]) -> str:
    info = _step_outcome_from_meta(meta)
    ms = info["duration_ms"]
    return format_step_status(str(info["outcome"]), info["exit_code"], ms / 1000.0 if isinstance(ms, int) else None)


def _step_outcome(sdir: Path, stem: str) -> dict[str, object]:
    return _step_outcome_from_meta(read_step_meta(_step_dir(sdir, stem)))


def _step_status(sdir: Path, stem: str) -> str:
    return _step_status_from_meta(read_step_meta(_step_dir(sdir, stem)))


def _find_latest_step(session: str | None = None) -> tuple[str, str]:
    base = ensure_base()
    if session:
        if is_valid_session_name(session):
            restore_archived_session(base, session)
        sdirs = [base / session] if is_valid_session_name(session) and (base / session).is_dir() else []
        for sdir in sdirs:
            scripts = [p.parent.name for p in _iter_session_scripts(sdir)]
            if scripts:
                return sdir.name, scripts[-1]
        raise SystemExit(f"{prog_name()}: no saved blocks found in {base}")
    active_dirs = iter_active_session_dirs(base)
    active_names = {d.name for d in active_dirs}
    candidates: list[tuple[float, str, str, Path]] = [
        (_session_mtime(d), d.name, "active", d) for d in active_dirs
    ]
    for name, ap in iter_session_archives(base):
        if name not in active_names:
            candidates.append((_archive_mtime(ap), name, "archive", ap))
    candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
    for _mt, name, kind, path in candidates:
        if kind == "active":
            scripts = [p.parent.name for p in _iter_session_scripts(path)]
            if scripts:
                return name, scripts[-1]
        else:
            info = inspect_archived_session(path, name)
            arch_scripts = info["script_steps"]
            if isinstance(arch_scripts, list) and arch_scripts:
                restore_archived_session(base, name)
                return name, str(arch_scripts[-1])
    raise SystemExit(f"{prog_name()}: no saved blocks found in {base}")


def _session_open_hint(sdir: Path) -> str:
    if get_session_state(sdir) in ("active", "bundle-only"):
        return f"next: {sdir.name}/{next_free_step(sdir, min_step=1)}"
    return ""


def _session_tail(sdir: Path) -> str:
    hint = _session_open_hint(sdir)
    return f"  {hint}" if hint else _done_badge(sdir)


def _clip_list_desc(desc: str, limit: int = 56) -> str:
    return desc if len(desc) <= limit else desc[: limit - 3] + "..."


def _bundle_row_desc_from_headers(meta_headers: list[tuple[str, str]]) -> str:
    headers = {k.lower(): v for k, v in meta_headers}
    ctx = [f"{label}: {headers[key]}" for key, label in (("task", "Task"), ("role", "Role")) if headers.get(key)]
    joined = "; ".join(ctx)
    return "Session context bundle (0)" + (f"; {joined}" if joined else "")


def _bundle_row_desc(sdir: Path) -> str:
    return _bundle_row_desc_from_headers(_parse_meta_header_items(sdir))


def _format_step_row_desc(
    sh_text: str | None,
    step_meta: dict[str, object],
    *,
    work_dir: Path | None = None,
    mounts: list[Path] | None = None,
) -> str:
    if sh_text is not None:
        summary = summarize_script_actions(sh_text, work_dir=work_dir, mounts=mounts)
        rows = summary.get("rows") or []
        return _clip_list_desc("; ".join(f"{k}: {v}" for k, v in rows[:2]) if rows else "")
    info = _step_outcome_from_meta(step_meta)
    parts = []
    if info["reason"]:
        parts.append(f"Reason: {info['reason']}")
    if info["fix_target"]:
        parts.append(f"--fix {info['fix_target']}")
    return _clip_list_desc("; ".join(parts))


def _step_row_desc(sdir: Path, stem: str) -> str:
    step_d = _step_dir(sdir, stem)
    script = step_d / "block.sh"
    sh_text = script.read_text(encoding="utf-8", errors="replace") if script.is_file() else None
    return _format_step_row_desc(
        sh_text,
        read_step_meta(step_d),
        work_dir=get_work_dir(sdir),
        mounts=get_session_mounts(sdir),
    )


def _fmt_utc(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _context_text_from_headers(header_items: list[tuple[str, str]]) -> str:
    headers = {k.lower(): v for k, v in header_items}
    pairs = (("workdir", "Workdir"), ("role", "Role"), ("task", "Task"))
    return "  ".join(f"{label}: {headers[key]}" for key, label in pairs if headers.get(key))


def _session_context_text(sdir: Path) -> str:
    return _context_text_from_headers(parse_bundle_header_items(sdir))


def _headers_match_query(name: str, header_items: list[tuple[str, str]], query: str) -> bool:
    needle = query.lower()
    values = [name] + [v for _k, v in header_items]
    return any(needle in v.lower() for v in values)


def _session_matches(sdir: Path, query: str) -> bool:
    return _headers_match_query(sdir.name, parse_bundle_header_items(sdir, include_transport=False), query)


def _write_block_rows(sdir: Path, limit: int | None = None) -> None:
    session = sdir.name
    if (sdir / "0").is_file():
        ref0 = f"{session}/0"
        sys.stdout.write(f"  {ref0:<10}  {'bundle':<24}  {_bundle_row_desc(sdir)}\n")
    steps = _iter_session_steps(sdir)
    for step_d in steps if limit is None else steps[-limit:]:
        stem = step_d.name
        ref = f"{session}/{stem}"
        sys.stdout.write(f"  {ref:<10}  {_step_status(sdir, stem):<24}  {_step_row_desc(sdir, stem)}\n")


def _write_archived_block_rows(arch_path: Path, session: str, limit: int | None = None) -> None:
    info = inspect_archived_session(arch_path, session, include_scripts=True)
    meta_headers = info["meta_headers"] if isinstance(info.get("meta_headers"), list) else []
    headers = info["headers"] if isinstance(info.get("headers"), list) else []
    wdir = _workdir_from_header_map({k.lower(): v for k, v in headers})
    if info.get("has_bundle"):
        ref0 = f"{session}/0"
        sys.stdout.write(f"  {ref0:<10}  {'bundle':<24}  {_bundle_row_desc_from_headers(meta_headers)}\n")
    steps = info["steps"] if isinstance(info.get("steps"), list) else []
    step_metas = info["step_metas"] if isinstance(info.get("step_metas"), dict) else {}
    step_scripts = info["step_scripts"] if isinstance(info.get("step_scripts"), dict) else {}
    for stem in (steps if limit is None else steps[-limit:]):
        ref = f"{session}/{stem}"
        sm = step_metas.get(stem, {})
        sh_text = step_scripts.get(stem)
        desc = _format_step_row_desc(sh_text, sm, work_dir=wdir)
        sys.stdout.write(f"  {ref:<10}  {_step_status_from_meta(sm):<24}  {desc}\n")


def cmd_list(session: str | None = None, query: str | None = None, *, archive_only: bool = False) -> int:
    base = ensure_base()
    _warn_if_state_oversized(base)
    if not session:
        entries: list[dict[str, object]] = []
        active_dirs = [] if archive_only else iter_active_session_dirs(base)
        active_names = {d.name for d in active_dirs}
        for sdir in active_dirs:
            steps = [d.name for d in _iter_session_steps(sdir)]
            sz = _dir_size_bytes(sdir)
            mt = _session_mtime(sdir)
            if steps:
                last = f"{sdir.name}/{steps[-1]} ({_step_status(sdir, steps[-1])})"
            elif (sdir / "0").is_file():
                last = f"{sdir.name}/0 (bundle)"
            else:
                last = "empty"
            entries.append({
                "name": sdir.name,
                "archived": False,
                "path": sdir,
                "steps": steps,
                "size": sz,
                "mtime": mt,
                "last": last,
                "tail": _session_tail(sdir),
                "headers": parse_bundle_header_items(sdir, include_transport=False),
            })
        for name, arch_path in iter_session_archives(base):
            if not archive_only and name in active_names:
                continue
            info = inspect_archived_session(arch_path, name)
            steps = [str(s) for s in (info["steps"] if isinstance(info.get("steps"), list) else [])]
            step_metas = info["step_metas"] if isinstance(info.get("step_metas"), dict) else {}
            sz = int(info.get("size") or 0)
            mt = float(info.get("mtime") or 0.0)
            completed = bool(info.get("completed"))
            cancelled = bool(info.get("cancelled"))
            has_bundle = bool(info.get("has_bundle"))
            if steps:
                last = f"{name}/{steps[-1]} ({_step_status_from_meta(step_metas.get(steps[-1], {}))})"
            elif has_bundle:
                last = f"{name}/0 (bundle)"
            else:
                last = "empty"
            if cancelled:
                tail = " [CANCELLED] [ARCHIVED]"
            elif completed:
                tail = " [DONE] [ARCHIVED]"
            elif steps or has_bundle:
                tail = f"  next: {name}/{_next_free_step_from_names(steps, min_step=1)} [ARCHIVED]"
            else:
                tail = " [ARCHIVED]"
            entries.append({
                "name": name,
                "archived": True,
                "path": arch_path,
                "steps": steps,
                "size": sz,
                "mtime": mt,
                "last": last,
                "tail": tail,
                "headers": info["headers"] if isinstance(info.get("headers"), list) else [],
            })
        entries.sort(key=lambda e: (float(e["mtime"]), str(e["name"])))
        label_plural = "archived sessions" if archive_only else "sessions"
        title_plural = "Archived sessions" if archive_only else "Sessions"
        if not entries:
            sys.stdout.write(f"No {label_plural} in {base} (0 B)\n")
            return 0
        if query is not None:
            entries = [
                e for e in entries
                if _headers_match_query(str(e["name"]), e["headers"], query)  # type: ignore[arg-type]
            ]
            if not entries:
                sys.stdout.write(f"No {label_plural} matching {query!r} in {base}\n")
                return 0
            sys.stdout.write(f"{title_plural} in {base} matching {query!r}:\n")
        else:
            sys.stdout.write(f"{title_plural} in {base}:\n")
        total_bytes = 0
        archived_count = 0
        for e in entries:
            name = str(e["name"])
            steps = e["steps"]  # type: ignore[assignment]
            sz = int(e["size"])  # type: ignore[arg-type]
            mt = float(e["mtime"])  # type: ignore[arg-type]
            total_bytes += sz
            if e["archived"]:
                archived_count += 1
            sys.stdout.write(
                f"  {name:<8}  {len(steps):>3} block(s)  {_human_size(sz):>9}  "
                f"{_fmt_utc(mt)}   last: {e['last']}{e['tail']}\n"
            )
            ctx = _context_text_from_headers(e["headers"])  # type: ignore[arg-type]
            if ctx:
                sys.stdout.write(f"    {ctx}\n")
        if archive_only:
            sys.stdout.write(
                f"Total archived storage: {_human_size(total_bytes)} ({len(entries)} archived session(s))\n"
            )
        elif archived_count:
            sys.stdout.write(
                f"Total storage: {_human_size(total_bytes)} ({len(entries)} session(s), {archived_count} archived)\n"
            )
        else:
            sys.stdout.write(f"Total storage: {_human_size(total_bytes)} ({len(entries)} session(s))\n")
        latest = entries[-1]
        latest_name = str(latest["name"])
        sys.stdout.write(f"\nRecent blocks in {latest_name}:\n")
        if latest["archived"]:
            _write_archived_block_rows(latest["path"], latest_name, limit=15)  # type: ignore[arg-type]
        else:
            _write_block_rows(latest["path"], limit=15)  # type: ignore[arg-type]
        return 0

    if not is_valid_session_name(session):
        kind = "archived session" if archive_only else "session"
        raise SystemExit(f"{prog_name()}: {kind} {session!r} not found in {base}")
    sdir = base / session
    if not archive_only and sdir.is_dir():
        size = _human_size(_dir_size_bytes(sdir))
        hint = _session_open_hint(sdir)
        detail = f"{size}, {hint}" if hint else size
        sys.stdout.write(f"Blocks in {session} ({detail}){_done_badge(sdir)}:\n")
        _write_block_rows(sdir, limit=15)
        return 0
    arch_path = session_archive_path(base, session)
    if arch_path.is_file():
        info = inspect_archived_session(arch_path, session)
        size = _human_size(int(info.get("size") or 0))
        steps = [str(s) for s in (info["steps"] if isinstance(info.get("steps"), list) else [])]
        completed = bool(info.get("completed"))
        has_bundle = bool(info.get("has_bundle"))
        hint = "" if completed or not (steps or has_bundle) else f"next: {session}/{_next_free_step_from_names(steps, min_step=1)}"
        detail = f"{size}, archived, {hint}" if hint else f"{size}, archived"
        done_badge = " [DONE]" if completed else ""
        sys.stdout.write(f"Blocks in {session} ({detail}){done_badge}:\n")
        _write_archived_block_rows(arch_path, session, limit=15)
        return 0
    kind = "archived session" if archive_only else "session"
    raise SystemExit(f"{prog_name()}: {kind} {session!r} not found in {base}")


def cmd_info(session: str | None = None) -> int:
    base = ensure_base()
    if session is None:
        session = _find_latest_session(restore_archived=True)
    elif is_valid_session_name(session):
        restore_archived_session(base, session)
    sdir = base / session
    if not is_valid_session_name(session) or not sdir.is_dir():
        raise SystemExit(f"{prog_name()}: session {session!r} not found in {base}")
    meta = read_session_meta(sdir)
    lines = [
        f"Session: {session}",
        f"Path: {sdir}",
        f"State: {get_session_state(sdir)}",
        f"Size: {_human_size(_dir_size_bytes(sdir))}",
        f"Updated: {_fmt_utc(_session_mtime(sdir))}",
    ]
    hint = _session_open_hint(sdir)
    if hint:
        lines.append(f"Next: {hint.removeprefix('next: ')}")
    lines.extend(_session_stats_lines(meta))
    lines.append("Headers:")
    items = parse_bundle_header_items(sdir)
    if items:
        lines.extend(f"  {k}: {v}" for k, v in items)
    else:
        lines.append("  (none)")
    lines.append("Blocks:")
    sys.stdout.write("".join(f"{ln}\n" for ln in lines))
    _write_block_rows(sdir)
    return 0


def cmd_info_view(ref: str | None = None) -> int:
    """Open the fullscreen step view for <session>[/<step>] (default: latest step of the latest session)."""
    prog = prog_name()
    if in_run_block():
        sys.stderr.write(f"{prog}: cannot open --info from inside a running block\n")
        return 2
    base = ensure_base()
    m = re.fullmatch(r"([A-Za-z0-9._-]+)(?:/(\d+(?:_\d+)?))?", ref) if ref is not None else None
    if ref is not None and m is None:
        raise SystemExit(f"{prog}: invalid reference {ref!r} (usage: {prog} --info [session[/step]])")
    if m is not None:
        sess_name = m.group(1)
        if not is_valid_session_name(sess_name):
            raise SystemExit(f"{prog}: session {sess_name!r} not found in {base}")
        restore_archived_session(base, sess_name)
        sdir = base / sess_name
        if not sdir.is_dir():
            raise SystemExit(f"{prog}: session {sess_name!r} not found in {base}")
    else:
        found = _find_latest_session_dir(restore_archived=True)
        if found is None:
            raise SystemExit(f"{prog}: no sessions found in {base}")
        sdir = found
    labels = session_history_labels(sdir)
    if not labels:
        raise SystemExit(f"{prog}: no saved steps found in session {sdir.name}")
    head_label = labels[-1]
    req_label = f"{sdir.name}/{m.group(2)}" if m is not None and m.group(2) else head_label
    if req_label not in labels:
        raise SystemExit(f"{prog}: step {req_label} not found in {sdir}")
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        sys.stderr.write(f"{prog}: --info requires an interactive terminal\n")
        return 2
    kwargs = history_view_kwargs(sdir, head_label)
    out_path = kwargs.get("out_path") if isinstance(kwargs.get("out_path"), Path) else None
    script_path = kwargs.get("script_path") if isinstance(kwargs.get("script_path"), Path) else None
    in_place: list[_StepExecution] = []
    if head_label.endswith("/0"):
        dialogue: str | None = "session"
        allow_copy = True
    elif out_path is not None and out_path.is_file():
        kwargs.update(_existing_step_info(out_path))
        dialogue = "end"
        allow_copy = True
    elif script_path is not None and script_path.is_file():
        dialogue = "start"
        allow_copy = False
        wdir = get_work_dir(sdir)
        mounts = get_session_mounts(sdir)
        sb_mode = get_sandbox_mode(sdir)
        shell_bin, _ = get_setting("shell")
        script_text = script_path.read_text(encoding="utf-8", errors="replace")
        summary = summarize_script_actions(script_text, work_dir=wdir, mounts=mounts)
        summary["sandbox"] = sb_mode
        reasoning = _resolve_step_reasoning(script_path=script_path, step_dir=script_path.parent) or None
        if reasoning:
            summary["reasoning"] = reasoning
        findings = scan_script_risks(script_text)

        def _exec_head() -> _StepExecution | None:
            if not script_path.is_file():
                return None
            cur_text = script_path.read_text(encoding="utf-8", errors="replace")
            chk = subprocess.run(
                [shell_bin, "-n", str(script_path)], cwd=wdir, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True, check=False,
            )
            if chk.returncode != 0:
                return None
            cur_sum = summarize_script_actions(cur_text, work_dir=wdir, mounts=mounts)
            cur_sum["sandbox"] = sb_mode
            if reasoning:
                cur_sum["reasoning"] = reasoning
            (script_path.parent / "aborted").unlink(missing_ok=True)
            exe = _StepExecution(
                head_label, script_path, script_path.parent / "out", cur_text, cur_sum,
                work_dir=wdir, sandbox_mode=sb_mode, mounts=mounts, shell_bin=shell_bin,
                reasoning=reasoning, live=True,
            )
            in_place.append(exe)
            exe.start()
            return exe

        kwargs.update(summary=summary, findings=findings, sandbox_mode=sb_mode, executor=_exec_head)
    else:
        dialogue = None
        allow_copy = False
    try:
        tty_w, tty_r = open_tty()
    except OSError as exc:
        sys.stderr.write(f"{prog}: cannot open terminal: {exc}\n")
        return 2
    was_completed = is_session_completed(sdir)
    try:
        with tty_w, tty_r:
            state = _show_info_fullscreen(
                tty_r=tty_r, tty_w=tty_w, allow_copy=allow_copy, dialogue=dialogue,
                focus_card=req_label if req_label != head_label else None, **kwargs,
            )
    finally:
        for exe_live in in_place:
            try:
                if exe_live.rc is None:
                    exe_live.finish()
            finally:
                exe_live.close()
    if state.get("action") == "paste":
        main_screen_write(sys.stdout, apply_dialogue_exit(state) + "\n")
    elif state.get("action") == "decision" and state.get("decision") == "yes" and script_path is not None:
        return run_script(head_label, script_path, script_path.parent / "out", auto_yes=True)
    elif state.get("action") == "back":
        _offer_head_card(sdir)
        if not was_completed and is_session_completed(sdir):
            maybe_auto_archive_session(sdir)
    return 0


def _offer_head_card(sdir: Path) -> None:
    """After leaving run -i, continue in the live inline card of the session head."""
    labels = session_history_labels(sdir)
    if not labels:
        return
    head = labels[-1]
    if head.endswith("/0"):
        render_start_session_card(sdir)
        return
    kw = history_view_kwargs(sdir, head)
    out = kw.get("out_path")
    script = kw.get("script_path")
    if isinstance(out, Path) and out.is_file():
        info = _existing_step_info(out)
        offer_clipboard_copy(
            head, out, rc=info.get("rc"), title_kind=str(info.get("title_kind") or "END STEP"),
            duration_s=info.get("duration_s"), op_timings=info.get("op_timings"),
            failed_step=info.get("failed_step"), sdir=sdir,
        )
    elif isinstance(script, Path) and script.is_file():
        run_script(head, script, script.parent / "out")
    elif is_session_completed(sdir):
        render_end_session_card(sdir)


def _find_latest_session(*, restore_archived: bool = False) -> str:
    sdir = _find_latest_session_dir(restore_archived=restore_archived)
    if sdir is None:
        raise SystemExit(f"{prog_name()}: no sessions found in {ensure_base()}")
    return sdir.name


def _resolve_bundle_show_target(ref: str | None, flag: str) -> tuple[str, Path, Path]:
    prog = prog_name()
    if ref is None:
        session, step = _find_latest_session(restore_archived=True), "0"
    elif "/" in ref:
        session, step = parse_ref(ref, allow_fix_step=True)
    else:
        session, step = parse_ref(f"{ref}/0", allow_fix_step=True)
    if step != "0":
        raise SystemExit(f"{prog}: {flag} applies only to the <session>/0 bundle (got {session}/{step})")
    base = ensure_base()
    restore_archived_session(base, session)
    sdir = base / session
    bundle_path = sdir / "0"
    if not bundle_path.is_file():
        raise SystemExit(f"{prog}: bundle {session}/0 not found ({bundle_path})")
    return session, sdir, bundle_path


def _show_bundle_part(ref: str | None, part: int) -> int:
    prog = prog_name()
    session, sdir, bundle_path = _resolve_bundle_show_target(ref, "--part")
    plan = load_session_bundle_plan(sdir, bundle_path)
    if plan is None:
        raise SystemExit(f"{prog}: no bundle data found for session {session!r}")
    text = bundle_path.read_text(encoding="utf-8", errors="replace")
    try:
        entry, chunk = extract_bundle_part(plan, text, part)
    except ValueError as exc:
        raise SystemExit(f"{prog}: {session}/0: {exc}")
    sys.stderr.write(format_part_header(f"{session}/0", entry, int(plan.get("part_count") or 0)))
    sys.stdout.write(chunk)
    return 0


def _show_bundle_scope(ref: str | None, scope: str, transport: str | None = None) -> int:
    session, sdir, _bundle_path = _resolve_bundle_show_target(ref, f"--{scope}")
    try:
        split = split_bundle_scope_for_transport(sdir, transport)
    except (FileNotFoundError, ValueError) as exc:
        raise SystemExit(f"{prog_name()}: {session}/0: {exc}")
    text = str(split.get(scope) or "")
    if text:
        sys.stdout.write(text if text.endswith("\n") else f"{text}\n")
    return 0


def _read_step_artifact(path: Path, label: str, what: str) -> str:
    if not path.is_file():
        raise SystemExit(f"{prog_name()}: {what} of {label} not found ({path})")
    return path.read_text(encoding="utf-8", errors="replace")


def cmd_show(
    ref: str | None = None, part: int | None = None, only: str | None = None, transport: str | None = None,
) -> int:
    if part is not None:
        return _show_bundle_part(ref, part)
    if only in ("system", "user"):
        return _show_bundle_scope(ref, only, transport)
    if ref and "/" not in ref:
        if only is None:
            return cmd_info(ref)
        session, step = _find_latest_step(ref)
    elif ref:
        session, step = parse_ref(ref, allow_fix_step=True)
    else:
        session, step = _find_latest_step()
    base = ensure_base()
    restore_archived_session(base, session)
    sdir = base / session
    if step == "0":
        if only is not None:
            raise SystemExit(f"{prog_name()}: --{only} applies only to blocks, not to {session}/0")
        bundle_path = sdir / "0"
        if bundle_path.is_file():
            orig_bundle = _orig_file_backup_path(bundle_path)
            b_suffix = f" (edited) (original: {orig_bundle})" if orig_bundle.is_file() else ""
            sys.stdout.write(f"=== [{session}/0] Bundle: {bundle_path}{b_suffix} ===\n")
            sys.stdout.write(bundle_path.read_text(encoding="utf-8", errors="replace"))
            return 0
        raise SystemExit(f"{prog_name()}: bundle {session}/0 not found ({bundle_path})")
    step_dir = _step_dir(sdir, step)
    script_path = _find_step_script(sdir, step)
    out_path = step_dir / "out"
    err_path = step_dir / "error"
    if not script_path.is_file():
        raise SystemExit(f"{prog_name()}: block {session}/{step} not found ({script_path})")
    if only == "script":
        sys.stdout.write(_read_step_artifact(script_path, f"{session}/{step}", "script"))
        return 0
    if only == "out":
        sys.stdout.write(_read_step_artifact(out_path, f"{session}/{step}", "output"))
        return 0
    orig_path = _orig_backup_path(script_path)
    status_str = _step_status(sdir, step)
    script_edited = f" (edited) (original: {orig_path})" if orig_path.is_file() else ""
    sys.stdout.write(f"=== [{session}/{step}] Script: {script_path} ({status_str}){script_edited} ===\n")
    sys.stdout.write(script_path.read_text(encoding="utf-8", errors="replace"))
    if out_path.is_file():
        out_orig = _orig_file_backup_path(out_path)
        out_edited = f" (edited) (original: {out_orig})" if out_orig.is_file() else ""
        sys.stdout.write(f"\n=== [{session}/{step}] Output: {out_path}{out_edited} ===\n")
        sys.stdout.write(out_path.read_text(encoding="utf-8", errors="replace"))
    if err_path.is_file():
        sys.stdout.write(f"\n=== [{session}/{step}] Error: {err_path} ===\n")
        sys.stdout.write(err_path.read_text(encoding="utf-8", errors="replace"))
    return 0


def _find_latest_session_dir(*, restore_archived: bool = False) -> Path | None:
    base = ensure_base()
    active_dirs = iter_active_session_dirs(base)
    if not restore_archived:
        sdirs = sorted(active_dirs, key=lambda p: (_session_mtime(p), p.name))
        return sdirs[-1] if sdirs else None
    active_names = {d.name for d in active_dirs}
    candidates: list[tuple[float, str, Path | None]] = [
        (_session_mtime(d), d.name, d) for d in active_dirs
    ]
    for name, ap in iter_session_archives(base):
        if name not in active_names:
            candidates.append((_archive_mtime(ap), name, None))
    if not candidates:
        return None
    candidates.sort(key=lambda item: (item[0], item[1]))
    _mt, latest_name, latest_dir = candidates[-1]
    if latest_dir is not None:
        return latest_dir
    return restore_archived_session(base, latest_name)


def cmd_sandbox(argv: list[str]) -> int:
    prog = prog_name()
    usage = f"{prog}: usage: {prog} --sandbox [off|strict|nonet] [session]"
    base = ensure_base()
    mode_arg: str | None = None
    session_arg: str | None = None
    unknown_arg: str | None = None
    for a in argv:
        if mode_arg is None and a.lower() in SANDBOX_MODE_TOKENS:
            mode_arg = normalize_sandbox_mode(a)
        elif session_arg is None and session_exists(base, a):
            session_arg = a
        elif session_arg is None and mode_arg is not None and re.fullmatch(r"s\d+", a):
            session_arg = a
        elif unknown_arg is None and len(argv) == 1:
            unknown_arg = a
        else:
            raise SystemExit(usage)
    if unknown_arg is not None:
        raise SystemExit(
            f"{prog}: unknown sandbox mode or session {unknown_arg!r} "
            f"(usage: {prog} --sandbox [off|strict|nonet] [session])"
        )

    if session_arg:
        sdir: Path | None = base / session_arg
    else:
        parent_ref = parent_run_block_ref()
        if parent_ref is not None and (base / parent_ref[0]).is_dir():
            sdir = base / parent_ref[0]
        else:
            sdir = _find_latest_session_dir()
    backend = detect_sandbox_backend()
    if mode_arg is None:
        cur_mode = get_sandbox_mode(sdir)
        sess_lbl = sdir.name if sdir is not None else "(no active session)"
        sys.stdout.write(
            f"Session: {sess_lbl}\n"
            f"Sandbox: {format_sandbox_header(cur_mode, len(get_session_mounts(sdir)))}\n"
            f"Backend: {backend}\n"
        )
        return 0
    if in_run_block():
        sys.stderr.write(f"{prog}: cannot modify session sandbox settings from inside a running block\n")
        return 2
    if session_arg:
        restore_archived_session(base, session_arg)
    if sdir is None:
        sdir = start_session(session_arg, sandbox_mode=mode_arg)
        sb_header = format_sandbox_header(mode_arg)
    else:
        sdir.mkdir(mode=0o700, parents=True, exist_ok=True)
        sb_header = format_sandbox_header(mode_arg, len(get_session_mounts(sdir)))
        set_session_bundle_header(sdir, "Sandbox", sb_header)
    sys.stdout.write(f"Updated {sdir.name}/0 -> Sandbox: {sb_header} (backend: {backend})\n")
    return 0


def _dir_size_bytes(path: Path) -> int:
    total = 0
    try:
        for p in path.rglob("*"):
            if p.is_file():
                try:
                    total += p.stat().st_size
                except OSError:
                    pass
    except OSError:
        pass
    return total


_STATE_WARNED_DIRS: set[str] = set()


def _warn_if_state_oversized(base: Path) -> None:
    key = str(base)
    if key in _STATE_WARNED_DIRS:
        return
    raw_limit, _ = get_setting("max_state_mb")
    try:
        limit_mb = float(raw_limit)
    except ValueError:
        limit_mb = 100.0
    if limit_mb <= 0:
        return
    total_bytes = _dir_size_bytes(base)
    if total_bytes > limit_mb * 1024 * 1024:
        _STATE_WARNED_DIRS.add(key)
        prog = prog_name()
        sys.stderr.write(
            f"{prog}: warning: state directory {base} uses {_human_size(total_bytes)} "
            f"(exceeds {limit_mb:g} MB limit; run '{prog} --clean' to archive or "
            f"'{prog} --clean --purge' to prune old sessions)\n"
        )
        sys.stderr.flush()


def _parse_nonneg_float(raw: str, flag_name: str) -> float:
    prog = prog_name()
    try:
        val = float(raw)
    except ValueError:
        raise SystemExit(f"{prog}: invalid {flag_name} value: {raw!r}")
    if math.isnan(val) or math.isinf(val) or val < 0:
        raise SystemExit(f"{prog}: {flag_name} must be >= 0")
    return val


def _select_clean_targets(
    ordered_names: list[str],
    mtime_by_name: dict[str, float],
    size_by_name: dict[str, int],
    *,
    older_than_days: float | None,
    keep: int | None,
    max_size_mb: float | None,
) -> list[str]:
    selected: set[str] = set()
    if older_than_days is not None:
        cutoff = time.time() - older_than_days * 86400.0
        for name in ordered_names:
            if mtime_by_name[name] < cutoff:
                selected.add(name)
    if keep is not None:
        remaining = [name for name in ordered_names if name not in selected]
        if keep == 0:
            selected.update(remaining)
        elif len(remaining) > keep:
            selected.update(remaining[: len(remaining) - keep])
    if max_size_mb is not None:
        max_bytes = int(max_size_mb * 1024 * 1024)
        remaining = [name for name in ordered_names if name not in selected]
        rem_total = sum(size_by_name[name] for name in remaining)
        for name in remaining:
            if rem_total <= max_bytes:
                break
            selected.add(name)
            rem_total -= size_by_name[name]
    return [name for name in ordered_names if name in selected]


def cmd_clean(argv: list[str], *, auto_yes: bool = False) -> int:
    prog = prog_name()
    if in_run_block():
        sys.stderr.write(f"{prog}: cannot clean sessions from inside a running block\n")
        return 2
    usage_msg = (
        f"{prog}: usage: {prog} --clean [--keep N | --older-than DAYS | --max-size MB | --all] "
        "[--purge] [--yes] [session...]"
    )
    keep: int | None = None
    older_than_days: float | None = None
    max_size_mb: float | None = None
    clean_all = False
    purge = False
    yes = auto_yes
    target_names: list[str] = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--all":
            clean_all = True
            i += 1
        elif a == "--purge":
            purge = True
            i += 1
        elif a in ("-y", "--yes", "--force", "--headless"):
            yes = True
            i += 1
        elif a == "--keep":
            if i + 1 >= len(argv):
                raise SystemExit(f"{prog}: --keep requires a non-negative integer")
            try:
                keep = int(argv[i + 1])
            except ValueError:
                raise SystemExit(f"{prog}: invalid --keep value: {argv[i + 1]!r}")
            if keep < 0:
                raise SystemExit(f"{prog}: --keep must be >= 0")
            i += 2
        elif a.startswith("--keep="):
            val_s = a.split("=", 1)[1]
            try:
                keep = int(val_s)
            except ValueError:
                raise SystemExit(f"{prog}: invalid --keep value: {val_s!r}")
            if keep < 0:
                raise SystemExit(f"{prog}: --keep must be >= 0")
            i += 1
        elif a == "--older-than":
            if i + 1 >= len(argv):
                raise SystemExit(f"{prog}: --older-than requires a non-negative number of days")
            older_than_days = _parse_nonneg_float(argv[i + 1], "--older-than")
            i += 2
        elif a.startswith("--older-than="):
            older_than_days = _parse_nonneg_float(a.split("=", 1)[1], "--older-than")
            i += 1
        elif a == "--max-size":
            if i + 1 >= len(argv):
                raise SystemExit(f"{prog}: --max-size requires a non-negative size in MB")
            max_size_mb = _parse_nonneg_float(argv[i + 1], "--max-size")
            i += 2
        elif a.startswith("--max-size="):
            max_size_mb = _parse_nonneg_float(a.split("=", 1)[1], "--max-size")
            i += 1
        elif a.startswith("-"):
            raise SystemExit(usage_msg)
        else:
            if not is_valid_session_name(a):
                raise SystemExit(f"{prog}: invalid session name: {a!r}")
            if a not in target_names:
                target_names.append(a)
            i += 1

    has_policy_flag = clean_all or keep is not None or older_than_days is not None or max_size_mb is not None
    if target_names and has_policy_flag:
        raise SystemExit(f"{prog}: cannot combine explicit session names with --keep/--older-than/--max-size/--all")

    base = ensure_base()
    active_by_name = {d.name: d for d in iter_active_session_dirs(base)}
    archive_by_name = dict(iter_session_archives(base))

    if purge:
        all_names = sorted(set(active_by_name) | set(archive_by_name))
        size_by_name: dict[str, int] = {}
        mtime_by_name: dict[str, float] = {}
        for name in all_names:
            act_d = active_by_name.get(name)
            arch_p = archive_by_name.get(name)
            sz = (_dir_size_bytes(act_d) if act_d is not None else 0)
            mt = (_session_mtime(act_d) if act_d is not None else 0.0)
            if arch_p is not None:
                try:
                    st = arch_p.stat()
                    sz += st.st_size
                    mt = max(mt, st.st_mtime)
                except OSError:
                    pass
            size_by_name[name] = sz
            mtime_by_name[name] = mt
        ordered = sorted(all_names, key=lambda n: (mtime_by_name[n], n))
        total_before = sum(size_by_name.values())
        if target_names:
            for name in target_names:
                if name not in size_by_name:
                    raise SystemExit(f"{prog}: session {name!r} not found in {base}")
            chosen = list(target_names)
        elif clean_all:
            chosen = list(ordered)
        else:
            eff_keep = 5 if not has_policy_flag else keep
            chosen = _select_clean_targets(
                ordered, mtime_by_name, size_by_name,
                older_than_days=older_than_days, keep=eff_keep, max_size_mb=max_size_mb,
            )
        if not chosen:
            sys.stdout.write(
                f"Nothing to clean in {base} ({len(ordered)} session(s), {_human_size(total_before)} total).\n"
            )
            return 0
        freed_bytes = sum(size_by_name[n] for n in chosen)
        remaining_bytes = max(0, total_before - freed_bytes)
        details = ", ".join(f"{n} ({_human_size(size_by_name[n])})" for n in chosen)
        if not yes and sys.stdin.isatty() and sys.stdout.isatty() and not no_clipboard():
            ok = prompt_yes_no_box(
                "CLEAN SESSIONS",
                [
                    f"Directory: {base}",
                    f"Total size: {_human_size(total_before)}",
                    f"Purge: {len(chosen)} session(s) ({details})",
                    f"Free: {_human_size(freed_bytes)} ({freed_bytes:,} bytes)",
                ],
                f"Permanently delete {len(chosen)} session(s)?",
                default_yes=False,
                yes_status=f"✓ Purging {len(chosen)} session(s).",
                no_status="✗ Clean canceled.",
            )
            if not ok:
                return 2
        for name in chosen:
            act_d = active_by_name.get(name)
            arch_p = archive_by_name.get(name)
            if act_d is not None:
                shutil.rmtree(act_d, ignore_errors=True)
            if arch_p is not None:
                arch_p.unlink(missing_ok=True)
        adir = archive_dir(base)
        if adir.is_dir():
            with contextlib.suppress(OSError):
                adir.rmdir()
        kept = len(ordered) - len(chosen)
        sys.stdout.write(
            f"Purged {len(chosen)} session(s) ({details}; {_human_size(freed_bytes)} / {freed_bytes:,} bytes freed) "
            f"from {base}; {kept} kept ({_human_size(remaining_bytes)} remaining).\n"
        )
        return 0

    size_by_name = {name: _dir_size_bytes(d) for name, d in active_by_name.items()}
    mtime_by_name = {name: _session_mtime(d) for name, d in active_by_name.items()}
    ordered = sorted(active_by_name, key=lambda n: (mtime_by_name[n], n))
    total_before = sum(size_by_name.values())
    if target_names:
        chosen = []
        for name in target_names:
            if name in active_by_name:
                chosen.append(name)
            elif name not in archive_by_name:
                raise SystemExit(f"{prog}: session {name!r} not found in {base}")
    elif clean_all:
        chosen = list(ordered)
    else:
        eff_keep = 5 if not has_policy_flag else keep
        chosen = _select_clean_targets(
            ordered, mtime_by_name, size_by_name,
            older_than_days=older_than_days, keep=eff_keep, max_size_mb=max_size_mb,
        )

    if not chosen:
        sys.stdout.write(
            f"Nothing to clean in {base} ({len(ordered)} session(s), {_human_size(total_before)} total).\n"
        )
        return 0

    active_bytes = sum(size_by_name[n] for n in chosen)
    remaining_bytes = max(0, total_before - active_bytes)
    details = ", ".join(f"{n} ({_human_size(size_by_name[n])})" for n in chosen)
    adir = archive_dir(base)
    if not yes and sys.stdin.isatty() and sys.stdout.isatty() and not no_clipboard():
        ok = prompt_yes_no_box(
            "CLEAN SESSIONS",
            [
                f"Directory: {base}",
                f"Archive: {adir}",
                f"Total size: {_human_size(total_before)}",
                f"Pack: {len(chosen)} session(s) ({details})",
            ],
            f"Archive {len(chosen)} session(s)?",
            default_yes=False,
            yes_status=f"✓ Archiving {len(chosen)} session(s).",
            no_status="✗ Clean canceled.",
        )
        if not ok:
            return 2

    packed_bytes = 0
    for name in chosen:
        ap = archive_session(active_by_name[name])
        try:
            packed_bytes += ap.stat().st_size
        except OSError:
            pass
    kept = len(ordered) - len(chosen)
    sys.stdout.write(
        f"Archived {len(chosen)} session(s) ({details} -> {_human_size(packed_bytes)} in {adir}) "
        f"from {base}; {kept} kept ({_human_size(remaining_bytes)} remaining).\n"
    )
    return 0
