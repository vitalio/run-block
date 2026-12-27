#!/usr/bin/env python3
"""Bundle parts hierarchy table, operation table, --bundle-plan CLI, and part viewer."""

import io
import json
import os
import tempfile
import unittest
import unittest.mock
from pathlib import Path

try:
    from tests.helpers import ROOT, SCRIPT, RunBlockTestCase
except ImportError:
    from helpers import ROOT, SCRIPT, RunBlockTestCase  # type: ignore[no-redef]


class TestBundleView(RunBlockTestCase):
    def test_top_style_table_kinds_groups_heavy_and_header(self) -> None:
        def _part(idx, kind, name, chain, chars, share):
            return {
                "index": idx, "kind": kind, "name": name, "chain": chain, "lines": 1,
                "chars": chars, "bytes": chars, "gpt": chars // 4, "claude": chars // 3,
                "share_pct": share,
            }

        plan = {
            "protocol": "boundary", "part_count": 3, "lines": 3, "chars": 1000,
            "bytes": 1000, "gpt": 250, "claude": 330,
            "parts": [
                _part(1, "rule", "g:solo", ["g"], 300, 30.0),
                _part(2, "rule", "root:r", [], 100, 10.0),
                _part(3, "prompt", "Prompt", [], 50, 5.0),
            ],
            "warnings": [],
        }
        lines = self.mod.format_bundle_parts_lines(plan, max_width=100)
        text = "\n".join(lines)
        self.assertRegex(lines[0], r"^\s+% +CHARS +~TOKENS +KIND +SOURCE$")
        self.assertNotIn("#", lines[0])
        self.assertIn("[total]   3 parts", lines[1])
        self.assertIn("[total]   3 parts", lines[-1])
        self.assertEqual(self.mod.bundle_row_heavy_level(lines[1]), "")
        self.assertNotIn(".context.bundle", text)
        self.assertNotIn("external", text)
        self.assertNotRegex(text, r"\d+L\b|\d+ ch\b| tok\b|[├└]─ \d+\.")
        self.assertIn("[bundle]  g:solo", text)
        self.assertIn("[rule]    root:r", text)
        self.assertLess(text.index("[rule]    root:r"), text.index("[prompt]  Prompt"))
        levels = {}
        for ln in lines:
            for name in ("g:solo", "root:r", "Prompt"):
                if ln.endswith(name):
                    levels[name] = self.mod.bundle_row_heavy_level(ln)
        self.assertEqual(levels, {"g:solo": "warn", "root:r": "accent", "Prompt": ""})

        full = "Session: s1\nRole: work\n\nalpha\nbeta\n"
        rec = self.mod.reconcile_bundle_plan(
            {
                "protocol": "boundary",
                "parts": [
                    {"index": 1, "kind": "prompt", "name": "Prompt", "lines": 10,
                     "chars": 500, "bytes": 500, "gpt": 100, "claude": 100},
                ],
            },
            full,
        )
        self.assertNotIn("header", rec)
        self.assertEqual(rec["part_count"], 2)
        hdr = rec["parts"][0]
        self.assertEqual(hdr["index"], 1)
        self.assertEqual(hdr["kind"], "header")
        self.assertEqual(hdr["name"], "Headers & spacing")
        self.assertEqual(hdr["chain"], [])
        self.assertEqual((hdr["line_start"], hdr["line_end"]), (1, 3))
        self.assertEqual(rec["parts"][1]["index"], 2)
        self.assertGreater(hdr["chars"], 0)

    def test_bundle_diagnostics_details_view_and_cli(self):
        proj = self.tmp / "f47_proj"
        proj.mkdir()
        sessions = self.tmp / "f47_sessions"
        env = {**os.environ, "RUN_BLOCK_DIR": str(sessions), "RUN_BLOCK_CWD": str(proj)}
        nonce = "f47nonce99"
        cmd_prefix = chr(36)

        # 1. Warnings: non-zero rc, empty cmd output (raw and header-only), oversized fragment/total,
        #    and secret detection in non-rule parts while ignoring rule parts and never leaking secret literals.
        secret_tok = "ghp_" + ("A1b2C3d4E5" * 3)
        env_secret = "SECRET_" + "TOKEN_VALUE_12345"
        big_text = "word " * 400
        bundle_warn = (
            "Bundle-Command: context role=execute task=F47\n"
            f"Bundle-Boundary: {nonce}\n"
            "Role: execute\n"
            "Task: F47\n\n"
            f"<!-- bundle:{nonce}:part {{\"kind\": \"rule\", \"id\": \"r:bash\", \"group\": \"vitalio/run-block\"}} -->\n"
            f"Rule mentions {secret_tok} and OPENAI_API_KEY={env_secret} and ~/.ssh/id_rsa\n"
            f"<!-- bundle:{nonce}:end -->\n"
            f"<!-- bundle:{nonce}:part {{\"kind\": \"rule\", \"id\": \"r:pwsh\", \"group\": \"vitalio/run-block\"}} -->\n"
            "PowerShell rule body\n"
            f"<!-- bundle:{nonce}:end -->\n"
            f"<!-- bundle:{nonce}:part {{\"kind\": \"cmd\", \"name\": \"git diff\", \"group\": \".context.bundle\", \"rc\": 0, \"ms\": 5}} -->\n"
            f"===== {cmd_prefix} git diff =====\n"
            f"<!-- bundle:{nonce}:end -->\n"
            f"<!-- bundle:{nonce}:part {{\"kind\": \"cmd\", \"name\": \"failing_cmd\", \"group\": \".context.bundle\", \"rc\": 2, \"ms\": 9}} -->\n"
            "error output\n"
            f"<!-- bundle:{nonce}:end -->\n"
            f"<!-- bundle:{nonce}:part {{\"kind\": \"file\", \"name\": \".env.bak\", \"group\": \"files\"}} -->\n"
            f"OPENAI_API_KEY={env_secret}\n"
            f"{big_text}\n"
            f"<!-- bundle:{nonce}:end -->\n"
        )

        env_thresh = {
            **env,
            "RUN_BLOCK_FRAGMENT_MAX_TOKENS": "100",
            "RUN_BLOCK_BUNDLE_MAX_TOKENS": "150",
        }
        r_start = self._run(
            [str(SCRIPT)],
            input=bundle_warn,
            capture_output=True,
            text=True,
            cwd=str(proj),
            env=env_thresh,
            check=False,
        )
        self.assertEqual(r_start.returncode, 0, r_start.stderr)
        # Inline BUNDLE stays compact (headers, Bundle:, Stats:, warnings) without Summary table or leaking secret value
        self.assertIn("(7 parts)\n│\n│ Bundle warnings (6):", r_start.stdout)
        self.assertNotIn("│ Summary:", r_start.stdout)
        self.assertIn("Bundle warnings (6):", r_start.stdout)
        self.assertIn("[cmd_empty]", r_start.stdout)
        self.assertIn("[cmd_rc]", r_start.stdout)
        self.assertIn("[fragment_oversized]", r_start.stdout)
        self.assertIn("[secret_detected]", r_start.stdout)
        self.assertIn("[token_budget]", r_start.stdout)
        self.assertNotIn(env_secret, r_start.stdout)

        deep_root = self.tmp / ("d" * 100)
        deep_proj = deep_root / "f47_proj"
        deep_proj.mkdir(parents=True)
        deep_sessions = deep_root / "f47_sessions"
        r_deep = self._run(
            [str(SCRIPT)],
            input=bundle_warn,
            capture_output=True,
            text=True,
            cwd=str(deep_proj),
            env={**env_thresh, "RUN_BLOCK_DIR": str(deep_sessions), "RUN_BLOCK_CWD": str(deep_proj)},
            check=False,
        )
        self.assertEqual(r_deep.returncode, 0, r_deep.stderr)
        self.assertIn("[token_budget]", r_deep.stdout)
        deep_rows = [self.mod.ANSI_RE.sub("", ln) for ln in r_deep.stdout.splitlines()]
        b_idx = next(i for i, ln in enumerate(deep_rows) if ln.startswith("│ Bundle:"))
        self.assertTrue(deep_rows[b_idx + 1].endswith("…"))
        self.assertTrue(deep_rows[b_idx + 2].startswith("│ Stats:"))

        meta = self.mod.read_session_meta(sessions / "s1")
        plan_meta = meta.get("bundle_plan")
        self.assertIsInstance(plan_meta, dict)
        warn_codes = [w["code"] for w in plan_meta.get("warnings", [])]
        self.assertEqual(
            warn_codes,
            ["fragment_oversized", "cmd_empty", "cmd_rc", "fragment_oversized", "secret_detected", "token_budget"],
        )
        self.assertNotIn(env_secret, (sessions / "s1" / "meta.json").read_text(encoding="utf-8"))
        # Rule fragments (parts 2 and 3, after #1 header) must not trigger secret_detected
        self.assertTrue(all(w.get("part_index") not in (1, 2, 3) for w in plan_meta["warnings"] if w["code"] == "secret_detected"))

        # 2. Interactive START SESSION i(nfo) toggle (with d(etails) alias) in offer_clipboard_copy
        self.assertEqual(self.mod.read_clipboard_key(io.StringIO("d\n")), "info")
        self.assertEqual(self.mod.read_clipboard_key(io.StringIO("D\n")), "info")
        self.assertEqual(self.mod.read_clipboard_key(io.StringIO("i\n")), "info")
        b0_path = sessions / "s1" / "0"

        class _KeepOpenStringIO(io.StringIO):
            def close(self) -> None:
                pass

        fake_stdout = io.StringIO()
        fake_stdout.isatty = lambda: True  # type: ignore[method-assign]
        tty_w = _KeepOpenStringIO()
        tty_r = io.StringIO("d\nq\nesc\n")
        old_dir = os.environ.get("RUN_BLOCK_DIR")
        os.environ["RUN_BLOCK_DIR"] = str(sessions)
        saved_frag = os.environ.get("RUN_BLOCK_FRAGMENT_MAX_TOKENS")
        saved_bud = os.environ.get("RUN_BLOCK_BUNDLE_MAX_TOKENS")
        os.environ["RUN_BLOCK_FRAGMENT_MAX_TOKENS"] = "100"
        os.environ["RUN_BLOCK_BUNDLE_MAX_TOKENS"] = "150"
        try:
            with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
                 unittest.mock.patch.object(self.mod, "clipboard_mode", return_value="prompt"), \
                 unittest.mock.patch.object(self.mod, "clipboard_command", return_value=(["pbcopy"], f"pbcopy < {b0_path}")), \
                 unittest.mock.patch.object(self.mod, "open_tty", return_value=(tty_w, tty_r)), \
                 unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((100, 36))), \
                 unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
                self.mod.offer_clipboard_copy(
                    "s1/0",
                    b0_path,
                    title_kind="START SESSION",
                    extra_lines=[f"Bundle: {b0_path}"],
                )
        finally:
            if old_dir is None:
                os.environ.pop("RUN_BLOCK_DIR", None)
            else:
                os.environ["RUN_BLOCK_DIR"] = old_dir
            if saved_frag is None:
                os.environ.pop("RUN_BLOCK_FRAGMENT_MAX_TOKENS", None)
            else:
                os.environ["RUN_BLOCK_FRAGMENT_MAX_TOKENS"] = saved_frag
            if saved_bud is None:
                os.environ.pop("RUN_BLOCK_BUNDLE_MAX_TOKENS", None)
            else:
                os.environ["RUN_BLOCK_BUNDLE_MAX_TOKENS"] = saved_bud

        tty_out = tty_w.getvalue()
        self.assertEqual(tty_out.count("╭─ START SESSION "), 1)
        self.assertNotIn("│ Summary:", tty_out)
        self.assertIn("\033[?1049h", tty_out)
        self.assertIn("\033[?1049l", tty_out)
        self.assertIn("[1] Step 0 [LATEST]", tty_out)
        self.assertNotIn("╭─ INFO", tty_out)
        self.assertNotIn("Parts (7 parts):", tty_out)
        self.assertNotIn("[total]", tty_out)
        self.assertIn("[rule]    ├─ sys r:bash", tty_out)
        self.assertIn("%   CHARS", tty_out)
        self.assertIn("[header]  usr Session", tty_out)
        self.assertIn("[cmd]     └─ usr failing_cmd", tty_out)
        self.assertIn("rc=2", tty_out)
        self.assertIn("Skipped clipboard copy.", tty_out)

        # 3. run --bundle-plan CLI: session mode, rejected --full, --json, stdin mode, legacy 0 fallback, and errors
        import json
        r_bp_sess = self._run(
            [str(SCRIPT), "--bundle-plan", "s1"],
            capture_output=True,
            text=True,
            cwd=str(proj),
            env=env_thresh,
            check=False,
        )
        self.assertEqual(r_bp_sess.returncode, 0, r_bp_sess.stderr)
        self.assertIn("Bundle Plan (s1, protocol: boundary):", r_bp_sess.stdout)
        self.assertIn("Parts (7):", r_bp_sess.stdout)
        self.assertNotIn("Summary (", r_bp_sess.stdout)
        self.assertIn("failing_cmd", r_bp_sess.stdout)
        self.assertIn("rc=2", r_bp_sess.stdout)
        self.assertIn("Warnings (6):", r_bp_sess.stdout)

        r_bp_full = self._run(
            [str(SCRIPT), "--bundle-plan", "--full", "s1"],
            capture_output=True,
            text=True,
            cwd=str(proj),
            env=env_thresh,
            check=False,
        )
        self.assertNotEqual(r_bp_full.returncode, 0)
        self.assertIn("usage:", r_bp_full.stderr)

        r_bp_json = self._run(
            [str(SCRIPT), "--bundle-plan", "s1", "--json"],
            capture_output=True,
            text=True,
            cwd=str(proj),
            env=env_thresh,
            check=False,
        )
        self.assertEqual(r_bp_json.returncode, 0, r_bp_json.stderr)
        j_sess = json.loads(r_bp_json.stdout)
        self.assertEqual(j_sess["session"], "s1")
        self.assertEqual(j_sess["part_count"], 7)
        self.assertEqual(len(j_sess["warnings"]), 6)

        r_bp_stdin = self._run(
            [str(SCRIPT), "--bundle-plan", "--json"],
            input=bundle_warn,
            capture_output=True,
            text=True,
            cwd=str(proj),
            env=env_thresh,
            check=False,
        )
        self.assertEqual(r_bp_stdin.returncode, 0, r_bp_stdin.stderr)
        j_stdin = json.loads(r_bp_stdin.stdout)
        self.assertEqual(j_stdin["protocol"], "boundary")
        self.assertEqual(len(j_stdin["warnings"]), 5)

        # Fallback to <session>/0 when meta.json lacks bundle_plan
        legacy_s = sessions / "s_legacy"
        legacy_s.mkdir(parents=True)
        (legacy_s / "0").write_text(
            f"Session: s_legacy\nNext-Block: s_legacy/1\nWorkdir: {proj}\nSandbox: off\nDate: 2026-11-18 08:00 UTC\n\n"
            f"===== {cmd_prefix} git status -sb =====\n===== Prompt =====\nDo task\n",
            encoding="utf-8",
        )
        r_bp_leg = self._run(
            [str(SCRIPT), "--bundle-plan", "s_legacy"],
            capture_output=True,
            text=True,
            cwd=str(proj),
            env=env,
            check=False,
        )
        self.assertEqual(r_bp_leg.returncode, 0, r_bp_leg.stderr)
        self.assertIn("protocol: sections", r_bp_leg.stdout)
        self.assertIn("[cmd_empty]", r_bp_leg.stdout)

        # Missing session fails explicitly
        r_bp_missing = self._run(
            [str(SCRIPT), "--bundle-plan", "no_such_sess"],
            capture_output=True,
            text=True,
            cwd=str(proj),
            env=env,
            check=False,
        )
        self.assertNotEqual(r_bp_missing.returncode, 0)

        # 4. Help & documentation sync
        r_help = self._run([str(SCRIPT), "-h"], capture_output=True, text=True, check=False)
        self.assertEqual(r_help.returncode, 0, r_help.stderr)
        self.assertIn("--bundle-plan", r_help.stdout)
        self.assertIn("--bundle-plan", (ROOT / "README.md").read_text(encoding="utf-8"))
        self.assertNotIn("--bundle-plan", (ROOT / "agents/run.md").read_text(encoding="utf-8"))

    def test_info_part_viewer_and_part_prompt(self):
        nonce = "abc"
        stdin_text = (
            f"Bundle-Boundary: {nonce}\n\n"
            f'<!-- bundle:{nonce}:part {{"kind":"rule","name":"r1"}} -->\n'
            "## Rule one\nline a\n\n\nline b\n"
            f"<!-- bundle:{nonce}:end -->\n"
            f'<!-- bundle:{nonce}:part {{"kind":"prompt","name":"p1"}} -->\n'
            "Do the task\n"
            f"<!-- bundle:{nonce}:end -->\n"
        )

        with tempfile.TemporaryDirectory() as td:
            sdir = Path(td) / "s1"
            sdir.mkdir()
            res = self.mod.format_start_bundle(
                "s1", stdin_body=stdin_text, work_dir=Path(td), sandbox_mode="off"
            )
            bundle_path = sdir / "0"
            bundle_path.write_text(str(res["full"]), encoding="utf-8")
            self.mod.write_session_meta(sdir, list(res["stdin_headers"]), bundle_plan=res["bundle_plan"])
            idx = {p.get("name"): p["index"] for p in res["bundle_plan"]["parts"]}
            total = len(res["bundle_plan"]["parts"])

            panels0 = self.mod.bundle_card_panels(sdir, "s1/0", self.mod.PanelState(), 96)
            self.assertEqual(sorted(panels0), ["Bundle Log", "Prompt", "Script"])
            self.assertTrue(str(panels0["Bundle Log"]["subs"][0]["title"]).startswith("Bundle Log · [Bundle] Part"))

            buf = io.StringIO()
            # b focuses the parts table at #1 (header), down moves to r1, Enter opens PART, next_part moves to
            # p1, back returns to the ribbon, and back leaves the TUI
            steps_to_r1 = idx["r1"] - 1
            keys = iter(["hist_bundle", *(["down"] * steps_to_r1), "enter", "next_part", "next_part", "back", "back"])
            with unittest.mock.patch.object(
                self.mod, "_read_pager_key", side_effect=lambda *a, **k: next(keys)
            ), unittest.mock.patch.object(self.mod, "_term_size", return_value=(100, 30)):
                out = self.mod._show_info_fullscreen(
                    title_kind="START SESSION",
                    label="s1/0",
                    tty_r=io.StringIO(),
                    tty_w=buf,
                    sdir=sdir,
                    out_path=bundle_path,
                    edit_target=bundle_path,
                    allow_copy=True,
                )
            self.assertEqual(out["action"], "back")
            shown = buf.getvalue()
            self.assertIn("Enter: open part", shown)
            self.assertIn(f"PART {idx['r1']}/{total}", shown)
            self.assertIn("line a", shown)
            self.assertIn(f"PART {idx['p1']}/{total}", shown)
            self.assertIn("Do the task", shown)

    def test_in_order_parts_hierarchical_pct_and_total_rows(self):
        nonce = "f77bnd"
        stdin_text = (
            f"Bundle-Boundary: {nonce}\n"
            "Role: work\n"
            "Task: F77\n\n"
            f'<!-- bundle:{nonce}:part {{"kind":"rule","id":"pkgA:r1","chain":["pkgA","subB"]}} -->\n'
            "Rule A1 body\n"
            f"<!-- bundle:{nonce}:end -->\n"
            f'<!-- bundle:{nonce}:part {{"kind":"rule","id":"pkgA:r2","chain":["pkgA","subB"]}} -->\n'
            "Rule A2 body\n"
            f"<!-- bundle:{nonce}:end -->\n"
            f'<!-- bundle:{nonce}:part {{"kind":"cmd","name":"git status -sb","chain":[],"rc":0,"ms":5}} -->\n'
            "## main\n"
            f"<!-- bundle:{nonce}:end -->\n"
            f'<!-- bundle:{nonce}:part {{"kind":"prompt","name":"Prompt","chain":[]}} -->\n'
            "Final prompt text\n"
            f"<!-- bundle:{nonce}:end -->\n"
        )
        res = self.mod.format_start_bundle("s77", stdin_body=stdin_text, work_dir=self.tmp, sandbox_mode="off")
        full_txt = str(res["full"])
        plan = res["bundle_plan"]
        self.assertIsInstance(plan, dict)
        parts = plan["parts"]
        # #1 injected block rule, #2 pkgA:r1, #3 pkgA:r2, #4 Session header, #5 cmd, #6 prompt
        self.assertEqual(plan["part_count"], 6)
        self.assertEqual([p["index"] for p in parts], [1, 2, 3, 4, 5, 6])
        self.assertEqual([p["kind"] for p in parts], ["rule", "rule", "rule", "header", "cmd", "prompt"])
        self.assertEqual([p["scope"] for p in parts], ["system", "system", "system", "user", "user", "user"])
        hdr_entry, hdr_chunk = self.mod.extract_bundle_part(plan, full_txt, 4)
        self.assertEqual(hdr_entry["kind"], "header")
        self.assertEqual(hdr_entry["name"], "Session")
        self.assertTrue(hdr_chunk.startswith("===== Session =====\n"))
        self.assertIn("Session: s77\n", hdr_chunk)
        self.assertIn("Task: F77\n", hdr_chunk)

        table_lines = self.mod.format_bundle_parts_lines(plan, max_width=120, edited=True)
        table_text = "\n".join(table_lines)
        self.assertNotIn(".context.bundle", table_text)
        self.assertNotIn("external", table_text)
        # Header row omits # and starts with blank num column padding before %
        self.assertRegex(table_lines[0], r"^   \s+%\s+CHARS\s+~TOKENS\s+KIND\s+SOURCE$")
        self.assertNotIn("#", table_lines[0])
        # Top and bottom [total] rows at depth=0 with blank num_str and (edited)
        self.assertIn("100.0%", table_lines[1])
        self.assertIn("[total]   6 parts (edited)", table_lines[1])
        self.assertEqual(table_lines[1], table_lines[-1])
        self.assertEqual(self.mod.bundle_row_heavy_level(table_lines[1]), "")
        h_rows = self.mod._collect_hierarchy_rows(plan, edited=True)
        self.assertEqual([r["num_str"] for r in h_rows], ["", "1", "2", "3", "4", "5", "6", "7", "8", ""])
        self.assertEqual(
            [r["part_indices"] for r in h_rows[1:-1]],
            [[1], [2, 3], [2, 3], [2], [3], [4], [5], [6]],
        )

        # Physical appearance order: #1 run-block -> pkgA -> subB -> #2 r1 -> #3 r2 -> #4 [header] Session -> #5 cmd -> #6 prompt
        idx_hdr = next(i for i, ln in enumerate(table_lines) if "[header]" in ln)
        idx_rb = next(i for i, ln in enumerate(table_lines) if "vitalio/run-block:run" in ln)
        idx_pkga = next(i for i, ln in enumerate(table_lines) if "pkgA (2)" in ln)
        idx_subb = next(i for i, ln in enumerate(table_lines) if "subB (2)" in ln)
        idx_r1 = next(i for i, ln in enumerate(table_lines) if ln.endswith("r1"))
        idx_r2 = next(i for i, ln in enumerate(table_lines) if ln.endswith("r2"))
        idx_cmd = next(i for i, ln in enumerate(table_lines) if "git status -sb" in ln)
        idx_prm = next(i for i, ln in enumerate(table_lines) if "[prompt]" in ln)
        self.assertLess(idx_rb, idx_pkga)
        self.assertLess(idx_pkga, idx_subb)
        self.assertLess(idx_subb, idx_r1)
        self.assertLess(idx_r1, idx_r2)
        self.assertLess(idx_r2, idx_hdr)
        self.assertLess(idx_hdr, idx_cmd)
        self.assertLess(idx_cmd, idx_prm)

        # Hierarchical % column indentation: depth 0 vs depth 1 (subB) vs depth 2 (r1, r2)
        pct_end_0 = table_lines[idx_pkga].index("%")
        pct_end_1 = table_lines[idx_subb].index("%")
        pct_end_2 = table_lines[idx_r1].index("%")
        self.assertEqual(pct_end_1 - pct_end_0, 2)
        self.assertEqual(pct_end_2 - pct_end_1, 2)

    def test_fullscreen_operation_table(self):
        ops = [
            {"step": 1, "tag": "read", "desc": "cat a", "duration_ms": 200, "lines": 1, "chars": 10,
             "gpt": 3, "claude": 3, "share_pct": 20.0},
            {"step": 2, "tag": "exec", "desc": "make", "duration_ms": 800, "lines": 9, "chars": 40000,
             "gpt": 10000, "claude": 11500, "share_pct": 80.0},
        ]
        total = {"lines": 10, "chars": 50000, "gpt": 12500, "claude": 14400, "duration_ms": 1000}
        lines = self.mod.format_operation_table_lines(ops, total, max_width=100, failed_step=2)
        plain = [self.mod.ANSI_RE.sub("", ln) for ln in lines]
        self.assertRegex(plain[0], r"%\s+CHARS\s+~TOKENS\s+TIME\s+KIND\s+SOURCE$")
        self.assertEqual(len(plain), 3)
        self.assertNotIn("[total]", "\n".join(plain))
        self.assertNotRegex("\n".join(plain[1:]), r"\s~\d")
        self.assertRegex(plain[1], r"20\.0%\s+\S+\s+3\s+200ms\s+\[read\]\s+cat a$")
        self.assertTrue(any("make (failed)" in ln and "800ms" in ln for ln in plain))
        self.assertEqual(self.mod.bundle_row_heavy_level(plain[2]), "warn")
        self.assertEqual(self.mod.bundle_row_heavy_level(plain[1]), "accent")


    @staticmethod
    def _scope_part(idx, kind, name, chain, scope=None, line_start=None):
        part = {
            "index": idx, "kind": kind, "name": name, "chain": chain, "lines": 1,
            "chars": 100, "bytes": 100, "gpt": 25, "claude": 33, "share_pct": 25.0,
        }
        if scope is not None:
            part["scope"] = scope
        if line_start is not None:
            part["line_start"], part["line_end"] = line_start, line_start + 2
        return part

    def _scope_plan(self, parts):
        return {
            "protocol": "boundary", "part_count": len(parts), "lines": len(parts), "chars": 100 * len(parts),
            "bytes": 100 * len(parts), "gpt": 25 * len(parts), "claude": 33 * len(parts), "parts": parts,
        }

    def test_scope_badges_and_mixed_scope_node_summary(self):
        plan = self._scope_plan([
            self._scope_part(1, "rule", "r1", ["pkg"], "system", 1),
            self._scope_part(2, "header", "Session", [], "user", 4),
            self._scope_part(3, "file", "notes.md", ["pkg"], "user", 7),
            self._scope_part(4, "prompt", "Prompt", [], "user", 10),
        ])
        rows = self.mod._collect_hierarchy_rows(plan, totals=False, scopes=True)
        self.assertEqual([r["kind"] for r in rows], ["bundle", "rule", "file", "header", "prompt"])
        self.assertEqual(rows[0]["desc"], "pkg (2) · 1 sys / 1 usr")
        self.assertEqual([str(r["desc"]).split(" ", 1)[0] for r in rows[1:]], ["sys", "usr", "usr", "usr"])
        self.assertEqual([r["num_str"] for r in rows], ["1", "2", "3", "4", "5"])

        plain_rows = self.mod._collect_hierarchy_rows(plan, totals=False)
        self.assertEqual(plain_rows[0]["desc"], "pkg (2)")
        self.assertEqual([r["num_str"] for r in plain_rows], [r["num_str"] for r in rows])
        self.assertFalse(any(str(r["desc"]).startswith(("sys ", "usr ")) for r in plain_rows))

        lines = self.mod.format_bundle_parts_lines(plan, scopes=True)
        self.assertEqual(sum(1 for ln in lines if "· 1 sys / 1 usr" in ln), 1)
        with unittest.mock.patch.object(self.mod, "_use_color", return_value=False):
            self.assertEqual(self.mod._colorize_bundle_lines(lines), lines)
        with unittest.mock.patch.object(self.mod, "_use_color", return_value=True):
            colored = self.mod._colorize_bundle_lines(lines)
            sys_badge = f"{self.mod.theme_paint('sys', 'sys', bold=True)} "
            usr_badge = f"{self.mod.theme_paint('usr', 'usr', bold=True)} "
        self.assertNotEqual(sys_badge, usr_badge)
        self.assertEqual(sum(ln.count(sys_badge) for ln in colored), 1)
        self.assertEqual(sum(ln.count(usr_badge) for ln in colored), 3)

        text = self.mod.format_bundle_plan_text(plan)
        self.assertEqual(text.count(" sys / "), 0)
        self.assertEqual(text.count("sys r1"), 0)
        self.assertEqual(self.mod.format_bundle_plan_text(plan, mode="order").count("Session |"), 0)

    def test_order_scope_groups_follow_delivery_with_count_and_size(self):
        plan = self._scope_plan([
            self._scope_part(1, "rule", "r1", ["pkg"], "system"),
            self._scope_part(2, "header", "Session", [], "user"),
            self._scope_part(3, "file", "notes.md", ["pkg"], "user"),
            self._scope_part(4, "prompt", "Prompt", [], "user"),
        ])
        rows = self.mod._collect_order_rows(plan, totals=False, scopes=True)
        groups = [r for r in rows if r["depth"] == 0]
        self.assertEqual([g["kind"] for g in groups], ["system", "session", "user"])
        self.assertEqual(
            [g["desc"] for g in groups],
            [f"system | 1 part | {groups[0]['chars_str']}", f"Session | 1 part | {groups[1]['chars_str']}",
             f"user | 2 parts | {groups[2]['chars_str']}"],
        )
        self.assertEqual([g["part_indices"] for g in groups], [[1], [2], [3, 4]])
        size_200 = self.mod._make_table_row(
            kind="user", desc="", chars_cnt=200, gpt_cnt=0, claude_cnt=0, share_pct=0.0
        )["chars_str"]
        self.assertEqual(groups[2]["chars_str"], size_200)
        self.assertEqual([r["num_str"] for r in rows if r["depth"] == 1], ["1", "2", "3", "4"])
        for line in self.mod.format_bundle_parts_lines(plan, mode="order", scopes=True):
            if "|" in line:
                self.assertEqual(self.mod.bundle_row_heavy_level(line), "")

    def test_empty_scopes_and_legacy_plans_without_scope(self):
        usr_only = self._scope_plan([
            self._scope_part(1, "file", "a.md", ["pkg"], "user"),
            self._scope_part(2, "prompt", "Prompt", ["pkg"], "user"),
        ])
        self.assertEqual(self.mod._collect_hierarchy_rows(usr_only, totals=False, scopes=True)[0]["desc"],
                         "pkg (2) · 0 sys / 2 usr")
        order = self.mod._collect_order_rows(usr_only, totals=False, scopes=True)
        self.assertEqual([r["kind"] for r in order if r["depth"] == 0], ["user"])
        legacy_order = self.mod._collect_order_rows(usr_only, totals=False)
        self.assertEqual([(r["kind"], r["desc"]) for r in legacy_order if r["depth"] == 0],
                         [("system", "0 parts"), ("user", "2 parts")])
        self.assertEqual(self.mod._collect_hierarchy_rows({"parts": []}, scopes=True), [])
        self.assertEqual(self.mod._collect_order_rows({"parts": []}, scopes=True), [])

        legacy = self._scope_plan([
            self._scope_part(1, "rule", "r1", ["pkg"]),
            self._scope_part(2, "file", "AGENTS.md", []),
            self._scope_part(3, "file", "AGENTS.md", []),
            self._scope_part(4, "text", "notes", ["pkg"], line_start=5),
        ])
        rows = self.mod._collect_hierarchy_rows(legacy, totals=False, scopes=True)
        self.assertEqual(rows[0]["desc"], "pkg (2) · 1 sys / 1 usr")
        badges = {r["part_indices"][0]: str(r["desc"]).split(" ", 1)[0] for r in rows if r["kind"] != "bundle"}
        self.assertEqual(badges, {1: "sys", 2: "sys", 3: "usr", 4: "usr"})
        self.assertNotIn("scope", legacy["parts"][0])
        self.assertEqual(self.mod.bundle_part_details(legacy, 4), "scope: user · chain: pkg · lines: 5..7")
        self.assertEqual(self.mod.bundle_part_details(legacy, 2), "scope: system · chain: (root) · lines: -")
        self.assertEqual(self.mod.bundle_part_details(legacy, 9), "")

    def test_bundle_plan_order_mode_grouping_metrics_and_cli_flags(self):
        nonce = "ord106"
        stdin_text = (
            "Bundle-Protocol: 1\n"
            f"Bundle-Boundary: {nonce}\n"
            "Role: work\nTask: F106\n\n"
            f'<!-- bundle:{nonce}:part {{"kind":"cmd","name":"git status","scope":"user","rc":0,"ms":3}} -->\n'
            "## main\n"
            f"<!-- bundle:{nonce}:end -->\n"
            f'<!-- bundle:{nonce}:part {{"kind":"rule","id":"pkgA:r1","chain":["pkgA","subB"],"scope":"system"}} -->\n'
            "Rule A1\n"
            f"<!-- bundle:{nonce}:end -->\n"
            f'<!-- bundle:{nonce}:part {{"kind":"file","name":"AGENTS.md","chain":[".context.bundle"],"scope":"system"}} -->\n'
            "# Agents\n"
            f"<!-- bundle:{nonce}:end -->\n"
            f'<!-- bundle:{nonce}:part {{"kind":"prompt","name":"Prompt","scope":"user"}} -->\n'
            "===== Prompt =====\nImplement F106\n"
            f"<!-- bundle:{nonce}:end -->\n"
        )
        self._assert_ok(self._run(["--start", "--session", "s_ord"], input=stdin_text))
        sdir = self.tmp / "s_ord"
        plan = self.mod.load_session_bundle_plan(sdir)
        assert plan is not None

        order_rows = self.mod._collect_order_rows(plan)
        self.assertEqual([r["kind"] for r in order_rows], [
            "total", "system", "rule", "rule", "file", "user", "header", "cmd", "prompt", "total"
        ])
        self.assertEqual([r["num_str"] for r in order_rows], ["", "", "1", "2", "3", "", "4", "5", "6", ""])
        sys_row = order_rows[1]
        usr_row = order_rows[5]
        self.assertEqual(sys_row["desc"], "3 parts")
        self.assertEqual(usr_row["desc"], "3 parts")
        self.assertEqual(sys_row["part_indices"], [1, 2, 3])
        self.assertEqual(usr_row["part_indices"], [4, 5, 6])

        r_ord = self._run(["--bundle-plan", "s_ord", "--order"])
        self._assert_ok(r_ord)
        self.assertNotIn("LINES", r_ord.stdout)
        self.assertIn("[system]  3 parts", r_ord.stdout)
        self.assertIn("[user]    3 parts", r_ord.stdout)
        self.assertNotIn("[bundle]", r_ord.stdout)
        self.assertLess(r_ord.stdout.index("[system]  3 parts"), r_ord.stdout.index("vitalio/run-block:run"))
        self.assertLess(r_ord.stdout.index("AGENTS.md"), r_ord.stdout.index("[user]    3 parts"))
        self.assertLess(r_ord.stdout.index("[user]    3 parts"), r_ord.stdout.index("[header]  ├─ Session"))
        for ln in r_ord.stdout.splitlines():
            if "[system]" in ln or "[user]" in ln:
                self.assertEqual(self.mod.bundle_row_heavy_level(ln), "")

        r_tree = self._run(["--bundle-plan", "s_ord", "--tree"])
        self._assert_ok(r_tree)
        self.assertIn("[bundle]", r_tree.stdout)
        self.assertNotIn("[system]", r_tree.stdout)
        self.assertEqual(r_tree.stdout, self._run(["--bundle-plan", "s_ord"]).stdout)

        for bad in (["--bundle-plan", "s_ord", "--order", "--tree"], ["--bundle-plan", "--tree", "--order"]):
            with self.subTest(bad=bad):
                r_bad = self._run(bad, input=stdin_text)
                self.assertNotEqual(r_bad.returncode, 0)
                self.assertIn("--order and --tree cannot be combined", r_bad.stderr)

        # Stdin mode --order partitions interleaved parts while displaying their canonical part indices
        r_stdin_ord = self._run(["--bundle-plan", "--order"], input=stdin_text)
        self._assert_ok(r_stdin_ord)
        self.assertIn("[system]  2 parts", r_stdin_ord.stdout)
        self.assertIn("[user]    2 parts", r_stdin_ord.stdout)
        self.assertRegex(r_stdin_ord.stdout, r"(?m)^\s*2\s+.*\[rule\]\s+├─ pkgA:r1$")
        self.assertRegex(r_stdin_ord.stdout, r"(?m)^\s*1\s+.*\[cmd\]\s+├─ git status")

        # Stdin --bundle-plan (--tree / --order / --json) never fabricates [header] Session from decoy fragments
        decoy_clip = (
            "===== File: clipboard.txt =====\n"
            "Attached prior transcript:\n\n"
            "===== Session =====\n"
            "Session: s999\n"
            "Next-Block: s999/1\n"
            "Workdir: /tmp/decoy\n"
            "Date: 2026-12-20 12:00 UTC\n\n"
            "Trailing transcript line.\n"
        )
        decoy_stdin = (
            "Bundle-Protocol: 1\n"
            f"Bundle-Boundary: {nonce}\n"
            "Role: work\n\n"
            f'<!-- bundle:{nonce}:part {{"kind":"file","name":"clipboard.txt","scope":"user"}} -->\n'
            + decoy_clip
            + f"<!-- bundle:{nonce}:end -->\n"
            + f'<!-- bundle:{nonce}:part {{"kind":"rule","id":"pkgA:r1","chain":["pkgA"],"scope":"system"}} -->\n'
            + "Rule A1\n"
            + f"<!-- bundle:{nonce}:end -->\n"
            + f'<!-- bundle:{nonce}:part {{"kind":"prompt","name":"Prompt","scope":"user"}} -->\n'
            + "===== Prompt =====\nInspect transcript\n"
            + f"<!-- bundle:{nonce}:end -->\n"
        )
        r_dec_json = self._run(["--bundle-plan", "--json"], input=decoy_stdin)
        self._assert_ok(r_dec_json)
        j_dec = json.loads(r_dec_json.stdout)
        self.assertEqual(j_dec["part_count"], 3)
        self.assertEqual([(p["index"], p["kind"], p["name"]) for p in j_dec["parts"]], [
            (1, "file", "clipboard.txt"),
            (2, "rule", "pkgA:r1"),
            (3, "prompt", "Prompt"),
        ])
        self.assertEqual(j_dec["lines"], sum(p["lines"] for p in j_dec["parts"]))
        self.assertEqual(j_dec["chars"], sum(p["chars"] for p in j_dec["parts"]))

        r_dec_ord = self._run(["--bundle-plan", "--order"], input=decoy_stdin)
        self._assert_ok(r_dec_ord)
        self.assertNotIn("[header]", r_dec_ord.stdout)
        self.assertIn("[system]  1 part", r_dec_ord.stdout)
        self.assertIn("[user]    2 parts", r_dec_ord.stdout)
        self.assertRegex(r_dec_ord.stdout, r"(?m)^\s*2\s+.*\[rule\]\s+└─ pkgA:r1$")
        self.assertRegex(r_dec_ord.stdout, r"(?m)^\s*1\s+.*\[file\]\s+├─ clipboard\.txt$")


    def test_narrow_bundle_tree_rows_preserve_continuation_trunks(self):
        plan = {
            "protocol": "boundary",
            "part_count": 4,
            "lines": 4,
            "chars": 400,
            "bytes": 400,
            "gpt": 100,
            "claude": 120,
            "parts": [
                {
                    "index": 1,
                    "kind": "rule",
                    "name": "alpha_seg1 alpha_seg2 alpha_seg3",
                    "chain": ["pkgA", "subB"],
                    "scope": "system",
                    "lines": 1,
                    "chars": 100,
                    "bytes": 100,
                    "gpt": 25,
                    "claude": 30,
                    "share_pct": 25.0,
                },
                {
                    "index": 2,
                    "kind": "rule",
                    "name": "beta_seg1 beta_seg2 beta_seg3",
                    "chain": ["pkgA", "subB"],
                    "scope": "system",
                    "lines": 1,
                    "chars": 100,
                    "bytes": 100,
                    "gpt": 25,
                    "claude": 30,
                    "share_pct": 25.0,
                },
                {
                    "index": 3,
                    "kind": "rule",
                    "name": "gamma_seg1 gamma_seg2 gamma_seg3",
                    "chain": ["pkgA", "subC"],
                    "scope": "system",
                    "lines": 1,
                    "chars": 100,
                    "bytes": 100,
                    "gpt": 25,
                    "claude": 30,
                    "share_pct": 25.0,
                },
                {
                    "index": 4,
                    "kind": "cmd",
                    "name": "git log --oneline | grep release_marker_token_value",
                    "chain": [],
                    "scope": "user",
                    "lines": 1,
                    "chars": 100,
                    "bytes": 100,
                    "gpt": 25,
                    "claude": 30,
                    "share_pct": 25.0,
                },
            ],
            "warnings": [],
        }

        for utf8_mode, bar, branch, last_branch in (
            (True, "│", "├─ ", "└─ "),
            (False, "|", "|- ", "`- "),
        ):
            with self.subTest(utf8=utf8_mode), \
                 unittest.mock.patch.object(self.mod, "_supports_utf8", return_value=utf8_mode):
                lines = self.mod.format_bundle_parts_lines(plan, max_width=58, totals=False)
                for ln in lines:
                    self.assertLessEqual(self.mod.display_width(ln), 58, repr(ln))
                a_idx = next(i for i, ln in enumerate(lines) if "alpha_seg1" in ln)
                b_idx = next(i for i, ln in enumerate(lines) if "beta_seg1" in ln)
                c_idx = next(i for i, ln in enumerate(lines) if "subC" in ln)
                c_end = next(i for i, ln in enumerate(lines) if "git log" in ln)
                # alpha sits under non-final subB and non-final leaf -> two active trunk columns across 3+ lines
                self.assertIn(f"{bar}  {branch}alpha_seg1", lines[a_idx])
                self.assertGreaterEqual(b_idx - a_idx, 3)
                outer_col = lines[a_idx].index(bar)
                inner_col = outer_col + 3
                for cont in lines[a_idx + 1 : b_idx]:
                    self.assertEqual(cont[:outer_col], " " * outer_col)
                    self.assertEqual(cont[outer_col : inner_col + 3], f"{bar}  {bar}  ")
                # beta is final leaf under non-final subB -> outer trunk kept, inner branch blanked to spaces
                self.assertIn(f"{bar}  {last_branch}beta_seg1", lines[b_idx])
                self.assertGreaterEqual(c_idx - b_idx, 3)
                for cont in lines[b_idx + 1 : c_idx]:
                    self.assertEqual(cont[outer_col : inner_col + 3], f"{bar}     ")
                # subC is final child of pkgA -> continuation lines have pure spaces only
                self.assertGreaterEqual(c_end - c_idx, 3)
                for cont in lines[c_idx + 1 : c_end]:
                    self.assertNotIn(bar, cont[: inner_col + 3])

                ord_lines = self.mod.format_bundle_parts_lines(plan, max_width=58, totals=False, mode="order")
                for ln in ord_lines:
                    self.assertLessEqual(self.mod.display_width(ln), 58, repr(ln))
                oa_idx = next(i for i, ln in enumerate(ord_lines) if "alpha_seg1" in ln)
                ob_idx = next(i for i, ln in enumerate(ord_lines) if "beta_seg1" in ln)
                ord_col = ord_lines[oa_idx].index(branch[0])
                for cont in ord_lines[oa_idx + 1 : ob_idx]:
                    self.assertEqual(cont[ord_col : ord_col + 3], f"{bar}  ")

        # Verify _colorize_bundle_lines styles continuation trunk bars with _KEY_COLOR and respects NO_COLOR=1
        tty_stream = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        tty_stream.isatty = lambda: True  # type: ignore[method-assign]
        saved_nc = os.environ.pop("NO_COLOR", None)
        try:
            with unittest.mock.patch.object(self.mod.sys, "stdout", tty_stream):
                utf8_lines = self.mod.format_bundle_parts_lines(plan, max_width=58, totals=False)
                colored = self.mod._colorize_bundle_lines(utf8_lines)
                os.environ["NO_COLOR"] = "1"
                uncolored = self.mod._colorize_bundle_lines(utf8_lines)
        finally:
            if saved_nc is None:
                os.environ.pop("NO_COLOR", None)
            else:
                os.environ["NO_COLOR"] = saved_nc
        self.assertEqual(uncolored, utf8_lines)
        a_col_idx = next(i for i, ln in enumerate(colored) if "alpha_seg1" in ln)
        self.assertIn("\x1b[2m│\x1b[0m  \x1b[2m│\x1b[0m  alpha_seg2", colored[a_col_idx + 1])


if __name__ == "__main__":
    unittest.main()
