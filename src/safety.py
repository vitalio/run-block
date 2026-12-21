# --- Detailed pre-execution block plan and safety scanner ---
CREDENTIAL_PATH_PATTERN = r"\.ssh/id_[A-Za-z0-9_]+(?!\.pub)\b|\.netrc\b|\.aws/credentials\b"
CREDENTIAL_PATH_RE = re.compile(CREDENTIAL_PATH_PATTERN)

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
            r"(?:\b(?:curl|wget)\b[^\n]*\|\s*(?:sudo\s+)?(?:sh|bash|zsh|python3?)\b"
            r"|(?:^|[;|&(`{])\s*(?:!\s+|(?:if|elif|then|do|else|while|until|sudo|env|command|time)\s+)*"
            r"(?:[A-Za-z_][A-Za-z0-9_]*=(?:\"(?:\\.|[^\"\\])*\"|'[^']*'|[^\s;|&()]*)\s+)*eval\s+"
            r"|\bbase64\s+(?:-d|--decode)\b[^\n]*\|\s*(?:sh|bash|zsh|python3?)\b)"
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

PY_HEREDOC_START_RE = re.compile(r"python3?\s+-[^\n]*<<-?['\"]?([A-Za-z0-9_]+)['\"]?")
PY_DASH_C_START_RE = re.compile(r"^python3?(?:\s+-[A-Za-z0-9]+)*\s+-c\s+(['\"])(.*)$")
SHELL_HEREDOC_START_RE = re.compile(r"<<-?\s*['\"]?([A-Za-z_][A-Za-z0-9_]*)['\"]?")
HEREDOC_REDIRECT_TARGET_RE = re.compile(r">>?\s*([^\s;<>&|]+)")
FOR_LOOP_RE = re.compile(r"^for\s+([A-Za-z_][A-Za-z0-9_]*)\s+in\s+(.+?)(?:\s*;\s*do|\s*)$")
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
        in_dq = False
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
            if in_dq:
                if ch == "\\" and i + 1 < n:
                    i += 2
                    continue
                if ch == "`":
                    return None
                if ch == dollar and i + 1 < n and rhs[i + 1] == "(":
                    return None
                if ch == '"':
                    in_dq = False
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
            if ch == '"':
                in_dq = True
                i += 1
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
        if not closed or p_depth != 0 or in_sq or in_ansi_sq or in_dq:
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
            i += 1
            while i < n:
                c2 = rhs[i]
                if c2 == "\\" and i + 1 < n:
                    i += 2
                    continue
                if c2 == "`":
                    return None
                if c2 == dollar and i + 1 < n and rhs[i + 1] == "(":
                    return None
                if c2 == '"':
                    i += 1
                    break
                i += 1
            else:
                return None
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


def _strip_single_quoted_literals(line: str) -> str:
    """Replaces single-quoted shell string literal contents with empty quotes."""
    out: list[str] = []
    n = len(line)
    i = 0
    in_dq = False
    while i < n:
        ch = line[i]
        if in_dq:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(line[i + 1])
                i += 2
                continue
            if ch == '"':
                in_dq = False
            i += 1
            continue
        if ch == "\\" and i + 1 < n:
            out.append(ch)
            out.append(line[i + 1])
            i += 2
            continue
        if ch == '"':
            in_dq = True
            out.append(ch)
            i += 1
            continue
        if ch == chr(36) and i + 1 < n and line[i + 1] == "'":
            out.append(chr(36) + "''")
            i += 2
            while i < n:
                if line[i] == "\\" and i + 1 < n:
                    i += 2
                    continue
                if line[i] == "'":
                    i += 1
                    break
                i += 1
            continue
        if ch == "'":
            out.append("''")
            i += 1
            while i < n and line[i] != "'":
                i += 1
            if i < n:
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


