#!/usr/bin/env python3
"""Fullscreen i(nfo) report headers, session mounts, home-shortened title, and step reasoning view."""

import io
import os
import unittest
import unittest.mock
from pathlib import Path

try:
    from tests.helpers import RunBlockTestCase
except ImportError:
    from helpers import RunBlockTestCase  # type: ignore[no-redef]


class TestUiInfo(RunBlockTestCase):
    def test_end_drops_steps_and_info_viewer(self):
        old_base = os.environ.get("RUN_BLOCK_DIR")
        os.environ["RUN_BLOCK_DIR"] = str(self.tmp)
        try:
            sdir = self.tmp / "s54"
            sdir.mkdir(parents=True)
            bundle_in = (
                "Bundle-Command: context role=work task=F54\n"
                "Bundle-Boundary: bnd54\n"
                "Role: work\n"
                "Task: F54\n"
                "Title: Long title for F54 info viewer verification\n\n"
                "===== Prompt =====\nHello F54\n"
            )
            b0 = sdir / "0"
            res = self.mod.format_start_bundle("s54", stdin_body=bundle_in, work_dir=self.tmp, sandbox_mode="off")
            b0.write_text(str(res["full"]), encoding="utf-8")
            self.mod.write_session_meta(sdir, res["stdin_headers"], bundle_plan=res["bundle_plan"])
            orig0 = sdir / "0.orig"
            orig0.write_text(str(res["full"]), encoding="utf-8")

            # 1. START SESSION i(nfo) exposes unfiltered headers (Sandbox: off, Bundle-*), and bright white Stats:
            tty_stream = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
            tty_stream.isatty = lambda: True  # type: ignore[method-assign]
            saved_nc = os.environ.pop("NO_COLOR", None)
            try:
                buf0 = io.StringIO()
                keys0 = iter(["headers", "back"])
                with unittest.mock.patch.object(self.mod.sys, "stdout", tty_stream), \
                     unittest.mock.patch.object(self.mod, "_read_pager_key", side_effect=lambda *a, **k: next(keys0)), \
                     unittest.mock.patch.object(self.mod, "_term_size", return_value=(100, 30)):
                    self.mod._show_info_fullscreen(
                        title_kind="START SESSION", label="s54/0", tty_r=io.StringIO(), tty_w=buf0,
                        sdir=sdir, out_path=b0, edit_target=b0, allow_copy=True,
                    )
                    hdr0, _ = self.mod._collect_info_report(
                        title_kind="START SESSION", label="s54/0", max_content_w=96, sdir=sdir, out_path=b0,
                    )
                    compact_box, _, _ = self.mod.format_clipboard_box(
                        "s54/0", b0, stats=self.mod.stats_line(b0), title_kind="START SESSION", sdir=sdir, term_cols=100, term_rows=30
                    )
            finally:
                if saved_nc is not None:
                    os.environ["NO_COLOR"] = saved_nc
            frame0 = buf0.getvalue() + "\n" + "\n".join(hdr0)
            self.assertIn("[1] Step 0", frame0)
            self.assertNotIn("╭─ INFO", frame0)
            self.assertIn("Bundle:", frame0)
            self.assertNotIn("Stats:", frame0)
            self.assertIn("Sandbox:", frame0)
            self.assertIn("off", frame0)
            self.assertIn("Bundle-Command:", frame0)
            self.assertIn("context role=work task=F54", frame0)
            self.assertNotIn("[total]", frame0)
            self.assertIn("\x1b[2mStats:", compact_box)
            self.assertNotIn("\x1b[97m", compact_box)

            # 2. The legacy v(iew) plain-report dump is gone from i(nfo)
            self.assertNotIn("v(iew)", frame0)

            class _KeepOpenStringIO(io.StringIO):
                def close(self) -> None:
                    pass

            fake_stdout = io.StringIO()
            fake_stdout.isatty = lambda: True  # type: ignore[method-assign]

            # 3. END STEP omits Steps:, while i(nfo) shows the output breakdown table with TIME and (failed) rows but no [total] rows
            step1 = sdir / "1"
            step1.mkdir()
            scr1 = step1 / "block.sh"
            orig_scr1 = step1 / "block.orig.sh"
            out1 = step1 / "out"
            orig_scr1.write_text("cat README.md\n", encoding="utf-8")
            scr1.write_text("cat README.md\nls missing\n", encoding="utf-8")
            out1.write_text("[s54/1] START\nls: missing: No such file\n\n[s54/1] END (exit 1, 1.0s)\n", encoding="utf-8")
            op_timings = [
                {"step": 1, "tag": "read", "desc": "cat README.md", "duration_ms": 200},
                {"step": 2, "tag": "read", "desc": "ls missing", "duration_ms": 800},
            ]
            self.mod.write_step_meta(step1, duration_ms=1000, exit_code=1, operations=op_timings, failed_step=2)
            end_body = self.mod.build_box_body_lines(out1, rc=1, stats=self.mod.stats_line(out1), label="s54/1", sdir=sdir)
            self.assertFalse(any(ln.startswith("Steps:") for ln in end_body))
            buf_end = io.StringIO()
            keys_end = iter(["headers", "esc", "back"])
            with unittest.mock.patch.object(self.mod, "_read_pager_key", side_effect=lambda *a, **k: next(keys_end)), \
                 unittest.mock.patch.object(self.mod, "_term_size", return_value=(100, 32)):
                self.mod._show_info_fullscreen(
                    title_kind="END STEP", label="s54/1", tty_r=io.StringIO(), tty_w=buf_end,
                    sdir=sdir, out_path=out1, script_path=scr1, rc=1,
                )
            info_end = self.mod.ANSI_RE.sub("", buf_end.getvalue())
            self.assertNotIn("Operations (", info_end)
            self.assertNotIn("Pre-execution Plan", info_end)
            self.assertIn("TIME", info_end)
            self.assertNotIn("[total]", info_end)
            self.assertIn("cat README.md", info_end)
            self.assertIn("ls missing (failed)", info_end)
            self.assertIn("800ms", info_end)
            self.assertIn("Script-Orig:", info_end)

            # 4. Existing-step conflicts: o(verwrite) in START STEP replaces the step and its backups
            def run_overwrite(ref: str, payload: str) -> tuple[int, str]:
                tw = _KeepOpenStringIO()
                with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
                     unittest.mock.patch.object(self.mod, "clipboard_mode", return_value="never"), \
                     unittest.mock.patch.object(self.mod, "open_tty", return_value=(tw, io.StringIO("o\n"))), \
                     unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((100, 24))), \
                     unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
                    rc = self.mod.cmd_normal(ref, payload, auto_yes=False)
                return rc, tw.getvalue()

            rc_ov, tty_ov = run_overwrite("s54/1", "echo overwritten_step\n")
            self.assertEqual(rc_ov, 0)
            self.assertIn("Conflict: s54/1 already exists; a(ppend) -> s54/2", tty_ov)
            self.assertIn("✓ Overwriting s54/1 ...", tty_ov)
            self.assertIn("overwritten_step", out1.read_text(encoding="utf-8"))
            self.assertFalse(orig_scr1.exists())

            step2 = sdir / "2"
            step2.mkdir()
            (step2 / "block.sh").write_text("echo partial_2\n", encoding="utf-8")
            rc_ov2, tty_ov2 = run_overwrite("s54/2", "echo overwritten_no_out\n")
            self.assertEqual(rc_ov2, 0)
            self.assertIn("[y/n] · o(verwrite)/e(dit)/i(nfo):", tty_ov2)
            self.assertIn("overwritten_no_out", (step2 / "out").read_text(encoding="utf-8"))

            # 5. SESSION COMPLETED prompt shows [y/n] · i(nfo): and i(nfo) displays Completed metadata
            self.mod.update_session_meta(sdir, completed=True, completed_at="2026-11-19T20:00:00Z", completed_note="done")
            tw_comp = _KeepOpenStringIO()
            tr_comp = io.StringIO("i\nq\nn\n")
            res_comp = self.mod.prompt_yes_no_box(
                "SESSION COMPLETED",
                ["Session: s54", "Completed: 2026-11-19T20:00:00Z"],
                "Reopen completed session s54?",
                default_yes=False,
                tty_streams=(tw_comp, tr_comp),
                label="s54",
                sdir=sdir,
            )
            self.assertFalse(res_comp)
            comp_out = tw_comp.getvalue()
            self.assertIn("-> Reopen completed session s54? [y/n] · i(nfo):", comp_out)
            self.assertIn("SESSION COMPLETED", comp_out)
            self.assertRegex(comp_out, r"Completed:\s+2026-11-19T20:00:00Z")
            self.assertRegex(comp_out, r"Completed-Note:\s+done")
        finally:
            if old_base is None:
                os.environ.pop("RUN_BLOCK_DIR", None)
            else:
                os.environ["RUN_BLOCK_DIR"] = old_base

    def test_borderless_info_home_shortened_title_prompt_and_tab_cursor(self):
        # 1. read_clipboard_key supports p/P in raw TTY and p/prompt in line mode
        for line_in in ("p\n", "P\n", "prompt\n", "PROMPT\n"):
            with self.subTest(line_in=line_in):
                self.assertEqual(self.mod.read_clipboard_key(io.StringIO(line_in)), "prompt")

        # 2. Home-shortened title bar (~path) and (edited) suffix in borderless _build_info_screen
        home_dir = Path.home()
        fake_in_home = home_dir / ".local/state/run-block/s77/0"
        self.assertEqual(self.mod._shorten_home_path(fake_in_home), "~/.local/state/run-block/s77/0")

        real_home = self.tmp / "private_var_home"
        sub_in_home = real_home / "work" / "proj"
        sub_in_home.mkdir(parents=True)
        symlink_home = self.tmp / "var_home"
        symlink_home.symlink_to(real_home)
        with unittest.mock.patch.object(self.mod.Path, "home", return_value=symlink_home):
            self.assertEqual(self.mod._shorten_home_path(real_home), "~")
            self.assertEqual(self.mod._shorten_home_path(sub_in_home), "~/work/proj")
        with unittest.mock.patch.object(self.mod.Path, "home", return_value=real_home):
            self.assertEqual(self.mod._shorten_home_path(symlink_home), "~")
            self.assertEqual(self.mod._shorten_home_path(symlink_home / "work" / "proj"), "~/work/proj")
            with unittest.mock.patch.object(self.mod.os, "getcwd", return_value=str(sub_in_home)):
                self.assertEqual(self.mod._shorten_home_path("foo/bar"), "foo/bar")
                self.assertEqual(self.mod._shorten_home_path(Path("relative/file.txt")), "relative/file.txt")

        sdir = self.tmp / "s77"
        sdir.mkdir(parents=True)
        b0 = sdir / "0"
        nonce = "bnd77"
        stdin_text = (
            f"Bundle-Boundary: {nonce}\n"
            "Role: work\n\n"
            f'<!-- bundle:{nonce}:part {{"kind":"rule","id":"pkg:r1","chain":["pkg","sub"]}} -->\n'
            "Rule 1 line\n"
            f"<!-- bundle:{nonce}:end -->\n"
            f'<!-- bundle:{nonce}:part {{"kind":"rule","id":"pkg:r2","chain":["pkg","sub"]}} -->\n'
            "Rule 2 line\n"
            f"<!-- bundle:{nonce}:end -->\n"
            f'<!-- bundle:{nonce}:part {{"kind":"prompt","name":"Prompt"}} -->\n'
            "===== Prompt =====\nInitial prompt\n"
            f"<!-- bundle:{nonce}:end -->\n"
        )
        res = self.mod.format_start_bundle("s77", stdin_body=stdin_text, work_dir=self.tmp, sandbox_mode="off")
        b0.write_text(str(res["full"]), encoding="utf-8")
        self.mod.write_session_meta(sdir, list(res["stdin_headers"]), bundle_plan=res["bundle_plan"])

        buf77 = io.StringIO()
        keys77 = iter(["back"])
        with unittest.mock.patch.object(self.mod.Path, "home", return_value=self.tmp), \
             unittest.mock.patch.object(self.mod, "_read_pager_key", side_effect=lambda *a, **k: next(keys77)), \
             unittest.mock.patch.object(self.mod, "_term_size", return_value=(100, 28)):
            title77, _, _ = self.mod._info_title_line(
                "START SESSION", "s77/0", sdir=sdir, out_path=b0, script_path=None,
                edit_target=b0, rc=None, edited=False,
            )
            self.mod._show_info_fullscreen(
                title_kind="START SESSION", label="s77/0", tty_r=io.StringIO(), tty_w=buf77,
                sdir=sdir, out_path=b0, edit_target=b0, edited=False, allow_copy=True,
            )
        plain_frame = self.mod.ANSI_RE.sub("", title77 + "\n" + buf77.getvalue())
        self.assertIn("START SESSION · s77/0 · ~/s77/0", plain_frame)
        self.assertNotIn("(edited)", plain_frame)
        self.assertIn("╭─ b(undle)", plain_frame)
        self.assertIn("╰─", plain_frame)
        self.assertIn("[s77]", plain_frame)
        self.assertIn("===== Rules =====", plain_frame)
        self.assertNotIn("Stats:", plain_frame)

        # 3. p(rompt) inside fullscreen i(nfo) appends prompt, creates 0.orig, refreshes bundle_plan and [total] (edited)
        class _KeepOpenStringIO(io.StringIO):
            def close(self) -> None:
                pass

        def stub_prompt_editor(p: Path, _r, _w) -> None:
            p.write_text("Appended from info screen\n", encoding="utf-8")

        tty_w = _KeepOpenStringIO()
        # p focuses Prompt and e appends a prompt; b focuses the parts table, down + Enter open part 2, i leaves
        keys = iter(["prompt", "edit", "hist_bundle", "down", "enter", "back", "back"])
        cb_paths: list[Path] = []

        def on_edit(p: Path) -> dict[str, object]:
            cb_paths.append(p)
            self.mod.refresh_bundle_meta(p)
            return {"edited": True}

        with unittest.mock.patch.object(self.mod, "open_script_in_editor", side_effect=stub_prompt_editor),              unittest.mock.patch.object(self.mod, "_read_pager_key", side_effect=lambda *a, **k: next(keys)),              unittest.mock.patch.object(self.mod, "_term_size", return_value=(100, 28)),              unittest.mock.patch.object(self.mod.Path, "home", return_value=self.tmp):
            info_res = self.mod._show_info_fullscreen(
                title_kind="START SESSION",
                label="s77/0",
                tty_r=io.StringIO(),
                tty_w=tty_w,
                sdir=sdir,
                out_path=b0,
                edit_target=b0,
                allow_copy=True,
                on_edit_callback=on_edit,
            )
        self.assertTrue(info_res["edited"])
        self.assertEqual(cb_paths, [b0])
        self.assertTrue((sdir / "0.orig").is_file())
        self.assertIn("Appended from info screen", b0.read_text(encoding="utf-8"))
        out_txt = self.mod.ANSI_RE.sub("", tty_w.getvalue())
        self.assertIn("[edited]", out_txt)
        self.assertIn("BUNDLE 2/7 · s77/0", out_txt)

        # 4. Sequential row numbers (1..7), dim number coloring even on heavy warn/accent rows,
        #    top-to-bottom Tab cursor across folder rows, BUNDLE folder viewer with delimiters,
        #    and boundary-preserving e(dit) inside i(nfo)
        tty_stream = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        tty_stream.isatty = lambda: True  # type: ignore[method-assign]
        saved_nc = os.environ.pop("NO_COLOR", None)
        try:
            with unittest.mock.patch.object(self.mod.sys, "stdout", tty_stream):
                plan_77 = self.mod.load_session_bundle_plan(sdir, b0)
                assert plan_77 is not None
                raw_tbl = self.mod.format_bundle_parts_lines(plan_77, max_width=100)
                col_tbl = self.mod._colorize_bundle_lines(raw_tbl)
        finally:
            if saved_nc is not None:
                os.environ["NO_COLOR"] = saved_nc
        # Header has no '#' and is bold-underlined (no reverse video); row 2 is heavy (>25%) but its row number '2 ' is colored with dim _KEY_COLOR
        self.assertNotIn("#", raw_tbl[0])
        self.assertIn(self.mod._TABLE_HEADER_STYLE, col_tbl[0])
        self.assertNotIn("\x1b[7m", col_tbl[0])
        row1_col = next(ln for ln in col_tbl if "vitalio/run-block:run" in ln)
        self.assertIn(f"{self.mod._KEY_COLOR}1 {self.mod._ANSI_RESET}{self.mod.theme_style('warn', bold=True)}", row1_col)

        # Verify top-to-bottom selectable rows 1..7 and folder viewer on row 3 (pkg (2)) and row 4 (sub (2))
        b0_raw = sdir / "0.raw"
        b0_raw.write_text(str(res["raw_full"]), encoding="utf-8")
        b0.write_text(str(res["full"]), encoding="utf-8")
        (sdir / "0.orig").unlink(missing_ok=True)
        self.mod.write_session_meta(sdir, list(res["stdin_headers"]), bundle_plan=res["bundle_plan"])

        seen_editor_texts: list[str] = []

        def stub_raw_editor(p: Path, _r, _w) -> None:
            txt = p.read_text(encoding="utf-8")
            seen_editor_texts.append(txt)
            p.write_text(txt.replace("Rule 1 line", "Rule 1 edited keeping boundary"), encoding="utf-8")

        tty_w_folder = _KeepOpenStringIO()
        # b -> parts table at row 1, down -> row 2, down -> row 3 (pkg (2) folder), Enter -> open BUNDLE 3/7,
        # next_part -> row 4 (sub (2) folder, BUNDLE 4/7), next_part -> row 5 (PART 3/5 pkg:r1),
        # edit -> edits raw boundary-marked bundle, back -> exit info
        keys_folder = iter(["hist_bundle", "down", "enter", "next_part", "next_part", "edit", "back"])
        with unittest.mock.patch.object(self.mod, "open_script_in_editor", side_effect=stub_raw_editor), \
             unittest.mock.patch.object(self.mod, "_read_pager_key", side_effect=lambda *a, **k: next(keys_folder)), \
             unittest.mock.patch.object(self.mod, "_term_size", return_value=(100, 28)):
            res_folder = self.mod._show_info_fullscreen(
                title_kind="START SESSION",
                label="s77/0",
                tty_r=io.StringIO(),
                tty_w=tty_w_folder,
                sdir=sdir,
                out_path=b0,
                edit_target=b0,
                allow_copy=True,
                on_edit_callback=on_edit,
            )
        self.assertTrue(res_folder["edited"])
        folder_out = self.mod.ANSI_RE.sub("", tty_w_folder.getvalue())
        self.assertIn("BUNDLE 2/7 · s77/0", folder_out)
        self.assertIn("Source: pkg (2) · 2 sys / 0 usr (bundle)", folder_out)
        self.assertIn("===== [part 2/5] [rule] pkg:r1 (lines ", folder_out)
        self.assertIn("===== [part 3/5] [rule] pkg:r2 (lines ", folder_out)
        self.assertIn("BUNDLE 3/7 · s77/0", folder_out)
        self.assertIn("PART 2/5 · s77/0", folder_out)
        # Editor saw the raw boundary markers, while saved b0 and 0.orig are clean without markers
        self.assertEqual(len(seen_editor_texts), 1)
        self.assertIn(f"<!-- bundle:{nonce}:part", seen_editor_texts[0])
        after_b0 = b0.read_text(encoding="utf-8")
        self.assertNotIn(f"bundle:{nonce}", after_b0)
        self.assertIn("Rule 1 edited keeping boundary", after_b0)
        self.assertNotIn(f"bundle:{nonce}", (sdir / "0.orig").read_text(encoding="utf-8"))
        after_plan = self.mod.load_session_bundle_plan(sdir, b0)
        assert after_plan is not None
        self.assertEqual(after_plan["protocol"], "boundary")
        self.assertEqual(after_plan["part_count"], 5)

    def test_start_step_and_info_render_model_reasoning(self):
        sdir = self.mod.start_session("s1")
        step_dir = sdir / "1"
        step_dir.mkdir(parents=True, exist_ok=True)
        script_path = step_dir / "block.sh"
        script_path.write_text("git status -sb\npython3 -m unittest\n", encoding="utf-8")
        reasoning_text = (
            "I will check the repository status and run the unit test suite to verify the changes."
        )
        (step_dir / "plan.md").write_text(reasoning_text + "\n", encoding="utf-8")
        summary = self.mod.summarize_script_actions(script_path.read_text(encoding="utf-8"))
        summary["reasoning"] = reasoning_text

        with unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((88, 28))):
            box, _, _ = self.mod.format_safety_box(
                "s1/1",
                [],
                default_yes=True,
                summary=summary,
                script_path=script_path,
            )
        self.assertEqual(box.count("Reasoning ("), 1)
        self.assertIn("I will check the repository status", box)
        self.assertLess(box.index("Reasoning ("), box.index("Script ("))
        self.assertEqual(box.count("Operations:"), 0)

        sections = self.mod.build_step_sections(
            kind="START STEP", label="s1/1", cols=100, sdir=sdir, out_path=None, script_path=script_path,
            rc=None, duration_s=None, op_timings=None, failed_step=None, summary=summary, findings=None,
            note="", sandbox_mode=None, extra_lines=None, edited=None,
        )
        self.assertEqual(
            [s["name"] for s in sections], ["Session Headers", "Step Headers", "Reasoning", "Script", "Output", "Input Log", "Output Log", "Prompt"]
        )
        reasoning_lines = next(s for s in sections if s["name"] == "Reasoning")["lines"]
        self.assertIn(reasoning_text, " ".join(str(ln).strip() for ln in reasoning_lines))

    def test_fullscreen_info_renders_all_session_headers_and_mounts(self):
        P = self.mod.Path
        with self.mod.tempfile.TemporaryDirectory() as td:
            root = P(td).resolve()
            wdir = root / "proj"
            mnt = root / "tickets"
            wdir.mkdir()
            mnt.mkdir()
            sdir = P(self.tmp) / "s1"
            sdir.mkdir()
            (sdir / "0").write_text(
                f"Session: s1\nNext-Block: s1/1\nWorkdir: {wdir}\nSandbox: strict\n"
                "Date: 2026-12-01 18:48 UTC\nComponent: ui\n\nbody\n",
                encoding="utf-8",
            )
            self.mod.write_session_meta(
                sdir, [("Bundle-Name", "demo"), ("Bundle-Mount", str(mnt)), ("Component", "ui")]
            )
            lines = self.mod._format_info_header_lines(sdir=sdir, sandbox_mode="strict")
        self.assertIn("Component: ui", lines)
        self.assertIn("Bundle-Name: demo", lines)
        self.assertIn(f"Bundle-Mount: {mnt}", lines)
        self.assertIn("Sandbox: strict (rw: Workdir, +1 mount, /tmp; secrets: hidden; net: on)", lines)
        self.assertEqual(sum(1 for ln in lines if ln.startswith("Workdir:")), 1)


    def _script_breakdown(self, session, text):
        sdir = self.mod.start_session(session)
        step_dir = sdir / "1"
        step_dir.mkdir(parents=True, exist_ok=True)
        script = step_dir / "block.sh"
        script.write_text(text, encoding="utf-8")
        plan = self.mod._info_script_plan(script, sdir, "s1/1")
        steps = self.mod._plan_operation_steps(plan)
        return self.mod._format_script_breakdown(steps, script, max_width=100, findings=list(plan["findings"]))

    def test_script_parts_carry_severity_margin_markers(self):
        cases = {
            "safe": ("ls\necho ok\n", [1], {}),
            "risky": ("ls\nrm -rf build\ngit push origin main\n", [1, 2, 3], {2: "!", 3: "*"}),
            "unparsable": ("ls\nrm -rf build\necho 'unterminated\nrm -rf x\n", [1, 2], {2: "!"}),
        }
        for pos, (name, (text, want_parts, want_marks)) in enumerate(cases.items(), 1):
            with self.subTest(name), \
                 unittest.mock.patch.object(self.mod, "_use_color", return_value=False), \
                 unittest.mock.patch.object(self.mod, "auto_confirm_allow", return_value=frozenset({"git-push"})):
                lines = self._script_breakdown(f"s{pos}", text)
                found = self.mod._find_selectable_part_rows(lines)
                self.assertEqual([pno for pno, _ in found], want_parts)
                marks = {pno: lines[row][0] for pno, row in found if lines[row][0] != " "}
                self.assertEqual(marks, want_marks)

    def test_script_part_margin_marker_uses_theme_severity_color(self):
        with unittest.mock.patch.object(self.mod, "_use_color", return_value=True), \
             unittest.mock.patch.dict(os.environ, {"COLORTERM": "truecolor"}), \
             unittest.mock.patch.object(self.mod, "auto_confirm_allow", return_value=frozenset()):
            lines = self._script_breakdown("s1", "ls\nrm -rf build\n")
            mark = self.mod.theme_paint("!", fg="err", bold=True)
        self.assertNotEqual(mark, "!")
        self.assertEqual(sum(ln.startswith(mark) for ln in lines), 1)

    def test_script_part_findings_group_by_part_line_range(self):
        steps = [{"step": 1, "line": 1, "end_line": 3}, {"line": 5}]
        findings = [{"line": 2, "category": "a"}, {"line": 5, "category": "b"}, {"line": 4, "category": "c"}]
        by_part = self.mod.script_part_findings(steps, findings)
        self.assertEqual({k: [f["category"] for f in v] for k, v in by_part.items()}, {1: ["a"], 2: ["b"]})
        self.assertEqual(self.mod.script_part_findings(steps, []), {})
        self.assertEqual(self.mod.finding_severity(findings, frozenset({"a", "b", "c"})), "warn")
        self.assertEqual(self.mod.finding_severity(findings, frozenset({"a", "b"})), "err")

    def test_step0_interactive_order_hotkey_toggles_table_part_log_and_viewer(self):
        sdir = self.tmp / "s_tog"
        sdir.mkdir(parents=True)
        b0 = sdir / "0"
        nonce = "tog106"
        stdin_text = (
            f"Bundle-Boundary: {nonce}\nRole: work\nTask: F106\n\n"
            f'<!-- bundle:{nonce}:part {{"kind":"rule","id":"pkg:r1","chain":["pkg","sub"],"scope":"system"}} -->\n'
            "Rule 1 unique text\n"
            f"<!-- bundle:{nonce}:end -->\n"
            f'<!-- bundle:{nonce}:part {{"kind":"rule","id":"pkg:r2","chain":["pkg","sub"],"scope":"system"}} -->\n'
            "Rule 2 unique text\n"
            f"<!-- bundle:{nonce}:end -->\n"
            f'<!-- bundle:{nonce}:part {{"kind":"prompt","name":"Prompt","scope":"user"}} -->\n'
            "===== Prompt =====\nPrompt unique text\n"
            f"<!-- bundle:{nonce}:end -->\n"
        )
        res = self.mod.format_start_bundle("s_tog", stdin_body=stdin_text, work_dir=self.tmp, sandbox_mode="off")
        b0.write_text(str(res["full"]), encoding="utf-8")
        self.mod.write_session_meta(sdir, list(res["stdin_headers"]), bundle_plan=res["bundle_plan"])

        buf = io.StringIO()
        # b focuses Bundle (7 rows in tree), bottom selects row 7 (Prompt, part #5),
        # o ('output') toggles to model order (5 parts, cursor remaps to #5 Prompt),
        # Enter opens PART 5/5, back returns, o ('order') toggles back to tree (cursor remaps to row 7)
        keys = iter(["hist_bundle", "bottom", "output", "enter", "back", "order", "back"])
        with unittest.mock.patch.object(
            self.mod, "_read_pager_key", side_effect=lambda *a, **k: next(keys)
        ), unittest.mock.patch.object(self.mod, "_term_size", return_value=(120, 34)):
            out = self.mod._show_info_fullscreen(
                title_kind="START SESSION", label="s_tog/0", tty_r=io.StringIO(), tty_w=buf,
                sdir=sdir, out_path=b0, edit_target=b0, allow_copy=True,
            )
        self.assertEqual(out["action"], "back")
        frames = [self.mod.ANSI_RE.sub("", fr) for fr in buf.getvalue().split("\x1b[H")[1:]]
        # Frame 0: initial overview with o(rder): model/tree hint
        self.assertIn("o(rder): model/tree", frames[0])
        # Frame 2: bottom in tree mode -> Part 7/7
        self.assertIn("Part 7/7", frames[2])
        self.assertIn("[bundle]  pkg (2)", frames[2])
        # Frame 3: toggled to model order -> Part 5/5, [system] / [session] / [user], Part log stays on #5 Prompt
        self.assertIn("Part 5/5", frames[3])
        self.assertRegex(frames[3], r"\[system\]\s+system \| 3 parts \| ")
        self.assertRegex(frames[3], r"\[session\]\s+Session \| 1 part \| ")
        self.assertRegex(frames[3], r"\[user\]\s+user \| 1 part \| ")
        self.assertIn("Prompt unique text", frames[3])
        # Frame 4: Enter opens PART 5/5 viewer
        self.assertIn("PART 5/5 · s_tog/0", frames[4])
        self.assertIn("Prompt unique text", frames[4])
        # Frame 6: toggled back to tree -> Part 7/7 and [bundle] restored
        self.assertIn("Part 7/7", frames[6])
        self.assertIn("[bundle]  pkg (2)", frames[6])

    def test_info_plan_section_disambiguates_function_bodies_and_python_subitems(self):
        wdir = self.tmp / "plan_work"
        wdir.mkdir()
        orig_script_text = (
            "check_git() {\n"
            "  git status -sb\n"
            "}\n"
            "cd /tmp/repo_a\n"
            "git status -sb\n"
            "sync_b() {\n"
            "  cd /tmp/repo_b\n"
            "  git status -sb\n"
            "  python3 - <<'PY'\n"
            "from pathlib import Path\n"
            "Path('x.py').write_text('1')\n"
            "Path('y.py').read_text()\n"
            "PY\n"
            "}\n"
            "python3 - <<'PY'\n"
            "from pathlib import Path\n"
            "Path('m.py').write_text('1')\n"
            "Path('n.py').read_text()\n"
            "PY\n"
            "check_git\n"
            "sync_b\n"
            "cd /tmp/repo_b\n"
            "git status -sb\n"
        )
        plan = self.mod.analyze_script(orig_script_text, work_dir=wdir, label="s_plan/1", check_syntax=False)
        lines = [
            self.mod.ANSI_RE.sub("", ln)
            for ln in self.mod._format_info_plan_section("Original Plan (block.orig.sh):", plan, 100)
        ]
        op_lines = lines[2:]
        self.assertEqual(
            op_lines,
            [
                f"  {wdir}:",
                "       [git]  git status -sb",
                "  /tmp/repo_a:",
                "    1. [git]  git status -sb",
                "  /tmp/repo_b:",
                "       [git]     git status -sb",
                "       [python]  3 lines",
                "       ├─ [write]   x.py",
                "       └─ [read]    y.py",
                "  /tmp/repo_a:",
                "    2. [python]  3 lines",
                "       ├─ [write]   m.py",
                "       └─ [read]    n.py",
                "    3. [exec]    check_git",
                "    4. [exec]    sync_b",
                "  /tmp/repo_b:",
                "    5. [git]  git status -sb",
            ],
        )

        # Verify _collect_info_report renders Original Plan with the same disambiguated numbering
        sdir = self.tmp / "s_plan"
        step_dir = sdir / "1"
        step_dir.mkdir(parents=True)
        (sdir / "0").write_text(f"Session: s_plan\nNext-Block: s_plan/1\nWorkdir: {wdir}\n\n", encoding="utf-8")
        (step_dir / "block.orig.sh").write_text(orig_script_text, encoding="utf-8")
        (step_dir / "block.sh").write_text("git status -sb\n", encoding="utf-8")
        cur_sum = self.mod.summarize_script_actions("git status -sb\n", wdir)
        _, body = self.mod._collect_info_report(
            title_kind="START STEP",
            label="s_plan/1",
            max_content_w=100,
            sdir=sdir,
            script_path=step_dir / "block.sh",
            summary=cur_sum,
        )
        plain_body = [self.mod.ANSI_RE.sub("", ln) for ln in body]
        orig_idx = plain_body.index("Original Plan (block.orig.sh):")
        self.assertEqual(plain_body[orig_idx + 2 :], op_lines)

    def test_plain_view_esc_and_quit_share_the_leave_confirmation(self):
        kind = "END SESSION"
        self.assertNotIn(kind, self.mod._RIBBON_INFO_KINDS)
        sdir = self.mod.start_session("s_leave")
        out = sdir / "0"
        keys = iter(["esc", "esc", "quit", "x", "esc", "enter"])
        buf = io.StringIO()
        with unittest.mock.patch.object(self.mod, "_read_pager_key", side_effect=lambda *a, **k: next(keys)), \
             unittest.mock.patch.object(self.mod, "_term_size", return_value=(100, 30)):
            res = self.mod._show_info_view(
                title_kind=kind, label="s_leave/0", tty_r=io.StringIO(), tty_w=buf, sdir=sdir, out_path=out,
            )
        self.assertEqual(res["action"], "back")
        frames = [self.mod.ANSI_RE.sub("", fr) for fr in buf.getvalue().split("\x1b[H")[1:]]
        self.assertEqual([fr.count("Leave fullscreen view?") for fr in frames], [0, 1, 0, 1, 0, 1])


if __name__ == "__main__":
    unittest.main()
