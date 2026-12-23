# --- Unified Bash quote/compound state machine, logical-line folding, and progress markers ---
_PY_NONARG_FLAG_CHARS = "bBdEiIOPqRsStuvx"
PY_HEREDOC_START_RE = re.compile(r"python3?\s+-[^\n]*<<-?['\"]?([A-Za-z0-9_]+)['\"]?")
PY_DASH_C_START_RE = re.compile(r"^python3?(?:\s+-[A-Za-z0-9]+)*\s+-c\s+(['\"])(.*)$")
SHELL_HEREDOC_START_RE = re.compile(r"<<-?\s*['\"]?([A-Za-z_][A-Za-z0-9_]*)['\"]?")
HEREDOC_REDIRECT_TARGET_RE = re.compile(r">>?\s*([^\s;<>&|]+)")
FOR_LOOP_RE = re.compile(r"^for\s+([A-Za-z_][A-Za-z0-9_]*)\s+in\s+([^;\n|&<>]+?)(?:\s*;\s*do)?\s*$")
_DECL_BUILTIN_RE = re.compile(r"^(export|local|readonly|declare|typeset)(?=\s)(.*)$", re.DOTALL)
_DECL_FLAG_RE = re.compile(r"^(?:[-+][aAilurxgnt]+|--)$")
_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_ASSIGN_HEAD_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)(\+?=)(.*)$", re.DOTALL)
_BASH_RESERVED_WORDS = frozenset(
    {
        "if", "then", "else", "elif", "fi",
        "case", "esac", "for", "select", "while", "until",
        "do", "done", "in", "function", "time",
    }
)
_FUNC_NAME_PAT = (
    rf"(?!(?:{'|'.join(sorted(_BASH_RESERVED_WORDS))})\b)"
    r"[A-Za-z_][A-Za-z0-9_.:-]*"
)
_FUNC_DECL_PAT = rf"(?:function\s+{_FUNC_NAME_PAT}(?:\s*\(\s*\))?|{_FUNC_NAME_PAT}\s*\(\s*\))"
_FUNC_HEADER_PAT = rf"{_FUNC_DECL_PAT}\s*[\{{(]?"
_FUNC_HEADER_RE = re.compile(rf"^{_FUNC_HEADER_PAT}$")
_FUNC_INLINE_BODY_RE = re.compile(rf"^{_FUNC_DECL_PAT}\s*([\{{(])(.*)$", re.DOTALL)
_COMPOUND_CLOSER_START_RE = re.compile(
    r"^(?:(?:fi|done|esac|elif|else|\})(?=$|[\s;|&)<>#])|\)|;;&?|;&)"
)
CONTROL_FLOW_SKIP_RE = re.compile(
    rf"^(?:\{{|\}}|do|done|then|else|fi|esac|(?:while|until|if|elif)\s+.+?;\s*(?:do|then)|case\s+.+\s+in|{_FUNC_HEADER_PAT})$",
    re.DOTALL,
)

_DOLLAR = chr(36)
_ANSI_SQ = _DOLLAR + "'"
_CMD_SUB = _DOLLAR + "("
_ARITH_SUB = _DOLLAR + "(("
_PARAM_SUB = _DOLLAR + "{"
_PARAM_OR_ARITH_PREFIXES = (_PARAM_SUB + ":", _ARITH_SUB + ":")
_PARAM_OR_ARITH_FRAMES = (_PARAM_SUB, _ARITH_SUB)

_CB_CASE_WORD_RE = re.compile(r"[^\s;|&()<>#'\"`" + _DOLLAR + r"\\]+")
_CB_ESAC_BOUND_RE = re.compile(r"esac(?=" + _DOLLAR + r"|[\s;|&)<>#])")
_CB_ASGN_PFX_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\+?=")
_CB_FUNC_DECL_RE = re.compile(rf"{_FUNC_DECL_PAT}(?=" + _DOLLAR + r"|[\s\{(#])")
_CB_WORD_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_.:-]*")
_HD_OP_RE = re.compile(r"""<<-?\s*(?:'([A-Za-z0-9_]+)'|"([A-Za-z0-9_]+)"|\\?([A-Za-z0-9_]+))""")
_TENTATIVE_SUBSHELL_KW_RE = re.compile(
    r"(?:case|if|for|while|until|select)(?=\s+(?![-+*/%&|^!<>=?:,)(\s]))"
)

_CMD_BEARING_KINDS = frozenset({_CMD_SUB, "(", "{}", "if", "loop", "case:body"})
_CMD_CONTEXT_KINDS = frozenset({_CMD_SUB, "(", "{}", "if", "loop", "case:body", "pending"})
_BARRIER_PREFIXES = (_PARAM_SUB + ":", _ARITH_SUB + ":", "((:", "arr:")
_COMPOUND_BARRIERS = frozenset({"'", _ANSI_SQ, '"', "sq_dq", "`", "(", _CMD_SUB})
_PAREN_BARRIERS = frozenset({"'", _ANSI_SQ, '"', "sq_dq", "`"})

_DP_CACHE: dict[str, dict[int, tuple[bool, int, bool]]] = {}


def _split_saved_mode(frame: str) -> tuple[str, str | None]:
    return tuple(frame.rsplit("@", 1)) if "@" in frame else (frame, None)  # type: ignore[return-value]


def _frame_kind(frame: str) -> str:
    base = frame.split("@", 1)[0]
    return base[5:] if base.startswith("func:") else base


def _has_enclosing_dq(stack: list[str], *, outer_dq: bool = False) -> bool:
    """Returns True when the top of stack inherits an enclosing double-quote context."""
    for raw_fr in reversed(stack):
        fr = _frame_kind(raw_fr)
        if fr in ('"', "sq_dq"):
            return True
        if fr in _PARAM_OR_ARITH_FRAMES or fr.startswith(_PARAM_OR_ARITH_PREFIXES):
            continue
        return False
    return outer_dq


def _push_compound_frame(work_stack: list[str], frame: str) -> int:
    if work_stack and work_stack[-1].split("@", 1)[0] == "func:pending":
        work_stack[-1] = "func:pending" if frame == "func:pending" else f"func:{frame}"
        return 0
    work_stack.append(frame)
    return 1


def _pop_matching_frame(
    work_stack: list[str],
    match_fn: object,
    stateless: bool,
    *,
    allow_paren_target: bool = False,
) -> tuple[int, str]:
    """Pops up to matching frame within active barrier; returns (delta_closes, popped_target_kind)."""
    barriers = _PAREN_BARRIERS if allow_paren_target else _COMPOUND_BARRIERS
    for idx in range(len(work_stack) - 1, -1, -1):
        kind = _frame_kind(work_stack[idx])
        if match_fn(kind):  # type: ignore[operator]
            del work_stack[idx:]
            return 1, kind
        if kind in barriers or kind.startswith(_BARRIER_PREFIXES):
            return 0, ""
    return (1 if stateless else 0), ""


def _skip_bs_newlines(s: str, pos: int, limit: int) -> int:
    k = pos
    while k + 1 < limit and s[k] == "\\":
        if s[k + 1] == "\n":
            k += 2
        elif k + 2 < limit and s[k + 1 : k + 3] == "\r\n":
            k += 3
        else:
            break
    return k


def _populate_dp_run(
    s: str,
    pos: int,
    limit: int,
    per_s: dict[int, tuple[bool, int, bool]],
) -> tuple[bool, int, bool]:
    run_start = pos + 1 if s[pos] == _DOLLAR else pos
    run_end = run_start
    while run_end < limit and s[run_end] == "(":
        run_end += 1
    k_len = run_end - run_start
    if k_len < 2:
        return False, min(limit, pos + 1), False

    close_idx = [-1] * k_len
    case_tainted = [False] * k_len
    cur_r, p_depth, j, at_bound = k_len - 1, 0, run_end, True

    while j < limit and cur_r >= 0:
        c = s[j]
        if c in " \t\r\n":
            at_bound = True
            j += 1
        elif c == "#" and at_bound:
            nl = s.find("\n", j + 1, limit)
            if nl == -1:
                break
            j, at_bound = nl + 1, True
        elif c == "\\":
            nxt_j = _skip_bs_newlines(s, j, limit)
            if nxt_j > j:
                j = nxt_j
            else:
                j, at_bound = min(limit, j + 2), False
        elif c in ("'", '"', "`") or (c == _DOLLAR and j + 1 < limit and s[j + 1] in ("'", "{", "(")):
            end_a, closed_a = _scan_shell_atom(s, j, limit)
            if not closed_a:
                break
            j, at_bound = end_a, False
        elif (
            c == "c"
            and at_bound
            and s.startswith("case", j, limit)
            and j + 4 < limit
            and (s[j + 4].isspace() or s[j + 4] == "\\")
        ):
            st = ["("] * (p_depth if p_depth > 0 else 1)
            end_p = _scan_shell(s, j, st, end=limit, mode="compound", stop_when_empty=True)[0]
            if st:
                break
            if p_depth > 0:
                p_depth = 0
            else:
                case_tainted[cur_r] = True
                close_idx[cur_r] = end_p - 1
                cur_r -= 1
            j, at_bound = end_p, False
        elif c == "(":
            if j + 1 < limit and s[j + 1] == "(":
                _, in_end, in_closed = _scan_double_paren(s, j, limit)
                if not in_closed:
                    break
                j, at_bound = in_end, False
            else:
                p_depth += 1
                j, at_bound = j + 1, True
        elif c == ")":
            if p_depth > 0:
                p_depth -= 1
            else:
                close_idx[cur_r] = j
                cur_r -= 1
            j, at_bound = j + 1, True
        else:
            at_bound = c in ";|&"
            j += 1

    for r in range(k_len - 2, -1, -1):
        c_outer, c_inner = close_idx[r], close_idx[r + 1]
        if c_inner != -1 and c_outer != -1:
            is_arith = (_skip_bs_newlines(s, c_inner + 1, limit) == c_outer) and (not case_tainted[r + 1])
            res_r = (not is_arith, c_outer + 1, True)
        else:
            res_r = (c_inner != -1, limit, False)
        per_s[run_start + r] = res_r
        if r == 0 and run_start > 0 and s[run_start - 1] == _DOLLAR:
            per_s[run_start - 1] = res_r
    return per_s[pos]


