HISTORY_KEYS = {
    "[": "hist_prev",
    "]": "hist_next",
    "{": "hist_first",
    "}": "hist_last",
    "b": "hist_bundle",
    "bundle": "hist_bundle",
}
HISTORY_NAV = frozenset(HISTORY_KEYS.values())
HISTORY_HINT = "[ ] { } b: history"


def session_history_labels(sdir: Path) -> list[str]:
    labels = [f"{sdir.name}/0"] if (sdir / "0").is_file() else []
    steps: list[tuple[int, int, str]] = []
    if sdir.is_dir():
        for path in sdir.iterdir():
            m = re.fullmatch(r"(\d+)(?:_(\d+))?", path.name)
            if not m or not path.is_dir() or int(m.group(1)) < 1:
                continue
            if (path / "out").is_file() or _find_step_script(sdir, path.name).exists() or (path / "plan.md").is_file():
                steps.append((int(m.group(1)), int(m.group(2) or 0), path.name))
    labels.extend(f"{sdir.name}/{name}" for _, _, name in sorted(steps))
    return labels


def history_target(labels: list[str], current: str, nav: str) -> str | None:
    if not labels:
        return None
    if nav == "hist_bundle":
        target = labels[0] if labels[0].endswith("/0") else None
    elif nav == "hist_first":
        target = labels[0]
    elif nav == "hist_last":
        target = labels[-1]
    else:
        idx = labels.index(current) if current in labels else len(labels)
        new_idx = idx - 1 if nav == "hist_prev" else idx + 1
        target = labels[new_idx] if 0 <= new_idx < len(labels) else None
    return None if target == current else target


def history_view_kwargs(sdir: Path, label: str) -> dict[str, object]:
    step = label.split("/", 1)[1]
    if step == "0":
        bundle = sdir / "0"
        return {"title_kind": "START SESSION", "label": label, "sdir": sdir, "out_path": bundle, "edit_target": bundle}
    out = _step_dir(sdir, step) / "out"
    script = _find_step_script(sdir, step)
    has_out = out.is_file()
    has_script = script.exists()
    return {
        "title_kind": "END STEP" if has_out else "START STEP",
        "label": label,
        "sdir": sdir,
        "out_path": out if has_out else None,
        "script_path": script if has_script else None,
        "edit_target": out if has_out else (script if has_script else None),
    }


def _show_info_fullscreen(
    *, tty_r, tty_w, history_start: str | None = None, focus_card: str | None = None, **kwargs
) -> dict[str, object]:
    origin = str(kwargs.get("label") or "")
    sdir = kwargs.get("sdir")
    if sdir is None:
        sdir = _resolve_session_dir(origin, kwargs.get("out_path") or kwargs.get("script_path") or kwargs.get("edit_target"))
    edited = False
    reopened: dict[str, object] | None = None
    view: str | None = None
    nav = history_start
    title_kind = str(kwargs.get("title_kind") or "").strip()
    if title_kind in _RIBBON_INFO_KINDS and nav is not None:
        labels = session_history_labels(sdir) if isinstance(sdir, Path) else []
        target = history_target(labels, origin, nav)
        if target is None:
            return {"action": "back", "edited": edited}
        focus_card = target
        nav = None
    while True:
        if nav is not None:
            labels = session_history_labels(sdir) if isinstance(sdir, Path) else []
            target = history_target(labels, view or origin, nav)
            nav = None
            if target is not None:
                view = None if (target == origin and history_start is None) else target
            elif view is None and history_start is not None:
                return {"action": "back", "edited": edited}
        if view is None:
            state = _show_info_view(tty_r=tty_r, tty_w=tty_w, focus_card=focus_card, **kwargs)
        else:
            state = _show_info_view(tty_r=tty_r, tty_w=tty_w, **history_view_kwargs(sdir, view))
        edited = edited or bool(state.get("edited"))
        if state.get("reopen"):
            reopened = dict(state["reopen"])
            kwargs = reopened
            origin = str(kwargs.get("label") or origin)
        if state.get("action") == "history":
            nav = str(state.get("nav"))
            continue
        if view is not None and history_start is None:
            view = None
            continue
        return {**state, "edited": edited, **({"reopen": reopened} if reopened else {})}
