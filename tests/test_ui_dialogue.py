#!/usr/bin/env python3
"""Tests for the fullscreen step dialogue (src/ui_dialogue.py)."""

import io
import os
import unittest
import unittest.mock

from helpers import RunBlockTestCase


class TestUiDialogue(RunBlockTestCase):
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

        # 1. Clean blocks offer Execute script / Copy prompt only (no Skip, no question line)
        res, frames = self._run_dialogue(["enter"], **base)
        self.assertEqual(res["decision"], "yes")
        for text, count in (("› Execute script", 1), ("Write prompt", 0), ("Copy prompt only", 1),
                            ("Skip / abort", 0), ("Execute this block?", 0)):
            with self.subTest(text=text):
                self.assertEqual(frames[0].count(text), count)
        self.assertEqual(self._run_dialogue(["copy"], **base)[0]["decision"], "yes")

        # 2. Safety warnings keep Execute selected and confirm in place (y/Enter confirm, other keys cancel)
        finding = {"category": "fs-destructive", "snippet": "rm -rf /tmp/x"}
        res, frames = self._run_dialogue(["enter", "esc", "enter", "enter"], findings=[finding], **base)
        self.assertEqual(res["decision"], "yes")
        self.assertEqual(frames[0].count("Safety [fs-destructive]: rm -rf /tmp/x"), 1)
        self.assertEqual(frames[0].count("› Execute script"), 1)
        self.assertGreaterEqual(frames[1].count(self.mod.SAFETY_CONFIRM), 1)
        self.assertEqual(frames[2].count(self.mod.SAFETY_CONFIRM), 0)
        self.assertGreaterEqual(frames[3].count(self.mod.SAFETY_CONFIRM), 1)

        # 3. Conflicts offer Copy / Append / Overwrite / Cancel (Copy only when out exists)
        conflict = {"reason": "s1/1 already exists", "append_label": "s1/2", "allow_overwrite": True,
                    "copy_path": str(step_dir / "out")}
        res, frames = self._run_dialogue(["enter"], conflict=conflict, **base)
        self.assertEqual(res["decision"], "copy")
        for text in ("Conflict: s1/1 already exists", "› Copy existing", "Append as s1/2", "Overwrite step", "Cancel"):
            with self.subTest(text=text):
                self.assertEqual(frames[0].count(text), 1)
        no_copy = {**conflict, "copy_path": None, "allow_overwrite": False}
        res, frames = self._run_dialogue(["left", "enter", "enter"], conflict=no_copy, **base)
        self.assertEqual(res["decision"], "append")
        self.assertGreaterEqual(frames[2].count("Append as s1/2?"), 1)
        self.assertEqual(frames[0].count("Overwrite step"), 0)

        # 4. Esc never leaves the overview; q asks first and any key but y cancels
        res, frames = self._run_dialogue(["esc", "quit", "esc", "quit", "copy"], **base)
        self.assertEqual(res["action"], "back")
        self.assertEqual(frames[1].count(self.mod.LEAVE_CONFIRM), 0)
        self.assertGreaterEqual(frames[2].count(self.mod.LEAVE_CONFIRM), 1)
        self.assertEqual(frames[3].count(self.mod.LEAVE_CONFIRM), 0)

        # 5. Copy prompt only needs a prompt: an empty editor session copies nothing
        with unittest.mock.patch.object(self.mod, "open_script_in_editor") as mock_editor:
            res, frames = self._run_dialogue(["right", "enter", "back", "copy"], **base)
        mock_editor.assert_called_once()
        self.assertGreaterEqual(sum(f.count("✗ Prompt is empty; write a prompt first") for f in frames), 1)
        self.assertFalse((step_dir / "out").exists())
        self.assertFalse((step_dir / self.mod.STEP_PROMPT_FILE).exists())

        # 6. Copy prompt only records NOT RUN, copies it with the prompt, and offers Paste in place
        (step_dir / self.mod.STEP_PROMPT_FILE).write_text("plan next\n", encoding="utf-8")
        out = step_dir / "out"
        with unittest.mock.patch.object(self.mod, "copy_step_result", return_value="✓ Copied.") as mock_copy:
            res, frames = self._run_dialogue(["right", "enter", "back", "copy"], **base)
        mock_copy.assert_called_once_with(out)
        self.assertEqual(out.read_text(encoding="utf-8"), "[s1/1] NOT RUN: skipped by user; see prompt below.\n")
        self.assertEqual(self.mod.read_step_meta(step_dir).get("outcome"), "not-run")
        self.assertEqual(res["reopen"]["title_kind"], "NOT RUN")
        self.assertEqual(frames[2].count("› Paste from clipboard"), 1)
        self.assertEqual(frames[2].count("✓ Copied."), 1)

        # 7. History views of START STEP present no dialogue
        _, frames = self._run_dialogue(["back", "copy"], **{k: v for k, v in base.items() if k != "dialogue"})
        self.assertEqual(frames[0].count("Execute script"), 0)

    def test_actions_dialogue_end_step_copy_and_paste(self):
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
            res, frames = self._run_dialogue(["right", "left", "enter", "enter", "enter", "enter"], **base)

        # 1. Copy to clipboard runs in place and advances to Paste from clipboard; invalid pastes stay on the step with the error
        self.assertEqual(res, {"action": "paste", "reply": reply("s1"), "session": "s1", "edited": False})
        mock_copy.assert_called_once_with(out)
        self.assertEqual(len(frames), 6)
        for text, count in (("› Copy to clipboard", 1), ("Copy prompt only", 1), ("Paste from clipboard", 1),
                            ("Write prompt", 0), ("End session", 0), ("What next?", 0), ("y: copy", 0), ("Large output", 0)):
            with self.subTest(text=text):
                self.assertEqual(frames[0].count(text), count)
        self.assertEqual(frames[1].count("› Copy prompt only"), 1)
        self.assertEqual(frames[3].count("✓ Copied out to clipboard."), 1)
        self.assertEqual(frames[3].count("› Paste from clipboard"), 1)
        self.assertEqual(frames[4].count("✗ Clipboard block belongs to session s9"), 1)
        self.assertEqual(frames[5].count("✗ no executable"), 1)
        self.assertEqual(frames[5].count("› Paste from clipboard"), 1)

        # 2. A missing clipboard utility is reported in place
        with unittest.mock.patch.object(self.mod, "clipboard_read_command", return_value=None):
            res, frames = self._run_dialogue(["paste", "back", "copy"], **base)
        self.assertEqual(res["action"], "back")
        self.assertEqual(frames[1].count("✗ No clipboard utility found"), 1)

        # 3. Failed steps list the exit summary in Actions
        res, frames = self._run_dialogue(["back", "copy"], **{**base, "rc": 3})
        self.assertEqual(frames[0].count("Exit: 3"), 1)

        # 4. The END STEP menu has no End session choice (models finish with a [<session>] DONE reply)
        self.assertNotIn("done", [cid for cid, _ in [self.mod._copy_choice(), self.mod._prompt_only_choice(), self.mod.PASTE_CHOICE]])

    def test_actions_dialogue_start_session_copies_bundle_in_place(self):
        sdir = self.mod.start_session("s1")
        bundle = sdir / "0"
        bundle.write_text("Session: s1\nNext-Block: s1/1\n", encoding="utf-8")
        base = {"title_kind": "START SESSION", "label": "s1/0", "sdir": sdir, "out_path": bundle,
                "edit_target": bundle, "allow_copy": True, "dialogue": "session"}
        with unittest.mock.patch.object(self.mod, "clipboard_command", return_value=(["cat"], "cat < 0")), \
             unittest.mock.patch.object(self.mod, "copy_file_to_clipboard", return_value=True) as mock_copy:
            res, frames = self._run_dialogue(["enter", "back"], **base)
        self.assertEqual(res["action"], "back")
        mock_copy.assert_called_once_with(["cat"], bundle)
        self.assertEqual(frames[0].count("› Copy to clipboard"), 1)
        toast_raw = f"[✓ Copied {bundle} to clipboard.]"
        expected_toast = self.mod.layout_fit(toast_raw, min(100, self.mod._vis_w(toast_raw))).rstrip()
        self.assertEqual(frames[1].count(expected_toast), 1)
        self.assertEqual(frames[1].count("› Paste from clipboard"), 1)
        for text in ("Execute script", "Copy prompt only", "End session"):
            with self.subTest(text=text):
                self.assertEqual(frames[0].count(text), 0)

    def test_paste_keeps_the_alternate_screen_until_the_next_view_leaves(self):
        sdir, step_dir, _ = self._dialogue_step()
        out = step_dir / "out"
        out.write_text("[s1/1] START\nhi\n[s1/1] END (1ms)\n", encoding="utf-8")
        fence = chr(96) * 3
        reply = f"Next.\n\n{fence}bash\nrun s1/2 <<'RUN_BLOCK'\necho two\nRUN_BLOCK\n{fence}\n"
        base = {"title_kind": "END STEP", "label": "s1/1", "sdir": sdir, "out_path": out, "edit_target": out,
                "rc": 0, "allow_copy": True, "dialogue": "end"}
        buf = io.StringIO()

        def view(keys):
            it = iter(keys)
            with unittest.mock.patch.object(self.mod, "_read_pager_key", side_effect=lambda *a, **k: next(it)), \
                 unittest.mock.patch.object(self.mod, "_term_size", return_value=(100, 40)), \
                 unittest.mock.patch.object(self.mod, "clipboard_read_command", return_value=["cat"]), \
                 unittest.mock.patch.object(self.mod, "read_clipboard_text", return_value=reply):
                return self.mod._show_info_view(tty_r=io.StringIO(), tty_w=buf, **base)

        handoff = self.mod.fullscreen_handoff
        self.assertEqual([handoff({"action": "decision", "decision": d}) for d in ("overwrite", "append", "yes", "no")],
                         [True, True, False, False])
        self.assertFalse(handoff({"action": "back"}))
        self.assertEqual(view(["paste"])["action"], "paste")
        self.assertNotIn("\033[?1049l", buf.getvalue())
        self.assertTrue(self.mod._ALT_SCREEN["held"])
        self.mod.main_screen_write(buf, "CLOSED\n")
        self.assertEqual(view(["quit", "enter"])["action"], "back")
        self.assertEqual(buf.getvalue().count("\033[?1049h"), 1)
        self.assertTrue(buf.getvalue().endswith("\033[?1049lCLOSED\n"))
        self.assertFalse(self.mod._ALT_SCREEN["held"])

    def test_hidden_inline_card_opens_fullscreen_then_redraws_after_leaving(self):
        sdir = self.mod.start_session("s1")
        bundle = sdir / "0"
        bundle.write_text("Session: s1\nNext-Block: s1/1\n", encoding="utf-8")

        class _KeepOpen(io.StringIO):
            def close(self) -> None:
                pass

        tty_w = _KeepOpen()
        fake_stdout = io.StringIO()
        fake_stdout.isatty = lambda: True  # type: ignore[method-assign]
        self.mod._ALT_SCREEN.update(held=True, closer="│ ✓ Pasted.\n")
        with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
             unittest.mock.patch.object(self.mod, "clipboard_mode", return_value="prompt"), \
             unittest.mock.patch.object(self.mod, "clipboard_command", return_value=(["cat"], "cat")), \
             unittest.mock.patch.object(self.mod, "open_tty", return_value=(tty_w, io.StringIO("esc\n"))), \
             unittest.mock.patch.object(self.mod, "_show_info_fullscreen", return_value={"action": "back"}) as mock_info, \
             unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((100, 30))), \
             unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
            self.mod.offer_clipboard_copy("s1/0", bundle, title_kind="START SESSION", sdir=sdir)
        mock_info.assert_called_once()
        shown = tty_w.getvalue()
        self.assertTrue(shown.startswith(self.mod._ALT_SCROLL_OFF + "\033[?25h\033[?1049l│ ✓ Pasted.\n"))
        self.assertEqual(shown.count("╭─ START SESSION "), 1)
        self.assertIn("Skipped clipboard copy.", shown)
        self.assertFalse(self.mod._ALT_SCREEN["held"])

    def test_inline_syntax_error_and_not_run_cards_bind_end_dialogue_in_info(self):
        class _KeepOpen(io.StringIO):
            def close(self) -> None:
                pass

        fake_stdout = io.StringIO()
        fake_stdout.isatty = lambda: True  # type: ignore[method-assign]
        cases = (
            ("SYNTAX ERROR", "[s1/1] SYNTAX ERROR (exit 2)\nline 1: unexpected EOF\n"),
            ("NOT RUN", "[s1/1] NOT RUN: skipped by user\n"),
        )
        sdir, step_dir, _ = self._dialogue_step()
        out = step_dir / "out"
        for title_kind, out_body in cases:
            with self.subTest(title_kind=title_kind):
                out.write_text(out_body, encoding="utf-8")
                tty_w = _KeepOpen()
                pager_keys = iter(["quit", "enter"])
                with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
                     unittest.mock.patch.object(self.mod, "clipboard_mode", return_value="prompt"), \
                     unittest.mock.patch.object(self.mod, "clipboard_command", return_value=(["cat"], "cat")), \
                     unittest.mock.patch.object(self.mod, "open_tty", return_value=(tty_w, io.StringIO("i\nesc\n"))), \
                     unittest.mock.patch.object(self.mod, "_read_pager_key", side_effect=lambda *a, **k: next(pager_keys)), \
                     unittest.mock.patch.object(self.mod, "_supports_utf8", return_value=True), \
                     unittest.mock.patch.object(self.mod, "_term_size", return_value=(100, 40)), \
                     unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
                    self.mod.offer_clipboard_copy("s1/1", out, rc=2, title_kind=title_kind, sdir=sdir)
                frames = [self.mod.ANSI_RE.sub("", fr) for fr in tty_w.getvalue().split("\x1b[H")[1:]]
                self.assertGreaterEqual(len(frames), 1)
                self.assertEqual(frames[0].count("› Copy to clipboard"), 1)
                self.assertEqual(frames[0].count("Copy prompt only"), 1)
                self.assertEqual(frames[0].count("Paste from clipboard"), 1)
                self.assertEqual(frames[0].count("(no actions for this card)"), 0)

    def test_actions_dialogue_large_output_guard_and_prompt_only_copy(self):
        sdir, step_dir, _ = self._dialogue_step()
        out = step_dir / "out"
        out.write_bytes(b"x" * (self.mod.large_output_bytes() + 1))
        base = {"title_kind": "END STEP", "label": "s1/1", "sdir": sdir, "out_path": out, "edit_target": out,
                "rc": 0, "allow_copy": True, "dialogue": "end"}
        copied = []

        def stub_editor(p, _r, _w):
            p.write_text("fix it\n", encoding="utf-8")

        with unittest.mock.patch.object(self.mod, "copy_step_result", return_value="✓ Copied out.") as mock_copy, \
             unittest.mock.patch.object(self.mod, "clipboard_command", return_value=(["cat"], "cat < out")), \
             unittest.mock.patch.object(self.mod, "_pipe_to_clipboard", side_effect=lambda _c, data: copied.append(data) or True), \
             unittest.mock.patch.object(self.mod, "open_script_in_editor", side_effect=stub_editor):
            res, frames = self._run_dialogue(["enter", "esc", "enter", "copy", "left", "enter", "back", "copy"], **base)

        # 1. The warning is shown, and Copy to clipboard asks first (default No)
        self.assertEqual(res["action"], "back")
        self.assertEqual(frames[0].count("⚠ Large output: 97.7 KB"), 1)
        confirm = self.mod.large_copy_prompt(self.mod.large_output_bytes() + 1)
        self.assertGreaterEqual(frames[1].count(confirm), 1)
        self.assertEqual(frames[2].count(confirm), 0)
        mock_copy.assert_called_once_with(out)

        # 2. Copy prompt only writes the prompt first and copies the omitted-output notice plus prompt.md
        self.assertEqual(copied, [b"[s1/1] Output omitted (97.7 KB); see user prompt below.\n\nfix it\n"])
        self.assertGreaterEqual(sum(f.count("✓ Copied prompt.md (output omitted)") for f in frames), 1)

    def test_large_output_warning_follows_configured_bytes(self):
        sdir, step_dir, _ = self._dialogue_step()
        out = step_dir / "out"
        out.write_bytes(b"x" * 3000)
        with unittest.mock.patch.object(self.mod, "large_output_bytes", return_value=2500):
            self.assertEqual(self.mod.large_output_label(), "2500 bytes")
            self.assertIn("exceeds 2500 bytes", self.mod.large_output_warning(out))
        with unittest.mock.patch.object(self.mod, "large_output_bytes", return_value=3000):
            self.assertIsNone(self.mod.large_output_warning(out))
        with unittest.mock.patch.object(self.mod, "large_output_bytes", return_value=2000):
            self.assertEqual(self.mod.large_output_label(), "2 KB")

    def test_modal_confirmations_render_buttons_instead_of_inline_yes_no(self):
        texts = (self.mod.LEAVE_CONFIRM, self.mod.SAFETY_CONFIRM, self.mod.INTERRUPT_CONFIRM,
                 self.mod.DELETE_CONFIRM, self.mod.large_copy_prompt(self.mod.large_output_bytes() + 1))
        for text in texts:
            with self.subTest(text=text):
                self.assertNotIn("[y/N]", text)
        row = self.mod.ANSI_RE.sub("", self.mod.footer_line(["q: quit"], 80, modal=(self.mod.LEAVE_CONFIRM, "warn")))
        self.assertEqual(row.count("[ Yes (y/Enter) ] [ No (n/Esc) ]"), 1)
        self.assertEqual(row.count("q: quit"), 0)

    def test_conflict_overwrite_needs_modal_confirmation(self):
        sdir, step_dir, block = self._dialogue_step()
        base = {"title_kind": "START STEP", "label": "s1/1", "sdir": sdir, "script_path": block,
                "edit_target": block, "dialogue": "start"}
        conflict = {"reason": "s1/1 already exists", "append_label": "s1/2", "allow_overwrite": True, "copy_path": None}
        res, frames = self._run_dialogue(["left", "enter", "esc", "back"], conflict=conflict, **base)
        self.assertEqual(res["action"], "back")
        self.assertGreaterEqual(frames[2].count("Overwrite existing step?"), 1)
        self.assertEqual(frames[3].count("Overwrite existing step?"), 0)
        res, _ = self._run_dialogue(["left", "enter", "copy"], conflict=conflict, **base)
        self.assertEqual(res["decision"], "overwrite")

    def test_live_status_line_reports_operation_fraction(self):
        class _Live:
            def __init__(self, op):
                self.op = op

            def active_operation(self):
                return self.op

        cases = (
            ({"step": 2, "total": 3, "tag": "exec", "desc": "say hi"}, "[2/3] [exec] say hi"),
            ({"step": 1, "tag": "exec", "desc": ""}, "[1] [exec]"),
            (None, ""),
        )
        for op, want in cases:
            with self.subTest(op=op):
                self.assertEqual(self.mod.live_status_line(_Live(op)), want)

    def test_toast_expires_after_ttl_even_while_navigating(self):
        sdir, step_dir, block = self._dialogue_step()
        out = step_dir / "out"
        out.write_text("[s1/1] START\nhi\n[s1/1] END (1ms)\n", encoding="utf-8")
        base = {"title_kind": "END STEP", "label": "s1/1", "sdir": sdir, "script_path": block,
                "out_path": out, "edit_target": out, "rc": 0, "dialogue": "end"}
        clock = [0.0]

        def keys():
            yield "paste"
            clock[0] = 1.0
            yield "down"
            clock[0] = 1.0 + self.mod.TOAST_TTL_S
            yield "down"
            yield "quit"
            yield "enter"

        with unittest.mock.patch.object(self.mod.time, "monotonic", side_effect=lambda: clock[0]), \
             unittest.mock.patch.object(self.mod, "clipboard_read_command", return_value=None):
            res, frames = self._run_dialogue(keys(), **base)
        toast = "No clipboard utility found"
        self.assertEqual([fr.count(toast) for fr in frames[:4]], [0, 1, 1, 0])
        self.assertGreaterEqual(frames[4].count(self.mod.LEAVE_CONFIRM), 1)
        self.assertEqual(res["action"], "back")

    def test_completed_session_shows_done_pill_and_report_in_actions(self):
        sdir, step_dir, block = self._dialogue_step()
        out = step_dir / "out"
        out.write_text("[s1/1] START\nhi\n[s1/1] END (1ms)\n", encoding="utf-8")
        self.mod.set_session_completed(sdir, note="wrap", report="All done here.\nSecond line.")
        base = {"title_kind": "END STEP", "label": "s1/1", "sdir": sdir, "script_path": block,
                "out_path": out, "edit_target": out, "rc": 0, "dialogue": "end"}
        res, frames = self._run_dialogue(["back"], **base)
        self.assertEqual(res["action"], "back")
        self.assertEqual(frames[0].count("[✓ DONE]"), 1)
        self.assertEqual(frames[0].count("✓ Session completed: All done here."), 1)
        self.assertEqual(self.mod.read_session_meta(sdir)["completed_report"], "All done here.\nSecond line.")


    def test_paste_done_reply_materializes_and_focuses_completion_card(self):
        sdir, step_dir, _ = self._dialogue_step()
        out = step_dir / "out"
        out.write_text("[s1/1] START\nhi\n[s1/1] END (1ms)\n", encoding="utf-8")
        done_reply = "Final verification passed.\nAll checks are green.\n\n[s1] DONE: finished\n"
        base = {"title_kind": "END STEP", "label": "s1/1", "sdir": sdir, "out_path": out, "edit_target": out,
                "rc": 0, "allow_copy": True, "dialogue": "end"}
        with unittest.mock.patch.object(self.mod, "clipboard_read_command", return_value=["cat"]), \
             unittest.mock.patch.object(self.mod, "read_clipboard_text", return_value=done_reply):
            res, frames = self._run_dialogue(["paste", "back"], **base)
        self.assertEqual(res["action"], "back")
        self.assertTrue(self.mod.is_session_completed(sdir))
        self.assertIn("s1/2", self.mod.session_history_labels(sdir))
        last = frames[-1]
        self.assertIn("[1] Step 2: Input [DONE] · ", last)
        self.assertIn("Final verification passed.", last)
        self.assertIn("All checks are green.", last)
        self.assertIn("(no actions for this card)", last)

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
        return {"step": 2, "tag": "exec", "desc": "say bye", "total": 2}

    def elapsed(self):
        return 1.5

    def interrupt(self):
        self.interrupted = True

    def finish(self):
        self.out_path.write_text(self.text + "\n[s1/1] END (1.5s)\n", encoding="utf-8")
        self.rc, self.duration_s = 0, 1.5
        return 0


