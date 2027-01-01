def ensure_base() -> Path:
    base = default_base_dir()
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        base.chmod(0o700)
    except OSError:
        pass
    return base


def next_session_name(base: Path) -> str:
    used = set()
    for p in iter_active_session_dirs(base):
        m = re.fullmatch(r"s(\d+)", p.name)
        if m:
            used.add(int(m.group(1)))
    for arch_name, _ in iter_session_archives(base):
        m = re.fullmatch(r"s(\d+)", arch_name)
        if m:
            used.add(int(m.group(1)))
    n = 1
    while n in used:
        n += 1
    return f"s{n}"


def start_session(name: str | None = None, force: bool = False, sandbox_mode: str | None = None) -> Path:
    base = ensure_base()
    _warn_if_state_oversized(base)
    if not name:
        name = next_session_name(base)
    if not is_valid_session_name(name):
        raise SystemExit(f"{prog_name()}: invalid session name: {name!r}")
    sdir = base / name
    arch_p = session_archive_path(base, name)
    if sdir.exists() or arch_p.is_file():
        if not force:
            target = sdir if sdir.exists() else arch_p
            raise SystemExit(f"{prog_name()}: session {target} already exists (use --force to overwrite)")
        if sdir.exists():
            shutil.rmtree(sdir)
        arch_p.unlink(missing_ok=True)
    sdir.mkdir(mode=0o700, parents=True)
    ensure_session_bundle(sdir, sandbox_mode=sandbox_mode)
    return sdir


def parse_ref(ref: str, allow_fix_step: bool) -> tuple[str, str]:
    pattern = r"^([A-Za-z0-9._-]+)/(\d+(?:_\d+)?)$" if allow_fix_step else r"^([A-Za-z0-9._-]+)/(\d+)$"
    m = re.fullmatch(pattern, ref.strip())
    if not m or not is_valid_session_name(m.group(1)):
        kind = "<session>/<step> (e.g. s1/2 or s1/2_1)" if allow_fix_step else "<session>/<step> (e.g. s1/1)"
        raise SystemExit(f"{prog_name()}: invalid block reference {ref!r}; expected {kind}")
    return m.group(1), m.group(2)


def next_free_step(sdir: Path, min_step: int = 1) -> int:
    names = [p.name for p in sdir.iterdir() if p.is_dir()] if sdir.is_dir() else []
    return _next_free_step_from_names(names, min_step=min_step)


def _rewrite_script_step_header(script_text: str, old_label: str, new_label: str) -> str:
    lines = script_text.splitlines(keepends=True)
    if not lines:
        return script_text
    pat = re.compile(
        rf"^(\s*#\s*(?:run|Block|Next-Block)\s*:\s*){re.escape(old_label)}(\s*)$"
    )
    for idx in range(min(3, len(lines))):
        line_body = lines[idx].rstrip("\r\n")
        eol = lines[idx][len(line_body) :]
        m = pat.match(line_body)
        if m:
            lines[idx] = f"{m.group(1)}{new_label}{m.group(2)}{eol}"
            break
    return "".join(lines)


def next_fix_step(step: str, sdir: Path | None = None) -> str:
    base = step.split("_", 1)[0]
    min_next = 1
    if "_" in step:
        _, sub = step.split("_", 1)
        if sub.isdigit():
            min_next = int(sub) + 1
    if sdir is not None and sdir.is_dir():
        max_n = 0
        pat = re.compile(rf"^{re.escape(base)}_(\d+)$")
        for p in sdir.iterdir():
            m = pat.match(p.name)
            if m and p.is_dir():
                max_n = max(max_n, int(m.group(1)))
        return f"{base}_{max(min_next, max_n + 1)}"
    return f"{base}_{min_next}"


