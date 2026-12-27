def _format_tok_pair(gpt_cnt: int, claude_cnt: int, *, unit: bool = True) -> str:
    lo = min(gpt_cnt, claude_cnt)
    hi = max(gpt_cnt, claude_cnt)
    body = f"~{_human_tok(lo)}–{_human_tok(hi)}" if lo != hi else f"~{_human_tok(lo)}"
    return f"{body} tok" if unit else body


def _new_tree_node(name: str, chain: list[str]) -> dict[str, object]:
    return {
        "name": name,
        "chain": list(chain),
        "items": [],
        "children_by_name": {},
        "direct_parts": [],
        "part_indices": [],
        "total_count": 0,
        "lines": 0,
        "chars": 0,
        "bytes": 0,
        "gpt": 0,
        "claude": 0,
        "share_pct": 0.0,
        "kinds": [],
        "rc_errors": 0,
        "sys_count": 0,
        "usr_count": 0,
    }


def _add_part_to_node(node: dict[str, object], entry: dict[str, object]) -> None:
    node["total_count"] = int(node["total_count"]) + 1
    node["lines"] = int(node["lines"]) + int(entry.get("lines") or 0)
    node["chars"] = int(node["chars"]) + _part_chars(entry)
    node["bytes"] = int(node["bytes"]) + int(entry.get("bytes") or 0)
    node["gpt"] = int(node["gpt"]) + int(entry.get("gpt") or 0)
    node["claude"] = int(node["claude"]) + int(entry.get("claude") or 0)
    node["share_pct"] = round(float(node["share_pct"]) + float(entry.get("share_pct") or 0.0), 1)
    p_idx = entry.get("index")
    p_indices = node["part_indices"]
    if isinstance(p_idx, int) and p_idx > 0 and isinstance(p_indices, list):
        p_indices.append(p_idx)
    kind = str(entry.get("kind") or "part")
    kinds = node["kinds"]
    if isinstance(kinds, list) and kind not in kinds:
        kinds.append(kind)
    rc_val = entry.get("rc")
    if isinstance(rc_val, int) and rc_val != 0:
        node["rc_errors"] = int(node["rc_errors"]) + 1
    scope_key = "sys_count" if entry.get("scope") == "system" else "usr_count"
    node[scope_key] = int(node[scope_key]) + 1


def _build_bundle_tree(parts: list[dict[str, object]]) -> list[tuple[str, dict[str, object]]]:
    root_items: list[tuple[str, dict[str, object]]] = []
    root_nodes: dict[str, dict[str, object]] = {}
    for entry in parts:
        chain = _resolve_part_chain(entry)
        if not chain:
            root_items.append(("part", entry))
            continue
        cur_items = root_items
        cur_map = root_nodes
        cur_node: dict[str, object] | None = None
        for depth_idx, seg in enumerate(chain):
            if seg not in cur_map:
                new_n = _new_tree_node(seg, chain[: depth_idx + 1])
                cur_map[seg] = new_n
                cur_items.append(("node", new_n))
            cur_node = cur_map[seg]
            _add_part_to_node(cur_node, entry)
            cur_items = cur_node["items"]  # type: ignore[assignment]
            cur_map = cur_node["children_by_name"]  # type: ignore[assignment]
        if cur_node is not None:
            cur_node["items"].append(("part", entry))  # type: ignore[union-attr]
            cur_node["direct_parts"].append(entry)  # type: ignore[union-attr]
    return root_items


SCOPE_BADGES = {"system": "sys", "user": "usr"}
SCOPE_BADGE_RE = re.compile(r"^(" + "|".join(SCOPE_BADGES.values()) + r") ")
_ORDER_GROUP_LABELS = {"system": "system", "session": "Session", "user": "user"}


def _assign_view_scopes(parts: list[dict[str, object]]) -> None:
    """Set each view part's delivery scope in place, resolved by classify_bundle_parts_for_api (legacy plans too)."""
    tagged = [{**p, "view_pos": pos} for pos, p in enumerate(parts)]
    sys_parts, _ = classify_bundle_parts_for_api({"parts": tagged})
    sys_pos = {p["view_pos"] for p in sys_parts}
    for pos, p in enumerate(parts):
        p["scope"] = "system" if pos in sys_pos else "user"


