#!/usr/bin/env python3
"""Offline unit tests for src/runner.py: step execution, START STEP conflict handling, live progress capture, and bundle step hooks."""

from __future__ import annotations

import contextlib
import io
import json
import os
import re
import signal
import sys
import time
import unittest
import unittest.mock
from pathlib import Path

try:
    from tests.helpers import ROOT, SCRIPT, RunBlockTestCase
except ImportError:
    from helpers import ROOT, SCRIPT, RunBlockTestCase  # type: ignore[no-redef]


class TestRunner(RunBlockTestCase):
    def test_start_autoincrement(self):
        s1 = self.mod.start_session()
        s2 = self.mod.start_session()
        self.assertEqual(s1.name, "s1")
        self.assertEqual(s2.name, "s2")

    def test_normal_execution_and_duplicate_guard(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc1 = self.mod.cmd_normal("s1/1", "echo hello_world in_rb=$IN_RUN_BLOCK\n")
            self.assertEqual(rc1, 0)
            rc_dup = self.mod.cmd_normal("s1/1", "echo again\n")
            self.assertEqual(rc_dup, 2)
            rc_skip = self.mod.cmd_normal("s1/3", "echo step3\n")
            self.assertEqual(rc_skip, 2)
        self.assertTrue((self.tmp / "s1/1/block.sh").is_file())
        out1 = (self.tmp / "s1/1/out").read_text(encoding="utf-8")
        self.assertIn("hello_world in_rb=1", out1)
        self.assertIn("[s1/1] START\n", out1)
        self.assertRegex(out1, r"\[s1/1\] END \([^)\n]+\)\n")
        self.assertIn("╭─ END STEP ", buf.getvalue())
        self.assertIn("Step:    s1/1", buf.getvalue())
        self.assertIn("╭─ NOT RUN ", buf.getvalue())
        self.assertIn("Step:    s1/3", buf.getvalue())

    def test_shell_syntax_error_context_and_hint(self):
        with contextlib.redirect_stdout(io.StringIO()):
            rc = self.mod.cmd_normal("s1/1", "echo ok\nif true; then\n", auto_yes=True)
        self.assertNotEqual(rc, 0)
        out = (self.tmp / "s1" / "1" / "out").read_text(encoding="utf-8")
        self.assertIn("Context (line 2):", out)
        self.assertIn(">   2 | if true; then", out)
        self.assertIn("Hint: check that every heredoc terminator", out)
        self.assertLess(out.index("Context (line"), out.index("END (syntax error"))

    def test_syntax_error_never_auto_starts_with_auto_confirm_start(self):
        env = {"RUN_BLOCK_AUTO_CONFIRM_START": "clean"}
        with unittest.mock.patch.dict(os.environ, env), \
             unittest.mock.patch.object(self.mod, "confirm_execution", return_value=(True, "")) as confirm, \
             contextlib.redirect_stdout(io.StringIO()):
            rc = self.mod.cmd_normal("s1/1", "if true; then\n")
        self.assertNotEqual(rc, 0)
        confirm.assert_not_called()
        out = (self.tmp / "s1/1/out").read_text(encoding="utf-8")
        self.assertIn("END (syntax error", out)

    def test_syntax_error_does_not_run(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = self.mod.cmd_normal("s1/1", "if true; then\n")
        self.assertNotEqual(rc, 0)
        out = (self.tmp / "s1/1/out").read_text(encoding="utf-8")
        self.assertIn("END (syntax error", out)
        rendered = buf.getvalue()
        self.assertIn("╭─ SYNTAX ERROR ", rendered)
        self.assertIn("Step:    s1/1", rendered)
        self.assertNotIn("SYNTAX ERROR (", rendered)
        self.assertRegex(rendered, r"Exit:\s+\S")
        self.assertIn("Script: ", rendered)
        self.assertRegex(rendered, r"Output:\s+\S")
        self.assertRegex(rendered, r"Error:\s+\S")
        box_lines = rendered.strip().splitlines()
        self.assertTrue(box_lines[0].startswith("╭─ SYNTAX ERROR ────"))
        self.assertEqual(box_lines[-1], "╰" + "─" * (len(box_lines[0]) - 1))
        self.assertIn("│ Exit:   ", rendered)
        self.assertIn("│ Output: ", rendered)

    def test_step_conflicts_fold_into_start_step(self):
        # 1. next_free_step scans existing step & fix directories
        s_scan = self.tmp / "s_scan"
        s_scan.mkdir(parents=True, exist_ok=True)
        self.assertEqual(self.mod.next_free_step(s_scan, min_step=1), 1)
        for d_name in ("1", "2", "8", "8_1"):
            (s_scan / d_name).mkdir()
        self.assertEqual(self.mod.next_free_step(s_scan), 9)
        self.assertEqual(self.mod.next_free_step(s_scan, min_step=12), 12)

        s154 = self.tmp / "s154"
        for idx in range(1, 9):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(self.mod.cmd_normal(f"s154/{idx}", f"echo original_step_{idx}\n", auto_yes=True), 0)
        orig_8_script = (s154 / "8" / "block.sh").read_text(encoding="utf-8")
        orig_8_out = (s154 / "8" / "out").read_text(encoding="utf-8")

        # 2. Without a TTY a conflict stays NOT RUN and keeps the existing step
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.mod.cmd_normal("s154/8", "echo dup\n", auto_yes=True), 2)
        self.assertEqual((s154 / "8" / "out").read_text(encoding="utf-8"), orig_8_out)
        self.assertFalse((s154 / "9").exists())

        class _NoCloseStringIO(io.StringIO):
            def close(self) -> None:
                pass

        def run_conflict(ref: str, payload: str, keys: str, editor=None) -> tuple[int, str]:
            fake_stdout = io.StringIO()
            fake_stdout.isatty = lambda: True  # type: ignore[method-assign]
            tty_w = _NoCloseStringIO()
            with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
                 unittest.mock.patch.object(self.mod, "clipboard_mode", return_value="never"), \
                 unittest.mock.patch.object(self.mod, "clipboard_command", return_value=(["true"], "true")), \
                 unittest.mock.patch.object(self.mod, "copy_file_to_clipboard", return_value=True), \
                 unittest.mock.patch.object(self.mod, "open_tty", return_value=(tty_w, io.StringIO(keys))), \
                 unittest.mock.patch.object(self.mod, "open_script_in_editor", side_effect=editor or (lambda *_a: None)), \
                 unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((100, 24))), \
                 unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
                rc = self.mod.cmd_normal(ref, payload, auto_yes=False)
            return rc, tty_w.getvalue()

        def pending_dirs() -> list[str]:
            return [p.name for p in s154.iterdir() if p.name.startswith(".pending-")]

        # 3. START STEP shows the conflict; n cancels without touching s154/8
        rc_cancel, tty_cancel = run_conflict("s154/8", "echo nope\n", "n\n")
        self.assertEqual(rc_cancel, 2)
        self.assertIn("╭─ START STEP ", tty_cancel)
        self.assertIn("Conflict: s154/8 already exists; a(ppend) -> s154/9", tty_cancel)
        self.assertIn("-> Copy existing output? [Y/n] · a(ppend)/o(verwrite)/e(dit)/i(nfo):", tty_cancel)
        self.assertIn("✗ Canceled s154/8; existing steps kept.", tty_cancel)
        self.assertEqual((s154 / "8" / "block.sh").read_text(encoding="utf-8"), orig_8_script)
        self.assertEqual((s154 / "8" / "out").read_text(encoding="utf-8"), orig_8_out)
        self.assertFalse((s154 / "9").exists())
        self.assertEqual(pending_dirs(), [])

        # 3a. Enter copies the existing s154/8 result (out + prompt.md) without running the block
        (s154 / "8" / self.mod.STEP_PROMPT_FILE).write_text("follow-up\n", encoding="utf-8")
        rc_copy, tty_copy = run_conflict("s154/8", "echo nope\n", "\n")
        self.assertEqual(rc_copy, 0)
        self._assert_inline_status(
            tty_copy,
            f"✓ Copied {s154 / '8' / 'out'} + {self.mod.STEP_PROMPT_FILE} to clipboard.",
            term_cols=100,
        )
        self.assertEqual((s154 / "8" / "out").read_text(encoding="utf-8"), orig_8_out)
        self.assertFalse((s154 / "9").exists())
        self.assertEqual(pending_dirs(), [])

        # 3b. i(nfo) on the conflict shows the existing Output next to the candidate Script
        rc_info, tty_info = run_conflict("s154/8", "echo nope\n", "i\n]\nq\nn\n")
        self.assertEqual(rc_info, 2)
        self.assertTrue(re.search(r"r\(esult\) \(\d+ chars? · ", tty_info))
        self.assertFalse((s154 / "9").exists())

        # 4. Editing the pending block in i(nfo) and pressing a(ppend) runs the edited block as s154/9
        def append_editor(p: Path, _r, _w) -> None:
            p.write_text(p.read_text(encoding="utf-8") + "echo edited_in_conflict\n", encoding="utf-8")

        rc_app, tty_app = run_conflict(
            "s154/8", "# Block: s154/8\necho renumbered_to_nine\n", "i\ne\nq\na\n", editor=append_editor
        )
        self.assertEqual(rc_app, 0)
        self.assertIn("✓ Appending as s154/9 ...", tty_app)
        self.assertEqual((s154 / "8" / "out").read_text(encoding="utf-8"), orig_8_out)
        block_9 = (s154 / "9" / "block.sh").read_text(encoding="utf-8")
        self.assertIn("# Block: s154/9", block_9)
        self.assertIn("echo edited_in_conflict", block_9)
        out_9 = (s154 / "9" / "out").read_text(encoding="utf-8")
        self.assertIn("[s154/9] Note: renumbered from s154/8 to s154/9; continue sequentially after s154/9.", out_9)
        self.assertIn("renumbered_to_nine", out_9)
        self.assertIn("edited_in_conflict", out_9)
        self.assertEqual(self.mod.read_step_meta(s154 / "9").get("renumbered_from"), "s154/8")
        self.assertEqual(pending_dirs(), [])

        # 5. o(verwrite) replaces s154/8 in place without allocating a new step
        rc_ov, tty_ov = run_conflict("s154/8", "echo overwritten_eight\n", "o\n")
        self.assertEqual(rc_ov, 0)
        self.assertIn("✓ Overwriting s154/8 ...", tty_ov)
        self.assertIn("overwritten_eight", (s154 / "8" / "out").read_text(encoding="utf-8"))
        self.assertFalse((s154 / "10").exists())

        # 6. A missing previous step offers only a(ppend) (o is ignored) and appends at the session end
        rc_gap, tty_gap = run_conflict("s154/14", "# Block: s154/14\necho gap_filled\n", "o\na\n")
        self.assertEqual(rc_gap, 0)
        self.assertIn("Conflict: previous step s154/13 has not run yet; a(ppend) -> s154/10", tty_gap)
        self.assertIn("-> Append as s154/10? [y/n] · e(dit)/i(nfo):", tty_gap)
        out_10 = (s154 / "10" / "out").read_text(encoding="utf-8")
        self.assertIn("[s154/10] Note: renumbered from s154/14 to s154/10; continue sequentially after s154/10.", out_10)
        self.assertIn("gap_filled", out_10)
        self.assertEqual(self.mod.read_step_meta(s154 / "10").get("renumbered_from"), "s154/14")
        self.assertEqual(pending_dirs(), [])

        # 7. Embedded rules instruct agents to continue from renumbered step
        rule_txt = (ROOT / "agents/run.md").read_text(encoding="utf-8")
        self.assertIn("Note: renumbered from <session>/<old> to <session>/<new>", rule_txt)

    def test_python_stdin_traceback_and_enriched_end_not_run_boxes(self):
        # 1. Embedded python3 heredoc failure resolves File "<stdin>", line <N> into output before END
        py_fail_script = (
            "python3 - <<'PY'\n"
            "def compute():\n"
            "    items = [10, 20]\n"
            "    return items[5]\n"
            "compute()\n"
            "PY\n"
        )
        buf_end = io.StringIO()
        with contextlib.redirect_stdout(buf_end):
            rc = self.mod.cmd_normal("s1/1", py_fail_script)
        self.assertEqual(rc, 1)
        out_txt = (self.tmp / "s1/1/out").read_text(encoding="utf-8")
        self.assertIn("[s1/1] <stdin> line 4: compute()", out_txt)
        self.assertIn("[s1/1] <stdin> line 3: return items[5]", out_txt)
        self.assertRegex(out_txt, r"\[s1/1\] END \(exit 1, [^)\n]+\)")
        self.assertLess(out_txt.index("[s1/1] <stdin> line 3: return items[5]"), out_txt.index("[s1/1] END (exit 1,"))

        # END box displays Error: <last_error_line> and Fix: status line
        end_rendered = buf_end.getvalue()
        self.assertIn("╭─ END STEP ", end_rendered)
        self.assertRegex(end_rendered, r"Exit:\s+1")
        self.assertRegex(end_rendered, r"Error:\s+IndexError: list index out of range")
        self.assertRegex(
            end_rendered, r"Fix:\s+" + self.mod.re.escape(f"{self.mod.prog_name()} --fix s1/1 (0/2 failed attempts)")
        )

        # 2. Failed --fix NOT RUN box shows Target: <session>/<target> -> <label> and clean Guard: line
        buf_fix1 = io.StringIO()
        with contextlib.redirect_stdout(buf_fix1):
            rc_f1 = self.mod.cmd_fix("s1/1", "assert text.count('nonexistent') == 1\n")
        self.assertEqual(rc_f1, 2)
        f1_rendered = buf_fix1.getvalue()
        self.assertIn("╭─ NOT RUN ", f1_rendered)
        self.assertRegex(f1_rendered, r"Target:\s+" + self.mod.re.escape("s1/1 -> s1/1_1"))
        self.assertRegex(f1_rendered, r"Reason:\s+" + self.mod.re.escape("fix raised AssertionError at line 1:"))
        self.assertNotIn("Guard:", f1_rendered)

        # 3. Second failed --fix reaches max attempts (2/2): Guard: line has no duplicate [s1/1_2] prefix in box,
        # while clipboard file retains full [s1/1_2] STOP --fix directive
        buf_fix2 = io.StringIO()
        with contextlib.redirect_stdout(buf_fix2):
            rc_f2 = self.mod.cmd_fix("s1/1_1", "text = text\n")
        self.assertEqual(rc_f2, 2)
        f2_rendered = buf_fix2.getvalue()
        self.assertRegex(f2_rendered, r"Target:\s+" + self.mod.re.escape("s1/1_1 -> s1/1_2"))
        self.assertIn(
            "Guard:   reached 2/2 failed --fix attempts for s1/1; switch to a fresh s1/2 block instead.",
            re.sub(r"\n│\s+", " ", f2_rendered),
        )
        self.assertNotIn("[s1/1_2] STOP --fix:", f2_rendered)
        f2_clip = (self.tmp / "s1/1_2/out").read_text(encoding="utf-8")
        self.assertIn("[s1/1_2] STOP --fix: reached 2/2 failed --fix attempts for s1/1", f2_clip)

        # 4. END box after exhausting --fix attempts shows STOP --fix guard state in Fix:
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.mod.cmd_normal("s1/2", "echo boom\nexit 5\n", auto_yes=True), 5)
            self.assertEqual(self.mod.cmd_fix("s1/2", "text = text.replace('exit 5', 'exit 6')\n", auto_yes=True), 6)
        buf_end_stop = io.StringIO()
        with contextlib.redirect_stdout(buf_end_stop):
            rc_f2_run = self.mod.cmd_fix("s1/2_1", "text = text.replace('exit 6', 'exit 7')\n")
        self.assertEqual(rc_f2_run, 7)
        end_stop_rendered = buf_end_stop.getvalue()
        self.assertRegex(end_stop_rendered, r"Error:\s+" + self.mod.re.escape("boom"))
        self.assertRegex(
            re.sub(r"\n│\s+", " ", end_stop_rendered),
            r"Fix:\s+" + self.mod.re.escape("STOP --fix (2/2 failed attempts; emit a fresh s1/3 block instead)"),
        )

    def test_numbered_block_plan_and_live_progress_execution(self):
        # 1. PLAN numbers top-level operations and keeps Python AST sub-entries unnumbered
        many_src = ", ".join(f'"src/f{i}.py"' for i in range(6))
        many_tests = ", ".join(f'"tests/t{i}.py"' for i in range(6))
        script_num = (
            "git status -sb\n"
            "python3 - <<'PY'\n"
            "from pathlib import Path\n"
            f"for p in ({many_src}):\n"
            "    Path(p).write_text('x')\n"
            f"for t in ({many_tests}):\n"
            "    Path(t).read_text()\n"
            "PY\n"
            "rm -f note.txt\n"
        )
        sum_num = self.mod.summarize_script_actions(script_num, Path("/tmp/work"))
        with unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((90, 24))):
            box_num, _, _ = self.mod.format_safety_box("s1/1", [], default_yes=True, summary=sum_num)
        self.assertIn("  1. [git]     git status -sb", box_num)
        self.assertIn("  2. [python]  5 lines", box_num)
        self.assertIn("     ├─ [write]   src: f0.py", box_num)
        self.assertIn("     └─ [read]    tests: t0.py", box_num)
        self.assertIn("  3. [write]   rm -f note.txt", box_num)

        # 2. RUN_BLOCK_PROGRESS config setting
        os.environ.pop("RUN_BLOCK_PROGRESS", None)
        self.assertEqual(self.mod.get_setting("progress"), ("true", "default"))
        os.environ["RUN_BLOCK_PROGRESS"] = "0"
        self.assertEqual(self.mod.get_setting("progress"), ("false", "env"))
        os.environ.pop("RUN_BLOCK_PROGRESS", None)

        # 3. End-to-end interactive execution emits live progress and filters markers from out
        work = self.tmp / "f30_work"
        work.mkdir()
        (work / "a.txt").write_text("alpha\n", encoding="utf-8")
        (work / "b.txt").write_text("beta\n", encoding="utf-8")
        sdir = self.tmp / "s30"
        step1_dir = sdir / "1"
        step1_dir.mkdir(parents=True)
        script_p = step1_dir / "block.sh"
        out_p = step1_dir / "out"
        script_p.write_text("cat a.txt\ncat b.txt\n", encoding="utf-8")
        os.environ["RUN_BLOCK_CWD"] = str(work)
        buf_live = io.StringIO()
        buf_live.isatty = lambda: True  # type: ignore[method-assign]
        with unittest.mock.patch.object(self.mod.sys, "stdout", buf_live), \
             unittest.mock.patch.object(self.mod, "confirm_execution", return_value=(True, "")), \
             unittest.mock.patch.object(self.mod, "offer_clipboard_copy"):
            rc_live = self.mod.run_script("s30/1", script_p, out_p, auto_yes=False)
        self.assertEqual(rc_live, 0)
        live_stdout = buf_live.getvalue()
        self.assertIn("[1/2] [read] cat a.txt", live_stdout)
        self.assertIn("[2/2] [read] cat b.txt", live_stdout)
        self.assertNotIn("__RB_STEP__:", live_stdout)
        saved_out = out_p.read_text(encoding="utf-8")
        self.assertIn("alpha\nbeta\n", saved_out)
        self.assertNotIn("__RB_STEP__:", saved_out)
        self.assertNotIn("[1/2]", saved_out)
        self.assertEqual(list(step1_dir.glob(".progress_*")), [])

        # 4. RUN_BLOCK_PROGRESS=0 opts out of instrumentation
        step2_dir = sdir / "2"
        step2_dir.mkdir(parents=True)
        script_p2 = step2_dir / "block.sh"
        out_p2 = step2_dir / "out"
        script_p2.write_text("cat a.txt\n", encoding="utf-8")
        os.environ["RUN_BLOCK_PROGRESS"] = "0"
        buf_optout = io.StringIO()
        buf_optout.isatty = lambda: True  # type: ignore[method-assign]
        with unittest.mock.patch.object(self.mod.sys, "stdout", buf_optout), \
             unittest.mock.patch.object(self.mod, "confirm_execution", return_value=(True, "")), \
             unittest.mock.patch.object(self.mod, "offer_clipboard_copy"):
            rc_optout = self.mod.run_script("s30/2", script_p2, out_p2, auto_yes=False)
        self.assertEqual(rc_optout, 0)
        self.assertNotIn("[1/1]", buf_optout.getvalue())
        self.assertIn("alpha", out_p2.read_text(encoding="utf-8"))
        os.environ.pop("RUN_BLOCK_PROGRESS", None)

        # 5. Fallback to original script when instrumented copy fails syntax validation
        step3_dir = sdir / "3"
        step3_dir.mkdir(parents=True)
        script_p3 = step3_dir / "block.sh"
        out_p3 = step3_dir / "out"
        script_p3.write_text("cat a.txt\n", encoding="utf-8")
        buf_fb = io.StringIO()
        buf_fb.isatty = lambda: True  # type: ignore[method-assign]
        with unittest.mock.patch.object(self.mod.sys, "stdout", buf_fb), \
             unittest.mock.patch.object(self.mod, "instrument_script_for_progress", return_value="if true; then\n"), \
             unittest.mock.patch.object(self.mod, "confirm_execution", return_value=(True, "")), \
             unittest.mock.patch.object(self.mod, "offer_clipboard_copy"):
            rc_fb = self.mod.run_script("s30/3", script_p3, out_p3, auto_yes=False)
        self.assertEqual(rc_fb, 0)
        self.assertIn("alpha", out_p3.read_text(encoding="utf-8"))
        self.assertEqual(list(step3_dir.glob(".progress_*")), [])

        r_cfg = self._run([str(SCRIPT), "--config"], capture_output=True, text=True, check=False)
        self.assertEqual(r_cfg.returncode, 0)
        self.assertIn("progress", r_cfg.stdout)
        self.assertIn("RUN_BLOCK_PROGRESS", (ROOT / "README.md").read_text(encoding="utf-8"))

    def test_merged_stderr_capture_and_error_line(self):
        # stdout and stderr share one descriptor: out keeps write order and
        # END Error: comes from the last meaningful line of out
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = self.mod.cmd_normal(
                "s1/1", "echo out_before\necho err_diag >&2\necho out_after\nexit 3\n"
            )
        self.assertEqual(rc, 3)
        out_txt = (self.tmp / "s1/1/out").read_text(encoding="utf-8")
        self.assertLess(out_txt.index("out_before"), out_txt.index("err_diag"))
        self.assertLess(out_txt.index("err_diag"), out_txt.index("out_after"))
        self.assertFalse((self.tmp / "s1/1/err").exists())
        self.assertRegex(buf.getvalue(), r"Error:\s+out_after")

        # Direct helper: ignores blank trailing lines and any legacy err file
        step = self.tmp / "s7/1"
        step.mkdir(parents=True)
        (step / "out").write_text("[s7/1] START\n\nlast_out\n\n[s7/1] END (exit 1)\n", encoding="utf-8")
        (step / "err").write_text("legacy_err\n", encoding="utf-8")
        self.assertEqual(self.mod._extract_last_error_line(step / "out", label="s7/1"), "last_out")

    def test_stdout_stderr_interleave_order_exact(self):
        script = "\n".join([
            "i=0",
            'while [ "$i" -lt 200 ]; do',
            'echo "out$i"',
            'echo "err$i" >&2',
            "i=$((i+1))",
            "done",
        ]) + "\n"
        with contextlib.redirect_stdout(io.StringIO()):
            rc = self.mod.cmd_normal("s1/1", script)
        self.assertEqual(rc, 0)
        out_txt = (self.tmp / "s1/1/out").read_text(encoding="utf-8")
        got = [ln for ln in out_txt.splitlines() if re.fullmatch(r"(out|err)\d+", ln)]
        expected = [x for i in range(200) for x in ("out%d" % i, "err%d" % i)]
        self.assertEqual(got, expected)
        self.assertFalse((self.tmp / "s1/1/err").exists())

    def test_progress_markers_keep_stdout_stderr_order(self):
        script_text = "\n".join([
            "python3 -c \"print('before')\"",
            "python3 -c \"import sys; [(sys.stdout.write('out%d\\n' % i), sys.stdout.flush(), sys.stderr.write('err%d\\n' % i), sys.stderr.flush()) for i in range(200)]\"",
            "python3 -c \"import sys; print('after', file=sys.stderr)\"",
        ]) + "\n"
        step_dir = self.tmp / "s9" / "1"
        step_dir.mkdir(parents=True)
        script_path = step_dir / "block.sh"
        script_path.write_text(script_text, encoding="utf-8")
        out_path = step_dir / "out"
        fake_stdout = io.StringIO()
        fake_stdout.isatty = lambda: True  # type: ignore[method-assign]
        prepared = []
        real_prepare = self.mod._prepare_progress_script

        def spy_prepare(*args, **kwargs):
            res = real_prepare(*args, **kwargs)
            prepared.append(res)
            return res

        with unittest.mock.patch.object(self.mod, "HAS_PTY", False), \
             unittest.mock.patch.object(self.mod, "in_run_block", return_value=False), \
             unittest.mock.patch.object(self.mod, "no_clipboard", return_value=True), \
             unittest.mock.patch.object(self.mod, "confirm_execution", return_value=(True, None)), \
             unittest.mock.patch.object(self.mod, "_prepare_progress_script", side_effect=spy_prepare), \
             unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
            rc = self.mod.run_script("s9/1", script_path, out_path)
        self.assertEqual(rc, 0)
        self.assertTrue(prepared and prepared[0] is not None, "progress instrumentation was not used")
        out_txt = out_path.read_text(encoding="utf-8")
        self.assertNotIn("__RB_STEP__", out_txt)
        got = [ln for ln in out_txt.splitlines() if re.fullmatch(r"(before|after|out\d+|err\d+)", ln)]
        expected = ["before"] + [x for i in range(200) for x in ("out%d" % i, "err%d" % i)] + ["after"]
        self.assertEqual(got, expected)

    def test_block_and_operation_durations_and_sub_items(self):
        # 1. format_duration covers ms, s, m, and h ranges cleanly
        self.assertEqual(self.mod.format_duration(0.0), "0ms")
        self.assertEqual(self.mod.format_duration(0.015), "15ms")
        self.assertEqual(self.mod.format_duration(0.999), "999ms")
        self.assertEqual(self.mod.format_duration(0.9996), "1.0s")
        self.assertEqual(self.mod.format_duration(3.42), "3.4s")
        self.assertEqual(self.mod.format_duration(65.2), "1m 5s")
        self.assertEqual(self.mod.format_duration(3665.0), "1h 1m 5s")

        # 2. Wall-clock block duration excludes PLAN confirmation wait
        work = self.tmp / "f49_work"
        work.mkdir()
        (work / "a.txt").write_text("alpha\n", encoding="utf-8")
        (work / "b.txt").write_text("beta\n", encoding="utf-8")
        os.environ["RUN_BLOCK_CWD"] = str(work)

        sdir = self.tmp / "s49"
        step1_dir = sdir / "1"
        step1_dir.mkdir(parents=True)
        script1 = step1_dir / "block.sh"
        out1 = step1_dir / "out"
        script1.write_text("echo ok_step\n", encoding="utf-8")

        fake_clock_vals = iter([1000.0, 1002.4])  # Popen..wait = 2.4s (after confirmation)

        def confirm_with_wait(*_args, **_kwargs):
            # Even if confirmation takes 100s, exec_started is captured after confirm_execution
            return True, ""

        buf1 = io.StringIO()
        with unittest.mock.patch.object(self.mod, "confirm_execution", side_effect=confirm_with_wait), \
             unittest.mock.patch.object(self.mod.time, "monotonic", side_effect=lambda: next(fake_clock_vals)), \
             contextlib.redirect_stdout(buf1):
            rc1 = self.mod.run_script("s49/1", script1, out1, auto_yes=False)
        self.assertEqual(rc1, 0)
        out1_txt = out1.read_text(encoding="utf-8")
        self.assertIn("[s49/1] END (2.4s)\n", out1_txt)
        self.assertIn("· 2.4s", buf1.getvalue())
        self.assertIn("│ Stats: ", buf1.getvalue())
        self.assertEqual(self.mod._step_status(sdir, "1"), "ok (2.4s)")
        meta1 = self.mod.read_step_meta(step1_dir)
        self.assertEqual(meta1.get("duration_ms"), 2400)
        self.assertEqual(meta1.get("exit_code"), 0)

        # Stats: still shows duration when RUN_BLOCK_TOKEN_STATS=false
        saved_tok = os.environ.get("RUN_BLOCK_TOKEN_STATS")
        os.environ["RUN_BLOCK_TOKEN_STATS"] = "false"
        try:
            end_no_tok = self.mod.build_box_body_lines(
                out1, rc=0, stats=self.mod.stats_line(out1), label="s49/1", sdir=sdir
            )
            self.assertTrue(any(ln.rstrip().endswith("2.4s") and ln.startswith("Stats:") for ln in end_no_tok))
        finally:
            if saved_tok is None:
                os.environ.pop("RUN_BLOCK_TOKEN_STATS", None)
            else:
                os.environ["RUN_BLOCK_TOKEN_STATS"] = saved_tok

        # 3. _ProgressLineFilter tracks per-operation durations and interleaved events deterministically
        t_seq = iter([10.0, 10.25, 13.65])
        step_map = {
            1: {"step": 1, "tag": "read", "desc": "cat a.txt", "line": 1, "end_line": 1},
            2: {"step": 2, "tag": "exec", "desc": "pytest -q", "line": 2, "end_line": 3},
        }
        pf = self.mod._ProgressLineFilter(step_map, total_steps=2, clock=lambda: next(t_seq))
        events = pf.feed_events("__RB_STEP__:1\nalpha\n__RB_STEP__:2\nfail\n")
        self.assertEqual(events[0][0], "prog")
        self.assertIn("[1/2] [read] cat a.txt", events[0][1])
        self.assertEqual(events[1], ("out", "alpha\n"))
        self.assertEqual(events[2][0], "prog")
        self.assertIn("✓ [1/2] (250ms)", events[2][1])
        self.assertIn("[2/2] [exec] pytest -q", events[2][1])
        self.assertEqual(events[3], ("out", "fail\n"))
        rem_out, rem_prog = pf.flush(rc=1)
        self.assertEqual(rem_out, "")
        self.assertIn("✗ [2/2] (3.4s)", rem_prog)
        self.assertEqual(
            pf.operation_timings(total_chars=11),
            [
                {
                    "step": 1, "tag": "read", "desc": "cat a.txt", "duration_ms": 250,
                    "line": 1, "end_line": 1, "lines": 1, "chars": 6, "bytes": 6,
                    "gpt": 2, "claude": 2, "share_pct": 54.5,
                    "out_line_start": 1, "out_line_end": 1,
                },
                {
                    "step": 2, "tag": "exec", "desc": "pytest -q", "duration_ms": 3400,
                    "line": 2, "end_line": 3, "lines": 1, "chars": 5, "bytes": 5,
                    "gpt": 2, "claude": 2, "share_pct": 45.5,
                    "out_line_start": 2, "out_line_end": 2,
                },
            ],
        )

        # Partial output without trailing newline before step marker (both same-chunk and split-chunk)
        # and CR / ANSI sequences keep out_line_start..out_line_end aligned with cleaned out lines
        t_seq_edge = iter([1.0, 1.1, 1.3, 1.6])
        step_map_edge = {
            1: {"step": 1, "tag": "exec", "desc": "printf no_nl", "line": 1, "end_line": 1},
            2: {"step": 2, "tag": "exec", "desc": "ansi and cr", "line": 2, "end_line": 2},
            3: {"step": 3, "tag": "exec", "desc": "final line", "line": 3, "end_line": 3},
        }
        pf_edge = self.mod._ProgressLineFilter(step_map_edge, total_steps=3, clock=lambda: next(t_seq_edge))
        pf_edge.line_base = 2
        out_chunks: list[str] = ["[s49/1] START\n", "\n"]
        for chunk in (
            "__RB_STEP__:1\npartial_one",
            "__RB_STEP__:2\n\x1b[32mold\rnew_two\x1b[0m\r\nsecond_line_no_nl__RB_STEP__:3\n",
            "third_line",
        ):
            out_s, _ = pf_edge.feed(chunk)
            if out_s:
                out_chunks.append(out_s)
        rem_s, _ = pf_edge.flush(rc=0)
        if rem_s:
            out_chunks.append(rem_s)
        if out_chunks and not out_chunks[-1].endswith("\n"):
            out_chunks.append("\n")
        out_chunks.append("\n[s49/1] END (600ms)\n")
        cleaned_out = self.mod._clean_out_text("".join(out_chunks))
        cleaned_lines = cleaned_out.splitlines()
        edge_timings = pf_edge.operation_timings(total_chars=len(cleaned_out))
        self.assertEqual(
            cleaned_lines[edge_timings[0]["out_line_start"] - 1 : edge_timings[0]["out_line_end"]],
            ["partial_one"],
        )
        self.assertEqual(
            cleaned_lines[edge_timings[1]["out_line_start"] - 1 : edge_timings[1]["out_line_end"]],
            ["new_two", "second_line_no_nl"],
        )
        self.assertEqual(
            cleaned_lines[edge_timings[2]["out_line_start"] - 1 : edge_timings[2]["out_line_end"]],
            ["third_line"],
        )

        # 4. Interactive run_script records per-op timings in live output, END box, and meta.json, and surfaces in -l
        step2_dir = sdir / "2"
        step2_dir.mkdir(parents=True)
        script2 = step2_dir / "block.sh"
        out2 = step2_dir / "out"
        script2.write_text("cat a.txt\ncat missing_file_f49\n", encoding="utf-8")
        buf2 = io.StringIO()
        buf2.isatty = lambda: True  # type: ignore[method-assign]
        with unittest.mock.patch.object(self.mod.sys, "stdout", buf2), \
             unittest.mock.patch.object(self.mod, "confirm_execution", return_value=(True, "")), \
             unittest.mock.patch.object(self.mod, "offer_clipboard_copy"):
            rc2 = self.mod.run_script("s49/2", script2, out2, auto_yes=False)
        self.assertNotEqual(rc2, 0)
        live2 = buf2.getvalue()
        self.assertIn("✓ [1/2] (", live2)
        self.assertIn("✗ [2/2] (", live2)
        self.assertNotIn("Steps:", live2)
        out2_txt = out2.read_text(encoding="utf-8")
        self.assertRegex(out2_txt, rf"\[s49/2\] END \(exit {rc2}, [^)\n]+\)\n")
        meta2 = self.mod.read_step_meta(step2_dir)
        self.assertEqual(meta2.get("exit_code"), rc2)
        self.assertEqual(meta2.get("failed_step"), 2)
        self.assertEqual(len(meta2.get("operations") or []), 2)
        out2_lines = out2_txt.splitlines()
        prev_end = 0
        for op in meta2["operations"]:
            with self.subTest(step=op["step"]):
                self.assertGreaterEqual(op["line"], 1)
                self.assertIn("share_pct", op)
                if op["lines"] > 0:
                    self.assertGreater(op["out_line_start"], prev_end)
                    self.assertEqual(op["out_line_end"] - op["out_line_start"] + 1, op["lines"])
                    self.assertLessEqual(op["out_line_end"], len(out2_lines))
                    prev_end = op["out_line_end"]
                else:
                    self.assertNotIn("out_line_start", op)

        list_buf = io.StringIO()
        with contextlib.redirect_stdout(list_buf):
            self.assertEqual(self.mod.cmd_list("s49"), 0)
        list_out = list_buf.getvalue()
        self.assertIn("ok (2.4s)", list_out)
        self.assertIn(f"exit {rc2} (", list_out)

        # 5. PLAN visually nests AST-expanded sub-items in both flat, multi-dir, ASCII, and color modes
        mixed_script = (
            "cd /tmp\n"
            "python3 - <<'PY'\n"
            "from pathlib import Path\n"
            + "\n".join(f"Path('src/f{i}.py').write_text('x')" for i in range(6))
            + "\n"
            + "\n".join(f"Path('tests/t{i}.py').read_text()" for i in range(5))
            + "\nPY\n"
            "cd /var\n"
            "ls -la\n"
        )
        mixed_sum = self.mod.summarize_script_actions(mixed_script, Path("/tmp/work"))
        with unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((96, 24))):
            mixed_box, _, _ = self.mod.format_safety_box("s49/3", [], default_yes=True, summary=mixed_sum)
        self.assertIn("  /tmp:", mixed_box)
        self.assertIn("    1. [python]  12 lines", mixed_box)
        self.assertIn("       ├─ [write]   src/f0.py", mixed_box)
        self.assertIn("       └─ [read]    tests/t0.py", mixed_box)
        self.assertIn("  /var:", mixed_box)
        self.assertIn("    2. [read]  ls -la", mixed_box)

        # ASCII fallback uses |- and `- connectors
        with io.TextIOWrapper(io.BytesIO(), encoding="ascii") as ascii_stream:
            with unittest.mock.patch.object(self.mod.sys, "stdout", ascii_stream), \
                 unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((96, 24))):
                ascii_box, _, _ = self.mod.format_safety_box("s49/3", [], default_yes=True, summary=mixed_sum)
        self.assertIn("       |- [write]   src/f0.py", ascii_box)
        self.assertIn("       `- [read]    tests/t0.py", ascii_box)

        # Colorized sub-items preserve [write] and [read] tag colors
        tty_stream = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        tty_stream.isatty = lambda: True  # type: ignore[method-assign]
        saved_nc = os.environ.pop("NO_COLOR", None)
        try:
            with unittest.mock.patch.object(self.mod.sys, "stdout", tty_stream), \
                 unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((96, 24))):
                col_box, _, _ = self.mod.format_safety_box("s49/3", [], default_yes=True, summary=mixed_sum)
            self.assertIn("\x1b[33m", col_box)
            self.assertIn("\x1b[2m├─ \x1b[0m\x1b[1;33m[write]\x1b[0m", col_box)
            self.assertIn("\x1b[2m└─ \x1b[0m\x1b[1;36m[read]\x1b[0m", col_box)
        finally:
            if saved_nc is not None:
                os.environ["NO_COLOR"] = saved_nc

    def test_deferred_end_session_ordering_and_in_step_start_session_rejection(self):
        # 1. Start session s1
        self._assert_ok(self._run(["--start", "--session", "s1"], input="Task: F79\n\ninitial session\n"))

        # Run a step in s1 that marks s1 done.
        script_body = f'"{sys.executable}" "{SCRIPT}" --done -m "finished F79"\n'
        offer_calls: list[tuple[str, Path, str]] = []

        def stub_offer(label, target_path, **kwargs):
            title_kind = str(kwargs.get("title_kind") or "END STEP")
            offer_calls.append((label, Path(target_path), title_kind))

        out_buf = io.StringIO()
        err_buf = io.StringIO()
        with unittest.mock.patch.object(self.mod, "offer_clipboard_copy", side_effect=stub_offer),              contextlib.redirect_stdout(out_buf),              contextlib.redirect_stderr(err_buf):
            rc = self.mod.cmd_normal("s1/1", script_body, auto_yes=False)
        self.assertEqual(rc, 0, msg=err_buf.getvalue())

        full_stdout = out_buf.getvalue()
        self.assertFalse((self.tmp / "s1").exists())
        self.assertTrue((self.tmp / "archive" / "s1.tar.gz").is_file())
        s1_arch_meta = self.mod.read_session_meta(self.tmp / "s1")
        self.assertTrue(s1_arch_meta.get("completed"))
        self.mod.restore_archived_session(self.tmp, "s1")
        step_out = (self.tmp / "s1" / "1" / "out").read_text(encoding="utf-8")

        # Step out log contains only the single-line diagnostic, NOT the TUI box
        self.assertIn("run: session s1 marked completed\n", step_out)
        self.assertNotIn("╭─ END SESSION", step_out)

        # In outer stdout, END STEP comes first, then END SESSION
        idx_end_step = full_stdout.index("╭─ END STEP ")
        idx_end_sess = full_stdout.index("╭─ END SESSION ")
        self.assertLess(idx_end_step, idx_end_sess)

        # Deferred END SESSION re-reads s1/meta.json AFTER update_session_stats(),
        # so the completing step s1/1 itself is counted (Steps: 1 (1 ok))
        end_sess_section = full_stdout[idx_end_sess:]
        self.assertRegex(end_sess_section, r"Step:\s+s1/0")
        self.assertRegex(end_sess_section, r"Workdir:\s+")
        self.assertRegex(end_sess_section, r"Task:\s+F79")
        self.assertRegex(end_sess_section, r"Steps:\s+1 \(1 ok\)")
        self.assertRegex(end_sess_section, r"Note:\s+finished F79")

        self.assertEqual(
            offer_calls,
            [("s1/1", self.tmp / "s1" / "1" / "out", "END STEP")],
        )
        s1_meta = self.mod.read_session_meta(self.tmp / "s1")
        self.assertTrue(s1_meta.get("completed"))

        # 2. Attempting to start a new session from inside a running step exits 2
        self._assert_ok(self._run(["--start", "--session", "s2"], input="Task: F80\n\nbody\n"))
        nested_start_script = f'printf "Task: F81\\n\\nnext body\\n" | "{sys.executable}" "{SCRIPT}"\n'
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            rc_nested = self.mod.cmd_normal("s2/1", nested_start_script, auto_yes=True)
        self.assertEqual(rc_nested, 2)
        s2_1_out = (self.tmp / "s2" / "1" / "out").read_text(encoding="utf-8")
        self.assertIn("cannot start a new session from inside a running block", s2_1_out)
        self.assertFalse((self.tmp / "s3").exists())

    def test_deferred_end_session_without_child_keeps_outer_end_step_clipboard(self):
        self._assert_ok(self._run(["--start", "--session", "s1"], input="Task: F79\n\nbody\n"))
        script_body = f'"{sys.executable}" "{SCRIPT}" --done -m "wrap up"\n'
        offer_calls: list[tuple[str, Path, str]] = []

        def stub_offer(label, target_path, **kwargs):
            title_kind = str(kwargs.get("title_kind") or "END STEP")
            offer_calls.append((label, Path(target_path), title_kind))

        out_buf = io.StringIO()
        with unittest.mock.patch.object(self.mod, "offer_clipboard_copy", side_effect=stub_offer),              contextlib.redirect_stdout(out_buf):
            rc = self.mod.cmd_normal("s1/1", script_body, auto_yes=False)
        self.assertEqual(rc, 0)
        full_stdout = out_buf.getvalue()
        self.assertLess(full_stdout.index("╭─ END STEP "), full_stdout.index("╭─ END SESSION "))
        # When no child session is spawned, outer END STEP still offers clipboard copy
        self.assertEqual(
            offer_calls,
            [("s1/1", self.tmp / "s1" / "1" / "out", "END STEP")],
        )


    def test_child_pager_env_vars_defaults_override_and_passthrough(self):
        expected_vars = (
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
        self.assertEqual(self.mod.CHILD_PAGER_ENV_VARS, expected_vars)
        os.environ.pop("RUN_BLOCK_PAGER", None)
        self.assertEqual(self.mod.get_setting("pager"), ("cat", "default"))

        dump_script = (
            "python3 - <<'PY'\n"
            "import json, os\n"
            f"keys = {expected_vars!r}\n"
            "print('PAGER_JSON=' + json.dumps({k: os.environ.get(k) for k in keys}, sort_keys=True))\n"
            "PY\n"
        )

        def _extract_pagers(step_num: int) -> dict[str, str | None]:
            out_text = (self.tmp / "spager" / str(step_num) / "out").read_text(encoding="utf-8")
            for ln in out_text.splitlines():
                if ln.startswith("PAGER_JSON="):
                    return json.loads(ln[len("PAGER_JSON="):])
            self.fail(f"missing PAGER_JSON in step {step_num} output:\n{out_text}")

        # 1. Default ("cat") overrides any parent pager environment variables
        for k in expected_vars:
            os.environ[k] = f"parent_{k.lower()}"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.mod.cmd_normal("spager/1", dump_script, auto_yes=True), 0)
        self.assertEqual(_extract_pagers(1), {k: "cat" for k in expected_vars})

        # 2. Custom RUN_BLOCK_PAGER override exports the custom command to all CHILD_PAGER_ENV_VARS
        os.environ["RUN_BLOCK_PAGER"] = "less -FRX"
        self.assertEqual(self.mod.get_setting("pager"), ("less -FRX", "env"))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.mod.cmd_normal("spager/2", dump_script, auto_yes=True), 0)
        self.assertEqual(_extract_pagers(2), {k: "less -FRX" for k in expected_vars})

        # 3. Passthrough tokens return ("", "env") and preserve parent pager env unchanged
        for token in ("0", "false", "no", "off", "inherit", "keep", "passthrough", "INHERIT", "Off"):
            with self.subTest(token=token):
                os.environ["RUN_BLOCK_PAGER"] = token
                self.assertEqual(self.mod.get_setting("pager"), ("", "env"))

        os.environ["RUN_BLOCK_PAGER"] = "inherit"
        os.environ["PAGER"] = "less -R"
        os.environ["GIT_PAGER"] = "delta"
        for k in expected_vars[2:]:
            os.environ.pop(k, None)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.mod.cmd_normal("spager/3", dump_script, auto_yes=True), 0)
        expected_passthrough = {k: None for k in expected_vars}
        expected_passthrough["PAGER"] = "less -R"
        expected_passthrough["GIT_PAGER"] = "delta"
        self.assertEqual(_extract_pagers(3), expected_passthrough)

        os.environ["RUN_BLOCK_PAGER"] = "off"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.mod.cmd_normal("spager/4", dump_script, auto_yes=True), 0)
        self.assertEqual(_extract_pagers(4), expected_passthrough)

    def test_child_step_env_defaults_modes_and_overrides(self):
        keys = (
            "GIT_EDITOR", "GIT_SEQUENCE_EDITOR", "EDITOR", "VISUAL",
            "GIT_TERMINAL_PROMPT", "DEBIAN_FRONTEND", "PIP_NO_INPUT",
            "GIT_SSH_COMMAND", "GIT_SSH",
        )
        dump_script = (
            "python3 - <<'PY'\n"
            "import json, os\n"
            f"keys = {keys!r}\n"
            "print('ENV_JSON=' + json.dumps({k: os.environ.get(k) for k in keys}, sort_keys=True))\n"
            "PY\n"
        )
        counter = [0]

        def _run(**env):
            for k in keys + ("RUN_BLOCK_STEP_EDITOR", "RUN_BLOCK_STEP_PROMPTS", "RUN_BLOCK_SANDBOX"):
                os.environ.pop(k, None)
            os.environ.update(env)
            counter[0] += 1
            n = counter[0]
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(self.mod.cmd_normal(f"senv/{n}", dump_script, auto_yes=True), 0)
            out_text = (self.tmp / "senv" / str(n) / "out").read_text(encoding="utf-8")
            for ln in out_text.splitlines():
                if ln.startswith("ENV_JSON="):
                    return json.loads(ln[len("ENV_JSON="):])
            self.fail(f"missing ENV_JSON in step {n} output:\n{out_text}")

        defaults = {
            "GIT_EDITOR": "true", "GIT_SEQUENCE_EDITOR": "true",
            "EDITOR": "false", "VISUAL": "false",
            "GIT_TERMINAL_PROMPT": "0", "DEBIAN_FRONTEND": "noninteractive",
            "PIP_NO_INPUT": "1", "GIT_SSH_COMMAND": "ssh -o BatchMode=yes", "GIT_SSH": None,
        }
        empty = {k: None for k in keys}
        for mode in ("off", "strict", "nonet"):
            with self.subTest(mode=mode):
                if mode != "off" and self.mod.detect_sandbox_backend() == "env-only":
                    continue
                self.assertEqual(_run(RUN_BLOCK_SANDBOX=mode, EDITOR="vim"), defaults)
        # Operator-exported prompt values win; editor values are overridden.
        got = _run(EDITOR="vim", GIT_TERMINAL_PROMPT="1", PIP_NO_INPUT="0",
                   DEBIAN_FRONTEND="dialog", GIT_SSH_COMMAND="ssh -v")
        self.assertEqual(got["EDITOR"], "false")
        self.assertEqual(got["GIT_TERMINAL_PROMPT"], "1")
        self.assertEqual(got["PIP_NO_INPUT"], "0")
        self.assertEqual(got["DEBIAN_FRONTEND"], "dialog")
        self.assertEqual(got["GIT_SSH_COMMAND"], "ssh -v")
        # GIT_SSH set: no SSH command default.
        got = _run(GIT_SSH="/bin/myssh")
        self.assertIsNone(got["GIT_SSH_COMMAND"])
        self.assertEqual(got["GIT_SSH"], "/bin/myssh")
        # Opt-outs leave the parent environment untouched.
        for token in ("off", "inherit"):
            with self.subTest(token=token):
                got = _run(RUN_BLOCK_STEP_EDITOR=token, EDITOR="vim", GIT_EDITOR="nano")
                self.assertEqual((got["EDITOR"], got["GIT_EDITOR"]), ("vim", "nano"))
                self.assertIsNone(got["VISUAL"])
                self.assertEqual(got["GIT_TERMINAL_PROMPT"], "0")
                got = _run(RUN_BLOCK_STEP_PROMPTS=token)
                for k in ("GIT_TERMINAL_PROMPT", "DEBIAN_FRONTEND", "PIP_NO_INPUT", "GIT_SSH_COMMAND"):
                    self.assertIsNone(got[k])
                self.assertEqual(got["EDITOR"], "false")
        self.assertEqual(_run(RUN_BLOCK_STEP_EDITOR="off", RUN_BLOCK_STEP_PROMPTS="off"), empty)

    def test_progress_command_whitespace_width_and_multiline_span_suffix(self):
        script = (
            "node -e '\n"
            "    const xs = [1, 2];\n"
            "\t\tconst total = xs.reduce((a, b) => a + b, 0);\n"
            "    console.log(total);\n"
            "'\n"
            "jq '\n"
            "    .items[]\n"
            "' data.json\n"
            "python3 - <<'PY'\n"
            "from pathlib import Path\n"
            "Path('alpha_very_long_python_output_target_filename_for_progress_truncation.txt').write_text('a')\n"
            "PY\n"
            "cat <<'EOF' > /tmp/very_long_heredoc_destination_directory/target_config_output.txt\n"
            "line_one\n"
            "line_two\n"
            "EOF\n"
        )
        analysis = self.mod.analyze_script(script, self.tmp)
        step_map = {int(s["step"]): s for s in analysis["operation_steps"]}
        self.assertEqual(len(step_map), 4)

        def clean_row(raw: str) -> str:
            ctrl = "\033[1A\r\033[2K"
            s = raw[len(ctrl) :] if raw.startswith(ctrl) else raw
            self.assertTrue(s.endswith("\n"))
            body = self.mod.ANSI_RE.sub("", s[:-1])
            self.assertNotIn("\n", body)
            return body

        tty_utf8 = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        tty_utf8.isatty = lambda: True  # type: ignore[method-assign]
        saved_nc = os.environ.pop("NO_COLOR", None)
        try:
            # 1. Multiline indentation collapses; suffix appears only when truncated and not python/heredoc
            with unittest.mock.patch.object(self.mod.sys, "stdout", tty_utf8), \
                 unittest.mock.patch.object(
                     self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((72, 24))
                 ):
                pf = self.mod._ProgressLineFilter(step_map, total_steps=4)
                b1 = clean_row(pf._format_step_banner(1))
                d1 = clean_row(pf._format_step_done(1, 0.05, collapsed=True))
                self.assertIn("node -e ' const xs = [1, 2]; const total =", b1)
                self.assertIn("node -e ' const xs = [1, 2]; const to", d1)
                self.assertTrue(b1.endswith("... (5 lines)"))
                self.assertTrue(d1.endswith("... (5 lines) (50ms)"))
                self.assertLessEqual(self.mod.display_width(b1), 72)
                self.assertLessEqual(self.mod.display_width(d1), 72)

                # Step 2 (3-line jq) fits within 72 cols after collapsing indentation -> omits (... lines)
                b2 = clean_row(pf._format_step_banner(2))
                d2 = clean_row(pf._format_step_done(2, 0.02, collapsed=True))
                self.assertEqual(b2, "▸ [2/4] [exec] jq ' .items[] ' data.json")
                self.assertEqual(d2, "✓ [2/4] [exec] jq ' .items[] ' data.json (20ms)")
                self.assertNotIn("lines)", b2)
                self.assertNotIn("lines)", d2)

                # Steps 3 (python) and 4 (heredoc) already carry line-count summaries -> plain ... truncation
                for step_idx in (3, 4):
                    with self.subTest(step_idx=step_idx):
                        bs = clean_row(pf._format_step_banner(step_idx))
                        ds = clean_row(pf._format_step_done(step_idx, 0.1, collapsed=True))
                        self.assertTrue(bs.endswith("..."))
                        self.assertNotRegex(bs, r"\.\.\. \(\d+ lines\)$")
                        self.assertTrue(ds.endswith("... (100ms)"))
                        self.assertNotRegex(ds, r"\.\.\. \(\d+ lines\) \(100ms\)$")
                        self.assertLessEqual(self.mod.display_width(bs), 72)
                        self.assertLessEqual(self.mod.display_width(ds), 72)

            # 2. Exact suffix budget boundary and narrow-width fallback (ASCII and wide CJK start)
            boundary_steps = {
                1: {
                    "step": 1, "tag": "exec",
                    "desc": "curl -fsSL https://example.test/api/v1/items\n    --header 'Accept: application/json'",
                    "line": 10, "end_line": 13,
                },
                2: {
                    "step": 2, "tag": "exec",
                    "desc": "日本語コマンド --option alpha\n\t--option beta --option gamma",
                    "line": 20, "end_line": 23,
                },
                3: {
                    "step": 3, "tag": "exec",
                    "desc": "echo café cafe\u0301 日本語 " + ("value_" * 12),
                    "line": 30, "end_line": 30,
                },
            }
            # Prefix "▸ [1/3] [exec]" is 14 cols (+1 space = 15); suffix "... (4 lines)" is 13 cols:
            # _hr_width()=29 -> avail=14 (fits 1 ASCII col + suffix, but 2-col '日' falls back to '...')
            # _hr_width()=28 -> avail=13 (no room for command prefix -> falls back to '...')
            # _hr_width()=30 -> avail=15 (fits 2-col '日' + suffix)
            with unittest.mock.patch.object(self.mod.sys, "stdout", tty_utf8):
                with unittest.mock.patch.object(self.mod, "_hr_width", return_value=29):
                    pf29 = self.mod._ProgressLineFilter(boundary_steps, total_steps=3)
                    self.assertEqual(clean_row(pf29._format_step_banner(1)), "▸ [1/3] [exec] c... (4 lines)")
                    b29_wide = clean_row(pf29._format_step_banner(2))
                    self.assertTrue(b29_wide.endswith("..."))
                    self.assertNotIn("(4 lines)", b29_wide)
                    self.assertLessEqual(self.mod.display_width(b29_wide), 29)
                with unittest.mock.patch.object(self.mod, "_hr_width", return_value=28):
                    pf28 = self.mod._ProgressLineFilter(boundary_steps, total_steps=3)
                    b28 = clean_row(pf28._format_step_banner(1))
                    self.assertTrue(b28.endswith("..."))
                    self.assertNotIn("(4 lines)", b28)
                    self.assertLessEqual(self.mod.display_width(b28), 28)
                with unittest.mock.patch.object(self.mod, "_hr_width", return_value=30):
                    pf30 = self.mod._ProgressLineFilter(boundary_steps, total_steps=3)
                    self.assertEqual(clean_row(pf30._format_step_banner(2)), "▸ [2/3] [exec] 日... (4 lines)")
                # Collapsed done at 40-col terminal via get_terminal_size: [100/120] [exec] + (120ms) leaves avail=13
                with unittest.mock.patch.object(
                    self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((40, 24))
                ):
                    pf40_done = self.mod._ProgressLineFilter(
                        {100: dict(boundary_steps[1], step=100)}, total_steps=120
                    )
                    d40 = clean_row(pf40_done._format_step_done(100, 0.12, collapsed=True))
                    self.assertTrue(d40.endswith("... (120ms)"))
                    self.assertNotIn("(4 lines)", d40)
                    self.assertLessEqual(self.mod.display_width(d40), 40)

            # 3. Strict <= _hr_width() single-row invariant across narrow terminals (<44 cols) and direct budgets
            tty_ascii = io.TextIOWrapper(io.BytesIO(), encoding="ascii")
            tty_ascii.isatty = lambda: True  # type: ignore[method-assign]
            for mode_name, stream, no_color in (("utf8", tty_utf8, False), ("ascii", tty_ascii, True)):
                if no_color:
                    os.environ["NO_COLOR"] = "1"
                else:
                    os.environ.pop("NO_COLOR", None)
                with unittest.mock.patch.object(self.mod.sys, "stdout", stream):
                    for term_cols in (32, 40, 41, 42, 43, 60, 80):
                        with unittest.mock.patch.object(
                            self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((term_cols, 24))
                        ):
                            hr = self.mod._hr_width()
                            pf_t = self.mod._ProgressLineFilter(boundary_steps, total_steps=3)
                            for step_idx in (1, 2, 3):
                                with self.subTest(mode=mode_name, term_cols=term_cols, step_idx=step_idx):
                                    self.assertLessEqual(
                                        self.mod.display_width(clean_row(pf_t._format_step_banner(step_idx))), hr
                                    )
                                    raw_d = pf_t._format_step_done(
                                        step_idx, 0.35, failed=(step_idx == 3), collapsed=True
                                    )
                                    self.assertTrue(raw_d.startswith("\033[1A\r\033[2K"))
                                    self.assertLessEqual(self.mod.display_width(clean_row(raw_d)), hr)
                    for hr_cols in (8, 12, 16, 18, 20, 24, 28, 36):
                        with unittest.mock.patch.object(self.mod, "_hr_width", return_value=hr_cols):
                            pf_w = self.mod._ProgressLineFilter(boundary_steps, total_steps=3)
                            for step_idx in (1, 2, 3):
                                with self.subTest(mode=mode_name, hr_cols=hr_cols, step_idx=step_idx):
                                    self.assertLessEqual(
                                        self.mod.display_width(clean_row(pf_w._format_step_banner(step_idx))),
                                        hr_cols,
                                    )
                                    raw_d = pf_w._format_step_done(
                                        step_idx, 0.35, failed=(step_idx == 3), collapsed=True
                                    )
                                    self.assertTrue(raw_d.startswith("\033[1A\r\033[2K"))
                                    self.assertLessEqual(self.mod.display_width(clean_row(raw_d)), hr_cols)
        finally:
            if saved_nc is None:
                os.environ.pop("NO_COLOR", None)
            else:
                os.environ["NO_COLOR"] = saved_nc

    def test_clean_out_text_linear_time_on_long_single_line_output(self):
        long_line = "x" * 600_000
        cases = (
            ("plain_no_cr", long_line + "\n", long_line + "\n"),
            ("crlf_endings", f"head\r\n{long_line}\r\ntail\r\n", f"head\n{long_line}\ntail\n"),
            (
                "cr_progress_overwrite",
                f"loading 10%\rloading 50%\r{long_line}\nnext_old\rnext_final\r\n",
                f"{long_line}\nnext_final\n",
            ),
            (
                "ansi_and_cr_on_long_line",
                f"\x1b[32m{long_line}\x1b[0m\rfinal_replacement\n",
                "final_replacement\n",
            ),
        )
        for name, raw, expected in cases:
            with self.subTest(case=name):
                cleaned = self._assert_fast(name, lambda: self.mod._clean_out_text(raw))
                self.assertEqual(cleaned, expected)

    def test_non_interactive_not_run_and_syntax_error_clamp_long_paths(self):
        deep_root = self.tmp
        for seg in (
            "workspace_alpha_segment_0123456789abcd",
            "workspace_beta_segment_0123456789abcde",
            "workspace_gamma_segment_0123456789abcd",
            "workspace_delta_segment_0123456789abcd",
            "workspace_omega_segment_0123456789abcd",
        ):
            deep_root = deep_root / seg
        work_dir = deep_root / "repo_workdir"
        base_dir = deep_root / "sessions_state_dir"
        work_dir.mkdir(parents=True)
        base_dir.mkdir(parents=True)
        os.environ["RUN_BLOCK_DIR"] = str(base_dir)
        os.environ["RUN_BLOCK_CWD"] = str(work_dir)

        def _field_rows(card_rows: list[str], key: str) -> list[str]:
            start = next(i for i, r in enumerate(card_rows) if r.startswith(f"│ {key}:"))
            rows = [card_rows[start]]
            idx = start + 1
            while idx < len(card_rows) and card_rows[idx].startswith("│ ") and card_rows[idx][2:3] == " ":
                rows.append(card_rows[idx])
                idx += 1
            return rows

        for cols in (80, 48):
            with self.subTest(cols=cols):
                sess = f"s_clamp_{cols}"
                sdir = base_dir / sess
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(self.mod.cmd_start(["--session", sess], stdin_text=""), 0)

                term_sz = os.terminal_size((cols, 24))
                max_card_w = self.mod.card_cols(cols)

                buf_nr = io.StringIO()
                with unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=term_sz), \
                     contextlib.redirect_stdout(buf_nr):
                    rc_nr = self.mod.cmd_normal(f"{sess}/2", "echo skipped_step\n")
                self.assertEqual(rc_nr, 2)
                nr_rows = buf_nr.getvalue().strip().splitlines()
                self.assertTrue(nr_rows[0].startswith("╭─ NOT RUN "))
                self.assertTrue(nr_rows[-1].startswith("╰─"))
                self.assertLessEqual(len(nr_rows), 24)
                for row in nr_rows:
                    self.assertLessEqual(self.mod.display_width(row), max_card_w)

                nr_out = sdir / "2" / "out"
                nr_reason = str(self.mod.read_step_meta(nr_out.parent).get("reason") or "")
                clip_nr, _, _ = self.mod.format_clipboard_box(
                    f"{sess}/2",
                    nr_out,
                    rc=rc_nr,
                    stats=self.mod.stats_line(nr_out),
                    title_kind="NOT RUN",
                    extra_lines=[f"Reason: {nr_reason}", f"Output: {nr_out}"],
                    sdir=sdir,
                    term_cols=cols,
                    term_rows=24,
                )
                clip_nr_rows = clip_nr.splitlines()
                for key in ("Workdir", "Output"):
                    f_rows = _field_rows(nr_rows, key)
                    self.assertEqual(len(f_rows), 2)
                    self.assertTrue(f_rows[1].endswith("…"))
                    self.assertEqual(f_rows, _field_rows(clip_nr_rows, key))

                buf_syn = io.StringIO()
                with unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=term_sz), \
                     contextlib.redirect_stdout(buf_syn):
                    rc_syn = self.mod.cmd_normal(f"{sess}/1", "echo ok\nif true; then\n")
                self.assertNotEqual(rc_syn, 0)
                syn_rows = buf_syn.getvalue().strip().splitlines()
                self.assertTrue(syn_rows[0].startswith("╭─ SYNTAX ERROR "))
                self.assertTrue(syn_rows[-1].startswith("╰─"))
                self.assertLessEqual(len(syn_rows), 24)
                for row in syn_rows:
                    self.assertLessEqual(self.mod.display_width(row), max_card_w)

                syn_step = sdir / "1"
                syn_script = syn_step / "block.sh"
                syn_out = syn_step / "out"
                err_lines = syn_out.read_text(encoding="utf-8").splitlines()[2:-1]
                clip_syn, _, _ = self.mod.format_clipboard_box(
                    f"{sess}/1",
                    syn_out,
                    rc=rc_syn,
                    stats=self.mod.stats_line(syn_out),
                    title_kind="SYNTAX ERROR",
                    extra_lines=[
                        f"Exit: {rc_syn}",
                        f"Script: {syn_script}",
                        f"Output: {syn_out}",
                        f"Error: {err_lines[0]}",
                        *(f"  {eline}" for eline in err_lines[1:]),
                    ],
                    sdir=sdir,
                    term_cols=cols,
                    term_rows=24,
                )
                clip_syn_rows = clip_syn.splitlines()
                for key in ("Workdir", "Script", "Output"):
                    f_rows = _field_rows(syn_rows, key)
                    self.assertEqual(len(f_rows), 2)
                    self.assertTrue(f_rows[1].endswith("…"))
                    self.assertEqual(f_rows, _field_rows(clip_syn_rows, key))


