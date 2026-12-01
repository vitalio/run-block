class InfoViewState:
    """Mutable state shared by the info view loop, part/operation viewers, and artifact editors."""

    __slots__ = (
        'kind', 'label', 'tty_r', 'tty_w', 'resolved_sdir', 'out_path', 'script_path',
        'edit_target', 'rc', 'duration_s', 'op_timings', 'failed_step', 'sandbox_mode',
        'extra_lines', 'allow_copy', 'on_edit_callback', 'any_edited', 'cur_summary',
        'cur_findings', 'cur_note', 'cur_edited',
    )

    def __init__(self, **fields: object) -> None:
        missing = set(self.__slots__) - set(fields)
        unknown = set(fields) - set(self.__slots__)
        if missing or unknown:
            raise TypeError(f"InfoViewState fields: missing={sorted(missing)} unknown={sorted(unknown)}")
        for field_name, value in fields.items():
            setattr(self, field_name, value)


def _apply_edit_callbacks(view: InfoViewState, target: Path) -> dict[str, object] | None:
    view.any_edited = True
    view.cur_edited = True
    if callable(view.on_edit_callback):
        cb_res = view.on_edit_callback(target)
        if isinstance(cb_res, dict):
            if "summary" in cb_res:
                view.cur_summary = cb_res["summary"]
            if "findings" in cb_res:
                view.cur_findings = cb_res["findings"]
            if "note" in cb_res:
                view.cur_note = str(cb_res["note"] or "")
            if "edited" in cb_res:
                view.cur_edited = bool(cb_res["edited"])
            if cb_res.get("reject_msg"):
                return cb_res
    elif view.kind == "START SESSION":
        fn_refresh = globals().get("refresh_bundle_meta")
        if callable(fn_refresh):
            fn_refresh(target)
    return None


def _edit_artifact(view: InfoViewState, target: Path) -> dict[str, object] | None:
    if not target.is_file():
        return None
    try:
        before_clean_bytes: bytes | None = target.read_bytes()
    except OSError:
        before_clean_bytes = None
    if target.name.startswith("block.") and not target.name.startswith("block.orig."):
        orig_p = _orig_backup_path(target)
    else:
        orig_p = _orig_file_backup_path(target)
    raw_bundle = (view.resolved_sdir / "0.raw") if (view.kind == "START SESSION" and view.resolved_sdir is not None and target.name == "0") else None
    raw_stage_bytes: bytes | None = None
    if raw_bundle is not None and raw_bundle.is_file():
        try:
            raw_stage_bytes = raw_bundle.read_bytes()
        except OSError:
            raw_stage_bytes = None
    with tempfile.TemporaryDirectory(prefix="run_block_edit_") as stage_dir:
        edit_path = target
        if raw_stage_bytes is not None:
            edit_path = Path(stage_dir) / target.name
            edit_path.write_bytes(raw_stage_bytes)
        view.tty_w.write("\033[?25h\033[?1049l")
        view.tty_w.flush()
        try:
            open_script_in_editor(edit_path, view.tty_r, view.tty_w)
        finally:
            view.tty_w.write("\033[?1049h\033[?25l")
            view.tty_w.flush()
        try:
            after_edit_bytes: bytes | None = edit_path.read_bytes() if edit_path.is_file() else None
        except OSError:
            after_edit_bytes = None
    before_edit_bytes = raw_stage_bytes if raw_stage_bytes is not None else before_clean_bytes
    if before_edit_bytes is None or after_edit_bytes is None or after_edit_bytes == before_edit_bytes:
        return None
    if before_clean_bytes is not None:
        _write_orig_backup_once(orig_p, before_clean_bytes)
    if raw_stage_bytes is None:
        return _apply_edit_callbacks(view, target)
    target.write_bytes(after_edit_bytes)
    try:
        return _apply_edit_callbacks(view, target)
    except BaseException:
        if before_clean_bytes is not None:
            target.write_bytes(before_clean_bytes)
        raise


def _prompt_artifact(view: InfoViewState, target: Path) -> dict[str, object] | None:
    if not target.is_file():
        return None
    view.tty_w.write("\033[?25h\033[?1049l")
    view.tty_w.flush()
    try:
        if view.kind == "END STEP":
            changed = edit_step_prompt(target, view.tty_r, view.tty_w)
        else:
            note_txt = _prompt_append_text(view.tty_r, view.tty_w)
            changed = append_note_to_file(target, note_txt, as_prompt=(view.kind == "START SESSION"))
    finally:
        view.tty_w.write("\033[?1049h\033[?25l")
        view.tty_w.flush()
    return _apply_edit_callbacks(view, target) if changed else None


def _open_meta(view: InfoViewState, target: Path | None) -> None:
    if target is None or not target.is_file():
        return
    view.tty_w.write("\033[?25h\033[?1049l")
    view.tty_w.flush()
    try:
        open_script_in_editor(target, view.tty_r, view.tty_w)
    finally:
        view.tty_w.write("\033[?1049h\033[?25l")
        view.tty_w.flush()


def _open_plain_report_in_editor(report_text: str, tty_r, tty_w) -> None:
    tmp_path: Path | None = None
    try:
        fd, tmp_name = tempfile.mkstemp(prefix="run_block_info_", suffix=".txt")
        tmp_path = Path(tmp_name)
        with os.fdopen(fd, "w", encoding="utf-8") as f_tmp:
            f_tmp.write(report_text)
        open_script_in_editor(tmp_path, tty_r, tty_w)
    except Exception as exc:
        tty_w.write(f"\n[viewer error: {exc}]\n")
        tty_w.flush()
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


def _open_plain_report(view: InfoViewState, cols: int, script: Path | None) -> None:
    report_txt = _build_plain_info_report(
        title_kind=view.kind,
        label=view.label,
        max_content_w=max(80, cols),
        sdir=view.resolved_sdir,
        out_path=view.out_path,
        script_path=script,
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
    view.tty_w.write("\033[?25h\033[?1049l")
    view.tty_w.flush()
    try:
        _open_plain_report_in_editor(report_txt, view.tty_r, view.tty_w)
    finally:
        view.tty_w.write("\033[?1049h\033[?25l")
        view.tty_w.flush()
