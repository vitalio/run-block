def _step_dir(sdir: Path, step: str) -> Path:
    return sdir / step


def _find_step_script(sdir: Path, step: str) -> Path:
    return _step_dir(sdir, step) / "block.sh"


def _orig_backup_path(script_path: Path) -> Path:
    ext = script_path.suffix or ".sh"
    return script_path.with_name(f"block.orig{ext}")


def _orig_file_backup_path(target_path: Path) -> Path:
    return target_path.with_name(f"{target_path.name}.orig")


ARCHIVE_DIR_NAME = "archive"
ARCHIVE_SUFFIX = ".tar.gz"


def is_valid_session_name(name: str) -> bool:
    return (
        bool(re.fullmatch(r"[A-Za-z0-9._-]+", name))
        and not name.startswith(".")
        and name != ARCHIVE_DIR_NAME
    )


def archive_dir(base: Path) -> Path:
    return base / ARCHIVE_DIR_NAME


def session_archive_path(base: Path, session: str) -> Path:
    return archive_dir(base) / f"{session}{ARCHIVE_SUFFIX}"


def session_exists(base: Path, session: str) -> bool:
    return is_valid_session_name(session) and (
        (base / session).is_dir() or session_archive_path(base, session).is_file()
    )


def iter_active_session_dirs(base: Path) -> list[Path]:
    try:
        return [
            p
            for p in base.iterdir()
            if p.is_dir() and not p.name.startswith(".") and p.name != ARCHIVE_DIR_NAME
        ]
    except OSError:
        return []


def iter_session_archives(base: Path) -> list[tuple[str, Path]]:
    adir = archive_dir(base)
    if not adir.is_dir():
        return []
    items: list[tuple[str, Path]] = []
    try:
        for p in adir.iterdir():
            if p.is_file() and not p.name.startswith(".") and p.name.endswith(ARCHIVE_SUFFIX):
                name = p.name[: -len(ARCHIVE_SUFFIX)]
                if is_valid_session_name(name):
                    items.append((name, p))
    except OSError:
        return []
    return sorted(items, key=lambda item: item[0])


def _session_mtime(sdir: Path) -> float:
    latest = 0.0
    try:
        latest = sdir.stat().st_mtime
        for p in sdir.iterdir():
            try:
                latest = max(latest, p.stat().st_mtime)
            except OSError:
                pass
    except OSError:
        pass
    return latest


def _next_free_step_from_names(step_names: list[str], min_step: int = 1) -> int:
    used: set[int] = set()
    for name in step_names:
        m = re.fullmatch(r"(\d+)(?:_\d+)?", name)
        if m:
            used.add(int(m.group(1)))
    candidate = max(min_step, (max(used) + 1) if used else 1)
    while candidate in used:
        candidate += 1
    return candidate


def _add_path_to_tar(tf: tarfile.TarFile, path: Path, arcname: str) -> None:
    if path.is_symlink():
        return
    if path.is_dir():
        ti = tf.gettarinfo(str(path), arcname=arcname)
        ti.mode = 0o700
        tf.addfile(ti)
    elif path.is_file():
        ti = tf.gettarinfo(str(path), arcname=arcname)
        ti.mode = 0o600
        with path.open("rb") as f_in:
            tf.addfile(ti, f_in)


def archive_session(sdir: Path) -> Path:
    """Pack <base_dir>/<session> into <base_dir>/archive/<session>.tar.gz and remove the unpacked directory."""
    name = sdir.name
    if not sdir.is_dir() or not is_valid_session_name(name):
        raise ValueError(f"cannot archive invalid session directory: {sdir}")
    mtime = _session_mtime(sdir)
    adir = archive_dir(sdir.parent)
    adir.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, tmp_str = tempfile.mkstemp(prefix=f".{name}.", suffix=".tar.gz.tmp", dir=str(adir))
    tmp_path = Path(tmp_str)
    added: set[Path] = set()

    def _emit(tf: tarfile.TarFile, p: Path) -> None:
        if p in added or p.is_symlink():
            return
        if p != sdir:
            rel = p.relative_to(sdir)
            if rel.parts and rel.parts[0].startswith(".pending-"):
                return
            if p.parent not in added:
                _emit(tf, p.parent)
            arc = f"{name}/{rel.as_posix()}"
        else:
            arc = name
        added.add(p)
        _add_path_to_tar(tf, p, arc)

    try:
        with os.fdopen(fd, "wb") as raw_f, tarfile.open(fileobj=raw_f, mode="w:gz") as tf:
            _emit(tf, sdir)
            if (sdir / "meta.json").is_file():
                _emit(tf, sdir / "meta.json")
            for step_d in _iter_session_steps(sdir):
                _emit(tf, step_d)
                if (step_d / "meta.json").is_file():
                    _emit(tf, step_d / "meta.json")
                if (step_d / "block.sh").is_file():
                    _emit(tf, step_d / "block.sh")
            if (sdir / "0").is_file():
                _emit(tf, sdir / "0")
            for p in sorted(sdir.rglob("*")):
                _emit(tf, p)
        os.chmod(tmp_path, 0o600)
        if mtime > 0:
            os.utime(tmp_path, (mtime, mtime))
        dest = session_archive_path(sdir.parent, name)
        os.replace(tmp_path, dest)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise
    shutil.rmtree(sdir)
    return dest


def maybe_auto_archive_session(sdir: Path | None) -> Path | None:
    if (
        sdir is None
        or not sdir.is_dir()
        or not is_valid_session_name(sdir.name)
        or in_run_block()
        or not auto_archive_enabled()
        or not is_session_completed(sdir)
    ):
        return None
    return archive_session(sdir)


def _normalize_archive_member_parts(raw_name: str, session: str) -> list[str]:
    norm = raw_name.strip("/")
    while norm.startswith("./"):
        norm = norm[2:].strip("/")
    if not norm or raw_name.lstrip().startswith("/"):
        raise ValueError(f"invalid archive member path {raw_name!r}")
    parts = norm.split("/")
    if any(not part or part in (".", "..") for part in parts) or parts[0] != session:
        raise ValueError(f"unexpected archive member path {raw_name!r}")
    return parts[1:]


