# Fullscreen step dialogue: Actions choices, in-place confirmations, clipboard copy/paste, prompt-only
# skips, the large-output guard, and the in-place execution transitions (START STEP -> RUNNING -> END STEP).
RUNNING_CHOICES = (("interrupt", "Stop execution (SIGINT)"),)
LIVE_TICK_S = 0.5
LIVE_PUMP_BUDGET_S = 0.05
LIVE_LEAVE_HINT = "Script is running; wait for it to finish or choose Stop execution (SIGINT)"
PROMPT_ONLY_CHOICE = ("prompt_only", "Copy prompt only")
COPY_CHOICE = ("copy", "Copy to clipboard")
PASTE_CHOICE = ("paste", "Paste from clipboard")
SESSION_CHOICES = (COPY_CHOICE, PASTE_CHOICE)
END_STEP_CHOICES = (COPY_CHOICE, PROMPT_ONLY_CHOICE, PASTE_CHOICE)
DIALOGUE_HINT = "Left/Right Enter: choose"
LEAVE_CONFIRM = "Leave fullscreen TUI?"
SAFETY_CONFIRM = "Safety warning detected. Execute anyway?"
INTERRUPT_CONFIRM = "Stop the running script (SIGINT)?"
DELETE_CONFIRM = "Delete prompt?"
FULLSCREEN_HANDOFF_DECISIONS = frozenset({"append", "overwrite"})
_PAYLOAD_STATS: dict[Path, tuple[tuple[int, int, int, int], int, int]] = {}


def fullscreen_handoff(res: dict[str, object]) -> bool:
    """True when a fullscreen result continues in the next view: a pasted reply or an in-place conflict run."""
    return res.get("action") == "paste" or (
        res.get("action") == "decision" and res.get("decision") in FULLSCREEN_HANDOFF_DECISIONS
    )


def _stat_sig(path: Path) -> tuple[int, int]:
    try:
        st = path.stat()
    except OSError:
        return 0, -1
    return st.st_mtime_ns, st.st_size


def payload_stats(out_path: Path) -> tuple[int, int]:
    """(bytes, ~tokens) of the outbound clipboard payload of a step, cached until out or prompt.md changes."""
    sig = (*_stat_sig(out_path), *_stat_sig(out_path.parent / STEP_PROMPT_FILE))
    hit = _PAYLOAD_STATS.get(out_path)
    if hit is None or hit[0] != sig:
        data = step_payload(out_path)
        hit = (sig, len(data), int(count_tokens(data)["gpt"]))
        _PAYLOAD_STATS[out_path] = hit
    return hit[1], hit[2]


def large_output_warning(out_path: Path) -> str | None:
    """Actions warning when the outbound payload exceeds LARGE_OUTPUT_WARN_BYTES."""
    size, tokens = payload_stats(out_path)
    if size <= LARGE_OUTPUT_WARN_BYTES:
        return None
    mark = "⚠" if _supports_utf8() else "!"
    return f"{mark} Large output: {_human_size(size)} (~{_human_tok(tokens)} tokens) exceeds {LARGE_OUTPUT_WARN_LABEL}"


def large_copy_prompt(size: int) -> str:
    return f"Large output ({_human_size(size)}). Copy full output anyway?"


def conflict_confirm(view: InfoViewState, choice: str) -> str:
    """Modal confirmation text for a START STEP conflict decision (Overwrite step / Append as ...)."""
    conflict = view.conflict or {}
    text = "Overwrite existing step?" if choice == "overwrite" else f"Append as {conflict.get('append_label', 'new step')}?"
    return f"Safety warning detected. {text}" if view.cur_findings else text


def dialogue_choices(view: InfoViewState) -> list[tuple[str, str]]:
    """Dialogue choices of the Actions panel: START SESSION copy/paste, START STEP decisions, or the END STEP
    next-step menu."""
    if view.dialogue == "session":
        return list(SESSION_CHOICES)
    if view.dialogue == "end":
        return list(END_STEP_CHOICES)
    if view.dialogue == "running":
        return list(RUNNING_CHOICES)
    if view.dialogue != "start":
        return []
    conflict = view.conflict
    if not conflict:
        return [("yes", "Execute script"), PROMPT_ONLY_CHOICE]
    return [
        *([("copy", "Copy existing")] if conflict.get("copy_path") else []),
        ("append", f"Append as {conflict['append_label']}"),
        *([("overwrite", "Overwrite step")] if conflict.get("allow_overwrite") else []),
        ("no", "Cancel"),
    ]


def default_choice(view: InfoViewState, choice_ids: list[str]) -> str:
    if view.dialogue == "start":
        if view.conflict:
            return "copy" if "copy" in choice_ids else "no"
        return "yes"
    return choice_ids[0]