def _scope_badge_label(p: dict[str, object], label: str) -> str:
    return f"{SCOPE_BADGES['system' if p.get('scope') == 'system' else 'user']} {label}"


def _scope_summary(node: dict[str, object]) -> str:
    return (
        f"{int(node.get('sys_count') or 0)} {SCOPE_BADGES['system']} / "
        f"{int(node.get('usr_count') or 0)} {SCOPE_BADGES['user']}"
    )


def bundle_part_details(plan: dict[str, object], index: int) -> str:
    """Scope, chain, and 1-based line_start..line_end of view part index, or "" when it is unknown."""
    parts = _normalize_plan_parts_for_view(plan)
    _assign_view_scopes(parts)
    for p in parts:
        if p.get("index") != index:
            continue
        chain = _resolve_part_chain(p)
        ls, le = p.get("line_start"), p.get("line_end")
        rng = f"{ls}..{le}" if isinstance(ls, int) and isinstance(le, int) else "-"
        return f"scope: {p['scope']} · chain: {' -> '.join(chain) or '(root)'} · lines: {rng}"
    return ""


HEAVY_WARN_SHARE = 25.0
HEAVY_WARN_TOK = 10000
HEAVY_ACCENT_SHARE = 10.0
HEAVY_ACCENT_TOK = 3000
_TABLE_ROW_RE = re.compile(
    r"^\s*(?:\d+\s+)?(\d+(?:\.\d+)?)%\s+\S+\s+(\S+)\s+" + TABLE_TIME_COL_PATTERN + r"\[([a-z0-9_-]+)\]"
)
_COUNT_RE = re.compile(r"(\d+(?:\.\d+)?)([kKmM]?)")


def _heavy_level(share_pct: float, tok_hi: float) -> str:
    if share_pct >= HEAVY_WARN_SHARE or tok_hi >= HEAVY_WARN_TOK:
        return "warn"
    if share_pct >= HEAVY_ACCENT_SHARE or tok_hi >= HEAVY_ACCENT_TOK:
        return "accent"
    return ""


def _parse_tok_hi(tok_str: str) -> float:
    scale = {"": 1.0, "k": 1000.0, "m": 1000000.0}
    best = 0.0
    for num, suf in _COUNT_RE.findall(tok_str):
        best = max(best, float(num) * scale[suf.lower()])
    return best


def bundle_row_heavy_level(line: str) -> str:
    m = _TABLE_ROW_RE.match(line)
    if not m:
        return ""
    if m.group(3) in ("total", *_ORDER_GROUP_LABELS):
        return ""
    return _heavy_level(float(m.group(1)), _parse_tok_hi(m.group(2)))


def _tree_connector(ancestors_more: list[bool], is_last: bool) -> str:
    utf8_ok = _supports_utf8()
    bar = "│  " if utf8_ok else "|  "
    branch = ("└─ " if is_last else "├─ ") if utf8_ok else ("`- " if is_last else "|- ")
    return "".join(bar if more else "   " for more in ancestors_more) + branch


def _make_table_row(
    *,
    kind: str,
    desc: str,
    chars_cnt: int,
    gpt_cnt: int,
    claude_cnt: int,
    share_pct: float,
    tree_prefix: str = "",
    part_num: str = "",
    depth: int = 0,
    part_indices: list[int] | None = None,
    time_str: str | None = None,
) -> dict[str, object]:
    row: dict[str, object] = {
        "num_str": part_num,
        "depth": depth,
        "pct_str": f"{share_pct:.1f}%",
        "chars_str": re.sub(r"\s*ch$", "", _human_chars(chars_cnt, short=True)),
        "tok_str": _format_tok_pair(gpt_cnt, claude_cnt, unit=False).lstrip("~"),
        "kind": kind,
        "tree_prefix": tree_prefix,
        "desc": desc,
        "part_indices": list(part_indices) if part_indices is not None else [],
    }
    if time_str is not None:
        row["time_str"] = time_str
    return row