def write_private(path: Path, content: str, overwrite: bool = False) -> None:
    flags = os.O_WRONLY | os.O_CREAT | (os.O_TRUNC if overwrite else os.O_EXCL)
    fd = os.open(path, flags, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(content)


_EMBEDDED_PY_HEREDOC_RE = re.compile(r"\bpython3?(?:\s+[^\n]*?)?<<-?\s*['\"]?([A-Za-z0-9_]+)['\"]?")
_STDIN_TB_LINE_RE = re.compile(r'File "<stdin>", line (\d+)(?:, in ([^\n]+))?')


def _extract_python_heredoc_bodies(script_text: str) -> list[list[str]]:
    bodies: list[list[str]] = []
    eof_token: str | None = None
    strip_tabs = False
    cur_lines: list[str] = []
    for raw in script_text.splitlines():
        if eof_token is not None:
            cmp_line = raw.lstrip("\t") if strip_tabs else raw
            if cmp_line.strip() == eof_token:
                bodies.append(cur_lines)
                eof_token = None
                strip_tabs = False
                cur_lines = []
            else:
                cur_lines.append(cmp_line if strip_tabs else raw)
            continue
        m = _EMBEDDED_PY_HEREDOC_RE.search(raw)
        if m:
            eof_token = m.group(1)
            strip_tabs = "<<-" in raw
            cur_lines = []
    if eof_token is not None and cur_lines:
        bodies.append(cur_lines)
    return bodies


def _resolve_python_stdin_tracebacks(label: str, script_text: str, output_text: str) -> list[str]:
    matches = _STDIN_TB_LINE_RE.findall(output_text)
    if not matches:
        return []
    heredocs = _extract_python_heredoc_bodies(script_text)
    if not heredocs:
        return []
    resolved: list[str] = []
    seen: set[tuple[int, str]] = set()
    for raw_ln, raw_func in matches:
        try:
            lineno = int(raw_ln)
        except ValueError:
            continue
        if lineno < 1:
            continue
        func_name = (raw_func or "").strip()
        chosen_body: list[str] | None = None
        if len(heredocs) == 1:
            if lineno <= len(heredocs[0]):
                chosen_body = heredocs[0]
        else:
            if func_name and func_name != "<module>":
                def_pat = re.compile(rf"^\s*(?:async\s+)?def\s+{re.escape(func_name)}\b")
                for body in reversed(heredocs):
                    if lineno <= len(body) and any(def_pat.match(ln) for ln in body):
                        chosen_body = body
                        break
            if chosen_body is None:
                for body in reversed(heredocs):
                    if lineno <= len(body):
                        chosen_body = body
                        break
        if chosen_body is None:
            continue
        src_line = chosen_body[lineno - 1].strip()
        if not src_line:
            continue
        key = (lineno, src_line)
        if key in seen:
            continue
        seen.add(key)
        resolved.append(f"[{label}] <stdin> line {lineno}: {src_line}")
    return resolved


def not_run_exit(
    label: str,
    sdir: Path,
    step_name: str,
    out_path: Path,
    msg: str,
    rc: int = 2,
    headless: bool = False,
    fix_target: str | None = None,
    outcome: str | None = "not-run",
    reasoning: str | None = None,
    *,
    allow_repair: bool = False,
    repair_lines: list[str] | None = None,
    on_repair=None,
) -> int:
    step_dir = _step_dir(sdir, step_name)
    step_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    line = msg if msg.endswith("\n") else msg + "\n"
    clean_msg = msg.strip()
    prefix = f"[{label}] NOT RUN:"
    detail = clean_msg[len(prefix):].strip() if clean_msg.startswith(prefix) else clean_msg
    detail_lines = detail.splitlines() or [detail]
    err_target = step_dir / "error" if out_path.exists() else out_path
    try:
        write_private(err_target, line, overwrite=True)
        if outcome and err_target == out_path:
            write_step_meta(
                step_dir,
                duration_ms=0,
                exit_code=rc,
                outcome=outcome,
                reason=detail_lines[0],
                fix_target=fix_target,
                reasoning=reasoning,
            )
    except Exception:
        pass
    is_headless = headless or os.environ.get("RUN_BLOCK_HEADLESS") == "1"
    if is_headless:
        sys.stdout.write(line)
        sys.stdout.flush()
        return rc
    body_lines: list[str] = []
    if fix_target:
        body_lines.append(f"Target: {fix_target} -> {label}")
    body_lines.append(f"Reason: {detail_lines[0]}")
    stop_pat = re.compile(rf"^(?:\[{re.escape(label)}\]\s*)?STOP --fix:\s*(.*)$")
    for dline in detail_lines[1:]:
        m_stop = stop_pat.match(dline.strip())
        if m_stop:
            body_lines.append(f"Guard: {m_stop.group(1).strip()}")
        elif repair_lines and dline.strip().startswith("Hint: closest match at line "):
            continue
        else:
            body_lines.append(f"  {dline}")
    if repair_lines:
        body_lines.extend(repair_lines)
    body_lines.append(f"Output: {err_target}")
    can_prompt_clip = (
        not in_run_block()
        and sys.stdout.isatty()
        and clipboard_mode() == "prompt"
        and clipboard_command(err_target) is not None
    )
    clip_action: str | None = None
    if can_prompt_clip:
        clip_action = offer_clipboard_copy(
            label,
            err_target,
            rc=rc,
            title_kind="NOT RUN",
            extra_lines=body_lines,
            sdir=sdir,
            allow_repair=allow_repair,
        )
    else:
        full_body = build_box_body_lines(
            err_target,
            rc=rc,
            stats=stats_line(err_target),
            extra_lines=body_lines,
            label=label,
            sdir=sdir,
            title_kind="NOT RUN",
            max_width=max(24, card_content_cols()),
        )
        sys.stdout.write(format_info_box("NOT RUN", full_body) + "\n")
        sys.stdout.flush()
        if not in_run_block():
            clip_action = offer_clipboard_copy(
                label,
                err_target,
                rc=rc,
                title_kind="NOT RUN",
                extra_lines=body_lines,
                sdir=sdir,
                allow_repair=allow_repair,
            )
    if allow_repair and clip_action == "repair" and callable(on_repair):
        return int(on_repair())
    return rc


def _clean_out_text(text: str) -> str:
    return clean_terminal_text(text)


def _format_pre_run_prologue(label: str, pre_run_cmd: str) -> str:
    quoted_cmd = shlex.quote(pre_run_cmd)
    quoted_label = shlex.quote(label)
    return (
        "__rb_pre_run_active=1\n"
        f"trap '__rb_pre_rc=$?; if [ \"${{__rb_pre_run_active:-0}}\" = 1 ]; then "
        "__rb_pre_run_active=0; trap - EXIT; "
        "if [ \"$__rb_pre_rc\" -eq 0 ]; then __rb_pre_rc=1; fi; "
        f"printf \"[%s] PRE-RUN ERROR (exit %s)\\n\" {quoted_label} \"$__rb_pre_rc\" >&2; "
        "exit \"$__rb_pre_rc\"; fi' EXIT\n"
        f"eval {quoted_cmd} </dev/null >/dev/null\n"
        "__rb_pre_rc=$?\n"
        "__rb_pre_run_active=0\n"
        "trap - EXIT\n"
        "if [ \"$__rb_pre_rc\" -ne 0 ]; then\n"
        f"  printf '[%s] PRE-RUN ERROR (exit %s)\\n' {quoted_label} \"$__rb_pre_rc\" >&2\n"
        "  exit \"$__rb_pre_rc\"\n"
        "fi\n"
        "unset __rb_pre_rc __rb_pre_run_active\n"
    )


def _summarize_post_run_stderr(stderr_text: str | None) -> str:
    lines = [ln.strip() for ln in (stderr_text or "").splitlines() if ln.strip()]
    return "; ".join(lines) if lines else "no stderr"


def format_post_run_error_notice(label: str, rc: int, stderr_summary: str) -> str:
    summary = stderr_summary.strip() or "no stderr"
    return f"[{label}] POST-RUN ERROR (exit {rc}): output suppressed by Bundle-Post-Run ({summary})\n"


def run_bundle_post_run_filter(
    text: str,
    post_run_cmd: str,
    *,
    label: str,
    work_dir: Path | None = None,
    shell_bin: str | None = None,
    sandbox_mode: str = "off",
) -> tuple[str, bool]:
    """Run the Bundle-Post-Run shell filter on UTF-8 text; fail closed with an error notice on non-zero exit or OSError."""
    resolved_shell = shell_bin or get_setting("shell")[0]
    wdir = work_dir if (work_dir is not None and work_dir.is_dir()) else get_work_dir()
    child_env = scrub_child_env(dict(os.environ), sandbox_mode)
    had_trailing_nl = text.endswith("\n")
    feed_text = text if (not text or had_trailing_nl) else text + "\n"
    try:
        proc = subprocess.run(
            [resolved_shell, "-c", post_run_cmd],
            cwd=wdir,
            input=feed_text,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=child_env,
            check=False,
        )
    except OSError as exc:
        rc = exc.errno if isinstance(exc.errno, int) and exc.errno > 0 else 127
        notice = format_post_run_error_notice(label, rc, str(exc))
        return (notice if had_trailing_nl or not text else notice.rstrip("\n")), False
    if proc.returncode != 0:
        summary = _summarize_post_run_stderr(proc.stderr)
        notice = format_post_run_error_notice(label, proc.returncode, summary)
        return (notice if had_trailing_nl or not text else notice.rstrip("\n")), False
    filtered = proc.stdout or ""
    if not had_trailing_nl and filtered.endswith("\n"):
        filtered = filtered[:-1]
    return filtered, True


def _reconcile_filtered_sgr_lines(plain_text: str, sgr_text: str) -> str:
    if not sgr_text:
        return plain_text
    plain_lines = plain_text.splitlines(keepends=True)
    sgr_lines = sgr_text.splitlines(keepends=True)
    if len(plain_lines) != len(sgr_lines):
        return plain_text
    merged: list[str] = []
    for p_ln, s_ln in zip(plain_lines, sgr_lines):
        merged.append(s_ln if _clean_out_text(s_ln) == p_ln else p_ln)
    return "".join(merged)


class _ProgressLineFilter:
    def __init__(
        self,
        step_map: dict[int, dict[str, object]],
        total_steps: int,
        marker_prefix: str = "__RB_STEP__:",
        clock: object = None,
        is_tty: bool | None = None,
    ) -> None:
        self.step_map = step_map
        self.total_steps = total_steps
        self.marker_prefix = marker_prefix
        self.buf = ""
        self._marker_re = re.compile(rf"^(.*?){re.escape(marker_prefix)}(\d+)\r?$")
        self._clock = clock if callable(clock) else time.monotonic
        if is_tty is None:
            try:
                self._is_tty = bool(sys.stdout.isatty())
            except Exception:
                self._is_tty = False
        else:
            self._is_tty = bool(is_tty)
        self.active_step: int | None = None
        self._active_started: float | None = None
        self._active_has_output: bool = False
        self.step_durations: dict[int, float] = {}
        self.line_base = 0
        self._runs: list[dict[str, object]] = []
        self._pre_text: list[str] = []
        self._at_line_start: bool = True

    _LINE_COUNT_SUMMARY_RE = re.compile(r"^\d+\s+lines?\b|\(\d+\s+lines?\)")

    @staticmethod
    def _take_width(text: str, max_w: int) -> str:
        if max_w <= 0:
            return ""
        out_chars: list[str] = []
        cur_w = 0
        for ch in text:
            cw = display_width(ch)
            if cur_w + cw > max_w:
                break
            out_chars.append(ch)
            cur_w += cw
        return "".join(out_chars)

    @classmethod
    def _truncate_width(cls, text: str, max_w: int) -> str:
        if display_width(text) <= max_w:
            return text
        if max_w <= 3:
            return cls._take_width(text, max_w)
        return cls._take_width(text, max_w - 3).rstrip() + "..."

    @staticmethod
    def _normalize_desc(raw_desc: object) -> str:
        return re.sub(r"\s+", " ", str(raw_desc or "")).strip()

    @classmethod
    def _has_line_count_summary(cls, tag: str, desc: str) -> bool:
        return tag == "python" or bool(cls._LINE_COUNT_SUMMARY_RE.search(desc))

    @classmethod
    def _format_op_desc(cls, info: dict[str, object], avail: int) -> str:
        if avail <= 0:
            return ""
        desc = cls._normalize_desc(info.get("desc"))
        if not desc:
            return ""
        if display_width(desc) <= avail:
            return desc
        if avail < 4:
            return ""
        tag = str(info.get("tag") or "")
        try:
            start_line = int(info.get("line") or 0)
            end_line = int(info.get("end_line") or 0)
        except (TypeError, ValueError):
            start_line = 0
            end_line = 0
        if start_line > 0 and end_line > start_line and not cls._has_line_count_summary(tag, desc):
            span_lines = end_line - start_line + 1
            tail = f"... ({span_lines} lines)"
            head = cls._take_width(desc, avail - display_width(tail)).rstrip()
            if display_width(head) > 0:
                return f"{head}{tail}"
        return cls._truncate_width(desc, avail)

    def _format_step_banner(self, step_num: int) -> str:
        info = self.step_map.get(step_num)
        if not info:
            return ""
        arrow = "▸" if _supports_utf8() else ">"
        tag = str(info.get("tag") or "")
        prefix = f"{arrow} [{step_num}/{self.total_steps}]"
        if tag:
            prefix = f"{prefix} [{tag}]"
        max_cols = _hr_width()
        avail = max_cols - display_width(prefix) - 1
        desc = self._format_op_desc(info, avail)
        line = f"{prefix} {desc}" if desc else prefix
        line = self._truncate_width(line, max_cols)
        return f"{theme_paint(line, 'muted')}\n"

    def _format_step_done(
        self,
        step_num: int,
        elapsed: float,
        failed: bool = False,
        collapsed: bool = False,
    ) -> str:
        info = self.step_map.get(step_num)
        if info is None:
            return ""
        dur_str = format_duration(elapsed)
        mark = ("✗" if failed else "✓") if _supports_utf8() else ("x" if failed else "+")
        if collapsed:
            tag = str(info.get("tag") or "")
            prefix = f"{mark} [{step_num}/{self.total_steps}]"
            if tag:
                prefix = f"{prefix} [{tag}]"
            suffix = f"({dur_str})"
            max_cols = _hr_width()
            avail = max_cols - display_width(prefix) - display_width(suffix) - 2
            desc = self._format_op_desc(info, avail)
            line = f"{prefix} {desc} {suffix}" if desc else f"{prefix} {suffix}"
            line = self._truncate_width(line, max_cols)
            ctrl = "\033[1A\r\033[2K"
        else:
            line = f"{mark} [{step_num}/{self.total_steps}] ({dur_str})"
            ctrl = ""
        return f"{ctrl}{theme_paint(line, 'err' if failed else 'muted')}\n"

    def _start_step(self, step_num: int) -> str:
        now = float(self._clock())
        parts: list[str] = []
        if self.active_step is not None and self._active_started is not None:
            elapsed = max(0.0, now - self._active_started)
            self.step_durations[self.active_step] = (
                self.step_durations.get(self.active_step, 0.0) + elapsed
            )
            if self._runs:
                self._runs[-1]["duration"] = float(self._runs[-1]["duration"]) + elapsed
            collapsed = self._is_tty and not self._active_has_output
            done_line = self._format_step_done(
                self.active_step, elapsed, collapsed=collapsed
            )
            if done_line:
                parts.append(done_line)
        self.active_step = step_num
        self._active_started = now
        self._active_has_output = False
        self._runs.append({"step": step_num, "duration": 0.0, "chunks": []})
        banner = self._format_step_banner(step_num)
        if banner:
            parts.append(banner)
        return "".join(parts)

    def _note_out(self, text: str) -> None:
        if not text:
            return
        if self.active_step is not None:
            self._active_has_output = True
            if self._runs:
                chunks = self._runs[-1]["chunks"]
                if isinstance(chunks, list):
                    chunks.append(text)
        else:
            self._pre_text.append(text)
        self._at_line_start = text.endswith("\n")

    def _possible_marker_tail_index(self, s: str) -> int | None:
        idx = s.find(self.marker_prefix)
        if idx != -1:
            return idx
        pfx = self.marker_prefix
        max_k = min(len(pfx) - 1, len(s))
        for k in range(max_k, 0, -1):
            if s.endswith(pfx[:k]):
                return len(s) - k
        return None

    def feed_events(self, text: str) -> list[tuple[str, str]]:
        self.buf += text
        events: list[tuple[str, str]] = []
        while "\n" in self.buf:
            line, rest = self.buf.split("\n", 1)
            self.buf = rest
            m = self._marker_re.match(line)
            if m:
                lead, step_s = m.group(1), m.group(2)
                if lead:
                    self._note_out(lead + "\n")
                    events.append(("out", lead + "\n"))
                elif not self._at_line_start:
                    self._note_out("\n")
                    events.append(("out", "\n"))
                prog = self._start_step(int(step_s))
                if prog:
                    events.append(("prog", prog))
            else:
                self._note_out(line + "\n")
                events.append(("out", line + "\n"))
        if self.buf:
            tail_idx = self._possible_marker_tail_index(self.buf)
            if tail_idx is None:
                self._note_out(self.buf)
                events.append(("out", self.buf))
                self.buf = ""
            elif tail_idx > 0:
                lead_chunk = self.buf[:tail_idx]
                self.buf = self.buf[tail_idx:]
                self._note_out(lead_chunk)
                events.append(("out", lead_chunk))
        return events

    def feed(self, text: str) -> tuple[str, str]:
        out_parts: list[str] = []
        prog_parts: list[str] = []
        for kind, chunk in self.feed_events(text):
            if kind == "prog":
                prog_parts.append(chunk)
            else:
                out_parts.append(chunk)
        return "".join(out_parts), "".join(prog_parts)

    def flush(self, rc: int = 0) -> tuple[str, str]:
        rem_out = ""
        prog_parts: list[str] = []
        if self.buf:
            rem = self.buf
            self.buf = ""
            m = self._marker_re.match(rem)
            if m:
                lead, step_s = m.group(1), m.group(2)
                if lead:
                    self._note_out(lead + "\n")
                    rem_out = lead + "\n"
                elif not self._at_line_start:
                    self._note_out("\n")
                    rem_out = "\n"
                prog = self._start_step(int(step_s))
                if prog:
                    prog_parts.append(prog)
            else:
                self._note_out(rem)
                rem_out = rem
        if self.active_step is not None and self._active_started is not None:
            elapsed = max(0.0, float(self._clock()) - self._active_started)
            self.step_durations[self.active_step] = (
                self.step_durations.get(self.active_step, 0.0) + elapsed
            )
            if self._runs:
                self._runs[-1]["duration"] = float(self._runs[-1]["duration"]) + elapsed
            collapsed = self._is_tty and not self._active_has_output
            done_line = self._format_step_done(
                self.active_step, elapsed, failed=(rc != 0), collapsed=collapsed
            )
            if done_line:
                prog_parts.append(done_line)
            self._active_started = None
        return rem_out, "".join(prog_parts)

    def clear_captured_output(self) -> None:
        self._pre_text.clear()
        for run in self._runs:
            run["chunks"] = []

    def filter_captured_output(self, filter_fn: object) -> None:
        pre_raw = _clean_out_text("".join(self._pre_text))
        if pre_raw:
            filt_pre, ok_pre = filter_fn(pre_raw)  # type: ignore[operator]
            self._pre_text = [filt_pre] if (ok_pre and filt_pre) else []
        else:
            self._pre_text = []
        for run in self._runs:
            chunks = run.get("chunks")
            raw_s = "".join(chunks) if isinstance(chunks, list) else ""
            op_raw = _clean_out_text(raw_s)
            if op_raw:
                filt_text, ok = filter_fn(op_raw)  # type: ignore[operator]
                new_chunks = [filt_text] if (ok and filt_text) else []
            else:
                new_chunks = []
            run["chunks"] = new_chunks

    def operation_timings(self, total_chars: int | None = None) -> list[dict[str, object]]:
        raw_pre = "".join(self._pre_text)
        if raw_pre and not raw_pre.endswith("\n"):
            raw_pre += "\n"
        pre = count_tokens(_clean_out_text(raw_pre).encode("utf-8"))
        pos = self.line_base + int(pre["lines"])
        total = int(total_chars or 0)
        completed_runs = (
            self._runs[:-1]
            if (self._runs and self._active_started is not None)
            else self._runs
        )

        segments: list[dict[str, object]] = []
        for run in completed_runs:
            step_num = int(run["step"])
            dur = float(run["duration"])
            chunks = run.get("chunks")
            raw_op = "".join(chunks) if isinstance(chunks, list) else ""
            if raw_op and not raw_op.endswith("\n"):
                raw_op += "\n"
            text = _clean_out_text(raw_op)
            has_lines = int(count_tokens(text.encode("utf-8"))["lines"]) > 0

            prev_idx: int | None = None
            for idx in range(len(segments) - 1, -1, -1):
                if int(segments[idx]["step"]) == step_num:
                    prev_idx = idx
                    break
            if prev_idx is None:
                segments.append(
                    {"step": step_num, "duration": dur, "text": text, "has_lines": has_lines}
                )
                continue

            prev = segments[prev_idx]
            intervening_out = any(bool(seg["has_lines"]) for seg in segments[prev_idx + 1 :])
            if not intervening_out:
                prev["duration"] = float(prev["duration"]) + dur
                prev["text"] = str(prev["text"]) + text
                prev["has_lines"] = bool(prev["has_lines"]) or has_lines
            elif not has_lines:
                prev["duration"] = float(prev["duration"]) + dur
            elif not bool(prev["has_lines"]):
                moved_dur = float(prev["duration"]) + dur
                del segments[prev_idx]
                segments.append(
                    {"step": step_num, "duration": moved_dur, "text": text, "has_lines": True}
                )
            else:
                segments.append(
                    {"step": step_num, "duration": dur, "text": text, "has_lines": True}
                )

        timings: list[dict[str, object]] = []
        for seg in segments:
            step_num = int(seg["step"])
            info = self.step_map.get(step_num) or {}
            text = str(seg["text"])
            st = count_tokens(text.encode("utf-8"))
            lines = int(st["lines"])
            chars = int(st["chars"])
            line_no = int(info.get("line") or 0)
            entry: dict[str, object] = {
                "step": step_num,
                "tag": str(info.get("tag") or ""),
                "desc": str(info.get("desc") or "").replace("\n", " ").strip(),
                "duration_ms": int(round(float(seg["duration"]) * 1000.0)),
                "line": line_no,
                "end_line": int(info.get("end_line") or line_no),
                "lines": lines,
                "chars": chars,
                "bytes": int(st["bytes"]),
                "gpt": int(st["gpt"]),
                "claude": int(st["claude"]),
                "share_pct": round(100.0 * chars / total, 1) if total > 0 else 0.0,
            }
            if lines > 0:
                entry["out_line_start"] = pos + 1
                entry["out_line_end"] = pos + lines
            pos += lines
            timings.append(entry)
        return timings


def _prepare_progress_script(
    script_text: str,
    step_dir: Path,
    step_lines: list[dict[str, object]],
    shell_bin: str,
    work_dir: Path,
    pre_run_prologue: str = "",
) -> Path | None:
    if not step_lines:
        return None
    inst_text = instrument_script_for_progress(script_text, step_lines=step_lines)
    if inst_text == script_text:
        return None
    full_inst_text = pre_run_prologue + inst_text if pre_run_prologue else inst_text
    fd, tmp_name = tempfile.mkstemp(prefix=".progress_", suffix=".sh", dir=step_dir)
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(full_inst_text)
        os.chmod(tmp_path, 0o600)
        chk_cmd = [shell_bin, "-n", str(tmp_path)]
        chk = subprocess.run(
            chk_cmd,
            cwd=work_dir,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        if chk.returncode != 0:
            tmp_path.unlink(missing_ok=True)
            return None
        return tmp_path
    except Exception:
        tmp_path.unlink(missing_ok=True)
        return None


def _prepare_pre_run_script(
    script_text: str,
    step_dir: Path,
    pre_run_prologue: str,
) -> Path:
    fd, tmp_name = tempfile.mkstemp(prefix=".prerun_", suffix=".sh", dir=step_dir)
    tmp_path = Path(tmp_name)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(pre_run_prologue + script_text)
    os.chmod(tmp_path, 0o600)
    return tmp_path


def _script_syntax_context(script_path: Path, msg: str) -> list[str]:
    """Code snippet (+-2 lines) and escaping hints for a shell syntax failure."""
    out: list[str] = []
    m = re.search(r"line (\d+)", msg) or re.search(r"At line:(\d+)", msg)
    try:
        lines = script_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        lines = []
    if m and lines:
        lineno = min(max(1, int(m.group(1))), len(lines))
        out.append(f"Context (line {lineno}):")
        for n in range(max(1, lineno - 2), min(len(lines), lineno + 2) + 1):
            mark = ">" if n == lineno else " "
            out.append(f"{mark} {n:>3} | {lines[n - 1]}")
    low = msg.lower()
    if "here-document" in low or "unexpected end of file" in low or "unexpected eof" in low:
        out.append(
            "Hint: check that every heredoc terminator is alone at column 0, quotes are balanced, "
            "and no triple backticks or paired dollar signs appear inside the block"
        )
    return out


def _validate_step_script_syntax(
    label: str,
    script_path: Path,
    out_path: Path,
    work_dir: Path,
    shell_bin: str,
    sdir: Path,
    headless: bool = False,
    footer_on_fail: str | None = None,
    renumbered_from: str | None = None,
    reasoning: str | None = None,
    protocol_notes: list[str] | None = None,
    reply_transport: str | None = None,
    protocol_violations: dict[str, object] | None = None,
    proposed_sha256: str | None = None,
) -> int:
    chk_cmd = [shell_bin, "-n", str(script_path)]
    chk = subprocess.run(
        chk_cmd,
        cwd=work_dir,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        check=False,
    )
    if chk.returncode == 0:
        return 0
    renum_note = (
        f"[{label}] Note: renumbered from {renumbered_from} to {label}; continue sequentially after {label}.\n"
        if renumbered_from else ""
    )
    extra_notes = "".join(n if n.endswith("\n") else n + "\n" for n in (protocol_notes or []))
    start_line = f"[{label}] START\n{renum_note}{extra_notes}\n"
    msg = chk.stdout or "syntax check failed\n"
    ctx_lines = _script_syntax_context(script_path, msg)
    if ctx_lines:
        msg = msg if msg.endswith("\n") else msg + "\n"
        msg += "\n".join(ctx_lines) + "\n"
    end_line = f"[{label}] END (syntax error, exit {chk.returncode})\n"
    if footer_on_fail:
        end_line += footer_on_fail if footer_on_fail.endswith("\n") else footer_on_fail + "\n"
    full_output = start_line + msg + end_line
    write_private(out_path, full_output, overwrite=True)
    write_step_meta(
        script_path.parent,
        duration_ms=0,
        exit_code=chk.returncode,
        outcome="syntax-error",
        reason=(msg.strip().splitlines() or [""])[0] or None,
        renumbered_from=renumbered_from,
        reasoning=reasoning,
        reply_transport=reply_transport,
        protocol_violations=protocol_violations,
        proposed_sha256=proposed_sha256,
    )
    if headless:
        sys.stdout.write(full_output)
        sys.stdout.flush()
        return chk.returncode
    err_lines = msg.rstrip("\n").splitlines() or ["syntax check failed"]
    box_lines = [
        f"Exit: {chk.returncode}",
        f"Script: {script_path}",
        f"Output: {out_path}",
        f"Error: {err_lines[0]}",
        *(f"  {eline}" for eline in err_lines[1:]),
    ]
    can_prompt_clip = (
        not in_run_block()
        and sys.stdout.isatty()
        and clipboard_mode() == "prompt"
        and clipboard_command(out_path) is not None
    )
    if can_prompt_clip:
        offer_clipboard_copy(label, out_path, rc=chk.returncode, title_kind="SYNTAX ERROR", extra_lines=box_lines, sdir=sdir)
    else:
        full_body = build_box_body_lines(
            out_path,
            rc=chk.returncode,
            stats=stats_line(out_path),
            extra_lines=box_lines,
            label=label,
            sdir=sdir,
            title_kind="SYNTAX ERROR",
            max_width=max(24, card_content_cols()),
        )
        sys.stdout.write(format_info_box("SYNTAX ERROR", full_body) + "\n")
        sys.stdout.flush()
        if not in_run_block():
            offer_clipboard_copy(label, out_path, rc=chk.returncode, title_kind="SYNTAX ERROR", extra_lines=box_lines, sdir=sdir)
    return chk.returncode


def _persist_step_reasoning(step_dir: Path, reasoning: str | None) -> str | None:
    clean = (reasoning or "").strip()
    if not clean:
        return None
    step_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    write_private(step_dir / STEP_PLAN_FILE, clean + "\n", overwrite=True)
    return clean


def _persist_step_reply_raw(step_dir: Path, reply_raw: str | None) -> None:
    """Save the incoming model reply verbatim to <step>/reply.raw (no-op for manual blocks)."""
    if reply_raw is None:
        return
    step_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    write_private(step_dir / STEP_REPLY_RAW_FILE, reply_raw, overwrite=True)


# Signals sent to an interrupted step group, one per grace period.
_INTERRUPT_LADDER = (signal.SIGINT, signal.SIGTERM, signal.SIGKILL)
STEP_INTERRUPTED_EXIT = 130


def _set_tty_foreground(fd: int, pgid: int) -> bool:
    """Make `pgid` the foreground group of terminal `fd`, with SIGTTOU blocked so a background caller is not stopped."""
    old_mask = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTTOU})
    try:
        os.tcsetpgrp(fd, pgid)
        return True
    except OSError:
        return False
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, old_mask)