def _scan_double_paren(s: str, pos: int, end: int | None = None) -> tuple[bool, int, bool]:
    """Classifies $(( or (( at pos as (is_subshell, span_end, is_closed) with linear-time memoization."""
    n = len(s)
    limit = n if end is None else min(n, end)
    if pos < 0 or pos >= limit:
        return False, min(limit, max(0, pos)), False
    if s[pos] == _DOLLAR:
        if pos + 2 >= limit or s[pos + 1 : pos + 3] != "((":
            return False, min(limit, pos + 1), False
    elif s[pos] != "(" or pos + 1 >= limit or s[pos + 1] != "(":
        return False, min(limit, pos + 1), False

    per_s = _DP_CACHE.get(s)
    if per_s is not None and pos in per_s:
        c_sub, c_end, c_closed = per_s[pos]
        if (c_closed and c_end <= limit) or (not c_closed and limit == n):
            return per_s[pos]
    elif per_s is None and limit == n:
        if len(_DP_CACHE) >= 32:
            _DP_CACHE.pop(next(iter(_DP_CACHE)))
        per_s = {}
        _DP_CACHE[s] = per_s

    return _populate_dp_run(s, pos, limit, per_s if (limit == n and per_s is not None) else {})


def _is_subshell_double_paren(s: str, pos: int, end: int | None = None) -> bool:
    return _scan_double_paren(s, pos, end)[0]


def _normalize_legacy_frame(fr: str) -> tuple[str, str | None]:
    base, saved = _split_saved_mode(fr)
    if saved is not None:
        return base, saved
    for pfx in (_CMD_SUB + ":", "(:", "case:body:"):
        if base.startswith(pfx) and base[len(pfx) :] in ("cmd", "arg", "decl", "for_head", "asgn_cmd", "asgn_decl"):
            return base[: len(pfx) - 1], base[len(pfx) :]
    return base, None


