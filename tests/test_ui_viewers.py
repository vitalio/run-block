#!/usr/bin/env python3
"""Offline unit tests for src/ui_viewers.py: part/operation screens and viewer loops."""

import io
import re
import unittest
import unittest.mock
from pathlib import Path

from helpers import RunBlockTestCase


class TestUiViewers(RunBlockTestCase):
    def test_step_info_operation_cursor_and_slice_viewer(self):
        sdir = self.tmp / "s9"
        step_dir = sdir / "1"
        step_dir.mkdir(parents=True)
        script = step_dir / "block.sh"
        script.write_text("git status -sb\npython3 - <<'PY'\nprint(1)\nPY\nls -la\n", encoding="utf-8")
        out = step_dir / "out"
        out.write_text("ok\nline2\nline3\nline4\n", encoding="utf-8")
        timings = [
            {"step": 1, "tag": "git", "desc": "git status -sb", "duration_ms": 10,
             "lines": 1, "chars": 3, "gpt": 1, "claude": 1, "out_line_start": 1, "out_line_end": 1},
            {"step": 2, "tag": "python", "desc": "1 line", "duration_ms": 20,
             "lines": 3, "chars": 15, "gpt": 4, "claude": 5, "out_line_start": 2, "out_line_end": 4},
            {"step": 3, "tag": "read", "desc": "ls -la", "duration_ms": 5},
        ]
        common = dict(sdir=sdir, out_path=out, script_path=script, rc=0, op_timings=timings, allow_copy=True)

        buf = io.StringIO()
        # [ -> the Input card, s -> focus Script (Log switches to its Part tab) with the cursor on op 1,
        # down -> op 2, Enter / Enter -> script slice PART 2/3, n -> PART 3/3, back -> the card, back -> exit
        keys = iter(["hist_prev", "script", "down", "enter", "enter", "next_part", "back", "back"])
        with unittest.mock.patch.object(
            self.mod, "_read_pager_key", side_effect=lambda *a, **k: next(keys)
        ), unittest.mock.patch.object(self.mod, "_term_size", return_value=(100, 30)):
            res = self.mod._show_info_fullscreen(
                title_kind="END STEP",
                label="s9/1",
                tty_r=io.StringIO(),
                tty_w=buf,
                **common,
            )
        self.assertEqual(res["action"], "back")
        frames = [self.mod.ANSI_RE.sub("", fr) for fr in buf.getvalue().split("\x1b[H")[1:]]
        self.assertEqual(frames[2].count("Part 1/3"), 1)
        self.assertEqual(frames[2].count("Enter: open part"), 1)
        self.assertEqual(frames[3].count("l(og) · Script [Part] Raw"), 1)
        self.assertEqual(frames[3].count("print(1)"), 1)
        part2 = next(fr for fr in frames if "PART 2/3 · s9/1" in fr)
        self.assertEqual(part2.count("Command: [python] 1 line"), 1)
        self.assertEqual(part2.count("Script-Range: lines 2-4 of"), 1)
        self.assertEqual(part2.count("Range: lines"), 1)
        self.assertEqual(part2.count("print(1)"), 1)
        self.assertEqual(sum("PART 3/3 · s9/1" in fr for fr in frames), 1)

        # r -> focus r(esult) of the Output card with the Parts cursor, down -> op 2, Enter -> output slice PART 2/3
        buf_out = io.StringIO()
        keys_out = iter(["reasoning", "down", "enter", "enter", "back", "back", "back", "back"])
        with unittest.mock.patch.object(
            self.mod, "_read_pager_key", side_effect=lambda *a, **k: next(keys_out)
        ), unittest.mock.patch.object(self.mod, "_term_size", return_value=(100, 30)):
            self.mod._show_info_fullscreen(
                title_kind="END STEP", label="s9/1", tty_r=io.StringIO(), tty_w=buf_out, **common
            )
        frames_out = [self.mod.ANSI_RE.sub("", fr) for fr in buf_out.getvalue().split("\x1b[H")[1:]]
        part2_out = next(fr for fr in frames_out if "PART 2/3 · s9/1" in fr)
        self.assertEqual(part2_out.count("Range: lines 2-4 of"), 2)
        self.assertEqual(part2_out.count("line2"), 1)
        self.assertEqual(part2_out.count("print(1)"), 0)

        # Verify in-place out edit and script edit refresh share_pct, slice metrics, and operation viewer
        meta_path = step_dir / "meta.json"
        meta_path.write_text('{"exit_code": 0}\n', encoding="utf-8")
        opened_meta: list[Path] = []

        def stub_edit_step(target: Path, _r, _w) -> None:
            if target.name == "meta.json":
                opened_meta.append(target)
            elif target.name == "out":
                target.write_text("ok\nline2_expanded_output_text\nline3\nline4\nextra_tail\n", encoding="utf-8")
            elif target.name == "block.sh":
                target.write_text(
                    "git status -sb\npython3 - <<'PY'\nprint(1)\nprint(2)\nPY\nls -la src\n",
                    encoding="utf-8",
                )

        buf_edit = io.StringIO()
        keys_edit = iter(
            ["reasoning", "edit", "esc", "hist_prev", "script", "edit", "down", "enter", "enter", "meta", "back", "back", "back"]
        )
        with unittest.mock.patch.object(self.mod, "open_script_in_editor", side_effect=stub_edit_step),              unittest.mock.patch.object(self.mod, "_read_pager_key", side_effect=lambda *a, **k: next(keys_edit)),              unittest.mock.patch.object(self.mod, "_term_size", return_value=(100, 30)):
            res_edit = self.mod._show_info_fullscreen(
                title_kind="END STEP",
                label="s9/1",
                tty_r=io.StringIO(),
                tty_w=buf_edit,
                **common,
            )
        self.assertTrue(res_edit["edited"])
        self.assertEqual(opened_meta, [meta_path])
        shown_edit = self.mod.ANSI_RE.sub("", buf_edit.getvalue())
        self.assertIn("[edited]", shown_edit)
        self.assertIn("s(cript) (64 chars", shown_edit)
        self.assertIn("Script-Range: lines 2-5 of", shown_edit)
        self.assertIn("line2_expanded_output_text", shown_edit)

        # Verify START SESSION _open_part_viewer m(eta) hotkey and footer hint in PART and BUNDLE views
        sdir_b = self.tmp / "s9_bundle"
        sdir_b.mkdir(parents=True)
        b0 = sdir_b / "0"
        nonce = "bnd9"
        stdin_b = (
            f"Bundle-Boundary: {nonce}\n\n"
            f'<!-- bundle:{nonce}:part {{"kind":"rule","id":"pkg:r1","chain":["pkg"]}} -->\n'
            "Rule 1\n"
            f"<!-- bundle:{nonce}:end -->\n"
            f'<!-- bundle:{nonce}:part {{"kind":"rule","id":"pkg:r2","chain":["pkg"]}} -->\n'
            "Rule 2\n"
            f"<!-- bundle:{nonce}:end -->\n"
        )
        res_b = self.mod.format_start_bundle("s9_bundle", stdin_body=stdin_b, work_dir=self.tmp, sandbox_mode="off")
        b0.write_text(str(res_b["full"]), encoding="utf-8")
        self.mod.write_session_meta(sdir_b, list(res_b["stdin_headers"]), bundle_plan=res_b["bundle_plan"])
        s_meta = sdir_b / "meta.json"
        opened_b_meta: list[Path] = []

        def stub_open_b_meta(target: Path, _r, _w) -> None:
            opened_b_meta.append(target)

        buf_b = io.StringIO()
        keys_b = iter(["hist_bundle", "down", "enter", "meta", "next_part", "meta", "back", "back"])
        with unittest.mock.patch.object(self.mod, "open_script_in_editor", side_effect=stub_open_b_meta),              unittest.mock.patch.object(self.mod, "_read_pager_key", side_effect=lambda *a, **k: next(keys_b)),              unittest.mock.patch.object(self.mod, "_term_size", return_value=(100, 30)):
            self.mod._show_info_fullscreen(
                title_kind="START SESSION",
                label="s9_bundle/0",
                tty_r=io.StringIO(),
                tty_w=buf_b,
                sdir=sdir_b,
                out_path=b0,
                edit_target=b0,
                allow_copy=True,
            )
        self.assertEqual(opened_b_meta, [s_meta, s_meta])
        shown_b = self.mod.ANSI_RE.sub("", buf_b.getvalue())
        self.assertIn("BUNDLE 2/5 · s9_bundle/0", shown_b)
        self.assertIn("PART 2/4 · s9_bundle/0", shown_b)
        self.assertIn("e(dit) bundle · m(eta) · Esc: back", shown_b)

    def _plain(self, frame):
        return self.mod.ANSI_RE.sub("", frame)

    def test_info_table_rows_without_bundle_is_empty(self):
        self.assertEqual(self.mod._info_table_rows(None, None), (None, []))
        self.assertEqual(self.mod._info_table_rows(self.tmp, self.tmp / "missing" / "0"), (None, []))

    def test_find_selectable_part_rows_ignores_non_table_rows(self):
        rows = ["", "  plain text", "\x1b[1m  1  heading\x1b[0m"]
        self.assertEqual(self.mod._find_selectable_part_rows(rows), [])

    def test_build_part_screen_default_footer_and_error_body(self):
        frame, scroll, _ = self.mod._build_part_screen(
            "s1/0", 2, 3, None, ["alpha-line", "beta-line"], 80, 12, 0, can_edit=True, has_meta=True
        )
        plain = self._plain(frame)
        self.assertEqual(scroll, 0)
        self.assertEqual(plain.count("PART 2/3 · s1/0"), 1)
        self.assertEqual(plain.count("alpha-line"), 1)
        self.assertEqual(plain.count("n/N: next/prev part · e(dit) bundle · m(eta) · Esc: back"), 1)
        err, _, _ = self.mod._build_part_screen(
            "s1/0", 2, 3, None, ["alpha-line"], 80, 12, 0, can_edit=False, error="boom-error"
        )
        plain_err = self._plain(err)
        self.assertEqual(plain_err.count("boom-error"), 1)
        self.assertEqual(plain_err.count("alpha-line"), 0)
        self.assertEqual(plain_err.count("e(dit) bundle"), 0)

    def test_build_operation_screen_script_and_output_ranges(self):
        script = self.tmp / "block.sh"
        step = {"tag": "read", "desc": "cat a", "line": 2, "end_line": 3}
        script_lines = ["line-one", "line-two", "line-three", "line-four"]
        frame, _, _ = self.mod._build_operation_screen(
            "s1/1", 1, 2, step, script, script_lines, None, True, 100, 14, 0, can_edit=True
        )
        plain = self._plain(frame)
        self.assertEqual(plain.count("Command: [read] cat a"), 1)
        self.assertEqual(plain.count("Timing: (failed)"), 1)
        self.assertEqual(plain.count("Script-Range: lines 2-3 of"), 1)
        self.assertEqual(plain.count("line-one"), 0)
        self.assertEqual(plain.count("line-three"), 1)
        self.assertEqual(plain.count("n/N: next/prev operation · e(dit)/s(cript) · Esc: back"), 1)

        out_path = self.tmp / "out"
        timing = {"duration_ms": 0, "out_line_start": 2, "out_line_end": 3}
        frame_out, _, _ = self.mod._build_operation_screen(
            "s1/1", 1, 2, step, script, script_lines, timing, False, 100, 14, 0,
            can_edit=True, out_path=out_path, out_lines=["o-one", "o-two", "o-three"], has_meta=True,
        )
        plain_out = self._plain(frame_out)
        self.assertEqual(len(re.findall(r"(?m)^Range: lines 2-3 of", plain_out)), 1)
        self.assertEqual(plain_out.count("o-one"), 0)
        self.assertEqual(plain_out.count("o-three"), 1)
        self.assertEqual(plain_out.count("e(dit)/o(utput) · s(cript) · m(eta) · Esc: back"), 1)

        frame_none, _, _ = self.mod._build_operation_screen(
            "s1/1", 1, 2, step, script, script_lines, None, False, 100, 14, 0,
            can_edit=True, out_path=out_path, out_lines=["o-one"],
        )
        self.assertEqual(self._plain(frame_none).count("(no output)"), 2)

    def test_step_part_lines_slice_script_ranges(self):
        sdir = self.mod.start_session("s1")
        step_dir = sdir / "1"
        step_dir.mkdir(parents=True)
        script = step_dir / "block.sh"
        script.write_text("git status -sb\nls -la\n", encoding="utf-8")
        part = self.mod.step_part_lines
        self.assertEqual(
            part("s1/1", sdir, script, 2),
            ("Part 2 input · lines 2-2", ["ls -la"], ["Operations:", "  [read] ls -la", "Findings: none"]),
        )
        self.assertEqual(part("s1/1", sdir, script, 9), ("Part 9 input", ["(no script)"], []))
        self.assertEqual(part("s1/1", sdir, None, 1), ("Part 1 input", ["(no script)"], []))

    def test_step_part_lines_details_list_operations_and_findings(self):
        sdir = self.mod.start_session("s1")
        step_dir = sdir / "1"
        step_dir.mkdir(parents=True)
        script = step_dir / "block.sh"
        cases = {
            "risky": (
                "ls\nrm -rf build\n", 2, ["rm -rf build"],
                ["Operations:", "  [write] rm -rf build", "Findings (1):", "  ! [fs-destructive] rm -rf build · line 2"],
            ),
            "child operations": (
                "python3 - <<'PY'\nimport shutil\nshutil.rmtree('x')\nopen('a','w').write('b')\nPY\nls; rm -f a\n", 1,
                ["python3 - <<'PY'", "import shutil", "shutil.rmtree('x')", "open('a','w').write('b')", "PY"],
                ["Operations:", "  [python] 3 lines", "    [write] rmtree(x), a", "Findings (1):",
                 "  ! [fs-destructive] shutil.rmtree('x') · line 3"],
            ),
            "unparsable": (
                "ls\nrm -rf build\necho 'unterminated\nrm -rf x\n", 2, ["rm -rf build"],
                ["Operations:", "  [write] rm -rf build", "Findings (1):", "  ! [fs-destructive] rm -rf build · line 2"],
            ),
        }
        for name, (text, part_no, want_text, want_details) in cases.items():
            with self.subTest(name), \
                 unittest.mock.patch.object(self.mod, "_use_color", return_value=False), \
                 unittest.mock.patch.object(self.mod, "auto_confirm_allow", return_value=frozenset()):
                script.write_text(text, encoding="utf-8")
                _, got_text, got_details = self.mod.step_part_lines("s1/1", sdir, script, part_no)
                self.assertEqual((got_text, got_details), (want_text, want_details))

    def test_build_part_screen_search_label_and_highlight(self):
        search = self.mod.PagerSearch()
        search.query, search.pending = "beta", 1
        with unittest.mock.patch.object(self.mod, "_use_color", return_value=True):
            frame, _, _ = self.mod._build_part_screen(
                "s1/0", 1, 1, None, ["alpha-line", "beta-line"], 80, 12, 0, can_edit=False, search=search
            )
            current = self.mod._search_current_style()
        self.assertEqual(search.index, 0)
        self.assertEqual(frame.count(current + "beta"), 1)
        self.assertEqual(self._plain(frame).count("/beta 1/1"), 1)

    def test_start_session_log_switches_between_bundle_and_part_tabs(self):
        sdir = self.mod.start_session("s1")
        bundle = sdir / "0"
        bundle.write_text("Session: s1\nNext-Block: s1/1\n\nBODY-LINE-" + "x" * 150 + "\n", encoding="utf-8")
        keys = iter(["cycle_log", "cycle_log", "back"])
        buf = io.StringIO()
        with unittest.mock.patch.object(self.mod, "_read_pager_key", side_effect=lambda *a, **k: next(keys)), \
             unittest.mock.patch.object(self.mod, "_supports_utf8", return_value=True), \
             unittest.mock.patch.object(self.mod, "_term_size", return_value=(100, 60)):
            res = self.mod._show_info_fullscreen(
                title_kind="START SESSION", label="s1/0", tty_r=io.StringIO(), tty_w=buf,
                sdir=sdir, out_path=bundle, edit_target=bundle, allow_copy=True,
            )
        frames = [self.mod.ANSI_RE.sub("", fr) for fr in buf.getvalue().split("\x1b[H")[1:]]
        self.assertEqual(res["action"], "back")
        self.assertEqual([fr.count("l(og) · [Bundle] Part") for fr in frames[:3]], [1, 0, 1])
        self.assertRegex(frames[1], r"l\(og\) · Bundle \[Part\].* · #1 ")
        self.assertEqual(sum(fr.count("[total]") for fr in frames), 0)
        self.assertGreaterEqual(frames[0].count("BODY-LINE-"), 1)
        self.assertLessEqual(max(self.mod.display_width(ln) for ln in frames[0].split("\r\n")), 100)


    def test_order_mode_table_rows_part_viewer_and_bundle_log_sync(self):
        sdir = self.tmp / "s_ord_v"
        sdir.mkdir(parents=True)
        b0 = sdir / "0"
        nonce = "ordv"
        stdin_text = (
            "Bundle-Protocol: 1\n"
            f"Bundle-Boundary: {nonce}\n"
            "Role: work\n\n"
            f'<!-- bundle:{nonce}:part {{"kind":"rule","id":"pkg:r1","chain":["pkg","sub"],"scope":"system"}} -->\n'
            "Rule 1 body\n"
            f"<!-- bundle:{nonce}:end -->\n"
            f'<!-- bundle:{nonce}:part {{"kind":"rule","id":"pkg:r2","chain":["pkg","sub"],"scope":"system"}} -->\n'
            "Rule 2 body\n"
            f"<!-- bundle:{nonce}:end -->\n"
            f'<!-- bundle:{nonce}:part {{"kind":"prompt","name":"Prompt","scope":"user"}} -->\n'
            "===== Prompt =====\nOrder viewer prompt\n"
            f"<!-- bundle:{nonce}:end -->\n"
        )
        res = self.mod.format_start_bundle("s_ord_v", stdin_body=stdin_text, work_dir=self.tmp, sandbox_mode="off")
        b0.write_text(str(res["full"]), encoding="utf-8")
        self.mod.write_session_meta(sdir, list(res["stdin_headers"]), bundle_plan=res["bundle_plan"])

        _, tree_rows = self.mod._info_table_rows(sdir, b0, mode="tree")
        _, order_rows = self.mod._info_table_rows(sdir, b0, mode="order")
        self.assertEqual(len(tree_rows), 7)
        self.assertEqual(len(order_rows), 5)
        self.assertEqual([r["num_str"] for r in order_rows], ["1", "2", "3", "4", "5"])

        # Folder row #2 in tree mode (pkg (2) -> parts [2, 3]) remaps to row #2 in order mode (part #2);
        # Prompt row #5 in order mode remaps to row #7 in tree mode.
        self.assertEqual(self.mod._remap_bundle_cursor(sdir, b0, 2, "tree", "order"), 2)
        self.assertEqual(self.mod._remap_bundle_cursor(sdir, b0, 5, "order", "tree"), 7)

        part_p = self.mod.bundle_row_part(sdir, b0, 5, mode="order")
        self.assertEqual(part_p["indices"], [5])
        self.assertIn("Order viewer prompt", "\n".join(part_p["lines"]))
        log_lines, _ = self.mod.bundle_log_source(sdir, b0, 4, mode="order")
        self.assertEqual(log_lines[0], "===== Session =====")

    def test_bundle_parts_highlight_shell_and_markdown(self):
        m = self.mod
        sdir = self.tmp / "s_hl"
        sdir.mkdir(parents=True)
        b0 = sdir / "0"
        nonce = "hlv"
        stdin_text = (
            "Bundle-Protocol: 1\n"
            f"Bundle-Boundary: {nonce}\n"
            "Role: work\n\n"
            f'<!-- bundle:{nonce}:part {{"kind":"file","name":"deploy.sh","scope":"user"}} -->\n'
            'echo "$HOME" # note\n'
            f"<!-- bundle:{nonce}:end -->\n"
            f'<!-- bundle:{nonce}:part {{"kind":"rule","id":"pkg:r1","scope":"system"}} -->\n'
            "# Rule heading\n"
            f"<!-- bundle:{nonce}:end -->\n"
        )
        res = m.format_start_bundle("s_hl", stdin_body=stdin_text, work_dir=self.tmp, sandbox_mode="off")
        b0.write_text(str(res["full"]), encoding="utf-8")
        m.write_session_meta(sdir, list(res["stdin_headers"]), bundle_plan=res["bundle_plan"])
        total = int(m.bundle_row_part(sdir, b0, 1, mode="order")["total_rows"])
        with unittest.mock.patch.object(m, "_use_color", return_value=True):
            parts = {}
            for row in range(1, total + 1):
                part = m.bundle_row_part(sdir, b0, row, mode="order")
                if isinstance(part["entry"], dict):
                    parts[m._part_label(part["entry"])] = (row, list(part["lines"]))
            sh_row, sh_lines = parts["deploy.sh"]
            self.assertEqual(sh_lines.count(m.highlight_shell_line('echo "$HOME" # note')), 1)
            self.assertEqual(sum("\x1b[" in ln for ln in sh_lines), 1)
            _, rule_lines = parts["pkg:r1"]
            self.assertEqual(rule_lines.count(m._md_style("# Rule heading", "heading")), 1)
            log_lines, log_data = m.bundle_log_source(sdir, b0, sh_row, mode="order")
        self.assertEqual(log_lines, sh_lines)
        self.assertEqual(log_data.decode("utf-8").splitlines().count('echo "$HOME" # note'), 1)
        self.assertNotIn(b"\x1b", log_data)
        plain = m.bundle_row_part(sdir, b0, sh_row, mode="order")["lines"]
        self.assertEqual(sum("\x1b[" in ln for ln in plain), 0)


if __name__ == "__main__":
    unittest.main()