def action_diagnostics(view: InfoViewState, cols: int) -> list[str]:
    """Warnings and status lines shown in Actions above the dialogue menu."""
    lines: list[str] = []
    if view.dialogue == "start":
        if view.conflict:
            lines.append(f"Conflict: {view.conflict['reason']}")
        lines.extend(f"Safety [{f['category']}]: {f['snippet']}" for f in view.cur_findings or [])
        lines.extend(f"Analyzer: {ln.strip()}" for ln in (view.cur_note or "").splitlines() if ln.strip())
    if is_session_completed(view.resolved_sdir):
        sess_meta = read_session_meta(view.resolved_sdir)
        report = str(sess_meta.get("completed_report") or sess_meta.get("completed_note") or "").strip()
        lines.append("✓ Session completed" + (f": {report.splitlines()[0]}" if report else ""))
    out = view.out_path
    if out is not None and out.is_file() and view.kind != "START SESSION":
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
        warn = large_output_warning(out) if view.dialogue == "end" else None
        if warn:
            lines.append(warn)
    return lines


def _dialogue_hotkey(choice_ids: list[str], key: str) -> str | None:
    picked = {"paste": "paste", "copy": "copy" if "copy" in choice_ids else "yes"}.get(key)
    return picked if picked in choice_ids else None


def _dialogue_prompt_path(view: InfoViewState) -> Path | None:
    """<step>/prompt.md of the viewed step, or None when the step directory does not exist."""
    if view.resolved_sdir is None or "/" not in view.label:
        return None
    step_dir = _step_dir(view.resolved_sdir, view.label.split("/", 1)[1])
    return step_dir / STEP_PROMPT_FILE if step_dir.is_dir() else None


def _edit_dialogue_prompt(view: InfoViewState) -> None:
    """Create or re-edit <step>/prompt.md of the viewed step in the built-in editor."""
    path = _dialogue_prompt_path(view)
    if path is not None:
        _edit_step_prompt_inline(view, path)


def _ensure_prompt(view: InfoViewState) -> Path | None:
    """Non-empty prompt.md of the viewed step, opening the built-in editor first when it is empty."""
    path = _dialogue_prompt_path(view)
    if path is None:
        return None
    if not _read_bytes(path).strip():
        _edit_step_prompt_inline(view, path)
    if _read_bytes(path).strip():
        return path
    view.status = ["✗ Prompt is empty; write a prompt first"]
    return None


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
    extracted = extract_reply_block(reply_text, default_session=session, allow_fenced_fallback=True)
    if extracted.get("kind") == "done":
        sdir = view.resolved_sdir
        if sdir is not None:
            note_str = str(extracted.get("note") or "").strip() or None
            report = str((extract_done_marker(reply_text, default_session=session) or {}).get("reasoning") or "")
            set_session_completed(sdir, note=note_str, report=report)
            done_step = str(next_free_step(sdir, min_step=1))
            done_dir = _step_dir(sdir, done_step)
            done_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
            done_text = (report or note_str or f"Model finished work in {session}.").strip()
            write_private(done_dir / "plan.md", done_text + "\n", overwrite=True)
            _persist_step_reply_raw(done_dir, reply_text)
            done_label = f"{session}/{done_step}"
            view.kind = "START STEP"
            view.label = done_label
            view.out_path = None
            view.script_path = None
            view.edit_target = done_dir / "plan.md"
            view.rc, view.duration_s = None, None
            view.op_timings, view.failed_step = None, None
            view.cur_summary = {"reasoning": done_text}
            view.cur_findings, view.cur_note, view.cur_edited = None, "", False
            view.allow_copy = False
            view.on_edit_callback = None
            view.executor = None
            view.dialogue = None
            view.conflict = None
            view.choice = None
            view.confirm = None
            view.reopen = {
                "title_kind": "START STEP",
                "label": done_label,
                "sdir": sdir,
                "out_path": None,
                "script_path": None,
                "edit_target": done_dir / "plan.md",
                "dialogue": None,
            }
        view.status = [f"✓ Model finished work in {session} (no further actions planned)"]
        return None
    return {"action": "paste", "reply": reply_text, "session": session, "edited": view.any_edited}


def _confirm_choice(view: InfoViewState, action: str) -> None:
    """Apply a confirmed Actions choice: interrupt the running block or copy the full step output."""
    if action == "interrupt":
        if view.live is not None:
            view.live.interrupt()
            view.status = ["✗ SIGINT sent to the running script"]
        return
    if view.out_path is not None:
        view.status = [copy_step_result(view.out_path)]
    view.choice = "paste"