def _scan_shell(
    s: str,
    start: int,
    stack: list[str],
    *,
    end: int | None = None,
    mode: str = "compound",
    quote_rooted: bool = False,
    stateless: bool = False,
    stop_when_empty: bool = False,
    initial_cmd_pos: bool = True,
    outer_dq: bool = False,
    allow_comments: bool = True,
    events: list[tuple[str, int, int, bool]] | None = None,
) -> tuple[int, int, int]:
    """Pure unified Bash quote/expansion/compound state machine with optional typed span events."""
    limit = len(s) if end is None else min(len(s), end)
    i, opens, closes = start, 0, 0
    pos_mode = "cmd" if initial_cmd_pos else "arg"

    for idx_f, raw_f in enumerate(stack):
        norm_b, norm_m = _normalize_legacy_frame(raw_f)
        if idx_f == len(stack) - 1 and _frame_kind(norm_b) in _CMD_BEARING_KINDS:
            stack[idx_f] = norm_b
            if norm_m is not None and initial_cmd_pos:
                pos_mode = norm_m
        else:
            stack[idx_f] = norm_b if norm_m in (None, "cmd") else f"{norm_b}@{norm_m}"

    at_bound = start == 0 or s[start - 1].isspace() or s[start - 1] in ";|&()"
    atom_ckpt: tuple[int, int, int] | None = None
    cmdsub_ckpts: list[tuple[int, int, int]] = []
    open_lit: tuple[int, str, int, bool] | None = None
    cmd_span_start: int | None = None

    def _in_cmd_ctx() -> bool:
        return not stack or _frame_kind(stack[-1]) in _CMD_CONTEXT_KINDS

    def _flush_cmd_span(pos_end: int) -> None:
        nonlocal cmd_span_start
        if events is not None and cmd_span_start is not None:
            if pos_end > cmd_span_start:
                events.append(("cmd_span", cmd_span_start, pos_end, False))
            cmd_span_start = None

    def _save_pos() -> None:
        if stack:
            base = stack[-1].split("@", 1)[0]
            if _frame_kind(base) in _CMD_BEARING_KINDS:
                stack[-1] = base if pos_mode == "cmd" else f"{base}@{pos_mode}"

    def _restore_pos(default_m: str = "arg") -> None:
        nonlocal pos_mode
        if stack:
            base, saved = _split_saved_mode(stack[-1])
            stack[-1] = base
            if saved is not None:
                pos_mode = saved
                return
        pos_mode = default_m

    root_saved_pos: str | None = None

    def _push_atom(frame: str, open_pos: int) -> None:
        nonlocal atom_ckpt, open_lit, opens, at_bound, root_saved_pos
        _flush_cmd_span(open_pos)
        _save_pos()
        is_arith_exp = frame == _ARITH_SUB + ":0"
        if not stack and pos_mode != "cmd":
            if frame in ("'", _ANSI_SQ, '"', "`"):
                frame = f"{frame}@{pos_mode}"
            else:
                root_saved_pos = pos_mode
        if mode == "compound":
            if is_arith_exp and atom_ckpt is None:
                cmdsub_ckpts.append((len(stack), opens, closes))
                opens += 1
            elif not is_arith_exp and atom_ckpt is None:
                atom_ckpt = (len(stack), opens, closes)
        bt_dq = _has_enclosing_dq(stack, outer_dq=outer_dq) if _frame_kind(frame) == "`" else False
        stack.append(frame)
        at_bound = False
        if events is not None and open_lit is None:
            fk = _frame_kind(frame)
            if fk in ("'", _ANSI_SQ):
                open_lit = (len(stack) - 1, "sq", open_pos, fk == _ANSI_SQ)
            elif fk == "`":
                open_lit = (len(stack) - 1, "bt", open_pos, bt_dq)

    def _on_atom_pop(close_pos: int, popped_frame: str = "") -> None:
        nonlocal atom_ckpt, opens, closes, open_lit, pos_mode, root_saved_pos
        if open_lit is not None and len(stack) <= open_lit[0]:
            events.append((open_lit[1], open_lit[2], close_pos, open_lit[3]))  # type: ignore[union-attr]
            open_lit = None
        if _frame_kind(popped_frame).startswith(_ARITH_SUB + ":") and mode == "compound" and atom_ckpt is None:
            closes += 1
            while cmdsub_ckpts and len(stack) <= cmdsub_ckpts[-1][0]:
                mark_d, sv_o, sv_c = cmdsub_ckpts.pop()
                if len(stack) == mark_d:
                    opens, closes = sv_o, sv_c
        if atom_ckpt is not None and len(stack) == atom_ckpt[0]:
            _, opens, closes = atom_ckpt
            atom_ckpt = None
        if not stack:
            _, saved_root = _split_saved_mode(popped_frame)
            pos_mode = saved_root or root_saved_pos or "arg"
            root_saved_pos = None
        elif _frame_kind(stack[-1]) in _CMD_BEARING_KINDS:
            _restore_pos("arg")

    def _push_cmdsub(open_pos: int, *, with_subshell: bool = False) -> None:
        nonlocal opens, pos_mode, at_bound, root_saved_pos
        _flush_cmd_span(open_pos)
        in_dq = _has_enclosing_dq(stack, outer_dq=outer_dq)
        if not stack and pos_mode != "cmd":
            root_saved_pos = pos_mode
        _save_pos()
        if mode == "compound" and atom_ckpt is None:
            cmdsub_ckpts.append((len(stack), opens, closes))
        if with_subshell:
            stack.extend((f"{_CMD_SUB}@arg", "("))
            opens += 2
            if events is not None and open_lit is None:
                events.append(("cs_open", open_pos, open_pos + 2, in_dq))
                events.append(("sub_open", open_pos + 2, open_pos + 3, False))
        else:
            stack.append(_CMD_SUB)
            opens += 1
            if events is not None and open_lit is None:
                events.append(("cs_open", open_pos, open_pos + 2, in_dq))
        pos_mode = "cmd"
        at_bound = True

    def _push_quote_or_exp(
        ch_at: str,
        pos: int,
        *,
        allow_sq: bool = True,
        sq_in_dq: bool = False,
    ) -> int:
        nonlocal at_bound
        if allow_sq and sq_in_dq and ch_at == "'":
            _push_atom("sq_dq", pos)
            return pos + 1
        if allow_sq and not sq_in_dq and ch_at == _DOLLAR and pos + 1 < limit and s[pos + 1] == "'":
            _push_atom(_ANSI_SQ, pos)
            return pos + 2
        if allow_sq and not sq_in_dq and ch_at == "'":
            _push_atom("'", pos)
            return pos + 1
        if ch_at == '"':
            _push_atom('"', pos)
            return pos + 1
        if ch_at == "`":
            _push_atom("`", pos)
            return pos + 1
        if ch_at == _DOLLAR and pos + 2 < limit and s[pos + 1 : pos + 3] == "((":
            is_sub, end_ddp, closed_ddp = _scan_double_paren(s, pos, limit)
            if closed_ddp and events is None:
                at_bound = False
                return end_ddp
            if is_sub:
                _push_cmdsub(pos, with_subshell=True)
            else:
                _push_atom(_ARITH_SUB + ":0", pos)
            return pos + 3
        if ch_at == _DOLLAR and pos + 1 < limit and s[pos + 1] == "(":
            _push_cmdsub(pos, with_subshell=False)
            return pos + 2
        if ch_at == _DOLLAR and pos + 1 < limit and s[pos + 1] == "{":
            _push_atom(_PARAM_SUB + ":0", pos)
            return pos + 2
        return -1

    def _step_ws_or_comment(pos: int) -> int:
        nonlocal at_bound
        c0 = s[pos]
        if c0 in " \t\r\n":
            at_bound = True
            return pos + 1
        if allow_comments and c0 == "#" and at_bound:
            nl = s.find("\n", pos + 1, limit)
            at_bound = True
            return limit if nl == -1 else nl
        return -1

    while i < limit:
        ch = s[i]
        top_raw = stack[-1] if stack else ""
        top_base = top_raw.split("@", 1)[0]
        top = _frame_kind(top_base)
        func_pfx = "func:" if top_base.startswith("func:") else ""

        if quote_rooted and not stack:
            if ch in " \t\r\n":
                at_bound = True
                i += 1
            elif allow_comments and ch == "#" and at_bound:
                nl = s.find("\n", i + 1, limit)
                if nl == -1:
                    return limit, opens, closes
                i, at_bound = nl + 1, True
            elif ch == "\\":
                nxt_i = _skip_bs_newlines(s, i, limit)
                i, at_bound = (nxt_i, at_bound) if nxt_i > i else (min(limit, i + 2), False)
            elif ch == _DOLLAR and i + 1 < limit and s[i + 1] == "'":
                _push_atom(_ANSI_SQ, i)
                i, at_bound = i + 2, False
            elif ch in ("'", '"', "`"):
                _push_atom(ch, i)
                i, at_bound = i + 1, False
            else:
                at_bound = ch in ";|&()"
                i += 1
            continue

        if top == "'":
            i += 1
            if ch == "'":
                _on_atom_pop(i, stack.pop())
                at_bound = False
                if stop_when_empty and not stack:
                    return i, opens, closes
            continue

        if top in (_ANSI_SQ, "`"):
            if ch == "\\":
                i = min(limit, i + 2)
                continue
            i += 1
            if ch == ("'" if top == _ANSI_SQ else "`"):
                _on_atom_pop(i, stack.pop())
                at_bound = False
                if stop_when_empty and not stack:
                    return i, opens, closes
            continue

        if top in ('"', "sq_dq"):
            if ch == "\\" and (top == '"' or (i + 1 < limit and s[i + 1] in ('"', "\\", "`", _DOLLAR))):
                i = min(limit, i + 2)
                continue
            if ch == ('"' if top == '"' else "'"):
                i += 1
                _on_atom_pop(i, stack.pop())
                at_bound = False
                if stop_when_empty and not stack:
                    return i, opens, closes
                continue
            if ch in ("`", _DOLLAR):
                nxt_i = _push_quote_or_exp(ch, i, allow_sq=False)
                if nxt_i != -1:
                    i = nxt_i
                    continue
            i += 1
            continue

        if top.startswith(_PARAM_SUB + ":"):
            depth_p = int(top.rsplit(":", 1)[1])
            if ch == "\\":
                i = min(limit, i + 2)
                continue
            nxt_i = _push_quote_or_exp(ch, i, sq_in_dq=_has_enclosing_dq(stack, outer_dq=outer_dq))
            if nxt_i != -1:
                i = nxt_i
                continue
            if ch == "{":
                stack[-1] = f"{_PARAM_SUB}:{depth_p + 1}"
            elif ch == "}":
                if depth_p > 0:
                    stack[-1] = f"{_PARAM_SUB}:{depth_p - 1}"
                else:
                    i += 1
                    _on_atom_pop(i, stack.pop())
                    at_bound = False
                    if stop_when_empty and not stack:
                        return i, opens, closes
                    continue
            i += 1
            continue

        if top.startswith((_ARITH_SUB + ":", "((:")):
            is_ddp = top.startswith(_ARITH_SUB + ":")
            parts_dp = top.split(":")
            p_depth = int(parts_dp[-1] if is_ddp else parts_dp[1])
            is_for_ar = (not is_ddp) and len(parts_dp) > 2 and parts_dp[2] == "for"
            nxt_tr = _step_ws_or_comment(i)
            if nxt_tr != -1:
                i = nxt_tr
                continue
            if ch == "\\":
                nxt_i = _skip_bs_newlines(s, i, limit)
                i, at_bound = (nxt_i, at_bound) if nxt_i > i else (min(limit, i + 2), False)
                continue
            if not is_for_ar and p_depth == 0 and (
                ch == ";"
                or (
                    at_bound
                    and (
                        (ch == "{" and (i + 1 >= limit or s[i + 1].isspace() or s[i + 1] == "#"))
                        or _TENTATIVE_SUBSHELL_KW_RE.match(s, i, limit) is not None
                    )
                )
            ):
                if is_ddp:
                    stack.pop()
                    if mode == "compound" and atom_ckpt is None:
                        opens = max(0, opens - 1)
                        if cmdsub_ckpts and cmdsub_ckpts[-1][0] == len(stack):
                            cmdsub_ckpts.pop()
                    _push_cmdsub(i, with_subshell=True)
                else:
                    stack[-1] = f"{func_pfx}(@arg"
                    stack.append("(")
                    opens += 1
                    if events is not None and open_lit is None:
                        events.append(("sub_open", i, i, False))
                        events.append(("sub_open", i, i, False))
                    pos_mode = "cmd"
                if ch == ";":
                    i, at_bound = i + 1, True
                continue
            nxt_i = _push_quote_or_exp(ch, i, allow_sq=True, sq_in_dq=False)
            if nxt_i != -1:
                i = nxt_i
                continue
            if ch == "(":
                sfx = ":for" if is_for_ar else ""
                stack[-1] = f"{_ARITH_SUB}:{p_depth + 1}" if is_ddp else f"{func_pfx}((:{p_depth + 1}{sfx}"
                i, at_bound = i + 1, True
                continue
            if ch == ")" and p_depth == 0:
                k = _skip_bs_newlines(s, i + 1, limit)
                if k < limit and s[k] == ")":
                    i = k + 1
                    popped_dp = stack.pop()
                    if is_ddp:
                        _on_atom_pop(i, popped_dp)
                        at_bound = False
                    else:
                        closes += 1
                        _restore_pos("arg")
                        at_bound = True
                    if stop_when_empty and not stack:
                        return i, opens, closes
                    continue
                if is_ddp:
                    stack.pop()
                    if mode == "compound" and atom_ckpt is None:
                        opens = max(0, opens - 1)
                        if cmdsub_ckpts and cmdsub_ckpts[-1][0] == len(stack):
                            cmdsub_ckpts.pop()
                    _push_cmdsub(i, with_subshell=False)
                    pos_mode = "arg"
                    i, at_bound = i + 1, True
                    continue
                if not is_for_ar:
                    stack[-1] = f"{func_pfx}("
                    if events is not None and open_lit is None:
                        events.append(("sub_open", i, i, False))
                    pos_mode = "arg"
                    i, at_bound = i + 1, True
                    continue
            if ch == ")" and p_depth > 0:
                sfx = ":for" if is_for_ar else ""
                stack[-1] = f"{_ARITH_SUB}:{p_depth - 1}" if is_ddp else f"{func_pfx}((:{p_depth - 1}{sfx}"
                i, at_bound = i + 1, True
                continue
            at_bound = False
            i += 1
            continue

        if top.startswith("arr:"):
            _, arr_mode, arr_depth_s = top.split(":", 2)
            arr_depth = int(arr_depth_s)
            nxt_tr = _step_ws_or_comment(i)
            if nxt_tr != -1:
                i = nxt_tr
                continue
            if ch == "\\":
                nxt_i = _skip_bs_newlines(s, i, limit)
                i, at_bound = (nxt_i, at_bound) if nxt_i > i else (min(limit, i + 2), False)
                continue
            nxt_i = _push_quote_or_exp(ch, i)
            if nxt_i != -1:
                i = nxt_i
                continue
            if ch == "(":
                stack[-1] = f"{func_pfx}arr:{arr_mode}:{arr_depth + 1}"
                i, at_bound = i + 1, True
                continue
            if ch == ")":
                if arr_depth > 0:
                    stack[-1] = f"{func_pfx}arr:{arr_mode}:{arr_depth - 1}"
                    i, at_bound = i + 1, True
                    continue
                stack.pop()
                closes += 1
                if stack and _frame_kind(stack[-1]) in _CMD_BEARING_KINDS:
                    stack[-1] = stack[-1].split("@", 1)[0]
                pos_mode, i, at_bound = arr_mode, i + 1, True
                if stop_when_empty and not stack:
                    return i, opens, closes
                continue
            at_bound = ch in ";|&"
            i += 1
            continue

        if top in ("case:head0", "case:head1"):
            nxt_tr = _step_ws_or_comment(i)
            if nxt_tr != -1:
                i = nxt_tr
                continue
            if ch == "\\":
                nxt_i = _skip_bs_newlines(s, i, limit)
                if nxt_i > i:
                    i = nxt_i
                else:
                    stack[-1] = f"{func_pfx}case:head1"
                    i, at_bound = min(limit, i + 2), False
                continue
            head_idx = len(stack) - 1
            nxt_i = _push_quote_or_exp(ch, i)
            if nxt_i != -1:
                stack[head_idx] = f"{func_pfx}case:head1"
                i = nxt_i
                continue
            m_w = _CB_CASE_WORD_RE.match(s, i, limit)
            if m_w:
                w = m_w.group(0)
                after_w = i + len(w)
                is_end = after_w >= limit or s[after_w].isspace() or s[after_w] in ";|&()<>#"
                stack[-1] = (
                    f"{func_pfx}case:pat:start"
                    if (top == "case:head1" and w == "in" and at_bound and is_end)
                    else f"{func_pfx}case:head1"
                )
                i, at_bound = after_w, False
                continue
            stack[-1] = f"{func_pfx}case:head1"
            at_bound = ch in ";|&()"
            i += 1
            continue

        if top.startswith("case:pat:"):
            sub = top.rsplit(":", 1)[1]
            nxt_tr = _step_ws_or_comment(i)
            if nxt_tr != -1:
                i = nxt_tr
                continue
            if sub == "start":
                if ch == ";":
                    i, at_bound = i + 1, True
                    continue
                if at_bound and _CB_ESAC_BOUND_RE.match(s, i, limit):
                    stack.pop()
                    closes += 1
                    _restore_pos("arg")
                    i, at_bound = i + 4, False
                    if stop_when_empty and not stack:
                        return i, opens, closes
                    continue
                if ch == "(":
                    stack[-1] = f"{func_pfx}case:pat:0"
                    i, at_bound = i + 1, True
                    continue
            if sub == "alt" and ch == "(":
                stack[-1] = f"{func_pfx}case:pat:0"
                i, at_bound = i + 1, True
                continue
            p_depth = 0 if sub in ("start", "alt") else int(sub)
            if ch == "\\":
                nxt_i = _skip_bs_newlines(s, i, limit)
                if nxt_i > i:
                    i = nxt_i
                else:
                    stack[-1] = f"{func_pfx}case:pat:{p_depth}"
                    i, at_bound = min(limit, i + 2), False
                continue
            pat_idx = len(stack) - 1
            nxt_i = _push_quote_or_exp(ch, i)
            if nxt_i != -1:
                stack[pat_idx] = f"{func_pfx}case:pat:{p_depth}"
                i = nxt_i
                continue
            if ch == "|" and p_depth == 0:
                stack[-1] = f"{func_pfx}case:pat:alt"
                i, at_bound = i + 1, True
            elif ch == "(":
                stack[-1] = f"{func_pfx}case:pat:{p_depth + 1}"
                i, at_bound = i + 1, True
            elif ch == ")":
                if p_depth > 0:
                    stack[-1] = f"{func_pfx}case:pat:{p_depth - 1}"
                else:
                    stack[-1] = f"{func_pfx}case:body"
                    pos_mode = "cmd"
                i, at_bound = i + 1, True
            else:
                stack[-1] = f"{func_pfx}case:pat:{p_depth}"
                i, at_bound = i + 1, False
            continue

        # Command / compound body context
        if events is not None and _in_cmd_ctx() and cmd_span_start is None:
            cmd_span_start = i

        if ch == "\n":
            pos_mode, at_bound, i = "cmd", True, i + 1
            continue
        if ch in " \t\r":
            if pos_mode == "asgn_cmd":
                pos_mode = "cmd"
            elif pos_mode == "asgn_decl":
                pos_mode = "decl"
            at_bound, i = True, i + 1
            continue
        if allow_comments and ch == "#" and at_bound:
            _flush_cmd_span(i)
            nl = s.find("\n", i + 1, limit)
            if nl == -1:
                i = limit
                break
            i = nl
            continue

        if ch == "\\":
            nxt_i = _skip_bs_newlines(s, i, limit)
            if nxt_i > i:
                i = nxt_i
                continue
            if pos_mode in ("cmd", "for_head"):
                pos_mode = "arg"
            i, at_bound = min(limit, i + 2), False
            continue

        if s.startswith((";;&", ";;", ";&"), i, limit):
            _flush_cmd_span(i)
            step_w = 3 if s.startswith(";;&", i, limit) else 2
            if top == "case:body":
                stack[-1] = f"{func_pfx}case:pat:start"
            pos_mode, at_bound, i = "cmd", True, i + step_w
            continue

        if ch == "&" and i + 1 < limit and s[i + 1] == ">":
            i, at_bound = i + (3 if (i + 2 < limit and s[i + 2] == ">") else 2), True
            continue
        if ch in "<>":
            if i + 1 < limit and s[i + 1] == "(":
                _flush_cmd_span(i)
                _save_pos()
                opens += _push_compound_frame(stack, "(")
                if events is not None and open_lit is None:
                    events.append(("sub_open", i, i + 2, False))
                pos_mode, at_bound, i = "cmd", True, i + 2
                continue
            step_r = 3 if s.startswith(("<<<", "<<-"), i, limit) else (2 if s.startswith((">>", "<<", "<&", ">&", "<>", ">|"), i, limit) else 1)
            i, at_bound = i + step_r, True
            continue

        if ch in (";", "|", "&"):
            i = i + (2 if s.startswith(("||", "&&", "|&"), i, limit) else 1)
            pos_mode, at_bound = "cmd", True
            continue

        if s.startswith("((", i, limit) and (pos_mode in ("cmd", "for_head") or top_base == "func:pending"):
            if pos_mode == "for_head":
                _flush_cmd_span(i)
                _save_pos()
                opens += _push_compound_frame(stack, "((:0:for")
                pos_mode, at_bound, i = "arg", True, i + 2
                continue
            is_sub_dp, end_dp, closed_dp = _scan_double_paren(s, i, limit)
            if not is_sub_dp:
                _flush_cmd_span(i)
                if closed_dp and events is None and (not stop_when_empty or len(stack) > 1 or (len(stack) == 1 and top_base != "func:pending")):
                    if top_base == "func:pending":
                        stack.pop()
                    else:
                        opens += 1
                    closes += 1
                    pos_mode, at_bound, i = "arg", True, end_dp
                    continue
                _save_pos()
                opens += _push_compound_frame(stack, "((:0")
                pos_mode, at_bound, i = "arg", True, i + 2
                continue

        if ch == "(":
            _flush_cmd_span(i)
            _save_pos()
            opens += _push_compound_frame(stack, "(")
            if events is not None and open_lit is None:
                events.append(("sub_open", i, i + 1, False))
            pos_mode, at_bound, i = "cmd", True, i + 1
            continue

        if ch == ")":
            _flush_cmd_span(i)
            d_close, popped_k = _pop_matching_frame(
                stack, lambda k: k in ("(", _CMD_SUB), stateless, allow_paren_target=True
            )
            closes += d_close
            if events is not None and open_lit is None and popped_k:
                ev_k = "cs_close" if popped_k == _CMD_SUB else "sub_close"
                events.append((ev_k, i, i + 1, popped_k == _CMD_SUB))
            while cmdsub_ckpts and len(stack) <= cmdsub_ckpts[-1][0]:
                mark_d, sv_o, sv_c = cmdsub_ckpts.pop()
                if len(stack) == mark_d:
                    opens, closes = sv_o, sv_c
            if not stack and root_saved_pos is not None:
                pos_mode = root_saved_pos
                root_saved_pos = None
            else:
                _restore_pos("arg")
            at_bound, i = True, i + 1
            if stop_when_empty and not stack:
                return i, opens, closes
            continue

        if ch == "{" and (i + 1 >= limit or s[i + 1].isspace() or s[i + 1] == "#") and (pos_mode == "cmd" or top_base == "func:pending"):
            opens += _push_compound_frame(stack, "{}")
            pos_mode, at_bound, i = "cmd", False, i + 1
            continue

        if ch == "}" and pos_mode == "cmd" and (i + 1 >= limit or s[i + 1].isspace() or s[i + 1] in ";|&)<>#"):
            closes += _pop_matching_frame(stack, lambda k: k == "{}", stateless)[0]
            _restore_pos("arg")
            at_bound, i = False, i + 1
            if stop_when_empty and not stack:
                return i, opens, closes
            continue

        if pos_mode in ("cmd", "decl") and at_bound:
            m_asgn = _CB_ASGN_PFX_RE.match(s, i, limit)
            if m_asgn:
                j = i + len(m_asgn.group(0))
                if j < limit and s[j] == "(":
                    _flush_cmd_span(j)
                    _save_pos()
                    stack.append(f"arr:{pos_mode}:0")
                    opens += 1
                    pos_mode, at_bound, i = "arg", True, j + 1
                    continue
                pos_mode, at_bound, i = f"asgn_{pos_mode}", False, j
                continue

        nxt_i = _push_quote_or_exp(ch, i)
        if nxt_i != -1:
            if pos_mode in ("cmd", "for_head") and (
                not stack
                or (
                    _frame_kind(stack[-1]) in _CMD_BEARING_KINDS
                    and not (ch == _DOLLAR and i + 1 < limit and s[i + 1] == "(")
                )
            ):
                pos_mode = "arg"
            i = nxt_i
            continue

        if pos_mode == "cmd" and at_bound:
            m_fn = _CB_FUNC_DECL_RE.match(s, i, limit)
            if m_fn:
                opens += _push_compound_frame(stack, "func:pending")
                pos_mode, at_bound, i = "cmd", False, i + len(m_fn.group(0))
                continue
            if ch == "!" and (i + 1 >= limit or s[i + 1].isspace()):
                at_bound, i = False, i + 1
                continue

        m_word = _CB_WORD_RE.match(s, i, limit)
        if m_word and m_word.group(0):
            word = m_word.group(0)
            after_i = i + len(word)
            at_delim = after_i >= limit or s[after_i].isspace() or s[after_i] in ";|&()<>#"
            if pos_mode == "cmd" and at_bound and at_delim:
                if word == "if":
                    opens += _push_compound_frame(stack, "if")
                    pos_mode = "cmd"
                elif word in ("for", "select"):
                    opens += _push_compound_frame(stack, "loop")
                    pos_mode = "for_head" if word == "for" else "arg"
                elif word in ("while", "until"):
                    opens += _push_compound_frame(stack, "loop")
                    pos_mode = "cmd"
                elif word == "case":
                    _flush_cmd_span(i)
                    _save_pos()
                    opens += _push_compound_frame(stack, "case:head0")
                    pos_mode = "arg"
                elif word == "fi":
                    closes += _pop_matching_frame(stack, lambda k: k == "if", stateless)[0]
                    pos_mode = "arg"
                elif word == "done":
                    closes += _pop_matching_frame(stack, lambda k: k == "loop", stateless)[0]
                    pos_mode = "arg"
                elif word == "esac":
                    _flush_cmd_span(i)
                    closes += _pop_matching_frame(stack, lambda k: k.startswith("case:"), stateless)[0]
                    pos_mode = "arg"
                elif word in ("then", "do", "else", "elif", "time", "builtin"):
                    pos_mode = "cmd"
                elif word in ("local", "declare", "typeset", "export", "readonly"):
                    pos_mode = "decl"
                else:
                    pos_mode = "arg"
            elif pos_mode in ("cmd", "for_head"):
                pos_mode = "arg"
            i, at_bound = after_i, False
            if stop_when_empty and not stack:
                return i, opens, closes
            continue

        if pos_mode in ("cmd", "for_head"):
            pos_mode = "arg"
        at_bound, i = False, i + 1

    _flush_cmd_span(limit)
    if open_lit is not None and events is not None:
        events.append((open_lit[1], open_lit[2], limit, open_lit[3]))
    if mode == "compound":
        if atom_ckpt is not None:
            mark_d, opens, closes = atom_ckpt
            del stack[mark_d:]
        elif cmdsub_ckpts:
            mark_d, sv_o, sv_c = cmdsub_ckpts[0]
            opens, closes = sv_o + max(0, len(stack) - mark_d), sv_c
    else:
        _save_pos()
    return limit, opens, closes


