"""Offline unit tests for src/inspect_cmd.py."""

import contextlib
import io
import json
import os
import select
import re
import tarfile
import unittest
import unittest.mock

try:
    from tests.helpers import SCRIPT, RunBlockTestCase
except ImportError:
    from helpers import SCRIPT, RunBlockTestCase  # type: ignore[no-redef]


class TestInspectCmd(RunBlockTestCase):
    def test_done_stats_card_and_list_badge(self):
        self._assert_ok(
            self._run(
                ["--start", "--session", "s1"],
                input="Role: work\nTask: F94\nTitle: Clean end session card\n\nprompt\n",
            )
        )
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.mod.cmd_normal("s1/1", "echo one\n"), 0)
            self.assertNotEqual(self.mod.cmd_normal("s1/2", "exit 3\n"), 0)
        meta_path = self.tmp / "s1" / "meta.json"
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        self.assertEqual(
            (meta["stats"]["steps"], meta["stats"]["ok"], meta["stats"]["failed"]), (2, 1, 1)
        )
        self.assertNotIn("completed", meta)
        meta["stats"]["started_at"] = "2026-11-23T19:00:00Z"
        meta["stats"]["duration_ms"] = 80000
        meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")

        with unittest.mock.patch.object(self.mod, "_utc_now_iso", return_value="2026-11-23T19:25:01Z"):
            buf_done = io.StringIO()
            with contextlib.redirect_stdout(buf_done):
                self.assertEqual(self.mod.cmd_done("s1", note="wrap up"), 0)
        done_out = buf_done.getvalue()
        self.assertIn("╭─ END SESSION ", done_out)
        self.assertRegex(done_out, r"Step:\s+s1/0")
        self.assertRegex(done_out, r"Workdir:\s+")
        self.assertRegex(done_out, r"Role:\s+work")
        self.assertRegex(done_out, r"Task:\s+F94")
        self.assertRegex(done_out, r"Title:\s+Clean end session card")
        self.assertNotIn("\n│\n", done_out)
        self.assertRegex(done_out, r"Steps:\s+2 \(1 ok, 1 failed\)")
        self.assertNotIn("Results:", done_out)
        self.assertNotIn("--fix", done_out)
        self.assertRegex(done_out, r"Duration:\s+25m 1s \(1m 20s exec\)")
        self.assertRegex(done_out, r"Started:\s+2026-11-23T19:00:00Z")
        self.assertRegex(done_out, r"Completed:\s+2026-11-23T19:25:01Z")
        self.assertLess(done_out.index("Started:"), done_out.index("Completed:"))
        self.assertLess(done_out.index("Completed:"), done_out.index("Note:"))
        self.assertRegex(done_out, r"Note:\s+wrap up")
        self.assertFalse((self.tmp / "s1").exists())
        self.assertTrue((self.tmp / "archive" / "s1.tar.gz").is_file())
        meta = self.mod.read_session_meta(self.tmp / "s1")
        self.assertIs(meta["completed"], True)
        self.assertEqual(meta["completed_note"], "wrap up")

        # Direct unit checks for _session_stats_lines modifiers and duration fallback
        stats_lines_mod = self.mod._session_stats_lines({
            "completed_at": "2026-11-23T19:00:00Z",
            "completed_note": "all good",
            "stats": {
                "steps": 21,
                "ok": 11,
                "failed": 10,
                "fix": 2,
                "renumbered": 0,
                "duration_ms": 15000,
                "started_at": "2026-11-23T19:00:00Z",
            },
        })
        self.assertEqual(
            stats_lines_mod,
            [
                "Steps: 21 (11 ok, 10 failed · 2 fix)",
                "Duration: 15.0s",
                "Started: 2026-11-23T19:00:00Z",
                "Completed: 2026-11-23T19:00:00Z",
                "Note: all good",
            ],
        )
        stats_lines_ok = self.mod._session_stats_lines({
            "stats": {"steps": 15, "ok": 15, "failed": 0, "fix": 0, "renumbered": 0, "duration_ms": 500},
        })
        self.assertEqual(stats_lines_ok, ["Steps: 15 (15 ok)", "Duration: 500ms"])

        r_list = self._run([str(SCRIPT), "--list"])
        self._assert_ok(r_list)
        self.assertRegex(r_list.stdout, r"s1 .*last: s1/2 .*\[DONE\] \[ARCHIVED\]")
        r_blocks = self._run([str(SCRIPT), "--list", "s1"])
        self._assert_ok(r_blocks)
        self.assertIn("archived) [DONE]:", r_blocks.stdout)
        self.assertFalse((self.tmp / "s1").exists(), msg="--list must not unpack archived sessions")
        r_again = self._run([str(SCRIPT), "--done", "s1"])
        self._assert_ok(r_again)
        self.assertIn("already marked as completed", r_again.stdout)
        self.assertFalse((self.tmp / "s1").exists())

        self._assert_ok(
            self._run(
                ["--start", "--session", "s2"],
                input="Role: work\nTask: F94\n\nprompt2\n",
            )
        )
        r_latest = self._run([str(SCRIPT), "--done", "-y", "-m", "headless note"])
        self._assert_ok(r_latest)
        self.assertIn("[s2] END SESSION\n", r_latest.stdout)
        self.assertNotRegex(r_latest.stdout, r"(?m)^Session:")
        self.assertNotIn("\n\n", r_latest.stdout)
        self.assertRegex(r_latest.stdout, r"Workdir:\s+")
        self.assertRegex(r_latest.stdout, r"Role:\s+work")
        self.assertRegex(r_latest.stdout, r"Task:\s+F94")
        self.assertRegex(r_latest.stdout, r"Steps:\s+0")
        self.assertRegex(r_latest.stdout, r"Note:\s+headless note")

    def test_cancelled_session_refuses_steps_and_is_listed(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.mod.cmd_normal("s1/1", "echo one\n"), 0)
        sdir = self.tmp / "s1"
        self.assertFalse(self.mod.is_session_cancelled(sdir))
        self.mod.mark_session_cancelled(sdir)
        self.assertTrue(self.mod.is_session_cancelled(sdir))
        self.assertEqual(self.mod.get_session_state(sdir), "cancelled")
        fix_code = "old = 'echo one'\nnew = 'echo fixed'\nassert text.count(old) == 1\ntext = text.replace(old, new, 1)\n"
        cases = (
            ("run", lambda: self.mod.cmd_normal("s1/2", "echo two\n", auto_yes=True), "2"),
            ("fix", lambda: self.mod.cmd_fix("s1/1", fix_code, auto_yes=True), "1_1"),
            ("retry", lambda: self.mod.cmd_retry("s1/1", auto_yes=True), None),
        )
        for kind, call, absent in cases:
            with self.subTest(kind=kind):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = call()
                self.assertEqual(rc, 2, msg=buf.getvalue())
                self.assertIn("is cancelled", re.sub(r"[│\s]+", " ", buf.getvalue()))
                self.assertNotIn("SESSION COMPLETED", buf.getvalue())
                if absent is not None:
                    self.assertFalse(self.mod._step_dir(sdir, absent).exists())
        r_list = self._run([str(SCRIPT), "--list"])
        self._assert_ok(r_list)
        self.assertRegex(r_list.stdout, r"s1 .*\[CANCELLED\]")
        self.assertNotIn("next:", r_list.stdout)
        r_clean = self._run([str(SCRIPT), "--clean", "--yes", "s1"])
        self._assert_ok(r_clean)
        self.assertFalse(sdir.exists())

    def test_completed_session_blocks_runs_until_reopened(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.mod.cmd_normal("s1/1", "echo one\n"), 0)
            self.assertEqual(self.mod.cmd_done("s1"), 0)
        sdir = self.tmp / "s1"
        fix_code = "old = 'echo one'\nnew = 'echo fixed'\nassert text.count(old) == 1\ntext = text.replace(old, new, 1)\n"
        cases = (
            ("run", lambda: self.mod.cmd_normal("s1/2", "echo two\n"), "2"),
            ("fix", lambda: self.mod.cmd_fix("s1/1", fix_code), "1_1"),
            ("retry", lambda: self.mod.cmd_retry("s1/1"), None),
        )
        for kind, call, absent in cases:
            with self.subTest(kind=kind):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = call()
                self.assertEqual(rc, 2, msg=buf.getvalue())
                self.assertIn("marked as completed", re.sub(r"[│\s]+", " ", buf.getvalue()))
                self.assertTrue(self.mod.is_session_completed(sdir))
                if absent is not None:
                    self.assertFalse(self.mod._step_dir(sdir, absent).exists())

        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.mod.cmd_normal("s1/2", "echo two\n", auto_yes=True), 0)
        self.assertFalse(self.mod.is_session_completed(sdir))
        meta = self.mod.read_session_meta(sdir)
        self.assertEqual(meta["stats"]["steps"], 2)
        self.assertNotIn("completed_at", meta["stats"])

        with contextlib.redirect_stdout(io.StringIO()):
            self.mod.cmd_done("s1")
        os.environ["RUN_BLOCK_HEADLESS"] = "1"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.mod.cmd_retry("s1/2"), 0)
        self.assertFalse(self.mod.is_session_completed(sdir))

    def test_completed_session_interactive_confirmation(self):
        class _Tty(io.StringIO):
            def isatty(self):
                return True

        self._assert_ok(
            self._run(
                ["--start", "--session", "s1"],
                input="Role: work\nTask: F94\nTitle: Guard completed session\n\nprompt\n",
            )
        )
        with contextlib.redirect_stdout(io.StringIO()):
            self.mod.cmd_normal("s1/1", "echo one\n")
            self.mod.cmd_done("s1", note="done for today")
        sdir = self.tmp / "s1"
        with unittest.mock.patch.object(self.mod, "prompt_yes_no_box", return_value=False) as box, \
                unittest.mock.patch.object(self.mod, "offer_clipboard_copy"), \
                contextlib.redirect_stdout(_Tty()):
            rc = self.mod.cmd_normal("s1/2", "echo two\n")
        self.assertEqual(rc, 130)
        box.assert_called_once()
        args, kwargs = box.call_args
        self.assertEqual(args[0], "SESSION COMPLETED")
        self.assertEqual(args[2], "Reopen session s1?")
        self.assertFalse(kwargs["default_yes"])
        box_lines = args[1]
        self.assertIn("", box_lines)
        sep_idx = box_lines.index("")
        hdr_part = "\n".join(box_lines[:sep_idx])
        body_part = "\n".join(box_lines[sep_idx + 1 :])
        self.assertRegex(hdr_part, r"Step:\s+s1/2")
        self.assertRegex(hdr_part, r"Workdir:\s+")
        self.assertRegex(hdr_part, r"Role:\s+work")
        self.assertRegex(hdr_part, r"Task:\s+F94")
        self.assertRegex(hdr_part, r"Title:\s+Guard completed session")
        self.assertRegex(body_part, r"Completed:\s+")
        self.assertRegex(body_part, r"Note:\s+done for today")
        self.assertTrue(self.mod.is_session_completed(sdir))
        self.assertFalse(self.mod._step_dir(sdir, "2").exists())

        class _KeepOpen(io.StringIO):
            def close(self) -> None:
                pass

        tty_w = _KeepOpen()
        with unittest.mock.patch.object(self.mod, "open_tty", return_value=(tty_w, io.StringIO("n\n"))), \
                unittest.mock.patch.object(self.mod, "offer_clipboard_copy"), \
                contextlib.redirect_stdout(_Tty()):
            self.assertEqual(self.mod.cmd_normal("s1/2", "echo two\n"), 130)
        rendered = self.mod.ANSI_RE.sub("", tty_w.getvalue())
        self.assertEqual(rendered.count("-> Reopen session s1? [y/N/i(nfo)]:"), 1)
        self.assertEqual(rendered.count("-> ->"), 0)

        with unittest.mock.patch.object(self.mod, "prompt_yes_no_box", return_value=True), \
                unittest.mock.patch.object(self.mod, "run_script", return_value=0) as run, \
                contextlib.redirect_stdout(_Tty()):
            rc = self.mod.cmd_normal("s1/2", "echo two\n")
        self.assertEqual(rc, 0)
        run.assert_called_once()
        self.assertFalse(self.mod.is_session_completed(sdir))

    def test_list_show_and_retry(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.mod.cmd_normal("s1/1", "echo first_step\n")
        r_list = self._run([str(SCRIPT), "--list"], capture_output=True, text=True, check=False)
        self.assertEqual(r_list.returncode, 0)
        self.assertIn("s1/1", r_list.stdout)
        self.assertRegex(r_list.stdout, r"ok \([^)\n]+\)")

        r_show = self._run([str(SCRIPT), "--show", "s1/1"], capture_output=True, text=True, check=False)
        self.assertEqual(r_show.returncode, 0)
        self.assertIn("echo first_step", r_show.stdout)

        r_retry = self._run([str(SCRIPT), "--retry", "s1/1"], capture_output=True, text=True, check=False)
        self.assertEqual(r_retry.returncode, 0)
        self.assertIn("first_step", r_retry.stdout)

    def test_session_lifecycle_state_and_step_outcome_meta(self):
        sdir = self.tmp / "s7"
        self.assertEqual(self.mod.get_session_state(sdir), "empty")
        with contextlib.redirect_stdout(io.StringIO()):
            self.mod.start_session("s7")
        self.assertEqual(self.mod.get_session_state(sdir), "bundle-only")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.mod.cmd_normal("s7/1", "echo one\n"), 0)
            self.assertNotEqual(self.mod.cmd_normal("s7/2", "exit 3\n"), 0)
            rc_syn = self.mod.cmd_normal("s7/3", "if then\n")
        self.assertNotEqual(rc_syn, 0)
        self.assertEqual(self.mod.get_session_state(sdir), "active")
        expected = (("1", "ok", 0), ("2", "failed", 3), ("3", "syntax-error", rc_syn))
        for stem, outcome, rc in expected:
            with self.subTest(step=stem):
                meta = self.mod.read_step_meta(sdir / stem)
                self.assertEqual(meta.get("outcome"), outcome)
                self.assertEqual(meta.get("exit_code"), rc)
        self.assertRegex(self.mod._step_status(sdir, "1"), r"^ok \(\S+\)$")
        self.assertRegex(self.mod._step_status(sdir, "2"), r"^exit 3 \(\S+\)$")
        self.assertEqual(self.mod._step_status(sdir, "3"), f"syntax-error (exit {rc_syn})")
        self.mod.set_session_completed(sdir)
        self.assertEqual(self.mod.get_session_state(sdir), "done")

    def test_list_open_session_next_hint_and_not_run_rows(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.mod.cmd_normal("s1/1", "echo one\n"), 0)
        r_list = self._run([str(SCRIPT), "--list"])
        self._assert_ok(r_list)
        self.assertRegex(r_list.stdout, r"s1 .*last: s1/1 \(ok \([^)\n]+\)\)\s+next: s1/2")
        self.assertNotIn("[DONE]", r_list.stdout)
        r_blocks = self._run([str(SCRIPT), "--list", "s1"])
        self._assert_ok(r_blocks)
        self.assertIn("next: s1/2", r_blocks.stdout)
        step_fix = self.tmp / "s1" / "1_1"
        step_fix.mkdir()
        self.mod.write_step_meta(
            step_fix, duration_ms=0, exit_code=2, outcome="not-run",
            reason="STOP --fix: guard", fix_target="s1/1",
        )
        r_fix = self._run([str(SCRIPT), "--list", "s1"])
        self._assert_ok(r_fix)
        self.assertRegex(r_fix.stdout, r"s1/1_1\s+not-run\s+Reason: STOP --fix: guard; --fix s1/1")

    def test_list_filter_and_session_context_columns(self):
        for name, task in (("s1", "F20"), ("s2", "F21")):
            self._assert_ok(
                self._run(["--start", "--session", name], input=f"Role: work\nTask: {task}\n\nbody\n")
            )
        r_all = self._run(["--list"])
        self._assert_ok(r_all)
        self.assertRegex(r_all.stdout, r"Workdir: .*  Role: work  Task: F20")
        self.assertRegex(r_all.stdout, r"\d{4}-\d\d-\d\d \d\d:\d\d UTC")
        r_task = self._run(["--list", "--filter", "f21"])
        self._assert_ok(r_task)
        self.assertIn("Task: F21", r_task.stdout)
        self.assertNotIn("Task: F20", r_task.stdout)
        workdir = self.mod.parse_bundle_headers(self.tmp / "s1").get("workdir", "")
        self.assertTrue(workdir)
        r_wd = self._run(["--list", "--filter", workdir])
        self._assert_ok(r_wd)
        self.assertIn("Task: F20", r_wd.stdout)
        r_none = self._run(["--list", "--filter", "no-such-text"])
        self._assert_ok(r_none)
        self.assertIn("No sessions matching 'no-such-text'", r_none.stdout)
        for argv in (["--list", "--filter"], ["--list", "s1", "--filter", "x"], ["--list", "s1", "s2"]):
            with self.subTest(argv=argv):
                self.assertNotEqual(self._run(argv).returncode, 0)

    def test_info_show_session_forms_and_retry_session(self):
        self._assert_ok(
            self._run(["--start", "--session", "s1"], input="Role: work\nTask: F20\n\nbody\n")
        )
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.mod.cmd_normal("s1/1", "echo first_step\n"), 0)
            self.assertEqual(self.mod.cmd_normal("s1/2", "echo second_step\n"), 0)
        r_show = self._run(["--show", "s1"])
        self._assert_ok(r_show)
        for needle in (
            "Session: s1", f"Path: {self.tmp / 's1'}", "State: active", "Next: s1/3",
            "Task: F20", "Role: work", "s1/0", "s1/1", "s1/2",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, r_show.stdout)

        r_script = self._run(["--show", "s1/2", "--script"])
        self._assert_ok(r_script)
        self.assertIn("echo second_step", r_script.stdout)
        self.assertNotIn("=== [", r_script.stdout)
        r_out = self._run(["--show", "s1/2", "--out"])
        self._assert_ok(r_out)
        self.assertIn("second_step", r_out.stdout)
        self.assertIn("[s1/2] END", r_out.stdout)
        self.assertNotIn("=== [s1/2] Script", r_out.stdout)
        r_sess_out = self._run(["--show", "s1", "--out"])
        self._assert_ok(r_sess_out)
        self.assertIn("second_step", r_sess_out.stdout)
        for argv in (["--show", "s1/0", "--script"], ["--show", "s1/2", "--script", "--out"],
                     ["--show", "s1/2", "--out", "--part", "1"], ["--show", "s1", "s2"]):
            with self.subTest(argv=argv):
                self.assertNotEqual(self._run(argv).returncode, 0)

        r_retry = self._run(["--retry", "s1"])
        self._assert_ok(r_retry)
        self.assertIn("second_step", r_retry.stdout)
        self.assertNotIn("first_step", r_retry.stdout)
        self.assertNotEqual(self._run(["--retry", "no-such-session"]).returncode, 0)


    def test_show_bundle_scope_system_and_user(self):
        nonce = "shw142"
        _, bash_rule = self.mod.get_embedded_block_rule()
        _, api_rule = self.mod.get_embedded_api_rule()
        bundle_s1 = (
            "Bundle-Protocol: 1\n"
            f"Bundle-Boundary: {nonce}\n"
            "Role: work\nTask: F142\n\n"
            "===== Rules =====\n"
            f'<!-- bundle:{nonce}:part {{"kind":"rule","id":"pkg:first","chain":["pkg"],"scope":"system"}} -->\n'
            "- Scope rule.\n"
            f"<!-- bundle:{nonce}:end -->\n\n"
            f'<!-- bundle:{nonce}:part {{"kind":"file","name":"AGENTS.md","chain":[".context.bundle"],"scope":"system"}} -->\n'
            "===== File: AGENTS.md =====\nScope agents.\n"
            f"<!-- bundle:{nonce}:end -->\n\n"
            f'<!-- bundle:{nonce}:part {{"kind":"prompt","name":"Prompt","scope":"user"}} -->\n'
            "===== Prompt =====\nScope prompt s1.\n"
            f"<!-- bundle:{nonce}:end -->\n"
        )
        r_start1 = self._run(["--start", "--session", "s1"], input=bundle_s1)
        self._assert_ok(r_start1)
        self.assertIn("START SESSION", r_start1.stdout)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.mod.cmd_normal("s1/1", "echo step_one\n"), 0)

        expected = self.mod.split_bundle_by_scope(self.tmp / "s1")
        for ref_args in (["--show", "s1"], ["--show", "s1/0"]):
            with self.subTest(ref_args=ref_args):
                r_sys = self._run([*ref_args, "--system"])
                self._assert_ok(r_sys)
                self.assertEqual(r_sys.stderr, "")
                self.assertEqual(r_sys.stdout, str(expected["system"]) + "\n")
                self.assertIn(bash_rule, r_sys.stdout)
                self.assertNotIn(api_rule, r_sys.stdout)
                self.assertNotIn("=== [", r_sys.stdout)
                self.assertNotIn("Session: s1", r_sys.stdout)

                r_usr = self._run([*ref_args, "--user"])
                self._assert_ok(r_usr)
                self.assertEqual(r_usr.stderr, "")
                self.assertEqual(r_usr.stdout, str(expected["user"]) + "\n")
                self.assertNotIn("=== [", r_usr.stdout)
                self.assertIn("===== Session =====", r_usr.stdout)
                self.assertIn("Scope prompt s1.", r_usr.stdout)

        for ref_args in (["--show", "s1"], ["--show", "s1/0"]):
            with self.subTest(transport_ref=ref_args):
                r_api = self._run([*ref_args, "--system", "--transport", "api_tool"])
                self._assert_ok(r_api)
                self.assertEqual(r_api.stderr, "")
                self.assertEqual(r_api.stdout.count(api_rule), 1)
                self.assertNotIn(bash_rule, r_api.stdout)
                self.assertIn("Scope agents.", r_api.stdout)
                self.assertNotIn("Scope prompt s1.", r_api.stdout)
        for argv in (
            ["--show", "s1", "--user", "--transport", "api_tool"],
            ["--show", "s1", "--transport", "api_tool"],
            ["--show", "s1", "--system", "--transport", "bogus"],
            ["--show", "s1", "--system", "--transport"],
        ):
            with self.subTest(argv=argv):
                r_bad = self._run(argv)
                self.assertNotEqual(r_bad.returncode, 0)
                self.assertIn("usage:", r_bad.stderr)
                self.assertEqual(r_bad.stdout, "")

        # Default to latest session <session>/0 when ref is omitted
        bundle_s2 = bundle_s1.replace("Scope prompt s1.", "Scope prompt s2.")
        self._assert_ok(self._run(["--start", "--session", "s2"], input=bundle_s2))
        os.utime(self.tmp / "s1", (1_700_000_000, 1_700_000_000))
        os.utime(self.tmp / "s2", (1_800_000_000, 1_800_000_000))
        r_latest_sys = self._run(["--show", "--system"])
        r_latest_usr = self._run(["--show", "--user"])
        self._assert_ok(r_latest_sys)
        self._assert_ok(r_latest_usr)
        self.assertIn("Scope agents.", r_latest_sys.stdout)
        self.assertIn("Scope prompt s2.", r_latest_usr.stdout)
        self.assertNotIn("Scope prompt s1.", r_latest_usr.stdout)

        # Archived session is transparently restored for --system and --user
        self._assert_ok(self._run(["--clean", "s2", "--yes"]))
        self.assertFalse((self.tmp / "s2").exists())
        r_arch_api = self._run(["--show", "s2", "--system", "--transport", "api_tool"])
        self._assert_ok(r_arch_api)
        self.assertEqual(r_arch_api.stdout.count(api_rule), 1)
        self.assertNotIn(bash_rule, r_arch_api.stdout)
        self._assert_ok(self._run(["--clean", "s2", "--yes"]))
        r_arch_usr = self._run(["--show", "s2", "--user"])
        self._assert_ok(r_arch_usr)
        self.assertEqual(r_arch_usr.stderr, "")
        self.assertIn("Scope prompt s2.", r_arch_usr.stdout)
        self.assertTrue((self.tmp / "s2").is_dir())

        self._assert_ok(self._run(["--clean", "s2", "--yes"]))
        self.assertFalse((self.tmp / "s2").exists())
        r_arch_latest = self._run(["--show", "--system"])
        self._assert_ok(r_arch_latest)
        self.assertIn("Scope agents.", r_arch_latest.stdout)

        # Empty scope prints zero bytes to stdout
        s_empty = self.tmp / "s3"
        s_empty.mkdir()
        (s_empty / "0").write_text("===== Prompt =====\nOnly user payload.\n", encoding="utf-8")
        self.mod.write_session_meta(
            s_empty,
            [],
            bundle_plan={
                "parts": [
                    {"index": 1, "kind": "prompt", "name": "Prompt", "scope": "user", "line_start": 1, "line_end": 2}
                ],
                "warnings": [],
            },
        )
        r_empty_sys = self._run(["--show", "s3", "--system"])
        self._assert_ok(r_empty_sys)
        self.assertEqual(r_empty_sys.stdout, "")
        self.assertEqual(r_empty_sys.stderr, "")

        # Missing bundle file rejects with non-zero status
        s_nobundle = self.tmp / "s4"
        s_nobundle.mkdir()
        self.assertNotEqual(self._run(["--show", "s4", "--system"]).returncode, 0)

        # Non-zero step rejection and mutually exclusive flag errors
        for argv in (
            ["--show", "s1/1", "--system"],
            ["--show", "s1/1", "--user"],
            ["--show", "no-such", "--system"],
            ["--show", "s1", "--system", "--user"],
            ["--show", "s1", "--system", "--part", "1"],
            ["--show", "s1", "--user", "--part", "1"],
            ["--show", "s1", "--system", "--script"],
            ["--show", "s1", "--user", "--out"],
            ["--show", "s1", "s2", "--system"],
        ):
            with self.subTest(argv=argv):
                self.assertNotEqual(self._run(argv).returncode, 0)

    def test_archive_preserves_artifacts_and_transparently_restores_on_access(self):
        self._assert_ok(
            self._run(
                ["--start", "--session", "s1"],
                input="Role: work\nTask: F99\nTitle: Archive roundtrip\n\nbody\n",
            )
        )
        fence = chr(96) * 3
        reply_payload = (
            "Checking workspace.\n\n"
            + fence + "bash\n"
            "run s1/1 <<'RUN_BLOCK'\n"
            "echo archive_step_one\n"
            "RUN_BLOCK\n"
            + fence + "\n"
        )
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.mod.cmd_run_reply("s1", reply_payload, auto_yes=True), 0)
        sdir = self.tmp / "s1"
        (sdir / "1" / "prompt.md").write_text("follow-up note\n", encoding="utf-8")
        orig_reply_raw = (sdir / "1" / "reply.raw").read_text(encoding="utf-8")
        self.assertIn("archive_step_one", orig_reply_raw)

        # Default --clean packs s1 (including reply.raw) into archive/s1.tar.gz
        r_clean = self._run(["--clean", "s1", "--yes"])
        self._assert_ok(r_clean)
        self.assertIn("Archived 1 session(s)", r_clean.stdout)
        arch_file = self.tmp / "archive" / "s1.tar.gz"
        self.assertFalse(sdir.exists())
        self.assertTrue(arch_file.is_file())
        with tarfile.open(arch_file, "r:gz") as tf:
            names = set(tf.getnames())
        for member_name in ("s1/0", "s1/meta.json", "s1/1/block.sh", "s1/1/out", "s1/1/reply.raw", "s1/1/prompt.md"):
            with self.subTest(member=member_name):
                self.assertIn(member_name, names)

        # --list and --list --archive surface s1 without unpacking it
        r_list = self._run(["--list"])
        self._assert_ok(r_list)
        self.assertRegex(r_list.stdout, r"s1 .*next: s1/2 \[ARCHIVED\]")
        self.assertIn("1 session(s), 1 archived", r_list.stdout)
        r_arch = self._run(["--list", "--archive", "--filter", "F99"])
        self._assert_ok(r_arch)
        self.assertIn("Archived sessions in", r_arch.stdout)
        self.assertIn("Task: F99", r_arch.stdout)
        self.assertFalse(sdir.exists())

        # 1. Transparent restoration via run --show <session>
        r_show = self._run(["--show", "s1"])
        self._assert_ok(r_show)
        self.assertIn("Session: s1", r_show.stdout)
        self.assertIn("Task: F99", r_show.stdout)
        self.assertTrue(sdir.is_dir())
        self.assertFalse(arch_file.exists())
        self.assertEqual((sdir / "1" / "reply.raw").read_text(encoding="utf-8"), orig_reply_raw)

        # 2. Re-archive and transparently restore via run -i <session>
        self._assert_ok(self._run(["--clean", "--all", "--yes"]))
        self.assertFalse(sdir.exists())
        tty_in = io.StringIO()
        tty_in.isatty = lambda: True  # type: ignore[method-assign]
        tty_out = io.StringIO()
        tty_out.isatty = lambda: True  # type: ignore[method-assign]
        with unittest.mock.patch.object(self.mod.sys, "stdin", tty_in), \
             unittest.mock.patch.object(self.mod.sys, "stdout", tty_out), \
             unittest.mock.patch.object(self.mod, "open_tty", return_value=(io.StringIO(), io.StringIO())), \
             unittest.mock.patch.object(self.mod, "_show_info_fullscreen", return_value={"action": "back"}) as mock_fs, \
             unittest.mock.patch.object(self.mod, "offer_clipboard_copy"):
            self.assertEqual(self.mod.cmd_info_view("s1"), 0)
        mock_fs.assert_called_once()
        self.assertTrue(sdir.is_dir())
        self.assertFalse(arch_file.exists())
        self.assertEqual((sdir / "1" / "reply.raw").read_text(encoding="utf-8"), orig_reply_raw)

        # 3. Re-archive and transparently restore via run --retry <session>
        self._assert_ok(self._run(["--clean", "s1", "--yes"]))
        self.assertFalse(sdir.exists())
        r_retry = self._run(["--retry", "-y", "s1"])
        self._assert_ok(r_retry)
        self.assertIn("archive_step_one", r_retry.stdout)
        self.assertTrue(sdir.is_dir())
        self.assertEqual((sdir / "1" / "reply.raw").read_text(encoding="utf-8"), orig_reply_raw)

    def test_auto_archive_toggle_and_fullscreen_tui_completion(self):
        # 1. RUN_BLOCK_AUTO_ARCHIVE=0 keeps completed sessions unpacked
        os.environ["RUN_BLOCK_AUTO_ARCHIVE"] = "0"
        self._assert_ok(self._run(["--start", "--session", "s1"], input="Task: F100\n\nprompt\n"))
        self._assert_ok(self._run(["--done", "-y", "s1"]))
        self.assertTrue((self.tmp / "s1").is_dir())
        self.assertFalse((self.tmp / "archive" / "s1.tar.gz").exists())

        # 2. Default auto_archive=true archives upon run -r [<session>] DONE and fullscreen TUI completion
        os.environ.pop("RUN_BLOCK_AUTO_ARCHIVE", None)
        self._assert_ok(self._run(["--start", "--session", "s2"], input="Task: F101\n\nprompt\n"))
        r_rep = self._run(["-r", "-y", "s2"], input="All verified.\n\n[s2] DONE: ship it\n")
        self._assert_ok(r_rep)
        self.assertFalse((self.tmp / "s2").exists())
        self.assertTrue((self.tmp / "archive" / "s2.tar.gz").is_file())

        # 3. Fullscreen TUI completion via cmd_info_view archives on exit after rendering END SESSION
        s3 = self.mod.start_session("s3")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.mod.cmd_normal("s3/1", "echo tui_step\n"), 0)
        tty_in = io.StringIO()
        tty_in.isatty = lambda: True  # type: ignore[method-assign]
        tty_out = io.StringIO()
        tty_out.isatty = lambda: True  # type: ignore[method-assign]

        def complete_inside_tui(**_kwargs):
            self.mod.set_session_completed(s3, note="tui done", report="Completed from fullscreen TUI.")
            done_d = s3 / "2"
            done_d.mkdir()
            (done_d / "plan.md").write_text("Completed from fullscreen TUI.\n", encoding="utf-8")
            (done_d / "reply.raw").write_text("Completed from fullscreen TUI.\n\n[s3] DONE: tui done\n", encoding="utf-8")
            return {"action": "back"}

        with unittest.mock.patch.object(self.mod.sys, "stdin", tty_in), \
             unittest.mock.patch.object(self.mod.sys, "stdout", tty_out), \
             unittest.mock.patch.object(self.mod, "open_tty", return_value=(io.StringIO(), io.StringIO())), \
             unittest.mock.patch.object(self.mod, "_show_info_fullscreen", side_effect=complete_inside_tui):
            self.assertEqual(self.mod.cmd_info_view("s3"), 0)
        self.assertIn("END SESSION", tty_out.getvalue())
        self.assertIn("Completed from fullscreen TUI.", tty_out.getvalue())
        self.assertFalse(s3.exists())
        s3_arch = self.tmp / "archive" / "s3.tar.gz"
        self.assertTrue(s3_arch.is_file())
        with tarfile.open(s3_arch, "r:gz") as tf:
            self.assertIn("s3/2/reply.raw", set(tf.getnames()))

        # Re-opening already-completed archived s3 in run -i unpacks it for inspection without re-archiving on exit
        tty_out2 = io.StringIO()
        tty_out2.isatty = lambda: True  # type: ignore[method-assign]
        with unittest.mock.patch.object(self.mod.sys, "stdin", tty_in), \
             unittest.mock.patch.object(self.mod.sys, "stdout", tty_out2), \
             unittest.mock.patch.object(self.mod, "open_tty", return_value=(io.StringIO(), io.StringIO())), \
             unittest.mock.patch.object(self.mod, "_show_info_fullscreen", return_value={"action": "back"}):
            self.assertEqual(self.mod.cmd_info_view("s3"), 0)
        self.assertTrue(s3.is_dir())
        self.assertFalse(s3_arch.exists())

        # 4. Fullscreen TUI completion entered via i(nfo) from inline END STEP card also auto-archives on exit
        s4 = self.mod.start_session("s4")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.mod.cmd_normal("s4/1", "echo inline_to_tui\n"), 0)

        class _KeepOpen(io.StringIO):
            def close(self) -> None:
                pass

        def complete_s4_in_tui(**_kwargs):
            self.mod.set_session_completed(s4, note="card done", report="Finished via END STEP i(nfo).")
            return {"action": "back"}

        tty_w = _KeepOpen()
        tty_out3 = io.StringIO()
        tty_out3.isatty = lambda: True  # type: ignore[method-assign]
        with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
             unittest.mock.patch.object(self.mod, "clipboard_mode", return_value="prompt"), \
             unittest.mock.patch.object(self.mod, "clipboard_command", return_value=(["cat"], "cat")), \
             unittest.mock.patch.object(self.mod, "open_tty", return_value=(tty_w, io.StringIO("i\n"))), \
             unittest.mock.patch.object(self.mod, "_show_info_fullscreen", side_effect=complete_s4_in_tui), \
             unittest.mock.patch.object(self.mod.sys, "stdout", tty_out3):
            self.mod.offer_clipboard_copy("s4/1", s4 / "1" / "out", rc=0, title_kind="END STEP", sdir=s4)
        self.assertIn("END SESSION", tty_out3.getvalue())
        self.assertFalse(s4.exists())
        self.assertTrue((self.tmp / "archive" / "s4.tar.gz").is_file())

    def test_restore_rejects_unsafe_archive_members(self):
        adir = self.tmp / "archive"
        adir.mkdir(parents=True, exist_ok=True)
        escape_target = self.tmp / "escaped.txt"
        cases = (
            ("s_trav", "../escaped.txt", tarfile.REGTYPE, b"owned\n"),
            ("s_other", "other_sess/0", tarfile.REGTYPE, b"wrong root\n"),
            ("s_link", "s_link/sym", tarfile.SYMTYPE, b""),
        )
        for sess_name, member_name, mtype, data in cases:
            with self.subTest(case=sess_name):
                ap = adir / f"{sess_name}.tar.gz"
                with tarfile.open(ap, "w:gz") as tf:
                    ti = tarfile.TarInfo(name=member_name)
                    ti.type = mtype
                    if mtype == tarfile.SYMTYPE:
                        ti.linkname = "/etc/passwd"
                        tf.addfile(ti)
                    else:
                        ti.size = len(data)
                        tf.addfile(ti, io.BytesIO(data))
                r_bad = self._run(["--show", sess_name])
                self.assertNotEqual(r_bad.returncode, 0)
                self.assertIn("failed to restore archived session", r_bad.stderr)
                self.assertFalse((self.tmp / sess_name).exists())
                self.assertFalse(escape_target.exists())

        # Interrupted extraction cleans up .restore-<session>-* staging directories via finally
        s_int = self.mod.start_session("s_int")
        (s_int / "1").mkdir()
        (s_int / "1" / "block.sh").write_text("echo ok\n", encoding="utf-8")
        arch_int = self.mod.archive_session(s_int)
        self.assertTrue(arch_int.is_file())
        with unittest.mock.patch.object(self.mod.shutil, "copyfileobj", side_effect=KeyboardInterrupt("abort")):
            with self.assertRaises(KeyboardInterrupt):
                self.mod.restore_archived_session(self.tmp, "s_int")
        self.assertEqual([p.name for p in self.tmp.iterdir() if p.name.startswith(".restore-")], [])
        self.assertFalse((self.tmp / "s_int").exists())
        self.assertTrue(arch_int.is_file())

    def test_start_step_fullscreen_skip_and_execute_done_completion(self):
        class _KeepOpen(io.StringIO):
            def close(self) -> None:
                pass

        # 1. START STEP -> i(nfo) -> Copy prompt only -> Paste [<session>] DONE -> q -> y
        s5 = self.mod.start_session("s5")
        step5 = s5 / "1"
        step5.mkdir()
        marker = self.tmp / "skipped_must_not_run.marker"
        script5 = step5 / "block.sh"
        script5.write_text(f"touch {marker}\necho ran_skipped\n", encoding="utf-8")
        (step5 / self.mod.STEP_PROMPT_FILE).write_text("skip this block and finish\n", encoding="utf-8")

        tty_w5 = _KeepOpen()
        out5 = io.StringIO()
        out5.isatty = lambda: True  # type: ignore[method-assign]
        keys5 = iter(["right", "enter", "enter", "quit", "enter"])
        done5 = "Skipped block and verified state.\n\n[s5] DONE: skip complete\n"
        with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
             unittest.mock.patch.object(self.mod, "clipboard_mode", return_value="prompt"), \
             unittest.mock.patch.object(self.mod, "clipboard_command", return_value=(["cat"], "cat")), \
             unittest.mock.patch.object(self.mod, "copy_step_result", return_value="✓ Copied prompt."), \
             unittest.mock.patch.object(self.mod, "clipboard_read_command", return_value=["cat"]), \
             unittest.mock.patch.object(self.mod, "read_clipboard_text", return_value=done5), \
             unittest.mock.patch.object(self.mod, "open_tty", return_value=(tty_w5, io.StringIO("i\n"))), \
             unittest.mock.patch.object(self.mod, "_read_pager_key", side_effect=lambda *_a, **_k: next(keys5)), \
             unittest.mock.patch.object(self.mod, "_term_size", return_value=(100, 40)), \
             unittest.mock.patch.object(self.mod, "_supports_utf8", return_value=True), \
             unittest.mock.patch.object(self.mod.sys, "stdout", out5):
            rc5 = self.mod.run_script("s5/1", script5, step5 / "out")
        self.assertEqual(rc5, self.mod.STEP_SKIP_EXIT_CODE)
        self.assertFalse(marker.exists())
        self.assertIn("✗ Skipped s5/1; copied the prompt only.", tty_w5.getvalue())
        self.assertIn("END SESSION", out5.getvalue())
        self.assertIn("Skipped block and verified state.", out5.getvalue())
        self.assertFalse(s5.exists())
        arch5 = self.tmp / "archive" / "s5.tar.gz"
        self.assertTrue(arch5.is_file())
        with tarfile.open(arch5, "r:gz") as tf:
            names5 = set(tf.getnames())
            f_out5 = tf.extractfile("s5/1/out")
            assert f_out5 is not None
            out5_txt = f_out5.read().decode("utf-8")
        self.assertTrue({"s5/1/out", "s5/1/prompt.md", "s5/2/plan.md", "s5/2/reply.raw"}.issubset(names5))
        self.assertIn("NOT RUN: skipped by user", out5_txt)

        # 2. START STEP -> i(nfo) -> Execute script -> Paste [<session>] DONE -> q -> y
        s6 = self.mod.start_session("s6")
        step6 = s6 / "1"
        step6.mkdir()
        script6 = step6 / "block.sh"
        script6.write_text("echo executed_in_place_ok\n", encoding="utf-8")

        tty_w6 = _KeepOpen()
        out6 = io.StringIO()
        out6.isatty = lambda: True  # type: ignore[method-assign]
        keys6 = iter(["enter", "paste", "quit", "enter"])
        done6 = "In-place execution verified.\n\n[s6] DONE: exec complete\n"

        def pump_or_key(*_args, **kwargs):
            wake_fd = kwargs.get("wake_fd")
            if wake_fd is not None:
                select.select([wake_fd], [], [], 2.0)
                return "wake"
            return next(keys6)

        with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
             unittest.mock.patch.object(self.mod, "clipboard_mode", return_value="prompt"), \
             unittest.mock.patch.object(self.mod, "clipboard_command", return_value=(["cat"], "cat")), \
             unittest.mock.patch.object(self.mod, "clipboard_read_command", return_value=["cat"]), \
             unittest.mock.patch.object(self.mod, "read_clipboard_text", return_value=done6), \
             unittest.mock.patch.object(self.mod, "open_tty", return_value=(tty_w6, io.StringIO("i\n"))), \
             unittest.mock.patch.object(self.mod, "_read_pager_key", side_effect=pump_or_key), \
             unittest.mock.patch.object(self.mod, "_term_size", return_value=(100, 40)), \
             unittest.mock.patch.object(self.mod, "_supports_utf8", return_value=True), \
             unittest.mock.patch.object(self.mod.sys, "stdout", out6):
            rc6 = self.mod.run_script("s6/1", script6, step6 / "out")
        self.assertEqual(rc6, 0)
        self.assertIn("✓ Executed s6/1 in place (exit 0).", tty_w6.getvalue())
        self.assertNotIn("exit None", tty_w6.getvalue())
        self.assertIn("END SESSION", out6.getvalue())
        self.assertIn("In-place execution verified.", out6.getvalue())
        self.assertFalse(s6.exists())
        arch6 = self.tmp / "archive" / "s6.tar.gz"
        self.assertTrue(arch6.is_file())
        with tarfile.open(arch6, "r:gz") as tf:
            names6 = set(tf.getnames())
            f_out6 = tf.extractfile("s6/1/out")
            assert f_out6 is not None
            out6_txt = f_out6.read().decode("utf-8")
        self.assertTrue({"s6/1/out", "s6/2/plan.md", "s6/2/reply.raw"}.issubset(names6))
        self.assertIn("executed_in_place_ok", out6_txt)

        # 3. Already-completed session entering run_script does not re-render END SESSION or auto-archive
        s7 = self.mod.start_session("s7")
        self.mod.set_session_completed(s7, note="prior completion")
        step7 = s7 / "1"
        step7.mkdir()
        script7 = step7 / "block.sh"
        script7.write_text("echo already_done\n", encoding="utf-8")
        (step7 / self.mod.STEP_PROMPT_FILE).write_text("skip without new DONE\n", encoding="utf-8")
        tty_w7 = _KeepOpen()
        out7 = io.StringIO()
        out7.isatty = lambda: True  # type: ignore[method-assign]
        keys7 = iter(["right", "enter", "quit", "enter"])
        with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
             unittest.mock.patch.object(self.mod, "clipboard_mode", return_value="prompt"), \
             unittest.mock.patch.object(self.mod, "clipboard_command", return_value=(["cat"], "cat")), \
             unittest.mock.patch.object(self.mod, "copy_step_result", return_value="✓ Copied."), \
             unittest.mock.patch.object(self.mod, "offer_clipboard_copy") as mock_offer7, \
             unittest.mock.patch.object(self.mod, "open_tty", return_value=(tty_w7, io.StringIO("i\n"))), \
             unittest.mock.patch.object(self.mod, "_read_pager_key", side_effect=lambda *_a, **_k: next(keys7)), \
             unittest.mock.patch.object(self.mod, "_term_size", return_value=(100, 40)), \
             unittest.mock.patch.object(self.mod, "_supports_utf8", return_value=True), \
             unittest.mock.patch.object(self.mod.sys, "stdout", out7):
            rc7 = self.mod.run_script("s7/1", script7, step7 / "out")
        self.assertEqual(rc7, self.mod.STEP_SKIP_EXIT_CODE)
        self.assertNotIn("END SESSION", out7.getvalue())
        self.assertTrue(s7.is_dir())
        self.assertFalse((self.tmp / "archive" / "s7.tar.gz").exists())
        mock_offer7.assert_called_once()


if __name__ == "__main__":
    unittest.main()
