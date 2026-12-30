# Fullscreen card chain: the ordered session cards (Step 0, Step #: Input, Step #: Output) shown one at a time
# under a tab strip, their panels and hotkeys, content-fitted panel rows (empty panels collapse), the g target
# parser, and step card rendering.
RIBBON_BUNDLE = "bundle"
RIBBON_INPUT = "input"
RIBBON_OUTPUT = "output"
RIBBON_ROLE_NAMES = {RIBBON_BUNDLE: "", RIBBON_INPUT: "Input", RIBBON_OUTPUT: "Output"}
RIBBON_PANELS = {
    RIBBON_BUNDLE: (("Bundle", "b"), ("Log", "l"), ("Prompt", "p")),
    RIBBON_INPUT: (("Reasoning", "r"), ("Script", "s"), ("Log", "l")),
    RIBBON_OUTPUT: (("Result", "r"), ("Log", "l"), ("Prompt", "p")),
}
RIBBON_GROW_PANELS = frozenset({"Reasoning", "Log", "Prompt"})
# ribbon panel -> (step section panel, column of a two-column panel, section title prefix it replaces)
RIBBON_STEP_PANELS = {
    RIBBON_BUNDLE: {
        "Bundle": (PARTS_PANEL, 0, "Bundle"),
        "Log": (BUNDLE_LOG, 0, BUNDLE_LOG),
        "Prompt": ("Prompt", 0, "Prompt"),
    },
    RIBBON_INPUT: {
        "Reasoning": ("Reasoning", 0, "Reasoning"),
        "Script": (PARTS_PANEL, 0, "Input"),
        "Log": (INPUT_LOG, 0, INPUT_LOG),
    },
    RIBBON_OUTPUT: {
        "Result": (PARTS_PANEL, 1, "Output"),
        "Log": (OUTPUT_LOG, 0, OUTPUT_LOG),
        "Prompt": ("Prompt", 0, "Prompt"),
    },
}
RIBBON_PARTS_COL = {RIBBON_BUNDLE: 0, RIBBON_INPUT: 0, RIBBON_OUTPUT: 1}
RIBBON_LOGS = {RIBBON_BUNDLE: BUNDLE_LOG, RIBBON_INPUT: INPUT_LOG, RIBBON_OUTPUT: OUTPUT_LOG}


def ribbon_panel_label(name: str) -> str:
    """Panel title with its hotkey: Result -> r(esult), Log -> l(og)."""
    return f"{name[0].lower()}({name[1:].lower()})"


def ribbon_panel_key(role: str, hotkey: str) -> str | None:
    """Ribbon panel of a card role selected by its single-letter hotkey."""
    return next((name for name, key in RIBBON_PANELS[role] if key == hotkey), None)


def ribbon_cards(sdir: Path | None, head: str, *, head_output: bool) -> list[tuple[str, str]]:
    """Ordered (label, role) session cards: Step 0, then each step's Input and, once it has output, Output."""
    labels = session_history_labels(sdir) if sdir is not None else []
    if head and head not in labels:
        labels.append(head)
    cards: list[tuple[str, str]] = []
    for label in labels:
        step = label.split("/", 1)[1]
        if step == "0":
            cards.append((label, RIBBON_BUNDLE))
            continue
        cards.append((label, RIBBON_INPUT))
        has_out = sdir is not None and (_step_dir(sdir, step) / "out").is_file()
        if has_out or (label == head and head_output):
            cards.append((label, RIBBON_OUTPUT))
    return cards


def ribbon_focus_panel(role: str, focus: str, sub: int) -> str:
    """Ribbon panel shown focused for a step PanelState focus (panel name plus Script column) in a card role."""
    for name, (panel, col, _) in RIBBON_STEP_PANELS.get(role, {}).items():
        if panel == focus and (panel != PARTS_PANEL or col == sub):
            return name
    return ""


def ribbon_panel_rows(role: str, wants: dict[str, int], empty: frozenset[str], total: int) -> dict[str, int]:
    """Body rows per panel of one card: content-fitted, empty panels collapsed to 0.

    Input collapses an empty Reasoning, or an empty Script with its empty Log (Reasoning then fills the card);
    Output collapses an empty Result together with an empty Log (Prompt fills the card).
    """
    names = [name for name, _ in RIBBON_PANELS[role]]
    collapsed: set[str] = set()
    if role == RIBBON_INPUT:
        if "Script" in empty:
            collapsed |= {"Script"} | ({"Log"} & empty)
        elif "Reasoning" in empty:
            collapsed.add("Reasoning")
    elif role == RIBBON_OUTPUT and {"Result", "Log"} <= empty:
        collapsed |= {"Result", "Log"}
    specs = [
        (name, 0, 0) if name in collapsed else (name, max(1, wants.get(name, 1)), 1, name in RIBBON_GROW_PANELS)
        for name in names
    ]
    return allocate_section_rows(total, specs)


def step_card_empty(role: str, by_name: dict[str, dict[str, object]], *, not_run: bool) -> frozenset[str]:
    """Panels of a step card without content (a NOT RUN Output has no result)."""
    empty = set()
    for name, (panel, col, _) in RIBBON_STEP_PANELS[role].items():
        subs = by_name[panel]["subs"] if panel in by_name else []
        sec = subs[col] if col < len(subs) else {}
        is_empty = bool(sec.get("full_empty", sec.get("empty", True)))
        if is_empty or (not_run and name in ("Result", "Log")):
            empty.add(name)
    return frozenset(empty)


def step_table_columns(
    by_name: dict[str, dict[str, object]], state: PanelState, width: int, *, active_col: int | None
) -> tuple[list[list[str]], tuple[int | tuple[int, int] | None, int | tuple[int, int] | None]]:
    """Input and Output operation tables of a step with the part cursor marked and both column row spans returned."""
    panel = by_name[PARTS_PANEL]
    columns = [[str(ln) for ln in sec["lines"]] for sec in panel["subs"]]
    sub = active_col if active_col is not None else state.sub_index(panel)
    follow = active_col is not None or any(m in PART_LOG_MODES for m in state.log_view.values())
    row, peer = _mark_parts(columns, sub, state, (width, width), active=active_col == sub, follow=follow)
    return columns, ((peer, row) if sub == 1 else (row, peer))