def _advance_quote_state(line: str, state: str | tuple[str, ...] | None) -> str | tuple[str, ...] | None:
    stack = [] if state is None else (list(state) if isinstance(state, tuple) else [state])
    _scan_shell(line + "\n", 0, stack, mode="quote", quote_rooted=True)
    return None if not stack else (stack[0] if len(stack) == 1 else tuple(stack))


def _scan_shell_atom(s: str, i: int, end: int | None = None, *, outer_dq: bool = False) -> tuple[int, bool]:
    limit = len(s) if end is None else min(len(s), end)
    if i >= limit:
        return limit, False
    ch = s[i]
    if ch == "'":
        j = s.find("'", i + 1, limit)
        return (limit, False) if j == -1 else (j + 1, True)
    if ch in ('"', "`"):
        st = [ch]
        end_j = _scan_shell(s, i + 1, st, end=limit, mode="quote", stop_when_empty=True, outer_dq=outer_dq)[0]
        return end_j, not st
    if ch == _DOLLAR and i + 1 < limit:
        nxt = s[i + 1]
        if nxt in ("'", "{"):
            st = [_ANSI_SQ if nxt == "'" else (_PARAM_SUB + ":0")]
            end_j = _scan_shell(s, i + 2, st, end=limit, mode="quote", stop_when_empty=True, outer_dq=outer_dq)[0]
            return end_j, not st
        if nxt == "(" and i + 2 < limit and s[i + 2] == "(":
            _, end_ddp, closed_ddp = _scan_double_paren(s, i, limit)
            return end_ddp, closed_ddp
        if nxt == "(":
            st = [_CMD_SUB]
            end_j = _scan_shell(s, i + 2, st, end=limit, mode="quote", stop_when_empty=True)[0]
            return end_j, not st
    return i + 1, True


