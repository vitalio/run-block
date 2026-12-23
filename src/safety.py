# --- Detailed pre-execution block plan and safety scanner ---
RISK_RULES: list[tuple[str, str, re.Pattern[str]]] = [
    (
        "git-destructive",
        "destructive Git operation",
        re.compile(
            r"\bgit\s+(?:reset\s+--hard|clean\s+-[A-Za-z]*f|push\s+[^\n]*(?:--force|-f\b|--delete)|branch\s+-D\b|tag\s+-d\b|checkout\s+--\s+\.|restore\s+\.|rebase\b|filter-branch\b)"
        ),
    ),
    (
        "git-push",
        "push to remote Git repository",
        re.compile(r"\bgit\s+(?:-C\s+\S+\s+)*push\b"),
    ),
    (
        "net-write",
        "network or remote file write",
        re.compile(
            r"(?:\b(?:curl|wget)\b[^\n]*(?:-X\s*(?:POST|PUT|DELETE|PATCH)\b|--data\b|--form\b|\s-d\s|\s-F\s)|\b(?:scp|rsync)\s)"
        ),
    ),
    (
        "fs-destructive",
        "recursive or destructive file deletion/overwrite",
        re.compile(
            r"(?:\brm\s+-[A-Za-z]*(?:r|f)[A-Za-z]*\b|\bshutil\.rmtree\s*\(|\bos\.(?:remove|unlink)\s*\(|\bdd\s+[^\n]*\bof=|\b(?:mkfs|shred|fdisk)\b|>>?\s*(?:/etc/|~/?\.(?:ssh|bashrc|zshrc|profile|gitconfig)|\$HOME/\.(?:ssh|bashrc|zshrc|profile|gitconfig)|\.git/(?:hooks|config)\b))"
        ),
    ),
    (
        "privilege-system",
        "privilege escalation or system modification",
        re.compile(
            r"(?:\b(?:sudo|doas|pkexec|chown|systemctl|service|killall|pkill)\b|\bkill\s+-9\b|\bchmod\s+[0-7]*777\b|\b(?:apt|apt-get|yum|dnf|pacman|brew)\s+(?:install|remove|purge)\b|\bpip3?\s+install\b|\bnpm\s+install\s+-g\b)"
        ),
    ),
    (
        "secrets-exposure",
        "shell trace or credential file access",
        re.compile(
            r"(?:\bset\s+-[A-Za-z]*x\b|\bbash\s+-[A-Za-z]*x\b|" + CREDENTIAL_PATH_PATTERN + r")"
        ),
    ),
    (
        "remote-exec",
        "piping remote content into a shell or eval",
        re.compile(
            r"(?:\b(?:curl|wget)\b[^\n]*\|\s*"
            r"(?:(?:sudo|/usr/bin/env|env|command|time)(?:\s+-[uC]\s+[A-Za-z_][A-Za-z0-9_./-]*|\s+--?[A-Za-z0-9_=-]+)*\s+"
            r"|[A-Za-z_][A-Za-z0-9_]*\+?=(?:\"(?:\\.|[^\"\\])*\"|'[^']*'|[^\s;|&()]*)\s+)*(?:sh|bash|zsh|python3?)\b"
            r"|(?:^|[;|&(`{])\s*(?:!\s+|(?:if|elif|then|do|else|while|until|sudo|/usr/bin/env|env|command|time)\s+)*"
            r"(?:[A-Za-z_][A-Za-z0-9_]*\+?=(?:\"(?:\\.|[^\"\\])*\"|'[^']*'|[^\s;|&()]*)\s+)*eval\s+"
            r"|\bbase64\s+(?:-d|--decode)\b[^\n]*\|\s*"
            r"(?:(?:sudo|/usr/bin/env|env|command|time)(?:\s+-[uC]\s+[A-Za-z_][A-Za-z0-9_./-]*|\s+--?[A-Za-z0-9_=-]+)*\s+"
            r"|[A-Za-z_][A-Za-z0-9_]*\+?=(?:\"(?:\\.|[^\"\\])*\"|'[^']*'|[^\s;|&()]*)\s+)*(?:sh|bash|zsh|python3?)\b)"
        ),
    ),
    (
        "unicode-spoof",
        "hidden bidirectional or zero-width Unicode control characters",
        re.compile(r"[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff\U000e0000-\U000e007f]"),
    ),
]


def get_active_risk_rules() -> list[tuple[str, str, re.Pattern[str]]]:
    raw_dis, _ = get_setting("safety_disable")
    disabled: set[str] = {
        x.strip().lower()
        for x in re.split(r"[,\s]+", raw_dis)
        if x.strip()
    }
    if "external-write" in disabled:
        disabled.update(("git-push", "net-write"))
    custom_map: dict[str, str] = {}
    env_rules, _ = get_setting("safety_rules")
    if env_rules:
        for item in env_rules.split(";"):
            part = item.strip()
            if not part:
                continue
            sep = "=" if "=" in part and (":" not in part or part.index("=") < part.index(":")) else (":" if ":" in part else "")
            if not sep:
                continue
            cat_raw, pat_raw = part.split(sep, 1)
            cat = cat_raw.strip().lower()
            pat_str = pat_raw.strip()
            if not cat:
                continue
            if pat_str.lower() in ("off", "none", "false", "0", "disable", "disabled"):
                disabled.add(cat)
                custom_map.pop(cat, None)
            elif pat_str:
                custom_map[cat] = pat_str
                disabled.discard(cat)

    active: list[tuple[str, str, re.Pattern[str]]] = []
    seen_cats: set[str] = set()
    for cat, desc, pat in RISK_RULES:
        if cat in disabled:
            continue
        if cat in custom_map:
            try:
                active.append((cat, desc, re.compile(custom_map[cat])))
                seen_cats.add(cat)
                continue
            except re.error:
                pass
        active.append((cat, desc, pat))
        seen_cats.add(cat)

    for cat, pat_str in custom_map.items():
        if cat in disabled or cat in seen_cats:
            continue
        try:
            active.append((cat, f"custom safety rule ({cat})", re.compile(pat_str)))
            seen_cats.add(cat)
        except re.error:
            pass
    return active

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
_SHELL_EXEC_CMD_RE = re.compile(
    r"(?:^|[;|&(`{\s])(?:sh|bash|zsh|dash|ksh)\s+(?:-[A-Za-z]+\s+)*-c\b|\bssh\s+"
)


def _consume_pure_assign_rhs(rhs: str) -> tuple[list[str], str] | None:
    """Consumes one pure scalar or array assignment RHS and returns (values, remaining_tail)."""
    if rhs == "" or rhs[0].isspace():
        return [""], rhs
    if rhs.startswith("#"):
        return None
    n = len(rhs)
    dollar = chr(36)
    if rhs[0] == "(":
        i = 1
        p_depth = 0
        in_sq = False
        in_ansi_sq = False
        closed = False
        while i < n:
            ch = rhs[i]
            if in_sq:
                if ch == "'":
                    in_sq = False
                i += 1
                continue
            if in_ansi_sq:
                if ch == "\\" and i + 1 < n:
                    i += 2
                    continue
                if ch == "'":
                    in_ansi_sq = False
                i += 1
                continue
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == "`":
                return None
            if ch == dollar and i + 1 < n and rhs[i + 1] == "(":
                return None
            if ch == dollar and i + 1 < n and rhs[i + 1] == "'":
                in_ansi_sq = True
                i += 2
                continue
            if ch == "'":
                in_sq = True
                i += 1
                continue
            if ch == '"' or (ch == dollar and i + 1 < n and rhs[i + 1] == "{"):
                end_at = _skip_shell_atom(rhs, i)
                close_exp = '"' if ch == '"' else "}"
                if end_at > n or end_at <= i + 1 or rhs[end_at - 1] != close_exp:
                    return None
                if _has_shell_cmd_sub(rhs[i:end_at]) or (dollar + "((") in rhs[i:end_at]:
                    return None
                i = end_at
                continue
            if ch == "#" and (rhs[i - 1].isspace() or rhs[i - 1] in ";|&()"):
                nl = rhs.find("\n", i + 1)
                if nl == -1:
                    return None
                i = nl + 1
                continue
            if ch == "(":
                p_depth += 1
                i += 1
                continue
            if ch == ")":
                if p_depth > 0:
                    p_depth -= 1
                    i += 1
                    continue
                closed = True
                break
            i += 1
        if not closed or p_depth != 0 or in_sq or in_ansi_sq:
            return None
        tail = rhs[i + 1 :]
        if tail and not tail[0].isspace():
            return None
        return _parse_for_items(rhs[1:i]), tail

    i = 0
    while i < n:
        ch = rhs[i]
        if ch.isspace() or ch in ";|&()<>":
            break
        if ch == "`":
            return None
        if ch == dollar:
            if i + 1 < n and rhs[i + 1] == "(":
                return None
            if i + 1 < n and rhs[i + 1] == "{":
                end_p = _skip_shell_atom(rhs, i)
                if end_p > n or end_p <= i + 2 or rhs[end_p - 1] != "}":
                    return None
                if _has_shell_cmd_sub(rhs[i:end_p]) or (dollar + "((") in rhs[i:end_p]:
                    return None
                i = end_p
                continue
            if i + 1 < n and rhs[i + 1] == "'":
                i += 2
                while i < n:
                    if rhs[i] == "\\" and i + 1 < n:
                        i += 2
                        continue
                    if rhs[i] == "'":
                        i += 1
                        break
                    i += 1
                else:
                    return None
                continue
        if ch == "'":
            i += 1
            while i < n and rhs[i] != "'":
                i += 1
            if i >= n:
                return None
            i += 1
            continue
        if ch == '"':
            end_dq = _skip_shell_atom(rhs, i)
            if end_dq > n or end_dq <= i + 1 or rhs[end_dq - 1] != '"':
                return None
            if _has_shell_cmd_sub(rhs[i:end_dq]) or (dollar + "((") in rhs[i:end_dq]:
                return None
            i = end_dq
            continue
        if ch == "\\":
            if i + 1 >= n:
                return None
            i += 2
            continue
        i += 1
    word = rhs[:i]
    tail = rhs[i:]
    if not word:
        return None
    if tail and not tail[0].isspace():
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


_PARAM_OR_ARITH_FRAME_PREFIXES = ("${:", "$((:")
_PARAM_OR_ARITH_FRAMES = ("${", "$((")


def _has_enclosing_dq(stack: list[str], *, outer_dq: bool = False) -> bool:
    """Returns True when the top of stack inherits an enclosing double-quote context."""
    for fr in reversed(stack):
        if fr in ('"', "sq_dq"):
            return True
        if fr in _PARAM_OR_ARITH_FRAMES or fr.startswith(_PARAM_OR_ARITH_FRAME_PREFIXES):
            continue
        return False
    return outer_dq


def _strip_single_quoted_literals(line: str) -> str:
    """Replaces single-quoted shell string literal contents with empty quotes."""
    if "'" not in line:
        return line
    dollar = chr(36)
    param_sub = dollar + "{"
    arith_sub = dollar + "(("
    out: list[str] = []
    stack: list[str] = []
    n = len(line)
    i = 0

    def _emit_expansion(pos: int, *, dq_ctx: bool) -> int:
        c0 = line[pos]
        if c0 == "`":
            end_bt = _skip_shell_atom(line, pos)
            has_close = end_bt > pos + 1 and line[end_bt - 1] == "`"
            raw_bt = line[pos + 1 : end_bt - 1] if has_close else line[pos + 1 : end_bt]
            if dq_ctx:
                clean_bt = _strip_single_quoted_literals(_unescape_bash_dq_python(raw_bt))
                out.append("`" + _escape_bash_dq_backtick(clean_bt) + ("`" if has_close else ""))
            else:
                out.append("`" + _strip_single_quoted_literals(raw_bt) + ("`" if has_close else ""))
            return end_bt
        if c0 == dollar and pos + 1 < n:
            nxt_c = line[pos + 1]
            if nxt_c == "{":
                stack.append(param_sub + ":0")
                out.append(param_sub)
                return pos + 2
            if nxt_c == "(" and pos + 2 < n and line[pos + 2] == "(" and not _is_subshell_cmd_sub(line, pos):
                stack.append(arith_sub + ":0")
                out.append(arith_sub)
                return pos + 3
            if nxt_c == "(":
                end_cs = _skip_shell_atom(line, pos)
                has_close = end_cs > pos + 2 and line[end_cs - 1] == ")"
                inner_cs = line[pos + 2 : end_cs - 1] if has_close else line[pos + 2 : end_cs]
                out.append(dollar + "(" + _strip_single_quoted_literals(inner_cs) + (")" if has_close else ""))
                return end_cs
        return -1

    while i < n:
        ch = line[i]
        top = stack[-1] if stack else None
        if top is None:
            if ch == "\\" and i + 1 < n:
                out.append(line[i : i + 2])
                i += 2
                continue
            if ch == '"':
                stack.append('"')
                out.append('"')
                i += 1
                continue
            if ch == dollar and i + 1 < n and line[i + 1] == "'":
                i = _skip_shell_atom(line, i)
                out.append(dollar + "''")
                continue
            if ch == "'":
                i = _skip_shell_atom(line, i)
                out.append("''")
                continue
            nxt_i = _emit_expansion(i, dq_ctx=False)
            if nxt_i != -1:
                i = nxt_i
                continue
            out.append(ch)
            i += 1
            continue

        if top == '"':
            if ch == "\\" and i + 1 < n:
                out.append(line[i : i + 2])
                i += 2
                continue
            if ch == '"':
                stack.pop()
                out.append('"')
                i += 1
                continue
            nxt_i = _emit_expansion(i, dq_ctx=True)
            if nxt_i != -1:
                i = nxt_i
                continue
            out.append(ch)
            i += 1
            continue

        if top == "sq_dq":
            if ch == "\\" and i + 1 < n and line[i + 1] in ('"', "\\", "`", dollar):
                out.append(line[i : i + 2])
                i += 2
                continue
            if ch == "'":
                stack.pop()
                out.append("'")
                i += 1
                continue
            nxt_i = _emit_expansion(i, dq_ctx=True)
            if nxt_i != -1:
                i = nxt_i
                continue
            out.append(ch)
            i += 1
            continue

        if top.startswith(param_sub + ":"):
            depth_k = int(top.rsplit(":", 1)[1])
            in_outer_dq = _has_enclosing_dq(stack)
            if ch == "\\" and i + 1 < n:
                out.append(line[i : i + 2])
                i += 2
                continue
            if ch == '"':
                stack.append('"')
                out.append('"')
                i += 1
                continue
            if ch == "'":
                if in_outer_dq:
                    stack.append("sq_dq")
                    out.append("'")
                    i += 1
                else:
                    i = _skip_shell_atom(line, i)
                    out.append("''")
                continue
            if not in_outer_dq and ch == dollar and i + 1 < n and line[i + 1] == "'":
                i = _skip_shell_atom(line, i)
                out.append(dollar + "''")
                continue
            nxt_i = _emit_expansion(i, dq_ctx=in_outer_dq)
            if nxt_i != -1:
                i = nxt_i
                continue
            if ch == "{":
                stack[-1] = f"{param_sub}:{depth_k + 1}"
            elif ch == "}":
                if depth_k > 0:
                    stack[-1] = f"{param_sub}:{depth_k - 1}"
                else:
                    stack.pop()
            out.append(ch)
            i += 1
            continue

        depth_a = int(top.rsplit(":", 1)[1])
        if ch == "\\" and i + 1 < n:
            out.append(line[i : i + 2])
            i += 2
            continue
        if ch == '"':
            stack.append('"')
            out.append('"')
            i += 1
            continue
        nxt_i = _emit_expansion(i, dq_ctx=_has_enclosing_dq(stack))
        if nxt_i != -1:
            i = nxt_i
            continue
        if ch == "(":
            stack[-1] = f"{arith_sub}:{depth_a + 1}"
            out.append("(")
            i += 1
            continue
        if ch == ")" and depth_a == 0 and i + 1 < n and line[i + 1] == ")":
            stack.pop()
            out.append("))")
            i += 2
            continue
        if ch == ")" and depth_a > 0:
            stack[-1] = f"{arith_sub}:{depth_a - 1}"
            out.append(")")
            i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)
CONTROL_FLOW_SKIP_RE = re.compile(
    rf"^(?:\{{|\}}|do|done|then|else|fi|esac|(?:while|until|if|elif)\s+.+?;\s*(?:do|then)|case\s+.+\s+in|{_FUNC_HEADER_PAT})$",
    re.DOTALL,
)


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


def _add_unique(items: list[str], val: str, limit: int | None = None) -> None:
    clean = val.strip()
    if clean and clean not in items and (limit is None or len(items) < limit):
        items.append(clean)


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
    in_sq = False
    in_dq = False
    escaped = False
    for ch in cmd:
        if escaped:
            escaped = False
            continue
        if ch == "\\" and not in_sq:
            escaped = True
            continue
        if ch == "'" and not in_dq:
            in_sq = not in_sq
            continue
        if ch == '"' and not in_sq:
            in_dq = not in_dq
            continue
        if ch == ">" and not in_sq and not in_dq:
            return True
    return False


_DDP_CACHE: dict[str, dict[int, tuple[bool, int, bool]]] = {}


def _scan_dollar_double_paren(s: str, pos: int) -> tuple[bool, int, bool]:
    """Classifies $(( at pos as (is_subshell_cmd_sub, atom_end, is_closed)."""
    dollar = chr(36)
    n = len(s)
    if pos + 2 >= n or s[pos] != dollar or s[pos + 1 : pos + 3] != "((":
        return False, min(n, pos + 1), False
    per_s = _DDP_CACHE.get(s)
    if per_s is not None:
        cached = per_s.get(pos)
        if cached is not None:
            return cached
    else:
        if len(_DDP_CACHE) >= 32:
            _DDP_CACHE.pop(next(iter(_DDP_CACHE)))
        per_s = {}
        _DDP_CACHE[s] = per_s

    j = pos + 3
    p_depth = 0
    while j < n:
        c = s[j]
        if c == "#" and (j == 0 or s[j - 1].isspace() or s[j - 1] in ";|&()"):
            nl = s.find("\n", j + 1)
            if nl == -1:
                break
            j = nl + 1
            continue
        if c == "\\":
            j = min(n, j + 2)
            continue
        if c == "'":
            end_sq = s.find("'", j + 1)
            if end_sq == -1:
                break
            j = end_sq + 1
            continue
        if c in ('"', "`"):
            q_st = [c]
            j = _scan_quote_stack(s, j + 1, q_st, stop_when_empty=True)
            if q_st:
                break
            continue
        if c == dollar and j + 1 < n:
            nxt = s[j + 1]
            if nxt == "'":
                q_st = [dollar + "'"]
                j = _scan_quote_stack(s, j + 2, q_st, stop_when_empty=True)
                if q_st:
                    break
                continue
            if nxt == "{":
                q_st = [dollar + "{:0"]
                j = _scan_quote_stack(s, j + 2, q_st, stop_when_empty=True)
                if q_st:
                    break
                continue
            if nxt == "(" and j + 2 < n and s[j + 2] == "(":
                _inner_sub, inner_end, inner_closed = _scan_dollar_double_paren(s, j)
                if not inner_closed:
                    break
                j = inner_end
                continue
            if nxt == "(":
                sub_st = [dollar + "("]
                j = _scan_bash_compound_tokens(s, j + 2, sub_st, stop_when_empty=True)[0]
                if sub_st:
                    break
                continue
        if c == "(":
            p_depth += 1
            j += 1
            continue
        if c == ")":
            if p_depth > 0:
                p_depth -= 1
                j += 1
                continue
            k = j + 1
            while k + 1 < n and s[k] == "\\":
                if s[k + 1] == "\n":
                    k += 2
                elif s[k + 1 : k + 3] == "\r\n":
                    k += 3
                else:
                    break
            if k < n and s[k] == ")":
                res = (False, k + 1, True)
                per_s[pos] = res
                return res
            sub_st = [dollar + "("]
            if "case" not in s[pos + 3 : j]:
                end_sub = _scan_bash_compound_tokens(
                    s, j + 1, sub_st, stop_when_empty=True, initial_cmd_pos=False
                )[0]
            else:
                end_sub = _scan_bash_compound_tokens(s, pos + 2, sub_st, stop_when_empty=True)[0]
            res = (True, end_sub, not sub_st)
            per_s[pos] = res
            return res
        j += 1
    res = (False, n, False)
    per_s[pos] = res
    return res


