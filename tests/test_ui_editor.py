#!/usr/bin/env python3
"""Offline unit tests for src/ui_editor.py: external editor screen handoff and line arguments."""

import io
import unittest
import unittest.mock

from helpers import RunBlockTestCase


class TestUiEditor(RunBlockTestCase):
    def test_external_editor_screen_and_line_argument(self):
        out = io.StringIO()
        with self.mod._ExternalEditorScreen(out):
            out.write("X")
        self.assertEqual(out.getvalue(), self.mod._EDITOR_HANDOFF_ENTER + "X" + self.mod._EDITOR_HANDOFF_EXIT)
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
