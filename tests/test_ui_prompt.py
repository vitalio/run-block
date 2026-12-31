#!/usr/bin/env python3
"""Interactive inline prompts, confirmation & clipboard flows, SIGWINCH rules, and prompt notes."""

import contextlib
import io
import json
import os
import re
import shutil
import sys
import time
import unittest
import unittest.mock
from pathlib import Path

try:
    from tests.helpers import RunBlockTestCase
except ImportError:
    from helpers import RunBlockTestCase  # type: ignore[no-redef]


class TestUiPrompt(RunBlockTestCase):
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
            self.assertIn("-> Reopen session s9? [Y/n] · i(nfo):", out_c_text)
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
            self.assertEqual(self.mod._build_prompt_yes_no_suffix(False), "[y/n]:")
            parse = self.mod._parse_confirm_line
            self.assertEqual(parse("\n", False), "invalid")
            self.assertEqual(parse("", False), "no")
            self.assertEqual(parse("y\n", False), "yes")
            self.assertEqual(parse("\n", True), "yes")
            self.assertEqual(self.mod._build_prompt_yes_no_suffix(True, has_info=True), "[Y/n] · i(nfo):")
            self.assertEqual(self.mod._build_prompt_yes_no_suffix(False, has_info=True), "[y/n] · i(nfo):")

        # start_session() on existing session without --force fails immediately even on a TTY
        fake_tty_in = io.StringIO()
        fake_tty_in.isatty = lambda: True  # type: ignore[method-assign]
        with unittest.mock.patch.object(self.mod.sys, "stdin", fake_tty_in):
            with self.assertRaises(SystemExit) as cm_dup:
                self.mod.start_session("s9", force=False)
        self.assertIn("already exists (use --force to overwrite)", str(cm_dup.exception))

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
        proj = self._bounded_tmp_root(114 - 1 - len("b10_proj")) / "b10_proj"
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
                "-> Delete 3 session(s)? [y/n]:",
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
        # d -> j (select the next part) -> pgdn -> pgup -> k -> q -> esc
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
        self.assertIn("Bundle [Part]", scroll_out)
        self.assertIn("Part 2/", scroll_out)
        self.assertIn("Skipped clipboard copy.", scroll_out)

        # c inside fullscreen copies the bundle in place; leaving the TUI keeps the inline card
        tty_w_copy = _KeepOpenStringIO()
        tty_r_copy = io.StringIO("i\nc\nq\nesc\n")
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
        toast_raw = f"[✓ Copied {b0} to clipboard.]"
        expected_toast = self.mod.layout_fit(toast_raw, min(80, self.mod._vis_w(toast_raw))).rstrip()
        self.assertIn(expected_toast, copy_out)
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
                    "-> Delete sessions? [y/n]:",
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

    def _auto_confirm_start(self, script_text, env, tty_input="n\n", **kw):
        sdir = self.tmp / "s1"
        if not sdir.is_dir():
            sdir = self.mod.start_session("s1")
        block = sdir / "1" / "block.sh"
        block.parent.mkdir(parents=True, exist_ok=True)
        block.write_text(script_text, encoding="utf-8")
        fake_stdout = io.StringIO()
        fake_stdout.isatty = lambda: True  # type: ignore[method-assign]
        tty_w = io.StringIO()
        tty_w.close = lambda: None  # type: ignore[method-assign]
        with unittest.mock.patch.dict(os.environ, env), \
             unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
             unittest.mock.patch.object(self.mod, "open_tty", return_value=(tty_w, io.StringIO(tty_input))), \
             unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((100, 30))), \
             unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
            result = self.mod.confirm_execution("s1/1", script_text, script_path=block, **kw)
        return result, tty_w.getvalue()

    def test_start_step_approve_cmd_reject_reason(self):
        def fake_editor(p: Path, _r, _w) -> None:
            p.write_text("echo bad\n", encoding="utf-8")

        cases = [
            ("initial note", "echo nope; exit 1", "", "rejected: nope"),
            ("initial exit code", "exit 3", "", "rejected by approve command (exit 3)"),
            ("edit note", 'grep -q bad "$RUN_BLOCK_SCRIPT" && { echo nope; exit 1; }; exit 2', "e\n", "rejected: nope"),
            ("edit exit code", 'grep -q bad "$RUN_BLOCK_SCRIPT" && exit 3; exit 2', "e\n",
             "rejected by approve command (exit 3)"),
        ]
        for name, cmd, keys, reason in cases:
            with self.subTest(name), \
                 unittest.mock.patch.object(self.mod, "open_script_in_editor", side_effect=fake_editor):
                result, tty_out = self._auto_confirm_start("echo hi\n", {"RUN_BLOCK_APPROVE_CMD": cmd}, tty_input=keys)
                self.assertEqual(result, (False, reason))
                self.assertEqual(tty_out.count("✗ " + reason), 1 if keys else 0)

    def test_start_step_auto_confirm_start_and_allow(self):
        clean, push = "echo hi\n", "git push origin main\n"
        on = {"RUN_BLOCK_AUTO_CONFIRM_START": "clean"}
        cases = [
            ("default keeps prompt", clean, {}, (False, "USER_ABORTED")),
            ("clean starts", clean, on, (True, "")),
            ("finding needs y", push, on, (False, "USER_ABORTED")),
            ("allow alone keeps Enter", push, {"RUN_BLOCK_AUTO_CONFIRM_ALLOW": "git-push"}, (False, "USER_ABORTED")),
            ("allow + clean starts", push, {**on, "RUN_BLOCK_AUTO_CONFIRM_ALLOW": "git-push"}, (True, "")),
            ("other category stays blocking", push, {**on, "RUN_BLOCK_AUTO_CONFIRM_ALLOW": "git-history"}, (False, "USER_ABORTED")),
        ]
        for name, script, env, expected in cases:
            with self.subTest(name):
                result, tty_out = self._auto_confirm_start(script, env)
                self.assertEqual(result, expected)
                self.assertEqual(tty_out.count("╭─ START STEP "), 1)
        with self.subTest("allowed finding Enter confirms"):
            result, _ = self._auto_confirm_start(push, {"RUN_BLOCK_AUTO_CONFIRM_ALLOW": "git-push"}, tty_input="\n")
            self.assertEqual(result, (True, ""))
        with self.subTest("unicode-spoof never allowed"):
            env = {**on, "RUN_BLOCK_AUTO_CONFIRM_ALLOW": "git-push,unicode-spoof"}
            result, _ = self._auto_confirm_start("echo \u202ehi\n", env)
            self.assertEqual(result, (False, "USER_ABORTED"))
        with self.subTest("conflict never auto-starts"):
            conflict = {"reason": "s1/1 already exists", "append_label": "s1/2", "allow_overwrite": True, "copy_path": None}
            result, _ = self._auto_confirm_start(clean, on, conflict=conflict)
            self.assertEqual(result, (False, ""))
        with self.subTest("auto_yes unchanged"):
            result, _ = self._auto_confirm_start(push, on, auto_yes=True)
            self.assertEqual(result, (True, ""))

    def test_auto_confirm_hold_file_suspends_every_decision(self):
        hold = self.tmp / "hold"
        clean, push = "echo hi\n", "git push origin main\n"
        base = {"RUN_BLOCK_AUTO_CONFIRM_START": "clean", "RUN_BLOCK_AUTO_CONFIRM_ALLOW": "git-push"}
        for name, hold_env in (("unset", {}), ("empty", {"RUN_BLOCK_AUTO_CONFIRM_HOLD_FILE": ""})):
            with self.subTest("start " + name):
                result, _ = self._auto_confirm_start(push, {**base, **hold_env})
                self.assertEqual(result, (True, ""))
        env = {**base, "RUN_BLOCK_AUTO_CONFIRM_HOLD_FILE": str(hold)}
        with self.subTest("start without file"):
            self.assertEqual(self._auto_confirm_start(push, env)[0], (True, ""))
        hold.write_text("", encoding="utf-8")
        self.addCleanup(lambda: hold.unlink(missing_ok=True))
        with self.subTest("start and allow held"):
            self.assertEqual(self._auto_confirm_start(clean, env)[0], (False, "USER_ABORTED"))
            self.assertEqual(self._auto_confirm_start(push, env)[0], (False, "USER_ABORTED"))
        with self.subTest("auto_yes unchanged"):
            self.assertEqual(self._auto_confirm_start(push, env, auto_yes=True)[0], (True, ""))
        hold.unlink()
        with unittest.mock.patch.dict(os.environ, {**env, "RUN_BLOCK_AUTO_CONFIRM_END_BYTES": "1000",
                                                   "RUN_BLOCK_AUTO_CONFIRM_REOPEN": "on"}):
            out = self.tmp / "e" / "out"
            out.parent.mkdir(parents=True)
            out.write_text("x\n", encoding="utf-8")
            sd = self.tmp / "e"
            with self.subTest("end_bytes"):
                self.assertTrue(self.mod._end_auto_confirmed(out, sd / "prompt.md"))
                hold.write_text("", encoding="utf-8")
                self.assertFalse(self.mod._end_auto_confirmed(out, sd / "prompt.md"))
                hold.unlink()
                self.assertTrue(self.mod._end_auto_confirmed(out, sd / "prompt.md"))
            with self.subTest("reopen"):
                self.assertTrue(self.mod.auto_confirm_reopen())
                hold.write_text("", encoding="utf-8")
                self.assertFalse(self.mod.auto_confirm_reopen())
                hold.unlink()
                self.assertTrue(self.mod.auto_confirm_reopen())

    def test_end_step_interrupted_never_auto_confirms_and_sigint_confirms(self):
        sd = Path(self.tmp) / "s1" / "1"
        sd.mkdir(parents=True)
        out = sd / "out"
        out.write_text("x\n", encoding="utf-8")
        with unittest.mock.patch.dict(os.environ, {"RUN_BLOCK_AUTO_CONFIRM_END_BYTES": "1000"}):
            self.assertTrue(self.mod._end_auto_confirmed(out, out))
            self.mod.write_step_meta(sd, duration_ms=5, exit_code=130, outcome="interrupted")
            self.assertFalse(self.mod._end_auto_confirmed(out, out))
        fake_stdout = io.StringIO()
        fake_stdout.isatty = lambda: True  # type: ignore[method-assign]
        tty_w = io.StringIO()
        tty_w.close = lambda: None  # type: ignore[method-assign]
        with unittest.mock.patch.object(self.mod, "clipboard_mode", return_value="prompt"), \
             unittest.mock.patch.object(self.mod, "clipboard_command", return_value=(["pbcopy"], "pbcopy")), \
             unittest.mock.patch.object(self.mod, "open_tty", return_value=(tty_w, io.StringIO(""))), \
             unittest.mock.patch.object(self.mod, "read_clipboard_key", side_effect=KeyboardInterrupt), \
             unittest.mock.patch.object(self.mod, "copy_file_to_clipboard", return_value=True) as mock_copy, \
             unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((100, 30))), \
             unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
            self.assertEqual(self.mod.offer_clipboard_copy("s1/1", out, rc=130), "copy")
        self.assertTrue(mock_copy.called)

    def test_end_step_auto_confirm_end_bytes_and_min_rule(self):
        out = Path(self.tmp) / "e" / "out"
        out.parent.mkdir(parents=True)
        out.write_text("x" * 100 + "\n", encoding="utf-8")
        fake_stdout = io.StringIO()
        fake_stdout.isatty = lambda: True  # type: ignore[method-assign]
        cases = [
            ("default off", {}, False),
            ("within limit", {"RUN_BLOCK_AUTO_CONFIRM_END_BYTES": "101"}, True),
            ("above limit", {"RUN_BLOCK_AUTO_CONFIRM_END_BYTES": "100"}, False),
            ("min with large_output_bytes", {
                "RUN_BLOCK_AUTO_CONFIRM_END_BYTES": "1000", "RUN_BLOCK_LARGE_OUTPUT_BYTES": "50"}, False),
            ("large limit above end limit", {
                "RUN_BLOCK_AUTO_CONFIRM_END_BYTES": "1000", "RUN_BLOCK_LARGE_OUTPUT_BYTES": "5000"}, True),
        ]
        for name, env, copied in cases:
            with self.subTest(name):
                tty_w = io.StringIO()
                tty_w.close = lambda: None  # type: ignore[method-assign]
                with unittest.mock.patch.dict(os.environ, env), \
                     unittest.mock.patch.object(self.mod, "clipboard_mode", return_value="prompt"), \
                     unittest.mock.patch.object(self.mod, "clipboard_command", return_value=(["pbcopy"], "pbcopy")), \
                     unittest.mock.patch.object(self.mod, "open_tty", return_value=(tty_w, io.StringIO("n\n"))), \
                     unittest.mock.patch.object(self.mod, "copy_file_to_clipboard", return_value=True) as mock_copy, \
                     unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((100, 30))), \
                     unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
                    result = self.mod.offer_clipboard_copy("s1/1", out, rc=0)
                self.assertEqual(result, "copy" if copied else "skip")
                self.assertEqual(mock_copy.called, copied)
                self.assertEqual(tty_w.getvalue().count("╭─ END STEP "), 1)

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

    def test_closing_status_fallback_and_optional_card_cap(self):
        status = "✓ " + "segment " * 12 + "done"
        bottom = "╰" + "─" * (self.mod.RULE_COLS - 1)
        def _rows(raw: str) -> list[str]:
            return [ln.removeprefix("\r\033[K") for ln in raw.split("\n") if ln]

        with unittest.mock.patch.object(self.mod, "_use_color", return_value=False):
            with unittest.mock.patch.object(self.mod, "_term_size", side_effect=StopIteration):
                rendered = self.mod._format_closing_status(status, bottom)
            rows = _rows(rendered)
            self.assertEqual(rows[-1], bottom)
            self.assertEqual(
                [r.removeprefix("│ ") for r in rows[:-1]],
                self.mod._wrap_box_line(status, 78),
            )
            with unittest.mock.patch.object(self.mod, "MAX_CARD_COLS", 50), \
                 unittest.mock.patch.object(self.mod, "_term_size", side_effect=StopIteration):
                capped_fb = self.mod._format_closing_status(status, bottom)
            fb_rows = _rows(capped_fb)
            self.assertEqual(
                [r.removeprefix("│ ") for r in fb_rows[:-1]],
                self.mod._wrap_box_line(status, 48),
            )
            wide = self.mod._format_closing_status(status, bottom, term_cols=120)
            wide_rows = _rows(wide)
            self.assertEqual(len(wide_rows), 2)
            self.assertEqual(wide_rows[0], f"│ {status}")
            with unittest.mock.patch.object(self.mod, "MAX_CARD_COLS", 70):
                capped = self.mod._format_closing_status(status, bottom, term_cols=120)
            cap_rows = _rows(capped)
            self.assertGreater(len(cap_rows), 2)
            self.assertTrue(all(self.mod.display_width(r) <= 70 for r in cap_rows[:-1]))

    def test_block_plan_edit_backup_recalc_and_syntax_error(self):
        # 1. START STEP prompt shows i(nfo), keeps d(etails) as alias
        self.assertEqual(self.mod._safety_prompt_suffix(True), "[Y/n] · e(dit)/i(nfo):")
        self.assertEqual(self.mod._safety_prompt_suffix(False), "[y/n] · e(dit)/i(nfo):")
        self.assertEqual(
            self.mod._safety_prompt_suffix(
                False, {"append_label": "s1/9", "allow_overwrite": True, "copy_path": "/x/out"}
            ),
            "[Y/n] · a(ppend)/o(verwrite)/e(dit)/i(nfo):",
        )
        self.assertEqual(
            self.mod._safety_prompt_suffix(False, {"append_label": "s1/9", "allow_overwrite": True}),
            "[y/n] · o(verwrite)/e(dit)/i(nfo):",
        )
        self.assertEqual(
            self.mod._safety_prompt_suffix(True, {"append_label": "s1/9", "allow_overwrite": False}),
            "[y/n] · e(dit)/i(nfo):",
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
        self.assertIn("-> Execute this block? [Y/n] · e(dit)/i(nfo):", tty_out)
        self.assertIn("-> Execute this block? [y/n] · e(dit)/i(nfo):", tty_out)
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
            self.assertIn("-> Copy to clipboard? [Y/n] · p(rompt)/i(nfo):", end_box)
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
        attach_stats = self.mod.stats_line(attach_file)
        assert attach_stats is not None
        self.assertRegex(tty_out, r"Stats:\s+" + self.mod.re.escape(f"{attach_stats} (edited)"))
        self._assert_inline_status(tty_out, f"✓ Copied {attach_file} to clipboard.", term_cols=120)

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

    def test_step_result_cards_edit_prompt_md_and_copy_it(self):
        cases = (("SYNTAX ERROR", 2, "out"), ("NOT RUN", 3, "out"), ("NOT RUN", 3, "error"))
        for kind, rc, name in cases:
            with self.subTest(kind=kind, name=name):
                step = self.tmp / f"{kind.replace(' ', '_')}_{name}" / "s1" / "1"
                step.mkdir(parents=True, exist_ok=True)
                f = step / name
                initial_out = "[s1/1] START\nsome failure\n\n[s1/1] END (exit 2)\n"
                f.write_text(initial_out, encoding="utf-8")
                seen: list[str] = []
                tty_out, mock_copy, _ = self._offer_clipboard_prompt(
                    f,
                    "p\np\n\n",
                    ["why did this fail?\n", "second question\n"],
                    kind,
                    extra_lines=[f"Output: {f}", "Error: some failure"],
                    rc=rc,
                    seen=seen,
                )
                prompt_path = step / self.mod.STEP_PROMPT_FILE
                self.assertEqual(seen, ["", "why did this fail?\n"])
                self.assertEqual(prompt_path.read_text(encoding="utf-8"), "second question\n")
                self.assertEqual(f.read_bytes(), initial_out.encode("utf-8"))
                self.assertFalse(step.joinpath(f"{name}.orig").exists())
                mock_copy.assert_called_once_with(["pbcopy"], f, prompt_path)
                self.assertIn("p(rompt)", tty_out)
                self.assertNotIn("(edited)", tty_out)
                self.assertEqual(tty_out.count("╭─ " + kind + " "), 3)
                # Initial card has no prompt; both redraws show the Prompt section with the latest text.
                self.assertEqual(tty_out.count("│ Prompt ("), 2)
                self.assertEqual(tty_out.count("why did this fail?"), 1)
                self.assertEqual(tty_out.count("second question"), 1)
                self.assertNotIn(b"\x1b", f.read_bytes())

    def test_start_session_inline_edit_refreshes_bundle_and_keeps_backup(self):
        b0 = self.tmp / "s1" / "0"
        b0.parent.mkdir(parents=True, exist_ok=True)
        b0.write_text("Session: s1\nold\n", encoding="utf-8")
        b0.with_name("0.raw").write_text("Session: s1\nold raw\n", encoding="utf-8")
        seen: list[str] = []

        def stub_editor(p, _r, _w):
            seen.append(p.read_text(encoding="utf-8"))
            p.write_text("Session: s1\nnew\n", encoding="utf-8")

        with unittest.mock.patch.object(self.mod, "open_script_in_editor", side_effect=stub_editor):
            changed = self.mod._edit_inline(b0, io.StringIO(), io.StringIO(), raw_source=b0.with_name("0.raw"))
        self.assertTrue(changed)
        self.assertEqual(seen, ["Session: s1\nold raw\n"])
        self.assertEqual(b0.read_text(encoding="utf-8"), "Session: s1\nnew\n")
        self.assertEqual(b0.with_name("0.orig").read_text(encoding="utf-8"), "Session: s1\nold\n")

    def test_start_session_edit_key_redraws_card_and_refreshes_meta(self):
        b0 = self.tmp / "s1" / "0"
        b0.parent.mkdir(parents=True, exist_ok=True)
        b0.write_text("Session: s1\nold\n", encoding="utf-8")
        calls: list[Path] = []

        def stub_editor(p, _r, _w):
            calls.append(p)
            p.write_text("Session: s1\nnew\n", encoding="utf-8")

        tty_out, mock_copy, refresh_calls = self._offer_clipboard_prompt_with(
            b0, "e\n\n", stub_editor
        )
        self.assertEqual(calls, [b0])
        self.assertEqual(refresh_calls, [b0])
        self.assertEqual(tty_out.count("╭─ START SESSION "), 2)
        self.assertIn("e(dit)", tty_out)
        self.assertIn("(edited)", tty_out)
        mock_copy.assert_called_once()

    def test_start_session_edit_key_editor_failure_keeps_card_and_file(self):
        b0 = self.tmp / "s1" / "0"
        b0.parent.mkdir(parents=True, exist_ok=True)
        b0.write_text("Session: s1\nold\n", encoding="utf-8")

        def stub_editor(_p, _r, _w):
            raise RuntimeError("no editor")

        with self.assertRaises(RuntimeError):
            self._offer_clipboard_prompt_with(b0, "e\n\n", stub_editor)
        self.assertEqual(b0.read_text(encoding="utf-8"), "Session: s1\nold\n")
        self.assertFalse(b0.with_name("0.orig").exists())

    def test_end_step_ignores_edit_key(self):
        f = self.tmp / "s1" / "1" / "out"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("[s1/1] START\nok\n\n[s1/1] END (exit 0)\n", encoding="utf-8")
        self.assertEqual(self.mod.read_clipboard_key(io.StringIO("e\n"), flush=False), "copy")
        self.assertEqual(self.mod.read_clipboard_key(io.StringIO("e\n"), flush=False, allow_edit=True), "edit")

    def _confirm_with_keys(self, script_path, keys, stub_editor, script_text):
        class _KeepOpenStringIO(io.StringIO):
            def close(self) -> None:
                pass

        fake_stdout = io.StringIO()
        fake_stdout.isatty = lambda: True  # type: ignore[method-assign]
        tty_w = _KeepOpenStringIO()
        with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
             unittest.mock.patch.object(self.mod, "open_tty", return_value=(tty_w, io.StringIO(keys))), \
             unittest.mock.patch.object(self.mod, "open_script_in_editor", side_effect=stub_editor), \
             unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((90, 24))), \
             unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
            result = self.mod.confirm_execution("s1/1", script_text, script_path=script_path)
        return result, tty_w.getvalue()

    def test_start_step_inline_edit_rescans_risks_and_keeps_backup(self):
        sdir = self.tmp / "s1" / "1"
        sdir.mkdir(parents=True, exist_ok=True)
        script = sdir / "block.sh"
        script.write_text("echo hi\n", encoding="utf-8")

        def stub_editor(p, _r, _w):
            p.write_text("rm -rf /tmp/f146_danger\n", encoding="utf-8")

        (approved, reason), out = self._confirm_with_keys(script, "e\ny\n", stub_editor, "echo hi\n")
        self.assertTrue(approved)
        self.assertEqual(reason, "")
        self.assertEqual(out.count("╭─ START STEP "), 2)
        self.assertIn("-> Execute this block? [Y/n] · e(dit)/i(nfo):", out)
        self.assertIn("-> Execute this block? [y/n] · e(dit)/i(nfo):", out)
        self.assertIn("Safety warnings (1):", out)
        self.assertIn("(edited)", out)
        self.assertEqual(script.with_name("block.orig.sh").read_text(encoding="utf-8"), "echo hi\n")

    def test_start_step_inline_edit_unchanged_or_failing_editor(self):
        sdir = self.tmp / "s1" / "1"
        sdir.mkdir(parents=True, exist_ok=True)
        script = sdir / "block.sh"
        script.write_text("echo hi\n", encoding="utf-8")
        (approved, _), out = self._confirm_with_keys(script, "e\ny\n", lambda p, r, w: None, "echo hi\n")
        self.assertTrue(approved)
        self.assertNotIn("(edited)", out)
        self.assertFalse(script.with_name("block.orig.sh").exists())
        # open_script_in_editor reports editor errors on the tty; the card survives them
        with unittest.mock.patch.object(self.mod.subprocess, "run", side_effect=OSError("boom")):
            (approved, _), out = self._confirm_with_keys(
                script, "e\nn\n", self.mod.open_script_in_editor, "echo hi\n"
            )
        self.assertFalse(approved)
        self.assertIn("[editor error: boom]", out)
        self.assertEqual(script.read_text(encoding="utf-8"), "echo hi\n")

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
        self._assert_inline_status(tty_out, f"✓ Copied {f} + {self.mod.STEP_PROMPT_FILE} to clipboard.", term_cols=100)

    def _offer_with_keys(self, out_path, keys, title_kind, stub_editor):
        class _KeepOpenStringIO(io.StringIO):
            def close(self) -> None:
                pass

        fake_stdout = io.StringIO()
        fake_stdout.isatty = lambda: True  # type: ignore[method-assign]
        tty_w = _KeepOpenStringIO()
        with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
             unittest.mock.patch.object(self.mod, "clipboard_mode", return_value="prompt"), \
             unittest.mock.patch.object(self.mod, "clipboard_command", side_effect=lambda p: (["pbcopy"], f"pbcopy < {p}")), \
             unittest.mock.patch.object(self.mod, "open_tty", return_value=(tty_w, io.StringIO(keys))), \
             unittest.mock.patch.object(self.mod, "open_script_in_editor", side_effect=stub_editor), \
             unittest.mock.patch.object(self.mod, "copy_file_to_clipboard", return_value=True), \
             unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((100, 30))), \
             unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
            self.mod.offer_clipboard_copy("s1/1", out_path, rc=2, title_kind=title_kind)
        return tty_w.getvalue()

    def test_inline_cards_edit_backing_artifact(self):
        for title_kind in ("END STEP", "NOT RUN", "SYNTAX ERROR"):
            with self.subTest(title_kind=title_kind):
                f = self.tmp / title_kind.replace(" ", "_") / "out"
                f.parent.mkdir()
                f.write_text("before\n", encoding="utf-8")
                seen: list[Path] = []

                def stub_editor(p: Path, _r, _w) -> None:
                    seen.append(p)
                    p.write_text("after edit\n", encoding="utf-8")

                tty_out = self._offer_with_keys(f, "e\n\n", title_kind, stub_editor)
                self.assertEqual(seen, [f])
                self.assertEqual(f.read_text(encoding="utf-8"), "after edit\n")
                self.assertEqual(f.with_name("out.orig").read_text(encoding="utf-8"), "before\n")
                self.assertEqual(tty_out.count(f"╭─ {title_kind} "), 2)
                self.assertIn("p(rompt)/e(dit)/i(nfo):", tty_out)
                self.assertIn("(edited)", tty_out)

    def test_inline_card_without_artifact_hides_edit(self):
        missing = self.tmp / "nothing" / "out"
        seen: list[Path] = []
        tty_out = self._offer_with_keys(missing, "e\n", "NOT RUN", lambda p, _r, _w: seen.append(p))
        self.assertEqual(seen, [])
        self.assertNotIn("e(dit)", tty_out)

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

    def test_auto_confirm_reopen_clears_completed_without_prompt(self):
        os.environ["RUN_BLOCK_AUTO_ARCHIVE"] = "0"
        self.addCleanup(os.environ.pop, "RUN_BLOCK_AUTO_ARCHIVE", None)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.mod.cmd_normal("s1/1", "echo one\n"), 0)
            self.assertEqual(self.mod.cmd_done("s1"), 0)
        sdir = self.tmp / "s1"
        self.assertTrue(self.mod.is_session_completed(sdir))
        args = ("s1/2", sdir, "2", sdir / "2" / "out", False)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.mod._guard_completed_session(*args), 2)
            self.assertEqual(self.mod.cmd_done("s1"), 0)
        self.assertTrue(self.mod.is_session_completed(sdir))
        os.environ["RUN_BLOCK_AUTO_CONFIRM_REOPEN"] = "on"
        self.addCleanup(os.environ.pop, "RUN_BLOCK_AUTO_CONFIRM_REOPEN", None)
        self.assertIsNone(self.mod._guard_completed_session(*args))
        self.assertFalse(self.mod.is_session_completed(sdir))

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

    def _truncate_card(self, out_path, keys):
        class _KeepOpenStringIO(io.StringIO):
            def close(self) -> None:
                pass

        fake_stdout = io.StringIO()
        fake_stdout.isatty = lambda: True  # type: ignore[method-assign]
        tty_w = _KeepOpenStringIO()
        with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
             unittest.mock.patch.object(self.mod, "clipboard_mode", return_value="prompt"), \
             unittest.mock.patch.object(self.mod, "clipboard_command", side_effect=lambda p: (["pbcopy"], f"pbcopy < {p}")), \
             unittest.mock.patch.object(self.mod, "open_tty", return_value=(tty_w, io.StringIO(keys))), \
             unittest.mock.patch.object(self.mod, "copy_file_to_clipboard", return_value=True) as mock_copy, \
             unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((100, 30))), \
             unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
            action = self.mod.offer_clipboard_copy("s1/1", out_path, rc=0)
        return action, tty_w.getvalue(), mock_copy

    def _truncatable_step(self):
        out = self.tmp / "s1" / "1" / "out"
        out.parent.mkdir(parents=True)
        data = "".join(f"line {i:04d} café\n" for i in range(400)).encode("utf-8")
        out.write_bytes(data)
        self.mod.write_step_meta(out.parent, duration_ms=5, exit_code=0)
        return out, data

    def test_end_step_truncate_key_prompts_for_bytes_and_copies_shortened_output(self):
        out, data = self._truncatable_step()
        action, tty_out, mock_copy = self._truncate_card(out, "t\n200\n\n")
        sent = out.with_name(self.mod.STEP_SENT_FILE)
        self.assertEqual(action, "copy")
        self.assertEqual(out.read_bytes(), data)
        self.assertFalse(out.with_name("out.orig").exists())
        mock_copy.assert_called_once_with(["pbcopy"], sent)
        self.assertEqual(tty_out.count("p(rompt)/e(dit)/t(runcate)/i(nfo):"), 2)
        self.assertEqual(tty_out.count(f"-> Keep how many bytes of {len(data)}? "), 1)
        self.assertEqual(tty_out.count("╭─ END STEP "), 2)
        self.assertNotIn("Discard", tty_out)
        meta = self.mod.read_step_meta(out.parent)
        self.assertIs(meta["truncated"], True)
        self.assertEqual(meta["truncation"]["original_bytes"], len(data))
        self.assertLessEqual(meta["truncation"]["kept_bytes"], 200)
        payload = sent.read_bytes()
        self.assertEqual(payload.count(b"[OUTPUT TRUNCATED ON PURPOSE BY THE OPERATOR"), 1)
        self.assertEqual(payload.count(b"[OUTPUT ABOVE WAS TRUNCATED ON PURPOSE BY THE OPERATOR"), 1)
        self.assertTrue(payload.endswith(b"see the marker where the gap is.]\n"))
        self.assertNotIn(b"\x1b", payload)
        self._assert_inline_status(tty_out, f"✓ Copied {sent} to clipboard.", term_cols=100)

    def test_end_step_truncate_invalid_or_covering_size_keeps_whole_output(self):
        out, data = self._truncatable_step()
        for keys in ("t\nabc\n\n", "t\n0\n\n", f"t\n{len(data)}\n\n"):
            with self.subTest(keys=keys):
                action, tty_out, mock_copy = self._truncate_card(out, keys)
                self.assertEqual(action, "copy")
                mock_copy.assert_called_once_with(["pbcopy"], out)
                self.assertFalse(out.with_name(self.mod.STEP_SENT_FILE).exists())
                self.assertNotIn("truncated", self.mod.read_step_meta(out.parent))
                self.assertEqual(out.read_bytes(), data)

    def test_truncate_key_only_on_end_step_with_meta(self):
        self.assertEqual(self.mod.read_clipboard_key(io.StringIO("t\n"), flush=False), "copy")
        self.assertEqual(
            self.mod.read_clipboard_key(io.StringIO("t\n"), flush=False, allow_truncate=True), "truncate"
        )
        f = self.tmp / "NOT_RUN" / "out"
        f.parent.mkdir()
        f.write_text("x\n", encoding="utf-8")
        self.mod.write_step_meta(f.parent, duration_ms=0, exit_code=0, outcome="not-run")
        self.assertNotIn("t(runcate)", self._offer_with_keys(f, "\n", "NOT RUN", lambda p, _r, _w: None))
        self.assertNotIn("t(runcate)", self.mod._clipboard_prompt_line("END STEP", allow_edit=True))

    def test_read_byte_count_accepts_only_positive_ascii_integers(self):
        for raw, want in (("4096\n", 4096), (" 12 \n", 12), ("0\n", None), ("-5\n", None),
                          ("4k\n", None), ("１２\n", None), ("", None), ("\x1b\n", None)):
            with self.subTest(raw=raw):
                self.assertEqual(self.mod.read_byte_count(io.StringIO(raw), io.StringIO()), want)

    def test_truncated_payload_reaches_clipboard_and_tool_handoff(self):
        out, data = self._truncatable_step()
        self.mod.truncate_step_output(out, out, 300)
        sent = out.with_name(self.mod.STEP_SENT_FILE)
        prompt_path = out.with_name(self.mod.STEP_PROMPT_FILE)
        prompt_path.write_text("look at the tail\n", encoding="utf-8")
        self.assertEqual(self.mod.step_output_payload(out), sent.read_bytes())
        self.assertEqual(self.mod.step_payload(out), self.mod.clipboard_payload(sent, prompt_path))
        with unittest.mock.patch.object(self.mod, "handoff_tool", return_value=True):
            self.assertEqual(self.mod.copy_step_result(out), f"✓ Sent {sent} + {self.mod.STEP_PROMPT_FILE} to model.")
        self.assertNotIn(b"\x1b", self.mod.step_payload(out))


