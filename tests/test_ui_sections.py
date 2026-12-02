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
    def test_reasoning_section_renders_markdown_with_hanging_indents(self):
        sdir = self.mod.start_session("s1")
        step_dir = sdir / "1"
        step_dir.mkdir(parents=True)
        script = step_dir / "block.sh"
        script.write_text("echo hi\n", encoding="utf-8")
        (step_dir / "plan.md").write_text(
            "1. Run the full unit test suite now and verify every module\n"
            "   - keep snake_case_name and other_long_identifier_value intact\n",
            encoding="utf-8",
        )
        with unittest.mock.patch.object(self.mod, "_supports_utf8", return_value=True):
            sections = self.mod.build_step_sections(
                kind="START STEP", label="s1/1", cols=40, sdir=sdir, out_path=None, script_path=script,
                rc=None, duration_s=None, op_timings=None, failed_step=None, summary=None, findings=None,
                note="", sandbox_mode=None, extra_lines=None, edited=None,
            )
        by_name = {s["name"]: s for s in sections}
        self.assertEqual(by_name["Reasoning"]["lines"], [
            "  1. Run the full unit test suite now",
            "     and verify every module",
            "     • keep snake_case_name and",
            "       other_long_identifier_value",
            "       intact",
        ])

    def test_section_names_per_card_kind(self):
        names = self.mod.step_section_names
        self.assertEqual(names("START STEP", True), ["Headers", "Reasoning", "Script"])
        self.assertEqual(names("END STEP", False), ["Headers", "Reasoning", "Script", "Output", "Log"])
        self.assertEqual(names("END STEP", True), ["Headers", "Reasoning", "Script", "Output", "Log", "Prompt"])
        self.assertEqual(names("NOT RUN", True), ["Headers", "Script", "Output", "Log"])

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

    def test_overview_separates_caps_and_splits_script_output(self):
        body = [f"  line{i}" for i in range(1, 31)]
        sections = [
            {"name": "Script", "title": "Script", "lines": body, "edit": None},
            {"name": "Output", "title": "Output", "lines": body, "edit": None},
            {"name": "Log", "title": "Log", "lines": body, "edit": None},
            {"name": "Prompt", "title": "Prompt", "lines": ["  " + "w" * 200], "edit": None},
        ]
        mark = "▶" if self.mod._supports_utf8() else ">"
        sep = "│" if self.mod._supports_utf8() else "|"
        items, starts = self.mod.render_sections_overview(sections, 1, 90, 24)
        self.assertEqual(starts, [0, 0, 10, 20])
        self.assertEqual([items[9], items[19]], ["", ""])
        self.assertEqual(items[0].count(sep), 1)
        self.assertEqual(items[0].count(mark), 1)
        self.assertGreater(items[0].index(mark), items[0].index("Script"))
        left, right = items[1].split(f" {sep} ")
        self.assertEqual((left.rstrip(), right), ("  line1", "  line1"))
        self.assertEqual(items[8].count("... +23 more"), 2)
        self.assertEqual(items[11], "  ... +23 more")
        self.assertEqual(items[12:19], body[-7:])
        for row in items:
            with self.subTest(row=row):
                self.assertLessEqual(self.mod.display_width(row), 90)

        stacked, stacked_starts = self.mod.render_sections_overview(sections, 0, 70, 24)
        self.assertEqual(stacked_starts, [0, 10, 20, 30])
        self.assertEqual(stacked[1:8], body[:7])
        self.assertEqual([stacked[9], stacked[19], stacked[29]], ["", "", ""])
        self.assertTrue(all(sep not in row for row in stacked))
        self.assertEqual(len(self.mod.expand_section_lines(sections[3], 90)), 3)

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
        self.assertEqual([s["name"] for s in sections], ["Headers", "Reasoning", "Script", "Output", "Log", "Prompt"])
        by_name = {s["name"]: s for s in sections}
        self.assertEqual(by_name["Reasoning"]["lines"], ["  Say hi."])
        self.assertEqual(by_name["Script"]["full"], ["  echo hi"])
        self.assertEqual(by_name["Output"]["lines"], ["  (no operation timings)"])
        self.assertEqual(by_name["Output"]["full"], ["  hi"])
        self.assertEqual(by_name["Log"]["lines"], ["  hi"])
        self.assertIsNone(by_name["Log"]["full"])
        self.assertEqual(by_name["Log"]["edit"], out)
        self.assertEqual(by_name["Prompt"]["lines"], ["  next?"])
        self.assertEqual(by_name["Prompt"]["edit"], step_dir / self.mod.STEP_PROMPT_FILE)
        self.assertEqual(by_name["Script"]["edit"], step_dir / "block.sh")
        self.assertIsNone(by_name["Reasoning"]["edit"])
        self.assertTrue(str(by_name["Output"]["title"]).startswith("Output ("))
        self.assertTrue(str(by_name["Log"]["title"]).startswith("Log ("))

    def test_script_and_output_sections_show_distinct_operation_tables(self):
        sdir = self.mod.start_session("s1")
        step_dir = sdir / "1"
        step_dir.mkdir(parents=True)
        (step_dir / "block.sh").write_text("ls -la\n", encoding="utf-8")
        out = step_dir / "out"
        out.write_text("[s1/1] START\nfile1\n[s1/1] END (5ms)\n", encoding="utf-8")
        timings = [{"step": 1, "tag": "read", "desc": "ls -la", "duration_ms": 5, "out_line_start": 2, "out_line_end": 2}]
        with unittest.mock.patch.object(self.mod, "_use_color", return_value=False):
            sections = self.mod.build_step_sections(
                kind="END STEP", label="s1/1", cols=100, sdir=sdir, out_path=out, script_path=None,
                rc=0, duration_s=None, op_timings=timings, failed_step=None, summary=None, findings=None,
                note="", sandbox_mode=None, extra_lines=None, edited=None,
            )
        by_name = {s["name"]: s for s in sections}
        script_rows = [self.mod.ANSI_RE.sub("", str(ln)) for ln in by_name["Script"]["lines"]]
        output_rows = [self.mod.ANSI_RE.sub("", str(ln)) for ln in by_name["Output"]["lines"]]
        self.assertEqual(sum("TIME" in row for row in script_rows), 0)
        self.assertEqual(sum("TIME" in row for row in output_rows), 1)
        self.assertEqual(len(self.mod._find_selectable_part_rows(script_rows)), 1)
        self.assertEqual(len(self.mod._find_selectable_part_rows(output_rows)), 1)
        self.assertEqual(by_name["Log"]["lines"], ["  file1"])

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

        # Tab no longer cycles sections; direct hotkeys expand, Tab toggles Parts <-> Full, Esc returns, y copies
        res, frames = run(["tab", "output", "tab", "back", "log", "back", "enter", "back", "copy"])
        self.assertEqual(res["action"], "copy")
        self.assertEqual(len(frames), 9)
        for idx in (0, 1):
            with self.subTest(frame=idx):
                self.assertEqual(frames[idx].count(f"{mark} Headers"), 1)
                self.assertEqual(frames[idx].count("Tab: section"), 0)
                self.assertEqual(frames[idx].count("v(iew)"), 0)
        self.assertEqual(frames[0].count("p(rompt)"), 1)
        self.assertEqual(frames[0].count("Enter/h/r/s/o/l: expand"), 1)
        self.assertEqual(frames[2].count("(no operation timings)"), 1)
        self.assertEqual(frames[2].count("Tab: full"), 1)
        self.assertEqual(frames[3].count("  hi"), 1)
        self.assertEqual(frames[3].count("Tab: parts"), 1)
        self.assertEqual(frames[4].count(f"{mark} Output"), 1)
        self.assertEqual(frames[5].count(f"{mark} Log"), 1)
        self.assertEqual(frames[5].count("Esc: overview"), 1)
        self.assertEqual(frames[6].count(f"{mark} Log"), 1)
        self.assertEqual(frames[7].count("Esc: overview"), 1)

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
        prompt_file = step_dir / self.mod.STEP_PROMPT_FILE
        self.assertTrue(res_p["edited"])
        self.assertEqual(prompt_file.read_text(encoding="utf-8"), "what next?\n")
        self.assertEqual(frames_p[0].count("Prompt ("), 0)
        self.assertEqual(frames_p[1].count("Prompt ("), 1)
        self.assertEqual(frames_p[2].count(f"{mark} Prompt"), 1)
        self.assertEqual(frames_p[2].count("what next?"), 1)
        self.assertEqual(frames_p[2].count("d(elete)"), 1)

        # d inside the expanded Prompt asks for confirmation; Esc cancels, y deletes and drops the section
        res_d, frames_d = run(["prompt", "delete", "esc", "delete", "copy", "back"])
        self.assertEqual(res_d["action"], "back")
        self.assertTrue(res_d["edited"])
        self.assertFalse(prompt_file.exists())
        self.assertEqual(frames_d[0].count("Prompt ("), 1)
        self.assertEqual(frames_d[2].count("Delete prompt? [y/N]"), 1)
        self.assertEqual(frames_d[3].count("Delete prompt? [y/N]"), 0)
        self.assertEqual(frames_d[3].count("what next?"), 1)
        self.assertEqual(frames_d[4].count("Delete prompt? [y/N]"), 1)
        self.assertEqual(frames_d[5].count("Prompt ("), 0)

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
        self.assertEqual(parse("l\n"), "log")
        self.assertEqual(parse("d\n"), "delete")
        self.assertEqual(parse("v\n"), "back")
        self.assertEqual(parse("\x1b[Z\n"), "back")

    def test_sections_search_cycles_matches_and_esc_clears(self):
        sdir = self.mod.start_session("s1")
        step_dir = sdir / "1"
        step_dir.mkdir(parents=True)
        script = step_dir / "block.sh"
        script.write_text("echo hello\n", encoding="utf-8")
        out = step_dir / "out"
        out.write_text("hello world\nhello again\n", encoding="utf-8")
        keys = iter(["search", "next_part", "esc", "esc"])
        buf = io.StringIO()
        with unittest.mock.patch.object(self.mod, "_read_pager_key", side_effect=lambda *a, **k: next(keys)), \
             unittest.mock.patch.object(self.mod, "_prompt_search_query", return_value="hello"), \
             unittest.mock.patch.object(self.mod, "_term_size", return_value=(100, 30)):
            res = self.mod._show_info_view(
                title_kind="END STEP", label="s1/1", tty_r=io.StringIO(), tty_w=buf,
                sdir=sdir, out_path=out, script_path=script, rc=0,
            )
        self.assertEqual(res["action"], "back")
        shown = self.mod.ANSI_RE.sub("", buf.getvalue())
        self.assertEqual(len(re.findall(r"/hello 1/\d+", shown)), 1)
        self.assertEqual(len(re.findall(r"/hello 2/\d+", shown)), 1)

    def test_section_layout_caps_split_and_overview_hits(self):
        lay = self.mod.SectionLayout()
        self.assertEqual(lay.cap_for("Log", 30), 10)
        lay.set_cap("Log", 1, 30)
        self.assertEqual(lay.cap_for("Log", 30), 2)
        lay.set_cap("Log", 100, 30)
        self.assertEqual(lay.cap_for("Log", 30), 28)
        lay.move_split(50)
        self.assertEqual(lay.split_pct, 80)
        lay.move_split(-100)
        self.assertEqual(lay.split_pct, 20)
        lay.split_from_x(50, 100)
        self.assertEqual(lay.split_pct, 50)
        starts = [0, 4, 9, 9, 15]
        hit = self.mod._overview_hit
        with unittest.mock.patch.object(self.mod, "_supports_utf8", return_value=True):
            self.assertEqual(self.mod._split_widths(103, 50), (50, 50))
            self.assertEqual(hit(starts, 9, 5, 100, 50), (2, True))
            self.assertEqual(hit(starts, 9, 80, 100, 50), (3, True))
            self.assertEqual(hit(starts, 12, 10, 100, 50), (2, False))
            self.assertEqual(hit(starts, 16, 1, 100, 50), (4, False))
            self.assertIsNone(hit(starts, -1, 1, 100, 50))

    def test_overview_renders_custom_caps_and_split(self):
        body = [f"  line{i}" for i in range(20)]
        secs = [{"name": n, "title": n, "lines": body, "edit": None} for n in ("Headers", "Script", "Output", "Log")]
        lay = self.mod.SectionLayout()
        lay.set_cap("Log", 5, 30)
        lay.split_pct = 30
        with unittest.mock.patch.object(self.mod, "_supports_utf8", return_value=True), \
             unittest.mock.patch.object(self.mod, "_use_color", return_value=False):
            items, starts = self.mod.render_sections_overview(secs, 0, 100, 30, lay)
            left_w = self.mod._split_widths(100, 30)[0]
        self.assertEqual(starts[1], starts[2])
        self.assertEqual(len(items) - starts[3] - 1, 5)
        self.assertEqual(items[starts[1]].index("│"), left_w + 1)

    def _mouse_session(self):
        sdir = self.mod.start_session("s1")
        step_dir = sdir / "1"
        step_dir.mkdir(parents=True)
        script = step_dir / "block.sh"
        script.write_text("ls -la\n", encoding="utf-8")
        out = step_dir / "out"
        out.write_text("[s1/1] START\nfile1\n[s1/1] END (5ms)\n", encoding="utf-8")
        sections = self.mod.build_step_sections(
            kind="END STEP", label="s1/1", cols=100, sdir=sdir, out_path=out, script_path=script,
            rc=0, duration_s=None, op_timings=self._mouse_timings(), failed_step=None, summary=None,
            findings=None, note="", sandbox_mode=None, extra_lines=None, edited=None,
        )
        return sdir, script, out, sections

    def _mouse_timings(self):
        return [{"step": 1, "tag": "read", "desc": "ls -la", "duration_ms": 5, "out_line_start": 2, "out_line_end": 2}]

    def _run_mouse_keys(self, sdir, script, out, keys):
        it = iter(keys)
        buf = io.StringIO()
        with unittest.mock.patch.object(self.mod, "_read_pager_key", side_effect=lambda *a, **k: next(it)), \
             unittest.mock.patch.object(self.mod, "_term_size", return_value=(100, 60)):
            res = self.mod._show_info_view(
                title_kind="END STEP", label="s1/1", tty_r=io.StringIO(), tty_w=buf,
                sdir=sdir, out_path=out, script_path=script, rc=0, op_timings=self._mouse_timings(),
            )
        self.assertEqual(res["action"], "back")
        raw = buf.getvalue()
        self.assertEqual(raw.count(self.mod._MOUSE_ON), 1)
        self.assertTrue(raw.endswith(self.mod._MOUSE_OFF + "\033[?25h\033[?1049l"))
        return [self.mod.ANSI_RE.sub("", fr) for fr in raw.split("\x1b[H")[1:]]

    def test_sections_mouse_click_expands_and_drag_moves_split(self):
        with unittest.mock.patch.object(self.mod, "_supports_utf8", return_value=True), \
             unittest.mock.patch.object(self.mod, "_use_color", return_value=False):
            sdir, script, out, sections = self._mouse_session()
            names = [s["name"] for s in sections]
            _, starts = self.mod.render_sections_overview(sections, 0, 100, 60)
            log_y = starts[names.index("Log")] + 2
            frames = self._run_mouse_keys(
                sdir, script, out, [f"mouse:press:5:{log_y}", f"mouse:release:5:{log_y}", "back", "back"]
            )
            expanded = [fr for fr in frames if "Esc: overview" in fr]
            self.assertEqual(len(expanded), 1)
            self.assertEqual(expanded[0].count("▶ Log"), 1)

            pair_y = starts[names.index("Script")] + 2
            frames = self._run_mouse_keys(
                sdir, script, out,
                [f"mouse:press:50:{pair_y}", f"mouse:drag:30:{pair_y}", f"mouse:release:30:{pair_y}", "back"],
            )
            rules = [ln for ln in frames[-1].split("\r\n") if ln.startswith(("──", "━━")) and "│" in ln]
            self.assertEqual(len(rules), 1)
            self.assertEqual(rules[0].index("│"), self.mod._split_widths(100, 30)[0] + 1)

    def test_sections_mouse_click_on_part_row_opens_operation(self):
        with unittest.mock.patch.object(self.mod, "_supports_utf8", return_value=True), \
             unittest.mock.patch.object(self.mod, "_use_color", return_value=False):
            sdir, script, out, sections = self._mouse_session()
            by_name = {s["name"]: s for s in sections}
            rows = self.mod._find_selectable_part_rows(self.mod.expand_section_lines(by_name["Script"], 100))
            self.assertEqual(len(rows), 1)
            part_y = rows[0][1] + 3
            frames = self._run_mouse_keys(
                sdir, script, out, ["script", "mouse:press:3:1", f"mouse:press:3:{part_y}", "back", "back", "back"]
            )
        self.assertEqual(sum("PART 1/1 · s1/1" in fr for fr in frames), 1)


class TestStepSectionNames(RunBlockTestCase):
    def test_start_step_adds_existing_output_sections(self):
        names = self.mod.step_section_names
        self.assertEqual(names("START STEP", False), ["Headers", "Reasoning", "Script"])
        self.assertEqual(names("START STEP", True), ["Headers", "Reasoning", "Script"])
        self.assertEqual(names("START STEP", False, True), ["Headers", "Reasoning", "Script", "Output", "Log"])
        self.assertEqual(names("START STEP", True, True), ["Headers", "Reasoning", "Script", "Output", "Log", "Prompt"])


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