def restore_archived_session(base: Path, session: str) -> Path | None:
    """Unpack <base_dir>/archive/<session>.tar.gz into <base_dir>/<session> when not already active."""
    if not is_valid_session_name(session):
        return None
    sdir = base / session
    if sdir.is_dir():
        return sdir
    arch_path = session_archive_path(base, session)
    if not arch_path.is_file():
        return None
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    stage_root = Path(tempfile.mkdtemp(prefix=f".restore-{session}-", dir=str(base)))
    staged_sdir = stage_root / session
    staged_sdir.mkdir(mode=0o700, parents=True, exist_ok=True)
    dir_mtimes: list[tuple[Path, float]] = []
    try:
        with tarfile.open(arch_path, "r:gz") as tf:
            while (member := tf.next()) is not None:
                rel_parts = _normalize_archive_member_parts(member.name, session)
                if not (member.isdir() or member.isfile()):
                    raise ValueError(f"unsupported archive member type in {member.name!r}")
                dest = staged_sdir.joinpath(*rel_parts) if rel_parts else staged_sdir
                if dest != staged_sdir and staged_sdir not in dest.parents:
                    raise ValueError(f"archive member escapes session root: {member.name!r}")
                if member.isdir():
                    dest.mkdir(mode=0o700, parents=True, exist_ok=True)
                    if member.mtime:
                        dir_mtimes.append((dest, float(member.mtime)))
                else:
                    dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                    src_f = tf.extractfile(member)
                    if src_f is None:
                        continue
                    with src_f:
                        fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                        with os.fdopen(fd, "wb") as f_out:
                            shutil.copyfileobj(src_f, f_out)
                    if member.mtime:
                        mt = float(member.mtime)
                        os.utime(dest, (mt, mt))
        for dpath, mt in sorted(dir_mtimes, key=lambda item: len(item[0].parts), reverse=True):
            with contextlib.suppress(OSError):
                os.utime(dpath, (mt, mt))
        os.replace(staged_sdir, sdir)
    except (OSError, tarfile.TarError, ValueError) as exc:
        raise SystemExit(f"{prog_name()}: failed to restore archived session {session!r} ({arch_path}): {exc}") from None
    finally:
        shutil.rmtree(stage_root, ignore_errors=True)
    arch_path.unlink(missing_ok=True)
    with contextlib.suppress(OSError):
        arch_path.parent.rmdir()
    return sdir


def _read_archived_meta(arch_path: Path, session: str) -> dict[str, object]:
    try:
        with tarfile.open(arch_path, "r:gz") as tf:
            while (member := tf.next()) is not None:
                try:
                    rel = _normalize_archive_member_parts(member.name, session)
                except ValueError:
                    continue
                if rel == ["meta.json"] and member.isfile():
                    src_f = tf.extractfile(member)
                    if src_f is None:
                        return {}
                    with src_f:
                        data = json.loads(src_f.read().decode("utf-8", errors="replace"))
                    return data if isinstance(data, dict) else {}
    except (OSError, tarfile.TarError, ValueError):
        return {}
    return {}


def _read_archived_bundle_head(
    arch_path: Path,
    session: str,
    *,
    hint_range: tuple[int, int] | None = None,
) -> tuple[bool, list[str]]:
    try:
        with tarfile.open(arch_path, "r:gz") as tf:
            while (member := tf.next()) is not None:
                try:
                    rel = _normalize_archive_member_parts(member.name, session)
                except ValueError:
                    continue
                if rel == ["0"] and member.isfile():
                    src_f = tf.extractfile(member)
                    if src_f is None:
                        return True, []
                    with src_f:
                        lines = _stream_bundle_header_lines(
                            (raw.decode("utf-8", errors="replace") for raw in src_f),
                            expected_session=session,
                            hint_range=hint_range,
                        )
                        return True, lines
    except (OSError, tarfile.TarError, ValueError):
        pass
    return False, []


def _session_has_bundle(session_dir: Path | None) -> bool:
    if session_dir is None:
        return False
    if (session_dir / "0").is_file():
        return True
    if not session_dir.exists() and is_valid_session_name(session_dir.name):
        arch_path = session_archive_path(session_dir.parent, session_dir.name)
        if arch_path.is_file():
            return _read_archived_bundle_head(arch_path, session_dir.name)[0]
    return False


_STEP_DIR_RE = re.compile(r"\d+(?:_\d+)?")
_STEP_ARTIFACTS = ("block.sh", "fix.py", "out", "error", "aborted", "meta.json")
STEP_OUTCOMES = ("ok", "failed", "interrupted", "syntax-error", "not-run", "aborted", "saved", "proposed")


def _iter_session_steps(sdir: Path) -> list[Path]:
    if not sdir.is_dir():
        return []
    steps = [
        d
        for d in sdir.iterdir()
        if d.is_dir()
        and _STEP_DIR_RE.fullmatch(d.name)
        and any((d / name).exists() for name in _STEP_ARTIFACTS)
    ]
    return sorted(steps, key=lambda d: _step_sort_key(d.name))


def _iter_session_scripts(sdir: Path) -> list[Path]:
    scripts: list[Path] = []
    for d in _iter_session_steps(sdir):
        p = d / "block.sh"
        if p.is_file():
            scripts.append(p)
    return scripts


SESSION_CANCELLED_MARKER = "cancelled"


def mark_session_cancelled(sdir: Path) -> None:
    """Create the session-level ``cancelled`` marker (the session directory is kept)."""
    (sdir / SESSION_CANCELLED_MARKER).touch(mode=0o600)


def is_session_cancelled(sdir: Path | None) -> bool:
    return sdir is not None and (sdir / SESSION_CANCELLED_MARKER).is_file()


def get_session_state(sdir: Path) -> str:
    if is_session_cancelled(sdir):
        return "cancelled"
    if is_session_completed(sdir):
        return "done"
    if _iter_session_steps(sdir):
        return "active"
    if (sdir / "0").is_file():
        return "bundle-only"
    return "empty"


BUNDLE_HEADER_RE = re.compile(r"^([A-Za-z][A-Za-z0-9-]*(?:\s+[A-Za-z0-9-]+)?):\s*(.*)$")
SESSION_SECTION_RE = re.compile(r"^={5,}\s*session\s*={5,}$", re.IGNORECASE)
_SESSION_ENVELOPE_PEER_KEYS = frozenset({"next-block", "workdir", "date"})


