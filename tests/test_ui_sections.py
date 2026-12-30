#!/usr/bin/env python3
"""Offline unit tests for src/ui_sections.py: step sections, horizontal panels, focus, and part cursor."""

import contextlib
import io
import json
import os
import re
import types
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

    def test_section_names_and_panels(self):
        head = ["Session Headers", "Step Headers"]
        self.assertEqual(
            list(self.mod.STEP_SECTION_NAMES),
            [*head, "Reasoning", "Script", "Output", "Input Log", "Output Log", "Prompt"],
        )
        panels = self.mod.step_panels([{"name": n} for n in self.mod.STEP_SECTION_NAMES])
        self.assertEqual([p["name"] for p in panels], ["Headers", "Reasoning", "Script", "Input Log", "Output Log", "Prompt"])
        self.assertEqual([len(p["subs"]) for p in panels], [2, 1, 2, 1, 1, 1])
        self.assertEqual(
            self.mod.LOG_PANELS, {"Input Log": ("input", "part_in", "response"), "Output Log": ("output", "part_out", "request"),
             "Bundle Log": ("bundle", "part_bundle")}
        )

    def test_ribbon_cards_fill_width_and_window_sections(self):
        sdir = self.mod.start_session("s1")
        step_dir = sdir / "1"
        step_dir.mkdir(parents=True)
        (step_dir / "block.sh").write_text("echo hi\n", encoding="utf-8")
        out = step_dir / "out"
        out.write_text("[s1/1] START\n" + "".join(f"line{i:02d}\n" for i in range(1, 51)) + "[s1/1] END (1ms)\n", encoding="utf-8")

        def frame(cols: int, rows: int) -> list[str]:
            it = iter(["back"])
            buf = io.StringIO()
            with unittest.mock.patch.object(self.mod, "_read_pager_key", side_effect=lambda *a, **k: next(it)), \
                 unittest.mock.patch.object(self.mod, "_supports_utf8", return_value=True), \
                 unittest.mock.patch.object(self.mod, "_term_size", return_value=(cols, rows)):
                self.mod._show_info_fullscreen(
                    title_kind="END STEP", label="s1/1", tty_r=io.StringIO(), tty_w=buf,
                    sdir=sdir, out_path=out, edit_target=out, rc=0, allow_copy=True,
                )
            return self.mod.ANSI_RE.sub("", buf.getvalue().split("\x1b[H")[1]).split("\r\n")

        def row_of(lines: list[str], text: str) -> int:
            return next(i for i, ln in enumerate(lines) if text in ln)

        lines = frame(161, 30)
        self.assertEqual(len(lines), 30)
        for ln in lines:
            with self.subTest(row=ln):
                self.assertLessEqual(self.mod.display_width(ln), 161)
        self.assertTrue(lines[0].startswith("[s1]"))
        self.assertEqual("\n".join(lines[:2]).count("context: ~"), 1)
        self.assertEqual("\n".join(lines).count("Step 1: Input"), 0)
        card_row = row_of(lines, "[1] Step 1: Output [LATEST] · ok")
        self.assertEqual(row_of(lines, "1:out"), card_row - 1)
        self.assertEqual(lines[card_row - 1].count("1:in"), 1)
        self.assertTrue(lines[-2].startswith("╰") and lines[-2].endswith("╯"))
        joined = "\n".join(lines)
        self.assertEqual((joined.count("line50"), joined.count("line01")), (1, 0))
        self.assertEqual(len(re.findall(r"\d+-50/50", joined)), 1)
        self.assertEqual(joined.count("▰"), 0)

        # panels keep their rows when a prompt appears
        (step_dir / self.mod.STEP_PROMPT_FILE).write_text("next please\n", encoding="utf-8")
        with_prompt = frame(161, 30)
        self.assertEqual(row_of(with_prompt, "├─ p(rompt)"), row_of(lines, "├─ p(rompt)"))
        self.assertEqual("\n".join(with_prompt).count("next please"), 1)

        # narrow terminals show the same single card
        narrow = frame(100, 30)
        self.assertEqual(len(narrow), 30)
        self.assertEqual("\n".join(narrow).count("Step 1: Input"), 0)
        self.assertEqual("\n".join(narrow).count("[1] Step 1: Output [LATEST]"), 1)
        self.assertLessEqual(max(self.mod.display_width(ln) for ln in narrow), 100)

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
        self.assertEqual(
            [s["name"] for s in sections],
            ["Session Headers", "Step Headers", "Reasoning", "Script", "Output", "Input Log", "Output Log", "Prompt"],
        )
        by_name = {s["name"]: s for s in sections}
        self.assertEqual(by_name["Reasoning"]["lines"], ["  Say hi."])
        self.assertEqual(by_name["Script"]["full"], ["  echo hi"])
        self.assertEqual(by_name["Output"]["lines"], ["  (no operation timings)"])
        self.assertEqual(by_name["Output"]["full"], ["  hi"])
        self.assertEqual(by_name["Output Log"]["lines"], ["  hi"])
        self.assertIsNone(by_name["Output Log"]["full"])
        self.assertEqual(by_name["Output Log"]["edit"], out)
        self.assertEqual(by_name["Prompt"]["lines"], ["  next?"])
        self.assertEqual(by_name["Prompt"]["edit"], step_dir / self.mod.STEP_PROMPT_FILE)
        self.assertEqual(by_name["Script"]["edit"], step_dir / "block.sh")
        self.assertEqual(by_name["Reasoning"]["edit"], step_dir / "plan.md")
        self.assertTrue(str(by_name["Output"]["title"]).startswith("Output ("))
        self.assertTrue(str(by_name["Script"]["title"]).startswith("Input ("))
        self.assertTrue(str(by_name["Output Log"]["title"]).startswith("Output Log · [Term] Part Raw ("))
        self.assertEqual(by_name["Input Log"]["lines"], ["  echo hi"])
        self.assertTrue(str(by_name["Input Log"]["title"]).startswith("Input Log · [Script] Part Raw ("))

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
        self.assertEqual(by_name["Output Log"]["lines"], ["  ▸ [1/1] [read] ls -la · ✓ 5ms", "  file1"])

    def test_card_panel_hotkeys_expand_fullscreen_prompt_and_esc(self):
        sdir = self.mod.start_session("s1")
        step_dir = sdir / "1"
        step_dir.mkdir(parents=True)
        block = step_dir / "block.sh"
        block.write_text("echo hi\n", encoding="utf-8")
        out = step_dir / "out"
        out.write_text("[s1/1] START\nhi\n[s1/1] END (1ms)\n", encoding="utf-8")
        (step_dir / "plan.md").write_text("Say hi.\n", encoding="utf-8")

        def run(keys: list[str], **kw):
            it = iter(keys)
            buf = io.StringIO()
            with unittest.mock.patch.object(self.mod, "_read_pager_key", side_effect=lambda *a, **k: next(it)), \
                 unittest.mock.patch.object(self.mod, "_supports_utf8", return_value=True), \
                 unittest.mock.patch.object(self.mod, "_term_size", return_value=(161, 60)):
                res = self.mod._show_info_fullscreen(
                    title_kind="END STEP", label="s1/1", tty_r=io.StringIO(), tty_w=buf,
                    sdir=sdir, out_path=out, edit_target=out, rc=0, allow_copy=True, **kw,
                )
            frames = [self.mod.ANSI_RE.sub("", fr) for fr in buf.getvalue().split("\x1b[H")[1:]]
            return res, frames

        # the parts table of the head card holds focus; l focuses its Log, f / h expand it, Esc returns; [ moves to
        # the Input card, r focuses r(easoning), Enter expands it, Esc closes it, Tab / Shift-Tab cycle
        # panels, ] goes back to the Output card; there is no a(ctions) panel; Esc at the top level asks to leave
        # and Esc inside that confirmation stays
        keys = ["log", "expand", "esc", "headers", "esc", "hist_prev", "reasoning", "enter", "esc", "esc", "esc",
                "tab", "tab", "shift_tab", "hist_next", "copy", "back"]
        res, frames = run(keys)
        self.assertEqual(res["action"], "back")
        self.assertEqual(len(frames), len(keys))
        for title, count in (("Step 1: Input", 0), ("[1] Step 1: Output [LATEST]", 1), ("╭─ r(esult)", 1),
                             ("├─ l(og) · [Term] Part Raw", 1), ("├─ p(rompt)", 1), ("a(ctions)", 0)):
            with self.subTest(title=title):
                self.assertEqual(frames[0].count(title), count)
        self.assertEqual(frames[0].count("Session Headers"), 0)
        self.assertEqual(frames[0].count("b/r/s/l/p/a: panel"), 0)
        self.assertEqual(frames[1].count("f/Enter: expand"), 1)
        self.assertEqual((frames[2].count("Esc: back"), frames[2].count("Step 1: Output")), (1, 0))
        self.assertEqual(frames[2].count("── Output Log · [Term] Part Raw ("), 1)
        self.assertEqual(frames[3].count("q: quit"), 1)
        self.assertEqual([frames[4].count(t) for t in ("── Session Headers", "── Step Headers", "Esc: back")], [1, 1, 1])
        self.assertEqual(frames[5].count("[1] Step 1: Output"), 1)
        for title in ("[1] Step 1: Input", "╭─ r(easoning)", "├─ s(cript)", "├─ l(og) · "):
            with self.subTest(title=title):
                self.assertEqual(frames[6].count(title), 1)
        self.assertEqual(frames[7].count("f/Enter: expand"), 1)
        self.assertGreaterEqual(frames[8].count("Say hi."), 1)
        self.assertEqual((frames[8].count("Esc: back"), frames[8].count("├─ s(cript)")), (1, 0))
        self.assertEqual(frames[9].count("├─ s(cript)"), 1)
        # Esc at the top level asks to leave; Esc inside the confirmation stays and keeps the focus
        self.assertEqual([fr.count(self.mod.LEAVE_CONFIRM) for fr in frames[8:12]], [0, 0, 1, 0])
        self.assertEqual(frames[10].count("[1] Step 1: Input"), 1)
        self.assertEqual((frames[11].count("f/Enter: expand"), frames[11].count("[1] Step 1: Input")), (1, 1))
        # Tab: Reasoning -> Script -> Log, Shift-Tab back to Script (only a focused Log shows its tab hint)
        self.assertEqual([frames[i].count(self.mod.LOG_VIEW_HINT) for i in (11, 12, 13, 14)], [0, 0, 1, 0])
        self.assertEqual(frames[15].count("[1] Step 1: Output [LATEST]"), 1)

        # focus_section opens that panel fullscreen; back returns to its card, then leaves
        res_focus, frames_focus = run(["back", "back"], focus_section="Reasoning")
        self.assertEqual(res_focus["action"], "back")
        self.assertEqual(frames_focus[0].count("── Reasoning"), 1)
        self.assertGreaterEqual(frames_focus[0].count("Say hi."), 1)
        self.assertEqual(frames_focus[0].count("Esc: back"), 1)
        self.assertEqual(frames_focus[1].count("q: quit"), 1)

        # p focuses p(rompt); e writes prompt.md in the external editor; Enter opens it fullscreen
        def stub_editor(p, _r, _w):
            p.write_text("what next?\n", encoding="utf-8")

        with unittest.mock.patch.object(self.mod, "open_script_in_editor", side_effect=stub_editor):
            res_p, frames_p = run(["prompt", "edit", "enter", "back", "back"])
        prompt_file = step_dir / self.mod.STEP_PROMPT_FILE
        self.assertTrue(res_p["edited"])
        self.assertEqual(prompt_file.read_text(encoding="utf-8"), "what next?\n")
        self.assertEqual([fr.count("(empty · e: write prompt)") for fr in frames_p[:3]], [1, 1, 0])
        self.assertEqual(frames_p[2].count("what next?"), 1)
        self.assertEqual(frames_p[2].count("d(elete)"), 1)
        self.assertEqual([frames_p[3].count(t) for t in ("Esc: back", "what next?", "d(elete)")], [1, 1, 1])
        self.assertEqual(frames_p[4].count("q: quit"), 1)

        # d on the focused Prompt asks for confirmation; Esc cancels, y deletes
        res_d, frames_d = run(["prompt", "delete", "esc", "delete", "copy", "back"])
        self.assertEqual(res_d["action"], "back")
        self.assertTrue(res_d["edited"])
        self.assertFalse(prompt_file.exists())
        self.assertEqual(frames_d[2].count("Delete prompt?"), 1)
        self.assertEqual(frames_d[3].count("Delete prompt?"), 0)
        self.assertEqual(frames_d[3].count("what next?"), 1)
        self.assertEqual(frames_d[4].count("Delete prompt?"), 1)
        self.assertEqual(frames_d[5].count("(empty · e: write prompt)"), 1)

        # h/r/s are not START STEP card keys: r is ignored and n aborts without opening i(nfo)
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
        mock_info.assert_not_called()

    def _log_session(self):
        sdir = self.mod.start_session("s1")
        (sdir / "0").write_text("BUNDLE-CONTEXT\n", encoding="utf-8")
        one = sdir / "1"
        one.mkdir(parents=True)
        (one / "block.sh").write_text("echo hi\n", encoding="utf-8")
        (one / "out").write_text("[s1/1] START\nhi\n[s1/1] END (1ms)\n", encoding="utf-8")
        (one / self.mod.STEP_PROMPT_FILE).write_text("next please\n", encoding="utf-8")
        two = sdir / "2"
        two.mkdir(parents=True)
        (two / "block.sh").write_text("git status -sb\nls -la\n", encoding="utf-8")
        out2 = two / "out"
        out2.write_text("[s1/2] START\ntwo\n[s1/2] END (1ms)\n", encoding="utf-8")
        (two / "plan.md").write_text("Think two.\n", encoding="utf-8")
        (two / self.mod.STEP_REPLY_RAW_FILE).write_text("RAW-REPLY-2\n", encoding="utf-8")
        return sdir, out2

    def test_log_view_texts_resolve_request_response_and_thinking(self):
        sdir, _ = self._log_session()
        req = self.mod.log_view_section(
            "Output Log", "request", label="s1/1", sdir=sdir, step_dir=sdir / "1", script=None,
            out_path=sdir / "1" / "out", out_text="", reasoning="",
        )
        req_text = self.mod.ANSI_RE.sub("", "\n".join(req["lines"]))
        self.assertEqual([req_text.count(t) for t in ("[s1/1] START", "next please", "BUNDLE-CONTEXT")], [1, 1, 0])
        self.assertEqual(self.mod.model_response_text(sdir, "s1/2", sdir / "2"), "RAW-REPLY-2\n")
        self.assertEqual(self.mod.model_response_text(sdir, "s1/1", sdir / "1"), "")
        self.assertEqual(self.mod.model_thinking_text(sdir, "s1/2", "Think two."), "Think two.")


    def test_term_log_parts_interleave_headers_and_keep_unindexed_lines(self):
        sdir = self.mod.start_session("s1")
        step_dir = sdir / "1"
        step_dir.mkdir(parents=True)
        out = step_dir / "out"
        out.write_text("[s1/1] START\npre\na1\na2\nb1\ntrail\n[s1/1] END (1ms)\n", encoding="utf-8")
        ops = [
            {"step": 1, "tag": "exec", "desc": "one", "duration_ms": 5, "out_line_start": 3, "out_line_end": 4},
            {"step": 2, "tag": "exec", "desc": "two", "duration_ms": 1},
            {"step": 3, "tag": "exec", "desc": "three", "duration_ms": 2, "out_line_start": 5, "out_line_end": 5},
        ]
        with unittest.mock.patch.object(self.mod, "_use_color", return_value=False), \
             unittest.mock.patch.object(self.mod, "_supports_utf8", return_value=True):
            pre, blocks, post = self.mod.term_log_parts(
                "s1/1", sdir, None, out, op_timings=ops, failed_step=3
            )
            lines = self.mod.term_log_lines("s1/1", sdir, None, out, op_timings=ops, failed_step=3)
        self.assertEqual((pre, post), (["pre"], ["trail"]))
        self.assertEqual([(n, body) for n, _, body in blocks], [(1, ["a1", "a2"]), (2, []), (3, ["b1"])])
        self.assertTrue(blocks[0][1].startswith("▸ [1/3] [exec] one · ✓ "))
        self.assertTrue(blocks[2][1].startswith("▸ [3/3] [exec] three · ✗ "))
        self.assertEqual(len(lines), 8)
        self.assertEqual(sum(ln.count("[s1/1] END") + ln.count("[s1/1] START") for ln in lines), 0)

    def test_input_part_log_shows_part_text_operations_and_findings(self):
        sdir = self.mod.start_session("s1")
        step_dir = sdir / "1"
        step_dir.mkdir(parents=True)
        script = step_dir / "block.sh"
        script.write_text("ls\nrm -rf build\n", encoding="utf-8")
        view = types.SimpleNamespace(label="s1/1", resolved_sdir=sdir)
        state = self.mod.PanelState()
        state.cursor = 2
        with unittest.mock.patch.object(self.mod, "_use_color", return_value=False), \
             unittest.mock.patch.object(self.mod, "auto_confirm_allow", return_value=frozenset()):
            sec = self.mod.part_log_section(view, state, script, "Input Log")
        self.assertEqual(sec["lines"], [
            "  rm -rf build", "", "  Operations:", "    [write] rm -rf build",
            "  Findings (1):", "    ! [fs-destructive] rm -rf build · line 2",
        ])
        self.assertTrue(sec["title"].endswith(" · #2"))
        self.assertEqual(sec["edit"], script)

    def test_marked_part_rows_keep_margin_marker_when_selected_or_dimmed(self):
        row = "! 2 50.0% 12 3/3 [write]  rm -rf build"
        with unittest.mock.patch.object(self.mod, "_use_color", return_value=False), \
             unittest.mock.patch.object(self.mod, "_supports_utf8", return_value=True):
            self.assertEqual(self.mod._find_selectable_part_rows([row]), [(2, 0)])
            self.assertEqual(self.mod._highlight_selected_part_row(row, 80), "!>2 50.0% 12 3/3 [write]  rm -rf build")
            self.assertEqual(self.mod._dim_part_row(row, 80), "!·2 50.0% 12 3/3 [write]  rm -rf build")
            self.assertEqual(self.mod._highlight_selected_part_row(" " + row[1:], 80), "> 2 50.0% 12 3/3 [write]  rm -rf build")

    def test_log_tabs_are_kept_per_panel(self):
        state = self.mod.PanelState()
        self.mod._set_log_part(state, "Input Log")
        self.mod._cycle_log_tab(state, "Output Log", 1)
        self.assertEqual(state.log_view, {"Input Log": "part_in", "Output Log": "part_out", "Bundle Log": "bundle"})
        self.mod._cycle_log_tab(state, "Output Log", 1)
        self.assertEqual(state.log_view, {"Input Log": "part_in", "Output Log": "request", "Bundle Log": "bundle"})
        self.mod._cycle_log_tab(state, "Output Log", 1)
        self.mod._cycle_log_tab(state, "Input Log", -1)
        self.assertEqual(state.log_view, {"Input Log": "input", "Output Log": "output", "Bundle Log": "bundle"})

    def test_log_panel_tabs_part_enter_and_history_cards(self):
        sdir, out2 = self._log_session()
        keys = ["hist_prev", "log", "right", "right", "esc", "esc", "script", "enter", "back", "hist_first", "hist_next",
                "back"]
        it = iter(keys)
        buf = io.StringIO()
        with unittest.mock.patch.object(self.mod, "_read_pager_key", side_effect=lambda *a, **k: next(it)), \
             unittest.mock.patch.object(self.mod, "_supports_utf8", return_value=True), \
             unittest.mock.patch.object(self.mod, "_term_size", return_value=(100, 60)):
            res = self.mod._show_info_fullscreen(
                title_kind="END STEP", label="s1/2", tty_r=io.StringIO(), tty_w=buf,
                sdir=sdir, out_path=out2, edit_target=out2, rc=0, allow_copy=True,
            )
        frames = [self.mod.ANSI_RE.sub("", fr) for fr in buf.getvalue().split("\x1b[H")[1:]]
        self.assertEqual(res["action"], "back")
        self.assertEqual(frames[0].count("[1] Step 2: Output [LATEST]"), 1)
        self.assertEqual(frames[0].count("l(og) · [Term] Part Raw"), 1)
        self.assertEqual(frames[1].count("[1] Step 2: Input"), 1)
        self.assertEqual(frames[1].count("l(og) · [Script] Part Raw"), 1)
        self.assertEqual([frames[i].count(self.mod.LOG_VIEW_HINT) for i in (1, 2, 3)], [0, 1, 1])
        self.assertEqual(frames[4].count("l(og) · Script Part [Raw]"), 1)
        self.assertEqual(frames[4].count("RAW-REPLY-2"), 1)
        self.assertEqual([frames[i].count(self.mod.LEAVE_CONFIRM) for i in (5, 6)], [1, 0])
        self.assertEqual(frames[7].count("Enter: open part"), 1)
        self.assertEqual(frames[-2].count("[1] Step 0"), 1)
        self.assertEqual(frames[-1].count("[1] Step 1: Input"), 1)
        self.assertGreaterEqual(frames[-1].count("echo hi"), 1)

    def test_goto_prompt_jumps_cancels_and_reports_unknown_targets(self):
        sdir = self.mod.start_session("s1")
        for step in ("1", "2"):
            step_dir = sdir / step
            step_dir.mkdir(parents=True)
            (step_dir / "block.sh").write_text(f"echo {step}\n", encoding="utf-8")
            (step_dir / "out").write_text(f"[s1/{step}] START\n{step}\n[s1/{step}] END (1ms)\n", encoding="utf-8")
        out = sdir / "2" / "out"
        keys = iter(["goto", "goto", "goto", "goto", "esc", "enter"])
        buf = io.StringIO()
        with unittest.mock.patch.object(self.mod, "_read_pager_key", side_effect=lambda *a, **k: next(keys)), \
             unittest.mock.patch.object(self.mod, "_supports_utf8", return_value=True), \
             unittest.mock.patch.object(self.mod, "_term_size", return_value=(100, 30)):
            res = self.mod._show_info_fullscreen(
                title_kind="END STEP", label="s1/2", tty_r=io.StringIO("1o\n9\n\n1\n"), tty_w=buf,
                sdir=sdir, out_path=out, edit_target=out, rc=0, allow_copy=True,
            )
        self.assertEqual(res["action"], "back")
        raw = buf.getvalue()
        self.assertEqual(raw.count("Go to: "), 4)
        frames = [self.mod.ANSI_RE.sub("", fr) for fr in raw.split("\x1b[H")[1:]]
        self.assertEqual(len(frames), 6)
        self.assertEqual(frames[0].count("[1] Step 2: Output [LATEST]"), 1)
        self.assertEqual([frames[i].count("[1] Step 1: Output") for i in (1, 2, 3)], [1, 1, 1])
        self.assertEqual([frames[i].count("Unknown card: 9") for i in (1, 2)], [0, 1])
        self.assertEqual([frames[i].count("[1] Step 1: Input") for i in (4, 5)], [1, 1])
        self.assertEqual(frames[5].count(self.mod.LEAVE_CONFIRM), 1)

    def test_pager_keys_split_enter_copy_and_section_hotkeys(self):
        parse = self.mod._parse_pager_line
        self.assertEqual(parse("\n"), "enter")
        self.assertEqual(parse(""), "back")
        self.assertEqual(parse("y\n"), "copy")
        self.assertEqual(parse("h\n"), "headers")
        self.assertEqual(parse("r\n"), "reasoning")
        self.assertEqual(parse("l\n"), "log")
        self.assertEqual([parse(k) for k in ("3\n", "f\n", "F\n", "b\n")], ["back", "expand", "expand", "hist_bundle"])
        self.assertEqual(parse("d\n"), "delete")
        self.assertEqual((parse("v\n"), parse("a\n")), ("back", "back"))
        self.assertEqual(parse("\x1b[Z\n"), "shift_tab")

    def test_sections_search_cycles_matches_and_esc_clears(self):
        sdir = self.mod.start_session("s1")
        step_dir = sdir / "1"
        step_dir.mkdir(parents=True)
        script = step_dir / "block.sh"
        script.write_text("echo hello\n", encoding="utf-8")
        out = step_dir / "out"
        out.write_text("hello world\nhello again\n", encoding="utf-8")
        keys = iter(["search", "next_part", "esc", "esc", "back"])
        buf = io.StringIO()
        with unittest.mock.patch.object(self.mod, "_read_pager_key", side_effect=lambda *a, **k: next(keys)), \
             unittest.mock.patch.object(self.mod, "_prompt_footer_input", return_value="hello"), \
             unittest.mock.patch.object(self.mod, "_term_size", return_value=(100, 30)):
            res = self.mod._show_info_view(
                title_kind="END STEP", label="s1/1", tty_r=io.StringIO(), tty_w=buf,
                sdir=sdir, out_path=out, script_path=script, rc=0,
            )
        self.assertEqual(res["action"], "back")
        shown = self.mod.ANSI_RE.sub("", buf.getvalue())
        self.assertEqual(len(re.findall(r"/hello 1/\d+", shown)), 1)
        self.assertEqual(len(re.findall(r"/hello 2/\d+", shown)), 1)

    def test_overview_row_divisor_and_even_split(self):
        self.assertFalse(hasattr(self.mod, "SectionLayout"))
        self.assertEqual(max(3, 30 // self.mod.SECTION_OVERVIEW_ROW_DIVISOR), 10)
        self.assertEqual(max(3, 6 // self.mod.SECTION_OVERVIEW_ROW_DIVISOR), 3)
        with unittest.mock.patch.object(self.mod, "_supports_utf8", return_value=True):
            self.assertEqual(self.mod._split_widths(103, 50), (50, 50))

    def test_script_panel_syncs_part_cursor_across_input_and_output(self):
        sdir = self.mod.start_session("s1")
        step_dir = sdir / "1"
        step_dir.mkdir(parents=True)
        (step_dir / "block.sh").write_text("git status -sb\nls -la\n", encoding="utf-8")
        out = step_dir / "out"
        out.write_text("[s1/1] START\nok\nfile1\n[s1/1] END (5ms)\n", encoding="utf-8")
        timings = [
            {"step": 1, "tag": "git", "desc": "git status -sb", "duration_ms": 3, "out_line_start": 2, "out_line_end": 2},
            {"step": 2, "tag": "read", "desc": "ls -la", "duration_ms": 2, "out_line_start": 3, "out_line_end": 3},
        ]
        env = unittest.mock.patch.dict(os.environ, {"COLORTERM": "", "TERM": "xterm-256color"})
        env.start()
        self.addCleanup(env.stop)
        rev = "\x1b[48;5;59m"
        dim = "\x1b[2m" + rev

        def bright_at(row: str) -> int:
            return next(m.start() for m in re.finditer(re.escape(rev), row) if not row[: m.start()].endswith("\x1b[2m"))

        with unittest.mock.patch.object(self.mod, "_supports_utf8", return_value=True), \
             unittest.mock.patch.object(self.mod, "_use_color", return_value=True):
            sections = self.mod.build_step_sections(
                kind="END STEP", label="s1/1", cols=100, sdir=sdir, out_path=out, script_path=None,
                rc=0, duration_s=None, op_timings=timings, failed_step=None, summary=None, findings=None,
                note="", sandbox_mode=None, extra_lines=None, edited=None,
            )
            panel = next(p for p in self.mod.step_panels(sections) if p["name"] == "Script")
            state = self.mod.PanelState()
            state.cursor = 9
            _, rows_in, sel_in = self.mod.render_panel(panel, 100, state, height=20, active=True)
            state.subs["Script"] = 1
            _, rows_out, sel_out = self.mod.render_panel(panel, 100, state, height=20, active=True)
            _, idle, idle_sel = self.mod.render_panel(panel, 100, state, height=20, active=False)
        self.assertEqual((state.parts, state.cursor), (2, 2))
        for rows, sel, left_active in ((rows_in, sel_in, True), (rows_out, sel_out, False)):
            with self.subTest(left_active=left_active):
                self.assertEqual(sum(row.count(rev) - row.count(dim) for row in rows), 1)
                self.assertEqual(sum(row.count(dim) for row in rows), 1)
                self.assertEqual(bright_at(rows[sel]) < rows[sel].index("│"), left_active)
        self.assertIsNone(idle_sel)
        self.assertEqual(sum(row.count(rev) + row.count(dim) for row in idle), 0)

        state.subs["Script"] = 0
        with unittest.mock.patch.object(self.mod, "_supports_utf8", return_value=True), \
             unittest.mock.patch.object(self.mod, "_use_color", return_value=False):
            _, plain_rows, plain_sel = self.mod.render_panel(panel, 100, state, height=20, active=True)
        self.assertTrue(plain_rows[plain_sel].startswith(">"))
        self.assertEqual(sum("│ · " in row for row in plain_rows), 1)

    def _step_session(self):
        sdir = self.mod.start_session("s1")
        step_dir = sdir / "1"
        step_dir.mkdir(parents=True)
        script = step_dir / "block.sh"
        script.write_text("ls -la\n", encoding="utf-8")
        out = step_dir / "out"
        out.write_text("[s1/1] START\nfile1\n[s1/1] END (5ms)\n", encoding="utf-8")
        return sdir, script, out

    def _step_timings(self):
        return [{"step": 1, "tag": "read", "desc": "ls -la", "duration_ms": 5, "out_line_start": 2, "out_line_end": 2}]

    def _end_step_view(self, keys, buf, **patches):
        if getattr(self, "_end_step_session", None) is None:
            self._end_step_session = self._step_session()
        sdir, script, out = self._end_step_session
        with unittest.mock.patch.object(self.mod, "_read_pager_key", side_effect=keys), \
             unittest.mock.patch.object(self.mod, "_term_size", return_value=(100, 60)), \
             unittest.mock.patch.multiple(self.mod, **patches) if patches else contextlib.nullcontext():
            return self.mod._show_info_view(
                title_kind="END STEP", label="s1/1", tty_r=io.StringIO(), tty_w=buf,
                sdir=sdir, out_path=out, script_path=script, rc=0, op_timings=self._step_timings(),
            )

    def test_sections_pointer_mode_follows_mouse_setting(self):
        modes = (
            ("off", "\033[?1007h", "\033[?1007l", "\033[?1000h"),
            ("on", "\033[?1000h\033[?1006h", "\033[?1006l\033[?1000l", "\033[?1007h"),
        )
        for mode, on, off, absent in modes:
            with self.subTest(mouse=mode), \
                 unittest.mock.patch.dict(os.environ, {"RUN_BLOCK_MOUSE": mode}), \
                 unittest.mock.patch.object(self.mod, "_supports_utf8", return_value=True), \
                 unittest.mock.patch.object(self.mod, "_use_color", return_value=False):
                it = iter(["hist_prev", "script", "down", "enter", "enter", "back", "back", "back"])
                buf = io.StringIO()
                res = self._end_step_view(lambda *a, **k: next(it), buf)
                self.assertEqual(res["action"], "back")
                raw = buf.getvalue()
                self.assertEqual(raw.count(on), 1)
                self.assertTrue(raw.endswith(off + "\033[?25h\033[?1049l"))
                self.assertEqual(raw.count(absent), 0)
                frames = [self.mod.ANSI_RE.sub("", fr) for fr in raw.split("\x1b[H")[1:]]
                self.assertGreaterEqual(sum("PART 1/1 · s1/1" in fr for fr in frames), 1)

    def test_sections_coalesce_queued_input_into_one_redraw(self):
        pending = iter([True, True, False])
        it = iter(["down", "down", "down", "back"])
        buf = io.StringIO()
        res = self._end_step_view(
            lambda *a, **k: next(it), buf, tty_input_pending=lambda tty_r: next(pending, False),
        )
        self.assertEqual(res["action"], "back")
        self.assertEqual(buf.getvalue().count("\x1b[H"), 2)

    def test_sections_click_on_tab_strip_jumps_to_card(self):
        buf = io.StringIO()
        calls = []

        def frame_rows():
            return self.mod.ANSI_RE.sub("", buf.getvalue().split("\x1b[H")[-1]).split("\r\n")

        def feed(*a, **k):
            calls.append(k.get("mouse"))
            if len(calls) > 1:
                return "back"
            rows = frame_rows()
            row = next(i for i, ln in enumerate(rows) if "1:in" in ln and "1:out" in ln)
            return self.mod.MouseEvent("press", row, rows[row].index("1:in"), 0)

        res = self._end_step_view(feed, buf)
        self.assertEqual(res["action"], "back")
        self.assertEqual(calls, [True, True])
        self.assertEqual(sum("Step 1: Input" in ln for ln in frame_rows()), 1)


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
        hdr = [str(ln) for sec in sections[:2] for ln in sec["lines"]]
        self.assertEqual(sum("Created: " in str(ln) for ln in sections[0]["lines"]), 1)
        self.assertEqual(sum("Started: " in str(ln) for ln in sections[1]["lines"]), 1)
        self.assertEqual(len([ln for ln in hdr if "Created: " in ln]), 1)
        self.assertEqual(len([ln for ln in hdr if "Started: " in ln]), 1)
        self.assertEqual(len([ln for ln in hdr if re.search(r"Stats: +.* · 1\.0s", ln)]), 1)
        titles = {s["name"]: s["title"] for s in sections}
        self.assertRegex(titles["Output"], r"^Output \(.* · 1\.0s\)$")


class TestLogColors(RunBlockTestCase):
    def test_log_output_view_uses_fresh_sgr_copy_only_in_color_terminals(self):
        sdir = self.mod.start_session("s1")
        step = sdir / "1"
        step.mkdir(parents=True)
        block = step / "block.sh"
        block.write_text("echo red\n", encoding="utf-8")
        out = step / "out"
        out.write_text("[s1/1] START\nred\n[s1/1] END (1ms)\n", encoding="utf-8")
        ansi = step / self.mod.STEP_OUT_ANSI_FILE
        ansi.write_text("[s1/1] START\n\x1b[31mred\x1b[0m\n[s1/1] END (1ms)\n", encoding="utf-8")
        st = out.stat()
        os.utime(ansi, ns=(st.st_atime_ns, st.st_mtime_ns))

        def log_lines(color: bool):
            with unittest.mock.patch.object(self.mod, "_use_color", return_value=color):
                sections = self.mod.build_step_sections(
                    kind="END STEP", label="s1/1", cols=100, sdir=sdir, out_path=out, script_path=block,
                    rc=0, duration_s=None, op_timings=None, failed_step=None, summary=None, findings=None,
                    note="", sandbox_mode=None, extra_lines=None, edited=None, log_view="output",
                )
            return {s["name"]: s for s in sections}["Output Log"]["lines"]

        self.assertEqual(log_lines(True), ["  \x1b[31mred\x1b[0m\x1b[0m"])
        self.assertEqual(log_lines(False), ["  red"])
        os.utime(ansi, ns=(st.st_atime_ns, st.st_mtime_ns - 10**9))
        self.assertEqual(log_lines(True), ["  red"])


class TestStepViewCaching(RunBlockTestCase):
    def _step(self):
        sdir = self.mod.start_session("s1")
        step_dir = sdir / "1"
        step_dir.mkdir(parents=True)
        (step_dir / "block.sh").write_text("echo hi\n", encoding="utf-8")
        out = step_dir / "out"
        out.write_text("[s1/1] START\nhi\n[s1/1] END (1ms)\n", encoding="utf-8")
        return sdir, out

    def _run(self, sdir, out, keys):
        buf = io.StringIO()
        build = unittest.mock.Mock(wraps=self.mod.build_step_sections)
        with unittest.mock.patch.object(self.mod, "_read_pager_key", side_effect=lambda *a, **k: next(keys)), \
             unittest.mock.patch.object(self.mod, "build_step_sections", build), \
             unittest.mock.patch.object(self.mod, "_supports_utf8", return_value=True), \
             unittest.mock.patch.object(self.mod, "_term_size", return_value=(100, 40)):
            self.mod._show_info_fullscreen(
                title_kind="END STEP", label="s1/1", tty_r=io.StringIO(), tty_w=buf,
                sdir=sdir, out_path=out, edit_target=out, rc=0, allow_copy=True,
            )
        return build.call_count

    def test_navigation_reuses_sections_until_view_or_files_change(self):
        sdir, out = self._step()
        self.assertEqual(self._run(sdir, out, iter(["right", "left", "home", "end", "down", "back"])), 1)
        self.assertEqual(self._run(sdir, out, iter(["right", "cycle_log", "left", "back"])), 2)

        def keys():
            yield "right"
            out.write_text("[s1/1] START\nhi again\n[s1/1] END (1ms)\n", encoding="utf-8")
            st = out.stat()
            os.utime(out, ns=(st.st_atime_ns, st.st_mtime_ns + 10**9))
            yield "left"
            yield "back"

        self.assertEqual(self._run(sdir, out, keys()), 2)

    def test_unwrapped_panel_formats_only_the_visible_window(self):
        state = self.mod.PanelState()
        state.scroll["Output Log"] = 10**9
        lines = [f"  row {i}" for i in range(10_000)]
        panel = {"name": "Output Log", "subs": [{"name": "Output Log", "title": "Output Log", "lines": lines}]}
        with unittest.mock.patch.object(self.mod, "_single_row", wraps=self.mod._single_row) as single:
            rule, shown, sel = self.mod.render_panel(panel, 80, state, height=5, active=True)
        self.assertEqual(single.call_count, 5)
        self.assertEqual([row.strip() for row in shown], [f"row {i}" for i in range(9_995, 10_000)])
        self.assertEqual(rule.count("9996-10000/10000"), 1)
        self.assertIsNone(sel)

    def test_fullscreen_wrap_cache_reuses_rows_for_the_same_lines(self):
        state = self.mod.PanelState()
        lines = [f"  row {i}" for i in range(5)]
        panel = {"name": "Output Log", "subs": [{"name": "Output Log", "title": "Output Log", "lines": lines}]}
        with unittest.mock.patch.object(self.mod, "expand_section_lines", wraps=self.mod.expand_section_lines) as wrap:
            first = self.mod.render_panel(panel, 80, state, active=True, wrap=True)[1]
            second = self.mod.render_panel(panel, 80, state, active=True, wrap=True)[1]
            self.mod.render_panel(panel, 60, state, active=True, wrap=True)
        self.assertEqual(first, second)
        self.assertEqual(wrap.call_count, 2)


    def test_part_cursor_clamping_pgdn_and_wrapped_table_continuation_scroll(self):
        sdir = self.mod.start_session("s1")
        step_dir = sdir / "1"
        step_dir.mkdir(parents=True)
        script = step_dir / "block.sh"
        ops_lines = [f"cat file_{i}_" + "x" * 60 for i in range(1, 9)]
        script.write_text("\n".join(ops_lines) + "\n", encoding="utf-8")
        out = step_dir / "out"
        out.write_text("[s1/1] START\nok\n[s1/1] END (5ms)\n", encoding="utf-8")
        timings = [
            {"step": i, "tag": "read", "desc": f"cat file_{i}_" + "x" * 60, "duration_ms": 1,
             "out_line_start": 2, "out_line_end": 2}
            for i in range(1, 9)
        ]
        keys = iter(["reasoning", "pgdn", "bottom", "down", "back"])
        buf = io.StringIO()
        with unittest.mock.patch.object(self.mod, "_read_pager_key", side_effect=lambda *a, **k: next(keys)), \
             unittest.mock.patch.object(self.mod, "_supports_utf8", return_value=True), \
             unittest.mock.patch.object(self.mod, "_term_size", return_value=(161, 20)):
            res = self.mod._show_info_fullscreen(
                title_kind="END STEP", label="s1/1", tty_r=io.StringIO(), tty_w=buf,
                sdir=sdir, out_path=out, script_path=script, rc=0, op_timings=timings,
            )
        self.assertEqual(res["action"], "back")
        frames = [self.mod.ANSI_RE.sub("", fr) for fr in buf.getvalue().split("\x1b[H")[1:]]
        self.assertIn("Part 8/8", frames[-1])
        self.assertNotIn("Part 9/", frames[-1])
        self.assertNotIn("(no script)", frames[-1])
        self.assertIn("l(og) · Term [Part] Raw", frames[-1])

class TestReadOnlyFullscreenView(RunBlockTestCase):
    def setUp(self):
        super().setUp()
        sdir = self.mod.start_session("s1")
        step_dir = sdir / "1"
        step_dir.mkdir(parents=True)
        (step_dir / "block.sh").write_text("echo hi\n", encoding="utf-8")
        self.out = step_dir / "out"
        self.out.write_text("[s1/1] START\nhi\n[s1/1] END (1ms)\n", encoding="utf-8")
        self.sdir = sdir

    def _run(self, keys, **patches):
        it = iter(keys)
        buf = io.StringIO()
        with unittest.mock.patch.object(self.mod, "_read_pager_key", side_effect=lambda *a, **k: next(it)), \
             unittest.mock.patch.object(self.mod, "_supports_utf8", return_value=True), \
             unittest.mock.patch.object(self.mod, "_term_size", return_value=(161, 40)), \
             unittest.mock.patch.object(self.mod, "clipboard_read_command", side_effect=AssertionError("probe")):
            res = self.mod._show_info_fullscreen(
                title_kind="END STEP", label="s1/1", tty_r=io.StringIO(), tty_w=buf,
                sdir=self.sdir, out_path=self.out, edit_target=self.out, rc=0, allow_copy=True,
            )
        raw = buf.getvalue()
        return res, raw, [self.mod.ANSI_RE.sub("", fr) for fr in raw.split("\x1b[H")[1:]]

    def test_view_holds_nothing_and_has_no_choices(self):
        res, raw, frames = self._run(["paste", "actions", "yes", "back"])
        self.assertEqual(res, {"action": "back", "edited": False})
        self.assertTrue(raw.startswith("\033[?1049h"))
        self.assertTrue(raw.endswith("\033[?1049l"))
        self.assertEqual((raw.count("\033[?1049h"), raw.count("\033[?1049l")), (1, 1))
        for text in ("Paste from clipboard", "Copy to clipboard", "Append", "Overwrite", "Execute script",
                     "a(ctions)", "AWAITING", "END STEP ·"):
            with self.subTest(text=text):
                self.assertEqual(sum(fr.count(text) for fr in frames), 0)
        self.assertTrue(all(fr.count("q: quit") == 1 for fr in frames[:1]))

    def test_dialogue_machinery_is_gone(self):
        with self.assertRaises(TypeError):
            self.mod._show_info_view(title_kind="END STEP", label="s1/1", dialogue="end")
        for name in ("dialogue_choices", "fullscreen_handoff", "queue_pasted_reply", "take_pasted_reply",
                     "main_screen_write", "alt_screen_held", "phase_badge", "action_pill_rows",
                     "ribbon_workflow_status", "actions_section", "PASTE_CHOICE"):
            with self.subTest(name=name):
                self.assertFalse(hasattr(self.mod, name))
        self.assertNotIn("Actions", [name for name, _, _ in self.mod.PANELS])
        self.assertTrue(all("Actions" not in {n for n, _ in panels} for panels in self.mod.RIBBON_PANELS.values()))

    def test_copy_confirms_large_output_and_leave_confirms(self):
        copied = []
        with unittest.mock.patch.object(self.mod, "large_output_bytes", return_value=10), \
             unittest.mock.patch.object(self.mod, "copy_step_result",
                                        side_effect=lambda path: copied.append(path) or "✓ Copied."):
            res, _, frames = self._run(["copy", "esc", "copy", "copy", "quit", "esc", "quit", "copy"])
        self.assertEqual(res["action"], "back")
        prompt = self.mod.large_copy_prompt(self.mod.payload_stats(self.out)[0])
        self.assertEqual([fr.count(prompt) for fr in frames], [0, 1, 0, 1, 0, 0, 0, 0][: len(frames)])
        self.assertEqual(copied, [self.out])
        leave = [fr.count(self.mod.LEAVE_CONFIRM) for fr in frames]
        self.assertEqual(leave[4:], [0, 1, 0, 1][: len(leave) - 4])

    def test_esc_closes_one_layer_then_confirms_leave(self):
        self.assertEqual(self.mod.LEAVE_CONFIRM, "Leave fullscreen view?")
        leave = self.mod.LEAVE_CONFIRM
        # an expanded panel: Esc closes it, then asks to leave, Esc stays, Enter leaves
        res, _, frames = self._run(["expand", "esc", "esc", "esc", "esc", "enter"])
        self.assertEqual(res["action"], "back")
        self.assertEqual([fr.count(leave) for fr in frames], [0, 0, 0, 1, 0, 1])
        self.assertEqual([fr.count("Esc: back") for fr in frames[:3]], [0, 1, 0])
        # an open search: Esc clears the query, then closes the panel, then asks; y leaves
        with unittest.mock.patch.object(self.mod, "_prompt_footer_input", return_value="hi"):
            res, _, frames = self._run(["search", "esc", "esc", "esc", "copy"])
        self.assertEqual(res["action"], "back")
        self.assertEqual([fr.count(leave) for fr in frames], [0, 0, 0, 0, 1])
        self.assertEqual([fr.count("Esc: back") for fr in frames[1:4]], [1, 1, 0])
        # q and Ctrl+C (both read as quit) show the same confirmation; any other key stays
        res, _, frames = self._run(["quit", "quit", "esc", "enter"])
        self.assertEqual(res["action"], "back")
        self.assertEqual([fr.count(leave) for fr in frames], [0, 1, 0, 1])

    def test_small_copy_needs_no_confirmation(self):
        copied = []
        with unittest.mock.patch.object(self.mod, "copy_step_result",
                                        side_effect=lambda path: copied.append(path) or "✓ Copied."):
            _, _, frames = self._run(["copy", "back"])
        self.assertEqual(copied, [self.out])
        self.assertEqual(frames[1].count("Copy full output anyway?"), 0)

    def test_payload_stats_follow_output_and_prompt_changes(self):
        size, tokens = self.mod.payload_stats(self.out)
        self.assertEqual(size, len(self.mod.step_payload(self.out)))
        self.assertEqual(self.mod.payload_stats(self.out), (size, tokens))
        (self.out.parent / self.mod.STEP_PROMPT_FILE).write_text("next please\n", encoding="utf-8")
        self.assertGreater(self.mod.payload_stats(self.out)[0], size)


if __name__ == "__main__":
    unittest.main()
