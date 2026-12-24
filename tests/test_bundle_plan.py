#!/usr/bin/env python3
"""Bundle plan reconciliation, part line ranges, --part extraction, and raw boundary preservation."""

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


class TestBundlePlan(RunBlockTestCase):
    def test_unified_chars_chain_hierarchy_tabular_and_preamble(self):
        # 1. count_tokens / format_stats / Script: / format_start_bundle use chars
        sample = "hello 日本語\n"
        tok = self.mod.count_tokens(sample.encode("utf-8"))
        self.assertEqual(tok["chars"], len(sample))
        self.assertEqual(tok["bytes"], len(sample.encode("utf-8")))
        self.assertIn("10 chars", self.mod.format_stats(sample.encode("utf-8")))
        plan_sum = self.mod.summarize_script_actions("echo hello_f63\n", Path("/tmp"))
        self.assertIn("tokens", str(plan_sum["meta"]))

        # 2. Standalone ===== Rules ===== outside boundary markers does NOT create [text] Preamble,
        #    whereas real unframed preamble text DOES create [text] Preamble.
        nonce = "f63nonce"
        body_with_section_hdr = (
            "===== Rules =====\n"
            f"<!-- bundle:{nonce}:part {{\"kind\": \"rule\", \"id\": \"vitalio/run-block:run\", \"chain\": [\"vitalio/run-block\"]}} -->\n"
            "Rule body\n"
            f"<!-- bundle:{nonce}:end -->\n"
        )
        _, p_clean = self.mod.parse_bundle_fragments(body_with_section_hdr, boundary=nonce)
        self.assertEqual(p_clean["part_count"], 1)
        self.assertEqual([x["kind"] for x in p_clean["parts"]], ["rule"])

        body_with_real_preamble = (
            "===== Rules =====\n"
            "Actual unframed intro\n"
            f"<!-- bundle:{nonce}:part {{\"kind\": \"prompt\", \"chain\": []}} -->\n"
            "Prompt text\n"
            f"<!-- bundle:{nonce}:end -->\n"
        )
        _, p_pre = self.mod.parse_bundle_fragments(body_with_real_preamble, boundary=nonce)
        self.assertEqual(p_pre["part_count"], 2)
        self.assertEqual([x["kind"] for x in p_pre["parts"]], ["text", "prompt"])
        self.assertEqual(p_pre["parts"][0]["name"], "Preamble")

        # 3. Neutral chain hierarchy, prefix dedup, legacy fallback, and older meta.json bytes->chars fallback
        nested_body = (
            f"<!-- bundle:{nonce}:part {{\"kind\": \"rule\", \"id\": \"vitalio/run-block:run\", \"chain\": [\"vitalio/run-block\"]}} -->\n"
            + ("bash rule line\n" * 4)
            + f"<!-- bundle:{nonce}:end -->\n"
            + f"<!-- bundle:{nonce}:part {{\"kind\": \"rule\", \"id\": \"bundleA:r1\", \"chain\": [\"bundleA\", \"rulesetB\"]}} -->\n"
            + "sub rule 1\n"
            + f"<!-- bundle:{nonce}:end -->\n"
            + f"<!-- bundle:{nonce}:part {{\"kind\": \"rule\", \"id\": \"bundleA:r2\", \"chain\": [\"bundleA\", \"rulesetB\"]}} -->\n"
            + "sub rule 2\n"
            + f"<!-- bundle:{nonce}:end -->\n"
            + f"<!-- bundle:{nonce}:part {{\"kind\": \"cmd\", \"name\": \"git status -sb\", \"chain\": [], \"rc\": 0, \"ms\": 4}} -->\n"
            + "clean\n"
            + f"<!-- bundle:{nonce}:end -->\n"
            + f"<!-- bundle:{nonce}:part {{\"kind\": \"prompt\", \"name\": \"Prompt\", \"chain\": []}} -->\n"
            + ("very_long_unbroken_token_" * 4)
            + "\n"
            + f"<!-- bundle:{nonce}:end -->\n"
        )
        proj = self.tmp / "f63_proj"
        proj.mkdir()
        sessions = self.tmp / "f63_sessions"
        env = {**os.environ, "RUN_BLOCK_DIR": str(sessions), "RUN_BLOCK_CWD": str(proj)}
        bundle_in = (
            f"Bundle-Boundary: {nonce}\n"
            "Role: execute\n\n"
            + nested_body
        )
        r_start = self._run(
            [str(SCRIPT), "--start", "--session", "s1"],
            input=bundle_in,
            capture_output=True,
            text=True,
            cwd=str(proj),
            env=env,
            check=False,
        )
        self.assertEqual(r_start.returncode, 0, r_start.stderr)
        out_s = r_start.stdout
        self.assertRegex(out_s, r"│ Stats: .*\(6 parts\)\n╰")
        self.assertNotIn("│ Summary:", out_s)

        plan1 = self.mod.load_session_bundle_plan(sessions / "s1")
        assert plan1 is not None
        sum1_text = "\n".join(self.mod.format_bundle_parts_lines(plan1, max_width=100))
        self.assertIn("[header]  Session", sum1_text)
        self.assertNotIn("vitalio/run-block: vitalio/run-block:", sum1_text)
        self.assertIn("vitalio/run-block:run", sum1_text)
        self.assertIn("[bundle]  bundleA (2)", sum1_text)
        self.assertIn("[bundle]  └─ rulesetB (2)", sum1_text)
        self.assertIn("[cmd]     git status -sb", sum1_text)
        self.assertIn("[prompt]  Prompt", sum1_text)
        self.assertLess(sum1_text.index("vitalio/run-block:run"), sum1_text.index("[header]  Session"))
        self.assertLess(sum1_text.index("[header]  Session"), sum1_text.index("git status -sb"))

        with unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((100, 24))):
            det_box, _, _ = self.mod.format_clipboard_box(
                "s1/0", sessions / "s1" / "0", stats=self.mod.stats_line(sessions / "s1" / "0"), title_kind="START SESSION", bundle_details=True, sdir=sessions / "s1"
            )
        self.assertRegex(det_box, r"\(6 parts\)\n│\s+%\s+CHARS\s+~TOKENS\s+KIND\s+SOURCE")
        self.assertIn("[total]   6 parts", det_box)
        self.assertIn("├─ bundleA:r1", det_box)
        self.assertIn("└─ bundleA:r2", det_box)

        # Narrow terminal wraps ONLY the description column cleanly
        narrow_lines = self.mod.format_bundle_parts_lines(plan1, max_width=64)
        for ln in narrow_lines:
            self.assertLessEqual(self.mod.display_width(ln), 64, ln)
        self.assertTrue(any(ln.startswith("  " + " " * 30) for ln in narrow_lines))

        with unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((100, 24))):
            ed_box, _, _ = self.mod.format_clipboard_box(
                "s1/0", sessions / "s1" / "0", stats=self.mod.stats_line(sessions / "s1" / "0"), title_kind="START SESSION", edited=True, sdir=sessions / "s1"
            )
            self.assertRegex(ed_box, r"│ Stats: .*\(6 parts\) \(edited\)\n│\n│ -> Copy to clipboard\?")
            no_tok_box, _, _ = self.mod.format_clipboard_box(
                "s1/0", sessions / "s1" / "0", stats=None, title_kind="START SESSION", edited=False, sdir=sessions / "s1"
            )
            self.assertNotIn("│ Stats:", no_tok_box)
            self.assertNotIn("│ Summary", no_tok_box)

        # Missing top-level chars sums part chars (without falling back to bytes); empty group expands at root
        partial_plan = {
            "protocol": "boundary",
            "part_count": 2,
            "lines": 2,
            "gpt": 10,
            "claude": 12,
            "parts": [
                {"index": 1, "kind": "cmd", "name": "root_cmd", "group": "", "lines": 1, "chars": 20, "gpt": 5, "claude": 6, "share_pct": 50.0},
                {"index": 2, "kind": "rule", "id": "g:item", "group": "g", "lines": 1, "chars": 20, "gpt": 5, "claude": 6, "share_pct": 50.0},
            ],
            "warnings": [],
        }
        enriched = self.mod._enrich_bundle_plan(partial_plan)
        self.assertEqual(enriched["chars"], 40)
        self.assertEqual(enriched["parts"][0]["chars"], 20)
        self.assertEqual(
            self.mod._enrich_bundle_plan({"parts": [{"index": 1, "kind": "cmd", "bytes": 99}], "warnings": []})["parts"][0]["chars"],
            0,
        )
        leg_sum = "\n".join(self.mod.format_bundle_parts_lines(enriched, max_width=100))
        self.assertIn("[cmd]     root_cmd", leg_sum)
        self.assertIn("[bundle]  g:item", leg_sum)

        r_bp = self._run(
            [str(SCRIPT), "--bundle-plan", "s1"],
            capture_output=True,
            text=True,
            cwd=str(proj),
            env=env,
            check=False,
        )
        self.assertEqual(r_bp.returncode, 0, r_bp.stderr)
        self.assertIn("chars ·", r_bp.stdout)
        self.assertNotIn(" B ·", r_bp.stdout)

    def test_bundle_part_line_ranges_and_part_option(self):
        dup_hdr_text = "Session: s1\nTask: F101\nTitle: F101 plan\n\nF101\n"
        self.assertEqual(self.mod._body_line_offset(dup_hdr_text), 4)
        _, dup_plan = self.mod.parse_bundle_fragments("F101\n")
        rec_dup = self.mod.reconcile_bundle_plan(dup_plan, dup_hdr_text)
        self.assertEqual(rec_dup["parts"][1]["line_start"], 5)
        self.assertEqual(rec_dup["parts"][1]["line_end"], 5)
        import json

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
        rule_txt = "## Rule one\nline a\n\nline b\n"
        task_txt = "Do the task\n"

        # 1. Body-relative ranges (stdin mode) with collapsed blank lines
        _, body = self.mod.parse_stdin_preamble(stdin_text)
        clean, plan = self.mod.parse_bundle_fragments(body, boundary=nonce)
        self.assertEqual(plan["line_offset"], 0)
        self.assertEqual(
            [(p["line_start"], p["line_end"]) for p in plan["parts"]],
            [(1, 4), (5, 5)],
        )
        got = {
            p["name"]: self.mod.extract_bundle_part(plan, clean, p["index"])[1]
            for p in plan["parts"]
        }
        self.assertEqual(got, {"r1": rule_txt, "p1": task_txt})
        for p in plan["parts"]:
            self.assertNotIn("text", p)
            self.assertNotIn("body", p)

        # 2. Absolute ranges inside the final <session>/0 (headers + injected rule)
        with tempfile.TemporaryDirectory() as td:
            res = self.mod.format_start_bundle(
                "s1", stdin_body=stdin_text, work_dir=Path(td), sandbox_mode="off"
            )
        full = str(res["full"])
        plan_full = res["bundle_plan"]
        self.assertGreater(plan_full["line_offset"], 0)
        by_name = {p.get("name"): p for p in plan_full["parts"]}
        self.assertEqual(
            self.mod.extract_bundle_part(plan_full, full, by_name["r1"]["index"])[1], rule_txt
        )
        self.assertEqual(
            self.mod.extract_bundle_part(plan_full, full, by_name["p1"]["index"])[1], task_txt
        )
        # Reconciling twice must not shift ranges again
        again = self.mod.reconcile_bundle_plan(plan_full, full)
        self.assertEqual(
            [(p.get("line_start"), p.get("line_end")) for p in again["parts"]],
            [(p.get("line_start"), p.get("line_end")) for p in plan_full["parts"]],
        )
        with self.assertRaises(ValueError):
            self.mod.extract_bundle_part(plan_full, full, 99)

        # 3. Section fallback ranges
        _, plan_fb = self.mod.parse_bundle_fragments("===== A =====\nx\n\n===== B =====\ny\n")
        self.assertEqual(
            [(p["line_start"], p["line_end"]) for p in plan_fb["parts"]],
            [(1, 2), (4, 5)],
        )

        # 4. CLI: --bundle-plan / --show with --part
        with tempfile.TemporaryDirectory() as td:
            env = dict(os.environ)
            env.update({"RUN_BLOCK_DIR": td, "RUN_BLOCK_CLIPBOARD": "never", "RUN_BLOCK_HEADLESS": "1"})
            env.pop("IN_RUN_BLOCK", None)

            def run(*args, stdin=None):
                return self._run(
                    [str(SCRIPT), *args],
                    input=stdin,
                    capture_output=True,
                    text=True,
                    env=env,
                    check=False,
                )

            r_start = run("--start", "--session", "s1", stdin=stdin_text)
            self.assertEqual(r_start.returncode, 0, r_start.stderr)
            plan_json = json.loads(run("--bundle-plan", "s1", "--json").stdout)
            idx = {p.get("name"): p["index"] for p in plan_json["parts"]}
            for argv in (("--show", "s1"), ("--show", "s1/0")):
                with self.subTest(argv=argv):
                    r = run(*argv, "--part", str(idx["p1"]))
                    self.assertEqual((r.returncode, r.stdout), (0, task_txt), r.stderr)
                    self.assertIn(f"part {idx['p1']}/", r.stderr)
            r_latest = run("--show", "--part", str(idx["r1"]))
            self.assertEqual((r_latest.returncode, r_latest.stdout), (0, rule_txt), r.stderr)

            for argv in (
                ("--bundle-plan", "--part", "1"),
                ("--bundle-plan", "s1", "--part", "1"),
                ("--bundle-plan", "s1", "--part", "1", "--json"),
                ("--show", "s1", "--part", "99"),
                ("--show", "s1", "--part", "0"),
                ("--show", "s1/1", "--part", "1"),
                ("--show", "s1", "--part", "x"),
            ):
                with self.subTest(argv=argv):
                    r = run(*argv)
                    self.assertNotEqual(r.returncode, 0)
                    self.assertEqual(r.stdout, "")

            # 5. Legacy sessions without recorded ranges fail cleanly
            meta_path = Path(td) / "s1" / "meta.json"
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            for p in meta["bundle_plan"]["parts"]:
                p.pop("line_start", None)
                p.pop("line_end", None)
            meta["bundle_plan"].pop("line_offset", None)
            meta_path.write_text(json.dumps(meta), encoding="utf-8")
            r_legacy = run("--show", "s1", "--part", str(idx["p1"]))
            self.assertNotEqual(r_legacy.returncode, 0)
            self.assertEqual(r_legacy.stdout, "")
            self.assertIn("no recorded line range", r_legacy.stderr)

            # 6. Help and docs mention --part
            r_help = run("--help")
            self.assertEqual(r_help.returncode, 0)
            self.assertIn("--part N", r_help.stdout)
        self.assertIn("--part N", (ROOT / "README.md").read_text(encoding="utf-8"))
        self.assertNotIn("--part N", (ROOT / "agents/run.md").read_text(encoding="utf-8"))

    def test_bundle_raw_markup_preservation_on_edit_and_sandbox_off_omission(self):
        nonce = "bnd_edit_raw"
        stdin_text = (
            f"Bundle-Boundary: {nonce}\n"
            "Role: work\n"
            "Task: F69\n\n"
            f'<!-- bundle:{nonce}:part {{"kind":"rule","id":"pkg:r1","chain":["pkg","sub"]}} -->\n'
            "Rule 1 original text\n"
            f"<!-- bundle:{nonce}:end -->\n"
            f'<!-- bundle:{nonce}:part {{"kind":"rule","id":"pkg:r2","chain":["pkg","sub"]}} -->\n'
            "Rule 2 original text\n"
            f"<!-- bundle:{nonce}:end -->\n"
            f'<!-- bundle:{nonce}:part {{"kind":"prompt","name":"Prompt","chain":[]}} -->\n'
            "===== Prompt =====\n"
            "Initial prompt text\n"
            f"<!-- bundle:{nonce}:end -->\n"
        )
        self._assert_ok(self._run(["--start", "--session", "s_raw"], input=stdin_text))
        sdir = self.tmp / "s_raw"
        b0 = sdir / "0"
        b0_raw = sdir / "0.raw"
        self.assertTrue(b0.is_file())
        self.assertTrue(b0_raw.is_file())

        clean_initial = b0.read_text(encoding="utf-8")
        raw_initial = b0_raw.read_text(encoding="utf-8")
        self.assertNotIn(f"bundle:{nonce}", clean_initial)
        self.assertIn(f"<!-- bundle:{nonce}:part", raw_initial)
        self.assertNotIn("Sandbox:", clean_initial)
        self.assertNotIn("Sandbox:", raw_initial)
        self.assertEqual(self.mod.get_sandbox_mode(sdir), "off")

        # Session bundle without Sandbox: header defaults to off even if RUN_BLOCK_SANDBOX default setting is checked
        self.mod.set_session_bundle_header(sdir, "Sandbox", self.mod.format_sandbox_header("strict"))
        self.assertIn("Sandbox: strict", b0.read_text(encoding="utf-8"))
        self.assertIn("Sandbox: strict", b0_raw.read_text(encoding="utf-8"))
        self.assertEqual(self.mod.get_sandbox_mode(sdir), "strict")
        self.mod.set_session_bundle_header(sdir, "Sandbox", "off")
        self.assertNotIn("Sandbox:", b0.read_text(encoding="utf-8"))
        self.assertNotIn("Sandbox:", b0_raw.read_text(encoding="utf-8"))
        self.assertEqual(self.mod.get_sandbox_mode(sdir), "off")

        # Bundle stats and bundle_plan count clean text without boundary markup
        plan0 = self.mod.load_session_bundle_plan(sdir, b0)
        assert plan0 is not None
        self.assertEqual(plan0["protocol"], "boundary")
        self.assertEqual(plan0["chars"], len(clean_initial))
        self.assertLess(len(clean_initial), len(raw_initial))

    def test_start_session_editor_never_exposes_raw_markers_in_bundle(self):
        import io

        nonce = "bnd_edit_stage"
        marker = f"bundle:{nonce}"
        stdin_text = (
            f"Bundle-Boundary: {nonce}\n"
            "Role: work\n\n"
            f'<!-- bundle:{nonce}:part {{"kind":"rule","id":"pkg:r1","chain":["pkg"]}} -->\n'
            "Rule 1 original text\n"
            f"<!-- bundle:{nonce}:end -->\n"
            f'<!-- bundle:{nonce}:part {{"kind":"prompt","name":"Prompt","chain":[]}} -->\n'
            "===== Prompt =====\n"
            "Initial prompt text\n"
            f"<!-- bundle:{nonce}:end -->\n"
        )
        self._assert_ok(self._run(["--start", "--session", "s_stage"], input=stdin_text))
        sdir = self.tmp / "s_stage"
        b0 = sdir / "0"
        b0_raw = sdir / "0.raw"
        clean_initial = b0.read_text(encoding="utf-8")
        self.assertIn(marker, b0_raw.read_text(encoding="utf-8"))
        self.assertNotIn(marker, clean_initial)

        class _KeepOpen(io.StringIO):
            def close(self):
                pass

        def show(editor):
            keys = iter(["edit", "back"])
            with unittest.mock.patch.object(self.mod, "open_script_in_editor", side_effect=editor), \
                 unittest.mock.patch.object(self.mod, "_read_pager_key", side_effect=lambda *a, **k: next(keys)), \
                 unittest.mock.patch.object(self.mod, "_term_size", return_value=(100, 28)):
                return self.mod._show_info_fullscreen(
                    title_kind="START SESSION",
                    label="s_stage/0",
                    tty_r=io.StringIO(),
                    tty_w=_KeepOpen(),
                    sdir=sdir,
                    out_path=b0,
                    edit_target=b0,
                    allow_copy=True,
                )

        def unchanged_editor(p, _r, _w):
            self.assertNotEqual(p, b0)
            self.assertIn(marker, p.read_text(encoding="utf-8"))
            self.assertNotIn(marker, b0.read_text(encoding="utf-8"))

        show(unchanged_editor)
        self.assertEqual(b0.read_text(encoding="utf-8"), clean_initial)
        self.assertIn(marker, b0_raw.read_text(encoding="utf-8"))

        def interrupted_editor(p, _r, _w):
            p.write_text("garbage\n", encoding="utf-8")
            self.assertNotIn(marker, b0.read_text(encoding="utf-8"))
            raise KeyboardInterrupt

        try:
            show(interrupted_editor)
        except KeyboardInterrupt:
            pass
        self.assertEqual(b0.read_text(encoding="utf-8"), clean_initial)
        self.assertIn(marker, b0_raw.read_text(encoding="utf-8"))

        def modifying_editor(p, _r, _w):
            self.assertNotIn(marker, b0.read_text(encoding="utf-8"))
            p.write_text(p.read_text(encoding="utf-8").replace("Rule 1 original text", "Rule 1 edited text"), encoding="utf-8")

        show(modifying_editor)
        after_clean = b0.read_text(encoding="utf-8")
        after_raw = b0_raw.read_text(encoding="utf-8")
        self.assertNotIn(marker, after_clean)
        self.assertIn("Rule 1 edited text", after_clean)
        self.assertIn(marker, after_raw)
        self.assertIn("Rule 1 edited text", after_raw)
        plan = self.mod.load_session_bundle_plan(sdir, b0)
        assert plan is not None
        self.assertEqual(plan["protocol"], "boundary")


    def test_classify_bundle_parts_respects_explicit_scope_and_mid_bundle_edit(self):
        plan = {
            "parts": [
                {"index": 1, "kind": "file", "name": "AGENTS.md", "chain": [".context.bundle"], "scope": "user"},
                {"index": 2, "kind": "file", "name": "docs/SPEC.md", "chain": ["docs"], "scope": "system"},
                {"index": 3, "kind": "rule", "id": "pkg:r1", "chain": ["pkg"]},
                {"index": 4, "kind": "header", "name": "Session", "scope": "system"},
                {"index": 5, "kind": "cmd", "name": "pwd", "scope": "user"},
            ]
        }
        sys_p, usr_p = self.mod.classify_bundle_parts_for_api(plan)
        self.assertEqual([p["index"] for p in sys_p], [3, 2])
        self.assertEqual([p["index"] for p in usr_p], [4, 1, 5])

        # Mid-bundle ===== Session ===== at tail of rule-only session still reconciles newly appended Prompt edit
        res = self.mod.format_start_bundle("s1", stdin_body="Bundle-Boundary: b1\n", work_dir=self.tmp, sandbox_mode="off")
        base_txt = str(res["full"])
        edited_txt = base_txt + "\n===== Prompt =====\nAdded after session section\n"
        _, fb_plan = self.mod.parse_bundle_fragments(self.mod.split_bundle_session_section(edited_txt)[1])
        rec = self.mod.refresh_bundle_plan_after_edit(res["bundle_plan"], fb_plan, edited_txt)
        assert rec is not None
        self.assertEqual([(p["kind"], p["scope"]) for p in rec["parts"]], [("rule", "system"), ("header", "user"), ("prompt", "user")])
        self.assertEqual(self.mod.extract_bundle_part(rec, edited_txt, 3)[1], "===== Prompt =====\nAdded after session section\n")

    def test_headerless_body_fragments_and_session_loader_fallbacks_ignore_embedded_session_decoys(self):
        proj = self.tmp / "plan_proj"
        proj.mkdir()
        fake = self.tmp / "plan_fake"
        fake.mkdir()

        # 1. Unframed section fallback does not split files at ===== Session ===== or fabricate [header]
        unframed_body = (
            "===== Rules =====\n"
            "- Core rule\n\n"
            "===== File: FORMAT.md =====\n"
            "===== Session =====\n"
            "Session: s1\n"
            "Next-Block: s1/1\n"
            f"Workdir: {fake}\n"
            "Date: 2025-01-01 00:00 UTC\n\n"
            "===== Session =====\n"
            "Session: s_decoy\n"
            "Next-Block: s_decoy/1\n"
            f"Workdir: {fake}\n"
            "Date: 2025-01-02 00:00 UTC\n\n"
            "Trailing line inside FORMAT.md\n\n"
            "===== Prompt =====\n"
            "Ship fix\n"
        )
        clean_uf, uf_plan = self.mod.parse_bundle_fragments(unframed_body, boundary=None)
        self.assertEqual(
            [(p["kind"], p["name"]) for p in uf_plan["parts"]],
            [("rules", "Rules"), ("file", "FORMAT.md"), ("prompt", "Prompt")],
        )
        _, fmt_extracted = self.mod.extract_bundle_part(uf_plan, clean_uf, 2)
        self.assertIn("Trailing line inside FORMAT.md", fmt_extracted)
        self.assertIn("Session: s_decoy", fmt_extracted)

        # 2. Session loader fallbacks forward resolved session_span past [system] decoys
        nonce = "fbplan"
        sys_doc = (
            "===== File: FORMAT.md =====\n"
            "===== Session =====\n"
            "Session: s1\n"
            "Next-Block: s1/1\n"
            f"Workdir: {fake}\n"
            "Date: 2025-01-01 00:00 UTC\n\n"
            "===== Session =====\n"
            "Session: s_other\n"
            "Next-Block: s_other/1\n"
            f"Workdir: {fake}\n"
            "Date: 2025-01-02 00:00 UTC\n\n"
            "Doc tail.\n"
        )
        stdin_text = (
            "Bundle-Protocol: 1\n"
            f"Bundle-Boundary: {nonce}\n"
            "Role: work\n\n"
            f'<!-- bundle:{nonce}:part {{"kind":"file","name":"FORMAT.md","scope":"system"}} -->\n'
            + sys_doc
            + f"<!-- bundle:{nonce}:end -->\n"
            + f'<!-- bundle:{nonce}:part {{"kind":"prompt","name":"Prompt","scope":"user"}} -->\n'
            + "===== Prompt =====\nRun fallback checks.\n"
            + f"<!-- bundle:{nonce}:end -->\n"
        )
        sdir = self.tmp / "s1"
        res = self.mod.format_start_bundle("s1", stdin_body=stdin_text, work_dir=proj, sandbox_mode="strict")
        sdir.mkdir(parents=True, exist_ok=True)
        b0 = sdir / "0"
        b0.write_text(str(res["full"]), encoding="utf-8")
        orig_plan = res["bundle_plan"]
        self.mod.write_session_meta(sdir, list(res["stdin_headers"]), bundle_plan=orig_plan)

        # 2a. Legacy bundle_plan without a header part (_enrich_bundle_plan)
        legacy_no_hdr = dict(orig_plan)
        legacy_no_hdr["parts"] = [dict(p) for p in orig_plan["parts"] if p.get("kind") != "header"]
        self.mod.update_session_meta(sdir, bundle_plan=legacy_no_hdr)
        enriched = self.mod.load_session_bundle_plan(sdir, b0)
        assert enriched is not None
        hdr_p = next(p for p in enriched["parts"] if p["kind"] == "header")
        _, hdr_txt = self.mod.extract_bundle_part(enriched, b0.read_text(encoding="utf-8"), hdr_p["index"])
        self.assertIn(f"Workdir: {proj}", hdr_txt)
        self.assertNotIn(f"Workdir: {fake}", hdr_txt)

        # 2b. Missing bundle_plan in meta.json (load_session_bundle_plan fallback)
        self.mod.update_session_meta(sdir, bundle_plan=None)
        fb_loaded = self.mod.load_session_bundle_plan(sdir, b0)
        assert fb_loaded is not None
        self.assertEqual([p["kind"] for p in fb_loaded["parts"]].count("header"), 1)
        fb_hdr = next(p for p in fb_loaded["parts"] if p["kind"] == "header")
        _, fb_hdr_txt = self.mod.extract_bundle_part(fb_loaded, b0.read_text(encoding="utf-8"), fb_hdr["index"])
        self.assertIn(f"Workdir: {proj}", fb_hdr_txt)

        # 2c. refresh_bundle_plan_meta fallback without 0.raw
        self.mod.refresh_bundle_plan_meta(sdir, b0)
        refreshed = self.mod.load_session_bundle_plan(sdir, b0)
        assert refreshed is not None
        ref_hdr = next(p for p in refreshed["parts"] if p["kind"] == "header")
        _, ref_hdr_txt = self.mod.extract_bundle_part(refreshed, b0.read_text(encoding="utf-8"), ref_hdr["index"])
        self.assertIn(f"Workdir: {proj}", ref_hdr_txt)


    def test_split_bundle_by_scope_preserves_bash_rule_and_handles_edge_cases(self):
        nonce = "scope142"
        _, bash_rule = self.mod.get_embedded_block_rule()
        _, api_rule = self.mod.get_embedded_api_rule()
        bundle_in = (
            "Bundle-Protocol: 1\n"
            f"Bundle-Boundary: {nonce}\n"
            "Role: work\nTask: F142\n\n"
            "===== Rules =====\n"
            f'<!-- bundle:{nonce}:part {{"kind":"rule","id":"pkg:core","chain":["pkg"],"scope":"system"}} -->\n'
            "- Core rule.\n"
            f"<!-- bundle:{nonce}:end -->\n\n"
            f'<!-- bundle:{nonce}:part {{"kind":"file","name":"AGENTS.md","chain":[".context.bundle"],"scope":"system"}} -->\n'
            "===== File: AGENTS.md =====\nRoot agents.\n"
            f"<!-- bundle:{nonce}:end -->\n\n"
            f'<!-- bundle:{nonce}:part {{"kind":"file","name":"notes.txt","scope":"user"}} -->\n'
            "===== File: notes.txt =====\nUser notes.\n"
            f"<!-- bundle:{nonce}:end -->\n\n"
            f'<!-- bundle:{nonce}:part {{"kind":"prompt","name":"Prompt","scope":"user"}} -->\n'
            "===== Prompt =====\nCheck split.\n"
            f"<!-- bundle:{nonce}:end -->\n"
        )
        res = self.mod.format_start_bundle("s1", stdin_body=bundle_in, work_dir=self.tmp, sandbox_mode="off")
        sdir = self.tmp / "s1"
        sdir.mkdir(parents=True, exist_ok=True)
        b0_path = sdir / "0"
        b0_text = str(res["full"])
        b0_path.write_text(b0_text, encoding="utf-8")
        self.mod.write_session_meta(sdir, list(res["stdin_headers"]), bundle_plan=res["bundle_plan"])

        # Default preserves embedded Bash rule untouched and sets swapped_embedded_rule=False
        default_split = self.mod.split_bundle_by_scope(sdir)
        self.assertFalse(default_split["swapped_embedded_rule"])
        self.assertEqual(default_split["system"].count(bash_rule), 1)
        self.assertNotIn(api_rule, default_split["system"])
        self.assertIn("===== File: AGENTS.md =====", default_split["system"])
        self.assertNotIn("Session: s1", default_split["system"])
        self.assertNotIn("Task: F142", default_split["system"])
        self.assertIn("===== Session =====", default_split["user"])
        self.assertIn("Session: s1", default_split["user"])
        self.assertIn("Task: F142", default_split["user"])
        self.assertIn("User notes.", default_split["user"])
        self.assertIn("Check split.", default_split["user"])
        sys_prefix, usr_suffix = b0_text.split("\n\n===== Session =====\n", 1)
        self.assertEqual(default_split["system"], sys_prefix)
        self.assertEqual(default_split["user"], "===== Session =====\n" + usr_suffix.rstrip("\n"))

        # Explicit rule swap matches the api_tool transport split
        swapped_split = self.mod.split_bundle_by_scope(
            sdir,
            bash_rule_text=bash_rule,
            api_rule_text=api_rule,
        )
        api_split = self.mod.split_bundle_scope_for_transport(sdir, "api_tool")
        self.assertEqual(swapped_split, api_split)
        self.assertTrue(swapped_split["swapped_embedded_rule"])

        # Missing bundle_plan in meta.json falls back cleanly
        self.mod.update_session_meta(sdir, bundle_plan=None)
        fb_split = self.mod.split_bundle_by_scope(sdir)
        self.assertEqual(fb_split["system"], default_split["system"])
        self.assertEqual(fb_split["user"], default_split["user"])

        # Empty system section and empty user section
        user_only_text = "===== Prompt =====\nOnly user.\n"
        user_only_plan = {
            "parts": [
                {"index": 1, "kind": "prompt", "name": "Prompt", "scope": "user", "line_start": 1, "line_end": 2}
            ]
        }
        uo_split = self.mod.split_bundle_by_scope(bundle_text=user_only_text, bundle_plan=user_only_plan)
        self.assertEqual(uo_split["system"], "")
        self.assertEqual(uo_split["system_blocks"], [])
        self.assertEqual(uo_split["system_parts"], [])
        self.assertEqual(uo_split["user"], "===== Prompt =====\nOnly user.")

        sys_only_text = "===== Rules =====\n- Only system.\n"
        sys_only_plan = {
            "parts": [
                {"index": 1, "kind": "rules", "name": "Rules", "scope": "system", "line_start": 1, "line_end": 2}
            ]
        }
        so_split = self.mod.split_bundle_by_scope(bundle_text=sys_only_text, bundle_plan=sys_only_plan)
        self.assertEqual(so_split["user"], "")
        self.assertEqual(so_split["user_parts"], [])
        self.assertEqual(so_split["system"], "===== Rules =====\n- Only system.")

        # Explicit error when neither sdir nor bundle_text is given
        with self.assertRaises(ValueError):
            self.mod.split_bundle_by_scope()


if __name__ == "__main__":
    unittest.main()