class TestUiDialogueLiveExecution(RunBlockTestCase):
    """In-place script executing: live Output/Log sections, running dialogue, and END STEP transition."""

    def _script(self):
        sdir = self.mod.start_session("s1")
        step_dir = sdir / "1"
        step_dir.mkdir(parents=True)
        script = step_dir / "block.sh"
        script.write_text("echo hi\necho bye\n", encoding="utf-8")
        return sdir, script, step_dir / "out"

    def _view(self, sdir, script, keys, executor, **kw):
        it = iter(keys)
        tty_w = io.StringIO()
        with unittest.mock.patch.object(self.mod, "_read_pager_key", side_effect=lambda *a, **k: next(it)), \
             unittest.mock.patch.object(self.mod, "_term_size", return_value=(100, 60)), \
             unittest.mock.patch.object(self.mod, "_supports_utf8", return_value=True):
            res = self.mod._show_info_view(
                title_kind="START STEP", label="s1/1", tty_r=io.StringIO(), tty_w=tty_w, sdir=sdir,
                script_path=script, edit_target=script, dialogue="start", executor=executor, **kw,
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
        self.assertEqual(
            by_name["Output Log"]["lines"],
            ["  ▸ [1/2] [exec] say hi · ✓ 250ms", "  ▸ [2/2] [exec] say bye · running", "  ", "  hello"],
        )
        self.assertEqual(sum("say hi" in ln for ln in by_name["Output"]["lines"]), 1)
        self.assertEqual(by_name["Output"]["full"].count("  hello"), 1)

    def test_approved_step_runs_in_place_then_switches_to_end_step_dialogue(self):
        sdir, script, out = self._script()
        live = _FakeLiveRun(self, out, ["hi\n", "bye\n"])
        res, frames = self._view(sdir, script, ["enter", "wake", "back", "wake", "wake", "back", "copy"], lambda: live)
        self.assertEqual(res["action"], "back")
        self.assertEqual(res["reopen"]["rc"], 0)
        self.assertEqual(res["reopen"]["dialogue"], "end")
        self.assertFalse(live.interrupted)
        running = frames[2]
        self.assertEqual(running.count("› Stop execution (SIGINT)"), 1)
        self.assertGreaterEqual(running.count("[exec] say bye"), 1)
        self.assertEqual(frames[4].count("Script is running; wait for it"), 1)
        last = frames[-1]
        self.assertEqual(last.count("Step 1: Output [LATEST] · ok (1.5s)"), 1)
        self.assertEqual(last.count("› Copy to clipboard"), 1)
        self.assertEqual(out.read_text(encoding="utf-8").count("bye"), 1)

    def test_running_dialogue_interrupts_the_child_only_after_confirmation(self):
        sdir, script, out = self._script()
        live = _FakeLiveRun(self, out, [])
        res, frames = self._view(sdir, script, ["enter", "enter", "esc", "wake", "back", "copy"], lambda: live)
        self.assertFalse(live.interrupted)
        self.assertGreaterEqual(frames[3].count(self.mod.INTERRUPT_CONFIRM), 1)
        self.assertEqual(res["action"], "back")
        live = _FakeLiveRun(self, out, [])
        res, _ = self._view(sdir, script, ["enter", "enter", "copy", "wake", "back", "copy"], lambda: live)
        self.assertTrue(live.interrupted)
        self.assertEqual(res["action"], "back")

    def test_autostart_runs_the_step_in_place_without_a_decision(self):
        sdir, script, out = self._script()
        live = _FakeLiveRun(self, out, ["hi\n", "bye\n"])
        res, _ = self._view(sdir, script, ["wake", "back", "wake", "wake", "back", "copy"], lambda: live, autostart=True)
        self.assertEqual(res["action"], "back")
        self.assertEqual(res["reopen"]["dialogue"], "end")
        self.assertEqual(out.read_text(encoding="utf-8").count("bye"), 1)

    def test_executor_deferral_returns_the_plain_decision(self):
        sdir, script, _ = self._script()
        res, _ = self._view(sdir, script, ["enter"], lambda: None)
        self.assertEqual((res["action"], res["decision"]), ("decision", "yes"))
        self.assertNotIn("reopen", res)


if __name__ == "__main__":
    unittest.main()
