#!/usr/bin/env python3
"""Offline unit tests for src/ui_sections.py: step sections, horizontal panels, focus, and part cursor."""

from __future__ import annotations

import io
import json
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
        head = ["Session Headers", "Step Headers"]
        self.assertEqual(names("START STEP", True), [*head, "Reasoning", "Script", "Output", "Log"])
        self.assertEqual(names("END STEP", False), [*head, "Reasoning", "Script", "Output", "Log"])
        self.assertEqual(names("END STEP", True), [*head, "Reasoning", "Script", "Output", "Log", "Prompt"])
        self.assertEqual(names("NOT RUN", True), [*head, "Script", "Output", "Log"])
        panels = self.mod.step_panels([{"name": n} for n in names("END STEP", True)])
        self.assertEqual([p["name"] for p in panels], ["Headers", "Reasoning", "Script", "Log", "Prompt"])
        self.assertEqual([len(p["subs"]) for p in panels], [2, 1, 2, 1, 1])
        self.assertEqual(self.mod.PANEL_HOTKEYS_HINT, "h/r/s/l/p/a")

    def test_header_columns_split_session_and_step_headers(self):
        sdir = self.mod.start_session("s1")
        self.mod.write_session_meta(sdir, [("Role", "work"), ("Task", "F1")])
        hdr = ["Step:    s1/1", "Workdir: /tmp/x", "Sandbox: off", "Role:    work", "Task:    F1", "Exit:    2"]
        left, right = self.mod.split_header_columns(hdr, sdir)
        self.assertEqual([ln.split(":", 1)[0] for ln in left], ["Sandbox", "Role", "Task"])
        self.assertEqual([ln.split(":", 1)[0] for ln in right], ["Step", "Workdir", "Exit"])
        self.assertEqual(left[1], "Role:    work")

        panel = {"name": "Headers", "subs": [
            {"name": "Session Headers", "title": "Session Headers", "lines": left},
            {"name": "Step Headers", "title": "Step Headers", "lines": right + ["Output: /" + "x" * 120]},
        ]}
        state = self.mod.PanelState()
        with unittest.mock.patch.object(self.mod, "_supports_utf8", return_value=True), \
             unittest.mock.patch.object(self.mod, "_use_color", return_value=False):
            left_w = self.mod._split_widths(100, 50)[0]
            rule, body, _ = self.mod.render_panel(panel, 100, state, height=10)
            stacked_rule, stacked, _ = self.mod.render_panel(panel, 60, state, height=20)
        self.assertEqual(left_w, (100 - 3) // 2)
        self.assertEqual((rule.count("Session Headers"), rule.count("Step Headers")), (1, 1))
        for row in [rule, *body]:
            with self.subTest(row=row):
                self.assertLessEqual(self.mod.display_width(row), 100)
                self.assertEqual(row.index("│"), left_w + 1)
        self.assertTrue(stacked_rule.startswith("── Session Headers"))
        self.assertEqual(sum(row.startswith("── Step Headers") for row in stacked), 1)
        self.assertTrue(all("│" not in row for row in stacked))

    def test_overview_caps_panels_scrolls_inside_and_bolds_focus(self):
        body = [f"  line{i}" for i in range(1, 31)]
        secs = [
            {"name": "Script", "title": "Input", "lines": body},
            {"name": "Output", "title": "Output", "lines": body},
            {"name": "Log", "title": "Log", "lines": body},
            {"name": "Prompt", "title": "Prompt", "lines": ["  " + "w" * 200]},
        ]
        panels = self.mod.step_panels(secs)
        state = self.mod.PanelState()
        state.focus = "Log"
        lay = self.mod.SectionLayout()

        def render(color: bool = False):
            with unittest.mock.patch.object(self.mod, "_supports_utf8", return_value=True), \
                 unittest.mock.patch.object(self.mod, "_use_color", return_value=color):
                return self.mod.render_panels_overview(panels, 90, 24, state, lay)

        items, spans = render()
        self.assertEqual(spans, {"Script": (0, 9), "Log": (10, 19), "Prompt": (20, 22)})
        self.assertEqual(items[0].count("│"), 1)
        self.assertEqual(items[0].count("Output · 1-8/30"), 1)
        left, right = items[1].split(" │ ")
        self.assertEqual((left.rstrip(), right), ("  line1", "  line1"))
        self.assertEqual(items[10].count("Log · 23-30/30"), 1)
        self.assertEqual(items[11:19], body[-8:])
        for row in items:
            with self.subTest(row=row):
                self.assertLessEqual(self.mod.display_width(row), 90)
                self.assertEqual(row.count("━") + row.count("▶"), 0)

        state.scroll.update({"Log": 0, "Script": 5})
        scrolled, _ = render()
        self.assertEqual(scrolled[11], "  line1")
        self.assertEqual(scrolled[1].split(" │ ")[0].rstrip(), "  line6")

        colored, _ = render(color=True)
        bold = self.mod._RULE_ACTIVE_STYLE
        self.assertEqual(sum(row.count(bold) for row in colored), 1)
        self.assertTrue(colored[10].startswith(self.mod._BORDER_COLOR + bold))

        lay.set_cap("Log", 3, 24)
        _, small = render()
        self.assertEqual(small["Log"], (10, 14))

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
            ["Session Headers", "Step Headers", "Reasoning", "Script", "Output", "Log", "Prompt"],
        )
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
        self.assertTrue(str(by_name["Script"]["title"]).startswith("Input ("))
        self.assertTrue(str(by_name["Log"]["title"]).startswith("Log · Output ("))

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

    def test_info_panels_focus_fullscreen_prompt_and_start_step_focus(self):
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
                 unittest.mock.patch.object(self.mod, "_term_size", return_value=(100, 60)):
                res = self.mod._show_info_fullscreen(
                    title_kind="END STEP", label="s1/1", tty_r=io.StringIO(), tty_w=buf,
                    sdir=sdir, out_path=out, edit_target=out, rc=0, allow_copy=True, **kw,
                )
            frames = [self.mod.ANSI_RE.sub("", fr) for fr in buf.getvalue().split("\x1b[H")[1:]]
            return res, frames

        # Actions is focused on entry; hotkeys focus, a repeated hotkey toggles fullscreen, Tab/Shift-Tab cycle
        res, frames = run(["log", "log", "esc", "headers", "tab", "shift_tab", "actions", "actions", "copy"])
        self.assertEqual(res["action"], "copy")
        self.assertEqual(len(frames), 9)
        for title in ("Session Headers", "Step Headers", "Reasoning (", "Input (", "Output (", "Log · Output (", "Actions"):
            with self.subTest(title=title):
                self.assertEqual(frames[0].count(f"── {title}"), 1)
        self.assertEqual(frames[0].count("p(rompt)"), 1)
        self.assertEqual(frames[0].count("Tab/h/r/s/l/p/a: panel"), 1)
        self.assertEqual(frames[0].count("Enter: fullscreen"), 0)
        self.assertEqual(frames[1].count("Enter: fullscreen"), 1)
        self.assertEqual(frames[2].count("Esc: overview"), 1)
        self.assertEqual(frames[2].count("── Log · Output ("), 1)
        self.assertEqual(frames[2].count("── Actions"), 0)
        self.assertEqual(frames[3].count("Esc: back"), 1)
        self.assertEqual([frames[i].count("Left/Right: column") for i in (4, 5, 6)], [1, 0, 1])
        self.assertEqual(frames[7].count("Enter: fullscreen"), 0)
        self.assertEqual(frames[8].count("Esc: overview"), 0)

        # focus_section opens that panel fullscreen; Esc returns to the overview
        res_focus, frames_focus = run(["back", "back"], focus_section="Reasoning")
        self.assertEqual(res_focus["action"], "back")
        self.assertEqual(frames_focus[0].count("── Reasoning"), 1)
        self.assertEqual(frames_focus[0].count("Say hi."), 1)
        self.assertEqual(frames_focus[0].count("Esc: overview"), 1)
        self.assertEqual(frames_focus[1].count("Esc: back"), 1)

        # p without a saved prompt creates prompt.md; p then focuses Prompt and toggles it fullscreen
        def stub_editor(p, _r, _w):
            p.write_text("what next?\n", encoding="utf-8")

        with unittest.mock.patch.object(self.mod, "open_script_in_editor", side_effect=stub_editor):
            res_p, frames_p = run(["prompt", "prompt", "prompt", "back", "back"])
        prompt_file = step_dir / self.mod.STEP_PROMPT_FILE
        self.assertTrue(res_p["edited"])
        self.assertEqual(prompt_file.read_text(encoding="utf-8"), "what next?\n")
        self.assertEqual([fr.count("── Prompt (") for fr in frames_p[:2]], [0, 1])
        self.assertEqual(frames_p[2].count("d(elete)"), 1)
        self.assertEqual(frames_p[3].count("Esc: overview"), 1)
        self.assertEqual(frames_p[3].count("what next?"), 1)
        self.assertEqual(frames_p[3].count("d(elete)"), 1)
        self.assertEqual(frames_p[4].count("Esc: back"), 1)

        # d on the focused Prompt asks for confirmation; Esc cancels, y deletes and drops the panel
        res_d, frames_d = run(["prompt", "delete", "esc", "delete", "copy", "back"])
        self.assertEqual(res_d["action"], "back")
        self.assertTrue(res_d["edited"])
        self.assertFalse(prompt_file.exists())
        self.assertEqual(frames_d[0].count("── Prompt ("), 1)
        self.assertEqual(frames_d[2].count("Delete prompt? [y/N]"), 1)
        self.assertEqual(frames_d[3].count("Delete prompt? [y/N]"), 0)
        self.assertEqual(frames_d[3].count("what next?"), 1)
        self.assertEqual(frames_d[4].count("Delete prompt? [y/N]"), 1)
        self.assertEqual(frames_d[5].count("── Prompt ("), 0)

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

    def _dialogue_step(self):
        sdir = self.mod.start_session("s1")
        step_dir = sdir / "1"
        step_dir.mkdir(parents=True)
        block = step_dir / "block.sh"
        block.write_text("echo hi\n", encoding="utf-8")
        return sdir, step_dir, block

    def _run_dialogue(self, keys, **kw):
        it = iter(keys)
        buf = io.StringIO()
        with unittest.mock.patch.object(self.mod, "_read_pager_key", side_effect=lambda *a, **k: next(it)), \
             unittest.mock.patch.object(self.mod, "_supports_utf8", return_value=True), \
             unittest.mock.patch.object(self.mod, "_term_size", return_value=(100, 60)):
            res = self.mod._show_info_fullscreen(tty_r=io.StringIO(), tty_w=buf, **kw)
        return res, [self.mod.ANSI_RE.sub("", fr) for fr in buf.getvalue().split("\x1b[H")[1:]]

    def test_actions_dialogue_start_step_decisions(self):
        sdir, step_dir, block = self._dialogue_step()
        base = {"title_kind": "START STEP", "label": "s1/1", "sdir": sdir, "script_path": block,
                "edit_target": block, "dialogue": "start"}
        self.assertEqual(self.mod._parse_pager_line("v\n"), "paste")
        self.assertEqual(self.mod._parse_pager_line("c\n"), "copy")

        # 1. Clean blocks default to Execute; Down/Enter picks Skip; y executes directly
        res, frames = self._run_dialogue(["down", "enter"], **base)
        self.assertEqual(res["decision"], "no")
        for text in ("Execute this block?", "› Execute block", "Skip / abort", "Write / edit prompt", "Up/Down Enter: choose"):
            with self.subTest(text=text):
                self.assertEqual(frames[0].count(text), 1)
        self.assertEqual(frames[1].count("› Skip / abort"), 1)
        self.assertEqual(self._run_dialogue(["copy"], **base)[0]["decision"], "yes")

        # 2. Safety warnings default to Skip and are listed above the menu
        finding = {"category": "fs-destructive", "snippet": "rm -rf /tmp/x"}
        res, frames = self._run_dialogue(["enter"], findings=[finding], **base)
        self.assertEqual(res["decision"], "no")
        self.assertEqual(frames[0].count("Safety [fs-destructive]: rm -rf /tmp/x"), 1)

        # 3. Conflicts offer Copy / Append / Overwrite / Cancel (Copy only when out exists)
        conflict = {"reason": "s1/1 already exists", "append_label": "s1/2", "allow_overwrite": True,
                    "copy_path": str(step_dir / "out")}
        res, frames = self._run_dialogue(["enter"], conflict=conflict, **base)
        self.assertEqual(res["decision"], "copy")
        for text in ("Conflict: s1/1 already exists", "› Copy existing result", "Append as s1/2", "Overwrite step", "Cancel"):
            with self.subTest(text=text):
                self.assertEqual(frames[0].count(text), 1)
        no_copy = {**conflict, "copy_path": None, "allow_overwrite": False}
        res, frames = self._run_dialogue(["up", "enter"], conflict=no_copy, **base)
        self.assertEqual(res["decision"], "append")
        self.assertEqual(frames[0].count("Overwrite step"), 0)

        # 4. Write / edit prompt creates <step>/prompt.md without leaving the view
        def stub_editor(p, _r, _w):
            p.write_text("plan next\n", encoding="utf-8")

        with unittest.mock.patch.object(self.mod, "open_script_in_editor", side_effect=stub_editor):
            res, _ = self._run_dialogue(["up", "enter", "esc"], **base)
        self.assertEqual((res["action"], res["edited"]), ("back", True))
        self.assertEqual((step_dir / self.mod.STEP_PROMPT_FILE).read_text(encoding="utf-8"), "plan next\n")

        # 5. History views of START STEP present no dialogue
        _, frames = self._run_dialogue(["esc"], **{k: v for k, v in base.items() if k != "dialogue"})
        self.assertEqual(frames[0].count("Execute this block?"), 0)

    def test_actions_dialogue_end_step_copy_paste_and_done(self):
        sdir, step_dir, _ = self._dialogue_step()
        out = step_dir / "out"
        out.write_text("[s1/1] START\nhi\n[s1/1] END (1ms)\n", encoding="utf-8")
        fence = chr(96) * 3

        def reply(sess: str) -> str:
            return f"Next.\n\n{fence}bash\nrun {sess}/2 <<'RUN_BLOCK'\necho two\nRUN_BLOCK\n{fence}\n"

        base = {"title_kind": "END STEP", "label": "s1/1", "sdir": sdir, "out_path": out, "edit_target": out,
                "rc": 0, "allow_copy": True, "dialogue": "end"}
        clips = iter([reply("s9"), "just prose", reply("s1")])
        with unittest.mock.patch.object(self.mod, "copy_step_result", return_value="✓ Copied out to clipboard.") as mock_copy, \
             unittest.mock.patch.object(self.mod, "clipboard_read_command", return_value=["cat"]), \
             unittest.mock.patch.object(self.mod, "read_clipboard_text", side_effect=lambda: next(clips)):
            res, frames = self._run_dialogue(["down", "up", "enter", "enter", "enter", "enter"], **base)

        # 1. Copy runs in place and advances to Paste; invalid pastes stay on the step with the error
        self.assertEqual(res, {"action": "paste", "reply": reply("s1"), "session": "s1", "edited": False})
        mock_copy.assert_called_once_with(out)
        self.assertEqual(len(frames), 6)
        self.assertEqual(frames[0].count("› Copy to clipboard"), 1)
        self.assertEqual(frames[0].count("What next?"), 1)
        self.assertEqual(frames[0].count("y: copy"), 0)
        self.assertEqual(frames[1].count("› Paste from clipboard"), 1)
        self.assertEqual(frames[3].count("✓ Copied out to clipboard."), 1)
        self.assertEqual(frames[3].count("› Paste from clipboard"), 1)
        self.assertEqual(frames[4].count("✗ Clipboard block belongs to session s9 (expected s1)"), 1)
        self.assertEqual(frames[5].count("✗ no executable"), 1)
        self.assertEqual(frames[5].count("› Paste from clipboard"), 1)

        # 2. A missing clipboard utility is reported in place
        with unittest.mock.patch.object(self.mod, "clipboard_read_command", return_value=None):
            res, frames = self._run_dialogue(["paste", "esc"], **base)
        self.assertEqual(res["action"], "back")
        self.assertEqual(frames[1].count("✗ No clipboard utility found"), 1)

        # 3. Failed steps list the exit summary in Actions
        res, frames = self._run_dialogue(["esc"], **{**base, "rc": 3})
        self.assertEqual(frames[0].count("Exit: 3"), 1)

        # 4. Complete session asks for an optional note (Esc cancels) and marks the session completed once
        with unittest.mock.patch.object(self.mod, "_prompt_footer_input", return_value=None) as mock_note:
            res, frames = self._run_dialogue(["up", "enter", "esc"], **base)
        self.assertEqual(res["action"], "back")
        self.assertEqual(mock_note.call_args[1]["prefix"], self.mod.DONE_NOTE_PROMPT)
        self.assertEqual(frames[2].count("✗ Session completion canceled"), 1)
        self.assertFalse(self.mod.is_session_completed(sdir))
        with unittest.mock.patch.object(self.mod, "_prompt_footer_input", return_value="  shipped  "):
            res, _ = self._run_dialogue(["up", "enter"], **base)
        self.assertEqual(res, {"action": "done", "session": "s1", "edited": False})
        self.assertTrue(self.mod.is_session_completed(sdir))
        self.assertEqual(self.mod.read_session_meta(sdir).get("completed_note"), "shipped")
        res, frames = self._run_dialogue(["up", "enter", "esc"], **base)
        self.assertEqual(res["action"], "back")
        self.assertEqual(frames[2].count("✓ Session s1 is already completed"), 1)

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
        self.assertEqual(self.mod.model_request_text(sdir, "s1/1"), "BUNDLE-CONTEXT\n")
        self.assertEqual(
            self.mod.model_request_text(sdir, "s1/2"), "[s1/1] START\nhi\n[s1/1] END (1ms)\n\nnext please\n"
        )
        self.assertEqual(self.mod.model_response_text(sdir, "s1/2", sdir / "2"), "RAW-REPLY-2\n")
        self.assertEqual(self.mod.model_response_text(sdir, "s1/1", sdir / "1"), "")
        self.assertEqual(self.mod.model_thinking_text(sdir, "s1/2", "Think two."), "Think two.")
        self.assertEqual(self.mod.default_log_view("START STEP"), "input")
        self.assertEqual(self.mod.default_log_view("END STEP"), "output")

        # API sessions: request = messages before the step's assistant turn, response/thinking from that turn
        chat = {
            "system": "SYS",
            "messages": [
                {"role": "user", "content": "U0"},
                {"role": "assistant", "step": "1", "content": "A1", "thinking": {"thinking": "T1"}},
            ],
        }
        self.mod.chat_file_path(sdir).write_text(json.dumps(chat), encoding="utf-8")
        req1 = self.mod.model_request_text(sdir, "s1/1")
        self.assertEqual((req1.count("U0"), req1.count("A1"), req1.count("SYS")), (1, 0, 1))
        self.assertEqual(self.mod.model_response_text(sdir, "s1/1", sdir / "1").count("A1"), 1)
        self.assertEqual(self.mod.model_thinking_text(sdir, "s1/1", "plan"), "T1")
        self.assertEqual(self.mod.model_response_text(sdir, "s1/2", sdir / "2"), "RAW-REPLY-2\n")

    def test_log_panel_views_part_enter_and_script_log_split(self):
        sdir, out2 = self._log_session()
        keys = ["log_3", "log", "right", "right", "right", "script", "enter", "script", "log", "esc", "esc", "back"]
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
        self.assertEqual(len(frames), len(keys))
        expect = {0: "Output (", 1: "Request (", 3: "Response (", 4: "Thinking (", 5: "Input (", 7: "Part 1 input"}
        for idx, title in expect.items():
            with self.subTest(frame=idx):
                self.assertEqual(frames[idx].count(f"── Log · {title}"), 1)
        self.assertEqual(frames[1].count("next please"), 1)
        self.assertEqual([frames[i].count(self.mod.LOG_VIEW_HINT) for i in (1, 2)], [0, 1])
        self.assertEqual(frames[3].count("RAW-REPLY-2"), 1)
        # fullscreen Script keeps the part Log at the bottom; l expands Log, Esc returns to Script, then overview
        self.assertEqual([frames[i].count("── Log · Part 1 input") for i in (8, 9, 10)], [1, 1, 1])
        self.assertEqual([frames[i].count("── Input") for i in (8, 9, 10)], [1, 0, 1])
        self.assertEqual([frames[i].count("Esc: overview") for i in (9, 11)], [1, 0])
        self.assertEqual(frames[11].count("── Actions"), 1)

    def test_pager_keys_split_enter_copy_and_section_hotkeys(self):
        parse = self.mod._parse_pager_line
        self.assertEqual(parse("\n"), "enter")
        self.assertEqual(parse(""), "back")
        self.assertEqual(parse("y\n"), "copy")
        self.assertEqual(parse("h\n"), "headers")
        self.assertEqual(parse("r\n"), "reasoning")
        self.assertEqual(parse("l\n"), "log")
        self.assertEqual(parse("3\n"), "log_3")
        self.assertEqual(parse("d\n"), "delete")
        self.assertEqual(parse("v\n"), "paste")
        self.assertEqual(parse("\x1b[Z\n"), "shift_tab")
        self.assertEqual(parse("a\n"), "actions")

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

    def test_section_layout_caps_and_even_split(self):
        lay = self.mod.SectionLayout()
        self.assertEqual(lay.cap_for("Log", 30), 10)
        lay.set_cap("Log", 1, 30)
        self.assertEqual(lay.cap_for("Log", 30), 2)
        lay.set_cap("Log", 100, 30)
        self.assertEqual(lay.cap_for("Log", 30), 28)
        self.assertFalse(hasattr(lay, "split_pct"))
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
        rev, dim = "\x1b[7m", self.mod._PART_PEER_STYLE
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
                self.assertEqual(sum(row.count(rev) for row in rows), 1)
                self.assertEqual(sum(row.count(dim) for row in rows), 1)
                self.assertEqual(rows[sel].index(rev) < rows[sel].index("│"), left_active)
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

    def test_sections_use_alternate_scroll_without_mouse_tracking(self):
        with unittest.mock.patch.object(self.mod, "_supports_utf8", return_value=True), \
             unittest.mock.patch.object(self.mod, "_use_color", return_value=False):
            sdir, script, out = self._step_session()
            it = iter(["script", "down", "enter", "enter", "back", "back", "back"])
            buf = io.StringIO()
            with unittest.mock.patch.object(self.mod, "_read_pager_key", side_effect=lambda *a, **k: next(it)), \
                 unittest.mock.patch.object(self.mod, "_term_size", return_value=(100, 60)):
                res = self.mod._show_info_view(
                    title_kind="END STEP", label="s1/1", tty_r=io.StringIO(), tty_w=buf,
                    sdir=sdir, out_path=out, script_path=script, rc=0, op_timings=self._step_timings(),
                )
        self.assertEqual(res["action"], "back")
        raw = buf.getvalue()
        self.assertEqual(raw.count(self.mod._ALT_SCROLL_ON), 1)
        self.assertTrue(raw.endswith(self.mod._ALT_SCROLL_OFF + "\033[?25h\033[?1049l"))
        self.assertEqual(raw.count("\033[?1000h"), 0)
        frames = [self.mod.ANSI_RE.sub("", fr) for fr in raw.split("\x1b[H")[1:]]
        self.assertEqual(sum("PART 1/1 · s1/1" in fr for fr in frames), 1)