def _part_extras_suffix(p: dict[str, object]) -> str:
    extras: list[str] = []
    rc_val = p.get("rc")
    if isinstance(rc_val, int):
        extras.append(f"rc={rc_val}")
    if "ms" in p:
        extras.append(f"{p['ms']}ms")
    return f" ({', '.join(extras)})" if extras else ""


def _collect_hierarchy_rows(
    plan: dict[str, object], *, edited: bool = False, totals: bool = True, scopes: bool = False
) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    parts = _normalize_plan_parts_for_view(plan)

    if not parts:
        return []
    if scopes:
        _assign_view_scopes(parts)

    row_counter = 0

    def _next_row_num() -> str:
        nonlocal row_counter
        row_counter += 1
        return str(row_counter)

    def _emit_part(
        p: dict[str, object],
        parent_name: str,
        ancestors_more: list[bool],
        is_last: bool | None,
        depth: int,
    ) -> None:
        t_pfx = _tree_connector(ancestors_more, is_last) if is_last is not None else ""
        raw_lbl = _part_label(p)
        lbl = _child_rel_label(parent_name, raw_lbl) if parent_name else raw_lbl
        lbl += _part_extras_suffix(p)
        lbl = _scope_badge_label(p, lbl) if scopes else lbl
        idx_val = p.get("index")
        p_indices = [idx_val] if isinstance(idx_val, int) and idx_val > 0 else []
        rows.append(
            _make_table_row(
                kind=str(p.get("kind") or "part"),
                desc=lbl,
                chars_cnt=_part_chars(p),
                gpt_cnt=int(p.get("gpt") or 0),
                claude_cnt=int(p.get("claude") or 0),
                share_pct=float(p.get("share_pct") or 0.0),
                tree_prefix=t_pfx,
                part_num=_next_row_num(),
                depth=depth,
                part_indices=p_indices,
            )
        )

    def _emit_node(
        node: dict[str, object],
        ancestors_more: list[bool],
        is_last: bool | None,
        depth: int,
    ) -> None:
        t_pfx = _tree_connector(ancestors_more, is_last) if is_last is not None else ""
        has_children = bool(node.get("children_by_name"))
        direct_parts: list[dict[str, object]] = list(node.get("direct_parts") or [])  # type: ignore[arg-type]
        if not has_children and len(direct_parts) == 1:
            p = direct_parts[0]
            p_kind = str(p.get("kind") or "part")
            if p_kind == "rule":
                p_kind = "bundle"
            lbl = _join_chain_label([str(node["name"])], _part_label(p)) + _part_extras_suffix(p)
            lbl = _scope_badge_label(p, lbl) if scopes else lbl
            idx_val = p.get("index")
            p_indices = [idx_val] if isinstance(idx_val, int) and idx_val > 0 else []
            rows.append(
                _make_table_row(
                    kind=p_kind,
                    desc=lbl,
                    chars_cnt=_part_chars(p),
                    gpt_cnt=int(p.get("gpt") or 0),
                    claude_cnt=int(p.get("claude") or 0),
                    share_pct=float(p.get("share_pct") or 0.0),
                    tree_prefix=t_pfx,
                    part_num=_next_row_num(),
                    depth=depth,
                    part_indices=p_indices,
                )
            )
            return
        cnt = int(node.get("total_count") or 0)
        rc_errs = int(node.get("rc_errors") or 0)
        lbl = f"{node['name']} ({cnt})" + (f" ({rc_errs} rc!=0)" if rc_errs else "")
        lbl += f" · {_scope_summary(node)}" if scopes else ""
        node_indices = [int(i) for i in (node.get("part_indices") or []) if isinstance(i, int) and i > 0]
        rows.append(
            _make_table_row(
                kind="bundle",
                desc=lbl,
                chars_cnt=int(node.get("chars") or 0),
                gpt_cnt=int(node.get("gpt") or 0),
                claude_cnt=int(node.get("claude") or 0),
                share_pct=float(node.get("share_pct") or 0.0),
                tree_prefix=t_pfx,
                part_num=_next_row_num(),
                depth=depth,
                part_indices=node_indices,
            )
        )
        child_items: list[tuple[str, dict[str, object]]] = list(node.get("items") or [])  # type: ignore[arg-type]
        next_anc = ([*ancestors_more, not is_last] if is_last is not None else [])
        for c_idx, (c_type, c_obj) in enumerate(child_items):
            c_last = c_idx == len(child_items) - 1
            if c_type == "node":
                _emit_node(c_obj, next_anc, c_last, depth + 1)
            else:
                _emit_part(c_obj, str(node["name"]), next_anc, c_last, depth + 1)

    for it_type, it_obj in _build_bundle_tree(parts):
        if it_type == "node":
            _emit_node(it_obj, [], None, 0)
        else:
            _emit_part(it_obj, "", [], None, 0)

    _, tot_row = _bundle_total_row(plan, parts, edited=edited)
    return [dict(tot_row), *rows, dict(tot_row)] if totals else rows


