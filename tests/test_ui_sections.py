#!/usr/bin/env python3
"""Offline unit tests for src/ui_sections.py: step info sections, two-column headers, and overview layout."""

from __future__ import annotations

import io
import os
import re
import unittest
import unittest.mock

from helpers import RunBlockTestCase


class TestUiSections(RunBlockTestCase):
    def test_section_names_per_card_kind(self):
        names = self.mod.step_section_names
        self.assertEqual(names("START STEP", True), ["Headers", "Reasoning", "Script"])
        self.assertEqual(names("END STEP", False), ["Headers", "Reasoning", "Script", "Output"])
        self.assertEqual(names("END STEP", True), ["Headers", "Reasoning", "Script", "Output", "Prompt"])
        self.assertEqual(names("NOT RUN", True), ["Headers", "Script", "Output"])

    def test_header_columns_split_session_and_step_headers(self):
        sdir = self.mod.start_session("s1")
        self.mod.write_session_meta(sdir, [("Role", "work"), ("Task", "F1")])
        hdr = ["Step:    s1/1", "Workdir: /tmp/x", "Sandbox: off", "Role:    work", "Task:    F1", "Exit:    2"]
        left, right = self.mod.split_header_columns(hdr, sdir)
        self.assertEqual([ln.split(":", 1)[0] for ln in left], ["Sandbox", "Role", "Task"])
        self.assertEqual([ln.split(":", 1)[0] for ln in right], ["Step", "Workdir", "Exit"])
        self.assertEqual(left[1], "Role:    work")

        wide = self.mod.render_header_columns(left, right + ["Output: /" + "x" * 120], 100)
        sep = "│" if self.mod._supports_utf8() else "|"
        self.assertTrue(wide[0].startswith("Session Headers"))
        self.assertEqual(wide[0].count("Step Headers"), 1)
        for row in wide:
            with self.subTest(row=row):
                self.assertLessEqual(self.mod.display_width(row), 100)
                self.assertEqual(row.count(sep), 1)

        narrow = self.mod.render_header_columns(left, [], 60)
        self.assertEqual(narrow[0], "Session Headers")
        self.assertIn("Step Headers", narrow)
        self.assertEqual(narrow[-1], "(none)")
        self.assertTrue(all(sep not in row for row in narrow))

    def test_overview_caps_sections_and_marks_selection(self):
        body = [f"  line{i}" for i in range(1, 31)]
        sections = [
            {"name": "Script", "title": "Script", "lines": body, "edit": None},
            {"name": "Output", "title": "Output", "lines": body, "edit": None},
            {"name": "Prompt", "title": "Prompt", "lines": ["  " + "w" * 200], "edit": None},
        ]
        items, starts = self.mod.render_sections_overview(sections, 1, 90, 24)
        self.assertEqual(starts, [0, 9, 18])
        self.assertEqual(items[1:8], body[:7])
        self.assertEqual(items[8], "  ... +23 more")
        self.assertEqual(items[10], "  ... +23 more")
        self.assertEqual(items[11:18], body[-7:])
        mark = "▶" if self.mod._supports_utf8() else ">"
        self.assertEqual(items[starts[1]].count(mark), 1)
        self.assertEqual(items[starts[0]].count(mark), 0)
        self.assertLessEqual(self.mod.display_width(items[19]), 90)
        self.assertEqual(len(self.mod.expand_section_lines(sections[2], 90)), 3)
        for row in items:
            self.assertLessEqual(self.mod.display_width(row), 90)

    def test_build_step_sections_for_end_step(self):
        sdir = self.mod.start_session("s1")
        step_dir = sdir / "1"
        step_dir.mkdir(parents=True)
        (step_dir / "block.sh").write_text("echo hi\n", encoding="utf-8")
        out = step_dir / "out"
        out.write_text("[s1/1] START\nhi\n[s1/1] END (1ms)\n", encoding="utf-8")
        (step_dir / "plan.md").write_text("Say hi.\n", encoding="utf-8")
        (step_dir / self.mod.STEP_PROMPT_FILE).write_text("next?\n", encoding="utf-8")
        with unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((100, 30))):
            sections = self.mod.build_step_sections(
                kind="END STEP", label="s1/1", cols=100, sdir=sdir, out_path=out, script_path=None,
                rc=0, duration_s=None, op_timings=None, failed_step=None, summary=None, findings=None,
                note="", sandbox_mode=None, extra_lines=None, edited=None,
            )
        self.assertEqual([s["name"] for s in sections], ["Headers", "Reasoning", "Script", "Output", "Prompt"])
        by_name = {s["name"]: s for s in sections}
        self.assertEqual(by_name["Reasoning"]["lines"], ["  Say hi."])
        self.assertEqual(by_name["Output"]["lines"], ["  hi"])
        self.assertEqual(by_name["Prompt"]["lines"], ["  next?"])
        self.assertEqual(by_name["Prompt"]["edit"], step_dir / self.mod.STEP_PROMPT_FILE)
        self.assertEqual(by_name["Script"]["edit"], step_dir / "block.sh")
        self.assertIsNone(by_name["Reasoning"]["edit"])
        self.assertTrue(str(by_name["Output"]["title"]).startswith("Output ("))

    def test_info_sections_navigation_prompt_creation_and_start_step_focus(self):
        sdir = self.mod.start_session("s1")
        step_dir = sdir / "1"
        step_dir.mkdir(parents=True)
        block = step_dir / "block.sh"
        block.write_text("echo hi\n", encoding="utf-8")
        out = step_dir / "out"
        out.write_text("[s1/1] START\nhi\n[s1/1] END (1ms)\n", encoding="utf-8")
        (step_dir / "plan.md").write_text("Say hi.\n", encoding="utf-8")
        mark = "▶" if self.mod._supports_utf8() else ">"

        def run(keys: list[str], **kw):
            it = iter(keys)
            buf = io.StringIO()
            with unittest.mock.patch.object(self.mod, "_read_pager_key", side_effect=lambda *a, **k: next(it)), \
                 unittest.mock.patch.object(self.mod, "_term_size", return_value=(100, 30)):
                res = self.mod._show_info_fullscreen(
                    title_kind="END STEP", label="s1/1", tty_r=io.StringIO(), tty_w=buf,
                    sdir=sdir, out_path=out, edit_target=out, rc=0, allow_copy=True, **kw,
                )
            frames = [self.mod.ANSI_RE.sub("", fr) for fr in buf.getvalue().split("\x1b[H")[1:]]
            return res, frames

        # Tab / Shift-Tab cycle with wrap-around, Enter expands, Esc returns to overview, y copies
        res, frames = run(["tab", "backtab", "backtab", "enter", "back", "copy"])
        self.assertEqual(res["action"], "copy")
        self.assertEqual(frames[0].count(f"{mark} Headers"), 1)
        self.assertEqual(frames[0].count("p(rompt)"), 1)
        self.assertEqual(frames[1].count(f"{mark} Reasoning"), 1)
        self.assertEqual(frames[3].count(f"{mark} Output"), 1)
        self.assertEqual(frames[4].count("Esc: overview"), 1)
        self.assertEqual(frames[4].count("  hi"), 1)
        self.assertEqual(frames[5].count("Tab: section"), 1)

        # focus_section opens the expanded section directly
        res_focus, frames_focus = run(["back", "back"], focus_section="Reasoning")
        self.assertEqual(res_focus["action"], "back")
        self.assertEqual(frames_focus[0].count(f"{mark} Reasoning"), 1)
        self.assertEqual(frames_focus[0].count("Say hi."), 1)
        self.assertEqual(frames_focus[0].count("Esc: overview"), 1)

        # p without a saved prompt creates prompt.md and adds the Prompt section
        def stub_editor(p, _r, _w):
            p.write_text("what next?\n", encoding="utf-8")

        with unittest.mock.patch.object(self.mod, "open_script_in_editor", side_effect=stub_editor):
            res_p, frames_p = run(["prompt", "prompt", "back", "back"])
        self.assertTrue(res_p["edited"])
        self.assertEqual((step_dir / self.mod.STEP_PROMPT_FILE).read_text(encoding="utf-8"), "what next?\n")
        self.assertEqual(frames_p[0].count("Prompt ("), 0)
        self.assertEqual(frames_p[1].count("Prompt ("), 1)
        self.assertEqual(frames_p[2].count(f"{mark} Prompt"), 1)
        self.assertEqual(frames_p[2].count("what next?"), 1)

        # r on START STEP opens i(nfo) focused on Reasoning
        fake_stdout = io.StringIO()
        fake_stdout.isatty = lambda: True  # type: ignore[method-assign]
        summary = self.mod.summarize_script_actions("echo hi\n")
        with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
             unittest.mock.patch.object(self.mod, "open_tty", return_value=(io.StringIO(), io.StringIO("r\nn\n"))), \
             unittest.mock.patch.object(self.mod, "_show_info_fullscreen", return_value={}) as mock_info, \
             unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((100, 30))), \
             unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
            approved, _ = self.mod.confirm_execution("s1/1", "echo hi\n", summary=summary, script_path=block)
        self.assertFalse(approved)
        self.assertEqual(mock_info.call_args[1]["focus_section"], "Reasoning")

    def test_pager_keys_split_enter_copy_and_section_hotkeys(self):
        parse = self.mod._parse_pager_line
        self.assertEqual(parse("\n"), "enter")
        self.assertEqual(parse(""), "back")
        self.assertEqual(parse("y\n"), "copy")
        self.assertEqual(parse("h\n"), "headers")
        self.assertEqual(parse("r\n"), "reasoning")
        self.assertEqual(parse("\x1b[Z\n"), "backtab")


