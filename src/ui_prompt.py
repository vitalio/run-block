def open_tty():
    return (
        open("/dev/tty", "w", encoding="utf-8", errors="replace"),
        open("/dev/tty", "r", encoding="utf-8", errors="replace"),
    )


def flush_tty_input(tty_r) -> None:
    if HAS_PTY and termios is not None:
        try:
            termios.tcflush(tty_r.fileno(), termios.TCIFLUSH)
        except Exception:
            pass


def _drain_fd_nonblock(fd: int) -> None:
    while True:
        try:
            chunk = os.read(fd, 256)
            if not chunk:
                break
        except OSError:
            break


def _drain_and_debounce_sigwinch(
    win_fd: int,
    debounce_s: float = 0.025,
    max_wait_s: float = 0.10,
) -> None:
    _drain_fd_nonblock(win_fd)
    start = time.monotonic()
    deadline = start + debounce_s
    max_deadline = start + max_wait_s
    while True:
        rem = deadline - time.monotonic()
        if rem <= 0:
            break
        try:
            rlist, _, _ = select.select([win_fd], [], [], rem)
        except (InterruptedError, OSError):
            continue
        if not rlist:
            break
        _drain_fd_nonblock(win_fd)
        now = time.monotonic()
        if now >= max_deadline:
            break
        deadline = min(max_deadline, now + debounce_s)


class _SigwinchWatcher:
    """Monitors POSIX SIGWINCH via a self-pipe and restores the prior handler on exit."""

    def __init__(self) -> None:
        self._r_fd = -1
        self._w_fd = -1
        self._prev_handler = None
        self._installed = False

    def __enter__(self) -> int | None:
        if not hasattr(signal, "SIGWINCH") or not hasattr(os, "pipe"):
            return None
        try:
            r_fd, w_fd = os.pipe()
            os.set_blocking(r_fd, False)
            os.set_blocking(w_fd, False)
            self._r_fd = r_fd
            self._w_fd = w_fd
            prev = signal.getsignal(signal.SIGWINCH)

            def _on_sigwinch(signum, frame) -> None:
                try:
                    os.write(w_fd, b"1")
                except OSError:
                    pass
                if callable(prev):
                    try:
                        prev(signum, frame)
                    except Exception:
                        pass

            self._prev_handler = signal.signal(signal.SIGWINCH, _on_sigwinch)
            self._installed = True
            return self._r_fd
        except (ValueError, OSError, AttributeError):
            self._cleanup()
            return None

    def _cleanup(self) -> None:
        if self._installed:
            try:
                signal.signal(signal.SIGWINCH, self._prev_handler)
            except (ValueError, OSError, AttributeError):
                pass
            self._installed = False
        for fd_to_close in (self._r_fd, self._w_fd):
            if fd_to_close >= 0:
                try:
                    os.close(fd_to_close)
                except OSError:
                    pass
        self._r_fd = -1
        self._w_fd = -1

    def __exit__(self, _exc_type, _exc, _tb) -> None:
        self._cleanup()


def read_clipboard_key(
    tty_r, *, flush: bool = True, allow_repair: bool = False, allow_edit: bool = False,
    confirm: bool = False,
) -> str:
    """Wait for a single key: returns 'copy', 'skip', 'prompt', 'repair', 'edit', 'info', or a history key.

    With `confirm`, q, Esc, Ctrl+C, Ctrl+D and EOF return 'cancel' instead of 'skip'.
    """
    quit_action = "cancel" if confirm else "skip"
    if flush:
        flush_tty_input(tty_r)

    def _parse_line_ans(ans: str) -> str:
        if confirm and ans in ("q", "quit", "esc", "\x1b"):
            return "cancel"
        if allow_repair and ans in ("r", "repair"):
            return "repair"
        if ans in ("i", "info", "inspect", "d", "details"):
            return "info"
        if ans in ("p", "prompt"):
            return "prompt"
        if allow_edit and ans in ("e", "edit"):
            return "edit"
        if ans in HISTORY_KEYS:
            return HISTORY_KEYS[ans]
        return "skip" if ans in ("n", "no", "q", "quit", "esc", "\x1b") else "copy"

    def _read_line_ans() -> str:
        raw = tty_r.readline()
        if confirm and raw == "":
            return "cancel"
        return _parse_line_ans(raw.strip().lower())

    if not HAS_PTY or termios is None or tty is None:
        return _read_line_ans()
    try:
        fd = tty_r.fileno()
        old_attrs = termios.tcgetattr(fd)
    except Exception:
        return _read_line_ans()
    try:
        tty.setraw(fd, termios.TCSANOW)
        while True:
            ch = os.read(fd, 1)
            if not ch:
                return quit_action
            if allow_repair and ch in (b"r", b"R"):
                return "repair"
            if ch in (b"i", b"I", b"d", b"D"):
                return "info"
            if ch in (b"p", b"P"):
                return "prompt"
            if allow_edit and ch in (b"e", b"E"):
                return "edit"
            if ch.decode("latin1").lower() in HISTORY_KEYS:
                return HISTORY_KEYS[ch.decode("latin1").lower()]
            if ch in (b"\r", b"\n", b"y", b"Y"):
                return "copy"
            if ch in (b"q", b"Q", b"\x03", b"\x04"):
                return quit_action
            if ch in (b"n", b"N"):
                return "skip"
            if ch == b"\x1b":
                # Distinguish standalone Esc from multi-byte escape sequences (like arrow keys)
                rlist, _, _ = select.select([fd], [], [], 0.05)
                if rlist:
                    os.read(fd, 32)
                    continue
                return quit_action
    finally:
        try:
            termios.tcsetattr(fd, termios.TCSADRAIN, old_attrs)
        except Exception:
            pass


def _fit_prompt_content_lines(lines: list[str], max_width: int) -> list[str]:
    aligned = _align_kv_lines(lines)
    if max_width <= 0:
        return aligned
    fitted: list[str] = []
    for line in aligned:
        if display_width(line) <= max_width:
            fitted.append(line)
            continue
        m_kv = _KV_LINE_RE.match(line)
        if m_kv and m_kv.group(1) == "Title:":
            key_lbl = m_kv.group(1)
            val_txt = m_kv.group(2).lstrip()
            gap = len(line) - len(key_lbl) - len(val_txt)
            prefix = key_lbl + (" " * max(1, gap))
            avail = max(8, max_width - len(prefix))
            fitted.append(prefix + _truncate_display_width(val_txt, avail))
        else:
            fitted.append(line)
    return fitted


