#!/usr/bin/env python3
"""Offline unit tests for src/ui_editor.py: external editor screen handoff and line arguments."""

import io
import unittest
import unittest.mock

from helpers import RunBlockTestCase


class TestUiEditor(RunBlockTestCase):
    def test_external_editor_screen_and_line_argument(self):
        for mouse, off, on in ((False, "\033[?1007l", "\033[?1007h"), (True, "\033[?1006l\033[?1000l", "\033[?1000h\033[?1006h")):
            with self.subTest(mouse=mouse), unittest.mock.patch.dict(self.mod._SCREEN_STATE, {"mouse": mouse}):
                out = io.StringIO()
                with self.mod._ExternalEditorScreen(out):
                    out.write("X")
                enter, exit_ = self.mod._editor_handoff_enter(), self.mod._editor_handoff_exit()
                self.assertEqual(out.getvalue(), enter + "X" + exit_)
                self.assertTrue(enter.startswith(off))
                self.assertTrue(exit_.endswith(on))
        cases = (
            (["/usr/bin/nvim"], 5, ["/usr/bin/nvim", "+5"]),
            (["code", "-w"], 5, ["code", "-w"]),
            (["vim"], None, ["vim"]),
            ([], 3, []),
        )
        for cmd, line, want in cases:
            with self.subTest(cmd=cmd, line=line):
                self.assertEqual(self.mod._editor_command_with_line(cmd, line), want)
        path = self.tmp / "s.sh"
        with unittest.mock.patch.object(self.mod, "resolve_editor_command", return_value=["vim"]), \
             unittest.mock.patch.object(self.mod.subprocess, "run") as run_mock:
            self.mod.open_script_in_editor(path, io.StringIO(), io.StringIO(), line=3)
        self.assertEqual(run_mock.call_args[0][0], ["vim", "+3", str(path)])


if __name__ == "__main__":
    unittest.main()
