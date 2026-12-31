#!/usr/bin/env python3
"""Tests for the --json envelope and session commands (src/json_api.py)."""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import shutil
import unittest
import unittest.mock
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

    def test_cancelled_session_record(self):
        self._start("s1")
        self._start("s2")
        self.mod.mark_session_cancelled(self.tmp / "s1")
        doc, _ = self._json(["--list", "--json"])
        recs = {s["session"]: s for s in doc["sessions"]}
        self.assertTrue(recs["s1"]["cancelled"])
        self.assertIsNone(recs["s1"]["next_step"])
        self.assertFalse(recs["s2"]["cancelled"])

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
        self.assertEqual(doc["tool_result"], "[s1/1] NOT RUN: rejected: too risky")
        meta = self._meta("s1", "1")
        self.assertEqual(meta["outcome"], "not-run")
        self.assertEqual(meta["reason"], "rejected: too risky")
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


class _Tty(io.StringIO):
    def isatty(self):
        return True


class JsonReopenTests(RunBlockTestCase):
    def _complete(self, name="s1", archive=False):
        doc, _ = self._json(["--start", "--json", "--session", name], input="hello bundle\n")
        self.mod.set_session_completed(self.tmp / name, note="done")
        if archive:
            self.mod.archive_session(self.tmp / name)

    _json = JsonApiTests._json

    def _archive(self, name="s1"):
        return self.tmp / "archive" / f"{name}.tar.gz"

    def _completed(self, name="s1"):
        return self.mod.is_session_completed(self.tmp / name)

    def _tty_reopen(self, answer, name="s1"):
        out = self.tmp / "reopen.json"
        with unittest.mock.patch.object(self.mod, "prompt_yes_no_box", return_value=answer) as box, \
                unittest.mock.patch.object(self.mod, "auto_confirm_reopen", return_value=False), \
                contextlib.redirect_stdout(_Tty()):
            rc = self.mod.run_reopen_json_out(name, str(out), False, False)
        return rc, json.loads(out.read_text(encoding="utf-8")), box

    def test_reopen_prompt_yes(self):
        self._complete()
        rc, doc, box = self._tty_reopen(True)
        self.assertEqual(rc, 0)
        self.assertEqual((doc["ok"], doc["session"], doc["reopened"]), (True, "s1", True))
        self.assertEqual(box.call_args.args[0], "SESSION COMPLETED")
        self.assertEqual(box.call_args.args[2], "Reopen session s1?")
        self.assertFalse(box.call_args.kwargs["default_yes"])
        self.assertFalse(self._completed())
        self._json(["--propose", "--json", "--session", "s1"], input="echo hi\n")

    def test_reopen_prompt_no_keeps_completed_and_archive(self):
        self._complete(archive=True)
        rc, doc, _ = self._tty_reopen(False)
        self.assertEqual(rc, 1)
        self.assertEqual((doc["ok"], doc["error"]["code"], doc["error"]["session"]), (False, "declined", "s1"))
        self.assertTrue(self._archive().is_file())
        self.assertFalse((self.tmp / "s1").exists())

    def test_reopen_prompt_no_active_session_stays_completed(self):
        self._complete()
        rc, doc, _ = self._tty_reopen(False)
        self.assertEqual(rc, 1)
        self.assertTrue(self._completed())

    def test_reopen_flags_skip_prompt(self):
        for flags in (["-y"], ["--headless"]):
            with self.subTest(flags=flags):
                self._complete()
                doc, _ = self._json(["--reopen", "s1", "--json", *flags])
                self.assertEqual((doc["session"], doc["reopened"]), ("s1", True))
                self.assertFalse(self._completed())
                shutil.rmtree(self.tmp / "s1")

    def test_reopen_auto_confirm_and_hold_file(self):
        self._complete()
        hold = self.tmp / "hold"
        hold.write_text("", encoding="utf-8")
        env = {"RUN_BLOCK_AUTO_CONFIRM_REOPEN": "on", "RUN_BLOCK_AUTO_CONFIRM_HOLD_FILE": str(hold)}
        with unittest.mock.patch.dict(os.environ, env):
            doc, _ = self._json(["--reopen", "s1", "--json"], rc=1)
            self.assertEqual(doc["error"]["code"], "declined")
            self.assertTrue(self._completed())
            hold.unlink()
            doc, _ = self._json(["--reopen", "s1", "--json"])
            self.assertTrue(doc["reopened"])

    def test_reopen_archived_session(self):
        self._complete(archive=True)
        doc, _ = self._json(["--reopen", "s1", "--json", "-y"])
        self.assertTrue(doc["reopened"])
        self.assertFalse(self._archive().exists())
        self.assertFalse(self._completed())
        self._json(["--propose", "--json", "--session", "s1"], input="echo hi\n")

    def test_reopen_not_completed_and_errors(self):
        self._json(["--start", "--json", "--session", "s1"], input="x\n")
        doc, _ = self._json(["--reopen", "s1", "--json"])
        self.assertEqual((doc["session"], doc["reopened"]), ("s1", False))
        doc, _ = self._json(["--reopen", "nope", "--json"], rc=2)
        self.assertEqual(doc["error"]["code"], "not_found")
        doc, _ = self._json(["--reopen", "--json"], rc=2)
        self.assertEqual(doc["error"]["code"], "usage")
        self.mod.mark_session_cancelled(self.tmp / "s1")
        doc, _ = self._json(["--reopen", "s1", "--json"], rc=2)
        self.assertEqual(doc["error"]["code"], "session_cancelled")

    def test_reopen_json_out(self):
        self._complete()
        out = self.tmp / "o.json"
        proc = self._run(["--reopen", "s1", "-y", "--json-out", str(out)])
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        doc = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual((doc["ok"], doc["reopened"]), (True, True))

    def test_propose_on_archived_completed_keeps_archive(self):
        self._complete(archive=True)
        doc, _ = self._json(["--propose", "--json", "--session", "s1"], input="true\n", rc=2)
        self.assertEqual(doc["error"]["code"], "session_completed")
        self.assertTrue(self._archive().is_file())
        self.assertFalse((self.tmp / "s1").exists())


