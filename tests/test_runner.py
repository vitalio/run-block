#!/usr/bin/env python3
"""Offline unit tests for src/runner.py: step execution, --plan, headless and auto-confirm modes, START STEP conflict handling, and live progress capture."""

from __future__ import annotations

import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import unittest
import unittest.mock
from pathlib import Path

try:
    from tests.helpers import INSTALL_SH, ROOT, SCRIPT, RunBlockTestCase, load_module
except ImportError:
    from helpers import INSTALL_SH, ROOT, SCRIPT, RunBlockTestCase, load_module  # type: ignore[no-redef]


class TestRunner(RunBlockTestCase):
    def test_plan_cli_and_headless_and_approve_cmd(self):
        import json
        r_plan = self._run(
            [str(SCRIPT), "--plan"],
            input="git status -sb\nrm -rf /tmp/x\n",
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(r_plan.returncode, 0, r_plan.stderr)
        plan_data = json.loads(r_plan.stdout)
        self.assertTrue(plan_data["syntax_ok"])
        self.assertFalse(plan_data["safe"])
        self.assertEqual(plan_data["findings"][0]["category"], "fs-destructive")

        r_bad_plan = self._run(
            [str(SCRIPT), "--plan"],
            input="if true; then\n",
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(r_bad_plan.returncode, 1)
        bad_data = json.loads(r_bad_plan.stdout)
        self.assertFalse(bad_data["syntax_ok"])

        r_headless = self._run(
            [str(SCRIPT), "--headless", "s1/1"],
            input="echo headless_ok\n",
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(r_headless.returncode, 0)
        self.assertIn("[s1/1] START\n", r_headless.stdout)
        self.assertIn("headless_ok", r_headless.stdout)
        self.assertRegex(r_headless.stdout, r"\[s1/1\] END \([^)\n]+\)\n")
        self.assertNotIn("[END]", r_headless.stdout)
        self.assertNotIn("╭─", r_headless.stdout)

        r_yes_card = self._run(
            [str(SCRIPT), "-y", "s1/2"],
            input="echo auto_yes_ok\n",
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(r_yes_card.returncode, 0)
        self.assertIn("auto_yes_ok", r_yes_card.stdout)
        self.assertIn("╭─ END STEP ", r_yes_card.stdout)

        env_reject = {**os.environ, "RUN_BLOCK_APPROVE_CMD": "echo 'Blocked by LLM policy' && exit 1"}
        r_rej = self._run(
            [str(SCRIPT), "--headless", "s1/3"],
            input="echo should_not_run\n",
            capture_output=True,
            text=True,
            env=env_reject,
            check=False,
        )
        self.assertEqual(r_rej.returncode, 130)
        self.assertIn("NOT RUN: Blocked by LLM policy", r_rej.stdout)

        box, _, _ = self.mod.format_safety_box(
            "s1/3", [], default_yes=True, summary=self.mod.summarize_script_actions("ls -la\n"), note="LLM review: read-only ls"
        )
        self.assertIn("Analyzer:", box)
        self.assertIn("LLM review: read-only ls", box)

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

    def test_session_state_helpers(self):
        sdir = self.mod.start_session("s9")
        self.assertFalse(self.mod.is_session_completed(sdir))
        self.mod.update_session_stats(sdir, ok=True, duration_s=1.5)
        self.mod.update_session_stats(sdir, ok=False, duration_s=0.25, is_fix=True, renumbered=True)
        meta = self.mod.set_session_completed(sdir, note="  wrapped up  ")
        self.assertTrue(meta["completed"])
        self.assertRegex(str(meta["completed_at"]), r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
        self.assertEqual(meta["completed_note"], "wrapped up")
        stats = meta["stats"]
        self.assertEqual(
            {k: stats[k] for k in ("steps", "ok", "failed", "fix", "renumbered", "duration_ms")},
            {"steps": 2, "ok": 1, "failed": 1, "fix": 1, "renumbered": 1, "duration_ms": 1750},
        )
        self.assertEqual(stats["completed_at"], meta["completed_at"])
        self.mod.write_session_meta(sdir, [("Role", "work")])
        kept = self.mod.read_session_meta(sdir)
        self.assertTrue(kept["completed"])
        self.assertEqual(kept["stats"]["steps"], 2)
        self.assertEqual(kept["headers"], [["Role", "work"]])
        self.mod.clear_session_completed(sdir)
        cleared = self.mod.read_session_meta(sdir)
        for key in ("completed", "completed_at", "completed_note"):
            self.assertNotIn(key, cleared)
        self.assertNotIn("completed_at", cleared["stats"])
        self.assertEqual(cleared["stats"]["steps"], 2)
        self.mod.set_session_completed(sdir)
        self.mod.start_session("s9", force=True)
        self.assertFalse(self.mod.is_session_completed(sdir))
        self.assertNotIn("stats", self.mod.read_session_meta(sdir))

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
        self.assertIn("-> Execute this block? [C(opy)/a(ppend)/o(verwrite)/n] · i(nfo):", tty_cancel)
        self.assertIn("✗ Canceled s154/8; existing steps kept.", tty_cancel)
        self.assertEqual((s154 / "8" / "block.sh").read_text(encoding="utf-8"), orig_8_script)
        self.assertEqual((s154 / "8" / "out").read_text(encoding="utf-8"), orig_8_out)
        self.assertFalse((s154 / "9").exists())
        self.assertEqual(pending_dirs(), [])

        # 3a. Enter copies the existing s154/8 result (out + prompt.md) without running the block
        (s154 / "8" / self.mod.STEP_PROMPT_FILE).write_text("follow-up\n", encoding="utf-8")
        rc_copy, tty_copy = run_conflict("s154/8", "echo nope\n", "\n")
        self.assertEqual(rc_copy, 0)
        self.assertIn(f"✓ Copied {s154 / '8' / 'out'} + {self.mod.STEP_PROMPT_FILE} to clipboard.", tty_copy)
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
        self.assertIn("[s154/9] Note: renumbered from s154/8 to s154/9; continue from s154/9.", out_9)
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
        self.assertIn("-> Execute this block? [a(ppend)/n] · i(nfo):", tty_gap)
        out_10 = (s154 / "10" / "out").read_text(encoding="utf-8")
        self.assertIn("[s154/10] Note: renumbered from s154/14 to s154/10; continue from s154/10.", out_10)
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

    def test_operation_step_lines_and_instrumented_scripts(self):
        # 1. Top-level line mapping keeps nested Python AST sub-entries under parent Python step
        many_src = ", ".join(f'"src/f{i}.py"' for i in range(6))
        many_tests = ", ".join(f'"tests/t{i}.py"' for i in range(6))
        script = (
            "#!/usr/bin/env bash\n"
            "set -euo pipefail\n"
            "echo starting\n"
            "git status \\\n"
            "  --porcelain\n"
            "python3 - <<'PY'\n"
            "from pathlib import Path\n"
            f"for p in ({many_src}):\n"
            "    Path(p).write_text('x')\n"
            f"for t in ({many_tests}):\n"
            "    Path(t).read_text()\n"
            "PY\n"
            "cat <<'EOF' > note.txt\n"
            "hello\n"
            "EOF\n"
            "if [ -d src ]; then\n"
            "  ls -la src\n"
            "fi\n"
            "rm -f note.txt\n"
        )
        summary = self.mod.summarize_script_actions(script, Path("/tmp/work"))
        steps = summary["operation_steps"]
        self.assertEqual([s["step"] for s in steps], [1, 2, 3, 4, 5])
        self.assertEqual([s["tag"] for s in steps], ["git", "python", "write", "read", "write"])
        self.assertEqual([s["line"] for s in steps], [4, 6, 13, 17, 19])
        # Nested Python AST sub-entries are still in operations, without extra step numbers
        self.assertGreater(len(summary["operations"]), len(steps))

        # 2. Bash instrumentation emits markers before top-level ops, skips heredocs/continuations/if-bodies, and passes bash -n
        inst_bash = self.mod.instrument_script_for_progress(script)
        ok_syn, syn_err, _ = self.mod.check_script_syntax(inst_bash, self.tmp)
        self.assertTrue(ok_syn, syn_err)
        self.assertIn("printf '%s\\n' '__RB_STEP__:1'\ngit status \\\n  --porcelain", inst_bash)
        self.assertIn("printf '%s\\n' '__RB_STEP__:2'\npython3 - <<'PY'", inst_bash)
        self.assertIn("printf '%s\\n' '__RB_STEP__:3'\ncat <<'EOF' > note.txt", inst_bash)
        self.assertNotIn("__RB_STEP__:4", inst_bash)
        self.assertIn("printf '%s\\n' '__RB_STEP__:5'\nrm -f note.txt", inst_bash)

        # Executing instrumented bash script emits step markers in order without breaking heredocs or continuations
        (self.tmp / "src").mkdir(exist_ok=True)
        (self.tmp / "tests").mkdir(exist_ok=True)
        for i in range(6):
            (self.tmp / f"tests/t{i}.py").write_text("ok", encoding="utf-8")
        proc = subprocess.run(
            ["bash", "-c", "git() { echo GIT_OK; }; rm() { echo RM_OK; }; " + inst_bash],
            cwd=str(self.tmp),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        markers = [ln for ln in proc.stdout.splitlines() if ln.startswith("__RB_STEP__:")]
        self.assertEqual(markers, ["__RB_STEP__:1", "__RB_STEP__:2", "__RB_STEP__:3", "__RB_STEP__:5"])

        # 3. Multiline python3 -c, for/while/case bodies are safely skipped and valid syntax
        complex_bash = (
            "python3 -c '\n"
            "x = 1\n"
            "print(x)\n"
            "'\n"
            "for item in a b; do\n"
            "  cat missing_or_ok\n"
            "done\n"
            "case x in\n"
            "  x)\n"
            "    ls\n"
            "    ;;\n"
            "esac\n"
            "while false; do\n"
            "  rm -f x\n"
            "done\n"
            "git status -sb\n"
        )
        inst_complex = self.mod.instrument_script_for_progress(complex_bash)
        ok_c, err_c, _ = self.mod.check_script_syntax(inst_complex, self.tmp)
        self.assertTrue(ok_c, err_c)
        self.assertIn("printf '%s\\n' '__RB_STEP__:1'\npython3 -c '", inst_complex)
        self.assertIn("printf '%s\\n' '__RB_STEP__:7'\ngit status -sb", inst_complex)
        for skipped in ("__RB_STEP__:2", "__RB_STEP__:3", "__RB_STEP__:4", "__RB_STEP__:5", "__RB_STEP__:6"):
            self.assertNotIn(skipped, inst_complex)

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

    def test_block_plan_edit_backup_recalc_and_syntax_error(self):
        # 1. START STEP prompt shows i(nfo), keeps d(etails) as alias
        self.assertEqual(self.mod._safety_prompt_suffix(True), "[Y/n] · i(nfo):")
        self.assertEqual(self.mod._safety_prompt_suffix(False), "[y/n] · i(nfo):")
        self.assertEqual(
            self.mod._safety_prompt_suffix(
                False, {"append_label": "s1/9", "allow_overwrite": True, "copy_path": "/x/out"}
            ),
            "[C(opy)/a(ppend)/o(verwrite)/n] · i(nfo):",
        )
        self.assertEqual(
            self.mod._safety_prompt_suffix(False, {"append_label": "s1/9", "allow_overwrite": True}),
            "[a(ppend)/o(verwrite)/n] · i(nfo):",
        )
        self.assertEqual(
            self.mod._safety_prompt_suffix(True, {"append_label": "s1/9", "allow_overwrite": False}),
            "[a(ppend)/n] · i(nfo):",
        )
        self.assertEqual(
            self.mod.read_confirm_key(io.StringIO("i\n"), default_yes=True, extra_keys={"i": "info", "d": "info"}),
            "info",
        )
        self.assertEqual(
            self.mod.read_confirm_key(io.StringIO("d\n"), default_yes=True, extra_keys={"i": "info", "d": "info"}),
            "info",
        )

        # 2. First edit creates block.orig.sh, subsequent edit preserves block.orig.sh,
        #    recomputes operations/stats/warnings/default_yes, and redraws PLAN with (edited)
        work = self.tmp / "f51_work"
        work.mkdir()
        sdir = self.tmp / "s1"
        step1 = sdir / "1"
        step1.mkdir(parents=True)
        script_path = step1 / "block.sh"
        orig_path = step1 / "block.orig.sh"
        initial_script = "echo safe\nls -la\n"
        script_path.write_text(initial_script, encoding="utf-8")

        initial_summary = self.mod.summarize_script_actions(initial_script, work_dir=work)
        initial_summary["sandbox"] = "off"
        edit_1_script = "cat README.md\nrm -rf /tmp/f51_danger\n"
        edit_2_script = "cat README.md\ngit status -sb\nrm -rf /tmp/f51_danger_2\n"
        edits_iter = iter([edit_1_script, edit_2_script])

        def fake_editor(p: Path, _r, _w) -> None:
            p.write_text(next(edits_iter), encoding="utf-8")

        class _KeepOpenStringIO(io.StringIO):
            def close(self) -> None:
                pass

        fake_stdout = io.StringIO()
        fake_stdout.isatty = lambda: True  # type: ignore[method-assign]
        tty_w = _KeepOpenStringIO()
        # Press 'i' to open i(nfo), 'e' twice to edit (creating block.orig.sh once), 's' to focus the Script
        # panel, 'q' to return to START STEP (now [y/n]), then 'y' to approve.
        tty_r = io.StringIO("i\ne\ne\ns\nq\ny\n")
        with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
             unittest.mock.patch.object(self.mod, "open_tty", return_value=(tty_w, tty_r)), \
             unittest.mock.patch.object(self.mod, "open_script_in_editor", side_effect=fake_editor), \
             unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((90, 24))), \
             unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
            approved, reason = self.mod.confirm_execution(
                "s1/1", initial_script, summary=initial_summary, script_path=script_path
            )
        self.assertTrue(approved)
        self.assertEqual(reason, "")
        self.assertTrue(orig_path.is_file())
        self.assertEqual(orig_path.read_text(encoding="utf-8"), initial_script)
        self.assertEqual(script_path.read_text(encoding="utf-8"), edit_2_script)

        tty_out = tty_w.getvalue()
        self.assertEqual(tty_out.count("╭─ START STEP "), 2)
        self.assertEqual(tty_out.count("[1] Step 1: Input"), 4)
        self.assertIn("Original Plan (block.orig.sh):", tty_out)
        self.assertIn("-> Execute this block? [Y/n] · i(nfo):", tty_out)
        self.assertIn("-> Execute this block? [y/n] · i(nfo):", tty_out)
        self.assertIn("Safety warnings (1):", tty_out)
        self.assertIn("[fs-destructive]", tty_out)
        self.assertIn("rm -rf /tmp/f51_danger_2", tty_out)
        self.assertIn("(edited)", tty_out)

        self.assertIn("[edited]", tty_out)
        self.assertNotIn("Original Plan (block.orig.sh):\n  Script:", tty_out.replace("\r", ""))
        self.assertIn("s(cript) (54 chars", tty_out)
        self.assertRegex(tty_out, r"Stats:\s+54 chars")

        # --show notes the original backup
        buf_show = io.StringIO()
        with contextlib.redirect_stdout(buf_show):
            rc_show = self.mod.cmd_show("s1/1")
        self.assertEqual(rc_show, 0)
        self.assertIn(f"(edited) (original: {orig_path})", buf_show.getvalue())

        # 3. Post-edit syntax error shows SYNTAX ERROR and aborts execution
        step2 = sdir / "2"
        step2.mkdir(parents=True)
        bad_script_p = step2 / "block.sh"
        bad_out_p = step2 / "out"
        bad_script_p.write_text("echo ok\n", encoding="utf-8")

        def inject_syntax_error(_label, _txt, summary=None, script_path=None, auto_yes=False, **_kwargs):
            script_path.write_text("if true; then\n", encoding="utf-8")
            return True, ""

        os.environ["RUN_BLOCK_CWD"] = str(work)
        buf_syn = io.StringIO()
        with unittest.mock.patch.object(self.mod, "confirm_execution", side_effect=inject_syntax_error), \
             contextlib.redirect_stdout(buf_syn):
            rc_syn = self.mod.run_script("s1/2", bad_script_p, bad_out_p, auto_yes=False)
        self.assertNotEqual(rc_syn, 0)
        self.assertIn("╭─ SYNTAX ERROR ", buf_syn.getvalue())
        self.assertIn("END (syntax error", bad_out_p.read_text(encoding="utf-8"))

        # 4. Script backup uses .orig.sh
        sh_path = step2 / "block.sh"
        self.assertEqual(self.mod._orig_backup_path(sh_path), step2 / "block.orig.sh")

    def test_end_output_edit_backup_recalc_and_show_markers(self):
        # 1. END STEP prompt unifies behind i(nfo)
        f = self.tmp / "s1" / "1" / "out"
        f.parent.mkdir(parents=True, exist_ok=True)
        initial_out = "[s1/1] START\nnoisy stderr line\n\n[s1/1] END (exit 2)\n"
        f.write_text(initial_out, encoding="utf-8")

        with unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((90, 24))):
            end_box, _, _ = self.mod.format_clipboard_box("s1/1", f, rc=2, stats=self.mod.stats_line(f))
            self.assertIn("-> Copy to clipboard? [Y/n/p(rompt)/i(nfo)]:", end_box)
            self.assertRegex(end_box, r"Error:\s+noisy stderr line")

        # 2. Inside END STEP i(nfo), e(dit) creates out.orig and e(dit) in the focused r(esult) panel preserves it;
        #    recomputes stats_line(), re-extracts Error: from edited out,
        #    refreshes resolve_clipboard_target(), and redraws END STEP with (edited)
        attach_file = self.tmp / "attached_report.txt"
        attach_file.write_text("attached report body\nline 2\n", encoding="utf-8")
        edit_1_out = "[s1/1] START\ntrimmed detail\ncleaned failure reason\n\n[s1/1] END (exit 2)\n"
        edit_2_out = (
            "[s1/1] START\ntrimmed detail\n"
            f"Bundle: {attach_file}\nupdated final error\n\n[s1/1] END (exit 2)\n"
        )
        edits_iter = iter([edit_1_out, edit_2_out])

        def fake_end_editor(p: Path, _r, _w) -> None:
            p.write_text(next(edits_iter), encoding="utf-8")

        class _KeepOpenStringIO(io.StringIO):
            def close(self) -> None:
                pass

        fake_stdout = io.StringIO()
        fake_stdout.isatty = lambda: True  # type: ignore[method-assign]
        tty_w = _KeepOpenStringIO()
        tty_r = io.StringIO("i\ne\nr\ne\nq\n\n")
        with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
             unittest.mock.patch.object(self.mod, "clipboard_mode", return_value="prompt"), \
             unittest.mock.patch.object(self.mod, "clipboard_command", side_effect=lambda p: (["pbcopy"], f"pbcopy < {p}")), \
             unittest.mock.patch.object(self.mod, "open_tty", return_value=(tty_w, tty_r)), \
             unittest.mock.patch.object(self.mod, "open_script_in_editor", side_effect=fake_end_editor), \
             unittest.mock.patch.object(self.mod, "copy_file_to_clipboard", return_value=True) as mock_copy, \
             unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((120, 24))), \
             unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
            self.mod.offer_clipboard_copy("s1/1", f, rc=2)

        orig_out = f.with_name("out.orig")
        self.assertTrue(orig_out.is_file())
        self.assertEqual(orig_out.read_text(encoding="utf-8"), initial_out)
        self.assertEqual(f.read_text(encoding="utf-8"), edit_2_out)
        mock_copy.assert_called_once_with(["pbcopy"], attach_file)

        tty_out = tty_w.getvalue()
        self.assertEqual(tty_out.count("╭─ END STEP "), 2)
        self.assertEqual(tty_out.count("[1] Step 1: Output [LATEST]"), 4)
        self.assertRegex(tty_out, r"Error:\s+noisy stderr line")
        self.assertIn("cleaned failure reason", tty_out)
        self.assertRegex(tty_out, r"Error:\s+" + self.mod.re.escape("updated final error"))
        self.assertIn("│   (no detected operations)", tty_out)
        self.assertIn(f"Copied {attach_file} to clipboard", tty_out)
        attach_stats = self.mod.stats_line(attach_file)
        assert attach_stats is not None
        self.assertRegex(tty_out, r"Stats:\s+" + self.mod.re.escape(f"{attach_stats} (edited)"))
        self.assertIn(f"✓ Copied {attach_file} to clipboard.", tty_out)

        # 3. START SESSION preserves 0.orig on first e(dit) inside i(nfo) without overwriting on subsequent edits
        b0 = self.tmp / "s1" / "0"
        initial_0 = "Session: s1\nNext-Block: s1/1\n\nInitial bundle\n"
        b0.write_text(initial_0, encoding="utf-8")
        b0_edits = iter([initial_0 + "Edit 1\n", initial_0 + "Edit 2\n"])
        tty_w0 = _KeepOpenStringIO()
        tty_r0 = io.StringIO("i\ne\ne\nq\nesc\n")
        with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
             unittest.mock.patch.object(self.mod, "clipboard_mode", return_value="prompt"), \
             unittest.mock.patch.object(self.mod, "clipboard_command", return_value=(["pbcopy"], f"pbcopy < {b0}")), \
             unittest.mock.patch.object(self.mod, "open_tty", return_value=(tty_w0, tty_r0)), \
             unittest.mock.patch.object(self.mod, "open_script_in_editor", side_effect=lambda p, _r, _w: p.write_text(next(b0_edits), encoding="utf-8")), \
             unittest.mock.patch.object(self.mod, "copy_file_to_clipboard", return_value=True), \
             unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((90, 24))), \
             unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
            self.mod.offer_clipboard_copy("s1/0", b0, title_kind="START SESSION", extra_lines=[f"Bundle: {b0}"])

        orig_0 = self.tmp / "s1" / "0.orig"
        self.assertTrue(orig_0.is_file())
        self.assertEqual(orig_0.read_text(encoding="utf-8"), initial_0)
        self.assertIn("(edited)", tty_w0.getvalue())

        # 4. --show surfaces (edited) markers for 0.orig, block.orig.*, and out.orig
        buf_show0 = io.StringIO()
        with contextlib.redirect_stdout(buf_show0):
            self.assertEqual(self.mod.cmd_show("s1/0"), 0)
        self.assertIn(f"(edited) (original: {orig_0})", buf_show0.getvalue())

        b_script = self.tmp / "s1" / "1" / "block.sh"
        b_script.write_text("echo edited\n", encoding="utf-8")
        b_orig = self.tmp / "s1" / "1" / "block.orig.sh"
        b_orig.write_text("echo orig\n", encoding="utf-8")
        buf_show1 = io.StringIO()
        with contextlib.redirect_stdout(buf_show1):
            self.assertEqual(self.mod.cmd_show("s1/1"), 0)
        show1_out = buf_show1.getvalue()
        self.assertIn(f"Script: {b_script}", show1_out)
        self.assertIn(f"(edited) (original: {b_orig})", show1_out)
        self.assertRegex(show1_out, r"Output:\s+" + self.mod.re.escape(f"{f} (edited) (original: {orig_out})"))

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
            self.assertIn("\x1b[93m", col_box)
            self.assertIn("\x1b[2m├─ \x1b[0m\x1b[1;33m[write]\x1b[0m", col_box)
            self.assertIn("\x1b[2m└─ \x1b[0m\x1b[1;94m[read]\x1b[0m", col_box)
        finally:
            if saved_nc is not None:
                os.environ["NO_COLOR"] = saved_nc

    def test_append_note_to_step_output_cards(self):
        cases = (
            ("SYNTAX ERROR", 2, "extra"),
            ("NOT RUN", 3, "extra"),
        )
        for kind, rc, extra in cases:
            with self.subTest(kind=kind):
                f = self.tmp / kind.replace(" ", "_") / "s1" / "1" / "out"
                f.parent.mkdir(parents=True, exist_ok=True)
                initial_out = "[s1/1] START\nsome failure\n\n[s1/1] END (exit 2)\n"
                f.write_text(initial_out, encoding="utf-8")
                extra_lines = [f"Output: {f}", "Error: some failure"] if extra else None
                tty_out, mock_copy, _ = self._offer_clipboard_prompt(
                    f,
                    "p\np\n\n",
                    ["why did this fail?\n", "second question\n"],
                    kind,
                    extra_lines=extra_lines,
                    rc=rc,
                )
                text = f.read_text(encoding="utf-8")
                self.assertTrue(text.startswith(initial_out.rstrip("\n")))
                self.assertLess(text.index("why did this fail?"), text.index("second question"))
                self.assertEqual(f.with_name("out.orig").read_text(encoding="utf-8"), initial_out)
                mock_copy.assert_called_once_with(["pbcopy"], f)
                self.assertIn("p(rompt)", tty_out)
                self.assertIn("(edited)", tty_out)
                self.assertEqual(tty_out.count("╭─ " + kind + " "), 3)

    def test_empty_append_to_step_output_keeps_file_and_no_backup(self):
        f = self.tmp / "s1" / "1" / "out"
        f.parent.mkdir(parents=True, exist_ok=True)
        initial_out = "[s1/1] START\nok\n\n[s1/1] END (exit 0)\n"
        f.write_text(initial_out, encoding="utf-8")
        tty_out, mock_copy, _ = self._offer_clipboard_prompt(f, "p\n\n", ["  \n"], "END STEP", rc=0)
        self.assertEqual(f.read_text(encoding="utf-8"), initial_out)
        self.assertFalse(f.with_name("out.orig").exists())
        self.assertFalse(f.with_name(self.mod.STEP_PROMPT_FILE).exists())
        self.assertNotIn("(edited)", tty_out)
        mock_copy.assert_called_once_with(["pbcopy"], f)

    def test_end_step_prompt_editor_creates_reedits_and_copies_with_output(self):
        f = self.tmp / "s1" / "1" / "out"
        f.parent.mkdir(parents=True, exist_ok=True)
        initial_out = "[s1/1] START\nsome failure\n\n[s1/1] END (exit 2)\n"
        f.write_text(initial_out, encoding="utf-8")
        prompt_path = f.with_name(self.mod.STEP_PROMPT_FILE)
        notes = iter(["why did this fail?\n", "why did this fail?\nalso check docs\n"])
        seen: list[tuple[Path, str]] = []

        def stub_editor(p: Path, _r, _w) -> None:
            seen.append((p, p.read_text(encoding="utf-8")))
            p.write_text(next(notes), encoding="utf-8")

        class _KeepOpenStringIO(io.StringIO):
            def close(self) -> None:
                pass

        fake_stdout = io.StringIO()
        fake_stdout.isatty = lambda: True  # type: ignore[method-assign]
        tty_w = _KeepOpenStringIO()
        with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
             unittest.mock.patch.object(self.mod, "clipboard_mode", return_value="prompt"), \
             unittest.mock.patch.object(self.mod, "clipboard_command", side_effect=lambda p: (["pbcopy"], f"pbcopy < {p}")), \
             unittest.mock.patch.object(self.mod, "open_tty", return_value=(tty_w, io.StringIO("p\np\n\n"))), \
             unittest.mock.patch.object(self.mod, "open_script_in_editor", side_effect=stub_editor), \
             unittest.mock.patch.object(self.mod, "copy_file_to_clipboard", return_value=True) as mock_copy, \
             unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((100, 30))), \
             unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
            self.mod.offer_clipboard_copy("s1/1", f, rc=2)

        self.assertEqual(seen, [(prompt_path, ""), (prompt_path, "why did this fail?\n")])
        self.assertEqual(prompt_path.read_text(encoding="utf-8"), "why did this fail?\nalso check docs\n")
        self.assertEqual(f.read_text(encoding="utf-8"), initial_out)
        self.assertFalse(f.with_name("out.orig").exists())
        mock_copy.assert_called_once_with(["pbcopy"], f, prompt_path)
        tty_out = tty_w.getvalue()
        self.assertEqual(tty_out.count("╭─ END STEP "), 3)
        self.assertEqual(tty_out.count("│ Prompt ("), 2)
        self.assertIn("│   also check docs", tty_out)
        self.assertIn(f"✓ Copied {f} + {self.mod.STEP_PROMPT_FILE} to clipboard.", tty_out)

    def test_copy_file_to_clipboard_joins_output_and_prompt(self):
        out_p = self.tmp / "out"
        prompt_p = self.tmp / "prompt.md"
        sink = self.tmp / "clipboard.bin"
        out_p.write_text("line one\nline two\n\n", encoding="utf-8")
        prompt_p.write_text("follow-up question\n", encoding="utf-8")
        cmd = [sys.executable, "-c", f"import sys; open({str(sink)!r}, 'wb').write(sys.stdin.buffer.read())"]
        self.assertTrue(self.mod.copy_file_to_clipboard(cmd, out_p, prompt_p))
        self.assertEqual(sink.read_bytes(), b"line one\nline two\n\nfollow-up question\n")
        self.assertTrue(self.mod.copy_file_to_clipboard(cmd, out_p))
        self.assertEqual(sink.read_bytes(), out_p.read_bytes())
        self.assertFalse(self.mod.copy_file_to_clipboard(cmd, self.tmp / "missing"))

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


    def test_auto_yes_keeps_interactive_tui_cards_while_headless_suppresses_them(self):
        class _Tty(io.StringIO):
            def isatty(self):
                return True

        # 1. With auto_yes=True (-y/--yes) on a TTY:
        # - Completed session is reopened automatically without SESSION COMPLETED prompt
        # - START STEP is auto-confirmed without opening /dev/tty confirmation prompt
        # - END STEP card and offer_clipboard_copy still run interactively
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.mod.cmd_normal("s1/1", "echo one\n", auto_yes=True), 0)
            self.assertEqual(self.mod.cmd_done("s1"), 0)
        self.assertTrue(self.mod.is_session_completed(self.tmp / "s1"))

        clip_calls: list[tuple[str, str]] = []

        def fake_offer(label, _out_p, **kw):
            clip_calls.append((label, str(kw.get("title_kind") or "END STEP")))

        conflict_calls: list[tuple[str, str]] = []

        def fake_confirm(label, _script_text, **kw):
            if kw.get("conflict"):
                conflict_calls.append((label, str(kw["conflict"]["reason"])))
                return True, "append"
            return True, ""

        tty_out = _Tty()
        with contextlib.redirect_stdout(tty_out), \
                unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
                unittest.mock.patch.object(self.mod, "clipboard_mode", return_value="prompt"), \
                unittest.mock.patch.object(self.mod, "clipboard_command", return_value=(["pbcopy"], "pbcopy")), \
                unittest.mock.patch.object(self.mod, "offer_clipboard_copy", side_effect=fake_offer), \
                unittest.mock.patch.object(self.mod, "prompt_yes_no_box", return_value=False) as mock_box, \
                unittest.mock.patch.object(self.mod, "confirm_execution", side_effect=fake_confirm):
            # Reopens completed session and runs s1/2 without SESSION COMPLETED prompt
            self.assertEqual(self.mod.cmd_normal("s1/2", "echo two\n", auto_yes=True), 0)
            self.assertFalse(self.mod.is_session_completed(self.tmp / "s1"))
            self.assertEqual(mock_box.call_count, 0)
            self.assertEqual(clip_calls, [("s1/2", "END STEP")])

            # Step conflicts still prompt in START STEP under auto_yes=True
            clip_calls.clear()
            self.assertEqual(self.mod.cmd_normal("s1/2", "echo two_renum\n", auto_yes=True), 0)
            self.assertEqual(conflict_calls, [("s1/2", "s1/2 already exists")])
            self.assertEqual(clip_calls, [("s1/3", "END STEP")])

            conflict_calls.clear()
            clip_calls.clear()
            self.assertEqual(self.mod.cmd_normal("s1/6", "echo gap_renum\n", auto_yes=True), 0)
            self.assertEqual(conflict_calls, [("s1/6", "previous step s1/5 has not run yet")])
            self.assertEqual(clip_calls, [("s1/4", "END STEP")])
            self.assertEqual(mock_box.call_count, 0)

            # NOT RUN and SYNTAX ERROR still invoke offer_clipboard_copy under auto_yes=True
            clip_calls.clear()
            self.assertEqual(self.mod.cmd_normal("s1/5", "", auto_yes=True), 2)
            self.assertEqual(clip_calls, [("s1/5", "NOT RUN")])
            clip_calls.clear()
            shutil.rmtree(self.tmp / "s1" / "5", ignore_errors=True)
            self.assertNotEqual(self.mod.cmd_normal("s1/5", "if true; then\n", auto_yes=True), 0)
            self.assertEqual(clip_calls, [("s1/5", "SYNTAX ERROR")])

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

    def test_clean_out_text_linear_time_on_long_single_line_output(self):
        import time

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
                t0 = time.monotonic()
                cleaned = self.mod._clean_out_text(raw)
                elapsed_ms = (time.monotonic() - t0) * 1000.0
                self.assertEqual(cleaned, expected)
                self.assertLess(elapsed_ms, 50.0)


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
    """_StepExecution: live (in-place) buffering, interruption, progress timings, and run_script handoff."""

    def _step(self, script_text):
        sdir = self.mod.start_session("s1")
        step_dir = sdir / "1"
        step_dir.mkdir(parents=True)
        script = step_dir / "block.sh"
        script.write_text(script_text, encoding="utf-8")
        return script, step_dir / "out"

    def _execution(self, script, out):
        text = script.read_text(encoding="utf-8")
        summary = self.mod.summarize_script_actions(text, work_dir=self.tmp, mounts=[])
        return self.mod._StepExecution(
            "s1/1", script, out, text, summary,
            work_dir=self.tmp, sandbox_mode="off", mounts=[], shell_bin="bash", live=True,
        )

    def test_live_execution_buffers_output_without_stdout_echo_and_persists_results(self):
        script, out = self._step("echo alpha\necho beta >&2\n")
        exe = self._execution(script, out)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            try:
                exe.start()
                while exe.read_chunk():
                    pass
                self.assertIsNone(exe.fileno())
                self.assertEqual(exe.live_text().count("alpha"), 1)
                rc = exe.finish()
            finally:
                exe.close()
        self.assertEqual(rc, 0)
        self.assertEqual(buf.getvalue(), "")
        saved = out.read_text(encoding="utf-8")
        self.assertEqual(saved.count("beta"), 1)
        self.assertEqual(saved.count("[s1/1] END ("), 1)
        self.assertEqual(self.mod.read_step_meta(out.parent)["exit_code"], 0)

    def test_live_interrupt_stops_the_detached_child(self):
        script, out = self._step("sleep 30\necho never\n")
        exe = self._execution(script, out)
        try:
            exe.start()
            exe.interrupt()
            rc = exe.finish()
        finally:
            exe.close()
        self.assertNotEqual(rc, 0)
        self.assertLess(exe.duration_s, 30)
        self.assertEqual(out.read_text(encoding="utf-8").count("never"), 0)

    def test_live_operations_complete_as_progress_markers_arrive(self):
        script, out = self._step("echo a\n")
        exe = self._execution(script, out)
        ticks = iter([0.0, 0.25])
        steps = {
            1: {"step": 1, "tag": "exec", "desc": "first", "line": 1},
            2: {"step": 2, "tag": "exec", "desc": "second", "line": 2},
        }
        exe.progress = self.mod._ProgressLineFilter(steps, 2, clock=lambda: next(ticks), is_tty=False)
        exe.feed("__RB_STEP__:1\none\n")
        self.assertEqual(exe.active_operation()["desc"], "first")
        self.assertEqual(exe.live_operations(), [])
        exe.feed("__RB_STEP__:2\ntwo\n")
        self.assertEqual([(op["step"], op["duration_ms"]) for op in exe.live_operations()], [(1, 250)])
        self.assertEqual(exe.active_operation()["desc"], "second")
        self.assertEqual(exe.live_text().count("__RB_STEP__"), 0)

    def test_conflict_decided_in_fullscreen_runs_the_step_in_place(self):
        sdir = self.mod.start_session("s1")
        (sdir / "1").mkdir()
        (sdir / "1" / "block.sh").write_text("echo old\n", encoding="utf-8")
        fake_stdout = io.StringIO()
        fake_stdout.isatty = lambda: True  # type: ignore[method-assign]
        calls: list[dict[str, object]] = []
        for held in (True, False):
            with self.subTest(held=held):
                self.mod._ALT_SCREEN.update(held=held, closer=None)
                with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
                     unittest.mock.patch.object(self.mod, "_resolve_step_conflict", return_value=("overwrite", "echo new\n")), \
                     unittest.mock.patch.object(self.mod, "run_script", side_effect=lambda *a, **k: calls.append(k) or 0), \
                     unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
                    self.assertEqual(self.mod.cmd_normal("s1/1", "echo new\n"), 0)
                self.assertEqual((calls[-1]["auto_start"], calls[-1]["auto_yes"]), (held, not held))
        self.mod._ALT_SCREEN.update(held=False, closer=None)

    def test_run_script_in_place_run_offers_inline_end_card_unless_pasted(self):
        script, out = self._step("echo inplace\n")
        reasons = iter(["", self.mod.PASTE_HANDOFF])

        def fake_confirm(_label, _text, **kwargs):
            live = kwargs["executor"]()
            while live.read_chunk():
                pass
            live.finish()
            return True, next(reasons)

        buf = io.StringIO()
        with unittest.mock.patch.object(self.mod, "confirm_execution", side_effect=fake_confirm), \
             unittest.mock.patch.object(self.mod, "offer_clipboard_copy") as offer, \
             contextlib.redirect_stdout(buf):
            rc = self.mod.run_script("s1/1", script, out, auto_yes=False)
            self.assertEqual(offer.call_count, 1)
            self.assertEqual(offer.call_args[0], ("s1/1", out))
            self.assertEqual(offer.call_args[1]["rc"], 0)
            out.unlink()
            rc_paste = self.mod.run_script("s1/1", script, out, auto_yes=False)
        self.assertEqual((rc, rc_paste), (0, 0))
        self.assertEqual(offer.call_count, 1)
        self.assertEqual(buf.getvalue().count("END STEP"), 0)
        self.assertEqual(out.read_text(encoding="utf-8").count("inplace"), 1)

    def test_run_script_executes_edited_script_in_place_and_defers_syntax_error(self):
        script, out = self._step("echo original\n")

        def fake_confirm_ok(_label, _text, **kwargs):
            script.write_text("echo edited\n", encoding="utf-8")
            live = kwargs["executor"]()
            self.assertIsNotNone(live)
            while live.read_chunk():
                pass
            live.finish()
            return True, self.mod.PASTE_HANDOFF

        with unittest.mock.patch.object(self.mod, "confirm_execution", side_effect=fake_confirm_ok), \
             contextlib.redirect_stdout(io.StringIO()):
            rc = self.mod.run_script("s1/1", script, out, auto_yes=False)
        self.assertEqual(rc, 0)
        saved = out.read_text(encoding="utf-8")
        self.assertEqual(saved.count("edited"), 1)
        self.assertEqual(saved.count("original"), 0)

        def fake_confirm_bad(_label, _text, **kwargs):
            script.write_text("if true; then\n", encoding="utf-8")
            self.assertIsNone(kwargs["executor"]())
            return True, ""

        with unittest.mock.patch.object(self.mod, "confirm_execution", side_effect=fake_confirm_bad), \
             contextlib.redirect_stdout(io.StringIO()):
            rc_bad = self.mod.run_script("s1/1", script, out, auto_yes=False)
        self.assertNotEqual(rc_bad, 0)
        self.assertIn("syntax error", out.read_text(encoding="utf-8"))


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


if __name__ == "__main__":
    unittest.main()