def _is_subshell_cmd_sub(s: str, pos: int) -> bool:
    """Returns True when $(( at pos starts a $( (subshell) ... ) command substitution rather than $(( arith ))."""
    return _scan_dollar_double_paren(s, pos)[0]


def _scan_quote_stack(
    s: str,
    start: int,
    stack: list[str],
    *,
    stop_when_empty: bool = False,
    outer_dq: bool = False,
) -> int:
    """Scans s[start:] while updating quote/expansion stack; returns stop index."""
    dollar = chr(36)
    ansi_sq = dollar + "'"
    cmd_sub = dollar + "("
    arith_sub = dollar + "(("
    param_sub = dollar + "{"
    n = len(s)
    i = start

    def _push_quote_atom(
        ch_at: str,
        pos: int,
        *,
        allow_sq: bool = True,
        sq_in_dq: bool = False,
    ) -> int:
        if allow_sq and sq_in_dq and ch_at == "'":
            stack.append("sq_dq")
            return pos + 1
        if allow_sq and not sq_in_dq and ch_at == dollar and pos + 1 < n and s[pos + 1] == "'":
            stack.append(ansi_sq)
            return pos + 2
        if allow_sq and not sq_in_dq and ch_at == "'":
            stack.append("'")
            return pos + 1
        if ch_at == '"':
            stack.append('"')
            return pos + 1
        if ch_at == "`":
            stack.append("`")
            return pos + 1
        if ch_at == dollar and pos + 2 < n and s[pos + 1 : pos + 3] == "((":
            is_sub, end_ddp, closed_ddp = _scan_dollar_double_paren(s, pos)
            if closed_ddp:
                return end_ddp
            if is_sub:
                stack.append(cmd_sub + ":arg")
                stack.append("(:cmd")
            else:
                stack.append(arith_sub + ":0")
            return pos + 3
        if ch_at == dollar and pos + 1 < n and s[pos + 1] == "(":
            stack.append(cmd_sub + ":cmd")
            return pos + 2
        if ch_at == dollar and pos + 1 < n and s[pos + 1] == "{":
            stack.append(param_sub + ":0")
            return pos + 2
        return -1

    while i < n:
        ch = s[i]
        top = stack[-1] if stack else None
        if top is None:
            if ch == "#" and (i == 0 or s[i - 1].isspace() or s[i - 1] in ";|&()"):
                nl = s.find("\n", i + 1)
                if nl == -1:
                    return n
                i = nl + 1
                continue
            if ch == "\\":
                i = min(n, i + 2)
                continue
            if ch == dollar and i + 1 < n and s[i + 1] == "'":
                stack.append(ansi_sq)
                i += 2
                continue
            if ch in ("'", '"', "`"):
                stack.append(ch)
                i += 1
                continue
            i += 1
            continue

        if top == "'":
            i += 1
            if ch == "'":
                stack.pop()
                if stop_when_empty and not stack:
                    return i
            continue

        if top in (ansi_sq, "`"):
            close_ch = "'" if top == ansi_sq else "`"
            if ch == "\\":
                i = min(n, i + 2)
                continue
            i += 1
            if ch == close_ch:
                stack.pop()
                if stop_when_empty and not stack:
                    return i
            continue

        if top in ('"', "sq_dq"):
            if ch == "\\":
                if top == '"' or (i + 1 < n and s[i + 1] in ('"', "\\", "`", dollar)):
                    i = min(n, i + 2)
                    continue
            if ch == ('"' if top == '"' else "'"):
                stack.pop()
                i += 1
                if stop_when_empty and not stack:
                    return i
                continue
            if ch == "`":
                stack.append("`")
                i += 1
                continue
            if ch == dollar and i + 2 < n and s[i + 1 : i + 3] == "((":
                is_sub, end_ddp, closed_ddp = _scan_dollar_double_paren(s, i)
                if closed_ddp:
                    i = end_ddp
                    continue
                if is_sub:
                    stack.append(cmd_sub + ":arg")
                    stack.append("(:cmd")
                else:
                    stack.append(arith_sub + ":0")
                i += 3
                continue
            if ch == dollar and i + 1 < n and s[i + 1] == "(":
                stack.append(cmd_sub + ":cmd")
                i += 2
                continue
            if ch == dollar and i + 1 < n and s[i + 1] == "{":
                stack.append(param_sub + ":0")
                i += 2
                continue
            i += 1
            continue

        if top.startswith(arith_sub + ":"):
            depth_k = int(top.rsplit(":", 1)[1])
            if ch == "\\":
                i = min(n, i + 2)
                continue
            nxt_i = _push_quote_atom(ch, i, allow_sq=False)
            if nxt_i != -1:
                i = nxt_i
                continue
            if ch == "(":
                stack[-1] = f"{arith_sub}:{depth_k + 1}"
                i += 1
                continue
            if ch == ")" and depth_k == 0:
                k = i + 1
                while k + 1 < n and s[k] == "\\":
                    if s[k + 1] == "\n":
                        k += 2
                    elif s[k + 1 : k + 3] == "\r\n":
                        k += 3
                    else:
                        break
                if k < n and s[k] == ")":
                    stack.pop()
                    i = k + 1
                    if stop_when_empty and not stack:
                        return i
                    continue
                stack[-1] = cmd_sub + ":arg"
                i += 1
                continue
            if ch == ")" and depth_k > 0:
                stack[-1] = f"{arith_sub}:{depth_k - 1}"
                i += 1
                continue
            i += 1
            continue

        if top.startswith(param_sub + ":"):
            depth_k = int(top.rsplit(":", 1)[1])
            if ch == "\\":
                i = min(n, i + 2)
                continue
            nxt_i = _push_quote_atom(ch, i, sq_in_dq=_has_enclosing_dq(stack, outer_dq=outer_dq))
            if nxt_i != -1:
                i = nxt_i
                continue
            if ch == "{":
                stack[-1] = f"{param_sub}:{depth_k + 1}"
                i += 1
                continue
            if ch == "}":
                if depth_k > 0:
                    stack[-1] = f"{param_sub}:{depth_k - 1}"
                else:
                    stack.pop()
                i += 1
                if stop_when_empty and not stack:
                    return i
                continue
            i += 1
            continue

        # Command / compound contexts inside $(...)
        if ch == "\n":
            i += 1
            if top in (cmd_sub, "(", "case:body") or top.startswith((cmd_sub + ":", "(:", "case:body:")):
                cbase = (
                    top
                    if top in (cmd_sub, "(", "case:body")
                    else ("case:body" if top.startswith("case:body:") else top.split(":", 1)[0])
                )
                stack[-1] = f"{cbase}:cmd"
            continue
        if ch in " \t\r":
            if top.endswith(":asgn_cmd"):
                stack[-1] = top[:-9] + ":cmd"
            elif top.endswith(":asgn_decl"):
                stack[-1] = top[:-10] + ":decl"
            i += 1
            continue
        if ch == "#" and (i == 0 or s[i - 1].isspace() or s[i - 1] in ";|&()"):
            nl = s.find("\n", i + 1)
            if nl == -1:
                return n
            i = nl
            continue

        if top.startswith("((:"):
            p_depth = int(top.split(":", 1)[1])
            if ch == "\\":
                i = min(n, i + 2)
                continue
            nxt_i = _push_quote_atom(ch, i, allow_sq=False)
            if nxt_i != -1:
                i = nxt_i
                continue
            if ch == "(":
                stack[-1] = f"((:{p_depth + 1}"
                i += 1
                continue
            if ch == ")" and p_depth == 0 and i + 1 < n and s[i + 1] == ")":
                stack.pop()
                i += 2
                if stop_when_empty and not stack:
                    return i
                continue
            if ch == ")" and p_depth > 0:
                stack[-1] = f"((:{p_depth - 1}"
                i += 1
                continue
            i += 1
            continue

        if top.startswith("arr:"):
            _, arr_mode, arr_depth_s = top.split(":", 2)
            arr_depth = int(arr_depth_s)
            if ch == "\\":
                i = min(n, i + 2)
                continue
            nxt_i = _push_quote_atom(ch, i)
            if nxt_i != -1:
                i = nxt_i
                continue
            if ch == "(":
                stack[-1] = f"arr:{arr_mode}:{arr_depth + 1}"
                i += 1
                continue
            if ch == ")":
                if arr_depth > 0:
                    stack[-1] = f"arr:{arr_mode}:{arr_depth - 1}"
                    i += 1
                    continue
                stack.pop()
                if stack:
                    ptop = stack[-1]
                    if ptop in (cmd_sub, "(", "case:body") or ptop.startswith((cmd_sub + ":", "(:", "case:body:")):
                        pbase = (
                            ptop
                            if ptop in (cmd_sub, "(", "case:body")
                            else ("case:body" if ptop.startswith("case:body:") else ptop.split(":", 1)[0])
                        )
                        stack[-1] = f"{pbase}:{arr_mode}"
                i += 1
                if stop_when_empty and not stack:
                    return i
                continue
            i += 1
            continue

        if top in ("case:head0", "case:head1"):
            if ch == "\\":
                if not (i + 1 < n and s[i + 1] == "\n"):
                    stack[-1] = "case:head1"
                i = min(n, i + 2)
                continue
            head_idx = len(stack) - 1
            nxt_i = _push_quote_atom(ch, i)
            if nxt_i != -1:
                stack[head_idx] = "case:head1"
                i = nxt_i
                continue
            m_w = re.match(rf"[^\s;|&()<>#'\"`{dollar}\\]+", s[i:])
            if m_w:
                w = m_w.group(0)
                after_w = i + len(w)
                is_w_start = i == 0 or s[i - 1].isspace() or s[i - 1] in ";|&()"
                is_w_end = after_w >= n or s[after_w].isspace() or s[after_w] in ";|&()<>#"
                if top == "case:head1" and w == "in" and is_w_start and is_w_end:
                    stack[-1] = "case:pat:start"
                else:
                    stack[-1] = "case:head1"
                i = after_w
                continue
            stack[-1] = "case:head1"
            i += 1
            continue

        if top.startswith("case:pat:"):
            sub = top.rsplit(":", 1)[1]
            if sub == "start":
                if ch == ";":
                    i += 1
                    continue
                if re.match(r"esac(?=$|[\s;|&)<>#])", s[i:]):
                    stack.pop()
                    i += 4
                    if stop_when_empty and not stack:
                        return i
                    continue
                if ch == "(":
                    stack[-1] = "case:pat:0"
                    i += 1
                    continue
            if sub == "alt" and ch == "(":
                stack[-1] = "case:pat:0"
                i += 1
                continue
            p_depth = 0 if sub in ("start", "alt") else int(sub)
            if ch == "\\":
                if not (i + 1 < n and s[i + 1] == "\n"):
                    stack[-1] = f"case:pat:{p_depth}"
                i = min(n, i + 2)
                continue
            pat_idx = len(stack) - 1
            nxt_i = _push_quote_atom(ch, i)
            if nxt_i != -1:
                stack[pat_idx] = f"case:pat:{p_depth}"
                i = nxt_i
                continue
            if ch == "|" and p_depth == 0:
                stack[-1] = "case:pat:alt"
                i += 1
                continue
            if ch == "(":
                stack[-1] = f"case:pat:{p_depth + 1}"
                i += 1
                continue
            if ch == ")":
                stack[-1] = f"case:pat:{p_depth - 1}" if p_depth > 0 else "case:body:cmd"
                i += 1
                continue
            stack[-1] = f"case:pat:{p_depth}"
            i += 1
            continue

        if top in (cmd_sub, "(", "case:body") or top.startswith((cmd_sub + ":", "(:", "case:body:")):
            if top in (cmd_sub, "(", "case:body"):
                base, pos_mode = top, "cmd"
            elif top.startswith("case:body:"):
                base, pos_mode = "case:body", top[10:]
            else:
                base, pos_mode = top.split(":", 1)

            if ch == "\\":
                if i + 1 < n and s[i + 1] == "\n":
                    i += 2
                    continue
                if pos_mode == "cmd":
                    stack[-1] = f"{base}:arg"
                i = min(n, i + 2)
                continue
            if s.startswith((";;&", ";;", ";&"), i):
                step_w = 3 if s.startswith(";;&", i) else 2
                stack[-1] = "case:pat:start" if base == "case:body" else f"{base}:cmd"
                i += step_w
                continue
            if ch == "&" and i + 1 < n and s[i + 1] == ">":
                i += 3 if (i + 2 < n and s[i + 2] == ">") else 2
                continue
            if ch in "<>":
                if i + 1 < n and s[i + 1] == "(":
                    stack.append("(:cmd")
                    i += 2
                    continue
                if s.startswith(("<<<", "<<-"), i):
                    i += 3
                elif s.startswith((">>", "<<", "<&", ">&", "<>", ">|"), i):
                    i += 2
                else:
                    i += 1
                continue
            if ch in (";", "|", "&"):
                i += 2 if s.startswith(("||", "&&", "|&"), i) else 1
                stack[-1] = f"{base}:cmd"
                continue
            if s.startswith("((", i):
                stack[-1] = f"{base}:arg"
                stack.append("((:0")
                i += 2
                continue
            if ch == "(":
                stack[-1] = f"{base}:arg"
                stack.append("(:cmd")
                i += 1
                continue
            if ch == ")":
                if base == "case:body":
                    stack.pop()
                    if stop_when_empty and not stack:
                        return i
                    continue
                stack.pop()
                i += 1
                if stop_when_empty and not stack:
                    return i
                continue
            if ch == "{" and (i + 1 >= n or s[i + 1].isspace() or s[i + 1] == "#") and pos_mode == "cmd":
                stack[-1] = f"{base}:cmd"
                i += 1
                continue
            if ch == "}" and (i + 1 >= n or s[i + 1].isspace() or s[i + 1] in ";|&)<>#") and pos_mode == "cmd":
                stack[-1] = f"{base}:arg"
                i += 1
                continue
            if pos_mode in ("cmd", "decl") and (i == 0 or s[i - 1].isspace() or s[i - 1] in ";|&()"):
                m_asgn = re.match(r"[A-Za-z_][A-Za-z0-9_]*\+?=", s[i:])
                if m_asgn:
                    j = i + len(m_asgn.group(0))
                    if j < n and s[j] == "(":
                        stack.append(f"arr:{pos_mode}:0")
                        i = j + 1
                        continue
                    stack[-1] = f"{base}:asgn_{pos_mode}"
                    i = j
                    continue
            cmd_idx = len(stack) - 1
            nxt_i = _push_quote_atom(ch, i)
            if nxt_i != -1:
                if pos_mode == "cmd":
                    stack[cmd_idx] = f"{base}:arg"
                i = nxt_i
                continue
            if pos_mode == "cmd":
                m_fn = re.match(rf"{_FUNC_DECL_PAT}(?=$|[\s\{{(#])", s[i:])
                if m_fn:
                    i += len(m_fn.group(0))
                    continue
                if ch == "!" and (i + 1 >= n or s[i + 1].isspace()):
                    i += 1
                    continue
            m_word = re.match(r"[A-Za-z_][A-Za-z0-9_.:-]*", s[i:])
            if m_word:
                word = m_word.group(0)
                after_i = i + len(word)
                at_delim = after_i >= n or s[after_i].isspace() or s[after_i] in ";|&()<>#"
                if pos_mode == "cmd" and at_delim:
                    if word == "case":
                        stack[-1] = f"{base}:arg"
                        stack.append("case:head0")
                    elif word == "esac" and base == "case:body":
                        stack.pop()
                    elif word in ("if", "then", "else", "elif", "while", "until", "do", "time", "builtin"):
                        stack[-1] = f"{base}:cmd"
                    elif word in ("local", "declare", "typeset", "export", "readonly"):
                        stack[-1] = f"{base}:decl"
                    else:
                        stack[-1] = f"{base}:arg"
                elif pos_mode == "cmd":
                    stack[-1] = f"{base}:arg"
                i = after_i
                if stop_when_empty and not stack:
                    return i
                continue
            if pos_mode == "cmd":
                stack[-1] = f"{base}:arg"
            i += 1
            continue

        i += 1
    return n


def _advance_quote_state(
    line: str, state: str | tuple[str, ...] | None
) -> str | tuple[str, ...] | None:
    """Tracks open single/ANSI-C/double/backtick quote state (including nested $(...) inside double quotes) across a physical line."""
    if state is None:
        stack: list[str] = []
    elif isinstance(state, tuple):
        stack = list(state)
    else:
        stack = [state]
    _scan_quote_stack(line + "\n", 0, stack, stop_when_empty=False)
    if not stack:
        return None
    if len(stack) == 1:
        return stack[0]
    return tuple(stack)


