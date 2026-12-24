def parse_version_from_source(source: str) -> str | None:
    m = re.search(r'^VERSION\s*=\s*["\x27]([^"\x27]+)["\x27]', source, flags=re.MULTILINE)
    return m.group(1) if m else None


def version_tuple(v: str) -> tuple[int, ...]:
    parts = []
    for p in re.split(r"[^0-9]+", v):
        if p:
            parts.append(int(p))
    return tuple(parts)


def fetch_remote_script(url: str | None = None) -> str:
    import urllib.error
    import urllib.request

    cfg_url, _ = get_setting("update_url")
    target_url = url or cfg_url
    if target_url.startswith(("http://", "https://")) and "?" not in target_url:
        target_url = f"{target_url}?t={int(time.time())}"
    req = urllib.request.Request(
        target_url,
        headers={"User-Agent": f"run-block/{VERSION}", "Cache-Control": "no-cache", "Pragma": "no-cache"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        try:
            raise
        finally:
            try:
                exc.close()
            except Exception:
                pass
    if REPO_MARKER and REPO_MARKER not in data:
        raise ValueError("downloaded file does not contain expected repository marker")
    ast.parse(data)
    return data


def cmd_check_update(url: str | None = None) -> int:
    prog = prog_name()
    try:
        remote_src = fetch_remote_script(url)
    except Exception as exc:
        sys.stderr.write(f"{prog}: failed to check for updates: {exc}\n")
        return 1
    remote_ver = parse_version_from_source(remote_src) or "unknown"
    if version_tuple(remote_ver) > version_tuple(VERSION):
        sys.stdout.write(f"{prog}: update available: {VERSION} -> {remote_ver} (run '{prog} --update')\n")
    else:
        sys.stdout.write(f"{prog} {VERSION} is up to date (remote: {remote_ver}).\n")
    return 0


def cmd_update(force: bool = False, url: str | None = None, target_path: Path | None = None) -> int:
    prog = prog_name()
    dest = target_path or Path(__file__).resolve()
    try:
        remote_src = fetch_remote_script(url)
    except Exception as exc:
        sys.stderr.write(f"{prog}: update failed: {exc}\n")
        return 1
    remote_ver = parse_version_from_source(remote_src) or "unknown"
    if not force and version_tuple(remote_ver) <= version_tuple(VERSION) and dest.is_file():
        sys.stdout.write(f"{prog} {VERSION} is already up to date.\n")
        return 0
    try:
        tmp_fd, tmp_name = tempfile.mkstemp(prefix=f".{dest.name}.", dir=str(dest.parent))
        try:
            with os.fdopen(tmp_fd, "w", encoding="utf-8") as f:
                f.write(remote_src)
            os.chmod(tmp_name, 0o755)
            os.replace(tmp_name, dest)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise
    except Exception as exc:
        sys.stderr.write(f"{prog}: could not write updated binary to {dest}: {exc}\n")
        return 1
    sys.stdout.write(f"{prog}: updated {VERSION} -> {remote_ver} ({dest})\n")
    return 0


def _is_our_installed_binary(path: Path) -> bool:
    if not path.is_file():
        return False
    try:
        head = path.read_text(encoding="utf-8", errors="replace")[:4096]
    except OSError:
        return False
    return REPO_MARKER in head


def cmd_uninstall(purge: bool = False, target_dir: Path | None = None) -> int:
    prog = prog_name()
    candidates: list[Path] = []
    seen_dirs: set[Path] = set()

    def _add_dir(d: Path) -> None:
        try:
            rd = d.resolve()
        except OSError:
            rd = d
        if rd in seen_dirs:
            return
        seen_dirs.add(rd)
        if (rd / "build.py").is_file() and (rd / "src" / "header.py").is_file():
            return
        names = ["run"]
        if prog not in names:
            names.insert(0, prog)
        for name in names:
            p = d / name
            if p not in candidates:
                candidates.append(p)

    if target_dir is not None:
        _add_dir(target_dir)
    else:
        env_dir = os.environ.get("RUN_BLOCK_INSTALL_DIR", "").strip()
        if env_dir:
            _add_dir(Path(env_dir).expanduser())
        for raw_self in (sys.argv[0] if sys.argv else "", __file__):
            if raw_self:
                sp = Path(raw_self).expanduser()
                if sp.parent and sp.parent != Path("."):
                    _add_dir(sp.parent)
        if not seen_dirs:
            _add_dir(Path.home() / ".local" / "bin")

    removed_bins: list[Path] = []
    for cand in candidates:
        if _is_our_installed_binary(cand):
            try:
                cand.unlink()
                removed_bins.append(cand)
                sys.stdout.write(f"Removed: {cand}\n")
            except OSError as exc:
                sys.stderr.write(f"{prog}: failed to remove {cand}: {exc}\n")
                return 1

    if not removed_bins:
        sys.stdout.write(f"{prog}: no installed binary found.\n")

    if purge:
        for sd in (default_base_dir(),):
            try:
                if sd.is_symlink():
                    sd.unlink()
                    sys.stdout.write(f"Purged state: {sd}\n")
                elif sd.is_dir():
                    shutil.rmtree(sd)
                    sys.stdout.write(f"Purged state: {sd}\n")
            except OSError as exc:
                sys.stderr.write(f"{prog}: failed to purge state directory {sd}: {exc}\n")
                return 1
    return 0



def _extract_prompt_args(argv: list[str]) -> tuple[list[str], list[str]]:
    prog = prog_name()
    rest: list[str] = []
    prompts: list[str] = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("-p", "--prompt"):
            if i + 1 >= len(argv):
                raise SystemExit(f"{prog}: {a} requires an argument")
            prompts.append(argv[i + 1])
            i += 2
        elif a.startswith("--prompt="):
            prompts.append(a.split("=", 1)[1])
            i += 1
        else:
            rest.append(a)
            i += 1
    return rest, prompts


_START_FLAGS = ("--start", "--session", "--force", "--confirm")


def _format_config_value(value: object) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False)


def _config_overview_lines() -> list[str]:
    cfg = config_file_path()
    proj = project_config_path()
    lines = [f"Config:  {cfg}" + ("" if cfg.is_file() else " (missing)")]
    if proj is not None:
        lines.append(f"Project: {proj}" + ("" if proj.is_file() else " (missing)"))
    ignored = project_config_ignored_keys()
    if ignored:
        lines.append(f"Ignored project keys: {', '.join(ignored)}")
    rows = effective_settings()
    width = max(len(key) for key, _, _ in rows)
    lines += ["", "Settings:"]
    for key, value, source in rows:
        shown = _format_config_value(redact_config_value(key, value)) or '""'
        lines.append(f"  {key:<{width}}  {shown}  ({source})")
    return lines


def _edit_config_file() -> int:
    prog = prog_name()
    path = config_file_path()
    if not path.exists():
        write_user_config({})
    subprocess.run(resolve_editor_command() + [str(path)], check=False)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        sys.stderr.write(f"{prog}: invalid config file {path}: {exc}\n")
        return 1
    if not isinstance(data, dict):
        sys.stderr.write(f"{prog}: invalid config file {path}: expected a JSON object\n")
        return 1
    os.chmod(path, 0o600)
    return 0


def cmd_config(argv: list[str]) -> int:
    prog = prog_name()
    usage = f"{prog} --config [KEY[=VALUE] | --edit | --path]"
    if len(argv) > 1:
        raise SystemExit(f"{prog}: usage: {usage}")
    if not argv:
        sys.stdout.write("\n".join(_config_overview_lines()) + "\n")
        return 0
    arg = argv[0]
    if arg == "--path":
        sys.stdout.write(f"{config_file_path()}\n")
        return 0
    mutating = arg == "--edit" or "=" in arg
    if mutating and in_run_block():
        sys.stderr.write(f"{prog}: cannot modify config.json from inside a running block\n")
        return 2
    if arg == "--edit":
        return _edit_config_file()
    if arg.startswith("-"):
        raise SystemExit(f"{prog}: usage: {usage}")
    try:
        if "=" in arg:
            key, raw_value = arg.split("=", 1)
            if key.strip() == "auto_confirm_allow":
                unknown = sorted(set(re.split(r"[,\s]+", raw_value.strip().lower())) - {""} - known_risk_categories())
                if unknown:
                    raise ValueError(f"unknown risk category in auto_confirm_allow: {', '.join(unknown)}")
            path = set_config_value(key, raw_value)
            action = "set" if raw_value.strip() else "unset"
            sys.stdout.write(f"{prog}: {action} {key.strip()} in {path}\n")
            return 0
        value, _source = get_config_value(arg)
    except ValueError as exc:
        raise SystemExit(f"{prog}: {exc}") from None
    if value is None:
        sys.stderr.write(f"{prog}: {arg} is not set\n")
        return 1
    shown = redact_config_value(arg.split(".")[-1], value)
    sys.stdout.write(f"{_format_config_value(shown)}\n")
    return 0


def _reject_prompt_for(command_label: str, usage: str) -> None:
    prog = prog_name()
    raise SystemExit(f"{prog}: -p/--prompt cannot be used with {command_label} (usage: {usage})")


def _parse_list_args(argv: list[str], usage: str) -> tuple[str | None, str | None, bool]:
    session: str | None = None
    query: str | None = None
    archive_only = False
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--archive":
            archive_only = True
            i += 1
        elif a == "--filter":
            if i + 1 >= len(argv):
                raise SystemExit(f"{prog_name()}: --filter requires an argument")
            query = argv[i + 1]
            i += 2
        elif a.startswith("--filter="):
            query = a.split("=", 1)[1]
            i += 1
        elif a.startswith("-") or session is not None:
            raise SystemExit(f"{prog_name()}: usage: {usage}")
        else:
            session = a
            i += 1
    if session is not None and query is not None:
        raise SystemExit(f"{prog_name()}: --filter cannot be combined with a session (usage: {usage})")
    return session, query, archive_only


def _show_usage(prog: str) -> str:
    return f"{prog} --show [session[/step]] [--part N | --script | --out | --system [--transport api_tool] | --user] [--json]"


def _parse_show_args(
    argv: list[str], usage: str,
) -> tuple[str | None, int | None, str | None, str | None]:
    transport: str | None = None
    if "--transport" in argv:
        k = argv.index("--transport")
        if k + 1 >= len(argv) or argv[k + 1] != "api_tool" or "--transport" in argv[k + 2:]:
            raise SystemExit(f"{prog_name()}: usage: {usage}")
        transport = argv[k + 1]
        argv = argv[:k] + argv[k + 2:]
    show_only_tokens = ("--script", "--out", "--system", "--user")
    only_flags = [a for a in argv if a in show_only_tokens]
    show_args = [a for a in argv if a not in show_only_tokens]
    show_rest, show_part = parse_part_option(show_args, usage)
    if (
        len(show_rest) > 1
        or any(a.startswith("-") for a in show_rest)
        or len(only_flags) > 1
        or (only_flags and show_part is not None)
    ):
        raise SystemExit(f"{prog_name()}: usage: {usage}")
    only = only_flags[0][2:] if only_flags else None
    if transport is not None and only != "system":
        raise SystemExit(f"{prog_name()}: --transport requires --system (usage: {usage})")
    return (show_rest[0] if show_rest else None), show_part, only, transport


def _parse_done_args(argv: list[str], usage: str) -> tuple[str | None, str | None, str | None, bool]:
    prog = prog_name()
    note: str | None = None
    session: str | None = None
    report: str | None = None
    no_archive = False
    j = 0
    while j < len(argv):
        tok = argv[j]
        if tok in ("-m", "--report-file"):
            if j + 1 >= len(argv):
                raise SystemExit(f"{prog}: {tok} requires an argument")
            if tok == "-m":
                note = argv[j + 1]
            else:
                try:
                    report = Path(argv[j + 1]).read_text(encoding="utf-8")
                except (OSError, UnicodeDecodeError) as exc:
                    raise SystemExit(f"{prog}: cannot read report file {argv[j + 1]!r}: {exc}") from None
            j += 2
        elif tok == "--no-archive":
            no_archive = True
            j += 1
        elif tok.startswith("-") or session is not None:
            raise SystemExit(f"{prog}: usage: {usage}")
        else:
            session = tok
            j += 1
    return session, note, report, no_archive


def _parse_reopen_args(args: list[str], prog: str) -> str:
    usage = f"{prog} --reopen SESSION [-y] [--headless] [--json | --json-out PATH]"
    if len(args) != 1 or args[0].startswith("-"):
        raise SystemExit(f"{prog}: usage: {usage}")
    return args[0]


def _parse_propose_args(args: list[str], prog: str) -> tuple[str | None, str | None, str | None]:
    usage = (
        f"{prog} --propose --json [--session S] [--fix-target REF] "
        "[--reasoning TEXT | --reasoning-file PATH] [--transport api_tool] < script"
    )
    opts: dict[str, str] = {}
    i = 0
    while i < len(args):
        tok = args[i]
        name, eq, val = tok.partition("=")
        if name in ("--session", "--fix-target", "--transport") and name not in opts:
            if not eq:
                if i + 1 >= len(args):
                    raise SystemExit(f"{prog}: usage: {usage}")
                val = args[i + 1]
                i += 1
            opts[name] = val
            i += 1
        else:
            raise SystemExit(f"{prog}: usage: {usage}")
    return opts.get("--session"), opts.get("--fix-target"), opts.get("--transport")


def _parse_reject_args(args: list[str], prog: str) -> tuple[str, str | None]:
    usage = f"{prog} --reject <session>/<step> [-m REASON] --json"
    ref: str | None = None
    reason: str | None = None
    i = 0
    while i < len(args):
        tok = args[i]
        if tok == "-m" and reason is None and i + 1 < len(args):
            reason = args[i + 1]
            i += 2
        elif not tok.startswith("-") and ref is None:
            ref = tok
            i += 1
        else:
            raise SystemExit(f"{prog}: usage: {usage}")
    if ref is None:
        raise SystemExit(f"{prog}: usage: {usage}")
    return ref, reason


def _extract_reasoning_args(args: list[str], prog: str) -> tuple[list[str], str | None]:
    """Strip --reasoning TEXT / --reasoning-file PATH (also --opt=VALUE) and return the reasoning text."""
    rest: list[str] = []
    text: str | None = None
    path: str | None = None
    i = 0
    while i < len(args):
        name, eq, val = args[i].partition("=")
        if name in ("--reasoning", "--reasoning-file"):
            if not eq:
                if i + 1 >= len(args):
                    raise SystemExit(f"{prog}: {name} requires a value")
                val = args[i + 1]
                i += 1
            if name == "--reasoning":
                text = val
            else:
                path = val
        else:
            rest.append(args[i])
        i += 1
    if text is not None and path is not None:
        raise SystemExit(f"{prog}: --reasoning and --reasoning-file are mutually exclusive")
    if path is not None:
        try:
            text = Path(path).read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            raise SystemExit(f"{prog}: cannot read --reasoning-file {path}: {exc}") from None
    return rest, text


def _extract_step_opts(args: list[str], prog: str) -> tuple[list[str], str | None, str | None, bool]:
    """Pull --expect-sha256 H, --json-out PATH, and --json=stream out of argv."""
    out: list[str] = []
    expect: str | None = None
    json_out: str | None = None
    stream = False
    i = 0
    while i < len(args):
        a = args[i]
        name, eq, val = a.partition("=")
        if name in ("--expect-sha256", "--json-out"):
            if not eq:
                if i + 1 >= len(args) or not args[i + 1]:
                    raise SystemExit(f"{prog}: {name} requires a value")
                val = args[i + 1]
                i += 1
            if not val:
                raise SystemExit(f"{prog}: {name} requires a value")
            if name == "--expect-sha256":
                expect = val
            else:
                json_out = val
        elif a == "--json=stream":
            stream = True
            out.append("--json")
        elif name == "--json" and eq:
            raise SystemExit(f"{prog}: --json accepts only the value 'stream' (--json=stream)")
        else:
            out.append(a)
        i += 1
    return out, expect, json_out, stream


def _reasoning_applies(args: list[str]) -> bool:
    if not args:
        return False
    if args[0] in ("--propose", "--fix"):
        return True
    return len(args) == 1 and "/" in args[0] and not args[0].startswith("-")


def _json_doc(
    args: list[str],
    prompt_args: list[str],
    prog: str,
    sandbox_override: str | None,
    reasoning: str | None = None,
    auto_yes: bool = False,
    headless: bool = False,
) -> dict[str, object]:
    cmd = args[0]
    if cmd == "--propose":
        session, fix_target, transport = _parse_propose_args(args[1:], prog)
        return propose_doc(sys.stdin.read(), session, fix_target, reasoning, transport)
    if cmd == "--reject":
        ref, reason = _parse_reject_args(args[1:], prog)
        return reject_doc(ref, reason)
    if cmd == "--start":
        return start_doc(args[1:], sandbox_override, prompt_args)
    if prompt_args:
        raise SystemExit(f"{prog}: -p/--prompt cannot be used with {cmd} --json")
    if cmd == "--reopen":
        return reopen_session_doc(_parse_reopen_args(args[1:], prog), auto_yes, headless)
    if cmd in ("--list", "-l"):
        usage = f"{prog} --list [--archive] [session | --filter TEXT] [--json]"
        session, query, archive_only = _parse_list_args(args[1:], usage)
        return list_doc(session, query, archive_only)
    if cmd == "--show":
        ref, part, only, transport = _parse_show_args(args[1:], _show_usage(prog))
        return show_doc(ref, part, only, transport)
    usage = f"{prog} --done [-y] [session] [-m NOTE] [--report-file PATH] [--no-archive] [--json]"
    session, note, report, no_archive = _parse_done_args(args[1:], usage)
    return done_doc(session, note, report, no_archive)


_INSPECTION_COMMANDS = ("--show", "--list", "-l", "--info", "-i")


def main(argv: list[str] | None = None) -> int:
    raw_args = list(sys.argv[1:] if argv is None else argv)
    prog = prog_name()
    if "-h" in raw_args or "--help" in raw_args:
        sys.stdout.write(usage_text())
        return 0
    if "-V" in raw_args or "--version" in raw_args:
        sys.stdout.write(f"{prog} {VERSION}\n")
        return 0

    has_bare_sandbox_flag = False
    for idx, tok in enumerate(raw_args):
        if tok == "--sandbox":
            if idx + 1 >= len(raw_args) or raw_args[idx + 1].lower() not in SANDBOX_MODE_TOKENS:
                has_bare_sandbox_flag = True

    args, prompt_args = _extract_prompt_args(raw_args)
    args, reasoning = _extract_reasoning_args(args, prog)
    args, expect_sha, json_out, json_stream = _extract_step_opts(args, prog)

    if args and args[0] == "--config":
        if prompt_args:
            _reject_prompt_for("--config", f"{prog} --config [KEY[=VALUE] | --edit | --path]")
        return cmd_config(args[1:])
    if args and args[0] == "--plan":
        if prompt_args:
            _reject_prompt_for("--plan", f"{prog} --plan < script.sh")
        if len(args) != 1:
            raise SystemExit(f"{prog}: usage: {prog} --plan < script.sh")
        return cmd_plan(sys.stdin.read())
    if args and args[0] == "--bundle-plan":
        if prompt_args:
            _reject_prompt_for("--bundle-plan", f"{prog} --bundle-plan [<session>] [--order | --tree] [--json]")
        return cmd_bundle_plan(args[1:])

    has_start_opt = any(
        x in _START_FLAGS or x.startswith("--session=")
        for x in args
    )
    if args and args[0] == "--sandbox" and not has_start_opt:
        rest_sb = args[1:]
        if not any("/" in x or x.startswith("-") for x in rest_sb):
            has_session_arg = len(rest_sb) >= 2 or (
                len(rest_sb) == 1 and rest_sb[0].lower() not in SANDBOX_MODE_TOKENS
            )
            if in_run_block() or has_session_arg or has_bare_sandbox_flag or (
                sys.stdin.isatty() and not prompt_args
            ):
                if prompt_args:
                    _reject_prompt_for("--sandbox", f"{prog} --sandbox [off|strict|nonet] [session]")
                return cmd_sandbox(rest_sb)

    auto_yes = False
    headless_flag = False
    sandbox_override: str | None = None
    filtered: list[str] = []
    i = 0
    while i < len(args):
        a = args[i]
        if a in ("-y", "--yes"):
            auto_yes = True
            i += 1
        elif a == "--headless":
            auto_yes = True
            headless_flag = True
            i += 1
        elif a.startswith("--sandbox="):
            sandbox_override = a.split("=", 1)[1] or "strict"
            i += 1
        elif a == "--sandbox":
            if i + 1 < len(args) and args[i + 1].lower() in SANDBOX_MODE_TOKENS:
                sandbox_override = args[i + 1]
                i += 2
            else:
                sandbox_override = "strict"
                i += 1
        elif (
            len(a) > 2
            and a.startswith("-")
            and not a.startswith("--")
            and set(a[1:]).issubset({"r", "c", "y"})
            and ("r" in a[1:] or "c" in a[1:])
            and (i == 0 or args[i - 1] not in ("-m", "--filter", "--session"))
        ):
            if "y" in a[1:]:
                auto_yes = True
            if "r" in a[1:]:
                filtered.append("-r")
            if "c" in a[1:]:
                filtered.append("-c")
            i += 1
        else:
            filtered.append(a)
            i += 1
    args = filtered
    if reasoning is not None and not _reasoning_applies(args):
        raise SystemExit(
            f"{prog}: --reasoning/--reasoning-file apply only to <session>/<step>, --fix, and --propose"
        )
    json_mode = bool(args) and args[0] in JSON_COMMANDS and "--json" in args[1:]
    if json_mode:
        if json_out:
            raise SystemExit(f"{prog}: --json-out cannot be combined with --json (usage: {prog} --start --json-out PATH)")
        args = [a for a in args if a != "--json"]
        return run_json(lambda: _json_doc(args, prompt_args, prog, sandbox_override, reasoning, auto_yes, headless_flag))
    step_args = [a for a in args if a != "--json"]
    is_plain_ref = len(step_args) == 1 and "/" in step_args[0] and not step_args[0].startswith("-")
    is_fix_ref = (
        len(step_args) == 2 and step_args[0] == "--fix" and "/" in step_args[1] and not step_args[1].startswith("-")
    )
    is_step_ref = is_plain_ref or is_fix_ref
    is_start_out = bool(json_out) and bool(args) and args[0] == "--start" and not (expect_sha or json_stream)
    is_reopen_out = bool(json_out) and bool(args) and args[0] == "--reopen" and not (expect_sha or json_stream)
    if (expect_sha or json_out or json_stream) and not (is_step_ref or is_start_out or is_reopen_out):
        raise SystemExit(
            f"{prog}: --expect-sha256, --json-out, and --json=stream apply only to <session>/<step> "
            f"(--json-out also to --start and --reopen) (usage: {prog} [--headless -y] [--json[=stream]] [--json-out PATH] [--fix] <session>/<step> [--expect-sha256 H])"
        )
    if is_step_ref and "--json" in args:
        step_ref = step_args[-1]
        if prompt_args:
            raise SystemExit(f"{prog}: -p/--prompt cannot be used with {step_ref} --json")
        if json_out:
            raise SystemExit(f"{prog}: --json-out is for interactive runs (use --json for headless results)")
        doc_fn = fix_run_doc if is_fix_ref else step_run_doc
        return _run_with_headless_env(
            lambda: run_json(
                lambda: doc_fn(step_ref, auto_yes, sandbox_override, reasoning, expect_sha),
                start_event={"step": step_ref} if json_stream else None,
            )
        )
    if is_reopen_out:
        if prompt_args:
            _reject_prompt_for("--reopen", f"{prog} --reopen SESSION [-y] [--headless] --json-out PATH")
        return run_reopen_json_out(_parse_reopen_args(args[1:], prog), str(json_out), auto_yes, headless_flag)
    step_opts = {"expect": expect_sha, "json_out": json_out, "strict": json_out is not None} if is_step_ref else None
    if is_start_out:
        step_opts = {"json_out": json_out}
    if headless_flag:
        return _run_with_headless_env(
            lambda: _dispatch_cli(args, prompt_args, prog, auto_yes, sandbox_override, has_start_opt, has_bare_sandbox_flag, headless=headless_flag, reasoning=reasoning, step_opts=step_opts)
        )
    try:
        rc = _dispatch_cli(args, prompt_args, prog, auto_yes, sandbox_override, has_start_opt, has_bare_sandbox_flag, headless=headless_flag, reasoning=reasoning, step_opts=step_opts)
        while (pasted := take_pasted_reply()) is not None:
            rc = cmd_run_reply(pasted[0], reply_text=pasted[1], sandbox_override=sandbox_override)
            _consume_open_info()
    finally:
        alt_screen_release()
    return rc


def _run_with_headless_env(fn) -> int:
    prev = os.environ.get("RUN_BLOCK_HEADLESS")
    os.environ["RUN_BLOCK_HEADLESS"] = "1"
    try:
        return fn()
    finally:
        if prev is None:
            os.environ.pop("RUN_BLOCK_HEADLESS", None)
        else:
            os.environ["RUN_BLOCK_HEADLESS"] = prev


def _dispatch_cli(
    args: list[str],
    prompt_args: list[str],
    prog: str,
    auto_yes: bool,
    sandbox_override: str | None,
    has_start_opt: bool,
    has_bare_sandbox_flag: bool,
    headless: bool = False,
    reasoning: str | None = None,
    step_opts: dict[str, object] | None = None,
) -> int:

    if not args:
        if sandbox_override is not None and not has_start_opt:
            if in_run_block() or has_bare_sandbox_flag or (sys.stdin.isatty() and not prompt_args):
                if prompt_args:
                    _reject_prompt_for("--sandbox", f"{prog} --sandbox [off|strict|nonet] [session]")
                return cmd_sandbox([sandbox_override])
        return cmd_start([], sandbox_override=sandbox_override, prompt=prompt_args)

    if args[0] in ("--propose", "--reject"):
        raise SystemExit(f"{prog}: {args[0]} requires --json")

    if args[0] == "--reopen":
        if prompt_args:
            _reject_prompt_for("--reopen", f"{prog} --reopen SESSION [-y] [--headless] [--json | --json-out PATH]")
        reopen_session = _parse_reopen_args(args[1:], prog)
        try:
            doc = reopen_session_doc(reopen_session, auto_yes, headless)
        except JsonError as exc:
            sys.stderr.write(f"{prog}: {exc.message}\n")
            return exc.rc
        sys.stdout.write(f"{prog}: session {doc['session']} " + ("reopened" if doc["reopened"] else "is not completed") + "\n")
        return 0

    if args[0] in _INSPECTION_COMMANDS and (auto_yes or headless or sandbox_override is not None):
        raise SystemExit(
            f"{prog}: {args[0]} is read-only and does not accept -y/--yes, --headless, or --sandbox"
        )

    if sandbox_override is not None and len(args) == 1 and "/" not in args[0] and not args[0].startswith("-"):
        if prompt_args:
            _reject_prompt_for("--sandbox", f"{prog} --sandbox [off|strict|nonet] [session]")
        return cmd_sandbox([sandbox_override, args[0]])

    if args[0] == "--clean":
        clean_usage = (
            f"{prog} --clean [--keep N | --older-than DAYS | --max-size MB | --all] "
            "[--purge] [--yes] [session...]"
        )
        if prompt_args:
            _reject_prompt_for("--clean", clean_usage)
        if sandbox_override is not None:
            raise SystemExit(f"{prog}: --sandbox cannot be combined with --clean (usage: {clean_usage})")
        return cmd_clean(args[1:], auto_yes=auto_yes)

    if args[0] in ("--list", "-l"):
        list_usage = f"{prog} --list [--archive] [session | --filter TEXT] [--json]"
        if prompt_args:
            _reject_prompt_for(args[0], list_usage)
        list_session, list_query, list_archive = _parse_list_args(args[1:], list_usage)
        return cmd_list(list_session, query=list_query, archive_only=list_archive)

    if args[0] == "--done":
        done_usage = f"{prog} --done [-y] [session] [-m NOTE] [--report-file PATH] [--no-archive] [--json]"
        if prompt_args:
            _reject_prompt_for("--done", done_usage)
        done_session, done_note, done_report, done_no_archive = _parse_done_args(args[1:], done_usage)
        return cmd_done(
            done_session, note=done_note, auto_yes=auto_yes, report=done_report, no_archive=done_no_archive
        )

    if args[0] in ("-i", "--info"):
        info_usage = f"{prog} --info [session[/step]]"
        if prompt_args:
            _reject_prompt_for(args[0], info_usage)
        if len(args) > 2 or (len(args) == 2 and args[1].startswith("-")):
            raise SystemExit(f"{prog}: usage: {info_usage}")
        return cmd_info_view(args[1] if len(args) == 2 else None)

    if args[0] == "--show":
        show_usage = _show_usage(prog)
        if prompt_args:
            _reject_prompt_for("--show", show_usage)
        show_ref, show_part, show_only, show_transport = _parse_show_args(args[1:], show_usage)
        return cmd_show(show_ref, part=show_part, only=show_only, transport=show_transport)

    if args[0] == "--retry":
        if prompt_args:
            _reject_prompt_for("--retry", f"{prog} --retry [-y] [session[/step]]")
        if len(args) > 2 or any(x.startswith("-") for x in args[1:]):
            raise SystemExit(f"{prog}: usage: {prog} --retry [-y] [session[/step]]")
        return cmd_retry(
            args[1] if len(args) == 2 else None, auto_yes=auto_yes, sandbox_override=sandbox_override
        )

    if args[0] == "--update":
        update_usage = f"{prog} --update [--check | --force]"
        if prompt_args:
            _reject_prompt_for("--update", update_usage)
        check_only = "--check" in args[1:]
        force = "--force" in args[1:]
        rest = [a for a in args[1:] if a not in ("--check", "--force")]
        if rest or (check_only and force):
            raise SystemExit(f"{prog}: usage: {update_usage}")
        if check_only:
            return cmd_check_update()
        return cmd_update(force=force)

    if args[0] == "--uninstall":
        if prompt_args:
            _reject_prompt_for("--uninstall", f"{prog} --uninstall [--purge]")
        purge = "--purge" in args[1:]
        rest = [a for a in args[1:] if a != "--purge"]
        if rest:
            raise SystemExit(f"{prog}: usage: {prog} --uninstall [--purge]")
        return cmd_uninstall(purge=purge)

    if args[0] == "--start":
        start_out = (step_opts or {}).get("json_out")
        if start_out:
            return run_start_json_out(
                args[1:], sandbox_override, prompt_args, str(start_out), render_start_session_card
            )
        return cmd_start(args[1:], sandbox_override=sandbox_override, prompt=prompt_args)

    if args[0] in ("-r", "--run", "-c", "--clipboard") or args[0].startswith("--run="):
        run_usage = f"{prog} --run [-c] [-y] [session]"
        if prompt_args:
            _reject_prompt_for(args[0].split("=", 1)[0], run_usage)
        has_run = False
        from_clipboard = False
        run_session: str | None = None
        for tok in args:
            if tok in ("-r", "--run"):
                has_run = True
            elif tok.startswith("--run="):
                has_run = True
                val = tok.split("=", 1)[1]
                if not val or run_session is not None:
                    raise SystemExit(f"{prog}: usage: {run_usage}")
                run_session = val
            elif tok in ("-c", "--clipboard"):
                from_clipboard = True
            elif tok.startswith("-") or run_session is not None:
                raise SystemExit(f"{prog}: usage: {run_usage}")
            else:
                run_session = tok
        if not has_run:
            raise SystemExit(f"{prog}: -c/--clipboard requires -r/--run (usage: {run_usage})")
        return cmd_run_reply(
            run_session,
            auto_yes=auto_yes,
            sandbox_override=sandbox_override,
            from_clipboard=from_clipboard,
        )

    if args[0] == "--fix":
        if prompt_args:
            _reject_prompt_for("--fix", f"{prog} --fix [-y] <session>/<target>")
        if len(args) != 2 or args[1].startswith("-"):
            raise SystemExit(f"{prog}: usage: {prog} --fix [-y] <session>/<target>")
        fix_opts = step_opts or {}
        fix_strict = bool(fix_opts.get("strict"))
        fix_expect = fix_opts.get("expect")
        fix_json_out = fix_opts.get("json_out")

        def _run_fix() -> int:
            return cmd_fix(
                args[1], read_step_stdin(args[1], strict=fix_strict), auto_yes=auto_yes,
                sandbox_override=sandbox_override, reasoning=reasoning, cli_source=True,
                strict=fix_strict, expect_sha256=str(fix_expect) if fix_expect else None,
            )

        if fix_expect or fix_json_out:
            return run_step_json_out(args[1], str(fix_json_out) if fix_json_out else None, _run_fix)
        return _run_fix()

    if args[0] in ("--session", "--force", "--confirm") or args[0].startswith("--session="):
        return cmd_start(args, sandbox_override=sandbox_override, prompt=prompt_args)

    if prompt_args:
        if len(args) == 1 and "/" in args[0] and not args[0].startswith("-"):
            _reject_prompt_for(args[0], f"{prog} [-y] <session>/<step>")
        return cmd_start(args, sandbox_override=sandbox_override, prompt=prompt_args)

    if len(args) != 1 or args[0].startswith("-"):
        raise SystemExit(
            f"{prog}: usage: {prog} [-y] <session>/<step> (or pipe bundle to '{prog}' to start a session; see --help)"
        )
    opts = step_opts or {}
    strict = bool(opts.get("strict"))
    expect = opts.get("expect")
    json_out = opts.get("json_out")

    def _run_step() -> int:
        return cmd_normal(
            args[0], read_step_stdin(args[0], strict=strict), auto_yes=auto_yes,
            sandbox_override=sandbox_override, reasoning=reasoning,
            cli_source=True, strict=strict, expect_sha256=str(expect) if expect else None,
        )

    if expect or json_out:
        return run_step_json_out(args[0], str(json_out) if json_out else None, _run_step)
    return _run_step()


if __name__ == "__main__":
    raise SystemExit(main())