def _open_foreground_tty() -> int | None:
    """Descriptor of the controlling terminal when this process group owns its foreground, else None."""
    try:
        fd = os.open("/dev/tty", os.O_RDWR | os.O_NOCTTY)
    except OSError:
        return None
    try:
        if os.tcgetpgrp(fd) == os.getpgrp():
            return fd
    except OSError:
        pass
    os.close(fd)
    return None


def _step_child_preexec(take_terminal: bool) -> None:
    """Child side before exec: lead a new process group and, when asked, take the terminal foreground."""
    os.setpgid(0, 0)
    if take_terminal:
        try:
            fd = os.open("/dev/tty", os.O_RDWR | os.O_NOCTTY)
        except OSError:
            fd = None
        if fd is not None:
            _set_tty_foreground(fd, os.getpgrp())
            os.close(fd)
    signal.pthread_sigmask(signal.SIG_UNBLOCK, {signal.SIGTTOU})


class _StepExecution:
    """Child process of one step: spawn it, stream merged output through the progress filter, persist results.

    Output is echoed to stdout while the child runs.
    """

    def __init__(
        self,
        label: str,
        script_path: Path,
        out_path: Path,
        script_text: str,
        summary_obj: dict[str, object],
        *,
        work_dir: Path,
        sandbox_mode: str,
        mounts: list[Path],
        shell_bin: str,
        header_lines: list[str] | None = None,
        renumbered_from: str | None = None,
        protocol_notes: list[str] | None = None,
        reasoning: str | None = None,
        reply_transport: str | None = None,
        protocol_violations: dict[str, object] | None = None,
        footer_on_fail: str | None = None,
        proposed_sha256: str | None = None,
    ) -> None:
        self.label = label
        self.script_path = script_path
        self.out_path = out_path
        self.step_dir = script_path.parent
        self.sdir = self.step_dir.parent
        self.script_text = script_text
        self.script_sha256 = _sha256_text(script_text)
        self.proposed_sha256 = proposed_sha256 or self.script_sha256
        self.summary_obj = summary_obj
        self.work_dir = work_dir
        self.sandbox_mode = sandbox_mode
        self.mounts = mounts
        self.shell_bin = shell_bin
        self.header_lines = list(header_lines or [])
        self.renumbered_from = renumbered_from
        self.reasoning = reasoning
        self.reply_transport = reply_transport
        self.protocol_violations = protocol_violations
        self.footer_on_fail = footer_on_fail
        self.headless = os.environ.get("RUN_BLOCK_HEADLESS") == "1"
        self.log_chunks: list[str] = [f"[{label}] START\n"]
        if renumbered_from:
            self.log_chunks.append(
                f"[{label}] Note: renumbered from {renumbered_from} to {label}; continue sequentially after {label}.\n"
            )
        for note_ln in protocol_notes or []:
            self.log_chunks.append(note_ln if note_ln.endswith("\n") else note_ln + "\n")
        self.log_chunks.extend(self.header_lines)
        self.log_chunks.append("\n")
        self.pre_child_count = len(self.log_chunks)
        self.progress: _ProgressLineFilter | None = None
        self.proc = None
        self.fd: int | None = None
        self.eof = False
        self.started: float | None = None
        self.rc: int | None = None
        self.duration_s = 0.0
        self.op_timings: list[dict[str, object]] = []
        self.failed_step: int | None = None
        self.full_output = ""
        self.ansi_output = ""
        self.revision = 0
        self.end_line = ""
        self.stdin_diag_lines: list[str] = []
        self.pi_warn_line = ""
        self.pre_run_cmd = get_session_pre_run(self.sdir)
        self.post_run_cmd = get_session_post_run(self.sdir)
        self._tty_in = None
        self._tmp_progress: Path | None = None
        self._bundle_snapshot: bytes | None = None
        self.interrupt_count = 0
        self.interrupted = False
        self._grace_s = interrupt_grace_s()
        self._kill_stage = 0
        self._kill_deadline: float | None = None
        self._wake_r: int | None = None
        self._wake_w: int | None = None
        self._prev_sigint: object = None
        self._sigint_installed = False
        self._fg_tty: int | None = None
        self._ttou_mask: set | None = None

    def _echo(self, *chunks: str) -> None:
        text = "".join(chunks)
        if text:
            sys.stdout.write(text)
            sys.stdout.flush()

    def _close_tty_in(self) -> None:
        if self._tty_in is not None:
            self._tty_in.close()
            self._tty_in = None

    def _open_pty(self) -> tuple[int | None, int | None]:
        if not HAS_PTY:
            return None, None
        if not (sys.stdout.isatty() and not no_clipboard() and not self.headless):
            return None, None
        master_fd: int | None = None
        slave_fd: int | None = None
        try:
            self._tty_in = open("/dev/tty", "rb", buffering=0)
            master_fd, slave_fd = pty.openpty()
            attrs = termios.tcgetattr(slave_fd)
            attrs[1] &= ~termios.ONLCR
            termios.tcsetattr(slave_fd, termios.TCSANOW, attrs)
            return master_fd, slave_fd
        except OSError:
            for fd in (master_fd, slave_fd):
                if fd is not None:
                    os.close(fd)
            self._close_tty_in()
            return None, None

    def start(self) -> None:
        """Prepare the progress-instrumented script and spawn the child on one merged output descriptor."""
        if self.headless:
            self._echo("".join(self.log_chunks))
        elif self.header_lines:
            self._echo("".join(self.header_lines) + "\n")
        pre_run_prologue = _format_pre_run_prologue(self.label, self.pre_run_cmd) if self.pre_run_cmd else ""
        exec_cmd = [self.shell_bin, str(self.script_path)]
        step_lines = list(self.summary_obj.get("operation_steps") or [])
        use_progress = (
            not self.headless
            and not in_run_block()
            and sys.stdout.isatty()
            and get_setting("progress")[0] != "false"
            and bool(step_lines)
        )
        if use_progress:
            self._tmp_progress = _prepare_progress_script(
                self.script_text,
                self.step_dir,
                step_lines,
                self.shell_bin,
                self.work_dir,
                pre_run_prologue=pre_run_prologue,
            )
            if self._tmp_progress is not None:
                step_map = {int(s["step"]): s for s in step_lines if s.get("step")}
                self.progress = _ProgressLineFilter(step_map, len(step_lines))
                self.progress.line_base = sum(c.count("\n") for c in self.log_chunks)
                exec_cmd = [self.shell_bin, str(self._tmp_progress)]
        if self._tmp_progress is None and pre_run_prologue:
            self._tmp_progress = _prepare_pre_run_script(
                self.script_text, self.step_dir, pre_run_prologue
            )
            exec_cmd = [self.shell_bin, str(self._tmp_progress)]
        bundle_file = self.sdir / "0"
        self._bundle_snapshot = bundle_file.read_bytes() if bundle_file.is_file() else None
        pager_cmd, _ = get_setting("pager")
        pager_env = {k: pager_cmd for k in CHILD_PAGER_ENV_VARS} if pager_cmd else {}
        child_env = scrub_child_env(
            {
                **os.environ,
                **pager_env,
                **step_env_defaults(os.environ),
                "IN_RUN_BLOCK": "1",
                "RUN_BLOCK_PARENT_SESSION": self.sdir.name,
                "RUN_BLOCK_PARENT_STEP": self.step_dir.name,
            },
            self.sandbox_mode,
        )
        exec_cmd = build_sandbox_exec(
            exec_cmd, work_dir=self.work_dir, base_dir=ensure_base(), sandbox_mode=self.sandbox_mode, mounts=self.mounts
        )
        master_fd, slave_fd = self._open_pty()
        take_terminal = self._install_interrupt_handling()

        def _preexec() -> None:
            _step_child_preexec(bool(take_terminal))

        preexec = None if take_terminal is None else _preexec
        self.started = time.monotonic()
        if master_fd is not None and slave_fd is not None:
            child_stdin = self._tty_in if self._tty_in is not None else slave_fd
            try:
                self.proc = subprocess.Popen(
                    exec_cmd,
                    cwd=self.work_dir,
                    stdin=child_stdin,
                    stdout=slave_fd,
                    stderr=slave_fd,
                    env=child_env,
                    close_fds=True,
                    preexec_fn=preexec,
                )
            except BaseException:
                os.close(master_fd)
                raise
            finally:
                os.close(slave_fd)
            self.fd = master_fd
            self._after_spawn()
            return
        out_r, out_w = os.pipe()
        try:
            self.proc = subprocess.Popen(
                exec_cmd,
                cwd=self.work_dir,
                stdin=subprocess.DEVNULL,
                stdout=out_w,
                stderr=out_w,
                env=child_env,
                preexec_fn=preexec,
            )
        except BaseException:
            os.close(out_r)
            raise
        finally:
            os.close(out_w)
        self.fd = out_r
        self._after_spawn()

    def _after_spawn(self) -> None:
        """Apply a SIGINT that arrived while the child was being spawned."""
        if self.interrupt_count:
            self._escalate(force=self.interrupt_count > 1)

    def _install_interrupt_handling(self) -> bool | None:
        """Route SIGINT to the step group while it runs.

        Returns None when no handler can be installed (the child then keeps the legacy shared process group),
        otherwise whether the child takes the terminal foreground from this process.
        """
        try:
            self._prev_sigint = signal.signal(signal.SIGINT, self._on_sigint)
        except ValueError:
            return None
        self._sigint_installed = True
        self._wake_r, self._wake_w = os.pipe()
        os.set_blocking(self._wake_w, False)
        self._fg_tty = _open_foreground_tty()
        if self._fg_tty is None:
            return False
        self._ttou_mask = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTTOU})
        return True

    def _release_interrupt_handling(self) -> None:
        """Hand the terminal foreground back, restore SIGTTOU and the previous SIGINT handler (idempotent)."""
        if self._fg_tty is not None:
            _set_tty_foreground(self._fg_tty, os.getpgrp())
            os.close(self._fg_tty)
            self._fg_tty = None
        if self._ttou_mask is not None:
            signal.pthread_sigmask(signal.SIG_SETMASK, self._ttou_mask)
            self._ttou_mask = None
        if self._sigint_installed:
            prev = self._prev_sigint
            signal.signal(signal.SIGINT, prev if prev is not None else signal.SIG_DFL)
            self._sigint_installed = False
        for fd in (self._wake_r, self._wake_w):
            if fd is not None:
                with contextlib.suppress(OSError):
                    os.close(fd)
        self._wake_r = self._wake_w = None

    def _on_sigint(self, _signum: int, _frame: object) -> None:
        self.interrupt_count += 1
        if self.proc is not None:
            self._escalate(force=self.interrupt_count > 1)
        if self._wake_w is not None:
            with contextlib.suppress(OSError):
                os.write(self._wake_w, b"\0")

    def _signal_group(self, sig: int) -> None:
        """Signal the step group; SIGCONT follows SIGINT and SIGTERM so a stopped (Ctrl+Z) step handles them."""
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(self.proc.pid, sig)
            if sig != signal.SIGKILL:
                os.killpg(self.proc.pid, signal.SIGCONT)

    def _escalate(self, *, force: bool = False) -> None:
        """Send the next interrupt signal to the step group (straight to SIGKILL when forced or grace is 0)."""
        last = len(_INTERRUPT_LADDER) - 1
        if self._kill_stage > last:
            return
        if force or self._grace_s <= 0:
            self._kill_stage = last
        sig = _INTERRUPT_LADDER[self._kill_stage]
        self._kill_stage += 1
        self._kill_deadline = time.monotonic() + self._grace_s if self._kill_stage <= last else None
        self._signal_group(sig)

    def _wait_child(self) -> int:
        """Drain the output and wait for the child, escalating the interrupt when a grace deadline passes."""
        while True:
            if self._kill_deadline is not None and time.monotonic() >= self._kill_deadline:
                self._escalate()
            timeout = None if self._kill_deadline is None else max(0.0, self._kill_deadline - time.monotonic())
            if self.eof or self.fd is None:
                try:
                    return self.proc.wait(timeout=0.1 if timeout is None else min(timeout, 0.1))
                except subprocess.TimeoutExpired:
                    continue
            rlist = [self.fd] + ([self._wake_r] if self._wake_r is not None else [])
            ready, _, _ = select.select(rlist, [], [], timeout)
            if self._wake_r is not None and self._wake_r in ready:
                with contextlib.suppress(OSError):
                    os.read(self._wake_r, 64)
            if self.fd in ready:
                self.read_chunk()

    def fileno(self) -> int | None:
        """Descriptor to wait on for more output, or None once the output is exhausted."""
        return None if self.eof else self.fd

    def read_chunk(self) -> bool:
        """Read one chunk of merged child output; returns False once the output is exhausted."""
        if self.eof or self.fd is None:
            return False
        try:
            chunk = os.read(self.fd, 4096)
        except OSError:
            chunk = b""
        if not chunk:
            self.eof = True
            return False
        self.feed(chunk.decode("utf-8", "replace"))
        return True

    def feed(self, text: str) -> None:
        self.revision += 1
        if self.progress is None:
            self.log_chunks.append(text)
            if not self.post_run_cmd:
                self._echo(text)
            return
        events = self.progress.feed_events(text)
        self.log_chunks.extend(chunk for kind, chunk in events if kind == "out")
        if self.post_run_cmd:
            self._echo(*(chunk for kind, chunk in events if kind == "prog"))
        else:
            self._echo(*(chunk for _, chunk in events))

    def elapsed(self) -> float:
        return max(0.0, time.monotonic() - self.started) if self.started is not None else 0.0

    def _restore_bundle(self) -> None:
        snapshot = self._bundle_snapshot
        if snapshot is None:
            return
        bundle_file = self.sdir / "0"
        if bundle_file.is_file() and bundle_file.read_bytes() == snapshot:
            return
        write_private(bundle_file, snapshot.decode("utf-8", "replace"), overwrite=True)
        warn_msg = f"\n[{self.label}] SECURITY WARNING: block attempted to modify {bundle_file.name} (reverted)\n"
        self.log_chunks.append(warn_msg)
        if not self.post_run_cmd:
            self._echo(warn_msg)

    def finish(self) -> int:
        """Drain the output, wait for the child, persist <step>/out and meta.json; return the exit code."""
        rc = self._wait_child()
        self.duration_s = self.elapsed()
        self._release_interrupt_handling()
        self.interrupted = self.interrupt_count > 0 or rc == -signal.SIGINT
        if self.interrupted:
            rc = STEP_INTERRUPTED_EXIT
        self.close()
        if self.progress is not None:
            rem_out, rem_prog = self.progress.flush(rc=rc)
            pad = "\n" if rem_out and not rem_out.endswith("\n") else ""
            if rem_out:
                self.log_chunks.append(rem_out + pad)
            if self.post_run_cmd:
                self._echo(rem_prog)
            else:
                self._echo(rem_out, pad, rem_prog)
        self._restore_bundle()
        if self.log_chunks and not self.log_chunks[-1].endswith("\n"):
            self.log_chunks.append("\n")
            if not self.post_run_cmd:
                self._echo("\n")
        raw_child = "".join(self.log_chunks[self.pre_child_count:])
        captured = _clean_out_text(raw_child)
        captured_sgr = clean_terminal_text(raw_child, keep_sgr=True)
        if self.post_run_cmd:
            had_sgr = captured_sgr != captured
            captured, post_run_ok = run_bundle_post_run_filter(
                captured,
                self.post_run_cmd,
                label=self.label,
                work_dir=self.work_dir,
                shell_bin=self.shell_bin,
                sandbox_mode=self.sandbox_mode,
            )
            if captured and not captured.endswith("\n"):
                captured += "\n"
            if post_run_ok and had_sgr:
                filtered_sgr, sgr_ok = run_bundle_post_run_filter(
                    captured_sgr,
                    self.post_run_cmd,
                    label=self.label,
                    work_dir=self.work_dir,
                    shell_bin=self.shell_bin,
                    sandbox_mode=self.sandbox_mode,
                )
                if filtered_sgr and not filtered_sgr.endswith("\n"):
                    filtered_sgr += "\n"
                cleaned_sgr = clean_terminal_text(filtered_sgr, keep_sgr=True) if sgr_ok else ""
                if sgr_ok and _clean_out_text(cleaned_sgr) == captured:
                    captured_sgr = cleaned_sgr
                else:
                    captured_sgr = _reconcile_filtered_sgr_lines(captured, cleaned_sgr)
            else:
                captured_sgr = captured
            self.log_chunks[self.pre_child_count:] = [captured] if captured else []
            if self.progress is not None:
                if not post_run_ok:
                    self.progress.clear_captured_output()
                else:
                    self.progress.filter_captured_output(
                        lambda op_raw: run_bundle_post_run_filter(
                            op_raw,
                            self.post_run_cmd,
                            label=self.label,
                            work_dir=self.work_dir,
                            shell_bin=self.shell_bin,
                            sandbox_mode=self.sandbox_mode,
                        )
                    )
            self._echo(captured_sgr if (not self.headless and captured_sgr != captured) else captured)
        post: list[str] = []
        if rc != 0:
            self.stdin_diag_lines = _resolve_python_stdin_tracebacks(self.label, self.script_text, captured)
            post.extend(diag + "\n" for diag in self.stdin_diag_lines)
        self.pi_warn_line = _detect_output_prompt_injection_warning(self.label, captured) or ""
        if self.pi_warn_line:
            post.append(self.pi_warn_line)
        self.failed_step = self.progress.active_step if (rc != 0 and self.progress is not None) else None
        dur_str = format_duration(self.duration_s)
        if self.interrupted:
            end_detail = f"interrupted, exit {rc}, {dur_str}"
        else:
            end_detail = f"exit {rc}, {dur_str}" if rc != 0 else dur_str
        self.end_line = f"\n[{self.label}] END ({end_detail})\n"
        if rc != 0 and self.footer_on_fail:
            footer = self.footer_on_fail
            self.end_line += footer if footer.endswith("\n") else footer + "\n"
        post.append(self.end_line)
        pre = "".join(self.log_chunks[: self.pre_child_count])
        self.full_output = pre + captured + "".join(post)
        self.ansi_output = pre + captured_sgr + "".join(post) if captured_sgr != captured else ""
        if self.progress is not None:
            self.op_timings = self.progress.operation_timings(total_chars=len(self.full_output))
        write_step_meta(
            self.step_dir,
            duration_ms=int(round(self.duration_s * 1000.0)),
            exit_code=rc,
            outcome="interrupted" if self.interrupted else None,
            reason="interrupted by SIGINT" if self.interrupted else None,
            operations=self.op_timings,
            failed_step=self.failed_step,
            renumbered_from=self.renumbered_from,
            reasoning=self.reasoning,
            reply_transport=self.reply_transport,
            protocol_violations=self.protocol_violations,
            prompt_injection_warning=bool(self.pi_warn_line),
            proposed_sha256=self.proposed_sha256,
            script_sha256=self.script_sha256,
        )
        write_private(self.out_path, self.full_output)
        ansi_path = self.step_dir / STEP_OUT_ANSI_FILE
        if self.ansi_output:
            write_private(ansi_path, self.ansi_output, overwrite=True)
        else:
            ansi_path.unlink(missing_ok=True)
        try:
            update_session_stats(
                self.sdir,
                ok=(rc == 0),
                duration_s=float(self.duration_s or 0.0),
                interrupted=self.interrupted,
                is_fix="_" in self.step_dir.name,
                renumbered=bool(self.renumbered_from),
            )
        except OSError:
            pass
        self.rc = rc
        return rc

    def close(self) -> None:
        """Release the output descriptor, the terminal stdin handle, and the instrumented script copy."""
        self._release_interrupt_handling()
        if self.fd is not None:
            try:
                os.close(self.fd)
            except OSError:
                pass
            self.fd = None
        self.eof = True
        self._close_tty_in()
        if self._tmp_progress is not None:
            self._tmp_progress.unlink(missing_ok=True)
            self._tmp_progress = None


