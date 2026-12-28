#!/usr/bin/env python3
"""Inline TUI cards, ASCII fallback, colors, wrapping, step card sections, and terminal SGR helpers."""

import io
import os
import re
import unittest
import unittest.mock
from pathlib import Path

try:
    from tests.helpers import ROOT, RunBlockTestCase
except ImportError:
    from helpers import ROOT, RunBlockTestCase  # type: ignore[no-redef]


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
        self.assertEqual(c_off, len("│ -> Copy to clipboard? [Y/n] · p(rompt)/i(nfo):"))
        self.assertIn("╭─ END STEP ────", box)
        self.assertRegex(box, r"│ Step:\s+s2/1")
        self.assertIn("│ Workdir: ", box)
        self.assertNotIn("Sandbox:", box)
        self.assertNotIn("END STEP (", box)
        self.assertRegex(box, r"│ Stats:\s+6 chars · ~2 tokens")
        self.assertIn("│ Output:", box)
        self.assertIn("│   (no detected operations)", box)
        self.assertNotIn("│   hello", box)
        self.assertIn("│ -> Copy to clipboard? [Y/n] · p(rompt)/i(nfo):", box)
        lines = box.splitlines()
        self.assertEqual(len(lines), 10)
        self.assertEqual(len(lines[0]), self.mod.RULE_COLS)
        self.assertTrue(lines[0].startswith("╭─ END STEP ────"))
        self.assertEqual(lines[-2], "│ -> Copy to clipboard? [Y/n] · p(rompt)/i(nfo):")
        self.assertEqual(lines[-1], "╰" + "─" * (self.mod.RULE_COLS - 1))
        self.assertEqual(self.mod._clipboard_prompt_line("NOT RUN"), "-> Copy to clipboard? [Y/n] · p(rompt)/i(nfo):")
        self.assertEqual(
            self.mod._clipboard_prompt_line("NOT RUN", allow_repair=True),
            "-> Copy to clipboard? [Y/n] · p(rompt)/r(epair)/i(nfo):",
        )
        with unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((84, 24))):
            rep_box, _, rep_off = self.mod.format_clipboard_box(
                "s2/1_1", f, rc=2, stats=s, title_kind="NOT RUN", allow_repair=True
            )
        rep_prompt = "│ -> Copy to clipboard? [Y/n] · p(rompt)/r(epair)/i(nfo):"
        self.assertEqual(rep_box.splitlines()[-2], rep_prompt)
        self.assertEqual(rep_off, self.mod.display_width(rep_prompt))
        self.assertEqual(self.mod.resolve_clipboard_target(Path("/tmp/fallback.txt"), f"Bundle: {f}\n"), f)

        with unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((100, 24))):
            box_err, _, _ = self.mod.format_clipboard_box("s2/2", f, rc=2, stats=s)
        self.assertIn("╭─ END STEP ", box_err)
        self.assertRegex(box_err, r"│ Step:\s+s2/2")
        self.assertRegex(box_err, r"│ Exit:\s+2")
        self.assertIn("│ Output:", box_err)
        self.assertIn("│   (no detected operations)", box_err)
        self.assertRegex(box_err, r"│ Stats:\s+6 chars · ~2 tokens")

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
            self.assertIn("\x1b[33m╭─ ", colored_box)
            self.assertIn("\x1b[1;33mSTART STEP\x1b[0m", colored_box)
            self.assertIn("\x1b[2mStep:\x1b[0m s1/1", colored_box)
            self.assertIn("\x1b[2mWorkdir:\x1b[0m \x1b[1;92m/tmp/proj\x1b[0m", colored_box)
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
                self.assertIn("\x1b[32m╭─ \x1b[0m\x1b[1;32mEND STEP\x1b[0m", end_ok)
                self.assertIn("\x1b[32m│\x1b[0m", end_ok)
                self.assertIn("\x1b[32m╰", end_ok)

                end_err = self.mod.format_info_box("END STEP", ["Step: s1/1", "Exit: 2"])
                self.assertIn("\x1b[31m╭─ \x1b[0m\x1b[1;31mEND STEP\x1b[0m", end_err)
                self.assertIn("\x1b[31m│\x1b[0m", end_err)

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
                self.assertIn("\x1b[33m╭─ \x1b[0m\x1b[1;33mSTART STEP\x1b[0m", box_warn)
                unwrapped_warn = re.sub(
                    r"\x1b\[0m\n(?:\x1b\[[0-9;]*m)*[│|](?:\x1b\[0m)?\s+\x1b\[2m",
                    "",
                    box_warn,
                )
                self.assertIn(f"\x1b[2mWorkdir: {cwd_now}\x1b[0m", unwrapped_warn)
                self.assertNotIn("Sandbox:", box_warn)
                self.assertIn("  1. \x1b[1;36m[read]\x1b[0m    \x1b[36mcat README.md\x1b[0m", box_warn)
                self.assertNotIn("\x1b[2m[read]", box_warn)
                self.assertIn("2. \x1b[1;92m[git]\x1b[0m     \x1b[92mgit status -sb\x1b[0m", box_warn)
                self.assertIn("3. \x1b[1;33m[write]\x1b[0m   \x1b[33mrm -rf /tmp/f27_test\x1b[0m", box_warn)
                self.assertNotIn("\x1b[1;33mrm -rf", box_warn)
                self.assertIn("4. \x1b[1;32m[python]\x1b[0m  \x1b[32m3 lines\x1b[0m", box_warn)
                self.assertIn("\x1b[2m├─ \x1b[0m\x1b[1;33m[write]\x1b[0m   \x1b[33mb.txt\x1b[0m", box_warn)
                self.assertIn("\x1b[2m└─ \x1b[0m\x1b[1;36m[read]\x1b[0m    \x1b[36ma.txt\x1b[0m", box_warn)
                self.assertNotIn("\x1b[2m[read]", box_warn)

                # Long [read] rows render as a single sys-role line truncated with an ellipsis
                long_read = "cat " + "/".join(["segment"] * 12) + "/file.txt\n"
                sum_wrap = self.mod.summarize_script_actions(long_read, work_dir=Path(cwd_now))
                box_wrap, _, _ = self.mod.format_safety_box(
                    "s1/2b", [], default_yes=True, summary=sum_wrap
                )
                self.assertIn("  1. \x1b[1;36m[read]\x1b[0m  \x1b[36mcat ", box_wrap)
                self.assertIn("segmen", box_wrap)
                self.assertLessEqual(box_wrap.count("/file.txt"), 1)
                self.assertNotIn("\x1b[2m[read]", box_wrap)
                self.assertNotIn("\x1b[2m          ", box_wrap)
                self.assertIn("\x1b[1;33mSafety warnings (1):\x1b[0m", box_warn)
                self.assertIn("\x1b[1;33m[fs-destructive]\x1b[0m", box_warn)
                self.assertIn("\x1b[1;33m-> Execute this block? [y/n] · e(dit)/i(nfo):\x1b[0m", box_warn)
                self.assertNotIn("\x1b[1;31m-> Execute this block?", box_warn)

                # 3. PLAN with differing Workdir (highlighted) and no safety warnings (prompt uncolored),
                #    including wrapped >70-column Workdir paths (both differing and matching cwd)
                w_root = self._bounded_tmp_root(120 - len("Workdir: ") - 1 - len("other_workdir"))
                min_w_cols = len("Workdir: ") + len(str(w_root)) + 1 + len("other_workdir")
                pad_len = max(0, 96 - min_w_cols - 1)
                other_dir = (
                    w_root / ("long_segment_" * 8)[:pad_len] / "other_workdir"
                    if pad_len > 0
                    else w_root / "other_workdir"
                )
                other_dir.mkdir(parents=True)
                self.assertGreaterEqual(len(f"Workdir: {other_dir}"), 70)
                self.assertLessEqual(len(f"Workdir: {other_dir}"), 120)
                sum_clean = self.mod.summarize_script_actions("ls -la\n", work_dir=other_dir)
                box_clean, _, _ = self.mod.format_safety_box(
                    "s1/3", [], default_yes=True, summary=sum_clean
                )
                unwrapped_clean = re.sub(
                    r"\x1b\[0m\n(?:\x1b\[[0-9;]*m)*[│|](?:\x1b\[0m)?\s+\x1b\[1;92m",
                    "",
                    box_clean,
                )
                self.assertRegex(
                    unwrapped_clean,
                    r"\x1b\[2mWorkdir:\x1b\[0m\s+\x1b\[1;92m" + re.escape(str(other_dir)) + r"\x1b\[0m",
                )
                plain_clean = [self.mod.ANSI_RE.sub("", ln) for ln in box_clean.splitlines()]
                wc_idx = next(i for i, ln in enumerate(plain_clean) if ln.startswith("│ Workdir:"))
                self.assertTrue(plain_clean[wc_idx + 1].startswith("│          "))
                self.assertFalse(plain_clean[wc_idx + 1].endswith("…"))
                self.assertFalse(plain_clean[wc_idx + 2].startswith("│          "))
                pre_wrapped = [
                    "Step:      s1/0",
                    "Workdir:   /first/row",
                    "           /second/row",
                    "Component: Parser",
                    "Role:      execute",
                ]
                self.assertEqual(self.mod._align_kv_lines(pre_wrapped), pre_wrapped)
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
                self.assertNotIn("\x1b[1;92m", box_same_long)
                trunc_dir = self.tmp.joinpath(*(["deep_workdir_seg"] * 9), "leaf_workdir")
                trunc_dir.mkdir(parents=True)
                sum_trunc = self.mod.summarize_script_actions("ls -la\n", work_dir=trunc_dir)
                box_trunc, _, _ = self.mod.format_safety_box(
                    "s1/3c", [], default_yes=True, summary=sum_trunc
                )
                plain_trunc = [self.mod.ANSI_RE.sub("", ln) for ln in box_trunc.splitlines()]
                w_idx = next(i for i, ln in enumerate(plain_trunc) if ln.startswith("│ Workdir:"))
                self.assertTrue(plain_trunc[w_idx + 1].startswith("│          "))
                self.assertTrue(plain_trunc[w_idx + 1].endswith("…"))
                self.assertFalse(plain_trunc[w_idx + 2].startswith("│          "))
                self.assertNotIn("leaf_workdir", box_trunc)
                self.assertIn("-> Execute this block? [Y/n] · e(dit)/i(nfo):", box_clean)
                self.assertNotIn("\x1b[1;31m-> Execute this block?", box_clean)
                self.assertNotIn("\x1b[1;33m-> Execute this block?", box_clean)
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
                self.assertIn("\x1b[2mError:\x1b[0m \x1b[1;31mboom\x1b[0m", end_box)
                self.assertIn("\x1b[2mFix: run --fix s1/1 (0/2 failed attempts)\x1b[0m", end_box)
                self.assertIn("\x1b[2mOutput: /tmp/s1/1/out\x1b[0m", end_box)
                self.assertIn("\x1b[2mStats:\x1b[0m 1 line · 5 B · \x1b[1;32m~2 tokens\x1b[0m", end_box)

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
                self.assertIn("\x1b[2mError:\x1b[0m  \x1b[1;31munexpected EOF\x1b[0m", syn_box)
                self.assertIn("\x1b[2mOutput: /tmp/s1/2/out\x1b[0m", syn_box)
                self.assertIn("\x1b[2mStats:\x1b[0m  1 line · 15 B · \x1b[1;32m~4 tokens\x1b[0m", syn_box)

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
                self.assertIn("\x1b[2mError:\x1b[0m  \x1b[1;31mfile not found\x1b[0m", not_run_box)
                self.assertIn("\x1b[2mOutput: /tmp/s1/3/out\x1b[0m", not_run_box)
                self.assertIn("\x1b[2mStats:\x1b[0m  1 line · 20 B · \x1b[1;32m~5 tokens\x1b[0m", not_run_box)
        finally:
            if saved_no_color is None:
                os.environ.pop("NO_COLOR", None)
            else:
                os.environ["NO_COLOR"] = saved_no_color

    def test_distinct_operation_tag_colors(self):
        expected = {"read": "sys", "write": "warn", "exec": "err", "git": "accent", "python": "ok"}
        self.assertEqual(self.mod._TAG_ROLES, expected)
        self.assertEqual(len({self.mod.THEME_PALETTE[role][1] for role in expected.values()}), len(expected))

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
                self.assertIn("1. \x1b[1;36m[read]\x1b[0m    \x1b[36mcat README.md\x1b[0m", box)
                self.assertIn("2. \x1b[1;33m[write]\x1b[0m   \x1b[33mtouch out.txt\x1b[0m", box)
                self.assertIn("3. \x1b[1;31m[exec]\x1b[0m    \x1b[31mpytest -q\x1b[0m", box)
                self.assertIn("4. \x1b[1;92m[git]\x1b[0m     \x1b[92mgit status -sb\x1b[0m", box)
                self.assertIn("5. \x1b[1;32m[python]\x1b[0m  \x1b[32m3 lines\x1b[0m", box)
                self.assertIn("\x1b[2m├─ \x1b[0m\x1b[1;33m[write]\x1b[0m   \x1b[33mout.txt\x1b[0m", box)
                self.assertIn("\x1b[2m└─ \x1b[0m\x1b[1;36m[read]\x1b[0m    \x1b[36min.txt\x1b[0m", box)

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
                    "1. \x1b[1;32m[python]\x1b[0m  \x1b[32m2 lines — \x1b[0m\x1b[36mreads: src/ui.py\x1b[0m",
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
                        "  1. \x1b[1;36m[read]\x1b[0m    \x1b[36mcat a.txt\x1b[0m",
                        "\x1b[36m               b.txt\x1b[0m",
                        "  2. \x1b[1;33m[write]\x1b[0m   \x1b[33mcp a.txt\x1b[0m",
                        "\x1b[33m               b.txt\x1b[0m",
                        "  3. \x1b[1;31m[exec]\x1b[0m    \x1b[31mcustom_tool --arg1\x1b[0m",
                        "\x1b[31m               --arg2\x1b[0m",
                        "  4. \x1b[1;92m[git]\x1b[0m     \x1b[92mgit log --oneline\x1b[0m",
                        "\x1b[92m               --graph\x1b[0m",
                        "  5. \x1b[1;32m[python]\x1b[0m  \x1b[32m3 lines — \x1b[0m\x1b[33mwrites: a.py\x1b[0m\x1b[32m;\x1b[0m",
                        "\x1b[32m               \x1b[0m\x1b[36mreads: b.py\x1b[0m\x1b[32m; calls: ast.parse\x1b[0m",
                    ],
                )
        finally:
            if saved_no_color is None:
                os.environ.pop("NO_COLOR", None)
            else:
                os.environ["NO_COLOR"] = saved_no_color

    def test_card_titles_findings_and_prompt_follow_theme_roles(self):
        warn, reset = "\x1b[1;33m", self.mod._ANSI_RESET
        expected_titles = {
            "START SESSION": ("\x1b[1;92m", "\x1b[92m"),
            "START STEP": ("\x1b[1;33m", "\x1b[33m"),
            "END STEP": ("\x1b[1;32m", "\x1b[32m"),
            "SYNTAX ERROR": ("\x1b[1;31m", "\x1b[31m"),
            "NOT RUN": ("\x1b[1;31m", "\x1b[31m"),
            "CUSTOM TITLE": ("\x1b[1;92m", "\x1b[92m"),
        }
        for title, expected in expected_titles.items():
            with self.subTest(title=title):
                self.assertEqual(self.mod._block_colors(title), expected)
        self.assertEqual(self.mod._block_colors("END STEP", has_exit=True), ("\x1b[1;31m", "\x1b[31m"))
        with unittest.mock.patch.object(self.mod, "_use_color", return_value=True), \
             unittest.mock.patch.dict(os.environ, {"COLORTERM": "truecolor"}):
            self.assertEqual(
                self.mod._block_colors("START STEP"), ("\x1b[1;38;2;235;203;139m", "\x1b[38;2;235;203;139m")
            )
            self.assertEqual(self.mod._block_colors("END STEP", has_exit=True)[0], "\x1b[1;38;2;191;97;106m")
            self.assertEqual(self.mod._stats_token_color(60_000), "\x1b[1;38;2;191;97;106m")

        tty_stream = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        tty_stream.isatty = lambda: True  # type: ignore[method-assign]
        saved_nc = os.environ.pop("NO_COLOR", None)
        try:
            with unittest.mock.patch.object(self.mod.sys, "stdout", tty_stream),                  unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((90, 24))):
                box_warn, _, _ = self.mod.format_safety_box(
                    "s1/1", [{"category": "net", "snippet": "curl https://example.com"}], default_yes=False
                )
                prompt_warn = box_warn.splitlines()[-2]
                self.assertIn(warn + "-> Execute this block? [y/n] · e(dit)/i(nfo):", prompt_warn)
                self.assertIn(f"{warn}Safety warnings (1):{reset}", box_warn)
                self.assertIn(f"{warn}[net]{reset}", box_warn)

                box_clean, _, _ = self.mod.format_safety_box("s1/1", [], default_yes=True)
                prompt_clean = box_clean.splitlines()[-2].split(" ", 1)[1]
                self.assertEqual(prompt_clean, "-> Execute this block? [Y/n] · e(dit)/i(nfo):")
                self.assertNotIn(warn, prompt_clean)
        finally:
            if saved_nc is not None:
                os.environ["NO_COLOR"] = saved_nc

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
            "Workdir:   /srv/work/projects/very_long_repository_name/nested/subdir", 42
        )
        self.assertGreater(len(kv_wrapped), 1)
        self.assertTrue(kv_wrapped[0].startswith("Workdir:   /srv/"))
        for cont in kv_wrapped[1:]:
            self.assertTrue(cont.startswith("           "), repr(cont))
            self.assertLessEqual(self.mod.display_width(cont), 42)

        tree_wrapped = self.mod._wrap_box_line(
            "  ├─ [write]   alpha_file.py, beta_file.py, gamma_file.py, delta_file.py", 42
        )
        self.assertGreater(len(tree_wrapped), 2)
        for cont in tree_wrapped[1:]:
            self.assertTrue(cont.startswith("  │            "), repr(cont))
            self.assertNotIn("\x1b[", cont)
            self.assertLessEqual(self.mod.display_width(cont), 42)

        rewrapped = self.mod._wrap_box_line(tree_wrapped[1] + ", epsilon_file.py", 32)
        self.assertGreater(len(rewrapped), 1)
        for cont in rewrapped:
            self.assertTrue(cont.startswith("  │            "), repr(cont))
            self.assertLessEqual(self.mod.display_width(cont), 32)

        last_wrapped = self.mod._wrap_box_line(
            "  └─ [write]   alpha_file.py, beta_file.py, gamma_file.py, delta_file.py", 42
        )
        self.assertGreater(len(last_wrapped), 1)
        for cont in last_wrapped[1:]:
            self.assertTrue(cont.startswith("               "), repr(cont))
            self.assertLessEqual(self.mod.display_width(cont), 42)

        ascii_tree_wrapped = self.mod._wrap_box_line(
            "  |  |- alpha_token beta_token gamma_token delta_token", 26
        )
        self.assertGreater(len(ascii_tree_wrapped), 2)
        for cont in ascii_tree_wrapped[1:]:
            self.assertTrue(cont.startswith("  |  |  "), repr(cont))
            self.assertLessEqual(self.mod.display_width(cont), 26)

        narrow_fallback = self.mod._wrap_box_line(
            "  ├─ [write]   alpha_file.py, beta_file.py", 20
        )
        self.assertGreater(len(narrow_fallback), 1)
        for row in narrow_fallback:
            self.assertLessEqual(self.mod.display_width(row), 20)

        colored_tree_wrapped = self.mod._wrap_box_line(
            "  \x1b[2m├─ \x1b[0m\x1b[1;33m[write]\x1b[0m   \x1b[33malpha_file.py, beta_file.py, gamma_file.py\x1b[0m",
            42,
        )
        self.assertGreater(len(colored_tree_wrapped), 1)
        for cont in colored_tree_wrapped[1:]:
            self.assertTrue(
                cont.startswith("  \x1b[2m│\x1b[0m            \x1b[33m"),
                repr(cont),
            )
            self.assertLessEqual(self.mod.display_width(cont), 42)

        ws_wrapped = self.mod._wrap_box_line(
            "    indented detail message with many words that must wrap cleanly here", 38
        )
        self.assertGreater(len(ws_wrapped), 1)
        for cont in ws_wrapped[1:]:
            self.assertTrue(cont.startswith("    ") and not cont.startswith("     "), repr(cont))
            self.assertLessEqual(self.mod.display_width(cont), 38)

        pr_wrapped = self.mod._wrap_box_line(
            "-> Append as s1/2? [y/n] · o(verwrite)/e(dit)/i(nfo):",
            44,
        )
        self.assertGreater(len(pr_wrapped), 1)
        for cont in pr_wrapped[1:]:
            self.assertTrue(cont.startswith("   ") and not cont.startswith("    "), repr(cont))
            self.assertLessEqual(self.mod.display_width(cont), 44)

        # Embedded newlines in _wrap_box_line and _render_block must always split into separate
        # rows with left borders and accurate display-width wrapping (never zero-width '\n' tokens).
        self.assertEqual(self.mod._wrap_box_line("first\nsecond", 40), ["first", "second"])
        self.assertEqual(self.mod._wrap_box_line("first\r\n\r\nthird", 40), ["first", "", "third"])
        self.assertEqual(
            self.mod._wrap_box_line("• item one\nitem two", 40, hang=(2, "  ")),
            ["• item one", "  item two"],
        )
        multi_wrapped = self.mod._wrap_box_line(
            "alpha one two three four\nbeta five six seven eight",
            16,
        )
        self.assertGreaterEqual(len(multi_wrapped), 4)
        for row in multi_wrapped:
            self.assertNotIn("\n", row)
            self.assertNotIn("\r", row)
            self.assertLessEqual(self.mod.display_width(row), 16)

        sgr_multi = self.mod._wrap_box_line("\x1b[31mred_one\nred_two\x1b[0m", 40)
        self.assertEqual(len(sgr_multi), 2)
        self.assertTrue(all("\n" not in r for r in sgr_multi))
        self.assertIn("\x1b[31mred_one\x1b[0m", sgr_multi[0])
        self.assertTrue(sgr_multi[1].startswith("\x1b[31mred_two"))

        rendered_multi, _, multi_off = self.mod._render_block(
            "NOT RUN",
            [
                "Reason: missing anchor\n  Hint: check raw string literals",
                "- old_line_one\n- old_line_two",
                "+ win_line_one\n+ win_line_two",
                "Output: /tmp/s1/1_1/out",
            ],
            prompt_line="Repair available for s1/1_1\n-> Copy to clipboard? [Y/n] · p(rompt)/r(epair)/i(nfo):",
            term_cols=70,
            term_rows=30,
        )
        _assert_box_fits(rendered_multi, 70, "multiline_render_block")
        plain_multi_rows = [self.mod.ANSI_RE.sub("", r) for r in rendered_multi.splitlines()]
        for expected_row in (
            "│ Reason: missing anchor",
            "│   Hint: check raw string literals",
            "│ - old_line_one",
            "│ - old_line_two",
            "│ + win_line_one",
            "│ + win_line_two",
            "│ Output: /tmp/s1/1_1/out",
            "│ Repair available for s1/1_1",
            "│ -> Copy to clipboard? [Y/n] · p(rompt)/r(epair)/i(nfo):",
        ):
            self.assertIn(expected_row, plain_multi_rows)
        self.assertEqual(
            multi_off,
            self.mod.display_width("│ -> Copy to clipboard? [Y/n] · p(rompt)/r(epair)/i(nfo):"),
        )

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
                    self.assertIn("\x1b[0m\n\x1b[33m│\x1b[0m          ", col_plan)
                    last_prompt_row = col_plan.splitlines()[-2]
                    self.assertEqual(col_off, self.mod.display_width(last_prompt_row))

                    col_end, _, _ = self.mod.format_clipboard_box(
                        "s58/1", out_p, rc=1, stats="10 lines · 200 chars", title_kind="END STEP", sdir=sdir
                    )
                    _assert_box_fits(col_end, 44, "COLOR_END@44")
                    self.assertIn("\x1b[1;31mAssertionError:", col_end)

                with unittest.mock.patch.object(self.mod.sys, "stdout", tty_stream):
                    col_wrap_box, _, col_wrap_off = self.mod._render_block(
                        "START STEP",
                        ["Step: s58/1", "Workdir: /tmp/f58_proj"],
                        prompt_line="\x1b[1;33m-> Execute this block? [y/n] · e(dit)/i(nfo):\x1b[0m",
                        term_cols=36,
                    )
                    _assert_box_fits(col_wrap_box, 36, "COLOR_PROMPT@36")
                    self.assertIn("\x1b[0m\n\x1b[33m│\x1b[0m    \x1b[1;33m", col_wrap_box)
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
                plain_banner3 = self.mod.ANSI_RE.sub("", ev2[1][1].splitlines()[1])
                self.assertLessEqual(self.mod.display_width(plain_banner3), 80)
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
                self.assertLessEqual(max(widths), 160)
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

    def test_start_step_card_shows_proposed_reasoning_and_status(self):
        sdir = self.mod.start_session("s1")
        step_dir = sdir / "1"
        step_dir.mkdir(parents=True, exist_ok=True)
        script_path = step_dir / "block.sh"
        script_path.write_text("echo hi\n", encoding="utf-8")
        summary = self.mod.summarize_script_actions("echo hi\n")
        with self._no_color():
            box, _, _ = self.mod.format_safety_box(
                "s1/1", [], default_yes=True, summary=summary, script_path=script_path,
                reasoning="Because proposal says so.", term_cols=88, term_rows=40,
            )
        self.assertEqual(box.count("Because proposal says so."), 1)
        self.assertEqual(self.mod.format_step_status("proposed", None, None), "proposed (awaiting run)")

    def test_reasoning_lines_style_markdown_only_with_color(self):
        text = "**Plan:** run `make` via [docs](https://e.x)"
        self.assertEqual(
            self.mod._format_reasoning_lines(text, 60),
            ["Reasoning:", "  Plan: run `make` via docs (https://e.x)"],
        )
        with unittest.mock.patch.object(self.mod, "_use_color", return_value=True):
            styled = self.mod._format_reasoning_lines(text, 60)
        self.assertEqual(styled[1].count(f"{self.mod._md_sgr('bold')}Plan:"), 1)
        self.assertEqual(self.mod.ANSI_RE.sub("", styled[1]), "  Plan: run make via docs (https://e.x)")

    def test_stats_value_renders_in_normal_color(self):
        with unittest.mock.patch.object(self.mod, "_use_color", return_value=True):
            stats_line = self.mod._colorize_kv_line("Stats: 3 lines · 54 chars")
            out_line = self.mod._colorize_kv_line("Output: /tmp/out")
        key_col, reset = self.mod._KEY_COLOR, self.mod._ANSI_RESET
        self.assertEqual(stats_line, f"{key_col}Stats:{reset} 3 lines · 54 chars")
        self.assertTrue(out_line.endswith(f"/tmp/out{reset}"))

    def test_stats_token_color_grading_across_cards_and_wraps(self):
        self.assertEqual(self.mod._STATS_TOK_LOW_MAX, 10_000)
        self.assertEqual(self.mod._STATS_TOK_MID_MAX, 50_000)
        self.assertEqual(self.mod.large_output_bytes(), 100_000)
        self.assertEqual(self.mod.HEAVY_ACCENT_TOK, 3000)
        self.assertEqual(self.mod.HEAVY_WARN_TOK, 10000)
        self.assertFalse(hasattr(self.mod, "_BOLD_STYLE"))
        self.assertFalse(hasattr(self.mod, "_bold_stats_header_lines"))

        key_col, reset = self.mod._KEY_COLOR, self.mod._ANSI_RESET
        green, yellow, red = "\x1b[1;32m", "\x1b[1;33m", "\x1b[1;31m"

        # 1. Single-value and range thresholds, plus raw _phase_stats_line() rounding boundaries
        threshold_cases = [
            ("~0 tokens", green),
            ("~2 tokens", green),
            ("~999 tokens", green),
            ("~10000 tokens", green),
            ("~10.0k tokens", green),
            ("~450–515 tokens", green),
            ("~8.8k–10.0k tokens", green),
            ("~10001 tokens", yellow),
            ("~10.1k tokens", yellow),
            ("~30000 tokens", yellow),
            ("~30.0k tokens", yellow),
            ("~30.1k tokens", yellow),
            ("~50000 tokens", yellow),
            ("~50.0k tokens", yellow),
            ("~9.5k–10.1k tokens", yellow),
            ("~25.0k–28.6k tokens", yellow),
            ("~30.0k–34.3k tokens", yellow),
            ("~43.8k–50.0k tokens", yellow),
            ("~50001 tokens", red),
            ("~50.1k tokens", red),
            ("~1.0M tokens", red),
            ("~43.8k–50.1k tokens", red),
            ("~50.0k–57.1k tokens", red),
            ("~875.0k–1.0M tokens", red),
        ]
        with unittest.mock.patch.object(self.mod, "_use_color", return_value=True):
            for span, expected_sgr in threshold_cases:
                with self.subTest(span=span):
                    raw = f"Stats: 12.0k chars · {span} · 1.5s (edited)"
                    colored = self.mod._colorize_kv_line(raw)
                    self.assertEqual(
                        colored,
                        f"{key_col}Stats:{reset} 12.0k chars · {expected_sgr}{span}{reset} · 1.5s (edited)",
                    )
                    self.assertEqual(self.mod._colorize_kv_line(raw, bright=True), raw)

            for raw_len, expected_hi, expected_sgr in (
                (35_171, "10.0k", green),
                (35_172, "10.1k", yellow),
                (105_172, "30.1k", yellow),
                (175_175, "50.0k", yellow),
                (175_176, "50.1k", red),
            ):
                with self.subTest(raw_len=raw_len):
                    stats_ln = self.mod._phase_stats_line(b"x" * raw_len, "1.2s", False)
                    assert stats_ln is not None
                    self.assertIn(f"–{expected_hi} tokens", stats_ln)
                    colored_ln = self.mod._colorize_kv_line(stats_ln)
                    self.assertIn(expected_sgr, colored_ln)
                    self.assertTrue(colored_ln.endswith(f"tokens{reset} · 1.2s"))

            for no_tok in ("Stats: 2.4s", "Stats: (edited)"):
                with self.subTest(no_tok=no_tok):
                    val_part = no_tok.split(": ", 1)[1]
                    self.assertEqual(
                        self.mod._colorize_kv_line(no_tok),
                        f"{key_col}Stats:{reset} {val_part}",
                    )

            # 2. Pre-wrapped continuation lines in _colorize_kv_lines (all split positions + bright=True)
            split_cases = [
                (
                    "before_span",
                    ["Stats:   100.0k chars ·", "         ~25.0k–28.6k tokens · 1.5s"],
                    [
                        f"{key_col}Stats:{reset}   100.0k chars ·",
                        f"         {yellow}~25.0k–28.6k tokens{reset} · 1.5s",
                    ],
                ),
                (
                    "between_range_and_tokens",
                    ["Stats:   100.0k chars · ~25.0k–28.6k", "         tokens · 1.5s"],
                    [
                        f"{key_col}Stats:{reset}   100.0k chars · {yellow}~25.0k–28.6k{reset}",
                        f"         {yellow}tokens{reset} · 1.5s",
                    ],
                ),
                (
                    "mid_range_yellow",
                    ["Stats:   120.0k chars · ~30.0k–", "         34.3k tokens · 1.5s"],
                    [
                        f"{key_col}Stats:{reset}   120.0k chars · {yellow}~30.0k–{reset}",
                        f"         {yellow}34.3k tokens{reset} · 1.5s",
                    ],
                ),
                (
                    "mid_range",
                    ["Stats:   200.0k chars · ~50.0k–", "         57.1k tokens · 1.5s"],
                    [
                        f"{key_col}Stats:{reset}   200.0k chars · {red}~50.0k–{reset}",
                        f"         {red}57.1k tokens{reset} · 1.5s",
                    ],
                ),
                (
                    "after_tokens",
                    ["Stats:   40 chars · ~10–12 tokens", "         · 1.5s (edited)"],
                    [
                        f"{key_col}Stats:{reset}   40 chars · {green}~10–12 tokens{reset}",
                        "         · 1.5s (edited)",
                    ],
                ),
            ]
            for case_name, raw_lines, expected_lines in split_cases:
                with self.subTest(split=case_name):
                    self.assertEqual(self.mod._colorize_kv_lines(raw_lines), expected_lines)
                    self.assertEqual(self.mod._colorize_kv_lines(raw_lines, bright=True), raw_lines)

        # 3. All 5 inline card kinds, > 100_000-byte END STEP output, narrow wraps, NO_COLOR, and non-TTY
        sdir = self.tmp / "s_grade"
        step_dir = sdir / "1"
        step_dir.mkdir(parents=True)
        b0 = sdir / "0"
        b0.write_text(
            "===== Rules =====\nrule text\n"
            "===== Session =====\nSession: s_grade\nNext-Block: s_grade/1\n"
            "===== Prompt =====\ndo task\n",
            encoding="utf-8",
        )
        scr = step_dir / "block.sh"
        scr.write_text("echo ok\n", encoding="utf-8")
        summary = self.mod.summarize_script_actions("echo ok\n")
        out = step_dir / "out"
        self.mod.write_step_meta(step_dir, duration_ms=1500, exit_code=0)

        tty_stream = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        tty_stream.isatty = lambda: True  # type: ignore[method-assign]
        non_tty_stream = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        non_tty_stream.isatty = lambda: False  # type: ignore[method-assign]

        saved_nc = os.environ.pop("NO_COLOR", None)
        try:
            with unittest.mock.patch.object(self.mod.sys, "stdout", tty_stream):
                start_sess_box, _, _ = self.mod.format_clipboard_box(
                    "s_grade/0", b0, stats=self.mod.stats_line(b0),
                    title_kind="START SESSION", edited=True, sdir=sdir, term_cols=80, term_rows=24,
                )
                start_step_box, _, _ = self.mod.format_safety_box(
                    "s_grade/1", [], default_yes=True, summary=summary,
                    script_path=scr, edited=True, term_cols=80, term_rows=24,
                )
                syn_body = self.mod.build_box_body_lines(
                    out, rc=2, stats="48.0k chars · ~12.0k–13.8k tokens",
                    extra_lines=["Exit: 2", f"Output: {out}", "Error: bad syntax"],
                    label="s_grade/1", sdir=sdir,
                )
                syn_box = self.mod.format_info_box("SYNTAX ERROR", syn_body)
                nr_body = self.mod.build_box_body_lines(
                    out, rc=2, stats="210.0k chars · ~52.5k–60.0k tokens",
                    extra_lines=["Reason: blocked", f"Output: {out}"],
                    label="s_grade/1", sdir=sdir,
                )
                nr_box = self.mod.format_info_box("NOT RUN", nr_body)

                for card_name, card, exp_col, tail_txt in (
                    ("START SESSION", start_sess_box, green, " (2 parts) (edited)"),
                    ("START STEP", start_step_box, green, " (edited)"),
                    ("SYNTAX ERROR", syn_box, yellow, " · 1.5s"),
                    ("NOT RUN", nr_box, red, " · 1.5s"),
                ):
                    with self.subTest(card=card_name):
                        s_row = next(
                            ln for ln in card.splitlines()
                            if "Stats:" in self.mod.ANSI_RE.sub("", ln)
                        )
                        self.assertIn(f"{key_col}Stats:{reset}", s_row)
                        self.assertNotIn("\x1b[1mStats:", s_row)
                        self.assertIn(exp_col, s_row)
                        self.assertEqual(s_row.split("tokens", 1)[1], f"{reset}{tail_txt}")

                # > 100_000-byte END STEP outputs: 100_001 B and 120_000 B grade yellow; 200_000 B (> 50.0k) grades red
                for n_bytes, chars_lbl, range_lbl, exp_col in (
                    (self.mod.large_output_bytes() + 1, "100.0k chars", "~25.0k–28.6k", yellow),
                    (120_000, "120.0k chars", "~30.0k–34.3k", yellow),
                    (200_000, "200.0k chars", "~50.0k–57.1k", red),
                ):
                    out.write_bytes(b"x" * n_bytes)
                    clip_gt, _, _ = self.mod.format_clipboard_box(
                        "s_grade/1", out, rc=0, sdir=sdir, term_cols=80, term_rows=24,
                    )
                    body_wide = self.mod.build_box_body_lines(
                        out, rc=0, label="s_grade/1", sdir=sdir, title_kind="END STEP", max_width=68,
                    )
                    info_gt = self.mod.format_info_box("END STEP", body_wide)
                    for variant, card in (("clip", clip_gt), ("info", info_gt)):
                        with self.subTest(bytes=n_bytes, variant=variant):
                            s_row = next(
                                ln for ln in card.splitlines()
                                if "Stats:" in self.mod.ANSI_RE.sub("", ln)
                            )
                            self.assertIn(f"{key_col}Stats:{reset}", s_row)
                            self.assertNotIn("\x1b[1mStats:", s_row)
                            self.assertIn(
                                f"{chars_lbl} · {exp_col}{range_lbl} tokens{reset} · 1.5s",
                                s_row,
                            )

                    # Narrow card (40 cols -> content width 38) splits between range and "tokens"
                    with unittest.mock.patch.object(
                        self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((40, 24))
                    ):
                        clip_wrap, _, _ = self.mod.format_clipboard_box(
                            "s_grade/1", out, rc=0, sdir=sdir, term_cols=40, term_rows=24,
                        )
                        info_wrap_wide = self.mod.format_info_box("END STEP", body_wide)
                        body_narrow = self.mod.build_box_body_lines(
                            out, rc=0, label="s_grade/1", sdir=sdir, title_kind="END STEP", max_width=38,
                        )
                        info_wrap_narrow = self.mod.format_info_box("END STEP", body_narrow)
                    for wname, wcard in (
                        ("clip_wrap", clip_wrap),
                        ("info_wrap_wide", info_wrap_wide),
                        ("info_wrap_narrow", info_wrap_narrow),
                    ):
                        with self.subTest(bytes=n_bytes, wrap=wname):
                            rows = wcard.splitlines()
                            idx = next(
                                i for i, ln in enumerate(rows)
                                if self.mod.ANSI_RE.sub("", ln).startswith("│ Stats:")
                            )
                            self.assertIn(f"{key_col}Stats:{reset}", rows[idx])
                            self.assertTrue(
                                rows[idx].endswith(f"{chars_lbl} · {exp_col}{range_lbl}{reset}")
                            )
                            self.assertTrue(
                                rows[idx + 1].endswith(f"         {exp_col}tokens{reset} · 1.5s")
                            )

            # Non-TTY without NO_COLOR emits zero ANSI sequences
            with unittest.mock.patch.object(self.mod.sys, "stdout", non_tty_stream):
                plain_non_tty, _, _ = self.mod.format_clipboard_box(
                    "s_grade/1", out, rc=0, sdir=sdir, term_cols=40, term_rows=24,
                )
            self.assertEqual(plain_non_tty.count("\x1b["), 0)
            self.assertEqual(plain_non_tty.count("│ Stats:"), 1)

            # NO_COLOR=1 on TTY emits zero ANSI sequences
            os.environ["NO_COLOR"] = "1"
            with unittest.mock.patch.object(self.mod.sys, "stdout", tty_stream):
                plain_nc, _, _ = self.mod.format_clipboard_box(
                    "s_grade/1", out, rc=0, sdir=sdir, term_cols=40, term_rows=24,
                )
            self.assertEqual(plain_nc.count("\x1b["), 0)
            self.assertEqual(plain_nc.count("│ Stats:"), 1)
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

    def test_not_run_and_syntax_error_cards_render_step_prompt(self):
        for kind, name in (("NOT RUN", "error"), ("NOT RUN", "out"), ("SYNTAX ERROR", "out")):
            with self.subTest(kind=kind, name=name):
                sdir = self.tmp / f"{kind.replace(' ', '_')}_{name}" / "s1"
                step_dir = sdir / "1"
                step_dir.mkdir(parents=True)
                target = step_dir / name
                target.write_text("[s1/1] START\nboom\n[s1/1] END (exit 2)\n", encoding="utf-8")
                detail = ["Exit: 2", f"Output: {target}", "Error: boom"]

                def card():
                    with self._no_color():
                        return self.mod.build_box_body_lines(
                            target, rc=2, stats=self.mod.stats_line(target), extra_lines=detail,
                            label="s1/1", sdir=sdir, title_kind=kind, max_width=98,
                        )

                baseline = card()
                self.assertFalse(any(ln.startswith("Prompt") for ln in baseline))
                prompt_path = step_dir / self.mod.STEP_PROMPT_FILE
                prompt_path.write_text("  \n", encoding="utf-8")
                self.assertEqual(card(), baseline)

                prompt_path.write_text("Explain the café failure.\n", encoding="utf-8")
                with_prompt = card()
                expected_stats = self.mod._stats_text(target.read_bytes() + prompt_path.read_bytes())
                stats_rows = [ln for ln in with_prompt if ln.startswith("Stats:")]
                self.assertEqual(len(stats_rows), 1)
                self.assertTrue(stats_rows[0].endswith(expected_stats))
                label_idx = [i for i, ln in enumerate(with_prompt) if ln.startswith("Prompt (")]
                self.assertEqual(len(label_idx), 1)
                self.assertEqual(with_prompt[label_idx[0] - 1], "")
                self.assertEqual(with_prompt[label_idx[0] + 1], "  Explain the café failure.")
                self.assertGreater(label_idx[0], next(i for i, ln in enumerate(with_prompt) if ln.startswith("Error:")))

                prompt_path.write_text("Updated question.\n", encoding="utf-8")
                self.assertEqual(card()[label_idx[0] + 1], "  Updated question.")
                prompt_path.unlink()
                self.assertEqual(card(), baseline)
                self.assertNotIn(b"\x1b", target.read_bytes())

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

    def test_start_step_disambiguates_function_bodies_and_python_subitems(self):
        d = chr(36)
        wdir = Path("/tmp/work")

        def render_lines(script_text: str, *, cols: int = 96, rows: int = 40) -> list[str]:
            summary = self.mod.summarize_script_actions(script_text, wdir)
            box, _, _ = self.mod.format_safety_box(
                "s1/1", [], default_yes=True, summary=summary, term_cols=cols, term_rows=rows
            )
            plain = [self.mod.ANSI_RE.sub("", ln) for ln in box.splitlines()]
            body = [ln[2:] for ln in plain if ln.startswith(("│ ", "| "))]
            s_idx = next(i for i, ln in enumerate(body) if ln.startswith("Script"))
            out: list[str] = []
            for ln in body[s_idx + 1 :]:
                if not ln.strip() or ln.startswith(("Safety warnings", "Analyzer:", "-> ")):
                    break
                out.append(ln)
            return out

        # 1. Leading and inline helper functions sharing (tag, desc) never steal step numbers or show tree connectors
        shared_script = (
            "check_git() {\n"
            "  git status -sb\n"
            "}\n"
            "inline_rm() { rm -f out.txt; }; git status -sb\n"
            "check_git\n"
            "rm -f out.txt\n"
        )
        self.assertEqual(
            render_lines(shared_script),
            [
                "     [git]    git status -sb",
                "     [write]  rm -f out.txt",
                "  1. [git]    git status -sb",
                "  2. [exec]   check_git",
                "  3. [write]  rm -f out.txt",
            ],
        )

        # 2. Mid-script helper after expanded [python] closes └─ cleanly and keeps later matching step number
        mid_after_py = (
            "python3 - <<'PY'\n"
            "from pathlib import Path\n"
            "Path('a.txt').write_text('1')\n"
            "Path('b.txt').read_text()\n"
            "PY\n"
            "verify_and_clean() {\n"
            "  cat a.txt\n"
            "  rm -f a.txt\n"
            "}\n"
            "verify_and_clean\n"
            "rm -f a.txt\n"
        )
        self.assertEqual(
            render_lines(mid_after_py),
            [
                "  1. [python]  3 lines",
                "     ├─ [write]   a.txt",
                "     └─ [read]    b.txt",
                "     [read]    cat a.txt",
                "     [write]   rm -f a.txt",
                "  2. [exec]    verify_and_clean",
                "  3. [write]   rm -f a.txt",
            ],
        )

        # 3. Function-only script with in-function multi-file [python] keeps tree connectors on AST children only
        fn_only_py = (
            "prepare_files() {\n"
            "  git status -sb\n"
            "  python3 - <<'PY'\n"
            "from pathlib import Path\n"
            "Path('src/a.py').write_text('1')\n"
            "Path('tests/b.py').read_text()\n"
            "PY\n"
            "}\n"
        )
        self.assertEqual(
            render_lines(fn_only_py),
            [
                "  [git]     git status -sb",
                "  [python]  3 lines",
                "  ├─ [write]   src: a.py",
                "  └─ [read]    tests: b.py",
            ],
        )

        # 4. Multi-directory cd / external-repo groups: helper cd does not collapse into preceding bucket or steal step 3
        multidir_script = (
            "cd /tmp/repo_a\n"
            "git status -sb\n"
            "sync_b() {\n"
            "  cd /tmp/repo_b\n"
            "  git status -sb\n"
            "  python3 - <<'PY'\n"
            "from pathlib import Path\n"
            "Path('x.py').write_text('1')\n"
            "Path('y.py').read_text()\n"
            "PY\n"
            "}\n"
            "sync_b\n"
            "cd /tmp/repo_b\n"
            "git status -sb\n"
        )
        self.assertEqual(
            render_lines(multidir_script),
            [
                "  /tmp/repo_a:",
                "    1. [git]  git status -sb",
                "  /tmp/repo_b:",
                "       [git]     git status -sb",
                "       [python]  3 lines",
                "       ├─ [write]   x.py",
                "       └─ [read]    y.py",
                "  /tmp/repo_a:",
                "    2. [exec]  sync_b",
                "  /tmp/repo_b:",
                "    3. [git]  git status -sb",
            ],
        )

        # Leading helper cd when top-level commands stay in Workdir still emits directory headers
        leading_cd_fn = (
            "sync_b() {\n"
            "  cd /tmp/repo_b\n"
            "  git status -sb\n"
            "}\n"
            "git status -sb\n"
            "sync_b\n"
        )
        self.assertEqual(
            render_lines(leading_cd_fn),
            [
                "  /tmp/repo_b:",
                "       [git]  git status -sb",
                "  /tmp/work:",
                "    1. [git]   git status -sb",
                "    2. [exec]  sync_b",
            ],
        )

        # External-repo Python AST child followed immediately by same-external-repo helper command splits cleanly
        ext_py_then_fn = (
            "python3 - <<'PY'\n"
            "from pathlib import Path\n"
            f"Path('{d}HOME/proj_b/a.py').write_text('1')\n"
            f"Path('{d}HOME/proj_b/b.py').write_text('2')\n"
            "PY\n"
            "read_ext() {\n"
            f'  cat "{d}HOME/proj_b/README.md"\n'
            "}\n"
            "read_ext\n"
        )
        self.assertEqual(
            render_lines(ext_py_then_fn),
            [
                "  /tmp/work:",
                "    1. [python]  3 lines",
                f"       └─ [write]   {d}HOME/proj_b: a.py, b.py",
                f"  {d}HOME/proj_b:",
                '       [read]  cat "README.md"',
                "  /tmp/work:",
                "    2. [exec]  read_ext",
            ],
        )

        # 5. ASCII fallback and TTY color mode keep non-tree helper rows connector-free
        sum_mid = self.mod.summarize_script_actions(mid_after_py, wdir)
        with io.TextIOWrapper(io.BytesIO(), encoding="ascii") as ascii_stream:
            with unittest.mock.patch.object(self.mod.sys, "stdout", ascii_stream):
                ascii_box, _, _ = self.mod.format_safety_box(
                    "s1/1", [], default_yes=True, summary=sum_mid, term_cols=96, term_rows=40
                )
        self.assertIn("     |- [write]   a.txt", ascii_box)
        self.assertIn("     `- [read]    b.txt", ascii_box)
        self.assertIn("     [read]    cat a.txt", ascii_box)
        self.assertNotIn("`- [write]   rm -f a.txt", ascii_box)

        tty_stream = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        tty_stream.isatty = lambda: True  # type: ignore[method-assign]
        saved_nc = os.environ.pop("NO_COLOR", None)
        try:
            with unittest.mock.patch.object(self.mod.sys, "stdout", tty_stream):
                col_box, _, _ = self.mod.format_safety_box(
                    "s1/1", [], default_yes=True, summary=sum_mid, term_cols=96, term_rows=40
                )
        finally:
            if saved_nc is not None:
                os.environ["NO_COLOR"] = saved_nc
        self.assertIn("     \x1b[1;36m[read]\x1b[0m    \x1b[36mcat a.txt\x1b[0m", col_box)
        self.assertNotIn("\x1b[2m└─ \x1b[0m\x1b[1;36m[read]\x1b[0m    \x1b[36mcat a.txt", col_box)
        self.assertIn("  3. \x1b[1;33m[write]\x1b[0m   \x1b[33mrm -f a.txt\x1b[0m", col_box)

        # 6. Legacy summary dict without operation_items preserves [python] AST children without marking other unnumbered ops
        legacy_summary = {
            "work_dir": "/tmp/work",
            "operations": [
                ("python", "3 lines"),
                ("write", "a.txt"),
                ("git", "git fetch"),
                ("exec", "run_task"),
            ],
            "operation_groups": [
                ("", [("python", "3 lines"), ("write", "a.txt"), ("git", "git fetch"), ("exec", "run_task")])
            ],
            "operation_steps": [
                {"step": 1, "tag": "python", "desc": "3 lines", "dir": ""},
                {"step": 2, "tag": "exec", "desc": "run_task", "dir": ""},
            ],
        }
        legacy_groups = self.mod._group_operations_for_display(
            legacy_summary["operations"],
            legacy_summary["operation_groups"],
            legacy_summary["operation_steps"],
        )
        self.assertEqual(legacy_groups[0][2], [1, None, None, 2])
        self.assertEqual(legacy_groups[0][3], [False, True, False, False])


    def test_start_step_70col_preview_shows_commands_first_for_long_env_prefixes(self):
        wdir = Path("/tmp/work")
        long_root = "/tmp/isolated_xdg_sandbox_workspace_root_with_very_long_directory_prefix"
        script_text = (
            f'XDG_DATA_HOME="{long_root}/xdg_data_home" \\\n'
            f'XDG_CACHE_HOME="{long_root}/xdg_cache_home" \\\n'
            f'XDG_STATE_HOME="{long_root}/xdg_state_home" \\\n'
            "  context ticket_agent.ticket=100101 >/dev/null\n"
            f'XDG_DATA_HOME="{long_root}/xdg_data_home" \\\n'
            f'XDG_CACHE_HOME="{long_root}/xdg_cache_home" \\\n'
            f'XDG_STATE_HOME="{long_root}/xdg_state_home" \\\n'
            "  context ticket_agent.ticket=200202 --tree >/dev/null\n"
            "GIT_PAGER=cat git diff --stat\n"
            "env -u ZON_DIR node --test\n"
        )
        summary = self.mod.summarize_script_actions(script_text, wdir)
        with self._no_color():
            box, _, _ = self.mod.format_safety_box(
                "s1/1", [], default_yes=True, summary=summary, term_cols=70, term_rows=30
            )
        rows = box.splitlines()
        for ln in rows:
            self.assertLessEqual(self.mod.display_width(ln), 70, repr(ln))
        self.assertNotIn("isolated_xdg_sandbox_workspace_root", box)
        r1 = next(ln for ln in rows if "1. [exec]" in ln)
        r2 = next(ln for ln in rows if "2. [exec]" in ln)
        r3 = next(ln for ln in rows if "3. [git]" in ln)
        r4 = next(ln for ln in rows if "4. [exec]" in ln)
        self.assertNotEqual(r1, r2)
        self.assertIn("context ticket_agent.ticket=100101 >/dev/null", r1)
        self.assertIn("context ticket_agent.ticket=200202 --tree >/dev/null", r2)
        self.assertIn("git diff --stat (env: GIT_PAGER)", r3)
        self.assertIn("node --test (env: -u ZON_DIR)", r4)
        self.assertIn("(env: XDG_DATA_HOME, XDG_CACHE_HOME, XDG_STATE_HOME)", box)

    def test_wrapped_tree_operations_preserve_continuation_trunks_and_colors(self):
        wdir = Path("/tmp/work")
        script_text = (
            "python3 - <<'PY'\n"
            "from pathlib import Path\n"
            "Path('alpha_one.py').write_text('1')\n"
            "Path('alpha_two.py').write_text('2')\n"
            "Path('alpha_three.py').write_text('3')\n"
            "Path('alpha_four.py').write_text('4')\n"
            "Path('beta_one.py').read_text()\n"
            "Path('beta_two.py').read_text()\n"
            "Path('beta_three.py').read_text()\n"
            "Path('beta_four.py').read_text()\n"
            "Path('beta_five.py').read_text()\n"
            "PY\n"
            "custom_runner --flag-alpha --flag-beta --flag-gamma --flag-delta\n"
        )
        summary = self.mod.summarize_script_actions(script_text, wdir)
        plan = self.mod.analyze_script(script_text, work_dir=wdir, label="s1/1", check_syntax=False)

        for utf8_mode, branch, last_branch, bar in (
            (True, "├─ ", "└─ ", "│"),
            (False, "|- ", "`- ", "|"),
        ):
            with self.subTest(utf8=utf8_mode), self._no_color():
                enc = "utf-8" if utf8_mode else "ascii"
                with io.TextIOWrapper(io.BytesIO(), encoding=enc) as stream, \
                     unittest.mock.patch.object(self.mod.sys, "stdout", stream):
                    box, _, _ = self.mod.format_safety_box(
                        "s1/1", [], default_yes=True, summary=summary, term_cols=54, term_rows=40
                    )
                    self.assertNotIn("\x1b[", box)
                    border_pfx = "│ " if utf8_mode else "| "
                    body = [ln[2:] for ln in box.splitlines() if ln.startswith(border_pfx)]
                    w_idx = next(i for i, ln in enumerate(body) if f"{branch}[write]" in ln)
                    r_idx = next(i for i, ln in enumerate(body) if f"{last_branch}[read]" in ln)
                    e_idx = next(i for i, ln in enumerate(body) if "2. [exec]" in ln)
                    b_col = body[w_idx].index(branch[0])
                    self.assertEqual(r_idx - w_idx, 2)
                    self.assertEqual(body[w_idx + 1][b_col], bar)
                    self.assertEqual(body[w_idx + 1][:b_col].strip(), "")
                    self.assertEqual(body[r_idx + 1][: b_col + 3], " " * (b_col + 3))
                    self.assertEqual(body[e_idx + 1][:10], " " * 10)

                    info_lines = self.mod._format_info_plan_section("Original Plan (block.orig.sh):", plan, 46)
                    self.assertTrue(all("\x1b[" not in ln for ln in info_lines))
                    iw_idx = next(i for i, ln in enumerate(info_lines) if f"{branch}[write]" in ln)
                    ir_idx = next(i for i, ln in enumerate(info_lines) if f"{last_branch}[read]" in ln)
                    ie_idx = next(i for i, ln in enumerate(info_lines) if "2. [exec]" in ln)
                    ib_col = info_lines[iw_idx].index(branch[0])
                    self.assertGreaterEqual(ir_idx - iw_idx, 3)
                    for cont in info_lines[iw_idx + 1 : ir_idx]:
                        self.assertEqual(cont[ib_col], bar)
                        self.assertEqual(cont[:ib_col], " " * ib_col)
                    self.assertGreaterEqual(ie_idx - ir_idx, 3)
                    for cont in info_lines[ir_idx + 1 : ie_idx]:
                        self.assertEqual(cont[: ib_col + 3], " " * (ib_col + 3))
                    for cont in info_lines[ie_idx + 1 :]:
                        self.assertTrue(cont.startswith(" " * 12))

        # Verify build_step_sections() preserves multi-line tree trunks in Original Plan
        sdir = self.tmp / "s_tree_sec"
        step_dir = sdir / "1"
        step_dir.mkdir(parents=True)
        (sdir / "0").write_text(f"Session: s_tree_sec\nNext-Block: s_tree_sec/1\nWorkdir: {wdir}\n\n", encoding="utf-8")
        (step_dir / "block.orig.sh").write_text(script_text, encoding="utf-8")
        (step_dir / "block.sh").write_text("git status -sb\n", encoding="utf-8")
        with self._no_color():
            sections = self.mod.build_step_sections(
                kind="START STEP", label="s_tree_sec/1", cols=46, sdir=sdir, out_path=None,
                script_path=step_dir / "block.sh", rc=None, duration_s=None, op_timings=None,
                failed_step=None, summary=self.mod.summarize_script_actions("git status -sb\n", wdir),
                findings=None, note="", sandbox_mode=None, extra_lines=None, edited=True,
            )
        sec_lines = next(s["lines"] for s in sections if s["name"] == "Script")
        sw_idx = next(i for i, ln in enumerate(sec_lines) if "├─ [write]" in ln)
        sr_idx = next(i for i, ln in enumerate(sec_lines) if "└─ [read]" in ln)
        self.assertGreaterEqual(sr_idx - sw_idx, 3)
        for cont in sec_lines[sw_idx + 1 : sr_idx]:
            self.assertEqual(cont[sec_lines[sw_idx].index("├")], "│")

        # Verify ANSI coloring for [read], [write], [python] tree continuations vs plain continuations and NO_COLOR=1
        sample_ops = [
            "     ├─ [read]    alpha.txt, beta.txt,",
            "     │            gamma.txt, delta.txt,",
            "     │            epsilon.txt",
            "     ├─ [write]   out_one.py,",
            "     │            out_two.py",
            "     ├─ [python]  3 lines — writes: a.py;",
            "     │            reads: b.py; calls: ast.parse",
            "     └─ [read]    tail_one.txt,",
            "                  tail_two.txt",
            "  2. [exec]       run_cmd --arg",
            "                  | grep ok",
        ]
        tty_stream = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        tty_stream.isatty = lambda: True  # type: ignore[method-assign]
        saved_nc = os.environ.pop("NO_COLOR", None)
        try:
            with unittest.mock.patch.object(self.mod.sys, "stdout", tty_stream):
                colored_ops = self.mod._colorize_operation_lines(sample_ops)
                os.environ["NO_COLOR"] = "1"
                nc_ops = self.mod._colorize_operation_lines(sample_ops)
        finally:
            if saved_nc is None:
                os.environ.pop("NO_COLOR", None)
            else:
                os.environ["NO_COLOR"] = saved_nc
        self.assertEqual(nc_ops, sample_ops)
        self.assertTrue(all("\x1b[" not in ln for ln in nc_ops))
        self.assertEqual(
            colored_ops[1],
            "     \x1b[2m│\x1b[0m            \x1b[36mgamma.txt, delta.txt,\x1b[0m",
        )
        self.assertEqual(
            colored_ops[2],
            "     \x1b[2m│\x1b[0m            \x1b[36mepsilon.txt\x1b[0m",
        )
        self.assertEqual(
            colored_ops[4],
            "     \x1b[2m│\x1b[0m            \x1b[33mout_two.py\x1b[0m",
        )
        self.assertEqual(
            colored_ops[6],
            "     \x1b[2m│\x1b[0m            \x1b[36mreads: b.py\x1b[0m\x1b[32m; calls: ast.parse\x1b[0m",
        )
        self.assertEqual(colored_ops[8], "\x1b[36m                  tail_two.txt\x1b[0m")
        self.assertEqual(colored_ops[10], "\x1b[31m                  | grep ok\x1b[0m")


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
        self.assertIsNone(self.mod.MAX_CARD_COLS)
        self.assertEqual(self.mod.RULE_COLS, 48)
        self.assertEqual(self.mod.card_cols(0), 1)
        body = ["Title: " + "word " * 60]
        long_note = "word " * 40
        with unittest.mock.patch.object(self.mod, "_use_color", return_value=False):
            for cols in (30, 48, 70, 120):
                with self.subTest(cap=None, cols=cols):
                    self.assertEqual(self.mod.card_cols(cols), cols)
                    box, width, _ = self.mod._render_block(
                        "START STEP", body, prompt_line="-> Go? [Y/n]:", term_cols=cols, term_rows=40
                    )
                    rows = box.splitlines()
                    self.assertEqual(width, min(cols, self.mod.RULE_COLS))
                    self.assertEqual(self.mod.display_width(rows[0]), width)
                    self.assertEqual(rows[-1], "╰" + "─" * (width - 1))
                    widest = max(self.mod.display_width(ln) for ln in rows)
                    self.assertLessEqual(widest, cols)
                    if cols == 120:
                        self.assertGreater(widest, 70)
                    for ln in rows[1:-1]:
                        self.assertTrue(ln.startswith("│"), msg=ln)
                        self.assertFalse(ln.endswith("│") and len(ln) > 1, msg=ln)
                    self.assertFalse(any(ch in box for ch in "╮╯┐┘"))
            with unittest.mock.patch.object(self.mod, "MAX_CARD_COLS", 70):
                self.assertEqual(self.mod.card_cols(0), 1)
                self.assertEqual(self.mod.card_cols(120), 70)
                box, width, _ = self.mod._render_block(
                    "START STEP", body, prompt_line="-> Go? [Y/n]:", term_cols=120, term_rows=40
                )
                self.assertEqual(width, self.mod.RULE_COLS)
                self.assertLessEqual(max(self.mod.display_width(ln) for ln in box.splitlines()), 70)
            with unittest.mock.patch.object(self.mod, "MAX_CARD_COLS", 40):
                s_box, s_width, _ = self.mod.format_safety_box(
                    "s1/1", [], default_yes=True, note=long_note, term_cols=120, term_rows=40
                )
                self.assertEqual(s_width, self.mod.RULE_COLS)
                s_rows = s_box.splitlines()
                self.assertEqual(self.mod.display_width(s_rows[0]), self.mod.RULE_COLS)
                self.assertEqual(s_rows[-1], "╰" + "─" * (self.mod.RULE_COLS - 1))
                self.assertLessEqual(max(self.mod.display_width(ln) for ln in s_rows[1:-1]), 40)
            w_box, w_width, _ = self.mod.format_safety_box(
                "s1/1", [], default_yes=True, note=long_note, term_cols=120, term_rows=40
            )
            self.assertEqual(w_width, self.mod.RULE_COLS)
            self.assertGreater(max(self.mod.display_width(ln) for ln in w_box.splitlines()[1:-1]), 70)


    def test_inline_card_full_frame_rows_share_width_and_right_border(self):
        body = ["Title: " + "word " * 60, "Wide: " + "日本語 " * 30, "", *[f"line {i}" for i in range(60)]]
        strip = lambda s: self.mod.ANSI_RE.sub("", s)
        for color in (False, True):
            with self.subTest(color=color), unittest.mock.patch.object(
                self.mod, "_use_color", return_value=color
            ), unittest.mock.patch.dict(os.environ, {"RUN_BLOCK_CARD_FRAME": "full"}):
                for cols in (40, 77, 120):
                    box, width, cursor = self.mod._render_block(
                        "START STEP", body, prompt_line="-> Go? [Y/n]:", term_cols=cols, term_rows=20
                    )
                    rows = box.splitlines()
                    self.assertEqual(width, cols)
                    self.assertTrue(any("more" in strip(ln) for ln in rows))
                    self.assertTrue(any("日本語" in ln for ln in rows))
                    self.assertTrue(strip(rows[0]).endswith("╮"))
                    self.assertEqual(strip(rows[-1]), "╰" + "─" * (cols - 2) + "╯")
                    for ln in rows:
                        self.assertEqual(self.mod.display_width(ln), cols, msg=strip(ln))
                    for ln in rows[1:-1]:
                        self.assertTrue(strip(ln).startswith("│") and strip(ln).endswith("│"), msg=strip(ln))
                    prompt_row = strip(rows[-2])
                    self.assertTrue(prompt_row.startswith("│ -> Go? [Y/n]:"))
                    self.assertEqual(cursor, self.mod.display_width("│ -> Go? [Y/n]:"))
                    status = self.mod._format_closing_status("✓ " + "done " * 30, rows[-1], term_cols=cols)
                    for ln in status.replace("\r\033[K", "").splitlines():
                        self.assertEqual(self.mod.display_width(ln), cols, msg=strip(ln))
                        self.assertTrue(strip(ln).endswith(("│", "╯")))
                    s_box, s_width, _ = self.mod.format_safety_box(
                        "s1/1", [], default_yes=True, note="word " * 40, term_cols=cols, term_rows=40
                    )
                    self.assertEqual(s_width, cols)
                    self.assertEqual({self.mod.display_width(ln) for ln in s_box.splitlines()}, {cols})
        with unittest.mock.patch.object(self.mod, "_use_color", return_value=False), unittest.mock.patch.object(
            self.mod, "_supports_utf8", return_value=False
        ), unittest.mock.patch.dict(os.environ, {"RUN_BLOCK_CARD_FRAME": "full"}):
            rows = self.mod._render_block("NOT RUN", ["a"], term_cols=50, term_rows=20)[0].splitlines()
            self.assertEqual([r[-1] for r in rows], ["+", "|", "+"])
            self.assertEqual({len(r) for r in rows}, {50})

    def test_inline_card_open_frame_is_default_and_ignores_invalid_values(self):
        body = ["Title: " + "word " * 60, "Wide: 日本語"]
        with unittest.mock.patch.object(self.mod, "_use_color", return_value=True):
            with unittest.mock.patch.dict(os.environ, {"RUN_BLOCK_CARD_FRAME": ""}):
                baseline = self.mod._render_block("END STEP", body, prompt_line="-> Copy? [Y/n]:", term_cols=90)
                base_bottom = self.mod._format_bottom_rule(48)
            for value in ("open", "boxed"):
                with self.subTest(value=value), unittest.mock.patch.dict(os.environ, {"RUN_BLOCK_CARD_FRAME": value}):
                    self.assertEqual(
                        self.mod._render_block("END STEP", body, prompt_line="-> Copy? [Y/n]:", term_cols=90), baseline
                    )
                    self.assertEqual(self.mod._format_bottom_rule(48), base_bottom)
                    self.assertEqual(self.mod.card_content_cols(90), 88)
        self.assertNotIn("╯", baseline[0])

    def test_colorize_bundle_lines_styles_system_and_user_group_rows(self):
        plan = {
            "protocol": "boundary", "part_count": 2, "lines": 2, "chars": 1000,
            "bytes": 1000, "gpt": 250, "claude": 290,
            "parts": [
                {"index": 1, "kind": "rule", "name": "vitalio/run-block:run", "scope": "system",
                 "lines": 1, "chars": 700, "bytes": 700, "gpt": 175, "claude": 200, "share_pct": 70.0},
                {"index": 2, "kind": "header", "name": "Session", "scope": "user",
                 "lines": 1, "chars": 300, "bytes": 300, "gpt": 75, "claude": 90, "share_pct": 30.0},
            ],
            "warnings": [],
        }
        tty_stream = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        tty_stream.isatty = lambda: True  # type: ignore[method-assign]
        saved_nc = os.environ.pop("NO_COLOR", None)
        try:
            with unittest.mock.patch.object(self.mod.sys, "stdout", tty_stream):
                raw_lines = self.mod.format_bundle_parts_lines(plan, max_width=100, mode="order")
                colored = self.mod._colorize_bundle_lines(raw_lines)
        finally:
            if saved_nc is not None:
                os.environ["NO_COLOR"] = saved_nc
        sys_ln = next(ln for ln in colored if "[system]" in ln)
        usr_ln = next(ln for ln in colored if "[user]" in ln)
        sys_col, usr_col, warn_col = (self.mod.theme_style(role, bold=True) for role in ("sys", "usr", "warn"))
        self.assertEqual((sys_col, usr_col), ("\x1b[1;36m", "\x1b[1;32m"))
        self.assertEqual((self.mod._BUNDLE_TAG_ROLES["system"], self.mod._BUNDLE_TAG_ROLES["user"]), ("sys", "usr"))
        self.assertIn(f"{sys_col}[system]{self.mod._ANSI_RESET}", sys_ln)
        self.assertIn(f"{usr_col}[user]{self.mod._ANSI_RESET}", usr_ln)
        self.assertNotIn(warn_col, sys_ln)
        self.assertNotIn(warn_col, usr_ln)

    def test_tui_sources_have_no_saturated_sgr_literals(self):
        saturated = re.compile(r"\\x1b\[(?:1;)?(?:3[0-7]|4[0-7]|9[0-7]|10[0-7])m")
        sources = [ROOT / "src" / "ui.py", *sorted((ROOT / "src").glob("ui_*.py"))]
        for path in sources:
            with self.subTest(source=path.name):
                self.assertEqual(len(saturated.findall(path.read_text(encoding="utf-8"))), 0)


if __name__ == "__main__":
    unittest.main()