def render_step_card(
    role: str,
    title: str,
    by_name: dict[str, dict[str, object]],
    state: PanelState,
    columns: list[list[str]],
    sel: int | tuple[int | tuple[int, int] | None, int | tuple[int, int] | None] | None,
    width: int,
    height: int,
    *,
    active: bool,
    empty: frozenset[str] = frozenset(),
    hits: HitMap | None = None,
    origin: tuple[int, int] = (0, 0),
) -> list[str]:
    """One Step 0, Input, or Output card of exactly height rows: content-fitted panels.

    With hits, each panel records a ("panel", name, parts) target whose parts give the part cursor of every
    visible body row of a Parts table (None for rows outside a part).
    """
    inner = max(1, width - 4)
    sub = state.sub_index(by_name[PARTS_PANEL])
    focus = ribbon_focus_panel(role, state.focus, sub) if active else None
    plan: list[tuple[str, str, str, list[str], int | tuple[int, int] | None, int | None]] = []
    wants: dict[str, int] = {}
    for name, (panel, col, prefix) in RIBBON_STEP_PANELS[role].items():
        if panel == PARTS_PANEL:
            sec = by_name[PARTS_PANEL]["subs"][col]
            key, lines, wrap_w = (PARTS_PANEL if col == 0 else "Output"), columns[col], None
            if isinstance(sel, tuple):
                row_sel = sel[col] if col < len(sel) else None
            else:
                row_sel = sel if sub == col else None
            wants[name] = max(1, len(lines))
        else:
            sec = by_name[panel]["subs"][0]
            key, lines, row_sel = panel, sec["lines"], None
            wrap_w = inner
            want_src = sec.get("want_lines") if isinstance(sec.get("want_lines"), list) else lines
            wants[name] = len(_wrapped_rows(state, (f"want:{key}", 0), want_src, wrap_w))
        sec_title = str(sec["title"])
        if sec_title.startswith(prefix):
            sec_title = sec_title[len(prefix):]
        plan.append((name, key, ribbon_panel_label(name) + sec_title, lines, row_sel, wrap_w))
    body = max(0, height - 2 - len(plan))
    rows = ribbon_panel_rows(role, wants, empty, body)
    sections = [
        _card_section(state, key, ttl, lines, rows[name], active=focus == name, sel=row_sel, wrap_w=wrap_w)
        for name, key, ttl, lines, row_sel, wrap_w in plan
    ]
    if hits is not None:
        for sec, (name, key, _, lines, _, _) in zip(sections, plan):
            is_parts = RIBBON_STEP_PANELS[role][name][0] == PARTS_PANEL
            parts_at = _part_cursor_rows(lines, state.scroll.get(key, 0), int(sec["height"])) if is_parts else ()
            sec["target"] = ("panel", name, parts_at)
    return render_card(title, sections, width, height, active=active, hits=hits, origin=origin)


def _part_cursor_rows(lines: list[str], top: int, height: int) -> tuple[int | None, ...]:
    """Part cursor (1-based) of each body row shown from top, or None above the first part or past the end."""
    starts = [start for _, start in _find_selectable_part_rows(lines)]
    out: list[int | None] = []
    pos = 0
    for idx in range(top, top + height):
        while pos < len(starts) and starts[pos] <= idx:
            pos += 1
        out.append(pos if pos > 0 and idx < len(lines) else None)
    return tuple(out)


RIBBON_WHEEL_LINES = 3


def ribbon_mouse_keys(
    rib: RibbonState,
    cards: list[tuple[str, str]],
    state: PanelState,
    role: str,
    hits: HitMap,
    ev: MouseEvent,
    clicks: ClickTracker,
    now: float | None = None,
) -> list[str]:
    """Apply one mouse report through the frame's hit map; returns keys for the card loop to replay.

    The wheel moves the focused panel with Up/Down keys (the Parts cursor by one row, other panels by
    RIBBON_WHEEL_LINES) and scrolls an unfocused panel under the pointer in place. A click on the tab strip
    jumps to that card; a click on a panel focuses it and selects the clicked part row; a double click replays
    Enter, which opens the part or expands the panel.
    """
    hit = hits.at(ev.row, ev.col)
    if hit is None:
        return []
    target, dy, _ = hit
    kind = target[0] if isinstance(target, tuple) and target else None
    wheel = ev.kind in ("wheel_up", "wheel_down")
    step = "up" if ev.kind == "wheel_up" else "down"
    if kind == "full":
        if not wheel:
            return []
        return [step] * (1 if state.focus == PARTS_PANEL and state.parts > 0 else RIBBON_WHEEL_LINES)
    if kind == "tab":
        if ev.kind == "press" and ev.button == 0 and 0 <= int(target[1]) < len(cards):
            rib.anchor = cards[int(target[1])]
            state.fullscreen = state.full_return = None
        return []
    if kind != "panel" or target[1] not in RIBBON_STEP_PANELS.get(role, {}):
        return []
    name, parts_at = str(target[1]), target[2]
    panel, col, _ = RIBBON_STEP_PANELS[role][name]
    focused = ribbon_focus_panel(role, state.focus, state.subs.get(PARTS_PANEL, 0)) == name
    if wheel:
        if focused:
            return [step] * (1 if panel == PARTS_PANEL and state.parts > 0 else RIBBON_WHEEL_LINES)
        key = ("Output" if col == 1 else PARTS_PANEL) if panel == PARTS_PANEL else panel
        delta = -RIBBON_WHEEL_LINES if step == "up" else RIBBON_WHEEL_LINES
        state.scroll[key] = max(0, state.scroll.get(key, 0) + delta)
        return []
    if ev.kind != "press" or ev.button != 0:
        return []
    taps = clicks.count(ev, time.monotonic() if now is None else now)
    ribbon_select_panel(state, role, dict(RIBBON_PANELS[role])[name])
    if 0 <= dy - 1 < len(parts_at) and parts_at[dy - 1] is not None:
        state.cursor = int(parts_at[dy - 1])
    return ["enter"] if taps == 2 else []


RIBBON_FOCUSES = {
    RIBBON_BUNDLE: frozenset({PARTS_PANEL, BUNDLE_LOG, "Prompt"}),
    RIBBON_INPUT: frozenset({"Headers", "Reasoning", PARTS_PANEL, INPUT_LOG}),
    RIBBON_OUTPUT: frozenset({"Headers", PARTS_PANEL, OUTPUT_LOG, "Prompt"}),
}
RIBBON_PANEL_HOTKEYS = {"hist_bundle": "b", "reasoning": "r", "script": "s", "log": "l", "prompt": "p"}
RIBBON_HINT = "[ ] { } g: card · Tab: panel"
RIBBON_GOTO_PREFIX = "Go to: "
RIBBON_TAB_ROLES = {RIBBON_BUNDLE: "bundle", RIBBON_INPUT: "in", RIBBON_OUTPUT: "out"}
_RIBBON_GOTO_RE = re.compile(r"(\d+(?:_\d+)?)(?::?(i|in|o|out|bundle))?")