def _render_deferred_end_sessions(sdir: Path, step_dir: Path, *, headless: bool) -> None:
    """Render the END SESSION cards that `--done` queued inside the step, after its END STEP."""
    for card in pop_deferred_cards(step_dir):
        if card.get("kind") != "end_session":
            continue
        target_sdir = sdir.parent / str(card.get("session") or sdir.name)
        if target_sdir.is_dir():
            render_end_session_card(target_sdir, headless=headless)
            maybe_auto_archive_session(target_sdir)


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def run_script(
    label: str,
    script_path: Path,
    out_path: Path,
    header_lines: list[str] | None = None,
    auto_yes: bool = False,
    sandbox_override: str | None = None,
    footer_on_fail: str | None = None,
    renumbered_from: str | None = None,
    reasoning: str | None = None,
    protocol_notes: list[str] | None = None,
    reply_transport: str | None = None,
    protocol_violations: dict[str, object] | None = None,
) -> int:
    phase_bind(label)
    headless = os.environ.get("RUN_BLOCK_HEADLESS") == "1"
    step_dir = script_path.parent
    sdir = step_dir.parent
    clean_reasoning = _persist_step_reasoning(step_dir, reasoning) or _resolve_step_reasoning(step_dir=step_dir) or None
    work_dir = get_work_dir(sdir)
    sandbox_mode = get_sandbox_mode(sdir, override=sandbox_override)
    mounts = get_session_mounts(sdir)
    shell_bin, _ = get_setting("shell")
    script_text = script_path.read_text(encoding="utf-8")
    proposed_sha256 = str(read_step_meta(step_dir).get("proposed_sha256") or "") or _sha256_text(script_text)

    rc_syn = _validate_step_script_syntax(
        label,
        script_path,
        out_path,
        work_dir,
        shell_bin,
        sdir,
        headless=headless,
        footer_on_fail=footer_on_fail,
        renumbered_from=renumbered_from,
        reasoning=clean_reasoning,
        protocol_notes=protocol_notes,
        reply_transport=reply_transport,
        protocol_violations=protocol_violations,
        proposed_sha256=proposed_sha256,
    )
    if rc_syn != 0:
        return rc_syn

    aborted_marker = step_dir / "aborted"
    summary_obj = summarize_script_actions(script_text, work_dir=work_dir, mounts=mounts)
    summary_obj["sandbox"] = sandbox_mode
    if clean_reasoning:
        summary_obj["reasoning"] = clean_reasoning

    def _new_execution() -> _StepExecution:
        return _StepExecution(
            label,
            script_path,
            out_path,
            script_text,
            summary_obj,
            work_dir=work_dir,
            sandbox_mode=sandbox_mode,
            mounts=mounts,
            shell_bin=shell_bin,
            header_lines=header_lines,
            renumbered_from=renumbered_from,
            protocol_notes=protocol_notes,
            reasoning=clean_reasoning,
            reply_transport=reply_transport,
            protocol_violations=protocol_violations,
            footer_on_fail=footer_on_fail,
            proposed_sha256=proposed_sha256,
        )

    approved, abort_reason = confirm_execution(
        label,
        script_text,
        summary=summary_obj,
        script_path=script_path,
        auto_yes=(auto_yes or headless),
    )
    if not approved:
        write_private(aborted_marker, "aborted\n", overwrite=True)
        user_aborted = abort_reason == "USER_ABORTED"
        reason_str = abort_reason or f"aborted by user (re-run with: {prog_name()} --retry {label})"
        write_step_meta(
            step_dir,
            duration_ms=0,
            exit_code=130,
            outcome="aborted",
            reason=None if user_aborted else reason_str,
            renumbered_from=renumbered_from,
            reasoning=clean_reasoning,
            reply_transport=reply_transport,
            protocol_violations=protocol_violations,
        )
        if user_aborted:
            return 130
        return not_run_exit(
            label, sdir, step_dir.name, out_path, f"[{label}] NOT RUN: {reason_str}", rc=130, headless=headless,
            outcome=None,
        )
    aborted_marker.unlink(missing_ok=True)
    clean_reasoning = _resolve_step_reasoning(step_dir=step_dir) or clean_reasoning
    if clean_reasoning:
        summary_obj["reasoning"] = clean_reasoning

    if script_path.is_file():
        updated_text = script_path.read_text(encoding="utf-8")
        if updated_text != script_text:
            script_text = updated_text
            rc_syn = _validate_step_script_syntax(
                label,
                script_path,
                out_path,
                work_dir,
                shell_bin,
                sdir,
                headless=headless,
                footer_on_fail=footer_on_fail,
                renumbered_from=renumbered_from,
                reasoning=clean_reasoning,
                protocol_notes=protocol_notes,
                reply_transport=reply_transport,
                protocol_violations=protocol_violations,
                proposed_sha256=proposed_sha256,
            )
            if rc_syn != 0:
                return rc_syn
            summary_obj = summarize_script_actions(script_text, work_dir=work_dir, mounts=mounts)
            summary_obj["sandbox"] = sandbox_mode
            if clean_reasoning:
                summary_obj["reasoning"] = clean_reasoning

    exe = _new_execution()
    phase_running()
    try:
        exe.start()
        rc = exe.finish()
    finally:
        exe.close()
    duration_s = exe.duration_s
    op_timings = exe.op_timings
    failed_step = exe.failed_step
    full_output = exe.full_output
    end_line = exe.end_line
    stdin_diag_lines = exe.stdin_diag_lines
    pi_warn_line = exe.pi_warn_line
    clip_target = resolve_clipboard_target(out_path, full_output)
    if headless:
        if stdin_diag_lines:
            sys.stdout.write("".join(d + "\n" for d in stdin_diag_lines))
        if pi_warn_line:
            sys.stdout.write(pi_warn_line)
        sys.stdout.write(end_line)
        sys.stdout.flush()
    elif (
        in_run_block()
        or not sys.stdout.isatty()
        or clipboard_mode() != "prompt"
        or clipboard_command(clip_target) is None
    ):
        end_body = build_box_body_lines(
            clip_target,
            rc=rc,
            stats=stats_line(clip_target),
            label=label,
            sdir=sdir,
            duration_s=duration_s,
            op_timings=op_timings,
            failed_step=failed_step,
            title_kind="END STEP",
        )
        sys.stdout.write("\n" + format_info_box("END STEP", end_body) + "\n")
        sys.stdout.flush()
    if not headless:
        offer_clipboard_copy(
            label,
            out_path,
            rc=rc,
            duration_s=duration_s,
            op_timings=op_timings,
            failed_step=failed_step,
            sdir=sdir,
        )
    _render_deferred_end_sessions(sdir, step_dir, headless=headless)
    return rc