def _find_unquoted_heredoc(
    line: str,
    initial_state: str | tuple[str, ...] | None = None,
) -> tuple[str, bool, str] | None:
    """Finds the first unquoted heredoc operator outside literal quotes.

    Returns (eof_token, is_python_heredoc, unquoted_text_up_to_heredoc) or None.
    Heredocs inside command substitutions or backticks are still detected.
    """
    s = line.strip()
    if not s or s.startswith("#"):
        return None
    dollar = chr(36)
    ansi_sq = dollar + "'"
    cmd_sub = dollar + "("
    arith_sub = dollar + "(("
    param_sub = dollar + "{"
    if initial_state is None:
        stack: list[str] = []
    elif isinstance(initial_state, tuple):
        stack = list(initial_state)
    else:
        stack = [initial_state]

    hd_op_re = re.compile(r"""<<-?\s*(?:'([A-Za-z0-9_]+)'|"([A-Za-z0-9_]+)"|\\?([A-Za-z0-9_]+))""")
    n = len(line)
    i = 0
    init_subshells = sum(
        1
        for fr in stack
        if fr in (cmd_sub, "(", "`") or fr.startswith((cmd_sub + ":", "(:"))
    )
    spans_stack: list[list[tuple[int, int]]] = [[] for _ in range(init_subshells + 1)]
    span_start: int | None = None

    def _in_cmd_context() -> bool:
        if not stack:
            return True
        top_f = stack[-1]
        return (
            top_f in (cmd_sub, "(", "case:body", "`")
            or top_f.startswith((cmd_sub + ":", "(:", "case:body:"))
        )

    def _flush_span(end_idx: int) -> None:
        nonlocal span_start
        if span_start is not None:
            if end_idx > span_start:
                spans_stack[-1].append((span_start, end_idx))
            span_start = None

    def _push_subshell(frame: str) -> None:
        _flush_span(i)
        stack.append(frame)
        spans_stack.append([])

    def _pop_subshell() -> None:
        nonlocal span_start
        span_start = None
        stack.pop()
        if len(spans_stack) > 1:
            spans_stack.pop()

    while i < n:
        in_cmd = _in_cmd_context()
        ch = line[i]
        if in_cmd:
            if span_start is None:
                span_start = i
            top = stack[-1] if stack else None
            if top != "`" and ch == "#" and (i == 0 or line[i - 1].isspace() or line[i - 1] in ";|&()"):
                _flush_span(i)
                break
            if (
                ch == "<"
                and i + 1 < n
                and line[i + 1] == "<"
                and not (i + 2 < n and line[i + 2] == "<")
                and not (i > 0 and line[i - 1] == "<")
            ):
                m_hd = hd_op_re.match(line, i)
                if m_hd:
                    eof_tok = m_hd.group(1) or m_hd.group(2) or m_hd.group(3) or ""
                    if eof_tok:
                        _flush_span(m_hd.end())
                        cmd_text = " ".join(line[a:b] for a, b in spans_stack[-1])
                        last_clause = re.split(r"[;|&(\n]", cmd_text)[-1]
                        is_py = bool(
                            PY_HEREDOC_START_RE.search(last_clause)
                            and not re.search(rf"(?:^|\s)-[{_PY_NONARG_FLAG_CHARS}]*c(?:\s|{dollar})", last_clause)
                        )
                        return eof_tok, is_py, last_clause
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if top == "`" and ch == "`":
                _pop_subshell()
                i += 1
                continue
            if ch == dollar and i + 1 < n and line[i + 1] == "'":
                _flush_span(i)
                stack.append(ansi_sq)
                i += 2
                continue
            if ch in ("'", '"'):
                _flush_span(i)
                stack.append(ch)
                i += 1
                continue
            if top != "`" and ch == "`":
                _push_subshell("`")
                i += 1
                continue
            if ch == dollar and i + 2 < n and line[i + 1 : i + 3] == "((":
                is_sub, end_ddp, closed_ddp = _scan_dollar_double_paren(line, i)
                if not is_sub:
                    _flush_span(i)
                    if closed_ddp:
                        i = end_ddp
                    else:
                        stack.append(arith_sub + ":0")
                        i += 3
                else:
                    _push_subshell(cmd_sub + ":arg")
                    _push_subshell("(:cmd")
                    i += 3
                continue
            if ch == dollar and i + 1 < n and line[i + 1] == "(":
                _push_subshell(cmd_sub + ":cmd")
                i += 2
                continue
            if ch == dollar and i + 1 < n and line[i + 1] == "{":
                _flush_span(i)
                stack.append(param_sub + ":0")
                i += 2
                continue
            if line.startswith("((", i):
                _flush_span(i)
                stack.append("((:0")
                i += 2
                continue
            if ch in "<>" and i + 1 < n and line[i + 1] == "(":
                _push_subshell("(:cmd")
                i += 2
                continue
            if top and (top == "case:body" or top.startswith("case:body:")):
                if line.startswith((";;&", ";;", ";&"), i):
                    _flush_span(i)
                    stack[-1] = "case:pat:start"
                    i += 3 if line.startswith(";;&", i) else 2
                    continue
                if re.search(r"(?:^|[;|&({\n]|;;&?|;&)\s*$", line[:i]) and re.match(
                    rf"esac(?={dollar}|[\s;|&)<>#])", line[i:]
                ):
                    _flush_span(i)
                    stack.pop()
                    i += 4
                    continue
                if ch == ")":
                    _flush_span(i)
                    stack.pop()
                    continue
            if (
                stack
                and re.search(r"(?:^|[;|&({\n]|\b(?:then|do|else|elif))\s*$", line[:i])
                and re.match(r"case(?=\s)", line[i:])
            ):
                _flush_span(i)
                stack.append("case:head0")
                i += 4
                continue
            if ch == "(":
                _push_subshell("(:cmd")
                i += 1
                continue
            if top and (top in (cmd_sub, "(") or top.startswith((cmd_sub + ":", "(:"))) and ch == ")":
                _pop_subshell()
                i += 1
                continue
            i += 1
            continue

        top = stack[-1]
        if top == "'":
            if ch == "'":
                stack.pop()
            i += 1
            continue
        if top == ansi_sq:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == "'":
                stack.pop()
            i += 1
            continue
        if top in ('"', "sq_dq"):
            if ch == "\\" and i + 1 < n:
                if top == '"' or line[i + 1] in ('"', "\\", "`", dollar):
                    i += 2
                    continue
            if ch == ('"' if top == '"' else "'"):
                stack.pop()
                i += 1
                continue
            if ch == "`":
                end_bt = _skip_shell_atom(line, i)
                if end_bt >= i + 2 and line[end_bt - 1] == "`":
                    inner_hd = _find_unquoted_heredoc(
                        _unescape_bash_dq_python(line[i + 1 : end_bt - 1])
                    )
                    if inner_hd is not None:
                        return inner_hd
                    i = end_bt
                    continue
                stack.append("`")
                spans_stack.append([])
                i += 1
                continue
            if ch == dollar and i + 2 < n and line[i + 1 : i + 3] == "((":
                is_sub, end_ddp, closed_ddp = _scan_dollar_double_paren(line, i)
                if not is_sub:
                    if closed_ddp:
                        i = end_ddp
                    else:
                        stack.append(arith_sub + ":0")
                        i += 3
                else:
                    stack.append(cmd_sub + ":arg")
                    spans_stack.append([])
                    stack.append("(:cmd")
                    spans_stack.append([])
                    i += 3
                continue
            if ch == dollar and i + 1 < n and line[i + 1] == "(":
                stack.append(cmd_sub + ":cmd")
                spans_stack.append([])
                i += 2
                continue
            if ch == dollar and i + 1 < n and line[i + 1] == "{":
                stack.append(param_sub + ":0")
                i += 2
                continue
            i += 1
            continue
        if top.startswith(param_sub + ":"):
            depth_k = int(top.rsplit(":", 1)[1])
            in_outer_dq = _has_enclosing_dq(stack)
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == '"':
                stack.append('"')
                i += 1
                continue
            if ch == "'":
                stack.append("sq_dq" if in_outer_dq else "'")
                i += 1
                continue
            if not in_outer_dq and ch == dollar and i + 1 < n and line[i + 1] == "'":
                stack.append(ansi_sq)
                i += 2
                continue
            if ch == "`":
                if in_outer_dq:
                    end_bt = _skip_shell_atom(line, i)
                    if end_bt >= i + 2 and line[end_bt - 1] == "`":
                        inner_hd = _find_unquoted_heredoc(
                            _unescape_bash_dq_python(line[i + 1 : end_bt - 1])
                        )
                        if inner_hd is not None:
                            return inner_hd
                        i = end_bt
                        continue
                stack.append("`")
                spans_stack.append([])
                i += 1
                continue
            if ch == dollar and i + 2 < n and line[i + 1 : i + 3] == "((":
                is_sub, end_ddp, closed_ddp = _scan_dollar_double_paren(line, i)
                if not is_sub:
                    if closed_ddp:
                        i = end_ddp
                    else:
                        stack.append(arith_sub + ":0")
                        i += 3
                else:
                    stack.append(cmd_sub + ":arg")
                    spans_stack.append([])
                    stack.append("(:cmd")
                    spans_stack.append([])
                    i += 3
                continue
            if ch == dollar and i + 1 < n and line[i + 1] == "(":
                stack.append(cmd_sub + ":cmd")
                spans_stack.append([])
                i += 2
                continue
            if ch == dollar and i + 1 < n and line[i + 1] == "{":
                stack.append(param_sub + ":0")
                i += 2
                continue
            if ch == "{":
                stack[-1] = f"{param_sub}:{depth_k + 1}"
                i += 1
                continue
            if ch == "}":
                if depth_k > 0:
                    stack[-1] = f"{param_sub}:{depth_k - 1}"
                else:
                    stack.pop()
                i += 1
                continue
            i += 1
            continue
        if top.startswith((arith_sub + ":", "((:", "arr:", "case:head", "case:pat:")):
            was_in_dq = _has_enclosing_dq(stack)
            sub_stack = [stack.pop()]
            nxt = _scan_quote_stack(
                line, i, sub_stack, stop_when_empty=True, outer_dq=was_in_dq
            )
            if sub_stack:
                stack.extend(sub_stack)
                if not _in_cmd_context():
                    break
            i = nxt if nxt > i else i + 1
            continue
        nxt = _scan_quote_stack(line, i, stack, stop_when_empty=False)
        if nxt <= i:
            i += 1
        else:
            break
    return None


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

def _extract_py_path_expr(node: ast.AST, var_map: dict[str, list[str]]) -> list[str]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, ast.Name):
        return list(var_map.get(node.id, []))
    if isinstance(node, ast.JoinedStr):
        parts: list[list[str]] = []
        for val in node.values:
            if isinstance(val, ast.Constant) and isinstance(val.value, str):
                parts.append([val.value])
            elif isinstance(val, ast.FormattedValue):
                sub = _extract_py_path_expr(val.value, var_map)
                if not sub:
                    return []
                parts.append(sub)
            else:
                return []
        acc = [""]
        for group in parts:
            acc = [a + b for a in acc for b in group]
        return acc
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        left = _extract_py_path_expr(node.left, var_map)
        right = _extract_py_path_expr(node.right, var_map)
        if right:
            valid_left = [l for l in left if l and not l.startswith("<")]
            if valid_left:
                return [f"{l.rstrip('/')}/{r.lstrip('/')}" for l in valid_left for r in right]
            return right
    if isinstance(node, ast.Call):
        if isinstance(node.func, ast.Name) and node.func.id == "Path" and node.args:
            return _extract_py_path_expr(node.args[0], var_map)
        if isinstance(node.func, ast.Attribute) and node.func.attr == "home":
            return ["~"]
    return []


def _extract_py_iter_paths(iter_node: ast.AST, var_map: dict[str, list[str]]) -> list[str]:
    if isinstance(iter_node, (ast.Tuple, ast.List, ast.Set)):
        vals: list[str] = []
        for elt in iter_node.elts:
            vals.extend(_extract_py_path_expr(elt, var_map))
        return vals
    if isinstance(iter_node, ast.Name) and iter_node.id in var_map:
        return list(var_map[iter_node.id])
    return []


def _analyze_python_ast(
    py_code: str,
    writes: list[str],
    reads: list[str],
    execs: list[str],
    py_risks: list[dict[str, object]],
    start_line_offset: int = 0,
) -> None:
    try:
        tree = ast.parse(py_code)
    except Exception:
        return
    var_map: dict[str, list[str]] = {}

    def _visit(node: ast.AST) -> None:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            seq_vals = _extract_py_iter_paths(node.value, var_map)
            if seq_vals:
                var_map[node.targets[0].id] = seq_vals
            else:
                p = _extract_py_path_expr(node.value, var_map)
                if p:
                    var_map[node.targets[0].id] = p
        elif isinstance(node, ast.For):
            if isinstance(node.target, ast.Name):
                items = _extract_py_iter_paths(node.iter, var_map)
                if items:
                    var_map[node.target.id] = items
            elif isinstance(node.target, (ast.Tuple, ast.List)) and isinstance(node.iter, (ast.Tuple, ast.List)):
                names = [elt.id if isinstance(elt, ast.Name) else "" for elt in node.target.elts]
                if any(names):
                    buckets: dict[str, list[str]] = {n: [] for n in names if n}
                    for row in node.iter.elts:
                        if isinstance(row, (ast.Tuple, ast.List)) and len(row.elts) == len(names):
                            for n, cell in zip(names, row.elts):
                                if n:
                                    buckets[n].extend(_extract_py_path_expr(cell, var_map))
                    for n, vals in buckets.items():
                        if vals:
                            var_map[n] = vals

        if isinstance(node, ast.Call):
            unparsed = ast.unparse(node) if hasattr(ast, "unparse") else ""
            if isinstance(node.func, ast.Attribute):
                attr = node.func.attr
                owners = _extract_py_path_expr(node.func.value, var_map)
                mod_name = node.func.value.id if isinstance(node.func.value, ast.Name) else ""
                if attr in ("write_text", "write_bytes"):
                    if owners:
                        for o in owners:
                            _add_unique(writes, o)
                    else:
                        _add_unique(writes, "file (python)")
                elif attr in ("read_text", "read_bytes") and owners:
                    for o in owners:
                        _add_unique(reads, o)
                elif attr == "parse" and mod_name == "ast":
                    _add_unique(execs, "ast.parse")
                elif mod_name in ("shutil", "os") and attr in ("copy", "copy2", "move", "replace") and len(node.args) >= 2:
                    dsts = _extract_py_path_expr(node.args[-1], var_map)
                    if dsts:
                        for d in dsts:
                            _add_unique(writes, d)
                    else:
                        _add_unique(writes, f"{mod_name}.{attr}")
                elif (
                    (mod_name == "shutil" and attr == "rmtree")
                    or (mod_name == "os" and attr in ("remove", "unlink", "rmdir", "system"))
                    or (attr in ("unlink", "rmdir") and mod_name not in ("shutil", "os"))
                ):
                    if mod_name in ("shutil", "os"):
                        targets = _extract_py_path_expr(node.args[0], var_map) if node.args else []
                    else:
                        targets = owners
                    if targets:
                        for t in targets:
                            _add_unique(writes, f"{attr}({t})")
                    else:
                        _add_unique(writes, f"{attr}(...)")
                    py_risks.append({
                        "line": start_line_offset + getattr(node, "lineno", 1),
                        "category": "fs-destructive",
                        "description": "destructive Python call",
                        "snippet": unparsed or (f"{mod_name}.{attr}(...)" if mod_name else f"{attr}(...)"),
                    })
                elif mod_name == "subprocess" and attr in ("run", "Popen", "call", "check_call", "check_output"):
                    _add_unique(execs, f"subprocess.{attr}")
                    py_risks.append({
                        "line": start_line_offset + getattr(node, "lineno", 1),
                        "category": "remote-exec",
                        "description": "Python subprocess execution",
                        "snippet": unparsed or f"subprocess.{attr}(...)",
                    })
                elif mod_name == "os" and attr in ("popen", "execl", "execle", "execlp", "execv", "execve", "execvp", "spawnl", "spawnv"):
                    _add_unique(execs, f"os.{attr}")
                    py_risks.append({
                        "line": start_line_offset + getattr(node, "lineno", 1),
                        "category": "remote-exec",
                        "description": "Python process execution",
                        "snippet": unparsed or f"os.{attr}(...)",
                    })
                elif attr in ("urlopen", "urlretrieve") or (mod_name == "socket" and attr in ("connect", "create_connection")):
                    _add_unique(execs, f"{mod_name or 'net'}.{attr}")
                    py_risks.append({
                        "line": start_line_offset + getattr(node, "lineno", 1),
                        "category": "net-write",
                        "description": "Python network call",
                        "snippet": unparsed or f"{attr}(...)",
                    })
            elif isinstance(node.func, ast.Name):
                fn_id = node.func.id
                if fn_id == "open" and len(node.args) >= 2:
                    mode_node = node.args[1]
                    if isinstance(mode_node, ast.Constant) and isinstance(mode_node.value, str):
                        if any(m in mode_node.value for m in ("w", "a", "x")):
                            targets = _extract_py_path_expr(node.args[0], var_map)
                            if targets:
                                for t in targets:
                                    _add_unique(writes, t)
                            else:
                                _add_unique(writes, "open(..., 'w')")
                elif fn_id in ("eval", "exec", "__import__"):
                    _add_unique(execs, fn_id)
                    py_risks.append({
                        "line": start_line_offset + getattr(node, "lineno", 1),
                        "category": "remote-exec",
                        "description": f"dynamic Python {fn_id}()",
                        "snippet": unparsed or f"{fn_id}(...)",
                    })

        for child in ast.iter_child_nodes(node):
            _visit(child)

    _visit(tree)


_PY_DASH_C_HEAD_RE = re.compile(r"^python3?(?:\s+-[A-Za-z0-9]+)*\s+-c\s+(['\"])")


def _consume_shell_ws(s: str) -> tuple[bool, str]:
    n = len(s)
    i = 0
    saw_blank = False
    while i < n:
        ch = s[i]
        if ch in (" ", "\t"):
            saw_blank = True
            i += 1
        elif ch == "\\" and i + 1 < n and s[i + 1] == "\n":
            i += 2
        elif ch == "\\" and i + 2 < n and s[i + 1 : i + 3] == "\r\n":
            i += 3
        else:
            break
    return (True, s[i:]) if saw_blank else (False, s)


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
        # Leading line continuations with any blank in the prefix count as whitespace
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
    dollar = chr(36)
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
        if ch == "'":
            j = s.find("'", i + 1, n)
            if j == -1:
                return None
            i = j + 1
            continue
        if ch in ('"', "`"):
            q_stack = [ch]
            j = _scan_quote_stack(s, i + 1, q_stack, stop_when_empty=True)
            if q_stack or j > n:
                return None
            i = j
            continue
        if ch == dollar and i + 1 < n and s[i + 1] in ("'", "{", "("):
            nxt = s[i + 1]
            if nxt == "'":
                q_stack = [dollar + "'"]
                j = _scan_quote_stack(s, i + 2, q_stack, stop_when_empty=True)
                if q_stack or j > n:
                    return None
                i = j
                continue
            if nxt == "{":
                q_stack = [dollar + "{:0"]
                j = _scan_quote_stack(s, i + 2, q_stack, stop_when_empty=True)
                if q_stack or j <= i + 3 or j > n:
                    return None
                i = j
                continue
            if i + 2 < n and s[i + 2] == "(":
                _is_sub, end_ddp, closed_ddp = _scan_dollar_double_paren(s, i)
                if not closed_ddp or end_ddp > n:
                    return None
                i = end_ddp
                continue
            sub_stack = [dollar + "("]
            j = _scan_bash_compound_tokens(s, i + 2, sub_stack, stop_when_empty=True)[0]
            if sub_stack or j > n:
                return None
            i = j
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


