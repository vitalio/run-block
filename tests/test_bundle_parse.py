#!/usr/bin/env python3
"""Bundle-* transport headers, fragment parsing, embedded block rules, deduplication, and warnings."""

import contextlib
import io
import os
import unittest
import unittest.mock

try:
    from tests.helpers import SCRIPT, RunBlockTestCase
except ImportError:
    from helpers import SCRIPT, RunBlockTestCase  # type: ignore[no-redef]


class TestBundleParse(RunBlockTestCase):
    def test_bundle_input_protocol_headers_and_fragment_parser(self):
        # 1. Header filtering: Bundle-* never forwarded to <session>/0; non-transport headers
        #    are forwarded by default without overriding Session, Next-Block, Workdir, Sandbox, or Date.
        proj = self.tmp / "f46_proj"
        proj.mkdir()
        sessions = self.tmp / "f46_sessions"
        env = {**os.environ, "RUN_BLOCK_DIR": str(sessions), "RUN_BLOCK_CWD": str(proj)}
        nonce = "deadbeef1234"
        cmd_prefix = chr(36)

        bundle_payload = (
            "Bundle-Command: context role=execute task=F46\n"
            f"Bundle-Boundary: {nonce}\n"
            "Bundle-Protocol: 1\n"
            "Session: fake_session\n"
            "Next-Block: fake_session/99\n"
            "Workdir: /nonexistent/hijack\n"
            "Sandbox: strict\n"
            "Date: 1999-01-01 00:00 UTC\n"
            "Component: Parser\n"
            "Role: execute\n"
            "Task: F46\n\n"
            f"<!-- bundle:{nonce}:part {{\"kind\": \"rule\", \"id\": \"vitalio/run-block:run\", \"group\": \"vitalio/run-block\", \"via\": \"vitalio/run-block\"}} -->\n"
            "## Terminal blocks\n"
            "Rule body line 2\n"
            f"<!-- bundle:{nonce}:end -->\n"
            f"<!-- bundle:{nonce}:part {{\"kind\": \"cmd\", \"name\": \"git status -sb\", \"group\": \".context.bundle\", \"via\": \".context.bundle\", \"rc\": 0, \"ms\": 7}} -->\n"
            f"===== {cmd_prefix} git status -sb =====\n"
            "## main...origin/main\n"
            f"<!-- bundle:{nonce}:end -->\n\n"
            f"<!-- bundle:{nonce}:part {{\"kind\": \"file\", \"name\": \"AGENTS.md\", \"group\": \"local\", \"via\": \".context.bundle\"}} -->\n"
            f"===== {cmd_prefix} cat AGENTS.md =====\n"
            "# Rules\n"
            "<!-- bundle:other_nonce:part {\"kind\": \"literal\"} -->\n"
            f"<!-- bundle:{nonce}:end -->\n\n"
            f"<!-- bundle:{nonce}:part {{\"kind\": \"prompt\", \"group\": \"cli\", \"via\": \"cli\"}} -->\n"
            "===== Prompt =====\n"
            "Implement F46\n"
            f"<!-- bundle:{nonce}:end -->\n"
        )

        r_start = self._run(
            [str(SCRIPT)],
            input=bundle_payload,
            capture_output=True,
            text=True,
            cwd=str(proj),
            env=env,
            check=False,
        )
        self.assertEqual(r_start.returncode, 0, r_start.stderr)

        b0 = (sessions / "s1" / "0").read_text(encoding="utf-8")
        # Core headers cannot be overridden by stdin preamble; Sandbox: off is omitted
        self.assertIn("Session: s1\n", b0)
        self.assertIn("Next-Block: s1/1\n", b0)
        self.assertIn(f"Workdir: {proj.resolve()}\n", b0)
        self.assertNotIn("Sandbox:", b0)
        self.assertNotIn("fake_session", b0)
        self.assertNotIn("/nonexistent/hijack", b0)
        self.assertNotIn("1999-01-01", b0)
        # Bundle-* transport headers never appear in <session>/0
        self.assertNotIn("Bundle-Command:", b0)
        self.assertNotIn("Bundle-Boundary:", b0)
        self.assertNotIn("Bundle-Protocol:", b0)
        # Non-transport, non-reserved headers appear in <session>/0
        self.assertIn("Component: Parser\n", b0)
        self.assertIn("Role: execute\n", b0)
        self.assertIn("Task: F46\n", b0)
        # Matching boundary markers are stripped, non-matching inner comment preserved
        self.assertNotIn(f"bundle:{nonce}:", b0)
        self.assertIn("<!-- bundle:other_nonce:part", b0)
        self.assertIn("## Terminal blocks\nRule body line 2\n", b0)
        self.assertIn("Implement F46", b0)

        # meta.json keeps all headers and structured bundle_plan without raw text bodies
        meta = self.mod.read_session_meta(sessions / "s1")
        hdr_dict = dict(meta["headers"])
        self.assertEqual(hdr_dict.get("Bundle-Boundary"), nonce)
        self.assertEqual(hdr_dict.get("Bundle-Protocol"), "1")

        plan = meta.get("bundle_plan")
        self.assertIsInstance(plan, dict)
        self.assertEqual(plan["protocol"], "boundary")
        self.assertEqual(plan["boundary"], nonce)
        self.assertEqual(plan["part_count"], 5)
        parts = plan["parts"]
        self.assertEqual([p["kind"] for p in parts], ["rule", "file", "header", "cmd", "prompt"])
        self.assertEqual([p["scope"] for p in parts], ["system", "system", "user", "user", "user"])
        self.assertEqual(parts[0]["id"], "vitalio/run-block:run")
        self.assertEqual(parts[0]["name"], "vitalio/run-block:run")
        self.assertEqual(parts[1]["name"], "AGENTS.md")
        self.assertEqual(parts[2]["name"], "Session")
        self.assertEqual(parts[2]["index"], 3)
        self.assertEqual(parts[3]["rc"], 0)
        self.assertEqual(parts[3]["ms"], 7)
        for p in parts:
            self.assertNotIn("body", p)
            self.assertNotIn("text", p)
            self.assertGreater(p["lines"], 0)
            self.assertGreater(p["bytes"], 0)
            self.assertGreater(p["gpt"], 0)
            self.assertGreater(p["claude"], 0)
            self.assertGreater(p["share_pct"], 0.0)
        self.assertNotIn("header", plan)
        self.assertAlmostEqual(sum(p["share_pct"] for p in parts), 100.0, delta=0.5)
        self.assertEqual(plan["chars"], sum(p["chars"] for p in parts))
        self.assertEqual(plan["bytes"], sum(p["bytes"] for p in parts))
        self.assertEqual(plan["lines"], sum(p["lines"] for p in parts))
        self.assertEqual(plan["chars"], len(b0))

        # 2. Export-driven default forwards non-Bundle non-reserved headers
        exp_default = self.mod.filter_exposed_headers([
            ("Bundle-Name", "todo"),
            ("Bundle-Command", "todo F95 | context"),
            ("Bundle-Protocol", "1"),
            ("Workdir", "/tmp"),
            ("Role", "work"),
            ("Task", "F95"),
            ("Title", "Drop Windows and accept export headers"),
            ("Empty-Header", "   "),
        ])
        self.assertEqual(
            exp_default,
            [
                ("Role", "work"),
                ("Task", "F95"),
                ("Title", "Drop Windows and accept export headers"),
            ],
        )
        self.assertEqual(
            self.mod.extract_bundle_transport_headers([("Bundle-Name", "todo"), ("Task", "F95")]),
            {"bundle-name": "todo"},
        )
        self.assertTrue(self.mod.is_bundle_transport_header("Bundle-Name"))

        # 3. Fallback to ===== ... ===== section splitting when no Bundle-Boundary is present
        sec_body = (
            "===== Rules =====\n"
            "Rule A\n\n"
            f"===== {cmd_prefix} git status -sb =====\n"
            "## main\n\n"
            "===== File: README.md =====\n"
            "# Title\n\n"
            "===== Prompt =====\n"
            "Do work\n"
        )
        clean_sec, sec_plan = self.mod.parse_bundle_fragments(sec_body, boundary=None)
        self.assertEqual(clean_sec, sec_body.strip())
        self.assertEqual(sec_plan["protocol"], "sections")
        self.assertIsNone(sec_plan["boundary"])
        self.assertEqual(sec_plan["part_count"], 4)
        self.assertEqual(
            [(p["kind"], p.get("name")) for p in sec_plan["parts"]],
            [
                ("rules", "Rules"),
                ("cmd", "git status -sb"),
                ("file", "README.md"),
                ("prompt", "Prompt"),
            ],
        )

        # 4. Plain bundle without boundary and without headers injects Rules + Prompt into meta.json
        r_plain = self._run(
            [str(SCRIPT), "--start", "--session", "s2"],
            input="Plain prompt without headers or sections\n",
            capture_output=True,
            text=True,
            cwd=str(proj),
            env=env,
            check=False,
        )
        self.assertEqual(r_plain.returncode, 0, r_plain.stderr)
        meta2 = self.mod.read_session_meta(sessions / "s2")
        self.assertNotIn("headers", meta2)
        self.assertEqual(meta2["bundle_plan"]["protocol"], "sections")
        self.assertEqual(meta2["bundle_plan"]["part_count"], 3)
        self.assertEqual(
            [(part["kind"], part["name"], part["scope"]) for part in meta2["bundle_plan"]["parts"]],
            [("rules", "Rules", "system"), ("header", "Session", "user"), ("prompt", "Prompt", "user")],
        )

        # 5. Editing <session>/0 refreshes bundle_plan in meta.json via refresh_bundle_meta
        b0_path = sessions / "s1" / "0"
        b0_path.write_text(
            "Session: s1\nNext-Block: s1/1\nWorkdir: /tmp\nSandbox: off\nDate: 2026-11-18 08:00 UTC\n\n"
            "===== Prompt =====\nUpdated body line 1\nUpdated body line 2\n",
            encoding="utf-8",
        )
        self.mod.refresh_bundle_meta(b0_path)
        meta_after = self.mod.read_session_meta(sessions / "s1")
        self.assertEqual(meta_after["bundle_plan"]["protocol"], "sections")
        self.assertEqual(meta_after["bundle_plan"]["part_count"], 2)
        self.assertEqual(dict(meta_after["headers"]).get("Bundle-Boundary"), nonce)

    def test_bundle_protocol_header_and_canonical_prompt_fragments(self) -> None:
        nonce = "tcnonce77"
        hdrs = [("Bundle-Name", "context"), ("Bundle-Protocol", "1"), ("Bundle-Boundary", nonce), ("Role", "work")]
        self.assertEqual(self.mod.extract_bundle_transport_headers(hdrs).get("bundle-name"), "context")
        self.assertEqual(self.mod.get_bundle_protocol(hdrs), "1")
        self.assertIsNone(self.mod.get_bundle_protocol([("Role", "work")]))
        self.assertEqual(self.mod.get_bundle_boundary(hdrs), nonce)
        self.assertEqual(self.mod.filter_exposed_headers(hdrs), [("Role", "work")])
        self.assertEqual(self.mod.CANONICAL_FRAGMENT_KINDS, ("rule", "file", "cmd", "prompt"))
        self.assertFalse(hasattr(self.mod, "LEGACY_FRAGMENT_KIND_ALIASES"))
        self.assertFalse(hasattr(self.mod, "PROMPT_FRAGMENT_KINDS"))
        self.assertFalse(hasattr(self.mod, "BUNDLE_EXPOSE_HEADER"))
        self.assertFalse(hasattr(self.mod, "BUNDLE_HIDE_HEADER"))

        # 1. Supported protocol is silent; unsupported protocol warns on stderr
        err_ok = io.StringIO()
        with contextlib.redirect_stderr(err_ok):
            self.mod.format_start_bundle("s1", stdin_body="Bundle-Protocol: 1\n\nbody\n", work_dir=self.tmp)
        self.assertEqual(err_ok.getvalue(), "")
        err_bad = io.StringIO()
        with contextlib.redirect_stderr(err_bad):
            self.mod.format_start_bundle("s1", stdin_body="Bundle-Protocol: 9\n\nbody\n", work_dir=self.tmp)
        self.assertIn("unsupported Bundle-Protocol: 9", err_bad.getvalue())

        # 2. Canonical file/prompt kinds: upstream prompt fragments (with non-empty chain)
        #    stay distinct from the trailing root user Prompt part
        body = (
            f"<!-- bundle:{nonce}:part {{\"kind\": \"file\", \"name\": \"extra.md\", \"chain\": [\".context.bundle\"]}} -->\n"
            "included file line\n"
            f"<!-- bundle:{nonce}:end -->\n"
            f"<!-- bundle:{nonce}:part {{\"kind\": \"prompt\", \"name\": \"repo state\", \"chain\": [\".context.bundle\"]}} -->\n"
            "context line\n"
            f"<!-- bundle:{nonce}:end -->\n"
            f"<!-- bundle:{nonce}:part {{\"kind\": \"prompt\", \"name\": \"F1\", \"chain\": [\"todo\"]}} -->\n"
            "task line\n"
            f"<!-- bundle:{nonce}:end -->\n"
            f"<!-- bundle:{nonce}:part {{\"kind\": \"prompt\", \"name\": \"F2\", \"chain\": [\"todo\"]}} -->\n"
            "upstream prompt line\n"
            f"<!-- bundle:{nonce}:end -->\n"
        )
        merged = self.mod.inject_embedded_prompt(body, prompt="cli note", boundary=nonce)
        clean, plan = self.mod.parse_bundle_fragments(merged, boundary=nonce)
        self.assertEqual([p["kind"] for p in plan["parts"]], ["file", "prompt", "prompt", "prompt", "prompt"])
        self.assertEqual(
            [(p["name"], p.get("chain", [])) for p in plan["parts"]],
            [
                ("extra.md", [".context.bundle"]),
                ("repo state", [".context.bundle"]),
                ("F1", ["todo"]),
                ("F2", ["todo"]),
                ("Prompt", []),
            ],
        )
        self.assertLess(clean.index("upstream prompt line"), clean.index("===== Prompt ====="))
        self.assertLess(clean.index("===== Prompt ====="), clean.index("cli note"))
        self.assertEqual(
            [p["kind"] for p in plan["parts"]],
            ["file", "prompt", "prompt", "prompt", "prompt"],
        )
        self.assertEqual(plan["warnings"], [])

        # Appending a follow-up prompt note merges into the trailing root Prompt part
        merged2 = self.mod.inject_embedded_prompt(merged, prompt="second user note", boundary=nonce)
        clean2, plan2 = self.mod.parse_bundle_fragments(merged2, boundary=nonce)
        self.assertEqual(len(plan2["parts"]), 5)
        self.assertEqual(plan2["parts"][-1]["name"], "Prompt")
        self.assertEqual(plan2["parts"][-1].get("chain", []), [])
        self.assertIn("cli note\n\nsecond user note", clean2)

        # Appending a prompt note when the last part is an upstream prompt (non-empty chain) creates a new root Prompt part
        upstream_only = (
            f"<!-- bundle:{nonce}:part {{\"kind\": \"prompt\", \"name\": \"F96\", \"chain\": [\"todo\"]}} -->\n"
            "===== Prompt =====\n"
            "Task prompt from todo\n"
            f"<!-- bundle:{nonce}:end -->\n"
        )
        with_note = self.mod.inject_embedded_prompt(upstream_only, prompt="user addition", boundary=nonce)
        _, note_plan = self.mod.parse_bundle_fragments(with_note, boundary=nonce)
        self.assertEqual(
            [(p["kind"], p["name"], p.get("chain", [])) for p in note_plan["parts"]],
            [
                ("prompt", "F96", ["todo"]),
                ("prompt", "Prompt", []),
            ],
        )

        # refresh_bundle_plan_after_edit preserves upstream prompt parts and appends/updates only trailing root Prompt
        prev_with_hdr = self.mod.reconcile_bundle_plan(
            self.mod.parse_bundle_fragments(upstream_only, boundary=nonce)[1],
            "Session: s1\n\n===== Prompt =====\nTask prompt from todo\n",
        )
        edited_text = (
            "Session: s1\n\n"
            "===== Prompt =====\n"
            "Task prompt from todo\n\n"
            "===== Prompt =====\n"
            "user addition\n"
        )
        _, fallback_parsed = self.mod.parse_bundle_fragments(
            "===== Prompt =====\nTask prompt from todo\n\n===== Prompt =====\nuser addition\n"
        )
        reconciled = self.mod.refresh_bundle_plan_after_edit(prev_with_hdr, fallback_parsed, edited_text)
        self.assertIsNotNone(reconciled)
        assert reconciled is not None
        self.assertEqual(
            [(p["kind"], p["name"], p.get("chain", [])) for p in reconciled["parts"]],
            [
                ("header", "Headers & spacing", []),
                ("prompt", "F96", ["todo"]),
                ("prompt", "Prompt", []),
            ],
        )

        # 3. Empty canonical prompt fragments are flagged with fragment_empty;
        #    removed legacy aliases (ruleset, include, task, context) are not aliased or in _BUNDLE_TAG_ROLES
        empty_body = (
            f"<!-- bundle:{nonce}:part {{\"kind\": \"prompt\", \"name\": \"F2\"}} -->\n"
            f"<!-- bundle:{nonce}:end -->\n"
        )
        _, empty_plan = self.mod.parse_bundle_fragments(empty_body, boundary=nonce)
        self.assertEqual([w["code"] for w in empty_plan["warnings"]], ["fragment_empty"])
        self.assertIn("prompt fragment 'F2' is empty", empty_plan["warnings"][0]["message"])
        for removed_kind in ("ruleset", "include", "task", "context"):
            with self.subTest(removed_kind=removed_kind):
                self.assertEqual(self.mod.normalize_fragment_kind(removed_kind), removed_kind)
                self.assertNotIn(removed_kind, self.mod._BUNDLE_TAG_ROLES)

    def test_embedded_rules_require_intent_in_reasoning(self):
        for name, rule in (
            ("block", self.mod.EMBEDDED_RULE_BASH),
            ("tool", self.mod.EMBEDDED_RULE_API),
        ):
            with self.subTest(rule=name):
                flat = " ".join(rule.split())
                self.assertEqual(flat.count("state its intent in 1-3 short sentences"), 1)
                self.assertEqual(flat.count("what is being corrected"), 1)
                self.assertEqual(flat.count("`START STEP`"), 1)
                self.assertEqual(flat.count("`<step>/plan.md`"), 1)
                self.assertNotIn("CRITICAL", rule)
                self.assertNotIn("do NOT", rule)
                for ln in rule.splitlines():
                    self.assertLessEqual(len(ln), 80, msg=ln)

    def test_embedded_tool_rule_step_refs_and_declined_steps(self):
        rule = self.mod.EMBEDDED_RULE_API
        self.assertNotEqual(rule, "__EMBEDDED_RULE_API__")
        self.assertEqual(rule.count("\n- Step refs: "), 1)
        self.assertEqual(rule.count("\n- Declined steps: "), 1)
        self.assertEqual(rule.count("\n- One call per turn: "), 1)
        self.assertIn("Never emit parallel tool calls.", " ".join(rule.split()))
        self.assertEqual(rule.count("--done"), 0)
        self.assertEqual(rule.count("last_step + 1"), 0)
        for ln in rule.splitlines():
            with self.subTest(line=ln):
                self.assertLessEqual(len(ln), 80)

    def test_embedded_block_rules_injection_dedup_and_tty_bare_start(self):
        # 1. Built ./run embeds run.md without '# Description:' lines
        built_text = SCRIPT.read_text(encoding="utf-8")
        self.assertNotIn('EMBEDDED_RULE_BASH = "__EMBEDDED_RULE_BASH__"', built_text)
        self.assertFalse(hasattr(self.mod, "EMBEDDED_RULE_PWSH"))
        self.assertIn("## Terminal blocks (`{{cmd:run}}`)", self.mod.EMBEDDED_RULE_BASH)
        self.assertFalse(self.mod.EMBEDDED_RULE_BASH.startswith("# Description:"))
        flat_rule = " ".join(self.mod.EMBEDDED_RULE_BASH.split())
        self.assertEqual(
            flat_rule.count(
                "Never glue prose to a closing fence line or emit prose after the block. "
                "Either causes trailing blocks to be discarded."
            ),
            1,
        )
        self.assertNotIn("--bundle-plan", flat_rule)
        self.assertNotIn("ingest a full reply", flat_rule)
        self.assertNotIn("Session completion & handoff", flat_rule)
        self.assertNotIn("to initialize a new session", flat_rule)
        self.assertIn("- Session completion (`[<session>] DONE`):", self.mod.EMBEDDED_RULE_BASH)
        self.assertIn("bounded by single-turn output budget", flat_rule)
        self.assertIn("roughly `> 150-200` script lines", flat_rule)
        self.assertIn("mid-block output token truncation", flat_rule)
        self.assertIn("concludes the current autonomous step chain", flat_rule)
        self.assertIn("continuing sequentially from `<session>/<last_step + 1>`", flat_rule)
        self.assertIn("Never pass `-y` or `--yes` on a `{{cmd:run}}` command line.", flat_rule)
        self.assertTrue(all(len(ln) <= 80 for ln in self.mod.EMBEDDED_RULE_BASH.splitlines()))

        # 2. prog_name() substitution in embedded run rule ({{cmd:run}})
        saved_argv0 = self.mod.sys.argv[0]
        try:
            self.mod.sys.argv[0] = "/usr/local/bin/rxb"
            rid_bash, rtxt_bash = self.mod.get_embedded_block_rule()
            self.assertEqual(rid_bash, "vitalio/run-block:run")
            self.assertIn("## Terminal blocks (`rxb`)", rtxt_bash)
            self.assertIn("rxb s1/1 <<'RUN_BLOCK'", rtxt_bash)
            self.assertNotIn("{{cmd:run}}", rtxt_bash)
        finally:
            self.mod.sys.argv[0] = saved_argv0

        proj = self.tmp / "f66_proj"
        proj.mkdir()
        nonce = "f66nonce"

        # 3. Bundle-Boundary: ignores decoy '===== Rules =====' inside a part, prepends top-level Rules before first part
        decoy_body = (
            f"<!-- bundle:{nonce}:part {{\"kind\": \"file\", \"name\": \"README.md\", \"chain\": [\"files\"]}} -->\n"
            "===== Rules =====\nDecoy section inside file\n"
            f"<!-- bundle:{nonce}:end -->\n"
            f"<!-- bundle:{nonce}:part {{\"kind\": \"prompt\", \"chain\": []}} -->\n"
            "===== Prompt =====\nImplement F66\n"
            f"<!-- bundle:{nonce}:end -->\n"
        )
        res_prepend = self.mod.format_start_bundle(
            "s1",
            stdin_body=f"Bundle-Boundary: {nonce}\n\n{decoy_body}",
            work_dir=proj,
        )
        full_prepend = str(res_prepend["full"])
        self.assertTrue(full_prepend.startswith("===== Rules =====\n## Terminal blocks (`"))
        self.assertLess(full_prepend.index("## Terminal blocks (`"), full_prepend.index("===== Session ====="))
        self.assertLess(full_prepend.index("===== Session ====="), full_prepend.index("Decoy section inside file"))
        plan_prepend = res_prepend["bundle_plan"]
        assert isinstance(plan_prepend, dict)
        p0 = plan_prepend["parts"][0]
        self.assertEqual(p0["kind"], "rule")
        self.assertEqual(p0["id"], "vitalio/run-block:run")
        self.assertEqual(p0["chain"], ["vitalio/run-block"])
        self.assertEqual(p0["scope"], "system")
        self.assertEqual(plan_prepend["parts"][1]["kind"], "header")
        self.assertEqual(plan_prepend["parts"][1]["name"], "Session")
        self.assertEqual(plan_prepend["parts"][1]["scope"], "user")

        # 4. Bundle-Boundary: inserts into top-level '===== Rules =====' outside parts
        top_rules_body = (
            "===== Rules =====\n"
            f"<!-- bundle:{nonce}:part {{\"kind\": \"rule\", \"id\": \"other:r1\", \"chain\": [\"other\"]}} -->\n"
            "Other project rule\n"
            f"<!-- bundle:{nonce}:end -->\n"
        )
        res_top_rules = self.mod.format_start_bundle(
            "s2",
            stdin_body=f"Bundle-Boundary: {nonce}\n\n{top_rules_body}",
            work_dir=proj,
        )
        full_top_rules = str(res_top_rules["full"])
        self.assertEqual(full_top_rules.count("===== Rules ====="), 1)
        self.assertLess(full_top_rules.index("## Terminal blocks (`"), full_top_rules.index("Other project rule"))

        # 5. Fallback mode without Bundle-Boundary: leading Rules vs plain prompt wrapping
        res_fb_rules = self.mod.format_start_bundle(
            "s3",
            stdin_body="===== Rules =====\nCustom rule\n\n===== Prompt =====\nDo task\n",
            work_dir=proj,
        )
        full_fb_rules = str(res_fb_rules["full"])
        self.assertEqual(full_fb_rules.count("===== Rules ====="), 1)
        self.assertLess(full_fb_rules.index("## Terminal blocks (`"), full_fb_rules.index("Custom rule"))
        self.assertIn("===== Prompt =====\nDo task", full_fb_rules)

        res_fb_plain = self.mod.format_start_bundle(
            "s4",
            stdin_body="Unlabeled user request\n",
            work_dir=proj,
        )
        full_fb_plain = str(res_fb_plain["full"])
        self.assertIn("===== Rules =====\n## Terminal blocks (`", full_fb_plain)
        self.assertIn("\n\n===== Prompt =====\nUnlabeled user request\n", full_fb_plain)

        # 6. Deduplication against existing vitalio/run-block:run parts and '## Terminal blocks (' headings
        new_part_body = (
            f"<!-- bundle:{nonce}:part {{\"kind\": \"rule\", \"id\": \"vitalio/run-block:run\", \"chain\": [\"vitalio/run-block\"]}} -->\n"
            "New run rule without standard heading\n"
            f"<!-- bundle:{nonce}:end -->\n"
        )
        res_dedup_new = self.mod.format_start_bundle(
            "s5_new",
            stdin_body=f"Bundle-Boundary: {nonce}\n\n{new_part_body}",
            work_dir=proj,
        )
        self.assertEqual(res_dedup_new["bundle_plan"]["part_count"], 2)
        self.assertEqual(
            [part.get("id") or part.get("kind") for part in res_dedup_new["bundle_plan"]["parts"]],
            ["vitalio/run-block:run", "header"],
        )

        res_dedup_heading = self.mod.format_start_bundle(
            "s6",
            stdin_body="===== Rules =====\n## Terminal blocks (`run`)\nAlready present\n",
            work_dir=proj,
        )
        self.assertEqual(str(res_dedup_heading["full"]).count("## Terminal blocks ("), 1)

        # 7. Bare main() and --start in TTY stdin start a rule-only session; --sandbox stays on cmd_sandbox()
        sessions = self.tmp / "f66_tty_sessions"
        old_base = os.environ.get("RUN_BLOCK_DIR")
        old_cwd_env = os.environ.get("RUN_BLOCK_CWD")
        os.environ["RUN_BLOCK_DIR"] = str(sessions)
        os.environ["RUN_BLOCK_CWD"] = str(proj)
        try:
            class _FakeTtyIn(io.StringIO):
                def isatty(self) -> bool:
                    return True

            with unittest.mock.patch.object(self.mod.sys, "stdin", _FakeTtyIn()),                  unittest.mock.patch.object(self.mod, "no_clipboard", return_value=True):
                buf_bare = io.StringIO()
                with contextlib.redirect_stdout(buf_bare):
                    rc_bare = self.mod.main([])
                self.assertEqual(rc_bare, 0)
                self.assertIn("╭─ START SESSION ", buf_bare.getvalue())
                self.assertIn("(2 parts)", buf_bare.getvalue())
                self.assertNotIn("│ Summary:", buf_bare.getvalue())
                b0_bare = (sessions / "s1" / "0").read_text(encoding="utf-8")
                self.assertIn("===== Rules =====\n## Terminal blocks (`", b0_bare)
                self.assertNotIn("===== Prompt =====", b0_bare)

                buf_start = io.StringIO()
                with contextlib.redirect_stdout(buf_start):
                    rc_start = self.mod.main(["--start", "--session", "s2", "--sandbox", "strict"])
                self.assertEqual(rc_start, 0)
                self.assertIn("╭─ START SESSION ", buf_start.getvalue())
                b0_start = (sessions / "s2" / "0").read_text(encoding="utf-8")
                self.assertIn("Sandbox: strict", b0_start)
                self.assertIn("===== Rules =====\n## Terminal blocks (`", b0_start)

                buf_sb = io.StringIO()
                with contextlib.redirect_stdout(buf_sb):
                    rc_sb = self.mod.main(["--sandbox", "nonet"])
                self.assertEqual(rc_sb, 0)
                self.assertIn("Updated s2/0 -> Sandbox: nonet", buf_sb.getvalue())

            for piped_in in ("", "  \n"):
                for argv in ([], ["--start"], ["--start", "--session", "s3"], ["-p", "prompt text"]):
                    with self.subTest(piped_in=piped_in, argv=argv):
                        r_empty = self._run(
                            argv,
                            input=piped_in,
                            cwd=str(proj),
                            env={**os.environ, "RUN_BLOCK_DIR": str(sessions), "RUN_BLOCK_CWD": str(proj)},
                        )
                        self.assertEqual(r_empty.returncode, 1)
                        self.assertIn("empty input on piped stdin", r_empty.stderr)
                        self.assertEqual(r_empty.stdout, "")
                        self.assertFalse((sessions / "s3").exists())
                        self.assertEqual(sorted(p.name for p in sessions.iterdir()), ["s1", "s2"])

            # Explicit in-process cmd_start(..., stdin_text="") remains unchanged
            buf_inproc = io.StringIO()
            with contextlib.redirect_stdout(buf_inproc):
                rc_inproc = self.mod.cmd_start(["--session", "s3"], stdin_text="")
            self.assertEqual(rc_inproc, 0)
            self.assertTrue((sessions / "s3" / "0").is_file())
        finally:
            if old_base is None:
                os.environ.pop("RUN_BLOCK_DIR", None)
            else:
                os.environ["RUN_BLOCK_DIR"] = old_base
            if old_cwd_env is None:
                os.environ.pop("RUN_BLOCK_CWD", None)
            else:
                os.environ["RUN_BLOCK_CWD"] = old_cwd_env

    def test_bundle_fragment_dedup_and_overlap_warnings(self):
        nonce = "bnd_dedup"
        base = [f"base line {k} " + "x" * 40 for k in range(8)]
        own = ["own line a", "own line b"]

        def part(meta: str, lines: list[str]) -> str:
            return f"<!-- bundle:{nonce}:part {meta} -->\n" + "\n".join(lines) + f"\n<!-- bundle:{nonce}:end -->\n"

        file_meta = '{"kind":"file","name":"AGENTS.md"}'
        body = (
            part(file_meta, base)
            + part('{"kind":"cmd","name":"cat AGENTS.md"}', ["===== $ cat AGENTS.md ====="] + base)
            + part('{"kind":"file","name":"slice"}', base[2:5])
            + part('{"kind":"file","name":"mixed"}', own + base[0:6])
            + part('{"kind":"prompt","name":"Prompt"}', ["Do the task"])
        )
        clean, plan = self.mod.parse_bundle_fragments(body, boundary=nonce)
        self.assertEqual([p["name"] for p in plan["parts"]], ["AGENTS.md", "mixed", "Prompt"])
        self.assertEqual(plan["part_count"], 3)
        self.assertNotIn("cat AGENTS.md", clean)
        self.assertEqual(clean.count(base[7]), 1)
        self.assertEqual(clean.count(base[0]), 2)
        self.assertIn("own line a", self.mod.extract_bundle_part(plan, clean, 2)[1])

        def by_code(p):
            out = {}
            for w in p["warnings"]:
                out.setdefault(w["code"], []).append(w)
            return out

        codes = by_code(plan)
        deduped = codes["fragment_deduped"]
        self.assertEqual([(w["part_index"], w["saved_lines"]) for w in deduped], [(1, 9), (1, 3)])
        for w in deduped:
            with self.subTest(removed=w["removed_name"]):
                self.assertIn("#1", w["message"])
                self.assertGreater(w["saved_gpt"], 0)
        (overlap,) = codes["fragment_overlap"]
        self.assertEqual(
            (overlap["part_index"], overlap["overlap_with"], overlap["shared_lines"]), (2, 1, 6)
        )
        self.assertGreaterEqual(overlap["shared_chars"], 200)
        self.assertIn("#1", overlap["message"])
        self.assertIn("%", overlap["message"])

        # Header part shifts every part reference in warnings
        shifted = self.mod.reconcile_bundle_plan(plan, "Role: work\n\n" + clean + "\n")
        shifted_codes = by_code(shifted)
        self.assertEqual([w["part_index"] for w in shifted_codes["fragment_deduped"]], [2, 2])
        (s_overlap,) = shifted_codes["fragment_overlap"]
        self.assertEqual((s_overlap["part_index"], s_overlap["overlap_with"]), (3, 2))

        # Contained fragments below the minimum line count are kept
        small_body = part(file_meta, base) + part('{"kind":"file","name":"tiny"}', base[2:4])
        _, small = self.mod.parse_bundle_fragments(small_body, boundary=nonce)
        self.assertEqual([p["name"] for p in small["parts"]], ["AGENTS.md", "tiny"])
        self.assertNotIn("fragment_deduped", by_code(small))

        # Upstream prompt fragments (with non-empty chain) are deduplicated, while root user Prompt (chain: []) is never dropped
        dup_prompt_lines = ["Prompt line 1", "Prompt line 2", "Prompt line 3"]
        prompt_dedup_body = (
            part('{"kind":"prompt","name":"F96","chain":["todo"]}', dup_prompt_lines)
            + part('{"kind":"prompt","name":"F96_dup","chain":[".context.bundle","todo"]}', dup_prompt_lines)
            + part('{"kind":"prompt","name":"Prompt","chain":[]}', dup_prompt_lines)
        )
        _, p_plan = self.mod.parse_bundle_fragments(prompt_dedup_body, boundary=nonce)
        self.assertEqual([p["name"] for p in p_plan["parts"]], ["F96", "Prompt"])
        p_codes = by_code(p_plan)
        self.assertEqual(len(p_codes["fragment_deduped"]), 1)
        self.assertEqual(p_codes["fragment_deduped"][0]["removed_name"], "F96_dup")

    def test_user_prompt_read_replace_and_remove(self):
        nonce = "n0nce"
        sys_part = (
            f'<!-- bundle:{nonce}:part {{"kind":"file","name":"POLICY.md","scope":"system"}} -->\n'
            "===== File: POLICY.md =====\npolicy\n"
            f"<!-- bundle:{nonce}:end -->"
        )
        framed = (
            f"{sys_part}\n"
            f'<!-- bundle:{nonce}:part {{"kind":"prompt","name":"Prompt","scope":"user"}} -->\n'
            "===== Prompt =====\nInitial prompt\n\n"
            f"<!-- bundle:{nonce}:end -->\n"
        )
        upstream = (
            f'<!-- bundle:{nonce}:part {{"kind":"prompt","name":"F1","chain":["todo"]}} -->\n'
            "===== Prompt =====\nTask prompt\n"
            f"<!-- bundle:{nonce}:end -->"
        )
        outer_header = (
            f"{sys_part}\n\n===== Prompt =====\n"
            f'<!-- bundle:{nonce}:part {{"kind":"section"}} -->\n'
            "outer ask\n"
            f"<!-- bundle:{nonce}:end -->"
        )
        tail = f"{sys_part}\n\n===== Prompt =====\nTail ask\n"
        plain = "Session: s1\n\n===== Rules =====\nr\n\n===== Prompt =====\nOld\n"
        read_cases = (
            (framed, nonce, "Initial prompt"),
            (upstream, nonce, ""),
            (outer_header, nonce, "outer ask"),
            (tail, nonce, "Tail ask"),
            (plain, None, "Old"),
            ("Session: s1\n\nbody\n", None, ""),
        )
        for body, boundary, expected in read_cases:
            with self.subTest(read=expected):
                self.assertEqual(self.mod.user_prompt_text(body, boundary), expected)
        replace_cases = (
            (framed, nonce, "New ask", framed.replace("Initial prompt\n\n", "New ask\n").rstrip("\n")),
            (framed, nonce, "", sys_part),
            (upstream, nonce, "", upstream),
            (outer_header, nonce, "", sys_part),
            (outer_header, nonce, "Better", outer_header.replace("outer ask", "Better")),
            (tail, nonce, "", sys_part),
            (plain, None, "New\n\n", plain.replace("Old\n", "New")),
            (plain, None, " ", "Session: s1\n\n===== Rules =====\nr"),
            ("Session: s1\n\nbody\n", None, "Ask", "Session: s1\n\nbody\n\n===== Prompt =====\nAsk"),
        )
        for body, boundary, prompt, expected in replace_cases:
            with self.subTest(replace=prompt, body=body[-30:]):
                self.assertEqual(self.mod.replace_user_prompt(body, prompt, boundary), expected)
        # A replaced prompt reads back verbatim and replacing it again with the same text is a no-op
        replaced = self.mod.replace_user_prompt(framed, "Second\n\nlines", nonce)
        self.assertEqual(self.mod.user_prompt_text(replaced, nonce), "Second\n\nlines")
        self.assertEqual(self.mod.replace_user_prompt(replaced, "Second\n\nlines", nonce), replaced)
        # Upstream prompt parts stay intact; a user prompt becomes a new root Prompt part after them
        added = self.mod.replace_user_prompt(upstream, "user ask", nonce)
        self.assertTrue(added.startswith(upstream))
        _, plan = self.mod.parse_bundle_fragments(added, boundary=nonce)
        self.assertEqual([(p["name"], p.get("chain", [])) for p in plan["parts"]], [("F1", ["todo"]), ("Prompt", [])])
        self.assertEqual(self.mod.user_prompt_text(added, nonce), "user ask")


if __name__ == "__main__":
    unittest.main()