def _normalize_plan_parts_for_view(plan: dict[str, object]) -> list[dict[str, object]]:
    parts = [dict(p) for p in (plan.get("parts") or []) if isinstance(p, dict)]
    hdr = plan.get("header")
    if isinstance(hdr, dict) and (_part_chars(hdr) > 0 or int(hdr.get("lines") or 0) > 0):
        if not any(str(p.get("kind") or "") == "header" for p in parts):
            hdr_part = dict(hdr)
            hdr_part.setdefault("index", 1)
            hdr_part.setdefault("kind", "header")
            hdr_part.setdefault("name", "Headers & spacing")
            hdr_part.setdefault("chain", [])
            hdr_part.setdefault("scope", "user")
            shifted: list[dict[str, object]] = [hdr_part]
            for idx_p, ep in enumerate(parts, 2):
                qp = dict(ep)
                qp["index"] = idx_p
                shifted.append(qp)
            parts = shifted
    return parts


def _bundle_total_row(
    plan: dict[str, object], parts: list[dict[str, object]], *, edited: bool
) -> tuple[int, dict[str, object]]:
    part_cnt = len(parts)
    tot_chars = int(plan.get("chars") if plan.get("chars") is not None else (plan.get("bytes") or sum(_part_chars(p) for p in parts)))
    tot_gpt = int(plan.get("gpt") if plan.get("gpt") is not None else sum(int(p.get("gpt") or 0) for p in parts))
    tot_claude = int(plan.get("claude") if plan.get("claude") is not None else sum(int(p.get("claude") or 0) for p in parts))
    tot_desc = f"{part_cnt} part{'s' if part_cnt != 1 else ''}" + (" (edited)" if edited else "")
    return tot_chars, _make_table_row(
        kind="total",
        desc=tot_desc,
        chars_cnt=tot_chars,
        gpt_cnt=tot_gpt,
        claude_cnt=tot_claude,
        share_pct=100.0,
        part_num="",
        depth=0,
    )


def _order_groups(
    parts: list[dict[str, object]], *, scopes: bool
) -> list[tuple[str, list[dict[str, object]]]]:
    sys_parts, usr_parts = classify_bundle_parts_for_api({"parts": parts})
    if not scopes:
        return [("system", sys_parts), ("user", usr_parts)]

    def _is_hdr(p: dict[str, object]) -> bool:
        return normalize_fragment_kind(p.get("kind"), default="part") == "header"

    groups = [
        ("system", sys_parts),
        ("session", [p for p in usr_parts if _is_hdr(p)]),
        ("user", [p for p in usr_parts if not _is_hdr(p)]),
    ]
    return [(kind, grp) for kind, grp in groups if grp]