def _fold_bash_line_continuations(s: str) -> str:
    if "\\\n" not in s and "\\\r\n" not in s:
        return s
    dollar = chr(36)
    out: list[str] = []
    in_sq = False
    in_ansi_sq = False
    in_dq = False
    i, n = 0, len(s)
    while i < n:
        ch = s[i]
        if in_sq:
            if ch == "'":
                in_sq = False
            out.append(ch)
            i += 1
            continue
        if in_ansi_sq:
            if ch == "\\" and i + 1 < n:
                out.append(s[i : i + 2])
                i += 2
                continue
            if ch == "'":
                in_ansi_sq = False
            out.append(ch)
            i += 1
            continue
        if ch == "\\":
            if i + 1 < n and s[i + 1] == "\n":
                i += 2
                continue
            if i + 2 < n and s[i + 1 : i + 3] == "\r\n":
                i += 3
                continue
            if i + 1 < n:
                out.append(s[i : i + 2])
                i += 2
                continue
        if in_dq:
            if ch == '"':
                in_dq = False
            out.append(ch)
            i += 1
            continue
        if ch == "'":
            in_sq = True
            out.append(ch)
            i += 1
            continue
        if ch == dollar and i + 1 < n and s[i + 1] == "'":
            in_ansi_sq = True
            out.append(s[i : i + 2])
            i += 2
            continue
        if ch == '"':
            in_dq = True
            out.append(ch)
            i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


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


_LEADING_FD_REDIR_RE = re.compile(
    r"^(?:\\\r?\n)*(?:[0-9]+(?:\\\r?\n)+)*[0-9]+(?:\\\r?\n)*[<>]"
    r"|^\{[A-Za-z_][A-Za-z0-9_]*\}[<>]"
)


def _is_valid_core_cmd(cand: str) -> bool:
    if not cand or cand[0] == "#" or cand[0] in ";|&()<>\r\n":
        return False
    return _LEADING_FD_REDIR_RE.match(cand) is None


def _split_leading_env_prefix_details(stmt: str) -> tuple[list[str], str, tuple[str, str] | None]:
    orig = stmt.strip()
    if not orig or orig.startswith("#"):
        return [], orig, None
    env_items: list[str] = []
    cwd_assigns: dict[str, str] = {}
    used_wrapper = False
    cur = orig

    def _rec(item: str) -> None:
        if item and item not in env_items:
            env_items.append(item)

    def _rec_cwd(vname: str, op: str, raw_rhs: str) -> None:
        if vname.endswith("_CWD"):
            val = _extract_assign_scalar(raw_rhs)
            if op == "+=" and vname in cwd_assigns:
                val = cwd_assigns.pop(vname) + val
            else:
                cwd_assigns.pop(vname, None)
            cwd_assigns[vname] = val

    while _is_valid_core_cmd(cur):
        while _is_valid_core_cmd(cur):
            m_asgn = _ASSIGN_HEAD_RE.match(cur)
            if not m_asgn:
                break
            vname, op, rhs = m_asgn.group(1), m_asgn.group(2), m_asgn.group(3)
            tok_res = _consume_shell_token(rhs, allow_empty=True)
            if tok_res is None:
                return [], orig, None
            raw_rhs, tail = tok_res
            saw_ws, next_cur = _consume_shell_ws(tail)
            if not saw_ws or not _is_valid_core_cmd(next_cur):
                return [], orig, None
            _rec(vname)
            _rec_cwd(vname, op, raw_rhs)
            cur = next_cur

        w_res = _consume_shell_token(cur, allow_empty=False)
        if w_res is None or w_res[0] not in ("env", "/usr/bin/env"):
            break
        checkpoint = (list(env_items), cur, dict(cwd_assigns))
        saw_ws, env_cur = _consume_shell_ws(w_res[1])
        if not saw_ws or not _is_valid_core_cmd(env_cur):
            break
        opts_open, env_ok = True, True
        while env_cur:
            if not _is_valid_core_cmd(env_cur):
                env_ok = False
                break
            m_asgn = _ASSIGN_HEAD_RE.match(env_cur)
            if m_asgn:
                vname, op, rhs = m_asgn.group(1), m_asgn.group(2), m_asgn.group(3)
                tok_res = _consume_shell_token(rhs, allow_empty=True)
                if tok_res is None:
                    env_ok = False
                    break
                raw_rhs, tail = tok_res
                saw_ws2, next_env = _consume_shell_ws(tail)
                if not saw_ws2 or not _is_valid_core_cmd(next_env):
                    env_ok = False
                    break
                _rec(vname)
                _rec_cwd(vname, op, raw_rhs)
                env_cur = next_env
                continue
            if opts_open and env_cur.startswith("-"):
                opt_res = _consume_shell_token(env_cur, allow_empty=False)
                if opt_res is None:
                    env_ok = False
                    break
                opt_w, opt_t = opt_res
                if opt_w == "--":
                    opts_open = False
                    saw_ws2, env_cur = _consume_shell_ws(opt_t)
                    env_ok = saw_ws2 and _is_valid_core_cmd(env_cur)
                    if not env_ok:
                        break
                    continue
                if opt_w in ("-i", "--ignore-environment", "-"):
                    saw_ws2, env_cur = _consume_shell_ws(opt_t)
                    env_ok = saw_ws2 and _is_valid_core_cmd(env_cur)
                    if not env_ok:
                        break
                    _rec("-i")
                    cwd_assigns.clear()
                    continue
                if opt_w in ("-u", "--unset", "-iu"):
                    saw_ws2, after_u = _consume_shell_ws(opt_t)
                    u_res = (
                        _consume_shell_token(after_u, allow_empty=False)
                        if (saw_ws2 and _is_valid_core_cmd(after_u))
                        else None
                    )
                    if u_res is None:
                        env_ok = False
                        break
                    u_name = _extract_assign_scalar(u_res[0])
                    saw_ws3, env_cur = _consume_shell_ws(u_res[1])
                    if not _IDENT_RE.fullmatch(u_name) or not saw_ws3 or not _is_valid_core_cmd(env_cur):
                        env_ok = False
                        break
                    if opt_w == "-iu":
                        _rec("-i")
                        cwd_assigns.clear()
                    cwd_assigns.pop(u_name, None)
                    _rec(f"-u {u_name}")
                    continue
                if (opt_w.startswith("-u") and len(opt_w) > 2) or (opt_w.startswith("-iu") and len(opt_w) > 3):
                    is_iu = opt_w.startswith("-iu")
                    u_name = _extract_assign_scalar(opt_w[3:] if is_iu else opt_w[2:])
                    saw_ws2, env_cur = _consume_shell_ws(opt_t)
                    if not _IDENT_RE.fullmatch(u_name) or not saw_ws2 or not _is_valid_core_cmd(env_cur):
                        env_ok = False
                        break
                    if is_iu:
                        _rec("-i")
                        cwd_assigns.clear()
                    cwd_assigns.pop(u_name, None)
                    _rec(f"-u {u_name}")
                    continue
                if opt_w.startswith("--unset="):
                    u_name = _extract_assign_scalar(opt_w[len("--unset=") :])
                    saw_ws2, env_cur = _consume_shell_ws(opt_t)
                    if not _IDENT_RE.fullmatch(u_name) or not saw_ws2 or not _is_valid_core_cmd(env_cur):
                        env_ok = False
                        break
                    cwd_assigns.pop(u_name, None)
                    _rec(f"-u {u_name}")
                    continue
                env_ok = False
                break
            break
        if env_ok and _is_valid_core_cmd(env_cur):
            cur = env_cur
            used_wrapper = True
        else:
            env_items, cur, cwd_assigns = checkpoint
            break

    if (not env_items and not used_wrapper) or not _is_valid_core_cmd(cur):
        return [], orig, None
    cwd_assign = next(reversed(cwd_assigns.items()), None)
    return env_items, cur, cwd_assign


def _split_leading_env_prefix(stmt: str) -> tuple[list[str], str]:
    items, core_cmd, _ = _split_leading_env_prefix_details(stmt)
    return items, core_cmd


def _format_env_op_desc(core_desc: str, env_items: list[str]) -> str:
    return f"{core_desc} (env: {', '.join(env_items)})" if env_items else core_desc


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