class RibbonState:
    """Card chain view state: the active card anchor, the head card, and per-card panel states and caches."""

    __slots__ = ("anchor", "head", "states", "cache")

    def __init__(self) -> None:
        self.anchor: tuple[str, str] | None = None
        self.head: tuple[str, str] | None = None
        self.states: dict[tuple[str, str] | str, PanelState] = {}
        self.cache: dict[str, tuple[tuple[object, ...], dict[str, dict[str, object]]]] = {}


def ribbon_state_for(rib: RibbonState, label: str, role: str) -> PanelState:
    """Per-card PanelState keyed by (label, role); a step's Input and Output cards share log_view and scroll."""
    st = rib.states.get((label, role))
    if st is not None:
        return st
    legacy = rib.states.get(label)
    peer_role = RIBBON_OUTPUT if role == RIBBON_INPUT else (RIBBON_INPUT if role == RIBBON_OUTPUT else None)
    peer = rib.states.get((label, peer_role)) if peer_role is not None else None
    base = peer if peer is not None else legacy
    st = PanelState()
    st.subs[PARTS_PANEL] = RIBBON_PARTS_COL[role]
    if base is not None:
        st.log_view = base.log_view
        st.scroll = base.scroll
        st.heights = base.heights
        st.wrap_cache = base.wrap_cache
        st.cursor = base.cursor
        st.parts = base.parts
        st.bundle_mode = base.bundle_mode
    rib.states[(label, role)] = st
    rib.states.setdefault(label, st)
    return st


def _sync_step_cursor(rib: RibbonState, label: str, cursor: int, parts: int | None = None) -> None:
    for role in (RIBBON_BUNDLE, RIBBON_INPUT, RIBBON_OUTPUT):
        peer = rib.states.get((label, role))
        if peer is not None:
            peer.cursor = cursor
            if parts is not None:
                peer.parts = parts
    legacy = rib.states.get(label)
    if legacy is not None:
        legacy.cursor = cursor
        if parts is not None:
            legacy.parts = parts


def _sync_step_part_logs(rib: RibbonState, label: str, role: str, *, part_mode: bool) -> None:
    st = ribbon_state_for(rib, label, role)
    _sync_step_cursor(rib, label, st.cursor, st.parts)
    panels = (BUNDLE_LOG,) if role == RIBBON_BUNDLE else (INPUT_LOG, OUTPUT_LOG)
    for panel in panels:
        if part_mode:
            _set_log_part(st, panel)
        else:
            _set_log_view(st, LOG_PANELS[panel][0], tail=False)


def ribbon_head_role(view: InfoViewState) -> str:
    """Role of the head card: Step 0 for START SESSION, Output once the step has output, else Input."""
    if view.kind == "START SESSION":
        return RIBBON_BUNDLE
    if view.kind == "START STEP":
        return RIBBON_INPUT
    return RIBBON_OUTPUT if view.out_path is not None and view.out_path.is_file() else RIBBON_INPUT


def _head_owns(view: InfoViewState, label: str, role: str) -> bool:
    """True when the view itself backs the card; the Output card of a pending START STEP (an existing result the
    candidate conflicts with) comes from history."""
    return label == view.label and not (role == RIBBON_OUTPUT and view.kind == "START STEP")


def ribbon_focus_card(rib: RibbonState, cards: list[tuple[str, str]], card: tuple[str, str]) -> None:
    """Make card the active card (the last card when it is not in the chain)."""
    rib.anchor = (card if card in cards else cards[-1]) if cards else None


def ribbon_sync(rib: RibbonState, cards: list[tuple[str, str]]) -> int:
    """Active card index after a resize or chain change: the anchor, else the first card of its step, else the last."""
    if not cards:
        rib.anchor = None
        return 0
    if rib.anchor not in cards:
        same = [card for card in cards if rib.anchor is not None and card[0] == rib.anchor[0]]
        rib.anchor = same[0] if same else cards[-1]
    return cards.index(rib.anchor)


def ribbon_nav(rib: RibbonState, cards: list[tuple[str, str]], key: str) -> bool:
    """Card keys: [ / ] move to the neighbor (stopping at an end), { / Home and } / End jump to the first or last."""
    if not cards:
        return False
    idx = ribbon_sync(rib, cards)
    last = len(cards) - 1
    targets = {
        "hist_prev": max(0, idx - 1), "hist_next": min(last, idx + 1),
        "hist_first": 0, "home": 0, "hist_last": last, "end": last,
    }
    if key not in targets:
        return False
    rib.anchor = cards[targets[key]]
    return True


def ribbon_goto_index(cards: list[tuple[str, str]], target: str) -> int | None:
    """Card index of a g target: 0 (Step 0), 3 (Input of step 3), 3o (its Output), 2_1 (a fix step); None if unknown.

    Tab strip spellings (0:bundle, 3:in, 3:out) are accepted as well.
    """
    m = _RIBBON_GOTO_RE.fullmatch(target.strip().lower())
    if m is None:
        return None
    step, suffix = m.group(1), m.group(2) or ""
    if step == "0":
        role = RIBBON_BUNDLE if suffix in ("", "bundle") else None
    elif suffix == "bundle":
        role = None
    else:
        role = RIBBON_OUTPUT if suffix.startswith("o") else RIBBON_INPUT
    matches = (
        idx for idx, (label, card_role) in enumerate(cards) if (label.split("/", 1)[-1], card_role) == (step, role)
    )
    return next(matches, None)


