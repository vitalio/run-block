#!/usr/bin/env python3
"""Offline unit tests for src/ui_editor.py: buffer editing, rendering, disk conflicts, and editor handoff."""

import io
import os
import unittest
import unittest.mock

from helpers import RunBlockTestCase


class TestUiEditor(RunBlockTestCase):
    def _editor(self, text, name="f.txt", before_write=None):
        path = self.tmp / name
        path.write_text(text, encoding="utf-8")
        return path, self.mod.InlineEditor(path, "T", before_write)

    def test_buffer_round_trips_text(self):
        for text in ("", "a", "a\n", "a\nb\n", "a\r\nb\n"):
            with self.subTest(text=text):
                self.assertEqual(self.mod.EditorBuffer(text).text(), text)

    def test_buffer_insert_newline_backspace_delete_and_kill(self):
        buf = self.mod.EditorBuffer("ab\ncd\n")
        buf.move("right")
        buf.insert("X")
        self.assertEqual((buf.lines, buf.col), (["aXb", "cd"], 2))
        buf.insert("\n")
        self.assertEqual((buf.lines, buf.row, buf.col), (["aX", "b", "cd"], 1, 0))
        buf.backspace()
        self.assertEqual((buf.lines, buf.row, buf.col), (["aXb", "cd"], 0, 2))
        buf.move("end")
        buf.delete()
        self.assertEqual(buf.lines, ["aXbcd"])
        buf.move("home")
        buf.move("right")
        buf.kill()
        buf.kill()
        self.assertEqual((buf.lines, buf.col), (["a"], 1))
        buf.insert("é漢")
        self.assertEqual((buf.text(), buf.col, buf.dirty), ("aé漢\n", 3, True))

    def test_buffer_edits_at_bounds_keep_clean(self):
        buf = self.mod.EditorBuffer("ab")
        buf.backspace()
        buf.move("end")
        buf.delete()
        self.assertEqual((buf.lines, buf.dirty), (["ab"], False))

    def test_buffer_cursor_moves_wrap_and_clamp(self):
        buf = self.mod.EditorBuffer("ab\ncd")
        buf.move("down")
        self.assertEqual((buf.row, buf.col), (1, 0))
        buf.move("left")
        self.assertEqual((buf.row, buf.col), (0, 2))
        buf.move("right")
        self.assertEqual((buf.row, buf.col), (1, 0))
        buf.move("end")
        buf.move("up")
        self.assertEqual((buf.row, buf.col), (0, 2))
        buf.move("pgdn", 10)
        self.assertEqual((buf.row, buf.col), (1, 2))
        buf.load("x\n", keep_cursor=True)
        self.assertEqual((buf.row, buf.col), (0, 1))

    def test_editor_cells_and_slice_handle_tabs_wide_and_control_chars(self):
        cells = self.mod._editor_cells("\t漢X\x01")
        self.assertEqual([w for _, w in cells], [8, 2, 1, 2])
        self.assertEqual(cells[3][0], "^A")
        self.assertEqual(self.mod._editor_slice(self.mod._editor_cells("ab漢cd"), 3, 3), " cd")
        self.assertEqual(self.mod._editor_slice(self.mod._editor_cells("ab漢cd"), 0, 3), "ab")

    def test_render_frame_scrolls_horizontally_and_marks_dirty(self):
        _, ed = self._editor("x" * 100 + "\nshort\n")
        ed.buf.col = 90
        with unittest.mock.patch.object(self.mod, "_use_color", return_value=False):
            frame = self.mod._render_editor_frame(ed, 40, 10)
            self.assertEqual(ed.left, 51)
            self.assertTrue(frame.endswith("\033[2;40H\033[?25h"))
            self.assertEqual(frame.count("Ln 1/2 Col 91"), 1)
            ed.buf.insert("y")
            dirty = self.mod._render_editor_frame(ed, 40, 10)
            self.assertEqual(dirty.count("T [+]"), 1)
            ed.prompt = "conflict"
            self.assertEqual(self.mod._render_editor_frame(ed, 80, 10).count("o(verwrite) · r(eload)"), 1)

    def test_save_writes_once_with_backup_hook(self):
        calls = []
        path, ed = self._editor("alpha\n", before_write=lambda: calls.append(1))
        self.assertFalse(ed.handle("save"))
        self.assertEqual((ed.status, calls), ("No changes", []))
        ed.handle("Z")
        ed.handle("save")
        ed.handle("Q")
        ed.handle("save")
        self.assertEqual(path.read_text(encoding="utf-8"), "ZQalpha\n")
        self.assertEqual((calls, ed.saved, ed.buf.dirty), ([1], True, False))

    def test_esc_closes_clean_and_confirms_discard(self):
        path, ed = self._editor("alpha\n")
        self.assertTrue(ed.handle("esc"))
        ed2 = self.mod.InlineEditor(path, "T")
        ed2.handle("q")
        self.assertFalse(ed2.handle("esc"))
        self.assertEqual(ed2.prompt, "discard")
        self.assertIn("Discard unsaved changes? [y/n]", self.mod._editor_footer(ed2))
        self.assertFalse(ed2.handle("enter"))
        self.assertEqual(ed2.prompt, "discard")
        self.assertFalse(ed2.handle("n"))
        self.assertIsNone(ed2.prompt)
        ed2.handle("esc")
        self.assertTrue(ed2.handle("y"))
        self.assertTrue(ed2.handle("eof"))
        self.assertEqual(path.read_text(encoding="utf-8"), "alpha\n")

    def test_disk_changes_reload_clean_and_prompt_when_dirty(self):
        path, ed = self._editor("one\n")
        path.write_text("two-two\n", encoding="utf-8")
        self.assertFalse(ed.handle("tick"))
        self.assertEqual((ed.buf.text(), ed.status), ("two-two\n", "Reloaded: file changed on disk"))
        ed.handle("x")
        path.write_text("three-three-3\n", encoding="utf-8")
        ed.handle("tick")
        self.assertEqual(ed.prompt, "conflict")
        ed.handle("r")
        self.assertEqual((ed.prompt, ed.buf.text(), ed.buf.dirty), (None, "three-three-3\n", False))
        self.assertEqual((ed.buf.row, ed.buf.col), (0, 1))

        ed.handle("home")
        ed.handle("y")
        path.write_text("four\n", encoding="utf-8")
        ed.handle("tick")
        self.assertEqual(ed.prompt, "conflict")
        ed.handle("esc")
        ed.handle("tick")
        self.assertIsNone(ed.prompt)
        ed.handle("save")
        self.assertEqual(path.read_text(encoding="utf-8"), "ythree-three-3\n")

        ed.handle("z")
        path.write_text("55555\n", encoding="utf-8")
        ed.handle("tick")
        ed.handle("o")
        self.assertEqual((ed.prompt, path.read_text(encoding="utf-8")), (None, "yzthree-three-3\n"))

    def test_external_handoff_flushes_then_reloads(self):
        calls = []
        seen = []

        def handoff(target, line):
            seen.append((target.read_text(encoding="utf-8"), line))
            target.write_text("from-editor\nsecond\n", encoding="utf-8")

        path, ed = self._editor("alpha\nbeta\n", before_write=lambda: calls.append(1))
        ed.handle("down")
        ed.handle("Z")
        ed.handle("external", handoff)
        self.assertEqual(seen, [("alpha\nZbeta\n", 2)])
        self.assertEqual((ed.buf.text(), ed.buf.dirty, calls), ("from-editor\nsecond\n", False, [1]))
        self.assertEqual(ed.status, "Reloaded after external editor")

        clean_calls = []
        _, clean = self._editor("gamma\n", name="g.txt", before_write=lambda: clean_calls.append(1))
        clean.handle("external", handoff)
        self.assertEqual((seen[-1], clean_calls), (("gamma\n", 1), [1]))

    def test_read_editor_key_decodes_controls_sequences_and_utf8(self):
        r_fd, w_fd = os.pipe()
        self.addCleanup(os.close, r_fd)
        self.addCleanup(os.close, w_fd)
        cases = (
            (b"\x13", "save"),
            (b"\x05", "external"),
            (b"\x0b", "kill"),
            (b"\x7f", "backspace"),
            (b"\t", "\t"),
            (b"\x1b[A", "up"),
            (b"\x1b[3~", "delete"),
            (b"\x1b[6~", "pgdn"),
            (b"\x1b[Z", ""),
            (b"\x1b", "esc"),
            (b"\x02", ""),
            ("漢".encode("utf-8"), "漢"),
        )
        for data, want in cases:
            with self.subTest(data=data):
                os.write(w_fd, data)
                self.assertEqual(self.mod._read_editor_key(r_fd, None, 0.5), want)
        self.assertEqual(self.mod._read_editor_key(r_fd, None, 0.01), "tick")
        r2, w2 = os.pipe()
        self.addCleanup(os.close, r2)
        os.close(w2)
        self.assertEqual(self.mod._read_editor_key(r2, None, 0.5), "eof")

    def test_run_inline_editor_requires_raw_tty(self):
        path = self.tmp / "f.txt"
        path.write_text("a\n", encoding="utf-8")
        self.assertIsNone(self.mod.run_inline_editor(path, io.StringIO(), io.StringIO(), title="T"))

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