def decide_session_reopen(label: str, sdir: Path, auto_yes: bool, headless: bool) -> bool | None:
    """Reopen a completed session: True reopened, False declined, None when no TTY allows asking."""
    session = sdir.name
    if auto_yes or headless or auto_confirm_reopen():
        clear_session_completed(sdir)
        return True
    if not sys.stdout.isatty():
        return None
    meta = read_session_meta(sdir)

    def _completed_lines() -> list[str]:
        hdr = format_session_header_lines(label=label, sdir=sdir)
        comp_lines = [f"Completed: {meta.get('completed_at') or 'unknown'}"]
        if meta.get("completed_note"):
            comp_lines.append(f"Note: {meta['completed_note']}")
        return [*hdr, "", *comp_lines]

    phase_waiting("reopen")
    choice = prompt_yes_no_box(
        "SESSION COMPLETED",
        _completed_lines(),
        f"Reopen session {session}?",
        default_yes=False,
        yes_status="✓ Session reopened.",
        no_status="✗ Session stays completed.",
        content_builder=_completed_lines,
        label=label,
        sdir=sdir,
    )
    if choice is True:
        clear_session_completed(sdir)
        return True
    return False


def _guard_completed_session(
    label: str,
    sdir: Path,
    step_name: str,
    out_path: Path,
    headless: bool,
    fix_target: str | None = None,
    auto_yes: bool = False,
) -> int | None:
    phase_bind(label)
    if is_session_cancelled(sdir):
        step_dir = _step_dir(sdir, step_name)
        existed = step_dir.exists()
        rc_out = not_run_exit(
            label, sdir, step_name, out_path, f"[{label}] NOT RUN: session {sdir.name} is cancelled",
            rc=2, headless=headless, fix_target=fix_target,
        )
        if not existed:
            shutil.rmtree(step_dir, ignore_errors=True)
        return rc_out
    if not is_session_completed(sdir):
        return None
    session = sdir.name
    decision = decide_session_reopen(label, sdir, auto_yes, headless)
    if decision:
        return None
    if decision is False:
        rc = 130
        reason = f"session {session} is marked as completed (not reopened)"
    else:
        rc = 2
        reason = f"session {session} is marked as completed (pass -y/--yes to reopen and run)"
    step_dir = _step_dir(sdir, step_name)
    existed = step_dir.exists()
    rc_out = not_run_exit(
        label, sdir, step_name, out_path, f"[{label}] NOT RUN: {reason}", rc=rc, headless=headless, fix_target=fix_target
    )
    if not existed:
        shutil.rmtree(step_dir, ignore_errors=True)
    return rc_out


