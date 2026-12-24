#!/usr/bin/env python3
"""Tests for the --json envelope and session commands (src/json_api.py)."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from helpers import RunBlockTestCase


class JsonApiTests(RunBlockTestCase):
    def _json(self, argv, *, input=None, rc=0):
        proc = self._run(argv, input=input)
        self.assertEqual(proc.returncode, rc, msg=proc.stdout + proc.stderr)
        lines = proc.stdout.strip().splitlines()
        self.assertEqual(len(lines), 1, msg=proc.stdout)
        doc = json.loads(lines[0])
        self.assertEqual(doc["schema"], 1)
        self.assertEqual(doc["ok"], rc == 0)
        return doc, proc

    def _start(self, name="s1", body="hello bundle\n"):
        doc, _ = self._json(["--start", "--json", "--session", name], input=body)
        return doc

    def _step(self, session, step, script="echo hi\n"):
        sdir = self.tmp / session / step
        sdir.mkdir(parents=True)
        (sdir / "block.sh").write_text(script, encoding="utf-8")
        (sdir / "out").write_text("hi\n", encoding="utf-8")
        (sdir / "meta.json").write_text(
            json.dumps({"outcome": "ok", "exit_code": 0, "duration_ms": 5}), encoding="utf-8"
        )

    def test_start_schema(self):
        doc = self._start()
        for key in ("session", "session_dir", "workdir", "sandbox", "next_step", "headers", "bundle_plan"):
            self.assertIn(key, doc)
        self.assertEqual(doc["session"], "s1")
        self.assertEqual(doc["next_step"], 1)
        self.assertTrue((Path(doc["session_dir"]) / "0").is_file())

    def test_start_errors_use_envelope(self):
        self._start()
        doc, proc = self._json(["--start", "--json", "--session", "s1"], input="x\n", rc=2)
        self.assertEqual(doc["error"]["code"], "session_exists")
        self.assertIn("already exists", proc.stderr)
        doc, _ = self._json(["--start", "--json", "--session", "s2"], input="  \n", rc=2)
        self.assertEqual(doc["error"]["code"], "empty_input")
        self.assertFalse((self.tmp / "s2").exists())

    def test_list_active_archived_and_filter(self):
        self._start("s1", "alpha marker\n")
        self._start("s2", "Title: beta thing\n\nbody\n")
        self._step("s1", "1")
        doc, _ = self._json(["--list", "--json"])
        by_name = {r["session"]: r for r in doc["sessions"]}
        self.assertEqual(set(by_name), {"s1", "s2"})
        self.assertEqual(by_name["s1"]["steps"][0]["outcome"], "ok")
        self.assertEqual(by_name["s1"]["next_step"], 2)
        self.assertFalse(by_name["s1"]["archived"])
        self._json(["--done", "-y", "s1", "--json"])
        doc, _ = self._json(["--list", "--archive", "--json"])
        self.assertEqual([r["session"] for r in doc["sessions"]], ["s1"])
        self.assertTrue(doc["sessions"][0]["archived"])
        self.assertTrue((self.tmp / "archive" / "s1.tar.gz").is_file())
        doc, _ = self._json(["--list", "--json", "--filter", "beta"])
        self.assertEqual([r["session"] for r in doc["sessions"]], ["s2"])
        doc, _ = self._json(["--list", "s1", "--json"])
        self.assertEqual(doc["sessions"][0]["session"], "s1")
        self.assertTrue((self.tmp / "archive" / "s1.tar.gz").is_file(), "list must not restore")
        doc, _ = self._json(["--list", "nope", "--json"], rc=2)
        self.assertEqual(doc["error"]["code"], "not_found")

    def test_show_variants(self):
        self._start()
        self._step("s1", "1", "echo one\n")
        doc, _ = self._json(["--show", "s1/1", "--json"])
        self.assertEqual(doc["kind"], "block")
        self.assertEqual(doc["script"], "echo one\n")
        self.assertEqual(doc["out"], "hi\n")
        self.assertEqual(doc["outcome"], "ok")
        doc, _ = self._json(["--show", "s1/1", "--script", "--json"])
        self.assertEqual(doc["text"], "echo one\n")
        doc, _ = self._json(["--show", "s1/1", "--out", "--json"])
        self.assertEqual(doc["text"], "hi\n")
        doc, _ = self._json(["--show", "s1", "--json"])
        self.assertEqual(doc["session"], "s1")
        self.assertEqual(len(doc["steps"]), 1)
        doc, _ = self._json(["--show", "s1/0", "--json"])
        self.assertEqual(doc["kind"], "bundle")
        self.assertIn("hello bundle", doc["text"])
        doc, _ = self._json(["--show", "s1", "--part", "1", "--json"])
        self.assertEqual(doc["kind"], "part")
        doc, _ = self._json(["--show", "s1", "--user", "--json"])
        self.assertIn("hello bundle", doc["text"])
        doc, _ = self._json(["--show", "s1", "--system", "--json"])
        self.assertEqual(doc["kind"], "system")
        doc, _ = self._json(["--show", "s1", "--part", "99", "--json"], rc=2)
        self.assertEqual(doc["error"]["code"], "invalid_part")
        doc, _ = self._json(["--show", "s1/9", "--json"], rc=2)
        self.assertIn(doc["error"]["code"], ("not_found", "invalid_request"))
        doc, _ = self._json(["--show", "s1/1", "--bogus", "--json"], rc=2)
        self.assertEqual(doc["error"]["code"], "usage")

    def test_done_report_note_and_archive(self):
        self._start()
        report = self.tmp / "report.md"
        report.write_text("line one\n\nline two\n", encoding="utf-8")
        doc, _ = self._json(
            ["--done", "s1", "-m", "wrap", "--report-file", str(report), "--json"]
        )
        self.assertTrue(doc["completed"])
        self.assertTrue(doc["archived"])
        self.assertEqual(doc["completed_note"], "wrap")
        self.assertEqual(doc["completed_report"], "line one\n\nline two")
        self.assertFalse((self.tmp / "s1").exists())
        doc, _ = self._json(["--list", "s1", "--json"])
        self.assertEqual(doc["sessions"][0]["completed_report"], "line one\n\nline two")
        doc, _ = self._json(["--done", "s1", "--json"])
        self.assertTrue(doc["already_completed"])
        doc, _ = self._json(["--done", "nope", "--json"], rc=2)
        self.assertEqual(doc["error"]["code"], "not_found")
        doc, _ = self._json(["--done", "s1", "--report-file", str(self.tmp / "missing"), "--json"], rc=2)
        self.assertEqual(doc["error"]["code"], "invalid_request")

    def test_done_no_archive_then_clean_preserves_ext(self):
        self._start()
        doc, _ = self._json(["--done", "s1", "--no-archive", "--json"])
        self.assertTrue(doc["completed"])
        self.assertFalse(doc["archived"])
        self.assertTrue((self.tmp / "s1").is_dir())
        ext = self.tmp / "s1" / "ext" / "broker"
        ext.mkdir(parents=True)
        (ext / "state.json").write_text('{"k": 1}\n', encoding="utf-8")
        proc = self._run(["--clean", "-y", "s1"])
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        self.assertFalse((self.tmp / "s1").exists())
        self.assertTrue((self.tmp / "archive" / "s1.tar.gz").is_file())
        self._json(["--show", "s1", "--script", "--json"], rc=2)
        self._json(["--show", "s1/0", "--json"])
        self.assertEqual((ext / "state.json").read_text(encoding="utf-8"), '{"k": 1}\n')

    def test_default_output_unchanged_without_json(self):
        self._start()
        proc = self._run(["--list"])
        self.assertIn("Sessions in", proc.stdout)
        self.assertNotIn('"schema"', proc.stdout)

    def test_no_archive_without_json(self):
        self._start()
        proc = self._run(["--done", "-y", "s1", "--no-archive"])
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        self.assertIn("END SESSION", proc.stdout)
        self.assertTrue((self.tmp / "s1").is_dir())

    def _meta(self, session, step):
        return json.loads((self.tmp / session / step / "meta.json").read_text(encoding="utf-8"))

    def test_propose_bash_step(self):
        self._start()
        doc, _ = self._json(
            ["--propose", "--json", "--session", "s1", "--reasoning", "why", "--transport", "api_tool"],
            input="echo hi\n",
        )
        import hashlib
        self.assertEqual(doc["step"], "s1/1")
        self.assertEqual(doc["outcome"], "proposed")
        self.assertEqual(doc["proposed_sha256"], hashlib.sha256(b"echo hi\n").hexdigest())
        self.assertEqual(doc["findings"], [])
        self.assertTrue(doc["plan"]["syntax_ok"])
        sdir = self.tmp / "s1" / "1"
        self.assertEqual((sdir / "block.sh").read_text(encoding="utf-8"), "echo hi\n")
        self.assertEqual((sdir / "plan.md").read_text(encoding="utf-8"), "why\n")
        meta = self._meta("s1", "1")
        self.assertEqual(meta["outcome"], "proposed")
        self.assertEqual(meta["proposed_sha256"], doc["proposed_sha256"])
        self.assertEqual(meta["reasoning"], "why")
        self.assertEqual(meta["reply_transport"], "api_tool")
        doc2, _ = self._json(["--propose", "--json", "--session", "s1"], input="echo two\n")
        self.assertEqual(doc2["step"], "s1/2")

    def test_propose_default_session_and_reasoning_file(self):
        self._start()
        rfile = self.tmp / "why.txt"
        rfile.write_text("from file\n", encoding="utf-8")
        doc, _ = self._json(["--propose", "--json", "--reasoning-file", str(rfile)], input="true\n")
        self.assertEqual(doc["step"], "s1/1")
        self.assertEqual(self._meta("s1", "1")["reasoning"], "from file")

    def test_propose_findings(self):
        self._start()
        doc, _ = self._json(["--propose", "--json", "--session", "s1"], input="rm -rf /tmp/x\n")
        self.assertTrue(doc["findings"])
        self.assertEqual(doc["findings"], doc["plan"]["findings"])

    def test_propose_syntax_error_materializes_nothing(self):
        self._start()
        doc, _ = self._json(["--propose", "--json", "--session", "s1"], input="if then\n", rc=1)
        self.assertEqual(doc["error"]["code"], "syntax_error")
        self.assertFalse((self.tmp / "s1" / "1").exists())

    def test_propose_empty_and_unknown_session(self):
        self._start()
        doc, _ = self._json(["--propose", "--json", "--session", "s1"], input=" \n", rc=2)
        self.assertEqual(doc["error"]["code"], "empty_script")
        doc, _ = self._json(["--propose", "--json", "--session", "nope"], input="true\n", rc=2)
        self.assertEqual(doc["error"]["code"], "not_found")

    def test_propose_fix_step(self):
        self._start()
        self._step("s1", "1")
        fix = "text = text.replace('hi', 'ho')\n"
        doc, _ = self._json(["--propose", "--json", "--fix-target", "s1/1", "--reasoning", "typo"], input=fix)
        self.assertEqual(doc["step"], "s1/1_1")
        self.assertEqual(doc["fix_target"], "s1/1")
        sdir = self.tmp / "s1" / "1_1"
        self.assertEqual((sdir / "fix.py").read_text(encoding="utf-8"), fix)
        self.assertEqual(self._meta("s1", "1_1")["fix_target"], "s1/1")
        self.assertEqual(self._meta("s1", "1_1")["outcome"], "proposed")

    def test_propose_fix_ast_failure_and_missing_target(self):
        self._start()
        self._step("s1", "1")
        doc, _ = self._json(["--propose", "--json", "--fix-target", "s1/1"], input="import os\n", rc=1)
        self.assertEqual(doc["error"]["code"], "invalid_fix")
        self.assertFalse((self.tmp / "s1" / "1_1").exists())
        doc, _ = self._json(["--propose", "--json", "--fix-target", "s1/7"], input="text = text\n", rc=2)
        self.assertEqual(doc["error"]["code"], "not_found")

    def test_reject_proposed_then_not_proposed(self):
        self._start()
        self._json(["--propose", "--json", "--session", "s1", "--reasoning", "r"], input="echo hi\n")
        doc, _ = self._json(["--reject", "s1/1", "-m", "too risky", "--json"])
        self.assertEqual(doc["outcome"], "not-run")
        self.assertEqual(doc["tool_result"], "[s1/1] NOT RUN: too risky")
        meta = self._meta("s1", "1")
        self.assertEqual(meta["outcome"], "not-run")
        self.assertEqual(meta["reason"], "too risky")
        self.assertEqual(meta["reasoning"], "r")
        self.assertIn("proposed_sha256", meta)
        before = (self.tmp / "s1" / "1" / "meta.json").read_text(encoding="utf-8")
        doc, _ = self._json(["--reject", "s1/1", "--json"], rc=2)
        self.assertEqual(doc["error"]["code"], "step_not_proposed")
        self.assertEqual(doc["error"]["outcome"], "not-run")
        self.assertEqual((self.tmp / "s1" / "1" / "meta.json").read_text(encoding="utf-8"), before)

    def test_reject_executed_and_missing_steps(self):
        self._start()
        self._step("s1", "1")
        before = (self.tmp / "s1" / "1" / "meta.json").read_text(encoding="utf-8")
        doc, _ = self._json(["--reject", "s1/1", "--json"], rc=2)
        self.assertEqual(doc["error"]["code"], "step_not_proposed")
        self.assertEqual(doc["error"]["outcome"], "ok")
        self.assertEqual((self.tmp / "s1" / "1" / "meta.json").read_text(encoding="utf-8"), before)
        doc, _ = self._json(["--reject", "s1/9", "--json"], rc=2)
        self.assertEqual(doc["error"]["code"], "step_not_proposed")
        self.assertIsNone(doc["error"]["outcome"])
        self.assertFalse((self.tmp / "s1" / "9").exists())

    def test_propose_and_reject_require_json_and_plan_stays_stateless(self):
        self._start()
        proc = self._run(["--propose"], input="true\n")
        self.assertEqual(proc.returncode, 1, msg=proc.stderr)
        self.assertIn("requires --json", proc.stderr + proc.stdout)
        proc = self._run(["--plan"], input="echo hi\n")
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        self.assertFalse((self.tmp / "s1" / "1").exists())

    def test_reasoning_rejected_for_unrelated_commands(self):
        proc = self._run(["--list", "--reasoning", "x"])
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("--reasoning", proc.stderr)

    def test_reasoning_flag_on_normal_and_fix_steps(self):
        self._start()
        proc = self._run(["--headless", "s1/1", "--reasoning", "say hi"], input="echo hi\n")
        self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
        self.assertEqual(self._meta("s1", "1")["reasoning"], "say hi")
        self.assertEqual((self.tmp / "s1" / "1" / "plan.md").read_text(encoding="utf-8"), "say hi\n")
        fix = "text = text.replace('hi', 'ho')\n"
        proc = self._run(["--headless", "--fix", "s1/1", "--reasoning=typo"], input=fix)
        self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
        self.assertEqual(self._meta("s1", "1_1")["reasoning"], "typo")


if __name__ == "__main__":
    unittest.main()
