#!/usr/bin/env python3
"""TUI boxes, ASCII fallback, colors, wrapping, height clamping, altscreen details, and inline card resize rules."""

from __future__ import annotations

import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

try:
    from tests.helpers import INSTALL_SH, ROOT, SCRIPT, RunBlockTestCase, load_module
except ImportError:
    from helpers import INSTALL_SH, ROOT, SCRIPT, RunBlockTestCase, load_module  # type: ignore[no-redef]


class TestUi(RunBlockTestCase):
    def test_error_line_prefers_traceback_root_cause_over_runner_tail(self):
        out = self.tmp / "out"
        out.write_text(
            "[s1/1] START\n"
            "Traceback (most recent call last):\n"
            '  File "/x/tests/test_a.py", line 12, in test_a\n'
            "    self.assertEqual(rc, 2)\n"
            "AssertionError: 0 != 2\n"
            "\n"
            "Ran 3 tests in 0.1s\n"
            "FAILED (failures=1)\n"
            "[s1/1] END (exit 1, 1s)\n",
            encoding="utf-8",
        )
        err = self.mod._extract_last_error_line(out, label="s1/1", max_width=100)
        self.assertEqual(err, "AssertionError: 0 != 2 (test_a.py:12)")
        out.write_text(
            "Hello world line\n"
            "Traceback (most recent call last):\n"
            '  File "t.py", line 3, in f\n'
            "AssertionError: 'Hello wrld' not found in output\n"
            "FAILED (failures=1)\n",
            encoding="utf-8",
        )
        err2 = self.mod._extract_last_error_line(out, label="s1/1", max_width=120)
        self.assertIn("closest: Hello world line", err2)
        # In-memory captured haystack embedded inside the AssertionError message itself
        out.write_text(
            "[s1/1] START\n"
            "Traceback (most recent call last):\n"
            '  File "t.py", line 9, in test_mem\n'
            "AssertionError: ' expected_token_alpha ' not found in 'header line\\nexpected_token_alpa\\nfooter line'\n"
            "Ran 1 test in 0.01s\n"
            "FAILED (failures=1)\n"
            "[s1/1] END (exit 1, 10ms)\n",
            encoding="utf-8",
        )
        err_mem = self.mod._extract_last_error_line(out, label="s1/1", max_width=160)
        self.assertIn("closest: expected_token_alpa", err_mem)
        # Wide CJK characters in traceback root cause must truncate by display width (char_width)
        wide_msg = "漢字" * 30
        out.write_text(
            "[s1/1] START\n"
            "Traceback (most recent call last):\n"
            '  File "t.py", line 5, in f\n'
            f"AssertionError: {wide_msg}\n"
            "FAILED (failures=1)\n",
            encoding="utf-8",
        )
        err_wide = self.mod._extract_last_error_line(out, label="s1/1", max_width=40)
        self.assertLessEqual(self.mod.display_width(err_wide), 2 * 40 - 8)
        self.assertTrue(err_wide.endswith("..."))
        out.write_text("boom\n[s1/1] END (exit 1, 1s)\n", encoding="utf-8")
        self.assertEqual(self.mod._extract_last_error_line(out, label="s1/1"), "boom")

    def test_stats_and_clipboard_box(self):
        f = self.tmp / "x.txt"
        f.write_text("hello\n", encoding="utf-8")
        s = self.mod.stats_line(f)
        self.assertIn("6 chars · ~2 tokens", s)
        with unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((84, 24))):
            box, c_w, c_off = self.mod.format_clipboard_box("s2/1", f, stats=s)
        self.assertEqual(c_w, self.mod.RULE_COLS)
        self.assertEqual(c_off, len("│ -> Copy to clipboard? [Y/n/p(rompt)/i(nfo)]:"))
        self.assertIn("╭─ END STEP ────", box)
        self.assertRegex(box, r"│ Step:\s+s2/1")
        self.assertIn("│ Workdir: ", box)
        self.assertNotIn("Sandbox:", box)
        self.assertNotIn("END STEP (", box)
        self.assertRegex(box, r"│ Stats:\s+6 chars · ~2 tokens")
        self.assertIn("│ Output:", box)
        self.assertIn("│   (no detected operations)", box)
        self.assertNotIn("│   hello", box)
        self.assertIn("│ -> Copy to clipboard? [Y/n/p(rompt)/i(nfo)]:", box)
        lines = box.splitlines()
        self.assertEqual(len(lines), 10)
        self.assertEqual(len(lines[0]), self.mod.RULE_COLS)
        self.assertTrue(lines[0].startswith("╭─ END STEP ────"))
        self.assertEqual(lines[-2], "│ -> Copy to clipboard? [Y/n/p(rompt)/i(nfo)]:")
        self.assertEqual(lines[-1], "╰" + "─" * (self.mod.RULE_COLS - 1))
        self.assertEqual(self.mod.resolve_clipboard_target(Path("/tmp/fallback.txt"), f"Bundle: {f}\n"), f)

        with unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((100, 24))):
            box_err, _, _ = self.mod.format_clipboard_box("s2/2", f, rc=2, stats=s)
        self.assertIn("╭─ END STEP ", box_err)
        self.assertRegex(box_err, r"│ Step:\s+s2/2")
        self.assertRegex(box_err, r"│ Exit:\s+2")
        self.assertIn("│ Output:", box_err)
        self.assertIn("│   (no detected operations)", box_err)
        self.assertRegex(box_err, r"│ Stats:\s+6 chars · ~2 tokens")

    def test_info_and_prompt_boxes_and_skipped_step_confirmation(self):
        with unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((76, 24))):
            info_box = self.mod.format_info_box("START SESSION", ["Session: s1", "Next-Block: s1/1"])
        info_lines = info_box.splitlines()
        self.assertTrue(info_lines[0].startswith("╭─ START SESSION ────"))
        self.assertEqual(len(info_lines[0]), self.mod.RULE_COLS)
        self.assertEqual(info_lines[1], "│ Session:    s1")
        self.assertEqual(info_lines[2], "│ Next-Block: s1/1")
        self.assertEqual(info_lines[-1], "╰" + "─" * (self.mod.RULE_COLS - 1))

        # Interactive conflict declines do not emit duplicate NOT RUN / END boxes
        with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
             unittest.mock.patch.object(self.mod, "confirm_execution", return_value=(False, "")) as mock_confirm:
            buf_dec = io.StringIO()
            buf_dec.isatty = lambda: True  # type: ignore[method-assign]
            with contextlib.redirect_stdout(buf_dec):
                rc_skip_dec = self.mod.cmd_normal("s9/2", "echo hi\n")
            self.assertEqual(rc_skip_dec, 2)
            self.assertEqual(buf_dec.getvalue(), "")
            miss_conflict = mock_confirm.call_args[1]["conflict"]
            self.assertEqual(miss_conflict["reason"], "previous step s9/1 has not run yet")
            self.assertEqual(miss_conflict["append_label"], "s9/1")
            self.assertFalse(miss_conflict["allow_overwrite"])

            with unittest.mock.patch.object(self.mod, "confirm_execution", return_value=(True, "")), \
                 contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(self.mod.cmd_normal("s9/1", "echo step1\n", auto_yes=True), 0)
            buf_dup_dec = io.StringIO()
            buf_dup_dec.isatty = lambda: True  # type: ignore[method-assign]
            with contextlib.redirect_stdout(buf_dup_dec):
                rc_dup_dec = self.mod.cmd_normal("s9/1", "echo step1_again\n")
            self.assertEqual(rc_dup_dec, 2)
            self.assertEqual(buf_dup_dec.getvalue(), "")
            dup_conflict = mock_confirm.call_args[1]["conflict"]
            self.assertEqual(dup_conflict["reason"], "s9/1 already exists")
            self.assertEqual(dup_conflict["append_label"], "s9/2")
            self.assertTrue(dup_conflict["allow_overwrite"])
            self.assertIn("echo step1\n", (self.tmp / "s9/1/block.sh").read_text(encoding="utf-8"))

        with unittest.mock.patch.object(self.mod, "confirm_execution", return_value=(False, "USER_ABORTED")):
            buf_abort = io.StringIO()
            with contextlib.redirect_stdout(buf_abort):
                rc_abort = self.mod.cmd_normal("s9/2", "echo step2\n")
            self.assertEqual(rc_abort, 130)
            self.assertEqual(buf_abort.getvalue(), "")
            self.assertTrue((self.tmp / "s9/2/aborted").is_file())

        # prompt_yes_no_box: i(nfo) opens s(cript)/o(utput), Enter confirms, Esc declines
        s_script = self.tmp / "s9/1/block.sh"
        s_out = self.tmp / "s9/1/out"
        viewed_paths: list[Path] = []

        def fake_editor(p: Path, _r, _w) -> None:
            viewed_paths.append(p)

        with unittest.mock.patch.object(self.mod, "open_script_in_editor", side_effect=fake_editor):
            tty_w_c = io.StringIO()
            tty_r_c = io.StringIO("i\ns\no\nq\n\n")
            res_c = self.mod.prompt_yes_no_box(
                "SESSION COMPLETED",
                ["Step: s9/1", "", f"Script: {s_script}", f"Output: {s_out}"],
                "Reopen session s9?",
                default_yes=True,
                tty_streams=(tty_w_c, tty_r_c),
                script_path=s_script,
                out_path=s_out,
            )
            self.assertIs(res_c, True)
            self.assertEqual(viewed_paths, [s_script, s_out])
            out_c_text = tty_w_c.getvalue()
            self.assertIn("-> Reopen session s9? [Y/n/i(nfo)]:", out_c_text)
            self.assertIn("✓ Confirmed by user.", out_c_text)

            for esc_input in ("esc\n", "\x1b\n"):
                with self.subTest(esc_input=repr(esc_input)):
                    tty_w_esc = io.StringIO()
                    res_esc = self.mod.prompt_yes_no_box(
                        "SESSION COMPLETED",
                        ["Step: s9/1"],
                        "Reopen session s9?",
                        default_yes=True,
                        no_status="✗ Session stays completed.",
                        tty_streams=(tty_w_esc, io.StringIO(esc_input)),
                        out_path=s_out,
                    )
                    self.assertIs(res_esc, False)
                    self.assertIn("✗ Session stays completed.", tty_w_esc.getvalue())

            # Unified prompt suffixes without Enter/Esc labels
            self.assertEqual(self.mod._build_prompt_yes_no_suffix(True), "[Y/n]:")
            self.assertEqual(self.mod._build_prompt_yes_no_suffix(False), "[y/N]:")
            self.assertEqual(self.mod._build_prompt_yes_no_suffix(True, has_info=True), "[Y/n/i(nfo)]:")
            self.assertEqual(self.mod._build_prompt_yes_no_suffix(False, has_info=True), "[y/N/i(nfo)]:")

        # start_session() on existing session without --force fails immediately even on a TTY
        fake_tty_in = io.StringIO()
        fake_tty_in.isatty = lambda: True  # type: ignore[method-assign]
        with unittest.mock.patch.object(self.mod.sys, "stdin", fake_tty_in):
            with self.assertRaises(SystemExit) as cm_dup:
                self.mod.start_session("s9", force=False)
        self.assertIn("already exists (use --force to overwrite)", str(cm_dup.exception))

    def test_ascii_fallback_kv_alignment_and_tty_colors(self):
        # 1. ASCII fallback when stdout encoding is not UTF-8
        with io.TextIOWrapper(io.BytesIO(), encoding="ascii") as ascii_stream:
            with unittest.mock.patch.object(self.mod.sys, "stdout", ascii_stream), \
                 unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((76, 24))):
                ascii_box = self.mod.format_info_box("START SESSION", ["Session: s1", "Next-Block: s1/1"])
        a_lines = ascii_box.splitlines()
        self.assertTrue(a_lines[0].startswith("+- START SESSION ----"))
        self.assertEqual(len(a_lines[0]), self.mod.RULE_COLS)
        self.assertEqual(a_lines[1], "| Session:    s1")
        self.assertEqual(a_lines[2], "| Next-Block: s1/1")
        self.assertEqual(a_lines[-1], "+" + "-" * (self.mod.RULE_COLS - 1))

        # 2. TTY-aware ANSI colors enabled on TTY without NO_COLOR, disabled with NO_COLOR or non-TTY
        tty_stream = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        tty_stream.isatty = lambda: True  # type: ignore[method-assign]
        saved_no_color = os.environ.pop("NO_COLOR", None)
        try:
            with unittest.mock.patch.object(self.mod.sys, "stdout", tty_stream),                  unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((76, 24))):
                colored_box, _, c_off = self.mod.format_prompt_box(
                    "START STEP",
                    ["Step: s1/1", "Workdir: /tmp/proj"],
                    "-> Execute? [Y/n]:",
                )
            self.assertIn("\x1b[93m╭─ ", colored_box)
            self.assertIn("\x1b[1;93mSTART STEP\x1b[0m", colored_box)
            self.assertIn("\x1b[2mStep:\x1b[0m s1/1", colored_box)
            self.assertIn("\x1b[2mWorkdir:\x1b[0m \x1b[1;33m/tmp/proj\x1b[0m", colored_box)
            self.assertEqual(c_off, len("│ -> Execute? [Y/n]:"))

            os.environ["NO_COLOR"] = "1"
            with unittest.mock.patch.object(self.mod.sys, "stdout", tty_stream),                  unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((76, 24))):
                no_color_box = self.mod.format_info_box("NOT RUN", ["Reason: blocked"])
            self.assertNotIn("\x1b[", no_color_box)
            self.assertIn("╭─ NOT RUN ────", no_color_box)
        finally:
            if saved_no_color is None:
                os.environ.pop("NO_COLOR", None)
            else:
                os.environ["NO_COLOR"] = saved_no_color

    def test_visual_hierarchy_border_colors_and_block_plan_highlights(self):
        tty_stream = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        tty_stream.isatty = lambda: True  # type: ignore[method-assign]
        saved_no_color = os.environ.pop("NO_COLOR", None)
        try:
            with unittest.mock.patch.object(self.mod.sys, "stdout", tty_stream), \
                 unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((90, 24))):
                # 1. Matching non-dim border colors per block title (END STEP green vs END STEP with Exit red)
                end_ok = self.mod.format_info_box("END STEP", ["Step: s1/1"])
                self.assertIn("\x1b[92m╭─ \x1b[0m\x1b[1;92mEND STEP\x1b[0m", end_ok)
                self.assertIn("\x1b[92m│\x1b[0m", end_ok)
                self.assertIn("\x1b[92m╰", end_ok)

                end_err = self.mod.format_info_box("END STEP", ["Step: s1/1", "Exit: 2"])
                self.assertIn("\x1b[91m╭─ \x1b[0m\x1b[1;91mEND STEP\x1b[0m", end_err)
                self.assertIn("\x1b[91m│\x1b[0m", end_err)

                # 2. PLAN with matching Workdir (dimmed), Sandbox: off omitted,
                #    Operations color-coding, and Safety warnings + prompt highlight
                cwd_now = os.getcwd()
                script_warn = (
                    "cat README.md\n"
                    "git status -sb\n"
                    "rm -rf /tmp/f27_test\n"
                    "python3 - <<'PY'\n"
                    "from pathlib import Path\n"
                    "Path('a.txt').read_text()\n"
                    "Path('b.txt').write_text('x')\n"
                    "PY\n"
                )
                findings = self.mod.scan_script_risks(script_warn)
                summary = self.mod.summarize_script_actions(script_warn, work_dir=Path(cwd_now))
                box_warn, _, _ = self.mod.format_safety_box(
                    "s1/2", findings, default_yes=False, summary=summary
                )
                self.assertIn("\x1b[93m╭─ \x1b[0m\x1b[1;93mSTART STEP\x1b[0m", box_warn)
                unwrapped_warn = re.sub(
                    r"\x1b\[0m\n(?:\x1b\[[0-9;]*m)*[│|](?:\x1b\[0m)?\s+\x1b\[2m",
                    "",
                    box_warn,
                )
                self.assertIn(f"\x1b[2mWorkdir: {cwd_now}\x1b[0m", unwrapped_warn)
                self.assertNotIn("Sandbox:", box_warn)
                self.assertIn("  1. \x1b[1;94m[read]\x1b[0m    \x1b[94mcat README.md\x1b[0m", box_warn)
                self.assertNotIn("\x1b[2m[read]", box_warn)
                self.assertIn("2. \x1b[1;36m[git]\x1b[0m     \x1b[36mgit status -sb\x1b[0m", box_warn)
                self.assertIn("3. \x1b[1;33m[write]\x1b[0m   \x1b[33mrm -rf /tmp/f27_test\x1b[0m", box_warn)
                self.assertNotIn("\x1b[1;33mrm -rf", box_warn)
                self.assertIn("4. \x1b[1;32m[python]\x1b[0m  \x1b[32m3 lines\x1b[0m", box_warn)
                self.assertIn("\x1b[2m├─ \x1b[0m\x1b[1;33m[write]\x1b[0m   \x1b[33mb.txt\x1b[0m", box_warn)
                self.assertIn("\x1b[2m└─ \x1b[0m\x1b[1;94m[read]\x1b[0m    \x1b[94ma.txt\x1b[0m", box_warn)
                self.assertNotIn("\x1b[2m[read]", box_warn)

                # Long [read] rows render as a single bright-blue line truncated with an ellipsis
                long_read = "cat " + "/".join(["segment"] * 12) + "/file.txt\n"
                sum_wrap = self.mod.summarize_script_actions(long_read, work_dir=Path(cwd_now))
                box_wrap, _, _ = self.mod.format_safety_box(
                    "s1/2b", [], default_yes=True, summary=sum_wrap
                )
                self.assertIn("  1. \x1b[1;94m[read]\x1b[0m  \x1b[94mcat ", box_wrap)
                self.assertIn("segmen", box_wrap)
                self.assertLessEqual(box_wrap.count("/file.txt"), 1)
                self.assertNotIn("\x1b[2m[read]", box_wrap)
                self.assertNotIn("\x1b[2m          ", box_wrap)
                self.assertIn("\x1b[1;31mSafety warnings (1):\x1b[0m", box_warn)
                self.assertIn("\x1b[1;31m[fs-destructive]\x1b[0m", box_warn)
                self.assertIn("\x1b[1;93m-> Execute this block? [y/n] · i(nfo):\x1b[0m", box_warn)
                self.assertNotIn("\x1b[1;31m-> Execute this block?", box_warn)

                # 3. PLAN with differing Workdir (highlighted) and no safety warnings (prompt uncolored),
                #    including wrapped >70-column Workdir paths (both differing and matching cwd)
                other_dir = self.tmp / ("long_segment_" * 5) / "other_workdir"
                other_dir.mkdir(parents=True)
                sum_clean = self.mod.summarize_script_actions("ls -la\n", work_dir=other_dir)
                box_clean, _, _ = self.mod.format_safety_box(
                    "s1/3", [], default_yes=True, summary=sum_clean
                )
                unwrapped_clean = re.sub(
                    r"\x1b\[0m\n(?:\x1b\[[0-9;]*m)*[│|](?:\x1b\[0m)?\s+\x1b\[1;33m",
                    "",
                    box_clean,
                )
                self.assertRegex(
                    unwrapped_clean,
                    r"\x1b\[2mWorkdir:\x1b\[0m\s+\x1b\[1;33m" + re.escape(str(other_dir)) + r"\x1b\[0m",
                )
                with unittest.mock.patch.object(self.mod.os, "getcwd", return_value=str(other_dir)):
                    box_same_long, _, _ = self.mod.format_safety_box(
                        "s1/3b", [], default_yes=True, summary=sum_clean
                    )
                unwrapped_same_long = re.sub(
                    r"\x1b\[0m\n(?:\x1b\[[0-9;]*m)*[│|](?:\x1b\[0m)?\s+\x1b\[2m",
                    "",
                    box_same_long,
                )
                self.assertRegex(
                    unwrapped_same_long,
                    r"\x1b\[2mWorkdir:\s+" + re.escape(str(other_dir)) + r"\x1b\[0m",
                )
                self.assertNotIn("\x1b[1;33m", box_same_long)
                self.assertIn("-> Execute this block? [Y/n] · i(nfo):", box_clean)
                self.assertNotIn("\x1b[1;31m-> Execute this block?", box_clean)
                self.assertNotIn("\x1b[1;93m-> Execute this block?", box_clean)
        finally:
            if saved_no_color is None:
                os.environ.pop("NO_COLOR", None)
            else:
                os.environ["NO_COLOR"] = saved_no_color

    def test_status_box_exit_error_and_dim_metadata(self):
        tty_stream = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        tty_stream.isatty = lambda: True  # type: ignore[method-assign]
        saved_no_color = os.environ.pop("NO_COLOR", None)
        try:
            with unittest.mock.patch.object(self.mod.sys, "stdout", tty_stream), \
                 unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((90, 24))):
                self.assertEqual(
                    self.mod._colorize_kv_line("Exit: 0"),
                    "\x1b[2mExit:\x1b[0m 0",
                )

                end_box = self.mod.format_info_box(
                    "END STEP",
                    [
                        "Step: s1/1",
                        "Exit: 2",
                        "Error: boom",
                        "Fix: run --fix s1/1 (0/2 failed attempts)",
                        "Output: /tmp/s1/1/out",
                        "Stats: 1 line · 5 B · ~2 tokens",
                    ],
                )
                self.assertIn("\x1b[2mExit:\x1b[0m \x1b[1;31m2\x1b[0m", end_box)
                self.assertIn("\x1b[2mError:\x1b[0m \x1b[1;91mboom\x1b[0m", end_box)
                self.assertIn("\x1b[2mFix: run --fix s1/1 (0/2 failed attempts)\x1b[0m", end_box)
                self.assertIn("\x1b[2mOutput: /tmp/s1/1/out\x1b[0m", end_box)
                self.assertIn("\x1b[2mStats:\x1b[0m 1 line · 5 B · ~2 tokens", end_box)

                syn_box = self.mod.format_info_box(
                    "SYNTAX ERROR",
                    [
                        "Block: s1/2",
                        "Exit: 2",
                        "Output: /tmp/s1/2/out",
                        "Error: unexpected EOF",
                        "Stats: 1 line · 15 B · ~4 tokens",
                    ],
                )
                self.assertIn("\x1b[2mExit:\x1b[0m   \x1b[1;31m2\x1b[0m", syn_box)
                self.assertIn("\x1b[2mError:\x1b[0m  \x1b[1;91munexpected EOF\x1b[0m", syn_box)
                self.assertIn("\x1b[2mOutput: /tmp/s1/2/out\x1b[0m", syn_box)
                self.assertIn("\x1b[2mStats:\x1b[0m  1 line · 15 B · ~4 tokens", syn_box)

                not_run_box = self.mod.format_info_box(
                    "NOT RUN",
                    [
                        "Block: s1/3",
                        "Reason: target script missing",
                        "Error: file not found",
                        "Output: /tmp/s1/3/out",
                        "Stats: 1 line · 20 B · ~5 tokens",
                    ],
                )
                self.assertIn("\x1b[2mError:\x1b[0m  \x1b[1;91mfile not found\x1b[0m", not_run_box)
                self.assertIn("\x1b[2mOutput: /tmp/s1/3/out\x1b[0m", not_run_box)
                self.assertIn("\x1b[2mStats:\x1b[0m  1 line · 20 B · ~5 tokens", not_run_box)
        finally:
            if saved_no_color is None:
                os.environ.pop("NO_COLOR", None)
            else:
                os.environ["NO_COLOR"] = saved_no_color

    def test_distinct_operation_tag_colors(self):
        expected = {
            "read": "\x1b[1;94m",
            "write": "\x1b[1;33m",
            "exec": "\x1b[1;35m",
            "git": "\x1b[1;36m",
            "python": "\x1b[1;32m",
        }
        self.assertEqual(self.mod._TAG_COLORS, expected)
        self.assertEqual(len(set(self.mod._TAG_COLORS.values())), len(expected))

        tty_stream = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        tty_stream.isatty = lambda: True  # type: ignore[method-assign]
        saved_no_color = os.environ.pop("NO_COLOR", None)
        try:
            with unittest.mock.patch.object(self.mod.sys, "stdout", tty_stream), \
                 unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((96, 24))):
                script = (
                    "cat README.md\n"
                    "touch out.txt\n"
                    "pytest -q\n"
                    "git status -sb\n"
                    "python3 - <<'PY'\n"
                    "from pathlib import Path\n"
                    "Path('in.txt').read_text()\n"
                    "Path('out.txt').write_text('ok')\n"
                    "PY\n"
                )
                summary = self.mod.summarize_script_actions(script, work_dir=Path(os.getcwd()))
                box, _, _ = self.mod.format_safety_box("s1/1", [], default_yes=True, summary=summary)
                self.assertIn("1. \x1b[1;94m[read]\x1b[0m    \x1b[94mcat README.md\x1b[0m", box)
                self.assertIn("2. \x1b[1;33m[write]\x1b[0m   \x1b[33mtouch out.txt\x1b[0m", box)
                self.assertIn("3. \x1b[1;35m[exec]\x1b[0m    \x1b[35mpytest -q\x1b[0m", box)
                self.assertIn("4. \x1b[1;36m[git]\x1b[0m     \x1b[36mgit status -sb\x1b[0m", box)
                self.assertIn("5. \x1b[1;32m[python]\x1b[0m  \x1b[32m3 lines\x1b[0m", box)
                self.assertIn("\x1b[2m├─ \x1b[0m\x1b[1;33m[write]\x1b[0m   \x1b[33mout.txt\x1b[0m", box)
                self.assertIn("\x1b[2m└─ \x1b[0m\x1b[1;94m[read]\x1b[0m    \x1b[94min.txt\x1b[0m", box)

                # Single-file inline writes/reads and calls in Python summaries
                single_py = (
                    "python3 - <<'PY'\n"
                    "from pathlib import Path\n"
                    "Path('only.txt').write_text('ok')\n"
                    "PY\n"
                )
                single_sum = self.mod.summarize_script_actions(single_py, work_dir=Path(os.getcwd()))
                single_box, _, _ = self.mod.format_safety_box("s1/1b", [], default_yes=True, summary=single_sum)
                self.assertIn(
                    "1. \x1b[1;32m[python]\x1b[0m  \x1b[32m2 lines — \x1b[0m\x1b[33mwrites: only.txt\x1b[0m",
                    single_box,
                )

                single_read_py = (
                    "python3 - <<'PY'\n"
                    "from pathlib import Path\n"
                    "Path('src/ui.py').read_text()\n"
                    "PY\n"
                )
                sr_sum = self.mod.summarize_script_actions(single_read_py, work_dir=Path(os.getcwd()))
                sr_box, _, _ = self.mod.format_safety_box("s1/1c", [], default_yes=True, summary=sr_sum)
                self.assertIn(
                    "1. \x1b[1;32m[python]\x1b[0m  \x1b[32m2 lines — \x1b[0m\x1b[94mreads: src/ui.py\x1b[0m",
                    sr_box,
                )

                calls_py = (
                    "python3 - <<'PY'\n"
                    "import ast\n"
                    "ast.parse('x = 1')\n"
                    "PY\n"
                )
                calls_sum = self.mod.summarize_script_actions(calls_py, work_dir=Path(os.getcwd()))
                calls_box, _, _ = self.mod.format_safety_box("s1/1d", [], default_yes=True, summary=calls_sum)
                self.assertIn(
                    "1. \x1b[1;32m[python]\x1b[0m  \x1b[32m2 lines — calls: ast.parse\x1b[0m",
                    calls_box,
                )

                # Wrapped continuation lines keep regular matching body tint across all tags
                wrapped_lines = self.mod._colorize_operation_lines(
                    [
                        "  1. [read]    cat a.txt",
                        "               b.txt",
                        "  2. [write]   cp a.txt",
                        "               b.txt",
                        "  3. [exec]    custom_tool --arg1",
                        "               --arg2",
                        "  4. [git]     git log --oneline",
                        "               --graph",
                        "  5. [python]  3 lines — writes: a.py;",
                        "               reads: b.py; calls: ast.parse",
                    ]
                )
                self.assertEqual(
                    wrapped_lines,
                    [
                        "  1. \x1b[1;94m[read]\x1b[0m    \x1b[94mcat a.txt\x1b[0m",
                        "\x1b[94m               b.txt\x1b[0m",
                        "  2. \x1b[1;33m[write]\x1b[0m   \x1b[33mcp a.txt\x1b[0m",
                        "\x1b[33m               b.txt\x1b[0m",
                        "  3. \x1b[1;35m[exec]\x1b[0m    \x1b[35mcustom_tool --arg1\x1b[0m",
                        "\x1b[35m               --arg2\x1b[0m",
                        "  4. \x1b[1;36m[git]\x1b[0m     \x1b[36mgit log --oneline\x1b[0m",
                        "\x1b[36m               --graph\x1b[0m",
                        "  5. \x1b[1;32m[python]\x1b[0m  \x1b[32m3 lines — \x1b[0m\x1b[33mwrites: a.py\x1b[0m\x1b[32m;\x1b[0m",
                        "\x1b[32m               \x1b[0m\x1b[94mreads: b.py\x1b[0m\x1b[32m; calls: ast.parse\x1b[0m",
                    ],
                )
        finally:
            if saved_no_color is None:
                os.environ.pop("NO_COLOR", None)
            else:
                os.environ["NO_COLOR"] = saved_no_color

    def test_bright_error_title_border_and_distinct_prompt(self):
        self.assertEqual(self.mod._ERROR_COLOR, "\x1b[1;91m")
        self.assertFalse(self.mod._BORDER_COLOR.startswith("\x1b[2;"))
        self.assertEqual(self.mod._BORDER_COLOR, "\x1b[96m")

        expected_titles = {
            "START SESSION": ("\x1b[1;96m", "\x1b[96m"),
            "START STEP": ("\x1b[1;93m", "\x1b[93m"),
            "END STEP": ("\x1b[1;92m", "\x1b[92m"),
            "SYNTAX ERROR": ("\x1b[1;91m", "\x1b[91m"),
            "NOT RUN": ("\x1b[1;91m", "\x1b[91m"),
            "CUSTOM TITLE": ("\x1b[1;96m", "\x1b[96m"),
        }
        for title, (exp_t, exp_b) in expected_titles.items():
            with self.subTest(title=title):
                t_col, b_col = self.mod._block_colors(title)
                self.assertEqual((t_col, b_col), (exp_t, exp_b))
                self.assertTrue(t_col.startswith("\x1b[1;9"))
                self.assertFalse(b_col.startswith("\x1b[2;"))

        self.assertEqual(self.mod._block_colors("END STEP", has_exit=True), ("\x1b[1;91m", "\x1b[91m"))
        self.assertNotEqual(self.mod._PROMPT_WARN_COLOR, self.mod._WARN_COLOR)

        tty_stream = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        tty_stream.isatty = lambda: True  # type: ignore[method-assign]
        saved_nc = os.environ.pop("NO_COLOR", None)
        try:
            with unittest.mock.patch.object(self.mod.sys, "stdout", tty_stream),                  unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((90, 24))):
                box_warn, _, _ = self.mod.format_safety_box(
                    "s1/1", [{"category": "net", "snippet": "curl https://example.com"}], default_yes=False
                )
                prompt_warn = box_warn.splitlines()[-2]
                self.assertIn(self.mod._PROMPT_WARN_COLOR + "-> Execute this block? [y/n] · i(nfo):", prompt_warn)
                self.assertNotIn(self.mod._WARN_COLOR + "-> Execute this block?", prompt_warn)

                box_clean, _, _ = self.mod.format_safety_box("s1/1", [], default_yes=True)
                prompt_clean = box_clean.splitlines()[-2].split(" ", 1)[1]
                self.assertEqual(prompt_clean, "-> Execute this block? [Y/n] · i(nfo):")
                self.assertNotIn(self.mod._PROMPT_WARN_COLOR, prompt_clean)
                self.assertNotIn(self.mod._WARN_COLOR, prompt_clean)
        finally:
            if saved_nc is not None:
                os.environ["NO_COLOR"] = saved_nc

    def test_conditional_sandbox_header_visibility(self):
        # 1. Disabled / empty sandbox modes omit Sandbox: in format_session_header_lines
        sdir_off = self.tmp / "s_off"
        sdir_off.mkdir(parents=True, exist_ok=True)
        (sdir_off / "0").write_text(
            f"Session: s_off\nNext-Block: s_off/1\nWorkdir: {self.tmp}\nSandbox: off\nDate: 2026-11-17 21:00 UTC\n",
            encoding="utf-8",
        )
        for mode in (None, "", "off", "0", "false", "disabled"):
            with self.subTest(mode=mode):
                hdrs = self.mod.format_session_header_lines(
                    label="s_off/1", sdir=sdir_off, work_dir=self.tmp, sandbox_mode=mode
                )
                self.assertFalse(any(line.startswith("Sandbox:") for line in hdrs), hdrs)

        # 2. Active sandbox modes render Sandbox: with full details
        expected_active = {
            "strict": "Sandbox: strict (rw: Workdir, /tmp; secrets: hidden; net: on)",
            "nonet": "Sandbox: nonet (rw: Workdir, /tmp; secrets: hidden; net: off)",
            "custom-wrap --ro": "Sandbox: custom-wrap --ro",
        }
        for mode, expected_line in expected_active.items():
            with self.subTest(active_mode=mode):
                hdrs = self.mod.format_session_header_lines(
                    label="s_off/1", sdir=sdir_off, work_dir=self.tmp, sandbox_mode=mode
                )
                self.assertIn(expected_line, hdrs)

        # 3. Standard TUI boxes hide Sandbox: off and show active sandbox modes
        proj = self.tmp / "f53_proj"
        proj.mkdir()
        sessions = self.tmp / "f53_sessions"
        env = {**os.environ, "RUN_BLOCK_DIR": str(sessions), "RUN_BLOCK_CWD": str(proj)}
        r_start_off = self._run(
            [str(SCRIPT), "--start", "--session", "s1"],
            input="Role: execute\n\nPrompt\n",
            capture_output=True,
            text=True,
            cwd=str(proj),
            env=env,
            check=False,
        )
        self.assertEqual(r_start_off.returncode, 0, r_start_off.stderr)
        self.assertNotIn("Sandbox:", r_start_off.stdout)
        self.assertNotIn("Sandbox:", (sessions / "s1" / "0").read_text(encoding="utf-8"))

        r_sb_status = self._run(
            [str(SCRIPT), "--sandbox", "s1"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            cwd=str(proj),
            env=env,
            check=False,
        )
        self.assertEqual(r_sb_status.returncode, 0, r_sb_status.stderr)
        self.assertIn("Sandbox: off", r_sb_status.stdout)

        # NOT RUN and SYNTAX ERROR boxes omit Sandbox: when off
        buf_nr = io.StringIO()
        with contextlib.redirect_stdout(buf_nr):
            self.assertEqual(self.mod.cmd_normal("s_off/2", "echo skip\n"), 2)
        self.assertIn("╭─ NOT RUN ", buf_nr.getvalue())
        self.assertNotIn("Sandbox:", buf_nr.getvalue())

        buf_syn = io.StringIO()
        with contextlib.redirect_stdout(buf_syn):
            self.assertNotEqual(self.mod.cmd_normal("s_off/1", "if true; then\n"), 0)
        self.assertIn("╭─ SYNTAX ERROR ", buf_syn.getvalue())
        self.assertNotIn("Sandbox:", buf_syn.getvalue())

        # Active sandbox mode shows full Sandbox: line in BUNDLE, PLAN, END, NOT RUN, SYNTAX ERROR
        r_start_strict = self._run(
            [str(SCRIPT), "--start", "--session", "s2", "--sandbox", "strict"],
            input="Role: execute\n\nPrompt\n",
            capture_output=True,
            text=True,
            cwd=str(proj),
            env=env,
            check=False,
        )
        self.assertEqual(r_start_strict.returncode, 0, r_start_strict.stderr)
        self.assertIn(
            "Sandbox: strict (rw: Workdir, /tmp; secrets: hidden; net: on)",
            r_start_strict.stdout,
        )

        sdir_strict = self.tmp / "s_strict"
        sdir_strict.mkdir()
        (sdir_strict / "0").write_text(
            f"Session: s_strict\nNext-Block: s_strict/1\nWorkdir: {self.tmp}\n"
            "Sandbox: nonet (rw: Workdir, /tmp; secrets: hidden; net: off)\n"
            "Date: 2026-11-17 21:00 UTC\n",
            encoding="utf-8",
        )
        with unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((100, 24))):
            plan_box, _, _ = self.mod.format_safety_box(
                "s_strict/1", [], default_yes=True, summary={"work_dir": str(self.tmp), "sandbox": "nonet", "meta": "1 line, bash"}
            )
        self.assertIn("Sandbox: nonet (rw: Workdir, /tmp; secrets: hidden; net: off)", plan_box)

        buf_nr_act = io.StringIO()
        with contextlib.redirect_stdout(buf_nr_act):
            self.assertEqual(self.mod.cmd_normal("s_strict/2", "echo skip\n", sandbox_override="nonet"), 2)
        self.assertIn("Sandbox: nonet (rw: Workdir, /tmp; secrets: hidden; net: off)", buf_nr_act.getvalue())

        buf_syn_act = io.StringIO()
        with contextlib.redirect_stdout(buf_syn_act):
            self.assertNotEqual(self.mod.cmd_normal("s_strict/1", "if true; then\n", sandbox_override="nonet"), 0)
        self.assertIn("Sandbox: nonet (rw: Workdir, /tmp; secrets: hidden; net: off)", buf_syn_act.getvalue())

        end_box_act, _, _ = self.mod.format_clipboard_box(
            "s_strict/1", sdir_strict / "1" / "out", rc=0
        )
        self.assertIn("Sandbox: nonet (rw: Workdir, /tmp; secrets: hidden; net: off)", end_box_act)

    def test_end_not_run_syntax_error_headers_with_step_meta(self):
        import json

        # 1. _resolve_session_dir ignores <session>/<step>/meta.json and resolves parent session dir
        custom_sdir = self.tmp / "custom_sess"
        custom_step = custom_sdir / "1"
        custom_step.mkdir(parents=True)
        (custom_sdir / "0").write_text("Session: custom_sess\nNext-Block: custom_sess/1\n\nBody\n", encoding="utf-8")
        (custom_sdir / "meta.json").write_text(json.dumps({"headers": [["Role", "execute"]]}), encoding="utf-8")
        (custom_step / "meta.json").write_text(json.dumps({"duration_ms": 42, "exit_code": 0}), encoding="utf-8")
        (custom_step / "out").write_text("[custom_sess/1] START\nok\n[custom_sess/1] END (42ms)\n", encoding="utf-8")
        (custom_step / "block.sh").write_text("echo ok\n", encoding="utf-8")
        self.assertEqual(self.mod._resolve_session_dir("custom_sess/1", custom_step / "out"), custom_sdir)
        self.assertEqual(self.mod._resolve_session_dir("custom_sess/1", custom_step / "block.sh"), custom_sdir)

        # Also when 0 is absent, step meta.json does not mask session meta.json
        (custom_sdir / "0").unlink()
        self.assertEqual(self.mod._resolve_session_dir("custom_sess/1", custom_step / "out"), custom_sdir)

        # 2. Interactive & direct END, NOT RUN, and SYNTAX ERROR render all exposed headers identically to PLAN
        proj = self.tmp / "b10_proj"
        proj.mkdir()
        sessions = self.tmp / "b10_sessions"
        sessions.mkdir()
        sdir = sessions / "s1"
        sdir.mkdir()
        bundle_txt = (
            "Bundle-Command: context role=execute task=B10\n"
            f"Workdir: {proj}\n"
            "Component: UI\n"
            "Role: execute\n"
            "Task: B10\n"
            "Title: Forward headers into END\n\n"
            "===== Prompt =====\nDo B10\n"
        )
        res = self.mod.format_start_bundle("s1", stdin_body=bundle_txt, work_dir=proj)
        (sdir / "0").write_text(str(res["full"]), encoding="utf-8")
        self.mod.write_session_meta(sdir, list(res["stdin_headers"]), bundle_plan=res["bundle_plan"])

        class _KeepOpenStringIO(io.StringIO):
            def close(self) -> None:
                pass

        saved_base = os.environ.get("RUN_BLOCK_DIR")
        saved_cwd_env = os.environ.pop("RUN_BLOCK_CWD", None)
        os.environ["RUN_BLOCK_DIR"] = str(sessions)
        try:
            with unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((100, 24))):
                plan_box, _, _ = self.mod.format_safety_box(
                    "s1/1", [], default_yes=True, summary={"work_dir": str(proj.resolve()), "meta": "1 line, bash"}
                )
            def _unwrap_card(rendered: str) -> str:
                plain = self.mod.ANSI_RE.sub("", rendered)
                return re.sub(r"\n[│|]\s{2,}", "", plain)

            expected_headers = [
                "Component: UI",
                "Role:      execute",
                "Task:      B10",
                "Title:     Forward headers into END",
            ]
            workdir_re = r"Workdir:\s+" + re.escape(str(proj.resolve()))
            self.assertRegex(_unwrap_card(plan_box), workdir_re)
            for key in ("Component:", "Role:", "Task:", "Title:"):
                with self.subTest(plan_shown=key):
                    self.assertIn(key, plan_box)
            self.assertNotIn("Bundle-Command:", plan_box)

            # Interactive run_script creates s1/1/meta.json and invokes offer_clipboard_copy(..., sdir=sdir)
            fake_stdout = io.StringIO()
            fake_stdout.isatty = lambda: True  # type: ignore[method-assign]
            tty_w_end = _KeepOpenStringIO()
            tty_r_end = io.StringIO("\n")
            with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False),                  unittest.mock.patch.object(self.mod, "clipboard_mode", return_value="prompt"),                  unittest.mock.patch.object(self.mod, "clipboard_command", side_effect=lambda p: (["pbcopy"], f"pbcopy < {p}")),                  unittest.mock.patch.object(self.mod, "open_tty", return_value=(tty_w_end, tty_r_end)),                  unittest.mock.patch.object(self.mod, "copy_file_to_clipboard", return_value=True),                  unittest.mock.patch.object(self.mod, "confirm_execution", return_value=(True, "")),                  unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((100, 24))),                  unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
                rc_end = self.mod.cmd_normal("s1/1", "echo b10_ok\n", auto_yes=False)
            self.assertEqual(rc_end, 0)
            self.assertTrue((sdir / "1" / "meta.json").is_file())
            end_rendered = tty_w_end.getvalue()
            self.assertIn("╭─ END STEP ", end_rendered)
            self.assertRegex(_unwrap_card(end_rendered), workdir_re)
            for key in ("Component:", "Role:", "Task:", "Title:"):
                with self.subTest(end_shown=key):
                    self.assertIn(key, end_rendered)
            self.assertNotIn("Bundle-Command:", end_rendered)

            # Direct format_clipboard_box WITHOUT explicit sdir also resolves s1 (not s1/1)
            with unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((100, 24))):
                direct_end, _, _ = self.mod.format_clipboard_box("s1/1", sdir / "1" / "out", rc=0)
            self.assertRegex(_unwrap_card(direct_end), workdir_re)
            for key in ("Component:", "Role:", "Task:", "Title:"):
                with self.subTest(direct_end_shown=key):
                    self.assertIn(key, direct_end)
            self.assertNotIn("Bundle-Command:", direct_end)

            # SYNTAX ERROR with step meta.json present renders all exposed headers in interactive prompt
            (sdir / "2").mkdir(parents=True, exist_ok=True)
            (sdir / "2" / "meta.json").write_text(json.dumps({"duration_ms": 1, "exit_code": 2}), encoding="utf-8")
            tty_w_syn = _KeepOpenStringIO()
            tty_r_syn = io.StringIO("esc\n")
            with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False),                  unittest.mock.patch.object(self.mod, "clipboard_mode", return_value="prompt"),                  unittest.mock.patch.object(self.mod, "clipboard_command", side_effect=lambda p: (["pbcopy"], f"pbcopy < {p}")),                  unittest.mock.patch.object(self.mod, "open_tty", return_value=(tty_w_syn, tty_r_syn)),                  unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((100, 24))),                  unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
                rc_syn = self.mod.cmd_normal("s1/2", "if true; then\n", auto_yes=False)
            self.assertNotEqual(rc_syn, 0)
            syn_rendered = tty_w_syn.getvalue()
            self.assertIn("╭─ SYNTAX ERROR ", syn_rendered)
            self.assertRegex(_unwrap_card(syn_rendered), workdir_re)
            for hdr_ln in expected_headers:
                with self.subTest(syn_hdr=hdr_ln):
                    self.assertIn(hdr_ln, syn_rendered)
            self.assertNotIn("Bundle-Command:", syn_rendered)

            # NOT RUN with step meta.json present renders all exposed headers in interactive prompt
            (sdir / "3").mkdir(parents=True, exist_ok=True)
            (sdir / "3" / "meta.json").write_text(json.dumps({"duration_ms": 1, "exit_code": 2}), encoding="utf-8")
            tty_w_nr = _KeepOpenStringIO()
            tty_r_nr = io.StringIO("esc\n")
            with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False),                  unittest.mock.patch.object(self.mod, "clipboard_mode", return_value="prompt"),                  unittest.mock.patch.object(self.mod, "clipboard_command", side_effect=lambda p: (["pbcopy"], f"pbcopy < {p}")),                  unittest.mock.patch.object(self.mod, "open_tty", return_value=(tty_w_nr, tty_r_nr)),                  unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((100, 24))),                  unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
                rc_nr = self.mod.cmd_normal("s1/3", "", auto_yes=False)
            self.assertEqual(rc_nr, 2)
            nr_rendered = tty_w_nr.getvalue()
            self.assertIn("╭─ NOT RUN ", nr_rendered)
            self.assertRegex(_unwrap_card(nr_rendered), workdir_re)
            for hdr_ln in expected_headers:
                with self.subTest(nr_hdr=hdr_ln):
                    self.assertIn(hdr_ln, nr_rendered)
            self.assertNotIn("Bundle-Command:", nr_rendered)
        finally:
            if saved_base is None:
                os.environ.pop("RUN_BLOCK_DIR", None)
            else:
                os.environ["RUN_BLOCK_DIR"] = saved_base
            if saved_cwd_env is not None:
                os.environ["RUN_BLOCK_CWD"] = saved_cwd_env

    def test_inline_key_readers_ignore_sigwinch(self):
        import pty
        import signal
        import threading
        import time

        if not (self.mod.HAS_PTY and hasattr(signal, "SIGWINCH")):
            self.skipTest("POSIX PTY and SIGWINCH required")
        calls: list[int] = []

        def prev_handler(signum, _frame):
            calls.append(signum)

        orig_handler = signal.getsignal(signal.SIGWINCH)
        signal.signal(signal.SIGWINCH, prev_handler)
        try:
            for name, reader, expected in (
                ("read_confirm_key", lambda r: self.mod.read_confirm_key(r, default_yes=True), "yes"),
                ("read_clipboard_key", self.mod.read_clipboard_key, "copy"),
            ):
                with self.subTest(reader=name):
                    calls.clear()
                    m_fd, s_fd = pty.openpty()
                    try:
                        with os.fdopen(os.dup(s_fd), "r", encoding="utf-8", errors="replace") as tty_r:
                            def _drive() -> None:
                                time.sleep(0.05)
                                os.kill(os.getpid(), signal.SIGWINCH)
                                time.sleep(0.05)
                                os.write(m_fd, b"y")

                            driver = threading.Thread(target=_drive, daemon=True)
                            driver.start()
                            action = reader(tty_r)
                            driver.join(timeout=1.0)
                        self.assertEqual(action, expected)
                        self.assertEqual(calls, [signal.SIGWINCH])
                        self.assertIs(signal.getsignal(signal.SIGWINCH), prev_handler)
                    finally:
                        os.close(m_fd)
                        os.close(s_fd)
        finally:
            signal.signal(signal.SIGWINCH, orig_handler)

    def test_inline_prompt_box_not_redrawn_on_resize(self):
        import pty
        import signal
        import threading
        import time

        if not (self.mod.HAS_PTY and hasattr(signal, "SIGWINCH")):
            self.skipTest("POSIX PTY and SIGWINCH required")

        class _KeepOpenStringIO(io.StringIO):
            def close(self) -> None:
                pass

        cur_cols = [96]

        def fake_term_size(_fallback=(80, 24)):
            return os.terminal_size((cur_cols[0], 24))

        fake_stdout = io.StringIO()
        fake_stdout.isatty = lambda: True  # type: ignore[method-assign]
        m_fd, s_fd = pty.openpty()
        try:
            tty_w = _KeepOpenStringIO()
            with os.fdopen(os.dup(s_fd), "r", encoding="utf-8", errors="replace") as tty_r:
                def _drive() -> None:
                    time.sleep(0.05)
                    cur_cols[0] = 48
                    os.kill(os.getpid(), signal.SIGWINCH)
                    time.sleep(0.05)
                    os.write(m_fd, b"y")

                driver = threading.Thread(target=_drive, daemon=True)
                with unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", side_effect=fake_term_size), \
                     unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
                    driver.start()
                    confirmed = self.mod.prompt_yes_no_box(
                        "SESSION COMPLETED",
                        ["Block:   s59/1"],
                        "Reopen session s59?",
                        default_yes=False,
                        tty_streams=(tty_w, tty_r),
                    )
                    driver.join(timeout=2.0)
            self.assertIs(confirmed, True)
            rendered = tty_w.getvalue()
            self.assertEqual(rendered.count("╭─ SESSION COMPLETED "), 1)
            self.assertNotIn("\033[J", rendered)
            self.assertIn("│ ✓ Confirmed by user.\n", rendered)
        finally:
            os.close(m_fd)
            os.close(s_fd)

    def test_tui_box_wrapping_and_hanging_indents(self):
        def _assert_box_fits(box: str, max_cols: int, context: str) -> None:
            lines = box.splitlines()
            self.assertGreaterEqual(len(lines), 3, context)
            for idx, ln in enumerate(lines):
                with self.subTest(context=context, row=idx):
                    self.assertLessEqual(self.mod.display_width(ln), max_cols, f"{context}: {ln!r}")
                    if 0 < idx < len(lines) - 1:
                        plain = self.mod.ANSI_RE.sub("", ln)
                        self.assertTrue(plain == "│" or plain.startswith("│ "), f"{context}: {ln!r}")

        # 1. _wrap_box_line: no double-wrapping when fitting, aligned KV/list/tree/prompt hanging indents,
        #    and ANSI color preservation across wrapped rows
        self.assertEqual(self.mod._wrap_box_line("  1. [read]  short cmd", 40), ["  1. [read]  short cmd"])

        kv_wrapped = self.mod._wrap_box_line(
            "Workdir:   /Users/vitaly/Projects/very_long_repository_name/nested/subdir", 42
        )
        self.assertGreater(len(kv_wrapped), 1)
        self.assertTrue(kv_wrapped[0].startswith("Workdir:   /Users/"))
        for cont in kv_wrapped[1:]:
            self.assertTrue(cont.startswith("           "), repr(cont))
            self.assertLessEqual(self.mod.display_width(cont), 42)

        tree_wrapped = self.mod._wrap_box_line(
            "  ├─ [write]   alpha_file.py, beta_file.py, gamma_file.py, delta_file.py", 42
        )
        self.assertGreater(len(tree_wrapped), 1)
        for cont in tree_wrapped[1:]:
            self.assertTrue(cont.startswith("               "), repr(cont))
            self.assertLessEqual(self.mod.display_width(cont), 42)

        ws_wrapped = self.mod._wrap_box_line(
            "    indented detail message with many words that must wrap cleanly here", 38
        )
        self.assertGreater(len(ws_wrapped), 1)
        for cont in ws_wrapped[1:]:
            self.assertTrue(cont.startswith("    ") and not cont.startswith("     "), repr(cont))
            self.assertLessEqual(self.mod.display_width(cont), 38)

        pr_wrapped = self.mod._wrap_box_line(
            "-> Execute this block? [a(ppend)/o(verwrite)/n] · i(nfo):",
            44,
        )
        self.assertGreater(len(pr_wrapped), 1)
        for cont in pr_wrapped[1:]:
            self.assertTrue(cont.startswith("   ") and not cont.startswith("    "), repr(cont))
            self.assertLessEqual(self.mod.display_width(cont), 44)

        # 2. _extract_last_error_line clamps to two rows of the narrow box instead of a 60-col floor
        narrow_step = self.tmp / "s58_err" / "1"
        narrow_step.mkdir(parents=True)
        long_err = "ValueError: " + ("x" * 120)
        (narrow_step / "out").write_text("[s58_err/1] START\n" + long_err + "\n", encoding="utf-8")
        with unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((44, 24))):
            clamped_err = self.mod._extract_last_error_line(narrow_step / "out", label="s58_err/1")
        self.assertTrue(clamped_err.endswith("..."))
        self.assertLessEqual(self.mod.display_width(clamped_err), 2 * 42 - 8)

        # 3. All TUI box types wrap cleanly on 40, 48, 60, and 70 column terminals
        proj = self.tmp / "f58_proj_with_a_very_long_directory_name_segment"
        proj.mkdir()
        sessions = self.tmp / "f58_sessions_storage_dir"
        sdir = sessions / "s58"
        step1 = sdir / "1"
        step1.mkdir(parents=True)
        out_p = step1 / "out"
        scr_p = step1 / "block.sh"
        scr_p.write_text("cat " + "/".join(["segment"] * 8) + "/file.txt\nrm -rf /tmp/f58_warn_target\n", encoding="utf-8")
        out_p.write_text(
            "line one\nline two\n"
            "AssertionError: expected narrow terminal wrapping to preserve border alignment\n",
            encoding="utf-8",
        )
        bundle_p = sdir / "0"
        bundle_p.write_text(
            "Session: s58\n"
            "Next-Block: s58/1\n"
            f"Workdir: {proj}\n"
            "Sandbox: strict (rw: Workdir, /tmp; secrets: hidden; net: on)\n"
            "Date: 2026-11-18 18:45 UTC\n\n"
            "===== Prompt =====\nBody\n",
            encoding="utf-8",
        )
        self.mod.write_session_meta(
            sdir,
            [
                ("Role", "execute"),
                ("Task", "F58"),
                ("Title", "Wrap long lines inside all TUI boxes while preserving hanging indents across narrow terminals"),
            ],
        )

        old_base = os.environ.get("RUN_BLOCK_DIR")
        os.environ["RUN_BLOCK_DIR"] = str(sessions)
        try:
            op_timings = [
                {"step": 1, "tag": "read", "desc": "cat file", "duration_ms": 15},
                {"step": 2, "tag": "write", "desc": "write file", "duration_ms": 230},
                {"step": 3, "tag": "exec", "desc": "pytest -q", "duration_ms": 1400},
            ]
            findings = self.mod.scan_script_risks(scr_p.read_text(encoding="utf-8"))
            summary = self.mod.summarize_script_actions(scr_p.read_text(encoding="utf-8"), work_dir=proj)
            summary["sandbox"] = "strict"
            summary["cd_dirs"] = ["apps/very_long_subproject_a", "apps/very_long_subproject_b"]

            for cols in (40, 50, 64, 70):
                with unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((cols, 24))):
                    # START SESSION
                    bundle_box, _, _ = self.mod.format_clipboard_box(
                        "s58/0",
                        bundle_p,
                        rc=0,
                        stats="120 lines · 4.2k chars · ~1.1k–1.2k tokens",
                        title_kind="START SESSION",
                        extra_lines=[f"Bundle: {bundle_p}"],
                        sdir=sdir,
                    )
                    _assert_box_fits(bundle_box, cols, f"START_SESSION@{cols}")
                    self.assertRegex(bundle_box, r"│ Workdir:\s+")
                    self.assertIn("│          ", bundle_box)

                    # PLAN
                    plan_box, _, _ = self.mod.format_safety_box(
                        "s58/1",
                        findings,
                        default_yes=False,
                        summary=summary,
                        note="Analyzer note with enough words to verify wrapping inside PLAN box",
                        script_path=scr_p,
                    )
                    _assert_box_fits(plan_box, cols, f"PLAN@{cols}")

                    # END STEP
                    end_box, _, _ = self.mod.format_clipboard_box(
                        "s58/1",
                        out_p,
                        rc=1,
                        stats="45 lines · 1.8k chars · ~450–515 tokens · 1.6s",
                        title_kind="END STEP",
                        op_timings=op_timings,
                        failed_step=3,
                        sdir=sdir,
                    )
                    _assert_box_fits(end_box, cols, f"END_STEP@{cols}")
                    self.assertNotIn("│ Steps:", end_box)
                    self.assertIn("│         ", end_box)

                    # NOT RUN & SYNTAX ERROR
                    nr_lines = self.mod.build_box_body_lines(
                        out_p,
                        rc=2,
                        stats="2 lines · 80 chars · ~20–23 tokens",
                        extra_lines=[
                            "Target: s58/1 -> s58/1_1",
                            "Reason: fix assertion failed because expected anchor did not match script content",
                            "  at line 4: assert text.count('very_long_anchor_name_exceeding_forty_cols') == 1",
                            "Guard: reached 2/2 failed --fix attempts for s58/1; switch to a fresh s58/2 block instead.",
                            f"Output: {out_p}",
                        ],
                        label="s58/1_1",
                        sdir=sdir,
                    )
                    nr_box = self.mod.format_info_box("NOT RUN", nr_lines)
                    _assert_box_fits(nr_box, cols, f"NOT_RUN@{cols}")

                    syn_lines = self.mod.build_box_body_lines(
                        out_p,
                        rc=2,
                        stats="3 lines · 95 chars · ~24–27 tokens",
                        extra_lines=[
                            "Exit: 2",
                            f"Script: {scr_p}",
                            f"Output: {out_p}",
                            "Error: syntax error near unexpected token in very_long_function_definition()",
                            "  line 12: if [ -f /very/long/path/inside/syntax/error/detail/message ]; then",
                        ],
                        label="s58/1",
                        sdir=sdir,
                    )
                    syn_box = self.mod.format_info_box("SYNTAX ERROR", syn_lines)
                    _assert_box_fits(syn_box, cols, f"SYNTAX_ERROR@{cols}")

                    # START STEP conflict cards (existing step and missing previous step)
                    for conflict in (
                        {"reason": "s58/1 already exists", "append_label": "s58/2", "allow_overwrite": True},
                        {"reason": "previous step s58/2 has not run yet", "append_label": "s58/2", "allow_overwrite": False},
                    ):
                        conf_box, _, _ = self.mod.format_safety_box(
                            "s58/1", [], summary=summary, script_path=scr_p, conflict=conflict
                        )
                        _assert_box_fits(conf_box, cols, f"CONFLICT@{cols}")
                        self.assertEqual(conf_box.count("Conflict: "), 1)

            # 4. TTY color mode keeps ANSI colors intact across wrapped KV and prompt lines
            tty_stream = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
            tty_stream.isatty = lambda: True  # type: ignore[method-assign]
            saved_nc = os.environ.pop("NO_COLOR", None)
            try:
                with unittest.mock.patch.object(self.mod.sys, "stdout", tty_stream), \
                     unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((44, 24))):
                    col_plan, _, col_off = self.mod.format_safety_box(
                        "s58/1", findings, default_yes=False, summary=summary, script_path=scr_p
                    )
                    _assert_box_fits(col_plan, 44, "COLOR_PLAN@44")
                    self.assertIn("\x1b[1;33m", col_plan)
                    self.assertIn("\x1b[0m\n\x1b[93m│\x1b[0m          ", col_plan)
                    last_prompt_row = col_plan.splitlines()[-2]
                    self.assertEqual(col_off, self.mod.display_width(last_prompt_row))

                    col_end, _, _ = self.mod.format_clipboard_box(
                        "s58/1", out_p, rc=1, stats="10 lines · 200 chars", title_kind="END STEP", sdir=sdir
                    )
                    _assert_box_fits(col_end, 44, "COLOR_END@44")
                    self.assertIn("\x1b[1;91mAssertionError:", col_end)

                with unittest.mock.patch.object(self.mod.sys, "stdout", tty_stream):
                    col_wrap_box, _, col_wrap_off = self.mod._render_block(
                        "START STEP",
                        ["Step: s58/1", "Workdir: /tmp/f58_proj"],
                        prompt_line="\x1b[1;93m-> Execute this block? [y/n] · i(nfo):\x1b[0m",
                        term_cols=36,
                    )
                    _assert_box_fits(col_wrap_box, 36, "COLOR_PROMPT@36")
                    self.assertIn("\x1b[0m\n\x1b[93m│\x1b[0m    \x1b[1;93m", col_wrap_box)
                    self.assertEqual(col_wrap_off, self.mod.display_width(col_wrap_box.splitlines()[-2]))
            finally:
                if saved_nc is not None:
                    os.environ["NO_COLOR"] = saved_nc
        finally:
            if old_base is None:
                os.environ.pop("RUN_BLOCK_DIR", None)
            else:
                os.environ["RUN_BLOCK_DIR"] = old_base

    def test_progress_alignment_colors_and_silent_collapse(self):
        step_map = {
            1: {"step": 1, "tag": "exec", "desc": "mkdir -p out"},
            2: {"step": 2, "tag": "read", "desc": "cat a.txt"},
            3: {"step": 3, "tag": "exec", "desc": "very_long_command " + ("x" * 90)},
        }

        # 1. Column-0 alignment, neutral gray & red ANSI colors on TTY
        tty_utf8 = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        tty_utf8.isatty = lambda: True  # type: ignore[method-assign]
        saved_nc = os.environ.pop("NO_COLOR", None)
        try:
            with unittest.mock.patch.object(self.mod.sys, "stdout", tty_utf8), \
                 unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((80, 24))):
                t_seq = iter([10.0, 10.05, 10.30, 10.80])
                pf = self.mod._ProgressLineFilter(step_map, total_steps=3, clock=lambda: next(t_seq))
                # Step 1 has no output -> collapses in place on step 2 start
                ev1 = pf.feed_events("__RB_STEP__:1\n__RB_STEP__:2\n")
                self.assertEqual(ev1[0], ("prog", "\x1b[90m▸ [1/3] [exec] mkdir -p out\x1b[0m\n"))
                self.assertEqual(
                    ev1[1],
                    (
                        "prog",
                        "\033[1A\r\033[2K\x1b[90m✓ [1/3] [exec] mkdir -p out (50ms)\x1b[0m\n"
                        "\x1b[90m▸ [2/3] [read] cat a.txt\x1b[0m\n",
                    ),
                )
                # Step 2 emits output -> keeps banner above, prints ✓ at column 0 below
                ev2 = pf.feed_events("alpha\n__RB_STEP__:3\n")
                self.assertEqual(ev2[0], ("out", "alpha\n"))
                self.assertTrue(ev2[1][1].startswith("\x1b[90m✓ [2/3] (250ms)\x1b[0m\n"))
                self.assertNotIn("\033[1A", ev2[1][1])
                # Step 3 is silent and fails (rc=1) -> collapses in place in red, truncated to _hr_width()
                rem_out, rem_prog = pf.flush(rc=1)
                self.assertEqual(rem_out, "")
                self.assertTrue(rem_prog.startswith("\033[1A\r\033[2K\x1b[31m✗ [3/3] [exec] "))
                self.assertTrue(rem_prog.endswith("... (500ms)\x1b[0m\n"))
                plain_collapsed = self.mod.ANSI_RE.sub("", rem_prog[len("\033[1A\r\033[2K") :]).rstrip("\n")
                self.assertLessEqual(self.mod.display_width(plain_collapsed), 80)

                # Step with output that fails prints red ✗ at column 0 without 2-space indent
                pf_fail_out = self.mod._ProgressLineFilter(
                    {1: {"step": 1, "tag": "exec", "desc": "run"}},
                    total_steps=1,
                    clock=iter([1.0, 2.5]).__next__,
                )
                pf_fail_out.feed_events("__RB_STEP__:1\nerror line\n")
                _, fail_prog = pf_fail_out.flush(rc=2)
                self.assertEqual(fail_prog, "\x1b[31m✗ [1/1] (1.5s)\x1b[0m\n")
        finally:
            if saved_nc is not None:
                os.environ["NO_COLOR"] = saved_nc

        # 2. ASCII fallback (+ / x / >) at column 0 without ANSI when NO_COLOR=1
        tty_ascii = io.TextIOWrapper(io.BytesIO(), encoding="ascii")
        tty_ascii.isatty = lambda: True  # type: ignore[method-assign]
        with unittest.mock.patch.object(self.mod.sys, "stdout", tty_ascii), \
             unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((50, 24))):
            pf_asc = self.mod._ProgressLineFilter(
                {
                    1: {"step": 1, "tag": "exec", "desc": "silent_cmd"},
                    2: {"step": 2, "tag": "exec", "desc": "noisy_fail"},
                },
                total_steps=2,
                clock=iter([0.0, 0.01, 0.21]).__next__,
            )
            ev_asc = pf_asc.feed_events("__RB_STEP__:1\n__RB_STEP__:2\nbad\n")
            self.assertEqual(ev_asc[0], ("prog", "> [1/2] [exec] silent_cmd\n"))
            self.assertEqual(
                ev_asc[1],
                ("prog", "\033[1A\r\033[2K+ [1/2] [exec] silent_cmd (10ms)\n> [2/2] [exec] noisy_fail\n"),
            )
            _, rem_asc = pf_asc.flush(rc=1)
            self.assertEqual(rem_asc, "x [2/2] (200ms)\n")

        # 3. Non-TTY suppresses in-place ANSI cursor overwrite even for silent steps
        pf_nontty = self.mod._ProgressLineFilter(
            {1: {"step": 1, "tag": "exec", "desc": "silent"}},
            total_steps=1,
            clock=iter([0.0, 0.02]).__next__,
            is_tty=False,
        )
        pf_nontty.feed_events("__RB_STEP__:1\n")
        _, rem_nontty = pf_nontty.flush(rc=0)
        self.assertEqual(rem_nontty, "✓ [1/1] (20ms)\n")
        self.assertNotIn("\033[1A", rem_nontty)

        # 4. End-to-end run_script: silent step collapses, stdout & stderr steps keep header and align at col 0
        work = self.tmp / "f56_work"
        work.mkdir()
        (work / "a.txt").write_text("hello_f56\n", encoding="utf-8")
        sdir = self.tmp / "s56"
        step1_dir = sdir / "1"
        step1_dir.mkdir(parents=True)
        script_p = step1_dir / "block.sh"
        out_p = step1_dir / "out"
        script_p.write_text("mkdir -p sub_dir\ncat a.txt\necho err_f56 >&2\n", encoding="utf-8")
        os.environ["RUN_BLOCK_CWD"] = str(work)
        buf_e2e = io.StringIO()
        buf_e2e.isatty = lambda: True  # type: ignore[method-assign]
        with unittest.mock.patch.object(self.mod.sys, "stdout", buf_e2e), \
             unittest.mock.patch.object(self.mod, "confirm_execution", return_value=(True, "")), \
             unittest.mock.patch.object(self.mod, "offer_clipboard_copy"):
            rc_e2e = self.mod.run_script("s56/1", script_p, out_p, auto_yes=False)
        self.assertEqual(rc_e2e, 0)
        live_e2e = buf_e2e.getvalue()
        self.assertIn("\033[1A\r\033[2K✓ [1/3] [write] mkdir -p sub_dir (", live_e2e)
        self.assertIn("▸ [2/3] [read] cat a.txt\nhello_f56\n✓ [2/3] (", live_e2e)
        self.assertIn("▸ [3/3] [exec] echo err_f56 >&2\nerr_f56\n✓ [3/3] (", live_e2e)
        self.assertNotIn("  ✓ [", live_e2e)

    def test_height_clamping_altscreen_details_and_display_width(self):
        import pty
        import signal
        import threading
        import time
        # 1. display_width() treats Unicode combining (Mn/Me), zero-width format (Cf), and control (Cc) chars as 0,
        #    expands tabs to 8-col stops, and keeps _box_rows_above_prompt() exact
        self.assertEqual(self.mod.display_width("e\u0301"), 1)
        self.assertEqual(self.mod.display_width("a\u20dd"), 1)
        self.assertEqual(self.mod.display_width("a\u200bb\u200dc\ufeffd"), 4)
        self.assertEqual(self.mod.display_width("a\tb"), 9)
        self.assertEqual(self.mod.display_width("abcd\te"), 9)
        self.assertEqual(self.mod.display_width("\x1b[1;32mhi\t!\x1b[0m"), 9)
        tab_wrapped = self.mod._wrap_box_line("col1\tcol2\tcol3_overflow", 18)
        for ln in tab_wrapped:
            self.assertNotIn("\t", ln)
            self.assertLessEqual(self.mod.display_width(ln), 18)

        # 2. Inline boxes clamp to term_rows with '... +N more' across PLAN, END, BUNDLE, and confirmation dialogs
        os.environ["RUN_BLOCK_CWD"] = str(self.tmp)
        sdir = self.tmp / "s_b11"
        step1 = sdir / "1"
        step1.mkdir(parents=True)
        b0 = sdir / "0"
        many_parts = [
            "Session: s_b11",
            "Next-Block: s_b11/1",
            f"Workdir: {self.tmp}",
            "Sandbox: off",
            "Date: 2026-11-19 17:45 UTC",
            "",
        ]
        for idx in range(1, 14):
            many_parts.append(f"===== Part {idx} =====")
            many_parts.append(f"Body content for part {idx}")
        b0.write_text("\n".join(many_parts) + "\n", encoding="utf-8")
        self.mod.refresh_bundle_meta(b0)

        scr = step1 / "block.sh"
        scr.write_text("\n".join(f"cat file_{i}.txt" for i in range(16)) + "\n", encoding="utf-8")
        out_p = step1 / "out"
        out_p.write_text("line 1\nline 2\n", encoding="utf-8")
        sum_many = self.mod.summarize_script_actions(scr.read_text(encoding="utf-8"), work_dir=self.tmp)

        with unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((80, 14))):
            plan_box, _, _ = self.mod.format_safety_box("s_b11/1", [], default_yes=True, summary=sum_many, script_path=scr)
            plan_rows = plan_box.splitlines()
            self.assertLessEqual(len(plan_rows), 14)
            self.assertTrue(plan_rows[0].startswith("╭─ START STEP "))
            self.assertTrue(any("... +" in r and " more" in r for r in plan_rows))

            end_box, _, _ = self.mod.format_clipboard_box(
                "s_b11/1",
                out_p,
                rc=0,
                stats="2 lines · 14 chars",
                title_kind="END STEP",
                extra_lines=[f"Line {i}" for i in range(20)],
                sdir=sdir,
            )
            end_rows = end_box.splitlines()
            self.assertLessEqual(len(end_rows), 14)
            self.assertTrue(end_rows[0].startswith("╭─ END STEP "))
            self.assertTrue(any("... +" in r and " more" in r for r in end_rows))

            prompt_box, _, _ = self.mod.format_prompt_box(
                "CLEAN SESSIONS",
                [f"Detail line {i}" for i in range(20)],
                "-> Delete 3 session(s)? [y/N]:",
            )
            prompt_rows = prompt_box.splitlines()
            self.assertLessEqual(len(prompt_rows), 14)
            self.assertTrue(prompt_rows[0].startswith("╭─ CLEAN SESSIONS "))
            self.assertTrue(any("... +" in r and " more" in r for r in prompt_rows))

        # 3. Fullscreen alternate-screen BUNDLE DETAILS scrolls (j/k/Down/Up/PgDn/PgUp), copies on Enter,
        #    and returns cleanly without duplicating inline '╭─ BUNDLE ' headers
        class _KeepOpenStringIO(io.StringIO):
            def close(self) -> None:
                pass

        fake_stdout = io.StringIO()
        fake_stdout.isatty = lambda: True  # type: ignore[method-assign]
        tty_w_scroll = _KeepOpenStringIO()
        # d -> j -> pgdn -> pgup -> k -> q -> esc
        tty_r_scroll = io.StringIO("d\nj\npgdn\npgup\nk\nq\nesc\n")
        with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
             unittest.mock.patch.object(self.mod, "clipboard_mode", return_value="prompt"), \
             unittest.mock.patch.object(self.mod, "clipboard_command", return_value=(["pbcopy"], f"pbcopy < {b0}")), \
             unittest.mock.patch.object(self.mod, "open_tty", return_value=(tty_w_scroll, tty_r_scroll)), \
             unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((80, 14))), \
             unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
            self.mod.offer_clipboard_copy("s_b11/0", b0, title_kind="START SESSION", extra_lines=[f"Bundle: {b0}"], sdir=sdir)

        scroll_out = tty_w_scroll.getvalue()
        self.assertEqual(scroll_out.count("╭─ START SESSION "), 1)
        self.assertEqual(scroll_out.count("\033[?1049h"), 1)
        self.assertEqual(scroll_out.count("\033[?1049l"), 1)
        self.assertIn("l(og) · [Bundle] Part", scroll_out)
        self.assertIn(" 2-2/", scroll_out)
        self.assertIn("Skipped clipboard copy.", scroll_out)

        # Enter inside fullscreen copies the bundle in place; leaving the TUI keeps the inline card
        tty_w_copy = _KeepOpenStringIO()
        tty_r_copy = io.StringIO("i\n\nq\nesc\n")
        with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
             unittest.mock.patch.object(self.mod, "clipboard_mode", return_value="prompt"), \
             unittest.mock.patch.object(self.mod, "clipboard_command", return_value=(["pbcopy"], f"pbcopy < {b0}")), \
             unittest.mock.patch.object(self.mod, "open_tty", return_value=(tty_w_copy, tty_r_copy)), \
             unittest.mock.patch.object(self.mod, "copy_file_to_clipboard", return_value=True) as mock_clip_enter, \
             unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((80, 14))), \
             unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
            self.mod.offer_clipboard_copy("s_b11/0", b0, title_kind="START SESSION", extra_lines=[f"Bundle: {b0}"], sdir=sdir)

        mock_clip_enter.assert_called_once_with(["pbcopy"], b0)
        copy_out = tty_w_copy.getvalue()
        self.assertEqual(copy_out.count("╭─ START SESSION "), 1)
        self.assertIn("\033[?1049h", copy_out)
        self.assertIn("\033[?1049l", copy_out)
        self.assertIn(f"Copied {b0} to clipboard.", copy_out)
        self.assertIn("Skipped clipboard copy.", copy_out)

        # 4. Row clamping is computed per render for START STEP, CLEAN SESSIONS, and END STEP cards
        with unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((80, 24))):
            small_cards = {
                "start": self.mod.format_safety_box(
                    "s_b11/1", [], summary=sum_many, script_path=scr, term_rows=11
                )[0],
                "clean": self.mod.format_prompt_box(
                    "CLEAN SESSIONS",
                    [f"Session item {i}" for i in range(18)],
                    "-> Delete sessions? [y/N]:",
                    term_rows=10,
                )[0],
                "end": self.mod.format_clipboard_box(
                    "s_b11/1",
                    out_p,
                    title_kind="END STEP",
                    extra_lines=[f"Output row {i}" for i in range(18)],
                    sdir=sdir,
                    term_rows=10,
                )[0],
            }
        for name, small in small_cards.items():
            with self.subTest(card=name):
                self.assertIn("... +", small)

    def test_end_drops_steps_and_info_viewer(self):
        old_base = os.environ.get("RUN_BLOCK_DIR")
        os.environ["RUN_BLOCK_DIR"] = str(self.tmp)
        try:
            sdir = self.tmp / "s54"
            sdir.mkdir(parents=True)
            bundle_in = (
                "Bundle-Command: context role=work task=F54\n"
                "Bundle-Boundary: bnd54\n"
                "Role: work\n"
                "Task: F54\n"
                "Title: Long title for F54 info viewer verification\n\n"
                "===== Prompt =====\nHello F54\n"
            )
            b0 = sdir / "0"
            res = self.mod.format_start_bundle("s54", stdin_body=bundle_in, work_dir=self.tmp, sandbox_mode="off")
            b0.write_text(str(res["full"]), encoding="utf-8")
            self.mod.write_session_meta(sdir, res["stdin_headers"], bundle_plan=res["bundle_plan"])
            orig0 = sdir / "0.orig"
            orig0.write_text(str(res["full"]), encoding="utf-8")

            # 1. START SESSION i(nfo) exposes unfiltered headers (Sandbox: off, Bundle-*), and bright white Stats:
            tty_stream = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
            tty_stream.isatty = lambda: True  # type: ignore[method-assign]
            saved_nc = os.environ.pop("NO_COLOR", None)
            try:
                buf0 = io.StringIO()
                keys0 = iter(["headers", "back"])
                with unittest.mock.patch.object(self.mod.sys, "stdout", tty_stream), \
                     unittest.mock.patch.object(self.mod, "_read_pager_key", side_effect=lambda *a, **k: next(keys0)), \
                     unittest.mock.patch.object(self.mod, "_term_size", return_value=(100, 30)):
                    self.mod._show_info_fullscreen(
                        title_kind="START SESSION", label="s54/0", tty_r=io.StringIO(), tty_w=buf0,
                        sdir=sdir, out_path=b0, edit_target=b0, allow_copy=True,
                    )
                    hdr0, _ = self.mod._collect_info_report(
                        title_kind="START SESSION", label="s54/0", max_content_w=96, sdir=sdir, out_path=b0,
                    )
                    compact_box, _, _ = self.mod.format_clipboard_box(
                        "s54/0", b0, stats=self.mod.stats_line(b0), title_kind="START SESSION", sdir=sdir, term_cols=100, term_rows=30
                    )
            finally:
                if saved_nc is not None:
                    os.environ["NO_COLOR"] = saved_nc
            frame0 = buf0.getvalue() + "\n" + "\n".join(hdr0)
            self.assertIn("[1] Step 0", frame0)
            self.assertNotIn("╭─ INFO", frame0)
            self.assertIn("Bundle:", frame0)
            self.assertNotIn("Stats:", frame0)
            self.assertIn("Sandbox:", frame0)
            self.assertIn("off", frame0)
            self.assertIn("Bundle-Command:", frame0)
            self.assertIn("context role=work task=F54", frame0)
            self.assertNotIn("[total]", frame0)
            self.assertIn("\x1b[2mStats:", compact_box)
            self.assertNotIn("\x1b[97m", compact_box)

            # 2. The legacy v(iew) plain-report dump is gone from i(nfo)
            self.assertNotIn("v(iew)", frame0)

            class _KeepOpenStringIO(io.StringIO):
                def close(self) -> None:
                    pass

            fake_stdout = io.StringIO()
            fake_stdout.isatty = lambda: True  # type: ignore[method-assign]

            # 3. END STEP omits Steps:, while i(nfo) shows the output breakdown table with TIME and (failed) rows but no [total] rows
            step1 = sdir / "1"
            step1.mkdir()
            scr1 = step1 / "block.sh"
            orig_scr1 = step1 / "block.orig.sh"
            out1 = step1 / "out"
            orig_scr1.write_text("cat README.md\n", encoding="utf-8")
            scr1.write_text("cat README.md\nls missing\n", encoding="utf-8")
            out1.write_text("[s54/1] START\nls: missing: No such file\n\n[s54/1] END (exit 1, 1.0s)\n", encoding="utf-8")
            op_timings = [
                {"step": 1, "tag": "read", "desc": "cat README.md", "duration_ms": 200},
                {"step": 2, "tag": "read", "desc": "ls missing", "duration_ms": 800},
            ]
            self.mod.write_step_meta(step1, duration_ms=1000, exit_code=1, operations=op_timings, failed_step=2)
            end_body = self.mod.build_box_body_lines(out1, rc=1, stats=self.mod.stats_line(out1), label="s54/1", sdir=sdir)
            self.assertFalse(any(ln.startswith("Steps:") for ln in end_body))
            buf_end = io.StringIO()
            keys_end = iter(["headers", "esc", "back"])
            with unittest.mock.patch.object(self.mod, "_read_pager_key", side_effect=lambda *a, **k: next(keys_end)), \
                 unittest.mock.patch.object(self.mod, "_term_size", return_value=(100, 32)):
                self.mod._show_info_fullscreen(
                    title_kind="END STEP", label="s54/1", tty_r=io.StringIO(), tty_w=buf_end,
                    sdir=sdir, out_path=out1, script_path=scr1, rc=1,
                )
            info_end = self.mod.ANSI_RE.sub("", buf_end.getvalue())
            self.assertNotIn("Operations (", info_end)
            self.assertNotIn("Pre-execution Plan", info_end)
            self.assertIn("TIME", info_end)
            self.assertNotIn("[total]", info_end)
            self.assertIn("cat README.md", info_end)
            self.assertIn("ls missing (failed)", info_end)
            self.assertIn("800ms", info_end)
            self.assertIn("Script-Orig:", info_end)

            # 4. Existing-step conflicts: o(verwrite) in START STEP replaces the step and its backups
            def run_overwrite(ref: str, payload: str) -> tuple[int, str]:
                tw = _KeepOpenStringIO()
                with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
                     unittest.mock.patch.object(self.mod, "clipboard_mode", return_value="never"), \
                     unittest.mock.patch.object(self.mod, "open_tty", return_value=(tw, io.StringIO("o\n"))), \
                     unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((100, 24))), \
                     unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
                    rc = self.mod.cmd_normal(ref, payload, auto_yes=False)
                return rc, tw.getvalue()

            rc_ov, tty_ov = run_overwrite("s54/1", "echo overwritten_step\n")
            self.assertEqual(rc_ov, 0)
            self.assertIn("Conflict: s54/1 already exists; a(ppend) -> s54/2", tty_ov)
            self.assertIn("✓ Overwriting s54/1 ...", tty_ov)
            self.assertIn("overwritten_step", out1.read_text(encoding="utf-8"))
            self.assertFalse(orig_scr1.exists())

            step2 = sdir / "2"
            step2.mkdir()
            (step2 / "block.sh").write_text("echo partial_2\n", encoding="utf-8")
            rc_ov2, tty_ov2 = run_overwrite("s54/2", "echo overwritten_no_out\n")
            self.assertEqual(rc_ov2, 0)
            self.assertIn("[a(ppend)/o(verwrite)/n]", tty_ov2)
            self.assertIn("overwritten_no_out", (step2 / "out").read_text(encoding="utf-8"))

            # 5. SESSION COMPLETED prompt shows [y/N/i(nfo)]: and i(nfo) displays Completed metadata
            self.mod.update_session_meta(sdir, completed=True, completed_at="2026-11-19T20:00:00Z", completed_note="done")
            tw_comp = _KeepOpenStringIO()
            tr_comp = io.StringIO("i\nq\nn\n")
            res_comp = self.mod.prompt_yes_no_box(
                "SESSION COMPLETED",
                ["Session: s54", "Completed: 2026-11-19T20:00:00Z"],
                "Reopen completed session s54?",
                default_yes=False,
                tty_streams=(tw_comp, tr_comp),
                label="s54",
                sdir=sdir,
            )
            self.assertFalse(res_comp)
            comp_out = tw_comp.getvalue()
            self.assertIn("-> Reopen completed session s54? [y/N/i(nfo)]:", comp_out)
            self.assertIn("● SESSION COMPLETED", comp_out)
            self.assertRegex(comp_out, r"Completed:\s+2026-11-19T20:00:00Z")
            self.assertRegex(comp_out, r"Completed-Note:\s+done")
        finally:
            if old_base is None:
                os.environ.pop("RUN_BLOCK_DIR", None)
            else:
                os.environ["RUN_BLOCK_DIR"] = old_base

    def test_borderless_info_home_shortened_title_prompt_and_tab_cursor(self):
        # 1. read_clipboard_key supports p/P in raw TTY and p/prompt in line mode
        for line_in in ("p\n", "P\n", "prompt\n", "PROMPT\n"):
            with self.subTest(line_in=line_in):
                self.assertEqual(self.mod.read_clipboard_key(io.StringIO(line_in)), "prompt")

        # 2. Home-shortened title bar (~path) and (edited) suffix in borderless _build_info_screen
        home_dir = Path.home()
        fake_in_home = home_dir / ".local/state/run-block/s77/0"
        self.assertEqual(self.mod._shorten_home_path(fake_in_home), "~/.local/state/run-block/s77/0")

        real_home = self.tmp / "private_var_home"
        sub_in_home = real_home / "work" / "proj"
        sub_in_home.mkdir(parents=True)
        symlink_home = self.tmp / "var_home"
        symlink_home.symlink_to(real_home)
        with unittest.mock.patch.object(self.mod.Path, "home", return_value=symlink_home):
            self.assertEqual(self.mod._shorten_home_path(real_home), "~")
            self.assertEqual(self.mod._shorten_home_path(sub_in_home), "~/work/proj")
        with unittest.mock.patch.object(self.mod.Path, "home", return_value=real_home):
            self.assertEqual(self.mod._shorten_home_path(symlink_home), "~")
            self.assertEqual(self.mod._shorten_home_path(symlink_home / "work" / "proj"), "~/work/proj")
            with unittest.mock.patch.object(self.mod.os, "getcwd", return_value=str(sub_in_home)):
                self.assertEqual(self.mod._shorten_home_path("foo/bar"), "foo/bar")
                self.assertEqual(self.mod._shorten_home_path(Path("relative/file.txt")), "relative/file.txt")

        sdir = self.tmp / "s77"
        sdir.mkdir(parents=True)
        b0 = sdir / "0"
        nonce = "bnd77"
        stdin_text = (
            f"Bundle-Boundary: {nonce}\n"
            "Role: work\n\n"
            f'<!-- bundle:{nonce}:part {{"kind":"rule","id":"pkg:r1","chain":["pkg","sub"]}} -->\n'
            "Rule 1 line\n"
            f"<!-- bundle:{nonce}:end -->\n"
            f'<!-- bundle:{nonce}:part {{"kind":"rule","id":"pkg:r2","chain":["pkg","sub"]}} -->\n'
            "Rule 2 line\n"
            f"<!-- bundle:{nonce}:end -->\n"
            f'<!-- bundle:{nonce}:part {{"kind":"prompt","name":"Prompt"}} -->\n'
            "===== Prompt =====\nInitial prompt\n"
            f"<!-- bundle:{nonce}:end -->\n"
        )
        res = self.mod.format_start_bundle("s77", stdin_body=stdin_text, work_dir=self.tmp, sandbox_mode="off")
        b0.write_text(str(res["full"]), encoding="utf-8")
        self.mod.write_session_meta(sdir, list(res["stdin_headers"]), bundle_plan=res["bundle_plan"])

        buf77 = io.StringIO()
        keys77 = iter(["back"])
        with unittest.mock.patch.object(self.mod.Path, "home", return_value=self.tmp), \
             unittest.mock.patch.object(self.mod, "_read_pager_key", side_effect=lambda *a, **k: next(keys77)), \
             unittest.mock.patch.object(self.mod, "_term_size", return_value=(100, 28)):
            title77, _, _ = self.mod._info_title_line(
                "START SESSION", "s77/0", sdir=sdir, out_path=b0, script_path=None,
                edit_target=b0, rc=None, edited=False,
            )
            self.mod._show_info_fullscreen(
                title_kind="START SESSION", label="s77/0", tty_r=io.StringIO(), tty_w=buf77,
                sdir=sdir, out_path=b0, edit_target=b0, edited=False, allow_copy=True,
            )
        plain_frame = self.mod.ANSI_RE.sub("", title77 + "\n" + buf77.getvalue())
        self.assertIn("START SESSION · s77/0 · ~/s77/0", plain_frame)
        self.assertNotIn("(edited)", plain_frame)
        self.assertIn("╭─ b(undle)", plain_frame)
        self.assertIn("╰─", plain_frame)
        self.assertIn("Session: s77", plain_frame)
        self.assertNotIn("Stats:", plain_frame)

        # 3. p(rompt) inside fullscreen i(nfo) appends prompt, creates 0.orig, refreshes bundle_plan and [total] (edited)
        class _KeepOpenStringIO(io.StringIO):
            def close(self) -> None:
                pass

        def stub_prompt_editor(p: Path, _r, _w) -> None:
            p.write_text("Appended from info screen\n", encoding="utf-8")

        tty_w = _KeepOpenStringIO()
        # p focuses Prompt and e appends a prompt; b focuses the parts table, down + Enter open part 2, i leaves
        keys = iter(["prompt", "edit", "hist_bundle", "down", "enter", "back", "back"])
        cb_paths: list[Path] = []

        def on_edit(p: Path) -> dict[str, object]:
            cb_paths.append(p)
            self.mod.refresh_bundle_meta(p)
            return {"edited": True}

        with unittest.mock.patch.object(self.mod, "open_script_in_editor", side_effect=stub_prompt_editor),              unittest.mock.patch.object(self.mod, "_read_pager_key", side_effect=lambda *a, **k: next(keys)),              unittest.mock.patch.object(self.mod, "_term_size", return_value=(100, 28)),              unittest.mock.patch.object(self.mod.Path, "home", return_value=self.tmp):
            info_res = self.mod._show_info_fullscreen(
                title_kind="START SESSION",
                label="s77/0",
                tty_r=io.StringIO(),
                tty_w=tty_w,
                sdir=sdir,
                out_path=b0,
                edit_target=b0,
                allow_copy=True,
                on_edit_callback=on_edit,
            )
        self.assertTrue(info_res["edited"])
        self.assertEqual(cb_paths, [b0])
        self.assertTrue((sdir / "0.orig").is_file())
        self.assertIn("Appended from info screen", b0.read_text(encoding="utf-8"))
        out_txt = self.mod.ANSI_RE.sub("", tty_w.getvalue())
        self.assertIn("[edited]", out_txt)
        self.assertIn("PART 2/5 · s77/0", out_txt)

        # 4. Sequential row numbers (1..7), dim number coloring even on heavy warn/accent rows,
        #    top-to-bottom Tab cursor across folder rows, BUNDLE folder viewer with delimiters,
        #    and boundary-preserving e(dit) inside i(nfo)
        tty_stream = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        tty_stream.isatty = lambda: True  # type: ignore[method-assign]
        saved_nc = os.environ.pop("NO_COLOR", None)
        try:
            with unittest.mock.patch.object(self.mod.sys, "stdout", tty_stream):
                plan_77 = self.mod.load_session_bundle_plan(sdir, b0)
                assert plan_77 is not None
                raw_tbl = self.mod.format_bundle_parts_lines(plan_77, max_width=100)
                col_tbl = self.mod._colorize_bundle_lines(raw_tbl)
        finally:
            if saved_nc is not None:
                os.environ["NO_COLOR"] = saved_nc
        # Header has no '#' and is bold-underlined (no reverse video); row 2 is heavy (>25%) but its row number '2 ' is colored with dim _KEY_COLOR
        self.assertNotIn("#", raw_tbl[0])
        self.assertIn(self.mod._TABLE_HEADER_STYLE, col_tbl[0])
        self.assertNotIn("\x1b[7m", col_tbl[0])
        row2_col = next(ln for ln in col_tbl if "vitalio/run-block:run" in ln)
        self.assertIn(f"{self.mod._KEY_COLOR}2 {self.mod._ANSI_RESET}{self.mod._WARN_COLOR}", row2_col)

        # Verify top-to-bottom selectable rows 1..7 and folder viewer on row 3 (pkg (2)) and row 4 (sub (2))
        b0_raw = sdir / "0.raw"
        b0_raw.write_text(str(res["raw_full"]), encoding="utf-8")
        b0.write_text(str(res["full"]), encoding="utf-8")
        (sdir / "0.orig").unlink(missing_ok=True)
        self.mod.write_session_meta(sdir, list(res["stdin_headers"]), bundle_plan=res["bundle_plan"])

        seen_editor_texts: list[str] = []

        def stub_raw_editor(p: Path, _r, _w) -> None:
            txt = p.read_text(encoding="utf-8")
            seen_editor_texts.append(txt)
            p.write_text(txt.replace("Rule 1 line", "Rule 1 edited keeping boundary"), encoding="utf-8")

        tty_w_folder = _KeepOpenStringIO()
        # b -> parts table at row 1, down -> row 2, down -> row 3 (pkg (2) folder), Enter -> open BUNDLE 3/7,
        # next_part -> row 4 (sub (2) folder, BUNDLE 4/7), next_part -> row 5 (PART 3/5 pkg:r1),
        # edit -> edits raw boundary-marked bundle, back -> exit info
        keys_folder = iter(["hist_bundle", "down", "down", "enter", "next_part", "next_part", "edit", "back"])
        with unittest.mock.patch.object(self.mod, "open_script_in_editor", side_effect=stub_raw_editor), \
             unittest.mock.patch.object(self.mod, "_read_pager_key", side_effect=lambda *a, **k: next(keys_folder)), \
             unittest.mock.patch.object(self.mod, "_term_size", return_value=(100, 28)):
            res_folder = self.mod._show_info_fullscreen(
                title_kind="START SESSION",
                label="s77/0",
                tty_r=io.StringIO(),
                tty_w=tty_w_folder,
                sdir=sdir,
                out_path=b0,
                edit_target=b0,
                allow_copy=True,
                on_edit_callback=on_edit,
            )
        self.assertTrue(res_folder["edited"])
        folder_out = self.mod.ANSI_RE.sub("", tty_w_folder.getvalue())
        self.assertIn("BUNDLE 3/7 · s77/0", folder_out)
        self.assertIn("Source: pkg (2) (bundle)", folder_out)
        self.assertIn("===== [part 3/5] [rule] pkg:r1 (lines ", folder_out)
        self.assertIn("===== [part 4/5] [rule] pkg:r2 (lines ", folder_out)
        self.assertIn("BUNDLE 4/7 · s77/0", folder_out)
        self.assertIn("PART 3/5 · s77/0", folder_out)
        # Editor saw the raw boundary markers, while saved b0 and 0.orig are clean without markers
        self.assertEqual(len(seen_editor_texts), 1)
        self.assertIn(f"<!-- bundle:{nonce}:part", seen_editor_texts[0])
        after_b0 = b0.read_text(encoding="utf-8")
        self.assertNotIn(f"bundle:{nonce}", after_b0)
        self.assertIn("Rule 1 edited keeping boundary", after_b0)
        self.assertNotIn(f"bundle:{nonce}", (sdir / "0.orig").read_text(encoding="utf-8"))
        after_plan = self.mod.load_session_bundle_plan(sdir, b0)
        assert after_plan is not None
        self.assertEqual(after_plan["protocol"], "boundary")
        self.assertEqual(after_plan["part_count"], 5)

    def test_fullscreen_operation_table(self):
        ops = [
            {"step": 1, "tag": "read", "desc": "cat a", "duration_ms": 200, "lines": 1, "chars": 10,
             "gpt": 3, "claude": 3, "share_pct": 20.0},
            {"step": 2, "tag": "exec", "desc": "make", "duration_ms": 800, "lines": 9, "chars": 40000,
             "gpt": 10000, "claude": 11500, "share_pct": 80.0},
        ]
        total = {"lines": 10, "chars": 50000, "gpt": 12500, "claude": 14400, "duration_ms": 1000}
        lines = self.mod.format_operation_table_lines(ops, total, max_width=100, failed_step=2)
        plain = [self.mod.ANSI_RE.sub("", ln) for ln in lines]
        self.assertRegex(plain[0], r"%\s+CHARS\s+~TOKENS\s+TIME\s+KIND\s+SOURCE$")
        self.assertEqual(len(plain), 3)
        self.assertNotIn("[total]", "\n".join(plain))
        self.assertNotRegex("\n".join(plain[1:]), r"\s~\d")
        self.assertRegex(plain[1], r"20\.0%\s+\S+\s+3\s+200ms\s+\[read\]\s+cat a$")
        self.assertTrue(any("make (failed)" in ln and "800ms" in ln for ln in plain))
        self.assertEqual(self.mod.bundle_row_heavy_level(plain[2]), "warn")
        self.assertEqual(self.mod.bundle_row_heavy_level(plain[1]), "accent")


    def test_start_step_and_info_render_model_reasoning(self):
        sdir = self.mod.start_session("s1")
        step_dir = sdir / "1"
        step_dir.mkdir(parents=True, exist_ok=True)
        script_path = step_dir / "block.sh"
        script_path.write_text("git status -sb\npython3 -m unittest\n", encoding="utf-8")
        reasoning_text = (
            "I will check the repository status and run the unit test suite to verify the changes."
        )
        (step_dir / "plan.md").write_text(reasoning_text + "\n", encoding="utf-8")
        summary = self.mod.summarize_script_actions(script_path.read_text(encoding="utf-8"))
        summary["reasoning"] = reasoning_text

        with unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((88, 28))):
            box, _, _ = self.mod.format_safety_box(
                "s1/1",
                [],
                default_yes=True,
                summary=summary,
                script_path=script_path,
            )
        self.assertEqual(box.count("Reasoning ("), 1)
        self.assertIn("I will check the repository status", box)
        self.assertLess(box.index("Reasoning ("), box.index("Script ("))
        self.assertEqual(box.count("Operations:"), 0)

        sections = self.mod.build_step_sections(
            kind="START STEP", label="s1/1", cols=100, sdir=sdir, out_path=None, script_path=script_path,
            rc=None, duration_s=None, op_timings=None, failed_step=None, summary=summary, findings=None,
            note="", sandbox_mode=None, extra_lines=None, edited=None,
        )
        self.assertEqual(
            [s["name"] for s in sections], ["Session Headers", "Step Headers", "Reasoning", "Script", "Output", "Input Log", "Output Log", "Prompt"]
        )
        reasoning_lines = next(s for s in sections if s["name"] == "Reasoning")["lines"]
        self.assertIn(reasoning_text, " ".join(str(ln).strip() for ln in reasoning_lines))

    def test_step_cards_cap_width_and_render_phase_sections(self):
        sdir = self.mod.start_session("s1")
        step_dir = sdir / "1"
        step_dir.mkdir(parents=True, exist_ok=True)
        script_path = step_dir / "block.sh"
        script_path.write_text("cat " + "/".join(["segment"] * 40) + "/file.txt\n", encoding="utf-8")
        summary = self.mod.summarize_script_actions(script_path.read_text(encoding="utf-8"))
        out_path = step_dir / "out"
        body = "\n".join(f"line{i}" for i in range(1, 11))
        out_path.write_text(f"[s1/1] START\n{body}\n[s1/1] END (1s)\n", encoding="utf-8")
        (step_dir / self.mod.STEP_PROMPT_FILE).write_text("please also check docs\n", encoding="utf-8")
        with unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((160, 40))):
            start_box, _, _ = self.mod.format_safety_box(
                "s1/1", [], default_yes=True, summary=summary, script_path=script_path, reasoning="Check output."
            )
            end_box, _, _ = self.mod.format_clipboard_box("s1/1", out_path, rc=0, sdir=sdir)
        for name, box in (("start", start_box), ("end", end_box)):
            with self.subTest(card=name):
                widths = [self.mod.display_width(ln) for ln in box.splitlines()]
                self.assertLessEqual(max(widths), self.mod.MAX_CARD_COLS)
                self.assertEqual(box.count("│ Stats: "), 1)
                self.assertEqual(box.count("Session:"), 0)

        start_rows = start_box.splitlines()
        order = [
            next(i for i, ln in enumerate(start_rows) if ln.startswith(prefix))
            for prefix in ("│ Stats: ", "│ Reasoning (", "│ Script (")
        ]
        self.assertEqual(order, sorted(order))
        op_rows = [ln for ln in start_rows if "segment/segment" in ln]
        self.assertLessEqual(len(op_rows), 2)
        self.assertTrue(op_rows[-1].endswith("…"))

        end_rows = end_box.splitlines()
        self.assertLess(
            next(i for i, ln in enumerate(end_rows) if ln.startswith("│ Output (")),
            next(i for i, ln in enumerate(end_rows) if ln.startswith("│ Prompt (")),
        )
        self.assertIn("│   (no detected operations)", end_rows)
        self.assertNotIn("│   line10", end_rows)
        self.assertNotIn("│   line1", end_rows)
        self.assertIn("│   please also check docs", end_rows)
        self.assertEqual(end_box.count("[s1/1] START"), 0)

        empty_out = step_dir / "empty_out"
        empty_out.write_text("", encoding="utf-8")
        with unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((60, 24))):
            narrow_end, _, _ = self.mod.format_clipboard_box("s1/1", empty_out, rc=0, sdir=sdir)
        self.assertIn("│ Output:", narrow_end.splitlines())
        self.assertIn("│   (empty)", narrow_end.splitlines())


