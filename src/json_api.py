JSON_SCHEMA = 1
JSON_COMMANDS = ("--start", "--list", "-l", "--show", "--done")


class JsonError(Exception):
    """Contract error reported through the --json envelope (exit code 2 by default)."""

    def __init__(self, code: str, message: str, rc: int = 2) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.rc = rc


def _json_error_from_exit(exc: SystemExit) -> JsonError:
    if isinstance(exc.code, int):
        return JsonError("error", f"exited with status {exc.code}")
    msg = str(exc.code or "").strip()
    prefix = f"{prog_name()}: "
    if msg.startswith(prefix):
        msg = msg[len(prefix):]
    low = msg.lower()
    if "not found" in low:
        code = "not_found"
    elif "already exists" in low:
        code = "session_exists"
    elif "usage" in low:
        code = "usage"
    else:
        code = "invalid_request"
    return JsonError(code, msg)


def run_json(build_doc) -> int:
    """Print exactly one envelope document; diagnostics and stray output go to stderr."""
    out = sys.stdout
    err: JsonError | None = None
    doc: dict[str, object] = {}
    try:
        with contextlib.redirect_stdout(sys.stderr):
            doc = build_doc()
    except JsonError as exc:
        err = exc
    except SystemExit as exc:
        err = _json_error_from_exit(exc)
    if err is None:
        payload: dict[str, object] = {"schema": JSON_SCHEMA, "ok": True, **doc}
        rc = 0
    else:
        sys.stderr.write(f"{prog_name()}: {err.message}\n")
        payload = {
            "schema": JSON_SCHEMA,
            "ok": False,
            "error": {"code": err.code, "message": err.message},
        }
        rc = err.rc
    out.write(json.dumps(payload, ensure_ascii=False, default=str) + "\n")
    out.flush()
    return rc


def step_record(stem: str, meta: dict[str, object]) -> dict[str, object]:
    rec: dict[str, object] = {"step": stem, **_step_outcome_from_meta(meta)}
    rec["status"] = _step_status_from_meta(meta)
    return rec


def session_record(base: Path, name: str) -> dict[str, object]:
    """Single record builder over <session>/meta.json and <step>/meta.json (active or archived)."""
    sdir = base / name
    if sdir.is_dir():
        step_dirs = _iter_session_steps(sdir)
        names = [d.name for d in step_dirs]
        metas = {d.name: read_step_meta(d) for d in step_dirs}
        meta = read_session_meta(sdir)
        headers = parse_bundle_header_items(sdir, include_transport=False)
        has_bundle = (sdir / "0").is_file()
        size, mtime, archived = _dir_size_bytes(sdir), _session_mtime(sdir), False
    else:
        arch_path = session_archive_path(base, name)
        if not is_valid_session_name(name) or not arch_path.is_file():
            raise JsonError("not_found", f"session {name!r} not found in {base}")
        info = inspect_archived_session(arch_path, name)
        names = [str(s) for s in info["steps"]]  # type: ignore[union-attr]
        metas = info["step_metas"]  # type: ignore[assignment]
        meta = info["meta"]  # type: ignore[assignment]
        headers = info["headers"]  # type: ignore[assignment]
        has_bundle = bool(info["has_bundle"])
        size, mtime, archived = int(info["size"]), float(info["mtime"]), True  # type: ignore[call-overload]
    completed = bool(meta.get("completed"))
    open_next = not completed and (bool(names) or has_bundle)
    rec: dict[str, object] = {
        "session": name,
        "session_dir": str(sdir),
        "archived": archived,
        "completed": completed,
        "completed_at": meta.get("completed_at"),
        "completed_note": meta.get("completed_note"),
        "completed_report": meta.get("completed_report"),
        "size": size,
        "mtime": mtime,
        "has_bundle": has_bundle,
        "headers": [[k, v] for k, v in headers],
        "steps": [step_record(s, metas.get(s, {})) for s in names],
        "next_step": _next_free_step_from_names(names, min_step=1) if open_next else None,
    }
    if archived:
        rec["archive_path"] = str(session_archive_path(base, name))
    return rec