class TestRunnerSandboxMounts(RunBlockTestCase):
    def test_run_script_passes_session_mounts_to_sandbox_and_plan(self):
        P = self.mod.Path
        with self.mod.tempfile.TemporaryDirectory() as td:
            root = P(td).resolve()
            wdir = root / "proj"
            mnt = root / "tickets"
            wdir.mkdir()
            mnt.mkdir()
            sdir = P(self.tmp) / "s9"
            step_dir = sdir / "1"
            step_dir.mkdir(parents=True)
            self.mod.write_session_meta(sdir, [("Bundle-Workdir", str(wdir)), ("Bundle-Mount", f"{mnt}, /")])
            script_path = step_dir / "block.sh"
            script_path.write_text("true\n", encoding="utf-8")
            captured = {}

            def spy_sandbox(exec_cmd, **kwargs):
                captured.update(kwargs)
                return exec_cmd

            with unittest.mock.patch.object(self.mod, "HAS_PTY", False), \
                 unittest.mock.patch.object(self.mod, "in_run_block", return_value=False), \
                 unittest.mock.patch.object(self.mod, "no_clipboard", return_value=True), \
                 unittest.mock.patch.object(self.mod, "confirm_execution", return_value=(True, None)) as confirm, \
                 unittest.mock.patch.object(self.mod, "build_sandbox_exec", side_effect=spy_sandbox), \
                 unittest.mock.patch.object(self.mod.sys, "stdout", io.StringIO()):
                rc = self.mod.run_script("s9/1", script_path, step_dir / "out", sandbox_override="strict")
        self.assertEqual(rc, 0)
        self.assertEqual(captured["mounts"], [mnt])
        self.assertEqual(captured["sandbox_mode"], "strict")
        self.assertEqual(confirm.call_args.kwargs["summary"]["mounts"], [str(mnt)])