class TestStepCardSections(RunBlockTestCase):
    def _no_color(self):
        return unittest.mock.patch.object(self.mod, "_use_color", return_value=False)

    def test_start_step_reasoning_renders_markdown(self):
        sdir = self.mod.start_session("s1")
        step_dir = sdir / "1"
        step_dir.mkdir(parents=True, exist_ok=True)
        script_path = step_dir / "block.sh"
        script_path.write_text("echo hi\n", encoding="utf-8")
        summary = self.mod.summarize_script_actions("echo hi\n")
        reasoning = "- Run **tests** in `tests/`\n  - nested_item stays"
        with self._no_color(), unittest.mock.patch.object(self.mod, "_supports_utf8", return_value=True):
            box, _, _ = self.mod.format_safety_box(
                "s1/1", [], default_yes=True, summary=summary, script_path=script_path,
                reasoning=reasoning, term_cols=88, term_rows=40,
            )
        rows = box.splitlines()
        self.assertIn("│   • Run tests in `tests/`", rows)
        self.assertIn("│     • nested_item stays", rows)
        self.assertEqual(box.count("**"), 0)

    def test_reasoning_lines_style_markdown_only_with_color(self):
        text = "**Plan:** run `make` via [docs](https://e.x)"
        self.assertEqual(
            self.mod._format_reasoning_lines(text, 60),
            ["Reasoning:", "  Plan: run `make` via docs (https://e.x)"],
        )
        with unittest.mock.patch.object(self.mod, "_use_color", return_value=True):
            styled = self.mod._format_reasoning_lines(text, 60)
        self.assertEqual(styled[1].count(f"{self.mod._MD_BOLD_STYLE}Plan:"), 1)
        self.assertEqual(self.mod.ANSI_RE.sub("", styled[1]), "  Plan: run make via docs (https://e.x)")

    def test_stats_value_renders_in_normal_color(self):
        with unittest.mock.patch.object(self.mod, "_use_color", return_value=True):
            stats_line = self.mod._colorize_kv_line("Stats: 3 lines · 54 chars")
            out_line = self.mod._colorize_kv_line("Output: /tmp/out")
        key_col, reset = self.mod._KEY_COLOR, self.mod._ANSI_RESET
        self.assertEqual(stats_line, f"{key_col}Stats:{reset} 3 lines · 54 chars")
        self.assertTrue(out_line.endswith(f"/tmp/out{reset}"))

    def test_end_step_stats_line_bold_only_when_output_exceeds_threshold(self):
        self.assertEqual(self.mod.LARGE_OUTPUT_WARN_BYTES, 100_000)
        sdir = self.tmp / "s_bold"
        step_dir = sdir / "1"
        step_dir.mkdir(parents=True)
        out = step_dir / "out"
        self.mod.write_step_meta(step_dir, duration_ms=1500, exit_code=0)
        tty_stream = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        tty_stream.isatty = lambda: True  # type: ignore[method-assign]
        key_col, reset = self.mod._KEY_COLOR, self.mod._ANSI_RESET

        # 1. Output <= 100_000 (exact boundary 100_000): Stats: key is dim, value is normal (not bold)
        out.write_bytes(b"x" * self.mod.LARGE_OUTPUT_WARN_BYTES)
        saved_nc = os.environ.pop("NO_COLOR", None)
        try:
            with unittest.mock.patch.object(self.mod.sys, "stdout", tty_stream):
                clip_le, _, _ = self.mod.format_clipboard_box(
                    "s_bold/1", out, rc=0, sdir=sdir, term_cols=80, term_rows=24
                )
                body_le = self.mod.build_box_body_lines(
                    out, rc=0, label="s_bold/1", sdir=sdir, title_kind="END STEP", max_width=68
                )
                info_le = self.mod.format_info_box("END STEP", body_le)
            for name, card in (("clipboard_le", clip_le), ("info_le", info_le)):
                with self.subTest(case=name):
                    self.assertIn(f"{key_col}Stats:{reset}", card)
                    self.assertNotIn("\x1b[1mStats:", card)

            # 2. Output > 100_000 (100_001 bytes): entire Stats: row (key + value) is bold in wide cards
            out.write_bytes(b"x" * (self.mod.LARGE_OUTPUT_WARN_BYTES + 1))
            with unittest.mock.patch.object(self.mod.sys, "stdout", tty_stream):
                clip_gt, _, _ = self.mod.format_clipboard_box(
                    "s_bold/1", out, rc=0, sdir=sdir, term_cols=80, term_rows=24
                )
                body_gt = self.mod.build_box_body_lines(
                    out, rc=0, label="s_bold/1", sdir=sdir, title_kind="END STEP", max_width=68
                )
                info_gt = self.mod.format_info_box("END STEP", body_gt)
            for name, card in (("clipboard_gt", clip_gt), ("info_gt", info_gt)):
                with self.subTest(case=name):
                    stats_rows = [
                        ln for ln in card.splitlines()
                        if "Stats:" in self.mod.ANSI_RE.sub("", ln)
                    ]
                    self.assertEqual(len(stats_rows), 1)
                    self.assertRegex(
                        stats_rows[0],
                        r"\x1b\[1mStats:\s+100\.0k chars · ~25\.0k–28\.6k tokens · 1\.5s\x1b\[0m$",
                    )
                    self.assertNotIn(f"{key_col}Stats:{reset}", card)

            # 3. Wrapped Stats: row on narrow terminal carries bold across continuation lines
            with (
                unittest.mock.patch.object(self.mod.sys, "stdout", tty_stream),
                unittest.mock.patch.object(
                    self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((40, 24))
                ),
            ):
                clip_wrap, _, _ = self.mod.format_clipboard_box(
                    "s_bold/1", out, rc=0, sdir=sdir, term_cols=40, term_rows=24
                )
                info_wrap_from_wide = self.mod.format_info_box("END STEP", body_gt)
                body_narrow = self.mod.build_box_body_lines(
                    out, rc=0, label="s_bold/1", sdir=sdir, title_kind="END STEP", max_width=38
                )
                info_wrap_from_narrow = self.mod.format_info_box("END STEP", body_narrow)
            for name, card in (
                ("clipboard_wrap", clip_wrap),
                ("info_wrap_from_wide", info_wrap_from_wide),
                ("info_wrap_from_narrow", info_wrap_from_narrow),
            ):
                with self.subTest(case=name):
                    rows = card.splitlines()
                    idx = next(
                        i for i, ln in enumerate(rows)
                        if self.mod.ANSI_RE.sub("", ln).startswith("│ Stats:")
                    )
                    self.assertRegex(rows[idx], r"\x1b\[1mStats:\s+100\.0k chars · ~25\.0k–28\.6k\x1b\[0m$")
                    self.assertRegex(rows[idx + 1], r"\s+\x1b\[1mtokens · 1\.5s\x1b\[0m$")
                    unwrapped = re.sub(
                        r"\x1b\[0m\n(?:\x1b\[[0-9;]*m)*[│|](?:\x1b\[0m)?\s{2,}\x1b\[1m",
                        " ",
                        "\n".join(rows[idx : idx + 2]),
                    )
                    self.assertRegex(
                        unwrapped,
                        r"\x1b\[1mStats:\s+100\.0k chars · ~25\.0k–28\.6k tokens · 1\.5s\x1b\[0m",
                    )

            # 4. NO_COLOR=1 disables all ANSI codes even when output > 100_000
            os.environ["NO_COLOR"] = "1"
            with unittest.mock.patch.object(self.mod.sys, "stdout", tty_stream):
                clip_nc, _, _ = self.mod.format_clipboard_box(
                    "s_bold/1", out, rc=0, sdir=sdir, term_cols=40, term_rows=24
                )
                body_nc = self.mod.build_box_body_lines(
                    out, rc=0, label="s_bold/1", sdir=sdir, title_kind="END STEP", max_width=38
                )
                info_nc = self.mod.format_info_box("END STEP", body_nc)
            for name, card in (("clipboard_nc", clip_nc), ("info_nc", info_nc)):
                with self.subTest(case=name):
                    self.assertNotIn("\x1b[", card)
                    self.assertIn("│ Stats:", card)
        finally:
            if saved_nc is None:
                os.environ.pop("NO_COLOR", None)
            else:
                os.environ["NO_COLOR"] = saved_nc

    def test_parts_header_row_avoids_inverse_video(self):
        hdr = "  #  %  CHARS  ~TOKENS  TIME  KIND  SOURCE"
        with unittest.mock.patch.object(self.mod, "_use_color", return_value=True):
            (styled,) = self.mod._colorize_bundle_lines([hdr])
        self.assertNotIn("\x1b[7m", styled)
        self.assertTrue(styled.startswith("  " + self.mod._TABLE_HEADER_STYLE))

    def test_start_step_script_heading_stats_only_with_reasoning(self):
        step_dir = self.tmp / "s1" / "1"
        step_dir.mkdir(parents=True)
        script = step_dir / "block.sh"
        script.write_text("echo hi\n", encoding="utf-8")
        summary = {"operations": [], "work_dir": str(self.tmp)}
        kw = {"summary": summary, "script_path": script, "term_cols": 100, "term_rows": 40}
        with self._no_color():
            plain, _, _ = self.mod.format_safety_box("s1/1", [], **kw)
            reasoned, _, _ = self.mod.format_safety_box("s1/1", [], reasoning="Check greeting.", **kw)
        self.assertNotIn("Script (", plain)
        self.assertEqual(reasoned.count("Script ("), 1)
        self.assertEqual(reasoned.count("Reasoning ("), 1)

    def test_end_step_output_renders_operation_breakdown(self):
        sdir = self.tmp / "s1"
        step_dir = sdir / "1"
        step_dir.mkdir(parents=True)
        out = step_dir / "out"
        out.write_text("[s1/1] START\nalpha_line\nbeta_line\n[s1/1] END (exit 1, 1.5s)\n", encoding="utf-8")
        self.mod.write_step_meta(
            step_dir,
            duration_ms=1500,
            exit_code=1,
            failed_step=2,
            operations=[
                {"step": 1, "tag": "exec", "duration_ms": 1200, "out_line_start": 2, "out_line_end": 3},
                {"step": 2, "tag": "python", "duration_ms": 300},
            ],
        )

        def card() -> list[str]:
            with self._no_color():
                return self.mod.build_box_body_lines(
                    out, rc=1, label="s1/1", sdir=sdir, title_kind="END STEP", max_width=98
                )

        lines = card()
        self.assertIn("Output:", lines)
        self.assertEqual(len([ln for ln in lines if re.search(r"1\.\s+\[exec\]\s+\d+ chars? · ", ln)]), 1)
        failed = [ln for ln in lines if re.search(r"2\.\s+\[python\]\s+\(no output\) · .*\(failed\)$", ln)]
        self.assertEqual(len(failed), 1)
        body = [ln for ln in lines if not ln.startswith("Error:")]
        self.assertFalse(any("alpha_line" in ln for ln in body))

        (step_dir / "prompt.md").write_text("Continue please.\n", encoding="utf-8")
        with_prompt = card()
        self.assertEqual(len([ln for ln in with_prompt if ln.startswith("Output (")]), 1)
        self.assertEqual(len([ln for ln in with_prompt if ln.startswith("Prompt (")]), 1)

    def test_end_step_output_without_operations_shows_summary_line(self):
        sdir = self.tmp / "s2"
        step_dir = sdir / "1"
        step_dir.mkdir(parents=True)
        out = step_dir / "out"
        out.write_text("[s2/1] START\nplain\n[s2/1] END (0.1s)\n", encoding="utf-8")
        self.mod.write_step_meta(step_dir, duration_ms=100, exit_code=0)
        with self._no_color():
            lines = self.mod.build_box_body_lines(out, rc=0, label="s2/1", sdir=sdir, title_kind="END STEP", max_width=98)
        self.assertIn("  (no detected operations)", lines)
        self.assertFalse(any("plain" in ln for ln in lines))