class TestHandoffTool(RunBlockTestCase):
    def test_tool_handoff_labels_and_no_clipboard_spawn(self):
        import unittest.mock

        out = self.tmp / "out"
        out.write_text("hello\n", encoding="utf-8")
        default_line = self.mod._clipboard_prompt_line("END STEP")
        self.assertIn("Copy to clipboard?", default_line)
        os.environ["RUN_BLOCK_HANDOFF"] = "tool"
        self.assertIn("Send output to model?", self.mod._clipboard_prompt_line("END STEP", allow_repair=True))
        with unittest.mock.patch.object(self.mod.shutil, "which", side_effect=AssertionError("lookup")), \
             unittest.mock.patch.object(self.mod.subprocess, "run", side_effect=AssertionError("spawn")):
            clip = self.mod.clipboard_command(out)
            self.assertIsNotNone(clip)
            self.assertTrue(self.mod.copy_file_to_clipboard(clip[0], out))
            self.assertIn("to model", self.mod.copy_step_result(out))
        self.assertFalse(self.mod.copy_file_to_clipboard(clip[0], self.tmp / "missing"))


class CardPhaseWaitingTests(RunBlockTestCase):
    """Modal confirmations, the prompt editor, and i(nfo) stay inside one waiting event per card."""

    def _tty_patches(self, tty_input):
        fake_stdout = io.StringIO()
        fake_stdout.isatty = lambda: True  # type: ignore[method-assign]
        tty_w = io.StringIO()
        tty_w.close = lambda: None  # type: ignore[method-assign]
        mod = self.mod
        return (
            unittest.mock.patch.object(mod, "no_clipboard", return_value=False),
            unittest.mock.patch.object(mod, "open_tty", return_value=(tty_w, io.StringIO(tty_input))),
            unittest.mock.patch.object(mod, "_show_info_fullscreen", return_value={}),
            unittest.mock.patch.object(mod.shutil, "get_terminal_size", return_value=os.terminal_size((100, 30))),
            unittest.mock.patch.object(mod.sys, "stdout", fake_stdout),
        )

    def test_start_step_info_edit_and_explicit_confirmation_emit_one_waiting(self):
        sdir = self.mod.start_session("s1")
        block = sdir / "1" / "block.sh"
        block.parent.mkdir(parents=True)
        script_text = "git push origin main\n"
        block.write_text(script_text, encoding="utf-8")
        finish = self._phase_open("s1/1")
        p1, p2, p3, p4, p5 = self._tty_patches("i\ne\ny\n")
        with p1, p2, p3, p4, p5, unittest.mock.patch.object(self.mod, "_edit_inline", return_value=False):
            approved, _ = self.mod.confirm_execution("s1/1", script_text, script_path=block)
        self.assertTrue(approved)
        self.assertEqual(finish(), [("waiting", "start", "s1/1"), ("done", None, "s1/1")])

    def test_end_step_info_and_prompt_editor_emit_one_waiting(self):
        sdir = self.mod.start_session("s1")
        out = sdir / "1" / "out"
        out.parent.mkdir(parents=True)
        out.write_text("hi\n", encoding="utf-8")
        finish = self._phase_open("s1/1")
        mod = self.mod
        p1, p2, p3, p4, p5 = self._tty_patches("i\np\ny\n")
        with p1, p2, p3, p4, p5, \
             unittest.mock.patch.object(mod, "clipboard_mode", return_value="prompt"), \
             unittest.mock.patch.object(mod, "clipboard_command", side_effect=lambda p: (["cat"], f"cat {p}")), \
             unittest.mock.patch.object(mod, "copy_file_to_clipboard", return_value=True), \
             unittest.mock.patch.object(mod, "edit_step_prompt", return_value=False) as edit_prompt:
            action = mod.offer_clipboard_copy("s1/1", out, rc=0)
        self.assertEqual(action, "copy")
        edit_prompt.assert_called_once()
        self.assertEqual(finish(), [("waiting", "end", "s1/1"), ("done", None, "s1/1")])


if __name__ == "__main__":
    unittest.main()