def list_doc(session: str | None, query: str | None, archive_only: bool) -> dict[str, object]:
    base = ensure_base()
    active = {} if archive_only else {d.name: d for d in iter_active_session_dirs(base)}
    archives = dict(iter_session_archives(base))
    if session is not None:
        if not is_valid_session_name(session) or (session not in active and session not in archives):
            kind = "archived session" if archive_only else "session"
            raise JsonError("not_found", f"{kind} {session!r} not found in {base}")
        names = [session]
    else:
        names = sorted(set(active) | set(archives))
    recs = [session_record(base, n) for n in names]
    if query is not None:
        recs = [r for r in recs if _headers_match_query(str(r["session"]), r["headers"], query)]  # type: ignore[arg-type]
    recs.sort(key=lambda r: (float(r["mtime"]), str(r["session"])))  # type: ignore[arg-type]
    return {"base_dir": str(base), "archive_only": archive_only, "filter": query, "sessions": recs}


def start_doc(
    argv: list[str],
    sandbox_override: str | None,
    prompt: list[str],
    profile: str | None,
) -> dict[str, object]:
    try:
        sdir = start_session_from_input(argv, None, sandbox_override, prompt, profile)
    except StartAbort as exc:
        raise JsonError(exc.code, exc.message) from None
    return {
        "session": sdir.name,
        "session_dir": str(sdir),
        "workdir": str(get_work_dir(sdir)),
        "sandbox": get_sandbox_mode(sdir),
        "next_step": _next_free_step_from_names([], min_step=1),
        "headers": [[k, v] for k, v in parse_bundle_header_items(sdir, include_transport=False)],
        "bundle_plan": load_session_bundle_plan(sdir),
    }


def show_doc(ref: str | None, part: int | None, only: str | None) -> dict[str, object]:
    if part is not None or only in ("system", "user"):
        flag = "--part" if part is not None else f"--{only}"
        session, sdir, bundle_path = _resolve_bundle_show_target(ref, flag)
        if part is not None:
            plan = load_session_bundle_plan(sdir, bundle_path)
            if plan is None:
                raise JsonError("no_bundle", f"no bundle data found for session {session!r}")
            text = bundle_path.read_text(encoding="utf-8", errors="replace")
            try:
                entry, chunk = extract_bundle_part(plan, text, part)
            except ValueError as exc:
                raise JsonError("invalid_part", f"{session}/0: {exc}") from None
            return {
                "session": session, "step": "0", "kind": "part",
                "part": entry, "part_count": int(plan.get("part_count") or 0), "text": chunk,
            }
        try:
            split = split_bundle_by_scope(sdir)
        except (FileNotFoundError, ValueError) as exc:
            raise JsonError("no_bundle", f"{session}/0: {exc}") from None
        return {"session": session, "step": "0", "kind": only, "text": str(split.get(only) or "")}
    if ref and "/" not in ref and only is None:
        return session_record(ensure_base(), ref)
    if ref and "/" not in ref:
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
            raise JsonError("usage", f"--{only} applies only to blocks, not to {session}/0")
        bundle_path = sdir / "0"
        if not bundle_path.is_file():
            raise JsonError("not_found", f"bundle {session}/0 not found ({bundle_path})")
        return {
            "session": session, "step": "0", "kind": "bundle",
            "text": bundle_path.read_text(encoding="utf-8", errors="replace"),
        }
    step_dir = _step_dir(sdir, step)
    script_path = _find_step_script(sdir, step)
    if not script_path.is_file():
        raise JsonError("not_found", f"block {session}/{step} not found ({script_path})")

    def _text(path: Path) -> str | None:
        return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else None

    if only == "script":
        return {"session": session, "step": step, "kind": "script", "text": _text(script_path)}
    if only == "out":
        text = _text(step_dir / "out")
        if text is None:
            raise JsonError("not_found", f"output of {session}/{step} not found ({step_dir / 'out'})")
        return {"session": session, "step": step, "kind": "out", "text": text}
    return {
        "session": session,
        **step_record(step, read_step_meta(step_dir)),
        "kind": "block",
        "script": _text(script_path),
        "out": _text(step_dir / "out"),
        "error": _text(step_dir / "error"),
    }


def done_doc(
    session: str | None, note: str | None, report: str | None, no_archive: bool
) -> dict[str, object]:
    base = ensure_base()
    sdir, name, when = _done_resolve(base, session)
    if when is not None:
        rec = session_record(base, name)
        rec["already_completed"] = True
        return rec
    assert sdir is not None
    set_session_completed(sdir, note=note, report=report)
    rec = session_record(base, name)
    archived = False
    if not no_archive:
        archived = maybe_auto_archive_session(sdir) is not None
    rec["already_completed"] = False
    if archived:
        rec["archived"] = True
        rec["archive_path"] = str(session_archive_path(base, name))
    return rec
