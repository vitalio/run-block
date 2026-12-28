#!/usr/bin/env python3
"""Session startup bundle initialization, prompt flags, sandbox headers, and pre/post-run hooks."""

import contextlib
import io
import os
import re
import unittest
import unittest.mock
from pathlib import Path

try:
    from tests.helpers import SCRIPT, RunBlockTestCase
except ImportError:
    from helpers import SCRIPT, RunBlockTestCase  # type: ignore[no-redef]


class TestBundle(RunBlockTestCase):
    def test_stdin_start_bundle_without_args_and_with_start_flag(self):
        proj = self.tmp / "proj"
        proj.mkdir()
        env = {**os.environ, "RUN_BLOCK_DIR": str(self.tmp / "sessions"), "RUN_BLOCK_CWD": str(proj)}

        bundle_input = (
            "Bundle-Command: context role=execute task=F14\n"
            "Component: Parser\n"
            "Role: execute\n"
            "Task: F14\n\n"
            "===== File: AGENTS.md =====\n# My Project Rules\n\n===== Prompt =====\nWork on task F1\n"
        )
        r_pipe = self._run(
            [str(SCRIPT)],
            input=bundle_input,
            capture_output=True,
            text=True,
            cwd=str(proj),
            env=env,
            check=False,
        )
        self.assertEqual(r_pipe.returncode, 0, r_pipe.stderr)
        self.assertIn("╭─ START SESSION ", r_pipe.stdout)
        self.assertIn("Step:      s1/0", r_pipe.stdout)
        self.assertIn("Workdir:   ", r_pipe.stdout)
        self.assertNotIn("Sandbox:", r_pipe.stdout)
        self.assertNotIn("Bundle-Command:", r_pipe.stdout)
        self.assertIn("Component: Parser", r_pipe.stdout)
        self.assertIn("Role:      execute", r_pipe.stdout)
        self.assertIn("Task:      F14", r_pipe.stdout)
        self.assertNotIn("Date:", r_pipe.stdout)
        bundle1 = (self.tmp / "sessions/s1/0").read_text(encoding="utf-8")
        self.assertIn("Session: s1\nNext-Block: s1/1\nWorkdir:", bundle1)
        self.assertNotIn("\nSandbox:", bundle1)
        self.assertNotIn("Bundle-Command:", bundle1)
        self.assertIn("Component: Parser\n", bundle1)
        self.assertIn("Role: execute\n", bundle1)
        self.assertIn("Task: F14\n", bundle1)
        meta1 = self.mod.read_session_meta(self.tmp / "sessions/s1")
        self.assertEqual(
            meta1.get("headers"),
            [
                ["Bundle-Command", "context role=execute task=F14"],
                ["Component", "Parser"],
                ["Role", "execute"],
                ["Task", "F14"],
            ],
        )
        self.assertRegex(bundle1, r"(?m)^Date: \d{4}-\d{2}-\d{2} \d{2}:\d{2} UTC$")
        from datetime import datetime, timedelta, timezone
        sample_now = datetime(2026, 11, 16, 1, 13, tzinfo=timezone(timedelta(hours=3)))
        fmt_res = self.mod.format_start_bundle("s9", stdin_body="Body", work_dir=proj, now=sample_now)
        self.assertIn("Date: 2026-11-15 22:13 UTC", fmt_res["console_lines"])
        self.assertIn("\nDate: 2026-11-15 22:13 UTC\n", fmt_res["full"])
        self.assertIn("===== File: AGENTS.md =====", bundle1)
        self.assertIn("Work on task F1", bundle1)
        s1_hdrs = self.mod.parse_bundle_headers(self.tmp / "sessions/s1")
        self.assertEqual(s1_hdrs.get("role"), "execute")
        self.assertEqual(s1_hdrs.get("task"), "F14")

        r_step1 = self._run(
            [str(SCRIPT), "s1/1"],
            input="echo ran_s1_step1\n",
            capture_output=True,
            text=True,
            cwd=str(proj),
            env=env,
            check=False,
        )
        self.assertEqual(r_step1.returncode, 0, r_step1.stderr)
        self.assertIn("╭─ END STEP ", r_step1.stdout)
        self.assertRegex(r_step1.stdout, r"│ Step:\s+s1/1")
        self.assertNotIn("Bundle-Command:", r_step1.stdout)
        self.assertIn("Component: Parser", r_step1.stdout)
        self.assertIn("Role:      execute", r_step1.stdout)
        self.assertIn("Task:      F14", r_step1.stdout)
        self.assertIn("ran_s1_step1", r_step1.stdout)

        r_start = self._run(
            [str(SCRIPT), "--start", "--session", "s2"],
            input=bundle_input,
            capture_output=True,
            text=True,
            cwd=str(proj),
            env=env,
            check=False,
        )
        self.assertEqual(r_start.returncode, 0, r_start.stderr)
        self.assertIn("╭─ START SESSION ", r_start.stdout)
        self.assertIn("Step:      s2/0", r_start.stdout)

        # Re-running --start on an existing session without --force fails immediately
        r_start_dup = self._run(
            [str(SCRIPT), "--start", "--session", "s2"],
            input=bundle_input,
            capture_output=True,
            text=True,
            cwd=str(proj),
            env=env,
            check=False,
        )
        self.assertNotEqual(r_start_dup.returncode, 0)
        self.assertIn("already exists (use --force to overwrite)", r_start_dup.stderr)

        r_show0 = self._run(
            [str(SCRIPT), "--show", "s2/0"],
            capture_output=True,
            text=True,
            cwd=str(proj),
            env=env,
            check=False,
        )
        self.assertEqual(r_show0.returncode, 0)
        self.assertIn("Bundle:", r_show0.stdout)

        # Running s1/2 from a completely unrelated directory when RUN_BLOCK_CWD=auto
        # must still execute in the session's Workdir recorded in s1/0.
        other_dir = self.tmp / "other_unrelated_dir"
        other_dir.mkdir()
        env_auto = {**os.environ, "RUN_BLOCK_DIR": str(self.tmp / "sessions")}
        env_auto.pop("RUN_BLOCK_CWD", None)
        r_cross = self._run(
            [str(SCRIPT), "-y", "s1/2"],
            input="pwd\n",
            capture_output=True,
            text=True,
            cwd=str(other_dir),
            env=env_auto,
            check=False,
        )
        self.assertEqual(r_cross.returncode, 0, r_cross.stderr)
        self.assertIn(str(proj.resolve()), r_cross.stdout)

        # Implicit session creation via s3/1 (without prior --start) must also create s3/0
        r_imp1 = self._run(
            [str(SCRIPT), "-y", "s3/1"],
            input="pwd\n",
            capture_output=True,
            text=True,
            cwd=str(proj),
            env=env_auto,
            check=False,
        )
        self.assertEqual(r_imp1.returncode, 0, r_imp1.stderr)
        s3_bundle = self.tmp / "sessions/s3/0"
        self.assertTrue(s3_bundle.is_file())
        hdrs = self.mod.parse_bundle_headers(s3_bundle.parent)
        self.assertEqual(hdrs.get("session"), "s3")
        self.assertEqual(hdrs.get("next-block"), "s3/1")
        self.assertEqual(Path(hdrs["workdir"]).resolve(), proj.resolve())
        self.assertRegex(hdrs.get("date", ""), r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2} UTC$")

        # Subsequent step s3/2 run from other_dir also uses s3/0 Workdir
        r_imp2 = self._run(
            [str(SCRIPT), "-y", "s3/2"],
            input="pwd\n",
            capture_output=True,
            text=True,
            cwd=str(other_dir),
            env=env_auto,
            check=False,
        )
        self.assertEqual(r_imp2.returncode, 0, r_imp2.stderr)
        self.assertIn(str(proj.resolve()), r_imp2.stdout)

    def test_start_bundle_edit_prompt_and_editor_flow(self):
        bundle_file = self.tmp / "s1" / "0"
        bundle_file.parent.mkdir(parents=True, exist_ok=True)
        bundle_file.write_text("Session: s1\nNext-Block: s1/1\n\nOriginal prompt\n", encoding="utf-8")

        with unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((84, 24))):
            sb_box, _, sb_off = self.mod.format_clipboard_box(
                "s1",
                bundle_file,
                title_kind="START SESSION",
                extra_lines=["Session: s1", "Next-Block: s1/1", f"Bundle: {bundle_file}"],
            )
            self.assertIn("-> Copy to clipboard? [Y/n] · p(rompt)/e(dit)/i(nfo):", sb_box)
            self.assertNotIn("[Y/n/v(iew)]:", sb_box)
            self.assertEqual(sb_off, len("│ -> Copy to clipboard? [Y/n] · p(rompt)/e(dit)/i(nfo):"))

            end_box, _, _ = self.mod.format_clipboard_box("s1/1", bundle_file, title_kind="END STEP")
            self.assertIn("-> Copy to clipboard? [Y/n] · p(rompt)/i(nfo):", end_box)
            for kind in ("NOT RUN", "SYNTAX ERROR"):
                with self.subTest(title_kind=kind):
                    other_box, _, _ = self.mod.format_clipboard_box("s1/1", bundle_file, title_kind=kind)
                    self.assertIn("-> Copy to clipboard? [Y/n] · p(rompt)/i(nfo):", other_box)
                    self.assertNotIn("[Y/n/v(iew)]:", other_box)

        self.assertEqual(self.mod.read_clipboard_key(io.StringIO("i\n")), "info")
        self.assertEqual(self.mod.read_clipboard_key(io.StringIO("I\n")), "info")
        self.assertEqual(self.mod.read_clipboard_key(io.StringIO("d\n")), "info")
        self.assertEqual(self.mod.read_clipboard_key(io.StringIO("\n")), "copy")
        self.assertEqual(self.mod.read_clipboard_key(io.StringIO("esc\n")), "skip")

        edited_calls: list[Path] = []

        def fake_edit(p: Path, _r, _w) -> None:
            edited_calls.append(p)
            p.write_text("Session: s1\nNext-Block: s1/1\n\nEdited prompt\n", encoding="utf-8")

        class _KeepOpenStringIO(io.StringIO):
            def close(self) -> None:
                pass

        fake_stdout = io.StringIO()
        fake_stdout.isatty = lambda: True  # type: ignore[method-assign]
        tty_w = _KeepOpenStringIO()
        tty_r = io.StringIO("i\ne\nq\n\n")
        with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False),              unittest.mock.patch.object(self.mod, "clipboard_mode", return_value="prompt"),              unittest.mock.patch.object(self.mod, "clipboard_command", return_value=(["pbcopy"], f"pbcopy < {bundle_file}")),              unittest.mock.patch.object(self.mod, "open_tty", return_value=(tty_w, tty_r)),              unittest.mock.patch.object(self.mod, "open_script_in_editor", side_effect=fake_edit),              unittest.mock.patch.object(self.mod, "copy_file_to_clipboard", return_value=True) as mock_copy,              unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
            self.mod.offer_clipboard_copy(
                "s1",
                bundle_file,
                title_kind="START SESSION",
                extra_lines=["Session: s1", "Next-Block: s1/1", f"Bundle: {bundle_file}"],
            )
        self.assertEqual(edited_calls, [bundle_file])
        mock_copy.assert_called_once_with(["pbcopy"], bundle_file)
        self.assertIn("Edited prompt", bundle_file.read_text(encoding="utf-8"))
        self.assertIn("-> Copy to clipboard? [Y/n] · p(rompt)/e(dit)/i(nfo):", tty_w.getvalue())
        self._assert_inline_status(tty_w.getvalue(), f"✓ Copied {bundle_file} to clipboard.")

        tty_w_esc = _KeepOpenStringIO()
        tty_r_esc = io.StringIO("i\ne\nq\nesc\n")
        with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False),              unittest.mock.patch.object(self.mod, "clipboard_mode", return_value="prompt"),              unittest.mock.patch.object(self.mod, "clipboard_command", return_value=(["pbcopy"], f"pbcopy < {bundle_file}")),              unittest.mock.patch.object(self.mod, "open_tty", return_value=(tty_w_esc, tty_r_esc)),              unittest.mock.patch.object(self.mod, "open_script_in_editor", side_effect=fake_edit),              unittest.mock.patch.object(self.mod, "copy_file_to_clipboard", return_value=True) as mock_copy_esc,              unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
            self.mod.offer_clipboard_copy(
                "s1",
                bundle_file,
                title_kind="START SESSION",
                extra_lines=["Session: s1", "Next-Block: s1/1", f"Bundle: {bundle_file}"],
            )
        mock_copy_esc.assert_not_called()
        self.assertIn("Skipped clipboard copy.", tty_w_esc.getvalue())

    def test_stdin_workdir_header_preference(self):
        target = self._bounded_tmp_root(118 - 1 - len("piped_target")) / "piped_target"
        target.mkdir()
        other_cwd = self.tmp / "other_cwd"
        other_cwd.mkdir()
        saved_cwd_env = os.environ.pop("RUN_BLOCK_CWD", None)
        old_cwd = os.getcwd()
        try:
            os.chdir(other_cwd)
            # 1. Existing Workdir header in stdin preamble is preferred over auto-resolved cwd
            res = self.mod.format_start_bundle(
                "s1",
                stdin_body=f"Workdir: {target}\nRole: execute\n\nPrompt body\n",
            )
            self.assertIn(f"Workdir: {target.resolve()}\n", res["full"])
            self.assertIn(f"Workdir: {target.resolve()}", res["console_lines"])

            # 2. Bundle-Workdir transport header wins; legacy Work-Dir alias is ignored
            res_hy = self.mod.format_start_bundle(
                "s2",
                stdin_body=f"Bundle-Workdir: {target}\nWorkdir: {other_cwd}\n\nPrompt body\n",
            )
            self.assertIn(f"Workdir: {target.resolve()}\n", res_hy["full"])
            self.assertNotIn("Bundle-Workdir", res_hy["full"])
            res_legacy = self.mod.format_start_bundle(
                "s2",
                stdin_body=f"Work-Dir: {target}\n\nPrompt body\n",
            )
            self.assertIn(f"Workdir: {other_cwd.resolve()}\n", res_legacy["full"])

            # 3. Nonexistent Workdir header is ignored and falls back to get_work_dir()
            res_bad = self.mod.format_start_bundle(
                "s3",
                stdin_body=f"Workdir: {self.tmp / 'missing_dir'}\n\nPrompt body\n",
            )
            self.assertIn(f"Workdir: {other_cwd.resolve()}\n", res_bad["full"])

            # 4. Explicit work_dir argument still overrides stdin Workdir header
            res_arg = self.mod.format_start_bundle(
                "s4",
                stdin_body=f"Workdir: {target}\n\nPrompt body\n",
                work_dir=other_cwd,
            )
            self.assertIn(f"Workdir: {other_cwd.resolve()}\n", res_arg["full"])

            # 5. Explicit RUN_BLOCK_CWD overrides stdin Workdir header
            os.environ["RUN_BLOCK_CWD"] = "cwd"
            res_env_cwd = self.mod.format_start_bundle(
                "s5",
                stdin_body=f"Workdir: {target}\n\nPrompt body\n",
            )
            self.assertIn(f"Workdir: {other_cwd.resolve()}\n", res_env_cwd["full"])
            os.environ.pop("RUN_BLOCK_CWD", None)
        finally:
            os.chdir(old_cwd)
            if saved_cwd_env is not None:
                os.environ["RUN_BLOCK_CWD"] = saved_cwd_env

        # 6. End-to-end CLI pipe records Workdir in <session>/0 and executes steps there
        sessions_dir = self.tmp / "f45_sessions"
        env_auto = {**os.environ, "RUN_BLOCK_DIR": str(sessions_dir)}
        env_auto.pop("RUN_BLOCK_CWD", None)
        r_start = self._run(
            [str(SCRIPT)],
            input=f"Workdir: {target}\nRole: execute\n\nPrompt body\n",
            capture_output=True,
            text=True,
            cwd=str(other_cwd),
            env=env_auto,
            check=False,
        )
        self.assertEqual(r_start.returncode, 0, r_start.stderr)
        unwrapped_start = re.sub(r"\n│\s+", "", r_start.stdout)
        self.assertIn(str(target.resolve()), unwrapped_start)
        bundle_txt = (sessions_dir / "s1" / "0").read_text(encoding="utf-8")
        self.assertIn(f"Workdir: {target.resolve()}\n", bundle_txt)
        r_step = self._run(
            [str(SCRIPT), "-y", "s1/1"],
            input="pwd\n",
            capture_output=True,
            text=True,
            cwd=str(other_cwd),
            env=env_auto,
            check=False,
        )
        self.assertEqual(r_step.returncode, 0, r_step.stderr)
        self.assertIn(str(target.resolve()), r_step.stdout)

    def test_start_bundle_edit_recalculates_stats_and_redraws_box(self):
        sdir = self.tmp / "s1"
        sdir.mkdir(parents=True, exist_ok=True)
        bundle_file = sdir / "0"
        initial_text = (
            "Session: s1\n"
            "Next-Block: s1/1\n"
            f"Workdir: {self.tmp}\n"
            "Sandbox: off\n"
            "Date: 2026-11-17 13:00 UTC\n\n"
            "Short prompt\n"
        )
        bundle_file.write_text(initial_text, encoding="utf-8")
        initial_stats = self.mod.stats_line(bundle_file)
        assert initial_stats is not None

        edited_text = initial_text + ("extra line of context for token growth\n" * 18)

        def stub_editor(p: Path, _r, _w) -> None:
            p.write_text(edited_text, encoding="utf-8")

        class _KeepOpenStringIO(io.StringIO):
            def close(self) -> None:
                pass

        fake_stdout = io.StringIO()
        fake_stdout.isatty = lambda: True  # type: ignore[method-assign]
        tty_w = _KeepOpenStringIO()
        tty_r = io.StringIO("i\ne\nq\n\n")
        refresh_calls: list[Path] = []
        with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
             unittest.mock.patch.object(self.mod, "clipboard_mode", return_value="prompt"), \
             unittest.mock.patch.object(self.mod, "clipboard_command", return_value=(["pbcopy"], f"pbcopy < {bundle_file}")), \
             unittest.mock.patch.object(self.mod, "open_tty", return_value=(tty_w, tty_r)), \
             unittest.mock.patch.object(self.mod, "open_script_in_editor", side_effect=stub_editor), \
             unittest.mock.patch.object(self.mod, "refresh_bundle_meta", side_effect=lambda p: refresh_calls.append(p)), \
             unittest.mock.patch.object(self.mod, "copy_file_to_clipboard", return_value=True) as mock_copy, \
             unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((84, 24))), \
             unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
            self.mod.offer_clipboard_copy(
                "s1/0",
                bundle_file,
                title_kind="START SESSION",
                extra_lines=[f"Bundle: {bundle_file}"],
            )

        updated_stats = self.mod.stats_line(bundle_file)
        assert updated_stats is not None
        self.assertNotEqual(initial_stats, updated_stats)
        self.assertEqual(refresh_calls, [bundle_file])
        mock_copy.assert_called_once_with(["pbcopy"], bundle_file)

        tty_out = tty_w.getvalue()
        self.assertIn(f"Stats:   {initial_stats}", tty_out)
        self.assertIn(f"Stats:   {updated_stats}", tty_out)
        self.assertEqual(tty_out.count("╭─ START SESSION "), 2)

        with unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((84, 24))):
            initial_box, _, _ = self.mod.format_clipboard_box(
                "s1/0",
                bundle_file,
                stats=initial_stats,
                title_kind="START SESSION",
                extra_lines=[f"Bundle: {bundle_file}"],
            )
        expected_up = self.mod._box_rows_above_prompt(initial_box, 84)
        self.assertIn(f"\r\033[{expected_up}A\033[J╭─ START SESSION ", tty_out)
        self.assertIn("╭─ START SESSION " + "─" * 31 + "\n", tty_out)
        self.assertIn("╰" + "─" * 47, tty_out)

        # Terminal width is re-read only after i(nfo) -> e(dit); top rules stay capped at 48 columns
        tty_w_resize = _KeepOpenStringIO()
        tty_r_resize = io.StringIO("i\ne\nq\nesc\n")
        sizes = [
            os.terminal_size((44, 24)),
            os.terminal_size((44, 24)),
            os.terminal_size((76, 24)),
            os.terminal_size((76, 24)),
        ]
        with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
             unittest.mock.patch.object(self.mod, "clipboard_mode", return_value="prompt"), \
             unittest.mock.patch.object(self.mod, "clipboard_command", return_value=(["pbcopy"], f"pbcopy < {bundle_file}")), \
             unittest.mock.patch.object(self.mod, "open_tty", return_value=(tty_w_resize, tty_r_resize)), \
             unittest.mock.patch.object(self.mod, "open_script_in_editor", side_effect=lambda p, _r, _w: p.write_text(initial_text, encoding="utf-8")), \
             unittest.mock.patch.object(self.mod, "copy_file_to_clipboard", return_value=True), \
             unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", side_effect=sizes), \
             unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
            self.mod.offer_clipboard_copy(
                "s1/0",
                bundle_file,
                title_kind="START SESSION",
                extra_lines=[f"Bundle: {bundle_file}"],
            )
        resize_out = tty_w_resize.getvalue()
        self.assertIn("╭─ START SESSION " + "─" * 27 + "\n", resize_out)
        self.assertIn("╭─ START SESSION " + "─" * 31 + "\n", resize_out)
        self.assertRegex(resize_out, r"\r\033\[K│ Skipped clipboard copy\.\n\r\033\[K╰─+\n\Z")

        # Unchanged <session>/0 does not trigger refresh_bundle_meta; hook in refresh_bundle_meta runs when changed
        hook_calls: list[tuple[Path, Path]] = []
        with unittest.mock.patch.dict(self.mod.refresh_bundle_meta.__globals__, {"refresh_bundle_plan_meta": lambda s, b: hook_calls.append((s, b))}):
            self.mod.refresh_bundle_meta(bundle_file)
        self.assertEqual(hook_calls, [(sdir, bundle_file)])

    def test_hide_bundle_transport_headers_and_clamp_long_title(self):
        proj = self.tmp / "f55_proj"
        proj.mkdir()
        sessions = self.tmp / "f55_sessions"
        env = {**os.environ, "RUN_BLOCK_DIR": str(sessions), "RUN_BLOCK_CWD": str(proj)}
        long_title = (
            "Hide Bundle-* transport headers from TUI boxes and clamp overly long "
            "Title headers cleanly with an ellipsis instead of wrapping onto multiple lines"
        )
        bundle_payload = (
            "Bundle-Command: context role=execute task=F55\n"
            "Bundle-Boundary: deadbeef55\n"
            "Bundle-Protocol: 1\n"
            "Bundle-Custom: extra-transport\n"
            "Role: execute\n"
            "Task: F55\n"
            f"Title: {long_title}\n\n"
            "===== Prompt =====\n"
            "Implement F55\n"
        )

        # 1. BUNDLE excludes all Bundle-* headers and clamps long Title to a single line
        r_start = self._run(
            [str(SCRIPT), "--start", "--session", "s1"],
            input=bundle_payload,
            capture_output=True,
            text=True,
            cwd=str(proj),
            env=env,
            check=False,
        )
        self.assertEqual(r_start.returncode, 0, r_start.stderr)
        for hidden_hdr in (
            "Bundle-Command:",
            "Bundle-Boundary:",
            "Bundle-Protocol:",
            "Bundle-Custom:",
        ):
            with self.subTest(start_hidden=hidden_hdr):
                self.assertNotIn(hidden_hdr, r_start.stdout)
        self.assertIn("Role:    execute", r_start.stdout)
        self.assertIn("Task:    F55", r_start.stdout)
        title_lines = [ln for ln in r_start.stdout.splitlines() if "Title:" in ln]
        self.assertEqual(len(title_lines), 1)
        self.assertIn("Title:", title_lines[0])
        self.assertLessEqual(self.mod.display_width(title_lines[0]), 80)

        # meta.json and parse_bundle_header_items preserve Bundle-* headers for --info / i(nfo)
        s1_dir = sessions / "s1"
        meta = self.mod.read_session_meta(s1_dir)
        meta_hdrs = dict(meta["headers"])
        self.assertEqual(meta_hdrs.get("Bundle-Command"), "context role=execute task=F55")
        self.assertEqual(meta_hdrs.get("Bundle-Boundary"), "deadbeef55")
        self.assertEqual(meta_hdrs.get("Bundle-Protocol"), "1")
        self.assertEqual(meta_hdrs.get("Bundle-Custom"), "extra-transport")
        self.assertEqual(self.mod.parse_bundle_headers(s1_dir).get("bundle-command"), "context role=execute task=F55")
        self.assertNotIn("bundle-command", {k.lower() for k, _ in self.mod.parse_bundle_header_items(s1_dir, include_transport=False)})

        # 2. PLAN, END, NOT RUN, SYNTAX ERROR, and confirmation header lines exclude Bundle-*;
        #    step cards hide session headers while confirmation lines clamp Title
        old_base = os.environ.get("RUN_BLOCK_DIR")
        os.environ["RUN_BLOCK_DIR"] = str(sessions)
        try:
            with unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((72, 24))):
                plan_box, _, _ = self.mod.format_safety_box(
                    "s1/1", [], default_yes=True, summary={"work_dir": str(proj.resolve()), "meta": "1 line, bash"}
                )
                end_box, _, _ = self.mod.format_clipboard_box("s1/1", s1_dir / "1" / "out", rc=0)
                hdr_confirm = self.mod.format_session_header_lines(label="s1/1", sdir=s1_dir, work_dir=proj)

            for box_name, rendered in (("PLAN", plan_box), ("END", end_box), ("CONFIRM", "\n".join(hdr_confirm))):
                with self.subTest(box=box_name):
                    for hidden_hdr in ("Bundle-Command:", "Bundle-Boundary:", "Bundle-Protocol:", "Bundle-Custom:"):
                        self.assertNotIn(hidden_hdr, rendered)
                    t_lines = [ln for ln in rendered.splitlines() if "Title:" in ln]
                    self.assertEqual(len(t_lines), 1)
                    self.assertIn("Title:", t_lines[0])

            # NOT RUN & SYNTAX ERROR via runner
            buf_nr = io.StringIO()
            with unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((76, 24))),                  contextlib.redirect_stdout(buf_nr):
                self.assertEqual(self.mod.cmd_normal("s1/2", "echo skip\n"), 2)
            self.assertIn("╭─ NOT RUN ", buf_nr.getvalue())
            self.assertNotIn("Bundle-Command:", buf_nr.getvalue())
            self.assertEqual(len([ln for ln in buf_nr.getvalue().splitlines() if "Title:" in ln]), 1)

            buf_syn = io.StringIO()
            with unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((76, 24))),                  contextlib.redirect_stdout(buf_syn):
                self.assertNotEqual(self.mod.cmd_normal("s1/1", "if true; then\n"), 0)
            self.assertIn("╭─ SYNTAX ERROR ", buf_syn.getvalue())
            self.assertNotIn("Bundle-Command:", buf_syn.getvalue())
            self.assertEqual(len([ln for ln in buf_syn.getvalue().splitlines() if "Title:" in ln]), 1)
        finally:
            if old_base is None:
                os.environ.pop("RUN_BLOCK_DIR", None)
            else:
                os.environ["RUN_BLOCK_DIR"] = old_base

        # 3. Short Title stays untruncated; wide Unicode Title respects display_width; ASCII uses '...'
        s2_dir = self.tmp / "s_short"
        s2_dir.mkdir()
        (s2_dir / "0").write_text(
            f"Session: s_short\nNext-Block: s_short/1\nWorkdir: {proj}\nSandbox: off\n"
            "Date: 2026-11-18 08:00 UTC\nTitle: Short task\n",
            encoding="utf-8",
        )
        with unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((80, 24))):
            short_lines = self.mod.format_session_header_lines(label="s_short/1", sdir=s2_dir, work_dir=proj)
        self.assertIn("Title:   Short task", short_lines)

        s3_dir = self.tmp / "s_wide"
        s3_dir.mkdir()
        (s3_dir / "0").write_text(
            f"Session: s_wide\nNext-Block: s_wide/1\nWorkdir: {proj}\nSandbox: off\n"
            "Date: 2026-11-18 08:00 UTC\nTitle: " + ("界" * 40) + "\n",
            encoding="utf-8",
        )
        with unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((60, 24))):
            wide_lines = self.mod.format_session_header_lines(label="s_wide/1", sdir=s3_dir, work_dir=proj, max_width=58)
        wide_title = [ln for ln in wide_lines if "Title:" in ln]
        self.assertEqual(len(wide_title), 1)
        self.assertIn("Title:", wide_title[0])
        self.assertLessEqual(self.mod.display_width(wide_title[0]), 58)

        with io.TextIOWrapper(io.BytesIO(), encoding="ascii") as ascii_stream:
            with unittest.mock.patch.object(self.mod.sys, "stdout", ascii_stream),                  unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((60, 24))):
                ascii_lines = self.mod.format_session_header_lines(label="s1/1", sdir=s1_dir, work_dir=proj, max_width=58)
        ascii_title = [ln for ln in ascii_lines if "Title:" in ln]
        self.assertEqual(len(ascii_title), 1)
        self.assertIn("Title:", ascii_title[0])
        self.assertLessEqual(self.mod.display_width(ascii_title[0]), 58)

    def test_prompt_flag_embedding_and_cli_validation(self):
        proj = self.tmp / "f73_proj"
        proj.mkdir()
        nonce = "f73nonce"

        # 1. Empty stdin: includes ===== Rules ===== and ===== Prompt ===== with joined repeatable prompts
        res_empty = self.mod.format_start_bundle(
            "s1",
            stdin_body="",
            work_dir=proj,
            prompt=["First prompt", "   \n\t  ", "Second prompt"],
        )
        full_empty = str(res_empty["full"])
        self.assertIn("===== Rules =====\n## Terminal blocks (`", full_empty)
        self.assertIn("\n\n===== Prompt =====\nFirst prompt\n\nSecond prompt\n", full_empty)
        plan_empty = res_empty["bundle_plan"]
        self.assertEqual([p["kind"] for p in plan_empty["parts"]], ["rules", "header", "prompt"])
        self.assertEqual([p["scope"] for p in plan_empty["parts"]], ["system", "user", "user"])
        self.assertTrue(full_empty.startswith("===== Rules =====\n"))
        self.assertIn("\n\n===== Session =====\nSession: s1\n", full_empty)
        self.assertEqual(plan_empty["parts"][2]["name"], "Prompt")
        _, part2_txt = self.mod.extract_bundle_part(plan_empty, full_empty, 3)
        self.assertEqual(part2_txt, "===== Prompt =====\nFirst prompt\n\nSecond prompt\n")

        # Whitespace-only prompts are ignored completely
        res_ws = self.mod.format_start_bundle("s1", stdin_body="", work_dir=proj, prompt=["", "   "])
        self.assertNotIn("===== Prompt =====", str(res_ws["full"]))
        self.assertEqual(len(res_ws["bundle_plan"]["parts"]), 2)

        # 2. Unlabeled plain stdin wrapped as ===== Prompt ===== by F66: appends \n\n<prompt> without duplicate header
        res_plain = self.mod.format_start_bundle(
            "s2",
            stdin_body="Unlabeled base request\n",
            work_dir=proj,
            prompt="Extra instruction",
        )
        full_plain = str(res_plain["full"])
        self.assertEqual(full_plain.count("===== Prompt ====="), 1)
        self.assertIn("===== Prompt =====\nUnlabeled base request\n\nExtra instruction\n", full_plain)
        self.assertEqual([p["kind"] for p in res_plain["bundle_plan"]["parts"]], ["rules", "header", "prompt"])

        # 3. Trailing ===== Prompt ===== section (plain and boundary-marked): appends inside trailing section
        res_trail_plain = self.mod.format_start_bundle(
            "s3",
            stdin_body="===== Rules =====\nRule A\n\n===== Prompt =====\nBase task\n",
            work_dir=proj,
            prompt=["Follow-up 1", "Follow-up 2"],
        )
        full_trail_plain = str(res_trail_plain["full"])
        self.assertEqual(full_trail_plain.count("===== Prompt ====="), 1)
        self.assertIn("===== Prompt =====\nBase task\n\nFollow-up 1\n\nFollow-up 2\n", full_trail_plain)

        boundary_with_prompt = (
            f"Bundle-Boundary: {nonce}\n\n"
            f'<!-- bundle:{nonce}:part {{"kind": "rule", "id": "pkg:r1", "chain": ["pkg"]}} -->\n'
            "Rule content\n"
            f"<!-- bundle:{nonce}:end -->\n"
            f'<!-- bundle:{nonce}:part {{"kind": "prompt", "name": "Prompt", "chain": []}} -->\n'
            "===== Prompt =====\n"
            "Piped bundle prompt\n"
            f"<!-- bundle:{nonce}:end -->\n"
        )
        res_trail_bnd = self.mod.format_start_bundle(
            "s4",
            stdin_body=boundary_with_prompt,
            work_dir=proj,
            prompt="CLI extra prompt",
        )
        full_trail_bnd = str(res_trail_bnd["full"])
        raw_trail_bnd = str(res_trail_bnd["raw_body"])
        self.assertEqual(full_trail_bnd.count("===== Prompt ====="), 1)
        self.assertIn("===== Prompt =====\nPiped bundle prompt\n\nCLI extra prompt\n", full_trail_bnd)
        self.assertNotIn(f"bundle:{nonce}", full_trail_bnd)
        self.assertIn(f"Piped bundle prompt\n\nCLI extra prompt\n<!-- bundle:{nonce}:end -->", raw_trail_bnd)
        plan_trail_bnd = res_trail_bnd["bundle_plan"]
        self.assertEqual([p["kind"] for p in plan_trail_bnd["parts"]], ["rule", "rule", "header", "prompt"])
        _, bnd_prompt_chunk = self.mod.extract_bundle_part(plan_trail_bnd, full_trail_bnd, 4)
        self.assertEqual(bnd_prompt_chunk, "===== Prompt =====\nPiped bundle prompt\n\nCLI extra prompt\n")

        # 4. Other sections without trailing ===== Prompt ===== (with and without Bundle-Boundary)
        boundary_no_prompt = (
            f"Bundle-Boundary: {nonce}\n\n"
            f'<!-- bundle:{nonce}:part {{"kind": "rule", "id": "pkg:r1", "chain": ["pkg"]}} -->\n'
            "Rule content\n"
            f"<!-- bundle:{nonce}:end -->\n"
            f'<!-- bundle:{nonce}:part {{"kind": "cmd", "name": "git status", "rc": 0, "ms": 5}} -->\n'
            "===== " + chr(36) + " git status =====\n"
            "===== Prompt =====\n"
            "Decoy prompt header inside cmd output\n"
            f"<!-- bundle:{nonce}:end -->\n"
        )
        res_other_bnd = self.mod.format_start_bundle(
            "s5",
            stdin_body=boundary_no_prompt,
            work_dir=proj,
            prompt="Appended final prompt",
        )
        full_other_bnd = str(res_other_bnd["full"])
        self.assertTrue(full_other_bnd.endswith("===== Prompt =====\nAppended final prompt\n"))
        plan_other_bnd = res_other_bnd["bundle_plan"]
        self.assertEqual([p["kind"] for p in plan_other_bnd["parts"]], ["rule", "rule", "header", "cmd", "prompt"])
        self.assertEqual(plan_other_bnd["parts"][-1]["name"], "Prompt")
        _, bnd_appended_chunk = self.mod.extract_bundle_part(plan_other_bnd, full_other_bnd, 5)
        self.assertEqual(bnd_appended_chunk, "===== Prompt =====\nAppended final prompt\n")

        # 5. CLI modes (TTY and piped, bare and --start, with --session, --sandbox, --force) & incompatible rejections
        sessions = self.tmp / "f73_sessions"
        old_base = os.environ.get("RUN_BLOCK_DIR")
        old_cwd_env = os.environ.get("RUN_BLOCK_CWD")
        os.environ["RUN_BLOCK_DIR"] = str(sessions)
        os.environ["RUN_BLOCK_CWD"] = str(proj)
        try:
            class _FakeTtyIn(io.StringIO):
                def isatty(self) -> bool:
                    return True

            with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=True):
                # Bare run -p in TTY without stdin
                with unittest.mock.patch.object(self.mod.sys, "stdin", _FakeTtyIn()):
                    buf = io.StringIO()
                    with contextlib.redirect_stdout(buf):
                        rc = self.mod.main(["-p", "TTY prompt 1", "-p", "   ", "--prompt", "TTY prompt 2"])
                    self.assertEqual(rc, 0)
                    b_s1 = (sessions / "s1" / "0").read_text(encoding="utf-8")
                    self.assertIn("===== Rules =====\n## Terminal blocks (`", b_s1)
                    self.assertIn("===== Prompt =====\nTTY prompt 1\n\nTTY prompt 2\n", b_s1)

                    # run --start -p in TTY with --session, --sandbox, --force
                    buf2 = io.StringIO()
                    with contextlib.redirect_stdout(buf2):
                        rc2 = self.mod.main([
                            "--start", "--session", "s1", "--sandbox", "strict", "--force",
                            "--prompt=Start prompt",
                        ])
                    self.assertEqual(rc2, 0)
                    b_s1_forced = (sessions / "s1" / "0").read_text(encoding="utf-8")
                    self.assertIn("Sandbox: strict", b_s1_forced)
                    self.assertIn("===== Prompt =====\nStart prompt\n", b_s1_forced)

                    # Bare run -p with --session, --sandbox, --force in TTY
                    buf3 = io.StringIO()
                    with contextlib.redirect_stdout(buf3):
                        rc3 = self.mod.main([
                            "-p", "Bare combined", "--session", "s2", "--sandbox", "nonet", "--force",
                        ])
                    self.assertEqual(rc3, 0)
                    b_s2 = (sessions / "s2" / "0").read_text(encoding="utf-8")
                    self.assertIn("Sandbox: nonet", b_s2)
                    self.assertIn("===== Prompt =====\nBare combined\n", b_s2)

                # Piped stdin: <cmd> | run -p and <cmd> | run --start -p
                with unittest.mock.patch.object(
                    self.mod.sys, "stdin", io.StringIO("===== Prompt =====\nFrom pipe\n")
                ):
                    buf4 = io.StringIO()
                    with contextlib.redirect_stdout(buf4):
                        rc4 = self.mod.main(["-p", "From flag", "--session", "s3", "--sandbox", "strict"])
                    self.assertEqual(rc4, 0)
                    b_s3 = (sessions / "s3" / "0").read_text(encoding="utf-8")
                    self.assertEqual(b_s3.count("===== Prompt ====="), 1)
                    self.assertIn("===== Prompt =====\nFrom pipe\n\nFrom flag\n", b_s3)

                with unittest.mock.patch.object(
                    self.mod.sys, "stdin", io.StringIO("===== $ echo hi =====\nhi\n")
                ):
                    buf5 = io.StringIO()
                    with contextlib.redirect_stdout(buf5):
                        rc5 = self.mod.main([
                            "--start", "-p", "After cmd", "--session", "s3", "--force", "--sandbox", "off",
                        ])
                    self.assertEqual(rc5, 0)
                    b_s3_f = (sessions / "s3" / "0").read_text(encoding="utf-8")
                    self.assertNotIn("Sandbox:", b_s3_f)
                    self.assertEqual(self.mod.get_sandbox_mode(sessions / "s3"), "off")
                    self.assertIn("===== Prompt =====\nAfter cmd\n", b_s3_f)

                # Missing argument for -p / --prompt
                for bad_argv in (["-p"], ["--start", "--prompt"]):
                    with self.subTest(bad_argv=bad_argv):
                        with self.assertRaises(SystemExit) as cm:
                            self.mod.main(bad_argv)
                        self.assertIn("requires an argument", str(cm.exception))

                # Incompatible commands must reject -p / --prompt
                incompatible_cases = [
                    ["s1/1", "-p", "no"],
                    ["-p", "no", "s1/1"],
                    ["--fix", "s1/1", "-p", "no"],
                    ["--retry", "-p", "no"],
                    ["--retry", "s1/1", "--prompt", "no"],
                    ["--list", "-p", "no"],
                    ["-l", "s1", "-p", "no"],
                    ["--show", "-p", "no"],
                    ["--show", "s1/0", "--prompt=no"],
                    ["--plan", "-p", "no"],
                    ["--bundle-plan", "-p", "no"],
                    ["--bundle-plan", "s1", "-p", "no"],
                    ["--clean", "-p", "no"],
                    ["--sandbox", "-p", "no"],
                    ["--sandbox", "s1", "-p", "no"],
                    ["--sandbox", "strict", "s1", "-p", "no"],
                    ["--update", "-p", "no"],
                    ["--update", "--check", "-p", "no"],
                ]
                for bad_cmd in incompatible_cases:
                    with self.subTest(bad_cmd=bad_cmd):
                        with self.assertRaises(SystemExit) as cm:
                            self.mod.main(bad_cmd)
                        self.assertIn("-p/--prompt", str(cm.exception))
                        self.assertIn("usage:", str(cm.exception))
        finally:
            if old_base is None:
                os.environ.pop("RUN_BLOCK_DIR", None)
            else:
                os.environ["RUN_BLOCK_DIR"] = old_base
            if old_cwd_env is None:
                os.environ.pop("RUN_BLOCK_CWD", None)
            else:
                os.environ["RUN_BLOCK_CWD"] = old_cwd_env

    def test_start_session_prompt_creates_section_then_replaces_it(self):
        sdir = self.tmp / "s1"
        sdir.mkdir(parents=True, exist_ok=True)
        bundle_file = sdir / "0"
        initial_text = (
            "Session: s1\n"
            "Next-Block: s1/1\n"
            f"Workdir: {self.tmp}\n"
            "Sandbox: off\n"
            "Date: 2026-11-20 13:00 UTC\n\n"
            "Short context\n"
        )
        bundle_file.write_text(initial_text, encoding="utf-8")
        initial_stats = self.mod.stats_line(bundle_file)
        seen: list[str] = []
        tty_out, mock_copy, refresh_calls = self._offer_clipboard_prompt(
            bundle_file,
            "p\np\n\n",
            ["first note\n", "second note\n"],
            "START SESSION",
            extra_lines=[f"Bundle: {bundle_file}"],
            seen=seen,
        )
        self.assertEqual(seen, ["", "first note\n"])
        self.assertEqual(
            bundle_file.read_text(encoding="utf-8"),
            initial_text + "\n===== Prompt =====\nsecond note\n",
        )
        orig = sdir / "0.orig"
        self.assertEqual(orig.read_text(encoding="utf-8"), initial_text)
        self.assertEqual(refresh_calls, [bundle_file, bundle_file])
        mock_copy.assert_called_once_with(["pbcopy"], bundle_file)
        self.assertIn("p(rompt)", tty_out)
        self.assertIn("(edited)", tty_out)
        self.assertNotEqual(self.mod.stats_line(bundle_file), initial_stats)
        self.assertEqual(tty_out.count("╭─ START SESSION "), 3)

    def test_start_session_prompt_edits_existing_section(self):
        sdir = self.tmp / "s1"
        sdir.mkdir(parents=True, exist_ok=True)
        bundle_file = sdir / "0"
        head = "Session: s1\nNext-Block: s1/1\n\n===== Rules =====\nsome rule\n"
        initial_text = head + "\n===== Prompt =====\nOriginal ask\n"
        cases = (
            ("replace", "follow-up question\n", head + "\n===== Prompt =====\nfollow-up question\n"),
            ("unchanged", "Original ask\n\n", initial_text),
            ("remove", " \n\n", head),
        )
        for name, saved, expected in cases:
            with self.subTest(case=name):
                bundle_file.write_text(initial_text, encoding="utf-8")
                (sdir / "0.orig").unlink(missing_ok=True)
                seen: list[str] = []
                _, _, refresh_calls = self._offer_clipboard_prompt(
                    bundle_file, "p\n\n", [saved], "START SESSION",
                    extra_lines=[f"Bundle: {bundle_file}"], seen=seen,
                )
                self.assertEqual(seen, ["Original ask\n"])
                self.assertEqual(bundle_file.read_text(encoding="utf-8"), expected)
                changed = expected != initial_text
                self.assertEqual((sdir / "0.orig").exists(), changed)
                self.assertEqual(refresh_calls, [bundle_file] if changed else [])

    def test_start_session_empty_prompt_save_leaves_files_untouched(self):
        sdir = self.tmp / "s1"
        sdir.mkdir(parents=True, exist_ok=True)
        bundle_file = sdir / "0"
        initial_text = "Session: s1\nNext-Block: s1/1\n\nShort context\n"
        bundle_file.write_text(initial_text, encoding="utf-8")
        for blank in ("", "  \n\n\t\n"):
            with self.subTest(blank=blank):
                tty_out, mock_copy, refresh_calls = self._offer_clipboard_prompt(
                    bundle_file, "p\n\n", [blank], "START SESSION", extra_lines=[f"Bundle: {bundle_file}"]
                )
                self.assertEqual(bundle_file.read_text(encoding="utf-8"), initial_text)
                self.assertFalse((sdir / "0.orig").exists())
                self.assertEqual(refresh_calls, [])
                self.assertNotIn("(edited)", tty_out)
                mock_copy.assert_called_once_with(["pbcopy"], bundle_file)

    def test_nested_cmd_start_rejected_inside_running_block(self):
        # Initialize parent session s1 and create active step directory s1/1
        self._assert_ok(self._run(["--start", "--session", "s1"], input="Task: F79\n\nparent body\n"))
        parent_sdir = self.tmp / "s1"
        parent_step_dir = parent_sdir / "1"
        parent_step_dir.mkdir(parents=True, exist_ok=True)

        nested_env = {
            **os.environ,
            "IN_RUN_BLOCK": "1",
            "RUN_BLOCK_PARENT_SESSION": "s1",
            "RUN_BLOCK_PARENT_STEP": "1",
        }
        for argv in ([], ["--start", "--session", "s2"]):
            with self.subTest(argv=argv):
                r_child = self._run(
                    argv,
                    input="Task: F80\nTitle: Child task\n\nchild prompt body\n",
                    env=nested_env,
                )
                self.assertEqual(r_child.returncode, 2, msg=r_child.stderr)
                self.assertIn("cannot start a new session from inside a running block", r_child.stderr)
                self.assertEqual(r_child.stdout, "")

        self.assertFalse((self.tmp / "s2").exists())
        self.assertEqual(self.mod.pop_deferred_cards(parent_step_dir), [])
        self.assertFalse(hasattr(self.mod, "record_parent_child_session"))
        for key in ("parent_session", "parent_step", "spawned_sessions"):
            self.assertNotIn(key, self.mod._SESSION_STATE_KEYS)

    def test_scoped_session_section_placement_and_sandbox_header_mutation(self):
        nonce = "f106bnd"
        stdin_text = (
            "Bundle-Protocol: 1\n"
            f"Bundle-Boundary: {nonce}\n"
            "Role: work\nTask: F106\n\n"
            f'<!-- bundle:{nonce}:part {{"kind":"cmd","name":"git status -sb","scope":"user","rc":0}} -->\n'
            "===== " + chr(36) + " git status -sb =====\n## main\n"
            f"<!-- bundle:{nonce}:end -->\n"
            f'<!-- bundle:{nonce}:part {{"kind":"file","name":"POLICY.md","scope":"system"}} -->\n'
            "===== File: POLICY.md =====\nSystem policy\n"
            f"<!-- bundle:{nonce}:end -->\n"
            f'<!-- bundle:{nonce}:part {{"kind":"file","name":"AGENTS.md","chain":[".context.bundle"],"scope":"user"}} -->\n'
            "===== File: AGENTS.md =====\nExplicit user scope overrides filename\n"
            f"<!-- bundle:{nonce}:end -->\n"
            f'<!-- bundle:{nonce}:part {{"kind":"prompt","name":"Prompt","scope":"user"}} -->\n'
            "===== Prompt =====\nShip F106\n"
            f"<!-- bundle:{nonce}:end -->\n"
        )
        sdir = self.tmp / "s_scoped"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.mod.cmd_start(["--session", "s_scoped"], stdin_text=stdin_text), 0)
        b0 = (sdir / "0").read_text(encoding="utf-8")
        b0_raw = (sdir / "0.raw").read_text(encoding="utf-8")
        self.assertTrue(b0.startswith("===== Rules =====\n"))
        self.assertTrue(b0_raw.startswith("===== Rules =====\n"))
        self.assertLess(b0.index("POLICY.md"), b0.index("===== Session ====="))
        cmd_hdr = "===== " + chr(36) + " git status -sb ====="
        self.assertLess(b0.index("===== Session ====="), b0.index(cmd_hdr))
        self.assertLess(b0.index("===== Session ====="), b0.index("Explicit user scope"))
        self.assertLess(b0_raw.index("POLICY.md"), b0_raw.index("===== Session ====="))
        self.assertLess(b0_raw.index("===== Session ====="), b0_raw.index(cmd_hdr))
        plan = self.mod.load_session_bundle_plan(sdir)
        assert plan is not None
        self.assertEqual(
            [(p["kind"], p.get("name"), p["scope"]) for p in plan["parts"]],
            [
                ("rule", "vitalio/run-block:run", "system"),
                ("file", "POLICY.md", "system"),
                ("header", "Session", "user"),
                ("cmd", "git status -sb", "user"),
                ("file", "AGENTS.md", "user"),
                ("prompt", "Prompt", "user"),
            ],
        )
        self.mod.set_session_bundle_header(sdir, "Sandbox", self.mod.format_sandbox_header("nonet"))
        self.assertEqual(self.mod.get_sandbox_mode(sdir), "nonet")
        b0_sb = (sdir / "0").read_text(encoding="utf-8")
        self.assertLess(b0_sb.index("===== Session ====="), b0_sb.index("Sandbox: nonet"))
        self.assertLess(b0_sb.index("Sandbox: nonet"), b0_sb.index("Date:"))
        plan_sb = self.mod.load_session_bundle_plan(sdir)
        assert plan_sb is not None
        _, prompt_chunk = self.mod.extract_bundle_part(plan_sb, b0_sb, 6)
        self.assertEqual(prompt_chunk, "===== Prompt =====\nShip F106\n")

    def test_session_section_decoys_in_system_or_legacy_user_do_not_hijack_headers(self):
        proj = self.tmp / "decoy_proj"
        proj.mkdir()
        fake_dir = self.tmp / "fake_decoy_dir"
        fake_dir.mkdir()
        nonce = "decoy106"
        decoy_partial = "===== Session =====\nRole: decoy\nSandbox: off\n"
        decoy_full = (
            "===== Session =====\n"
            "Session: s1\n"
            "Next-Block: s1/1\n"
            f"Workdir: {fake_dir}\n"
            "Date: 2026-01-01 00:00 UTC\n"
        )
        stdin_text = (
            "Bundle-Protocol: 1\n"
            f"Bundle-Boundary: {nonce}\n"
            f"Bundle-Workdir: {proj}\n"
            "Role: work\nTask: F106\n\n"
            f'<!-- bundle:{nonce}:part {{"kind":"file","name":"docs/FORMAT.md","scope":"system"}} -->\n'
            "===== File: docs/FORMAT.md =====\n"
            + decoy_partial
            + "\n"
            + decoy_full
            + f"<!-- bundle:{nonce}:end -->\n"
            f'<!-- bundle:{nonce}:part {{"kind":"prompt","name":"Prompt","scope":"user"}} -->\n'
            "===== Prompt =====\nImplement task.\n"
            f"<!-- bundle:{nonce}:end -->\n"
        )
        sdir = self.tmp / "s1"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(
                self.mod.cmd_start(["--session", "s1", "--sandbox", "strict"], stdin_text=stdin_text),
                0,
            )
        self.assertEqual(self.mod.get_sandbox_mode(sdir), "strict")
        self.assertEqual(self.mod.get_work_dir(sdir).resolve(), proj.resolve())
        plan = self.mod.load_session_bundle_plan(sdir)
        assert plan is not None
        for part in plan["parts"]:
            self.assertIsInstance(part.get("line_start"), int)
            self.assertIsInstance(part.get("line_end"), int)
        b0 = (sdir / "0").read_text(encoding="utf-8")
        _, sys_doc = self.mod.extract_bundle_part(plan, b0, 2)
        self.assertIn(decoy_full.strip(), sys_doc)
        split = self.mod.split_bundle_scope_for_transport(sdir, "api_tool")
        self.assertIn("docs/FORMAT.md", split["system"])
        self.assertIn(decoy_full.strip(), split["system"])

        self.mod.set_session_bundle_header(sdir, "Sandbox", self.mod.format_sandbox_header("nonet"))
        self.assertEqual(self.mod.get_sandbox_mode(sdir), "nonet")
        b0_after = (sdir / "0").read_text(encoding="utf-8")
        b0_raw_after = (sdir / "0.raw").read_text(encoding="utf-8")
        self.assertEqual(b0_after.count(decoy_full.strip()), 1)
        self.assertEqual(b0_raw_after.count(decoy_full.strip()), 1)
        self.assertEqual(b0_after.count("Sandbox: nonet"), 1)
        self.assertGreater(b0_after.index("Sandbox: nonet"), b0_after.index(decoy_full.strip()))

        # Legacy top-of-file session header wins over a decoy ===== Session ===== inside [user] body
        leg_dir = self.tmp / "s_leg_decoy"
        leg_dir.mkdir()
        leg_text = (
            "Session: s_leg_decoy\n"
            "Next-Block: s_leg_decoy/1\n"
            f"Workdir: {proj}\n"
            f"Sandbox: {self.mod.format_sandbox_header('strict')}\n"
            "Date: 2026-11-20 12:00 UTC\n\n"
            "===== File: example.md =====\n"
            "===== Session =====\n"
            "Session: s_leg_decoy\n"
            "Next-Block: s_leg_decoy/1\n"
            f"Workdir: {fake_dir}\n"
            "Date: 2020-01-01 00:00 UTC\n"
        )
        (leg_dir / "0").write_text(leg_text, encoding="utf-8")
        self.assertEqual(self.mod.get_sandbox_mode(leg_dir), "strict")
        self.assertEqual(self.mod.get_work_dir(leg_dir).resolve(), proj.resolve())
        self.mod.set_session_bundle_header(leg_dir, "Sandbox", self.mod.format_sandbox_header("nonet"))
        leg_updated = (leg_dir / "0").read_text(encoding="utf-8")
        self.assertTrue(leg_updated.startswith("Session: s_leg_decoy\nNext-Block: s_leg_decoy/1\n"))
        self.assertLess(leg_updated.index("Sandbox: nonet"), leg_updated.index("===== File: example.md ====="))
        self.assertIn(f"Workdir: {fake_dir}\nDate: 2020-01-01 00:00 UTC\n", leg_updated)

    def test_prompt_note_with_blank_runs_keeps_raw_and_part_ranges_synced(self):
        nonce = "pnote106"
        cmd_hdr = "===== " + chr(36) + " git status -sb ====="
        stdin_text = (
            "Bundle-Protocol: 1\n"
            f"Bundle-Boundary: {nonce}\n"
            "Role: work\n\n"
            f'<!-- bundle:{nonce}:part {{"kind":"file","name":"POLICY.md","scope":"system"}} -->\n'
            "===== File: POLICY.md =====\nSystem policy\n"
            f"<!-- bundle:{nonce}:end -->\n"
            f'<!-- bundle:{nonce}:part {{"kind":"cmd","name":"git status -sb","scope":"user"}} -->\n'
            f"{cmd_hdr}\n## main\n"
            f"<!-- bundle:{nonce}:end -->\n"
            f'<!-- bundle:{nonce}:part {{"kind":"file","name":"NOTES.md","scope":"user"}} -->\n'
            "===== File: NOTES.md =====\nIntermediate user file\n"
            f"<!-- bundle:{nonce}:end -->\n"
            f'<!-- bundle:{nonce}:part {{"kind":"prompt","name":"Prompt","scope":"user"}} -->\n'
            "===== Prompt =====\nInitial prompt\n"
            f"<!-- bundle:{nonce}:end -->\n"
        )
        sdir = self.tmp / "s_pnote"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.mod.cmd_start(["--session", "s_pnote"], stdin_text=stdin_text), 0)
        b0_path = sdir / "0"
        raw_path = sdir / "0.raw"
        seen: list[str] = []

        def stub_editor(p, _r, _w):
            seen.append(p.read_text(encoding="utf-8"))
            p.write_text("First paragraph\n\n\n\nSecond paragraph", encoding="utf-8")

        with unittest.mock.patch.object(self.mod, "open_script_in_editor", side_effect=stub_editor):
            self.assertTrue(self.mod.edit_bundle_prompt(b0_path, io.StringIO(), io.StringIO()))
        self.mod.refresh_bundle_meta(b0_path)
        self.assertEqual(seen, ["Initial prompt\n"])
        self.assertEqual(b0_path.with_name("0.orig").read_text(encoding="utf-8").count("Initial prompt"), 1)
        self.assertTrue(raw_path.is_file())
        self.assertNotIn("\n\n\n", b0_path.read_text(encoding="utf-8"))

        for sb_mode, expected_sb in (("strict", "strict"), ("off", "off")):
            with self.subTest(sb_mode=sb_mode):
                self.mod.set_session_bundle_header(
                    sdir,
                    "Sandbox",
                    self.mod.format_sandbox_header(sb_mode) if sb_mode != "off" else "off",
                )
                self.assertEqual(self.mod.get_sandbox_mode(sdir), expected_sb)
                self.assertTrue(raw_path.is_file())
                b0_txt = b0_path.read_text(encoding="utf-8")
                plan = self.mod.load_session_bundle_plan(sdir)
                assert plan is not None
                self.assertEqual(plan["protocol"], "boundary")
                by_name = {p.get("name"): p for p in plan["parts"]}
                _, cmd_txt = self.mod.extract_bundle_part(plan, b0_txt, by_name["git status -sb"]["index"])
                _, file_txt = self.mod.extract_bundle_part(plan, b0_txt, by_name["NOTES.md"]["index"])
                _, prm_txt = self.mod.extract_bundle_part(plan, b0_txt, by_name["Prompt"]["index"])
                self.assertEqual(cmd_txt, f"{cmd_hdr}\n## main\n")
                self.assertEqual(file_txt, "===== File: NOTES.md =====\nIntermediate user file\n")
                self.assertEqual(prm_txt, "===== Prompt =====\nFirst paragraph\n\nSecond paragraph\n")

        with unittest.mock.patch.object(
            self.mod, "open_script_in_editor", side_effect=lambda p, _r, _w: p.write_text("\n", encoding="utf-8")
        ):
            self.assertTrue(self.mod.edit_bundle_prompt(b0_path, io.StringIO(), io.StringIO()))
        self.mod.refresh_bundle_meta(b0_path)
        plan = self.mod.load_session_bundle_plan(sdir)
        assert plan is not None
        self.assertEqual([p.get("name") for p in plan["parts"]].count("Prompt"), 0)
        self.assertIn("NOTES.md", [p.get("name") for p in plan["parts"]])
        for path in (b0_path, raw_path):
            with self.subTest(path=path.name):
                text = path.read_text(encoding="utf-8")
                self.assertEqual((text.count("First paragraph"), text.count("Intermediate user file")), (0, 1))

    def test_sandbox_header_reports_mount_count(self):
        fmt = self.mod.format_sandbox_header
        self.assertEqual(fmt("strict"), "strict (rw: Workdir, /tmp; secrets: hidden; net: on)")
        self.assertEqual(fmt("nonet", 1), "nonet (rw: Workdir, +1 mount, /tmp; secrets: hidden; net: off)")
        self.assertEqual(fmt("strict", 2), "strict (rw: Workdir, +2 mounts, /tmp; secrets: hidden; net: on)")
        self.assertEqual(fmt("off", 3), "off")