def summarize_script_actions(
    script_text: str,
    work_dir: Path | None = None,
    mounts: list[Path] | None = None,
) -> dict[str, object]:
    wdir = work_dir if work_dir is not None else get_work_dir()
    mount_paths = [m.resolve() for m in (mounts or [])]
    lines = script_text.splitlines()
    non_empty = [l for l in lines if l.strip()]
    writes: list[str] = []
    reads: list[str] = []
    git_cmds: list[str] = []
    exec_cmds: list[str] = []
    cd_dirs: list[str] = []
    operations: list[tuple[str, str]] = []
    operation_items: list[dict[str, object]] = []
    operation_groups: list[tuple[str, list[tuple[str, str]]]] = []
    operation_steps: list[dict[str, object]] = []
    cur_group_dir = ""
    dir_stack: list[str] = []
    sh_vars: dict[str, list[str]] = {}

    home_str = str(Path.home())
    abs_home_prefixes = [home_str]
    for pfx in ("/home", "/Users"):
        if pfx not in abs_home_prefixes:
            abs_home_prefixes.append(pfx)
    abs_home_re = re.compile(
        r"(?:(?:"
        + "|".join(re.escape(p) for p in abs_home_prefixes)
        + r")/[A-Za-z0-9._-]+|(?:"
        + re.escape(home_str)
        + r"))(?:/[A-Za-z0-9._-]+)+"
    )

    def _resolve_external_repo_dir(token: str) -> str | None:
        clean = token.strip().strip("'\"")
        if not clean:
            return None
        w_res = wdir.resolve()
        w_parent = w_res.parent

        def _is_external(cand: str) -> bool:
            try:
                exp = os.path.expanduser(cand.replace("$HOME", home_str))
                res = (wdir / exp).resolve()
                if any(res.is_relative_to(m) or m.is_relative_to(res) for m in mount_paths):
                    return False
                return res != w_res and res != w_parent
            except Exception:
                return True

        parts = clean.split("/")
        if len(parts) >= 2 and parts[0] in ("$HOME", "~", ".."):
            cand1 = f"{parts[0]}/{parts[1]}"
            try:
                exp1 = os.path.expanduser(cand1.replace("$HOME", home_str))
                res1 = (wdir / exp1).resolve()
                if res1 == w_parent and len(parts) >= 3:
                    cand2 = f"{cand1}/{parts[2]}"
                    if _is_external(cand2):
                        return cand2
                if _is_external(cand1):
                    return cand1
            except Exception:
                return cand1
            return None

        if clean.startswith("/"):
            m_abs = abs_home_re.search(clean)
            if m_abs:
                matched = m_abs.group(0)
                aparts = matched.split("/")
                if len(aparts) >= 4 and aparts[1] in ("home", "Users"):
                    cand1 = "/".join(aparts[:4])
                    try:
                        res1 = Path(cand1).resolve()
                        if res1 == w_parent and len(aparts) >= 5:
                            cand2 = "/".join(aparts[:5])
                            if _is_external(cand2):
                                return cand2
                        if _is_external(cand1):
                            return cand1
                    except Exception:
                        return cand1
                elif home_str != "/" and matched.startswith(home_str.rstrip("/") + "/"):
                    h_parts = home_str.rstrip("/").split("/")
                    if len(aparts) > len(h_parts):
                        cand1 = "/".join(aparts[: len(h_parts) + 1])
                        if _is_external(cand1):
                            return cand1
        return None

    def _infer_op_dir(
        cmd_str: str,
        *,
        cwd_assign: tuple[str, str] | None = None,
        core_cmd: str | None = None,
        env_items: list[str] | None = None,
    ) -> tuple[str, str]:
        if cwd_assign is not None:
            cwd_var, raw_cwd = cwd_assign
            expanded_cwd = _expand_sh_vars(raw_cwd, sh_vars)
            target_cwd = ", ".join(expanded_cwd)
            rem_items = [it for it in (env_items or []) if it != cwd_var]
            rest_desc = _format_env_op_desc(core_cmd if core_cmd is not None else cmd_str, rem_items)
            try:
                exp0 = os.path.expanduser(expanded_cwd[0].replace(chr(36) + "HOME", home_str))
                if (wdir / exp0).resolve() != wdir.resolve():
                    return target_cwd, rest_desc
            except Exception:
                return target_cwd, rest_desc
        m_cwd_env = (
            re.match(
                r'^([A-Za-z_][A-Za-z0-9_]*_CWD)=("[^"]+"|\'[^\']+\'|[^\s;|&#()]+)\s+(.+)$',
                cmd_str,
            )
            if core_cmd is None
            else None
        )
        if m_cwd_env and _is_valid_core_cmd(m_cwd_env.group(3)):
            raw_cwd = m_cwd_env.group(2).strip("'\"")
            rest_cmd = m_cwd_env.group(3)
            expanded_cwd = _expand_sh_vars(raw_cwd, sh_vars)
            target_cwd = ", ".join(expanded_cwd)
            try:
                exp0 = os.path.expanduser(expanded_cwd[0].replace("$HOME", home_str))
                if (wdir / exp0).resolve() != wdir.resolve():
                    return target_cwd, rest_cmd
            except Exception:
                return target_cwd, rest_cmd
        if cur_group_dir:
            return cur_group_dir, cmd_str
        m_git_c = re.match(r"^git\s+-C\s+([^\s]+)\s+(.+)$", cmd_str)
        if m_git_c:
            expanded_d = _expand_sh_vars(m_git_c.group(1), sh_vars)
            return ", ".join(expanded_d), f"git {m_git_c.group(2)}"
        tokens = re.findall(
            r"(?:\$HOME|~|\.\.|/home/[A-Za-z0-9._-]+|/Users/[A-Za-z0-9._-]+|"
            + re.escape(home_str)
            + r")(?:/[^\s'\";|&]+)+",
            cmd_str,
        )
        if tokens:
            ext_dir = _resolve_external_repo_dir(tokens[0])
            if ext_dir:
                short_cmd = (
                    cmd_str.replace(f"{ext_dir}/", "")
                    .replace(f'"{ext_dir}"', ".")
                    .replace(f"'{ext_dir}'", ".")
                    .replace(ext_dir, ".")
                )
                return ext_dir, short_cmd
        return cur_group_dir, cmd_str

    def _append_group_item(g_dir: str, tag: str, short_desc: str) -> None:
        if not operation_groups or operation_groups[-1][0] != g_dir:
            operation_groups.append((g_dir, [(tag, short_desc)]))
        else:
            operation_groups[-1][1].append((tag, short_desc))

    def add_op(
        tag: str,
        desc: str,
        line: int = 0,
        end_line: int = 0,
        *,
        include_step: bool = True,
        cwd_assign: tuple[str, str] | None = None,
        core_cmd: str | None = None,
        env_items: list[str] | None = None,
    ) -> int | None:
        operations.append((tag, desc))
        g_dir, short_desc = (
            _infer_op_dir(desc, cwd_assign=cwd_assign, core_cmd=core_cmd, env_items=env_items)
            if tag in ("read", "write", "git", "exec")
            else (cur_group_dir, desc)
        )
        _append_group_item(g_dir, tag, short_desc)
        if include_step:
            step_no: int | None = len(operation_steps) + 1
            operation_steps.append(
                {
                    "step": step_no,
                    "line": line,
                    "end_line": end_line or line,
                    "tag": tag,
                    "desc": desc,
                    "dir": g_dir,
                }
            )
            item_kind = "step"
        else:
            step_no = None
            item_kind = "function"
        operation_items.append(
            {
                "step": step_no,
                "kind": item_kind,
                "child": False,
                "parent_step": None,
                "dir": g_dir,
            }
        )
        return step_no

    py_blocks = 0
    py_eof: str | None = None
    py_quote: str | None = None
    py_buf: list[str] = []
    py_start = 0
    py_env_items: list[str] = []
    sh_eof: str | None = None
    sh_env_items: list[str] = []
    sh_cwd_assign: tuple[str, str] | None = None

    def _py_item_dir_and_rel(item: str) -> tuple[str, str, bool]:
        m_del = re.match(r"^([a-z_]+)\((.+)\)$", item)
        prefix = f"{m_del.group(1)}(" if m_del else ""
        suffix = ")" if m_del else ""
        raw_p = m_del.group(2) if m_del else item
        if raw_p in ("file (python)", "open(..., 'w')", "..."):
            return cur_group_dir, item, False
        ext_dir = _resolve_external_repo_dir(raw_p)
        if ext_dir:
            rel = raw_p[len(ext_dir) :].lstrip("/") or "."
            return ext_dir, f"{prefix}{rel}{suffix}", True
        if cur_group_dir:
            return cur_group_dir, item, False
        p_norm = raw_p.removeprefix("./")
        if "/" in p_norm and not p_norm.startswith("/"):
            parent, name = p_norm.rsplit("/", 1)
            return parent, f"{prefix}{name}{suffix}", False
        return "", item, False

    def _format_py_items(items: list[str], max_shown: int = 8) -> str:
        if len(items) <= max_shown:
            return ", ".join(items)
        shown = ", ".join(items[:max_shown])
        rem = len(items) - max_shown
        return f"{shown} (+{rem} more, {len(items)} total)"

    def _emit_py_op(
        buf_lines: list[str],
        start_line: int,
        end_line: int = 0,
        *,
        include_step: bool = True,
        env_items: list[str] | None = None,
        dq_escaped: bool = False,
    ) -> None:
        pw: list[str] = []
        pr: list[str] = []
        pe: list[str] = []
        py_src = "\n".join(buf_lines)
        if dq_escaped and "\\\"" in py_src:
            try:
                ast.parse(py_src)
            except SyntaxError:
                py_src = _unescape_bash_dq_python(py_src)
        _analyze_python_ast(py_src, pw, pr, pe, [], start_line)
        for x in pw:
            _add_unique(writes, x)
        for x in pr:
            _add_unique(reads, x)
        for x in pe:
            _add_unique(exec_cmds, x)

        dir_buckets: dict[str, dict[str, list[str]]] = {}
        has_external = False
        for kind, raw_list in (("write", pw), ("read", pr)):
            for entry in raw_list:
                g_dir, rel_entry, is_ext = _py_item_dir_and_rel(entry)
                if is_ext:
                    has_external = True
                bucket = dir_buckets.setdefault(g_dir, {"write": [], "read": []})
                if rel_entry not in bucket[kind]:
                    bucket[kind].append(rel_entry)

        n_lines = len([ln for ln in buf_lines if ln.strip()]) or len(buf_lines) or 1
        total_paths = len(pw) + len(pr)
        if len(dir_buckets) > 1 or has_external or total_paths > 1:
            head_desc = _format_env_op_desc(
                f"{n_lines} line{'s' if n_lines != 1 else ''}"
                + (f" — calls: {', '.join(pe)}" if pe else ""),
                env_items or [],
            )
            parent_step = add_op("python", head_desc, line=start_line, end_line=end_line, include_step=include_step)
            for g_dir, bucket in dir_buckets.items():
                for kind in ("write", "read"):
                    k_items = bucket[kind]
                    if not k_items:
                        continue
                    formatted = _format_py_items(k_items)
                    op_text = f"{g_dir}: {formatted}" if (g_dir and g_dir != cur_group_dir) else formatted
                    operations.append((kind, op_text))
                    _append_group_item(g_dir, kind, formatted)
                    operation_items.append(
                        {
                            "step": None,
                            "kind": "child",
                            "child": True,
                            "parent_step": parent_step,
                            "dir": g_dir,
                        }
                    )
            return

        parts = []
        if pw:
            parts.append("writes: " + _format_py_items(pw))
        if pr:
            parts.append("reads: " + _format_py_items(pr))
        if pe:
            parts.append("calls: " + ", ".join(pe))
        desc = _format_env_op_desc(
            f"{n_lines} line{'s' if n_lines != 1 else ''}"
            + (f" — {'; '.join(parts)}" if parts else ""),
            env_items or [],
        )
        add_op("python", desc, line=start_line, end_line=end_line, include_step=include_step)
    sh_cmd: str = ""
    sh_lines: int = 0
    sh_start: int = 0
    py_in_func: bool = False
    sh_in_func: bool = False
    compound_stack: list[str] = []
    func_dir_stack: list[str] = []
    arr_target_var: str | None = None

    def _classify_shell_stmt(stmt: str, line_no: int, end_no: int, *, in_func: bool) -> None:
        nonlocal cur_group_dir
        st = stmt.strip()
        if not st or st.startswith("#"):
            return
        st_code = _strip_unquoted_comment(st).strip()
        if not st_code:
            return
        if re.match(r"^(?:echo|printf)\b", st) and not _has_unquoted_redirect(st):
            return
        if re.match(r"^set\s+[+-][A-Za-z]", st_code):
            return
        if st_code == "(":
            dir_stack.append(cur_group_dir)
            return
        if st_code == ")":
            cur_group_dir = dir_stack.pop() if dir_stack else ""
            return
        m_for = FOR_LOOP_RE.match(st_code)
        if m_for:
            items = _parse_for_items(m_for.group(2))
            if items:
                sh_vars[m_for.group(1)] = items
            return
        parsed_vars = _parse_var_assignment(st)
        if parsed_vars is not None:
            _apply_var_assignments(sh_vars, parsed_vars)
            return
        if CONTROL_FLOW_SKIP_RE.match(st_code):
            return
        m_cd = re.match(r"^cd\s+(.+)$", st_code)
        if m_cd:
            expanded_targets = _expand_sh_vars(m_cd.group(1), sh_vars)
            if len(expanded_targets) > 1:
                cur_group_dir = ", ".join(expanded_targets)
                for t in expanded_targets:
                    _add_unique(cd_dirs, t)
            else:
                raw_target = expanded_targets[0]
                cur_group_dir = raw_target
                try:
                    exp_path = os.path.expanduser(raw_target.replace(chr(36) + "HOME", str(Path.home())))
                    resolved_cd = (wdir / exp_path).resolve()
                    if resolved_cd != wdir.resolve():
                        _add_unique(cd_dirs, raw_target)
                    else:
                        cur_group_dir = ""
                except Exception:
                    _add_unique(cd_dirs, raw_target)
            return
        env_items, core_cmd, cwd_assign = _split_leading_env_prefix_details(st)
        op_desc = _format_env_op_desc(core_cmd, env_items)
        inc = not in_func
        op_kw = dict(
            line=line_no,
            end_line=end_no,
            include_step=inc,
            cwd_assign=cwd_assign,
            core_cmd=core_cmd,
            env_items=env_items,
        )
        if re.match(r"^git\s+", core_cmd):
            _add_unique(git_cmds, op_desc)
            add_op("git", op_desc, **op_kw)
            return
        if re.match(r"^(?:rm|cp|mv|mkdir|chmod|touch)\s+", core_cmd):
            _add_unique(writes, op_desc)
            add_op("write", op_desc, **op_kw)
            return
        if re.match(r"^(?:cat|nl|grep|ls|head|tail|find|which|command\s+-v|wc|stat|file|sed\s+-n)\s+", core_cmd):
            _add_unique(reads, op_desc)
            add_op("read", op_desc, **op_kw)
            return
        add_op("exec", op_desc, **op_kw)
        _add_unique(exec_cmds, op_desc)

    for idx, raw, end_idx in _iter_logical_lines(script_text):
        s = raw.strip()
        if py_eof is not None:
            if s == py_eof:
                _emit_py_op(py_buf, py_start, idx, include_step=not py_in_func, env_items=py_env_items)
                py_eof = None
                py_buf = []
                py_env_items = []
            else:
                py_buf.append(raw)
            continue
        if py_quote is not None:
            if s == py_quote or (s.endswith(py_quote) and not s.endswith("\\" + py_quote)):
                if s != py_quote:
                    py_buf.append(raw.rstrip()[:-1])
                _emit_py_op(
                    py_buf,
                    py_start,
                    idx,
                    include_step=not py_in_func,
                    env_items=py_env_items,
                    dq_escaped=(py_quote == '"'),
                )
                py_quote = None
                py_buf = []
                py_env_items = []
            else:
                py_buf.append(raw)
            continue
        if sh_eof is not None:
            if s == sh_eof:
                line_lbl = f"{sh_lines} line{'s' if sh_lines != 1 else ''}"
                base_sh_desc = f"{sh_cmd} ({line_lbl})"
                sh_desc = _format_env_op_desc(base_sh_desc, sh_env_items)
                sh_bucket = _format_env_op_desc(sh_cmd, sh_env_items)
                m_redir = HEREDOC_REDIRECT_TARGET_RE.search(sh_cmd)
                inc_sh = not sh_in_func
                sh_kw = dict(
                    line=sh_start,
                    end_line=idx,
                    include_step=inc_sh,
                    cwd_assign=sh_cwd_assign,
                    core_cmd=base_sh_desc,
                    env_items=sh_env_items,
                )
                if m_redir:
                    target_f = m_redir.group(1).strip("'\"")
                    _add_unique(writes, target_f)
                    add_op("write", sh_desc, **sh_kw)
                elif re.match(r"^git\s+", sh_cmd):
                    _add_unique(git_cmds, sh_bucket)
                    add_op("git", sh_desc, **sh_kw)
                else:
                    _add_unique(exec_cmds, sh_bucket)
                    add_op("exec", sh_desc, **sh_kw)
                sh_eof = None
                sh_cmd = ""
                sh_env_items = []
                sh_cwd_assign = None
                sh_lines = 0
                sh_start = 0
            else:
                sh_lines += 1
            continue
        if not s or s.startswith("#"):
            continue

        was_in_func = any(f.startswith("func:") for f in compound_stack)
        was_in_arr = any(_frame_kind(f).startswith("arr:") for f in compound_stack)
        _bash_compound_delta(raw, stack=compound_stack)
        now_func_cnt = sum(1 for f in compound_stack if f.startswith("func:"))
        while len(func_dir_stack) < now_func_cnt:
            func_dir_stack.append(cur_group_dir)
        while len(func_dir_stack) > now_func_cnt:
            cur_group_dir = func_dir_stack.pop()
        now_in_func = now_func_cnt > 0
        now_in_arr = any(_frame_kind(f).startswith("arr:") for f in compound_stack)

        s_code = _strip_unquoted_comment(s).strip()
        if not was_in_arr and now_in_arr:
            open_assigns = _parse_var_assignment(s_code + ")")
            if open_assigns is not None:
                _apply_var_assignments(sh_vars, open_assigns)
                arr_target_var = open_assigns[-1][0] if open_assigns else None
                continue
            arr_target_var = None
        elif was_in_arr and now_in_arr:
            inner_rhs = _consume_pure_assign_rhs("(" + s_code + ")")
            if inner_rhs is not None and not inner_rhs[1].strip():
                if arr_target_var and inner_rhs[0]:
                    sh_vars[arr_target_var] = sh_vars.get(arr_target_var, []) + inner_rhs[0]
                continue
            _classify_shell_stmt(s, idx, end_idx, in_func=True)
            continue
        elif was_in_arr and not now_in_arr:
            close_rhs = _consume_pure_assign_rhs("(" + s_code)
            if close_rhs is not None and not close_rhs[1].strip():
                if arr_target_var and close_rhs[0]:
                    sh_vars[arr_target_var] = sh_vars.get(arr_target_var, []) + close_rhs[0]
                arr_target_var = None
                continue
            arr_target_var = None
            probe_arr = ["arr:cmd:0"]
            close_idx, _, _ = _scan_bash_compound_tokens(
                s_code, 0, probe_arr, stop_when_empty=True
            )
            if not probe_arr:
                before_close = s_code[: max(0, close_idx - 1)].strip()
                after_close = s_code[close_idx:].strip()
                if before_close and _consume_pure_assign_rhs("(" + before_close + ")") is None:
                    _classify_shell_stmt(before_close, idx, end_idx, in_func=True)
                for clause in _split_unquoted_semicolons(after_close):
                    _classify_shell_stmt(clause, idx, end_idx, in_func=was_in_func)
                continue

        if _FUNC_HEADER_RE.match(s_code):
            continue

        line_env_items, line_core_cmd, line_cwd_assign = _split_leading_env_prefix_details(s)
        m_py = PY_HEREDOC_START_RE.search(line_core_cmd)
        if m_py:
            py_blocks += 1
            py_eof = m_py.group(1)
            py_buf = []
            py_start = idx
            py_in_func = was_in_func or now_in_func
            py_env_items = line_env_items
            continue
        m_pyc_head = _PY_DASH_C_HEAD_RE.match(line_core_cmd)
        if m_pyc_head:
            py_blocks += 1
            q_ch = m_pyc_head.group(1)
            q_pos = m_pyc_head.end(1) - 1
            py_in_func = was_in_func or now_in_func
            if q_ch == "'":
                close_q = line_core_cmd.find("'", q_pos + 1)
                closed_code = line_core_cmd[q_pos + 1 : close_q] if close_q != -1 else None
            else:
                q_stack = ['"']
                end_q = _scan_quote_stack(line_core_cmd, q_pos + 1, q_stack, stop_when_empty=True)
                closed_code = line_core_cmd[q_pos + 1 : end_q - 1] if not q_stack else None
            if closed_code is not None:
                _emit_py_op(
                    closed_code.splitlines() or [""],
                    idx,
                    end_idx,
                    include_step=not py_in_func,
                    env_items=line_env_items,
                    dq_escaped=(q_ch == '"'),
                )
            else:
                rest = line_core_cmd[q_pos + 1 :]
                py_quote = q_ch
                py_buf = [rest] if rest.strip() else []
                py_start = idx
                py_env_items = line_env_items
            continue
        m_sh = SHELL_HEREDOC_START_RE.search(line_core_cmd)
        if m_sh:
            sh_eof = m_sh.group(1)
            sh_cmd = line_core_cmd
            sh_env_items = line_env_items
            sh_cwd_assign = line_cwd_assign
            sh_lines = 0
            sh_start = idx
            sh_in_func = was_in_func or now_in_func
            continue

        m_fn_inline = _FUNC_INLINE_BODY_RE.match(s_code)
        if m_fn_inline and m_fn_inline.group(2).strip():
            opener_ch = m_fn_inline.group(1)
            opener_frame = "{}" if opener_ch == "{" else "("
            tail_s = m_fn_inline.group(2)
            probe_stack = [opener_frame]
            close_pos, _, _ = _scan_bash_compound_tokens(
                tail_s, 0, probe_stack, stop_when_empty=True
            )
            if not probe_stack:
                body_s = tail_s[: max(0, close_pos - 1)].strip()
                after_fn_s = tail_s[close_pos:].strip()
            else:
                body_s = tail_s.strip()
                after_fn_s = ""
            saved_dir = cur_group_dir
            for clause in _split_unquoted_semicolons(body_s):
                _classify_shell_stmt(clause, idx, end_idx, in_func=True)
            if not probe_stack:
                cur_group_dir = saved_dir
                for clause in _split_unquoted_semicolons(after_fn_s):
                    _classify_shell_stmt(clause, idx, end_idx, in_func=was_in_func)
            continue

        _classify_shell_stmt(s, idx, end_idx, in_func=was_in_func)

    rows: list[tuple[str, str]] = []
    for label, bucket in (
        ("write", writes),
        ("read", reads),
        ("git", git_cmds),
        ("exec", exec_cmds),
    ):
        if bucket:
            rows.append((label, ", ".join(bucket)))
    sh_tag = "bash"
    meta = f"{len(non_empty)} line{'s' if len(non_empty) != 1 else ''}"
    if py_blocks:
        meta += f", {sh_tag} + {py_blocks} python block{'s' if py_blocks != 1 else ''}"
    else:
        meta += f", {sh_tag}"
    if get_setting("token_stats")[0] != "false":
        stats_s = str(format_stats(script_text.encode("utf-8")))
        if " · " in stats_s:
            meta += " · " + stats_s.split(" · ", 1)[1]
    return {
        "meta": meta,
        "rows": rows,
        "operations": operations,
        "operation_items": operation_items,
        "operation_groups": operation_groups,
        "operation_steps": operation_steps,
        "cd_dirs": cd_dirs,
        "work_dir": str(wdir),
        "mounts": [str(m) for m in mount_paths],
    }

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


def _skip_shell_atom(s: str, i: int) -> int:
    """Advances past a single/ANSI-C/double-quoted literal, backtick, ${...}, or $((...)) starting at i."""
    dollar = chr(36)
    n = len(s)
    ch = s[i]
    if ch == "'":
        j = s.find("'", i + 1)
        return n if j == -1 else j + 1
    if ch == "`":
        j = i + 1
        while j < n:
            if s[j] == "\\" and j + 1 < n:
                j += 2
                continue
            if s[j] == "`":
                return j + 1
            j += 1
        return n
    if ch == '"':
        return _scan_quote_stack(s, i + 1, ['"'], stop_when_empty=True)
    if ch == dollar and i + 1 < n:
        nxt = s[i + 1]
        if nxt == "'":
            j = i + 2
            while j < n:
                if s[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if s[j] == "'":
                    return j + 1
                j += 1
            return n
        if nxt == "{":
            return _scan_quote_stack(s, i + 2, [dollar + "{:0"], stop_when_empty=True)
        if nxt == "(" and i + 2 < n and s[i + 2] == "(":
            return _scan_dollar_double_paren(s, i)[1]
        if nxt == "(":
            sub_stack = [dollar + "("]
            end_j = _scan_bash_compound_tokens(s, i + 2, sub_stack, stop_when_empty=True)[0]
            return end_j
    return i + 1


def _frame_kind(frame: str) -> str:
    return frame[5:] if frame.startswith("func:") else frame


def _push_compound_frame(work_stack: list[str], frame: str) -> int:
    """Pushes a compound frame (or binds a pending function header) and returns delta opens."""
    if work_stack and work_stack[-1] == "func:pending":
        work_stack[-1] = f"func:{frame}"
        return 0
    work_stack.append(frame)
    return 1


def _pop_matching_frame(work_stack: list[str], match_fn: object, stateless: bool) -> int:
    """Pops the matching frame (recovering across unclosed inner frames if present) and returns delta closes."""
    if work_stack and match_fn(_frame_kind(work_stack[-1])):  # type: ignore[operator]
        work_stack.pop()
        return 1
    for idx in range(len(work_stack) - 1, -1, -1):
        if match_fn(_frame_kind(work_stack[idx])):  # type: ignore[operator]
            del work_stack[idx:]
            return 1
    return 1 if stateless else 0


_CB_CASE_WORD_RE = re.compile(r"[^\s;|&()<>#'\"`$\\]+")
_CB_ESAC_BOUND_RE = re.compile(r"esac(?=$|[\s;|&)<>#])")
_CB_ASGN_PFX_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\+?=")
_CB_FUNC_DECL_RE = re.compile(rf"{_FUNC_DECL_PAT}(?=$|[\s\{{(#])")
_CB_WORD_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_.:-]*")


