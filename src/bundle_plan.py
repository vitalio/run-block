_ROOT_AGENTS_MD_CHAINS = frozenset({"", ".context.bundle", "local", "root"})
_SPAN_UNSET = object()


def _part_chars(entry: dict[str, object]) -> int:
    raw = entry.get("chars")
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return int(raw)
    return int(entry.get("bytes") or 0)


def _resolve_part_chain(entry: dict[str, object]) -> list[str]:
    if "chain" in entry and isinstance(entry.get("chain"), (list, tuple)):
        return [str(x).strip() for x in entry["chain"] if str(x).strip()]
    grp = str(entry.get("group") or "").strip()
    if not grp:
        return []
    via = str(entry.get("via") or "").strip()
    if via and via != grp:
        return [via, grp]
    return [grp]


def _join_chain_label(chain: list[str], name: str) -> str:
    if not chain:
        return name
    if not name:
        return " -> ".join(chain) if len(chain) > 1 else chain[0]
    cur = name
    for seg in reversed(chain):
        if cur == seg or cur.startswith(seg + ":") or cur.startswith(seg + "/"):
            continue
        cur = f"{seg}: {cur}"
    return cur


def _child_rel_label(prefix: str, name: str) -> str:
    if not prefix or not name or name == prefix:
        return name
    for sep in (":", "/"):
        if name.startswith(prefix + sep):
            return name[len(prefix) + 1 :].lstrip() or name
    return name


def is_root_agents_md_part(entry: dict[str, object]) -> bool:
    """Return True when a bundle_plan part is the root project AGENTS.md file."""
    if normalize_fragment_kind(entry.get("kind")) != "file":
        return False
    if str(entry.get("name") or "").strip() != "AGENTS.md":
        return False
    return all(seg in _ROOT_AGENTS_MD_CHAINS for seg in _resolve_part_chain(entry))


def _resolve_default_part_scope(
    entry: dict[str, object], *, allow_root_agents_fallback: bool = True
) -> tuple[str, bool]:
    kind = normalize_fragment_kind(entry.get("kind"), default="part")
    if kind == "header":
        return "user", False
    raw_scope = str(entry.get("scope") or "").strip().lower()
    if raw_scope in CANONICAL_FRAGMENT_SCOPES:
        return raw_scope, False
    if kind in ("rule", "rules"):
        return "system", False
    if allow_root_agents_fallback and is_root_agents_md_part(entry):
        return "system", True
    return "user", False


def _ensure_parts_scope(parts: list[dict[str, object]]) -> list[dict[str, object]]:
    allow_fb = True
    out: list[dict[str, object]] = []
    for p in parts:
        qp = dict(p)
        scope, used_fb = _resolve_default_part_scope(qp, allow_root_agents_fallback=allow_fb)
        if used_fb:
            allow_fb = False
        qp["scope"] = scope
        out.append(qp)
    return out