class JsonStepExecutionTests(RunBlockTestCase):
    def _start(self, name="s1", body="hello bundle\n"):
        proc = self._run(["--start", "--json", "--session", name], input=body)
        self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)

    def _propose(self, script="echo hi\n"):
        proc = self._run(["--propose", "--json", "--session", "s1"], input=script)
        self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
        return json.loads(proc.stdout)

    def _step(self, args, *, input="", rc=0, env=None):
        proc = self._run(args, input=input, env=env)
        self.assertEqual(proc.returncode, rc, msg=proc.stdout + proc.stderr)
        lines = proc.stdout.strip().splitlines()
        self.assertEqual(len(lines), 1, msg=proc.stdout)
        return json.loads(lines[0]), proc

    def _meta(self, step="1"):
        return json.loads((self.tmp / "s1" / step / "meta.json").read_text(encoding="utf-8"))

    def test_headless_success_hashes_and_tool_result(self):
        self._start()
        prop = self._propose()
        doc, _ = self._step(["--headless", "-y", "--json", "s1/1", "--expect-sha256", prop["proposed_sha256"]])
        self.assertTrue(doc["ok"])
        self.assertEqual((doc["step"], doc["outcome"], doc["exit_code"]), ("s1/1", "ok", 0))
        self.assertEqual(doc["proposed_sha256"], prop["proposed_sha256"])
        self.assertEqual(doc["script_sha256"], prop["proposed_sha256"])
        self.assertFalse(doc["edited"])
        self.assertEqual(doc["findings"], [])
        meta = self._meta()
        self.assertEqual((meta["script_sha256"], meta["edited"]), (doc["script_sha256"], False))
        payload = self.mod.step_payload(self.tmp / "s1" / "1" / "out").decode("utf-8")
        self.assertEqual(doc["tool_result"], payload)
        self.assertIn("hi", payload)

    def test_step_result_output_and_prompt_fields(self):
        self._start()
        self._propose()
        doc, _ = self._step(["--headless", "-y", "--json", "s1/1"])
        out = self.tmp / "s1" / "1" / "out"
        self.assertIsNone(doc["prompt"])
        self.assertEqual(doc["output"], doc["tool_result"])
        (out.parent / "prompt.md").write_text("next please\n", encoding="utf-8")
        doc = self.mod.step_result_doc("s1/1")
        self.assertEqual(doc["prompt"], "next please\n")
        self.assertEqual(doc["output"], out.read_text(encoding="utf-8"))
        self.assertEqual(doc["tool_result"], self.mod.step_payload(out).decode("utf-8"))
        self.assertEqual(doc["tool_result"], doc["output"].rstrip("\n") + "\n\nnext please\n")
        attach = self.tmp / "attach.txt"
        attach.write_text("attached data\n", encoding="utf-8")
        out.write_text(f"[att] Attach: {attach}\n", encoding="utf-8")
        doc = self.mod.step_result_doc("s1/1")
        self.assertEqual(doc["output"], "attached data\n")
        self.assertEqual(doc["tool_result"], "attached data\n\nnext please\n")

    def test_step_result_not_run_with_prompt(self):
        self._start()
        self._propose()
        self._step(["--reject", "s1/1", "-m", "nope", "--json"])
        (self.tmp / "s1" / "1" / "prompt.md").write_text("why\n", encoding="utf-8")
        doc = self.mod.step_result_doc("s1/1")
        self.assertEqual(doc["output"], "[s1/1] NOT RUN: rejected: nope\n")
        self.assertEqual(doc["prompt"], "why\n")
        self.assertEqual(doc["tool_result"], "[s1/1] NOT RUN: rejected: nope\n\nwhy\n")

    def test_headless_interrupted_step_keeps_output(self):
        self._start()
        self._propose('echo before\nkill -INT "$PPID"\nsleep 30\n')
        with unittest.mock.patch.dict(os.environ, {"RUN_BLOCK_INTERRUPT_GRACE_MS": "100"}):
            doc, _ = self._step(["--headless", "-y", "--json", "s1/1"], rc=1)
        self.assertEqual((doc["outcome"], doc["exit_code"]), ("interrupted", 130))
        self.assertEqual(doc["error"]["code"], "interrupted")
        self.assertEqual(doc["output"].count("before"), 1)
        self.assertEqual(doc["output"].count("END (interrupted"), 1)

    def test_json_out_records_interrupted_step(self):
        self._start()
        path = self.tmp / "result.json"
        script = 'echo before\nkill -INT "$PPID"\nsleep 30\n'
        env = {"RUN_BLOCK_INTERRUPT_GRACE_MS": "100", "RUN_BLOCK_HEADLESS": "1"}
        with unittest.mock.patch.dict(os.environ, env), contextlib.redirect_stdout(io.StringIO()):
            rc = self.mod.run_step_json_out(
                "s1/1", str(path), lambda: self.mod.cmd_normal("s1/1", script, auto_yes=True)
            )
        self.assertEqual(rc, 130)
        doc = json.loads(path.read_text(encoding="utf-8"))
        self.assertFalse(doc["ok"])
        self.assertEqual((doc["outcome"], doc["exit_code"]), ("interrupted", 130))
        self.assertEqual(doc["output"].count("before"), 1)

    def test_json_out_sigint_at_start_step_and_reopen_cards(self):
        self._start()
        fake_stdout = io.StringIO()
        fake_stdout.isatty = lambda: True  # type: ignore[method-assign]
        tty_w = io.StringIO()
        tty_w.close = lambda: None  # type: ignore[method-assign]
        for name, step, completed in (("start step", "1", False), ("reopen", "2", True)):
            with self.subTest(name):
                if completed:
                    self.mod.set_session_completed(self.tmp / "s1", note="done")
                path = self.tmp / f"{step}.json"
                with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
                     unittest.mock.patch.object(self.mod, "auto_confirm_reopen", return_value=False), \
                     unittest.mock.patch.object(self.mod, "open_tty", return_value=(tty_w, io.StringIO(""))), \
                     unittest.mock.patch.object(self.mod, "read_confirm_key", side_effect=KeyboardInterrupt), \
                     unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((100, 30))), \
                     unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
                    rc = self.mod.run_step_json_out(
                        f"s1/{step}", str(path), lambda: self.mod.cmd_normal(f"s1/{step}", "echo ran\n")
                    )
                self.assertEqual(rc, 130)
                doc = json.loads(path.read_text(encoding="utf-8"))
                self.assertFalse(doc["ok"])
                self.assertEqual((doc["outcome"], doc["exit_code"]), ("aborted", 130))
                self.assertEqual(doc["output"].count("NOT RUN"), 1)
                self.assertEqual(doc["output"].count("ran"), 0)

    def test_headless_failure_and_syntax_error(self):
        self._start()
        self._propose("echo boom; exit 3\n")
        doc, _ = self._step(["--headless", "-y", "--json", "s1/1"], rc=1)
        self.assertFalse(doc["ok"])
        self.assertEqual((doc["outcome"], doc["exit_code"]), ("failed", 3))
        self.assertEqual(doc["error"]["code"], "failed")
        self.assertIn("boom", doc["tool_result"])
        doc, _ = self._step(["--headless", "-y", "--json", "s1/2"], input="if then\n", rc=1)
        self.assertEqual(doc["outcome"], "syntax-error")
        self.assertFalse(doc["syntax_ok"])
        self.assertEqual(doc["proposed_sha256"], self._meta("2")["proposed_sha256"])

    def test_sha256_mismatch_leaves_step_proposed(self):
        self._start()
        self._propose()
        before = (self.tmp / "s1" / "1" / "meta.json").read_text(encoding="utf-8")
        doc, _ = self._step(["--headless", "-y", "--json", "s1/1", "--expect-sha256", "0" * 64], rc=2)
        self.assertEqual(doc["error"]["code"], "sha256_mismatch")
        self.assertEqual(doc["error"]["expected"], "0" * 64)
        self.assertEqual(len(doc["error"]["actual"]), 64)
        self.assertEqual((self.tmp / "s1" / "1" / "meta.json").read_text(encoding="utf-8"), before)
        self.assertFalse((self.tmp / "s1" / "1" / "out").exists())

    def test_script_source_table(self):
        self._start()
        self._propose()
        doc, _ = self._step(["--headless", "-y", "--json", "s1/1"], input="echo other\n", rc=2)
        self.assertEqual(doc["error"]["code"], "script_conflict")
        self.assertEqual(self._meta()["outcome"], "proposed")
        doc, _ = self._step(["--headless", "-y", "--json", "s1/1"], input="echo hi\n")
        self.assertEqual(doc["outcome"], "ok")
        doc, _ = self._step(["--headless", "-y", "--json", "s1/1"], rc=2)
        self.assertEqual((doc["error"]["code"], doc["error"]["outcome"]), ("step_not_proposed", "ok"))
        doc, _ = self._step(["--headless", "-y", "--json", "s1/2"], rc=2)
        self.assertEqual(doc["error"]["code"], "empty_script")
        self.assertFalse((self.tmp / "s1" / "2").exists())
        doc, _ = self._step(["--headless", "-y", "--json", "s1/2"], input="echo legacy\n")
        self.assertEqual(doc["outcome"], "ok")
        self.assertEqual(doc["proposed_sha256"], doc["script_sha256"])

    def _propose_fix(self, fix="text = text.replace('hi', 'ho')\n"):
        proc = self._run(["--propose", "--json", "--fix-target", "s1/1"], input=fix)
        self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
        return json.loads(proc.stdout)

    def test_proposed_fix_headless_run(self):
        self._start()
        self._propose("echo hi\n")
        self._step(["--headless", "-y", "--json", "s1/1"])
        prop = self._propose_fix()
        doc, _ = self._step(
            ["--headless", "-y", "--json", "--fix", "s1/1_1", "--expect-sha256", prop["proposed_sha256"]]
        )
        self.assertEqual((doc["step"], doc["outcome"], doc["exit_code"]), ("s1/1_1", "ok", 0))
        self.assertEqual(doc["fix_target"], "s1/1")
        self.assertFalse(doc["edited"])
        self.assertIn("ho", doc["tool_result"])
        self.assertEqual((self.tmp / "s1" / "1_1" / "block.sh").read_text(encoding="utf-8"), "echo ho\n")
        self.assertEqual(self._meta("1_1")["outcome"], "ok")

    def test_proposed_fix_source_errors(self):
        self._start()
        self._propose("echo hi\n")
        self._step(["--headless", "-y", "--json", "s1/1"])
        self._propose_fix()
        doc, _ = self._step(["--headless", "-y", "--json", "--fix", "s1/1_1", "--expect-sha256", "0" * 64], rc=2)
        self.assertEqual(doc["error"]["code"], "sha256_mismatch")
        doc, _ = self._step(["--headless", "-y", "--json", "--fix", "s1/1_1"], input="text = ''\n", rc=2)
        self.assertEqual(doc["error"]["code"], "script_conflict")
        self.assertEqual(self._meta("1_1")["outcome"], "proposed")
        doc, _ = self._step(["--headless", "-y", "--json", "--fix", "s1/1"], rc=2)
        self.assertEqual((doc["error"]["code"], doc["error"]["outcome"]), ("step_not_proposed", "ok"))
        doc, _ = self._step(["--headless", "-y", "--json", "--fix", "s1/9_1"], rc=2)
        self.assertEqual(doc["error"]["code"], "not_found")

    def test_proposed_fix_json_out(self):
        self._start()
        self._propose("echo hi\n")
        self._step(["--headless", "-y", "--json", "s1/1"])
        self._propose_fix()
        out = self.tmp / "fix.json"
        proc = self._run(["-y", "--json-out", str(out), "--fix", "s1/1_1"], input="")
        self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
        doc = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual((doc["step"], doc["outcome"]), ("s1/1_1", "ok"))

    def test_stream_events(self):
        self._start()
        self._propose()
        proc = self._run(["--headless", "-y", "--json=stream", "s1/1"], input="")
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        events = [json.loads(ln) for ln in proc.stdout.strip().splitlines()]
        self.assertEqual([e["event"] for e in events], ["step_start", "step_end"])
        self.assertEqual(events[1]["outcome"], "ok")

    def test_approve_cmd_reject_headless(self):
        self._start()
        self._propose()
        doc, _ = self._step(
            ["--headless", "--json", "s1/1"], rc=1, env={**os.environ, "RUN_BLOCK_APPROVE_CMD": "echo nope; exit 1"}
        )
        self.assertIn(doc["outcome"], ("not-run", "aborted"))
        self.assertIn("NOT RUN", doc["tool_result"])
        self.assertIn("[s1/1] NOT RUN: rejected: nope", doc["tool_result"])

    def test_pre_and_post_run_failures(self):
        self._start("s1", "Bundle-Pre-Run: exit 3\n\n===== Prompt =====\nTest\n")
        self._propose()
        doc, _ = self._step(["--headless", "-y", "--json", "s1/1"], rc=1)
        self.assertEqual(doc["exit_code"], 3)
        self.assertIn("PRE-RUN ERROR (exit 3)", doc["tool_result"])
        self._start("s2", "Bundle-Post-Run: cat >/dev/null; echo filter failure >&2; exit 5\n\n===== Prompt =====\nTest\n")
        doc, _ = self._step(["--headless", "-y", "--json", "s2/1"], input="echo hi\n")
        self.assertIn("POST-RUN ERROR (exit 5)", doc["tool_result"])

    def test_json_out_run_and_expect_mismatch(self):
        self._start()
        self._propose()
        out = self.tmp / "result.json"
        proc = self._run(["-y", "--json-out", str(out), "s1/1", "--expect-sha256", "0" * 64], input="")
        self.assertEqual(proc.returncode, 2, msg=proc.stderr)
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["error"]["code"], "sha256_mismatch")
        self.assertEqual(self._meta()["outcome"], "proposed")
        proc = self._run(["-y", "--json-out", str(out), "s1/1"], input="")
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        doc = json.loads(out.read_text(encoding="utf-8"))
        self.assertTrue(doc["ok"])
        self.assertEqual(doc["outcome"], "ok")
        self.assertEqual(doc["tool_result"], self.mod.step_payload(self.tmp / "s1" / "1" / "out").decode("utf-8"))
        self.assertEqual([p.name for p in self.tmp.glob(".result.json.*")], [])

    def test_json_out_end_step_auto_confirm_budget(self):
        self._start()
        cases = [
            ("within budget", {"RUN_BLOCK_AUTO_CONFIRM_END_BYTES": "100000"}, True),
            ("budget off", {}, False),
            ("large_output_bytes cap", {
                "RUN_BLOCK_AUTO_CONFIRM_END_BYTES": "100000", "RUN_BLOCK_LARGE_OUTPUT_BYTES": "1"}, False),
        ]
        for idx, (name, env, copied) in enumerate(cases, 1):
            with self.subTest(name):
                fake_stdout = io.StringIO()
                fake_stdout.isatty = lambda: True  # type: ignore[method-assign]
                tty_w = io.StringIO()
                tty_w.close = lambda: None  # type: ignore[method-assign]
                out = self.tmp / f"end{idx}.json"
                label = f"s1/{idx}"
                with unittest.mock.patch.dict(os.environ, env), \
                     unittest.mock.patch.object(self.mod, "confirm_execution", return_value=(True, "")), \
                     unittest.mock.patch.object(self.mod, "clipboard_mode", return_value="prompt"), \
                     unittest.mock.patch.object(self.mod, "clipboard_command", return_value=(["pbcopy"], "pbcopy")), \
                     unittest.mock.patch.object(self.mod, "open_tty", return_value=(tty_w, io.StringIO("n\n"))), \
                     unittest.mock.patch.object(self.mod, "copy_file_to_clipboard", return_value=True) as mock_copy, \
                     unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((100, 30))), \
                     unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
                    rc = self.mod.run_step_json_out(
                        label, str(out), lambda: self.mod.cmd_normal(label, "echo hi\n", cli_source=True))
                self.assertEqual(rc, 0)
                self.assertEqual(mock_copy.called, copied)
                self.assertEqual(tty_w.getvalue().count("╭─ END STEP "), 1)
                self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["outcome"], "ok")

    def test_start_json_out(self):
        out = self.tmp / "start.json"
        proc = self._run(["--start", "--json-out", str(out), "--session", "s1"], input="hello bundle\n")
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        self.assertIn("START SESSION", proc.stdout)
        doc = json.loads(out.read_text(encoding="utf-8"))
        self.assertTrue(doc["ok"])
        self.assertEqual(doc["session"], "s1")
        self.assertEqual(doc["next_step"], 1)
        self.assertEqual([p.name for p in self.tmp.glob(".start.json.*")], [])
        # a second start of the same session reports the error envelope
        proc = self._run(["--start", "--json-out", str(out), "--session", "s1"], input="x\n")
        self.assertEqual(proc.returncode, 2, msg=proc.stderr)
        doc = json.loads(out.read_text(encoding="utf-8"))
        self.assertFalse(doc["ok"])
        self.assertIn("code", doc["error"])
        self.assertNotIn("START SESSION", proc.stdout)

    def test_start_json_out_usage(self):
        out = self.tmp / "x.json"
        proc = self._run(["--start", "--json", "--json-out", str(out)], input="x\n")
        self.assertEqual(proc.returncode, 1, msg=proc.stderr)
        self.assertFalse(out.exists())
        proc = self._run(["--json-out", str(out), "--session", "s9"], input="x\n")
        self.assertEqual(proc.returncode, 1, msg=proc.stderr)
        self.assertFalse(out.exists())

    def test_start_json_out_declined_card(self):
        out = self.tmp / "declined.json"
        for exc in (SystemExit(0), KeyboardInterrupt()):
            name = f"d{type(exc).__name__.lower()}"

            def card(_sdir, confirm=False, exc=exc):
                raise exc

            with self.subTest(exc=type(exc).__name__):
                with unittest.mock.patch.object(self.mod.sys, "stdin", io.StringIO("body\n")):
                    with self.assertRaises(type(exc)):
                        self.mod.run_start_json_out(["--session", name], None, [], str(out), card)
                doc = json.loads(out.read_text(encoding="utf-8"))
                self.assertTrue(doc["ok"])
                self.assertEqual(doc["session"], name)

    def test_json_out_reject_and_abort(self):
        self._start()
        self._propose()
        out = self.tmp / "result.json"
        proc = self._run(
            ["-y", "--json-out", str(out), "s1/1"], input="", env={**os.environ, "RUN_BLOCK_APPROVE_CMD": "exit 1"}
        )
        doc = json.loads(out.read_text(encoding="utf-8"))
        self.assertFalse(doc["ok"])
        self.assertIn(doc["outcome"], ("not-run", "aborted"))
        self.assertIn("NOT RUN", doc["tool_result"])
        # Ctrl+C before anything was recorded: aborted with a NOT RUN tool_result, interrupt preserved.
        self._propose("echo two\n")
        out2 = self.tmp / "interrupted.json"

        def _interrupt():
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            self.mod.run_step_json_out("s1/2", str(out2), _interrupt)
        doc = json.loads(out2.read_text(encoding="utf-8"))
        self.assertEqual(doc["outcome"], "aborted")
        self.assertEqual(doc["exit_code"], 130)
        self.assertEqual(doc["tool_result"], "[s1/2] NOT RUN: aborted by user")

    def test_json_out_edited_script_hashes_and_findings(self):
        self._start()
        prop = self._propose()
        script = self.tmp / "s1" / "1" / "block.sh"
        edited_text = "echo edited\nrm -rf build-dir\n"

        def _edit(label, text, **kwargs):
            script.write_text(edited_text, encoding="utf-8")
            return True, ""

        out = self.tmp / "edited.json"
        with unittest.mock.patch.object(self.mod, "confirm_execution", side_effect=_edit), \
             unittest.mock.patch.object(self.mod, "offer_clipboard_copy"):
            proc = self._run(["--json-out", str(out), "s1/1"], input="")
        self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
        doc = json.loads(out.read_text(encoding="utf-8"))
        self.assertTrue(doc["edited"])
        self.assertEqual(doc["proposed_sha256"], prop["proposed_sha256"])
        self.assertEqual(doc["script_sha256"], hashlib.sha256(edited_text.encode("utf-8")).hexdigest())
        self.assertNotEqual(doc["script_sha256"], doc["proposed_sha256"])
        self.assertTrue(doc["syntax_ok"])
        plan = self.mod.analyze_script(
            edited_text, work_dir=self.mod.get_work_dir(self.tmp / "s1"), label="s1/1",
            mounts=self.mod.get_session_mounts(self.tmp / "s1"),
        )
        self.assertEqual(doc["findings"], list(plan.get("findings") or []))
        self.assertIn("edited", doc["tool_result"])
        meta = self._meta()
        self.assertEqual((meta["edited"], meta["script_sha256"]), (True, doc["script_sha256"]))

    def test_json_step_flags_require_step_ref(self):
        proc = self._run(["--expect-sha256", "abc", "--list"])
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("apply only to <session>/<step>", proc.stderr)

    def test_step_result_reports_operator_truncation(self):
        self._start()
        self._propose("seq 1 3000\n")
        doc, _ = self._step(["--headless", "-y", "--json", "s1/1"])
        self.assertIs(doc["truncated"], False)
        self.assertNotIn("truncation", doc)
        out = self.tmp / "s1" / "1" / "out"
        full = out.read_bytes()
        info = self.mod.truncate_step_output(out, out, 400)
        sent = out.with_name(self.mod.STEP_SENT_FILE).read_text(encoding="utf-8")
        path = self.tmp / "result.json"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.mod.run_step_json_out("s1/1", str(path), lambda: 0), 0)
        for doc in (self.mod.step_result_doc("s1/1"), json.loads(path.read_text(encoding="utf-8"))):
            with self.subTest(source="json-out" if "schema" in doc else "doc"):
                self.assertIs(doc["truncated"], True)
                self.assertEqual(doc["truncation"], info)
                self.assertEqual(doc["output"], sent)
                self.assertEqual(doc["tool_result"], sent)
                self.assertEqual(doc["outcome"], "ok")
                self.assertEqual(doc["tool_result"].count("[OUTPUT TRUNCATED ON PURPOSE BY THE OPERATOR"), 1)
                self.assertTrue(doc["tool_result"].rstrip("\n").splitlines()[-1].startswith(
                    "[OUTPUT ABOVE WAS TRUNCATED ON PURPOSE BY THE OPERATOR"
                ))
                self.assertNotIn("\x1b", doc["tool_result"])
        self.assertEqual(out.read_bytes(), full)


if __name__ == "__main__":
    unittest.main()