def _order_group_row(
    group_kind: str, grp_parts: list[dict[str, object]], tot_chars: int, *, scopes: bool
) -> dict[str, object]:
    grp_chars = sum(_part_chars(p) for p in grp_parts)
    grp_share = (
        round(grp_chars * 100.0 / tot_chars, 1)
        if tot_chars > 0
        else round(sum(float(p.get("share_pct") or 0.0) for p in grp_parts), 1)
    )
    rc_errs = sum(1 for p in grp_parts if isinstance(p.get("rc"), int) and int(p["rc"]) != 0)
    cnt = len(grp_parts)
    cnt_desc = f"{cnt} part{'s' if cnt != 1 else ''}"
    rc_desc = f" ({rc_errs} rc!=0)" if rc_errs else ""
    row = _make_table_row(
        kind=group_kind,
        desc=cnt_desc + rc_desc,
        chars_cnt=grp_chars,
        gpt_cnt=sum(int(p.get("gpt") or 0) for p in grp_parts),
        claude_cnt=sum(int(p.get("claude") or 0) for p in grp_parts),
        share_pct=grp_share,
        part_num="",
        depth=0,
        part_indices=[int(p["index"]) for p in grp_parts if isinstance(p.get("index"), int) and int(p["index"]) > 0],
    )
    if scopes:
        row["desc"] = f"{_ORDER_GROUP_LABELS[group_kind]} | {cnt_desc} | {row['chars_str']}{rc_desc}"
    return row


def _collect_order_rows(
    plan: dict[str, object], *, edited: bool = False, totals: bool = True, scopes: bool = False
) -> list[dict[str, object]]:
    parts = _normalize_plan_parts_for_view(plan)
    if not parts:
        return []
    tot_chars, tot_row = _bundle_total_row(plan, parts, edited=edited)
    rows: list[dict[str, object]] = []
    for group_kind, grp_parts in _order_groups(parts, scopes=scopes):
        rows.append(_order_group_row(group_kind, grp_parts, tot_chars, scopes=scopes))
        for pos, p in enumerate(grp_parts):
            p_idx = int(p.get("index") or (pos + 1))
            rows.append(
                _make_table_row(
                    kind=str(p.get("kind") or "part"),
                    desc=_part_label(p) + _part_extras_suffix(p),
                    chars_cnt=_part_chars(p),
                    gpt_cnt=int(p.get("gpt") or 0),
                    claude_cnt=int(p.get("claude") or 0),
                    share_pct=float(p.get("share_pct") or 0.0),
                    tree_prefix=_tree_connector([], pos == len(grp_parts) - 1),
                    part_num=str(p_idx),
                    depth=1,
                    part_indices=[p_idx] if p_idx > 0 else [],
                )
            )
    return [dict(tot_row), *rows, dict(tot_row)] if totals else rows


def _collect_bundle_rows(
    plan: dict[str, object], *, mode: str = "tree", edited: bool = False, totals: bool = True, scopes: bool = False
) -> list[dict[str, object]]:
    """Tree or Order table rows; scopes adds sys/usr badges, node summaries, and a Session group (TUI only)."""
    if mode == "order":
        return _collect_order_rows(plan, edited=edited, totals=totals, scopes=scopes)
    return _collect_hierarchy_rows(plan, edited=edited, totals=totals, scopes=scopes)


