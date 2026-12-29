def format_sandbox_header(mode: str, mount_count: int = 0) -> str:
    norm = normalize_sandbox_mode(mode)
    mounts = f"+{mount_count} mount{'s' if mount_count != 1 else ''}, " if mount_count > 0 else ""
    if norm == "strict":
        return f"strict (rw: Workdir, {mounts}/tmp; secrets: hidden; net: on)"
    if norm == "nonet":
        return f"nonet (rw: Workdir, {mounts}/tmp; secrets: hidden; net: off)"
    if norm == "off":
        return "off"
    return norm


def format_start_bundle(
    session_name: str,
    stdin_body: str = "",
    work_dir: Path | None = None,
    now: datetime | None = None,
    sandbox_mode: str | None = None,
    prompt: str | list[str] | tuple[str, ...] | None = None,
) -> dict[str, object]:
    stdin_headers, raw_body = parse_stdin_preamble(stdin_body)
    boundary = get_bundle_boundary(stdin_headers)
    protocol = get_bundle_protocol(stdin_headers)
    if protocol is not None and protocol not in SUPPORTED_BUNDLE_PROTOCOLS:
        sys.stderr.write(
            f"{prog_name()}: unsupported Bundle-Protocol: {protocol} "
            f"(supported: {', '.join(SUPPORTED_BUNDLE_PROTOCOLS)})\n"
        )
    if work_dir is not None:
        wdir = work_dir.resolve()
    else:
        cwd_setting, _ = get_setting("work_dir")
        hdr_wdir: Path | None = None
        if cwd_setting.lower() == "auto":
            hdr_map = {k.lower(): v for k, v in stdin_headers}
            hdr_wdir = _workdir_from_header_map(hdr_map)
        wdir = (hdr_wdir if hdr_wdir is not None else get_work_dir()).resolve()
    sb_mode = get_sandbox_mode(override=sandbox_mode)
    raw_body = inject_embedded_block_rule(raw_body, boundary=boundary)
    raw_body = inject_embedded_prompt(raw_body, prompt=prompt, boundary=boundary)
    post_run_cmd = get_session_post_run(headers=stdin_headers)
    eff_boundary = boundary
    if post_run_cmd:
        raw_body, post_run_ok = run_bundle_post_run_filter(
            raw_body,
            post_run_cmd,
            label=f"{session_name}/0",
            work_dir=wdir,
            sandbox_mode=sb_mode,
        )
        if not post_run_ok:
            eff_boundary = None
        elif eff_boundary:
            esc_b = re.escape(eff_boundary.strip())
            marker_pat = re.compile(
                rf"^\s*<!--\s*bundle:{esc_b}:(?:part(?:\s+\{{.*\}})?|end)\s*-->\s*$",
                re.MULTILINE,
            )
            if not marker_pat.search(raw_body):
                raw_body = re.sub(
                    rf"<!--\s*bundle:{esc_b}:(?:part(?:\s+\{{.*\}})?|end)\s*-->",
                    "",
                    raw_body,
                )
    exposed_headers = filter_exposed_headers(stdin_headers)
    sb_hdr = format_sandbox_header(sb_mode, len(get_session_mounts(headers=stdin_headers)))
    dt_utc = now.astimezone(timezone.utc) if now is not None else datetime.now(timezone.utc)
    ts = dt_utc.strftime("%Y-%m-%d %H:%M UTC")
    bundle_header_lines = [
        f"Session: {session_name}",
        f"Next-Block: {session_name}/1",
        f"Workdir: {wdir}",
    ]
    if normalize_sandbox_mode(sb_mode) != "off":
        bundle_header_lines.append(f"Sandbox: {sb_hdr}")
    bundle_header_lines.append(f"Date: {ts}")
    for exp_k, exp_v in exposed_headers:
        bundle_header_lines.append(f"{exp_k}: {exp_v}")
    full_text, raw_full_text, bundle_plan = assemble_scoped_bundle(
        raw_body, bundle_header_lines, boundary=eff_boundary
    )
    full_tok = count_tokens(full_text.encode("utf-8"))
    total_lines = int(full_tok["lines"])
    total_chars = int(full_tok["chars"])
    total_tokens = int(full_tok["gpt"])
    console_lines = [
        f"Session: {session_name}",
        f"Next-Block: {session_name}/1",
        f"Date: {ts}",
        f"Workdir: {wdir}",
        f"Sandbox: {sb_hdr}",
        f"Total: {total_lines} line{'s' if total_lines != 1 else ''} · {_human_chars(total_chars)} (~{total_tokens} tokens)",
    ]
    return {
        "console_lines": console_lines,
        "full": full_text,
        "raw_full": raw_full_text,
        "raw_body": raw_body,
        "stdin_headers": stdin_headers,
        "exposed_headers": exposed_headers,
        "bundle_plan": bundle_plan,
        "total_lines": total_lines,
        "total_chars": total_chars,
        "total_tokens": total_tokens,
        "sandbox": sb_mode,
    }


