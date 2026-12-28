#!/usr/bin/env python3
"""Offline unit tests for src/ui_artifacts.py: artifact backups and external editor edits."""

import io
import json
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

    def _external(self, text):
        return unittest.mock.patch.object(
            self.mod, "open_script_in_editor", side_effect=lambda p, _r, _w: p.write_text(text, encoding="utf-8")
        )

    def test_external_edit_backs_up_once_and_applies_callbacks(self):
        script = self._script()
        out = io.StringIO()
        seen = []
        view = self._view(tty_w=out, on_edit_callback=lambda p: seen.append(p) or {"edited": True})
        with self._external("new\n"):
            self.assertIsNone(self.mod._edit_artifact(view, script))
        with self._external("newer\n"):
            self.assertIsNone(self.mod._edit_artifact(view, script))
        self.assertEqual(script.read_text(encoding="utf-8"), "newer\n")
        self.assertEqual((script.parent / "block.orig.sh").read_text(encoding="utf-8"), "old\n")
        self.assertEqual((seen, view.any_edited, view.cur_edited), ([script, script], True, True))
        self.assertTrue(out.getvalue().startswith(self.mod._editor_handoff_enter()))
        self.assertEqual(out.getvalue().count("\033[?1049l"), 0)

    def test_external_edit_without_changes_creates_no_backup(self):
        script = self._script()
        view = self._view()
        with self._external("old\n"):
            self.assertIsNone(self.mod._edit_artifact(view, script))
        self.assertFalse((script.parent / "block.orig.sh").exists())
        self.assertEqual((view.any_edited, view.cur_edited), (False, None))

    def test_reasoning_edit_syncs_step_meta_and_summary(self):
        plan = self._script().parent / self.mod.STEP_PLAN_FILE
        plan.write_text("old plan\n", encoding="utf-8")
        meta = plan.parent / "meta.json"
        meta.write_text(json.dumps({"outcome": "ok", "reasoning": "old plan"}), encoding="utf-8")
        view = self._view(cur_summary={"reasoning": "old plan", "ops": 1})
        with self._external("new plan\n"):
            self.mod._edit_artifact(view, plan)
        self.assertEqual(json.loads(meta.read_text(encoding="utf-8")), {"outcome": "ok", "reasoning": "new plan"})
        self.assertEqual(view.cur_summary, {"reasoning": "new plan", "ops": 1})
        self.assertEqual((plan.parent / "plan.md.orig").read_text(encoding="utf-8"), "old plan\n")
        with self._external("  \n"):
            self.mod._edit_artifact(view, plan)
        self.assertEqual(json.loads(meta.read_text(encoding="utf-8")), {"outcome": "ok"})
        self.assertEqual(view.cur_summary, {"ops": 1})

    def test_reasoning_edit_without_meta_reasoning_leaves_meta_untouched(self):
        plan = self._script().parent / self.mod.STEP_PLAN_FILE
        plan.write_text("old plan\n", encoding="utf-8")
        view = self._view()
        with self._external("new plan\n"):
            self.mod._edit_artifact(view, plan)
        self.assertFalse((plan.parent / "meta.json").exists())
        self.assertIsNone(view.cur_summary)

    def test_step_prompt_file_creates_and_drops_empty_prompt(self):
        step = self.tmp / "s1" / "1"
        step.mkdir(parents=True)
        prompt = step / self.mod.STEP_PROMPT_FILE
        view = types.SimpleNamespace(label="s1/1", tty_r=io.StringIO(), tty_w=io.StringIO(), any_edited=False)
        with self._external("plan\n"):
            self.assertTrue(self.mod._edit_step_prompt_file(view, prompt))
        self.assertEqual((prompt.read_text(encoding="utf-8"), view.any_edited), ("plan\n", True))
        with self._external("   \n"):
            self.assertTrue(self.mod._edit_step_prompt_file(view, prompt))
        self.assertFalse(prompt.exists())
        view.any_edited = False
        with unittest.mock.patch.object(self.mod, "open_script_in_editor"):
            self.assertFalse(self.mod._edit_step_prompt_file(view, prompt))
        self.assertEqual((prompt.exists(), view.any_edited), (False, False))

    def test_prompt_key_replaces_bundle_prompt_in_place(self):
        sdir = self.tmp / "s1"
        sdir.mkdir()
        b0 = sdir / "0"
        b0.write_text("Session: s1\n\n===== Prompt =====\nOld ask\n", encoding="utf-8")
        seen, calls = [], []

        def stub_editor(p, _r, _w):
            seen.append(p.read_text(encoding="utf-8"))
            p.write_text("New ask\n", encoding="utf-8")

        view = self._view(kind="START SESSION", label="s1/0", resolved_sdir=sdir, on_edit_callback=calls.append)
        with unittest.mock.patch.object(self.mod, "open_script_in_editor", side_effect=stub_editor):
            self.assertIsNone(self.mod._prompt_artifact(view, b0))
            self.assertIsNone(self.mod._prompt_artifact(view, b0))
        self.assertEqual(seen, ["Old ask\n", "New ask\n"])
        self.assertEqual(b0.read_text(encoding="utf-8"), "Session: s1\n\n===== Prompt =====\nNew ask\n")
        self.assertEqual(calls, [b0])

    def test_prompt_key_on_step_result_edits_prompt_md_only(self):
        step = self.tmp / "s1" / "1"
        step.mkdir(parents=True)
        out = step / "out"
        out.write_bytes(b"[s1/1] NOT RUN: blocked\n")
        for kind in ("NOT RUN", "SYNTAX ERROR", "END STEP"):
            with self.subTest(kind=kind):
                view = self._view(kind=kind)
                with self._external(f"ask {kind}\n"):
                    self.mod._prompt_artifact(view, out)
                self.assertEqual((step / self.mod.STEP_PROMPT_FILE).read_text(encoding="utf-8"), f"ask {kind}\n")
                self.assertEqual(out.read_bytes(), b"[s1/1] NOT RUN: blocked\n")
                self.assertFalse((step / "out.orig").exists())


if __name__ == "__main__":
    unittest.main()