def _scan_quote_stack(
    s: str,
    start: int,
    stack: list[str],
    *,
    stop_when_empty: bool = False,
) -> int:
    """Scans s[start:] while updating quote/expansion stack; returns stop index."""
    dollar = chr(36)
    ansi_sq = dollar + "'"
    cmd_sub = dollar + "("
    arith_sub = dollar + "(("
    param_sub = dollar + "{"
    n = len(s)
    i = start

    def _push_quote_atom(ch_at: str, pos: int, *, allow_sq: bool = True) -> int:
        if allow_sq and ch_at == dollar and pos + 1 < n and s[pos + 1] == "'":
            stack.append(ansi_sq)
            return pos + 2
        if allow_sq and ch_at == "'":
            stack.append("'")
            return pos + 1
        if ch_at == '"':
            stack.append('"')
            return pos + 1
        if ch_at == "`":
            stack.append("`")
            return pos + 1
        if ch_at == dollar and pos + 2 < n and s[pos + 1 : pos + 3] == "((":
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

        if top == '"':
            if ch == "\\":
                i = min(n, i + 2)
                continue
            if ch == '"':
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
            if ch == ")" and depth_k == 0 and i + 1 < n and s[i + 1] == ")":
                stack.pop()
                i += 2
                if stop_when_empty and not stack:
                    return i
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
            nxt_i = _push_quote_atom(ch, i)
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


def _detect_heredoc_eof(line: str) -> str | None:
    s = line.strip()
    if not s or s.startswith("#"):
        return None
    m_py = PY_HEREDOC_START_RE.search(s)
    if m_py:
        return m_py.group(1)
    m_sh = SHELL_HEREDOC_START_RE.search(s)
    if m_sh:
        return m_sh.group(1)
    return None