def _is_bundle_marker_comment(stripped: str) -> bool:
    return stripped.startswith("<!--") and "bundle:" in stripped


def _has_raw_boundary_markers(text: str, boundary: str | None) -> bool:
    b_val = (boundary or "").strip()
    if not b_val or not text:
        return False
    esc = re.escape(b_val)
    return bool(
        re.search(rf"(?m)^\s*<!--\s*bundle:{esc}:part(?:\s+\{{.*\}})?\s*-->\s*$", text)
        and re.search(rf"(?m)^\s*<!--\s*bundle:{esc}:end\s*-->\s*$", text)
    )


def _match_boundary_open(line: str, boundary_val: str | None) -> str | None:
    if not boundary_val:
        return None
    esc = re.escape(boundary_val)
    if re.match(rf"^\s*<!--\s*bundle:{esc}:part(?:\s+\{{.*\}})?\s*-->\s*$", line):
        return boundary_val
    return None


def _match_boundary_close(line: str, active_nonce: str) -> bool:
    return bool(re.match(rf"^\s*<!--\s*bundle:{re.escape(active_nonce)}:end\s*-->\s*$", line))


def _parse_session_envelope(header_lines: list[str]) -> str | None:
    if not header_lines:
        return None
    keys: set[str] = set()
    sess_val: str | None = None
    next_val: str | None = None
    for raw in header_lines:
        if raw[:1].isspace():
            return None
        m = BUNDLE_HEADER_RE.match(raw.strip())
        if not m:
            return None
        k = re.sub(r"\s+", "-", m.group(1).strip().lower())
        v = m.group(2).strip()
        if not v:
            continue
        keys.add(k)
        if k == "session":
            sess_val = v
        elif k == "next-block":
            next_val = v
    if "session" not in keys or not (keys & _SESSION_ENVELOPE_PEER_KEYS) or sess_val is None:
        return None
    if not re.fullmatch(r"[A-Za-z0-9._-]+", sess_val):
        return None
    if next_val is not None and not re.fullmatch(rf"{re.escape(sess_val)}/\d+(?:_\d+)?", next_val):
        return None
    return sess_val


def _header_part_line_range(meta: dict[str, object] | None) -> tuple[int, int] | None:
    if not isinstance(meta, dict):
        return None
    plan = meta.get("bundle_plan")
    if not isinstance(plan, dict):
        return None
    for p in plan.get("parts") or []:
        if isinstance(p, dict) and str(p.get("kind") or "") == "header":
            ls, le = p.get("line_start"), p.get("line_end")
            if isinstance(ls, int) and isinstance(le, int) and ls >= 1 and le >= ls:
                return (ls, le)
    return None


def _iter_session_header_candidates(
    bundle_lines: Iterator[str] | list[str],
    *,
    boundary: str | None = None,
) -> Iterator[tuple[int, int, int, bool, list[str], str]]:
    b_val = (boundary or "").strip() or None
    it = enumerate(bundle_lines)
    top_lines: list[str] = []
    in_top = True
    active_nonce: str | None = None
    span_buf: list[tuple[int, str]] = []
    replay: list[tuple[int, str]] = []
    replay_pos = 0
    pending: tuple[int, str] | None = None
    last_top_end = 0
    prev_is_sep = True

    def _next_line() -> tuple[int, str] | None:
        nonlocal pending, replay_pos
        if pending is not None:
            item = pending
            pending = None
            return item
        if replay_pos < len(replay):
            item = replay[replay_pos]
            replay_pos += 1
            if replay_pos >= len(replay):
                replay.clear()
                replay_pos = 0
            return item
        try:
            return next(it)
        except StopIteration:
            return None

    while True:
        item = _next_line()
        if item is None:
            if active_nonce is not None:
                active_nonce = None
                prev_is_sep = False
                if span_buf:
                    tail = replay[replay_pos:]
                    replay = [*span_buf, *tail]
                    replay_pos = 0
                    span_buf = []
                    continue
            break
        idx, raw = item
        rs = raw.rstrip("\r\n")
        s = rs.strip()
        if in_top:
            if not s or s.startswith("=====") or _is_bundle_marker_comment(s):
                in_top = False
                if top_lines:
                    sess_val = _parse_session_envelope(top_lines)
                    if sess_val is not None:
                        yield (0, 0, idx, False, list(top_lines), sess_val)
                    top_lines = []
                pending = (idx, raw)
                continue
            if not rs[:1].isspace() and BUNDLE_HEADER_RE.match(s):
                top_lines.append(rs)
                last_top_end = idx + 1
                prev_is_sep = False
                continue
            top_lines = []
            in_top = False

        if active_nonce is not None:
            if _match_boundary_close(rs, active_nonce):
                active_nonce = None
                span_buf.clear()
                prev_is_sep = True
                continue
            if _match_boundary_open(rs, b_val) is not None:
                tail = replay[replay_pos:]
                replay = [*span_buf, (idx, raw), *tail]
                replay_pos = 0
                span_buf = []
                active_nonce = None
                prev_is_sep = False
                continue
            span_buf.append((idx, raw))
            continue
        opened = _match_boundary_open(rs, b_val)
        if opened is not None:
            active_nonce = opened
            span_buf = []
            continue

        if prev_is_sep and not rs[:1].isspace() and SESSION_SECTION_RE.match(s):
            prev_is_sep = False
            sec_lines: list[str] = []
            valid = True
            kv_start = idx + 1
            kv_end = kv_start
            while (nxt_item := _next_line()) is not None:
                j, nxt = nxt_item
                nrs = nxt.rstrip("\r\n")
                ns = nrs.strip()
                if not ns or ns.startswith("=====") or _is_bundle_marker_comment(ns):
                    kv_end = j
                    pending = (j, nxt)
                    break
                if nrs[:1].isspace() or not BUNDLE_HEADER_RE.match(ns):
                    valid = False
                    pending = (j, nxt)
                    break
                sec_lines.append(nrs)
                kv_end = j + 1
            if valid and sec_lines:
                sess_val = _parse_session_envelope(sec_lines)
                if sess_val is not None:
                    yield (idx, kv_start, kv_end, True, sec_lines, sess_val)
            continue
        prev_is_sep = not s

    if in_top and top_lines:
        sess_val = _parse_session_envelope(top_lines)
        if sess_val is not None:
            yield (0, 0, last_top_end, False, list(top_lines), sess_val)


