# Fullscreen card ribbon: the ordered session cards (Step 0, Step #: Input, Step #: Output), their panels and
# hotkeys, content-fitted panel rows (empty panels collapse, f/F zoom), and step card rendering.
RIBBON_BUNDLE = "bundle"
RIBBON_INPUT = "input"
RIBBON_OUTPUT = "output"
RIBBON_ROLE_NAMES = {RIBBON_BUNDLE: "", RIBBON_INPUT: "Input", RIBBON_OUTPUT: "Output"}
RIBBON_PANELS = {
    RIBBON_BUNDLE: (("Bundle", "b"), ("Log", "l"), ("Prompt", "p"), ("Actions", "a")),
    RIBBON_INPUT: (("Reasoning", "r"), ("Script", "s"), ("Log", "l"), ("Actions", "a")),
    RIBBON_OUTPUT: (("Result", "r"), ("Log", "l"), ("Prompt", "p"), ("Actions", "a")),
}
RIBBON_PAIRED_PANELS = frozenset({"Bundle", "Script", "Result"})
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
RIBBON_NO_ACTIONS = "(no actions for this card)"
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
    return "Actions"


def ribbon_panel_rows(
    role: str, wants: dict[str, int], empty: frozenset[str], actions_rows: int, total: int, *, zoom: str | None = None
) -> dict[str, int]:
    """Body rows per panel of one card: content-fitted, empty panels collapsed to 0, Actions fixed.

    Input collapses an empty Reasoning, or an empty Script with its empty Log (Reasoning then fills the card);
    Output collapses an empty Result together with an empty Log (Prompt fills the card). With zoom (f / F)
    every other content panel collapses, except that Bundle / Script / Result share the card 50/50 with Log.
    """
    names = [name for name, _ in RIBBON_PANELS[role]]
    content = [name for name in names if name != "Actions"]
    collapsed: set[str] = set()
    if zoom in content:
        keep = {zoom}
        if zoom in RIBBON_PAIRED_PANELS or zoom == "Log":
            keep |= {"Log"} | {name for name in content if name in RIBBON_PAIRED_PANELS}
        collapsed = set(content) - keep
    elif role == RIBBON_INPUT:
        if "Script" in empty:
            collapsed |= {"Script"} | ({"Log"} & empty)
        elif "Reasoning" in empty:
            collapsed.add("Reasoning")
    elif role == RIBBON_OUTPUT and {"Result", "Log"} <= empty:
        collapsed |= {"Result", "Log"}
    specs: list[tuple] = []
    for name in names:
        if name == "Actions":
            specs.append((name, actions_rows, actions_rows))
        elif name in collapsed:
            specs.append((name, 0, 0))
        elif zoom in content:
            specs.append((name, None, 1, True))
        else:
            specs.append((name, max(1, wants.get(name, 1)), 1, name in RIBBON_GROW_PANELS))
    return allocate_section_rows(total, specs)


def step_card_empty(role: str, by_name: dict[str, dict[str, object]], *, not_run: bool, live: bool) -> frozenset[str]:
    """Panels of a step card without content (never while the step runs; a NOT RUN Output has no result)."""
    if live:
        return frozenset()
    empty = set()
    for name, (panel, col, _) in RIBBON_STEP_PANELS[role].items():
        subs = by_name[panel]["subs"] if panel in by_name else []
        sec = subs[col] if col < len(subs) else {}
        if sec.get("empty", True) or (not_run and name in ("Result", "Log")):
            empty.add(name)
    return frozenset(empty)


def step_table_columns(
    by_name: dict[str, dict[str, object]], state: PanelState, width: int, *, active_col: int | None
) -> tuple[list[list[str]], int | None]:
    """Input and Output operation tables of a step with the part cursor marked in the focused column."""
    panel = by_name[PARTS_PANEL]
    columns = [[str(ln) for ln in sec["lines"]] for sec in panel["subs"]]
    sub = state.sub_index(panel)
    sel = _mark_parts(columns, sub, state, (width, width), active=active_col == sub)
    return columns, sel