def _build_prompt_yes_no_suffix(default_yes: bool, has_info: bool = False) -> str:
    parts = ["Y", "n"] if default_yes else ["y", "N"]
    if has_info:
        parts.append("i(nfo)")
    return f"[{'/'.join(parts)}]:"


def _format_closing_status(
    status_line: str,
    bottom: str,
    *,
    border_color: str | None = None,
    term_cols: int | None = None,
) -> str:
    if term_cols is None:
        try:
            cols = _term_size()[0]
        except StopIteration:
            cols = 80
    else:
        cols = term_cols
    max_content_w = max(1, card_cols(cols) - 2)
    raw_lines = status_line.splitlines() or [status_line]
    rows: list[str] = []
    for raw_line in raw_lines:
        for wline in _wrap_box_line(raw_line, max_content_w):
            rows.append(f"\r\033[K{_prefix_block_line(wline, border_color=border_color)}\n")
    rows.append(f"\r\033[K{bottom}\n")
    return "".join(rows)


def prompt_yes_no_box(
    title: str,
    content_lines: list[str],
    question: str,
    default_yes: bool = False,
    yes_status: str = "✓ Confirmed by user.",
    no_status: str = "✗ Canceled by user.",
    tty_streams: tuple[object, object] | None = None,
    script_path: Path | None = None,
    out_path: Path | None = None,
    content_builder=None,
    label: str | None = None,
    sdir: Path | None = None,
    sandbox_mode: str | None = None,
    enable_info: bool | None = None,
) -> bool:
    has_script = script_path is not None and script_path.is_file()
    has_output = out_path is not None and out_path.is_file()
    has_info = (title.strip() != "CLEAN SESSIONS") if enable_info is None else bool(enable_info)
    prompt_line = f"-> {question} {_build_prompt_yes_no_suffix(default_yes, has_info=has_info)}"
    extra_keys = {"i": "info", "info": "info", "d": "info", "details": "info"} if has_info else {}

    def _lines() -> list[str]:
        return content_builder() if callable(content_builder) else content_lines

    def _render(cols: int, rows: int) -> tuple[str, int, int]:
        return format_prompt_box(
            title,
            _fit_prompt_content_lines(_lines(), max(24, card_cols(cols) - 2)),
            prompt_line,
            term_cols=cols,
            term_rows=rows,
        )

    prev_cols, prev_rows = _term_size()
    box, rule_width, cursor_offset = _render(prev_cols, prev_rows)
    _, border_col = _block_colors(title)
    bottom = _format_bottom_rule(rule_width, border_color=border_col)
    try:
        if tty_streams is not None:
            tty_w, tty_r = tty_streams
            close_after = False
        else:
            tty_w, tty_r = open_tty()
            close_after = True
        try:
            alt_screen_release(tty_w)
            tty_w.write(f"{box}\r\033[1A\033[{cursor_offset}C")
            tty_w.flush()
            result = False
            first_read = True
            while True:
                action = read_confirm_key(
                    tty_r,
                    default_yes=default_yes,
                    default_no=not default_yes,
                    extra_keys=extra_keys,
                    flush=first_read,
                )
                first_read = False
                if action == "info":
                    info_state = _show_info_fullscreen(
                        title_kind=title.strip(),
                        label=label or title.strip(),
                        sdir=sdir,
                        out_path=out_path if has_output else None,
                        script_path=script_path if has_script else None,
                        edit_target=out_path if has_output else (script_path if has_script else None),
                        sandbox_mode=sandbox_mode,
                        extra_lines=_lines(),
                        tty_r=tty_r,
                        tty_w=tty_w,
                        allow_copy=False,
                    )
                    if info_state.get("edited"):
                        new_cols, new_rows = _term_size()
                        up_rows = _box_rows_above_prompt(box, new_cols)
                        box, rule_width, cursor_offset = _render(new_cols, new_rows)
                        bottom = _format_bottom_rule(rule_width, border_color=border_col)
                        move_up = f"\033[{up_rows}A" if up_rows > 0 else ""
                        tty_w.write(f"\r{move_up}\033[J{box}\r\033[1A\033[{cursor_offset}C")
                        tty_w.flush()
                    continue
                if action in ("yes", "no"):
                    result = action == "yes"
                    break
            status_line = yes_status if result else no_status
            tty_w.write(_format_closing_status(status_line, bottom, border_color=border_col))
            tty_w.flush()
            return result
        finally:
            if close_after:
                tty_w.close()
                tty_r.close()
    except OSError:
        return default_yes


def resolve_editor_command() -> list[str]:
    cfg_ed, _ = get_setting("editor")
    if cfg_ed and cfg_ed.lower() != "auto":
        return shlex.split(cfg_ed)
    for env_k in ("VISUAL", "EDITOR"):
        val = os.environ.get(env_k, "").strip()
        if val:
            return shlex.split(val)
    for candidate in ("vim", "vi", "less", "nano", "more"):
        if shutil.which(candidate):
            return [candidate]
    return ["vi"]


def open_script_in_editor(script_path: Path, tty_r, tty_w, *, line: int | None = None) -> None:
    cmd = _editor_command_with_line(resolve_editor_command(), line) + [str(script_path)]
    try:
        subprocess.run(cmd, stdin=tty_r, stdout=tty_w, stderr=tty_w, check=False)
    except Exception as exc:
        tty_w.write(f"\n[editor error: {exc}]\n")
        tty_w.flush()


def _parse_confirm_line(
    line: str,
    default_yes: bool,
    default_no: bool = False,
    extra_keys: dict[str, str] | None = None,
    case_sensitive_keys: dict[str, str] | None = None,
    allow_yes: bool = True,
) -> str:
    if not line:
        return "yes" if default_yes else "no"
    raw_ans = line.strip()
    if case_sensitive_keys and raw_ans in case_sensitive_keys:
        return case_sensitive_keys[raw_ans]
    ans = raw_ans.lower()
    if extra_keys and ans in extra_keys:
        return extra_keys[ans]
    if allow_yes and ans in ("y", "yes"):
        return "yes"
    if default_yes and ans == "":
        return "yes"
    if default_no and ans == "":
        return "no"
    if ans in ("n", "no", "q", "esc", "\x1b"):
        return "no"
    return "invalid"