class TestInfoSessionHeaders(RunBlockTestCase):
    def test_fullscreen_info_renders_all_session_headers_and_mounts(self):
        P = self.mod.Path
        with self.mod.tempfile.TemporaryDirectory() as td:
            root = P(td).resolve()
            wdir = root / "proj"
            mnt = root / "tickets"
            wdir.mkdir()
            mnt.mkdir()
            sdir = P(self.tmp) / "s1"
            sdir.mkdir()
            (sdir / "0").write_text(
                f"Session: s1\nNext-Block: s1/1\nWorkdir: {wdir}\nSandbox: strict\n"
                "Date: 2026-12-01 18:48 UTC\nComponent: ui\n\nbody\n",
                encoding="utf-8",
            )
            self.mod.write_session_meta(
                sdir, [("Bundle-Name", "demo"), ("Bundle-Mount", str(mnt)), ("Component", "ui")]
            )
            lines = self.mod._format_info_header_lines(sdir=sdir, sandbox_mode="strict")
        self.assertIn("Component: ui", lines)
        self.assertIn("Bundle-Name: demo", lines)
        self.assertIn(f"Bundle-Mount: {mnt}", lines)
        self.assertIn("Sandbox: strict (rw: Workdir, +1 mount, /tmp; secrets: hidden; net: on)", lines)
        self.assertEqual(sum(1 for ln in lines if ln.startswith("Workdir:")), 1)

    def test_start_step_dialogue_decision_and_pasted_reply_queue(self):
        sdir = self.mod.start_session("s1")
        block = sdir / "1" / "block.sh"
        block.parent.mkdir(parents=True)
        block.write_text("echo hi\n", encoding="utf-8")
        summary = self.mod.summarize_script_actions("echo hi\n")
        fake_stdout = io.StringIO()
        fake_stdout.isatty = lambda: True  # type: ignore[method-assign]

        def confirm(tty_input, result, **kw):
            with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
                 unittest.mock.patch.object(self.mod, "open_tty", return_value=(io.StringIO(), io.StringIO(tty_input))), \
                 unittest.mock.patch.object(self.mod, "_show_info_fullscreen", return_value=result) as mock_info, \
                 unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((100, 30))), \
                 unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
                decision = self.mod.confirm_execution("s1/1", "echo hi\n", summary=summary, script_path=block, **kw)
            return decision, mock_info

        # 1. i opens the START STEP dialogue; its decision is applied like the card key
        decision, mock_info = confirm("i\n", {"action": "decision", "decision": "yes"})
        self.assertEqual(decision, (True, ""))
        kw = mock_info.call_args[1]
        self.assertEqual((kw["dialogue"], kw["conflict"], kw["choice"]), ("start", None, None))
        self.assertEqual(confirm("i\n", {"action": "decision", "decision": "no"})[0], (False, "USER_ABORTED"))
        conflict = {"reason": "s1/1 already exists", "append_label": "s1/2", "allow_overwrite": True, "copy_path": None}
        decision, mock_info = confirm("i\n", {"action": "decision", "decision": "append"}, conflict=conflict)
        self.assertEqual(decision, (True, "append"))
        self.assertIsNone(mock_info.call_args[1]["choice"])

        # 2. A taken paste opens the next START STEP directly in the dialogue exactly once
        self.assertEqual(self.mod.apply_dialogue_exit({"action": "paste", "session": "s1", "reply": "R"}),
                         "✓ Pasted the next s1 block from clipboard.")
        self.assertEqual(self.mod.take_pasted_reply(), ("s1", "R"))
        self.assertIsNone(self.mod.take_pasted_reply())
        decision, mock_info = confirm("", {"action": "decision", "decision": "yes"})
        self.assertEqual(decision, (True, ""))
        mock_info.assert_called_once()
        decision, mock_info = confirm("", {"action": "decision", "decision": "no"})
        self.assertEqual(decision, (True, ""))
        mock_info.assert_not_called()

        # 3. main() runs queued pastes after the dispatched step, in order, without recursion
        calls = []

        def fake_dispatch(*_a, **_k):
            self.mod.queue_pasted_reply("s1", "R1")
            return 0

        def fake_reply(session, reply_text=None, **kw):
            calls.append((session, reply_text))
            if reply_text == "R1":
                self.mod.queue_pasted_reply("s1", "R2")
            return 5

        with unittest.mock.patch.object(self.mod, "_dispatch_cli", side_effect=fake_dispatch), \
             unittest.mock.patch.object(self.mod, "cmd_run_reply", side_effect=fake_reply):
            self.assertEqual(self.mod.main(["s1/1"]), 5)
        self.assertEqual(calls, [("s1", "R1"), ("s1", "R2")])
        self.assertFalse(self.mod._consume_open_info())


