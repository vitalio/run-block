CHILD_PAGER_ENV_VARS = (
    "PAGER",
    "GIT_PAGER",
    "GH_PAGER",
    "MANPAGER",
    "SYSTEMD_PAGER",
    "BAT_PAGER",
    "AWS_PAGER",
    "PSQL_PAGER",
    "DELTA_PAGER",
)
_PAGER_PASSTHROUGH_VALUES = ("0", "false", "no", "off", "inherit", "keep", "passthrough")


def prog_name() -> str:
    raw = Path(sys.argv[0]).name if sys.argv and sys.argv[0] else "run"
    if raw.lower().endswith(".py") and len(raw) > 3:
        raw = raw[:-3]
    if not raw or raw.startswith("-"):
        return "run"
    return raw


def _state_parent_dir() -> Path:
    xdg_state = os.environ.get("XDG_STATE_HOME", "").strip()
    if xdg_state:
        return Path(xdg_state).expanduser()
    return Path.home() / ".local" / "state"


def _os_default_base_dir(prog: str | None = None) -> Path:
    _ = prog
    return _state_parent_dir() / "run-block"


CONFIG_DIR_NAME = "run-block"
CONFIG_FILE_NAME = "config.json"
PROJECT_CONFIG_FILE_NAME = ".run-block.json"

SCRUBBED_ENV_VARS = frozenset({
    "ANTHROPIC_API_KEY",
    "OPENAI_API_KEY",
    "GEMINI_API_KEY",
    "OPENROUTER_API_KEY",
    "DEEPSEEK_API_KEY",
    "RUN_BLOCK_API_KEY",
    "AWS_ACCESS_KEY_ID",
    "AWS_SECRET_ACCESS_KEY",
    "AWS_SESSION_TOKEN",
})
_FALSY_TOKENS = ("0", "false", "no", "off")
_SECRET_CONFIG_KEY_RE = re.compile(r"(?:^|_)(?:api_key|api_key_cmd|secret|password|token|credentials?)$", re.I)


def _norm_text(raw: str) -> str | None:
    return raw.strip()


def _norm_lower(raw: str) -> str | None:
    return raw.strip().lower()


def _norm_path(raw: str) -> str | None:
    return str(Path(raw.strip()).expanduser())


def _norm_path_or_empty(raw: str) -> str | None:
    return _norm_path(raw) if raw.strip() else ""


def _norm_bool(raw: str) -> str | None:
    return "false" if raw.strip().lower() in _FALSY_TOKENS else "true"


def _norm_pager(raw: str) -> str | None:
    val = raw.strip()
    return "" if val.lower() in _PAGER_PASSTHROUGH_VALUES else val


def _norm_sandbox(raw: str) -> str | None:
    return normalize_sandbox_mode(raw.strip())


def _norm_fix_attempts(raw: str) -> str | None:
    try:
        return str(max(1, int(raw.strip())))
    except ValueError:
        return None


def _norm_nonneg_int(raw: str) -> str | None:
    try:
        val = int(raw.strip())
    except ValueError:
        return None
    return str(val) if val >= 0 else None


def _norm_nonneg_float(raw: str) -> str | None:
    try:
        val = float(raw.strip())
    except ValueError:
        return None
    return str(val) if val >= 0 else None


def _norm_pos_int(raw: str) -> str | None:
    try:
        val = int(raw.strip())
    except ValueError:
        return None
    return str(val) if val >= 1 else None


def _norm_handoff(raw: str) -> str | None:
    val = raw.strip().lower()
    return val if val in ("clipboard", "tool") else None


def _norm_auto_start(raw: str) -> str | None:
    val = raw.strip().lower()
    return val if val in ("off", "clean") else None


def _norm_on_off(raw: str) -> str | None:
    val = raw.strip().lower()
    return val if val in ("off", "on") else None


def _norm_step_toggle(raw: str) -> str | None:
    val = raw.strip().lower()
    if val == "inherit":
        return "off"
    return val if val in ("off", "on") else None


def _norm_card_frame(raw: str) -> str | None:
    val = raw.strip().lower()
    return val if val in ("open", "full") else None


# Categories whose findings can never be auto-allowed.
AUTO_CONFIRM_NEVER_CATEGORIES = frozenset({"unicode-spoof"})