def _scan_bash_compound_tokens(
    s: str,
    start: int,
    work_stack: list[str],
    *,
    stateless: bool = False,
    stop_when_empty: bool = False,
    initial_cmd_pos: bool = True,
) -> tuple[int, int, int]:
    """Scans shell tokens in s[start:], updating work_stack and returning (end_pos, opens, closes)."""
    dollar = chr(36)
    cmd_sub = dollar + "("
    n = len(s)
    i = start
    opens = 0
    closes = 0
    cmd_pos = initial_cmd_pos
    decl_pos = False

    def _scan_inline_cmd_sub(pos: int) -> int | None:
        nonlocal opens
        if pos + 2 < n and s[pos + 2] == "(":
            _is_sub, end_ddp, closed_ddp = _scan_dollar_double_paren(s, pos)
            if closed_ddp:
                return end_ddp
        sub_stack = [cmd_sub]
        end_j, _, _ = _scan_bash_compound_tokens(
            s, pos + 2, sub_stack, stop_when_empty=True
        )
        if not sub_stack:
            return end_j
        work_stack.extend(sub_stack)
        opens += len(sub_stack)
        return None

    while i < n:
        top_raw = work_stack[-1] if work_stack else ""
        top = _frame_kind(top_raw)
        func_pfx = "func:" if top_raw.startswith("func:") else ""

        ch = s[i]
        if ch == "\n":
            i += 1
            if not (
                top.startswith("case:head")
                or top.startswith("case:pat:")
                or top.startswith("((:")
                or top.startswith("arr:")
            ):
                cmd_pos = True
                decl_pos = False
            continue
        if ch in " \t\r":
            i += 1
            continue
        if ch == "#" and (i == 0 or s[i - 1].isspace() or s[i - 1] in ";|&()"):
            nl = s.find("\n", i + 1)
            i = n if nl == -1 else nl
            continue

        # 1. Arithmetic command (( ... ))
        if top.startswith("((:"):
            p_depth = int(top.split(":", 1)[1])
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == dollar and i + 1 < n and s[i + 1] == "(" and not (i + 2 < n and s[i + 2] == "(" and not _is_subshell_cmd_sub(s, i)):
                end_sub = _scan_inline_cmd_sub(i)
                if end_sub is None:
                    return n, opens, closes
                i = end_sub
                continue
            if ch in ("'", '"', "`") or (ch == dollar and i + 1 < n and s[i + 1] in ("'", "{", "(")):
                i = _skip_shell_atom(s, i)
                continue
            if ch == "(":
                work_stack[-1] = f"{func_pfx}((:{p_depth + 1}"
                i += 1
                continue
            if ch == ")" and p_depth == 0 and i + 1 < n and s[i + 1] == ")":
                work_stack.pop()
                closes += 1
                cmd_pos = False
                decl_pos = False
                i += 2
                if stop_when_empty and not work_stack:
                    return i, opens, closes
                continue
            if ch == ")" and p_depth > 0:
                work_stack[-1] = f"{func_pfx}((:{p_depth - 1}"
                i += 1
                continue
            i += 1
            continue

        # 1b. Array literal assignment name=(...) / name+=(...)
        if top.startswith("arr:"):
            _, arr_mode, arr_depth_s = top.split(":", 2)
            arr_depth = int(arr_depth_s)
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == dollar and i + 1 < n and s[i + 1] == "(" and not (i + 2 < n and s[i + 2] == "(" and not _is_subshell_cmd_sub(s, i)):
                end_sub = _scan_inline_cmd_sub(i)
                if end_sub is None:
                    return n, opens, closes
                i = end_sub
                continue
            if ch in ("'", '"', "`") or (ch == dollar and i + 1 < n and s[i + 1] in ("'", "{", "(")):
                i = _skip_shell_atom(s, i)
                continue
            if ch == "(":
                work_stack[-1] = f"{func_pfx}arr:{arr_mode}:{arr_depth + 1}"
                i += 1
                continue
            if ch == ")":
                if arr_depth > 0:
                    work_stack[-1] = f"{func_pfx}arr:{arr_mode}:{arr_depth - 1}"
                    i += 1
                    continue
                work_stack.pop()
                closes += 1
                cmd_pos = arr_mode == "cmd"
                decl_pos = arr_mode == "decl"
                i += 1
                if stop_when_empty and not work_stack:
                    return i, opens, closes
                continue
            i += 1
            continue

        # 2. case <word> in header
        if top in ("case:head0", "case:head1"):
            if ch == "\\" and i + 1 < n:
                if s[i + 1] != "\n":
                    work_stack[-1] = f"{func_pfx}case:head1"
                i += 2
                continue
            if ch == dollar and i + 1 < n and s[i + 1] == "(" and not (i + 2 < n and s[i + 2] == "(" and not _is_subshell_cmd_sub(s, i)):
                work_stack[-1] = f"{func_pfx}case:head1"
                end_sub = _scan_inline_cmd_sub(i)
                if end_sub is None:
                    return n, opens, closes
                i = end_sub
                continue
            if ch in ("'", '"', "`") or (ch == dollar and i + 1 < n and s[i + 1] in ("'", "{", "(")):
                i = _skip_shell_atom(s, i)
                work_stack[-1] = f"{func_pfx}case:head1"
                continue
            m_w = _CB_CASE_WORD_RE.match(s, i)
            if m_w:
                w = m_w.group(0)
                after_w = i + len(w)
                is_w_start = i == 0 or s[i - 1].isspace() or s[i - 1] in ";|&()"
                is_w_end = after_w >= n or s[after_w].isspace() or s[after_w] in ";|&()<>#"
                if top == "case:head1" and w == "in" and is_w_start and is_w_end:
                    work_stack[-1] = f"{func_pfx}case:pat:start"
                else:
                    work_stack[-1] = f"{func_pfx}case:head1"
                i = after_w
                continue
            work_stack[-1] = f"{func_pfx}case:head1"
            i += 1
            continue

        # 3. case pattern [ ( ] pat [ | pat ]* ) or esac
        if top.startswith("case:pat:"):
            sub = top.rsplit(":", 1)[1]
            if sub == "start":
                if ch == ";":
                    i += 1
                    continue
                m_esac = _CB_ESAC_BOUND_RE.match(s, i)
                if m_esac:
                    work_stack.pop()
                    closes += 1
                    cmd_pos = False
                    decl_pos = False
                    i += 4
                    if stop_when_empty and not work_stack:
                        return i, opens, closes
                    continue
                if ch == "(":
                    work_stack[-1] = f"{func_pfx}case:pat:0"
                    i += 1
                    continue
            if sub == "alt" and ch == "(":
                work_stack[-1] = f"{func_pfx}case:pat:0"
                i += 1
                continue
            p_depth = 0 if sub in ("start", "alt") else int(sub)
            if ch == "\\" and i + 1 < n:
                if s[i + 1] != "\n":
                    work_stack[-1] = f"{func_pfx}case:pat:{p_depth}"
                i += 2
                continue
            if ch == dollar and i + 1 < n and s[i + 1] == "(" and not (i + 2 < n and s[i + 2] == "(" and not _is_subshell_cmd_sub(s, i)):
                work_stack[-1] = f"{func_pfx}case:pat:{p_depth}"
                end_sub = _scan_inline_cmd_sub(i)
                if end_sub is None:
                    return n, opens, closes
                i = end_sub
                continue
            if ch in ("'", '"', "`") or (ch == dollar and i + 1 < n and s[i + 1] in ("'", "{", "(")):
                i = _skip_shell_atom(s, i)
                work_stack[-1] = f"{func_pfx}case:pat:{p_depth}"
                continue
            if ch == "|" and p_depth == 0:
                work_stack[-1] = f"{func_pfx}case:pat:alt"
                i += 1
                continue
            if ch == "(":
                work_stack[-1] = f"{func_pfx}case:pat:{p_depth + 1}"
                i += 1
                continue
            if ch == ")":
                if p_depth > 0:
                    work_stack[-1] = f"{func_pfx}case:pat:{p_depth - 1}"
                else:
                    work_stack[-1] = f"{func_pfx}case:body"
                    cmd_pos = True
                    decl_pos = False
                i += 1
                continue
            work_stack[-1] = f"{func_pfx}case:pat:{p_depth}"
            i += 1
            continue

        # 4. Normal command / compound body scanning
        if ch == "\\" and i + 1 < n:
            if s[i + 1] == "\n":
                i += 2
                continue
            i += 2
            cmd_pos = False
            continue

        if s.startswith((";;&", ";;", ";&"), i):
            step_w = 3 if s.startswith(";;&", i) else 2
            if top == "case:body":
                work_stack[-1] = f"{func_pfx}case:pat:start"
            cmd_pos = True
            decl_pos = False
            i += step_w
            continue

        if ch == "&" and i + 1 < n and s[i + 1] == ">":
            i += 3 if (i + 2 < n and s[i + 2] == ">") else 2
            continue
        if ch in "<>":
            if i + 1 < n and s[i + 1] == "(":
                opens += _push_compound_frame(work_stack, "(")
                cmd_pos = True
                decl_pos = False
                i += 2
                continue
            if s.startswith(("<<<", "<<-"), i):
                i += 3
            elif s.startswith((">>", "<<", "<&", ">&", "<>", ">|"), i):
                i += 2
            else:
                i += 1
            continue

        if ch in (";", "|", "&"):
            if s.startswith(("||", "&&", "|&"), i):
                i += 2
            else:
                i += 1
            cmd_pos = True
            decl_pos = False
            continue

        if s.startswith("((", i):
            opens += _push_compound_frame(work_stack, "((:0")
            cmd_pos = False
            decl_pos = False
            i += 2
            continue

        if ch == "(":
            opens += _push_compound_frame(work_stack, "(")
            cmd_pos = True
            decl_pos = False
            i += 1
            continue

        if ch == ")":
            closes += _pop_matching_frame(
                work_stack, lambda k: k in ("(", cmd_sub), stateless
            )
            cmd_pos = False
            decl_pos = False
            i += 1
            if stop_when_empty and not work_stack:
                return i, opens, closes
            continue

        if ch == "{":
            is_standalone = i + 1 >= n or s[i + 1].isspace() or s[i + 1] == "#"
            if is_standalone and (cmd_pos or top_raw == "func:pending"):
                opens += _push_compound_frame(work_stack, "{}")
                cmd_pos = True
                decl_pos = False
                i += 1
                continue

        if ch == "}":
            is_closer_bound = i + 1 >= n or s[i + 1].isspace() or s[i + 1] in ";|&)<>#"
            if cmd_pos and is_closer_bound:
                closes += _pop_matching_frame(
                    work_stack, lambda k: k == "{}", stateless
                )
                cmd_pos = False
                decl_pos = False
                i += 1
                if stop_when_empty and not work_stack:
                    return i, opens, closes
                continue

        if (cmd_pos or decl_pos) and (i == 0 or s[i - 1].isspace() or s[i - 1] in ";|&()"):
            m_asgn_pfx = _CB_ASGN_PFX_RE.match(s, i)
            if m_asgn_pfx:
                j = i + len(m_asgn_pfx.group(0))
                if j < n and s[j] == "(":
                    arr_mode = "cmd" if cmd_pos else "decl"
                    work_stack.append(f"arr:{arr_mode}:0")
                    opens += 1
                    cmd_pos = False
                    decl_pos = False
                    i = j + 1
                    continue
                while j < n:
                    c = s[j]
                    if c.isspace() or c in ";|&()<>":
                        break
                    if c == "\\" and j + 1 < n:
                        j += 2
                        continue
                    if c == dollar and j + 1 < n and s[j + 1] == "(" and not (j + 2 < n and s[j + 2] == "(" and not _is_subshell_cmd_sub(s, j)):
                        end_sub = _scan_inline_cmd_sub(j)
                        if end_sub is None:
                            return n, opens, closes
                        j = end_sub
                        continue
                    if c in ("'", '"', "`") or (c == dollar and j + 1 < n and s[j + 1] in ("'", "{", "(")):
                        j = _skip_shell_atom(s, j)
                        continue
                    j += 1
                i = j
                continue

        if ch == dollar and i + 1 < n and s[i + 1] == "(" and not (i + 2 < n and s[i + 2] == "(" and not _is_subshell_cmd_sub(s, i)):
            end_sub = _scan_inline_cmd_sub(i)
            if end_sub is None:
                return n, opens, closes
            i = end_sub
            cmd_pos = False
            continue

        if ch in ("'", '"', "`") or (ch == dollar and i + 1 < n and s[i + 1] in ("'", "{", "(")):
            i = _skip_shell_atom(s, i)
            cmd_pos = False
            continue

        if cmd_pos:
            m_fn_decl = _CB_FUNC_DECL_RE.match(s, i)
            if m_fn_decl:
                opens += _push_compound_frame(work_stack, "func:pending")
                if work_stack[-1] == "func:func:pending":
                    work_stack[-1] = "func:pending"
                cmd_pos = True
                decl_pos = False
                i += len(m_fn_decl.group(0))
                continue

        if ch == "!" and (i + 1 >= n or s[i + 1].isspace()):
            i += 1
            continue

        m_word = _CB_WORD_RE.match(s, i)
        if m_word:
            word = m_word.group(0)
            after_i = i + len(word)
            at_delim = after_i >= n or s[after_i].isspace() or s[after_i] in ";|&()<>#"
            if cmd_pos and at_delim:
                if word == "if":
                    opens += _push_compound_frame(work_stack, "if")
                    cmd_pos = True
                elif word in ("for", "while", "until", "select"):
                    opens += _push_compound_frame(work_stack, "loop")
                    cmd_pos = word in ("while", "until")
                elif word == "case":
                    opens += _push_compound_frame(work_stack, "case:head0")
                    cmd_pos = False
                elif word == "fi":
                    closes += _pop_matching_frame(work_stack, lambda k: k == "if", stateless)
                    cmd_pos = False
                elif word == "done":
                    closes += _pop_matching_frame(work_stack, lambda k: k == "loop", stateless)
                    cmd_pos = False
                elif word == "esac":
                    closes += _pop_matching_frame(
                        work_stack, lambda k: k.startswith("case:"), stateless
                    )
                    cmd_pos = False
                elif word in ("then", "do", "else", "elif", "time", "builtin"):
                    cmd_pos = True
                elif word in ("local", "declare", "typeset", "export", "readonly"):
                    cmd_pos = False
                    decl_pos = True
                else:
                    cmd_pos = False
            else:
                cmd_pos = False
            i = after_i
            if stop_when_empty and not work_stack:
                return i, opens, closes
            continue

        cmd_pos = False
        i += 1

    return n, opens, closes


def _bash_compound_delta(
    line: str, stack: list[str] | None = None
) -> tuple[int, int, bool]:
    """Returns (opens, closes, starts_with_closer) for bash compound blocks/functions outside quotes/comments."""
    stripped = line.lstrip(" \t\r\n")
    if not stripped or stripped.startswith("#"):
        return 0, 0, False
    starts_closer = bool(_COMPOUND_CLOSER_START_RE.match(stripped))
    work_stack = stack if stack is not None else []
    _, opens, closes = _scan_bash_compound_tokens(
        line, 0, work_stack, stateless=(stack is None)
    )
    return opens, closes, starts_closer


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



_PY_EXEC_NAME_RE = re.compile(r"^(?:[^\s;|&()<>]*/)?python(?:3(?:\.[0-9]+)?)?$")
_PY_SHORT_FLAGS_RE = re.compile(rf"^-[{_PY_NONARG_FLAG_CHARS}0-9]+$")
_PY_SHORT_DASH_C_RE = re.compile(rf"^-[{_PY_NONARG_FLAG_CHARS}]*c$")
_PY_ATTACHED_DASH_C_RE = re.compile(rf"^-(?:[{_PY_NONARG_FLAG_CHARS}]*)c(.+)$", re.DOTALL)
_REDIR_OP_RE = re.compile(
    r"(?:[0-9]+|\{[A-Za-z_][A-Za-z0-9_]*\})?(?:&>>|&>|<<<|<<-|<<|>>|<&|>&|<>|>\|[<>]?|[<>])"
)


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


def _unescape_bash_dq_with_map(code: str) -> tuple[str, list[int]]:
    dollar = chr(36)
    out: list[str] = []
    idx_map: list[int] = []
    i, n = 0, len(code)
    while i < n:
        if code[i] == "\\" and i + 1 < n and code[i + 1] in ('"', "\\", "`", dollar):
            out.append(code[i + 1])
            idx_map.append(i)
            i += 2
        else:
            out.append(code[i])
            idx_map.append(i)
            i += 1
    idx_map.append(n)
    return "".join(out), idx_map