def _reject_nested_step_execution(action: str) -> int:
    prog = prog_name()
    parent_ref = parent_run_block_ref()
    where = f" (active step: {parent_ref[0]}/{parent_ref[1]})" if parent_ref else ""
    sys.stderr.write(
        f"{prog}: cannot run {action} from inside a running block{where}\n"
    )
    sys.stderr.flush()
    return 2


def _merge_protocol_violation_dicts(
    primary: dict[str, object] | None,
    secondary: dict[str, object] | None,
) -> dict[str, object] | None:
    if not primary and not secondary:
        return None
    p = dict(primary or {})
    s = dict(secondary or {})
    merged: dict[str, object] = {
        "ignored_trailing_blocks": int(p.get("ignored_trailing_blocks") or 0)
        + int(s.get("ignored_trailing_blocks") or 0),
        "ignored_trailing_refs": list(p.get("ignored_trailing_refs") or [])
        + list(s.get("ignored_trailing_refs") or []),
        "duplicate_count": int(p.get("duplicate_count") or 0) + int(s.get("duplicate_count") or 0),
        "glued_fence": bool(p.get("glued_fence") or s.get("glued_fence")),
        "trailing_prose": "\n".join(
            t for t in (
                str(p.get("trailing_prose") or "").strip(),
                str(s.get("trailing_prose") or "").strip(),
            ) if t
        ),
        "repaired": bool(p.get("repaired") or s.get("repaired")),
        "had_wrapper": bool(p.get("had_wrapper") or s.get("had_wrapper")),
        "wrapped_tool_script": bool(p.get("wrapped_tool_script") or s.get("wrapped_tool_script")),
    }
    return merged