def _norm_auto_allow(raw: str) -> str | None:
    names: list[str] = []
    for name in re.split(r"[,\s]+", raw.strip().lower()):
        if name in AUTO_CONFIRM_NEVER_CATEGORIES:
            return None
        if name and name not in names:
            names.append(name)
    return ",".join(names)


# key -> (environment variable, default, normalizer, empty env value counts as set)
_SETTING_SPECS: dict[str, tuple] = {
    "base_dir": ("RUN_BLOCK_DIR", None, _norm_path, False),
    "work_dir": ("RUN_BLOCK_CWD", "auto", _norm_text, False),
    "clipboard": ("RUN_BLOCK_CLIPBOARD", "prompt", _norm_lower, False),
    "handoff": ("RUN_BLOCK_HANDOFF", "clipboard", _norm_handoff, False),
    "token_stats": ("RUN_BLOCK_TOKEN_STATS", "true", _norm_bool, False),
    "progress": ("RUN_BLOCK_PROGRESS", "true", _norm_bool, False),
    "pager": ("RUN_BLOCK_PAGER", "cat", _norm_pager, False),
    "shell": ("RUN_BLOCK_SHELL", "bash", _norm_text, False),
    "editor": ("RUN_BLOCK_EDITOR", "auto", _norm_text, False),
    "mouse": ("RUN_BLOCK_MOUSE", "on", _norm_on_off, False),
    "card_frame": ("RUN_BLOCK_CARD_FRAME", "open", _norm_card_frame, False),
    "safety_disable": ("RUN_BLOCK_SAFETY_DISABLE", "", _norm_text, True),
    "safety_rules": ("RUN_BLOCK_SAFETY_RULES", "", _norm_text, True),
    "sandbox": ("RUN_BLOCK_SANDBOX", "off", _norm_sandbox, False),
    "approve_cmd": ("RUN_BLOCK_APPROVE_CMD", "", _norm_text, False),
    "max_fix_attempts": ("RUN_BLOCK_MAX_FIX_ATTEMPTS", "2", _norm_fix_attempts, False),
    "max_state_mb": ("RUN_BLOCK_MAX_STATE_MB", "100", _norm_nonneg_float, False),
    "auto_archive": ("RUN_BLOCK_AUTO_ARCHIVE", "true", _norm_bool, False),
    "auto_append": ("RUN_BLOCK_AUTO_APPEND", "false", _norm_bool, False),
    "bundle_max_tokens": ("RUN_BLOCK_BUNDLE_MAX_TOKENS", "100000", _norm_nonneg_int, False),
    "fragment_max_tokens": ("RUN_BLOCK_FRAGMENT_MAX_TOKENS", "20000", _norm_nonneg_int, False),
    "update_url": ("RUN_BLOCK_UPDATE_URL", DEFAULT_UPDATE_URL, _norm_text, False),
    "large_output_bytes": ("RUN_BLOCK_LARGE_OUTPUT_BYTES", "100000", _norm_pos_int, False),
    "auto_confirm_start": ("RUN_BLOCK_AUTO_CONFIRM_START", "off", _norm_auto_start, False),
    "auto_confirm_reopen": ("RUN_BLOCK_AUTO_CONFIRM_REOPEN", "off", _norm_on_off, False),
    "auto_confirm_allow": ("RUN_BLOCK_AUTO_CONFIRM_ALLOW", "", _norm_auto_allow, True),
    "auto_confirm_end_bytes": ("RUN_BLOCK_AUTO_CONFIRM_END_BYTES", "0", _norm_nonneg_int, False),
    "auto_confirm_hold_file": ("RUN_BLOCK_AUTO_CONFIRM_HOLD_FILE", "", _norm_path_or_empty, False),
    "interrupt_grace_ms": ("RUN_BLOCK_INTERRUPT_GRACE_MS", "3000", _norm_nonneg_int, False),
    "step_editor": ("RUN_BLOCK_STEP_EDITOR", "on", _norm_step_toggle, False),
    "step_prompts": ("RUN_BLOCK_STEP_PROMPTS", "on", _norm_step_toggle, False),
}
SETTING_KEYS = tuple(_SETTING_SPECS)
# Repository-local .run-block.json may only tune non-privileged behavior: no hooks,
# commands, safety switches, sandbox, paths, or update source.
PROJECT_SETTING_ALLOWLIST = frozenset({
    "clipboard",
    "token_stats",
    "progress",
    "pager",
    "max_fix_attempts",
    "max_state_mb",
    "auto_archive",
    "auto_append",
    "bundle_max_tokens",
    "fragment_max_tokens",
    "large_output_bytes",
})
PROJECT_CONFIG_ALLOWLIST = PROJECT_SETTING_ALLOWLIST