def render_step_card(
    role: str,
    title: str,
    by_name: dict[str, dict[str, object]],
    state: PanelState,
    columns: list[list[str]],
    sel: int | None,
    pills: list[str],
    diag: list[str],
    width: int,
    height: int,
    *,
    active: bool,
    empty: frozenset[str] = frozenset(),
    zoom: str | None = None,
) -> list[str]:
    """One Step 0, Input, or Output card of exactly height rows: content-fitted panels above a fixed Actions panel."""
    inner = max(1, width - 4)
    sub = state.sub_index(by_name[PARTS_PANEL])
    focus = ribbon_focus_panel(role, state.focus, sub) if active else None
    plan: list[tuple[str, str, str, list[str], int | None, int | None]] = []
    wants: dict[str, int] = {}
    for name, (panel, col, prefix) in RIBBON_STEP_PANELS[role].items():
        if panel == PARTS_PANEL:
            sec = by_name[PARTS_PANEL]["subs"][col]
            key, lines, wrap_w = (PARTS_PANEL if col == 0 else "Output"), columns[col], None
            row_sel = sel if sub == col else None
            wants[name] = max(1, len(lines))
        else:
            sec = by_name[panel]["subs"][0]
            key, lines, row_sel = panel, sec["lines"], None
            wrap_w = max(1, inner - 2) if name == "Prompt" else inner
            wants[name] = len(_wrapped_rows(state, (f"ov:{key}", 0), lines, wrap_w))
        sec_title = str(sec["title"])
        if sec_title.startswith(prefix):
            sec_title = sec_title[len(prefix):]
        plan.append((name, key, ribbon_panel_label(name) + sec_title, lines, row_sel, wrap_w))
    actions = [*(_compact_rows(diag, min(len(diag), ACTIONS_DIAG_ROWS), inner) if diag else []), *(pills or [RIBBON_NO_ACTIONS])]
    body = max(0, height - 3 - len(plan))
    rows = ribbon_panel_rows(role, wants, empty, len(actions), body, zoom=zoom if zoom != "Actions" else None)
    sections = [
        _card_section(state, key, ttl, lines, rows[name], active=focus == name, sel=row_sel,
                      bar=name == "Prompt", wrap_w=wrap_w)
        for name, key, ttl, lines, row_sel, wrap_w in plan
    ]
    sections.append(_card_section(state, "Actions", ribbon_panel_label("Actions"), actions, rows["Actions"],
                                  active=focus == "Actions"))
    return render_card(title, sections, width, height, active=active)


RIBBON_FOCUSES = {
    RIBBON_BUNDLE: frozenset({PARTS_PANEL, BUNDLE_LOG, "Prompt", "Actions"}),
    RIBBON_INPUT: frozenset({"Headers", "Reasoning", PARTS_PANEL, INPUT_LOG, "Actions"}),
    RIBBON_OUTPUT: frozenset({"Headers", PARTS_PANEL, OUTPUT_LOG, "Prompt", "Actions"}),
}
RIBBON_ZOOM_KEYS = {"zoom": "card", "zoom_full": "screen"}
RIBBON_PANEL_HOTKEYS = {"hist_bundle": "b", "reasoning": "r", "script": "s", "log": "l", "prompt": "p", "actions": "a"}
RIBBON_HINT = "1-9 Tab: card · [ ] { }: shift · f/F: zoom"


class RibbonState:
    """Ribbon view state: window start W, active slot S, the active card anchor, zoom mode (card / screen),
    the head card owning the dialogue, and per-step panel states and history section caches."""

    __slots__ = ("window", "slot", "anchor", "zoom", "head", "states", "cache")

    def __init__(self) -> None:
        self.window = 0
        self.slot = 0
        self.anchor: tuple[str, str] | None = None
        self.zoom: str | None = None
        self.head: tuple[str, str] | None = None
        self.states: dict[str, PanelState] = {}
        self.cache: dict[str, tuple[tuple[object, ...], dict[str, dict[str, object]]]] = {}


def ribbon_head_role(view: InfoViewState) -> str:
    """Role of the head card: Step 0 for START SESSION, Output once the step runs or finished, else Input."""
    if view.kind == "START SESSION":
        return RIBBON_BUNDLE
    if view.live is not None or view.dialogue in ("end", "running"):
        return RIBBON_OUTPUT
    if view.dialogue == "start":
        return RIBBON_INPUT
    return RIBBON_OUTPUT if view.out_path is not None and view.out_path.is_file() else RIBBON_INPUT