class TestConfirmExecutionInPlace(RunBlockTestCase):
    """confirm_execution forwards the in-place executor and reports a run finished in fullscreen."""

    def test_confirm_execution_reports_in_place_run_from_fullscreen(self):
        sdir = self.mod.start_session("s1")
        step_dir = sdir / "1"
        step_dir.mkdir(parents=True)
        script = step_dir / "block.sh"
        script.write_text("echo hi\n", encoding="utf-8")

        class _KeepOpenStringIO(io.StringIO):
            def close(self) -> None:
                pass

        tty_w = _KeepOpenStringIO()
        fake_stdout = io.StringIO()
        fake_stdout.isatty = lambda: True  # type: ignore[method-assign]
        executor = object()
        seen = {}

        def fake_fullscreen(**kwargs):
            seen.update(kwargs)
            return {"action": "back", "edited": False, "reopen": {"rc": 0}}

        with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
             unittest.mock.patch.object(self.mod, "open_tty", return_value=(tty_w, io.StringIO(""))), \
             unittest.mock.patch.object(self.mod, "_consume_open_info", return_value=True), \
             unittest.mock.patch.object(self.mod, "_show_info_fullscreen", side_effect=fake_fullscreen), \
             unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((100, 24))), \
             unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
            approved, _ = self.mod.confirm_execution("s1/1", "echo hi\n", script_path=script, executor=executor)
        self.assertTrue(approved)
        self.assertIs(seen["executor"], executor)
        self.assertEqual(tty_w.getvalue().count("Executed s1/1 in place (exit 0)."), 1)