class TestStepExecution(RunBlockTestCase):
    """run_script step handoff: conflict decisions, auto-append, and edited scripts."""

    def _step(self, script_text):
        sdir = self.mod.start_session("s1")
        step_dir = sdir / "1"
        step_dir.mkdir(parents=True)
        script = step_dir / "block.sh"
        script.write_text(script_text, encoding="utf-8")
        return script, step_dir / "out"

    def test_auto_append_moves_conflicting_step_to_next_label_without_prompt(self):
        cases: list[tuple[str | None, bool, bool]] = [
            (None, False, True),
            ("0", False, True),
            ("1", False, False),
            ("true", False, False),
            (None, True, False),
        ]
        for idx, (env_val, cfg_on, expect_prompt) in enumerate(cases, 1):
            session = f"s{idx}"
            with self.subTest(env=env_val, config=cfg_on):
                sdir = self.mod.start_session(session)
                (sdir / "1").mkdir()
                (sdir / "1" / "block.sh").write_text("echo old\n", encoding="utf-8")
                self.mod.set_config_value("auto_append", "true" if cfg_on else "")
                env_patch = {} if env_val is None else {"RUN_BLOCK_AUTO_APPEND": env_val}
                fake_stdout = io.StringIO()
                fake_stdout.isatty = lambda: True  # type: ignore[method-assign]
                calls: list[tuple[tuple, dict]] = []
                with unittest.mock.patch.dict(os.environ, env_patch), \
                     unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
                     unittest.mock.patch.object(self.mod, "_resolve_step_conflict", return_value=("cancel", "")) as resolve, \
                     unittest.mock.patch.object(self.mod, "run_script", side_effect=lambda *a, **k: calls.append((a, k)) or 0), \
                     unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
                    if env_val is None:
                        os.environ.pop("RUN_BLOCK_AUTO_APPEND", None)
                    rc = self.mod.cmd_normal(f"{session}/1", "echo new\n")
                self.assertEqual(resolve.called, expect_prompt)
                self.assertEqual(rc, 2 if expect_prompt else 0)
                if not expect_prompt:
                    self.assertEqual(calls[-1][0][0], f"{session}/2")

    def test_auto_append_leaves_correct_next_step_untouched(self):
        sdir = self.mod.start_session("s1")
        (sdir / "1").mkdir()
        (sdir / "1" / "block.sh").write_text("echo old\n", encoding="utf-8")
        calls: list[tuple] = []
        with unittest.mock.patch.dict(os.environ, {"RUN_BLOCK_AUTO_APPEND": "1"}), \
             unittest.mock.patch.object(self.mod, "run_script", side_effect=lambda *a, **k: calls.append(a) or 0):
            self.assertEqual(self.mod.cmd_normal("s1/2", "echo next\n"), 0)
        self.assertEqual(calls[-1][0], "s1/2")

    def test_run_script_runs_the_edited_script_and_reports_syntax_errors(self):
        script, out = self._step("echo original\n")

        def fake_confirm_ok(_label, _text, **kwargs):
            self.assertNotIn("executor", kwargs)
            script.write_text("echo edited\n", encoding="utf-8")
            return True, ""

        with unittest.mock.patch.object(self.mod, "confirm_execution", side_effect=fake_confirm_ok), \
             contextlib.redirect_stdout(io.StringIO()):
            rc = self.mod.run_script("s1/1", script, out, auto_yes=False)
        self.assertEqual(rc, 0)
        saved = out.read_text(encoding="utf-8")
        self.assertEqual(saved.count("edited"), 1)
        self.assertEqual(saved.count("original"), 0)

        def fake_confirm_bad(_label, _text, **kwargs):
            script.write_text("if true; then\n", encoding="utf-8")
            return True, ""

        with unittest.mock.patch.object(self.mod, "confirm_execution", side_effect=fake_confirm_bad), \
             contextlib.redirect_stdout(io.StringIO()):
            rc_bad = self.mod.run_script("s1/1", script, out, auto_yes=False)
        self.assertNotEqual(rc_bad, 0)
        self.assertIn("syntax error", out.read_text(encoding="utf-8"))

    def test_run_script_records_reasoning_edited_before_execution(self):
        script, out = self._step("echo hi\n")
        plan = script.parent / self.mod.STEP_PLAN_FILE

        def fake_confirm(_label, _text, **_kwargs):
            plan.write_text("edited plan\n", encoding="utf-8")
            return True, ""

        with unittest.mock.patch.object(self.mod, "confirm_execution", side_effect=fake_confirm), \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.mod.run_script("s1/1", script, out, auto_yes=False, reasoning="old plan"), 0)
        self.assertEqual(self.mod.read_step_meta(script.parent).get("reasoning"), "edited plan")