def read_confirm_key(
    tty_r,
    default_yes: bool,
    default_no: bool = False,
    extra_keys: dict[str, str] | None = None,
    case_sensitive_keys: dict[str, str] | None = None,
    *,
    allow_yes: bool = True,
    flush: bool = True,
) -> str:
    """Reads a single key: returns 'yes', 'no', or an extra_keys action."""
    if flush:
        flush_tty_input(tty_r)
    if not HAS_PTY or termios is None or tty is None:
        return _parse_confirm_line(
            tty_r.readline(),
            default_yes,
            default_no=default_no,
            extra_keys=extra_keys,
            case_sensitive_keys=case_sensitive_keys,
            allow_yes=allow_yes,
        )
    try:
        fd = tty_r.fileno()
        old_attrs = termios.tcgetattr(fd)
    except Exception:
        return _parse_confirm_line(
            tty_r.readline(),
            default_yes,
            default_no=default_no,
            extra_keys=extra_keys,
            case_sensitive_keys=case_sensitive_keys,
            allow_yes=allow_yes,
        )
    try:
        tty.setraw(fd, termios.TCSANOW)
        while True:
            ch = os.read(fd, 1)
            if not ch:
                return "no"
            ch_str = ch.decode("latin1")
            if case_sensitive_keys and ch_str in case_sensitive_keys:
                return case_sensitive_keys[ch_str]
            ch_low = ch_str.lower()
            if extra_keys and ch_low in extra_keys:
                return extra_keys[ch_low]
            if allow_yes and ch in (b"y", b"Y"):
                return "yes"
            if ch in (b"\r", b"\n"):
                if default_yes:
                    return "yes"
                if default_no:
                    return "no"
            if ch in (b"n", b"N", b"q", b"Q", b"\x03", b"\x04"):
                return "no"
            if ch == b"\x1b":
                rlist, _, _ = select.select([fd], [], [], 0.05)
                if rlist:
                    os.read(fd, 32)
                    continue
                return "no"
    finally:
        try:
            termios.tcsetattr(fd, termios.TCSADRAIN, old_attrs)
        except Exception:
            pass