def _select_from_header_candidates(
    candidates: Iterator[tuple[int, int, int, bool, list[str], str]] | list[tuple[int, int, int, bool, list[str], str]],
    *,
    expected_session: str | None = None,
    hint_range: tuple[int, int] | None = None,
) -> tuple[int, int, int, bool, list[str]] | None:
    hint_b_start = (hint_range[0] - 1) if (hint_range is not None and hint_range[0] >= 1) else None
    fallback: tuple[int, int, int, bool, list[str]] | None = None
    sess_match: tuple[int, int, int, bool, list[str]] | None = None

    for b_start, kv_start, kv_end, has_sec, hdr_lines, sess_val in candidates:
        cand = (b_start, kv_start, kv_end, has_sec, hdr_lines)
        is_exp = expected_session is None or sess_val == expected_session
        if not has_sec:
            if is_exp:
                return cand
            if fallback is None:
                fallback = cand
            continue
        if hint_b_start is not None:
            if b_start == hint_b_start:
                return cand
            if b_start > hint_b_start and sess_match is not None:
                return sess_match
            if is_exp and sess_match is None:
                sess_match = cand
                if b_start > hint_b_start:
                    return sess_match
            if fallback is None:
                fallback = cand
        else:
            if is_exp:
                return cand
            if fallback is None:
                fallback = cand

    return sess_match if sess_match is not None else fallback


def _find_session_header_span(
    lines: list[str],
    *,
    boundary: str | None = None,
    expected_session: str | None = None,
    hint_range: tuple[int, int] | None = None,
) -> tuple[int, int, int, bool] | None:
    sel = _select_from_header_candidates(
        _iter_session_header_candidates(lines, boundary=boundary),
        expected_session=expected_session,
        hint_range=hint_range,
    )
    return sel[:4] if sel is not None else None


def _stream_bundle_header_lines(
    bundle_lines: Iterator[str] | list[str],
    *,
    boundary: str | None = None,
    expected_session: str | None = None,
    hint_range: tuple[int, int] | None = None,
) -> list[str]:
    sel = _select_from_header_candidates(
        _iter_session_header_candidates(bundle_lines, boundary=boundary),
        expected_session=expected_session,
        hint_range=hint_range,
    )
    return sel[4] if sel is not None else []


def _split_bundle_session_span(
    text: str,
    *,
    boundary: str | None = None,
    expected_session: str | None = None,
    hint_range: tuple[int, int] | None = None,
) -> tuple[list[tuple[str, str]], str, bool, tuple[int, int, int, bool] | None]:
    if not text:
        return [], "", False, None
    lines = text.replace("\r\n", "\n").splitlines()
    span = _find_session_header_span(
        lines, boundary=boundary, expected_session=expected_session, hint_range=hint_range
    )
    if span is None:
        return [], text.strip(), False, None
    block_start, kv_start, kv_end, has_sec = span
    items: list[tuple[str, str]] = []
    idx_by_norm: dict[str, int] = {}
    for ln in lines[kv_start:kv_end]:
        m = BUNDLE_HEADER_RE.match(ln.strip())
        if not m:
            continue
        rk = re.sub(r"\s+", "-", m.group(1).strip())
        nk = rk.lower()
        val = m.group(2).strip()
        if nk in idx_by_norm:
            items[idx_by_norm[nk]] = (rk, val)
        else:
            idx_by_norm[nk] = len(items)
            items.append((rk, val))
    before = list(lines[:block_start])
    while before and not before[-1].strip():
        before.pop()
    after = list(lines[kv_end:])
    while after and not after[0].strip():
        after.pop(0)
    rem = "\n".join([*before, "", *after] if (before and after) else [*before, *after]).strip()
    return items, rem, has_sec, span


def split_bundle_session_section(
    text: str,
    *,
    boundary: str | None = None,
    expected_session: str | None = None,
    hint_range: tuple[int, int] | None = None,
) -> tuple[list[tuple[str, str]], str, bool]:
    items, rem, has_sec, _ = _split_bundle_session_span(
        text, boundary=boundary, expected_session=expected_session, hint_range=hint_range
    )
    return items, rem, has_sec


HIDDEN_SESSION_HEADER_KEYS = frozenset({
    "session",
    "next-block",
    "workdir",
    "sandbox",
    "date",
})

BUNDLE_WORKDIR_HEADER = "bundle-workdir"
BUNDLE_MOUNT_HEADER = "bundle-mount"
BUNDLE_PRE_RUN_HEADER = "bundle-pre-run"
BUNDLE_POST_RUN_HEADER = "bundle-post-run"
SANDBOX_SECRET_REL_SUBPATHS = (".ssh", ".aws", ".gnupg", ".kube", ".config/gh", ".config/gcloud")
SANDBOX_PROTECTED_NAMES = (".context.bundle", ".run-block.json")

# Token column header and optional TIME column (between ~TOKENS and KIND) in breakdown tables.
TABLE_TOKENS_HEADER = "~TOKENS"
TABLE_TIME_COL_PATTERN = r"(?:[^\s\[]\S*\s+)?"


def is_bundle_transport_header(key: str) -> bool:
    norm = re.sub(r"\s+", "-", key.strip().lower())
    return norm.startswith("bundle-")


def parse_stdin_preamble(stdin_text: str) -> tuple[list[tuple[str, str]], str]:
    """Splits optional leading 'Key: Value' header lines (separated by a blank line) from body."""
    if not stdin_text:
        return [], ""
    lines = stdin_text.replace("\r\n", "\n").splitlines()
    items: list[tuple[str, str]] = []
    index_by_norm: dict[str, int] = {}
    sep_idx: int | None = None
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if not stripped:
            if items:
                sep_idx = idx
            break
        m = BUNDLE_HEADER_RE.match(stripped)
        if not m:
            return [], stdin_text.strip()
        raw_key = re.sub(r"\s+", "-", m.group(1).strip())
        norm_key = raw_key.lower()
        val = m.group(2).strip()
        if norm_key in index_by_norm:
            items[index_by_norm[norm_key]] = (raw_key, val)
        else:
            index_by_norm[norm_key] = len(items)
            items.append((raw_key, val))
    else:
        return items, ""
    if sep_idx is None:
        return [], stdin_text.strip()
    body = "\n".join(lines[sep_idx + 1 :]).strip()
    return items, body