_STEP_RESET_FILES = (
    "out", "meta.json", "error", "aborted", "block.orig.sh", "fix.orig.py", "out.orig",
    STEP_PROMPT_FILE, STEP_REPLY_RAW_FILE, STEP_OUT_ANSI_FILE,
)


def _reset_step_artifacts(step_dir: Path) -> None:
    for name in _STEP_RESET_FILES:
        (step_dir / name).unlink(missing_ok=True)


def _step_exists_conflict(label: str, out_path: Path, append_label: str) -> dict[str, object]:
    return {
        "reason": f"{label} already exists",
        "not_run": f"step already exists — output: {out_path}",
        "append_label": append_label,
        "allow_overwrite": True,
        "copy_path": str(out_path) if out_path.is_file() else None,
    }


def _detect_step_conflict(
    sdir: Path,
    label: str,
    step_num: int,
    script_path: Path,
    out_path: Path,
    *,
    check_previous: bool,
) -> dict[str, object] | None:
    session = label.split("/", 1)[0]
    if script_path.exists() or out_path.exists():
        return _step_exists_conflict(label, out_path, f"{session}/{next_free_step(sdir)}")
    if check_previous and step_num > 1 and not _find_step_script(sdir, str(step_num - 1)).exists():
        prev_label = f"{session}/{step_num - 1}"
        return {
            "reason": f"previous step {prev_label} has not run yet",
            "not_run": f"previous step {prev_label} has not been run yet",
            "append_label": f"{session}/{next_free_step(sdir)}",
            "allow_overwrite": False,
        }
    return None


def _resolve_step_conflict(
    label: str,
    sdir: Path,
    payload: str,
    conflict: dict[str, object],
    reasoning: str | None,
    sandbox_override: str | None,
    *,
    pending_name: str = "block.sh",
) -> tuple[str, str]:
    pending_dir = sdir / f".pending-{label.split('/', 1)[1]}"
    pending_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    pending = pending_dir / pending_name
    try:
        write_private(pending, payload, overwrite=True)
        summary: dict[str, object] | None = None
        if pending_name == "block.sh":
            summary = summarize_script_actions(payload, work_dir=get_work_dir(sdir), mounts=get_session_mounts(sdir))
            summary["sandbox"] = get_sandbox_mode(sdir, override=sandbox_override)
            if reasoning:
                summary["reasoning"] = reasoning
        approved, choice = confirm_execution(
            label, payload, summary=summary, script_path=pending, reasoning=reasoning, conflict=conflict
        )
        new_payload = pending.read_text(encoding="utf-8") if pending.is_file() else payload
    finally:
        shutil.rmtree(pending_dir, ignore_errors=True)
    return (choice if approved and choice else "cancel"), new_payload