def _skip_shell_atom(s: str, i: int) -> int:
    return _scan_shell_atom(s, i)[0]


def _scan_bash_compound_tokens(
    s: str,
    start: int,
    work_stack: list[str],
    *,
    stateless: bool = False,
    stop_when_empty: bool = False,
    initial_cmd_pos: bool = True,
) -> tuple[int, int, int]:
    return _scan_shell(
        s, start, work_stack, mode="compound", stateless=stateless, stop_when_empty=stop_when_empty, initial_cmd_pos=initial_cmd_pos
    )


def _bash_compound_delta(line: str, stack: list[str] | None = None) -> tuple[int, int, bool]:
    stripped = line.lstrip(" \t\r\n")
    if not stripped or stripped.startswith("#"):
        return 0, 0, False
    starts_closer = bool(_COMPOUND_CLOSER_START_RE.match(stripped))
    work_stack = stack if stack is not None else []
    _, opens, closes = _scan_bash_compound_tokens(line, 0, work_stack, stateless=(stack is None))
    return opens, closes, starts_closer


def _find_unquoted_heredoc(
    line: str,
    initial_state: str | tuple[str, ...] | None = None,
) -> tuple[str, bool, str] | None:
    """Finds the first unquoted heredoc operator outside literal quotes and arithmetic."""
    s = line.strip()
    if not s or (initial_state is None and s.startswith("#")):
        return None
    stack = [] if initial_state is None else (list(initial_state) if isinstance(initial_state, tuple) else [initial_state])
    if stack and _frame_kind(stack[-1]) == "`":
        end_bt, closed_bt = _scan_shell_atom("`" + line, 0)
        bt_prefix = line[: max(0, end_bt - (2 if closed_bt else 1))]
        bt_dq = _has_enclosing_dq(stack[:-1])
        inner_hd = _find_unquoted_heredoc(_unescape_bash_dq_python(bt_prefix) if bt_dq else bt_prefix)
        if inner_hd is not None or not closed_bt:
            return inner_hd
        stack.pop()
        start_idx = max(0, end_bt - 1)
    else:
        start_idx = 0

    init_subs = 1 + sum(1 for fr in stack if _frame_kind(fr) in (_CMD_SUB, "("))
    spans_stack: list[list[tuple[int, int]]] = [[] for _ in range(init_subs)]
    evs: list[tuple[str, int, int, bool]] = []
    _scan_shell(line, start_idx, stack, mode="quote", events=evs)
    n = len(line)
    for kind, a, b, flag in evs:
        if kind in ("cs_open", "sub_open"):
            spans_stack.append([])
        elif kind in ("cs_close", "sub_close"):
            if len(spans_stack) > 1:
                spans_stack.pop()
        elif kind == "bt":
            has_close = b > a + 1 and line[b - 1] == "`"
            raw_bt = line[a + 1 : b - 1] if has_close else line[a + 1 : b]
            inner_hd = _find_unquoted_heredoc(_unescape_bash_dq_python(raw_bt) if flag else raw_bt)
            if inner_hd is not None:
                return inner_hd
        elif kind == "cmd_span":
            idx = line.find("<<", a, b)
            while idx != -1:
                if not (idx + 2 < n and line[idx + 2] == "<") and not (idx > 0 and line[idx - 1] == "<"):
                    m_hd = _HD_OP_RE.match(line, idx)
                    if m_hd:
                        eof_tok = m_hd.group(1) or m_hd.group(2) or m_hd.group(3) or ""
                        if eof_tok:
                            spans_stack[-1].append((a, m_hd.end()))
                            cmd_text = " ".join(line[x:y] for x, y in spans_stack[-1])
                            last_clause = re.split(r"[;|&(\n]", cmd_text)[-1]
                            is_py = bool(
                                PY_HEREDOC_START_RE.search(last_clause)
                                and not re.search(rf"(?:^|\s)-[{_PY_NONARG_FLAG_CHARS}]*c(?:\s|{_DOLLAR})", last_clause)
                            )
                            return eof_tok, is_py, last_clause
                idx = line.find("<<", idx + 2, b)
            spans_stack[-1].append((a, b))
    return None


def _strip_single_quoted_literals(line: str) -> str:
    if "'" not in line:
        return line
    evs: list[tuple[str, int, int, bool]] = []
    _scan_shell(line, 0, [], mode="quote", events=evs)
    parts: list[str] = []
    cursor = 0
    for kind, a, b, flag in evs:
        if kind not in ("sq", "bt") or a < cursor:
            continue
        parts.append(line[cursor:a])
        if kind == "sq":
            parts.append((_DOLLAR + "''") if flag else "''")
        else:
            has_close = b > a + 1 and line[b - 1] == "`"
            raw_bt = line[a + 1 : b - 1] if has_close else line[a + 1 : b]
            if flag:
                clean_bt = _strip_single_quoted_literals(_unescape_bash_dq_python(raw_bt))
                parts.append("`" + _escape_bash_dq_backtick(clean_bt) + ("`" if has_close else ""))
            else:
                parts.append("`" + _strip_single_quoted_literals(raw_bt) + ("`" if has_close else ""))
        cursor = b
    parts.append(line[cursor:])
    return "".join(parts)


def _fold_bash_line_continuations(s: str) -> str:
    if "\\\n" not in s and "\\\r\n" not in s:
        return s
    evs: list[tuple[str, int, int, bool]] = []
    _scan_shell(s, 0, [], mode="quote", allow_comments=False, events=evs)
    out: list[str] = []
    cursor = 0
    for kind, a, b, _ in evs:
        if kind != "sq" or a < cursor:
            continue
        if a > cursor:
            out.append(re.sub(r"\\(?:\r?\n|.)", lambda m: "" if m.group(0)[1] in "\r\n" else m.group(0), s[cursor:a]))
        out.append(s[a:b])
        cursor = b
    if cursor < len(s):
        out.append(re.sub(r"\\(?:\r?\n|.)", lambda m: "" if m.group(0)[1] in "\r\n" else m.group(0), s[cursor:]))
    return "".join(out)


def _iter_shell_cmd_subs(
    s: str,
    start: int = 0,
    end: int | None = None,
    *,
    in_dq: bool = False,
    stop_at_first: bool = False,
) -> list[tuple[int, int, str, bool]]:
    limit = len(s) if end is None else min(len(s), end)
    evs: list[tuple[str, int, int, bool]] = []
    _scan_shell(s, start, ['"'] if in_dq else [], end=limit, mode="quote", events=evs)
    out: list[tuple[int, int, str, bool]] = []
    cs_stack: list[tuple[int, bool]] = []
    for kind, a, b, flag in evs:
        if kind == "cs_open":
            cs_stack.append((a, flag))
        elif kind == "cs_close" and cs_stack:
            open_a, open_dq = cs_stack.pop()
            if not cs_stack:
                out.append((open_a, b, _CMD_SUB, open_dq))
                if stop_at_first:
                    return out
        elif kind == "bt" and not cs_stack:
            out.append((a, b, "`", flag))
            if stop_at_first:
                return out
    if cs_stack:
        open_a, open_dq = cs_stack[0]
        out.append((open_a, limit, _CMD_SUB, open_dq))
    return out[:1] if stop_at_first else out


def _has_shell_cmd_sub(s: str) -> bool:
    return bool(_iter_shell_cmd_subs(s, stop_at_first=True))


def _decode_clean_shell_literal(raw_tok: str) -> tuple[str | None, bool]:
    """Decodes a shell word literal without expansions; returns (decoded_or_None, is_pure_sq)."""
    if not raw_tok:
        return None, False
    pure_sq = len(raw_tok) >= 2 and raw_tok[0] == "'" and raw_tok.find("'", 1) == len(raw_tok) - 1
    out: list[str] = []
    i, n, in_dq = 0, len(raw_tok), False
    while i < n:
        ch = raw_tok[i]
        if in_dq:
            if ch == '"':
                in_dq = False
                i += 1
            elif ch == "\\" and i + 1 < n:
                nxt = raw_tok[i + 1]
                if nxt == "\n":
                    i += 2
                elif nxt == "\r" and i + 2 < n and raw_tok[i + 2] == "\n":
                    i += 3
                elif nxt in ('"', "\\", "`", _DOLLAR):
                    out.append(nxt)
                    i += 2
                else:
                    out.append(raw_tok[i : i + 2])
                    i += 2
            elif ch == "`" or (ch == _DOLLAR and i + 1 < n and (raw_tok[i + 1] in ("{", "(") or raw_tok[i + 1].isalnum() or raw_tok[i + 1] in "_@#?*!-")):
                return None, pure_sq
            else:
                out.append(ch)
                i += 1
            continue
        if ch == "'":
            end_sq, closed_sq = _scan_shell_atom(raw_tok, i, n)
            if not closed_sq:
                return None, pure_sq
            out.append(raw_tok[i + 1 : end_sq - 1])
            i = end_sq
        elif ch == _DOLLAR and i + 1 < n and raw_tok[i + 1] == "'":
            end_aq, closed_aq = _scan_shell_atom(raw_tok, i, n)
            if not closed_aq:
                return None, pure_sq
            out.append(_decode_ansi_c_sq(raw_tok[i + 2 : end_aq - 1]))
            i = end_aq
        elif ch == '"':
            in_dq = True
            i += 1
        elif ch == "\\":
            if i + 1 >= n:
                return None, pure_sq
            if raw_tok[i + 1] == "\n":
                i += 2
            elif raw_tok[i + 1 : i + 3] == "\r\n":
                i += 3
            else:
                out.append(raw_tok[i + 1])
                i += 2
        elif ch == "`" or (ch == _DOLLAR and i + 1 < n and (raw_tok[i + 1] in ("{", "(") or raw_tok[i + 1].isalnum() or raw_tok[i + 1] in "_@#?*!-")):
            return None, pure_sq
        else:
            out.append(ch)
            i += 1
    return (None, pure_sq) if in_dq else ("".join(out), pure_sq)