def read_session_meta(session_dir: Path | None) -> dict[str, object]:
    if session_dir is None:
        return {}
    meta_file = session_dir / "meta.json"
    if meta_file.is_file():
        try:
            data = json.loads(meta_file.read_text(encoding="utf-8", errors="replace"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}
    if not session_dir.exists() and is_valid_session_name(session_dir.name):
        arch_path = session_archive_path(session_dir.parent, session_dir.name)
        if arch_path.is_file():
            return _read_archived_meta(arch_path, session_dir.name)
    return {}


def write_session_meta(
    session_dir: Path,
    headers: list[tuple[str, str]],
    bundle_plan: dict[str, object] | None = None,
) -> Path | None:
    meta_file = session_dir / "meta.json"
    data: dict[str, object] = {}
    if headers:
        data["headers"] = [[k, v] for k, v in headers]
    if bundle_plan is not None:
        data["bundle_plan"] = bundle_plan
    prev = read_session_meta(session_dir)
    for key in _SESSION_STATE_KEYS:
        if key in prev:
            data[key] = prev[key]
    if not data:
        meta_file.unlink(missing_ok=True)
        return None
    created_at = prev.get("created_at") or (None if "headers" in prev else _utc_now_iso())
    if created_at:
        data = {"created_at": str(created_at), **data}
    payload = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    fd = os.open(meta_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(payload)
    return meta_file


def update_session_meta(session_dir: Path, **updates: object) -> Path | None:
    meta_file = session_dir / "meta.json"
    data = read_session_meta(session_dir)
    for k, v in updates.items():
        if v is None:
            data.pop(k, None)
        else:
            data[k] = v
    if not data:
        meta_file.unlink(missing_ok=True)
        return None
    payload = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    fd = os.open(meta_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(payload)
    return meta_file


_SESSION_STATE_KEYS = (
    "completed",
    "completed_at",
    "completed_note",
    "completed_report",
    "stats",
    "usage",
)
_STAT_COUNTERS = ("steps", "ok", "failed", "interrupted", "fix", "renumbered", "duration_ms")


def _utc_iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _utc_now_iso() -> str:
    return _utc_iso(datetime.now(timezone.utc))


def _session_stats(meta: dict[str, object]) -> dict[str, object]:
    raw = meta.get("stats")
    return dict(raw) if isinstance(raw, dict) else {}


def stat_int(stats: dict[str, object], key: str) -> int:
    try:
        return int(stats.get(key, 0))
    except (TypeError, ValueError):
        return 0


def is_session_completed(session_dir: Path | None) -> bool:
    return bool(read_session_meta(session_dir).get("completed"))


def set_session_completed(session_dir: Path, note: str | None = None, report: str | None = None) -> dict[str, object]:
    """Mark a session completed with an optional short note and the model's final completion report."""
    now = _utc_now_iso()
    stats = _session_stats(read_session_meta(session_dir))
    stats["completed_at"] = now
    update_session_meta(
        session_dir,
        completed=True,
        completed_at=now,
        completed_note=(note or "").strip() or None,
        completed_report=(report or "").strip() or None,
        stats=stats,
    )
    return read_session_meta(session_dir)


def clear_session_completed(session_dir: Path) -> None:
    stats = _session_stats(read_session_meta(session_dir))
    stats.pop("completed_at", None)
    update_session_meta(
        session_dir,
        completed=None,
        completed_at=None,
        completed_note=None,
        completed_report=None,
        stats=stats or None,
    )


def update_session_stats(
    session_dir: Path,
    *,
    ok: bool,
    duration_s: float = 0.0,
    interrupted: bool = False,
    is_fix: bool = False,
    renumbered: bool = False,
) -> None:
    stats = _session_stats(read_session_meta(session_dir))
    now = _utc_now_iso()
    stats.setdefault("started_at", now)
    stats["last_step_at"] = now
    counters = {key: stat_int(stats, key) for key in _STAT_COUNTERS}
    counters["steps"] += 1
    counters["ok" if ok else ("interrupted" if interrupted else "failed")] += 1
    if is_fix:
        counters["fix"] += 1
    if renumbered:
        counters["renumbered"] += 1
    counters["duration_ms"] += int(round(max(duration_s, 0.0) * 1000))
    stats.update(counters)
    update_session_meta(session_dir, stats=stats)


def format_step_status(outcome: str, exit_code: int | None, duration_s: float | None) -> str:
    """Human step status: ok (<duration>), exit <rc> (<duration>), syntax-error (exit <rc>), proposed (awaiting run), not-run, ..."""
    dur = f" ({format_duration(duration_s)})" if duration_s is not None else ""
    if outcome == "ok":
        return f"ok{dur}"
    if outcome == "failed":
        return f"exit {exit_code}{dur}" if exit_code is not None else f"failed{dur}"
    if outcome == "interrupted":
        return f"interrupted{dur}"
    if outcome == "syntax-error":
        return f"syntax-error (exit {exit_code})" if exit_code is not None else "syntax-error"
    if outcome == "proposed":
        return "proposed (awaiting run)"
    return outcome


def format_duration(seconds: float) -> str:
    secs = max(0.0, float(seconds))
    ms = int(round(secs * 1000.0))
    if ms < 1000:
        return f"{ms}ms"
    if round(secs, 1) < 60.0:
        return f"{secs:.1f}s"
    total_s = int(round(secs))
    mins, rem_s = divmod(total_s, 60)
    hours, rem_m = divmod(mins, 60)
    if hours > 0:
        return f"{hours}h {rem_m}m {rem_s}s"
    return f"{rem_m}m {rem_s}s"


def read_step_meta(step_dir: Path | None) -> dict[str, object]:
    if step_dir is None:
        return {}
    meta_file = step_dir / "meta.json"
    if not meta_file.is_file():
        return {}
    try:
        data = json.loads(meta_file.read_text(encoding="utf-8", errors="replace"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write_step_meta(
    step_dir: Path,
    *,
    duration_ms: int,
    exit_code: int,
    operations: list[dict[str, object]] | None = None,
    failed_step: int | None = None,
    renumbered_from: str | None = None,
    outcome: str | None = None,
    reason: str | None = None,
    fix_target: str | None = None,
    reasoning: str | None = None,
    reply_transport: str | None = None,
    protocol_violations: dict[str, object] | None = None,
    prompt_injection_warning: bool = False,
    proposed_sha256: str | None = None,
    script_sha256: str | None = None,
) -> Path:
    if outcome is None:
        outcome = "ok" if exit_code == 0 else "failed"
    if outcome not in STEP_OUTCOMES:
        raise ValueError(f"unknown step outcome: {outcome!r}")
    prev = read_step_meta(step_dir)
    if reasoning is None and isinstance(prev.get("reasoning"), str):
        reasoning = str(prev["reasoning"])
    if not fix_target and isinstance(prev.get("fix_target"), str):
        fix_target = str(prev["fix_target"])
    if proposed_sha256 is None and isinstance(prev.get("proposed_sha256"), str):
        proposed_sha256 = str(prev["proposed_sha256"])
    meta_file = step_dir / "meta.json"
    dur_ms = max(0, int(duration_ms))
    completed = datetime.now(timezone.utc)
    started = datetime.fromtimestamp(completed.timestamp() - dur_ms / 1000.0, tz=timezone.utc)
    data: dict[str, object] = {
        "outcome": outcome,
        "duration_ms": dur_ms,
        "exit_code": int(exit_code),
        "started_at": _utc_iso(started),
        "completed_at": _utc_iso(completed),
    }
    if reason:
        data["reason"] = str(reason)
    if fix_target:
        data["fix_target"] = str(fix_target)
    if reasoning and str(reasoning).strip():
        data["reasoning"] = str(reasoning).strip()
    if operations:
        data["operations"] = list(operations)
    if failed_step is not None and exit_code != 0:
        data["failed_step"] = int(failed_step)
    if renumbered_from:
        data["renumbered_from"] = str(renumbered_from)
    if reply_transport:
        data["reply_transport"] = str(reply_transport)
    if protocol_violations:
        data["protocol_violations"] = dict(protocol_violations)
    if prompt_injection_warning:
        data["prompt_injection_warning"] = True
    if proposed_sha256:
        data["proposed_sha256"] = str(proposed_sha256)
    if script_sha256:
        data["script_sha256"] = str(script_sha256)
        data["edited"] = script_sha256 != proposed_sha256
    if isinstance(prev.get("usage"), dict):
        data["usage"] = dict(prev["usage"])
    _write_step_meta_file(meta_file, data)
    return meta_file


def _write_step_meta_file(meta_file: Path, data: dict[str, object]) -> None:
    payload = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    fd = os.open(meta_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(payload)


def patch_step_meta(step_dir: Path, updates: dict[str, object]) -> bool:
    """Set top-level keys of an existing <step>/meta.json (None drops a key); False when there is none."""
    meta_file = step_dir / "meta.json"
    if not meta_file.is_file():
        return False
    data = read_step_meta(step_dir)
    for key, value in updates.items():
        if value is None:
            data.pop(key, None)
        else:
            data[key] = value
    _write_step_meta_file(meta_file, data)
    return True


def _meta_header_items_from_dict(meta: dict[str, object]) -> list[tuple[str, str]]:
    raw_headers = meta.get("headers")
    items: list[tuple[str, str]] = []
    if isinstance(raw_headers, list):
        for entry in raw_headers:
            if isinstance(entry, (list, tuple)) and len(entry) == 2:
                k = re.sub(r"\s+", "-", str(entry[0]).strip())
                v = str(entry[1]).strip()
                if k:
                    items.append((k, v))
    elif isinstance(raw_headers, dict):
        for k_raw, v_raw in raw_headers.items():
            k = re.sub(r"\s+", "-", str(k_raw).strip())
            v = str(v_raw).strip()
            if k:
                items.append((k, v))
    return items


def _parse_meta_header_items(session_dir: Path | None) -> list[tuple[str, str]]:
    return _meta_header_items_from_dict(read_session_meta(session_dir))


def _merge_bundle_and_meta_headers(
    bundle_lines: Iterator[str] | list[str],
    meta_items: list[tuple[str, str]],
    *,
    has_bundle: bool,
    include_transport: bool = True,
) -> list[tuple[str, str]]:
    items: list[tuple[str, str]] = []
    index_by_norm: dict[str, int] = {}
    if has_bundle:
        for line in _stream_bundle_header_lines(bundle_lines):
            stripped = line.strip()
            if not stripped:
                continue
            if stripped.startswith("====="):
                break
            m = BUNDLE_HEADER_RE.match(stripped)
            if not m:
                break
            raw_key = re.sub(r"\s+", "-", m.group(1).strip())
            norm_key = raw_key.lower()
            val = m.group(2).strip()
            if norm_key in index_by_norm:
                items[index_by_norm[norm_key]] = (raw_key, val)
            else:
                index_by_norm[norm_key] = len(items)
                items.append((raw_key, val))
    for raw_key, val in meta_items:
        norm_key = raw_key.lower()
        if has_bundle and norm_key in HIDDEN_SESSION_HEADER_KEYS:
            continue
        if norm_key in index_by_norm:
            if norm_key not in HIDDEN_SESSION_HEADER_KEYS:
                items[index_by_norm[norm_key]] = (raw_key, val)
        else:
            index_by_norm[norm_key] = len(items)
            items.append((raw_key, val))
    if not include_transport:
        return [(k, v) for k, v in items if not is_bundle_transport_header(k)]
    return items


def parse_bundle_header_items(
    session_dir: Path | None,
    include_transport: bool = True,
) -> list[tuple[str, str]]:
    if session_dir is None:
        return []
    bundle_file = session_dir / "0"
    has_bundle = bundle_file.is_file()
    meta = read_session_meta(session_dir)
    meta_items = _meta_header_items_from_dict(meta)
    hint_range = _header_part_line_range(meta)
    if has_bundle:
        try:
            with bundle_file.open(encoding="utf-8", errors="replace") as f:
                hdr_lines = _stream_bundle_header_lines(
                    f, expected_session=session_dir.name, hint_range=hint_range
                )
            return _merge_bundle_and_meta_headers(
                hdr_lines, meta_items, has_bundle=True, include_transport=include_transport
            )
        except OSError:
            pass
    if not session_dir.exists() and is_valid_session_name(session_dir.name):
        arch_path = session_archive_path(session_dir.parent, session_dir.name)
        if arch_path.is_file():
            arch_has_bundle, arch_lines = _read_archived_bundle_head(
                arch_path, session_dir.name, hint_range=hint_range
            )
            return _merge_bundle_and_meta_headers(
                arch_lines, meta_items, has_bundle=arch_has_bundle, include_transport=include_transport
            )
    return _merge_bundle_and_meta_headers([], meta_items, has_bundle=has_bundle, include_transport=include_transport)


def inspect_archived_session(
    arch_path: Path, session: str, *, include_scripts: bool = False
) -> dict[str, object]:
    """Inspect an archived <session>.tar.gz in memory without unpacking it to disk."""
    meta: dict[str, object] = {}
    has_bundle = False
    cancelled = False
    bundle_candidates: list[tuple[int, int, int, bool, list[str], str]] = []
    step_stems: set[str] = set()
    script_stems: set[str] = set()
    step_metas: dict[str, dict[str, object]] = {}
    step_scripts: dict[str, str] = {}
    try:
        st = arch_path.stat()
        size = st.st_size
        mtime = st.st_mtime
    except OSError:
        size, mtime = 0, 0.0
    try:
        with tarfile.open(arch_path, "r:gz") as tf:
            while (member := tf.next()) is not None:
                try:
                    rel = _normalize_archive_member_parts(member.name, session)
                except ValueError:
                    continue
                if len(rel) == 1 and rel[0] == "meta.json" and member.isfile():
                    f_meta = tf.extractfile(member)
                    if f_meta is not None:
                        with f_meta:
                            parsed = json.loads(f_meta.read().decode("utf-8", errors="replace"))
                        if isinstance(parsed, dict):
                            meta = parsed
                elif len(rel) == 1 and rel[0] == SESSION_CANCELLED_MARKER and member.isfile():
                    cancelled = True
                elif len(rel) == 1 and rel[0] == "0" and member.isfile():
                    has_bundle = True
                    f_bun = tf.extractfile(member)
                    if f_bun is not None:
                        with f_bun:
                            bundle_candidates = list(_iter_session_header_candidates(raw.decode("utf-8", errors="replace") for raw in f_bun))
                elif len(rel) == 2 and _STEP_DIR_RE.fullmatch(rel[0]) and member.isfile():
                    stem, fname = rel[0], rel[1]
                    if fname in _STEP_ARTIFACTS:
                        step_stems.add(stem)
                    if fname == "meta.json":
                        f_sm = tf.extractfile(member)
                        if f_sm is not None:
                            with f_sm:
                                try:
                                    sm_obj = json.loads(f_sm.read().decode("utf-8", errors="replace"))
                                    if isinstance(sm_obj, dict):
                                        step_metas[stem] = sm_obj
                                except ValueError:
                                    pass
                    elif fname == "block.sh":
                        script_stems.add(stem)
                        if include_scripts:
                            f_sh = tf.extractfile(member)
                            if f_sh is not None:
                                with f_sh:
                                    step_scripts[stem] = f_sh.read().decode("utf-8", errors="replace")
    except (OSError, tarfile.TarError, ValueError):
        pass
    meta_items = _meta_header_items_from_dict(meta)
    sel_arch = _select_from_header_candidates(
        bundle_candidates, expected_session=session, hint_range=_header_part_line_range(meta)
    )
    bundle_head_lines = sel_arch[4] if sel_arch is not None else []
    headers = _merge_bundle_and_meta_headers(
        bundle_head_lines, meta_items, has_bundle=has_bundle, include_transport=False
    )
    steps = sorted(step_stems, key=_step_sort_key)
    scripts = sorted(script_stems, key=_step_sort_key)
    return {
        "name": session,
        "archive_path": arch_path,
        "size": size,
        "mtime": mtime,
        "meta": meta,
        "completed": bool(meta.get("completed")),
        "cancelled": cancelled,
        "has_bundle": has_bundle,
        "meta_headers": meta_items,
        "headers": headers,
        "steps": steps,
        "script_steps": scripts,
        "step_metas": step_metas,
        "step_scripts": step_scripts,
    }


def parse_bundle_headers(session_dir: Path | None) -> dict[str, str]:
    return {k.lower(): v for k, v in parse_bundle_header_items(session_dir)}


def _resolve_existing_dir(raw: str) -> Path | None:
    val = raw.strip()
    if not val:
        return None
    try:
        p = Path(val).expanduser()
        if p.is_dir():
            return p.resolve()
        for old_ch, new_ch in (("_", "-"), ("-", "_")):
            if old_ch in p.name:
                alt = p.with_name(p.name.replace(old_ch, new_ch))
                if alt.is_dir():
                    return alt.resolve()
        p_str = str(p)
        for old_ch, new_ch in (("_", "-"), ("-", "_")):
            if old_ch in p_str:
                alt_full = Path(p_str.replace(old_ch, new_ch))
                if alt_full.is_dir():
                    return alt_full.resolve()
    except OSError:
        pass
    return None


def _workdir_from_header_map(headers: dict[str, str]) -> Path | None:
    """Resolves Bundle-Workdir first, then the <session>/0 Workdir envelope header."""
    for key in (BUNDLE_WORKDIR_HEADER, "workdir"):
        resolved = _resolve_existing_dir(headers.get(key) or "")
        if resolved is not None:
            return resolved
    return None


def _session_bundle_workdir(session_dir: Path | None) -> Path | None:
    return _workdir_from_header_map(parse_bundle_headers(session_dir))


_SANDBOX_OFF_TOKENS = ("", "0", "off", "false", "no", "none", "disable", "disabled")
_SANDBOX_STRICT_TOKENS = ("1", "on", "true", "yes", "auto", "strict", "bwrap", "seatbelt", "sandbox-exec")
_SANDBOX_NONET_TOKENS = ("nonet", "no-net", "offline", "bwrap-nonet", "seatbelt-nonet")
SANDBOX_MODE_TOKENS = tuple(t for t in (*_SANDBOX_OFF_TOKENS, *_SANDBOX_STRICT_TOKENS, *_SANDBOX_NONET_TOKENS) if t)


def normalize_sandbox_mode(raw: str) -> str:
    v = raw.strip().lower()
    if v in _SANDBOX_OFF_TOKENS:
        return "off"
    if v in _SANDBOX_STRICT_TOKENS:
        return "strict"
    if v in _SANDBOX_NONET_TOKENS:
        return "nonet"
    return raw.strip()


def get_work_dir(session_dir: Path | None = None) -> Path:
    val, _ = get_setting("work_dir")
    if val.lower() == "cwd":
        return Path.cwd()
    if val.lower() != "auto":
        return Path(val).expanduser()
    sess_wdir = _session_bundle_workdir(session_dir)
    if sess_wdir is not None:
        return sess_wdir
    return _git_toplevel_or_cwd()


def _mount_rejected(p: Path, home: Path, wdir: Path | None, base: Path | None) -> bool:
    if p == Path(p.anchor) or p == home or home.is_relative_to(p):
        return True
    if wdir is not None and wdir.is_relative_to(p):
        return True
    if base is not None and (p.is_relative_to(base) or base.is_relative_to(p)):
        return True
    if any(p.is_relative_to(home / rel) for rel in SANDBOX_SECRET_REL_SUBPATHS):
        return True
    if ".git" in p.parts:
        return True
    return p.name in SANDBOX_PROTECTED_NAMES


def get_session_mounts(
    session_dir: Path | None = None,
    headers: list[tuple[str, str]] | None = None,
) -> list[Path]:
    """Returns validated writable sandbox mounts from the Bundle-Mount transport header."""
    items = headers if headers is not None else parse_bundle_header_items(session_dir, include_transport=True)
    hdr_map = {re.sub(r"\s+", "-", k.strip().lower()): v for k, v in items}
    raw = hdr_map.get(BUNDLE_MOUNT_HEADER, "")
    if not raw.strip():
        return []
    home = Path.home().resolve()
    wdir = _workdir_from_header_map(hdr_map)
    if wdir is None and session_dir is not None:
        wdir = get_work_dir(session_dir).resolve()
    base = session_dir.parent.resolve() if session_dir is not None else None
    mounts: list[Path] = []
    for part in raw.split(","):
        val = part.strip()
        if not val:
            continue
        try:
            cand = Path(val).expanduser()
            if not cand.exists():
                continue
            cand = cand.resolve()
        except (OSError, RuntimeError):
            continue
        if cand in mounts or _mount_rejected(cand, home, wdir, base):
            continue
        mounts.append(cand)
    return mounts


def _get_session_hook_header(
    header_key: str,
    sdir: Path | None = None,
    *,
    headers: list[tuple[str, str]] | None = None,
) -> str | None:
    items = headers if headers is not None else _parse_meta_header_items(sdir)
    val: str | None = None
    for k, v in items:
        norm = re.sub(r"\s+", "-", str(k).strip().lower())
        if norm == header_key:
            stripped = str(v).strip()
            val = stripped if stripped else None
    return val


def get_session_pre_run(
    sdir: Path | None = None,
    *,
    headers: list[tuple[str, str]] | None = None,
) -> str | None:
    """Returns the Bundle-Pre-Run shell prologue command from headers or <session>/meta.json."""
    return _get_session_hook_header(BUNDLE_PRE_RUN_HEADER, sdir, headers=headers)


def get_session_post_run(
    sdir: Path | None = None,
    *,
    headers: list[tuple[str, str]] | None = None,
) -> str | None:
    """Returns the Bundle-Post-Run output filter command from headers or <session>/meta.json."""
    return _get_session_hook_header(BUNDLE_POST_RUN_HEADER, sdir, headers=headers)


def get_sandbox_mode(session_dir: Path | None = None, override: str | None = None) -> str:
    if override is not None and override.strip():
        return normalize_sandbox_mode(override)
    if os.environ.get("RUN_BLOCK_SANDBOX") is not None and os.environ["RUN_BLOCK_SANDBOX"].strip():
        return normalize_sandbox_mode(os.environ["RUN_BLOCK_SANDBOX"])
    if session_dir is not None:
        headers = parse_bundle_headers(session_dir)
        raw_sb = headers.get("sandbox") or ""
        if raw_sb:
            mode_token = raw_sb.split()[0]
            return normalize_sandbox_mode(mode_token)
        if _session_has_bundle(session_dir):
            return "off"
    val, _ = get_setting("sandbox")
    return normalize_sandbox_mode(val)


def in_run_block() -> bool:
    return os.environ.get("IN_RUN_BLOCK") == "1"


def parent_run_block_ref() -> tuple[str, str] | None:
    if not in_run_block():
        return None
    sess = (os.environ.get("RUN_BLOCK_PARENT_SESSION") or "").strip()
    step = (os.environ.get("RUN_BLOCK_PARENT_STEP") or "").strip()
    if not sess or not step:
        return None
    if not re.fullmatch(r"[A-Za-z0-9._-]+", sess):
        return None
    if not re.fullmatch(r"\d+(?:_\d+)?", step):
        return None
    return sess, step


def _parent_step_dir_from_env() -> Path | None:
    ref = parent_run_block_ref()
    if ref is None:
        return None
    sess, step = ref
    base = default_base_dir()
    step_d = base / sess / step
    return step_d if step_d.is_dir() else None


def append_deferred_card(kind: str, **payload: object) -> bool:
    step_d = _parent_step_dir_from_env()
    if step_d is None:
        return False
    deferred_file = step_d / "deferred.json"
    cards: list[dict[str, object]] = []
    if deferred_file.is_file():
        try:
            raw = json.loads(deferred_file.read_text(encoding="utf-8", errors="replace"))
            if isinstance(raw, list):
                cards = [c for c in raw if isinstance(c, dict)]
        except (OSError, ValueError):
            cards = []
    entry: dict[str, object] = {"kind": kind}
    entry.update(payload)
    cards.append(entry)
    text = json.dumps(cards, indent=2, ensure_ascii=False) + "\n"
    fd = os.open(deferred_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    return True


def pop_deferred_cards(step_dir: Path | None) -> list[dict[str, object]]:
    if step_dir is None:
        return []
    deferred_file = step_dir / "deferred.json"
    if not deferred_file.is_file():
        return []
    cards: list[dict[str, object]] = []
    try:
        raw = json.loads(deferred_file.read_text(encoding="utf-8", errors="replace"))
        if isinstance(raw, list):
            cards = [c for c in raw if isinstance(c, dict)]
    except (OSError, ValueError):
        cards = []
    deferred_file.unlink(missing_ok=True)
    return cards