def _render_bundle_table(rows: list[dict[str, object]], max_width: int, indent: str = "  ") -> list[str]:
    if not rows:
        return []
    w_num = max(1, *(len(str(r.get("num_str") or "")) for r in rows))
    w_pct_val = max(len("%"), *(len(str(r["pct_str"])) for r in rows))
    max_depth = max((int(r.get("depth") or 0) for r in rows), default=0)
    w_pct_col = w_pct_val + max_depth * 2
    w_ch = max(len("CHARS"), *(len(str(r["chars_str"])) for r in rows))
    w_tok = max(len(TABLE_TOKENS_HEADER), *(len(str(r["tok_str"])) for r in rows))
    w_kind = max(len("KIND"), *(len(f"[{r['kind']}]") for r in rows))
    has_time = any("time_str" in r for r in rows)
    w_time = max(len("TIME"), *(len(str(r.get("time_str") or "")) for r in rows)) if has_time else 0

    def _time_col(val: str) -> str:
        return f"{val.rjust(w_time)}  " if has_time else ""

    pct_hdr = "%".rjust(w_pct_val).ljust(w_pct_col)
    out: list[str] = [
        f"{indent}{' ' * w_num} {pct_hdr} {'CHARS'.rjust(w_ch)} "
        f"{TABLE_TOKENS_HEADER.rjust(w_tok)}  {_time_col('TIME')}{'KIND'.ljust(w_kind)}  SOURCE"
    ]
    for r in rows:
        num_col = str(r.get("num_str") or "").rjust(w_num)
        depth = int(r.get("depth") or 0)
        pct_col = ((" " * (depth * 2)) + str(r["pct_str"]).rjust(w_pct_val)).ljust(w_pct_col)
        kind_col = f"[{r['kind']}]".ljust(w_kind)
        cols_prefix = (
            f"{indent}{num_col} "
            f"{pct_col} "
            f"{str(r['chars_str']).rjust(w_ch)} "
            f"{str(r['tok_str']).rjust(w_tok)}  "
            f"{_time_col(str(r.get('time_str') or ''))}"
            f"{kind_col}  "
        )
        tree_pfx = str(r.get("tree_prefix") or "")
        full_pfx = f"{cols_prefix}{tree_pfx}"
        pfx_w = display_width(full_pfx)
        sub_indent = (" " * display_width(cols_prefix)) + (
            _tree_continuation_indent(tree_pfx) if tree_pfx else ""
        )
        avail = max(1, max_width - pfx_w) if max_width > pfx_w else 16
        desc = str(r.get("desc") or "")
        wrapped = textwrap.wrap(desc, width=avail, break_long_words=True, break_on_hyphens=False) or [desc]
        out.append(full_pfx + wrapped[0])
        for cont in wrapped[1:]:
            out.append(sub_indent + cont)
    return out


def _collect_operation_rows(
    ops: list[dict[str, object]],
    total: dict[str, object],
    *,
    failed_step: int | None,
) -> list[dict[str, object]]:
    timed = total.get("duration_ms") is not None
    rows: list[dict[str, object]] = []
    for pos, op in enumerate(ops, 1):
        desc = str(op.get("desc") or "").replace("\n", " ").strip() or "(no description)"
        if failed_step is not None and op.get("step") == failed_step:
            desc += " (failed)"
        step_no = op.get("step")
        rows.append(
            _make_table_row(
                kind=str(op.get("tag") or "exec"),
                desc=desc,
                chars_cnt=int(op.get("chars") or 0),
                gpt_cnt=int(op.get("gpt") or 0),
                claude_cnt=int(op.get("claude") or 0),
                share_pct=float(op.get("share_pct") or 0.0),
                part_num=str(step_no if isinstance(step_no, int) and step_no > 0 else pos),
                time_str=format_duration(max(0, int(op.get("duration_ms") or 0)) / 1000.0).replace(" ", "") if timed else None,
            )
        )
    return rows


def format_operation_table_lines(
    ops: list[dict[str, object]],
    total: dict[str, object],
    max_width: int = 120,
    *,
    failed_step: int | None = None,
) -> list[str]:
    rows = _collect_operation_rows(ops, total, failed_step=failed_step)
    return _render_bundle_table(rows, max_width=max_width)

def format_bundle_parts_lines(
    plan: dict[str, object],
    max_width: int = 120,
    *,
    edited: bool = False,
    totals: bool = True,
    mode: str = "tree",
    scopes: bool = False,
) -> list[str]:
    rows = _collect_bundle_rows(plan, mode=mode, edited=edited, totals=totals, scopes=scopes)
    return _render_bundle_table(rows, max_width=max_width)


def format_bundle_warning_items(plan: dict[str, object]) -> list[tuple[str, str]]:
    warns = [w for w in (plan.get("warnings") or []) if isinstance(w, dict)]
    return [
        (str(w.get("code") or "warn"), str(w.get("message") or ""))
        for w in warns
        if w.get("message")
    ]