def _write_orig_backup_once(orig_path: Path, raw_bytes: bytes) -> None:
    if orig_path.exists():
        return
    fd = os.open(orig_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f_orig:
        f_orig.write(raw_bytes)


def _edit_inline(target: Path, tty_r, tty_w, *, raw_source: Path | None = None) -> bool:
    """Edit ``target`` in the external editor below an inline card; True when its content changed.

    ``raw_source`` (``0.raw``) is edited instead of ``target`` and written back when it changed.
    The ``*.orig`` backup of the pre-edit content is created before the first change.
    """
    try:
        before = target.read_bytes()
    except OSError:
        return False
    staged = None
    if raw_source is not None and raw_source.is_file():
        try:
            staged = raw_source.read_bytes()
        except OSError:
            staged = None
    with tempfile.TemporaryDirectory(prefix="run_block_edit_") as stage_dir:
        edit_path = target
        if staged is not None:
            edit_path = Path(stage_dir) / target.name
            edit_path.write_bytes(staged)
        tty_w.write("\r\n\033[?25h")
        tty_w.flush()
        open_script_in_editor(edit_path, tty_r, tty_w)
        try:
            after = edit_path.read_bytes()
        except OSError:
            return False
    if after == (staged if staged is not None else before):
        return False
    _write_orig_backup_once(_artifact_backup_path(target), before)
    if staged is not None:
        target.write_bytes(after)
    return True


def _is_file_edited(file_path: Path | None, orig_path: Path | None = None) -> bool:
    if file_path is None:
        return False
    resolved_orig = orig_path if orig_path is not None else _orig_file_backup_path(file_path)
    if not resolved_orig.is_file() or not file_path.is_file():
        return False
    try:
        return file_path.read_bytes() != resolved_orig.read_bytes()
    except OSError:
        return False


def confirm_execution(
    label: str,
    script_text: str,
    summary: dict[str, object] | None = None,
    script_path: Path | None = None,
    auto_yes: bool = False,
    reasoning: str | None = None,
    conflict: dict[str, object] | None = None,
    executor=None,
    auto_start: bool = False,
) -> tuple[bool, str]:
    if in_run_block():
        return True, ""
    findings = scan_script_risks(script_text)
    note = ""
    approve_decision = ""
    approve_cmd, _ = get_setting("approve_cmd")
    wdir = Path(str(summary.get("work_dir"))) if summary and summary.get("work_dir") else get_work_dir()
    orig_sandbox = str(summary.get("sandbox") or "") if summary else ""
    mounts = [Path(m) for m in (summary.get("mounts") or [])] if summary else []
    if approve_cmd and conflict is None:
        plan_obj = analyze_script(script_text, work_dir=wdir, label=label, check_syntax=False, mounts=mounts)
        approve_decision, note = run_approve_cmd(approve_cmd, label, script_text, plan_obj, script_path=script_path)
        if approve_decision == "reject":
            return False, (note or "rejected by RUN_BLOCK_APPROVE_CMD")
        if approve_decision == "approve":
            if findings and (auto_yes or not sys.stdout.isatty() or no_clipboard()):
                for f in findings:
                    sys.stdout.write(f"[{label}] safety warning [{f['category']}]: {f['snippet']}\n")
                sys.stdout.flush()
            return True, note
    if auto_yes or not sys.stdout.isatty() or no_clipboard():
        if conflict is not None:
            return False, ""
        if findings:
            for f in findings:
                sys.stdout.write(f"[{label}] safety warning [{f['category']}]: {f['snippet']}\n")
            sys.stdout.flush()
        return True, note
    orig_path = _orig_backup_path(script_path) if script_path is not None else None
    is_edited = _is_file_edited(script_path, orig_path)
    allowed = auto_confirm_allow()
    blocking = [f for f in findings if f["category"] not in allowed]
    default_yes = (not blocking and approve_decision != "prompt")
    auto_go = conflict is None and default_yes and auto_confirm_start()
    copy_out = Path(str(conflict["copy_path"])) if conflict and conflict.get("copy_path") else None
    prev_cols, prev_rows = _term_size()
    box, rule_width, cursor_offset = format_safety_box(
        label,
        findings,
        default_yes=default_yes,
        summary=summary,
        note=note,
        script_path=script_path,
        edited=is_edited,
        term_cols=prev_cols,
        term_rows=prev_rows,
        reasoning=reasoning,
        conflict=conflict,
    )
    _, border_col = _block_colors("START STEP")
    bottom = _format_bottom_rule(rule_width, border_color=border_col)
    try:
        tty_w, tty_r = open_tty()
        with tty_w, tty_r:
            box_shown = main_screen_write(tty_w, f"{box}\r\033[1A\033[{cursor_offset}C")
            first_read = True
            choice = ""
            info_extra_keys = {
                "i": "info", "info": "info", "d": "info", "details": "info",
                "e": "edit", "edit": "edit",
                **HISTORY_KEYS,
            }
            if conflict is not None:
                info_extra_keys["a"] = "append"
                if copy_out is not None:
                    info_extra_keys["c"] = "copy"
                if conflict.get("allow_overwrite"):
                    info_extra_keys["o"] = "overwrite"
            def _on_start_step_edit(_edited_path: Path) -> dict[str, object]:
                nonlocal script_text, summary, findings, approve_decision, note, default_yes, is_edited, auto_go
                if script_path is None or not script_path.is_file():
                    return {}
                new_text = script_path.read_text(encoding="utf-8", errors="replace")
                script_text = new_text
                summary = summarize_script_actions(script_text, work_dir=wdir, mounts=mounts)
                if orig_sandbox:
                    summary["sandbox"] = orig_sandbox
                findings = scan_script_risks(script_text)
                if approve_cmd:
                    plan_obj = analyze_script(script_text, work_dir=wdir, label=label, check_syntax=False, mounts=mounts)
                    approve_decision, note = run_approve_cmd(
                        approve_cmd, label, script_text, plan_obj, script_path=script_path
                    )
                    if approve_decision == "reject":
                        return {"reject_msg": note or "rejected by RUN_BLOCK_APPROVE_CMD"}
                default_yes = (
                    all(f["category"] in allowed for f in findings) and approve_decision != "prompt"
                )
                auto_go = False
                is_edited = _is_file_edited(script_path, orig_path)
                return {
                    "summary": summary,
                    "findings": findings,
                    "note": note,
                    "edited": is_edited,
                }

            def _redraw_start_box() -> None:
                nonlocal box, rule_width, cursor_offset, bottom
                new_cols, new_rows = _term_size()
                up_rows = _box_rows_above_prompt(box, new_cols) + 1
                box, rule_width, cursor_offset = format_safety_box(
                    label,
                    findings,
                    default_yes=default_yes,
                    summary=summary,
                    note=note,
                    script_path=script_path,
                    edited=is_edited,
                    term_cols=new_cols,
                    term_rows=new_rows,
                    reasoning=reasoning,
                    conflict=conflict,
                )
                bottom = _format_bottom_rule(rule_width, border_color=border_col)
                tty_w.write(f"\r\033[{up_rows}A\033[J{box}\r\033[1A\033[{cursor_offset}C")
                tty_w.flush()

            open_info = _consume_open_info() or not box_shown or auto_start
            while True:
                if open_info:
                    action, open_info = "info", False
                elif auto_go:
                    action, auto_go = "yes", False
                else:
                    action = read_confirm_key(
                        tty_r,
                        default_yes=(default_yes and conflict is None) or copy_out is not None,
                        default_no=False,
                        extra_keys=info_extra_keys,
                        allow_yes=conflict is None,
                        flush=first_read,
                    )
                first_read = False
                if action == "edit":
                    if script_path is not None and script_path.is_file():
                        if _edit_inline(script_path, tty_r, tty_w):
                            cb_res = _on_start_step_edit(script_path)
                            if cb_res.get("reject_msg"):
                                reject_msg = str(cb_res["reject_msg"])
                                main_screen_write(
                                    tty_w,
                                    _format_closing_status(f"✗ {reject_msg}", bottom, border_color=border_col),
                                )
                                return False, reject_msg
                        _redraw_start_box()
                        first_read = True
                    continue
                if action == "info" or action in HISTORY_NAV:
                    ce_sdir = _resolve_session_dir(label, script_path)
                    ce_was_completed = is_session_completed(ce_sdir)

                    existing_kw = {k: v for k, v in _existing_step_info(copy_out).items() if k != "title_kind"}
                    info_state = _show_info_fullscreen(
                        title_kind="START STEP",
                        history_start=action if action in HISTORY_NAV else None,
                        dialogue="start",
                        executor=executor if conflict is None else None,
                        autostart=auto_start and conflict is None,
                        conflict=conflict,
                        choice=None,
                        label=label,
                        sdir=ce_sdir,
                        script_path=script_path,
                        edit_target=script_path,
                        summary=summary,
                        findings=findings,
                        note=note,
                        sandbox_mode=orig_sandbox or None,
                        edited=is_edited,
                        tty_r=tty_r,
                        tty_w=tty_w,
                        allow_copy=False,
                        on_edit_callback=_on_start_step_edit,
                        **existing_kw,
                    )
                    if info_state.get("reopen"):
                        if box_shown:
                            if not fullscreen_handoff(info_state):
                                alt_screen_release(tty_w)
                            main_screen_write(
                                tty_w,
                                _format_closing_status(
                                    _in_place_status(label, info_state), bottom, border_color=border_col
                                ),
                            )
                        elif info_state.get("action") == "paste":
                            apply_dialogue_exit(info_state)
                        else:
                            alt_screen_release(tty_w)
                        if info_state["reopen"].get("title_kind") == "NOT RUN":
                            return False, (PASTE_HANDOFF if info_state.get("action") == "paste" else PROMPT_ONLY_SKIP)
                        return True, (PASTE_HANDOFF if info_state.get("action") == "paste" else note)
                    if ce_sdir is not None and not ce_was_completed and is_session_completed(ce_sdir):
                        alt_screen_release(tty_w)
                        if box_shown:
                            main_screen_write(
                                tty_w,
                                _format_closing_status(
                                    f"✓ Session {ce_sdir.name} completed.", bottom, border_color=border_col
                                ),
                            )
                        return False, PROMPT_ONLY_SKIP
                    if not box_shown and not fullscreen_handoff(info_state):
                        alt_screen_release(tty_w)
                        box_shown = main_screen_write(tty_w, f"{box}\r\033[1A\033[{cursor_offset}C")
                    if info_state.get("reject_msg"):
                        reject_msg = str(info_state["reject_msg"])
                        main_screen_write(
                            tty_w,
                            _format_closing_status(f"✗ {reject_msg}", bottom, border_color=border_col),
                        )
                        return False, reject_msg
                    new_cols, new_rows = _term_size()
                    if info_state.get("edited"):
                        up_rows = _box_rows_above_prompt(box, new_cols)
                        box, rule_width, cursor_offset = format_safety_box(
                            label,
                            findings,
                            default_yes=default_yes,
                            summary=summary,
                            note=note,
                            script_path=script_path,
                            edited=is_edited,
                            term_cols=new_cols,
                            term_rows=new_rows,
                            reasoning=reasoning,
                            conflict=conflict,
                        )
                        bottom = _format_bottom_rule(rule_width, border_color=border_col)
                        move_up = f"\033[{up_rows}A" if up_rows > 0 else ""
                        tty_w.write(f"\r{move_up}\033[J{box}\r\033[1A\033[{cursor_offset}C")
                        tty_w.flush()
                    if info_state.get("action") != "decision":
                        continue
                    action = str(info_state["decision"])
                if action in ("append", "overwrite", "copy"):
                    approved = True
                    choice = action
                    break
                if action == "yes":
                    approved = True
                    if conflict is not None:
                        choice = "copy"
                    break
                if action == "no":
                    approved = False
                    break
            if choice == "copy" and copy_out is not None:
                status_line = copy_step_result(copy_out)
            elif choice == "append" and conflict is not None:
                status_line = f"✓ Appending as {conflict['append_label']} ..."
            elif choice == "overwrite":
                status_line = f"✓ Overwriting {label} ..."
            elif conflict is not None:
                status_line = f"✗ Canceled {label}; existing steps kept."
            else:
                run_target = str(script_path) if script_path is not None else label
                status_line = f"✓ Running {run_target} ..." if approved else f"✗ Aborted (--retry {label})"
            main_screen_write(
                tty_w, _format_closing_status(status_line, bottom, border_color=border_col)
            )
            if conflict is not None:
                return approved, choice
            return approved, ("" if approved else "USER_ABORTED")
    except OSError:
        return (False, "") if conflict is not None else (True, note)


def resolve_clipboard_target(out_path: Path, full_output: str) -> Path:
    matches = re.findall(
        r"^(?:\[[A-Za-z0-9._-]+\] Attach:|\s*Bundle:)\s*(\S+)\s*$",
        full_output,
        flags=re.MULTILINE,
    )
    if matches:
        candidate = Path(matches[-1])
        if candidate.is_file():
            return candidate
    return out_path


def clipboard_command(out_path: Path) -> tuple[list[str], str] | None:
    if handoff_tool():
        return [], f"handoff=tool < {out_path}"
    if shutil.which("xclip") and os.environ.get("DISPLAY"):
        return ["xclip", "-selection", "clipboard"], f"xclip -selection clipboard < {out_path}"
    if shutil.which("wl-copy") and os.environ.get("WAYLAND_DISPLAY"):
        return ["wl-copy"], f"wl-copy < {out_path}"
    if shutil.which("pbcopy"):
        return ["pbcopy"], f"pbcopy < {out_path}"
    if shutil.which("xsel") and os.environ.get("DISPLAY"):
        return ["xsel", "--clipboard", "--input"], f"xsel --clipboard --input < {out_path}"
    if shutil.which("clip.exe"):
        return ["clip.exe"], f"clip.exe < {out_path}"
    return None


def clipboard_payload(out_path: Path, *extra_paths: Path) -> bytes:
    """Canonical clipboard bytes: the step output plus extra artifacts (prompt.md) joined by blank lines."""
    chunks = [Path(p).read_bytes() for p in (out_path, *extra_paths)]
    return chunks[0] if not extra_paths else b"\n\n".join(c.rstrip(b"\n") for c in chunks) + b"\n"


def _pipe_to_clipboard(cmd: list[str], data: bytes) -> bool:
    try:
        r = subprocess.run(
            cmd,
            input=data,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
            check=False,
        )
        return r.returncode == 0
    except Exception:
        return False


def copy_file_to_clipboard(cmd: list[str], out_path: Path, *extra_paths: Path) -> bool:
    try:
        data = clipboard_payload(out_path, *extra_paths)
    except OSError:
        return False
    if handoff_tool():
        return True
    return _pipe_to_clipboard(cmd, data)


def clipboard_read_command() -> list[str] | None:
    if shutil.which("wl-paste") and os.environ.get("WAYLAND_DISPLAY"):
        return ["wl-paste", "--no-newline"]
    if shutil.which("xclip") and os.environ.get("DISPLAY"):
        return ["xclip", "-selection", "clipboard", "-o"]
    if shutil.which("xsel") and os.environ.get("DISPLAY"):
        return ["xsel", "--clipboard", "--output"]
    if shutil.which("pbpaste"):
        return ["pbpaste"]
    if shutil.which("powershell.exe"):
        return ["powershell.exe", "-NoProfile", "-Command", "Get-Clipboard"]
    return None


def read_clipboard_text() -> str:
    cmd = clipboard_read_command()
    if cmd is None:
        return ""
    try:
        r = subprocess.run(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=5,
            check=False,
        )
        if r.returncode != 0:
            return ""
        return r.stdout.decode("utf-8", errors="replace")
    except Exception:
        return ""


def prompt_reply_in_editor(tty_streams: tuple[object, object] | None = None) -> str:
    fd, name = tempfile.mkstemp(prefix="run_block_reply_", suffix=".md")
    os.close(fd)
    tmp_path = Path(name)
    close_after = False
    tty_w = None
    tty_r = None
    try:
        if tty_streams is not None:
            tty_w, tty_r = tty_streams
        else:
            tty_w, tty_r = open_tty()
            close_after = True
        open_script_in_editor(tmp_path, tty_r, tty_w)
        return tmp_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    finally:
        if close_after:
            for stream in (tty_w, tty_r):
                if stream is not None:
                    try:
                        stream.close()
                    except Exception:
                        pass
        try:
            tmp_path.unlink()
        except OSError:
            pass


def edit_step_prompt(out_path: Path, tty_r, tty_w) -> bool:
    prompt_path = step_prompt_path(out_path)
    if prompt_path is None:
        return False
    before = prompt_path.read_bytes() if prompt_path.is_file() else None
    if before is None:
        write_private(prompt_path, "", overwrite=False)
    open_script_in_editor(prompt_path, tty_r, tty_w)
    after = _read_bytes(prompt_path)
    if not after.strip():
        prompt_path.unlink(missing_ok=True)
        return before is not None
    return after != before


def _step_prompt_extra(out_path: Path) -> tuple[Path, ...]:
    prompt_path = step_prompt_path(out_path)
    return (prompt_path,) if prompt_path is not None and prompt_path.is_file() else ()


def _copied_status(copy_target: Path, extra: tuple[Path, ...]) -> str:
    suffix = "".join(f" + {p.name}" for p in extra)
    if handoff_tool():
        return f"✓ Sent {copy_target}{suffix} to model."
    return f"✓ Copied {copy_target}{suffix} to clipboard."


_PASTE_STATE: dict[str, object] = {"replies": [], "open_info": False}


def queue_pasted_reply(session: str, reply_text: str) -> None:
    """Queue a validated clipboard reply; the CLI runs it after the current step finishes."""
    _PASTE_STATE["replies"].append((session, reply_text))


def take_pasted_reply() -> tuple[str, str] | None:
    """Pop the next queued reply and open its START STEP directly in the fullscreen dialogue."""
    replies = _PASTE_STATE["replies"]
    if not replies:
        return None
    _PASTE_STATE["open_info"] = True
    return replies.pop(0)


def _consume_open_info() -> bool:
    opened = bool(_PASTE_STATE["open_info"])
    _PASTE_STATE["open_info"] = False
    return opened


def apply_dialogue_exit(state: dict[str, object]) -> str:
    """Queue the pasted reply of a fullscreen dialogue result and return its status line."""
    session = str(state.get("session") or "")
    queue_pasted_reply(session, str(state.get("reply") or ""))
    return f"✓ Pasted the next {session} block from clipboard."


def _in_place_status(label: str, state: dict[str, object]) -> str:
    """Inline status line after a step executed in place inside the fullscreen view."""
    if state.get("action") == "paste":
        return apply_dialogue_exit(state)
    reopen = state.get("reopen")
    if isinstance(reopen, dict) and reopen.get("title_kind") == "NOT RUN":
        return f"✗ Skipped {label}; copied the prompt only."
    rc = reopen.get("rc") if isinstance(reopen, dict) else None
    if rc is None:
        return f"✓ Executed {label} in place."
    mark = "✓" if rc == 0 else "✗"
    return f"{mark} Executed {label} in place (exit {rc})."


def _existing_step_info(out_path: Path | None) -> dict[str, object]:
    if out_path is None or not out_path.is_file():
        return {}
    meta = read_step_meta(out_path.parent)
    exit_code = meta.get("exit_code")
    dur_ms = meta.get("duration_ms")
    ops = meta.get("operations")
    failed = meta.get("failed_step")
    outcome = meta.get("outcome")
    kind = "NOT RUN" if outcome == "not-run" else ("SYNTAX ERROR" if outcome == "syntax-error" else "END STEP")
    return {
        "title_kind": kind,
        "out_path": out_path,
        "rc": exit_code if isinstance(exit_code, int) and not isinstance(exit_code, bool) else None,
        "duration_s": (
            float(dur_ms) / 1000.0
            if isinstance(dur_ms, (int, float)) and not isinstance(dur_ms, bool) and outcome != "not-run"
            else None
        ),
        "op_timings": [x for x in ops if isinstance(x, dict)] if isinstance(ops, list) else None,
        "failed_step": failed if isinstance(failed, int) and not isinstance(failed, bool) else None,
    }


def copy_step_result(out_path: Path) -> str:
    try:
        text = out_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        text = ""
    target = resolve_clipboard_target(out_path, text)
    clip = clipboard_command(target)
    if clip is None:
        return f"✗ No clipboard command found; existing output: {target}"
    cmd, cmd_str = clip
    extra = _step_prompt_extra(out_path)
    if copy_file_to_clipboard(cmd, target, *extra):
        return _copied_status(target, extra)
    return f"✗ Clipboard copy failed; run: {cmd_str}"


def _end_auto_confirmed(copy_target: Path, edit_target: Path) -> bool:
    """True when the END STEP payload fits auto_confirm_end_bytes() (min with large_output_bytes)."""
    limit = auto_confirm_end_bytes()
    if limit <= 0:
        return False
    try:
        size = sum(p.stat().st_size for p in (copy_target, *_step_prompt_extra(edit_target)))
    except OSError:
        return False
    return size <= limit


def large_output_label() -> str:
    limit = large_output_bytes()
    return f"{limit // 1000} KB" if limit % 1000 == 0 else f"{limit} bytes"


PROMPT_ONLY_SKIP = "PROMPT_ONLY"
PASTE_HANDOFF = "PASTE_HANDOFF"
STEP_SKIP_REASON = "skipped by user; see prompt below."
STEP_SKIP_EXIT_CODE = 130


def step_output_payload(out_path: Path) -> bytes:
    """Step output (or its attachment target) without prompt.md; empty when unreadable."""
    try:
        text = out_path.read_text(encoding="utf-8", errors="replace")
        return clipboard_payload(resolve_clipboard_target(out_path, text))
    except OSError:
        return b""


def step_prompt_text(out_path: Path) -> str | None:
    """Text of the step's prompt.md, or None when there is none."""
    extra = _step_prompt_extra(out_path)
    try:
        return extra[0].read_text(encoding="utf-8", errors="replace") if extra else None
    except OSError:
        return None


def step_payload(out_path: Path) -> bytes:
    """Outbound clipboard payload of a step: its output (or attachment) plus prompt.md."""
    try:
        text = out_path.read_text(encoding="utf-8", errors="replace")
        return clipboard_payload(resolve_clipboard_target(out_path, text), *_step_prompt_extra(out_path))
    except OSError:
        return b""


def copy_prompt_only(label: str, out_path: Path) -> str:
    """Copy an output-omitted notice plus prompt.md instead of the (large) step output."""
    extra = _step_prompt_extra(out_path)
    if not extra:
        return "✗ No prompt to copy; write a prompt first"
    clip = clipboard_command(out_path)
    if clip is None:
        return "✗ No clipboard command found"
    try:
        size = out_path.stat().st_size
        prompt = extra[0].read_bytes()
    except OSError as exc:
        return f"✗ Clipboard copy failed: {exc}"
    notice = f"[{label}] Output omitted ({_human_size(size)}); see user prompt below."
    if _pipe_to_clipboard(clip[0], notice.encode("utf-8") + b"\n\n" + prompt.rstrip(b"\n") + b"\n"):
        return f"✓ Copied {extra[0].name} (output omitted) to clipboard."
    return f"✗ Clipboard copy failed; run: {clip[1]}"


def record_prompt_only_skip(label: str, out_path: Path) -> str:
    """Record a START STEP as not run (its prompt follows) and copy the NOT RUN line plus prompt.md."""
    write_private(out_path, f"[{label}] NOT RUN: {STEP_SKIP_REASON}\n", overwrite=True)
    write_step_meta(
        out_path.parent, duration_ms=0, exit_code=STEP_SKIP_EXIT_CODE, outcome="not-run", reason=STEP_SKIP_REASON
    )
    return copy_step_result(out_path)


def _prompt_append_text(tty_r, tty_w) -> str:
    fd, name = tempfile.mkstemp(prefix="run_block_append_", suffix=".md")
    os.close(fd)
    tmp_path = Path(name)
    try:
        open_script_in_editor(tmp_path, tty_r, tty_w)
        return tmp_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    finally:
        try:
            tmp_path.unlink()
        except OSError:
            pass


def append_note_to_file(target: Path, note: str, *, as_prompt: bool) -> bool:
    text = note.strip()
    if not text or not target.is_file():
        return False
    raw = target.read_bytes()
    _write_orig_backup_once(_orig_file_backup_path(target), raw)
    current = raw.decode("utf-8", errors="replace")
    if as_prompt:
        updated: str | None = None
        sdir = _resolve_session_dir(path_hint=target)
        raw_path = (sdir / "0.raw") if (sdir is not None and target.name == "0") else None
        if raw_path is not None and raw_path.is_file() and sdir is not None:
            meta = read_session_meta(sdir)
            boundary = get_bundle_boundary(_meta_header_items_from_dict(meta))
            if boundary:
                raw_txt = raw_path.read_text(encoding="utf-8", errors="replace")
                raw_hdrs, raw_body, raw_had_sec = split_bundle_session_section(
                    raw_txt, boundary=boundary, expected_session=sdir.name
                )
                curr_hdrs, curr_body, curr_had_sec = split_bundle_session_section(
                    current,
                    expected_session=sdir.name,
                    hint_range=_header_part_line_range(meta),
                )
                hdr_lines = [f"{k}: {v}" for k, v in (curr_hdrs or raw_hdrs)]
                if raw_had_sec or curr_had_sec:
                    pre_clean, _, pre_plan = assemble_scoped_bundle(raw_body, hdr_lines, boundary=boundary)
                    if pre_plan.get("protocol") == "boundary" and pre_clean.strip() == current.strip():
                        new_raw_body = append_note_to_raw_bundle(raw_body, note=text, boundary=boundary)
                        clean_full, new_raw_full, _ = assemble_scoped_bundle(
                            new_raw_body, hdr_lines, boundary=boundary
                        )
                        write_private(raw_path, new_raw_full, overwrite=True)
                        updated = clean_full
                else:
                    pre_clean_body, pre_plan = parse_bundle_fragments(raw_body, boundary=boundary)
                    if pre_plan.get("protocol") == "boundary" and pre_clean_body.strip() == curr_body.strip():
                        new_raw_body = append_note_to_raw_bundle(raw_body, note=text, boundary=boundary)
                        new_clean_body, _ = parse_bundle_fragments(new_raw_body, boundary=boundary)
                        hdr_block = "\n".join(hdr_lines) + "\n" if hdr_lines else ""
                        raw_tail = new_raw_body.strip("\n")
                        new_raw_full = hdr_block + (
                            "\n" + raw_tail + "\n"
                            if (hdr_block and raw_tail)
                            else (raw_tail + "\n" if raw_tail else "")
                        )
                        write_private(raw_path, new_raw_full, overwrite=True)
                        updated = hdr_block + (
                            "\n" + new_clean_body + "\n"
                            if (hdr_block and new_clean_body)
                            else (new_clean_body + "\n" if new_clean_body else "")
                        )
        if updated is None:
            updated = inject_embedded_prompt(current, prompt=text) + "\n"
    else:
        updated = current.rstrip("\n") + "\n\n" + text + "\n"
    target.write_text(updated, encoding="utf-8")
    return True


def _box_rows_above_prompt(box_text: str, term_cols: int) -> int:
    lines = box_text.splitlines()
    if len(lines) <= 2:
        return 0
    cols = max(1, term_cols)
    above = sum(max(1, (display_width(ln) + cols - 1) // cols) for ln in lines[:-2])
    prompt_w = display_width(lines[-2])
    if prompt_w > cols:
        above += (prompt_w - 1) // cols
    return above


def confirm_start_continue() -> bool:
    """Ask on the terminal whether to continue; q, Ctrl+C and EOF cancel (returns False)."""
    try:
        tty_w, tty_r = open_tty()
    except OSError:
        return True
    with tty_w, tty_r:
        tty_w.write("Continue? [Enter] continue, [q] cancel ")
        tty_w.flush()
        while True:
            action = read_clipboard_key(tty_r, confirm=True)
            if action == "cancel":
                tty_w.write("\nCancelled.\n")
                tty_w.flush()
                return False
            if action in ("copy", "skip"):
                tty_w.write("\n")
                tty_w.flush()
                return True


def offer_clipboard_copy(
    label: str,
    out_path: Path,
    rc: int | None = None,
    title_kind: str = "END STEP",
    extra_lines: list[str] | None = None,
    duration_s: float | None = None,
    op_timings: list[dict[str, object]] | None = None,
    failed_step: int | None = None,
    sdir: Path | None = None,
    *,
    allow_repair: bool = False,
    confirm: bool = False,
) -> str | None:
    if in_run_block():
        return None
    mode = clipboard_mode()
    if mode == "never":
        return None
    is_start_bundle = title_kind.strip() == "START SESSION"
    is_end_box = title_kind.strip() == "END STEP"
    edit_target = out_path
    copy_target = edit_target
    if is_end_box and edit_target.is_file():
        try:
            copy_target = resolve_clipboard_target(
                edit_target, edit_target.read_text(encoding="utf-8", errors="replace")
            )
        except OSError:
            copy_target = edit_target
    clip = clipboard_command(copy_target)
    if clip is None:
        return None
    cmd, cmd_str = clip
    if mode == "auto":
        auto_extra = _step_prompt_extra(edit_target) if is_end_box else ()
        copied_auto = copy_file_to_clipboard(cmd, copy_target, *auto_extra)
        if copied_auto:
            sys.stdout.write(_copied_status(copy_target, auto_extra) + "\n")
        else:
            sys.stdout.write(f"[{label}] clipboard: {cmd_str}\n")
        sys.stdout.flush()
        return "copy" if copied_auto else None
    if not sys.stdout.isatty():
        sys.stdout.write(f"[{label}] clipboard: {cmd_str}\n")
        sys.stdout.flush()
        return None
    auto_end = is_end_box and _end_auto_confirmed(copy_target, edit_target)
    allow_edit = is_start_bundle or edit_target.is_file()
    orig_path = _orig_file_backup_path(edit_target)
    is_edited = _is_file_edited(edit_target, orig_path)
    resolved_sdir = sdir if sdir is not None else _resolve_session_dir(label, edit_target)
    step_script = None if is_start_bundle else _resolve_info_step_script(label, resolved_sdir, None, edit_target)
    prev_cols, prev_rows = _term_size()
    box, rule_width, cursor_offset = format_clipboard_box(
        label,
        copy_target,
        rc=rc,
        stats=stats_line(copy_target),
        title_kind=title_kind,
        extra_lines=extra_lines,
        edited=is_edited,
        error_source=edit_target,
        duration_s=duration_s,
        op_timings=op_timings,
        failed_step=failed_step,
        bundle_details=False,
        sdir=sdir,
        term_cols=prev_cols,
        term_rows=max(6, prev_rows - 1),
        allow_repair=allow_repair,
        allow_edit=allow_edit,
    )
    _, border_col = _block_colors(title_kind, has_exit=(rc is not None and rc != 0))
    bottom = _format_bottom_rule(rule_width, border_color=border_col)
    try:
        tty_w, tty_r = open_tty()
        with tty_w, tty_r:
            box_shown = main_screen_write(tty_w, f"\n{box}\r\033[1A\033[{cursor_offset}C")

            def _on_clip_edit(edited_path: Path) -> dict[str, object]:
                nonlocal copy_target, cmd, cmd_str, is_edited
                if is_start_bundle:
                    refresh_bundle_meta(edited_path)
                elif edited_path == edit_target:
                    try:
                        after_text = edited_path.read_text(encoding="utf-8", errors="replace")
                    except OSError:
                        after_text = ""
                    if is_end_box:
                        copy_target = resolve_clipboard_target(edit_target, after_text)
                    else:
                        copy_target = edit_target
                    new_clip = clipboard_command(copy_target)
                    if new_clip is not None:
                        cmd, cmd_str = new_clip
                is_edited = _is_file_edited(edit_target, orig_path)
                return {"edited": is_edited}

            def _redraw_box(extra_up: int = 0) -> None:
                nonlocal box, rule_width, cursor_offset, bottom
                new_cols, new_rows = _term_size()
                up_rows = _box_rows_above_prompt(box, new_cols) + extra_up
                box, rule_width, cursor_offset = format_clipboard_box(
                    label,
                    copy_target,
                    rc=rc,
                    stats=stats_line(copy_target),
                    title_kind=title_kind,
                    extra_lines=extra_lines,
                    edited=is_edited,
                    error_source=edit_target,
                    duration_s=duration_s,
                    op_timings=op_timings,
                    failed_step=failed_step,
                    bundle_details=False,
                    sdir=sdir,
                    term_cols=new_cols,
                    term_rows=max(6, new_rows - 1),
                    allow_repair=allow_repair,
                    allow_edit=allow_edit,
                )
                bottom = _format_bottom_rule(rule_width, border_color=border_col)
                move_up = f"\033[{up_rows}A" if up_rows > 0 else ""
                tty_w.write(f"\r{move_up}\033[J{box}\r\033[1A\033[{cursor_offset}C")
                tty_w.flush()

            was_completed = is_session_completed(resolved_sdir)
            completed_in_tui = False
            chosen_action: str | None = None
            first_read = True
            while True:
                if auto_end:
                    action, auto_end = "copy", False
                elif box_shown:
                    action = read_clipboard_key(
                        tty_r, flush=first_read, allow_repair=allow_repair, allow_edit=allow_edit,
                        confirm=confirm,
                    )
                    first_read = False
                else:
                    action = "info"
                if action == "info" or action in HISTORY_NAV:
                    info_state = _show_info_fullscreen(
                        title_kind=title_kind,
                        history_start=action if action in HISTORY_NAV else None,
                        dialogue="session" if is_start_bundle else "end",
                        label=label,
                        tty_r=tty_r,
                        tty_w=tty_w,
                        sdir=resolved_sdir,
                        out_path=copy_target if is_start_bundle else edit_target,
                        script_path=step_script,
                        edit_target=edit_target,
                        rc=rc,
                        duration_s=duration_s,
                        op_timings=op_timings,
                        failed_step=failed_step,
                        extra_lines=extra_lines,
                        edited=is_edited,
                        allow_copy=True,
                        on_edit_callback=_on_clip_edit,
                    )
                    if info_state.get("action") == "paste":
                        status_line = apply_dialogue_exit(info_state)
                        chosen_action = "paste"
                        break
                    if resolved_sdir is not None and not was_completed and is_session_completed(resolved_sdir):
                        alt_screen_release(tty_w)
                        status_line = f"✓ Session {resolved_sdir.name} completed."
                        completed_in_tui = True
                        break
                    if not box_shown:
                        alt_screen_release(tty_w)
                        box_shown = main_screen_write(tty_w, f"\n{box}\r\033[1A\033[{cursor_offset}C")
                    if info_state.get("action") == "copy":
                        action = "copy"
                    else:
                        if info_state.get("edited"):
                            is_edited = _is_file_edited(edit_target, orig_path)
                            _redraw_box()
                        continue
                if action == "edit":
                    raw_zero = resolved_sdir / "0.raw" if is_start_bundle and resolved_sdir is not None else None
                    if _edit_inline(edit_target, tty_r, tty_w, raw_source=raw_zero):
                        _on_clip_edit(edit_target)
                    _redraw_box(extra_up=1)
                    first_read = True
                    continue
                if action == "prompt":
                    if is_end_box:
                        edit_step_prompt(edit_target, tty_r, tty_w)
                    else:
                        note = _prompt_append_text(tty_r, tty_w)
                        if append_note_to_file(edit_target, note, as_prompt=is_start_bundle):
                            _on_clip_edit(edit_target)
                    _redraw_box()
                    continue
                if action == "repair" and allow_repair:
                    status_line = f"✓ Replaced anchor in {label}; re-running ..."
                    chosen_action = "repair"
                    break
                if action == "cancel":
                    status_line = "Cancelled."
                    chosen_action = "cancel"
                    break
                if action == "copy":
                    copy_extra = _step_prompt_extra(edit_target) if is_end_box else ()
                    if copy_file_to_clipboard(cmd, copy_target, *copy_extra):
                        status_line = _copied_status(copy_target, copy_extra)
                        chosen_action = "copy"
                    else:
                        status_line = f"✗ Clipboard copy failed; run: {cmd_str}"
                else:
                    status_line = "Skipped model handoff." if handoff_tool() else "Skipped clipboard copy."
                    chosen_action = "skip"
                break
            main_screen_write(
                tty_w, _format_closing_status(status_line, bottom, border_color=border_col)
            )
            if completed_in_tui and resolved_sdir is not None:
                render_end_session_card(resolved_sdir)
                maybe_auto_archive_session(resolved_sdir)
            return chosen_action
    except OSError:
        sys.stdout.write(f"[{label}] clipboard: {cmd_str}\n")
        sys.stdout.flush()
        return None
