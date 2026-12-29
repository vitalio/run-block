#!/usr/bin/env python3
"""Shared test helpers and base class for run-block unit tests."""

from __future__ import annotations

import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.case
import unittest.mock
import unittest.util
from pathlib import Path
from types import ModuleType

unittest.case.safe_repr = lambda obj, short=True: unittest.util.safe_repr(obj, short=short)

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "run"
INSTALL_SH = ROOT / "install.sh"
# Neutral placeholder for a user home directory in path fixtures; built
# from parts so tracked files never carry a literal machine path.
USER_HOME = "/".join(("", "home", "alice"))
# Wall-clock guards for linear-time scaling tests: the fastest of up to
# TIMING_REPEATS runs must stay under TIMING_BUDGET_MS. Taking the minimum
# filters scheduler noise on loaded machines, while the budget stays far
# below what any super-linear regression costs on the scaled inputs. The
# first run within budget passes at once; a single run slower than
# TIMING_ABORT_FACTOR budgets fails at once, since load noise never explains
# it and repeating a super-linear run would stall the suite.
TIMING_REPEATS = 5
TIMING_BUDGET_MS = 250.0
TIMING_ABORT_FACTOR = 10

_CACHED_MOD: ModuleType | None = None
_CACHED_MTIME_NS: int = -1

_ISOLATED_ENV_PREFIX = "RUN_BLOCK_"
_ISOLATED_ENV_EXTRA = ("IN_RUN_BLOCK",)
# Variables the harness overrides or that other tools read; restored after each test.
_RESTORED_ENV_KEYS = (
    "PAGER",
    "GIT_PAGER",
    "GH_PAGER",
    "MANPAGER",
    "SYSTEMD_PAGER",
    "BAT_PAGER",
    "AWS_PAGER",
    "PSQL_PAGER",
    "DELTA_PAGER",
    "XDG_STATE_HOME",
    "XDG_CONFIG_HOME",
    "NO_COLOR",
    "COLORTERM",
    "TERM",
)


def _is_isolated_env_key(key: str) -> bool:
    return key.startswith(_ISOLATED_ENV_PREFIX) or key in _ISOLATED_ENV_EXTRA


def load_module() -> ModuleType:
    global _CACHED_MOD, _CACHED_MTIME_NS
    mtime_ns = SCRIPT.stat().st_mtime_ns
    if _CACHED_MOD is None or mtime_ns != _CACHED_MTIME_NS:
        loader = importlib.machinery.SourceFileLoader("run_block", str(SCRIPT))
        spec = importlib.util.spec_from_loader("run_block", loader)
        assert spec is not None
        mod = importlib.util.module_from_spec(spec)
        loader.exec_module(mod)
        _CACHED_MOD = mod
        _CACHED_MTIME_NS = mtime_ns
    return _CACHED_MOD