class TestTerminalTextColors(RunBlockTestCase):
    def test_clean_terminal_text_keeps_only_sgr_on_request(self):
        raw = "\x1b[?25l\x1b[31mred\x1b[0m\x1b[K\nwait\rdone\r\n"
        self.assertEqual(self.mod.clean_terminal_text(raw), "red\ndone\n")
        self.assertEqual(self.mod.clean_terminal_text(raw, keep_sgr=True), "\x1b[31mred\x1b[0m\ndone\n")

    def test_carry_sgr_lines_reopens_and_resets_styles(self):
        reset = "\x1b[0m"
        lines = ["\x1b[1;31mstart", "middle", "end\x1b[0m", "plain", "\x1b[0;32mgo\x1b[m", "after"]
        self.assertEqual(self.mod.carry_sgr_lines(lines), [
            "\x1b[1;31mstart" + reset,
            "\x1b[1;31mmiddle" + reset,
            "\x1b[1;31mend\x1b[0m" + reset,
            "plain",
            "\x1b[0;32mgo\x1b[m" + reset,
            "after",
        ])
        self.assertEqual(self.mod.carry_sgr_lines([]), [])

    def test_fresh_out_ansi_text_ignores_stale_or_missing_copy(self):
        step = self.tmp / "s1" / "1"
        step.mkdir(parents=True)
        out = step / "out"
        out.write_text("[s1/1] START\nred\n[s1/1] END (1ms)\n", encoding="utf-8")
        ansi = step / self.mod.STEP_OUT_ANSI_FILE
        ansi.write_text("[s1/1] START\n\x1b[31mred\x1b[0m\n[s1/1] END (1ms)\n", encoding="utf-8")
        st = out.stat()
        os.utime(ansi, ns=(st.st_atime_ns, st.st_mtime_ns))
        self.assertIn("\x1b[31mred\x1b[0m", self.mod.fresh_out_ansi_text(out))
        os.utime(ansi, ns=(st.st_atime_ns, st.st_mtime_ns - 10**9))
        self.assertIsNone(self.mod.fresh_out_ansi_text(out))
        ansi.unlink()
        self.assertIsNone(self.mod.fresh_out_ansi_text(out))

    def test_inline_card_header_block_aligns_extra_rows_and_spans_card_width(self):
        sdir = self.mod.start_session("s1")
        long_err = "Error: " + "boom " * 40
        with unittest.mock.patch.object(self.mod, "_use_color", return_value=False):
            lines = self.mod.format_session_header_lines(
                label="s1", sdir=sdir, max_width=60, extra=["Stats: 1.0 KB · ~250", long_err]
            )
            box, width, _ = self.mod._render_block("END SESSION", lines, term_cols=120, term_rows=40)
            narrow, narrow_w, _ = self.mod._render_block("END SESSION", lines, term_cols=40, term_rows=40)
        self.assertEqual(lines[0].startswith("Step:"), True)
        value_cols = {ln.index(ln.split(":", 1)[1].strip()) for ln in lines if ln[:1].isalpha()}
        self.assertEqual(len(value_cols), 1)
        err_rows = lines[next(i for i, ln in enumerate(lines) if ln.startswith("Error:")):]
        self.assertEqual(len(err_rows), 2)
        self.assertTrue(err_rows[1].startswith(" " * next(iter(value_cols))))
        self.assertLessEqual(max(self.mod.display_width(ln) for ln in lines), 60)
        self.assertEqual((width, narrow_w), (self.mod.RULE_COLS, 40))
        rules = [ln for ln in box.splitlines() if ln.startswith(("╭", "╰"))]
        self.assertEqual([self.mod.display_width(ln) for ln in rules], [self.mod.RULE_COLS] * 2)
        self.assertEqual(narrow.splitlines()[0].count("END SESSION"), 1)

    def test_inline_card_open_right_borders_and_width_caps(self):
        self.assertEqual((self.mod.MAX_CARD_COLS, self.mod.RULE_COLS), (70, 48))
        body = ["Title: " + "word " * 60]
        with unittest.mock.patch.object(self.mod, "_use_color", return_value=False):
            for cols in (30, 48, 70, 120):
                with self.subTest(cols=cols):
                    box, width, _ = self.mod._render_block(
                        "START STEP", body, prompt_line="-> Go? [Y/n]:", term_cols=cols, term_rows=40
                    )
                    rows = box.splitlines()
                    self.assertEqual(width, min(cols, self.mod.RULE_COLS))
                    self.assertEqual(self.mod.display_width(rows[0]), width)
                    self.assertEqual(rows[-1], "╰" + "─" * (width - 1))
                    widest = max(self.mod.display_width(ln) for ln in rows)
                    self.assertLessEqual(widest, min(cols, self.mod.MAX_CARD_COLS))
                    for ln in rows[1:-1]:
                        self.assertTrue(ln.startswith("│"), msg=ln)
                        self.assertFalse(ln.endswith("│") and len(ln) > 1, msg=ln)
                    self.assertFalse(any(ch in box for ch in "╮╯┐┘"))

    def test_inline_card_closing_status_wraps_within_card_width_before_bottom_rule(self):
        class _KeepOpenStringIO(io.StringIO):
            def close(self) -> None:
                pass

        def _simulate_terminal_rows(raw: str, cols: int) -> list[str]:
            grid: list[list[str]] = [[]]
            row = 0
            col = 0
            pos = 0
            n = len(raw)
            while pos < n:
                if raw.startswith("\033[K", pos):
                    del grid[row][col:]
                    pos += 3
                    continue
                m_up = re.match(r"^\033\[(\d+)A", raw[pos:])
                if m_up:
                    row = max(0, row - int(m_up.group(1)))
                    pos += m_up.end()
                    continue
                m_right = re.match(r"^\033\[(\d+)C", raw[pos:])
                if m_right:
                    target = col + int(m_right.group(1))
                    while len(grid[row]) < target:
                        grid[row].append(" ")
                    col = target
                    pos += m_right.end()
                    continue
                m_ansi = self.mod.ANSI_RE.match(raw, pos)
                if m_ansi:
                    pos = m_ansi.end()
                    continue
                ch = raw[pos]
                pos += 1
                if ch == "\r":
                    col = 0
                    continue
                if ch == "\n":
                    row += 1
                    while len(grid) <= row:
                        grid.append([])
                    col = 0
                    continue
                if col >= cols:
                    row += 1
                    while len(grid) <= row:
                        grid.append([])
                    col = 0
                while len(grid[row]) <= col:
                    grid[row].append(" ")
                grid[row][col] = ch
                col += 1
            lines = ["".join(r).rstrip() for r in grid]
            while lines and not lines[0]:
                lines.pop(0)
            while lines and not lines[-1]:
                lines.pop()
            return lines

        def _assert_wrapped_close(raw: str, cols: int, expected_status: str) -> None:
            card_w = self.mod.card_cols(cols)
            max_content_w = max(1, card_w - 2)
            rule_w = self.mod.rule_cols(cols)
            expected_bottom = "╰" + "─" * (rule_w - 1)
            screen_rows = _simulate_terminal_rows(raw, cols)
            bottom_rows = [ln for ln in screen_rows if "╰" in ln or ln.startswith("───")]
            self.assertEqual(bottom_rows, [expected_bottom], msg="\n".join(screen_rows))
            self.assertEqual(screen_rows[-1], expected_bottom)
            close_chunk = raw.rsplit("\033[1A", 1)[-1]
            close_chunk = re.sub(r"^\033\[\d+C", "", close_chunk)
            close_lines = [
                self.mod.ANSI_RE.sub("", seg.replace("\r\033[K", ""))
                for seg in close_chunk.splitlines()
                if seg
            ]
            self.assertGreater(len(close_lines), 2, msg=repr(close_lines))
            self.assertEqual(close_lines[-1], expected_bottom)
            status_rows = close_lines[:-1]
            for srow in status_rows:
                self.assertTrue(srow.startswith("│ "), msg=repr(srow))
                self.assertLessEqual(self.mod.display_width(srow), card_w, msg=repr(srow))
                self.assertLessEqual(self.mod.display_width(srow[2:]), max_content_w, msg=repr(srow))
            expected_wrapped = self.mod._wrap_box_line(expected_status, max_content_w)
            self.assertEqual([srow[2:] for srow in status_rows], expected_wrapped)

        deep_dir = self.tmp / ("deep_workspace_segment_" * 3) / "s1" / "1"
        deep_dir.mkdir(parents=True, exist_ok=True)
        out_path = deep_dir / "out"
        out_path.write_text("[s1/1] START\nok\n[s1/1] END (1ms)\n", encoding="utf-8")
        prompt_path = deep_dir / "prompt.md"
        prompt_path.write_text("follow-up note\n", encoding="utf-8")
        script_path = deep_dir / "block.sh"
        script_path.write_text("echo ok\n", encoding="utf-8")

        fake_stdout = io.StringIO()
        fake_stdout.isatty = lambda: True  # type: ignore[method-assign]

        for cols in (44, 52, 100):
            with self.subTest(card="offer_clipboard_copy_ok", cols=cols):
                tty_w = _KeepOpenStringIO()
                with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
                     unittest.mock.patch.object(self.mod, "clipboard_mode", return_value="prompt"), \
                     unittest.mock.patch.object(self.mod, "clipboard_command", return_value=(["pbcopy"], f"pbcopy < {out_path}")), \
                     unittest.mock.patch.object(self.mod, "open_tty", return_value=(tty_w, io.StringIO("y\n"))), \
                     unittest.mock.patch.object(self.mod, "copy_file_to_clipboard", return_value=True), \
                     unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((cols, 24))), \
                     unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
                    self.mod.offer_clipboard_copy("s1/1", out_path, rc=0)
                _assert_wrapped_close(
                    tty_w.getvalue(),
                    cols,
                    f"✓ Copied {out_path} + prompt.md to clipboard.",
                )

            with self.subTest(card="offer_clipboard_copy_fail", cols=cols):
                tty_w_fail = _KeepOpenStringIO()
                with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
                     unittest.mock.patch.object(self.mod, "clipboard_mode", return_value="prompt"), \
                     unittest.mock.patch.object(self.mod, "clipboard_command", return_value=(["pbcopy"], f"pbcopy < {out_path}")), \
                     unittest.mock.patch.object(self.mod, "open_tty", return_value=(tty_w_fail, io.StringIO("y\n"))), \
                     unittest.mock.patch.object(self.mod, "copy_file_to_clipboard", return_value=False), \
                     unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((cols, 24))), \
                     unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
                    self.mod.offer_clipboard_copy("s1/1", out_path, rc=0)
                _assert_wrapped_close(
                    tty_w_fail.getvalue(),
                    cols,
                    f"✗ Clipboard copy failed; run: pbcopy < {out_path}",
                )

            with self.subTest(card="confirm_execution", cols=cols):
                tty_w_ce = _KeepOpenStringIO()
                with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
                     unittest.mock.patch.object(self.mod, "open_tty", return_value=(tty_w_ce, io.StringIO("y\n"))), \
                     unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((cols, 24))), \
                     unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
                    approved, reason = self.mod.confirm_execution("s1/1", "echo ok\n", script_path=script_path)
                self.assertTrue(approved)
                self.assertEqual(reason, "")
                _assert_wrapped_close(
                    tty_w_ce.getvalue(),
                    cols,
                    f"✓ Running {script_path} ...",
                )

            with self.subTest(card="prompt_yes_no_box", cols=cols):
                tty_w_yn = _KeepOpenStringIO()
                long_yes = f"✓ Confirmed reopening session artifact at {out_path} for inspection."
                with unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((cols, 24))), \
                     unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
                    res = self.mod.prompt_yes_no_box(
                        "SESSION COMPLETED",
                        ["Session: s1"],
                        "Reopen?",
                        default_yes=True,
                        yes_status=long_yes,
                        tty_streams=(tty_w_yn, io.StringIO("y\n")),
                    )
                self.assertTrue(res)
                _assert_wrapped_close(tty_w_yn.getvalue(), cols, long_yes)


if __name__ == "__main__":
    unittest.main()