def _unquote_dynamic_dash_c_token(raw_tok: str) -> str:
    """Unquotes top-level literal segments of a dynamic -c token while stripping inert quotes in expansions."""
    out: list[str] = []
    i, n, in_dq = 0, len(raw_tok), False
    while i < n:
        ch = raw_tok[i]
        if in_dq:
            if ch == '"':
                in_dq = False
                i += 1
            elif ch == "\\" and i + 1 < n:
                nxt = raw_tok[i + 1]
                if nxt == "\n":
                    i += 2
                elif nxt == "\r" and i + 2 < n and raw_tok[i + 2] == "\n":
                    i += 3
                elif nxt in ('"', "\\", "`", _DOLLAR):
                    out.append(nxt)
                    i += 2
                else:
                    out.append(raw_tok[i : i + 2])
                    i += 2
            elif ch == "`" or (ch == _DOLLAR and i + 1 < n and raw_tok[i + 1] in ("{", "(")):
                end_ex = _skip_shell_atom(raw_tok, i)
                wrapped = _strip_single_quoted_literals('"' + raw_tok[i:end_ex] + '"')
                out.append(wrapped[1:-1] if len(wrapped) >= 2 else wrapped)
                i = end_ex
            else:
                out.append(ch)
                i += 1
            continue
        if ch == "'":
            end_sq, closed_sq = _scan_shell_atom(raw_tok, i, n)
            out.append(raw_tok[i + 1 : end_sq - 1] if closed_sq else raw_tok[i + 1 : end_sq])
            i = end_sq
        elif ch == _DOLLAR and i + 1 < n and raw_tok[i + 1] == "'":
            end_aq, closed_aq = _scan_shell_atom(raw_tok, i, n)
            out.append(_decode_ansi_c_sq(raw_tok[i + 2 : end_aq - 1] if closed_aq else raw_tok[i + 2 : end_aq]))
            i = end_aq
        elif ch == '"':
            in_dq = True
            i += 1
        elif ch == "\\" and i + 1 < n:
            if raw_tok[i + 1] == "\n":
                i += 2
            elif raw_tok[i + 1 : i + 3] == "\r\n":
                i += 3
            else:
                out.append(raw_tok[i + 1])
                i += 2
        elif ch == "`" or (ch == _DOLLAR and i + 1 < n and raw_tok[i + 1] in ("{", "(")):
            end_ex = _skip_shell_atom(raw_tok, i)
            out.append(_strip_single_quoted_literals(raw_tok[i:end_ex]))
            i = end_ex
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _detect_heredoc_eof(
    line: str,
    initial_state: str | tuple[str, ...] | None = None,
) -> str | None:
    found = _find_unquoted_heredoc(line, initial_state)
    return found[0] if found is not None else None


def _iter_logical_lines(script_text: str) -> list[tuple[int, str, int]]:
    """Joins shell line continuations and multiline quoted strings outside heredocs.

    Each item is (start_line, text, end_line) with 1-based inclusive physical line numbers."""
    out: list[tuple[int, str, int]] = []
    eof_token: str | None = None
    pending_eof: str | None = None
    heredoc_in_quote = False
    quote_state: str | tuple[str, ...] | None = None
    cont_parts: list[str] = []
    cont_had_trailing_ws = False
    cont_start: int = 0

    for idx, raw in enumerate(script_text.splitlines(), start=1):
        s = raw.strip()
        if eof_token is not None:
            if heredoc_in_quote:
                if s == eof_token:
                    eof_token = None
                    heredoc_in_quote = False
            else:
                out.append((idx, raw, idx))
                if s == eof_token:
                    eof_token = None
            continue

        line_eof = _detect_heredoc_eof(raw, quote_state)
        if line_eof is not None and pending_eof is None:
            pending_eof = line_eof

        if quote_state is not None:
            quote_state = _advance_quote_state(raw, quote_state)
            if quote_state is not None:
                if pending_eof is None:
                    cont_parts.append(raw.rstrip("\r\n") + "\n")
                elif not _has_trailing_continuation(raw):
                    eof_token = pending_eof
                    pending_eof = None
                    heredoc_in_quote = True
                continue
            if _has_trailing_continuation(raw):
                before_bs = raw.rstrip()[:-1]
                cont_had_trailing_ws = bool(before_bs and before_bs[-1].isspace())
                piece = before_bs.rstrip()
                if piece:
                    cont_parts.append(piece)
                continue
            cont_parts.append(raw.rstrip("\r\n"))
            logical = "".join(cont_parts)
            logical_idx = cont_start
            cont_parts = []
            cont_had_trailing_ws = False
        elif cont_parts:
            has_leading_ws = bool(raw and raw[0] in (" ", "\t"))
            sep = " " if (cont_parts and (cont_had_trailing_ws or has_leading_ws)) else ""
            q_after = _advance_quote_state(raw, None)
            if q_after is not None:
                quote_state = q_after
                if pending_eof is not None:
                    cleaned_hd = SHELL_HEREDOC_START_RE.sub("", raw.strip())
                    if cleaned_hd:
                        cont_parts.append(sep + cleaned_hd + "\n")
                    if not _has_trailing_continuation(raw):
                        eof_token = pending_eof
                        pending_eof = None
                        heredoc_in_quote = True
                else:
                    cont_parts.append(sep + raw.lstrip() + "\n")
                cont_had_trailing_ws = False
                continue
            if _has_trailing_continuation(raw):
                before_bs = raw.rstrip()[:-1]
                next_trailing_ws = bool(before_bs and before_bs[-1].isspace())
                piece = before_bs.strip()
                if piece:
                    cont_parts.append(sep + piece)
                    cont_had_trailing_ws = next_trailing_ws
                elif has_leading_ws or next_trailing_ws:
                    cont_had_trailing_ws = True
                continue
            if s:
                cont_parts.append(sep + s)
            logical = "".join(cont_parts).rstrip()
            logical_idx = cont_start
            cont_parts = []
            cont_had_trailing_ws = False
        else:
            if s and not s.startswith("#"):
                q_after = _advance_quote_state(raw, None)
                if q_after is not None:
                    quote_state = q_after
                    cont_start = idx
                    if pending_eof is not None:
                        cleaned_hd = SHELL_HEREDOC_START_RE.sub("", raw.rstrip())
                        cont_parts = [cleaned_hd + "\n"]
                        if not _has_trailing_continuation(raw):
                            eof_token = pending_eof
                            pending_eof = None
                            heredoc_in_quote = True
                    else:
                        cont_parts = [raw.rstrip("\r\n") + "\n"]
                    continue
            if _has_trailing_continuation(raw):
                cont_start = idx
                before_bs = raw.rstrip()[:-1]
                cont_had_trailing_ws = bool(before_bs and before_bs[-1].isspace())
                first_piece = before_bs.rstrip()
                cont_parts = [first_piece] if first_piece else []
                continue
            logical = raw
            logical_idx = idx

        out.append((logical_idx, logical, idx))
        ls = logical.strip()
        if not ls or ls.startswith("#"):
            pending_eof = None
            continue
        if pending_eof is not None:
            eof_token = pending_eof
            pending_eof = None
            heredoc_in_quote = False
            continue
        hd_found = _find_unquoted_heredoc(ls)
        if hd_found is not None:
            eof_token = hd_found[0]

    if cont_parts:
        out.append((cont_start, "".join(cont_parts).rstrip(), len(script_text.splitlines())))
    return out


def _strip_unquoted_comment(line: str) -> str:
    """Strips a trailing unquoted shell # comment while preserving quotes and ${...} expansions."""
    dollar = chr(36)
    n = len(line)
    i = 0
    while i < n:
        ch = line[i]
        if ch == "#" and (i == 0 or line[i - 1].isspace() or line[i - 1] in ";|&()"):
            return line[:i]
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch in ("'", '"', "`") or (ch == dollar and i + 1 < n and line[i + 1] in ("'", "{", "(")):
            i = _skip_shell_atom(line, i)
            continue
        i += 1
    return line


def _split_unquoted_semicolons(text: str) -> list[str]:
    """Splits a single-line shell snippet on top-level unquoted semicolons."""
    dollar = chr(36)
    parts: list[str] = []
    start = 0
    n = len(text)
    i = 0
    paren_depth = 0
    while i < n:
        ch = text[i]
        if ch == "#" and (i == 0 or text[i - 1].isspace() or text[i - 1] in ";|&()"):
            parts.append(text[start:i])
            return [p.strip() for p in parts if p.strip()]
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch in ("'", '"', "`") or (ch == dollar and i + 1 < n and text[i + 1] in ("'", "{", "(")):
            i = _skip_shell_atom(text, i)
            continue
        if ch == "(":
            paren_depth += 1
            i += 1
            continue
        if ch == ")" and paren_depth > 0:
            paren_depth -= 1
            i += 1
            continue
        if ch == ";" and paren_depth == 0:
            if i + 1 < n and text[i + 1] == ";":
                i += 2
                continue
            parts.append(text[start:i])
            start = i + 1
        i += 1
    parts.append(text[start:])
    return [p.strip() for p in parts if p.strip()]


def _has_trailing_continuation(line: str) -> bool:
    stripped = line.rstrip()
    if not stripped or stripped.lstrip().startswith("#"):
        return False
    bs = 0
    for ch in reversed(stripped):
        if ch == "\\":
            bs += 1
        else:
            break
    return (bs % 2) == 1


