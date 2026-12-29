JSON_SCHEMA = 1
JSON_COMMANDS = ("--start", "--list", "-l", "--show", "--done", "--propose", "--reject", "--reopen")


class JsonError(Exception):
    """Contract error reported through the --json envelope (exit code 2 by default)."""

    def __init__(self, code: str, message: str, rc: int = 2, extra: dict[str, object] | None = None) -> None:
        super().__init__(message)
        self.extra = dict(extra or {})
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


def json_envelope(doc: dict[str, object], err: JsonError | None) -> tuple[dict[str, object], int]:
    """Build the envelope and exit code; a doc carrying `_error` is a failed step (exit 1)."""
    if err is not None:
        return {
            "schema": JSON_SCHEMA,
            "ok": False,
            "error": {"code": err.code, "message": err.message, **err.extra},
        }, err.rc
    body = dict(doc)
    step_error = body.pop("_error", None)
    payload: dict[str, object] = {"schema": JSON_SCHEMA, "ok": step_error is None, **body}
    if step_error is not None:
        payload["error"] = step_error
    return payload, (0 if step_error is None else 1)


def run_json(build_doc, start_event: dict[str, object] | None = None) -> int:
    """Print exactly one envelope document; diagnostics and stray output go to stderr.

    With `start_event` (--json=stream) a `step_start` line precedes the final `step_end` document.
    """
    out = sys.stdout
    err: JsonError | None = None
    doc: dict[str, object] = {}
    if start_event is not None:
        line = {"schema": JSON_SCHEMA, "event": "step_start", **start_event}
        out.write(json.dumps(line, ensure_ascii=False, default=str) + "\n")
        out.flush()
    try:
        with contextlib.redirect_stdout(sys.stderr):
            doc = build_doc()
    except JsonError as exc:
        err = exc
    except SystemExit as exc:
        err = _json_error_from_exit(exc)
    if err is not None:
        sys.stderr.write(f"{prog_name()}: {err.message}\n")
    payload, rc = json_envelope(doc, err)
    if start_event is not None:
        payload = {"schema": JSON_SCHEMA, "event": "step_end", **{k: v for k, v in payload.items() if k != "schema"}}
    out.write(json.dumps(payload, ensure_ascii=False, default=str) + "\n")
    out.flush()
    return rc


def step_record(stem: str, meta: dict[str, object]) -> dict[str, object]:
    rec: dict[str, object] = {"step": stem, **_step_outcome_from_meta(meta)}
    rec["status"] = _step_status_from_meta(meta)
    for key in ("fix_target", "proposed_sha256", "script_sha256", "edited"):
        if key in meta:
            rec[key] = meta[key]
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
        cancelled = is_session_cancelled(sdir)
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
        cancelled = bool(info["cancelled"])
        size, mtime, archived = int(info["size"]), float(info["mtime"]), True  # type: ignore[call-overload]
    completed = bool(meta.get("completed"))
    open_next = not completed and not cancelled and (bool(names) or has_bundle)
    rec: dict[str, object] = {
        "session": name,
        "session_dir": str(sdir),
        "archived": archived,
        "completed": completed,
        "cancelled": cancelled,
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
) -> dict[str, object]:
    try:
        sdir = start_session_from_input(argv, None, sandbox_override, prompt)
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


def show_doc(
    ref: str | None, part: int | None, only: str | None, transport: str | None = None,
) -> dict[str, object]:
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
            split = split_bundle_scope_for_transport(sdir, transport)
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


def _propose_session(session: str | None) -> tuple[Path, str, bool]:
    """Resolve the target session; the flag tells that it was just unpacked from the archive."""
    base = ensure_base()
    if session is None:
        active = [d for d in iter_active_session_dirs(base) if (d / "0").is_file()]
        if not active:
            raise JsonError("not_found", f"no session found in {base}")
        sdir = max(active, key=lambda d: (_session_mtime(d), d.name))
        return sdir, sdir.name, False
    if not is_valid_session_name(session):
        raise JsonError("usage", f"invalid session name {session!r}")
    sdir = base / session
    restored = not sdir.is_dir() and restore_archived_session(base, session) is not None
    if not sdir.is_dir():
        raise JsonError("not_found", f"session {session!r} not found in {base}")
    return sdir, session, restored


