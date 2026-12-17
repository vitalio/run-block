"""Offline unit tests for src/reply_parse.py: fence/heredoc parsing, two-pass block extraction, and split-fence reassembly."""

import contextlib
import io
import unittest

try:
    from tests.helpers import RunBlockTestCase
except ImportError:
    from helpers import RunBlockTestCase  # type: ignore[no-redef]


class TestSplitPayloadAndFenceRecovery(RunBlockTestCase):
    def test_reassemble_split_payload_first_terminator_and_recovery(self):
        fn = self.mod._reassemble_split_payload_with_meta
        fence = chr(96) * 3
        hdr = "run s1/1 <<'RUN_BLOCK'\n"
        body = "echo one\n"
        cases = {
            "single": hdr + body + "RUN_BLOCK\n",
            "duplicate": hdr + body + "RUN_BLOCK\n" + hdr + body + "RUN_BLOCK\n",
            "prose_between": hdr + body + "RUN_BLOCK\nSome prose\n" + hdr + "echo two\nRUN_BLOCK\n",
            "indented_terminator": hdr + body + "  RUN_BLOCK\n",
            "terminator_with_fence": hdr + body + "RUN_BLOCK" + fence + "\n",
            "nested_wrapper": hdr + "run s1/2 <<'RUN_BLOCK'\n" + body + "RUN_BLOCK\nRUN_BLOCK\n",
            "missing_terminator_before_fence": hdr + body + fence + "\n",
        }
        for name, payload in cases.items():
            with self.subTest(case=name):
                out, err, _ = fn(payload)
                self.assertIsNone(err)
                self.assertEqual(out, body)
        with self.subTest(case="headless_consumed_outer_header"):
            headless_cases = {
                "indented_terminator_and_duplicate": body + "  RUN_BLOCK\n" + hdr + "echo two\nRUN_BLOCK\n",
                "indented_terminator_and_prose": body + "  RUN_BLOCK\ntrailing prose\n",
                "nested_wrapper_without_outer_hdr": "run s1/2 <<'RUN_BLOCK'\n" + body + "  RUN_BLOCK\n",
                "fix_terminator_and_prose": "text = text.replace('a', 'b')\n  RUN_FIX\ntrailing prose\n",
            }
            for h_name, h_payload in headless_cases.items():
                h_out, h_err, _ = fn(h_payload)
                self.assertIsNone(h_err, h_name)
                expected_h = "text = text.replace('a', 'b')\n" if "fix" in h_name else body
                self.assertEqual(h_out, expected_h, h_name)
        with self.subTest(case="unclosed_without_fence"):
            out, err, _ = fn(hdr + body)
            self.assertIsNotNone(err)
            self.assertIn("unclosed RUN_BLOCK heredoc", err)
        with self.subTest(case="run_and_fix_headers"):
            out_run, err_run, _ = fn("run s1/1 <<'RUN_BLOCK'\n" + body + "RUN_BLOCK\n")
            self.assertIsNone(err_run)
            self.assertEqual(out_run, body)
            out_fix, err_fix, _ = fn("run --fix s1/1 <<'RUN_FIX'\n" + body + "RUN_FIX\n")
            self.assertIsNone(err_fix)
            self.assertEqual(out_fix, body)
            self.assertEqual(
                self.mod._rewrite_script_step_header("# run: s1/4\necho hi\n", "s1/4", "s1/2"),
                "# run: s1/2\necho hi\n",
            )
            self.assertTrue(self.mod._looks_like_shell_script("run s1/1 <<'RUN_BLOCK'\necho hi\n"))

    def test_extract_reply_block_repairs_fences_dedupes_and_discards_trailing_hallucinations(self):
        fence = chr(96) * 3
        fn = self.mod.extract_reply_block

        # 1a. First block is chosen and any trailing hallucinated output + second block are discarded
        reply_hallucinated = (
            "I will inspect the repository status first.\n\n"
            + fence + "bash\n"
            "run s10/1 <<'RUN_BLOCK'\n"
            "# run: s10/1\n"
            "echo first_real_step\n"
            + fence + "\n"
            "echo after_inner_fence\n"
            "  RUN_BLOCK\n"
            + fence + "\n\n"
            "[s10/1] START\n"
            "first_real_step\n"
            "[s10/1] END (10ms)\n\n"
            "Now I will run step 2 based on the simulated output:\n\n"
            + fence + "bash\n"
            "run s10/2 <<'RUN_BLOCK'\n"
            "echo hallucinated_second_step\n"
            "RUN_BLOCK\n"
            + fence + "\n"
        )
        res = fn(reply_hallucinated)
        self.assertTrue(res["ok"])
        self.assertEqual(res["kind"], "normal")
        self.assertEqual(res["session"], "s10")
        self.assertEqual(res["step"], "1")
        self.assertTrue(res["repaired"])
        self.assertEqual(res["candidate_count"], 2)
        self.assertEqual(res["ignored_trailing_blocks"], 1)
        self.assertEqual(res["reasoning"], "I will inspect the repository status first.")
        self.assertEqual(res["payload"], "# run: s10/1\necho first_real_step\necho after_inner_fence\n")

        # 1b. When default_session is provided (e.g. s453), an earlier generic s1/1 prose example is skipped
        # and the first block matching s453 is chosen (while still ignoring a trailing s453/2 hallucination)
        reply_with_example = (
            "In the rules we saw an inline bullet:\n"
            "- `run s1/1 <<'RUN_BLOCK'`\n"
            "And a generic s1/1 example block:\n\n"
            + fence + "bash\n"
            "run s1/1 <<'RUN_BLOCK'\n"
            "echo generic_example\n"
            "RUN_BLOCK\n"
            + fence + "\n\n"
            "Now I will run the actual command for s453.\n\n"
            + fence + "bash\n"
            "run s453/1 <<'RUN_BLOCK'\n"
            "echo real_s453_step1\n"
            "RUN_BLOCK\n"
            + fence + "\n\n"
            "Hallucinated follow-up:\n"
            + fence + "bash\n"
            "run s453/2 <<'RUN_BLOCK'\n"
            "echo hallucinated_s453_step2\n"
            "RUN_BLOCK\n"
            + fence + "\n"
        )
        res_sess = fn(reply_with_example, default_session="s453")
        self.assertTrue(res_sess["ok"])
        self.assertEqual(res_sess["session"], "s453")
        self.assertEqual(res_sess["step"], "1")
        self.assertEqual(res_sess["ignored_trailing_blocks"], 1)
        self.assertEqual(res_sess["reasoning"], "Now I will run the actual command for s453.")
        self.assertEqual(res_sess["payload"], "echo real_s453_step1\n")

        # 1c. Nested documentation example block inside cat <<'EOF' or nested heredoc is preserved intact
        reply_nested_doc = (
            "Updating README with a usage example.\n\n"
            + fence + "bash\n"
            "run s453/2 <<'RUN_BLOCK'\n"
            "cat <<'EOF' > example.md\n"
            "run s1/1 <<'RUN_BLOCK'\n"
            "git status -sb\n"
            "RUN_BLOCK\n"
            "EOF\n"
            "echo after_nested_doc\n"
            "RUN_BLOCK\n"
            + fence + "\n"
        )
        res_nested = fn(reply_nested_doc)
        self.assertTrue(res_nested["ok"])
        self.assertEqual(res_nested["session"], "s453")
        self.assertEqual(res_nested["step"], "2")
        self.assertIn("cat <<'EOF' > example.md", res_nested["payload"])
        self.assertIn("run s1/1 <<'RUN_BLOCK'", res_nested["payload"])
        self.assertIn("echo after_nested_doc", res_nested["payload"])
        out_split, err_split, _ = self.mod._reassemble_split_payload_with_meta(
            "run s453/2 <<'RUN_BLOCK'\n" + res_nested["payload"] + "RUN_BLOCK\n"
        )
        self.assertIsNone(err_split)
        self.assertEqual(out_split, res_nested["payload"])

        # 2. Missing RUN_BLOCK terminator before closing fence + duplicated identical block
        block_no_term = (
            "Checking git status first.\n\n"
            + fence + "bash\n"
            "run s2/3 <<'RUN_BLOCK'\n"
            "git status -sb\n"
            + fence + "\n"
        )
        res_dup = fn(block_no_term + "\n" + block_no_term)
        self.assertTrue(res_dup["ok"])
        self.assertEqual(res_dup["session"], "s2")
        self.assertEqual(res_dup["step"], "3")
        self.assertEqual(res_dup["duplicate_count"], 1)
        self.assertEqual(res_dup["payload"], "git status -sb\n")
        self.assertEqual(res_dup["reasoning"], "Checking git status first.")

        # 3. --fix block extraction and misplaced shell script in --fix auto-conversion
        fix_reply = (
            "Applying a targeted anchor fix.\n\n"
            + fence + "bash\n"
            "run --fix s3/2 <<'RUN_FIX'\n"
            "old = 'a'\n"
            "new = 'b'\n"
            "assert text.count(old) == 1\n"
            "text = text.replace(old, new, 1)\n"
            "RUN_FIX\n"
            + fence + "\n"
        )
        res_fix = fn(fix_reply)
        self.assertTrue(res_fix["ok"])
        self.assertEqual(res_fix["kind"], "fix")
        self.assertEqual(res_fix["session"], "s3")
        self.assertEqual(res_fix["step"], "2")
        self.assertEqual(res_fix["reasoning"], "Applying a targeted anchor fix.")

        misplaced_shell_fix = (
            "Running a fresh command.\n\n"
            "run --fix s3/2 <<'RUN_FIX'\n"
            "git status -sb\n"
            "RUN_FIX\n"
        )
        res_conv = fn(misplaced_shell_fix)
        self.assertTrue(res_conv["ok"])
        self.assertEqual(res_conv["kind"], "normal")
        self.assertIsNone(res_conv["step"])

        # Normal RUN_BLOCK with a fix-style step number (s3/2_1 without --fix) clears step so cmd_run_reply renumbers
        misnumbered_normal = (
            "Normal block with fix-style step ref.\n\n"
            "run s3/2_1 <<'RUN_BLOCK'\n"
            "echo normal_from_fix_ref\n"
            "RUN_BLOCK\n"
        )
        res_misnum = fn(misnumbered_normal)
        self.assertTrue(res_misnum["ok"])
        self.assertEqual(res_misnum["kind"], "normal")
        self.assertEqual(res_misnum["session"], "s3")
        self.assertIsNone(res_misnum["step"])
        self.assertEqual(res_misnum["ref"], "s3/2_1")

        # 4. Fenced code block fallback when session is supplied
        fenced_only = (
            "Here is the command to run:\n\n"
            + fence + "bash\n"
            "echo fenced_fallback_ok\n"
            + fence + "\n"
        )
        res_fenced = fn(fenced_only, default_session="s5")
        self.assertTrue(res_fenced["ok"])
        self.assertTrue(res_fenced["fenced_fallback"])
        self.assertEqual(res_fenced["session"], "s5")
        self.assertEqual(res_fenced["payload"], "echo fenced_fallback_ok\n")
        self.assertEqual(res_fenced["reasoning"], "Here is the command to run:")

    def test_glued_run_block_and_closing_fence_recovery_and_trailing_prose(self):
        fence = chr(96) * 3
        fn = self.mod.extract_reply_block
        split_fn = self.mod._reassemble_split_payload_with_meta

        # 1. RUN_BLOCK glued directly to closing fence and trailing prose (with UTF-8 tokens) on the same line
        glued_term_reply = (
            "Checking repository status first.\n\n"
            + fence + "bash\n"
            "run s479/4 <<'RUN_BLOCK'\n"
            "echo clean_step_4\n"
            "RUN_BLOCK" + fence + "Great! Step completed (café / 日本語), moving to the next one.\n"
            "Extra trailing text after the block.\n"
        )
        res1 = fn(glued_term_reply)
        self.assertTrue(res1["ok"])
        self.assertEqual(res1["session"], "s479")
        self.assertEqual(res1["step"], "4")
        self.assertEqual(res1["payload"], "echo clean_step_4\n")
        self.assertTrue(res1["repaired"])
        self.assertTrue(res1["glued_fence"])
        self.assertIn("Great! Step completed (café / 日本語)", res1["trailing_prose"])
        self.assertIn("Extra trailing text after the block.", res1["trailing_prose"])

        # 2. Missing RUN_BLOCK where closing fence has trailing prose glued onto the same line (<fence>Trailing text...)
        glued_fence_only = (
            "Checking files.\n\n"
            + fence + "bash\n"
            "run s479/4 <<'RUN_BLOCK'\n"
            "echo fence_glued_prose\n"
            + fence + "Trailing text glued to closing fence!\n"
            "Second trailing line.\n"
        )
        res2 = fn(glued_fence_only)
        self.assertTrue(res2["ok"])
        self.assertEqual(res2["payload"], "echo fence_glued_prose\n")
        self.assertTrue(res2["repaired"])
        self.assertTrue(res2["glued_fence"])
        self.assertIn("Trailing text glued to closing fence!", res2["trailing_prose"])
        self.assertIn("Second trailing line.", res2["trailing_prose"])

        # 3. Separate RUN_BLOCK line followed by closing fence with glued prose
        sep_term_glued_fence = (
            "Running check.\n\n"
            + fence + "bash\n"
            "run s479/4 <<'RUN_BLOCK'\n"
            "echo sep_term\n"
            "RUN_BLOCK\n"
            + fence + "After fence prose on same line.\n"
        )
        res3 = fn(sep_term_glued_fence)
        self.assertTrue(res3["ok"])
        self.assertEqual(res3["payload"], "echo sep_term\n")
        self.assertTrue(res3["repaired"])
        self.assertTrue(res3["glued_fence"])
        self.assertEqual(res3["trailing_prose"], "After fence prose on same line.")

        # 4. _reassemble_split_payload_with_meta handles glued RUN_BLOCK/RUN_FIX and glued closing fence
        for name, raw_in, exp_body, exp_prose in (
            (
                "with_header_glued_term",
                "run s1/1 <<'RUN_BLOCK'\necho split_ok\nRUN_BLOCK" + fence + "Done (café)!\n",
                "echo split_ok\n",
                "Done (café)!",
            ),
            (
                "with_header_glued_fence_no_term",
                "run s1/1 <<'RUN_BLOCK'\necho split_ok2\n" + fence + "Trailing text...\n",
                "echo split_ok2\n",
                "Trailing text...",
            ),
            (
                "headless_glued_term",
                "echo headless_ok\nRUN_BLOCK" + fence + "Glued note\n",
                "echo headless_ok\n",
                "Glued note",
            ),
            (
                "headless_fix_glued_term",
                "text = text.replace('a', 'b')\nRUN_FIX" + fence + "Fix done\n",
                "text = text.replace('a', 'b')\n",
                "Fix done",
            ),
        ):
            with self.subTest(case=name):
                out_p, err_p, meta_p = split_fn(raw_in)
                self.assertIsNone(err_p)
                self.assertEqual(out_p, exp_body)
                self.assertTrue(meta_p["repaired"])
                self.assertTrue(meta_p["glued_fence"])
                self.assertEqual(meta_p["trailing_prose"], exp_prose)

    def test_extract_reply_block_unterminated_block_stops_before_trailing_fenced_example(self):
        fence = chr(96) * 3
        reply = (
            "Running the check.\n\n"
            + fence + "bash\n"
            + "run s5/2 <<'RUN_BLOCK'\n"
            + "echo one\n"
            + fence + "\n\n"
            + "Example for later:\n\n"
            + fence + "\n"
            + "echo example\n"
            + fence + "\n"
        )
        res = self.mod.extract_reply_block(reply, "s5")
        self.assertTrue(res["ok"])
        self.assertEqual(res["payload"], "echo one\n")
        self.assertTrue(res["repaired"])
        self.assertEqual(res["trailing_prose"].count("echo example"), 1)

    def test_extract_reply_block_discarded_refs_cover_duplicates_and_trailing_blocks(self):
        fence = chr(96) * 3

        def block(ref, body):
            return fence + "bash\n" + "run " + ref + " <<'RUN_BLOCK'\n" + body + "RUN_BLOCK\n" + fence + "\n\n"

        reply = "Plan.\n\n" + block("s5/2", "echo a\n") + block("s5/2", "echo a\n") + block("s5/3", "echo b\n")
        res = self.mod.extract_reply_block(reply, "s5")
        self.assertTrue(res["ok"])
        self.assertEqual(res["payload"], "echo a\n")
        self.assertEqual(res["duplicate_count"], 1)
        self.assertEqual(res["ignored_trailing_blocks"], 1)
        self.assertEqual(res["ignored_trailing_refs"], ["s5/2", "s5/3"])
        notes, summary = self.mod.format_protocol_reminder_lines("s5/2", protocol_violations=res)
        warn = [n for n in notes if "WARNING" in n]
        self.assertEqual(len(warn), 1)
        self.assertEqual(warn[0].count("2 trailing run block(s) (s5/2, s5/3)"), 1)
        self.assertEqual(summary["ignored_trailing_refs"], ["s5/2", "s5/3"])

        template = block("s1/1", "echo template\n") + block("s1/1", "echo template\n")
        res2 = self.mod.extract_reply_block("Rules recap.\n\n" + template + block("s5/2", "echo a\n"), "s5")
        self.assertTrue(res2["ok"])
        self.assertEqual(res2["payload"], "echo a\n")
        self.assertEqual(res2["duplicate_count"], 0)
        self.assertEqual(res2["ignored_trailing_blocks"], 0)
        self.assertEqual(res2["ignored_trailing_refs"], [])
        notes2, _ = self.mod.format_protocol_reminder_lines("s5/2", protocol_violations=res2)
        self.assertEqual([n for n in notes2 if "WARNING" in n], [])