def _update_bundle_text_header(
    text: str,
    key: str,
    value: str,
    *,
    boundary: str | None = None,
    expected_session: str | None = None,
    hint_range: tuple[int, int] | None = None,
) -> str:
    lines = text.splitlines()
    key_lower = re.sub(r"\s+", "-", key.strip().lower())
    remove_line = key_lower == "sandbox" and normalize_sandbox_mode(value.split()[0] if value.strip() else "") == "off"
    span = _find_session_header_span(
        lines, boundary=boundary, expected_session=expected_session, hint_range=hint_range
    )
    kv_start, kv_end = (span[1], span[2]) if span is not None else (0, 0)
    target_idx = -1
    workdir_idx = -1
    for idx in range(kv_start, kv_end):
        m = BUNDLE_HEADER_RE.match(lines[idx].strip())
        if not m:
            break
        k = re.sub(r"\s+", "-", m.group(1).strip().lower())
        if k == key_lower:
            target_idx = idx
        if k == "workdir":
            workdir_idx = idx
    if remove_line:
        if target_idx >= 0:
            lines.pop(target_idx)
    else:
        new_line = f"{key}: {value}"
        if target_idx >= 0:
            lines[target_idx] = new_line
        elif key_lower == "sandbox" and workdir_idx >= 0:
            lines.insert(workdir_idx + 1, new_line)
        else:
            insert_at = max(kv_start, kv_end - 1) if kv_end > kv_start else kv_start
            lines.insert(insert_at, new_line)
    return "\n".join(lines) + "\n"


def set_session_bundle_header(sdir: Path, key: str, value: str) -> None:
    bundle_path = ensure_session_bundle(sdir)
    meta = read_session_meta(sdir)
    boundary = get_bundle_boundary(_meta_header_items_from_dict(meta))
    hint_range = _header_part_line_range(meta)
    text = bundle_path.read_text(encoding="utf-8", errors="replace")
    write_private(
        bundle_path,
        _update_bundle_text_header(
            text, key, value, expected_session=sdir.name, hint_range=hint_range
        ),
        overwrite=True,
    )
    raw_path = sdir / "0.raw"
    if raw_path.is_file():
        raw_text = raw_path.read_text(encoding="utf-8", errors="replace")
        write_private(
            raw_path,
            _update_bundle_text_header(
                raw_text, key, value, boundary=boundary, expected_session=sdir.name
            ),
            overwrite=True,
        )
    if "bundle_plan" in meta:
        refresh_bundle_plan_meta(sdir, bundle_path)


class StartAbort(Exception):
    """Session start refused before anything was written."""

    def __init__(self, code: str, message: str, rc: int) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.rc = rc


class StartCancelled(Exception):
    """Session start cancelled at the START SESSION card; the session directory is kept."""

    def __init__(self, sdir: Path) -> None:
        super().__init__(f"session {sdir.name} start cancelled")
        self.sdir = sdir
        self.message = f"session {sdir.name} start cancelled"
        self.rc = 130


def start_session_from_input(
    argv: list[str],
    stdin_text: str | None = None,
    sandbox_override: str | None = None,
    prompt: str | list[str] | tuple[str, ...] | None = None,
) -> Path:
    prog = prog_name()
    start_usage = (
        f"{prog}: usage: <command> | {prog} [--start] [-p TEXT] [--session NAME] [--sandbox [MODE]] [--force] [--confirm]"
    )
    force = False
    session_arg: str | None = None
    sb_arg: str | None = sandbox_override
    prompts: list[str] = []
    if prompt is not None:
        if isinstance(prompt, str):
            prompts.append(prompt)
        else:
            prompts.extend(str(p) for p in prompt)
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--force":
            force = True
            i += 1
        elif a == "--confirm":
            i += 1
        elif a == "--sandbox":
            if i + 1 < len(argv) and not argv[i + 1].startswith("-"):
                sb_arg = argv[i + 1]
                i += 2
            else:
                sb_arg = "strict"
                i += 1
        elif a.startswith("--sandbox="):
            sb_arg = a.split("=", 1)[1] or "strict"
            i += 1
        elif a == "--session":
            if i + 1 >= len(argv):
                raise SystemExit(f"{prog}: --session requires an argument")
            session_arg = argv[i + 1]
            i += 2
        elif a.startswith("--session="):
            val = a.split("=", 1)[1]
            if not val:
                raise SystemExit(f"{prog}: --session requires an argument")
            session_arg = val
            i += 1
        elif a in ("-p", "--prompt"):
            if i + 1 >= len(argv):
                raise SystemExit(f"{prog}: {a} requires an argument")
            prompts.append(argv[i + 1])
            i += 2
        elif a.startswith("--prompt="):
            prompts.append(a.split("=", 1)[1])
            i += 1
        elif a.startswith("-"):
            raise SystemExit(start_usage)
        else:
            if session_arg is None and re.fullmatch(r"s\d+", a):
                session_arg = a
                i += 1
            else:
                raise SystemExit(start_usage)

    if in_run_block():
        raise StartAbort("in_run_block", "cannot start a new session from inside a running block", 2)

    if stdin_text is None:
        if sys.stdin.isatty():
            stdin_text = ""
        else:
            stdin_text = sys.stdin.read()
            if not stdin_text.strip():
                raise StartAbort("empty_input", "empty input on piped stdin", 1)

    sdir = start_session(session_arg, force=force, sandbox_mode=sb_arg)
    session_name = sdir.name
    bundle_path = sdir / "0"
    res = format_start_bundle(
        session_name=session_name,
        stdin_body=stdin_text,
        sandbox_mode=sb_arg,
        prompt=prompts,
    )
    write_private(bundle_path, str(res["full"]), overwrite=True)
    raw_path = sdir / "0.raw"
    if isinstance(res.get("bundle_plan"), dict) and res["bundle_plan"].get("protocol") == "boundary":
        write_private(raw_path, str(res.get("raw_full") or res["full"]), overwrite=True)
    else:
        raw_path.unlink(missing_ok=True)
    stdin_headers = list(res.get("stdin_headers") or [])
    bundle_plan = res.get("bundle_plan")
    write_session_meta(
        sdir,
        stdin_headers,
        bundle_plan=bundle_plan if isinstance(bundle_plan, dict) else None,
    )
    return sdir