class RunBlockTestCase(unittest.TestCase):
    mod: ModuleType
    tmp: Path

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.mod = load_module()

    def setUp(self) -> None:
        self._orig_env = {k: v for k, v in os.environ.items() if _is_isolated_env_key(k)}
        for k in self._orig_env:
            del os.environ[k]
        self._orig_other_env = {k: os.environ.get(k) for k in _RESTORED_ENV_KEYS}
        self._orig_argv0 = sys.argv[0] if sys.argv else "run"
        if sys.argv:
            sys.argv[0] = str(SCRIPT)
        os.environ["RUN_BLOCK_NO_CLIPBOARD"] = "1"
        os.environ["RUN_BLOCK_AUTO_APPEND"] = "0"  # keep the Append / Overwrite dialogue unless a test opts in
        os.environ["NO_COLOR"] = "1"
        os.environ.pop("COLORTERM", None)  # theme colors resolve to the deterministic 16-color fallback
        os.environ["TERM"] = "xterm"
        self.tmp = Path(tempfile.mkdtemp(prefix="rb_test_")).resolve()
        os.environ["XDG_STATE_HOME"] = str(self.tmp / ".xdg_state")
        os.environ["XDG_CONFIG_HOME"] = str(self.tmp / ".xdg_config")
        os.environ["RUN_BLOCK_DIR"] = str(self.tmp)
        self.mod = load_module()
        tty_guard = unittest.mock.patch.object(
            self.mod, "open_tty", side_effect=OSError("tests must not open /dev/tty")
        )
        tty_guard.start()
        self.addCleanup(tty_guard.stop)
        self.mod._PHASE_STATE.update(fd=None, ref=None, last=None)
        if hasattr(self.mod, "_STATE_WARNED_DIRS"):
            self.mod._STATE_WARNED_DIRS.clear()
        for cache_name in ("_CONFIG_JSON_CACHE", "_PROJECT_ROOT_CACHE"):
            cache = getattr(self.mod, cache_name, None)
            if cache is not None:
                cache.clear()

    def tearDown(self) -> None:
        if sys.argv:
            sys.argv[0] = self._orig_argv0
        for k in [k for k in os.environ if _is_isolated_env_key(k)]:
            del os.environ[k]
        os.environ.update(self._orig_env)
        for k, v in self._orig_other_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _bounded_tmp_root(self, max_base_len: int) -> Path:
        if len(str(self.tmp)) <= max_base_len:
            return self.tmp
        short_parent = Path("/tmp").resolve() if Path("/tmp").is_dir() else self.tmp.parent
        if len(str(short_parent)) + 20 > max_base_len:
            return self.tmp
        root = Path(tempfile.mkdtemp(prefix="rb_short_", dir=str(short_parent))).resolve()
        self.addCleanup(shutil.rmtree, root, True)
        return root

    def _phase_pipe(self) -> tuple[int, int]:
        """Pipe whose write end is named by RUN_BLOCK_PHASE_FD; both ends are closed on cleanup."""
        r, w = os.pipe()
        self._phase_fds = {r, w}

        def _close() -> None:
            for fd in self._phase_fds:
                with contextlib.suppress(OSError):
                    os.close(fd)
            self._phase_fds.clear()

        self.addCleanup(_close)
        os.environ["RUN_BLOCK_PHASE_FD"] = str(w)
        return r, w

    def _phase_events(self, r: int, w: int) -> list[tuple[str, str | None, str]]:
        """Close the write end, read every NDJSON line, and return (phase, card, ref) tuples."""
        if w in self._phase_fds:
            os.close(w)
            self._phase_fds.discard(w)
        self._phase_fds.discard(r)
        with os.fdopen(r, "rb") as fh:
            lines = fh.read().decode("utf-8").splitlines()
        events = [json.loads(line) for line in lines]
        return [(e["phase"], e.get("card"), e["ref"]) for e in events]

    def _phase_open(self, ref: str | None = None):
        """Open the in-process phase channel; the returned callable emits done and returns the events."""
        r, w = self._phase_pipe()
        self.mod.phase_init()
        if ref is not None:
            self.mod.phase_bind(ref)

        def finish() -> list[tuple[str, str | None, str]]:
            self.mod.phase_done()
            return self._phase_events(r, w)

        return finish

    def _assert_fast(self, label: str, fn):
        """Time ``fn`` up to TIMING_REPEATS times and return its result once a run fits the budget."""
        best_ms = float("inf")
        runs = 0
        while runs < TIMING_REPEATS:
            runs += 1
            t0 = time.perf_counter()
            result = fn()
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            best_ms = min(best_ms, elapsed_ms)
            if best_ms < TIMING_BUDGET_MS:
                return result
            if elapsed_ms > TIMING_BUDGET_MS * TIMING_ABORT_FACTOR:
                break
        self.fail(
            f"{label}: best of {runs} runs took {best_ms:.2f} ms "
            f"(budget {TIMING_BUDGET_MS:.0f} ms)"
        )

    def _assert_ok(self, proc: subprocess.CompletedProcess[str], expected_rc: int = 0) -> None:
        self.assertEqual(
            proc.returncode,
            expected_rc,
            msg=f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}",
        )

    def _assert_inline_status(
        self, raw_tty: str, expected_status: str, *, term_cols: int | None = None
    ) -> None:
        cols = self.mod._term_size()[0] if term_cols is None else term_cols
        max_content_w = max(1, self.mod.card_cols(cols) - 2)
        expected_rows = [f"│ {w}" for w in self.mod._wrap_box_line(expected_status, max_content_w)]
        rendered_rows = [
            self.mod.ANSI_RE.sub("", seg.rsplit("\r", 1)[-1])
            for seg in raw_tty.split("\n")
        ]
        n = len(expected_rows)
        found = any(
            rendered_rows[i : i + n] == expected_rows
            for i in range(max(0, len(rendered_rows) - n + 1))
        )
        self.assertTrue(
            found,
            msg=f"expected wrapped status rows {expected_rows!r} in {rendered_rows[-10:]!r}",
        )

    def _normalize_cmd(self, cmd: list[str] | tuple[str, ...]) -> tuple[str, list[str]]:
        items = [str(x) for x in cmd]
        if items and (items[0] == str(SCRIPT) or Path(items[0]).name in ("run", "run_block", "my_block")):
            return items[0], items[1:]
        return str(SCRIPT), items

    def _run_in_process(
        self,
        cmd: list[str] | tuple[str, ...],
        *,
        input: str | None = None,
        stdin: object = None,
        capture_output: bool = True,
        text: bool = True,
        cwd: str | Path | None = None,
        env: dict[str, str] | None = None,
        check: bool = False,
    ) -> subprocess.CompletedProcess[str]:
        _ = (stdin, capture_output, text)
        exe_path, argv = self._normalize_cmd(cmd)
        old_env = dict(os.environ)
        old_cwd = os.getcwd()
        old_stdin = self.mod.sys.stdin
        old_argv = list(self.mod.sys.argv)
        old_file = getattr(self.mod, "__file__", str(SCRIPT))
        out_buf = io.StringIO()
        err_buf = io.StringIO()
        rc = 0
        try:
            if env is not None:
                os.environ.clear()
                os.environ.update(env)
            if cwd is not None:
                os.chdir(cwd)
            self.mod.sys.argv = [exe_path, *argv]
            self.mod.__file__ = exe_path
            self.mod.sys.stdin = io.StringIO(input if input is not None else "")
            with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
                try:
                    res = self.mod.main(argv)
                    rc = int(res) if res is not None else 0
                except SystemExit as exc:
                    if exc.code is None:
                        rc = 0
                    elif isinstance(exc.code, int):
                        rc = exc.code
                    else:
                        err_buf.write(f"{exc.code}\n")
                        rc = 1
        finally:
            self.mod.sys.stdin = old_stdin
            self.mod.sys.argv = old_argv
            self.mod.__file__ = old_file
            os.chdir(old_cwd)
            if env is not None:
                os.environ.clear()
                os.environ.update(old_env)
        proc = subprocess.CompletedProcess(
            args=[exe_path, *argv],
            returncode=rc,
            stdout=out_buf.getvalue(),
            stderr=err_buf.getvalue(),
        )
        if check and proc.returncode != 0:
            raise subprocess.CalledProcessError(
                proc.returncode, proc.args, output=proc.stdout, stderr=proc.stderr
            )
        return proc

    def _run_subprocess(
        self,
        cmd: list[str] | tuple[str, ...],
        *,
        input: str | None = None,
        stdin: int | None = None,
        capture_output: bool = True,
        text: bool = True,
        cwd: str | Path | None = None,
        env: dict[str, str] | None = None,
        check: bool = False,
    ) -> subprocess.CompletedProcess[str]:
        exe_path, argv = self._normalize_cmd(cmd)
        return subprocess.run(
            [exe_path, *argv],
            input=input,
            stdin=stdin,
            capture_output=capture_output,
            text=text,
            cwd=str(cwd) if cwd is not None else None,
            env=env,
            check=check,
            start_new_session=True,
        )

    def _run(
        self,
        cmd: list[str] | tuple[str, ...],
        *,
        input: str | None = None,
        stdin: object = None,
        capture_output: bool = True,
        text: bool = True,
        cwd: str | Path | None = None,
        env: dict[str, str] | None = None,
        check: bool = False,
    ) -> subprocess.CompletedProcess[str]:
        return self._run_in_process(
            cmd,
            input=input,
            stdin=stdin,
            capture_output=capture_output,
            text=text,
            cwd=cwd,
            env=env,
            check=check,
        )

    def _offer_clipboard_prompt_with(self, target, keys, stub_editor):
        """Run the START SESSION clipboard card with ``keys`` and a custom editor stub."""

        class _KeepOpenStringIO(io.StringIO):
            def close(self) -> None:
                pass

        fake_stdout = io.StringIO()
        fake_stdout.isatty = lambda: True  # type: ignore[method-assign]
        tty_w = _KeepOpenStringIO()
        refresh_calls: list[Path] = []
        with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
             unittest.mock.patch.object(self.mod, "clipboard_mode", return_value="prompt"), \
             unittest.mock.patch.object(self.mod, "clipboard_command", side_effect=lambda p: (["pbcopy"], f"pbcopy < {p}")), \
             unittest.mock.patch.object(self.mod, "open_tty", return_value=(tty_w, io.StringIO(keys))), \
             unittest.mock.patch.object(self.mod, "open_script_in_editor", side_effect=stub_editor), \
             unittest.mock.patch.object(self.mod, "refresh_bundle_meta", side_effect=lambda p: refresh_calls.append(p)), \
             unittest.mock.patch.object(self.mod, "copy_file_to_clipboard", return_value=True) as mock_copy, \
             unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((100, 24))), \
             unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
            self.mod.offer_clipboard_copy(
                "s1/0", target, rc=0, title_kind="START SESSION", extra_lines=[f"Bundle: {target}"]
            )
        return tty_w.getvalue(), mock_copy, refresh_calls

    def _offer_clipboard_prompt(self, target, keys, notes, title_kind, extra_lines=None, rc=None, seen=None):
        editor_paths: list[Path] = []
        note_iter = iter(notes)

        def stub_editor(p, _r, _w):
            editor_paths.append(p)
            self.assertEqual(p.suffix, ".md")
            if seen is not None:
                seen.append(p.read_text(encoding="utf-8"))
            p.write_text(next(note_iter), encoding="utf-8")

        class _KeepOpenStringIO(io.StringIO):
            def close(self) -> None:
                pass

        fake_stdout = io.StringIO()
        fake_stdout.isatty = lambda: True  # type: ignore[method-assign]
        tty_w = _KeepOpenStringIO()
        tty_r = io.StringIO(keys)
        refresh_calls: list[Path] = []
        with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
             unittest.mock.patch.object(self.mod, "clipboard_mode", return_value="prompt"), \
             unittest.mock.patch.object(self.mod, "clipboard_command", side_effect=lambda p: (["pbcopy"], f"pbcopy < {p}")), \
             unittest.mock.patch.object(self.mod, "open_tty", return_value=(tty_w, tty_r)), \
             unittest.mock.patch.object(self.mod, "open_script_in_editor", side_effect=stub_editor), \
             unittest.mock.patch.object(self.mod, "refresh_bundle_meta", side_effect=lambda p: refresh_calls.append(p)), \
             unittest.mock.patch.object(self.mod, "copy_file_to_clipboard", return_value=True) as mock_copy, \
             unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((100, 24))), \
             unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
            self.mod.offer_clipboard_copy(
                "s1/0" if title_kind == "START SESSION" else "s1/1",
                target,
                rc=rc,
                title_kind=title_kind,
                extra_lines=extra_lines,
            )
        for p in editor_paths:
            if p.name != self.mod.STEP_PROMPT_FILE:
                self.assertFalse(p.exists(), msg="temporary prompt file must be removed")
        return tty_w.getvalue(), mock_copy, refresh_calls