class TestStepSectionNames(RunBlockTestCase):
    def test_start_step_adds_existing_output_sections(self):
        names = self.mod.step_section_names
        base = ["Session Headers", "Step Headers", "Reasoning", "Script", "Output"]
        self.assertEqual(names("START STEP", False), [*base, "Log"])
        self.assertEqual(names("START STEP", True), [*base, "Log"])
        self.assertEqual(names("START STEP", False, True), [*base, "Log"])
        self.assertEqual(names("START STEP", True, True), [*base, "Log", "Prompt"])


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
        self.assertEqual(len([ln for ln in hdr if re.search(r"Stats: +3 lines · .* · 1\.0s", ln)]), 1)
        titles = {s["name"]: s["title"] for s in sections}
        self.assertRegex(titles["Output"], r"^Output \(.* · 1\.0s\)$")


class _FakeLiveRun:
    """In-memory running step that follows the live protocol the step view pumps."""

    def __init__(self, test, out_path, chunks):
        r_fd, w_fd = os.pipe()
        test.addCleanup(os.close, r_fd)
        test.addCleanup(os.close, w_fd)
        self._fd = r_fd
        self.out_path = out_path
        self.chunks = list(chunks)
        self.text = "[s1/1] START\n\n"
        self.eof = False
        self.interrupted = False
        self.rc = None
        self.duration_s = 0.0
        self.op_timings = []
        self.failed_step = None

    def fileno(self):
        return None if self.eof else self._fd

    def read_chunk(self):
        if not self.chunks:
            self.eof = True
            return False
        self.text += self.chunks.pop(0)
        return True

    def live_text(self):
        return self.text

    def live_operations(self):
        return [{"step": 1, "tag": "exec", "desc": "say hi", "duration_ms": 250, "line": 1, "end_line": 1}]

    def active_operation(self):
        return {"step": 2, "tag": "exec", "desc": "say bye"}

    def elapsed(self):
        return 1.5

    def interrupt(self):
        self.interrupted = True

    def finish(self):
        self.out_path.write_text(self.text + "\n[s1/1] END (1.5s)\n", encoding="utf-8")
        self.rc, self.duration_s = 0, 1.5
        return 0


