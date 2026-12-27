#!/usr/bin/env python3
"""Offline unit tests for src/ui_history.py: session history order, navigation targets, and history views."""

import io
import os
import re
import unittest
import unittest.mock

from helpers import RunBlockTestCase


def _card_titles(frame: str) -> list[str]:
    """Card header titles of a ribbon frame: [<slot>] Step <step>[: <Role>][ [<mark>]]."""
    return re.findall(r"\[\d+\] Step \w+(?:: \w+)?(?: \[\w+\])?", frame)


class TestUiHistory(RunBlockTestCase):
    def _session(self):
        sdir = self.mod.start_session("s1")
        (sdir / "0").write_text("Session: s1\nNext-Block: s1/1\n\nbundle body\n", encoding="utf-8")
        for name, files in (
            ("1", {"block.sh": "echo one\n", "out": "[s1/1] START\none\n[s1/1] END (1ms)\n"}),
            ("1_1", {"block.sh": "echo fix\n", "out": "[s1/1_1] START\nfix\n[s1/1_1] END (1ms)\n"}),
            ("2", {"block.sh": "echo two\n"}),
            ("10", {"out": "[s1/10] START\nten\n[s1/10] END (1ms)\n"}),
            ("4", {}),
            (".pending-3", {"block.sh": "echo pending\n"}),
        ):
            step_dir = sdir / name
            step_dir.mkdir(parents=True, exist_ok=True)
            for fname, body in files.items():
                (step_dir / fname).write_text(body, encoding="utf-8")
        return sdir

    def test_history_labels_targets_and_views(self):
        sdir = self._session()
        labels = self.mod.session_history_labels(sdir)
        self.assertEqual(labels, ["s1/0", "s1/1", "s1/1_1", "s1/2", "s1/10"])

        target = self.mod.history_target
        self.assertEqual(target(labels, "s1/2", "hist_prev"), "s1/1_1")
        self.assertEqual(target(labels, "s1/2", "hist_next"), "s1/10")
        self.assertIsNone(target(labels, "s1/10", "hist_next"))
        self.assertIsNone(target(labels, "s1/0", "hist_prev"))
        self.assertEqual(target(labels, "s1/2", "hist_first"), "s1/0")
        self.assertEqual(target(labels, "s1/2", "hist_last"), "s1/10")
        self.assertIsNone(target(labels, "s1/10", "hist_last"))
        self.assertEqual(target(labels, "s1/2", "hist_bundle"), "s1/0")
        self.assertEqual(target(labels, "s1/11", "hist_prev"), "s1/10")
        self.assertIsNone(target(labels[1:], "s1/2", "hist_bundle"))
        self.assertIsNone(target([], "s1/2", "hist_prev"))

        views = {lbl: self.mod.history_view_kwargs(sdir, lbl) for lbl in ("s1/0", "s1/1", "s1/2")}
        self.assertEqual(views["s1/0"]["title_kind"], "START SESSION")
        self.assertEqual(views["s1/1"]["title_kind"], "END STEP")
        self.assertEqual(views["s1/1"]["out_path"], sdir / "1" / "out")
        self.assertEqual(views["s1/2"]["title_kind"], "START STEP")
        self.assertIsNone(views["s1/2"]["out_path"])
        self.assertEqual(views["s1/2"]["edit_target"], sdir / "2" / "block.sh")

    def test_card_keys_move_through_the_chain_one_card_at_a_time(self):
        sdir = self._session()

        def run(keys, cols):
            it = iter(keys)
            buf = io.StringIO()
            with unittest.mock.patch.object(self.mod, "_read_pager_key", side_effect=lambda *a, **k: next(it)), \
                 unittest.mock.patch.object(self.mod, "_term_size", return_value=(cols, 30)):
                res = self.mod._show_info_fullscreen(
                    title_kind="END STEP", label="s1/1_1", tty_r=io.StringIO(), tty_w=buf,
                    sdir=sdir, out_path=sdir / "1_1" / "out", edit_target=sdir / "1_1" / "out", rc=0, allow_copy=True,
                )
            return res, [self.mod.ANSI_RE.sub("", fr) for fr in buf.getvalue().split("\x1b[H")[1:]]

        res, frames = run(["hist_prev", "hist_prev", "hist_first", "hist_last", "hist_next", "back"], 100)
        self.assertEqual(res["action"], "back")
        self.assertEqual(
            [_card_titles(fr) for fr in frames],
            [
                ["[1] Step 1_1: Output"],
                ["[1] Step 1_1: Input"],
                ["[1] Step 1: Output"],
                ["[1] Step 0"],
                ["[1] Step 10: Output [LATEST]"],
                ["[1] Step 10: Output [LATEST]"],
            ],
        )
        # wide terminals still show one card; Home / End jump to the chain ends and a resize keeps the active card
        _, wide = run(["home", "end", "hist_prev", "resize", "back"], 161)
        self.assertEqual(
            [_card_titles(fr) for fr in wide],
            [
                ["[1] Step 1_1: Output"],
                ["[1] Step 0"],
                ["[1] Step 10: Output [LATEST]"],
                ["[1] Step 10: Input"],
                ["[1] Step 10: Input"],
            ],
        )

    def test_card_history_keys_open_history_and_return_to_card(self):
        sdir = self._session()
        self.assertEqual(self.mod.read_clipboard_key(io.StringIO("[\n")), "hist_prev")
        self.assertEqual(self.mod.read_clipboard_key(io.StringIO("b\n")), "hist_bundle")
        self.assertEqual(self.mod._parse_pager_line("}\n"), "hist_last")
        self.assertEqual(self.mod._parse_pager_line("{\n"), "hist_first")
        self.assertFalse({"left", "right", "home", "end"} & set(self.mod.HISTORY_KEYS))
        self.assertEqual(self.mod._parse_pager_line("b\n"), "hist_bundle")

        keys = iter(["hist_next", "back"])
        buf = io.StringIO()
        with unittest.mock.patch.object(self.mod, "_read_pager_key", side_effect=lambda *a, **k: next(keys)), \
             unittest.mock.patch.object(self.mod, "_term_size", return_value=(100, 30)):
            res = self.mod._show_info_fullscreen(
                title_kind="START STEP", label="s1/2", tty_r=io.StringIO(), tty_w=buf,
                sdir=sdir, script_path=sdir / "2" / "block.sh", history_start="hist_prev",
            )
        self.assertEqual(res["action"], "back")
        frames = [self.mod.ANSI_RE.sub("", fr) for fr in buf.getvalue().split("\x1b[H")[1:]]
        self.assertEqual([_card_titles(fr) for fr in frames], [["[1] Step 1_1: Output"], ["[1] Step 2: Input"]])

        fake_stdout = io.StringIO()
        fake_stdout.isatty = lambda: True  # type: ignore[method-assign]
        summary = self.mod.summarize_script_actions("echo two\n")
        with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
             unittest.mock.patch.object(self.mod, "open_tty", return_value=(io.StringIO(), io.StringIO("{\nn\n"))), \
             unittest.mock.patch.object(self.mod, "_show_info_fullscreen", return_value={}) as mock_info, \
             unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((100, 30))), \
             unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
            approved, _ = self.mod.confirm_execution("s1/2", "echo two\n", summary=summary, script_path=sdir / "2" / "block.sh")
        self.assertFalse(approved)
        self.assertEqual(mock_info.call_args[1]["history_start"], "hist_first")
        self.assertNotIn("focus_section", mock_info.call_args[1])


if __name__ == "__main__":
    unittest.main()