_CONFIG_JSON_CACHE: dict[str, tuple[tuple[int, int, int], dict[str, object]]] = {}
_PROJECT_ROOT_CACHE: dict[tuple[str, str], Path] = {}


def _config_home() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME", "").strip()
    return Path(xdg).expanduser() if xdg else Path.home() / ".config"


def config_file_path() -> Path:
    """Returns RUN_BLOCK_CONFIG, else run-block/config.json."""
    override = os.environ.get("RUN_BLOCK_CONFIG", "").strip()
    if override:
        return Path(override).expanduser()
    return _config_home() / CONFIG_DIR_NAME / CONFIG_FILE_NAME


def project_config_path() -> Path | None:
    raw_cwd = os.environ.get("RUN_BLOCK_CWD", "").strip()
    try:
        cwd = Path.cwd()
    except OSError:
        return None
    cache_key = (str(cwd), raw_cwd)
    root = _PROJECT_ROOT_CACHE.get(cache_key)
    if root is None:
        mode = raw_cwd.lower()
        if raw_cwd and mode not in ("auto", "cwd"):
            root = Path(raw_cwd).expanduser()
        elif mode == "cwd":
            root = cwd
        else:
            root = _git_toplevel_or_cwd()
        _PROJECT_ROOT_CACHE[cache_key] = root
    return root / PROJECT_CONFIG_FILE_NAME


def _load_json_object(path: Path | None) -> dict[str, object]:
    if path is None or not path.is_file():
        return {}
    try:
        st = path.stat()
    except OSError:
        return {}
    sig = (st.st_ino, st.st_mtime_ns, st.st_size)
    cached = _CONFIG_JSON_CACHE.get(str(path))
    if cached is not None and cached[0] == sig:
        return cached[1]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"{prog_name()}: invalid config file {path}: {exc}") from None
    if not isinstance(data, dict):
        raise SystemExit(f"{prog_name()}: invalid config file {path}: expected a JSON object")
    _CONFIG_JSON_CACHE[str(path)] = (sig, data)
    return data


def user_config() -> dict[str, object]:
    return _load_json_object(config_file_path())


def _raw_project_config() -> dict[str, object]:
    return _load_json_object(project_config_path())


def project_config() -> dict[str, object]:
    """Returns .run-block.json restricted to PROJECT_CONFIG_ALLOWLIST."""
    return {k: v for k, v in _raw_project_config().items() if k in PROJECT_CONFIG_ALLOWLIST}


def project_config_ignored_keys() -> list[str]:
    return sorted(k for k in _raw_project_config() if k not in PROJECT_CONFIG_ALLOWLIST)


def _config_layers(key: str) -> list[tuple[str, dict[str, object]]]:
    layers: list[tuple[str, dict[str, object]]] = []
    if key in PROJECT_CONFIG_ALLOWLIST:
        layers.append(("project", project_config()))
    layers.append(("config", user_config()))
    return layers


def _config_scalar(value: object) -> str | None:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str):
        return value
    return None


CHILD_EDITOR_ENV_DEFAULTS = (
    ("GIT_EDITOR", "true"),
    ("GIT_SEQUENCE_EDITOR", "true"),
    ("EDITOR", "false"),
    ("VISUAL", "false"),
)
CHILD_PROMPT_ENV_DEFAULTS = (
    ("GIT_TERMINAL_PROMPT", "0"),
    ("DEBIAN_FRONTEND", "noninteractive"),
    ("PIP_NO_INPUT", "1"),
)
CHILD_SSH_COMMAND_DEFAULT = "ssh -o BatchMode=yes"