def reopen_session_doc(session: str, auto_yes: bool, headless: bool) -> dict[str, object]:
    """Restore an archived session and clear its completed mark (asking unless auto-confirmed)."""
    if in_run_block():
        raise JsonError("nested", "--reopen cannot run from inside a running block")
    sdir, session, restored = _propose_session(session)
    if is_session_cancelled(sdir):
        raise JsonError("session_cancelled", f"session {session} is cancelled")
    if not is_session_completed(sdir):
        return {"session": session, "reopened": False}
    phase_bind(session)
    label = f"{session}/{next_free_step(sdir)}"
    if decide_session_reopen(label, sdir, auto_yes, headless):
        return {"session": session, "reopened": True}
    if restored:
        archive_session(sdir)
    raise JsonError(
        "declined", f"session {session} stays completed (not reopened; pass -y/--yes to reopen)",
        rc=1, extra={"session": session},
    )


def propose_doc(
    script: str,
    session: str | None,
    fix_target: str | None,
    reasoning: str | None,
    transport: str | None,
) -> dict[str, object]:
    """Materialize the next step as outcome 'proposed' (stateful counterpart of the stateless --plan)."""
    if in_run_block():
        raise JsonError("nested", "--propose cannot run from inside a running block")
    if transport is not None and transport != "api_tool":
        raise JsonError("usage", f"unsupported --transport {transport!r} (expected api_tool)")
    if not script.strip():
        raise JsonError("empty_script", "empty script on stdin")
    if fix_target is not None:
        ref_session, target = parse_ref(fix_target, allow_fix_step=True)
        if session is not None and session != ref_session:
            raise JsonError("usage", f"--session {session!r} conflicts with --fix-target {fix_target!r}")
        session = ref_session
    sdir, session, restored = _propose_session(session)
    if fix_target is not None and not _find_fix_chain_scripts(sdir, target.split("_", 1)[0]):
        raise JsonError("not_found", f"target script {session}/{target} does not exist")
    if is_session_cancelled(sdir):
        raise JsonError("session_cancelled", f"session {session} is cancelled")
    if is_session_completed(sdir):
        if restored:
            archive_session(sdir)
        raise JsonError("session_completed", f"session {session} is marked as completed")
    step = next_fix_step(target, sdir=sdir) if fix_target is not None else str(next_free_step(sdir))
    label = f"{session}/{step}"
    if fix_target is not None:
        ok, err = validate_fix_ast(script)
        if not ok:
            raise JsonError("invalid_fix", str(err), rc=1)
        plan: dict[str, object] = {"label": label, "kind": "fix", "syntax_ok": True, "findings": []}
        script_name = "fix.py"
    else:
        plan = analyze_script(
            script, work_dir=get_work_dir(sdir), label=label, mounts=get_session_mounts(sdir)
        )
        if not plan.get("syntax_ok"):
            raise JsonError("syntax_error", str(plan.get("syntax_error") or "syntax check failed"), rc=1)
        script_name = "block.sh"
    step_dir = _step_dir(sdir, step)
    if step_dir.exists():
        raise JsonError("step_exists", f"step {label} already exists")
    step_dir.mkdir(mode=0o700, parents=True)
    write_private(step_dir / script_name, script)
    digest = hashlib.sha256(script.encode("utf-8")).hexdigest()
    clean = _persist_step_reasoning(step_dir, reasoning)
    write_step_meta(
        step_dir,
        duration_ms=0,
        exit_code=0,
        outcome="proposed",
        fix_target=f"{session}/{target}" if fix_target is not None else None,
        reasoning=clean,
        reply_transport=transport,
        proposed_sha256=digest,
    )
    return {
        "session": session,
        "step": label,
        "outcome": "proposed",
        "fix_target": f"{session}/{target}" if fix_target is not None else None,
        "reasoning": clean,
        "proposed_sha256": digest,
        "plan": plan,
        "findings": plan.get("findings") or [],
    }