def _has_unquoted_redirect(cmd: str) -> bool:
    n = len(cmd)
    i = 0
    at_bound = True
    while i < n:
        ch = cmd[i]
        if ch == "#" and at_bound:
            return False
        if ch == "\\" and i + 1 < n:
            at_bound = False
            i += 2
            continue
        if ch in ("'", '"', "`") or (ch == _DOLLAR and i + 1 < n and cmd[i + 1] in ("'", "{", "(")):
            i = _skip_shell_atom(cmd, i)
            at_bound = False
            continue
        if ch == ">":
            return True
        at_bound = ch.isspace() or ch in ";|&()"
        i += 1
    return False


def _skip_shell_ws(
    s: str,
    pos: int = 0,
    end: int | None = None,
    *,
    include_newlines: bool = False,
) -> int:
    limit = len(s) if end is None else min(len(s), end)
    ws_chars = " \t\r\n" if include_newlines else " \t\r"
    i = pos
    while i < limit:
        ch = s[i]
        if ch in ws_chars:
            i += 1
        elif ch == "\\" and i + 1 < limit and s[i + 1] == "\n":
            i += 2
        elif ch == "\\" and i + 2 < limit and s[i + 1 : i + 3] == "\r\n":
            i += 3
        else:
            break
    return i


def _consume_shell_ws(s: str) -> tuple[bool, str]:
    end_ws = _skip_shell_ws(s, 0, len(s))
    saw_blank = any(c in (" ", "\t") for c in s[:end_ws])
    return (True, s[end_ws:]) if saw_blank else (False, s)


def _consume_shell_token_end(
    s: str,
    start: int = 0,
    end: int | None = None,
    *,
    allow_empty: bool = False,
) -> int | None:
    n = len(s) if end is None else min(len(s), end)
    if start >= n:
        return start if allow_empty else None
    c0 = s[start]
    if c0 in (" ", "\t") or (
        c0 == "\\"
        and start + 1 < n
        and (s[start + 1] == "\n" or (start + 2 < n and s[start + 1 : start + 3] == "\r\n"))
    ):
        if c0 in (" ", "\t"):
            return start if allow_empty else None
        k = start
        while k < n:
            if s[k] in (" ", "\t"):
                return start if allow_empty else None
            if s[k] == "\\" and k + 1 < n and s[k + 1] == "\n":
                k += 2
            elif s[k] == "\\" and k + 2 < n and s[k + 1 : k + 3] == "\r\n":
                k += 3
            else:
                break
    if c0 in ";|&()<>\r\n" or (not allow_empty and c0 == "#"):
        return None
    i = start
    while i < n:
        ch = s[i]
        if ch in " \t\r\n;|&()<>":
            break
        if ch == "\\":
            if i + 1 >= n:
                return None
            if s[i + 1] == "\n":
                if i + 2 >= n or s[i + 2] in " \t\r\n;|&()<>":
                    break
                i += 2
                continue
            if s[i + 1 : i + 3] == "\r\n":
                if i + 3 >= n or s[i + 3] in " \t\r\n;|&()<>":
                    break
                i += 3
                continue
            i += 2
            continue
        if ch in ("'", '"', "`") or (ch == _DOLLAR and i + 1 < n and s[i + 1] in ("'", "{", "(")):
            end_a, closed_a = _scan_shell_atom(s, i, n)
            if not closed_a or end_a > n:
                return None
            if ch == _DOLLAR and s[i + 1] == "{" and end_a <= i + 3:
                return None
            i = end_a
            continue
        i += 1
    if i == start and not allow_empty:
        return None
    return i


def _consume_shell_token(s: str, *, allow_empty: bool = False) -> tuple[str, str] | None:
    end_i = _consume_shell_token_end(s, 0, len(s), allow_empty=allow_empty)
    if end_i is None:
        return None
    return s[:end_i], s[end_i:]


def _extract_assign_scalar(raw_token: str) -> str:
    if not raw_token:
        return ""
    folded = _fold_bash_line_continuations(raw_token)
    if not folded:
        return ""
    pure = _consume_pure_assign_rhs(folded)
    if pure is not None and len(pure[0]) == 1 and not pure[1]:
        return pure[0][0]
    try:
        parts = shlex.split(folded)
        if len(parts) == 1:
            return parts[0]
    except ValueError:
        pass
    clean = folded.strip()
    if len(clean) >= 2 and clean[0] == clean[-1] and clean[0] in ("'", '"'):
        return clean[1:-1]
    return clean


def _unescape_bash_dq_python(code: str) -> str:
    dollar = chr(36)
    out: list[str] = []
    i, n = 0, len(code)
    while i < n:
        if code[i] == "\\" and i + 1 < n and code[i + 1] in ('"', "\\", "`", dollar):
            out.append(code[i + 1])
            i += 2
        else:
            out.append(code[i])
            i += 1
    return "".join(out)


def _decode_ansi_c_sq(body: str) -> str:
    out: list[str] = []
    i, n = 0, len(body)
    esc_map = {"n": "\n", "t": "\t", "r": "\r", "\\": "\\", "'": "'", '"': '"'}
    while i < n:
        if body[i] == "\\" and i + 1 < n:
            nxt = body[i + 1]
            if nxt in esc_map:
                out.append(esc_map[nxt])
                i += 2
                continue
        out.append(body[i])
        i += 1
    return "".join(out)