def _iter_logical_lines(script_text: str) -> list[tuple[int, str, int]]:
    """Joins shell line continuations and multiline quoted strings outside heredocs and python -c blocks.

    Each item is (start_line, text, end_line) with 1-based inclusive physical line numbers."""
    out: list[tuple[int, str, int]] = []
    eof_token: str | None = None
    pending_eof: str | None = None
    heredoc_in_quote = False
    py_quote: str | None = None
    quote_state: str | tuple[str, ...] | None = None
    cont_parts: list[str] = []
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
        if py_quote is not None:
            out.append((idx, raw, idx))
            if s == py_quote or (s.endswith(py_quote) and not s.endswith("\\" + py_quote)):
                py_quote = None
            continue

        line_eof = _detect_heredoc_eof(raw)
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
                piece = raw.rstrip()[:-1].rstrip()
                if piece:
                    cont_parts.append(piece + " ")
                continue
            cont_parts.append(raw.rstrip("\r\n"))
            logical = "".join(cont_parts)
            logical_idx = cont_start
            cont_parts = []
        elif cont_parts:
            q_after = _advance_quote_state(raw, None)
            if q_after is not None:
                quote_state = q_after
                if pending_eof is not None:
                    cleaned_hd = SHELL_HEREDOC_START_RE.sub("", raw.strip())
                    if cleaned_hd:
                        cont_parts.append(cleaned_hd + "\n")
                    if not _has_trailing_continuation(raw):
                        eof_token = pending_eof
                        pending_eof = None
                        heredoc_in_quote = True
                else:
                    cont_parts.append(raw.lstrip() + "\n")
                continue
            if _has_trailing_continuation(raw):
                piece = raw.rstrip()[:-1].strip()
                if piece:
                    cont_parts.append(piece + " ")
                continue
            if s:
                cont_parts.append(s)
            logical = "".join(cont_parts).rstrip()
            logical_idx = cont_start
            cont_parts = []
        else:
            if s and not s.startswith("#"):
                m_pyc_early = PY_DASH_C_START_RE.match(s)
                if m_pyc_early:
                    q_ch, rest = m_pyc_early.group(1), m_pyc_early.group(2)
                    out.append((idx, raw, idx))
                    if not (rest.endswith(q_ch) and not rest.endswith("\\" + q_ch)):
                        py_quote = q_ch
                    pending_eof = None
                    continue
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
                        cont_parts = [raw.rstrip() + "\n"]
                    continue
            if _has_trailing_continuation(raw):
                cont_start = idx
                first_piece = raw.rstrip()[:-1].rstrip()
                cont_parts = [first_piece + " "] if first_piece else []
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
        m_py = PY_HEREDOC_START_RE.search(ls)
        if m_py:
            eof_token = m_py.group(1)
            continue
        m_pyc = PY_DASH_C_START_RE.match(ls)
        if m_pyc:
            q_ch, rest = m_pyc.group(1), m_pyc.group(2)
            if not (rest.endswith(q_ch) and not rest.endswith("\\" + q_ch)):
                py_quote = q_ch
            continue
        m_sh = SHELL_HEREDOC_START_RE.search(ls)
        if m_sh:
            eof_token = m_sh.group(1)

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

    def _infer_op_dir(cmd_str: str) -> tuple[str, str]:
        m_cwd_env = re.match(
            r'^([A-Za-z_][A-Za-z0-9_]*_CWD)=("[^"]+"|\'[^\']+\'|[^\s;|&#()]+)\s+(.+)$',
            cmd_str,
        )
        if m_cwd_env:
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
    ) -> int | None:
        operations.append((tag, desc))
        g_dir, short_desc = _infer_op_dir(desc) if tag in ("read", "write", "git", "exec") else (cur_group_dir, desc)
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
    sh_eof: str | None = None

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

    def _emit_py_op(buf_lines: list[str], start_line: int, end_line: int = 0, *, include_step: bool = True) -> None:
        pw: list[str] = []
        pr: list[str] = []
        pe: list[str] = []
        _analyze_python_ast("\n".join(buf_lines), pw, pr, pe, [], start_line)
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
            head_desc = f"{n_lines} line{'s' if n_lines != 1 else ''}" + (
                f" — calls: {', '.join(pe)}" if pe else ""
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
        desc = f"{n_lines} line{'s' if n_lines != 1 else ''}" + (f" — {'; '.join(parts)}" if parts else "")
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
        inc = not in_func
        if re.match(r"^git\s+", st):
            _add_unique(git_cmds, st)
            add_op("git", st, line=line_no, end_line=end_no, include_step=inc)
            return
        if re.match(r"^(?:rm|cp|mv|mkdir|chmod|touch)\s+", st):
            _add_unique(writes, st)
            add_op("write", st, line=line_no, end_line=end_no, include_step=inc)
            return
        if re.match(r"^(?:cat|nl|grep|ls|head|tail|find|which|command\s+-v|wc|stat|file|sed\s+-n)\s+", st):
            _add_unique(reads, st)
            add_op("read", st, line=line_no, end_line=end_no, include_step=inc)
            return
        add_op("exec", st, line=line_no, end_line=end_no, include_step=inc)
        _add_unique(exec_cmds, st)

    for idx, raw, end_idx in _iter_logical_lines(script_text):
        s = raw.strip()
        if py_eof is not None:
            if s == py_eof:
                _emit_py_op(py_buf, py_start, idx, include_step=not py_in_func)
                py_eof = None
                py_buf = []
            else:
                py_buf.append(raw)
            continue
        if py_quote is not None:
            if s == py_quote or (s.endswith(py_quote) and not s.endswith("\\" + py_quote)):
                if s != py_quote:
                    py_buf.append(raw.rstrip()[:-1])
                _emit_py_op(py_buf, py_start, idx, include_step=not py_in_func)
                py_quote = None
                py_buf = []
            else:
                py_buf.append(raw)
            continue
        if sh_eof is not None:
            if s == sh_eof:
                line_lbl = f"{sh_lines} line{'s' if sh_lines != 1 else ''}"
                m_redir = HEREDOC_REDIRECT_TARGET_RE.search(sh_cmd)
                inc_sh = not sh_in_func
                if m_redir:
                    target_f = m_redir.group(1).strip("'\"")
                    _add_unique(writes, target_f)
                    add_op("write", f"{sh_cmd} ({line_lbl})", line=sh_start, end_line=idx, include_step=inc_sh)
                elif re.match(r"^git\s+", sh_cmd):
                    _add_unique(git_cmds, sh_cmd)
                    add_op("git", f"{sh_cmd} ({line_lbl})", line=sh_start, end_line=idx, include_step=inc_sh)
                else:
                    _add_unique(exec_cmds, sh_cmd)
                    add_op("exec", f"{sh_cmd} ({line_lbl})", line=sh_start, end_line=idx, include_step=inc_sh)
                sh_eof = None
                sh_cmd = ""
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

        m_py = PY_HEREDOC_START_RE.search(s)
        if m_py:
            py_blocks += 1
            py_eof = m_py.group(1)
            py_buf = []
            py_start = idx
            py_in_func = was_in_func or now_in_func
            continue
        m_pyc = PY_DASH_C_START_RE.match(s)
        if m_pyc:
            py_blocks += 1
            q_ch, rest = m_pyc.group(1), m_pyc.group(2)
            py_in_func = was_in_func or now_in_func
            if rest.endswith(q_ch) and not rest.endswith("\\" + q_ch):
                _emit_py_op([rest[:-1]], idx, end_idx, include_step=not py_in_func)
            else:
                py_quote = q_ch
                py_buf = [rest] if rest.strip() else []
                py_start = idx
            continue
        m_sh = SHELL_HEREDOC_START_RE.search(s)
        if m_sh:
            sh_eof = m_sh.group(1)
            sh_cmd = s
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
            j = i + 2
            b_depth = 1
            while j < n and b_depth > 0:
                c2 = s[j]
                if c2 == "\\" and j + 1 < n:
                    j += 2
                    continue
                if c2 in ("'", '"', "`") or (c2 == dollar and j + 1 < n and s[j + 1] in ("'", "{", "(")):
                    j = _skip_shell_atom(s, j)
                    continue
                if c2 == "{":
                    b_depth += 1
                elif c2 == "}":
                    b_depth -= 1
                j += 1
            return j
        if nxt == "(" and i + 2 < n and s[i + 2] == "(":
            j = i + 3
            p_depth = 0
            while j < n:
                c2 = s[j]
                if c2 == "\\" and j + 1 < n:
                    j += 2
                    continue
                if c2 in ("'", '"', "`"):
                    j = _skip_shell_atom(s, j)
                    continue
                if c2 == "(":
                    p_depth += 1
                elif c2 == ")":
                    if p_depth == 0 and j + 1 < n and s[j + 1] == ")":
                        return j + 2
                    if p_depth > 0:
                        p_depth -= 1
                j += 1
            return n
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


def _scan_bash_compound_tokens(
    s: str,
    start: int,
    work_stack: list[str],
    *,
    stateless: bool = False,
    stop_when_empty: bool = False,
) -> tuple[int, int, int]:
    """Scans shell tokens in s[start:], updating work_stack and returning (end_pos, opens, closes)."""
    dollar = chr(36)
    cmd_sub = dollar + "("
    n = len(s)
    i = start
    opens = 0
    closes = 0
    cmd_pos = True
    decl_pos = False

    def _scan_inline_cmd_sub(pos_after_open: int) -> int | None:
        nonlocal opens
        sub_stack = [cmd_sub]
        end_j, _, _ = _scan_bash_compound_tokens(
            s, pos_after_open, sub_stack, stop_when_empty=True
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
            if ch == dollar and i + 1 < n and s[i + 1] == "(" and not (i + 2 < n and s[i + 2] == "("):
                end_sub = _scan_inline_cmd_sub(i + 2)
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
            if ch == dollar and i + 1 < n and s[i + 1] == "(" and not (i + 2 < n and s[i + 2] == "("):
                end_sub = _scan_inline_cmd_sub(i + 2)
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
            if ch == dollar and i + 1 < n and s[i + 1] == "(" and not (i + 2 < n and s[i + 2] == "("):
                work_stack[-1] = f"{func_pfx}case:head1"
                end_sub = _scan_inline_cmd_sub(i + 2)
                if end_sub is None:
                    return n, opens, closes
                i = end_sub
                continue
            if ch in ("'", '"', "`") or (ch == dollar and i + 1 < n and s[i + 1] in ("'", "{", "(")):
                i = _skip_shell_atom(s, i)
                work_stack[-1] = f"{func_pfx}case:head1"
                continue
            m_w = re.match(rf"[^\s;|&()<>#'\"`{dollar}\\]+", s[i:])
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
                m_esac = re.match(r"esac(?=$|[\s;|&)<>#])", s[i:])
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
            if ch == dollar and i + 1 < n and s[i + 1] == "(" and not (i + 2 < n and s[i + 2] == "("):
                work_stack[-1] = f"{func_pfx}case:pat:{p_depth}"
                end_sub = _scan_inline_cmd_sub(i + 2)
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
            m_asgn_pfx = re.match(r"[A-Za-z_][A-Za-z0-9_]*\+?=", s[i:])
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
                    if c == dollar and j + 1 < n and s[j + 1] == "(" and not (j + 2 < n and s[j + 2] == "("):
                        end_sub = _scan_inline_cmd_sub(j + 2)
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

        if ch == dollar and i + 1 < n and s[i + 1] == "(" and not (i + 2 < n and s[i + 2] == "("):
            end_sub = _scan_inline_cmd_sub(i + 2)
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
            m_fn_decl = re.match(rf"{_FUNC_DECL_PAT}(?=$|[\s\{{(#])", s[i:])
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

        m_word = re.match(r"[A-Za-z_][A-Za-z0-9_.:-]*", s[i:])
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



def scan_script_risks(script_text: str) -> list[dict[str, object]]:
    active_rules = get_active_risk_rules()
    active_cats = {cat for cat, _, _ in active_rules}
    findings: list[dict[str, object]] = []
    py_eof_token: str | None = None
    py_quote_token: str | None = None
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
        if py_quote_token is not None:
            if stripped == py_quote_token or (stripped.endswith(py_quote_token) and not stripped.endswith("\\" + py_quote_token)):
                if stripped != py_quote_token:
                    py_buf.append(raw_line.rstrip()[:-1])
                py_f2: list[dict[str, object]] = []
                _analyze_python_ast("\n".join(py_buf), [], [], [], py_f2, py_start)
                for pf in py_f2:
                    if str(pf.get("category")) in active_cats:
                        if cur_cd_dir:
                            pf = {**pf, "snippet": f"{pf['snippet']}  (in {cur_cd_dir})"}
                        findings.append(pf)
                py_quote_token = None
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
        m_for = FOR_LOOP_RE.match(stripped)
        if m_for:
            items = _parse_for_items(m_for.group(2))
            if items:
                sh_vars[m_for.group(1)] = items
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
                    break
            continue
        m_cd = re.match(r"^cd\s+(.+)$", stripped)
        if m_cd:
            cur_cd_dir = ", ".join(_expand_sh_vars(m_cd.group(1), sh_vars))
            continue
        m_py = PY_HEREDOC_START_RE.search(stripped)
        if m_py:
            py_eof_token = m_py.group(1)
            py_buf = []
            py_start = idx
            continue
        m_pyc = PY_DASH_C_START_RE.match(stripped)
        if m_pyc:
            q_ch, rest = m_pyc.group(1), m_pyc.group(2)
            if rest.endswith(q_ch) and not rest.endswith("\\" + q_ch):
                py_f_inline: list[dict[str, object]] = []
                _analyze_python_ast(rest[:-1], [], [], [], py_f_inline, idx)
                for pf in py_f_inline:
                    if str(pf.get("category")) in active_cats:
                        if cur_cd_dir:
                            pf = {**pf, "snippet": f"{pf['snippet']}  (in {cur_cd_dir})"}
                        findings.append(pf)
            else:
                py_quote_token = q_ch
                py_buf = [rest] if rest.strip() else []
                py_start = idx
            continue
        if sh_eof_token is None:
            m_sh = SHELL_HEREDOC_START_RE.search(stripped)
            if m_sh:
                sh_eof_token = m_sh.group(1)
                sh_scan_body = bool(re.search(r"\b(?:sh|bash|zsh|sudo|eval)\b", stripped))
        cmd_view = _strip_single_quoted_literals(stripped)
        has_sq_shell_exec = bool(_SHELL_EXEC_CMD_RE.search(cmd_view))
        for category, desc, pat in active_rules:
            target_line = (
                stripped
                if (has_sq_shell_exec or category in ("unicode-spoof", "secrets-exposure"))
                else cmd_view
            )
            if pat.search(target_line):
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
                break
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


SAFE_FIX_BUILTINS: dict[str, object] = {
    "AssertionError": AssertionError,
    "Exception": Exception,
    "IndexError": IndexError,
    "KeyError": KeyError,
    "RuntimeError": RuntimeError,
    "TypeError": TypeError,
    "ValueError": ValueError,
    "False": False,
    "None": None,
    "True": True,
    "abs": abs,
    "all": all,
    "any": any,
    "bool": bool,
    "chr": chr,
    "dict": dict,
    "enumerate": enumerate,
    "filter": filter,
    "float": float,
    "int": int,
    "isinstance": isinstance,
    "len": len,
    "list": list,
    "map": map,
    "max": max,
    "min": min,
    "ord": ord,
    "print": print,
    "range": range,
    "repr": repr,
    "reversed": reversed,
    "round": round,
    "set": set,
    "slice": slice,
    "sorted": sorted,
    "str": str,
    "sum": sum,
    "tuple": tuple,
    "zip": zip,
}

FORBIDDEN_FIX_CALLS: set[str] = {
    "__import__",
    "breakpoint",
    "compile",
    "delattr",
    "dir",
    "eval",
    "exec",
    "exit",
    "getattr",
    "globals",
    "hasattr",
    "input",
    "locals",
    "memoryview",
    "open",
    "quit",
    "setattr",
    "type",
    "vars",
}


def validate_fix_ast(fix_code: str) -> tuple[bool, str | None]:
    """Validates that a --fix snippet only performs safe in-memory text/regex transformations."""
    try:
        tree = ast.parse(fix_code)
    except SyntaxError as exc:
        return False, f"SyntaxError: {exc}"
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            return False, "import statements are not allowed in --fix patches"
        if isinstance(node, (ast.Global, ast.Nonlocal, ast.ClassDef, ast.AsyncFunctionDef)):
            return False, f"{type(node).__name__} is not allowed in --fix patches"
        if isinstance(node, ast.Attribute) and node.attr.startswith("_"):
            return False, f"access to private/dunder attribute {node.attr!r} is not allowed in --fix"
        if isinstance(node, ast.Name) and node.id.startswith("__"):
            return False, f"access to dunder name {node.id!r} is not allowed in --fix"
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_FIX_CALLS:
                return False, f"call to {node.func.id}() is not allowed in --fix"
    return True, None


SECRET_ENV_RE = re.compile(
    r"^(?:.*_(?:API_KEY|SECRET|SECRET_KEY|TOKEN|PASSWORD|PASSWD|PRIVATE_KEY|CREDENTIAL|CREDENTIALS)|"
    r"AWS_(?:ACCESS_KEY_ID|SECRET_ACCESS_KEY|SESSION_TOKEN)|"
    r"GH_TOKEN|GITHUB_TOKEN|GITLAB_TOKEN|OPENAI_API_KEY|ANTHROPIC_API_KEY|GEMINI_API_KEY)$",
    re.IGNORECASE,
)

CONTENT_SECRET_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("private-key", re.compile(r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----")),
    ("aws-key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("github-token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b|\bgithub_pat_[A-Za-z0-9_]{20,}\b")),
    ("api-token", re.compile(r"\b(?:sk-(?:proj-|ant-)?[A-Za-z0-9_-]{20,}|glpat-[A-Za-z0-9_-]{20,}|xox[baprs]-[A-Za-z0-9-]{10,}|AIza[0-9A-Za-z_-]{35})\b")),
    ("url-credentials", re.compile(r"https?://[^:\s/@]+:[^@\s/]+@[^\s/]+")),
    ("credential-file", CREDENTIAL_PATH_RE),
)
_SECRET_ASSIGN_RE = re.compile(
    r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.+?)\s*$"
)
_SECRET_PLACEHOLDER_RE = re.compile(
    r"^(?:\*+|x+|your[_-].*|example.*|changeme|placeholder|redacted|none|null|true|false|\.{3,}|<[^>]+>|\$\{?[A-Za-z_][A-Za-z0-9_]*\}?)$",
    re.IGNORECASE,
)


def scan_content_secrets(text: str) -> list[dict[str, object]]:
    """Scans non-rule bundle content for accidental secret values/keys without returning secret literals."""
    if not text:
        return []
    findings: list[dict[str, object]] = []
    seen: set[tuple[str, str]] = set()
    for lineno, raw_line in enumerate(text.splitlines(), 1):
        line = raw_line.strip()
        if not line:
            continue
        for cat, pat in CONTENT_SECRET_RULES:
            if pat.search(line):
                pair = (cat, "")
                if pair not in seen:
                    seen.add(pair)
                    findings.append({"line": lineno, "category": cat, "label": cat})
        m_assign = _SECRET_ASSIGN_RE.match(line)
        if m_assign:
            var_name = m_assign.group(1)
            raw_val = m_assign.group(2).strip()
            if (raw_val.startswith('"') and raw_val.endswith('"')) or (
                raw_val.startswith("'") and raw_val.endswith("'")
            ):
                raw_val = raw_val[1:-1].strip()
            if (
                SECRET_ENV_RE.match(var_name)
                and len(raw_val) >= 6
                and not any(ch.isspace() for ch in raw_val)
                and not raw_val.startswith(("$", "(", "[", "{", "<"))
                and not _SECRET_PLACEHOLDER_RE.match(raw_val)
            ):
                pair = ("secret-env", var_name)
                if pair not in seen:
                    seen.add(pair)
                    findings.append({"line": lineno, "category": "secret-env", "label": var_name})
    return findings


def scrub_child_env(env: dict[str, str], sandbox_mode: str) -> dict[str, str]:
    provider_keys = provider_secret_env_names()
    cleaned = {k: v for k, v in env.items() if k not in provider_keys}
    norm = normalize_sandbox_mode(sandbox_mode)
    if norm == "off":
        return cleaned
    cleaned = {k: v for k, v in cleaned.items() if not SECRET_ENV_RE.match(k)}
    if norm == "nonet":
        cleaned.pop("SSH_AUTH_SOCK", None)
        cleaned.pop("SSH_AGENT_PID", None)
    return cleaned


def detect_sandbox_backend() -> str:
    if sys.platform.startswith("linux") and shutil.which("bwrap"):
        return "bwrap"
    if sys.platform == "darwin" and Path("/usr/bin/sandbox-exec").is_file():
        return "sandbox-exec"
    return "env-only"


def _sandbox_protected_subpaths(mount_dir: Path) -> list[Path]:
    """Returns existing paths inside a writable mounted directory that stay read-only."""
    candidates = (mount_dir / ".git" / "hooks", mount_dir / ".context.bundle")
    return [p for p in candidates if p.exists()]


def build_sandbox_exec(
    exec_cmd: list[str],
    work_dir: Path,
    base_dir: Path,
    sandbox_mode: str,
    mounts: list[Path] | None = None,
) -> list[str]:
    norm = normalize_sandbox_mode(sandbox_mode)
    if norm == "off":
        return exec_cmd
    if norm not in ("strict", "nonet"):
        return shlex.split(norm) + list(exec_cmd)

    wdir = work_dir.resolve()
    bdir = base_dir.resolve()
    home = Path.home().resolve()
    secret_paths = [home / rel for rel in SANDBOX_SECRET_REL_SUBPATHS]
    mount_paths = list(mounts or [])

    if sys.platform.startswith("linux") and shutil.which("bwrap"):
        cmd: list[str] = [
            "bwrap",
            "--ro-bind", "/", "/",
            "--dev", "/dev",
            "--proc", "/proc",
            "--tmpfs", "/tmp",
            "--die-with-parent",
        ]
        if wdir.exists():
            cmd.extend(["--bind", str(wdir), str(wdir)])
            git_hooks = wdir / ".git" / "hooks"
            if git_hooks.is_dir():
                cmd.extend(["--ro-bind", str(git_hooks), str(git_hooks)])
        for mpath in mount_paths:
            cmd.extend(["--bind", str(mpath), str(mpath)])
            if mpath.is_dir():
                for prot in _sandbox_protected_subpaths(mpath):
                    cmd.extend(["--ro-bind", str(prot), str(prot)])
        if bdir.exists():
            cmd.extend(["--ro-bind", str(bdir), str(bdir)])
        for sp in secret_paths:
            if sp.is_dir():
                cmd.extend(["--tmpfs", str(sp)])
        if norm == "nonet":
            cmd.append("--unshare-net")
        cmd.extend(["--", *exec_cmd])
        return cmd

    if sys.platform == "darwin" and Path("/usr/bin/sandbox-exec").is_file():
        def _sbpl(kind: str, p: Path | str) -> str:
            escaped = str(p).replace("\\", "\\\\").replace('"', '\\"')
            return f'({kind} "{escaped}")'

        tmp_real = Path(tempfile.gettempdir()).resolve()
        rules = [
            "(version 1)",
            "(allow default)",
            '(deny file-write* (subpath "/"))',
            f"(allow file-write* {_sbpl('subpath', tmp_real)})",
            '(allow file-write* (subpath "/private/tmp"))',
            '(allow file-write* (subpath "/dev"))',
            f"(allow file-write* {_sbpl('subpath', wdir)})",
        ]
        for mpath in mount_paths:
            kind = "subpath" if mpath.is_dir() else "literal"
            rules.append(f"(allow file-write* {_sbpl(kind, mpath)})")
        wdir_hooks = wdir / ".git" / "hooks"
        protected = [wdir_hooks] if wdir_hooks.exists() else []
        protected.extend(p for m in mount_paths if m.is_dir() for p in _sandbox_protected_subpaths(m))
        for prot in protected:
            rules.append(f"(deny file-write* {_sbpl('subpath', prot)})")
        rules.append(f"(deny file-write* {_sbpl('subpath', bdir)})")
        for sp in secret_paths:
            if sp.exists():
                rules.append(f"(deny file-read* {_sbpl('subpath', sp)})")
                rules.append(f"(deny file-write* {_sbpl('subpath', sp)})")
        if norm == "nonet":
            rules.append('(deny network* (remote ip))')
        profile = " ".join(rules)
        return ["/usr/bin/sandbox-exec", "-p", profile, *exec_cmd]

    return exec_cmd
