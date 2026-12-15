class InfoViewState:
    """Mutable state shared by the info view loop, part/operation viewers, and artifact editors."""

    __slots__ = (
        'kind', 'label', 'tty_r', 'tty_w', 'resolved_sdir', 'out_path', 'script_path',
        'edit_target', 'rc', 'duration_s', 'op_timings', 'failed_step', 'sandbox_mode',
        'extra_lines', 'allow_copy', 'on_edit_callback', 'any_edited', 'cur_summary',
        'cur_findings', 'cur_note', 'cur_edited', 'dialogue', 'conflict', 'choice', 'status',
        'executor', 'live', 'reopen', 'confirm', 'autostart', 'focus_card',
    )
    _OPTIONAL = {
        "dialogue": None, "conflict": None, "choice": None, "status": None,
        "executor": None, "live": None, "reopen": None, "confirm": None, "autostart": False,
        "focus_card": None,
    }

    def __init__(self, **fields: object) -> None:
        fields = {**self._OPTIONAL, **fields}
        missing = set(self.__slots__) - set(fields)
        unknown = set(fields) - set(self.__slots__)
        if missing or unknown:
            raise TypeError(f"InfoViewState fields: missing={sorted(missing)} unknown={sorted(unknown)}")
        for field_name, value in fields.items():
            setattr(self, field_name, value)


def _is_bundle_target(view: InfoViewState, target: Path) -> bool:
    return target.name == "0" and (view.kind == "START SESSION" or (
        view.resolved_sdir is not None and target == view.resolved_sdir / "0"
    ))


def _apply_edit_callbacks(view: InfoViewState, target: Path) -> dict[str, object] | None:
    view.any_edited = True
    is_bundle = _is_bundle_target(view, target)
    if is_bundle and view.kind != "START SESSION":
        fn_refresh = globals().get("refresh_bundle_meta")
        if callable(fn_refresh):
            fn_refresh(target)
        return None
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
    elif is_bundle:
        fn_refresh = globals().get("refresh_bundle_meta")
        if callable(fn_refresh):
            fn_refresh(target)
    return None


def _artifact_backup_path(target: Path) -> Path:
    if target.name.startswith("block.") and not target.name.startswith("block.orig."):
        return _orig_backup_path(target)
    return _orig_file_backup_path(target)


def _edit_artifact(view: InfoViewState, target: Path) -> dict[str, object] | None:
    if not target.is_file():
        return None
    try:
        before_clean_bytes: bytes | None = target.read_bytes()
    except OSError:
        before_clean_bytes = None
    orig_p = _artifact_backup_path(target)
    raw_bundle = (view.resolved_sdir / "0.raw") if (_is_bundle_target(view, target) and view.resolved_sdir is not None) else None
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
        with _ExternalEditorScreen(view.tty_w):
            open_script_in_editor(edit_path, view.tty_r, view.tty_w)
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
    is_bundle = _is_bundle_target(view, target)
    with _ExternalEditorScreen(view.tty_w):
        if view.kind == "END STEP" and not is_bundle:
            changed = edit_step_prompt(target, view.tty_r, view.tty_w)
        else:
            note_txt = _prompt_append_text(view.tty_r, view.tty_w)
            changed = append_note_to_file(target, note_txt, as_prompt=is_bundle)
    return _apply_edit_callbacks(view, target) if changed else None


def _open_meta(view: InfoViewState, target: Path | None) -> None:
    if target is None or not target.is_file():
        return
    with _ExternalEditorScreen(view.tty_w):
        open_script_in_editor(target, view.tty_r, view.tty_w)


def _edit_artifact_inline(view: InfoViewState, target: Path) -> dict[str, object] | None:
    if not target.is_file():
        return None
    try:
        before = target.read_bytes()
    except OSError:
        return _edit_artifact(view, target)
    orig_p = _artifact_backup_path(target)
    created: list[bool] = []

    def before_write() -> None:
        if not created and not orig_p.exists():
            _write_orig_backup_once(orig_p, before)
            created.append(True)

    title = f"EDIT · {view.label} · {_shorten_home_path(target)}"
    if run_inline_editor(target, view.tty_r, view.tty_w, title=title, before_write=before_write) is None:
        return _edit_artifact(view, target)
    try:
        after: bytes | None = target.read_bytes()
    except OSError:
        after = None
    if after is None or after == before:
        if created:
            orig_p.unlink(missing_ok=True)
        return None
    return _apply_edit_callbacks(view, target)


def _edit_step_prompt_inline(view: InfoViewState, prompt_path: Path) -> bool:
    """Create or edit <step>/prompt.md in the built-in editor (external without a raw TTY); empty drops it."""
    before = prompt_path.read_bytes() if prompt_path.is_file() else None
    if before is None:
        write_private(prompt_path, "", overwrite=False)
    title = f"PROMPT · {view.label} · {_shorten_home_path(prompt_path)}"
    if run_inline_editor(prompt_path, view.tty_r, view.tty_w, title=title) is None:
        with _ExternalEditorScreen(view.tty_w):
            open_script_in_editor(prompt_path, view.tty_r, view.tty_w)
    after = _read_bytes(prompt_path)
    if not after.strip():
        prompt_path.unlink(missing_ok=True)
        changed = before is not None
    else:
        changed = after != before
    if changed:
        view.any_edited = True
    return changed


def _edit_for_key(view: InfoViewState, target: Path, key: str) -> dict[str, object] | None:
    """Open Prompt (prompt.md) in the built-in editor on e; everything else and E use the external editor."""
    if key == "edit" and target.name == STEP_PROMPT_FILE:
        return _edit_artifact_inline(view, target)
    return _edit_artifact(view, target)
