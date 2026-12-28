#!/usr/bin/env python3
"""Session and step meta.json persistence, headers, sandbox visibility, and writable mounts."""

import contextlib
import io
import json
import os
import subprocess
import unittest
import unittest.mock
from pathlib import Path

try:
    from tests.helpers import SCRIPT, RunBlockTestCase
except ImportError:
    from helpers import SCRIPT, RunBlockTestCase  # type: ignore[no-redef]


ISO_UTC = r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$"


class TestSessionMetaTimestamps(RunBlockTestCase):
    def test_session_created_at_is_set_once_and_preserved(self):
        sdir = self.tmp / "s1"
        sdir.mkdir()
        self.mod.write_session_meta(sdir, [("Session", "s1")])
        self.assertRegex(str(self.mod.read_session_meta(sdir).get("created_at")), ISO_UTC)
        meta_file = sdir / "meta.json"
        data = json.loads(meta_file.read_text(encoding="utf-8"))
        data["created_at"] = "2026-01-02T03:04:05Z"
        meta_file.write_text(json.dumps(data), encoding="utf-8")
        self.mod.write_session_meta(sdir, [("Session", "s1"), ("Next-Block", "s1/1")])
        self.assertEqual(self.mod.read_session_meta(sdir).get("created_at"), "2026-01-02T03:04:05Z")

    def test_legacy_session_meta_is_not_backfilled(self):
        sdir = self.tmp / "s2"
        sdir.mkdir()
        (sdir / "meta.json").write_text(json.dumps({"headers": [["Session", "s2"]]}), encoding="utf-8")
        self.mod.write_session_meta(sdir, [("Session", "s2")])
        self.assertNotIn("created_at", self.mod.read_session_meta(sdir))

    def test_step_meta_records_started_and_completed_at(self):
        step_dir = self.tmp / "s3" / "1"
        step_dir.mkdir(parents=True)
        self.mod.write_step_meta(step_dir, duration_ms=5000, exit_code=0)
        meta = self.mod.read_step_meta(step_dir)
        self.assertRegex(str(meta.get("started_at")), ISO_UTC)
        self.assertRegex(str(meta.get("completed_at")), ISO_UTC)
        self.assertLess(meta["started_at"], meta["completed_at"])