def ribbon_focus_card(rib: RibbonState, cards: list[tuple[str, str]], visible: int, card: tuple[str, str]) -> None:
    """Show and focus card at the right edge of the window (the newest card after a paste or execution)."""
    if not cards:
        rib.window = rib.slot = 0
        rib.anchor = None
        return
    idx = cards.index(card) if card in cards else len(cards) - 1
    shown = max(1, min(visible, len(cards)))
    rib.window = max(0, idx - shown + 1)
    rib.slot = idx - rib.window
    rib.anchor = cards[idx]


def ribbon_sync(rib: RibbonState, cards: list[tuple[str, str]], visible: int) -> int:
    """Clamp the window after a resize or ribbon change and return the active card index (anchor kept)."""
    total = len(cards)
    if rib.anchor in cards:
        idx = cards.index(rib.anchor)
        rib.window, rib.slot = ribbon_clamp(total, visible, rib.window, idx - rib.window)
    else:
        rib.window, rib.slot = ribbon_clamp(total, visible, rib.window, rib.slot)
    rib.anchor = cards[rib.window + rib.slot] if cards else None
    return rib.window + rib.slot


def ribbon_nav(rib: RibbonState, cards: list[tuple[str, str]], visible: int, key: str) -> bool:
    """Ribbon navigation keys: 1..K pick a slot, Tab / Shift+Tab cycle slots, [ ] shift, { } jump to an end."""
    total = len(cards)
    shown = max(1, min(visible, total))
    if key.startswith("slot_"):
        num = int(key[5:])
        if 1 <= num <= shown:
            rib.slot = num - 1
    elif key in ("tab", "shift_tab"):
        rib.slot = (rib.slot + (1 if key == "tab" else -1)) % shown
    elif key in ("hist_prev", "hist_next", "hist_first", "hist_last"):
        delta = {"hist_prev": -1, "hist_next": 1, "hist_first": -total, "hist_last": total}[key]
        rib.window, rib.slot = ribbon_shift(total, visible, rib.window, rib.slot, delta)
    else:
        return False
    rib.anchor = cards[rib.window + rib.slot] if cards else None
    return True


def ribbon_select_panel(state: PanelState, role: str, hotkey: str) -> bool:
    """Focus the panel of a card role by its hotkey; the focused panel's own hotkey is a no-op (still True)."""
    name = ribbon_panel_key(role, hotkey)
    if name is None or name not in RIBBON_STEP_PANELS.get(role, {}) and name != "Actions":
        return False
    if ribbon_focus_panel(role, state.focus, state.subs.get(PARTS_PANEL, 0)) == name:
        return True
    if name == "Actions":
        state.focus = "Actions"
        return True
    panel, col, _ = RIBBON_STEP_PANELS[role][name]
    state.focus = panel
    if panel == PARTS_PANEL:
        state.subs[PARTS_PANEL] = col
    return True


def ribbon_history_panels(view: InfoViewState, rib: RibbonState, label: str, width: int) -> dict[str, dict[str, object]]:
    """Panels of a non-head step card, rebuilt only when its files, Log tabs, or the width change."""
    state = rib.states.setdefault(label, PanelState())
    sdir = view.resolved_sdir
    kw = history_view_kwargs(sdir, label)
    views = {p: (LOG_PANELS[p][0] if m in PART_LOG_MODES else m) for p, m in state.log_view.items()}
    key = (width, _use_color(), tuple(sorted(views.items())), _dir_sig(_step_dir(sdir, label.split("/", 1)[1])))
    hit = rib.cache.get(label)
    if hit is not None and hit[0] == key:
        return hit[1]
    sections = build_step_sections(
        kind=str(kw["title_kind"]), label=label, cols=width, sdir=sdir, out_path=kw.get("out_path"),
        script_path=kw.get("script_path"), rc=None, duration_s=None, op_timings=None, failed_step=None,
        summary=None, findings=None, note="", sandbox_mode=view.sandbox_mode, extra_lines=None, edited=None,
        log_view=views,
    )
    by_name = {str(p["name"]): p for p in step_panels(sections)}
    rib.cache[label] = (key, by_name)
    return by_name