def reject_doc(ref: str, reason: str | None) -> dict[str, object]:
    """Move only a 'proposed' step to 'not-run'; any other state mutates nothing."""
    if in_run_block():
        raise JsonError("nested", "--reject cannot run from inside a running block")
    session, step = parse_ref(ref, allow_fix_step=True)
    base = ensure_base()
    restore_archived_session(base, session)
    sdir = base / session
    step_dir = _step_dir(sdir, step)
    label = f"{session}/{step}"
    meta = read_step_meta(step_dir)
    if not step_dir.is_dir():
        current: object = None
    else:
        current = meta.get("outcome") if meta.get("outcome") in STEP_OUTCOMES else "saved"
    if current != "proposed":
        shown = current if current is not None else "missing"
        raise JsonError(
            "step_not_proposed",
            f"step {label} is not proposed (current outcome: {shown})",
            extra={"outcome": current},
        )
    note = (reason or "").strip() or "rejected"
    tool_result = f"[{label}] NOT RUN: {note}"
    write_private(step_dir / "out", tool_result + "\n", overwrite=True)
    write_step_meta(
        step_dir,
        duration_ms=0,
        exit_code=2,
        outcome="not-run",
        reason=note,
        fix_target=str(meta["fix_target"]) if meta.get("fix_target") else None,
        reply_transport=str(meta["reply_transport"]) if meta.get("reply_transport") else None,
    )
    return {
        "session": session,
        **step_record(step, read_step_meta(step_dir)),
        "step": label,
        "tool_result": tool_result,
    }


def step_result_doc(label: str) -> dict[str, object]:
    """Result document of an executed (or interrupted / not-run / aborted) step, from <step>/meta.json and out."""
    session, step = parse_ref(label, allow_fix_step=True)
    sdir = ensure_base() / session
    step_dir = _step_dir(sdir, step)
    meta = read_step_meta(step_dir)
    rec = {"session": session, **step_record(step, meta), "step": label}
    if meta.get("outcome") in (None, "proposed"):
        rec.update(outcome="aborted", reason="aborted by user")
        exit_code, duration_ms, reason = 130, 0, "aborted by user"
    else:
        exit_code, duration_ms, reason = meta.get("exit_code"), meta.get("duration_ms"), meta.get("reason")
    outcome = str(rec["outcome"])
    out_path = step_dir / "out"
    tool_result = step_payload(out_path).decode("utf-8", errors="replace")
    output = step_output_payload(out_path).decode("utf-8", errors="replace")
    truncation = step_truncation_info(out_path)
    if truncation is not None:
        rec.update(truncated=True, truncation=truncation)
    else:
        rec["truncated"] = False
    if outcome in ("not-run", "aborted"):
        not_run = f"[{label}] NOT RUN: {reason or 'aborted by user'}"
        tool_result = tool_result or not_run
        output = output or not_run
    findings: list[object] = []
    syntax_ok: object = None
    script_path = _find_step_script(sdir, step)
    if script_path.is_file():
        plan = analyze_script(
            script_path.read_text(encoding="utf-8"),
            work_dir=get_work_dir(sdir), label=label, mounts=get_session_mounts(sdir),
        )
        findings, syntax_ok = list(plan.get("findings") or []), plan.get("syntax_ok")
    rec.update(
        exit_code=exit_code, duration_ms=duration_ms, reason=reason,
        findings=findings, syntax_ok=syntax_ok, tool_result=tool_result,
        output=output, prompt=step_prompt_text(out_path),
    )
    if outcome != "ok":
        first = (str(reason or tool_result).strip().splitlines() or [outcome])[0]
        rec["_error"] = {"code": outcome.replace("-", "_"), "message": first}
    return rec


def _source_error(exc: StepSourceError) -> JsonError:
    return JsonError(exc.code, exc.message, extra=exc.extra)


def step_run_doc(
    ref: str, auto_yes: bool, sandbox_override: str | None, reasoning: str | None, expect: str | None
) -> dict[str, object]:
    """Headless --json execution of <session>/<step> (proposed block.sh or the script on stdin)."""
    if in_run_block():
        raise JsonError("nested", f"step {ref} cannot run from inside a running block")
    session, step = parse_ref(ref, allow_fix_step=False)
    try:
        cmd_normal(
            ref, read_step_stdin(ref, strict=True), auto_yes=True, sandbox_override=sandbox_override,
            reasoning=reasoning, cli_source=True, strict=True, expect_sha256=expect,
        )
    except StepSourceError as exc:
        raise _source_error(exc) from None
    return step_result_doc(f"{session}/{step}")