def ribbon_tabs(cards: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Tab strip entries (text, group) of the card chain: 0:bundle, then <step>:in / <step>:out grouped by step."""
    tabs: list[tuple[str, str]] = []
    for label, role in cards:
        step = label.split("/", 1)[-1]
        tabs.append((f"{step}:{RIBBON_TAB_ROLES[role]}", step))
    return tabs


def ribbon_cycle_panel(state: PanelState, role: str, delta: int) -> None:
    """Tab / Shift+Tab: focus the next or previous panel of a card role, wrapping around."""
    panels = RIBBON_PANELS[role]
    names = [name for name, _ in panels]
    cur = ribbon_focus_panel(role, state.focus, state.subs.get(PARTS_PANEL, 0))
    idx = names.index(cur) if cur in names else (-1 if delta > 0 else 0)
    ribbon_select_panel(state, role, panels[(idx + delta) % len(panels)][1])


def ribbon_select_panel(state: PanelState, role: str, hotkey: str) -> bool:
    """Focus the panel of a card role by its hotkey; the focused panel's own hotkey is a no-op (still True)."""
    name = ribbon_panel_key(role, hotkey)
    if name is None or name not in RIBBON_STEP_PANELS.get(role, {}):
        return False
    if ribbon_focus_panel(role, state.focus, state.subs.get(PARTS_PANEL, 0)) == name:
        return True
    panel, col, _ = RIBBON_STEP_PANELS[role][name]
    state.focus = panel
    if panel == PARTS_PANEL:
        state.subs[PARTS_PANEL] = col
    return True


def ribbon_history_panels(view: InfoViewState, rib: RibbonState, label: str, width: int) -> dict[str, dict[str, object]]:
    """Panels of a non-head step card, rebuilt only when its files, Log tabs, part cursor, or the width change."""
    state = ribbon_state_for(rib, label, RIBBON_INPUT)
    sdir = view.resolved_sdir
    kw = history_view_kwargs(sdir, label) if sdir is not None else {"title_kind": "START STEP"}
    out_p = kw.get("out_path") if isinstance(kw.get("out_path"), Path) else None
    script_p = kw.get("script_path") if isinstance(kw.get("script_path"), Path) else None
    info = _existing_step_info(out_p)
    part_panels = {p for p, m in state.log_view.items() if m in PART_LOG_MODES}
    views = {p: (LOG_PANELS[p][0] if m in PART_LOG_MODES else m) for p, m in state.log_view.items()}
    step_d = _step_dir(sdir, label.split("/", 1)[1]) if sdir is not None and "/" in label else None
    key = (
        width, _use_color(), tuple(sorted(state.log_view.items())),
        state.cursor if part_panels else None, _dir_sig(step_d),
    )
    hit = rib.cache.get(label)
    if hit is not None and hit[0] == key:
        return hit[1]
    sections = build_step_sections(
        kind=str(info.get("title_kind") or kw["title_kind"]), label=label, cols=width, sdir=sdir,
        out_path=out_p, script_path=script_p, rc=info.get("rc"), duration_s=info.get("duration_s"),
        op_timings=info.get("op_timings"), failed_step=info.get("failed_step"),
        summary=None, findings=None, note="", sandbox_mode=view.sandbox_mode, extra_lines=None, edited=None,
        log_view=views,
    )
    if part_panels:
        hist_view = InfoViewState(
            kind=str(info.get("title_kind") or kw["title_kind"]), label=label, tty_r=view.tty_r, tty_w=view.tty_w,
            resolved_sdir=sdir, out_path=out_p, script_path=script_p, edit_target=out_p or script_p,
            rc=info.get("rc"), duration_s=info.get("duration_s"), op_timings=info.get("op_timings"),
            failed_step=info.get("failed_step"), sandbox_mode=view.sandbox_mode, extra_lines=None,
            allow_copy=False, on_edit_callback=None, any_edited=False, cur_summary=None, cur_findings=None,
            cur_note="", cur_edited=None,
        )
        sections = [
            {
                **part_log_section(hist_view, state, script_p, str(s["name"])),
                "want_lines": s.get("want_lines", s["lines"]),
                "full_empty": s.get("full_empty", s.get("empty", True)),
            }
            if s["name"] in part_panels else s
            for s in sections
        ]
    by_name = {str(p["name"]): p for p in step_panels(sections)}
    rib.cache[label] = (key, by_name)
    return by_name


def bundle_card_panels(sdir: Path | None, label: str, state: PanelState, width: int) -> dict[str, dict[str, object]]:
    """Step 0 panels: the bundle parts table, its Log (Bundle / Part tab), and the root user Prompt fragment."""
    bundle = sdir / "0" if sdir is not None else None
    data = _read_bytes(bundle)
    edit = bundle if bundle is not None and bundle.is_file() else None
    table: list[str] = []
    b_mode = state.bundle_mode
    if edit is not None:
        _, table = _collect_info_report(
            title_kind="START SESSION", label=label, max_content_w=width, sdir=sdir, out_path=bundle,
            bundle_mode=b_mode, scopes=True,
        )
    mode = state.log_view.get(BUNDLE_LOG, LOG_PANELS[BUNDLE_LOG][0])
    part = state.cursor if mode in PART_LOG_MODES else None
    log_lines, log_data = bundle_log_source(sdir, bundle, part, mode=b_mode)
    full_lines = [f"  {ln}" for ln in data.decode("utf-8", errors="replace").splitlines()] or ["  (empty bundle)"]
    part_badge = ""
    if part is not None:
        row_info = bundle_row_part(sdir, bundle, part, mode=b_mode)
        row_obj = row_info.get("row")
        details = str(row_info.get("details") or "")
        if details:
            log_lines = [f"{_KEY_COLOR}{details}{_ANSI_RESET}" if _use_color() else details, "", *log_lines]
        num_lbl = str(row_obj.get("num_str") or part) if isinstance(row_obj, dict) else str(part)
        part_badge = f" · #{num_lbl}"
    log_title = _log_tabs_title(BUNDLE_LOG, mode, log_data) + part_badge
    prompt = bundle_prompt_lines(sdir, bundle)
    sections = {
        PARTS_PANEL: ("script", {
            "title": "Bundle", "lines": table or ["  (no bundle parts)"], "edit": edit, "empty": not data,
            "stats": (_stats_text(data) or "") if data else "",
        }),
        BUNDLE_LOG: ("bundle_log", {
            "title": log_title, "lines": [f"  {ln}" for ln in log_lines] or ["  (empty bundle)"], "edit": edit,
            "empty": not log_data, "want_lines": full_lines, "full_empty": not data,
        }),
        "Prompt": ("prompt_panel", {
            "title": "Prompt", "lines": [f"  {ln}" for ln in prompt] or ["  (empty · e: append a prompt)"],
            "edit": None, "empty": not prompt,
        }),
    }
    return {
        name: {"name": name, "key": key, "subs": [{"name": name, "full": None, **sec}]}
        for name, (key, sec) in sections.items()
    }


def ribbon_bundle_panels(view: InfoViewState, rib: RibbonState, label: str, width: int) -> dict[str, dict[str, object]]:
    """Step 0 card panels, rebuilt only when the bundle files, its Log tab or part, or the width change."""
    state = ribbon_state_for(rib, label, RIBBON_BUNDLE)
    sdir = view.resolved_sdir
    mode = state.log_view.get(BUNDLE_LOG, LOG_PANELS[BUNDLE_LOG][0])
    files = (sdir / "0", sdir / "meta.json", _orig_file_backup_path(sdir / "0")) if sdir is not None else ()
    key = (width, _use_color(), state.bundle_mode, mode, state.cursor if mode in PART_LOG_MODES else None,
           tuple(_stat_sig(f) for f in files))
    hit = rib.cache.get(label)
    if hit is not None and hit[0] == key:
        return hit[1]
    by_name = bundle_card_panels(sdir, label, state, width)
    rib.cache[label] = (key, by_name)
    return by_name


def ribbon_card_panels(
    view: InfoViewState, rib: RibbonState, label: str, role: str, width: int, head_by_name: dict[str, dict[str, object]]
) -> dict[str, dict[str, object]]:
    """Panels of one card: Step 0 from the bundle, the head step from the view, other steps from history."""
    if role == RIBBON_BUNDLE:
        return ribbon_bundle_panels(view, rib, label, width)
    if _head_owns(view, label, role):
        return head_by_name
    return ribbon_history_panels(view, rib, label, width)


def ribbon_card_status(view: InfoViewState, label: str, role: str) -> str:
    """Card header status of an Output card: the recorded outcome."""
    sdir = view.resolved_sdir
    if role != RIBBON_OUTPUT or sdir is None:
        return ""
    if label == view.label and view.kind in ("END STEP", "NOT RUN") and view.rc is not None:
        outcome = "not-run" if view.kind == "NOT RUN" else ("ok" if view.rc == 0 else "failed")
        if outcome == "failed" and _step_outcome(sdir, label.split("/", 1)[1])["outcome"] == "interrupted":
            outcome = "interrupted"
        return format_step_status(outcome, view.rc, None if outcome == "not-run" else view.duration_s)
    return _step_status(sdir, label.split("/", 1)[1])


def session_panel_fields(view: InfoViewState, *, edited: bool, context: str) -> tuple[list[str], list[str]]:
    """Session Panel identity (session, Workdir, preamble headers) and telemetry (edited, sandbox, context) pills."""
    sdir = view.resolved_sdir
    items = parse_bundle_header_items(sdir, include_transport=False) if sdir is not None else []
    heads = {k.lower(): v for k, v in items}
    identity = [pill_text(sdir.name if sdir is not None else view.label.split("/", 1)[0], "accent")]
    if heads.get("workdir"):
        identity.append(pill_text(_shorten_home_path(Path(heads["workdir"]))))
    identity.extend(pill_text(f"{k}: {v}") for k, v in items if v and k.lower() not in _TOP_BAR_SKIP_KEYS)
    telemetry: list[str] = []
    if edited:
        telemetry.append(pill_text("edited", "warn"))
    telemetry.append(pill_text(f"sandbox:{view.sandbox_mode or heads.get('sandbox') or 'off'}", "pill"))
    if context:
        telemetry.append(pill_text(context, "pill"))
    return identity, telemetry


def render_ribbon(
    view: InfoViewState,
    rib: RibbonState,
    cards: list[tuple[str, str]],
    active_idx: int,
    head_by_name: dict[str, dict[str, object]],
    width: int,
    height: int,
    content_w: int,
    *,
    hits: HitMap | None = None,
    origin_row: int = 0,
) -> list[str]:
    """The active card of the chain, width columns by height rows, recording panel targets into hits."""
    label, role = cards[active_idx]
    st = ribbon_state_for(rib, label, role)
    by_name = ribbon_card_panels(view, rib, label, role, content_w, head_by_name)
    act_col = RIBBON_PARTS_COL[role] if st.focus == PARTS_PANEL else None
    columns, sel = step_table_columns(by_name, st, max(1, width - 4), active_col=act_col)
    _sync_step_cursor(rib, label, st.cursor, st.parts)
    sdir = view.resolved_sdir
    completed = sdir is not None and is_session_completed(sdir)
    status = ribbon_card_status(view, label, role)
    stats = str(by_name[PARTS_PANEL]["subs"][RIBBON_PARTS_COL[role]].get("stats") or "")
    mark = ("DONE" if completed else "LATEST") if active_idx == len(cards) - 1 else ""
    title = ribbon_card_title(1, label.split("/", 1)[1], RIBBON_ROLE_NAMES[role],
                              " · ".join(p for p in (status, stats) if p), mark)
    empty = step_card_empty(role, by_name, not_run=status == "not-run")
    return render_step_card(
        role, title, by_name, st, columns, sel, width, height, active=True, empty=empty,
        hits=hits, origin=(origin_row, 0),
    )


def ribbon_footer_tail(
    view: InfoViewState, state: PanelState, actions: list[tuple[str, str]], parts_on: bool,
    *, role: str = "",
) -> list[str]:
    """Ribbon footer hints, most important first since the footer is truncated to the terminal width."""
    tail: list[str] = []
    if parts_on:
        tail.extend([f"Part {state.cursor}/{state.parts}", "Up/Down: select part", "Enter: open part", "f: expand"])
    elif state.focus in LOG_PANELS:
        tail.extend([LOG_VIEW_HINT, "f/Enter: expand"])
    elif state.focus in FULLSCREEN_PANELS:
        tail.append("f/Enter: expand")
    if role == RIBBON_BUNDLE:
        tail.append(BUNDLE_ORDER_HINT)
    tail.append("q: quit")
    tail.append(RIBBON_HINT)
    tail.extend(hint for hint, _ in actions)
    return tail


def _card_view(view: InfoViewState, label: str, role: str) -> InfoViewState:
    """Scoped InfoViewState for opening part/operation viewers or editing artifacts on any ribbon card."""
    if role != RIBBON_BUNDLE and _head_owns(view, label, role):
        return view
    sdir = view.resolved_sdir
    if role == RIBBON_BUNDLE:
        b0 = sdir / "0" if sdir is not None else view.out_path
        return InfoViewState(
            kind="START SESSION", label=label, tty_r=view.tty_r, tty_w=view.tty_w, resolved_sdir=sdir,
            out_path=b0, script_path=None, edit_target=b0, rc=None, duration_s=None, op_timings=None,
            failed_step=None, sandbox_mode=view.sandbox_mode, extra_lines=None, allow_copy=True,
            on_edit_callback=None, any_edited=view.any_edited, cur_summary=None, cur_findings=None,
            cur_note="", cur_edited=None,
        )
    kw = history_view_kwargs(sdir, label) if sdir is not None else {"title_kind": "START STEP"}
    out_p = kw.get("out_path") if isinstance(kw.get("out_path"), Path) else None
    script_p = kw.get("script_path") if isinstance(kw.get("script_path"), Path) else None
    info = _existing_step_info(out_p)
    return InfoViewState(
        kind=str(info.get("title_kind") or kw["title_kind"]), label=label, tty_r=view.tty_r, tty_w=view.tty_w,
        resolved_sdir=sdir, out_path=out_p, script_path=script_p, edit_target=out_p or script_p,
        rc=info.get("rc"), duration_s=info.get("duration_s"), op_timings=info.get("op_timings"),
        failed_step=info.get("failed_step"), sandbox_mode=view.sandbox_mode, extra_lines=None,
        allow_copy=out_p is not None, on_edit_callback=None, any_edited=view.any_edited, cur_summary=None,
        cur_findings=None, cur_note="", cur_edited=None,
    )


def _run_sections(view: InfoViewState, focus: str | None) -> dict[str, object]:
    """Fullscreen card chain loop: one card under a tab strip, read-only apart from external editor handoffs."""
    if view.kind == "START SESSION":
        view.label = f"{view.label.split('/', 1)[0]}/0"
    rib = RibbonState()
    head_state = ribbon_state_for(rib, view.label, ribbon_head_role(view))
    focus_card = view.focus_card
    view.focus_card = None
    search = PagerSearch()
    first = True
    panel_sig: tuple[object, ...] | None = None
    context = ""
    is_edited = False
    sections_key: tuple[object, ...] | None = None
    cached_sections: list[dict[str, object]] = []
    toast_key: object = None
    toast_until: float | None = None
    last_parts_focus: object = "init"
    clicks = ClickTracker()
    replay: list[str] = []
    if view.status is None:
        view.status = []
    while True:
        cols, rows = _term_size()
        head_role = ribbon_head_role(view)
        head_state = ribbon_state_for(rib, view.label, head_role)
        cards = ribbon_cards(view.resolved_sdir, view.label, head_output=head_role == RIBBON_OUTPUT)
        if (view.label, head_role) != rib.head:
            rib.head = (view.label, head_role)
            target_card = rib.head
            if focus_card is not None:
                matches = [c for c in cards if c[0] == focus_card]
                if matches:
                    target_card = matches[-1]
                focus_card = None
            ribbon_focus_card(rib, cards, target_card)
        active_idx = ribbon_sync(rib, cards)
        act_label, act_role = cards[active_idx]
        is_head_label = act_label == view.label
        state = ribbon_state_for(rib, act_label, act_role)
        if state.focus not in RIBBON_FOCUSES[act_role]:
            state.focus, state.fullscreen = PARTS_PANEL, None
        if state.focus == PARTS_PANEL:
            state.subs[PARTS_PANEL] = RIBBON_PARTS_COL[act_role]
        parts_focus = state.focus == PARTS_PANEL
        if parts_focus != last_parts_focus:
            if parts_focus and last_parts_focus != "init":
                _sync_step_part_logs(rib, act_label, act_role, part_mode=True)
            last_parts_focus = parts_focus
        content_w = cols if state.fullscreen is not None else max(20, cols - 4)
        is_session = view.kind == "START SESSION"
        script_now = None if is_session else _resolve_info_step_script(
            view.label, view.resolved_sdir, view.script_path, view.out_path
        )
        key_now = None if is_session else _sections_key(view, head_state, script_now, content_w)
        if key_now != sections_key:
            sections_key = key_now
            cached_sections = _build_view_sections(view, head_state, script_now, content_w)
        head_list = step_panels(list(cached_sections))
        if focus is not None:
            _focus_from_section(head_state, head_list, focus)
            focus = None
            for role in (RIBBON_INPUT, RIBBON_OUTPUT):
                if head_state.focus in RIBBON_FOCUSES[role] - {"Headers"} and (view.label, role) in cards:
                    role_st = ribbon_state_for(rib, view.label, role)
                    role_st.focus = head_state.focus
                    role_st.fullscreen = head_state.fullscreen
                    role_st.subs.update(head_state.subs)
                    rib.anchor = (view.label, role)
                    active_idx = ribbon_sync(rib, cards)
                    act_label, act_role = cards[active_idx]
                    is_head_label = act_label == view.label
                    state = role_st
                    break
        head_by_name = {str(p["name"]): p for p in head_list}
        by_name = dict(ribbon_card_panels(view, rib, act_label, act_role, content_w, head_by_name))
        cur_sec = by_name[state.focus]["subs"][state.sub_index(by_name[state.focus])] if state.focus in by_name else None
        sec_name = str(cur_sec["name"]) if cur_sec is not None else None
        sec_edit = cur_sec.get("edit") if cur_sec is not None else None
        sdir_now = view.resolved_sdir
        if act_role == RIBBON_BUNDLE:
            cand_target = sdir_now / "0" if sdir_now is not None else view.edit_target
            cand_meta = sdir_now / "meta.json" if sdir_now is not None else None
        elif _head_owns(view, act_label, act_role):
            cand_target = view.edit_target
            cand_meta = _info_meta_path(view.kind, sdir_now, script_now, view.out_path)
        else:
            step_stem = act_label.split("/", 1)[1] if "/" in act_label else ""
            act_sdir = _step_dir(sdir_now, step_stem) if sdir_now is not None and step_stem else None
            cand_target = (act_sdir / "out" if act_role == RIBBON_OUTPUT else _find_step_script(sdir_now, step_stem)) if (sdir_now is not None and act_sdir is not None) else None
            cand_meta = act_sdir / "meta.json" if act_sdir is not None else None
        target = cand_target if isinstance(cand_target, Path) and cand_target.is_file() else None
        edit_path = (sec_edit if sec_edit.is_file() else None) if isinstance(sec_edit, Path) else target
        if act_role == RIBBON_BUNDLE and sec_name == "Prompt":
            edit_path = None
        meta_file = cand_meta if isinstance(cand_meta, Path) and cand_meta.is_file() else None
        prompt_file = _step_prompt_file(view)
        has_prompt = prompt_file is not None and bool(_read_bytes(prompt_file).strip())
        actions = [
            item for item in _action_items(view, sec_name, edit_path, meta_file, has_prompt)
            if item[0] != HISTORY_HINT and not (item[0] == "p(rompt)" and act_role != RIBBON_OUTPUT)
        ]
        if state.focus not in by_name:
            state.focus = PARTS_PANEL
        cur = by_name[state.focus]
        if state.fullscreen is not None and (state.fullscreen != state.focus or state.fullscreen not in by_name):
            state.fullscreen = None
        if state.fullscreen is None:
            state.full_view = False
        sig = (
            view.kind, str(view.out_path), view.any_edited, view.cur_edited,
            *(_stat_sig(f) if f is not None else None for f in (prompt_file, view.out_path, script_now)),
        )
        if sig != panel_sig:
            panel_sig = sig
            context = context_usage_text(session_context_tokens(view.resolved_sdir), 0)
            is_edited = _info_title_line(
                view.kind, view.label, sdir=view.resolved_sdir, out_path=view.out_path, script_path=script_now,
                edit_target=view.edit_target, rc=view.rc, edited=view.cur_edited,
            )[2]
        hits = HitMap()
        top = session_panel_lines(*session_panel_fields(view, edited=is_edited, context=context), cols)
        top.append(tab_strip_line(ribbon_tabs(cards), active_idx, cols, hits=hits, row=len(top)))
        split_focus = len(cur["subs"]) == 2
        has_full = state.fullscreen == PARTS_PANEL and any(isinstance(s.get("full"), list) for s in cur["subs"])
        now = time.monotonic()
        st_key = (id(view.status), tuple(view.status)) if view.status else None
        if st_key != toast_key:
            toast_key, toast_until = st_key, (now + TOAST_TTL_S if st_key is not None else None)
        if toast_until is not None and now >= toast_until:
            view.status = []
            toast_key = toast_until = None
        toast_msg: tuple[str, str] | None = None
        if view.status:
            last_st = str(view.status[-1])
            t_tone = "err" if last_st.startswith("✗") else ("ok" if last_st.startswith("✓") else "info")
            toast_msg = (last_st, t_tone)
        modal_msg: tuple[str, str] | None = None
        if view.confirm is not None:
            m_tone = "err" if view.confirm[0] == "delete" else "warn"
            modal_msg = (view.confirm[1], m_tone)
        parts_on = state.focus == PARTS_PANEL and state.parts > 0
        footer_badge = toast_msg
        if state.fullscreen is None:
            body_h = max(6, rows - len(top) - LAYOUT_FOOTER_ROWS)
            body = render_ribbon(
                view, rib, cards, active_idx, head_by_name, cols, body_h, content_w, hits=hits, origin_row=len(top)
            )
            parts_on = state.focus == PARTS_PANEL and state.parts > 0
            tail = ribbon_footer_tail(view, state, actions, parts_on, role=act_role)
            ftr = footer_line(tail, cols, toast=footer_badge, modal=modal_msg)
            frame = "\033[H" + "\r\n".join(f"{ln}\033[K" for ln in [*top, *body, ftr])
            height = state.heights.get(_scroll_name(state, cur), 1)
        else:
            rule, items, sel = render_panel(cur, cols, state, active=True, wrap=True)
            parts_on = state.focus == PARTS_PANEL and state.parts > 0
            tail = ["Esc: back", *(["Enter: open part"] if parts_on else []), *([BUNDLE_ORDER_HINT] if act_role == RIBBON_BUNDLE else [])]
            if has_full:
                tail.append("Tab: parts" if state.full_view else "Tab: full")
            if split_focus:
                tail.append("Left/Right: column")
            elif state.focus in LOG_PANELS:
                tail.append(LOG_VIEW_HINT)
            tail.extend(hint for hint, _ in actions)
            frame_kw = {
                "scroll_hint": "Up/Down j/k: select part" if parts_on else "Up/Down j/k PgUp/PgDn: scroll",
                "position_label": f"Part {state.cursor}/{state.parts}" if parts_on else None,
                "always_hint": parts_on,
            }
            header = [*top, rule]
            split_h: int | None = None
            if state.fullscreen == PARTS_PANEL:
                log_name = RIBBON_LOGS[act_role]
                _, _, vp_probe = _compose_pager_frame(header, [], cols, rows, 0, tail, **frame_kw)
                log_h = max(SECTION_MIN_ROWS, min(max(3, rows // SECTION_OVERVIEW_ROW_DIVISOR), vp_probe // 2))
                split_h = max(1, vp_probe - log_h - 1)
                rule, top_rows, _ = render_panel(cur, cols, state, height=split_h, active=True, wrap=True)
                header = [*top, rule]
                log_rule, log_rows, _ = render_panel(by_name[log_name], cols, state, height=log_h, wrap=True)
                items = [*top_rows, *[""] * (split_h - len(top_rows)), log_rule, *log_rows]
                sel = None
            if split_h is not None:
                scroll = 0
            else:
                scroll = _follow_row(state.scroll.get(state.focus, 0), sel, max(1, rows - len(header) - 1), len(items))
            frame, scroll, vp_rows = _compose_pager_frame(
                header, items, cols, rows, scroll, tail, **frame_kw, search=search, toast=footer_badge, modal=modal_msg,
            )
            hits.add(len(header), 0, max(0, rows - len(header) - 1), cols, ("full",))
            if split_h is not None:
                height = split_h
            else:
                state.scroll[state.focus] = scroll
                height = vp_rows
        # Queued input (wheel bursts, key repeats, replayed keys) is applied before the next redraw.
        if first or not (replay or tty_input_pending(view.tty_r)):
            view.tty_w.write(frame)
            view.tty_w.flush()
        toast_left = max(0.05, toast_until - time.monotonic()) if toast_until is not None else None
        if replay:
            key = replay.pop(0)
        else:
            key = _read_pager_key(view.tty_r, flush=first, timeout=toast_left, quit_key="quit", mouse=True)
        first = False
        if key == "resize":
            view.tty_w.write(screen_input_on())
            continue
        if key == "tick":
            continue
        if view.confirm is not None:
            pending, view.confirm = view.confirm, None
            if key not in ("copy", "enter"):
                continue
            if pending[0] == "delete" and sec_name == "Prompt" and edit_path is not None:
                edit_path.unlink(missing_ok=True)
                view.any_edited = True
            elif pending[0] == "leave":
                return {"action": "back", "edited": view.any_edited}
            elif pending[0] == "copy":
                view.status = [copy_step_result(pending[2])]
            continue
        if isinstance(key, MouseEvent):
            replay.extend(ribbon_mouse_keys(rib, cards, state, act_role, hits, key, clicks))
            continue
        if state.fullscreen is not None and _handle_search_key(search, key, view.tty_r, view.tty_w):
            continue
        if key == "goto":
            goto_txt = (_prompt_footer_input(view.tty_r, view.tty_w, prefix=RIBBON_GOTO_PREFIX) or "").strip()
            goto_idx = ribbon_goto_index(cards, goto_txt) if goto_txt else None
            if goto_txt and goto_idx is None:
                view.status = [f"✗ Unknown card: {goto_txt}"]
            elif goto_idx is not None and goto_idx != active_idx:
                state.fullscreen = state.full_return = None
                rib.anchor = cards[goto_idx]
            continue
        act_log = RIBBON_LOGS[act_role]
        if key == "search":
            state.focus = state.focus if state.focus in FULLSCREEN_PANELS else act_log
            state.fullscreen = state.focus
            state.full_view = False
            _handle_search_key(search, key, view.tty_r, view.tty_w)
            continue
        if act_role == RIBBON_BUNDLE and key in ("output", "order"):
            old_bmode = state.bundle_mode
            new_bmode = "order" if old_bmode == "tree" else "tree"
            b0_path = sdir_now / "0" if sdir_now is not None else view.out_path
            mapped_cur = _remap_bundle_cursor(sdir_now, b0_path, state.cursor, old_bmode, new_bmode)
            state.bundle_mode = new_bmode
            _, next_rows = _info_table_rows(sdir_now, b0_path, mode=new_bmode)
            state.parts = len(next_rows)
            state.cursor = mapped_cur
            state.scroll[PARTS_PANEL] = 0
            if state.log_view.get(BUNDLE_LOG) in PART_LOG_MODES:
                state.scroll[BUNDLE_LOG] = 0
            for peer_key in ((act_label, RIBBON_BUNDLE), act_label):
                peer_st = rib.states.get(peer_key)
                if peer_st is not None:
                    peer_st.bundle_mode = new_bmode
            _sync_step_cursor(rib, act_label, state.cursor, state.parts)
            continue
        if state.fullscreen is None:
            if ribbon_nav(rib, cards, key):
                continue
            if key in ("tab", "shift_tab"):
                ribbon_cycle_panel(state, act_role, 1 if key == "tab" else -1)
                continue
            if key == "expand" and state.focus in FULLSCREEN_PANELS:
                state.fullscreen = state.focus
                continue
            if key == "esc":
                view.confirm = ("leave", LEAVE_CONFIRM)
                continue
            if key == "expand":
                continue
            if key in RIBBON_PANEL_HOTKEYS and ribbon_select_panel(state, act_role, RIBBON_PANEL_HOTKEYS[key]):
                continue
            if key == "headers" and "Headers" in by_name:
                _select_panel(state, "Headers")
                continue
        if key in HISTORY_NAV or key in ("expand", "shift_tab"):
            continue
        if parts_on and key in SCROLL_KEYS:
            tbl_h = max(1, state.heights.get(_scroll_name(state, cur), height))
            pg_step = max(1, tbl_h - 1)
            half_step = max(1, tbl_h // 2)
            nxt_cur = {
                "down": state.cursor + 1,
                "up": state.cursor - 1,
                "pgdn": state.cursor + pg_step,
                "pgup": state.cursor - pg_step,
                "half_down": state.cursor + half_step,
                "half_up": state.cursor - half_step,
                "top": 1,
                "home": 1,
                "bottom": state.parts,
                "end": state.parts,
            }[key]
            state.cursor = max(1, min(state.parts, nxt_cur))
            _sync_step_part_logs(rib, act_label, act_role, part_mode=True)
            continue
        if parts_on and key == "enter":
            cview = _card_view(view, act_label, act_role)
            if act_role == RIBBON_BUNDLE:
                state.cursor, cb = _open_part_viewer(cview, state.cursor, mode=state.bundle_mode)
            else:
                source = "output" if state.sub_index(cur) == 1 else "script"
                state.cursor, cb = _open_operation_viewer(cview, state.cursor, source)
            view.any_edited = view.any_edited or cview.any_edited
            _sync_step_cursor(rib, act_label, state.cursor, state.parts)
            rej = _reject(view, cb)
            if rej:
                return rej
            continue
        if key == "cycle_log":
            _cycle_log_tab(state, act_log, 1)
            continue
        if key in ("left", "right") and state.focus in LOG_PANELS:
            _cycle_log_tab(state, state.focus, 1 if key == "right" else -1)
            continue
        if key == "tab" and has_full:
            state.full_view = not state.full_view
            state.scroll[state.focus] = 0
            continue
        if key in ("left", "right") and split_focus and state.fullscreen is not None:
            state.subs[state.focus] = 0 if key == "left" else 1
            continue
        if key == "enter" and state.fullscreen is None and state.focus in FULLSCREEN_PANELS:
            state.fullscreen = state.focus
            continue
        if key == "delete" and sec_name == "Prompt" and edit_path is not None:
            view.confirm = ("delete", DELETE_CONFIRM)
            continue
        scroll_name = _scroll_name(state, cur)
        new_scroll = _apply_pager_scroll(key, state.scroll.get(scroll_name, 0), height)
        if new_scroll is not None:
            state.scroll[scroll_name] = new_scroll
        elif key == "edit" and act_role == RIBBON_BUNDLE and sec_name == "Prompt":
            if target is not None:
                rej = _reject(view, _prompt_artifact(view, target))
                if rej:
                    return rej
        elif key == "edit" and sec_name == "Prompt" and edit_path is None:
            if is_head_label:
                _edit_view_prompt(view)
            elif sdir_now is not None and "/" in act_label:
                act_p = _step_dir(sdir_now, act_label.split("/", 1)[1]) / STEP_PROMPT_FILE
                if act_p.parent.is_dir():
                    _edit_step_prompt_file(view, act_p)
        elif key == "edit" and edit_path is not None:
            rej = _reject(view, _edit_artifact(view, edit_path))
            if rej:
                return rej
        elif key == "meta" and meta_file is not None:
            _open_meta(view, meta_file)
        elif key == "copy":
            if act_role == RIBBON_BUNDLE and target is not None:
                clip = clipboard_command(target)
                if clip is None:
                    view.status = ["✗ No clipboard command found"]
                else:
                    copied = copy_file_to_clipboard(clip[0], target)
                    view.status = [_copied_status(target, ()) if copied else f"✗ Clipboard copy failed; run: {clip[1]}"]
            elif act_role == RIBBON_OUTPUT and target is not None:
                size = payload_stats(target)[0]
                if size > large_output_bytes():
                    view.confirm = ("copy", large_copy_prompt(size), target)
                else:
                    view.status = [copy_step_result(target)]
        elif key == "quit":
            view.confirm = ("leave", LEAVE_CONFIRM)
        elif key == "back" and state.fullscreen is None:
            return {"action": "back", "edited": view.any_edited}
        elif key in ("back", "esc") and state.fullscreen is not None:
            if state.fullscreen in LOG_PANELS and state.full_return in by_name:
                state.focus = state.fullscreen = str(state.full_return)
            else:
                state.fullscreen = None
                if state.focus == "Headers":
                    state.focus = PARTS_PANEL
            state.full_return = None
            state.full_view = False