class TestTwoPassInlineReplyExtraction(RunBlockTestCase):
    def test_standard_blocks_and_done_precedence_over_inline_mentions(self):
        fence = chr(96) * 3
        bt = chr(96)
        dq3 = '"' * 3
        sq3 = "'" * 3
        rb = "RUN_" + "BLOCK"
        rf = "RUN_" + "FIX"
        fn = self.mod.extract_reply_block
        split_fn = self.mod._reassemble_split_payload_with_meta

        # 1. Standard column-0 blocks take precedence over inline mentions and unclosed prose quotes
        prose_noise = (
            f"Remember not to write {bt}run s1/1 <<'{rb}'{bt} inline or leave prose before {bt}run s141/1 <<'{rb}'\n"
            f"Never run s141/1 <<'{rb}'\n"
            "Avoid 'unclosed single prose quote and \"unclosed double prose quote\n"
            f"Do not write 'inline run s141/1 <<'{rb}'\n"
            f"{rb}\n"
            "Instead, emit a clean column-0 block:\n\n"
        )
        for wrapper_hdr in (
            f"run s141/2 <<'{rb}'",
            f"python3 run s141/2 <<'{rb}'",
            f"bash run s141/2 <<'{rb}'",
            f"sh run s141/2 <<'{rb}'",
            f"env run s141/2 <<'{rb}'",
            f"./run s141/2 <<'{rb}'",
            f"/usr/local/bin/run s141/2 <<'{rb}'",
        ):
            for fenced in (True, False):
                with self.subTest(wrapper_hdr=wrapper_hdr, fenced=fenced):
                    open_f = f"{fence}bash\n" if fenced else ""
                    close_f = f"{fence}\n" if fenced else ""
                    reply_std = (
                        prose_noise
                        + open_f
                        + wrapper_hdr
                        + "\necho std_precedence_ok\n"
                        + rb
                        + "\n"
                        + close_f
                    )
                    res = fn(reply_std, default_session="s141")
                    self.assertTrue(res["ok"])
                    self.assertEqual((res["kind"], res["session"], res["step"]), ("normal", "s141", "2"))
                    self.assertEqual(res["payload"], "echo std_precedence_ok\n")
                    self.assertFalse(res["repaired"])
                    self.assertEqual(res["ignored_trailing_blocks"], 0)
                    self.assertEqual(res["reasoning"].count("Instead, emit a clean column-0 block:"), 1)

        # 2. Multiline single-quoted shell args, python3 -c triple-quotes, # comments, <<'PY' heredocs,
        # and nested column-0 example blocks execute end-to-end without quote-lexer truncation
        self.mod.start_session("s141")
        complex_std_reply = (
            f"Earlier mention {bt}run s141/1 <<'{rb}'\n\n"
            f"{fence}bash\n"
            f"run s141/1 <<'{rb}'\n"
            f"# Shell comment mentioning {bt}run s1/1 <<'{rb}'\n"
            "printf '%s\\n' 'users' 'multiline_arg_1\nmultiline_arg_2'\n"
            f"python3 -c {sq3}\n"
            f"s = {dq3}\n{rf}\n{dq3}\n"
            'print("py_c_ok", len(s.strip()))\n'
            f"{sq3}\n"
            ": '\n"
            f"Closed inline mention: {bt}run s1/1 <<\"{rb}\"{bt}\n"
            f"Paired inline example: {bt}run s1/1 <<\"{rb}\"\n"
            "echo inner_inline_example\n"
            f"{rb}{bt}\n"
            f"run s1/1 <<\"{rb}\"\n"
            "echo inner_col0_example\n"
            f"{rb}\n"
            "'\n"
            "python3 - <<'PY'\n"
            f"sample = {dq3}\n"
            f"run s1/1 <<'{rb}'\n"
            "echo embedded_in_py\n"
            f"{rb}\n"
            f"{dq3}\n"
            f"print('py_hd_ok', sample.count('{rb}'))\n"
            "PY\n"
            "echo outer_std_complete\n"
            f"{rb}\n"
            f"{fence}\n"
        )
        res_complex = fn(complex_std_reply, default_session="s141")
        self.assertTrue(res_complex["ok"])
        self.assertFalse(res_complex["repaired"])
        self.assertEqual(res_complex["payload"].count("echo outer_std_complete"), 1)
        self.assertIsNone(self.mod.clipboard_reply_error(complex_std_reply, "s141"))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.mod.cmd_run_reply("s141", complex_std_reply, auto_yes=True), 0)
        out1 = (self.tmp / "s141" / "1" / "out").read_text(encoding="utf-8")
        self.assertEqual(out1.count("py_c_ok 7"), 1)
        self.assertEqual(out1.count("py_hd_ok 2"), 1)
        self.assertEqual(out1.count("outer_std_complete"), 1)

        # 3. RUN_FIX containing RUN_BLOCK in triple-quoted string + delim-filtered split-payload reassembly
        fix_with_rb = (
            f"Do not emit {bt}run s141/1 <<'{rb}'\nif fences are missing.\n\n"
            f"{fence}bash\n"
            f"run --fix s141/1 <<'{rf}'\n"
            f"probe = {dq3}\nfi\n{rb}\n{dq3}\n"
            "assert len(probe.strip()) > 0\n"
            "text = text.replace('outer_std_complete', 'outer_std_patched', 1)\n"
            f"{rf}\n"
            f"{fence}\n"
        )
        self.assertIsNone(self.mod.clipboard_reply_error(fix_with_rb, "s141"))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.mod.cmd_run_reply("s141", fix_with_rb, auto_yes=True), 0)
        out_fix = (self.tmp / "s141" / "1_1" / "out").read_text(encoding="utf-8")
        self.assertIn("outer_std_patched", out_fix.splitlines())
        self.assertIsNone(self.mod.read_step_meta(self.tmp / "s141" / "1_1").get("protocol_violations"))

        sp_body, sp_err, sp_meta = split_fn(
            f"# Comment with {bt}run s1/1 <<'{rb}'\n"
            "python3 - <<'PY'\n"
            f"x = '{rb}'\n{rb}\n"
            "PY\n"
            f"msg = '{rf}'\n"
            "echo split_filtered_ok\n"
            f"{rb}\n",
            delim=rb,
        )
        self.assertIsNone(sp_err)
        self.assertTrue(sp_meta["repaired"])
        self.assertFalse(sp_body.rstrip().endswith(rb))
        self.assertEqual(sp_body.count("echo split_filtered_ok"), 1)

        # Unterminated outer column-0 block containing <<'PY' with embedded run header stops at outer closing fence
        unterm_py = (
            f"Unterminated outer block.\n\n{fence}bash\nrun s141/2 <<'{rb}'\n"
            f"python3 - <<'PY'\ns = {dq3}\nrun s1/1 <<'{rb}'\necho in_py\n{dq3}\nPY\n"
            f"echo after_unterm_py\n{fence}\n"
        )
        res_unterm = fn(unterm_py, default_session="s141")
        self.assertTrue(res_unterm["ok"])
        self.assertTrue(res_unterm["repaired"])
        self.assertEqual(res_unterm["payload"].count("echo after_unterm_py"), 1)

        # 4. Hallucinated inline-prefixed block after a chosen column-0 block counts in ignored_trailing_blocks
        std_then_inline_trailing = (
            "Running unfenced step 2.\n\n"
            f"run s141/2 <<'{rb}'\n"
            "echo unfenced_step2_ok\n"
            f"{rb}\n\n"
            "Intervening prose before inline trailing block.\n"
            f"Next inline block: {bt}run s141/3 <<'{rb}'\n"
            "echo inline_step3_hallucinated\n"
            f"{rb}{bt}\n"
        )
        res_trail = fn(std_then_inline_trailing, default_session="s141")
        self.assertTrue(res_trail["ok"])
        self.assertEqual((res_trail["session"], res_trail["step"]), ("s141", "2"))
        self.assertEqual(res_trail["payload"], "echo unfenced_step2_ok\n")
        self.assertEqual(res_trail["ignored_trailing_blocks"], 1)
        self.assertEqual(res_trail["ignored_trailing_refs"], ["s141/3"])
        self.assertEqual(res_trail["trailing_prose"], "Intervening prose before inline trailing block.")

        # 5. Standalone [<session>] DONE takes precedence over inline mentions and preserves CommonMark fences
        for info_tag in ("c++", "py3.9", 'python title="example.py"', "src/reply.py"):
            with self.subTest(info_tag=info_tag):
                done_reply = (
                    f"Do not emit {bt}run s141/3 <<'{rb}'\n"
                    f"when quoting:\n{fence}{info_tag}\n{rb}\n{fence}\n\n[s141] DONE: verified\n"
                )
                res_done = fn(done_reply, default_session="s141")
                self.assertEqual(
                    (res_done["ok"], res_done["kind"], res_done["session"], res_done["note"]),
                    (True, "done", "s141", "verified"),
                )
                self.assertEqual(res_done["reasoning"].count(f"{fence}{info_tag}\n{rb}\n{fence}"), 1)
                self.assertIsNone(self.mod.clipboard_reply_error(done_reply, "s141"))

    def test_end_of_reply_inline_prefixed_fallback_and_reasoning_cleanup(self):
        fence = chr(96) * 3
        bt = chr(96)
        rb = "RUN_" + "BLOCK"
        rf = "RUN_" + "FIX"
        fn = self.mod.extract_reply_block

        # 1. End-of-reply inline-prefixed normal & --fix blocks with RUN_BLOCK, RUN_BLOCK`, glued fence, or closing fence
        for suffix, exp_glued in (
            (f"{rb}\n", False),
            (f"{rb}{bt}\n", False),
            (f"{rb}{fence}\n", True),
            (f"{rb}\n{fence}\n\n", False),
        ):
            with self.subTest(suffix=repr(suffix)):
                reply_inl = (
                    f"Here is why it's failing: {bt}run s141/1 <<'{rb}'\n"
                    "git status -sb\n"
                    "echo recovered_inline\n"
                    + suffix
                )
                res = fn(reply_inl)
                self.assertTrue(res["ok"])
                self.assertEqual((res["kind"], res["session"], res["step"]), ("normal", "s141", "1"))
                self.assertEqual(res["payload"], "git status -sb\necho recovered_inline\n")
                self.assertEqual(res["reasoning"], "Here is why it's failing:")
                self.assertTrue(res["repaired"])
                self.assertEqual(res["glued_fence"], exp_glued)
                notes, summary = self.mod.format_protocol_reminder_lines("s141/1", protocol_violations=res)
                self.assertTrue(any("Rule reminder:" in n and "column 0" in n for n in notes))
                self.assertIsNotNone(summary)

        # End-to-end cmd_run_reply execution + protocol reminder + single-word prose prefix ("Now run ...")
        self.mod.start_session("s141")
        with contextlib.redirect_stdout(io.StringIO()):
            rc1 = self.mod.cmd_run_reply(
                "s141",
                f"First line.\nI will run diagnostics: {bt}run s141/1 <<'{rb}'\necho inline_e2e_ok\n{rb}{bt}\n",
                auto_yes=True,
            )
        self.assertEqual(rc1, 0)
        out1 = (self.tmp / "s141" / "1" / "out").read_text(encoding="utf-8")
        self.assertEqual(out1.count("inline_e2e_ok"), 1)
        self.assertEqual(out1.count("[s141/1] Rule reminder:"), 1)
        meta1 = self.mod.read_step_meta(self.tmp / "s141" / "1")
        self.assertEqual(meta1.get("reasoning"), "First line.\nI will run diagnostics:")

        res_single_word = fn(f"Now run s141/2 <<'{rb}'\necho single_word_ok\n{rb}\n", "s141")
        self.assertTrue(res_single_word["ok"])
        self.assertTrue(res_single_word["repaired"])
        self.assertEqual((res_single_word["reasoning"], res_single_word["payload"]), ("Now", "echo single_word_ok\n"))

        res_fix = fn(
            f"Applying a quick fix: {bt}run --fix s141/1 <<'{rf}'\n"
            "old = 'inline_e2e_ok'\nnew = 'inline_e2e_fixed'\n"
            "assert text.count(old) == 1\ntext = text.replace(old, new, 1)\n"
            f"{rf}{bt}\n"
        )
        self.assertTrue(res_fix["ok"])
        self.assertEqual((res_fix["kind"], res_fix["session"], res_fix["step"]), ("fix", "s141", "1"))
        self.assertEqual(res_fix["reasoning"], "Applying a quick fix:")
        self.assertTrue(res_fix["repaired"])

        # 2. Last matching inline header above end-of-reply terminator wins (skipping # comments and <<'PY' heredocs)
        paired_with_last = (
            f"Avoid leaving prose before {bt}run s141/1 <<'{rb}'\n"
            "if you want clean fences.\n"
            f"Now let's run step 2: {bt}run s141/2 <<'{rb}'\n"
            f"# Comment with {bt}run s1/1 <<'{rb}'\n"
            "python3 - <<'PY'\n"
            f"msg = \"inline {bt}run s1/1 <<'{rb}'\"\n"
            "PY\n"
            "echo last_inline_header_won\n"
            f"{rb}{bt}\n"
        )
        res_last = fn(paired_with_last, default_session="s141")
        self.assertTrue(res_last["ok"])
        self.assertEqual((res_last["session"], res_last["step"]), ("s141", "2"))
        self.assertEqual(res_last["payload"].count("echo last_inline_header_won"), 1)
        self.assertEqual(res_last["payload"].count("if you want clean fences."), 0)
        self.assertEqual(res_last["reasoning"].count("Avoid leaving prose before"), 1)
        self.assertEqual(res_last["reasoning"].count("Now let's run step 2:"), 1)

        only_s1 = (
            f"Earlier you wrote {bt}run s141/1 <<'{rb}'\n"
            f"example {bt}run s1/1 <<'{rb}'\ngit status -sb\n{rb}{bt}\n"
        )
        self.assertEqual(fn(only_s1)["session"], "s1")
        self.assertIn("belongs to session s1", str(self.mod.clipboard_reply_error(only_s1, "s141")))

        # 3. Reasoning cleanup strips inline/enclosing unmatched open fences while preserving closed prose spans/fences
        reasoning_cases = (
            (
                f"First line.\n\n{fence}bash\nHere is the fix: {bt}run s141/4 <<'{rb}'\necho a\n{rb}\n{fence}\n",
                "First line.\n\nHere is the fix:",
            ),
            (
                f"First line.\n\n{fence}\nHere is the fix: {bt}run s141/4 <<'{rb}'\necho a\n{rb}\n{fence}\n",
                "First line.\n\nHere is the fix:",
            ),
            (
                f"Here is the fix: {fence}bash {bt}run s141/4 <<'{rb}'\necho a\n{rb}\n{fence}\n",
                "Here is the fix:",
            ),
            (
                f"Here is the fix: {fence}bash run s141/4 <<'{rb}'\necho a\n{rb}\n{fence}\n",
                "Here is the fix:",
            ),
            (
                f"Here is the fix: {bt * 3} run s141/4 <<'{rb}'\necho a\n{rb}\n{fence}\n",
                "Here is the fix:",
            ),
            (
                f"Here is the fix: {bt * 4} run s141/4 <<'{rb}'\necho a\n{rb}\n{fence}\n",
                "Here is the fix:",
            ),
            (
                f"{fence}bash Here is the fix: {bt}run s141/4 <<'{rb}'\necho a\n{rb}\n{fence}\n",
                "Here is the fix:",
            ),
            (
                f"Updated {bt}src/reply.py{bt} {bt}run s141/4 <<'{rb}'\necho a\n{rb}{bt}\n",
                f"Updated {bt}src/reply.py{bt}",
            ),
            (
                f"Handle {bt}'{bt} and {bt}\"{bt} tokens: {bt}run s141/4 <<'{rb}'\necho a\n{rb}{bt}\n",
                f"Handle {bt}'{bt} and {bt}\"{bt} tokens:",
            ),
            (
                f"In 'step 1' after \"{bt}\" check: {bt}run s141/4 <<'{rb}'\necho a\n{rb}{bt}\n",
                f"In 'step 1' after \"{bt}\" check:",
            ),
            (
                f"Expected output:\n{fence}text\nok\n{fence}\n- {bt}run s141/4 <<'{rb}'\necho a\n{rb}{bt}\n",
                f"Expected output:\n{fence}text\nok\n{fence}",
            ),
            (
                f"Expected output:\n{fence}text\nok\n{fence}\n\n{fence}bash\nLine 1.\nLine 2: {bt}run s141/4 <<'{rb}'\necho a\n{rb}\n{fence}\n",
                f"Expected output:\n{fence}text\nok\n{fence}\n\nLine 1.\nLine 2:",
            ),
            (
                f"Use {fence}foo{fence} run s141/4 <<'{rb}'\necho a\n{rb}\n{fence}\n",
                f"Use {fence}foo{fence}",
            ),
        )
        for idx_rc, (rc_reply, exp_reasoning) in enumerate(reasoning_cases):
            with self.subTest(idx_rc=idx_rc):
                res_rc = fn(rc_reply, default_session="s141")
                self.assertTrue(res_rc["ok"])
                self.assertTrue(res_rc["repaired"])
                self.assertEqual(res_rc["reasoning"], exp_reasoning)

        # 4. Indented and unindented bare Markdown list markers before inline headers
        bullet_prefixes = (
            "- ",
            "* ",
            "+ ",
            "1. ",
            "12. ",
            "  - ",
            "    * ",
            "\t+ ",
            "  1. ",
            "   42. ",
            f"  - {fence}bash ",
            f"   3. {fence} ",
        )
        for idx_bp, bp in enumerate(bullet_prefixes):
            for use_bt in (False, True):
                hdr_open = bt if use_bt else ""
                hdr_close = bt if use_bt else ""
                with self.subTest(idx_bp=idx_bp, use_bt=use_bt):
                    with_prose = (
                        "Steps completed:\n"
                        "  1. Inspected target module\n"
                        f"{bp}{hdr_open}run s141/4 <<'{rb}'\necho bullet_ok\n{rb}{hdr_close}\n"
                    )
                    res_wp = fn(with_prose, default_session="s141")
                    self.assertTrue(res_wp["ok"])
                    self.assertEqual(res_wp["kind"], "normal")
                    self.assertEqual(res_wp["payload"], "echo bullet_ok\n")
                    self.assertEqual(
                        res_wp["reasoning"],
                        "Steps completed:\n  1. Inspected target module",
                    )

                    bare_only = f"{bp}{hdr_open}run --fix s141/1 <<'{rf}'\ntext = text.replace('a', 'b', 1)\n{rf}{hdr_close}\n"
                    res_bo = fn(bare_only, default_session="s141")
                    self.assertTrue(res_bo["ok"])
                    self.assertEqual(res_bo["kind"], "fix")
                    self.assertEqual(res_bo["ref"], "s141/1")
                    self.assertEqual(res_bo["reasoning"], "")

        # Indented bullet carrying real prose keeps its text in reasoning
        prose_bullet = (
            "Summary:\n"
            f"  - Run check now: {bt}run s141/4 <<'{rb}'\necho with_prose\n{rb}{bt}\n"
        )
        res_pb = fn(prose_bullet, default_session="s141")
        self.assertTrue(res_pb["ok"])
        self.assertEqual(res_pb["reasoning"], "Summary:\n- Run check now:")

    def test_inline_closed_spans_quoted_mentions_and_mid_reply_mentions_rejected(self):
        bt = chr(96)
        rb = "RUN_" + "BLOCK"
        rf = "RUN_" + "FIX"
        fn = self.mod.extract_reply_block

        rejected_replies = (
            # Single-line closed backtick examples
            f"Use {bt}run s1/1 <<'{rb}'{bt} to execute commands in the session.",
            f"- Bullet example: {bt}run s1/1 <<'{rb}'{bt}",
            # Single-line quoted command mentions & unclosed quote before run
            f"Do not write 'run s141/1 <<{rb}'",
            f'Do not write "run s141/1 <<{rb}"',
            f'Do not write \'run s141/1 <<"{rb}"\'',
            f'Do not write "run s141/1 <<\'{rb}\'"',
            f"Do not write 'run s141/1 <<'{rb}'",
            f'Do not write "run s141/1 <<"{rb}"',
            f"Do not write 'run --fix s141/1 <<{rf}'",
            f"Avoid 'inline run s141/1 <<'{rb}'",
            f"It's wrong to write 'inline run s141/1 <<'{rb}'",
            f"Do not write 'don't && run s141/4 <<'{rb}'",
            f'Do not write "foo && run s141/4 <<"{rb}"',
            f"Do not write 'inline run s141/1 <<'{rb}'\n{rb}\n",
            # Mid-reply or unterminated inline mentions
            f"Never glue prose before {bt}run s141/1 <<'{rb}' without a closing terminator.",
            f"Unterminated inline header: {bt}run s141/1 <<'{rb}'\necho no_terminator_here\n",
            f"Never run s141/4 <<'{rb}'\nwithout fences.\n",
            f"Never glue prose before {bt}run s141/1 <<'{rb}'\n{rb} must stand on its own line.\n",
            f"Mid-reply inline example: {bt}run s141/1 <<'{rb}'\necho example\n{rb}{bt}\nFollowed by explanatory paragraph.\n",
        )
        for bad_reply in rejected_replies:
            with self.subTest(bad_reply=bad_reply[:42]):
                res_bad = fn(bad_reply, default_session="s141")
                self.assertFalse(res_bad["ok"])
                self.assertIsNotNone(self.mod.clipboard_reply_error(bad_reply, "s141"))

        empty_inl = f"Empty inline block: {bt}run s141/1 <<'{rb}'\n{rb}{bt}\n"
        res_empty = fn(empty_inl, default_session="s141")
        self.assertFalse(res_empty["ok"])
        self.assertEqual(res_empty["error"], "extracted block is empty")


if __name__ == "__main__":
    unittest.main()