class TestSessionMeta(RunBlockTestCase):
    def test_session_state_helpers(self):
        sdir = self.mod.start_session("s9")
        self.assertFalse(self.mod.is_session_completed(sdir))
        self.mod.update_session_stats(sdir, ok=True, duration_s=1.5)
        self.mod.update_session_stats(sdir, ok=False, duration_s=0.25, is_fix=True, renumbered=True)
        meta = self.mod.set_session_completed(sdir, note="  wrapped up  ")
        self.assertTrue(meta["completed"])
        self.assertRegex(str(meta["completed_at"]), r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
        self.assertEqual(meta["completed_note"], "wrapped up")
        stats = meta["stats"]
        self.assertEqual(
            {k: stats[k] for k in ("steps", "ok", "failed", "fix", "renumbered", "duration_ms")},
            {"steps": 2, "ok": 1, "failed": 1, "fix": 1, "renumbered": 1, "duration_ms": 1750},
        )
        self.assertEqual(stats["completed_at"], meta["completed_at"])
        self.mod.write_session_meta(sdir, [("Role", "work")])
        kept = self.mod.read_session_meta(sdir)
        self.assertTrue(kept["completed"])
        self.assertEqual(kept["stats"]["steps"], 2)
        self.assertEqual(kept["headers"], [["Role", "work"]])
        self.mod.clear_session_completed(sdir)
        cleared = self.mod.read_session_meta(sdir)
        for key in ("completed", "completed_at", "completed_note"):
            self.assertNotIn(key, cleared)
        self.assertNotIn("completed_at", cleared["stats"])
        self.assertEqual(cleared["stats"]["steps"], 2)
        self.mod.set_session_completed(sdir)
        self.mod.start_session("s9", force=True)
        self.assertFalse(self.mod.is_session_completed(sdir))
        self.assertNotIn("stats", self.mod.read_session_meta(sdir))

    def test_stdin_preamble_metadata_and_legacy_fallback(self):
        self.assertEqual(
            self.mod.HIDDEN_SESSION_HEADER_KEYS,
            frozenset({"session", "next-block", "workdir", "sandbox", "date"}),
        )
        self.assertFalse(hasattr(self.mod, "FULLSCREEN_HIDDEN_HEADER_KEYS"))

        hdrs, body = self.mod.parse_stdin_preamble(
            "Role: plan\nTask: F28\n\n===== Prompt =====\nDo work\n"
        )
        self.assertEqual(hdrs, [("Role", "plan"), ("Task", "F28")])
        self.assertEqual(body, "===== Prompt =====\nDo work")

        hdrs_only, body_only = self.mod.parse_stdin_preamble("Role: execute\n")
        self.assertEqual(hdrs_only, [("Role", "execute")])
        self.assertEqual(body_only, "")

        no_hdrs, plain_body = self.mod.parse_stdin_preamble("Plain text\n\nMore text\n")
        self.assertEqual(no_hdrs, [])
        self.assertEqual(plain_body, "Plain text\n\nMore text")

        bad_preamble, bad_body = self.mod.parse_stdin_preamble(
            "Summary: first\nnot a header line\n\nBody\n"
        )
        self.assertEqual(bad_preamble, [])
        self.assertEqual(bad_body, "Summary: first\nnot a header line\n\nBody")

        # Stdin Workdir/Sandbox headers in preamble must not override run's own 0 headers
        proj = self.tmp / "f28_proj"
        proj.mkdir()
        env = {**os.environ, "RUN_BLOCK_DIR": str(self.tmp / "f28_sessions"), "RUN_BLOCK_CWD": str(proj)}
        r = self._run(
            [str(SCRIPT), "--start", "--session", "s1"],
            input="Workdir: /nonexistent/evil\nSandbox: strict\nRole: execute\n\nBody text\n",
            capture_output=True,
            text=True,
            cwd=str(proj),
            env=env,
            check=False,
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        s1_dir = self.tmp / "f28_sessions/s1"
        parsed = self.mod.parse_bundle_headers(s1_dir)
        self.assertEqual(Path(parsed["workdir"]).resolve(), proj.resolve())
        self.assertNotIn("sandbox", parsed)
        self.assertEqual(self.mod.get_sandbox_mode(s1_dir), "off")
        self.assertEqual(parsed["role"], "execute")

        # Legacy session fallback: headers in <session>/0 without meta.json still display
        legacy_dir = self.tmp / "f28_sessions/s9"
        legacy_dir.mkdir(parents=True)
        (legacy_dir / "0").write_text(
            f"Session: s9\nNext-Block: s9/1\nWorkdir: {proj}\nSandbox: off\n"
            "Date: 2026-11-16 09:00 UTC\nRole: audit\n\nLegacy body\n",
            encoding="utf-8",
        )
        legacy_lines = self.mod.format_session_header_lines(label="s9/1", sdir=legacy_dir)
        self.assertTrue(any("Role:" in ln and "audit" in ln for ln in legacy_lines))

    def test_get_session_mounts_filters_unsafe_targets(self):
        P = self.mod.Path
        with self.mod.tempfile.TemporaryDirectory() as td:
            root = P(td).resolve()
            home = root / "home"
            wdir = home / "proj"
            tickets = home / "tickets"
            other = home / "other"
            for d in (home / ".ssh", wdir / ".git" / "hooks", tickets, other):
                d.mkdir(parents=True)
            todo = tickets / "TODO.md"
            todo.write_text("x\n", encoding="utf-8")
            ctx = tickets / ".context.bundle"
            ctx.write_text("x\n", encoding="utf-8")
            sdir = P(self.tmp) / "s1"
            sdir.mkdir()
            candidates = (
                todo, tickets, other, ctx, home / ".ssh", home, P("/"), P(self.tmp), sdir,
                wdir / ".git" / "hooks", wdir, root, tickets / "missing.md", todo,
            )
            headers = [
                ("Bundle-Workdir", str(wdir)),
                ("Bundle-Mount", ", ".join(str(c) for c in candidates)),
            ]
            with unittest.mock.patch.object(self.mod.Path, "home", return_value=home):
                self.assertEqual(self.mod.get_session_mounts(sdir, headers=headers), [todo, tickets, other])
                self.assertEqual(self.mod.get_session_mounts(headers=[("Bundle-Mount", " , ")]), [])
                self.mod.write_session_meta(sdir, headers)
                self.assertEqual(self.mod.get_session_mounts(sdir), [todo, tickets, other])

    def test_conditional_sandbox_header_visibility(self):
        # 1. Disabled / empty sandbox modes omit Sandbox: in format_session_header_lines
        sdir_off = self.tmp / "s_off"
        sdir_off.mkdir(parents=True, exist_ok=True)
        (sdir_off / "0").write_text(
            f"Session: s_off\nNext-Block: s_off/1\nWorkdir: {self.tmp}\nSandbox: off\nDate: 2026-11-17 21:00 UTC\n",
            encoding="utf-8",
        )
        for mode in (None, "", "off", "0", "false", "disabled"):
            with self.subTest(mode=mode):
                hdrs = self.mod.format_session_header_lines(
                    label="s_off/1", sdir=sdir_off, work_dir=self.tmp, sandbox_mode=mode
                )
                self.assertFalse(any(line.startswith("Sandbox:") for line in hdrs), hdrs)

        # 2. Active sandbox modes render Sandbox: with full details
        expected_active = {
            "strict": "Sandbox: strict (rw: Workdir, /tmp; secrets: hidden; net: on)",
            "nonet": "Sandbox: nonet (rw: Workdir, /tmp; secrets: hidden; net: off)",
            "custom-wrap --ro": "Sandbox: custom-wrap --ro",
        }
        for mode, expected_line in expected_active.items():
            with self.subTest(active_mode=mode):
                hdrs = self.mod.format_session_header_lines(
                    label="s_off/1", sdir=sdir_off, work_dir=self.tmp, sandbox_mode=mode
                )
                self.assertIn(expected_line, hdrs)

        # 3. Standard TUI boxes hide Sandbox: off and show active sandbox modes
        proj = self.tmp / "f53_proj"
        proj.mkdir()
        sessions = self.tmp / "f53_sessions"
        env = {**os.environ, "RUN_BLOCK_DIR": str(sessions), "RUN_BLOCK_CWD": str(proj)}
        r_start_off = self._run(
            [str(SCRIPT), "--start", "--session", "s1"],
            input="Role: execute\n\nPrompt\n",
            capture_output=True,
            text=True,
            cwd=str(proj),
            env=env,
            check=False,
        )
        self.assertEqual(r_start_off.returncode, 0, r_start_off.stderr)
        self.assertNotIn("Sandbox:", r_start_off.stdout)
        self.assertNotIn("Sandbox:", (sessions / "s1" / "0").read_text(encoding="utf-8"))

        r_sb_status = self._run(
            [str(SCRIPT), "--sandbox", "s1"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            cwd=str(proj),
            env=env,
            check=False,
        )
        self.assertEqual(r_sb_status.returncode, 0, r_sb_status.stderr)
        self.assertIn("Sandbox: off", r_sb_status.stdout)

        # NOT RUN and SYNTAX ERROR boxes omit Sandbox: when off
        buf_nr = io.StringIO()
        with contextlib.redirect_stdout(buf_nr):
            self.assertEqual(self.mod.cmd_normal("s_off/2", "echo skip\n"), 2)
        self.assertIn("╭─ NOT RUN ", buf_nr.getvalue())
        self.assertNotIn("Sandbox:", buf_nr.getvalue())

        buf_syn = io.StringIO()
        with contextlib.redirect_stdout(buf_syn):
            self.assertNotEqual(self.mod.cmd_normal("s_off/1", "if true; then\n"), 0)
        self.assertIn("╭─ SYNTAX ERROR ", buf_syn.getvalue())
        self.assertNotIn("Sandbox:", buf_syn.getvalue())

        # Active sandbox mode shows full Sandbox: line in BUNDLE, PLAN, END, NOT RUN, SYNTAX ERROR
        r_start_strict = self._run(
            [str(SCRIPT), "--start", "--session", "s2", "--sandbox", "strict"],
            input="Role: execute\n\nPrompt\n",
            capture_output=True,
            text=True,
            cwd=str(proj),
            env=env,
            check=False,
        )
        self.assertEqual(r_start_strict.returncode, 0, r_start_strict.stderr)
        self.assertIn(
            "Sandbox: strict (rw: Workdir, /tmp; secrets: hidden; net: on)",
            r_start_strict.stdout,
        )

        sdir_strict = self.tmp / "s_strict"
        sdir_strict.mkdir()
        (sdir_strict / "0").write_text(
            f"Session: s_strict\nNext-Block: s_strict/1\nWorkdir: {self.tmp}\n"
            "Sandbox: nonet (rw: Workdir, /tmp; secrets: hidden; net: off)\n"
            "Date: 2026-11-17 21:00 UTC\n",
            encoding="utf-8",
        )
        with unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((100, 24))):
            plan_box, _, _ = self.mod.format_safety_box(
                "s_strict/1", [], default_yes=True, summary={"work_dir": str(self.tmp), "sandbox": "nonet", "meta": "1 line, bash"}
            )
        self.assertIn("Sandbox: nonet (rw: Workdir, /tmp; secrets: hidden; net: off)", plan_box)

        buf_nr_act = io.StringIO()
        with contextlib.redirect_stdout(buf_nr_act):
            self.assertEqual(self.mod.cmd_normal("s_strict/2", "echo skip\n", sandbox_override="nonet"), 2)
        self.assertIn("Sandbox: nonet (rw: Workdir, /tmp; secrets: hidden; net: off)", buf_nr_act.getvalue())

        buf_syn_act = io.StringIO()
        with contextlib.redirect_stdout(buf_syn_act):
            self.assertNotEqual(self.mod.cmd_normal("s_strict/1", "if true; then\n", sandbox_override="nonet"), 0)
        self.assertIn("Sandbox: nonet (rw: Workdir, /tmp; secrets: hidden; net: off)", buf_syn_act.getvalue())

        end_box_act, _, _ = self.mod.format_clipboard_box(
            "s_strict/1", sdir_strict / "1" / "out", rc=0
        )
        self.assertIn("Sandbox: nonet (rw: Workdir, /tmp; secrets: hidden; net: off)", end_box_act)


    def test_archived_session_headers_read_past_large_system_prefix(self):
        proj = self.tmp / "arch_proj"
        proj.mkdir()
        big_rule = "- System rule padding line for exceeding 4 KB prefix.\n" * 160
        stdin_text = (
            "Bundle-Protocol: 1\n"
            "Bundle-Boundary: archbnd\n"
            "Role: work\n"
            "Task: F106\n\n"
            '<!-- bundle:archbnd:part {"kind":"rule","id":"pkg:big","scope":"system"} -->\n'
            + big_rule
            + "<!-- bundle:archbnd:end -->\n"
            '<!-- bundle:archbnd:part {"kind":"prompt","name":"Prompt","scope":"user"} -->\n'
            "===== Prompt =====\nVerify archived headers.\n"
            "<!-- bundle:archbnd:end -->\n"
        )
        sdir = self.tmp / "s1"
        res = self.mod.format_start_bundle(
            "s1", stdin_body=stdin_text, work_dir=proj, sandbox_mode="strict"
        )
        full_b0 = str(res["full"])
        self.assertGreater(full_b0.index("===== Session ====="), 8192)
        sdir.mkdir(parents=True, exist_ok=True)
        (sdir / "0").write_text(full_b0, encoding="utf-8")
        arch_path = self.mod.archive_session(sdir)
        self.assertFalse(sdir.exists())
        self.assertTrue(arch_path.is_file())

        info = self.mod.inspect_archived_session(arch_path, "s1")
        self.assertTrue(info["has_bundle"])
        hdr_map = {k.lower(): v for k, v in info["headers"]}
        self.assertEqual(Path(hdr_map["workdir"]).resolve(), proj.resolve())
        self.assertIn("strict", hdr_map["sandbox"])
        self.assertEqual(hdr_map["role"], "work")
        self.assertEqual(hdr_map["task"], "F106")
        self.assertEqual(self.mod.get_sandbox_mode(sdir), "strict")
        self.assertEqual(Path(self.mod.parse_bundle_headers(sdir)["workdir"]).resolve(), proj.resolve())


    def test_session_header_resolution_ignores_fragment_decoys_active_and_archived(self):
        proj = self.tmp / "real_proj"
        proj.mkdir()
        fake = self.tmp / "decoy_proj"
        fake.mkdir()
        decoy_blocks = (
            "===== Session =====\n"
            "Role: decoy_only_kv\n\n"
            "===== Session =====\n"
            "Session: <session>\n"
            "Next-Block: <session>/1\n\n"
            "===== Session =====\n"
            "Session: s_other\n"
            "Next-Block: s_other/1\n"
            f"Workdir: {fake}\n"
            "Date: 2025-01-01 00:00 UTC\n"
        )
        stdin_text = (
            "Bundle-Protocol: 1\n"
            "Bundle-Boundary: decarch\n"
            "Role: work\n"
            "Task: F106\n\n"
            '<!-- bundle:decarch:part {"kind":"rule","id":"pkg:doc","scope":"system"} -->\n'
            + decoy_blocks
            + "<!-- bundle:decarch:end -->\n"
            '<!-- bundle:decarch:part {"kind":"prompt","name":"Prompt","scope":"user"} -->\n'
            "===== Prompt =====\nVerify decoy resistance.\n"
            "<!-- bundle:decarch:end -->\n"
        )
        # Raw boundary text skips <!-- bundle:<nonce>:part --> ... <!-- bundle:<nonce>:end --> even for same-session decoys
        raw_same_decoy = (
            '<!-- bundle:decarch:part {"kind":"file","name":"SPEC.md","scope":"system"} -->\n'
            "===== Session =====\n"
            "Session: s1\n"
            "Next-Block: s1/1\n"
            f"Workdir: {fake}\n"
            "Date: 2020-01-01 00:00 UTC\n"
            "<!-- bundle:decarch:end -->\n\n"
            "===== Session =====\n"
            "Session: s1\n"
            "Next-Block: s1/1\n"
            f"Workdir: {proj}\n"
            "Date: 2026-12-20 19:46 UTC\n"
        )
        span_raw = self.mod._find_session_header_span(raw_same_decoy.splitlines(), boundary="decarch")
        assert span_raw is not None
        self.assertEqual(span_raw, (8, 9, 13, True))
        hdrs_raw, rem_raw, had_sec_raw = self.mod.split_bundle_session_section(raw_same_decoy, boundary="decarch")
        self.assertTrue(had_sec_raw)
        self.assertEqual(dict(hdrs_raw)["Workdir"], str(proj))
        self.assertIn(f"Workdir: {fake}", rem_raw)
        unclosed_raw = raw_same_decoy.replace("<!-- bundle:decarch:end -->\n", "")
        span_unclosed = self.mod._find_session_header_span(
            unclosed_raw.splitlines(), boundary="decarch", hint_range=(8, 12)
        )
        self.assertEqual(span_unclosed, (7, 8, 12, True))

        sdir = self.tmp / "s1"
        res = self.mod.format_start_bundle(
            "s1", stdin_body=stdin_text, work_dir=proj, sandbox_mode="nonet"
        )
        sdir.mkdir(parents=True, exist_ok=True)
        (sdir / "0").write_text(str(res["full"]), encoding="utf-8")
        self.assertEqual(self.mod.get_sandbox_mode(sdir), "nonet")
        self.assertEqual(self.mod.get_work_dir(sdir).resolve(), proj.resolve())

        arch_path = self.mod.archive_session(sdir)
        info = self.mod.inspect_archived_session(arch_path, "s1")
        hdr_map = {k.lower(): v for k, v in info["headers"]}
        self.assertEqual(hdr_map["session"], "s1")
        self.assertEqual(Path(hdr_map["workdir"]).resolve(), proj.resolve())
        self.assertIn("nonet", hdr_map["sandbox"])
        self.assertEqual(self.mod.get_sandbox_mode(sdir), "nonet")

    def test_clean_bundle_streaming_and_iterator_guards_handle_unclosed_markers_and_unseparated_headings(self):
        proj = self.tmp / "stream_proj"
        proj.mkdir()
        fake = self.tmp / "stream_fake"
        fake.mkdir()

        for sess_name, nonce, sb_mode in (("s_bnd", "qnonce", "strict"), ("s_plain", None, "nonet")):
            with self.subTest(sess=sess_name, boundary=nonce):
                quoted_markers = (
                    'Quoted example: <!-- bundle:example:part {"kind":"rule"} -->\n'
                    + (f'Same-nonce quote: <!-- bundle:{nonce}:part {{"kind":"rule"}} -->\n' if nonce else "")
                    + "===== File: FORMAT.md =====\n"
                    + "===== Session =====\n"
                    + f"Session: {sess_name}\n"
                    + f"Next-Block: {sess_name}/1\n"
                    + f"Workdir: {fake}\n"
                    + "Date: 2024-01-01 00:00 UTC\n"
                )
                if nonce:
                    stdin_text = (
                        "Bundle-Protocol: 1\n"
                        f"Bundle-Boundary: {nonce}\n"
                        "Role: work\n\n"
                        f'<!-- bundle:{nonce}:part {{"kind":"rule","id":"pkg:quoted","scope":"system"}} -->\n'
                        + quoted_markers
                        + f"<!-- bundle:{nonce}:end -->\n"
                        + f'<!-- bundle:{nonce}:part {{"kind":"prompt","name":"Prompt","scope":"user"}} -->\n'
                        + "===== Prompt =====\nCheck quoted markers.\n"
                        + f"<!-- bundle:{nonce}:end -->\n"
                    )
                else:
                    stdin_text = (
                        "Role: work\n\n"
                        "===== Rules =====\n"
                        + quoted_markers
                        + "\n===== Prompt =====\nCheck plain quoted markers.\n"
                    )
                res = self.mod.format_start_bundle(
                    sess_name, stdin_body=stdin_text, work_dir=proj, sandbox_mode=sb_mode
                )
                sdir = self.tmp / sess_name
                sdir.mkdir(parents=True, exist_ok=True)
                (sdir / "0").write_text(str(res["full"]), encoding="utf-8")
                self.mod.write_session_meta(
                    sdir, list(res["stdin_headers"]), bundle_plan=res["bundle_plan"]
                )
                # Even without hint_range in meta.json, clean <session>/0 streaming must not enter active_nonce
                self.mod.update_session_meta(sdir, bundle_plan=None)
                self.assertEqual(self.mod.get_sandbox_mode(sdir), sb_mode)
                self.assertEqual(self.mod.get_work_dir(sdir).resolve(), proj.resolve())
                act_hdrs = {k.lower(): v for k, v in self.mod.parse_bundle_header_items(sdir, include_transport=False)}
                self.assertEqual(act_hdrs["session"], sess_name)
                self.assertEqual(act_hdrs["role"], "work")

                arch_path = self.mod.archive_session(sdir)
                info = self.mod.inspect_archived_session(arch_path, sess_name)
                arch_hdrs = {k.lower(): v for k, v in info["headers"]}
                self.assertEqual(arch_hdrs["session"], sess_name)
                self.assertEqual(Path(arch_hdrs["workdir"]).resolve(), proj.resolve())
                self.assertIn(sb_mode, arch_hdrs["sandbox"])
                self.assertEqual(arch_hdrs["role"], "work")
                self.assertEqual(self.mod.get_sandbox_mode(sdir), sb_mode)

        # Iterator scans with explicit boundary guard against unclosed opening markers while still skipping closed spans
        raw_stream = (
            '<!-- bundle:itbnd:part {"kind":"rule"} -->\n'
            "Unclosed marker line above real session\n\n"
            "===== Session =====\n"
            "Session: s_iter\n"
            "Next-Block: s_iter/1\n"
            f"Workdir: {proj}\n"
            "Date: 2026-12-20 20:00 UTC\n\n"
            '<!-- bundle:itbnd:part {"kind":"file"} -->\n\n'
            "===== Session =====\n"
            "Session: s_iter\n"
            "Next-Block: s_iter/1\n"
            f"Workdir: {fake}\n"
            "Date: 2020-01-01 00:00 UTC\n"
            "<!-- bundle:itbnd:end -->\n"
        )
        streamed = self.mod._stream_bundle_header_lines(
            (ln + "\n" for ln in raw_stream.splitlines()),
            boundary="itbnd",
            expected_session="s_iter",
        )
        self.assertIn(f"Workdir: {proj}", streamed)
        self.assertNotIn(f"Workdir: {fake}", streamed)

        # Boundary close marker in raw text allows immediate ===== Session =====, while unseparated mid-file lines do not
        adj_close_raw = (
            '<!-- bundle:itbnd:part {"kind":"rule"} -->\nRule\n<!-- bundle:itbnd:end -->\n'
            "===== Session =====\nSession: s_adj\nNext-Block: s_adj/1\n"
        )
        self.assertEqual(
            self.mod._stream_bundle_header_lines(iter(adj_close_raw.splitlines()), boundary="itbnd"),
            ["Session: s_adj", "Next-Block: s_adj/1"],
        )
        unsep_mid = "Role: work\n===== Session =====\nSession: s_bad\nNext-Block: s_bad/1\n"
        self.assertEqual(self.mod._stream_bundle_header_lines(iter(unsep_mid.splitlines())), [])


if __name__ == "__main__":
    unittest.main()


class TestStepOutcomes(RunBlockTestCase):
    def test_interrupted_outcome_counts_and_status(self):
        sdir = self.mod.start_session("s8")
        self.mod.update_session_stats(sdir, ok=False, interrupted=True, duration_s=0.5)
        self.mod.update_session_stats(sdir, ok=False)
        stats = self.mod.read_session_meta(sdir)["stats"]
        self.assertEqual(
            {k: stats[k] for k in ("steps", "ok", "failed", "interrupted")},
            {"steps": 2, "ok": 0, "failed": 1, "interrupted": 1},
        )
        self.assertEqual(self.mod.format_step_status("interrupted", 130, 1.5), "interrupted (1.5s)")
        step_dir = sdir / "1"
        step_dir.mkdir()
        self.mod.write_step_meta(step_dir, duration_ms=10, exit_code=130, outcome="interrupted")
        self.assertEqual(self.mod.read_step_meta(step_dir)["outcome"], "interrupted")