def _escape_bash_dq_backtick(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"').replace("`", "\\`")


def _consume_pure_assign_rhs(rhs: str) -> tuple[list[str], str] | None:
    """Consumes one pure scalar or array assignment RHS and returns (values, remaining_tail)."""
    if rhs == "" or rhs[0].isspace():
        return [""], rhs
    if rhs.startswith("#"):
        return None
    n = len(rhs)

    def _step_pure_atom(pos: int, *, reject_empty_brace: bool = False) -> int | None:
        ch0 = rhs[pos]
        end_at, closed_at = _scan_shell_atom(rhs, pos, n)
        if not closed_at:
            return None
        if reject_empty_brace and ch0 == _DOLLAR and rhs[pos + 1 : pos + 2] == "{" and end_at <= pos + 2:
            return None
        if (ch0 == '"' or rhs[pos + 1 : pos + 2] == "{") and (
            _has_shell_cmd_sub(rhs[pos:end_at]) or _ARITH_SUB in rhs[pos:end_at]
        ):
            return None
        return end_at

    if rhs[0] == "(":
        i, p_depth, closed, at_bound = 1, 0, False, True
        while i < n:
            ch = rhs[i]
            if ch == "\\" and i + 1 < n:
                i, at_bound = i + 2, False
            elif ch == "`" or (ch == _DOLLAR and i + 1 < n and rhs[i + 1] == "("):
                return None
            elif ch in ("'", '"') or (ch == _DOLLAR and i + 1 < n and rhs[i + 1] in ("'", "{")):
                nxt_at = _step_pure_atom(i)
                if nxt_at is None:
                    return None
                i, at_bound = nxt_at, False
            elif ch == "#" and at_bound:
                nl = rhs.find("\n", i + 1)
                if nl == -1:
                    return None
                i, at_bound = nl + 1, True
            elif ch == "(":
                p_depth += 1
                i, at_bound = i + 1, True
            elif ch == ")":
                if p_depth > 0:
                    p_depth -= 1
                    i, at_bound = i + 1, True
                else:
                    closed = True
                    break
            else:
                at_bound = ch.isspace() or ch in ";|&"
                i += 1
        if not closed or p_depth != 0:
            return None
        tail = rhs[i + 1 :]
        return None if (tail and not tail[0].isspace()) else (_parse_for_items(rhs[1:i]), tail)

    i = 0
    while i < n and not rhs[i].isspace() and rhs[i] not in ";|&()<>":
        ch = rhs[i]
        if ch == "`" or (ch == _DOLLAR and i + 1 < n and rhs[i + 1] == "("):
            return None
        if ch in ("'", '"') or (ch == _DOLLAR and i + 1 < n and rhs[i + 1] in ("'", "{")):
            nxt_at = _step_pure_atom(i, reject_empty_brace=True)
            if nxt_at is None:
                return None
            i = nxt_at
        elif ch == "\\":
            if i + 1 >= n:
                return None
            i += 2
        else:
            i += 1
    word, tail = rhs[:i], rhs[i:]
    if not word or (tail and not tail[0].isspace()):
        return None
    try:
        vals = shlex.split(word)
    except ValueError:
        vals = [word.strip("'\"")]
    return (vals or [""]), tail


def _parse_var_assignment(line: str) -> list[tuple[str, str, bool, list[str]]] | None:
    """Parses pure shell variable/array assignments and bare variable declarations without commands or substitutions."""
    rest = line.strip()
    if not rest or rest.startswith("#"):
        return None
    has_decl_kw = False
    m_decl = _DECL_BUILTIN_RE.match(rest)
    if m_decl:
        has_decl_kw = True
        rest = m_decl.group(2).lstrip()
        flags_allowed = True
        while rest and not rest.startswith("#") and flags_allowed:
            tok_end = 0
            while tok_end < len(rest) and not rest[tok_end].isspace():
                tok_end += 1
            tok = rest[:tok_end]
            if not (tok.startswith("-") or tok.startswith("+")):
                break
            if not _DECL_FLAG_RE.match(tok):
                return None
            rest = rest[tok_end:].lstrip()
            if tok == "--":
                flags_allowed = False

    assigns: list[tuple[str, str, bool, list[str]]] = []
    operand_count = 0
    while rest:
        if rest.startswith("#"):
            break
        m_asgn = _ASSIGN_HEAD_RE.match(rest)
        if m_asgn:
            vname, op, rhs = m_asgn.group(1), m_asgn.group(2), m_asgn.group(3)
            is_array = rhs.startswith("(")
            parsed_rhs = _consume_pure_assign_rhs(rhs)
            if parsed_rhs is None:
                return None
            vals, tail = parsed_rhs
            operand_count += 1
            assigns.append((vname, op, is_array, vals))
            rest = tail.lstrip()
            continue
        if has_decl_kw:
            tok_end = 0
            while tok_end < len(rest) and not rest[tok_end].isspace() and rest[tok_end] not in ";|&()<>`":
                tok_end += 1
            ident = rest[:tok_end]
            tail = rest[tok_end:]
            if not _IDENT_RE.match(ident):
                return None
            if tail and not tail[0].isspace():
                return None
            operand_count += 1
            rest = tail.lstrip()
            continue
        return None

    if operand_count == 0:
        return None
    return assigns


def _apply_var_assignments(
    sh_vars: dict[str, list[str]],
    assigns: list[tuple[str, str, bool, list[str]]],
) -> None:
    """Applies parsed '=' and '+=' variable/array assignments to sh_vars in left-to-right order."""
    for vname, op, is_array, vals in assigns:
        if op == "+=":
            if is_array:
                if vals:
                    sh_vars[vname] = sh_vars.get(vname, []) + vals
            elif vals and vals != [""]:
                prev = sh_vars.get(vname, [])
                sh_vars[vname] = [p + v for p in prev for v in vals] if prev else list(vals)
        else:
            if is_array:
                if vals:
                    sh_vars[vname] = list(vals)
                else:
                    sh_vars.pop(vname, None)
            elif vals and vals != [""]:
                sh_vars[vname] = list(vals)
            else:
                sh_vars.pop(vname, None)


def _update_multiline_array_vars(
    s_code: str,
    sh_vars: dict[str, list[str]],
    arr_target_var: str | None,
    *,
    was_in_arr: bool,
    now_in_arr: bool,
) -> tuple[str | None, bool, tuple[str, str] | None]:
    """Updates sh_vars across multiline array assignments; returns (target_var, is_pure_array_line, close_split)."""
    if not was_in_arr and now_in_arr:
        open_assigns = _parse_var_assignment(s_code + ")")
        if open_assigns is not None:
            _apply_var_assignments(sh_vars, open_assigns)
            return (open_assigns[-1][0] if open_assigns else None), True, None
        return None, False, None
    if was_in_arr and now_in_arr:
        inner_rhs = _consume_pure_assign_rhs("(" + s_code + ")")
        if inner_rhs is not None and not inner_rhs[1].strip():
            if arr_target_var and inner_rhs[0]:
                sh_vars[arr_target_var] = sh_vars.get(arr_target_var, []) + inner_rhs[0]
            return arr_target_var, True, None
        return arr_target_var, False, None
    if was_in_arr and not now_in_arr:
        close_rhs = _consume_pure_assign_rhs("(" + s_code)
        if close_rhs is not None and not close_rhs[1].strip():
            if arr_target_var and close_rhs[0]:
                sh_vars[arr_target_var] = sh_vars.get(arr_target_var, []) + close_rhs[0]
            return None, True, None
        probe_arr = ["arr:cmd:0"]
        close_idx, _, _ = _scan_bash_compound_tokens(s_code, 0, probe_arr, stop_when_empty=True)
        if not probe_arr:
            before_close = s_code[: max(0, close_idx - 1)].strip()
            after_close = s_code[close_idx:].strip()
            pure_before = _consume_pure_assign_rhs("(" + before_close + ")") if before_close else ([], "")
            if pure_before is not None and not pure_before[1].strip():
                if arr_target_var and pure_before[0]:
                    sh_vars[arr_target_var] = sh_vars.get(arr_target_var, []) + pure_before[0]
                before_nonpure = ""
            else:
                before_nonpure = before_close
            return None, False, (before_nonpure, after_close)
        return None, False, None
    return arr_target_var, False, None


def _parse_for_items(raw_items: str) -> list[str]:
    cleaned = raw_items.strip().rstrip(";").strip()
    try:
        tokens = shlex.split(cleaned)
    except ValueError:
        tokens = [t.strip("'\"") for t in cleaned.split() if t.strip("'\"")]
    return [t for t in tokens if t]


def _expand_sh_vars(target: str, sh_vars: dict[str, list[str]]) -> list[str]:
    clean = target.strip().strip('"').strip("'")
    for var_name, vals in sh_vars.items():
        pat = re.compile(rf"\$\{{?{re.escape(var_name)}\}}?")
        if pat.search(clean) and vals:
            return [pat.sub(v, clean) for v in vals]
    return [clean]


def _parse_pure_for_header(st_code: str) -> tuple[str, list[str]] | None:
    m = re.match(r"^for\s+([A-Za-z_][A-Za-z0-9_]*)(?=\s|;|$)", st_code)
    if not m:
        return None
    var_name = m.group(1)
    rest = st_code[m.end() :].lstrip()
    if not rest or re.fullmatch(r";\s*do", rest) is not None:
        return var_name, []
    if not (rest.startswith("in") and (len(rest) == 2 or rest[2].isspace() or rest[2] == ";")):
        return None
    rest = rest[2:]
    items: list[str] = []
    while True:
        rest = _consume_shell_ws(rest)[1]
        if not rest:
            break
        if rest[0] == ";":
            if rest[1:].strip() in ("", "do"):
                break
            return None
        if rest[0] in "|&()<>\r\n":
            return None
        tok_res = _consume_shell_token(rest, allow_empty=False)
        if tok_res is None or _has_shell_cmd_sub(tok_res[0]):
            return None
        val = _extract_assign_scalar(tok_res[0]).strip()
        if val:
            items.append(val)
        rest = tok_res[1]
    return var_name, items


def _parse_standalone_cd_target(st_code: str) -> str | None:
    if not re.match(r"^cd(?=\s)", st_code):
        return None
    rest = st_code[2:].lstrip()
    while rest:
        if rest.startswith("--") and (len(rest) == 2 or rest[2].isspace()):
            rest = rest[2:].lstrip()
            break
        if re.match(r"^-[LPpe@]+(?=\s)", rest):
            tok_f = _consume_shell_token(rest, allow_empty=False)
            if tok_f is None:
                return None
            rest = tok_f[1].lstrip()
            continue
        break
    tok_d = _consume_shell_token(rest, allow_empty=False)
    if tok_d is None or tok_d[1].strip():
        return None
    if _has_shell_cmd_sub(tok_d[0]):
        return None
    return tok_d[0]


def instrument_script_for_progress(
    script_text: str,
    step_lines: list[dict[str, object]] | None = None,
    *,
    marker_prefix: str = "__RB_STEP__:",
) -> str:
    """Returns an instrumented script copy emitting step markers before top-level operations."""
    steps = (
        step_lines
        if step_lines is not None
        else list(summarize_script_actions(script_text).get("operation_steps") or [])
    )
    line_to_step: dict[int, int] = {}
    for item in steps:
        ln = int(item.get("line") or 0)
        st = int(item.get("step") or 0)
        if ln > 0 and st > 0 and ln not in line_to_step:
            line_to_step[ln] = st
    if not line_to_step:
        return script_text

    out: list[str] = []
    eof_token: str | None = None
    pending_eof: str | None = None
    py_quote: str | None = None
    in_continuation = False
    quote_state: str | tuple[str, ...] | None = None
    compound_stack: list[str] = []
    logical_parts: list[str] = []

    def _append_logical_piece(piece: str, *, q_open_after: bool, cont_after: bool) -> None:
        if not q_open_after and cont_after:
            logical_parts.append(piece.rstrip()[:-1] + " ")
        else:
            logical_parts.append(piece + "\n")

    for idx, raw_line in enumerate(script_text.splitlines(keepends=True), start=1):
        line_no_nl = raw_line.rstrip("\r\n")
        s = line_no_nl.strip()

        if eof_token is not None:
            out.append(raw_line)
            if s == eof_token:
                eof_token = None
            continue

        if py_quote is not None:
            out.append(raw_line)
            if s == py_quote or (s.endswith(py_quote) and not s.endswith("\\" + py_quote)):
                py_quote = None
            continue

        line_eof = _detect_heredoc_eof(line_no_nl)
        if line_eof is not None and pending_eof is None:
            pending_eof = line_eof

        if quote_state is not None:
            out.append(raw_line)
            quote_state = _advance_quote_state(line_no_nl, quote_state)
            has_cont = _has_trailing_continuation(line_no_nl) if quote_state is None else False
            _append_logical_piece(
                line_no_nl, q_open_after=(quote_state is not None), cont_after=has_cont
            )
            if quote_state is None:
                in_continuation = has_cont
                if not in_continuation:
                    _bash_compound_delta("".join(logical_parts), stack=compound_stack)
                    logical_parts = []
            if pending_eof is not None and not has_cont:
                eof_token = pending_eof
                pending_eof = None
            continue

        if in_continuation:
            out.append(raw_line)
            q_after = _advance_quote_state(line_no_nl, None)
            has_cont = _has_trailing_continuation(line_no_nl) if q_after is None else False
            _append_logical_piece(
                line_no_nl, q_open_after=(q_after is not None), cont_after=has_cont
            )
            if q_after is not None:
                quote_state = q_after
                in_continuation = False
            else:
                in_continuation = has_cont
                if not in_continuation:
                    _bash_compound_delta("".join(logical_parts), stack=compound_stack)
                    logical_parts = []
            if pending_eof is not None and not has_cont:
                eof_token = pending_eof
                pending_eof = None
            continue

        starts_closer = bool(_COMPOUND_CLOSER_START_RE.match(line_no_nl.lstrip(" \t")))

        if idx in line_to_step and not compound_stack and not starts_closer:
            step_num = line_to_step[idx]
            indent = line_no_nl[: len(line_no_nl) - len(line_no_nl.lstrip(" \t"))]
            out.append(f"{indent}printf '%s\\n' '{marker_prefix}{step_num}'\n")

        out.append(raw_line)

        if not s or s.startswith("#"):
            pending_eof = None
            continue

        m_pyc = PY_DASH_C_START_RE.match(s)
        if m_pyc:
            q_ch, rest = m_pyc.group(1), m_pyc.group(2)
            if not (rest.endswith(q_ch) and not rest.endswith("\\" + q_ch)):
                py_quote = q_ch
                pending_eof = None
                continue

        q_after = _advance_quote_state(line_no_nl, None)
        has_cont = _has_trailing_continuation(line_no_nl) if q_after is None else False
        if q_after is not None:
            quote_state = q_after
            _append_logical_piece(line_no_nl, q_open_after=True, cont_after=False)
        elif has_cont:
            in_continuation = True
            _append_logical_piece(line_no_nl, q_open_after=False, cont_after=True)
        else:
            _bash_compound_delta(line_no_nl, stack=compound_stack)
        if pending_eof is not None and not has_cont:
            eof_token = pending_eof
            pending_eof = None

    if logical_parts:
        _bash_compound_delta("".join(logical_parts), stack=compound_stack)

    return "".join(out)