class TestStepOutputColors(RunBlockTestCase):
    def test_sgr_colors_persist_to_out_ansi_while_out_stays_clean(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(self.mod.cmd_normal("s1/1", "printf '\\033[31mred\\033[0m \\033[2Kdone\\n'\n", auto_yes=True), 0)
            self.assertEqual(self.mod.cmd_normal("s1/2", "echo plain\n", auto_yes=True), 0)
        out = (self.tmp / "s1/1/out").read_text(encoding="utf-8")
        ansi = (self.tmp / "s1/1" / self.mod.STEP_OUT_ANSI_FILE).read_text(encoding="utf-8")
        self.assertEqual(out.count("\x1b"), 0)
        self.assertEqual(out.count("red done"), 1)
        self.assertEqual(ansi.count("\x1b[31mred\x1b[0m done"), 1)
        self.assertEqual(ansi.count("\x1b[2K"), 0)
        self.assertEqual(self.mod.ANSI_RE.sub("", ansi), out)
        self.assertFalse((self.tmp / "s1/2" / self.mod.STEP_OUT_ANSI_FILE).exists())

        # Retrying a step that previously produced out.ansi clears stale out.ansi even on syntax failure
        (self.tmp / "s1/1/block.sh").write_text("if true; then\n", encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertNotEqual(self.mod.cmd_retry("s1/1", auto_yes=True), 0)
        self.assertFalse((self.tmp / "s1/1" / self.mod.STEP_OUT_ANSI_FILE).exists())

    def test_progress_lines_use_muted_and_err_theme_roles(self):
        step_map = {1: {"step": 1, "line": 1, "end_line": 1, "tag": "exec", "desc": "ls"}}
        ctrl, reset = "\033[1A\r\033[2K", "\x1b[0m"

        def lines(color: bool, env: dict[str, str]) -> dict[str, str]:
            with unittest.mock.patch.multiple(
                self.mod, _use_color=lambda *a, **k: color, _supports_utf8=lambda *a, **k: True
            ), unittest.mock.patch.dict(os.environ, env):
                pf = self.mod._ProgressLineFilter(step_map, total_steps=1)
                return {
                    "banner": pf._format_step_banner(1),
                    "ok": pf._format_step_done(1, 0.05, collapsed=True),
                    "failed": pf._format_step_done(1, 0.05, failed=True, collapsed=True),
                    "failed_inline": pf._format_step_done(1, 0.05, failed=True),
                }

        plain = lines(False, {"COLORTERM": "truecolor"})
        self.assertEqual(plain["banner"], "▸ [1/1] [exec] ls\n")
        self.assertEqual(plain["banner"].count("\x1b"), 0)
        self.assertTrue(plain["ok"].startswith(ctrl))
        self.assertEqual(plain["ok"][len(ctrl):].count("\x1b"), 0)
        self.assertEqual(plain["failed_inline"].count("\x1b"), 0)
        cases = (({"COLORTERM": "truecolor", "TERM": "xterm"}, 24), ({"COLORTERM": "", "TERM": "xterm"}, 4))
        for env, depth in cases:
            with self.subTest(depth=depth):
                got = lines(True, env)
                muted = self.mod._theme_sgr_at("muted", depth, False)
                err = self.mod._theme_sgr_at("err", depth, False)
                self.assertEqual(got["banner"], f"{muted}{plain['banner'][:-1]}{reset}\n")
                self.assertEqual(got["ok"], f"{ctrl}{muted}{plain['ok'][len(ctrl):-1]}{reset}\n")
                self.assertEqual(got["failed"], f"{ctrl}{err}{plain['failed'][len(ctrl):-1]}{reset}\n")
                self.assertEqual(got["failed_inline"], f"{err}{plain['failed_inline'][:-1]}{reset}\n")
        self.assertEqual(self.mod._theme_sgr_at("muted", 24, False), "\x1b[38;2;140;151;173m")
        self.assertEqual(self.mod._theme_sgr_at("err", 4, False), "\x1b[31m")


class TestBundlePreRunAndPostRunStepHooks(RunBlockTestCase):
    def test_bundle_pre_run_persists_env_functions_and_shell_options_across_steps(self):
        lib = self.tmp / "jtools_functions.sh"
        lib.write_text(
            "echo 'jtools loading chatter'\n"
            "sb() { export SB_LEVEL=\"$1\"; printf 'sb chatter %s\\n' \"$1\"; }\n"
            "helper_tag() { printf 'tag:%s:%s\\n' \"$BUILD\" \"$SB_LEVEL\"; }\n",
            encoding="utf-8",
        )
        stdin_bundle = (
            f"Bundle-Pre-Run: export BUILD=APP && source {self.mod.shlex.quote(str(lib))} && sb 1 && set -u\n"
            "Role: work\n\n"
            "===== Prompt =====\n"
            "Run build steps\n"
        )
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.mod.cmd_start(["--session", "s1"], stdin_text=stdin_bundle), 0)
            rc1 = self.mod.cmd_normal(
                "s1/1",
                "helper_tag\nprintf 'opts:%s\\n' \"$-\"\n",
                auto_yes=True,
            )
            rc2 = self.mod.cmd_normal(
                "s1/2",
                "printf 'step2:%s:%s\\n' \"$BUILD\" \"$SB_LEVEL\"\n",
                auto_yes=True,
            )
        self.assertEqual((rc1, rc2), (0, 0))
        out1 = (self.tmp / "s1/1/out").read_text(encoding="utf-8")
        out2 = (self.tmp / "s1/2/out").read_text(encoding="utf-8")
        self.assertEqual(out1.count("jtools loading chatter"), 0)
        self.assertEqual(out1.count("sb chatter"), 0)
        self.assertEqual(out1.count("tag:APP:1"), 1)
        self.assertRegex(out1, r"opts:[A-Za-z]*u[A-Za-z]*")
        self.assertEqual(out2.count("step2:APP:1"), 1)

    def test_bundle_pre_run_nonzero_exit_fails_fast_and_captures_stderr(self):
        for pre_cmd, expected_rc, err_token in (
            ("echo 'routine stdout'; echo 'missing profile' >&2; false", 1, "missing profile"),
            ("echo 'hidden stdout'; echo 'fatal init' >&2; exit 7", 7, "fatal init"),
        ):
            with self.subTest(pre_cmd=pre_cmd):
                sess = f"s_pre_{expected_rc}"
                stdin_bundle = f"Bundle-Pre-Run: {pre_cmd}\n\n===== Prompt =====\nTest\n"
                marker_file = self.tmp / f"ran_{expected_rc}"
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(self.mod.cmd_start(["--session", sess], stdin_text=stdin_bundle), 0)
                    rc = self.mod.cmd_normal(
                        f"{sess}/1",
                        f"touch {self.mod.shlex.quote(str(marker_file))}\necho 'BODY_RAN'\n",
                        auto_yes=True,
                    )
                self.assertEqual(rc, expected_rc)
                self.assertFalse(marker_file.exists())
                out = (self.tmp / sess / "1/out").read_text(encoding="utf-8")
                self.assertEqual(out.count("routine stdout"), 0)
                self.assertEqual(out.count("hidden stdout"), 0)
                self.assertEqual(out.count("BODY_RAN"), 0)
                self.assertEqual(out.count(err_token), 1)
                self.assertEqual(out.count(f"[{sess}/1] PRE-RUN ERROR (exit {expected_rc})"), 1)
                meta = self.mod.read_step_meta(self.tmp / sess / "1")
                self.assertEqual((meta["outcome"], meta["exit_code"]), ("failed", expected_rc))

    def test_bundle_post_run_filters_step_out_and_out_ansi_and_scrubs_env(self):
        stdin_bundle = (
            'Bundle-Post-Run: sed "s/SECRET_VAL/REDACTED:${OPENAI_API_KEY:-SCRUBBED}/g" | grep -v "^DROP:"\n\n'
            "===== Prompt =====\nFilter output\n"
        )
        os.environ["OPENAI_API_KEY"] = "sk-parent-should-be-scrubbed"
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(self.mod.cmd_start(["--session", "s1"], stdin_text=stdin_bundle), 0)
                rc1 = self.mod.cmd_normal(
                    "s1/1",
                    "printf '\033[32mKEEP: token=SECRET_VAL\033[0m\nDROP: SECRET_VAL\n'\n",
                    auto_yes=True,
                )
                rc2 = self.mod.cmd_normal(
                    "s1/2",
                    "printf 'plain=SECRET_VAL\n'\n",
                    auto_yes=True,
                )
        finally:
            os.environ.pop("OPENAI_API_KEY", None)
        self.assertEqual((rc1, rc2), (0, 0))
        out1_path = self.tmp / "s1/1/out"
        ansi1_path = self.tmp / "s1/1" / self.mod.STEP_OUT_ANSI_FILE
        out1 = out1_path.read_text(encoding="utf-8")
        ansi1 = ansi1_path.read_text(encoding="utf-8")
        self.assertEqual(out1.count("SECRET_VAL"), 0)
        self.assertEqual(out1.count("sk-parent-should-be-scrubbed"), 0)
        self.assertEqual(out1.count("DROP:"), 0)
        self.assertEqual(out1.count("KEEP: token=REDACTED:SCRUBBED"), 1)
        self.assertEqual(ansi1.count("SECRET_VAL"), 0)
        self.assertEqual(ansi1.count("\x1b[32mKEEP: token=REDACTED:SCRUBBED\x1b[0m"), 1)
        self.assertEqual(self.mod.ANSI_RE.sub("", ansi1), out1)
        payload1 = self.mod.step_payload(out1_path).decode("utf-8")
        self.assertEqual(payload1.count("SECRET_VAL"), 0)
        self.assertEqual(payload1.count("KEEP: token=REDACTED:SCRUBBED"), 1)
        out2 = (self.tmp / "s1/2/out").read_text(encoding="utf-8")
        self.assertEqual(out2.count("SECRET_VAL"), 0)
        self.assertEqual(out2.count("plain=REDACTED:SCRUBBED"), 1)
        self.assertFalse((self.tmp / "s1/2" / self.mod.STEP_OUT_ANSI_FILE).exists())

    def test_bundle_post_run_fails_closed_on_nonzero_filter_exit_and_suppresses_out_ansi(self):
        stdin_bundle = (
            "Bundle-Post-Run: echo 'filter failure detail' >&2; exit 5\n\n"
            "===== Prompt =====\nFail closed\n"
        )
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(self.mod.cmd_start(["--session", "s1"], stdin_text=stdin_bundle), 0)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = self.mod.cmd_normal(
                "s1/1",
                "printf '\033[31mLEAKED_SECRET_123\033[0m\n'\n",
                auto_yes=True,
            )
        self.assertEqual(rc, 0)
        out_path = self.tmp / "s1/1/out"
        ansi_path = self.tmp / "s1/1" / self.mod.STEP_OUT_ANSI_FILE
        out = out_path.read_text(encoding="utf-8")
        self.assertEqual(out.count("LEAKED_SECRET_123"), 0)
        self.assertEqual(buf.getvalue().count("LEAKED_SECRET_123"), 0)
        self.assertFalse(ansi_path.exists())
        self.assertIn(
            "[s1/1] POST-RUN ERROR (exit 5): output suppressed by Bundle-Post-Run (filter failure detail)",
            out,
        )
        payload = self.mod.step_payload(out_path).decode("utf-8")
        self.assertEqual(payload.count("LEAKED_SECRET_123"), 0)
        self.assertIn("POST-RUN ERROR (exit 5)", payload)

    def test_bundle_post_run_fails_closed_on_oserror(self):
        out, ok = self.mod.run_bundle_post_run_filter(
            "UNFILTERED_SECRET_TEXT\n",
            "cat",
            label="s1/1",
            work_dir=self.tmp,
            shell_bin="/nonexistent_shell_binary_xyz",
        )
        self.assertFalse(ok)
        self.assertEqual(out.count("UNFILTERED_SECRET_TEXT"), 0)
        self.assertIn("[s1/1] POST-RUN ERROR (exit ", out)
        self.assertIn("output suppressed by Bundle-Post-Run (", out)


class TestRepeatedMarkersAndFunctionProgress(RunBlockTestCase):
    def test_repeated_markers_accumulate_durations_and_keep_monotonic_ranges(self):
        step_map = {
            1: {"step": 1, "tag": "exec", "desc": "helper", "line": 1, "end_line": 1},
            2: {"step": 2, "tag": "read", "desc": "cat mid.txt", "line": 2, "end_line": 2},
            3: {"step": 3, "tag": "git", "desc": "git status -sb", "line": 3, "end_line": 3},
        }

        # 1. Consecutive and silent-interleaved repeats coalesce cleanly and accumulate step_durations
        ticks_a = iter([1.0, 1.10, 1.25, 1.30, 1.50, 1.58])
        pf_a = self.mod._ProgressLineFilter(step_map, total_steps=3, clock=lambda: next(ticks_a))
        out_a1, _ = pf_a.feed(
            "__RB_STEP__:1\na1\n__RB_STEP__:1\na2\n__RB_STEP__:2\n__RB_STEP__:1\na3\n__RB_STEP__:3\nc1\n"
        )
        out_a2, _ = pf_a.flush(rc=0)
        cleaned_a = self.mod._clean_out_text(out_a1 + out_a2)
        lines_a = cleaned_a.splitlines()
        self.assertAlmostEqual(pf_a.step_durations[1], 0.45, places=6)
        self.assertAlmostEqual(pf_a.step_durations[2], 0.05, places=6)
        self.assertAlmostEqual(pf_a.step_durations[3], 0.08, places=6)
        timings_a = pf_a.operation_timings(total_chars=len(cleaned_a))
        self.assertEqual([t["step"] for t in timings_a], [1, 2, 3])
        self.assertEqual([t["duration_ms"] for t in timings_a], [450, 50, 80])
        self.assertEqual(
            lines_a[timings_a[0]["out_line_start"] - 1 : timings_a[0]["out_line_end"]],
            ["a1", "a2", "a3"],
        )
        self.assertNotIn("out_line_start", timings_a[1])
        self.assertEqual(
            lines_a[timings_a[2]["out_line_start"] - 1 : timings_a[2]["out_line_end"]],
            ["c1"],
        )

        # 2. Silent first invocation followed by output after another step relocates range monotonically
        ticks_b = iter([2.0, 2.12, 2.20, 2.38])
        pf_b = self.mod._ProgressLineFilter(step_map, total_steps=2, clock=lambda: next(ticks_b))
        out_b1, _ = pf_b.feed("__RB_STEP__:1\n__RB_STEP__:2\nfirst_out\n__RB_STEP__:1\nsecond_out\n")
        out_b2, _ = pf_b.flush(rc=0)
        cleaned_b = self.mod._clean_out_text(out_b1 + out_b2)
        lines_b = cleaned_b.splitlines()
        timings_b = pf_b.operation_timings(total_chars=len(cleaned_b))
        self.assertEqual([t["step"] for t in timings_b], [2, 1])
        self.assertEqual([t["duration_ms"] for t in timings_b], [80, 300])
        self.assertEqual(lines_b[timings_b[0]["out_line_start"] - 1 : timings_b[0]["out_line_end"]], ["first_out"])
        self.assertEqual(lines_b[timings_b[1]["out_line_start"] - 1 : timings_b[1]["out_line_end"]], ["second_out"])

        # 3. Interleaved non-empty output across repeated markers stays monotonic, non-overlapping, and aligned
        ticks_c = iter([5.0, 5.10, 5.30, 5.60, 5.85, 5.90])
        pf_c = self.mod._ProgressLineFilter(step_map, total_steps=3, clock=lambda: next(ticks_c))
        pf_c.line_base = 2
        chunks_c = ["[s1/1] START\n", "\n"]
        out_c1, _ = pf_c.feed(
            "__RB_STEP__:1\nh1_a\n__RB_STEP__:2\nh2_a\n__RB_STEP__:1\nh1_b\n__RB_STEP__:2\nh2_b\n__RB_STEP__:3\ntail\n"
        )
        out_c2, _ = pf_c.flush(rc=0)
        chunks_c.extend([out_c1, out_c2, "\n[s1/1] END (900ms)\n"])
        cleaned_c = self.mod._clean_out_text("".join(chunks_c))
        lines_c = cleaned_c.splitlines()
        self.assertAlmostEqual(pf_c.step_durations[1], 0.40, places=6)
        self.assertAlmostEqual(pf_c.step_durations[2], 0.45, places=6)
        self.assertAlmostEqual(pf_c.step_durations[3], 0.05, places=6)
        timings_c = pf_c.operation_timings(total_chars=len(cleaned_c))
        prev_end = 0
        expected_slices = [["h1_a"], ["h2_a"], ["h1_b"], ["h2_b"], ["tail"]]
        self.assertEqual(len(timings_c), len(expected_slices))
        for op, exp_lines in zip(timings_c, expected_slices):
            with self.subTest(step=op["step"], start=op.get("out_line_start")):
                self.assertGreater(op["out_line_start"], prev_end)
                self.assertEqual(op["out_line_end"] - op["out_line_start"] + 1, op["lines"])
                self.assertEqual(
                    lines_c[op["out_line_start"] - 1 : op["out_line_end"]],
                    exp_lines,
                )
                prev_end = op["out_line_end"]
        self.assertEqual(sum(op["duration_ms"] for op in timings_c if op["step"] == 1), 400)
        self.assertEqual(sum(op["duration_ms"] for op in timings_c if op["step"] == 2), 450)
        self.assertEqual(sum(op["duration_ms"] for op in timings_c if op["step"] == 3), 50)

    def test_interactive_run_script_skips_function_bodies_and_preserves_captured_stdout(self):
        d = chr(36)
        work = self.tmp / "fn_prog_work"
        work.mkdir()
        (work / "a.txt").write_text("alpha\n", encoding="utf-8")
        (work / "b.txt").write_text("beta\n", encoding="utf-8")
        sdir = self.tmp / "s_fn_prog"
        step_dir = sdir / "1"
        step_dir.mkdir(parents=True)
        script_p = step_dir / "block.sh"
        out_p = step_dir / "out"
        script_p.write_text(
            "emit_file() {\n"
            "  local path_arg unused_var\n"
            f'  path_arg="{d}1"\n'
            f'  cat "{d}path_arg"\n'
            "}\n"
            "function format_tag {\n"
            "  local val\n"
            f'  val="{d}1"\n'
            f'  printf "TAG:%s\\n" "{d}val"\n'
            "}\n"
            "emit_file a.txt\n"
            f"res={d}(emit_file b.txt)\n"
            f"tag={d}(format_tag ok)\n"
            "{\n"
            "  cat a.txt\n"
            "} > brace_out.txt\n"
            "(\n"
            "  cat b.txt\n"
            ")\n"
            "emit_file a.txt\n"
            f'printf "CAP=%s|%s\\n" "{d}res" "{d}tag"\n',
            encoding="utf-8",
        )
        os.environ["RUN_BLOCK_CWD"] = str(work)
        os.environ.pop("RUN_BLOCK_PROGRESS", None)
        buf_live = io.StringIO()
        buf_live.isatty = lambda: True  # type: ignore[method-assign]
        with unittest.mock.patch.object(self.mod.sys, "stdout", buf_live), \
             unittest.mock.patch.object(self.mod, "confirm_execution", return_value=(True, "")), \
             unittest.mock.patch.object(self.mod, "offer_clipboard_copy"):
            rc = self.mod.run_script("s_fn_prog/1", script_p, out_p, auto_yes=False)
        self.assertEqual(rc, 0)
        live_text = self.mod.ANSI_RE.sub("", buf_live.getvalue())
        self.assertEqual(live_text.count("__RB_STEP__"), 0)
        # Top-level steps execute once each without repeating internal helper indices
        banner_indices = re.findall(r"[▸>] \[(\d+/\d+)\]", live_text)
        self.assertEqual(len(banner_indices), len(set(banner_indices)))
        self.assertGreaterEqual(len(banner_indices), 4)

        saved_out = out_p.read_text(encoding="utf-8")
        self.assertEqual(saved_out.count("__RB_STEP__"), 0)
        self.assertIn("CAP=beta|TAG:ok\n", saved_out)
        self.assertEqual((work / "brace_out.txt").read_text(encoding="utf-8"), "alpha\n")

        meta = self.mod.read_step_meta(step_dir)
        out_lines = saved_out.splitlines()
        prev_end = 0
        for op in meta.get("operations") or []:
            if op["lines"] > 0:
                self.assertGreater(op["out_line_start"], prev_end)
                self.assertEqual(op["out_line_end"] - op["out_line_start"] + 1, op["lines"])
                self.assertLessEqual(op["out_line_end"], len(out_lines))
                prev_end = op["out_line_end"]

    def test_post_run_filters_pre_marker_output_and_keeps_line_ranges_aligned(self):
        step_map = {
            1: {"step": 1, "tag": "read", "desc": "cat a.txt", "line": 3, "end_line": 3},
            2: {"step": 2, "tag": "read", "desc": "cat b.txt", "line": 4, "end_line": 4},
        }
        # 1. Unit checks: Bundle-Post-Run removing or expanding pre-marker lines keeps out_line_start..out_line_end aligned
        for mode, filter_fn, exp_pre, exp_s1, exp_s2 in (
            (
                "shrink_pre",
                lambda s: ("".join(ln for ln in s.splitlines(keepends=True) if "DROP" not in ln), True),
                ["PRE_KEEP"],
                ["STEP1_KEEP"],
                ["STEP2_A", "STEP2_B"],
            ),
            (
                "drop_all_pre",
                lambda s: ("".join(ln for ln in s.splitlines(keepends=True) if not ln.startswith("PRE_")), True),
                [],
                ["STEP1_DROP", "STEP1_KEEP"],
                ["STEP2_A", "STEP2_B"],
            ),
            (
                "expand_pre",
                lambda s: (s.replace("PRE_KEEP\n", "PRE_KEEP_1\nPRE_KEEP_2\nPRE_KEEP_3\n"), True),
                ["PRE_DROP", "PRE_KEEP_1", "PRE_KEEP_2", "PRE_KEEP_3"],
                ["STEP1_DROP", "STEP1_KEEP"],
                ["STEP2_A", "STEP2_B"],
            ),
        ):
            with self.subTest(mode=mode):
                ticks = iter([1.0, 1.1, 1.25])
                pf = self.mod._ProgressLineFilter(step_map, total_steps=2, clock=lambda: next(ticks))
                pf.line_base = 2
                out1, _ = pf.feed(
                    "PRE_DROP\nPRE_KEEP\n"
                    "__RB_STEP__:1\nSTEP1_DROP\nSTEP1_KEEP\n"
                    "__RB_STEP__:2\nSTEP2_A\nSTEP2_B\n"
                )
                out2, _ = pf.flush(rc=0)
                raw_captured = self.mod._clean_out_text(out1 + out2)
                filt_captured, _ = filter_fn(raw_captured)
                pf.filter_captured_output(filter_fn)
                full_out = "[s1/1] START\n\n" + filt_captured + "\n[s1/1] END (250ms)\n"
                out_lines = full_out.splitlines()
                timings = pf.operation_timings(total_chars=len(full_out))
                self.assertEqual(len(timings), 2)
                self.assertEqual(
                    out_lines[2 : 2 + len(exp_pre)],
                    exp_pre,
                )
                self.assertEqual(
                    out_lines[timings[0]["out_line_start"] - 1 : timings[0]["out_line_end"]],
                    exp_s1,
                )
                self.assertEqual(
                    out_lines[timings[1]["out_line_start"] - 1 : timings[1]["out_line_end"]],
                    exp_s2,
                )

        # 2. End-to-end execution with Bundle-Post-Run and uninstrumented leading echo output
        work = self.tmp / "post_pre_work"
        work.mkdir()
        (work / "a.txt").write_text("DROP_INNER\nALPHA_LINE\n", encoding="utf-8")
        (work / "b.txt").write_text("BETA_LINE\n", encoding="utf-8")
        bundle = (
            "Bundle-Protocol: 1\n"
            f"Bundle-Workdir: {work}\n"
            "Bundle-Post-Run: sed '/^DROP_/d'\n"
            "\n"
            "===== Rules =====\n"
            "Rule text.\n"
        )
        buf_init = io.StringIO()
        with contextlib.redirect_stdout(buf_init):
            self.assertEqual(self.mod.cmd_start(["--session", "s_post_pre"], stdin_text=bundle), 0)

        step_dir = self.tmp / "s_post_pre" / "1"
        step_dir.mkdir(parents=True, exist_ok=True)
        script_p = step_dir / "block.sh"
        out_p = step_dir / "out"
        script_p.write_text(
            "echo DROP_PRE_1\n"
            "echo KEEP_PRE\n"
            "echo DROP_PRE_2\n"
            "cat a.txt\n"
            "cat b.txt\n",
            encoding="utf-8",
        )
        os.environ.pop("RUN_BLOCK_PROGRESS", None)
        buf_live = io.StringIO()
        buf_live.isatty = lambda: True  # type: ignore[method-assign]
        with unittest.mock.patch.object(self.mod.sys, "stdout", buf_live), \
             unittest.mock.patch.object(self.mod, "confirm_execution", return_value=(True, "")), \
             unittest.mock.patch.object(self.mod, "offer_clipboard_copy"):
            rc = self.mod.run_script("s_post_pre/1", script_p, out_p, auto_yes=False)
        self.assertEqual(rc, 0)
        saved_out = out_p.read_text(encoding="utf-8")
        saved_lines = saved_out.splitlines()
        self.assertEqual(saved_out.count("DROP_"), 0)
        meta = self.mod.read_step_meta(step_dir)
        ops = meta.get("operations") or []
        self.assertEqual(len(ops), 2)
        self.assertEqual(
            saved_lines[ops[0]["out_line_start"] - 1 : ops[0]["out_line_end"]],
            ["ALPHA_LINE"],
        )
        self.assertEqual(
            saved_lines[ops[1]["out_line_start"] - 1 : ops[1]["out_line_end"]],
            ["BETA_LINE"],
        )


class TestStepInterrupt(RunBlockTestCase):
    """SIGINT during execution: own process group, signal ladder, interrupted outcome."""

    def _run_step(self, step, script_text, grace_ms):
        sdir = self.tmp / "s1"
        if not sdir.is_dir():
            sdir = self.mod.start_session("s1")
        step_dir = sdir / step
        step_dir.mkdir(parents=True)
        script = step_dir / "block.sh"
        script.write_text(script_text, encoding="utf-8")
        env = {"RUN_BLOCK_HEADLESS": "1", "RUN_BLOCK_INTERRUPT_GRACE_MS": str(grace_ms)}
        handler = signal.getsignal(signal.SIGINT)
        started = time.monotonic()
        with unittest.mock.patch.dict(os.environ, env), \
             unittest.mock.patch.object(self.mod, "confirm_execution", return_value=(True, "")), \
             contextlib.redirect_stdout(io.StringIO()):
            rc = self.mod.run_script(f"s1/{step}", script, step_dir / "out", auto_yes=True)
        elapsed = time.monotonic() - started
        self.assertIs(signal.getsignal(signal.SIGINT), handler)
        return rc, elapsed, step_dir

    def test_sigint_to_run_stops_the_step_group_and_keeps_output(self):
        script = 'echo before\np=$PPID\n( sleep 0.2; kill -INT "$p" ) &\nsleep 30\necho after\n'
        rc, elapsed, step_dir = self._run_step("1", script, 5000)
        self.assertEqual(rc, 130)
        self.assertLess(elapsed, 5.0)
        meta = self.mod.read_step_meta(step_dir)
        self.assertEqual((meta["outcome"], meta["exit_code"]), ("interrupted", 130))
        out = (step_dir / "out").read_text(encoding="utf-8")
        self.assertEqual(out.count("before"), 1)
        self.assertEqual(out.count("after"), 0)
        self.assertEqual(out.count("] END (interrupted, exit 130, "), 1)
        stats = self.mod.read_session_meta(step_dir.parent)["stats"]
        self.assertEqual((stats["interrupted"], stats["failed"]), (1, 0))

    def test_signal_ladder_escalates_past_ignored_signals(self):
        script = 'trap "" INT TERM\np=$PPID\n( sleep 0.2; kill -INT "$p"{second} ) &\nsleep 30\n'
        cases = (
            ("grace elapses", "1", 100, ""),
            ("grace 0 kills at once", "2", 0, ""),
            ("second SIGINT skips grace", "3", 60000, '; sleep 0.2; kill -INT "$p"'),
        )
        for name, step, grace, second in cases:
            with self.subTest(name):
                rc, elapsed, step_dir = self._run_step(step, script.format(second=second), grace)
                self.assertEqual(rc, 130)
                self.assertLess(elapsed, 5.0)
                self.assertEqual(self.mod.read_step_meta(step_dir)["outcome"], "interrupted")

    def test_sigkill_retries_until_surviving_descendant_exits(self):
        script = 'trap "" INT TERM\np=$PPID\n( sleep 0.2; kill -INT "$p"{second} ) &\nsleep 30\n'
        cases = (
            ("grace 0", "1", 0, ""),
            ("large grace forced", "2", 60000, '; sleep 0.2; kill -INT "$p"'),
        )
        real_killpg = os.killpg
        for name, step, grace, second in cases:
            with self.subTest(name):
                sent: list[int] = []
                dropped = False

                def fake_killpg(pgid, sig):
                    nonlocal dropped
                    sent.append(sig)
                    if sig == signal.SIGKILL and not dropped:
                        dropped = True
                        return
                    real_killpg(pgid, sig)

                with unittest.mock.patch.object(os, "killpg", side_effect=fake_killpg):
                    rc, elapsed, step_dir = self._run_step(step, script.format(second=second), grace)
                meta = self.mod.read_step_meta(step_dir)
                self.assertEqual((rc, meta["outcome"], meta["exit_code"]), (130, "interrupted", 130))
                self.assertLess(elapsed, 5.0)
                self.assertGreaterEqual(sent.count(signal.SIGKILL), 2)

    def test_stopped_step_is_continued_and_stops_within_grace(self):
        script = (
            'echo before\np=$PPID\n( sleep 0.3; kill -INT "$p" ) &\n'
            'kill -STOP $$\nsleep 30\necho after\n'
        )
        rc, elapsed, step_dir = self._run_step("1", script, 60000)
        self.assertEqual(rc, 130)
        self.assertLess(elapsed, 5.0)
        self.assertEqual(self.mod.read_step_meta(step_dir)["outcome"], "interrupted")
        out = (step_dir / "out").read_text(encoding="utf-8")
        self.assertEqual((out.count("before"), out.count("after")), (1, 0))

    def test_step_ended_by_sigint_is_interrupted(self):
        rc, _, step_dir = self._run_step("1", "echo self\nkill -INT $$\n", 5000)
        self.assertEqual(rc, 130)
        self.assertEqual(self.mod.read_step_meta(step_dir)["outcome"], "interrupted")

    def test_plain_failure_stays_failed(self):
        rc, _, step_dir = self._run_step("1", "exit 3\n", 5000)
        self.assertEqual(rc, 3)
        self.assertEqual(self.mod.read_step_meta(step_dir)["outcome"], "failed")

    def test_step_runs_in_its_own_process_group(self):
        rc, _, step_dir = self._run_step("1", "ps -o pgid= -p $$\n", 5000)
        self.assertEqual(rc, 0)
        out = (step_dir / "out").read_text(encoding="utf-8")
        pgids = [ln.strip() for ln in out.splitlines() if ln.strip().isdigit()]
        self.assertEqual(len(pgids), 1)
        self.assertNotEqual(int(pgids[0]), os.getpgrp())


class TestStepStdin(RunBlockTestCase):
    """Every step reads EOF from stdin and the executor never opens /dev/tty for the child."""

    PROBE = 'if read -r line; then echo "STDIN=data"; else echo "STDIN=eof"; fi\n'

    def _run_probe(self, *, tty, env=None):
        sdir = self.mod.start_session("s1")
        step_dir = sdir / "1"
        step_dir.mkdir()
        script = step_dir / "block.sh"
        script.write_text(self.PROBE, encoding="utf-8")
        opened: list[str] = []
        real_open = open

        def spy_open(file, *a, **k):
            opened.append(str(file))
            return real_open(file, *a, **k)

        fake_stdout = io.StringIO()
        fake_stdout.isatty = lambda: tty  # type: ignore[method-assign]
        mod = self.mod
        patches = [
            unittest.mock.patch.dict(os.environ, env or {}),
            unittest.mock.patch("builtins.open", spy_open),
            unittest.mock.patch.object(mod.sys, "stdout", fake_stdout),
        ]
        if tty:
            patches += [
                unittest.mock.patch.object(mod, "no_clipboard", return_value=False),
                unittest.mock.patch.object(mod, "confirm_execution", return_value=(True, "")),
                unittest.mock.patch.object(mod.shutil, "get_terminal_size", return_value=os.terminal_size((100, 30))),
            ]
        with contextlib.ExitStack() as stack:
            for p in patches:
                stack.enter_context(p)
            rc = mod.run_script("s1/1", script, step_dir / "out", auto_yes=True)
        self.assertEqual(rc, 0)
        with real_open(step_dir / "out", encoding="utf-8") as fh:
            return fh.read(), opened

    def test_pty_step_reads_eof_without_opening_dev_tty(self):
        out, opened = self._run_probe(tty=True)
        self.assertIn("STDIN=eof", out)
        self.assertNotIn("/dev/tty", opened)

    def test_headless_step_reads_eof(self):
        # --json steps share the headless execution path.
        out, opened = self._run_probe(tty=False, env={"RUN_BLOCK_HEADLESS": "1"})
        self.assertIn("STDIN=eof", out)
        self.assertNotIn("/dev/tty", opened)


class _KeepOpenTty(io.StringIO):
    def close(self):
        self.flush()


class TestStepPhaseChannel(RunBlockTestCase):
    """Phase events of step runs: card waits, execution, interruption, and channel robustness."""

    def _interactive_step(self, step, script_text, tty_input, env=None):
        sdir = self.tmp / "s1"
        if not sdir.is_dir():
            sdir = self.mod.start_session("s1")
        step_dir = sdir / step
        step_dir.mkdir(parents=True)
        script = step_dir / "block.sh"
        script.write_text(script_text, encoding="utf-8")
        fake_stdout = io.StringIO()
        fake_stdout.isatty = lambda: True  # type: ignore[method-assign]
        mod = self.mod
        with unittest.mock.patch.dict(os.environ, env or {}), \
             unittest.mock.patch.object(mod, "no_clipboard", return_value=False), \
             unittest.mock.patch.object(mod, "clipboard_mode", return_value="prompt"), \
             unittest.mock.patch.object(mod, "clipboard_command", side_effect=lambda p: (["cat"], f"cat {p}")), \
             unittest.mock.patch.object(mod, "open_tty", side_effect=lambda: (_KeepOpenTty(), io.StringIO(tty_input))), \
             unittest.mock.patch.object(mod, "copy_file_to_clipboard", return_value=True), \
             unittest.mock.patch.object(mod.shutil, "get_terminal_size", return_value=os.terminal_size((100, 30))), \
             unittest.mock.patch.object(mod.sys, "stdout", fake_stdout):
            rc = mod.run_script(f"s1/{step}", script, step_dir / "out")
        return rc, step_dir

    def test_interactive_start_running_end_done(self):
        finish = self._phase_open()
        rc, _ = self._interactive_step("1", "echo hi\n", "y\n")
        self.assertEqual(rc, 0)
        self.assertEqual(finish(), [
            ("waiting", "start", "s1/1"), ("running", None, "s1/1"), ("waiting", "end", "s1/1"), ("done", None, "s1/1"),
        ])

    def test_auto_confirmed_cards_emit_no_waiting(self):
        finish = self._phase_open()
        env = {"RUN_BLOCK_AUTO_CONFIRM_START": "clean", "RUN_BLOCK_AUTO_CONFIRM_END_BYTES": "100000"}
        rc, _ = self._interactive_step("1", "echo hi\n", "", env=env)
        self.assertEqual(rc, 0)
        self.assertEqual(finish(), [("running", None, "s1/1"), ("done", None, "s1/1")])

    def test_sigint_while_running_waits_at_end_card(self):
        finish = self._phase_open()
        env = {"RUN_BLOCK_INTERRUPT_GRACE_MS": "200"}
        rc, step_dir = self._interactive_step("1", 'kill -INT "$PPID"\nsleep 30\n', "y\ny\n", env=env)
        self.assertEqual(rc, 130)
        self.assertEqual(self.mod.read_step_meta(step_dir)["outcome"], "interrupted")
        self.assertEqual(finish(), [
            ("waiting", "start", "s1/1"), ("running", None, "s1/1"), ("waiting", "end", "s1/1"), ("done", None, "s1/1"),
        ])

    def test_cancel_at_start_step_ends_with_done(self):
        finish = self._phase_open()
        rc, step_dir = self._interactive_step("1", "echo hi\n", "n\n")
        self.assertEqual(rc, 130)
        self.assertEqual(self.mod.read_step_meta(step_dir)["outcome"], "aborted")
        self.assertEqual(finish(), [("waiting", "start", "s1/1"), ("done", None, "s1/1")])

    def test_cancel_at_reopen_card_uses_the_step_ref(self):
        sdir = self.mod.start_session("s1")
        self.mod.set_session_completed(sdir)
        finish = self._phase_open()
        fake_stdout = io.StringIO()
        fake_stdout.isatty = lambda: True  # type: ignore[method-assign]
        with unittest.mock.patch.object(self.mod, "prompt_yes_no_box", return_value=False), \
             unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
            rc = self.mod._guard_completed_session("s1/1", sdir, "1", sdir / "1" / "out", False)
        self.assertEqual(rc, 130)
        self.assertEqual(finish(), [("waiting", "reopen", "s1/1"), ("done", None, "s1/1")])

    def _step_record(self, session, script_text):
        self.mod.start_session(session)
        proc = self._run(["-y", f"{session}/1"], input=script_text)
        step_dir = self.tmp / session / "1"
        lines = (step_dir / "out").read_text(encoding="utf-8").splitlines()
        body = [re.sub(rf"\b{session}/", "S/", line) for line in lines if "] END (" not in line]
        return proc.returncode, self.mod.read_step_meta(step_dir)["outcome"], body

    def test_unusable_or_broken_channel_leaves_the_step_unchanged(self):
        script_text = "echo hi\nexit 3\n"
        baseline = self._step_record("base", script_text)
        self.assertEqual(baseline[:2], (3, "failed"))
        closed_r, closed_w = os.pipe()
        os.close(closed_r)
        os.close(closed_w)
        for i, variant in enumerate(("invalid", "closed", "reader-closed", "valid")):
            with self.subTest(variant=variant):
                if variant == "invalid":
                    os.environ["RUN_BLOCK_PHASE_FD"] = "abc"
                elif variant == "closed":
                    os.environ["RUN_BLOCK_PHASE_FD"] = str(closed_w)
                else:
                    r, w = self._phase_pipe()
                    if variant == "reader-closed":
                        os.close(r)
                        self._phase_fds.discard(r)
                self.assertEqual(self._step_record(f"v{i}", script_text), baseline)
                if variant == "valid":
                    self.assertEqual(self._phase_events(r, w), [("running", None, "v3/1"), ("done", None, "v3/1")])

    def test_step_child_and_headless_run_do_not_see_the_channel(self):
        r, w = self._phase_pipe()
        self.mod.start_session("s1")
        script_text = (
            f"if {{ : >&{w}; }} 2>/dev/null; then echo fd-open; else echo fd-closed; fi\n"
            'echo "env=${RUN_BLOCK_PHASE_FD-unset}"\n'
        )
        proc = self._run(["--headless", "-y", "s1/1"], input=script_text)
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        lines = (self.tmp / "s1" / "1" / "out").read_text(encoding="utf-8").splitlines()
        self.assertEqual((lines.count("fd-closed"), lines.count("env=unset")), (1, 1))
        self.assertEqual(self._phase_events(r, w), [("running", None, "s1/1"), ("done", None, "s1/1")])


if __name__ == "__main__":
    unittest.main()