def _skip_with_prompt(view: InfoViewState, state: PanelState) -> None:
    """START STEP Copy prompt only: record the step as not run, copy it with prompt.md, then offer Paste from clipboard."""
    prompt = _ensure_prompt(view)
    if prompt is None:
        return
    out = prompt.parent / "out"
    status = record_prompt_only_skip(view.label, out)
    _enter_end_step(view, state, kind="NOT RUN", out=out, rc=STEP_SKIP_EXIT_CODE, choice="paste")
    view.status = [status]


def _copy_bundle(view: InfoViewState) -> None:
    """START SESSION Copy to clipboard: copy <session>/0 in place and move the dialogue to Paste."""
    bundle = view.out_path
    clip = clipboard_command(bundle) if bundle is not None and bundle.is_file() else None
    if clip is None:
        view.status = ["✗ No clipboard command found"]
        return
    cmd, cmd_str = clip
    copied = copy_file_to_clipboard(cmd, bundle)
    view.status = [_copied_status(bundle, ()) if copied else f"✗ Clipboard copy failed; run: {cmd_str}"]
    view.choice = "paste"


def _activate_choice(view: InfoViewState, choice: str) -> dict[str, object] | None:
    """Run a dialogue choice; returns the view result when the choice leaves the step view."""
    if view.dialogue == "running":
        if choice == "interrupt" and view.live is not None:
            view.confirm = ("interrupt", INTERRUPT_CONFIRM)
        return None
    if view.dialogue == "start":
        return {"action": "decision", "decision": choice, "edited": view.any_edited}
    if choice == "copy" and view.dialogue == "session":
        _copy_bundle(view)
        return None
    if choice == "copy":
        size = payload_stats(view.out_path)[0] if view.out_path is not None else 0
        if size > LARGE_OUTPUT_WARN_BYTES:
            view.confirm = ("copy", large_copy_prompt(size))
        else:
            _confirm_choice(view, "copy")
        return None
    if choice == "prompt_only":
        if view.out_path is not None and _ensure_prompt(view) is not None:
            view.status = [copy_prompt_only(view.label, view.out_path)]
            view.choice = "paste"
        return None
    if choice == "paste":
        return _paste_from_clipboard(view)
    return None


TOAST_TTL_S = 3.0


def live_status_line(live) -> str:
    """Running progress detail for the Top Bar and card header."""
    op = live.active_operation()
    if not op:
        return ""
    step_no = op.get("step")
    total_ops = int(op.get("total") or 0)
    frac = f"[{step_no}/{total_ops}]" if total_ops and step_no else (f"[{step_no}]" if step_no else "")
    tag = str(op.get("tag") or "")
    desc = str(op.get("desc") or "").replace("\n", " ").strip()
    parts = [p for p in (frac, f"[{tag}]" if tag else "", desc) if p]
    return " ".join(parts)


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


def _enter_end_step(
    view: InfoViewState,
    state: PanelState,
    *,
    kind: str,
    out: Path,
    rc: int | None,
    choice: str,
    duration_s: float | None = 0.0,
    op_timings: list[dict[str, object]] | None = None,
    failed_step: int | None = None,
) -> None:
    """Switch the view in place to a finished step (END STEP or NOT RUN) with the next-step dialogue."""
    view.kind = kind
    view.out_path = view.edit_target = out
    view.rc, view.duration_s = rc, duration_s
    view.op_timings, view.failed_step = op_timings, failed_step
    view.cur_summary, view.cur_findings, view.cur_note, view.cur_edited = None, None, "", None
    view.allow_copy = True
    view.on_edit_callback = None
    view.executor = None
    view.dialogue = "end"
    view.choice = choice
    view.confirm = None
    view.status = []
    view.reopen = {
        "title_kind": kind,
        "label": view.label,
        "sdir": view.resolved_sdir,
        "out_path": out,
        "script_path": view.script_path,
        "edit_target": out,
        "rc": rc,
        "duration_s": duration_s,
        "op_timings": op_timings,
        "failed_step": failed_step,
        "allow_copy": True,
        "dialogue": "end",
    }
    state.focus = "Actions"
    state.fullscreen = None
    state.full_view = False
    _set_log_view(state, LOG_PANELS[INPUT_LOG][0])
    _set_log_view(state, "output")


def _finish_live(view: InfoViewState, state: PanelState) -> None:
    """Turn the finished in-place run into END STEP (step overview) with the dialogue on Copy to clipboard."""
    live = view.live
    view.live = None
    live.finish()
    _enter_end_step(
        view, state, kind="END STEP", out=live.out_path, rc=live.rc, choice="copy",
        duration_s=live.duration_s, op_timings=live.op_timings, failed_step=live.failed_step,
    )