class StepSourceError(Exception):
    """Contract error while resolving which script a step reference runs (exit code 2, nothing mutated)."""

    def __init__(self, code: str, message: str, extra: dict[str, object] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.extra = dict(extra or {})


def _step_state(sdir: Path, step: str) -> tuple[bool, str | None]:
    """Return (exists, recorded outcome) of a step directory."""
    step_dir = _step_dir(sdir, step)
    meta = read_step_meta(step_dir)
    exists = bool(meta) or _find_step_script(sdir, step).exists()
    outcome = meta.get("outcome") if meta.get("outcome") in STEP_OUTCOMES else ("saved" if exists else None)
    return exists, outcome


def read_step_stdin(ref: str, *, strict: bool = False) -> str:
    """Read the script from stdin, except on a TTY where a proposed (or strict) step needs none."""
    if sys.stdin.isatty():
        if strict:
            return ""
        session, step = parse_ref(ref, allow_fix_step=True)
        _, outcome = _step_state(ensure_base() / session, step)
        if outcome == "proposed":
            return ""
    return sys.stdin.read()


def _resolve_fix_source(
    sdir: Path, step: str, payload: str, *, strict: bool, expect_sha256: str | None
) -> tuple[str, str | None]:
    """Pick the effective patch of `run --fix <session>/<step>`; returns (fix_code, proposed fix_target or None).

    A proposed fix step runs its own fix.py; any other step is the patch target (legacy stdin patch).
    """
    label = f"{sdir.name}/{step}"
    exists, outcome = _step_state(sdir, step)
    fix_path = _step_dir(sdir, step) / "fix.py"
    fix_target: str | None = None
    effective = payload
    if outcome == "proposed" and fix_path.is_file():
        disk = fix_path.read_text(encoding="utf-8")
        if payload.strip() and payload != disk:
            raise StepSourceError(
                "script_conflict", f"stdin differs from the proposed fix of {label}", {"outcome": outcome}
            )
        fix_target = str(read_step_meta(_step_dir(sdir, step)).get("fix_target") or "")
        if not fix_target:
            raise StepSourceError("step_not_proposed", f"step {label} has no fix_target", {"outcome": outcome})
        effective = disk
    elif strict:
        if exists:
            raise StepSourceError(
                "step_not_proposed",
                f"step {label} is not a proposed fix (current outcome: {outcome})",
                {"outcome": outcome},
            )
        raise StepSourceError("not_found", f"no proposed fix step {label}")
    if expect_sha256 is not None:
        actual = _sha256_text(effective)
        if actual != expect_sha256.strip().lower():
            raise StepSourceError(
                "sha256_mismatch",
                f"fix of {label} has sha256 {actual}, expected {expect_sha256.strip().lower()}",
                {"expected": expect_sha256.strip().lower(), "actual": actual},
            )
    return effective, fix_target


def _resolve_step_source(
    sdir: Path, step: str, payload: str, *, strict: bool, expect_sha256: str | None
) -> tuple[str, bool]:
    """Pick the effective script of `run <session>/<step>`; returns (script, runs_proposed_block_sh)."""
    label = f"{sdir.name}/{step}"
    exists, outcome = _step_state(sdir, step)
    proposed = False
    if outcome == "proposed":
        disk = _find_step_script(sdir, step).read_text(encoding="utf-8")
        if payload.strip() and payload != disk:
            raise StepSourceError(
                "script_conflict", f"stdin differs from the proposed script of {label}", {"outcome": outcome}
            )
        effective, proposed = disk, True
    elif exists and strict:
        raise StepSourceError(
            "step_not_proposed",
            f"step {label} is not proposed (current outcome: {outcome}); use --retry to re-run it",
            {"outcome": outcome},
        )
    elif not exists and strict and not payload.strip():
        raise StepSourceError("empty_script", f"no proposed step {label} and empty script on stdin")
    else:
        effective = payload
    if expect_sha256 is not None:
        actual = _sha256_text(effective)
        if actual != expect_sha256.strip().lower():
            raise StepSourceError(
                "sha256_mismatch",
                f"script of {label} has sha256 {actual}, expected {expect_sha256.strip().lower()}",
                {"expected": expect_sha256.strip().lower(), "actual": actual},
            )
    return effective, proposed


def cmd_normal(
    ref: str,
    payload: str,
    auto_yes: bool = False,
    sandbox_override: str | None = None,
    *,
    reasoning: str | None = None,
    renumbered_from: str | None = None,
    reply_transport: str | None = None,
    protocol_violations: dict[str, object] | None = None,
    reply_raw: str | None = None,
    cli_source: bool = False,
    strict: bool = False,
    expect_sha256: str | None = None,
) -> int:
    if in_run_block():
        return _reject_nested_step_execution(f"block {ref}")
    payload, split_err, split_meta = _reassemble_split_payload_with_meta(payload, delim="RUN_BLOCK")
    merged_violations = _merge_protocol_violation_dicts(protocol_violations, split_meta)
    headless = os.environ.get("RUN_BLOCK_HEADLESS") == "1"
    session, step = parse_ref(ref, allow_fix_step=False)
    step_num = int(step)
    if step_num < 1:
        raise SystemExit(f"{prog_name()}: step number must be >= 1")
    base = ensure_base()
    _warn_if_state_oversized(base)
    restore_archived_session(base, session)
    sdir = base / session
    proposed = False
    if cli_source:
        payload, proposed = _resolve_step_source(
            sdir, step, payload, strict=strict, expect_sha256=expect_sha256
        )
    sdir.mkdir(mode=0o700, parents=True, exist_ok=True)
    ensure_session_bundle(sdir, sandbox_mode=sandbox_override)
    label = f"{session}/{step}"
    step_dir = _step_dir(sdir, step)
    script_path = _find_step_script(sdir, step)
    out_path = step_dir / "out"
    if split_err:
        return not_run_exit(label, sdir, step, out_path, f"[{label}] NOT RUN: {split_err}", headless=headless)
    rc_done = _guard_completed_session(label, sdir, step, out_path, headless, auto_yes=auto_yes)
    if rc_done is not None:
        return rc_done

    overwrite = (step_dir / "aborted").exists()
    if overwrite:
        _reset_step_artifacts(step_dir)
    conflict = (
        None
        if overwrite or proposed
        else _detect_step_conflict(
            sdir, label, step_num, script_path, out_path, check_previous=renumbered_from is None
        )
    )
    if conflict is not None and conflict.get("allow_overwrite") and auto_append_enabled():
        # Reopened session: the label is taken, so the block moves to the next free step without asking.
        next_label = str(conflict["append_label"])
        renumbered_from = label
        payload = _rewrite_script_step_header(payload, label, next_label)
        label = next_label
        step = label.split("/", 1)[1]
        step_dir = _step_dir(sdir, step)
        script_path = _find_step_script(sdir, step)
        out_path = step_dir / "out"
        conflict = None
    if conflict is not None:
        if not (sys.stdout.isatty() and not no_clipboard() and not headless):
            return not_run_exit(
                label, sdir, step, out_path, f"[{label}] NOT RUN: {conflict['not_run']}", headless=headless
            )
        choice, payload = _resolve_step_conflict(label, sdir, payload, conflict, reasoning, sandbox_override)
        if choice == "append":
            next_label = str(conflict["append_label"])
            renumbered_from = label
            payload = _rewrite_script_step_header(payload, label, next_label)
            label = next_label
            step = label.split("/", 1)[1]
            step_dir = _step_dir(sdir, step)
            script_path = _find_step_script(sdir, step)
            out_path = step_dir / "out"
        elif choice == "overwrite":
            _reset_step_artifacts(step_dir)
            overwrite = True
        elif choice == "copy":
            return 0
        else:
            return 2
        auto_yes = True
    if not payload.strip():
        return not_run_exit(label, sdir, step, out_path, f"[{label}] NOT RUN: empty script on stdin", headless=headless)

    protocol_notes, recorded_violations = format_protocol_reminder_lines(
        label,
        reply_transport=reply_transport or "text",
        protocol_violations=merged_violations,
    )
    step_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    _persist_step_reasoning(step_dir, reasoning)
    _persist_step_reply_raw(step_dir, reply_raw)
    if not proposed:
        write_private(script_path, payload, overwrite=overwrite)
    return run_script(
        label,
        script_path,
        out_path,
        auto_yes=auto_yes,
        sandbox_override=sandbox_override,
        renumbered_from=renumbered_from,
        reasoning=reasoning,
        protocol_notes=protocol_notes,
        reply_transport=reply_transport,
        protocol_violations=recorded_violations,
    )


def cmd_retry(
    ref: str | None = None, auto_yes: bool = False, sandbox_override: str | None = None
) -> int:
    if in_run_block():
        target = f"--retry {ref}" if ref else "--retry"
        return _reject_nested_step_execution(target)
    if ref and "/" not in ref:
        session, step = _find_latest_step(ref)
    elif ref:
        session, step = parse_ref(ref, allow_fix_step=True)
    else:
        session, step = _find_latest_step()
    base = ensure_base()
    restore_archived_session(base, session)
    sdir = base / session
    step_dir = _step_dir(sdir, step)
    script_path = _find_step_script(sdir, step)
    out_path = step_dir / "out"
    if not script_path.is_file():
        raise SystemExit(f"{prog_name()}: block {session}/{step} not found ({script_path})")
    rc_done = _guard_completed_session(
        f"{session}/{step}",
        sdir,
        step,
        out_path,
        os.environ.get("RUN_BLOCK_HEADLESS") == "1",
        auto_yes=auto_yes,
    )
    if rc_done is not None:
        return rc_done
    out_path.unlink(missing_ok=True)
    (step_dir / "out.orig").unlink(missing_ok=True)
    (step_dir / STEP_OUT_ANSI_FILE).unlink(missing_ok=True)
    (step_dir / "meta.json").unlink(missing_ok=True)
    (step_dir / "error").unlink(missing_ok=True)
    (step_dir / "aborted").unlink(missing_ok=True)
    return run_script(
        f"{session}/{step}",
        script_path,
        out_path,
        auto_yes=auto_yes,
        sandbox_override=sandbox_override,
    )