class TestUiSectionsLiveExecution(RunBlockTestCase):
    """In-place script executing: live Output/Log sections, running dialogue, and END STEP transition."""

    def _script(self):
        sdir = self.mod.start_session("s1")
        step_dir = sdir / "1"
        step_dir.mkdir(parents=True)
        script = step_dir / "block.sh"
        script.write_text("echo hi\necho bye\n", encoding="utf-8")
        return sdir, script, step_dir / "out"

    def _view(self, sdir, script, keys, executor):
        it = iter(keys)
        tty_w = io.StringIO()
        with unittest.mock.patch.object(self.mod, "_read_pager_key", side_effect=lambda *a, **k: next(it)), \
             unittest.mock.patch.object(self.mod, "_term_size", return_value=(100, 60)), \
             unittest.mock.patch.object(self.mod, "_supports_utf8", return_value=True):
            res = self.mod._show_info_view(
                title_kind="START STEP", label="s1/1", tty_r=io.StringIO(), tty_w=tty_w, sdir=sdir,
                script_path=script, edit_target=script, dialogue="start", executor=executor,
            )
        return res, tty_w.getvalue().split("\033[H")

    def test_live_sections_stream_log_and_completed_operations(self):
        sdir, script, out = self._script()
        live = _FakeLiveRun(self, out, [])
        live.text += "hello\n"
        sections = self.mod.build_step_sections(
            kind="START STEP", label="s1/1", cols=100, sdir=sdir, out_path=None, script_path=script,
            rc=None, duration_s=None, op_timings=None, failed_step=None, summary=None, findings=None,
            note="", sandbox_mode=None, extra_lines=None, edited=None, log_view="output", live=live,
        )
        by_name = {s["name"]: s for s in sections}
        self.assertEqual(by_name["Log"]["lines"], ["  ", "  hello"])
        self.assertEqual(sum("say hi" in ln for ln in by_name["Output"]["lines"]), 1)
        self.assertEqual(by_name["Output"]["full"].count("  hello"), 1)

    def test_approved_step_runs_in_place_then_switches_to_end_step_dialogue(self):
        sdir, script, out = self._script()
        live = _FakeLiveRun(self, out, ["hi\n", "bye\n"])
        res, frames = self._view(sdir, script, ["enter", "wake", "back", "wake", "wake", "back"], lambda: live)
        self.assertEqual(res["action"], "back")
        self.assertEqual(res["reopen"]["rc"], 0)
        self.assertEqual(res["reopen"]["dialogue"], "end")
        self.assertFalse(live.interrupted)
        running = frames[2]
        self.assertEqual(running.count("Block is running in place."), 1)
        self.assertEqual(running.count("operation 2 [exec] say bye"), 1)
        self.assertEqual(frames[4].count(self.mod.LIVE_LEAVE_HINT), 1)
        last = frames[-1]
        self.assertEqual(last.count("END STEP"), 1)
        self.assertEqual(last.count("What next?"), 1)
        self.assertEqual(last.count("› Copy to clipboard"), 1)
        self.assertEqual(out.read_text(encoding="utf-8").count("bye"), 1)

    def test_running_dialogue_interrupts_the_child(self):
        sdir, script, out = self._script()
        live = _FakeLiveRun(self, out, [])
        res, _ = self._view(sdir, script, ["enter", "enter", "wake", "back"], lambda: live)
        self.assertTrue(live.interrupted)
        self.assertEqual(res["action"], "back")

    def test_executor_deferral_returns_the_plain_decision(self):
        sdir, script, _ = self._script()
        res, _ = self._view(sdir, script, ["enter"], lambda: None)
        self.assertEqual((res["action"], res["decision"]), ("decision", "yes"))
        self.assertNotIn("reopen", res)


if __name__ == "__main__":
    unittest.main()