class TestBundleHooksAndPostRunFiltering(RunBlockTestCase):
    def test_pre_and_post_run_headers_persist_in_meta_and_stay_hidden_from_bundle_0(self):
        sdir = self.tmp / "s1"
        stdin_text = (
            "Bundle-Pre-Run: export BUILD=APP\n"
            "Bundle-Post-Run: sed 's/SECRET_TOKEN/REDACTED/g'\n"
            "Role: work\n\n"
            "===== Prompt =====\n"
            "Deploy with SECRET_TOKEN\n"
        )
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.mod.cmd_start(["--session", "s1"], stdin_text=stdin_text), 0)
        b0 = (sdir / "0").read_text(encoding="utf-8")
        self.assertEqual(b0.count("Bundle-Pre-Run"), 0)
        self.assertEqual(b0.count("Bundle-Post-Run"), 0)
        self.assertEqual(b0.count("SECRET_TOKEN"), 0)
        self.assertEqual(b0.count("Deploy with REDACTED"), 1)
        self.assertEqual(self.mod.get_session_pre_run(sdir), "export BUILD=APP")
        self.assertEqual(self.mod.get_session_post_run(sdir), "sed 's/SECRET_TOKEN/REDACTED/g'")
        self.assertIsNone(self.mod.get_session_pre_run(headers=[("Bundle-Pre-Run", "   ")]))
        self.assertIsNone(self.mod.get_session_post_run(headers=[]))

    def test_format_start_bundle_post_run_redacts_secrets_and_updates_plan_and_warnings(self):
        nonce = "postrun_bnd"
        secret_val = "sk-proj-1234567890abcdefghijklmnop"
        stdin_text = (
            f"Bundle-Boundary: {nonce}\n"
            f"Bundle-Post-Run: sed 's/{secret_val}/REDACTED/g' | grep -v DROP_LINE\n"
            "Role: work\n\n"
            f'<!-- bundle:{nonce}:part {{"kind": "file", "name": ".env"}} -->\n'
            "===== File: .env =====\n"
            "KEEP_VAR=hello\n"
            "DROP_LINE=gone\n"
            f"OPENAI_API_KEY={secret_val}\n"
            f"<!-- bundle:{nonce}:end -->\n"
            f'<!-- bundle:{nonce}:part {{"kind": "prompt", "name": "Prompt"}} -->\n'
            "===== Prompt =====\n"
            f"Check key {secret_val}\n"
            f"<!-- bundle:{nonce}:end -->\n"
        )
        res = self.mod.format_start_bundle("s1", stdin_body=stdin_text, work_dir=self.tmp)
        full = str(res["full"])
        raw_full = str(res["raw_full"])
        plan = res["bundle_plan"]
        self.assertEqual(full.count(secret_val), 0)
        self.assertEqual(raw_full.count(secret_val), 0)
        self.assertEqual(full.count("DROP_LINE"), 0)
        self.assertEqual(full.count("OPENAI_API_KEY=REDACTED"), 1)
        self.assertEqual(full.count("Check key REDACTED"), 1)
        warn_codes = [w["code"] for w in plan["warnings"]]
        self.assertNotIn("secret_detected", warn_codes)
        by_name = {p.get("name"): p for p in plan["parts"]}
        _, env_part = self.mod.extract_bundle_part(plan, full, by_name[".env"]["index"])
        self.assertEqual(env_part, "===== File: .env =====\nKEEP_VAR=hello\nOPENAI_API_KEY=REDACTED\n")
        self.assertEqual(res["total_lines"], len(full.splitlines()))
        self.assertEqual(res["total_chars"], len(full))

    def test_format_start_bundle_post_run_fails_closed_on_nonzero_exit(self):
        secret_val = "TOP_SECRET_BUNDLE_VALUE"
        stdin_text = (
            "Bundle-Boundary: bnd_fail\n"
            "Bundle-Post-Run: echo 'redactor crashed' >&2; exit 4\n\n"
            '<!-- bundle:bnd_fail:part {"kind": "prompt", "name": "Prompt"} -->\n'
            f"===== Prompt =====\n{secret_val}\n"
            "<!-- bundle:bnd_fail:end -->\n"
        )
        res = self.mod.format_start_bundle("s1", stdin_body=stdin_text, work_dir=self.tmp)
        full = str(res["full"])
        raw_full = str(res["raw_full"])
        self.assertEqual(full.count(secret_val), 0)
        self.assertEqual(raw_full.count(secret_val), 0)
        self.assertIn(
            "[s1/0] POST-RUN ERROR (exit 4): output suppressed by Bundle-Post-Run (redactor crashed)",
            full,
        )


if __name__ == "__main__":
    unittest.main()