def fix_run_doc(
    ref: str, auto_yes: bool, sandbox_override: str | None, reasoning: str | None, expect: str | None
) -> dict[str, object]:
    """Headless --json execution of a proposed fix step (`--fix <session>/<fix_step>`)."""
    if in_run_block():
        raise JsonError("nested", f"fix step {ref} cannot run from inside a running block")
    session, step = parse_ref(ref, allow_fix_step=True)
    try:
        cmd_fix(
            ref, read_step_stdin(ref, strict=True), auto_yes=True, sandbox_override=sandbox_override,
            reasoning=reasoning, cli_source=True, strict=True, expect_sha256=expect,
        )
    except StepSourceError as exc:
        raise _source_error(exc) from None
    return step_result_doc(f"{session}/{step}")


def write_json_out(path: Path, payload: dict[str, object]) -> None:
    """Atomically write the result document (sibling temporary file, then rename)."""
    path = Path(path)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent or Path(".")))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps(payload, ensure_ascii=False, default=str) + "\n")
        os.replace(tmp_name, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp_name)
        raise


def run_step_json_out(ref: str, json_out: str | None, run_fn) -> int:
    """Run an interactive step; on exit write its result document to `json_out` (reject, abort, Ctrl+C too)."""
    session, step = parse_ref(ref, allow_fix_step=True)
    label = f"{session}/{step}"
    err: JsonError | None = None
    pending: BaseException | None = None
    rc = 2
    try:
        rc = run_fn()
    except StepSourceError as exc:
        err = _source_error(exc)
        sys.stderr.write(f"{prog_name()}: {err.message}\n")
        rc = err.rc
    except (KeyboardInterrupt, SystemExit) as exc:
        pending = exc
    if json_out:
        doc = {} if err is not None else step_result_doc(label)
        payload, _ = json_envelope(doc, err)
        write_json_out(Path(json_out), payload)
    if pending is not None:
        raise pending
    return rc


def run_start_json_out(
    argv: list[str], sandbox_override: str | None, prompt: list[str], json_out: str, render_card,
) -> int:
    """Start a session, render the START SESSION card, then write the start document to `json_out`."""
    err: JsonError | None = None
    doc: dict[str, object] = {}
    pending: BaseException | None = None
    rc = 0
    confirm = "--confirm" in argv
    try:
        doc = start_doc(argv, sandbox_override, prompt)
    except (JsonError, SystemExit) as exc:
        err = exc if isinstance(exc, JsonError) else _json_error_from_exit(exc)
        rc = err.rc
        sys.stderr.write(f"{prog_name()}: {err.message}\n")
    if err is None:
        try:
            render_card(Path(str(doc["session_dir"])), confirm=confirm)
        except StartCancelled as exc:
            err = JsonError("cancelled", exc.message, exc.rc, {"session": exc.sdir.name})
            rc = err.rc
            sys.stderr.write(f"{prog_name()}: {err.message}\n")
        except (KeyboardInterrupt, SystemExit) as exc:
            pending = exc
    payload, _ = json_envelope(doc, err)
    write_json_out(Path(json_out), payload)
    if pending is not None:
        raise pending
    return rc


def run_reopen_json_out(session: str, json_out: str, auto_yes: bool, headless: bool) -> int:
    """Reopen on the inherited TTY, then write the result document to `json_out`."""
    err: JsonError | None = None
    doc: dict[str, object] = {}
    pending: BaseException | None = None
    rc = 0
    try:
        doc = reopen_session_doc(session, auto_yes, headless)
    except JsonError as exc:
        err = exc
    except SystemExit as exc:
        err = _json_error_from_exit(exc)
    except KeyboardInterrupt as exc:
        err = JsonError("declined", f"session {session} stays completed (interrupted)", rc=130, extra={"session": session})
        pending = exc
    if err is not None:
        rc = err.rc
        sys.stderr.write(f"{prog_name()}: {err.message}\n")
    payload, _ = json_envelope(doc, err)
    write_json_out(Path(json_out), payload)
    if pending is not None:
        raise pending
    return rc