def _escape_bash_dq_backtick(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"').replace("`", "\\`")


def _advance_py_lex_state(
    lit: str,
    state: str | None,
    escaped: bool,
) -> tuple[str | None, bool]:
    k, m = 0, len(lit)
    while k < m:
        ch = lit[k]
        if state is None:
            escaped = False
            if ch == "#":
                state = "#"
                k += 1
            elif ch in ("'", '"'):
                if k + 2 < m and lit[k + 1] == ch and lit[k + 2] == ch:
                    state = ch * 3
                    k += 3
                else:
                    state = ch
                    k += 1
            else:
                k += 1
        elif state == "#":
            if ch == "\n":
                state = None
            k += 1
        elif state in ("'", '"'):
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == state or ch == "\n":
                state = None
            k += 1
        else:
            q_ch = state[0]
            if escaped:
                escaped = False
                k += 1
            elif ch == "\\":
                escaped = True
                k += 1
            elif ch == q_ch and k + 2 < m and lit[k + 1] == q_ch and lit[k + 2] == q_ch:
                state = None
                k += 3
            else:
                k += 1
    return state, escaped


def _iter_shell_cmd_subs(
    s: str,
    start: int = 0,
    end: int | None = None,
    *,
    in_dq: bool = False,
    stop_at_first: bool = False,
) -> list[tuple[int, int, str, bool]]:
    """Finds top-level active command substitutions (start, end, kind, bt_in_dq) in s[start:end]."""
    dollar = chr(36)
    ansi_sq = dollar + "'"
    cmd_sub = dollar + "("
    arith_sub = dollar + "(("
    param_sub = dollar + "{"
    limit = len(s) if end is None else min(len(s), end)
    frames: list[str] = ['"'] if in_dq else []
    out: list[tuple[int, int, str, bool]] = []
    i = start

    def _step_expansion(pos: int) -> int:
        c0 = s[pos]
        if c0 == "`":
            bt_dq = _has_enclosing_dq(frames)
            end_bt = min(limit, _skip_shell_atom(s, pos))
            out.append((pos, end_bt, "`", bt_dq))
            return max(pos + 1, end_bt)
        if c0 == dollar and pos + 1 < limit:
            nxt_c = s[pos + 1]
            if nxt_c == "{":
                frames.append(param_sub + ":0")
                return pos + 2
            if nxt_c == "(" and pos + 2 < limit and s[pos + 2] == "(" and not _is_subshell_cmd_sub(s, pos):
                frames.append(arith_sub + ":0")
                return pos + 3
            if nxt_c == "(":
                bt_dq = _has_enclosing_dq(frames)
                end_cs = min(limit, _skip_shell_atom(s, pos))
                out.append((pos, end_cs, cmd_sub, bt_dq))
                return max(pos + 2, end_cs)
        return -1

    while i < limit:
        ch = s[i]
        top = frames[-1] if frames else None
        if top is None:
            if ch == "'":
                j = s.find("'", i + 1)
                i = limit if (j == -1 or j >= limit) else j + 1
                continue
            if ch == dollar and i + 1 < limit and s[i + 1] == "'":
                q_st = [ansi_sq]
                i = min(limit, _scan_quote_stack(s, i + 2, q_st, stop_when_empty=True))
                continue
            if ch == "\\" and i + 1 < limit:
                i += 2
                continue
            if ch == '"':
                frames.append('"')
                i += 1
                continue
            nxt_i = _step_expansion(i)
            if nxt_i != -1:
                i = nxt_i
                if stop_at_first and out:
                    return out
                continue
            i += 1
            continue

        if top in ('"', "sq_dq"):
            if ch == "\\" and i + 1 < limit:
                if top == '"' or s[i + 1] in ('"', "\\", "`", dollar):
                    i += 2
                    continue
            if ch == ('"' if top == '"' else "'"):
                frames.pop()
                i += 1
                continue
            nxt_i = _step_expansion(i)
            if nxt_i != -1:
                i = nxt_i
                if stop_at_first and out:
                    return out
                continue
            i += 1
            continue

        if top.startswith(param_sub + ":"):
            depth_k = int(top.rsplit(":", 1)[1])
            in_outer_dq = _has_enclosing_dq(frames)
            if ch == "\\" and i + 1 < limit:
                i += 2
                continue
            if ch == '"':
                frames.append('"')
                i += 1
                continue
            if ch == "'":
                if in_outer_dq:
                    frames.append("sq_dq")
                    i += 1
                else:
                    j = s.find("'", i + 1)
                    i = limit if (j == -1 or j >= limit) else j + 1
                continue
            if not in_outer_dq and ch == dollar and i + 1 < limit and s[i + 1] == "'":
                q_st = [ansi_sq]
                i = min(limit, _scan_quote_stack(s, i + 2, q_st, stop_when_empty=True))
                continue
            nxt_i = _step_expansion(i)
            if nxt_i != -1:
                i = nxt_i
                if stop_at_first and out:
                    return out
                continue
            if ch == "{":
                frames[-1] = f"{param_sub}:{depth_k + 1}"
                i += 1
                continue
            if ch == "}":
                if depth_k > 0:
                    frames[-1] = f"{param_sub}:{depth_k - 1}"
                else:
                    frames.pop()
                i += 1
                continue
            i += 1
            continue

        depth_a = int(top.rsplit(":", 1)[1])
        if ch == "\\" and i + 1 < limit:
            i += 2
            continue
        if ch == '"':
            frames.append('"')
            i += 1
            continue
        nxt_i = _step_expansion(i)
        if nxt_i != -1:
            i = nxt_i
            if stop_at_first and out:
                return out
            continue
        if ch == "(":
            frames[-1] = f"{arith_sub}:{depth_a + 1}"
            i += 1
            continue
        if ch == ")" and depth_a == 0 and i + 1 < limit and s[i + 1] == ")":
            frames.pop()
            i += 2
            continue
        if ch == ")" and depth_a > 0:
            frames[-1] = f"{arith_sub}:{depth_a - 1}"
            i += 1
            continue
        i += 1
    return out


def _decode_py_dash_c_token(raw_tok: str) -> tuple[str, str, list[str], bool]:
    """Decodes a shell word argument to python -c.

    Returns (decoded_py_code, fallback_ast_code, embedded_cmd_subs, is_pure_single_quoted).
    """
    dollar = chr(36)
    py_parts: list[str] = []
    chunks: list[tuple[bool, str]] = []
    cmd_subs: list[str] = []
    has_shell_exp = False
    pure_sq = len(raw_tok) >= 2 and raw_tok[0] == "'" and raw_tok.find("'", 1) == len(raw_tok) - 1
    i, n = 0, len(raw_tok)

    def _add_lit(seg: str) -> None:
        if not seg:
            return
        py_parts.append(seg)
        if chunks and not chunks[-1][0]:
            chunks[-1] = (False, chunks[-1][1] + seg)
        else:
            chunks.append((False, seg))

    def _add_exp(raw_exp: str) -> None:
        nonlocal has_shell_exp
        has_shell_exp = True
        py_parts.append(raw_exp)
        chunks.append((True, raw_exp))

    def _collect_cmd_subs_in_span(sp_start: int, sp_end: int, *, dq_ctx: bool) -> None:
        for cs_start, cs_end, kind, bt_in_dq in _iter_shell_cmd_subs(
            raw_tok, sp_start, sp_end, in_dq=dq_ctx
        ):
            if kind == "`":
                inner_s = cs_start + 1
                inner_e = cs_end - 1 if (cs_end > inner_s and raw_tok[cs_end - 1] == "`") else cs_end
                sub_body = raw_tok[inner_s:inner_e]
                cmd_subs.append(_unescape_bash_dq_python(sub_body) if bt_in_dq else sub_body)
            else:
                inner_s = cs_start + 2
                inner_e = cs_end - 1 if (cs_end > inner_s and raw_tok[cs_end - 1] == ")") else cs_end
                cmd_subs.append(raw_tok[inner_s:inner_e])

    while i < n:
        ch = raw_tok[i]
        if ch == "'":
            j = raw_tok.find("'", i + 1)
            seg = raw_tok[i + 1 :] if j == -1 else raw_tok[i + 1 : j]
            _add_lit(seg)
            i = n if j == -1 else j + 1
            continue
        if ch == dollar and i + 1 < n and raw_tok[i + 1] == "'":
            q_stack = [dollar + "'"]
            j = _scan_quote_stack(raw_tok, i + 2, q_stack, stop_when_empty=True)
            body = raw_tok[i + 2 : j - 1] if not q_stack else raw_tok[i + 2 :]
            _add_lit(_decode_ansi_c_sq(body))
            i = j
            continue
        if ch == '"':
            i += 1
            while i < n:
                c2 = raw_tok[i]
                if c2 == '"':
                    i += 1
                    break
                if c2 == "\\" and i + 1 < n:
                    nxt = raw_tok[i + 1]
                    if nxt == "\n":
                        i += 2
                        continue
                    if nxt == "\r" and i + 2 < n and raw_tok[i + 2] == "\n":
                        i += 3
                        continue
                    if nxt in ('"', "\\", "`", dollar):
                        _add_lit(nxt)
                        i += 2
                        continue
                    _add_lit(raw_tok[i : i + 2])
                    i += 2
                    continue
                if c2 == "`" or (c2 == dollar and i + 1 < n and raw_tok[i + 1] in ("{", "(")):
                    end_ex = _skip_shell_atom(raw_tok, i)
                    _collect_cmd_subs_in_span(i, end_ex, dq_ctx=True)
                    _add_exp(raw_tok[i:end_ex])
                    i = end_ex
                    continue
                if c2 == dollar and i + 1 < n:
                    m_var = re.match(rf"[A-Za-z_][A-Za-z0-9_]*|[0-9@#?*!{dollar}-]", raw_tok[i + 1 :])
                    if m_var:
                        end_v = i + 1 + len(m_var.group(0))
                        _add_exp(raw_tok[i:end_v])
                        i = end_v
                        continue
                _add_lit(c2)
                i += 1
            continue
        if ch == "\\" and i + 1 < n:
            if raw_tok[i + 1] == "\n":
                i += 2
                continue
            if raw_tok[i + 1 : i + 3] == "\r\n":
                i += 3
                continue
            _add_lit(raw_tok[i + 1])
            i += 2
            continue
        if ch == "`" or (ch == dollar and i + 1 < n and raw_tok[i + 1] in ("{", "(")):
            end_ex = _skip_shell_atom(raw_tok, i)
            _collect_cmd_subs_in_span(i, end_ex, dq_ctx=False)
            _add_exp(raw_tok[i:end_ex])
            i = end_ex
            continue
        if ch == dollar and i + 1 < n:
            m_var2 = re.match(rf"[A-Za-z_][A-Za-z0-9_]*|[0-9@#?*!{dollar}-]", raw_tok[i + 1 :])
            if m_var2:
                end_v2 = i + 1 + len(m_var2.group(0))
                _add_exp(raw_tok[i:end_v2])
                i = end_v2
                continue
        _add_lit(ch)
        i += 1

    py_code = "".join(py_parts)
    if not has_shell_exp:
        return py_code, py_code, cmd_subs, pure_sq

    ast_parts: list[str] = []
    py_state: str | None = None
    py_escaped = False
    for idx_c, (is_exp, text) in enumerate(chunks):
        if not is_exp:
            ast_parts.append(text)
            py_state, py_escaped = _advance_py_lex_state(text, py_state, py_escaped)
            continue
        nl_cnt = text.count("\n")
        if py_state in ("'", '"'):
            ast_parts.append("_sh_" + ("\\\n" * nl_cnt))
            py_escaped = False
        elif py_state in ("'" * 3, '"' * 3):
            ast_parts.append("_sh_" + ("\n" * nl_cnt))
            py_escaped = False
        elif py_state == "#":
            ast_parts.append("_sh_" + ("\n#" * nl_cnt))
            py_escaped = False
        else:
            prev_ch = ast_parts[-1][-1] if (ast_parts and ast_parts[-1]) else ""
            next_lit = chunks[idx_c + 1][1] if (idx_c + 1 < len(chunks) and not chunks[idx_c + 1][0]) else ""
            next_ch = next_lit[0] if next_lit else ""
            ident_glued = (prev_ch.isalnum() or prev_ch in ("_", ".")) or (
                next_ch.isalnum() or next_ch == "_"
            )
            next_ls = next_lit.lstrip(" \t")
            assign_lhs = (not prev_ch or prev_ch in "\n; \t") and (
                next_ls.startswith("=") and not next_ls.startswith("==")
            )
            if ident_glued or assign_lhs:
                ast_parts.append("_sh_" + ("\\\n" * nl_cnt))
            elif nl_cnt > 0:
                ast_parts.append('("_sh_"' + ("\n" * nl_cnt) + ")")
            else:
                ast_parts.append('"_sh_"')
    return py_code, "".join(ast_parts), cmd_subs, pure_sq


def _has_shell_cmd_sub(s: str) -> bool:
    """Returns True if s contains an active $(...) or `...` outside single/ANSI-C quotes."""
    return bool(_iter_shell_cmd_subs(s, stop_at_first=True))


def _scan_embedded_cmd_subs_in_token(
    s: str,
    start: int,
    end: int,
) -> tuple[list[tuple[int, str]], list[tuple[int, int, str]]]:
    """Finds python -c invocations inside $(...) or `...` within s[start:end]."""
    found: list[tuple[int, str]] = []
    edits: list[tuple[int, int, str]] = []
    for cs_start, cs_end, kind, bt_in_dq in _iter_shell_cmd_subs(s, start, end):
        if kind == "`":
            inner_s = cs_start + 1
            inner_e = cs_end - 1 if (cs_end > inner_s and s[cs_end - 1] == "`") else cs_end
            raw_bt = s[inner_s:inner_e]
            if bt_in_dq:
                bt_src, bt_map = _unescape_bash_dq_with_map(raw_bt)
            else:
                bt_src = raw_bt
                bt_map = None
            sub_inv, sub_masked = _extract_py_dash_c_from_shell(bt_src)
            for off, code in sub_inv:
                raw_off = bt_map[min(off, len(bt_map) - 1)] if bt_map is not None else off
                found.append((inner_s + raw_off, code))
            if sub_masked != bt_src:
                repl = _escape_bash_dq_backtick(sub_masked) if bt_in_dq else sub_masked
                edits.append((inner_s, inner_e, repl))
        else:
            inner_s = cs_start + 2
            inner_e = cs_end - 1 if (cs_end > inner_s and s[cs_end - 1] == ")") else cs_end
            sub_inv, sub_masked = _extract_py_dash_c_from_shell(s, inner_s, inner_e)
            for off, code in sub_inv:
                found.append((inner_s + off, code))
            if sub_masked != s[inner_s:inner_e]:
                edits.append((inner_s, inner_e, sub_masked))
    return found, edits


def _classify_env_split_tokens(
    s_decoded: str,
    opts_open: bool,
    dd_open: bool,
) -> tuple[str, bool, bool]:
    """Classifies remaining env state after splitting an env -S / --split-string argument.

    Returns (next_mode, opts_open, dd_open) where next_mode is 'env', 'python', or 'done'.
    """
    n = len(s_decoded)
    p = 0
    while p < n:
        while p < n:
            if s_decoded[p] in " \t\r\n":
                p += 1
            elif s_decoded[p] == "\\" and p + 1 < n and s_decoded[p + 1] == "\n":
                p += 2
            elif s_decoded[p] == "\\" and p + 2 < n and s_decoded[p + 1 : p + 3] == "\r\n":
                p += 3
            elif s_decoded[p] == "#":
                nl = s_decoded.find("\n", p + 1)
                p = n if nl == -1 else nl + 1
            else:
                break
        if p >= n:
            break
        res = _consume_shell_token(s_decoded[p:], allow_empty=False)
        if res is None:
            return "done", False, False
        w_raw = res[0]
        p += len(w_raw)
        w_val = _decode_py_dash_c_token(w_raw)[0]
        if _ASSIGN_HEAD_RE.match(w_val):
            opts_open = False
            continue
        if dd_open and w_val == "--":
            opts_open = False
            dd_open = False
            continue
        if opts_open and w_val.startswith("-"):
            if w_val in ("-", "-i", "--ignore-environment", "-0", "--null", "-v", "--debug") or (
                re.fullmatch(r"-[iv0]+", w_val) is not None
            ):
                continue
            if w_val in ("-u", "--unset", "-iu", "-C", "--chdir") or (
                re.fullmatch(r"-[iv0]*[uC]", w_val) is not None
            ):
                while p < n and s_decoded[p] in " \t\r\n":
                    p += 1
                arg_r = _consume_shell_token(s_decoded[p:], allow_empty=False)
                if arg_r is None:
                    return "done", False, False
                p += len(arg_r[0])
                continue
            if w_val.startswith(("--unset=", "--chdir=")) or (
                re.fullmatch(r"-[iv0]*[uC].+", w_val) is not None
            ):
                continue
            return "done", False, False
        if w_val in ("env", "/usr/bin/env") or w_val.endswith("/bin/env"):
            opts_open = True
            dd_open = True
            continue
        if _PY_EXEC_NAME_RE.match(w_val):
            while p < n:
                while p < n and s_decoded[p] in " \t\r\n":
                    p += 1
                if p >= n:
                    return "python", False, False
                ar = _consume_shell_token(s_decoded[p:], allow_empty=False)
                if ar is None:
                    return "done", False, False
                a_raw = ar[0]
                p += len(a_raw)
                a_val = _decode_py_dash_c_token(a_raw)[0]
                if _PY_SHORT_DASH_C_RE.match(a_val) or _PY_ATTACHED_DASH_C_RE.match(a_raw):
                    return "done", False, False
                if a_val in ("-W", "-X", "--check-hash-based-pycs"):
                    while p < n and s_decoded[p] in " \t\r\n":
                        p += 1
                    oa = _consume_shell_token(s_decoded[p:], allow_empty=False)
                    if oa is None:
                        return "done", False, False
                    p += len(oa[0])
                    continue
                if a_val.startswith(("-W", "-X", "--check-hash-based-pycs=")) or _PY_SHORT_FLAGS_RE.match(a_val):
                    continue
                return "done", False, False
            return "python", False, False
        return "done", False, False
    return "env", opts_open, dd_open


def _extract_py_dash_c_from_shell(
    line: str,
    start: int = 0,
    end: int | None = None,
) -> tuple[list[tuple[int, str]], str]:
    """Extracts all python/python3 -c code blocks across env prefixes, wrappers, chains, and subshells.

    Returns ([(char_offset, parseable_py_code), ...], masked_shell_line).
    """
    dollar = chr(36)
    invocations: list[tuple[int, str]] = []
    edits: list[tuple[int, int, str]] = []
    n = len(line) if end is None else min(len(line), end)
    i = start
    cmd_pos = True
    env_mode = False
    env_opts_open = True
    env_dd_open = True

    def _skip_inline_ws(pos: int) -> int:
        while pos < n:
            if line[pos] in (" ", "\t", "\r"):
                pos += 1
            elif line[pos] == "\\" and pos + 1 < n and line[pos + 1] == "\n":
                pos += 2
            elif line[pos] == "\\" and pos + 2 < n and line[pos + 1 : pos + 3] == "\r\n":
                pos += 3
            else:
                break
        return pos

    def _next_token_at(pos: int) -> tuple[int, int] | None:
        p = _skip_inline_ws(pos)
        t_end = _consume_shell_token_end(line, p, n, allow_empty=False)
        if t_end is None:
            return None
        return p, t_end

    def _consume_redirection_at(pos: int) -> int | None:
        if pos + 1 < n and line[pos] in "<>" and line[pos + 1] == "(":
            return None
        m_r = _REDIR_OP_RE.match(line, pos, n)
        if not m_r:
            return None
        after_op = _skip_inline_ws(pos + len(m_r.group(0)))
        t_span = _next_token_at(after_op)
        if t_span is None:
            return after_op
        sub_f, sub_e = _scan_embedded_cmd_subs_in_token(line, t_span[0], t_span[1])
        invocations.extend(sub_f)
        edits.extend(sub_e)
        return t_span[1]

    def _handle_dash_c_code_span(c_start: int, c_end: int) -> None:
        raw_arg = line[c_start:c_end]
        py_code, fallback_code, cmd_subs, pure_sq = _decode_py_dash_c_token(raw_arg)
        cands = [py_code, fallback_code]
        if '\\"' in fallback_code:
            cands.append(_unescape_bash_dq_python(py_code))
            cands.append(_unescape_bash_dq_python(fallback_code))
        chosen: str | None = None
        for cand in cands:
            try:
                ast.parse(cand)
                chosen = cand
                break
            except SyntaxError:
                continue
        masked_subs: list[str] = []
        for sub_s in cmd_subs:
            sub_inv, sub_m = _extract_py_dash_c_from_shell(sub_s)
            for _off, sub_code in sub_inv:
                invocations.append((c_start, sub_code))
            masked_subs.append(f"{dollar}({sub_m})")
        if chosen is not None:
            invocations.append((c_start, chosen))
            replacement = "''" if pure_sq else (" ".join(masked_subs) if masked_subs else '""')
            edits.append((c_start, c_end, replacement))

    def _consume_python_args() -> None:
        nonlocal i, cmd_pos
        cmd_pos = False
        while True:
            p_arg = _skip_inline_ws(i)
            if p_arg >= n or line[p_arg] in ";|&()\n#":
                break
            r_end2 = _consume_redirection_at(p_arg)
            if r_end2 is not None:
                i = r_end2
                continue
            a_sp = _next_token_at(p_arg)
            if a_sp is None:
                break
            a_start, a_end = a_sp
            a_raw = line[a_start:a_end]
            a_val = _extract_assign_scalar(a_raw)
            i = a_end

            if _PY_SHORT_DASH_C_RE.match(a_val):
                sf, se = _scan_embedded_cmd_subs_in_token(line, a_start, a_end)
                invocations.extend(sf)
                edits.extend(se)
                while True:
                    p_code = _skip_inline_ws(i)
                    r_end3 = _consume_redirection_at(p_code)
                    if r_end3 is not None:
                        i = r_end3
                        continue
                    c_sp = _next_token_at(p_code)
                    if c_sp is not None:
                        i = c_sp[1]
                        _handle_dash_c_code_span(c_sp[0], c_sp[1])
                    break
                break

            m_att = _PY_ATTACHED_DASH_C_RE.match(a_raw)
            if m_att:
                _handle_dash_c_code_span(a_start + m_att.start(1), a_end)
                break

            sf, se = _scan_embedded_cmd_subs_in_token(line, a_start, a_end)
            invocations.extend(sf)
            edits.extend(se)
            if a_val in ("-W", "-X", "--check-hash-based-pycs"):
                opt_arg = _next_token_at(i)
                if opt_arg is not None:
                    sf2, se2 = _scan_embedded_cmd_subs_in_token(line, opt_arg[0], opt_arg[1])
                    invocations.extend(sf2)
                    edits.extend(se2)
                    i = opt_arg[1]
                continue
            if a_val.startswith(("-W", "-X", "--check-hash-based-pycs=")) or _PY_SHORT_FLAGS_RE.match(a_val):
                continue
            break

    def _handle_env_split_string(
        s_decoded: str,
        span_s: int,
        span_e: int,
        s_prefix: str,
        s_pure_sq: bool,
    ) -> str:
        nonlocal env_opts_open, env_dd_open
        env_src = "env " + ("" if env_opts_open else "-- ") + s_decoded
        prefix_len = 4 if env_opts_open else 7
        sub_inv, sub_masked = _extract_py_dash_c_from_shell(env_src)
        for sub_off, sub_code in sub_inv:
            nl_before = env_src[:sub_off].count("\n")
            mapped_pos = span_s
            for _ in range(nl_before):
                nxt_nl = line.find("\n", mapped_pos, span_e)
                if nxt_nl == -1:
                    break
                mapped_pos = nxt_nl + 1
            invocations.append((mapped_pos, sub_code))
        if sub_masked != env_src:
            inner_masked = s_prefix + sub_masked[prefix_len:]
            if s_pure_sq and not s_prefix:
                edits.append((span_s, span_e, "''"))
            else:
                edits.append((span_s, span_e, '"' + _escape_bash_dq_backtick(inner_masked) + '"'))
        next_mode, next_opts_open, next_dd_open = _classify_env_split_tokens(
            s_decoded, env_opts_open, env_dd_open
        )
        env_opts_open = next_opts_open
        env_dd_open = next_dd_open
        return next_mode

    while i < n:
        i = _skip_inline_ws(i)
        if i >= n:
            break
        ch = line[i]
        if ch == "\n":
            cmd_pos = True
            env_mode = False
            i += 1
            continue
        if ch == "#" and (i == start or line[i - 1].isspace() or line[i - 1] in ";|&()"):
            nl = line.find("\n", i + 1, n)
            if nl == -1:
                break
            i = nl + 1
            cmd_pos = True
            env_mode = False
            continue
        if line.startswith((";;&", ";;", ";&"), i, n):
            i += 3 if line.startswith(";;&", i, n) else 2
            cmd_pos = True
            env_mode = False
            continue
        if ch in "<>" and i + 1 < n and line[i + 1] == "(":
            i += 2
            cmd_pos = True
            env_mode = False
            continue
        redir_end = _consume_redirection_at(i)
        if redir_end is not None:
            i = redir_end
            continue
        if ch in (";", "|", "&"):
            i += 2 if line.startswith(("||", "&&", "|&"), i, n) else 1
            cmd_pos = True
            env_mode = False
            continue
        if line.startswith("((", i, n):
            q_st = ["((:0"]
            end_ar = min(n, _scan_quote_stack(line, i + 2, q_st, stop_when_empty=True))
            sub_f, sub_e = _scan_embedded_cmd_subs_in_token(line, i + 2, end_ar)
            invocations.extend(sub_f)
            edits.extend(sub_e)
            i = max(i + 2, end_ar)
            cmd_pos = False
            env_mode = False
            continue
        if ch in ("(", ")"):
            i += 1
            cmd_pos = True
            env_mode = False
            continue
        if ch == "{" and cmd_pos and (i + 1 >= n or line[i + 1].isspace() or line[i + 1] == "#"):
            i += 1
            cmd_pos = True
            env_mode = False
            continue
        if ch == "}" and cmd_pos and (i + 1 >= n or line[i + 1].isspace() or line[i + 1] in ";|&)<>#"):
            i += 1
            cmd_pos = True
            env_mode = False
            continue
        if ch == "!" and cmd_pos and (i + 1 >= n or line[i + 1].isspace()):
            i += 1
            continue

        t_span = _next_token_at(i)
        if t_span is None:
            i += 1
            cmd_pos = False
            env_mode = False
            continue
        t_start, t_end = t_span
        tok_raw = line[t_start:t_end]

        if cmd_pos and env_mode:
            tok_decoded, _, _, tok_pure_sq = _decode_py_dash_c_token(tok_raw)
            is_sep_split = env_opts_open and (
                tok_decoded in ("-S", "--split-string")
                or re.fullmatch(r"-[iv0]+S", tok_decoded) is not None
            )
            m_att_split = (
                re.match(r"^(--split-string=|-[iv0]*S)(.+)$", tok_decoded, re.DOTALL)
                if env_opts_open and not is_sep_split
                else None
            )
            if is_sep_split or m_att_split is not None:
                i = t_end
                if is_sep_split:
                    sf, se = _scan_embedded_cmd_subs_in_token(line, t_start, t_end)
                    invocations.extend(sf)
                    edits.extend(se)
                    arg_sp = _next_token_at(i)
                    if arg_sp is None:
                        cmd_pos = False
                        env_mode = False
                        continue
                    i = arg_sp[1]
                    s_raw = line[arg_sp[0] : arg_sp[1]]
                    s_dec, _, _, s_sq = _decode_py_dash_c_token(s_raw)
                    next_m = _handle_env_split_string(s_dec, arg_sp[0], arg_sp[1], "", s_sq)
                else:
                    assert m_att_split is not None
                    next_m = _handle_env_split_string(
                        m_att_split.group(2),
                        t_start,
                        t_end,
                        m_att_split.group(1),
                        tok_pure_sq,
                    )
                if next_m == "env":
                    continue
                env_mode = False
                if next_m == "python":
                    _consume_python_args()
                else:
                    cmd_pos = False
                continue

        sub_f, sub_e = _scan_embedded_cmd_subs_in_token(line, t_start, t_end)
        invocations.extend(sub_f)
        edits.extend(sub_e)
        i = t_end

        if not cmd_pos:
            continue

        if not env_mode and _ASSIGN_HEAD_RE.match(tok_raw):
            if tok_raw.endswith("=") and i < n and line[i] == "(":
                arr_st = ["arr:cmd:0"]
                end_arr = min(n, _scan_bash_compound_tokens(line, i + 1, arr_st, stop_when_empty=True)[0])
                sub_f2, sub_e2 = _scan_embedded_cmd_subs_in_token(line, i + 1, end_arr)
                invocations.extend(sub_f2)
                edits.extend(sub_e2)
                i = max(i + 1, end_arr)
            continue

        if env_mode:
            tok_val, _, _, _ = _decode_py_dash_c_token(tok_raw)
            if _ASSIGN_HEAD_RE.match(tok_val):
                env_opts_open = False
                continue
            if env_dd_open and tok_val == "--":
                env_opts_open = False
                env_dd_open = False
                continue
            if env_opts_open and tok_val.startswith("-"):
                if tok_val in ("-", "-i", "--ignore-environment", "-0", "--null", "-v", "--debug"):
                    continue
                if tok_val in ("-u", "--unset", "-iu", "-C", "--chdir") or (
                    re.fullmatch(r"-[iv0]*[uC]", tok_val) is not None
                ):
                    arg_sp = _next_token_at(i)
                    if arg_sp is not None:
                        sf, se = _scan_embedded_cmd_subs_in_token(line, arg_sp[0], arg_sp[1])
                        invocations.extend(sf)
                        edits.extend(se)
                        i = arg_sp[1]
                    continue
                if (
                    tok_val.startswith(("--unset=", "--chdir="))
                    or re.fullmatch(r"-[iv0]*[uC].+", tok_val) is not None
                    or re.fullmatch(r"-[iv0]+", tok_val) is not None
                ):
                    continue
                cmd_pos = False
                env_mode = False
                continue
            env_mode = False

        tok_scalar = _extract_assign_scalar(tok_raw)

        if not env_mode and tok_scalar in ("if", "then", "elif", "else", "while", "until", "do", "time", "nohup"):
            continue
        if tok_scalar in ("fi", "done", "esac"):
            continue
        if tok_scalar in ("for", "select"):
            cmd_pos = False
            continue
        if tok_scalar == "case":
            w_sp = _next_token_at(i)
            if w_sp is not None:
                sf, se = _scan_embedded_cmd_subs_in_token(line, w_sp[0], w_sp[1])
                invocations.extend(sf)
                edits.extend(se)
                i = w_sp[1]
                in_sp = _next_token_at(i)
                if in_sp is not None and _extract_assign_scalar(line[in_sp[0] : in_sp[1]]) == "in":
                    i = in_sp[1]
            cmd_pos = False
            continue
        if tok_scalar == "function":
            fn_sp = _next_token_at(i)
            if fn_sp is not None and line[fn_sp[0] : fn_sp[1]] != "{":
                i = fn_sp[1]
            p_ws = _skip_inline_ws(i)
            if p_ws + 1 < n and line[p_ws] == "(" and _skip_inline_ws(p_ws + 1) < n and line[_skip_inline_ws(p_ws + 1)] == ")":
                i = _skip_inline_ws(p_ws + 1) + 1
            continue
        p_after_name = _skip_inline_ws(i)
        if p_after_name < n and line[p_after_name] == "(":
            p_close = _skip_inline_ws(p_after_name + 1)
            if p_close < n and line[p_close] == ")" and _IDENT_RE.match(tok_raw.replace("-", "_").replace(".", "_")):
                i = p_close + 1
                continue

        if tok_scalar in ("command", "exec"):
            is_cmd_builtin = tok_scalar == "command"
            keep_wrapping = True
            while True:
                p_look = _skip_inline_ws(i)
                r_end = _consume_redirection_at(p_look)
                if r_end is not None:
                    i = r_end
                    continue
                fl_sp = _next_token_at(p_look)
                if fl_sp is None:
                    break
                fl_val = _extract_assign_scalar(line[fl_sp[0] : fl_sp[1]])
                if not fl_val.startswith("-"):
                    break
                sf, se = _scan_embedded_cmd_subs_in_token(line, fl_sp[0], fl_sp[1])
                invocations.extend(sf)
                edits.extend(se)
                i = fl_sp[1]
                if fl_val == "--":
                    break
                if is_cmd_builtin and ("v" in fl_val[1:] or "V" in fl_val[1:]):
                    keep_wrapping = False
                    break
                if not is_cmd_builtin and fl_val == "-a":
                    a_sp = _next_token_at(i)
                    if a_sp is not None:
                        sf2, se2 = _scan_embedded_cmd_subs_in_token(line, a_sp[0], a_sp[1])
                        invocations.extend(sf2)
                        edits.extend(se2)
                        i = a_sp[1]
            cmd_pos = keep_wrapping
            continue

        if tok_scalar in ("env", "/usr/bin/env") or tok_scalar.endswith("/bin/env"):
            env_mode = True
            env_opts_open = True
            env_dd_open = True
            continue

        if _PY_EXEC_NAME_RE.match(tok_scalar):
            _consume_python_args()
            continue

        cmd_pos = False

    rel_inv = [(off - start, code) for off, code in invocations] if start else invocations
    if not edits:
        return rel_inv, (line if (start == 0 and n == len(line)) else line[start:n])
    edits_sorted = sorted(edits, key=lambda x: (x[0], x[1]))
    masked_parts: list[str] = []
    cursor = start
    for e_start, e_end, repl in edits_sorted:
        if e_start < cursor or e_end > n:
            continue
        masked_parts.append(line[cursor:e_start])
        masked_parts.append(repl)
        cursor = e_end
    masked_parts.append(line[cursor:n])
    return rel_inv, "".join(masked_parts)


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


def scan_script_risks(script_text: str) -> list[dict[str, object]]:
    active_rules = get_active_risk_rules()
    active_cats = {cat for cat, _, _ in active_rules}
    git_dest_pat = next((pat for cat, _, pat in active_rules if cat == "git-destructive"), None)
    findings: list[dict[str, object]] = []
    py_eof_token: str | None = None
    py_buf: list[str] = []
    py_start = 0
    sh_eof_token: str | None = None
    sh_scan_body: bool = False
    cur_cd_dir: str = ""
    cd_stack: list[str] = []
    sh_vars: dict[str, list[str]] = {}
    risk_compound_stack: list[str] = []
    risk_arr_var: str | None = None
    for idx, raw_line, _end_idx in _iter_logical_lines(script_text):
        stripped = raw_line.strip()
        if py_eof_token is not None:
            if stripped == py_eof_token:
                py_f: list[dict[str, object]] = []
                _analyze_python_ast("\n".join(py_buf), [], [], [], py_f, py_start)
                for pf in py_f:
                    if str(pf.get("category")) in active_cats:
                        if cur_cd_dir:
                            pf = {**pf, "snippet": f"{pf['snippet']}  (in {cur_cd_dir})"}
                        findings.append(pf)
                py_eof_token = None
                py_buf = []
            else:
                py_buf.append(raw_line)
            continue
        if sh_eof_token is not None:
            if stripped == sh_eof_token:
                sh_eof_token = None
                sh_scan_body = False
                continue
            if not sh_scan_body:
                continue

        if not stripped or stripped.startswith("#"):
            continue
        was_in_arr = any(_frame_kind(f).startswith("arr:") for f in risk_compound_stack)
        _bash_compound_delta(raw_line, stack=risk_compound_stack)
        now_in_arr = any(_frame_kind(f).startswith("arr:") for f in risk_compound_stack)
        st_code = _strip_unquoted_comment(stripped).strip()
        if not was_in_arr and now_in_arr:
            open_assigns = _parse_var_assignment(st_code + ")")
            if open_assigns is not None:
                _apply_var_assignments(sh_vars, open_assigns)
                risk_arr_var = open_assigns[-1][0] if open_assigns else None
            else:
                risk_arr_var = None
        elif was_in_arr and now_in_arr:
            inner_rhs = _consume_pure_assign_rhs("(" + st_code + ")")
            if inner_rhs is not None and not inner_rhs[1].strip() and risk_arr_var and inner_rhs[0]:
                sh_vars[risk_arr_var] = sh_vars.get(risk_arr_var, []) + inner_rhs[0]
        elif was_in_arr and not now_in_arr:
            close_rhs = _consume_pure_assign_rhs("(" + st_code)
            if close_rhs is not None and not close_rhs[1].strip() and risk_arr_var and close_rhs[0]:
                sh_vars[risk_arr_var] = sh_vars.get(risk_arr_var, []) + close_rhs[0]
            risk_arr_var = None
            if st_code == ")":
                continue
        if stripped == "(":
            cd_stack.append(cur_cd_dir)
            continue
        if stripped == ")":
            cur_cd_dir = cd_stack.pop() if cd_stack else ""
            continue
        pure_for = _parse_pure_for_header(st_code)
        if pure_for is not None:
            for_var, items = pure_for
            if items:
                sh_vars[for_var] = items
            continue
        parsed_vars = _parse_var_assignment(stripped)
        if parsed_vars is not None:
            _apply_var_assignments(sh_vars, parsed_vars)
            for category, desc, pat in active_rules:
                if category not in ("unicode-spoof", "secrets-exposure"):
                    continue
                if pat.search(stripped):
                    clean_snip = re.sub(r"\s+", " ", stripped).replace("│", "|")
                    if cur_cd_dir and "-C " not in clean_snip:
                        clean_snip = f"{clean_snip}  (in {cur_cd_dir})"
                    findings.append(
                        {
                            "line": idx,
                            "category": category,
                            "description": desc,
                            "snippet": clean_snip,
                        }
                    )
            continue
        cd_target = _parse_standalone_cd_target(st_code)
        if cd_target is not None:
            cur_cd_dir = ", ".join(_expand_sh_vars(cd_target, sh_vars))
            continue

        hd_info = _find_unquoted_heredoc(stripped) if sh_eof_token is None else None
        if hd_info is not None and hd_info[1]:
            py_eof_token = hd_info[0]
            py_buf = []
            py_start = idx
        elif hd_info is not None:
            sh_eof_token = hd_info[0]
            sh_scan_body = bool(re.search(r"\b(?:sh|bash|zsh|sudo|eval)\b", hd_info[2]))

        py_invocations, masked_raw = _extract_py_dash_c_from_shell(raw_line)
        masked_stripped = masked_raw.strip()
        cmd_view = _strip_single_quoted_literals(masked_stripped)
        has_sq_shell_exec = bool(_SHELL_EXEC_CMD_RE.search(cmd_view))
        matched_shell_cats: set[str] = set()
        for category, desc, pat in active_rules:
            if category in ("unicode-spoof", "secrets-exposure"):
                target_line = stripped
            elif has_sq_shell_exec:
                target_line = masked_stripped
            else:
                target_line = cmd_view
            if category == "git-push" and "git-destructive" in matched_shell_cats and git_dest_pat is not None:
                target_line = git_dest_pat.sub("", target_line)
            if pat.search(target_line):
                matched_shell_cats.add(category)
                clean_snip = re.sub(r"\s+", " ", stripped).replace("│", "|")
                if cur_cd_dir and "-C " not in clean_snip:
                    clean_snip = f"{clean_snip}  (in {cur_cd_dir})"
                findings.append(
                    {
                        "line": idx,
                        "category": category,
                        "description": desc,
                        "snippet": clean_snip,
                    }
                )

        for code_off, py_src in py_invocations:
            line_off = idx - 1 + raw_line[:code_off].count("\n")
            py_f_inline: list[dict[str, object]] = []
            _analyze_python_ast(py_src, [], [], [], py_f_inline, line_off)
            for pf in py_f_inline:
                if str(pf.get("category")) in active_cats:
                    p_line = min(_end_idx, max(idx, int(pf.get("line") or idx)))
                    snip = str(pf["snippet"])
                    if cur_cd_dir:
                        snip = f"{snip}  (in {cur_cd_dir})"
                    findings.append({**pf, "line": p_line, "snippet": snip})
    deduped: list[dict[str, object]] = []
    seen_pairs: set[tuple[str, str]] = set()
    for f in findings:
        pair = (str(f["category"]), str(f["snippet"]))
        if pair not in seen_pairs:
            seen_pairs.add(pair)
            deduped.append(f)
    return deduped

def check_script_syntax(script_text: str, work_dir: Path | None = None) -> tuple[bool, str | None, int]:
    wdir = work_dir if work_dir is not None else get_work_dir()
    shell_bin, _ = get_setting("shell")
    fd, tmp_name = tempfile.mkstemp(prefix="rb_chk_", suffix=".sh")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(script_text)
        chk_cmd = [shell_bin, "-n", str(tmp_path)]
        chk = subprocess.run(
            chk_cmd,
            cwd=wdir,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            check=False,
        )
        if chk.returncode != 0:
            return False, (chk.stdout or "syntax check failed").strip(), chk.returncode
        return True, None, 0
    finally:
        tmp_path.unlink(missing_ok=True)


def analyze_script(
    script_text: str,
    work_dir: Path | None = None,
    label: str | None = None,
    check_syntax: bool = True,
    mounts: list[Path] | None = None,
) -> dict[str, object]:
    wdir = (work_dir if work_dir is not None else get_work_dir()).resolve()
    summary = summarize_script_actions(script_text, work_dir=wdir, mounts=mounts)
    findings = scan_script_risks(script_text)
    syntax_ok = True
    syntax_error: str | None = None
    if check_syntax:
        syntax_ok, syntax_error, _ = check_script_syntax(script_text, work_dir=wdir)
    return {
        "label": label or "",
        "syntax_ok": syntax_ok,
        "syntax_error": syntax_error,
        "work_dir": str(wdir),
        "mounts": list(summary.get("mounts") or []),
        "meta": summary.get("meta", ""),
        "rows": [list(r) for r in (summary.get("rows") or [])],
        "operations": [list(op) for op in (summary.get("operations") or [])],
        "operation_items": [dict(it) for it in (summary.get("operation_items") or [])],
        "operation_steps": list(summary.get("operation_steps") or []),
        "operation_groups": [
            [g_dir, [list(op) for op in g_items]]
            for g_dir, g_items in (summary.get("operation_groups") or [])
        ],
        "cd_dirs": list(summary.get("cd_dirs") or []),
        "findings": findings,
        "safe": bool(syntax_ok and len(findings) == 0),
    }


def run_approve_cmd(
    approve_cmd: str,
    label: str,
    script_text: str,
    plan: dict[str, object],
    script_path: Path | None = None,
) -> tuple[str, str]:
    """Runs external approval command. Returns (decision, note) where decision is 'approve', 'prompt', or 'reject'."""
    payload = {
        **plan,
        "label": label,
        "script_path": str(script_path) if script_path is not None else "",
        "script": script_text,
    }
    env = {
        **os.environ,
        "RUN_BLOCK_LABEL": label,
        "RUN_BLOCK_WORKDIR": str(plan.get("work_dir") or ""),
    }
    if script_path is not None:
        env["RUN_BLOCK_SCRIPT"] = str(script_path)
    try:
        proc = subprocess.run(
            approve_cmd,
            shell=True,
            input=json.dumps(payload, ensure_ascii=False) + "\n",
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            env=env,
            timeout=30,
            check=False,
        )
    except Exception as exc:
        return "reject", f"approve command failed: {exc}"
    note = (proc.stdout or "").strip()
    if proc.returncode == 0:
        return "approve", note
    if proc.returncode == 2:
        return "prompt", note
    return "reject", (note or f"rejected by approve command (exit {proc.returncode})")


def cmd_plan(stdin_text: str) -> int:
    plan = analyze_script(stdin_text, check_syntax=True)
    sys.stdout.write(json.dumps(plan, indent=2, ensure_ascii=False) + "\n")
    sys.stdout.flush()
    return 0 if plan.get("syntax_ok") else 1