def format_bundle_plan_text(plan: dict[str, object], *, session: str | None = None, mode: str = "tree") -> str:
    protocol = str(plan.get("protocol") or "empty")
    part_cnt = int(plan.get("part_count") or 0)
    lines_cnt = int(plan.get("lines") or 0)
    chars_cnt = int(plan.get("chars") if plan.get("chars") is not None else (plan.get("bytes") or 0))
    gpt_cnt = int(plan.get("gpt") or 0)
    claude_cnt = int(plan.get("claude") or 0)
    hdr_target = session if session else "stdin"
    out_lines: list[str] = [
        f"Bundle Plan ({hdr_target}, protocol: {protocol}):",
        f"Total: {lines_cnt} line{'s' if lines_cnt != 1 else ''} · {_human_chars(chars_cnt)} · {_format_tok_pair(gpt_cnt, claude_cnt)} ({part_cnt} part{'s' if part_cnt != 1 else ''})",
    ]
    part_lines = format_bundle_parts_lines(plan, max_width=120, mode=mode)
    if part_lines:
        out_lines.append("")
        out_lines.append(f"Parts ({part_cnt}):")
        out_lines.extend(part_lines)
    warn_items = format_bundle_warning_items(plan)
    if warn_items:
        out_lines.append("")
        out_lines.append(f"Warnings ({len(warn_items)}):")
        out_lines.extend(_wrap_labeled_items(warn_items, 120, indent="  "))
    return "\n".join(out_lines) + "\n"


def cmd_bundle_plan(argv: list[str], stdin_text: str | None = None) -> int:
    prog = prog_name()
    usage = f"{prog} --bundle-plan [<session>] [--order | --tree] [--json]"
    as_json = False
    saw_order = False
    saw_tree = False
    session_arg: str | None = None
    for a in argv:
        if a == "--json":
            as_json = True
        elif a == "--order":
            saw_order = True
        elif a == "--tree":
            saw_tree = True
        elif a.startswith("-"):
            raise SystemExit(f"{prog}: usage: {usage}")
        elif session_arg is None:
            session_arg = a
        else:
            raise SystemExit(f"{prog}: usage: {usage}")
    if saw_order and saw_tree:
        raise SystemExit(f"{prog}: --order and --tree cannot be combined (usage: {usage})")
    mode = "order" if saw_order else "tree"

    plan: dict[str, object] | None = None
    if session_arg is not None:
        sess = session_arg.split("/", 1)[0] if session_arg.endswith("/0") else session_arg
        if not is_valid_session_name(sess):
            raise SystemExit(f"{prog}: invalid session name: {session_arg!r}")
        base = default_base_dir()
        restore_archived_session(base, sess)
        sdir = base / sess
        if not sdir.is_dir():
            raise SystemExit(f"{prog}: session {sess!r} not found in {base}")
        plan = load_session_bundle_plan(sdir)
        if plan is None:
            raise SystemExit(f"{prog}: no bundle data found for session {sess!r}")
        session_arg = sess
    else:
        if stdin_text is None:
            if sys.stdin.isatty():
                sys.stderr.write(
                    f"{prog}: --bundle-plan expects a session name or a bundle on stdin "
                    f"(e.g. '{prog} --bundle-plan s1' or 'cat bundle.txt | {prog} --bundle-plan')\n"
                )
                return 2
            stdin_text = sys.stdin.read()
        stdin_headers, raw_body = parse_stdin_preamble(stdin_text)
        boundary = get_bundle_boundary(stdin_headers)
        _, plan = parse_bundle_fragments(raw_body, boundary=boundary)

    if as_json:
        payload = dict(plan)
        if session_arg is not None:
            payload["session"] = session_arg
        sys.stdout.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    else:
        sys.stdout.write(format_bundle_plan_text(plan, session=session_arg, mode=mode))
    sys.stdout.flush()
    return 0
