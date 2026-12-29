#!/usr/bin/env python3
"""Tests for run --start --confirm (src/bundle.py, src/json_api.py, src/ui_prompt.py)."""

from __future__ import annotations

import io
import json
import unittest
import unittest.mock

from helpers import RunBlockTestCase


class _Tty(io.StringIO):
    def isatty(self):
        return True


class _KeepOpen(io.StringIO):
    def close(self):
        self.flush()


class StartConfirmTests(RunBlockTestCase):
    def _start(self, argv, *, tty=True, confirm_result=True, name="s1", mode="never"):
        out = _Tty() if tty else io.StringIO()
        mod = self.mod
        with unittest.mock.patch.object(mod.sys, "stdout", out), \
                unittest.mock.patch.object(mod, "clipboard_mode", return_value=mode), \
                unittest.mock.patch.object(mod, "confirm_start_continue", side_effect=confirm_result
                                           if isinstance(confirm_result, BaseException) else None,
                                           return_value=confirm_result
                                           if not isinstance(confirm_result, BaseException) else None) as ask:
            rc = mod.cmd_start(["--session", name, *argv], stdin_text="body\n")
        return rc, ask

    def _sdir(self, name="s1"):
        return self.mod.ensure_base() / name

    def test_default_start_does_not_ask(self):
        rc, ask = self._start([])
        self.assertEqual(rc, 0)
        ask.assert_not_called()
        self.assertFalse(self.mod.is_session_cancelled(self._sdir()))

    def test_confirm_enter_continues(self):
        rc, ask = self._start(["--confirm"])
        self.assertEqual(rc, 0)
        ask.assert_called_once()
        self.assertFalse(self.mod.is_session_cancelled(self._sdir()))

    def test_confirm_cancel_marks_session_and_refuses_steps(self):
        for i, result in enumerate((False, KeyboardInterrupt())):
            name = f"s{i + 1}"
            with self.subTest(result=repr(result)):
                rc, _ = self._start(["--confirm"], confirm_result=result, name=name)
                self.assertEqual(rc, 130)
                self.assertTrue(self.mod.is_session_cancelled(self._sdir(name)))
                self.assertTrue((self._sdir(name) / "0").is_file())
                proc = self._run([f"{name}/1"], input="echo hi\n")
                self.assertEqual(proc.returncode, 2, msg=proc.stderr)

    def test_confirm_without_terminal_does_not_ask(self):
        rc, ask = self._start(["--confirm"], tty=False)
        self.assertEqual(rc, 0)
        ask.assert_not_called()

    def test_prompt_mode_merges_confirmation_into_offer(self):
        for action, expected in (("cancel", 130), ("copy", 0)):
            with self.subTest(action=action):
                mod = self.mod
                with unittest.mock.patch.object(mod, "clipboard_command", return_value=(["cat"], "cat")), \
                        unittest.mock.patch.object(mod, "offer_clipboard_copy", return_value=action) as offer:
                    rc, ask = self._start(["--confirm"], mode="prompt", name=f"s{expected + 1}")
                self.assertEqual(rc, expected)
                ask.assert_not_called()
                self.assertTrue(offer.call_args.kwargs["confirm"])

    def test_json_out_cancelled_document(self):
        for i, exc in enumerate((False, KeyboardInterrupt())):
            name = f"j{i}"
            out = self.tmp / f"{name}.json"
            with self.subTest(result=repr(exc)):
                with unittest.mock.patch.object(self.mod.sys, "stdin", io.StringIO("body\n")), \
                        unittest.mock.patch.object(self.mod.sys, "stdout", _Tty()), \
                        unittest.mock.patch.object(self.mod, "clipboard_mode", return_value="never"), \
                        unittest.mock.patch.object(
                            self.mod, "confirm_start_continue",
                            side_effect=exc if isinstance(exc, BaseException) else None, return_value=exc):
                    rc = self.mod.run_start_json_out(
                        ["--session", name, "--confirm"], None, [], str(out), self.mod.render_start_session_card
                    )
                self.assertEqual(rc, 130)
                doc = json.loads(out.read_text(encoding="utf-8"))
                self.assertFalse(doc["ok"])
                self.assertEqual(doc["error"]["code"], "cancelled")
                self.assertEqual(doc["error"]["session"], name)
                self.assertTrue(self.mod.is_session_cancelled(self._sdir(name)))

    def test_confirm_keys(self):
        mod = self.mod
        cases = (
            ("q\n", "cancel"), ("", "cancel"), ("\n", "copy"), ("y\n", "copy"),
            ("n\n", "cancel"), ("N\n", "cancel"), ("no\n", "cancel"), ("p\n", "prompt"),
        )
        with unittest.mock.patch.object(mod, "HAS_PTY", False):
            for text, want in cases:
                with self.subTest(text=text):
                    self.assertEqual(mod.read_clipboard_key(io.StringIO(text), confirm=True), want)
            for text in ("q\n", "n\n", "no\n"):
                with self.subTest(text=text, confirm=False):
                    self.assertEqual(mod.read_clipboard_key(io.StringIO(text)), "skip")

    def test_confirm_raw_keys(self):
        mod = self.mod
        for key, confirm, want in (
            (b"n", True, "cancel"), (b"N", True, "cancel"), (b"q", True, "cancel"),
            (b"\x03", True, "cancel"), (b"\x04", True, "cancel"), (b"y", True, "copy"),
            (b"\r", True, "copy"), (b"n", False, "skip"), (b"N", False, "skip"), (b"q", False, "skip"),
        ):
            with self.subTest(key=key, confirm=confirm), \
                    unittest.mock.patch.object(mod, "HAS_PTY", True), \
                    unittest.mock.patch.object(mod.termios, "tcgetattr", return_value=[]), \
                    unittest.mock.patch.object(mod.termios, "tcsetattr"), \
                    unittest.mock.patch.object(mod.tty, "setraw"), \
                    unittest.mock.patch.object(mod.os, "read", return_value=key):
                tty_r = unittest.mock.Mock()
                tty_r.fileno.return_value = 0
                self.assertEqual(mod.read_clipboard_key(tty_r, flush=False, confirm=confirm), want)

    def test_continue_prompt_cancels_on_no(self):
        mod = self.mod
        for text, want, status in (("n\n", False, "Cancelled."), ("no\n", False, "Cancelled."),
                                   ("q\n", False, "Cancelled."), ("y\n", True, ""), ("\n", True, "")):
            with self.subTest(text=text):
                tty_w = _KeepOpen()
                with unittest.mock.patch.object(mod, "HAS_PTY", False), \
                        unittest.mock.patch.object(mod, "open_tty", return_value=(tty_w, io.StringIO(text))):
                    self.assertEqual(mod.confirm_start_continue(), want)
                self.assertIn("Continue? [Y/n] ", tty_w.getvalue())
                self.assertEqual("Cancelled." in tty_w.getvalue(), bool(status))

    def test_confirm_prompt_line_names_cancel_and_continue_keys(self):
        mod = self.mod
        for tool, question in ((None, "Copy to clipboard?"), ("x", "Send output to model?")):
            with self.subTest(tool=tool), unittest.mock.patch.object(mod, "handoff_tool", return_value=tool):
                self.assertEqual(
                    mod._clipboard_prompt_line("START SESSION", confirm=True),
                    f"-> {question} [Y/n] · p(rompt)/e(dit)/i(nfo):",
                )
                plain = mod._clipboard_prompt_line("START SESSION")
                self.assertEqual(plain, f"-> {question} [Y/n] · p(rompt)/e(dit)/i(nfo):")


class StartConfirmPhaseTests(RunBlockTestCase):
    def _start(self, argv, action, name):
        mod = self.mod
        with unittest.mock.patch.object(mod.sys, "stdout", _Tty()), \
                unittest.mock.patch.object(mod, "clipboard_mode", return_value="never"), \
                unittest.mock.patch.object(mod, "open_tty", return_value=(_KeepOpen(), io.StringIO())), \
                unittest.mock.patch.object(mod, "read_clipboard_key", return_value=action):
            return mod.cmd_start(["--session", name, *argv], stdin_text="body\n")

    def test_confirm_waits_at_the_session_card_with_the_session_ref(self):
        for name, action, expected_rc in (("p1", "skip", 0), ("p2", "cancel", 130)):
            with self.subTest(action=action):
                finish = self._phase_open()
                self.assertEqual(self._start(["--confirm"], action, name), expected_rc)
                self.assertEqual(finish(), [("waiting", "session", name), ("done", None, name)])

    def test_plain_start_reports_no_phase(self):
        finish = self._phase_open()
        self.assertEqual(self._start([], "skip", "p3"), 0)
        self.assertEqual(finish(), [])


if __name__ == "__main__":
    unittest.main()