def bundle_card_panels(sdir: Path | None, label: str, state: PanelState, width: int) -> dict[str, dict[str, object]]:
    """Step 0 panels: the bundle parts table, its Log (Bundle / Part tab), and the root user Prompt fragment."""
    bundle = sdir / "0" if sdir is not None else None
    data = _read_bytes(bundle)
    edit = bundle if bundle is not None and bundle.is_file() else None
    table: list[str] = []
    if edit is not None:
        _, table = _collect_info_report(
            title_kind="START SESSION", label=label, max_content_w=width, sdir=sdir, out_path=bundle
        )
    mode = state.log_view.get(BUNDLE_LOG, LOG_PANELS[BUNDLE_LOG][0])
    part = state.cursor if mode in PART_LOG_MODES else None
    log_lines, log_data = bundle_log_source(sdir, bundle, part)
    log_title = _log_tabs_title(BUNDLE_LOG, mode, log_data) + (f" · #{part}" if part is not None else "")
    prompt = bundle_prompt_lines(sdir, bundle)
    sections = {
        PARTS_PANEL: ("script", {
            "title": "Bundle", "lines": table or ["  (no bundle parts)"], "edit": edit, "empty": not data,
            "stats": (_stats_text(data) or "") if data else "",
        }),
        BUNDLE_LOG: ("bundle_log", {
            "title": log_title, "lines": [f"  {ln}" for ln in log_lines] or ["  (empty bundle)"], "edit": edit,
            "empty": not log_data,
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
    state = rib.states.setdefault(label, PanelState())
    sdir = view.resolved_sdir
    mode = state.log_view.get(BUNDLE_LOG, LOG_PANELS[BUNDLE_LOG][0])
    files = (sdir / "0", sdir / "meta.json", _orig_file_backup_path(sdir / "0")) if sdir is not None else ()
    key = (width, _use_color(), mode, state.cursor if mode in PART_LOG_MODES else None,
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
    """Panels of one card: Step 0 from the bundle, the head step from the view, other steps from history (a
    conflicting candidate keeps the existing step's Output card from history)."""
    if role == RIBBON_BUNDLE:
        return ribbon_bundle_panels(view, rib, label, width)
    if label == view.label and not (role == RIBBON_OUTPUT and view.conflict):
        return head_by_name
    return ribbon_history_panels(view, rib, label, width)


def ribbon_card_status(view: InfoViewState, label: str, role: str) -> str:
    """Card header status of an Output card: RUNNING while the head step runs, else the recorded outcome."""
    sdir = view.resolved_sdir
    if role != RIBBON_OUTPUT or sdir is None:
        return ""
    if label == view.label and view.live is not None:
        detail = live_status_line(view.live)
        return f"RUNNING {format_duration(view.live.elapsed())}" + (f" · {detail}" if detail else "")
    if label == view.label and view.kind in ("END STEP", "NOT RUN") and view.rc is not None:
        outcome = "not-run" if view.kind == "NOT RUN" else ("ok" if view.rc == 0 else "failed")
        return format_step_status(outcome, view.rc, None if outcome == "not-run" else view.duration_s)
    return _step_status(sdir, label.split("/", 1)[1])


def session_panel_fields(view: InfoViewState, *, edited: bool, context: str) -> tuple[list[str], list[str]]:
    """Session Panel identity (session, Workdir, preamble headers) and telemetry (badge, sandbox, context)."""
    sdir = view.resolved_sdir
    items = parse_bundle_header_items(sdir, include_transport=False) if sdir is not None else []
    heads = {k.lower(): v for k, v in items}
    identity = [theme_paint(sdir.name if sdir is not None else view.label.split("/", 1)[0], "accent", bold=True)]
    if heads.get("workdir"):
        identity.append(_shorten_home_path(Path(heads["workdir"])))
    identity.extend(f"{k} {v}" for k, v in items if v and k.lower() not in _TOP_BAR_SKIP_KEYS)
    telemetry: list[str] = []
    if view.live is not None:
        telemetry.append(pill_text(*phase_badge(
            view.kind, rc=None, duration_s=None, running_s=view.live.elapsed(),
            running_detail=live_status_line(view.live), running_label=view.label,
        )))
    elif sdir is not None and is_session_completed(sdir):
        telemetry.append(pill_text("✓ DONE" if _supports_utf8() else "DONE", "ok"))
    if edited:
        telemetry.append(pill_text("edited", "warn"))
    telemetry.append(f"sandbox:{view.sandbox_mode or heads.get('sandbox') or 'off'}")
    telemetry.append(context)
    return identity, telemetry


def render_ribbon(
    view: InfoViewState,
    rib: RibbonState,
    cards: list[tuple[str, str]],
    active_idx: int,
    head_by_name: dict[str, dict[str, object]],
    pills: list[str],
    diag: list[str],
    widths: list[int],
    height: int,
    content_w: int,
) -> list[str]:
    """Visible cards side by side (only the active card under F zoom); the head card carries the dialogue."""
    indices = [active_idx] if rib.zoom == "screen" else list(range(rib.window, rib.window + len(widths)))
    act_label = cards[active_idx][0]
    sdir = view.resolved_sdir
    completed = sdir is not None and is_session_completed(sdir)
    tables: dict[int, tuple[list[list[str]], int | None]] = {}
    rendered: list[list[str]] = []
    for pos, idx in enumerate(indices):
        label, role = cards[idx]
        by_name = ribbon_card_panels(view, rib, label, role, content_w, head_by_name)
        st = rib.states[label]
        sub = st.sub_index(by_name[PARTS_PANEL])
        if id(by_name) not in tables:
            act_col = sub if label == act_label and st.focus == PARTS_PANEL else None
            tables[id(by_name)] = step_table_columns(by_name, st, max(1, max(widths) - 4), active_col=act_col)
        columns, sel = tables[id(by_name)]
        col = RIBBON_PARTS_COL[role]
        status = ribbon_card_status(view, label, role)
        stats = str(by_name[PARTS_PANEL]["subs"][col].get("stats") or "")
        mark = ("DONE" if completed else "LATEST") if idx == len(cards) - 1 else ""
        slot_no = rib.slot + 1 if rib.zoom == "screen" else idx - rib.window + 1
        title = ribbon_card_title(slot_no, label.split("/", 1)[1], RIBBON_ROLE_NAMES[role],
                                  " · ".join(p for p in (status, stats) if p), mark)
        active = idx == active_idx
        is_head = (label, role) == rib.head
        empty = step_card_empty(role, by_name, not_run=status == "not-run",
                                live=label == view.label and view.live is not None)
        zoom = ribbon_focus_panel(role, st.focus, sub) if active and rib.zoom else None
        rendered.append(render_step_card(
            role, title, by_name, st, columns, sel, pills if is_head else [], diag if is_head else [],
            widths[pos], height, active=active, empty=empty, zoom=zoom,
        ))
    return join_card_row(rendered)


def ribbon_footer_tail(
    view: InfoViewState, state: PanelState, choices: list[tuple[str, str]], actions: list[tuple[str, str]], parts_on: bool
) -> list[str]:
    """Ribbon footer hints, most important first since the footer is truncated to the terminal width."""
    tail: list[str] = []
    if state.focus == "Actions" and choices:
        tail.extend([DIALOGUE_HINT, "Up/Down: scroll log"])
    elif parts_on:
        tail.extend([f"Part {state.cursor}/{state.parts}", "Up/Down: select part", "Enter: open part"])
    elif state.focus in LOG_PANELS:
        tail.extend([LOG_VIEW_HINT, "Enter: fullscreen"])
    elif state.focus in FULLSCREEN_PANELS:
        tail.append("Enter: fullscreen")
    if view.live is None:
        tail.append("q: quit")
    tail.extend([f"{PANEL_HOTKEYS_HINT}: panel", RIBBON_HINT])
    tail.extend(hint for hint, _ in actions)
    return tail


def _run_sections(view: InfoViewState, focus: str | None) -> dict[str, object]:
    """Fullscreen ribbon loop: session cards side by side; the head card owns the step dialogue."""
    if view.kind == "START SESSION":
        view.label = f"{view.label.split('/', 1)[0]}/0"
    head_state = PanelState()
    rib = RibbonState()
    rib.states[view.label] = head_state
    lay = SectionLayout()
    search = PagerSearch()
    first = True
    follow_log = False
    panel_sig: tuple[object, ...] | None = None
    context = ""
    is_edited = False
    sections_key: tuple[object, ...] | None = None
    cached_sections: list[dict[str, object]] = []
    toast_key: object = None
    toast_until: float | None = None
    last_parts_focus: object = None
    if view.status is None:
        view.status = []
    if view.autostart:
        view.autostart = False
        if not _begin_live(view, head_state):
            return {"action": "decision", "decision": "yes", "edited": view.any_edited}
        follow_log = True
    while True:
        if view.live is not None and view.live.fileno() is None:
            _finish_live(view, head_state)
            follow_log = False
        if view.live is not None and follow_log:
            head_state.scroll[OUTPUT_LOG] = 10**9
        cols, rows = _term_size()
        visible = ribbon_visible_count(cols, card_min_cols())
        head_role = ribbon_head_role(view)
        cards = ribbon_cards(view.resolved_sdir, view.label, head_output=head_role == RIBBON_OUTPUT)
        if (view.label, head_role) != rib.head:
            rib.head = (view.label, head_role)
            ribbon_focus_card(rib, cards, visible, rib.head)
        active_idx = ribbon_sync(rib, cards, visible)
        act_label, act_role = cards[active_idx]
        is_head_label = act_label == view.label
        state = rib.states.setdefault(act_label, PanelState())
        if state.focus not in RIBBON_FOCUSES[act_role]:
            state.focus, state.fullscreen = "Actions", None
        if state.focus == PARTS_PANEL:
            state.subs[PARTS_PANEL] = RIBBON_PARTS_COL[act_role]
        parts_focus = (act_label, state.subs.get(PARTS_PANEL, 0)) if state.focus == PARTS_PANEL else None
        if parts_focus != last_parts_focus:
            last_parts_focus = parts_focus
            if parts_focus is not None:
                _set_log_part(state, RIBBON_LOGS[act_role])
        shown = 1 if rib.zoom == "screen" else max(1, min(visible, len(cards)))
        widths = [cols] if rib.zoom == "screen" else ribbon_card_widths(cols, shown)
        content_w = cols if state.fullscreen is not None else max(20, min(widths) - 4)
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
                if head_state.focus in RIBBON_FOCUSES[role] - {"Actions", "Headers"} and (view.label, role) in cards:
                    rib.anchor = (view.label, role)
                    break
        head_by_name = {str(p["name"]): p for p in head_list}
        by_name = dict(ribbon_card_panels(view, rib, act_label, act_role, content_w, head_by_name))
        cur_sec = by_name[state.focus]["subs"][state.sub_index(by_name[state.focus])] if state.focus in by_name else None
        sec_name = str(cur_sec["name"]) if cur_sec is not None else None
        sec_edit = cur_sec.get("edit") if cur_sec is not None else None
        target = view.edit_target if is_head_label and view.edit_target is not None and view.edit_target.is_file() else None
        edit_path = (sec_edit if sec_edit.is_file() else None) if isinstance(sec_edit, Path) else target
        if act_role == RIBBON_BUNDLE and sec_name == "Prompt":
            edit_path = None
        meta_file = _info_meta_path(view.kind, view.resolved_sdir, script_now, view.out_path) if is_head_label else None
        prompt_file = _dialogue_prompt_path(view)
        has_prompt = prompt_file is not None and bool(_read_bytes(prompt_file).strip())
        actions = [
            item for item in _action_items(view, sec_name, edit_path, meta_file, has_prompt)
            if item[0] != HISTORY_HINT and not (item[0] == "p(rompt)" and act_role != RIBBON_OUTPUT)
        ]
        head_choices = dialogue_choices(view)
        head_ids = [cid for cid, _ in head_choices]
        if head_ids and view.choice not in head_ids:
            view.choice = default_choice(view, head_ids)
        choices = head_choices if (act_label, act_role) == rib.head else []
        choice_ids = [cid for cid, _ in choices]
        actions_sec = actions_section(diagnostics=action_diagnostics(view, content_w))
        by_name["Actions"] = {"name": "Actions", "key": "actions", "subs": [actions_sec]}
        if state.focus not in by_name:
            state.focus = "Actions"
        cur = by_name[state.focus]
        if state.fullscreen is not None and (state.fullscreen != state.focus or state.fullscreen not in by_name):
            state.fullscreen = None
        if state.fullscreen is None:
            state.full_view = False
        sig = (
            view.kind, str(view.out_path), view.live is None, view.any_edited, view.cur_edited,
            *(_stat_sig(f) if f is not None else None for f in (prompt_file, view.out_path, script_now)),
        )
        if sig != panel_sig:
            panel_sig = sig
            context = context_usage_text(session_context_tokens(view.resolved_sdir), _effective_compact_threshold())
            is_edited = _info_title_line(
                view.kind, view.label, sdir=view.resolved_sdir, out_path=view.out_path, script_path=script_now,
                edit_target=view.edit_target, rc=view.rc, edited=view.cur_edited,
            )[2]
        top = session_panel_lines(*session_panel_fields(view, edited=is_edited, context=context), cols)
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
            m_tone = "err" if view.confirm[0] in ("delete", "interrupt", "safety", "decision:overwrite") else "warn"
            modal_msg = (view.confirm[1], m_tone)
        parts_on = state.focus == PARTS_PANEL and state.parts > 0
        if state.fullscreen is None:
            body_h = max(6, rows - len(top) - LAYOUT_FOOTER_ROWS)
            pills = action_pill_rows(head_choices, view.choice, max(1, min(widths) - 4))
            diag = [str(ln) for ln in actions_sec["lines"]]
            body = render_ribbon(view, rib, cards, active_idx, head_by_name, pills, diag, widths, body_h, content_w)
            parts_on = state.focus == PARTS_PANEL and state.parts > 0
            tail = ribbon_footer_tail(view, state, choices, actions, parts_on)
            ftr = footer_line(tail, cols, toast=toast_msg, modal=modal_msg)
            frame = "\033[H" + "\r\n".join(f"{ln}\033[K" for ln in [*top, *body, ftr])
            height = state.heights.get(_scroll_name(state, cur), 1)
        else:
            rule, items, sel = render_panel(cur, cols, state, active=True, wrap=True)
            parts_on = state.focus == PARTS_PANEL and state.parts > 0
            tail = ["Esc: back", *(["Enter: open part"] if parts_on else [])]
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
                log_h = max(SECTION_MIN_ROWS, min(lay.cap_for(log_name, rows), vp_probe // 2))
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
                header, items, cols, rows, scroll, tail, **frame_kw, search=search, toast=toast_msg, modal=modal_msg,
            )
            if split_h is not None:
                height = split_h
            else:
                state.scroll[state.focus] = scroll
                height = vp_rows
        view.tty_w.write(frame)
        view.tty_w.flush()
        live_fd = view.live.fileno() if view.live is not None else None
        toast_left = max(0.05, toast_until - time.monotonic()) if toast_until is not None else None
        waits = [w for w in (LIVE_TICK_S if view.live is not None else None, toast_left) if w is not None]
        key = _read_pager_key(
            view.tty_r, flush=first, wake_fd=live_fd, timeout=min(waits) if waits else None, quit_key="quit",
        )
        first = False
        if key in ("resize", "tick", "wake"):
            if key == "wake" and view.live is not None:
                _pump_live(view.live)
            continue
        if view.confirm is not None:
            pending, view.confirm = view.confirm[0], None
            if key not in ("copy", "enter"):
                continue
            if pending == "delete" and sec_name == "Prompt" and edit_path is not None:
                edit_path.unlink(missing_ok=True)
                view.any_edited = True
            elif pending == "leave":
                return {"action": "back", "edited": view.any_edited}
            elif pending.startswith("decision:"):
                return {"action": "decision", "decision": pending.split(":", 1)[1], "edited": view.any_edited}
            elif pending == "safety":
                if not _begin_live(view, head_state):
                    return {"action": "decision", "decision": "yes", "edited": view.any_edited}
                follow_log = True
            else:
                _confirm_choice(view, pending)
            continue
        if state.fullscreen is not None and _handle_search_key(search, key, view.tty_r, view.tty_w):
            continue
        act_log = RIBBON_LOGS[act_role]
        if key == "search":
            state.focus = state.focus if state.focus in FULLSCREEN_PANELS else act_log
            state.fullscreen = state.focus
            state.full_view = False
            _handle_search_key(search, key, view.tty_r, view.tty_w)
            continue
        if view.live is not None and key in ("back", "quit"):
            view.status = [LIVE_LEAVE_HINT]
            continue
        if state.fullscreen is None:
            if ribbon_nav(rib, cards, visible, key):
                continue
            if key in RIBBON_ZOOM_KEYS:
                mode = RIBBON_ZOOM_KEYS[key]
                rib.zoom = None if rib.zoom == mode else mode
                continue
            if key == "esc":
                if rib.zoom is not None:
                    rib.zoom = None
                elif state.focus == PARTS_PANEL:
                    _set_log_view(state, LOG_PANELS[act_log][0])
                    state.focus = "Actions"
                elif state.focus != "Actions":
                    state.focus = "Actions"
                elif choice_ids:
                    view.choice = choice_ids[0]
                continue
            if key in RIBBON_PANEL_HOTKEYS and ribbon_select_panel(state, act_role, RIBBON_PANEL_HOTKEYS[key]):
                continue
            if key == "headers" and "Headers" in by_name:
                _select_panel(state, "Headers")
                continue
        if key in HISTORY_NAV or key in RIBBON_ZOOM_KEYS:
            continue
        actions_focus = state.focus == "Actions"
        if choices and actions_focus and key in ("left", "right"):
            idx = choice_ids.index(str(view.choice))
            view.choice = choice_ids[(idx + (1 if key == "right" else -1)) % len(choice_ids)]
            continue
        picked = _dialogue_hotkey(choice_ids, key) if choices else None
        if picked is None and choices and actions_focus and key == "enter":
            picked = str(view.choice)
        if picked is not None:
            if picked == "yes" and view.dialogue == "start":
                if view.cur_findings:
                    view.confirm = ("safety", SAFETY_CONFIRM)
                elif _begin_live(view, head_state):
                    follow_log = True
                else:
                    return {"action": "decision", "decision": "yes", "edited": view.any_edited}
                continue
            if picked in ("overwrite", "append") and view.dialogue == "start":
                view.confirm = (f"decision:{picked}", conflict_confirm(view, picked))
                continue
            if picked == "prompt_only" and view.dialogue == "start":
                _skip_with_prompt(view, head_state)
                continue
            res = _activate_choice(view, picked)
            if res is not None:
                return res
            continue
        if actions_focus and key in SCROLL_KEYS:
            new_scroll = _apply_pager_scroll(key, state.scroll.get(act_log, 0), state.heights.get(act_log, 1))
            if new_scroll is not None:
                state.scroll[act_log] = new_scroll
                if act_log == OUTPUT_LOG and is_head_label:
                    follow_log = key == "bottom"
            continue
        if parts_on and key in ("down", "up", "top", "bottom"):
            state.cursor = {"down": state.cursor + 1, "up": max(1, state.cursor - 1), "top": 1, "bottom": state.parts}[key]
            _set_log_part(state, act_log)
            continue
        if parts_on and key == "enter" and is_head_label:
            if act_role == RIBBON_BUNDLE:
                state.cursor, cb = _open_part_viewer(view, state.cursor)
            else:
                source = "output" if state.sub_index(cur) == 1 else "script"
                state.cursor, cb = _open_operation_viewer(view, state.cursor, source)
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
            if scroll_name == OUTPUT_LOG and is_head_label:
                follow_log = key == "bottom"
        elif key in ("edit", "edit_external") and act_role == RIBBON_BUNDLE and sec_name == "Prompt":
            if is_head_label and view.edit_target is not None:
                rej = _reject(view, _prompt_artifact(view, view.edit_target))
                if rej:
                    return rej
        elif key in ("edit", "edit_external") and sec_name == "Prompt" and is_head_label and edit_path is None:
            _edit_dialogue_prompt(view)
        elif key in ("edit", "edit_external") and edit_path is not None:
            rej = _reject(view, _edit_for_key(view, edit_path, key))
            if rej:
                return rej
        elif key == "meta" and meta_file is not None:
            _open_meta(view, meta_file)
        elif key == "copy" and view.allow_copy:
            return {"action": "copy", "edited": view.any_edited}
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
                    state.focus = "Actions"
            state.full_return = None
            state.full_view = False