def step_env_defaults(env: dict[str, str]) -> dict[str, str]:
    """Non-interactive editor and prompt defaults for a child step (ADR 0007).

    Editor variables override the parent; prompt variables apply only when the
    operator has not exported them, and the SSH default only when neither
    GIT_SSH_COMMAND nor GIT_SSH is set.
    """
    out: dict[str, str] = {}
    if get_setting("step_editor")[0] != "off":
        out.update(CHILD_EDITOR_ENV_DEFAULTS)
    if get_setting("step_prompts")[0] != "off":
        for key, val in CHILD_PROMPT_ENV_DEFAULTS:
            if key not in env:
                out[key] = val
        if "GIT_SSH_COMMAND" not in env and "GIT_SSH" not in env:
            out["GIT_SSH_COMMAND"] = CHILD_SSH_COMMAND_DEFAULT
    return out


def get_setting(key: str, prog: str | None = None) -> tuple[str, str]:
    """Returns (value, source) resolved as env > project (.run-block.json) > config (config.json) > default."""
    spec = _SETTING_SPECS.get(key)
    if spec is None:
        raise KeyError(f"unknown setting: {key}")
    env_name, default, normalize, keep_empty = spec
    if key == "clipboard" and (
        os.environ.get("RUN_BLOCK_NO_CLIPBOARD") == "1" or os.environ.get("RUN_BLOCK_HEADLESS") == "1"
    ):
        return "never", "env"
    raw_env = os.environ.get(env_name)
    if raw_env is not None and (keep_empty or raw_env.strip()):
        val = normalize(raw_env)
        if val is not None:
            return val, "env"
    for source, data in _config_layers(key):
        raw_cfg = _config_scalar(data.get(key))
        if raw_cfg is not None and (keep_empty or raw_cfg.strip()):
            val = normalize(raw_cfg)
            if val is not None:
                return val, source
    if key == "base_dir":
        return str(_os_default_base_dir(prog)), "default"
    return str(default), "default"


def effective_settings() -> list[tuple[str, str, str]]:
    return [(key, *get_setting(key)) for key in SETTING_KEYS]


def redact_config_value(key: str, value: object) -> object:
    if value not in (None, "") and _SECRET_CONFIG_KEY_RE.search(key):
        return "<redacted>"
    return value


def _config_key_path(key: str) -> str:
    name = key.strip()
    if name not in _SETTING_SPECS:
        raise ValueError(f"unknown config key: {key} (expected one of the settings listed by --config)")
    return name


def get_config_value(key: str) -> tuple[object, str]:
    return get_setting(_config_key_path(key))


def _parse_config_value(raw: str) -> object:
    text = raw.strip()
    if text in ("true", "false", "null") or re.fullmatch(r"-?\d+(?:\.\d+)?", text):
        return json.loads(text)
    return raw


def write_user_config(data: dict[str, object]) -> Path:
    path = config_file_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    tmp = path.with_name(f".{path.name}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(payload)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
    _CONFIG_JSON_CACHE.pop(str(path), None)
    return path


def set_config_value(key: str, raw_value: str) -> Path:
    """Sets (or with an empty/null value removes) a key in the user config.json (mode 0600)."""
    name = _config_key_path(key)
    value = _parse_config_value(raw_value) if raw_value.strip() else None
    if value is not None:
        scalar = _config_scalar(value)
        if scalar is None or _SETTING_SPECS[name][2](scalar) is None:
            raise ValueError(f"invalid value for {key}: {raw_value!r}")
    data = json.loads(json.dumps(user_config()))
    if value is None:
        data.pop(name, None)
    else:
        data[name] = value
    return write_user_config(data)


def default_base_dir(prog: str | None = None) -> Path:
    val, _ = get_setting("base_dir", prog=prog)
    return Path(val)


HELP_MAX_COLS = 100
HELP_MAX_LABEL_COL = 38


def _help_section(title: str, rows: tuple, fmt: dict, col: int) -> list[str]:
    labels = [label.format(**fmt) for label, _ in rows]
    width = HELP_MAX_COLS - col
    lines = [title]
    for label, (_, desc) in zip(labels, rows):
        wrapped = textwrap.wrap(desc.format(**fmt), width=width, break_long_words=True, break_on_hyphens=False) or [""]
        head = "  " + label
        head_w = display_width(head)
        if head_w + 2 <= col:
            lines.append((head + " " * (col - head_w) + wrapped[0]).rstrip())
            rest = wrapped[1:]
        else:
            lines.append(head)
            rest = wrapped
        lines.extend(" " * col + w for w in rest)
    return lines


def usage_text() -> str:
    prog = prog_name()
    fmt = {"prog": prog, "base_dir": default_base_dir(prog)}
    sections = (*HELP_COMMAND_SECTIONS, ("Options:", HELP_OPTIONS), ("Environment:", HELP_ENV))
    all_labels = [label.format(**fmt) for _, rows in sections for label, _ in rows]
    col = min(max(display_width(x) for x in all_labels) + 4, HELP_MAX_LABEL_COL)
    out = ["Usage:"] + ["  " + s.format(**fmt) for s in HELP_USAGE]
    for title, rows in sections:
        out += ["", *_help_section(title, rows, fmt, col)]
    return "\n".join(out) + "\n"


def _git_toplevel() -> Path | None:
    try:
        r = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=2,
            check=False,
        )
        if r.returncode == 0 and r.stdout.strip():
            top = Path(r.stdout.strip())
            if top.is_dir():
                return top.resolve()
    except Exception:
        pass
    return None


