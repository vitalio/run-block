# --- Pre-execution block action summary and static risk triage scanner ---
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
            r"(?:\b(?:curl|wget)\b[^\n]*(?:-X\s*(?:POST|PUT|DELETE|PATCH)\b|--data\b|--form\b|\s-d\s|\s-F\s)|\b(?:scp|rsync)\s|\b(?:urllib\.request\.)?(?:urlopen|urlretrieve)\s*\(|\bsocket\.(?:connect|create_connection)\s*\()"
        ),
    ),
    (
        "fs-destructive",
        "recursive or destructive file deletion/overwrite",
        re.compile(
            r"(?:\brm\s+-[A-Za-z]*(?:r|f)[A-Za-z]*\b|\bshutil\.rmtree\s*\(|\bos\.(?:remove|unlink|rmdir)\s*\(|\bdd\s+[^\n]*\bof=|\b(?:mkfs|shred|fdisk)\b|>>?\s*(?:/etc/|~/?\.(?:ssh|bashrc|zshrc|profile|gitconfig)|\$HOME/\.(?:ssh|bashrc|zshrc|profile|gitconfig)|\.git/(?:hooks|config)\b))"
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
        "piping remote content into a shell or dynamic code execution",
        re.compile(
            r"(?:\b(?:curl|wget)\b[^\n]*\|\s*"
            r"(?:(?:sudo|/usr/bin/env|env|command|time)(?:\s+-[uC]\s+[A-Za-z_][A-Za-z0-9_./-]*|\s+--?[A-Za-z0-9_=-]+)*\s+"
            r"|[A-Za-z_][A-Za-z0-9_]*\+?=(?:\"(?:\\.|[^\"\\])*\"|'[^']*'|[^\s;|&()]*)\s+)*(?:sh|bash|zsh|python3?)\b"
            r"|(?:^|[;|&(`{])\s*(?:!\s+|(?:if|elif|then|do|else|while|until|sudo|/usr/bin/env|env|command|time)\s+)*"
            r"(?:[A-Za-z_][A-Za-z0-9_]*\+?=(?:\"(?:\\.|[^\"\\])*\"|'[^']*'|[^\s;|&()]*)\s+)*eval\s+"
            r"|\bbase64\s+(?:-d|--decode)\b[^\n]*\|\s*"
            r"(?:(?:sudo|/usr/bin/env|env|command|time)(?:\s+-[uC]\s+[A-Za-z_][A-Za-z0-9_./-]*|\s+--?[A-Za-z0-9_=-]+)*\s+"
            r"|[A-Za-z_][A-Za-z0-9_]*\+?=(?:\"(?:\\.|[^\"\\])*\"|'[^']*'|[^\s;|&()]*)\s+)*(?:sh|bash|zsh|python3?)\b"
            r"|\bsubprocess\.(?:run|Popen|call|check_call|check_output)\s*\("
            r"|\bos\.(?:system|popen|execl|execle|execlp|execv|execve|execvp|spawnl|spawnv)\s*\("
            r"|\b(?:eval|exec|__import__)\s*\()"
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


_SHELL_EXEC_CMD_RE = re.compile(
    r"(?:^|[;|&(`{\s])(?:sh|bash|zsh|dash|ksh)\s+(?:-[A-Za-z]+\s+)*-c\b"
    r"|\bssh\s+"
    r"|\b(?:/usr/bin/|/bin/)?env\s+[^\n]*(?:-[iv0]*S|--split-string)\b"
    rf"|(?:^|[;|&(`{{\s/])python(?:3(?:\.[0-9]+)?)?\b[^\n]*\s+-[{_PY_NONARG_FLAG_CHARS}]*c"
)


def _add_unique(items: list[str], val: str, limit: int | None = None) -> None:
    clean = val.strip()
    if clean and clean not in items and (limit is None or len(items) < limit):
        items.append(clean)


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
_LEADING_FD_REDIR_RE = re.compile(
    r"^(?:\\\r?\n)*(?:[0-9]+(?:\\\r?\n)+)*[0-9]+(?:\\\r?\n)*[<>]"
    r"|^\{[A-Za-z_][A-Za-z0-9_]*\}[<>]"
)


def _match_bare_py_dash_c(raw_line: str) -> tuple[int, int, str, int, str] | None:
    """Matches a standalone python/python3 -c literal without shell substitutions."""
    lead_ws = len(raw_line) - len(raw_line.lstrip(" \t"))
    m_pyc = _PY_DASH_C_HEAD_RE.match(raw_line[lead_ws:])
    if not m_pyc:
        return None
    q_ch, q_start = m_pyc.group(1), lead_ws + m_pyc.start(1)
    end_q, closed_q = _scan_shell_atom(raw_line, q_start)
    if not closed_q or (end_q < len(raw_line) and raw_line[end_q] not in " \t\r\n;|&<>"):
        return None
    body = raw_line[q_start + 1 : end_q - 1]
    if q_ch == '"':
        j, bn = 0, len(body)
        while j < bn:
            ch = body[j]
            if ch == "\\":
                j += 2
                continue
            if ch == "`" or (ch == _DOLLAR and j + 1 < bn and (
                body[j + 1] in "({_@#?*!-" + _DOLLAR or body[j + 1].isalnum()
            )):
                return None
            j += 1
        py_src = _unescape_bash_dq_python(body)
    else:
        py_src = body
    try:
        ast.parse(py_src)
    except SyntaxError:
        return None
    return q_start, end_q, ("''" if q_ch == "'" else '""'), q_start + 1, py_src


def _is_valid_core_cmd(cand: str) -> bool:
    if not cand or cand[0] == "#" or cand[0] in ";|&()<>\r\n":
        return False
    return _LEADING_FD_REDIR_RE.match(cand) is None


def _split_cd_tail(arg: str) -> tuple[str, str]:
    """Splits a cd argument at the first unquoted `&&`, `||`, `;` or `|`."""
    i = 0
    n = len(arg)
    while i < n:
        ch = arg[i]
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch in ("'", '"', "`") or (ch == chr(36) and i + 1 < n and arg[i + 1] in ("'", "{", "(")):
            i = _skip_shell_atom(arg, i)
            continue
        if ch in ";|" or (ch == "&" and arg[i + 1:i + 2] == "&"):
            return arg[:i].strip(), arg[i:].lstrip(";|& \t")
        i += 1
    return arg.strip(), ""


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
            cd_arg, cd_tail = _split_cd_tail(m_cd.group(1))
            expanded_targets = _expand_sh_vars(cd_arg, sh_vars)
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
            if cd_tail:
                _classify_shell_stmt(cd_tail, line_no, end_no, in_func=in_func)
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
        if was_in_arr or now_in_arr:
            arr_target_var, is_pure_arr, close_split = _update_multiline_array_vars(
                s_code, sh_vars, arr_target_var, was_in_arr=was_in_arr, now_in_arr=now_in_arr
            )
            if is_pure_arr:
                continue
            if was_in_arr and now_in_arr:
                _classify_shell_stmt(s, idx, end_idx, in_func=True)
                continue
            if close_split is not None:
                before_nonpure, after_close = close_split
                if before_nonpure:
                    _classify_shell_stmt(before_nonpure, idx, end_idx, in_func=True)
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
            end_q, closed_q = _scan_shell_atom(line_core_cmd, q_pos)
            closed_code = line_core_cmd[q_pos + 1 : end_q - 1] if closed_q else None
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

    def _append_shell_finding(line_no: int, cat: str, desc: str, text: str) -> None:
        clean_snip = re.sub(r"\s+", " ", text).replace("│", "|")
        if cur_cd_dir and "-C " not in clean_snip:
            clean_snip = f"{clean_snip}  (in {cur_cd_dir})"
        findings.append({"line": line_no, "category": cat, "description": desc, "snippet": clean_snip})

    def _scan_meta_rules(line_no: int, text: str) -> None:
        for category, desc, pat in active_rules:
            if category in ("unicode-spoof", "secrets-exposure") and pat.search(text):
                _append_shell_finding(line_no, category, desc, text)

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
        if was_in_arr or now_in_arr:
            risk_arr_var, is_pure_arr, close_split = _update_multiline_array_vars(
                st_code, sh_vars, risk_arr_var, was_in_arr=was_in_arr, now_in_arr=now_in_arr
            )
            if is_pure_arr:
                _scan_meta_rules(idx, stripped)
                continue
            if close_split is not None and not close_split[0] and close_split[1]:
                for clause in _split_unquoted_semicolons(close_split[1]):
                    cd_after = _parse_standalone_cd_target(clause)
                    if cd_after is not None:
                        cur_cd_dir = ", ".join(_expand_sh_vars(cd_after, sh_vars))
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
            _scan_meta_rules(idx, stripped)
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

        bare_py = _match_bare_py_dash_c(raw_line)
        if bare_py is not None:
            lit_s, lit_e, mask_rep, code_off, py_src = bare_py
            py_invocations: list[tuple[int, str]] = [(code_off, py_src)]
            masked_prefix = raw_line[:lit_s] + mask_rep
            tail_raw = raw_line[lit_e:]
            masked_stripped = (masked_prefix + tail_raw).strip()
            tail_cmd_view = _strip_single_quoted_literals(tail_raw)
            cmd_view = (masked_prefix + tail_cmd_view).strip()
            has_sq_shell_exec = bool(_SHELL_EXEC_CMD_RE.search(tail_cmd_view))
        else:
            py_invocations = []
            masked_stripped = raw_line.strip()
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
                _append_shell_finding(idx, category, desc, stripped)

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
