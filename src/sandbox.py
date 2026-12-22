# --- Secret scanning, child environment scrubbing, and OS sandbox builder ---
CREDENTIAL_PATH_PATTERN = r"\.ssh/id_[A-Za-z0-9_]+(?!\.pub)\b|\.netrc\b|\.aws/credentials\b"
CREDENTIAL_PATH_RE = re.compile(CREDENTIAL_PATH_PATTERN)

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