class TestStepSectionNames(RunBlockTestCase):
    def test_start_step_adds_existing_output_sections(self):
        names = self.mod.step_section_names
        self.assertEqual(names("START STEP", False), ["Headers", "Reasoning", "Script"])
        self.assertEqual(names("START STEP", True), ["Headers", "Reasoning", "Script"])
        self.assertEqual(names("START STEP", False, True), ["Headers", "Reasoning", "Script", "Output"])
        self.assertEqual(names("START STEP", True, True), ["Headers", "Reasoning", "Script", "Output", "Prompt"])


class TestHeaderTimestamps(RunBlockTestCase):
    def test_timestamps_split_between_session_and_step_columns(self):
        left, right = self.mod.split_header_columns(
            [
                "Session: s1",
                "Created: 2026-01-02T03:04:05Z",
                "Step: s1/1",
                "Started: 2026-01-02T03:05:00Z",
                "Stats: 2 lines · 10 chars · 1.0s",
            ],
            None,
        )
        self.assertEqual([ln.split(":", 1)[0] for ln in left], ["Session", "Created"])
        self.assertEqual([ln.split(":", 1)[0] for ln in right], ["Step", "Started", "Stats"])

    def test_step_headers_surface_session_created_and_step_timing(self):
        sdir = self.tmp / "s1"
        step_dir = sdir / "1"
        step_dir.mkdir(parents=True)
        self.mod.write_session_meta(sdir, [("Session", "s1")])
        out = step_dir / "out"
        out.write_text("[s1/1] START\nhello\n[s1/1] END (1.0s)\n", encoding="utf-8")
        self.mod.write_step_meta(step_dir, duration_ms=1000, exit_code=0)
        with unittest.mock.patch.object(self.mod, "_use_color", return_value=False):
            sections = self.mod.build_step_sections(
                kind="END STEP", label="s1/1", cols=140, sdir=sdir, out_path=out, script_path=None,
                rc=None, duration_s=None, op_timings=None, failed_step=None, summary=None,
                findings=None, note="", sandbox_mode=None, extra_lines=None, edited=None,
            )
        hdr = [str(ln) for ln in sections[0]["lines"]]
        self.assertEqual(len([ln for ln in hdr if "Created: " in ln]), 1)
        self.assertEqual(len([ln for ln in hdr if "Started: " in ln]), 1)
        self.assertEqual(len([ln for ln in hdr if re.search(r"Stats: +3 lines · .* · 1\.0s", ln)]), 1)


if __name__ == "__main__":
    unittest.main()
