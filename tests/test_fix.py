"""Offline unit tests for src/fix.py."""

import contextlib
import io
import os
import shutil
import tempfile
import unittest
import unittest.mock
from pathlib import Path

try:
    from tests.helpers import RunBlockTestCase
except ImportError:
    from helpers import RunBlockTestCase  # type: ignore[no-redef]


class TestFix(RunBlockTestCase):
    def test_failed_execution_and_chained_fixes(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = self.mod.cmd_normal("s1/1", "echo bad_cmd\nexit 3\n")
            self.assertEqual(rc, 3)
            # 1st failed fix on s1/1: rich AssertionError diagnostics in s1/1_1.txt
            bad_fix = "old_3 = 'missing'\nassert text.count(old_3) == 2\n"
            self.assertEqual(self.mod.cmd_fix("s1/1", bad_fix), 2)
            # 2nd fix targets s1/1_1 (which was NOT RUN and had no script): falls back to 1.sh,
            # allocates s1/1_2 without overwriting s1/1_1.txt, and fails with exit 4 (reaching limit=2)
            fix1 = "text = text.replace('exit 3', 'exit 4')\n"
            self.assertEqual(self.mod.cmd_fix("s1/1_1", fix1), 4)
            # Repeating --fix s1/1 hits the duplicate slot guard for s1/1_1 without allocating s1/1_3
            self.assertEqual(self.mod.cmd_fix("s1/1", fix1), 2)
            self.assertFalse((self.tmp / "s1/1_3").exists())
            self.assertIn(
                "NOT RUN: step already exists",
                (self.tmp / "s1/1_1/error").read_text(encoding="utf-8"),
            )
            # 3rd chained fix on s1/1_2 is rejected by the max-attempts loop guard in s1/1_3
            self.assertEqual(self.mod.cmd_fix("s1/1_2", fix1), 2)

            # On s1/2: test explicit chained fix (--fix s1/2_1 -> s1/2_2)
            self.assertEqual(self.mod.cmd_normal("s1/2", "echo bad2\nexit 3\n"), 3)
            self.assertEqual(self.mod.cmd_fix("s1/2", fix1), 4)
            fix2 = "assert text.count('exit 4') == 1\ntext = text.replace('exit 4', 'echo fixed_ok')\n"
            self.assertEqual(self.mod.cmd_fix("s1/2_1", fix2), 0)

        out_f1 = (self.tmp / "s1/1_1/out").read_text(encoding="utf-8")
        self.assertIn("at line 2: assert text.count(old_3) == 2 (actual: 0 == 2)", out_f1)
        out_f2 = (self.tmp / "s1/1_2/out").read_text(encoding="utf-8")
        self.assertIn("STOP --fix", out_f2)
        self.assertIn("s1/2", out_f2)
        out_f3 = (self.tmp / "s1/1_3/out").read_text(encoding="utf-8")
        self.assertIn("NOT RUN: STOP --fix", out_f3)
        self.assertIn("emit a fresh s1/2 block instead", out_f3)
        self.assertTrue((self.tmp / "s1/2_2/fix.py").is_file())
        self.assertTrue((self.tmp / "s1/2_2/block.sh").is_file())
        out_s2_f2 = (self.tmp / "s1/2_2/out").read_text(encoding="utf-8")
        self.assertIn("patched 2_1/block.sh -> 2_2/block.sh", out_s2_f2)
        self.assertIn("fixed_ok", out_s2_f2)

    def test_fix_anchor_diagnostic_hints(self):
        cases = [
            ("s1", "echo alpha\necho beta\n", "old = 'echo bata\\n'\nassert text.count(old) == 1\n",
             "Hint: closest match at line 2 (similarity"),
            ("s2", "echo a\necho b\n", "old = 'echo a\\n\\n'\nassert text.count(old) == 1\n",
             "Hint: anchor matches once without its trailing newline"),
            ("s3", "echo a\necho a\n", "old = 'echo a'\nassert text.count(old) == 1\n",
             "matches 2 times"),
            ("s4", "echo a\necho b\n", "text.replace('echo a', 'echo c')\n",
             "result of text.replace(...) is discarded"),
            ("s5", "echo a\necho b\n", "old = 'zzzzzzzzzzzz'\nassert text.count(old) == 1\n",
             "emit a fresh s5/2 block instead of --fix"),
            ("s6", "echo alpha\necho beta\n", "old = 'echo bata'\nassert old in text\n",
             "Hint: closest match at line 2 (similarity"),
            ("s7", "echo alpha\necho beta\n", "text = re.sub('echo bata', 'echo gamma', text)\n",
             "Hint: closest match at line 2 (similarity"),
        ]
        for session, script, fix, expected in cases:
            with self.subTest(session=session):
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(self.mod.cmd_normal(f"{session}/1", script, auto_yes=True), 0)
                    self.assertEqual(self.mod.cmd_fix(f"{session}/1", fix, auto_yes=True), 2)
                out = (self.tmp / session / "1_1" / "out").read_text(encoding="utf-8")
                self.assertIn(expected, out)

    def test_fix_payload_shell_script_and_syntax_context(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.mod.cmd_normal("s1/1", "echo a\n", auto_yes=True), 0)
            self.assertEqual(self.mod.cmd_fix("s1/1", "git status -sb\necho hi\n", auto_yes=True), 2)
            self.assertEqual(self.mod.cmd_normal("s2/1", "echo a\n", auto_yes=True), 0)
            self.assertEqual(self.mod.cmd_fix("s2/1", "old = 'abc\nassert text.count(old) == 1\n", auto_yes=True), 2)
        out_shell = (self.tmp / "s1" / "1_1" / "out").read_text(encoding="utf-8")
        self.assertIn("looks like a shell script", out_shell)
        self.assertIn("fresh s1/2 block", out_shell)
        out_syn = (self.tmp / "s2" / "1_1" / "out").read_text(encoding="utf-8")
        self.assertIn("Context (line 1):", out_syn)
        self.assertIn(">   1 | old = 'abc", out_syn)
        self.assertIn("Hint: the RUN_FIX heredoc passes text literally", out_syn)

        py39_eol = SyntaxError("EOL while scanning string literal", ("<unknown>", 1, 12, "old = 'abc\n"))
        with unittest.mock.patch.object(self.mod.ast, "parse", side_effect=py39_eol):
            eol_ctx = self.mod._fix_syntax_context("old = 'abc\nassert text.count(old) == 1\n")
        self.assertTrue(any("Hint: the RUN_FIX heredoc passes text literally" in ln for ln in eol_ctx))

        # Shell commands that happen to be valid Python AST expressions (ls -la, cd /tmp, pwd, git)
        # and next_seq_ref when later steps already exist in session
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.mod.cmd_normal("s1/2", "echo step2\n", auto_yes=True), 0)
            for idx_cmd, sh_cmd in enumerate(("ls -la\n", "cd /tmp\n", "pwd\n", "git\n"), start=1):
                sess_sh = f"sh{idx_cmd}"
                self.assertEqual(self.mod.cmd_normal(f"{sess_sh}/1", "echo base\n", auto_yes=True), 0)
                self.assertEqual(self.mod.cmd_normal(f"{sess_sh}/2", "echo second\n", auto_yes=True), 0)
                self.assertEqual(self.mod.cmd_fix(f"{sess_sh}/1", sh_cmd, auto_yes=True), 2)
                sh_out = (self.tmp / sess_sh / "1_1" / "out").read_text(encoding="utf-8")
                self.assertIn("looks like a shell script", sh_out, sh_cmd)
                self.assertIn(f"fresh {sess_sh}/3 block", sh_out, sh_cmd)

    def test_fix_interactive_anchor_repair(self):
        class _Tty(io.StringIO):
            def isatty(self):
                return True

        class _KeepOpenStringIO(io.StringIO):
            def close(self) -> None:
                pass

        # 1. read_clipboard_key supports r(epair) only when allow_repair=True (both line and raw TTY modes)
        self.assertEqual(self.mod.read_clipboard_key(io.StringIO("r\n"), allow_repair=True), "repair")
        self.assertEqual(self.mod.read_clipboard_key(io.StringIO("repair\n"), allow_repair=True), "repair")
        self.assertEqual(self.mod.read_clipboard_key(io.StringIO("r\n"), allow_repair=False), "copy")
        if self.mod.HAS_PTY and self.mod.termios is not None and self.mod.tty is not None:
            class _FakeRawTty:
                def fileno(self) -> int:
                    return 42

            raw_seq = iter([b"r", b"n"])
            with unittest.mock.patch.object(self.mod, "flush_tty_input"), \
                 unittest.mock.patch.object(self.mod.termios, "tcgetattr", return_value=[]), \
                 unittest.mock.patch.object(self.mod.termios, "tcsetattr"), \
                 unittest.mock.patch.object(self.mod.tty, "setraw"), \
                 unittest.mock.patch.object(self.mod.os, "read", side_effect=lambda _fd, _n: next(raw_seq)):
                self.assertEqual(self.mod.read_clipboard_key(_FakeRawTty(), allow_repair=False), "skip")
            with unittest.mock.patch.object(self.mod, "flush_tty_input"), \
                 unittest.mock.patch.object(self.mod.termios, "tcgetattr", return_value=[]), \
                 unittest.mock.patch.object(self.mod.termios, "tcsetattr"), \
                 unittest.mock.patch.object(self.mod.tty, "setraw"), \
                 unittest.mock.patch.object(self.mod.os, "read", return_value=b"R"):
                self.assertEqual(self.mod.read_clipboard_key(_FakeRawTty(), allow_repair=True), "repair")

        dq3 = '"' * 3
        script = "echo alpha one\necho beta two\n"
        fix = "old = 'echo beta twp\\n'\nnew = 'echo gamma\\n'\nassert text.count(old) == 1\ntext = text.replace(old, new, 1)\n"
        multiline_fix = (
            "old = 'echo alpha one\\necho beta twp\\n'\n"
            "new = 'echo alpha one\\necho gamma\\n'\n"
            "assert text.count(old) == 1\n"
            "text = text.replace(old, new, 1)\n"
        )

        def drive_prompt_fix(session: str, patch_code: str, keys: str, *, run_fn=None):
            tty_w = _KeepOpenStringIO()
            tty_r = io.StringIO(keys)
            out_tty = _Tty()
            copied_paths: list[Path] = []
            artifact_snapshot: dict[str, object] = {}

            def record_copy(_cmd, target_p, *_extra):
                step_d = Path(target_p).parent
                artifact_snapshot["out_exists"] = (step_d / "out").is_file()
                artifact_snapshot["fix_exists"] = (step_d / "fix.py").is_file()
                artifact_snapshot["outcome"] = self.mod.read_step_meta(step_d).get("outcome")
                copied_paths.append(Path(target_p))
                return True

            stack = contextlib.ExitStack()
            stack.enter_context(contextlib.redirect_stdout(out_tty))
            stack.enter_context(unittest.mock.patch.object(self.mod, "clipboard_mode", return_value="prompt"))
            stack.enter_context(
                unittest.mock.patch.object(self.mod, "clipboard_command", side_effect=lambda p: (["pbcopy"], f"pbcopy < {p}"))
            )
            stack.enter_context(unittest.mock.patch.object(self.mod, "open_tty", return_value=(tty_w, tty_r)))
            stack.enter_context(unittest.mock.patch.object(self.mod, "copy_file_to_clipboard", side_effect=record_copy))
            stack.enter_context(
                unittest.mock.patch.object(self.mod, "prompt_yes_no_box", side_effect=AssertionError("prompt_yes_no_box must not run"))
            )
            stack.enter_context(
                unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((100, 28)))
            )
            if run_fn is not None:
                stack.enter_context(unittest.mock.patch.object(self.mod, "run_script", side_effect=run_fn))
            with stack:
                rc_val = self.mod.cmd_fix(f"{session}/1", patch_code)
            return rc_val, tty_w.getvalue(), out_tty.getvalue(), copied_paths, artifact_snapshot

        # 2. Selecting r(epair) cleans up not-run artifacts and re-runs cmd_fix with the repaired anchor
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.mod.cmd_normal("s1/1", script, auto_yes=True), 0)
            self.assertEqual(self.mod.cmd_normal("s2/1", script, auto_yes=True), 0)
        seen: list[str] = []

        def fake_run(_label, script_path, *_a, **_kw):
            seen.append(Path(script_path).read_text(encoding="utf-8"))
            return 0

        rc, tty_rep, _, copied_rep, _ = drive_prompt_fix("s1", fix, "r\n", run_fn=fake_run)
        self.assertEqual(rc, 0)
        self.assertEqual(copied_rep, [])
        self.assertEqual(seen, ["echo alpha one\necho gamma\n"])
        self.assertIn("[Y/n] · p(rompt)/e(dit)/r(epair)/i(nfo):", tty_rep)
        self.assertIn("✓ Replaced anchor in s1/1_1; re-running ...", tty_rep)

        # auto_yes=True (-y) never offers interactive fuzzy repair
        with contextlib.redirect_stdout(io.StringIO()), \
                unittest.mock.patch.object(self.mod, "offer_clipboard_copy") as mock_auto_yes_clip:
            rc2 = self.mod.cmd_fix("s2/1", fix, auto_yes=True)
        self.assertEqual(rc2, 2)
        self.assertEqual(mock_auto_yes_clip.call_count, 1)
        self.assertFalse(mock_auto_yes_clip.call_args.kwargs.get("allow_repair"))

        # Double quotes, triple quotes, direct literal forms, and multiline anchors
        for q_idx, q_fix in enumerate(
            (
                'old = "echo beta twp\\n"\nnew = "echo gamma\\n"\nassert old in text\ntext = text.replace(old, new, 1)\n',
                f"old = {dq3}echo beta twp\n{dq3}\nnew = {dq3}echo gamma\n{dq3}\nassert text.count(old) == 1\ntext = text.replace(old, new, 1)\n",
                'assert "echo beta twp\\n" in text\ntext = text.replace("echo beta twp\\n", "echo gamma\\n", 1)\n',
                multiline_fix,
            ),
            start=3,
        ):
            q_sess = f"s{q_idx}"
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(self.mod.cmd_normal(f"{q_sess}/1", script, auto_yes=True), 0)
            q_seen: list[str] = []

            def fake_q_run(_lbl, sp, *_a, _dest=q_seen, **_kw):
                _dest.append(Path(sp).read_text(encoding="utf-8"))
                return 0

            rc_q, tty_q, _, _, _ = drive_prompt_fix(q_sess, q_fix, "r\n", run_fn=fake_q_run)
            self.assertEqual(rc_q, 0)
            self.assertEqual(q_seen, ["echo alpha one\necho gamma\n"])
            if q_fix == multiline_fix:
                plain_q = [
                    self.mod.ANSI_RE.sub("", seg.rsplit("\r", 1)[-1])
                    for seg in tty_q.splitlines()
                    if seg.strip()
                ]
                for diff_row in (
                    "│ - echo alpha one",
                    "│ - echo beta twp",
                    "│ + echo alpha one",
                    "│ + echo beta two",
                ):
                    self.assertIn(diff_row, plain_q)

        # 3. Default Enter copies <step>/out on the single NOT RUN card while persisting out, fix.py, and meta.json
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.mod.cmd_normal("s_copy/1", script, auto_yes=True), 0)
        rc_cp, tty_cp, out_cp, copied_cp, snap_cp = drive_prompt_fix("s_copy", multiline_fix, "\n")
        self.assertEqual(rc_cp, 2)
        self.assertEqual(out_cp, "")
        self.assertEqual(copied_cp, [self.tmp / "s_copy" / "1_1" / "out"])
        self.assertEqual(
            snap_cp,
            {"out_exists": True, "fix_exists": True, "outcome": "not-run"},
        )
        self.assertEqual(tty_cp.count("╭─ NOT RUN "), 1)

        # 4. Pressing n skips clipboard copy without rendering a second NOT RUN card
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.mod.cmd_normal("s_dec/1", script, auto_yes=True), 0)
        rc_dec, tty_dec, out_dec, copied_dec, _ = drive_prompt_fix("s_dec", fix, "n\n")
        self.assertEqual(rc_dec, 2)
        self.assertEqual(out_dec, "")
        self.assertEqual(copied_dec, [])
        self.assertEqual(tty_dec.count("╭─ NOT RUN "), 1)
        self.assertIn("Skipped clipboard copy.", tty_dec)
        self.assertTrue((self.tmp / "s_dec" / "1_1" / "out").is_file())
        self.assertTrue((self.tmp / "s_dec" / "1_1" / "fix.py").is_file())
        self.assertEqual(self.mod.read_step_meta(self.tmp / "s_dec" / "1_1").get("outcome"), "not-run")

        # 5. clipboard=auto copies <step>/out immediately and exits 2 without applying fuzzy repair
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.mod.cmd_normal("s_auto/1", script, auto_yes=True), 0)
        auto_stdout = io.StringIO()
        with contextlib.redirect_stdout(auto_stdout), \
                unittest.mock.patch.object(self.mod, "clipboard_mode", return_value="auto"), \
                unittest.mock.patch.object(self.mod, "clipboard_command", side_effect=lambda p: (["pbcopy"], f"pbcopy < {p}")), \
                unittest.mock.patch.object(self.mod, "copy_file_to_clipboard", return_value=True) as mock_auto_cp, \
                unittest.mock.patch.object(self.mod, "run_script", side_effect=AssertionError("auto clipboard must not auto-repair")):
            rc_auto = self.mod.cmd_fix("s_auto/1", fix)
        self.assertEqual(rc_auto, 2)
        self.assertEqual(mock_auto_cp.call_count, 1)
        self.assertEqual(mock_auto_cp.call_args.args[1], self.tmp / "s_auto" / "1_1" / "out")
        self.assertIn("╭─ NOT RUN ", auto_stdout.getvalue())
        self.assertIn("✓ Copied ", auto_stdout.getvalue())

    def test_fix_backslash_escape_mismatch_guard_and_raw_string_hint(self):
        class _Tty(io.StringIO):
            def isatty(self):
                return True

        class _KeepOpenStringIO(io.StringIO):
            def close(self) -> None:
                pass

        sq3 = "'" * 3
        fn = self.mod._is_backslash_escape_mismatch
        # True cases: collapsed double backslashes, multiline, mixed slashes and newline, control escape, quote escape
        self.assertTrue(fn(r'sed "s/a\/b/c\/d/"', r'sed "s/a\\/b/c\\/d/"' + "\n"))
        self.assertTrue(
            fn(
                r"url = 'https:\/\/example\.com'" + "\n" + r"path = '\/api\/v1'" + "\n",
                r"url = 'https:\\/\\/example\\.com'" + "\n" + r"path = '\\/api\\/v1'" + "\n",
            )
        )
        self.assertTrue(
            fn(
                r'echo "a\/b" && printf "ok\n"',
                r'echo "a\\/b" && printf "ok\n"' + "\n",
            )
        )
        self.assertTrue(fn("grep '\x08word\x08' notes.txt", r"grep '\bword\b' notes.txt" + "\n"))
        self.assertTrue(fn("echo 'quoted'", r"echo \'quoted\'" + "\n"))

        # False cases: present anchor, plain typo without backslash collapse, equal-backslash line continuation
        self.assertFalse(fn(r'sed "s/a\\/b/c\\/d/"', r'sed "s/a\\/b/c\\/d/"' + "\n"))
        self.assertFalse(fn("echo beta twp\n", "echo alpha one\necho beta two\n"))
        self.assertFalse(fn("echo alpha \\\n  beta twp\n", "echo alpha \\\n  beta two\n"))

        # _propose_anchor_repair suppresses repair on collapsed backslashes and cmd_fix emits raw-string hint
        target_script = r'sed "s/https:\\/\\/old\\.example\\/v1/https:\\/\\/new\\.example\\/v1/"' + "\n"
        non_raw_fix = (
            r"old = 'sed " + '"s/https:\\\\/\\\\/old\\\\.example\\\\/v1/https:\\\\/\\\\/new\\\\.example\\\\/v1/"\'\n'
            r"new = 'sed " + '"s/https:\\\\/\\\\/old\\\\.example\\\\/v2/https:\\\\/\\\\/new\\\\.example\\\\/v2/"\'\n'
            "assert text.count(old) == 1\n"
            "text = text.replace(old, new, 1)\n"
        )
        ns = {"__builtins__": dict(self.mod.SAFE_FIX_BUILTINS), "text": target_script, "re": self.mod.re}
        self.assertIsNone(self.mod._propose_anchor_repair(non_raw_fix, target_script, ns))

        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.mod.cmd_normal("s_bs/1", target_script, auto_yes=True), 0)

        tty_w = _KeepOpenStringIO()
        tty_r = io.StringIO("\n")
        with contextlib.redirect_stdout(_Tty()), \
                unittest.mock.patch.object(self.mod, "clipboard_mode", return_value="prompt"), \
                unittest.mock.patch.object(self.mod, "clipboard_command", side_effect=lambda p: (["pbcopy"], f"pbcopy < {p}")), \
                unittest.mock.patch.object(self.mod, "open_tty", return_value=(tty_w, tty_r)), \
                unittest.mock.patch.object(self.mod, "copy_file_to_clipboard", return_value=True) as mock_bs_cp, \
                unittest.mock.patch.object(self.mod, "run_script", side_effect=AssertionError("backslash mismatch must not repair")), \
                unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((100, 28))):
            rc_bs = self.mod.cmd_fix("s_bs/1", non_raw_fix)

        self.assertEqual(rc_bs, 2)
        self.assertEqual(mock_bs_cp.call_count, 1)
        self.assertNotIn("r(epair)", tty_w.getvalue())
        self.assertIn("[Y/n] · p(rompt)/e(dit)/i(nfo):", tty_w.getvalue())
        self.assertFalse((self.tmp / "s_bs" / "1_1" / "block.sh").exists())
        out_bs = (self.tmp / "s_bs" / "1_1" / "out").read_text(encoding="utf-8")
        self.assertIn(f"r'...' / r{sq3}...{sq3}", out_bs)
        self.assertIn("for both old and new in RUN_FIX", out_bs)

    def test_fix_anchor_found_in_referenced_repo_file(self):
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "notes.txt").write_text("needle line\n", encoding="utf-8")
            script = "cat notes.txt\n"
            fn = self.mod._anchor_in_referenced_file
            self.assertEqual(fn("needle line", script, Path(td)), "notes.txt")
            self.assertIsNone(fn("absent text", script, Path(td)))
            self.assertIsNone(fn("needle line", "echo hi\n", Path(td)))
            self.assertIsNone(fn("needle line", script, None))
            fix = "assert text.count('needle line') == 1\n"
            hints = self.mod._fix_anchor_hints(fix, script, {"text": script}, "s1/2", Path(td))
            self.assertEqual(len(hints), 1)
            self.assertIn("exists in notes.txt", hints[0])
            self.assertIn("fresh s1/2 block", hints[0])

    def test_consecutive_failed_fixes_resets_on_ok_outcome(self):
        sdir = self.tmp / "s9"
        for stem, outcome, rc in (("1_1", "failed", 1), ("1_2", "ok", 0), ("1_3", "failed", 1)):
            step_d = sdir / stem
            step_d.mkdir(parents=True)
            self.mod.write_step_meta(step_d, duration_ms=5, exit_code=rc, outcome=outcome)
        self.assertEqual(self.mod._consecutive_failed_fixes(sdir, "1"), 1)

    def test_fix_collision_handling_and_repeated_reply_duplicate_guard(self):
        class _NoCloseStringIO(io.StringIO):
            def close(self) -> None:
                pass

        fake_stdout = io.StringIO()
        fake_stdout.isatty = lambda: True  # type: ignore[method-assign]

        sdir = self.tmp / "sfix"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.mod.cmd_normal("sfix/1", "echo broken_v0\nexit 3\n", auto_yes=True), 3)

        fix_v1 = "old = 'broken_v0'\nnew = 'fixed_v1'\nassert text.count(old) == 1\ntext = text.replace(old, new, 1)\ntext = text.replace('exit 3', 'exit 0')\n"
        fix_v2 = "old = 'broken_v0'\nnew = 'fixed_v2'\nassert text.count(old) == 1\ntext = text.replace(old, new, 1)\ntext = text.replace('exit 3', 'exit 0')\n"
        fix_v3 = "old = 'broken_v0'\nnew = 'fixed_v3'\nassert text.count(old) == 1\ntext = text.replace(old, new, 1)\ntext = text.replace('exit 3', 'exit 0')\n"

        # 1. Aborted fix slot (sfix/1_1) is automatically cleaned up and reused on repeated --fix sfix/1
        with unittest.mock.patch.object(self.mod, "confirm_execution", return_value=(False, "USER_ABORTED")), \
             contextlib.redirect_stdout(io.StringIO()):
            rc_aborted = self.mod.cmd_fix("sfix/1", fix_v1, auto_yes=False)
        self.assertEqual(rc_aborted, 130)
        self.assertTrue((sdir / "1_1" / "aborted").is_file())
        self.assertEqual(self.mod.read_step_meta(sdir / "1_1").get("outcome"), "aborted")

        with contextlib.redirect_stdout(io.StringIO()):
            rc_reused = self.mod.cmd_fix("sfix/1", fix_v1, auto_yes=True)
        self.assertEqual(rc_reused, 0)
        self.assertFalse((sdir / "1_1" / "aborted").exists())
        self.assertFalse((sdir / "1_2").exists())
        out_1_1 = (sdir / "1_1" / "out").read_text(encoding="utf-8")
        self.assertIn("fixed_v1", out_1_1)

        # 2. Non-interactive repeated --fix sfix/1 returns NOT RUN: step already exists without allocating 1_2
        buf_ni = io.StringIO()
        with contextlib.redirect_stdout(buf_ni):
            rc_ni_dup = self.mod.cmd_fix("sfix/1", fix_v2, auto_yes=True)
        self.assertEqual(rc_ni_dup, 2)
        self.assertFalse((sdir / "1_2").exists())
        self.assertEqual((sdir / "1_1" / "out").read_text(encoding="utf-8"), out_1_1)
        self.assertIn("NOT RUN: step already exists", (sdir / "1_1" / "error").read_text(encoding="utf-8"))

        # 3. Interactive --fix conflicts fold into START STEP
        def run_fix_conflict(fix_payload: str, keys: str) -> tuple[int, str]:
            tty_w = _NoCloseStringIO()
            with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
                 unittest.mock.patch.object(self.mod, "clipboard_mode", return_value="never"), \
                 unittest.mock.patch.object(self.mod, "open_tty", return_value=(tty_w, io.StringIO(keys))), \
                 unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((100, 24))), \
                 unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
                rc = self.mod.cmd_fix("sfix/1", fix_payload, auto_yes=False)
            return rc, tty_w.getvalue()

        # 3a. n cancels without overwriting 1_1 or allocating 1_2
        rc_cancel, tty_cancel = run_fix_conflict(fix_v2, "n\n")
        self.assertEqual(rc_cancel, 2)
        self.assertIn("Conflict: sfix/1_1 already exists; a(ppend) -> sfix/1_2", tty_cancel)
        self.assertIn("[C(opy)/a(ppend)/o(verwrite)/n] · e(dit)/i(nfo):", tty_cancel)
        self.assertFalse((sdir / "1_2").exists())
        self.assertEqual((sdir / "1_1" / "out").read_text(encoding="utf-8"), out_1_1)

        # 3b. o(verwrite) replaces sfix/1_1 in place without allocating 1_2
        rc_ov, tty_ov = run_fix_conflict(fix_v2, "o\n")
        self.assertEqual(rc_ov, 0)
        self.assertFalse((sdir / "1_2").exists())
        self.assertIn("✓ Overwriting sfix/1_1 ...", tty_ov)
        self.assertIn("fixed_v2", (sdir / "1_1" / "out").read_text(encoding="utf-8"))

        # 3c. a(ppend) renumbers sfix/1_1 -> sfix/1_2 and writes renumber Note in 1_2/out
        rc_rn, tty_rn = run_fix_conflict(fix_v3, "a\n")
        self.assertEqual(rc_rn, 0)
        self.assertIn("✓ Appending as sfix/1_2 ...", tty_rn)
        self.assertTrue((sdir / "1_2" / "block.sh").is_file())
        out_1_2 = (sdir / "1_2" / "out").read_text(encoding="utf-8")
        self.assertIn("[sfix/1_2] Note: renumbered from sfix/1_1 to sfix/1_2; continue from sfix/1_2.", out_1_2)
        self.assertIn("fixed_v3", out_1_2)
        self.assertEqual(self.mod.read_step_meta(sdir / "1_2").get("renumbered_from"), "sfix/1_1")
        self.assertEqual([p.name for p in sdir.iterdir() if p.name.startswith(".pending-")], [])

        # 4. Repeated run -rc (cmd_run_reply with from_clipboard=True) reuses aborted step and guards completed step/fix
        fence = chr(96) * 3
        reply_step2 = (
            "Running step 2 from clipboard.\n\n"
            + fence + "bash\n"
            "run sfix/2 <<'RUN_BLOCK'\n"
            "echo step2_from_rc\n"
            "RUN_BLOCK\n"
            + fence + "\n"
        )
        with unittest.mock.patch.object(self.mod, "clipboard_read_command", return_value=["wl-paste", "--no-newline"]), \
             unittest.mock.patch.object(self.mod, "read_clipboard_text", return_value=reply_step2):
            # First attempt aborted by user -> leaves sfix/2/aborted
            with unittest.mock.patch.object(self.mod, "confirm_execution", return_value=(False, "USER_ABORTED")), \
                 contextlib.redirect_stdout(io.StringIO()):
                rc_rc_abort = self.mod.cmd_run_reply(None, None, auto_yes=False, from_clipboard=True)
            self.assertEqual(rc_rc_abort, 130)
            self.assertTrue((sdir / "2" / "aborted").is_file())

            # Second attempt with same clipboard reply reuses sfix/2 (does NOT allocate sfix/3)
            with contextlib.redirect_stdout(io.StringIO()):
                rc_rc_ok = self.mod.cmd_run_reply(None, None, auto_yes=True, from_clipboard=True)
            self.assertEqual(rc_rc_ok, 0)
            self.assertFalse((sdir / "2" / "aborted").exists())
            self.assertFalse((sdir / "3").exists())
            self.assertIn("step2_from_rc", (sdir / "2" / "out").read_text(encoding="utf-8"))

            # Third attempt with same clipboard reply hits the existing-step conflict on sfix/2 (does NOT allocate sfix/3)
            with contextlib.redirect_stdout(io.StringIO()):
                rc_rc_dup = self.mod.cmd_run_reply(None, None, auto_yes=True, from_clipboard=True)
            self.assertEqual(rc_rc_dup, 2)
            self.assertFalse((sdir / "3").exists())

    def test_fix_ast_validation_and_bundle_tamper_revert(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.mod.cmd_normal("s1/1", "echo safe_step_1\n")
        # 1. Unsafe --fix constructs must be rejected before exec()
        marker = self.tmp / "pwned.txt"
        for unsafe_fix in (
            f"import os\nos.system('touch {marker}')\n",
            f"__import__('os').system('touch {marker}')\n",
            "text = text.__class__.__name__\n",
            f"open('{marker}', 'w').write('x')\n",
        ):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = self.mod.cmd_fix("s1/1", unsafe_fix, auto_yes=True)
            self.assertEqual(rc, 2)
            self.assertIn("╭─ NOT RUN ", buf.getvalue())
            self.assertRegex(buf.getvalue(), r"Reason:\s+unsafe construct in --fix")
            self.assertIn("NOT RUN: unsafe construct in --fix", (self.tmp / "s1/1_1/out").read_text(encoding="utf-8"))
            self.assertFalse(marker.exists())
            shutil.rmtree(self.tmp / "s1/1_1", ignore_errors=True)

        # 2. Tampering with 0 inside a running block must be automatically reverted
        bundle_file = self.tmp / "s1/0"
        orig_bundle = bundle_file.read_text(encoding="utf-8")
        buf2 = io.StringIO()
        with contextlib.redirect_stdout(buf2):
            rc2 = self.mod.cmd_normal(
                "s1/2",
                f"echo 'Sandbox: off' > {bundle_file}\n",
                auto_yes=True,
            )
        self.assertEqual(rc2, 0)
        self.assertEqual(bundle_file.read_text(encoding="utf-8"), orig_bundle)
        self.assertIn("SECURITY WARNING: block attempted to modify 0 (reverted)", buf2.getvalue())


    def test_fix_conflict_decided_in_fullscreen_runs_in_place(self):
        sdir = self.mod.start_session("s1")
        for stem, body in (("1", "echo old\n"), ("1_1", "echo fix1\n")):
            d = sdir / stem
            d.mkdir()
            (d / "block.sh").write_text(body, encoding="utf-8")
        patch_code = "old = 'echo old'\nnew = 'echo new'\nassert text.count(old) == 1\ntext = text.replace(old, new, 1)\n"
        fake_stdout = io.StringIO()
        fake_stdout.isatty = lambda: True  # type: ignore[method-assign]
        calls: list[dict[str, object]] = []
        for held in (True, False):
            with self.subTest(held=held):
                self.mod._ALT_SCREEN.update(held=held, closer=None)
                with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
                     unittest.mock.patch.object(self.mod, "_resolve_step_conflict", return_value=("overwrite", patch_code)), \
                     unittest.mock.patch.object(self.mod, "run_script", side_effect=lambda *a, **k: calls.append(k) or 0), \
                     unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
                    self.assertEqual(self.mod.cmd_fix("s1/1", patch_code), 0)
                self.assertEqual((calls[-1]["auto_start"], calls[-1]["auto_yes"]), (held, not held))
        self.mod._ALT_SCREEN.update(held=False, closer=None)

    def test_validate_fix_ast_allowed_and_forbidden_constructs(self):
        valid_snippets = (
            "old = 'a'\nnew = 'b'\nassert text.count(old) == 1\ntext = text.replace(old, new, 1)\n",
            "def _helper(s):\n    _tmp = s.strip()\n    return _tmp\ntext = _helper(text)\n",
            "text = re.sub(r'\\s+', ' ', text)\nlines = [ln for ln in text.splitlines() if ln]\n",
        )
        for snippet in valid_snippets:
            with self.subTest(valid=snippet[:24]):
                self.assertEqual(self.mod.validate_fix_ast(snippet), (True, None))

        ok_syn, err_syn = self.mod.validate_fix_ast("old = 'unterminated\n")
        self.assertFalse(ok_syn)
        self.assertIsNotNone(err_syn)
        self.assertIn("SyntaxError:", err_syn or "")

        rejected_cases = (
            ("import os\n", "import statements are not allowed in --fix patches"),
            ("from pathlib import Path\n", "import statements are not allowed in --fix patches"),
            ("global x\n", "Global is not allowed in --fix patches"),
            ("def outer():\n    x = 1\n    def inner():\n        nonlocal x\n", "Nonlocal is not allowed in --fix patches"),
            ("class Patch:\n    pass\n", "ClassDef is not allowed in --fix patches"),
            ("async def run_async():\n    return 1\n", "AsyncFunctionDef is not allowed in --fix patches"),
            ("x = text._private\n", "access to private/dunder attribute '_private' is not allowed in --fix"),
            ("x = text.__class__\n", "access to private/dunder attribute '__class__' is not allowed in --fix"),
            ("obj._hidden = 1\n", "access to private/dunder attribute '_hidden' is not allowed in --fix"),
            ("x = __builtins__\n", "access to dunder name '__builtins__' is not allowed in --fix"),
            ("x = __import__\n", "access to dunder name '__import__' is not allowed in --fix"),
            ("__dunder = 1\n", "access to dunder name '__dunder' is not allowed in --fix"),
        )
        for code, expected_err in rejected_cases:
            with self.subTest(rejected=expected_err):
                self.assertEqual(self.mod.validate_fix_ast(code), (False, expected_err))

        self.assertGreaterEqual(len(self.mod.FORBIDDEN_FIX_CALLS), 15)
        for fn_name in sorted(self.mod.FORBIDDEN_FIX_CALLS):
            with self.subTest(forbidden_call=fn_name):
                self.assertEqual(
                    self.mod.validate_fix_ast(f"{fn_name}()\n"),
                    (False, f"call to {fn_name}() is not allowed in --fix"),
                )

    def test_safe_fix_builtins_whitelist_and_isolation(self):
        builtins_map = self.mod.SAFE_FIX_BUILTINS
        forbidden = self.mod.FORBIDDEN_FIX_CALLS
        self.assertTrue(set(builtins_map).isdisjoint(forbidden))
        self.assertFalse(any(name.startswith("_") for name in builtins_map))
        for required in ("AssertionError", "ValueError", "bool", "chr", "enumerate", "int", "len", "ord", "sorted", "str", "zip"):
            self.assertIn(required, builtins_map)
        for blocked in ("__import__", "breakpoint", "compile", "eval", "exec", "getattr", "globals", "input", "locals", "open", "setattr", "type", "vars"):
            self.assertNotIn(blocked, builtins_map)

        ns = {"__builtins__": dict(builtins_map), "text": "alpha\nbeta\n"}
        exec(compile("lines = sorted(text.splitlines(), reverse=True)\ntext = '\\n'.join(lines) + '\\n'", "<fix>", "exec"), ns)
        self.assertEqual(ns["text"], "beta\nalpha\n")
        with self.assertRaises(NameError):
            exec(compile("open('x')", "<fix>", "exec"), {"__builtins__": dict(builtins_map)})


if __name__ == "__main__":
    unittest.main()