def classify_bundle_parts_for_api(
    plan: dict[str, object],
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    """Partition bundle_plan['parts'] into ([system] parts, [user] parts) in delivery order."""
    raw_parts = [dict(p) for p in (plan.get("parts") or []) if isinstance(p, dict)]
    sys_rules: list[dict[str, object]] = []
    sys_other: list[dict[str, object]] = []
    usr_hdrs: list[dict[str, object]] = []
    usr_other: list[dict[str, object]] = []
    allow_fb = True
    for part in raw_parts:
        scope, used_fb = _resolve_default_part_scope(part, allow_root_agents_fallback=allow_fb)
        if used_fb:
            allow_fb = False
        kind = normalize_fragment_kind(part.get("kind"), default="part")
        if scope == "system":
            (sys_rules if kind in ("rule", "rules") else sys_other).append(part)
        elif kind == "header":
            usr_hdrs.append(part)
        else:
            usr_other.append(part)
    return [*sys_rules, *sys_other], [*usr_hdrs, *usr_other]


def _recompute_share_pct(plan: dict[str, object]) -> None:
    parts = [p for p in (plan.get("parts") or []) if isinstance(p, dict)]
    total_chars = int(plan.get("chars") if plan.get("chars") is not None else (plan.get("bytes") or 0))
    total_bytes = int(plan.get("bytes") or 0)
    denom = total_chars if total_chars > 0 else total_bytes
    use_chars = total_chars > 0
    for entry in parts:
        val = _part_chars(entry) if use_chars else int(entry.get("bytes") or 0)
        entry["share_pct"] = round(val * 100.0 / denom, 1) if denom > 0 else 0.0


def _collapse_blank_runs(lines: list[str]) -> list[str]:
    out: list[str] = []
    for ln in lines:
        if ln == "" and out and out[-1] == "":
            continue
        out.append(ln)
    return out


def _assign_part_ranges(
    plan: dict[str, object],
    raw_parts: list[tuple[dict[str, object], list[str]]],
    body_text: str,
    *,
    collapse_blanks: bool,
) -> None:
    # Locate each part inside the cleaned body (1-based, body-relative); parts
    # that cannot be matched contiguously simply carry no range.
    body_lines = body_text.splitlines()
    parts = [p for p in (plan.get("parts") or []) if isinstance(p, dict)]
    cursor = 0
    for entry, (_, part_lines) in zip(parts, raw_parts):
        seq = _collapse_blank_runs(part_lines) if collapse_blanks else list(part_lines)
        while seq and not seq[0].strip():
            seq.pop(0)
        while seq and not seq[-1].strip():
            seq.pop()
        if not seq:
            continue
        span = len(seq)
        for pos in range(cursor, len(body_lines) - span + 1):
            if body_lines[pos] == seq[0] and body_lines[pos:pos + span] == seq:
                entry["line_start"] = pos + 1
                entry["line_end"] = pos + span
                cursor = pos + span
                break
    plan["line_offset"] = 0


def _preamble_prefix_and_offset(full_text: str) -> tuple[str, int]:
    try:
        preamble_headers, body = parse_stdin_preamble(full_text)
    except Exception:
        return "", 0
    if not preamble_headers:
        return "", 0
    norm = full_text.replace("\r\n", "\n")
    if not body.strip():
        return norm, norm.count("\n")
    lines = norm.splitlines(keepends=True)
    sep_idx: int | None = None
    for idx, line in enumerate(lines):
        if not line.strip():
            sep_idx = idx
            break
    if sep_idx is None:
        return "", 0
    body_idx = sep_idx + 1
    while body_idx < len(lines) and not lines[body_idx].strip():
        body_idx += 1
    prefix = "".join(lines[:body_idx])
    return prefix, body_idx


def _body_line_offset(full_text: str) -> int:
    _, offset = _preamble_prefix_and_offset(full_text)
    return offset


def _shift_part_ranges(plan: dict[str, object], offset: int) -> dict[str, object]:
    delta = offset - int(plan.get("line_offset") or 0)
    out = dict(plan)
    out["line_offset"] = offset
    if delta == 0:
        return out
    shifted: list[dict[str, object]] = []
    for p in out.get("parts") or []:
        q = dict(p)
        if str(q.get("kind") or "") != "header" and isinstance(q.get("line_start"), int) and isinstance(q.get("line_end"), int):
            q["line_start"] += delta
            q["line_end"] += delta
        shifted.append(q)
    out["parts"] = shifted
    return out


def parse_part_option(argv: list[str], usage: str) -> tuple[list[str], int | None]:
    prog = prog_name()
    rest: list[str] = []
    part: int | None = None
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--part":
            if i + 1 >= len(argv):
                raise SystemExit(f"{prog}: --part requires a number (usage: {usage})")
            raw = argv[i + 1]
            i += 2
        elif a.startswith("--part="):
            raw = a.split("=", 1)[1]
            i += 1
        else:
            rest.append(a)
            i += 1
            continue
        if part is not None:
            raise SystemExit(f"{prog}: --part given more than once (usage: {usage})")
        if not re.fullmatch(r"[0-9]+", raw) or int(raw) < 1:
            raise SystemExit(f"{prog}: --part expects a positive integer, got {raw!r}")
        part = int(raw)
    return rest, part


def extract_bundle_part(plan: dict[str, object], text: str, number: int) -> tuple[dict[str, object], str]:
    parts = [p for p in (plan.get("parts") or []) if isinstance(p, dict)]
    if number < 1 or number > len(parts):
        raise ValueError(f"part {number} out of range (bundle has {len(parts)} part{'s' if len(parts) != 1 else ''})")
    entry = parts[number - 1]
    start, end = entry.get("line_start"), entry.get("line_end")
    if not isinstance(start, int) or not isinstance(end, int):
        raise ValueError(f"part {number} has no recorded line range (bundle plan predates part ranges)")
    lines = text.splitlines()
    if start < 1 or end < start or end > len(lines):
        raise ValueError(f"part {number} line range {start}-{end} is outside the bundle ({len(lines)} lines)")
    return entry, "\n".join(lines[start - 1:end]) + "\n"


def format_part_header(target: str, entry: dict[str, object], total: int) -> str:
    return (
        f"{target} part {entry.get('index')}/{total}: {_part_label(entry)} "
        f"(lines {entry.get('line_start')}-{entry.get('line_end')})\n"
    )


def _remap_plan_warnings(warnings: object, old_to_new: dict[int, int]) -> list[dict[str, object]]:
    if not isinstance(warnings, list):
        return []
    changed = any(k != v for k, v in old_to_new.items())
    out_w: list[dict[str, object]] = []
    for w in warnings:
        if not isinstance(w, dict):
            continue
        qw = dict(w)
        if changed:
            for ref_key in ("part_index", "overlap_with"):
                rv = qw.get(ref_key)
                if isinstance(rv, int) and rv in old_to_new:
                    qw[ref_key] = old_to_new[rv]
            if qw.get("code") in ("fragment_deduped", "fragment_overlap") and isinstance(qw.get("message"), str):
                qw["message"] = re.sub(
                    r"#(\d+)\b",
                    lambda m: f"#{old_to_new.get(int(m.group(1)), int(m.group(1)))}",
                    str(qw["message"]),
                )
        out_w.append(qw)
    return out_w


def reconcile_bundle_plan(
    plan: dict[str, object],
    full_text: str,
    *,
    track_lines: bool = True,
    session_span: object = _SPAN_UNSET,
    detect_headers: bool = True,
) -> dict[str, object]:
    out = dict(plan)
    raw_parts = _ensure_parts_scope([dict(p) for p in (out.get("parts") or []) if isinstance(p, dict)])
    had_header_part = any(str(p.get("kind") or "") == "header" for p in raw_parts)
    non_hdr_parts = [p for p in raw_parts if str(p.get("kind") or "") != "header"]
    sum_lines = sum(int(p.get("lines") or 0) for p in non_hdr_parts)
    sum_chars = sum(_part_chars(p) for p in non_hdr_parts)
    sum_bytes = sum(int(p.get("bytes") or 0) for p in non_hdr_parts)
    sum_gpt = sum(int(p.get("gpt") or 0) for p in non_hdr_parts)
    sum_claude = sum(int(p.get("claude") or 0) for p in non_hdr_parts)
    norm_full = full_text.replace("\r\n", "\n")
    full_lines = norm_full.splitlines()
    full_tok = count_tokens(full_text.encode("utf-8"))
    span: tuple[int, int, int, bool] | None
    if not detect_headers:
        span = None
    elif session_span is _SPAN_UNSET:
        span = _find_session_header_span(full_lines)
    else:
        span = session_span  # type: ignore[assignment]
    out.pop("header", None)

    if span is not None and span[3]:
        block_start, _kv_start, kv_end, _ = span
        sec_text = "\n".join(full_lines[block_start:kv_end]) + "\n"
        sec_tok = count_tokens(sec_text.encode("utf-8"))
        hdr_lines = max(0, int(full_tok["lines"]) - sum_lines, int(sec_tok["lines"]))
        hdr_chars = max(0, int(full_tok["chars"]) - sum_chars, int(sec_tok["chars"]))
        hdr_bytes = max(0, int(full_tok["bytes"]) - sum_bytes, int(sec_tok["bytes"]))
        hdr_gpt = max(0, int(full_tok["gpt"]) - sum_gpt, int(sec_tok["gpt"]))
        hdr_claude = max(0, int(full_tok["claude"]) - sum_claude, int(sec_tok["claude"]))
        prev_offset = int(plan.get("line_offset") or 0)
        if track_lines and prev_offset == 0 and not had_header_part:
            before = list(full_lines[:block_start])
            while before and not before[-1].strip():
                before.pop()
            before_len = len(before)
            after_idx = kv_end
            while after_idx < len(full_lines) and not full_lines[after_idx].strip():
                after_idx += 1
            usr_delta = after_idx - (before_len + 1 if before_len else 0)
            infer_pos_scope = out.get("protocol") != "boundary"
            for part_entry in non_hdr_parts:
                ls, le = part_entry.get("line_start"), part_entry.get("line_end")
                if isinstance(ls, int) and isinstance(le, int):
                    if le <= before_len:
                        if infer_pos_scope:
                            part_entry["scope"] = "system"
                    elif ls > before_len:
                        if infer_pos_scope:
                            part_entry["scope"] = "user"
                        if usr_delta:
                            part_entry["line_start"] = ls + usr_delta
                            part_entry["line_end"] = le + usr_delta
        sys_parts, usr_parts = classify_bundle_parts_for_api({"parts": non_hdr_parts})
        hdr_part: dict[str, object] = {
            "index": len(sys_parts) + 1,
            "kind": "header",
            "name": "Session",
            "chain": [],
            "scope": "user",
            "lines": hdr_lines,
            "chars": hdr_chars,
            "bytes": hdr_bytes,
            "gpt": hdr_gpt,
            "claude": hdr_claude,
            "line_start": block_start + 1,
            "line_end": kv_end,
        }
        old_to_new: dict[int, int] = {}
        ordered: list[dict[str, object]] = []
        for qp in sys_parts:
            old_idx = qp.get("index")
            new_idx = len(ordered) + 1
            if isinstance(old_idx, int):
                old_to_new[old_idx] = new_idx
            qp["index"] = new_idx
            qp["scope"] = "system"
            ordered.append(qp)
        ordered.append(hdr_part)
        for qp in usr_parts:
            old_idx = qp.get("index")
            new_idx = len(ordered) + 1
            if isinstance(old_idx, int):
                old_to_new[old_idx] = new_idx
            qp["index"] = new_idx
            qp["scope"] = "user"
            ordered.append(qp)
        out["parts"] = ordered
        out["part_count"] = len(ordered)
        out["lines"] = sum_lines + hdr_lines
        out["chars"] = sum_chars + hdr_chars
        out["bytes"] = sum_bytes + hdr_bytes
        out["gpt"] = sum_gpt + hdr_gpt
        out["claude"] = sum_claude + hdr_claude
        out["gpt_exact"] = bool(full_tok["gpt_exact"])
        out["line_offset"] = kv_end
        if not had_header_part and "warnings" in out:
            out["warnings"] = _remap_plan_warnings(out.get("warnings"), old_to_new)
        _recompute_share_pct(out)
        return out

    if detect_headers:
        try:
            preamble_headers, _ = parse_stdin_preamble(full_text)
        except Exception:
            preamble_headers = []
        prefix, offset = _preamble_prefix_and_offset(full_text)
    else:
        preamble_headers, prefix, offset = [], "", 0
    pre_tok = count_tokens(prefix.encode("utf-8")) if prefix else {}

    def _hdr_val(key: str, sum_val: int) -> int:
        return max(0, int(full_tok[key]) - sum_val, int(pre_tok.get(key) or 0))

    has_leading_headers = bool(preamble_headers)
    hdr_lines = _hdr_val("lines", sum_lines) if has_leading_headers else 0
    hdr_chars = _hdr_val("chars", sum_chars) if has_leading_headers else 0
    hdr_bytes = _hdr_val("bytes", sum_bytes) if has_leading_headers else 0
    hdr_gpt = _hdr_val("gpt", sum_gpt) if has_leading_headers else 0
    hdr_claude = _hdr_val("claude", sum_claude) if has_leading_headers else 0
    if has_leading_headers and (hdr_lines > 0 or hdr_chars > 0):
        out["lines"] = sum_lines + hdr_lines
        out["chars"] = sum_chars + hdr_chars
        out["bytes"] = sum_bytes + hdr_bytes
        out["gpt"] = sum_gpt + hdr_gpt
        out["claude"] = sum_claude + hdr_claude
        out["gpt_exact"] = bool(full_tok["gpt_exact"])
        hdr_end = max(1, offset) if offset > 0 else max(1, len(prefix.splitlines()))
        hdr_part = {
            "index": 1,
            "kind": "header",
            "name": "Headers & spacing",
            "chain": [],
            "scope": "user",
            "lines": hdr_lines,
            "chars": hdr_chars,
            "bytes": hdr_bytes,
            "gpt": hdr_gpt,
            "claude": hdr_claude,
            "line_start": 1,
            "line_end": hdr_end,
        }
        old_to_new = {}
        shifted_parts: list[dict[str, object]] = [hdr_part]
        for idx_p, p in enumerate(non_hdr_parts, 2):
            qp = dict(p)
            if isinstance(qp.get("index"), int):
                old_to_new[int(qp["index"])] = idx_p
            qp["index"] = idx_p
            shifted_parts.append(qp)
        out["parts"] = shifted_parts
        out["part_count"] = len(shifted_parts)
        if not had_header_part and "warnings" in out:
            out["warnings"] = _remap_plan_warnings(out.get("warnings"), old_to_new)
    else:
        renumbered: list[dict[str, object]] = []
        for idx_p, p in enumerate(non_hdr_parts, 1):
            qp = dict(p)
            qp["index"] = idx_p
            renumbered.append(qp)
        out["parts"] = renumbered
        out["part_count"] = len(renumbered)
        out["lines"] = sum_lines
        out["chars"] = sum_chars
        out["bytes"] = sum_bytes
        out["gpt"] = sum_gpt
        out["claude"] = sum_claude
    _recompute_share_pct(out)
    if track_lines:
        out = _shift_part_ranges(out, _body_line_offset(full_text))
    return out


def _build_bundle_plan(
    protocol: str,
    boundary: str | None,
    raw_parts: list[tuple[dict[str, object], list[str]]],
) -> dict[str, object]:
    parts: list[dict[str, object]] = []
    part_texts: list[str] = []
    part_lines_list: list[list[str]] = []
    total_lines = 0
    total_chars = 0
    total_bytes = 0
    total_gpt = 0
    total_claude = 0
    gpt_exact = False
    allow_agents_fb = True

    for idx, (meta, part_lines) in enumerate(raw_parts, 1):
        part_text = "\n".join(part_lines) + ("\n" if part_lines else "")
        part_texts.append(part_text)
        part_lines_list.append(part_lines)
        tok = count_tokens(part_text.encode("utf-8"))
        gpt_exact = bool(tok["gpt_exact"])
        lines_cnt = int(tok["lines"])
        chars_cnt = int(tok["chars"])
        bytes_cnt = int(tok["bytes"])
        gpt_cnt = int(tok["gpt"])
        claude_cnt = int(tok["claude"])

        entry: dict[str, object] = {
            "index": idx,
            "kind": normalize_fragment_kind(meta.get("kind"), default="part"),
        }
        if meta.get("scope"):
            entry["scope"] = str(meta["scope"]).strip().lower()
        if meta.get("id"):
            entry["id"] = str(meta["id"])
        name_val = str(meta.get("name") or meta.get("id") or "")
        if name_val:
            entry["name"] = name_val
        if "chain" in meta and isinstance(meta.get("chain"), (list, tuple)):
            entry["chain"] = [str(x).strip() for x in meta["chain"] if str(x).strip()]
        if meta.get("group"):
            entry["group"] = str(meta["group"])
        if meta.get("via"):
            entry["via"] = str(meta["via"])
        rc_val = meta.get("rc")
        if isinstance(rc_val, (int, float)) and not isinstance(rc_val, bool):
            entry["rc"] = int(rc_val)
        ms_val = meta.get("ms")
        if isinstance(ms_val, (int, float)) and not isinstance(ms_val, bool):
            ms_f = float(ms_val)
            entry["ms"] = int(round(ms_f)) if ms_f.is_integer() else ms_f
        entry["lines"] = lines_cnt
        entry["chars"] = chars_cnt
        entry["bytes"] = bytes_cnt
        entry["gpt"] = gpt_cnt
        entry["claude"] = claude_cnt
        resolved_scope, used_fb = _resolve_default_part_scope(entry, allow_root_agents_fallback=allow_agents_fb)
        if used_fb:
            allow_agents_fb = False
        entry["scope"] = resolved_scope

        total_lines += lines_cnt
        total_chars += chars_cnt
        total_bytes += bytes_cnt
        total_gpt += gpt_cnt
        total_claude += claude_cnt
        parts.append(entry)

    plan: dict[str, object] = {
        "protocol": protocol,
        "boundary": boundary or None,
        "part_count": len(parts),
        "lines": total_lines,
        "chars": total_chars,
        "bytes": total_bytes,
        "gpt": total_gpt,
        "claude": total_claude,
        "gpt_exact": gpt_exact,
        "parts": parts,
        "warnings": analyze_bundle_warnings(
            parts,
            part_texts=part_texts,
            part_lines_list=part_lines_list,
            total_gpt=total_gpt,
        ),
    }
    _recompute_share_pct(plan)
    return plan


def _split_section_fallback(norm_text: str, boundary_val: str | None) -> tuple[str, dict[str, object]]:
    clean_body = norm_text.strip("\n")
    if not clean_body.strip():
        return "", _build_bundle_plan("empty", boundary_val, [])

    lines = clean_body.splitlines()
    raw_sections: list[tuple[str | None, list[str]]] = []
    cur_title: str | None = None
    cur_lines: list[str] = []
    saw_section = False

    for line in lines:
        stripped_line = line.strip()
        m = SECTION_HEADER_RE.match(stripped_line)
        if m and not SESSION_SECTION_RE.match(stripped_line):
            if saw_section or any(x.strip() for x in cur_lines):
                while cur_lines and not cur_lines[-1].strip():
                    cur_lines.pop()
                raw_sections.append((cur_title, cur_lines))
            saw_section = True
            cur_title = m.group(1).strip()
            cur_lines = [line]
        else:
            cur_lines.append(line)

    if saw_section or any(x.strip() for x in cur_lines):
        while cur_lines and not cur_lines[-1].strip():
            cur_lines.pop()
        raw_sections.append((cur_title, cur_lines))

    protocol = "sections" if saw_section else "body"
    raw_parts: list[tuple[dict[str, object], list[str]]] = []
    for idx, (sec_title, sec_lines) in enumerate(raw_sections):
        meta = _infer_section_meta(sec_title, is_sections=saw_section, is_preamble=(idx == 0))
        raw_parts.append((meta, sec_lines))
    plan = _build_bundle_plan(protocol, boundary_val, raw_parts)
    _assign_part_ranges(plan, raw_parts, clean_body, collapse_blanks=False)
    if clean_body:
        plan = reconcile_bundle_plan(plan, clean_body + "\n", track_lines=False, detect_headers=False)
    return clean_body, plan


def _collect_unframed_parts(
    unframed_lines: list[str],
    *,
    is_first: bool,
) -> list[tuple[dict[str, object], list[str]]]:
    real_unframed = [ln for ln in unframed_lines if not SECTION_HEADER_RE.match(ln.strip())]
    while real_unframed and not real_unframed[0].strip():
        real_unframed.pop(0)
    while real_unframed and not real_unframed[-1].strip():
        real_unframed.pop()
    if any(x.strip() for x in real_unframed):
        return [(_infer_section_meta(None, is_sections=True, is_preamble=is_first), real_unframed)]
    return []


def _parse_boundary_part_meta(raw_json: str | None) -> dict[str, object]:
    if not raw_json:
        return {}
    try:
        parsed = json.loads(raw_json)
    except ValueError:
        return {"kind": "part"}
    if not isinstance(parsed, dict):
        return {}
    meta = dict(parsed)
    if "kind" in meta:
        meta["kind"] = normalize_fragment_kind(meta.get("kind"), default="part")
    return meta


def _scan_boundary_fragments(
    norm_text: str,
    boundary_val: str,
) -> tuple[list[dict[str, object]], list[str], list[dict[str, object]]] | None:
    esc = re.escape(boundary_val)
    part_re = re.compile(rf"^\s*<!--\s*bundle:{esc}:part(?:\s+(\{{.*\}}))?\s*-->\s*$")
    end_re = re.compile(rf"^\s*<!--\s*bundle:{esc}:end\s*-->\s*$")

    cand_items: list[dict[str, object]] = []
    stripped_lines: list[str] = []
    part_spans: list[tuple[int, int] | None] = []
    cur_start = 0
    in_part = False
    cur_meta: dict[str, object] = {}
    cur_lines: list[str] = []
    cur_open: str | None = None
    cur_prefix: list[str] = []
    cur_blank = False
    unframed: list[str] = []
    found_markers = 0

    def _flush_unframed() -> tuple[list[str], bool]:
        nonlocal unframed
        uf = unframed
        unframed = []
        for m_uf, l_uf in _collect_unframed_parts(uf, is_first=(len(cand_items) == 0)):
            cand_items.append({
                "meta": m_uf,
                "part_lines": l_uf,
                "prefix_lines": [],
                "open_marker": None,
                "close_marker": None,
                "had_blank": True,
            })
            part_spans.append(None)
        sec_pfx = [ln for ln in uf if SECTION_HEADER_RE.match(ln.strip())]
        had_b = (len(cand_items) > 0) and any(not ln.strip() for ln in uf)
        return sec_pfx, had_b

    for line in norm_text.splitlines():
        m_part = part_re.match(line)
        if m_part:
            found_markers += 1
            if in_part:
                cand_items.append({
                    "meta": cur_meta,
                    "part_lines": cur_lines,
                    "prefix_lines": cur_prefix,
                    "open_marker": cur_open,
                    "close_marker": None,
                    "had_blank": cur_blank,
                })
                part_spans.append((cur_start, len(stripped_lines)))
                cur_prefix, cur_blank = [], False
            else:
                cur_prefix, cur_blank = _flush_unframed()
            in_part = True
            cur_open = line
            cur_start = len(stripped_lines)
            cur_lines = []
            cur_meta = _parse_boundary_part_meta(m_part.group(1))
            continue
        if end_re.match(line):
            found_markers += 1
            if in_part:
                cand_items.append({
                    "meta": cur_meta,
                    "part_lines": cur_lines,
                    "prefix_lines": cur_prefix,
                    "open_marker": cur_open,
                    "close_marker": line,
                    "had_blank": cur_blank,
                })
                part_spans.append((cur_start, len(stripped_lines)))
                in_part = False
                cur_meta, cur_lines, cur_open, cur_prefix, cur_blank = {}, [], None, [], False
            continue
        stripped_lines.append(line)
        if in_part:
            cur_lines.append(line)
        else:
            unframed.append(line)

    if in_part:
        cand_items.append({
            "meta": cur_meta,
            "part_lines": cur_lines,
            "prefix_lines": cur_prefix,
            "open_marker": cur_open,
            "close_marker": None,
            "had_blank": cur_blank,
        })
        part_spans.append((cur_start, len(stripped_lines)))
    else:
        _flush_unframed()

    if found_markers == 0:
        return None
    raw_pairs = [(it["meta"], it["part_lines"]) for it in cand_items]  # type: ignore[misc]
    kept_pairs, dedup_stripped, dedup_warns = _dedupe_fragments(raw_pairs, part_spans, stripped_lines)
    kept_ids = {id(pl) for _, pl in kept_pairs}
    kept_items = [it for it in cand_items if id(it["part_lines"]) in kept_ids]
    return kept_items, dedup_stripped, dedup_warns


def parse_bundle_fragments(body_text: str, boundary: str | None = None) -> tuple[str, dict[str, object]]:
    if not body_text:
        return "", _build_bundle_plan("empty", boundary, [])

    norm_text = body_text.replace("\r\n", "\n")
    boundary_val = (boundary or "").strip() or None

    if boundary_val:
        scanned = _scan_boundary_fragments(norm_text, boundary_val)
        if scanned is not None:
            kept_items, stripped_lines, dedup_warns = scanned
            raw_parts = [(dict(it["meta"]), list(it["part_lines"])) for it in kept_items]  # type: ignore[arg-type]
            clean_body = re.sub(r"\n{3,}", "\n\n", "\n".join(stripped_lines)).strip("\n")
            plan = _build_bundle_plan("boundary", boundary_val, raw_parts)
            plan["warnings"] = dedup_warns + list(plan["warnings"])  # type: ignore[arg-type]
            _assign_part_ranges(plan, raw_parts, clean_body, collapse_blanks=True)
            if clean_body:
                plan = reconcile_bundle_plan(plan, clean_body + "\n", track_lines=False, detect_headers=False)
            return clean_body, plan

    return _split_section_fallback(norm_text, boundary_val)


def _assign_scoped_ranges(
    entries: list[dict[str, object]],
    part_lines_list: list[list[str]],
    hay_lines: list[str],
    lo: int,
    hi: int,
    *,
    collapse_blanks: bool,
) -> None:
    cursor = lo
    for entry, part_lines in zip(entries, part_lines_list):
        seq = _collapse_blank_runs(part_lines) if collapse_blanks else list(part_lines)
        while seq and not seq[0].strip():
            seq.pop(0)
        while seq and not seq[-1].strip():
            seq.pop()
        if not seq:
            continue
        span = len(seq)
        for pos in range(cursor, hi - span + 1):
            if hay_lines[pos] == seq[0] and hay_lines[pos : pos + span] == seq:
                entry["line_start"] = pos + 1
                entry["line_end"] = pos + span
                cursor = pos + span
                break


def assemble_scoped_bundle(
    raw_body: str,
    session_header_lines: list[str],
    *,
    boundary: str | None = None,
) -> tuple[str, str, dict[str, object]]:
    norm_text = (raw_body or "").replace("\r\n", "\n")
    boundary_val = (boundary or "").strip() or None
    session_block = "\n".join(["===== Session =====", *session_header_lines]) if session_header_lines else ""

    items: list[dict[str, object]] = []
    dedup_warns: list[dict[str, object]] = []
    protocol = "empty"

    if boundary_val and norm_text.strip():
        scanned = _scan_boundary_fragments(norm_text, boundary_val)
        if scanned is not None:
            protocol = "boundary"
            items, _, dedup_warns = scanned

    if protocol != "boundary" and norm_text.strip():
        clean_fb, plan_fb = _split_section_fallback(norm_text, boundary_val)
        protocol = str(plan_fb.get("protocol") or "empty")
        lines = clean_fb.splitlines()
        for p in plan_fb.get("parts") or []:
            if isinstance(p, dict):
                ls, le = p.get("line_start"), p.get("line_end")
                pl = lines[int(ls) - 1 : int(le)] if isinstance(ls, int) and isinstance(le, int) else []
                items.append({
                    "meta": dict(p),
                    "part_lines": pl,
                    "prefix_lines": [],
                    "open_marker": None,
                    "close_marker": None,
                    "had_blank": True,
                })

    if not items:
        full_text = (session_block + "\n") if session_block else ""
        empty_plan = _build_bundle_plan("empty", boundary_val, [])
        empty_span = (0, 1, len(session_block.splitlines()), True) if session_block else None
        return (
            full_text,
            full_text,
            (reconcile_bundle_plan(empty_plan, full_text, session_span=empty_span) if full_text else empty_plan),
        )

    raw_parts_in = [(dict(it["meta"]), list(it["part_lines"])) for it in items]  # type: ignore[arg-type]
    plan = _build_bundle_plan(protocol, boundary_val, raw_parts_in)
    if dedup_warns:
        plan["warnings"] = dedup_warns + list(plan["warnings"])  # type: ignore[arg-type]
    plan_parts = [dict(p) for p in (plan.get("parts") or []) if isinstance(p, dict)]

    def _is_sys_rule_idx(i: int) -> bool:
        p = plan_parts[i]
        return p.get("scope") == "system" and normalize_fragment_kind(p.get("kind")) in ("rule", "rules")

    sys_rules_i = [i for i in range(len(plan_parts)) if _is_sys_rule_idx(i)]
    sys_other_i = [
        i for i, p in enumerate(plan_parts)
        if p.get("scope") == "system" and not _is_sys_rule_idx(i)
    ]
    usr_i = [i for i, p in enumerate(plan_parts) if p.get("scope") != "system"]
    sys_i = [*sys_rules_i, *sys_other_i]

    def _stitch(indices: list[int], *, raw: bool) -> str:
        pieces: list[str] = []
        prev_idx: int | None = None
        prev_trailing_blank = False
        for idx in indices:
            it = items[idx]
            raw_pl = list(it["part_lines"])  # type: ignore[arg-type]
            had_leading_blank = bool(raw_pl and not raw_pl[0].strip())
            had_trailing_blank = bool(raw_pl and not raw_pl[-1].strip())
            pl = list(raw_pl)
            if not raw:
                if protocol == "boundary":
                    pl = _collapse_blank_runs(pl)
                while pl and not pl[0].strip():
                    pl.pop(0)
                while pl and not pl[-1].strip():
                    pl.pop()
            pfx = list(it["prefix_lines"])  # type: ignore[arg-type]
            blk: list[str] = list(pfx)
            if raw and it["open_marker"] is not None:
                blk.append(str(it["open_marker"]))
                blk.extend(pl)
                close_mk = it["close_marker"] or (f"<!-- bundle:{boundary_val}:end -->" if boundary_val else None)
                if close_mk is not None:
                    blk.append(str(close_mk))
            else:
                blk.extend(pl)
            if not blk:
                continue
            btxt = "\n".join(blk)
            if not pieces:
                pieces.append(btxt)
            else:
                assert prev_idx is not None
                single_nl = (
                    _is_sys_rule_idx(prev_idx)
                    and _is_sys_rule_idx(idx)
                    and (prev_idx + 1 == idx)
                    and not bool(it["had_blank"])
                    and not prev_trailing_blank
                    and not had_leading_blank
                    and not pfx
                )
                pieces.append(("\n" if single_nl else "\n\n") + btxt)
            prev_idx = idx
            prev_trailing_blank = had_trailing_blank
        joined = "".join(pieces)
        if not raw and protocol == "boundary":
            joined = re.sub(r"\n{3,}", "\n\n", joined)
        return joined.strip("\n")

    sys_clean = _stitch(sys_i, raw=False)
    usr_clean = _stitch(usr_i, raw=False)
    sys_raw = _stitch(sys_i, raw=True)
    usr_raw = _stitch(usr_i, raw=True)

    clean_chunks = [c for c in (sys_clean, session_block, usr_clean) if c]
    raw_chunks = [c for c in (sys_raw, session_block, usr_raw) if c]
    full_text = ("\n\n".join(clean_chunks) + "\n") if clean_chunks else ""
    raw_full_text = ("\n\n".join(raw_chunks) + "\n") if raw_chunks else ""

    full_lines = full_text.splitlines()
    sys_entries = [plan_parts[i] for i in sys_i]
    usr_entries = [plan_parts[i] for i in usr_i]
    collapse = protocol == "boundary"
    exact_span: tuple[int, int, int, bool] | None = None
    if session_block:
        b_start = (len(sys_clean.splitlines()) + 1) if sys_clean else 0
        kv_end = b_start + len(session_block.splitlines())
        exact_span = (b_start, b_start + 1, kv_end, True)
        _assign_scoped_ranges(
            sys_entries, [list(items[i]["part_lines"]) for i in sys_i], full_lines, 0, b_start, collapse_blanks=collapse  # type: ignore[arg-type]
        )
        _assign_scoped_ranges(
            usr_entries, [list(items[i]["part_lines"]) for i in usr_i], full_lines, kv_end, len(full_lines), collapse_blanks=collapse  # type: ignore[arg-type]
        )
        plan["line_offset"] = kv_end
    else:
        _assign_scoped_ranges(
            [*sys_entries, *usr_entries],
            [list(items[i]["part_lines"]) for i in (*sys_i, *usr_i)],  # type: ignore[arg-type]
            full_lines, 0, len(full_lines), collapse_blanks=collapse,
        )
        plan["line_offset"] = 0
    plan["parts"] = [*sys_entries, *usr_entries]
    plan = reconcile_bundle_plan(plan, full_text, session_span=exact_span)
    return full_text, raw_full_text, plan


def _is_trailing_root_prompt_part(entry: dict[str, object]) -> bool:
    return normalize_fragment_kind(entry.get("kind")) == "prompt" and not _resolve_part_chain(entry)


def refresh_bundle_plan_after_edit(
    prev_plan: dict[str, object] | None,
    parsed_plan: dict[str, object],
    text: str,
    *,
    expected_session: str | None = None,
    session_span: object = _SPAN_UNSET,
) -> dict[str, object] | None:
    if not (
        isinstance(prev_plan, dict)
        and prev_plan.get("protocol") == "boundary"
        and parsed_plan.get("protocol") != "boundary"
    ):
        return None
    prev_parts = _ensure_parts_scope([dict(p) for p in (prev_plan.get("parts") or []) if isinstance(p, dict)])
    non_hdr = [p for p in prev_parts if str(p.get("kind") or "") != "header"]
    if not non_hdr:
        return None
    has_trailing_root_prompt = _is_trailing_root_prompt_part(prev_parts[-1])
    fixed_parts = prev_parts[:-1] if has_trailing_root_prompt else prev_parts
    lines = text.splitlines()
    span: tuple[int, int, int, bool] | None = (
        _find_session_header_span(
            lines,
            expected_session=expected_session,
            hint_range=_header_part_line_range({"bundle_plan": prev_plan}),
        )
        if session_span is _SPAN_UNSET
        else session_span  # type: ignore[assignment]
    )
    prev_hdr = next((p for p in prev_parts if str(p.get("kind") or "") == "header"), None)
    prev_hdr_end = prev_hdr.get("line_end") if isinstance(prev_hdr, dict) else None
    new_hdr_end = span[2] if (span is not None and span[3]) else _body_line_offset(text)
    hdr_delta = (
        (new_hdr_end - prev_hdr_end)
        if (isinstance(prev_hdr_end, int) and prev_hdr_end > 0 and new_hdr_end > 0)
        else 0
    )
    if hdr_delta:
        shifted_fixed: list[dict[str, object]] = []
        for p in fixed_parts:
            qp = dict(p)
            if str(qp.get("kind") or "") != "header":
                ls, le = qp.get("line_start"), qp.get("line_end")
                if isinstance(ls, int) and isinstance(le, int) and isinstance(prev_hdr_end, int) and ls > prev_hdr_end:
                    qp["line_start"] = ls + hdr_delta
                    qp["line_end"] = le + hdr_delta
            shifted_fixed.append(qp)
        fixed_parts = shifted_fixed
        non_hdr = [p for p in fixed_parts if str(p.get("kind") or "") != "header"]
        if has_trailing_root_prompt:
            non_hdr.append(dict(prev_parts[-1]))
    last_fixed_end = 0
    for p in fixed_parts:
        if str(p.get("kind") or "") == "header":
            last_fixed_end = max(last_fixed_end, new_hdr_end)
            continue
        ls, le = p.get("line_start"), p.get("line_end")
        if not isinstance(ls, int) or not isinstance(le, int) or ls < 1 or le > len(lines):
            return None
        last_fixed_end = max(last_fixed_end, int(le))
    if last_fixed_end <= 0 or last_fixed_end > len(lines):
        return None
    tail_start = last_fixed_end + 1
    while tail_start <= len(lines) and not lines[tail_start - 1].strip():
        tail_start += 1
    tail_end = len(lines)
    while tail_end >= tail_start and not lines[tail_end - 1].strip():
        tail_end -= 1
    if tail_start > tail_end:
        return None
    tail_lines = lines[tail_start - 1 : tail_end]
    first_tail = tail_lines[0].strip()
    m_sec = SECTION_HEADER_RE.match(first_tail)
    if not (m_sec and m_sec.group(1).strip().lower() == "prompt"):
        return None
    p_text = "\n".join(tail_lines) + "\n"
    tok = count_tokens(p_text.encode("utf-8"))
    if has_trailing_root_prompt and _is_trailing_root_prompt_part(non_hdr[-1]):
        p_entry = dict(non_hdr[-1])
        non_hdr[-1] = p_entry
    else:
        p_entry = {"kind": "prompt", "name": "Prompt", "chain": [], "scope": "user"}
        non_hdr.append(p_entry)
    p_entry["scope"] = "user"
    p_entry["lines"] = int(tok["lines"])
    p_entry["chars"] = int(tok["chars"])
    p_entry["bytes"] = int(tok["bytes"])
    p_entry["gpt"] = int(tok["gpt"])
    p_entry["claude"] = int(tok["claude"])
    p_entry["line_start"] = tail_start
    p_entry["line_end"] = tail_end
    kept_plan = dict(prev_plan)
    kept_plan["parts"] = non_hdr
    kept_plan["line_offset"] = new_hdr_end
    return reconcile_bundle_plan(kept_plan, text, track_lines=False, session_span=span)


def refresh_bundle_plan_meta(sdir: Path, bundle_path: Path) -> None:
    if not bundle_path.is_file():
        return
    text = bundle_path.read_text(encoding="utf-8", errors="replace")
    meta = read_session_meta(sdir)
    prev_plan = meta.get("bundle_plan") if isinstance(meta.get("bundle_plan"), dict) else None
    hint_range = _header_part_line_range(meta)
    meta_hdrs = _meta_header_items_from_dict(meta)
    boundary = get_bundle_boundary(meta_hdrs)
    raw_b = boundary if _has_raw_boundary_markers(text, boundary) else None
    sess_hdrs, body, had_sec, text_span = _split_bundle_session_span(
        text, boundary=raw_b, expected_session=sdir.name, hint_range=hint_range
    )
    hdr_lines = [f"{k}: {v}" for k, v in sess_hdrs]
    raw_path = sdir / "0.raw"
    if boundary and had_sec:
        clean_full, raw_full, assembled = assemble_scoped_bundle(body, hdr_lines, boundary=boundary)
        if assembled.get("protocol") == "boundary":
            write_private(raw_path, raw_full, overwrite=True)
            write_private(bundle_path, clean_full, overwrite=True)
            update_session_meta(sdir, bundle_plan=assembled)
            return
    clean_body, parsed_plan = parse_bundle_fragments(body, boundary=boundary)
    if boundary and parsed_plan.get("protocol") == "boundary":
        if had_sec:
            clean_full, raw_full, plan = assemble_scoped_bundle(body, hdr_lines, boundary=boundary)
            write_private(raw_path, raw_full, overwrite=True)
            write_private(bundle_path, clean_full, overwrite=True)
        else:
            write_private(raw_path, text, overwrite=True)
            hdr_block = "\n".join(hdr_lines) + "\n" if hdr_lines else ""
            text = hdr_block + ("\n" + clean_body + "\n" if (hdr_block and clean_body) else (clean_body + "\n" if clean_body else ""))
            write_private(bundle_path, text, overwrite=True)
            top_span = (0, 0, len(hdr_lines), False) if hdr_lines else None
            plan = reconcile_bundle_plan(parsed_plan, text, session_span=top_span)
        update_session_meta(sdir, bundle_plan=plan)
        return
    if raw_path.is_file() and boundary:
        raw_text = raw_path.read_text(encoding="utf-8", errors="replace")
        _, raw_body, raw_had_sec = split_bundle_session_section(raw_text, boundary=boundary, expected_session=sdir.name)
        if had_sec or raw_had_sec:
            exp_clean, new_raw, raw_plan = assemble_scoped_bundle(raw_body, hdr_lines, boundary=boundary)
            if raw_plan.get("protocol") == "boundary" and exp_clean.strip() == text.strip():
                write_private(raw_path, new_raw, overwrite=True)
                if exp_clean != text:
                    write_private(bundle_path, exp_clean, overwrite=True)
                update_session_meta(sdir, bundle_plan=raw_plan)
                return
        else:
            raw_clean_body, raw_plan = parse_bundle_fragments(raw_body, boundary=boundary)
            if raw_plan.get("protocol") == "boundary" and raw_clean_body == body:
                hdr_block = "\n".join(hdr_lines) + "\n" if hdr_lines else ""
                new_raw = hdr_block + ("\n" + raw_body.strip("\n") + "\n" if (hdr_block and raw_body.strip()) else (raw_body.strip("\n") + "\n" if raw_body.strip() else ""))
                write_private(raw_path, new_raw, overwrite=True)
                plan = reconcile_bundle_plan(raw_plan, text, session_span=text_span)
                update_session_meta(sdir, bundle_plan=plan)
                return
    reconciled_edit = refresh_bundle_plan_after_edit(
        prev_plan, parsed_plan, text, expected_session=sdir.name, session_span=text_span
    )
    if reconciled_edit is not None:
        update_session_meta(sdir, bundle_plan=reconciled_edit)
        return
    raw_path.unlink(missing_ok=True)
    plan = reconcile_bundle_plan(parsed_plan, text, session_span=text_span)
    update_session_meta(sdir, bundle_plan=plan)


def _enrich_bundle_plan(
    plan: dict[str, object],
    full_text: str | None = None,
    *,
    expected_session: str | None = None,
    hint_range: tuple[int, int] | None = None,
    session_span: object = _SPAN_UNSET,
) -> dict[str, object]:
    out = dict(plan)
    parts = _ensure_parts_scope([dict(p) for p in (out.get("parts") or []) if isinstance(p, dict)])
    for p in parts:
        p["chars"] = int(p.get("chars", 0) or 0)
    out["parts"] = parts
    if out.get("chars") is None:
        out["chars"] = sum(_part_chars(p) for p in parts)
    has_hdr_part = any(str(p.get("kind") or "") == "header" for p in parts)
    if full_text is not None and not has_hdr_part:
        resolved_span = (
            _find_session_header_span(
                full_text.replace("\r\n", "\n").splitlines(),
                expected_session=expected_session,
                hint_range=hint_range,
            )
            if session_span is _SPAN_UNSET
            else session_span
        )
        out = reconcile_bundle_plan(out, full_text, session_span=resolved_span)
    if "warnings" not in out:
        out["warnings"] = analyze_bundle_warnings(parts, total_gpt=int(out.get("gpt") or 0))
    return out


def load_session_bundle_plan(sdir: Path | None, bundle_path: Path | None = None) -> dict[str, object] | None:
    meta = read_session_meta(sdir) if sdir is not None else {}
    raw_plan = meta.get("bundle_plan")
    exp_sess = sdir.name if sdir is not None else None
    hint_range = _header_part_line_range(meta)
    bpath = bundle_path if bundle_path is not None else (sdir / "0" if sdir is not None else None)
    btext = bpath.read_text(encoding="utf-8", errors="replace") if (bpath is not None and bpath.is_file()) else None
    if isinstance(raw_plan, dict) and "parts" in raw_plan and "warnings" in raw_plan:
        return _enrich_bundle_plan(raw_plan, full_text=btext, expected_session=exp_sess, hint_range=hint_range)
    if btext is not None:
        meta_hdrs = _meta_header_items_from_dict(meta)
        boundary = get_bundle_boundary(meta_hdrs)
        raw_b = boundary if _has_raw_boundary_markers(btext, boundary) else None
        _, body, _, span = _split_bundle_session_span(
            btext,
            boundary=raw_b,
            expected_session=exp_sess,
            hint_range=hint_range,
        )
        _, parsed_plan = parse_bundle_fragments(body, boundary=boundary)
        if isinstance(raw_plan, dict) and raw_plan.get("protocol") == "boundary" and parsed_plan.get("protocol") != "boundary":
            return _enrich_bundle_plan(raw_plan, full_text=btext, session_span=span)
        return reconcile_bundle_plan(parsed_plan, btext, session_span=span)
    if isinstance(raw_plan, dict):
        return _enrich_bundle_plan(raw_plan, expected_session=exp_sess, hint_range=hint_range)
    return None


def _is_embedded_run_rule_part(part: dict[str, object]) -> bool:
    kind = normalize_fragment_kind(part.get("kind"))
    if kind not in ("rule", "rules"):
        return False
    ident = str(part.get("id") or part.get("name") or "").strip()
    return bool(ident and EMBEDDED_RULE_ID_RE.search(ident))


def _slice_bundle_parts_with_gaps(
    bundle_text: str,
    parts: list[dict[str, object]],
) -> list[dict[str, object]]:
    """Extract each part's lines from <session>/0 along with any unframed section header in its leading gap."""
    lines = bundle_text.replace("\r\n", "\n").splitlines()
    n_lines = len(lines)
    sliced: list[dict[str, object]] = []
    prev_end = 0

    for part in parts:
        ls = part.get("line_start")
        le = part.get("line_end")
        if not isinstance(ls, int) or not isinstance(le, int) or ls < 1 or le < ls or le > n_lines:
            continue
        gap_lines = lines[prev_end : ls - 1]
        prefix_lines = [ln for ln in gap_lines if ln.strip()]
        had_blank_before = (prev_end == 0) or any(not ln.strip() for ln in gap_lines)
        body_lines = list(lines[ls - 1 : le])
        while body_lines and not body_lines[-1].strip():
            body_lines.pop()
        sliced.append({
            "part": dict(part),
            "prefix_lines": prefix_lines,
            "body_lines": body_lines,
            "had_blank_before": had_blank_before,
        })
        prev_end = le

    return sliced


def split_bundle_by_scope(
    sdir: Path | None = None,
    *,
    bundle_text: str | None = None,
    bundle_plan: dict[str, object] | None = None,
    bash_rule_text: str = "",
    api_rule_text: str = "",
) -> dict[str, object]:
    """Losslessly split <session>/0 using bundle_plan['parts'] into system and initial user scopes.

    Preserves the embedded vitalio/run-block:run Bash rule by default; callers that pass
    api_rule_text (and optionally bash_rule_text) swap that rule fragment once in system.
    """
    if bundle_text is None:
        if sdir is None:
            raise ValueError("split_bundle_by_scope requires either sdir or bundle_text")
        bundle_path = sdir / "0"
        if not bundle_path.is_file():
            raise FileNotFoundError(f"session bundle not found: {bundle_path}")
        bundle_text = bundle_path.read_text(encoding="utf-8", errors="replace")

    if bundle_plan is None:
        if sdir is not None:
            bundle_plan = load_session_bundle_plan(sdir)
        if bundle_plan is None:
            exp_sess = sdir.name if sdir is not None else None
            _, body, _, span = _split_bundle_session_span(bundle_text, expected_session=exp_sess)
            _, parsed_plan = parse_bundle_fragments(body, boundary=None)
            bundle_plan = reconcile_bundle_plan(parsed_plan, bundle_text, session_span=span)

    parts = [dict(p) for p in (bundle_plan.get("parts") or []) if isinstance(p, dict)]
    sliced = _slice_bundle_parts_with_gaps(bundle_text, parts)
    tagged_sys, tagged_usr = classify_bundle_parts_for_api({
        "parts": [{**item["part"], "_slice_idx": idx} for idx, item in enumerate(sliced)],
    })

    want_swap = bool(api_rule_text.strip())
    swapped_rule = False

    rule_items: list[tuple[list[str], bool]] = []
    other_sys_chunks: list[str] = []
    user_chunks: list[str] = []

    system_parts: list[dict[str, object]] = []
    user_parts: list[dict[str, object]] = []

    for tagged in tagged_sys:
        item = sliced[int(tagged["_slice_idx"])]
        part = dict(item["part"])
        system_parts.append(part)
        prefix_lines = list(item["prefix_lines"])
        body_lines = list(item["body_lines"])
        had_blank = bool(item["had_blank_before"])
        kind = normalize_fragment_kind(part.get("kind"), default="part")
        if kind in ("rule", "rules"):
            if not swapped_rule and want_swap and _is_embedded_run_rule_part(part):
                if body_lines and SECTION_HEADER_RE.match(body_lines[0].strip()):
                    prefix_lines.append(body_lines[0])
                full_rule_lines = [*prefix_lines, *api_rule_text.splitlines()]
                swapped_rule = True
            else:
                full_rule_lines = [*prefix_lines, *body_lines]
                if not swapped_rule and want_swap and bash_rule_text.strip():
                    joined_rule = "\n".join(full_rule_lines)
                    if bash_rule_text in joined_rule:
                        joined_rule = joined_rule.replace(bash_rule_text, api_rule_text, 1)
                        full_rule_lines = joined_rule.splitlines()
                        swapped_rule = True
            if full_rule_lines:
                rule_items.append((full_rule_lines, had_blank))
        else:
            sys_chunk = [*prefix_lines, *body_lines]
            if sys_chunk:
                other_sys_chunks.append("\n".join(sys_chunk))

    for tagged in tagged_usr:
        item = sliced[int(tagged["_slice_idx"])]
        part = dict(item["part"])
        user_parts.append(part)
        chunk_lines = [*item["prefix_lines"], *item["body_lines"]]
        if chunk_lines:
            user_chunks.append("\n".join(chunk_lines))

    rules_pieces: list[str] = []
    for idx, (r_lines, had_blank) in enumerate(rule_items):
        r_text = "\n".join(r_lines)
        if idx == 0:
            rules_pieces.append(r_text)
        else:
            sep = "\n\n" if had_blank else "\n"
            rules_pieces.append(sep + r_text)
    rules_text = "".join(rules_pieces).strip("\n")
    agents_md_text = "\n\n".join(other_sys_chunks).strip("\n")

    system_blocks: list[dict[str, str]] = []
    if rules_text:
        system_blocks.append({"kind": "rule", "type": "text", "text": rules_text})
    if agents_md_text:
        system_blocks.append({"kind": "agents_md", "type": "text", "text": agents_md_text})

    system_text = "\n\n".join(b["text"] for b in system_blocks if b.get("text"))
    user_text = "\n\n".join(user_chunks).strip("\n")

    return {
        "system": system_text,
        "system_blocks": system_blocks,
        "rules_text": rules_text,
        "agents_md_text": agents_md_text,
        "user": user_text,
        "system_parts": system_parts,
        "user_parts": user_parts,
        "swapped_embedded_rule": swapped_rule,
    }


def split_bundle_scope_for_transport(sdir: Path, transport: str | None = None) -> dict[str, object]:
    """Split <session>/0 by scope, swapping the embedded run rule for api_tool transport."""
    if transport is None:
        return split_bundle_by_scope(sdir)
    if transport != "api_tool":
        raise ValueError(f"unsupported transport {transport!r} (expected api_tool)")
    _, bash_rule_text = get_embedded_block_rule()
    _, api_rule_text = get_embedded_api_rule()
    return split_bundle_by_scope(sdir, bash_rule_text=bash_rule_text, api_rule_text=api_rule_text)
