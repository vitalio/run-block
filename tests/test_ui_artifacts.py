#!/usr/bin/env python3
"""Offline unit tests for src/ui_artifacts.py: artifact backups and built-in/external edit dispatch."""

import io
import types
import unittest
import unittest.mock

from helpers import RunBlockTestCase


class TestUiArtifacts(RunBlockTestCase):
    def _view(self, **over):
        fields = dict(
            kind="END STEP", label="s1/1", tty_r=io.StringIO(), tty_w=io.StringIO(), resolved_sdir=None,
            out_path=None, script_path=None, edit_target=None, rc=None, duration_s=None, op_timings=None,
            failed_step=None, sandbox_mode=None, extra_lines=None, allow_copy=False, on_edit_callback=None,
            any_edited=False, cur_summary=None, cur_findings=None, cur_note="", cur_edited=None,
        )
        fields.update(over)
        return self.mod.InfoViewState(**fields)

    def _script(self, text="old\n"):
        step_dir = self.tmp / "1"
        step_dir.mkdir(exist_ok=True)
        script = step_dir / "block.sh"
        script.write_text(text, encoding="utf-8")
        return script

    def test_artifact_backup_path_per_artifact(self):
        d = self.tmp
        self.assertEqual(self.mod._artifact_backup_path(d / "block.sh").name, "block.orig.sh")
        self.assertEqual(self.mod._artifact_backup_path(d / "out").name, "out.orig")
        self.assertEqual(self.mod._artifact_backup_path(d / "prompt.md").name, "prompt.md.orig")

    def test_inline_edit_backs_up_once_and_applies_callbacks(self):
        script = self._script()
        titles = []

        def stub(path, _r, _w, *, title, before_write=None):
            titles.append(title)
            before_write()
            path.write_text("new\n", encoding="utf-8")
            return True

        view = self._view()
        with unittest.mock.patch.object(self.mod, "run_inline_editor", side_effect=stub):
            self.assertIsNone(self.mod._edit_artifact_inline(view, script))
        self.assertEqual((script.parent / "block.orig.sh").read_text(encoding="utf-8"), "old\n")
        self.assertTrue(view.any_edited)
        self.assertEqual(titles[0].count("EDIT · s1/1 · "), 1)

    def test_inline_edit_without_changes_drops_new_backup(self):
        script = self._script()

        def stub(path, _r, _w, *, title, before_write=None):
            before_write()
            return False

        view = self._view()
        with unittest.mock.patch.object(self.mod, "run_inline_editor", side_effect=stub):
            self.assertIsNone(self.mod._edit_artifact_inline(view, script))
        self.assertFalse((script.parent / "block.orig.sh").exists())
        self.assertFalse(view.any_edited)

    def test_inline_edit_falls_back_to_external_editor_without_tty(self):
        script = self._script()
        out = io.StringIO()

        def stub_external(path, _r, _w):
            path.write_text("ext\n", encoding="utf-8")

        view = self._view(tty_w=out)
        with unittest.mock.patch.object(self.mod, "open_script_in_editor", side_effect=stub_external):
            self.mod._edit_artifact_inline(view, script)
        self.assertEqual(script.read_text(encoding="utf-8"), "ext\n")
        self.assertEqual((script.parent / "block.orig.sh").read_text(encoding="utf-8"), "old\n")
        self.assertTrue(view.any_edited)
        self.assertTrue(out.getvalue().startswith(self.mod._EDITOR_HANDOFF_ENTER))
        self.assertEqual(out.getvalue().count("\033[?1049l"), 0)

    def test_step_prompt_inline_editor_creates_and_drops_empty_prompt(self):
        step = self.tmp / "s1" / "1"
        step.mkdir(parents=True)
        prompt = step / self.mod.STEP_PROMPT_FILE
        view = types.SimpleNamespace(label="s1/1", tty_r=io.StringIO(), tty_w=io.StringIO(), any_edited=False)

        def editor(text):
            return unittest.mock.patch.object(
                self.mod, "open_script_in_editor", side_effect=lambda p, _r, _w: p.write_text(text, encoding="utf-8")
            )

        with editor("plan\n"):
            self.assertTrue(self.mod._edit_step_prompt_inline(view, prompt))
        self.assertEqual((prompt.read_text(encoding="utf-8"), view.any_edited), ("plan\n", True))
        with editor("   \n"):
            self.assertTrue(self.mod._edit_step_prompt_inline(view, prompt))
        self.assertFalse(prompt.exists())
        view.any_edited = False
        with unittest.mock.patch.object(self.mod, "open_script_in_editor"):
            self.assertFalse(self.mod._edit_step_prompt_inline(view, prompt))
        self.assertEqual((prompt.exists(), view.any_edited), (False, False))

    def test_edit_key_opens_builtin_editor_only_for_prompt(self):
        bundle = self.tmp / "0"
        bundle.write_text("bundle\n", encoding="utf-8")
        script = self._script()
        out = script.parent / "out"
        out.write_text("log\n", encoding="utf-8")
        meta = script.parent / "meta.json"
        meta.write_text("{}\n", encoding="utf-8")
        prompt = script.parent / "prompt.md"
        prompt.write_text("note\n", encoding="utf-8")
        opened, inline = [], []
        with unittest.mock.patch.object(self.mod, "run_inline_editor", side_effect=lambda p, *_a, **_k: inline.append(p) or False), \
             unittest.mock.patch.object(self.mod, "open_script_in_editor", side_effect=lambda p, _r, _w: opened.append(p)):
            self.assertIsNone(self.mod._edit_for_key(self._view(kind="START SESSION", label="s1/0"), bundle, "edit"))
            for target in (script, out, meta):
                self.assertIsNone(self.mod._edit_for_key(self._view(), target, "edit"))
            self.assertIsNone(self.mod._edit_for_key(self._view(), prompt, "edit_external"))
            self.assertIsNone(self.mod._edit_for_key(self._view(), prompt, "edit"))
        self.assertEqual(opened, [bundle, script, out, meta, prompt])
        self.assertEqual(inline, [prompt])


if __name__ == "__main__":
    unittest.main()