PROJECT_ROOT_MARKERS = (".context.bundle", "AGENTS.md")


def _git_toplevel_or_cwd() -> Path:
    cwd = Path.cwd().resolve()
    top = _git_toplevel()
    if top is not None:
        if cwd == top or top in cwd.parents:
            cur = cwd
            while True:
                if any((cur / marker).is_file() for marker in PROJECT_ROOT_MARKERS):
                    return cur
                if cur == top or cur.parent == cur:
                    break
                cur = cur.parent
        return top
    return cwd


def large_output_bytes() -> int:
    """Outbound payload size above which copying needs confirmation (large_output_bytes)."""
    return int(get_setting("large_output_bytes")[0])


def auto_confirm_held() -> bool:
    """True while the auto_confirm_hold_file exists; checked at every auto-confirm decision."""
    path = get_setting("auto_confirm_hold_file")[0]
    return bool(path) and os.path.exists(path)


def auto_confirm_start() -> bool:
    """Whether START STEP without blocking findings starts without Enter (auto_confirm_start=clean)."""
    return get_setting("auto_confirm_start")[0] == "clean" and not auto_confirm_held()


def auto_confirm_reopen() -> bool:
    """Whether a step run on a completed session reopens it without asking (auto_confirm_reopen=on)."""
    return get_setting("auto_confirm_reopen")[0] == "on" and not auto_confirm_held()


def mouse_enabled() -> bool:
    """Whether fullscreen views track clicks and the wheel (mouse=on) instead of Alternate Scroll (off)."""
    return get_setting("mouse")[0] == "on"


def card_frame_full() -> bool:
    """Whether inline cards are enclosed on all four sides (card_frame=full) instead of open-right."""
    return get_setting("card_frame")[0] == "full"


def auto_confirm_allow() -> frozenset:
    """Risk categories whose findings no longer require an explicit y (auto_confirm_allow)."""
    if auto_confirm_held():
        return frozenset()
    names = get_setting("auto_confirm_allow")[0].split(",")
    return frozenset(n for n in names if n) - AUTO_CONFIRM_NEVER_CATEGORIES


def auto_confirm_end_bytes() -> int:
    """END STEP payload size auto-confirmed for handoff: min(auto_confirm_end_bytes, large_output_bytes); 0 = off."""
    limit = int(get_setting("auto_confirm_end_bytes")[0])
    if auto_confirm_held():
        return 0
    return min(limit, large_output_bytes()) if limit > 0 else 0


def interrupt_grace_s() -> float:
    """Seconds between SIGINT, SIGTERM and SIGKILL of an interrupted step group; 0 = SIGKILL at once."""
    return int(get_setting("interrupt_grace_ms")[0]) / 1000.0


def clipboard_mode() -> str:
    val, _ = get_setting("clipboard")
    if val in ("never", "off", "0", "false", "no"):
        return "never"
    if val in ("auto", "always"):
        return "auto"
    return "prompt"


def handoff_tool() -> bool:
    """True when outbound payloads go to a model through a tool bridge instead of the system clipboard."""
    return get_setting("handoff")[0] == "tool"


def no_clipboard() -> bool:
    return clipboard_mode() == "never"


def auto_archive_enabled() -> bool:
    """Whether completed sessions are automatically archived into <base_dir>/archive/."""
    return get_setting("auto_archive")[0] == "true"


def auto_append_enabled() -> bool:
    """Whether a block whose step label already exists is appended as the next free step without asking."""
    return get_setting("auto_append")[0] == "true"