def cmd_start(
    argv: list[str],
    stdin_text: str | None = None,
    sandbox_override: str | None = None,
    prompt: str | list[str] | tuple[str, ...] | None = None,
) -> int:
    try:
        sdir = start_session_from_input(argv, stdin_text, sandbox_override, prompt)
    except StartAbort as exc:
        sys.stderr.write(f"{prog_name()}: {exc.message}\n")
        return exc.rc
    try:
        render_start_session_card(sdir, confirm="--confirm" in argv)
    except StartCancelled as exc:
        sys.stderr.write(f"{prog_name()}: {exc.message}\n")
        return exc.rc
    return 0


def render_start_session_card(sdir: Path, *, offer_copy: bool = True, confirm: bool = False) -> None:
    """Render the START SESSION card; with `confirm` on a terminal, n/q/Ctrl+C/EOF raise StartCancelled."""
    confirm = confirm and offer_copy and not in_run_block() and sys.stdout.isatty()
    if confirm:
        phase_bind(sdir.name)
    try:
        proceed = _render_start_card(sdir, offer_copy=offer_copy, confirm=confirm)
    except KeyboardInterrupt:
        if not confirm:
            raise
        proceed = False
    if not proceed:
        mark_session_cancelled(sdir)
        raise StartCancelled(sdir)


def _render_start_card(sdir: Path, *, offer_copy: bool, confirm: bool) -> bool:
    session_name = sdir.name
    bundle_path = sdir / "0"
    body_lines = [f"Bundle: {bundle_path}"]
    label0 = f"{session_name}/0"
    if (
        offer_copy
        and not in_run_block()
        and sys.stdout.isatty()
        and clipboard_mode() == "prompt"
        and clipboard_command(bundle_path) is not None
    ):
        action = offer_clipboard_copy(
            label0, bundle_path, rc=0, title_kind="START SESSION", extra_lines=body_lines, sdir=sdir,
            confirm=confirm,
        )
        return action != "cancel"
    else:
        full_body = build_box_body_lines(
            bundle_path,
            rc=0,
            stats=stats_line(bundle_path),
            extra_lines=body_lines,
            label=label0,
            sdir=sdir,
            title_kind="START SESSION",
            max_width=max(24, card_content_cols()),
        )
        sys.stdout.write(format_info_box("START SESSION", full_body) + "\n")
        sys.stdout.flush()
        action = None
        if offer_copy and not in_run_block():
            action = offer_clipboard_copy(
                label0, bundle_path, rc=0, title_kind="START SESSION", extra_lines=body_lines, sdir=sdir
            )
        if confirm and action != "cancel":
            return confirm_start_continue()
        return action != "cancel"


def refresh_bundle_meta(bundle_path: Path) -> None:
    if not bundle_path.is_file():
        return
    sdir = _resolve_session_dir(path_hint=bundle_path)
    if sdir is None:
        return
    refresh_bundle_plan_meta(sdir, bundle_path)


def ensure_session_bundle(
    sdir: Path, work_dir: Path | None = None, sandbox_mode: str | None = None
) -> Path:
    bundle_path = sdir / "0"
    if not bundle_path.is_file():
        res = format_start_bundle(
            session_name=sdir.name, stdin_body="", work_dir=work_dir, sandbox_mode=sandbox_mode
        )
        write_private(bundle_path, str(res["full"]), overwrite=True)
    return bundle_path
