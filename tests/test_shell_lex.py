#!/usr/bin/env python3
"""Unified Bash quote/compound state machine, logical-line folding, and progress marker tests."""

from __future__ import annotations

import subprocess
import time
import unittest
from pathlib import Path

try:
    from tests.helpers import RunBlockTestCase
except ImportError:
    from helpers import RunBlockTestCase  # type: ignore[no-redef]


class TestShellLex(RunBlockTestCase):
    def test_multiline_quoted_strings_in_plan_and_instrumentation(self):
        # 1. Multiline ANSI-C single-quoted ($'...') and double-quoted ("...") arguments
        #    with escaped quotes/backslashes stay collapsed as single operations.
        script = (
            "todo --edit F1 -b " + chr(36) + "'First line\n"
            "Second line with \\'quote\\'\n"
            "Third line'\n"
            'todo --add "Title" -b "Line A \\"inner\\"\n'
            "Line B \\\\\n"
            'Line C"\n'
            "git status -sb\n"
        )
        summary = self.mod.summarize_script_actions(script, Path("/tmp/work"))
        steps = summary["operation_steps"]
        self.assertEqual([s["step"] for s in steps], [1, 2, 3])
        self.assertEqual([s["tag"] for s in steps], ["exec", "exec", "git"])
        self.assertEqual([s["line"] for s in steps], [1, 4, 7])
        self.assertEqual(len(summary["operations"]), 3)

        inst = self.mod.instrument_script_for_progress(script)
        ok_syn, syn_err, _ = self.mod.check_script_syntax(inst, self.tmp)
        self.assertTrue(ok_syn, syn_err)
        self.assertEqual(inst.count("__RB_STEP__:"), 3)
        self.assertIn("printf '%s\\n' '__RB_STEP__:1'\ntodo --edit F1", inst)
        self.assertIn("printf '%s\\n' '__RB_STEP__:2'\ntodo --add", inst)
        self.assertIn("printf '%s\\n' '__RB_STEP__:3'\ngit status -sb", inst)
        self.assertNotIn("Second line with 'quote'\nprintf", inst)
        self.assertNotIn("Line B \\\nprintf", inst)

        # Executing the instrumented script preserves exact multiline string arguments
        proc = subprocess.run(
            [
                "bash",
                "-c",
                'todo() { printf "ARG:%s\n" "' + chr(36) + '@"; }; git() { echo GIT_OK; }; ' + inst,
            ],
            cwd=str(self.tmp),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("Second line with 'quote'\nThird line", proc.stdout)
        self.assertIn('Line A "inner"\nLine B \\\nLine C', proc.stdout)

        # 2. Compound keywords (fi/done) inside multiline quotes do not corrupt depth tracking
        nested_script = (
            "if true; then\n"
            '  echo "if inside quote\n'
            "fi\n"
            'done" > out.txt\n'
            "fi\n"
            "git status -sb\n"
        )
        nested_sum = self.mod.summarize_script_actions(nested_script, Path("/tmp/work"))
        self.assertEqual([s["tag"] for s in nested_sum["operation_steps"]], ["exec", "git"])
        nested_inst = self.mod.instrument_script_for_progress(nested_script)
        ok_n, err_n, _ = self.mod.check_script_syntax(nested_inst, self.tmp)
        self.assertTrue(ok_n, err_n)
        self.assertIn("printf '%s\\n' '__RB_STEP__:2'\ngit status -sb", nested_inst)
        self.assertNotIn("__RB_STEP__:1", nested_inst)

    def test_operation_steps_line_spans(self):
        script = (
            "git status -sb\n"
            "python3 - <<'PY'\n"
            "x = 1\n"
            "print(x)\n"
            "PY\n"
            "ls -la \\\n"
            "  src\n"
            "cat > f.txt <<'EOF'\n"
            "a\n"
            "EOF\n"
        )
        summary = self.mod.summarize_script_actions(script, Path("/tmp/work"))
        spans = [(s["line"], s["end_line"]) for s in summary["operation_steps"]]
        self.assertEqual(spans, [(1, 1), (2, 5), (6, 7), (8, 10)])

        quoted = 'todo --add "Title" -b "Line A\n' 'Line B"\n' "git status -sb\n"
        q_sum = self.mod.summarize_script_actions(quoted, Path("/tmp/work"))
        q_spans = [(s["line"], s["end_line"]) for s in q_sum["operation_steps"]]
        self.assertEqual(q_spans, [(1, 2), (3, 3)])

        # Heredoc starting on a backslash-continued line and inside "$(cat <<'EOF' ... EOF)"
        cont_hd = (
            "cat \\\n"
            "  <<'EOF' > out.txt\n"
            "git status -sb\n"
            "EOF\n"
            'msg="$(cat <<\'EOF\'\n'
            'line with "quotes" inside heredoc\n'
            "git diff\n"
            "EOF\n"
            ')"\n'
            "git log -1\n"
        )
        hd_sum = self.mod.summarize_script_actions(cont_hd, Path("/tmp/work"))
        hd_steps = hd_sum["operation_steps"]
        self.assertEqual([(s["tag"], s["line"], s["end_line"]) for s in hd_steps], [
            ("write", 1, 4),
            ("exec", 5, 9),
            ("git", 10, 10),
        ])
        inst = self.mod.instrument_script_for_progress(cont_hd, hd_steps)
        inst_lines = inst.splitlines()
        marker_lines = [i for i, ln in enumerate(inst_lines) if "__RB_STEP__:" in ln]
        self.assertEqual(len(marker_lines), 3)
        # Ensure no marker is placed inside either heredoc body or before closing ')"'
        eof1_idx = inst_lines.index("EOF")
        self.assertLess(marker_lines[0], inst_lines.index("cat \\"))
        self.assertGreater(marker_lines[1], eof1_idx)
        close_subst_idx = inst_lines.index(')"')
        self.assertGreater(marker_lines[2], close_subst_idx)

    def test_operation_step_lines_and_instrumented_scripts(self):
        # 1. Top-level line mapping keeps nested Python AST sub-entries under parent Python step
        many_src = ", ".join(f'"src/f{i}.py"' for i in range(6))
        many_tests = ", ".join(f'"tests/t{i}.py"' for i in range(6))
        script = (
            "#!/usr/bin/env bash\n"
            "set -euo pipefail\n"
            "echo starting\n"
            "git status \\\n"
            "  --porcelain\n"
            "python3 - <<'PY'\n"
            "from pathlib import Path\n"
            f"for p in ({many_src}):\n"
            "    Path(p).write_text('x')\n"
            f"for t in ({many_tests}):\n"
            "    Path(t).read_text()\n"
            "PY\n"
            "cat <<'EOF' > note.txt\n"
            "hello\n"
            "EOF\n"
            "if [ -d src ]; then\n"
            "  ls -la src\n"
            "fi\n"
            "rm -f note.txt\n"
        )
        summary = self.mod.summarize_script_actions(script, Path("/tmp/work"))
        steps = summary["operation_steps"]
        self.assertEqual([s["step"] for s in steps], [1, 2, 3, 4, 5])
        self.assertEqual([s["tag"] for s in steps], ["git", "python", "write", "read", "write"])
        self.assertEqual([s["line"] for s in steps], [4, 6, 13, 17, 19])
        # Nested Python AST sub-entries are still in operations, without extra step numbers
        self.assertGreater(len(summary["operations"]), len(steps))

        # 2. Bash instrumentation emits markers before top-level ops, skips heredocs/continuations/if-bodies, and passes bash -n
        inst_bash = self.mod.instrument_script_for_progress(script)
        ok_syn, syn_err, _ = self.mod.check_script_syntax(inst_bash, self.tmp)
        self.assertTrue(ok_syn, syn_err)
        self.assertIn("printf '%s\\n' '__RB_STEP__:1'\ngit status \\\n  --porcelain", inst_bash)
        self.assertIn("printf '%s\\n' '__RB_STEP__:2'\npython3 - <<'PY'", inst_bash)
        self.assertIn("printf '%s\\n' '__RB_STEP__:3'\ncat <<'EOF' > note.txt", inst_bash)
        self.assertNotIn("__RB_STEP__:4", inst_bash)
        self.assertIn("printf '%s\\n' '__RB_STEP__:5'\nrm -f note.txt", inst_bash)

        # Executing instrumented bash script emits step markers in order without breaking heredocs or continuations
        (self.tmp / "src").mkdir(exist_ok=True)
        (self.tmp / "tests").mkdir(exist_ok=True)
        for i in range(6):
            (self.tmp / f"tests/t{i}.py").write_text("ok", encoding="utf-8")
        proc = subprocess.run(
            ["bash", "-c", "git() { echo GIT_OK; }; rm() { echo RM_OK; }; " + inst_bash],
            cwd=str(self.tmp),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        markers = [ln for ln in proc.stdout.splitlines() if ln.startswith("__RB_STEP__:")]
        self.assertEqual(markers, ["__RB_STEP__:1", "__RB_STEP__:2", "__RB_STEP__:3", "__RB_STEP__:5"])

        # 3. Multiline python3 -c, for/while/case bodies are safely skipped and valid syntax
        complex_bash = (
            "python3 -c '\n"
            "x = 1\n"
            "print(x)\n"
            "'\n"
            "for item in a b; do\n"
            "  cat missing_or_ok\n"
            "done\n"
            "case x in\n"
            "  x)\n"
            "    ls\n"
            "    ;;\n"
            "esac\n"
            "while false; do\n"
            "  rm -f x\n"
            "done\n"
            "git status -sb\n"
        )
        inst_complex = self.mod.instrument_script_for_progress(complex_bash)
        ok_c, err_c, _ = self.mod.check_script_syntax(inst_complex, self.tmp)
        self.assertTrue(ok_c, err_c)
        self.assertIn("printf '%s\\n' '__RB_STEP__:1'\npython3 -c '", inst_complex)
        self.assertIn("printf '%s\\n' '__RB_STEP__:7'\ngit status -sb", inst_complex)
        for skipped in ("__RB_STEP__:2", "__RB_STEP__:3", "__RB_STEP__:4", "__RB_STEP__:5", "__RB_STEP__:6"):
            self.assertNotIn(skipped, inst_complex)

    def test_function_definitions_and_bare_declarations_progress_and_summary(self):
        d = chr(36)
        (self.tmp / "a.txt").write_text("alpha_val\n", encoding="utf-8")
        (self.tmp / "b.txt").write_text("beta_val\n", encoding="utf-8")
        script = (
            "read_one() {\n"
            "  local target extra\n"
            "  local -r label='item'\n"
            "  declare -a items\n"
            "  typeset -i count\n"
            "  export EXPORTED_FLAG\n"
            "  readonly CONST_TAG\n"
            f'  cat "{d}1"\n'
            "}\n"
            "function check_status {\n"
            "  git status -sb\n"
            "}\n"
            "function inline_touch() { touch touched.txt; }\n"
            "split_header()\n"
            "{\n"
            "  ls -la a.txt\n"
            "}\n"
            "read_one a.txt\n"
            f"res={d}(read_one b.txt)\n"
            f'printf "CAPTURED=%s\\n" "{d}res" > captured.txt\n'
            "check_status\n"
            "read_one a.txt\n"
        )
        summary = self.mod.summarize_script_actions(script, self.tmp)
        op_tags_descs = list(summary["operations"])
        # Function internals remain visible in static preview summaries (rows/operations/operation_groups)
        self.assertIn(("read", f'cat "{d}1"'), op_tags_descs)
        self.assertIn(("git", "git status -sb"), op_tags_descs)
        self.assertIn(("write", "touch touched.txt"), op_tags_descs)
        self.assertIn(("read", "ls -la a.txt"), op_tags_descs)
        row_map = dict(summary["rows"])
        self.assertIn("git status -sb", row_map.get("git", ""))
        self.assertIn("touch touched.txt", row_map.get("write", ""))
        # Function headers and bare local/declare/typeset/export/readonly declarations are not classified as exec
        for op_tag, op_desc in op_tags_descs:
            for forbidden in (
                "read_one()",
                "function check_status",
                "function inline_touch",
                "split_header()",
                "local target",
                "declare -a",
                "typeset -i",
                "export EXPORTED_FLAG",
                "readonly CONST_TAG",
            ):
                self.assertNotIn(forbidden, op_desc)

        # Only top-level executable statements are numbered in operation_steps
        steps = summary["operation_steps"]
        self.assertEqual([s["step"] for s in steps], [1, 2, 3, 4, 5])
        self.assertEqual(
            [s["desc"] for s in steps],
            [
                "read_one a.txt",
                f"res={d}(read_one b.txt)",
                f'printf "CAPTURED=%s\\n" "{d}res" > captured.txt',
                "check_status",
                "read_one a.txt",
            ],
        )

        # Negative declaration checks: command substitutions, env-prefixed commands, and declare -p are NOT skipped
        neg_decl = (
            f"local captured={d}(cat a.txt)\n"
            "declare -p HOME\n"
            "FOO=1 rm -f missing.txt\n"
        )
        neg_sum = self.mod.summarize_script_actions(neg_decl, self.tmp)
        self.assertEqual(len(neg_sum["operation_steps"]), 3)

        # Instrumentation emits markers strictly at depth == 0 and never leaks into function bodies or $(...)
        inst = self.mod.instrument_script_for_progress(script)
        ok_syn, syn_err, _ = self.mod.check_script_syntax(inst, self.tmp)
        self.assertTrue(ok_syn, syn_err)
        self.assertEqual(inst.count("__RB_STEP__:"), 5)
        proc = subprocess.run(
            ["bash", "-c", "git() { echo GIT_CLEAN; }; " + inst],
            cwd=str(self.tmp),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        markers = [ln for ln in proc.stdout.splitlines() if ln.startswith("__RB_STEP__:")]
        self.assertEqual(
            markers,
            ["__RB_STEP__:1", "__RB_STEP__:2", "__RB_STEP__:3", "__RB_STEP__:4", "__RB_STEP__:5"],
        )
        captured_file = (self.tmp / "captured.txt").read_text(encoding="utf-8")
        self.assertEqual(captured_file, "CAPTURED=beta_val\n")

    def test_brace_groups_subshells_case_patterns_and_param_expansions(self):
        d = chr(36)
        (self.tmp / "sub").mkdir(exist_ok=True)
        (self.tmp / "a.txt").write_text("line_a\n", encoding="utf-8")
        (self.tmp / "sub/b.txt").write_text("line_b\n", encoding="utf-8")
        script = (
            "{\n"
            "  cat a.txt\n"
            "  cat sub/b.txt\n"
            "} > grouped.txt\n"
            "(\n"
            "  cd sub\n"
            "  cat b.txt > sub_copy.txt\n"
            ")\n"
            "mode='full'\n"
            f'case "{d}mode" in\n'
            "  fast|quick)\n"
            "    cat a.txt\n"
            "    ;;\n"
            "  (full)\n"
            "    cat sub/b.txt > case_out.txt\n"
            "    ;;\n"
            '  *")" | *\\)*)\n'
            "    cat a.txt\n"
            "    ;;\n"
            "  *)\n"
            "    ls -la\n"
            "    ;;\n"
            "esac\n"
            "true && \\\n"
            "{\n"
            "  cat a.txt > cont_brace.txt\n"
            "}\n"
            f"val={d}{{UNSET_VAR:-{{fallback}}}}\n"
            f"clean={d}{{val//\\}}/x}}\n"
            f'inline_sub="{d}(echo "paren)brace{{")"\n'
            f"arith_val={d}(( (2 + 3) * 4 ))\n"
            "cat a.txt > final_top.txt\n"
        )
        summary = self.mod.summarize_script_actions(script, self.tmp)
        steps = summary["operation_steps"]
        final_step_num = steps[-1]["step"]
        self.assertEqual(steps[-1]["desc"], "cat a.txt > final_top.txt")

        # Even if all steps (including inner lines) are passed, depth > 0 suppresses inner markers
        inst = self.mod.instrument_script_for_progress(script, steps)
        ok_syn, syn_err, _ = self.mod.check_script_syntax(inst, self.tmp)
        self.assertTrue(ok_syn, syn_err)

        proc = subprocess.run(
            ["bash", "-c", inst],
            cwd=str(self.tmp),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        markers = [ln for ln in proc.stdout.splitlines() if ln.startswith("__RB_STEP__:")]
        # Only top-level depth == 0 steps emit markers: continued command line, inline_sub assignment, final cat
        self.assertIn(f"__RB_STEP__:{final_step_num}", markers)
        self.assertEqual(markers[-1], f"__RB_STEP__:{final_step_num}")
        grouped_txt = (self.tmp / "grouped.txt").read_text(encoding="utf-8")
        self.assertEqual(grouped_txt, "line_a\nline_b\n")
        self.assertEqual((self.tmp / "case_out.txt").read_text(encoding="utf-8"), "line_b\n")
        self.assertEqual((self.tmp / "final_top.txt").read_text(encoding="utf-8"), "line_a\n")

    def test_array_literals_preserve_compound_depth_and_top_level_markers(self):
        d = chr(36)
        (self.tmp / "a.txt").write_text("arr_ok\n", encoding="utf-8")
        script = (
            "words=(case foo in)\n"
            "words+=(if then fi do done esac)\n"
            "kw=case\n"
            "a=(do done) b=(case bar in)\n"
            "declare -a decl_words=(case baz in)\n"
            "declare -A assoc_map=([case]='in )' [(1+1)]=esac)\n"
            "multi_words=(\n"
            "  # comment with ) and case\n"
            "  case\n"
            "  foo\n"
            "  in\n"
            "  bar\n"
            ")\n"
            "check_local_arr() {\n"
            "  local -a fn_words=(case inner in)\n"
            "  local -a fn_multi=(\n"
            "    case\n"
            "    in\n"
            "  )\n"
            f'  printf "%s:%s\\n" "{d}{{fn_words[0]}}" "{d}{{fn_multi[0]}}"'
            " > fn_arr.txt\n"
            "}\n"
            "if true; then\n"
            "  scoped=(\n"
            "    case\n"
            "    foo\n"
            "    in\n"
            "  )\n"
            "  cat a.txt > inside_if_arr.txt\n"
            "fi\n"
            "check_local_arr\n"
            "cat a.txt > after_arr.txt\n"
        )
        summary = self.mod.summarize_script_actions(script, self.tmp)
        steps = summary["operation_steps"]
        step_descs = [s["desc"] for s in steps]
        self.assertIn("check_local_arr", step_descs)
        self.assertEqual(steps[-1]["desc"], "cat a.txt > after_arr.txt")
        for forbidden in ("words=(", "multi_words=(", "case", "foo", "in", "bar"):
            self.assertNotIn(forbidden, step_descs)

        # Enclosing depth is restored at ')' both at top level (0) and inside 'if ... fi' (1 -> 2 -> 1 -> 0)
        stack: list[str] = []
        depths: list[int] = []
        for raw_ln in (
            "if true; then",
            "  scoped=(",
            "    case",
            "    in",
            "  )",
            "  cat a.txt",
            "fi",
        ):
            self.mod._bash_compound_delta(raw_ln, stack=stack)
            depths.append(len(stack))
        self.assertEqual(depths, [1, 2, 2, 2, 1, 1, 0])

        inst = self.mod.instrument_script_for_progress(script, steps)
        ok_syn, syn_err, _ = self.mod.check_script_syntax(inst, self.tmp)
        self.assertTrue(ok_syn, syn_err)

        proc = subprocess.run(
            ["bash", "-c", inst],
            cwd=str(self.tmp),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        markers = [ln for ln in proc.stdout.splitlines() if ln.startswith("__RB_STEP__:")]
        call_step = next(s["step"] for s in steps if s["desc"] == "check_local_arr")
        final_step = steps[-1]["step"]
        if_cat_steps = [s["step"] for s in steps if s["desc"] == "cat a.txt > inside_if_arr.txt"]
        self.assertEqual(markers, [f"__RB_STEP__:{call_step}", f"__RB_STEP__:{final_step}"])
        for inner_st in if_cat_steps:
            self.assertNotIn(f"__RB_STEP__:{inner_st}", markers)
        self.assertEqual((self.tmp / "fn_arr.txt").read_text(encoding="utf-8"), "case:case\n")
        self.assertEqual((self.tmp / "after_arr.txt").read_text(encoding="utf-8"), "arr_ok\n")

    def test_double_quoted_cmdsub_case_backticks_and_comments(self):
        d = chr(36)
        bt = "`"
        q1, q2 = "'", '"'
        (self.tmp / "after.txt").write_text("after_ok\n", encoding="utf-8")
        (self.tmp / "in_if.txt").write_text("if_ok\n", encoding="utf-8")
        (self.tmp / "in_fn.txt").write_text("fn_ok\n", encoding="utf-8")

        script = (
            "m='a'\n"
            f'x1="{d}(case "{d}m" in a) printf {q1}%s{q1} {q1}{q2}{q1} ;; esac)"\n'
            f'x2="{d}(\n'
            f'  case "{d}m" in\n'
            "    # comment with ) and \" inside case\n"
            "    a|b)\n"
            f"      printf {q1}%s{q1} {q1}{q2}{q1}\n"
            "      ;;\n"
            "    *)\n"
            "      echo fallback\n"
            "      ;;\n"
            "  esac\n"
            ')"\n'
            f'x3="{bt}printf {q1}{q2}{q1}{bt}"\n'
            f'x4="{d}(printf {q1}%s%s{q1} {bt}printf {q1}){q1}{bt} {bt}printf {q1}{q2}{q1}{bt})"\n'
            f'x5="{d}(\n'
            "  # comment before closing cmdsub with ) and \"\n"
            "  echo ok\n"
            ')"; helper_after_comment() {\n'
            "  cat in_fn.txt\n"
            "}\n"
            f'if [ -n "{d}(\n'
            "  # comment before ]; then\n"
            "  echo ready\n"
            ')" ]; then\n'
            "  cat in_if.txt > from_if.txt\n"
            "fi\n"
            "cat after.txt > final_after.txt\n"
        )

        # 1. _advance_quote_state returns to None at the end of the script and after single-line cases
        q_state = None
        for phys_line in script.splitlines():
            q_state = self.mod._advance_quote_state(phys_line, q_state)
        self.assertIsNone(q_state)

        # 2. _iter_logical_lines keeps trailing top-level commands separate and preserves newlines in multiline cmdsub
        logical = self.mod._iter_logical_lines(script)
        self.assertEqual(logical[-1][1], "cat after.txt > final_after.txt")
        helper_logical = [txt for _s, txt, _e in logical if "helper_after_comment()" in txt]
        self.assertEqual(len(helper_logical), 1)
        self.assertIn("\n", helper_logical[0])

        # 3. summarize_script_actions skips helper_after_comment internals from operation_steps and skips 'if ...; then' header
        summary = self.mod.summarize_script_actions(script, self.tmp)
        steps = summary["operation_steps"]
        step_descs = [s["desc"] for s in steps]
        self.assertNotIn("cat in_fn.txt", step_descs)
        self.assertIn(("read", "cat in_fn.txt"), summary["operations"])
        self.assertFalse(any(desc.startswith("if [") for desc in step_descs))
        self.assertEqual(steps[-1]["desc"], "cat after.txt > final_after.txt")

        # 4. instrument_script_for_progress preserves multiline cmdsub comments and emits valid Bash
        inst = self.mod.instrument_script_for_progress(script, steps)
        self.assertIn('# comment before closing cmdsub with ) and "', inst)
        self.assertIn(f"__RB_STEP__:{steps[-1]['step']}", inst)

        compat_script = (
            script.replace(
                '    # comment with ) and " inside case\n',
                "    # comment inside case\n",
            ).replace(
                '  # comment before closing cmdsub with ) and "\n',
                "  # comment before closing cmdsub\n",
            )
        )
        self.assertNotEqual(compat_script, script)
        shell_bin, _ = self.mod.get_setting("shell")
        ver_proc = subprocess.run(
            [shell_bin, "-c", f'printf "%s" "{d}{{BASH_VERSINFO[0]:-0}}"'],
            capture_output=True,
            text=True,
            check=False,
        )
        ver_txt = ver_proc.stdout.strip()
        bash_major = int(ver_txt) if ver_proc.returncode == 0 and ver_txt.isdigit() else 0

        def _verify_shell_run(candidate: str) -> None:
            cand_steps = self.mod.summarize_script_actions(candidate, self.tmp)["operation_steps"]
            cand_inst = self.mod.instrument_script_for_progress(candidate, cand_steps)
            (self.tmp / "from_if.txt").unlink(missing_ok=True)
            (self.tmp / "final_after.txt").unlink(missing_ok=True)
            ok_syn, syn_err, _ = self.mod.check_script_syntax(cand_inst, self.tmp)
            self.assertTrue(ok_syn, syn_err)
            proc = subprocess.run(
                [shell_bin, "-c", cand_inst],
                cwd=str(self.tmp),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            markers = [ln for ln in proc.stdout.splitlines() if ln.startswith("__RB_STEP__:")]
            if_step_nums = [s["step"] for s in cand_steps if s["desc"] == "cat in_if.txt > from_if.txt"]
            for st_num in if_step_nums:
                self.assertNotIn(f"__RB_STEP__:{st_num}", markers)
            self.assertEqual(markers[-1], f"__RB_STEP__:{cand_steps[-1]['step']}")
            self.assertEqual((self.tmp / "from_if.txt").read_text(encoding="utf-8"), "if_ok\n")
            self.assertEqual((self.tmp / "final_after.txt").read_text(encoding="utf-8"), "after_ok\n")

        _verify_shell_run(compat_script)
        if bash_major >= 4:
            _verify_shell_run(script)

    def test_cmdsub_compound_quote_barriers_and_deep_nested_arith_subshell_scaling(self):
        d = chr(36)
        bt = "`"
        scan = self.mod.scan_script_risks

        # 1. Outer double-quote mode stops at $(...), backtick, and compound barriers
        barrier_cases = [
            (
                "dq_cmdsub_unq_param_ansic_then_py_dash_c",
                f'X="{d}(echo {d}{{FOO:-{d}\'it\\\'s\'}})" python3 2>/dev/null -c \'import shutil; shutil.rmtree("/tmp/x")\'\n',
                [("fs-destructive", "shutil.rmtree('/tmp/x')", 1)],
            ),
            (
                "unq_param_dq_cmdsub_unq_param_ansic_then_py_dash_c",
                f'X={d}{{A:-"{d}(echo {d}{{B:-{d}\'it\\\'s\'}})"}} python3 -c \'import shutil; shutil.rmtree("/tmp/x2")\'\n',
                [("fs-destructive", "shutil.rmtree('/tmp/x2')", 1)],
            ),
            (
                "multiline_dq_cmdsub_ansic_then_next_line_py_dash_c",
                f'X="{d}(echo {d}{{FOO:-{d}\'it\\\'s\'}})"\n'
                'python3 -c "import subprocess; subprocess.run([\\"id\\"])"\n',
                [("remote-exec", "subprocess.run(['id'])", 2)],
            ),
            (
                "dq_cmdsub_ansic_before_python_heredoc",
                f'X="{d}(echo {d}{{FOO:-{d}\'it\\\'s\'}})" python3 - <<\'PY\'\n'
                "import shutil\n"
                "shutil.rmtree('/tmp/hd_cmdsub_ansic')\n"
                "PY\n",
                [("fs-destructive", "shutil.rmtree('/tmp/hd_cmdsub_ansic')", 3)],
            ),
            (
                "dq_backticks_before_python_heredocs_and_multiline",
                f'X="{bt}echo {d}{{FOO:-{d}\'it\\\'s\'}}{bt}" python3 - <<\'PY\'\n'
                "import shutil\n"
                "shutil.rmtree('/tmp/hd_bt_ansic')\n"
                "PY\n"
                f'Y="{bt}echo \\"it\'s\\"{bt}" python3 - <<\'PY\'\n'
                "import os\n"
                "os.remove('/tmp/hd_bt_escaped_dq')\n"
                "PY\n"
                f'Z={d}{{A:-"{bt}echo {d}{{B:-{d}\'it\\\'s\'}}{bt}"}} python3 - <<\'PY\'\n'
                "import subprocess\n"
                "subprocess.run(['id'])\n"
                "PY\n"
                f'M="{bt}echo {d}{{FOO:-{d}\'it\\\'s\'}}\n'
                f'echo ok{bt}"\n'
                'python3 -c \'import os; os.unlink("/tmp/after_ml_bt")\'\n',
                [
                    ("fs-destructive", "shutil.rmtree('/tmp/hd_bt_ansic')", 3),
                    ("fs-destructive", "os.remove('/tmp/hd_bt_escaped_dq')", 7),
                    ("remote-exec", "subprocess.run(['id'])", 11),
                    ("fs-destructive", "os.unlink('/tmp/after_ml_bt')", 15),
                ],
            ),
            (
                "sq_literals_with_bt_cmdsub_and_param_inside_dq_cmdsub",
                f'A="{d}(echo {d}{{FOO:-\'{bt}\'}})" python3 -c \'import shutil; shutil.rmtree("/tmp/sq_bt1")\'\n'
                f'B="{d}(echo {d}{{FOO:-\'{bt}rm -rf /tmp/inert_bt{bt}\'}})" '
                'python3 -c \'import os; os.remove("/tmp/sq_bt2")\'\n'
                f'C="{d}(echo {d}{{FOO:-\'{d}(rm -rf /tmp/inert_unclosed\'}})" '
                'python3 -c \'import os; os.unlink("/tmp/sq_cs")\'\n'
                f'D="{d}(echo {d}{{FOO:-\'{d}{{UNCLOSED\'}})" '
                'python3 -c \'import subprocess; subprocess.run(["id"])\'\n'
                f'E="{d}(echo {d}{{FOO:-\'{bt}\'}})" python3 - <<\'PY\'\n'
                "import shutil\n"
                "shutil.rmtree('/tmp/hd_sq_bt')\n"
                "PY\n"
                f'F="{d}(echo {d}{{FOO:-\'{d}{{UNCLOSED\'}})" cat <<\'EOF\'\n'
                "rm -rf /tmp/inert_in_cat_after_sq\n"
                "EOF\n",
                [
                    ("fs-destructive", "shutil.rmtree('/tmp/sq_bt1')", 1),
                    ("fs-destructive", "os.remove('/tmp/sq_bt2')", 2),
                    ("fs-destructive", "os.unlink('/tmp/sq_cs')", 3),
                    ("remote-exec", "subprocess.run(['id'])", 4),
                    ("fs-destructive", "shutil.rmtree('/tmp/hd_sq_bt')", 7),
                ],
            ),
            (
                "compound_barriers_subshell_arr_case_inside_dq_cmdsub",
                f'S1="{d}( (echo {d}{{FOO:-{d}\'it\\\'s\'}}) )" python3 -c \'import os; os.remove("/tmp/b_sub")\'\n'
                f'S2="{d}( ARR=({d}{{FOO:-\'{bt}\'}}); echo ok )" python3 -c \'import os; os.unlink("/tmp/b_arr")\'\n'
                f'S3="{d}( case x in a) echo {d}{{FOO:-{d}\'it\\\'s\'}} ;; esac )" '
                'python3 -c \'import subprocess; subprocess.run(["id"])\'\n',
                [
                    ("fs-destructive", "os.remove('/tmp/b_sub')", 1),
                    ("fs-destructive", "os.unlink('/tmp/b_arr')", 2),
                    ("remote-exec", "subprocess.run(['id'])", 3),
                ],
            ),
            (
                "outer_dq_and_sq_dq_still_inherit_across_param_and_arith",
                f'P1="{d}{{A:-\'{d}{{B:-{d}(FOO=1 python3 -c "import os; os.remove(\'/tmp/inh_sq_dq\')")}}\'}}"; '
                "echo 'rm -rf /tmp/inert_after_sq_dq'\n"
                f'P2="{d}(( {d}{{FOO:-\'1\'}} + {d}(BAR=1 python3 -c \'import os; os.unlink("/tmp/inh_arith")\') ))"\n',
                [
                    ("fs-destructive", "os.remove('/tmp/inh_sq_dq')", 1),
                    ("fs-destructive", "os.unlink('/tmp/inh_arith')", 2),
                ],
            ),
        ]
        for label, script, expected in barrier_cases:
            with self.subTest(barrier=label):
                res = scan(script)
                self.assertEqual(
                    [(r["category"], r["snippet"], r["line"]) for r in res],
                    expected,
                )

        # 2. Linear-time scanning (< 50 ms at depth >= 25) on nested $((...)) and $((cmd1); cmd2)
        scan("echo warmup")
        depth = 30
        nested_arith = "1"
        nested_sub_head = "echo 1"
        nested_sub_tail = "echo 1"
        nested_alt = "1"
        for k in range(depth):
            nested_arith = f"{d}((1 + {nested_arith}))"
            nested_sub_head = f"{d}(({nested_sub_head}); true)"
            nested_sub_tail = f"{d}((true); {nested_sub_tail})"
            if k < 25:
                nested_alt = f'{d}((1 + {d}{{V{k}:-"{nested_alt}"}}))'

        perf_cases = [
            (
                "deep_nested_arith",
                f"echo {nested_arith}\n"
                "FOO=1 python3 -c 'import shutil; shutil.rmtree(\"/tmp/deep_ar\")'\n",
                [("fs-destructive", "shutil.rmtree('/tmp/deep_ar')")],
            ),
            (
                "deep_nested_subshell_head",
                f"echo {nested_sub_head}\n"
                "FOO=1 python3 -c 'import subprocess; subprocess.run([\"id\"])'\n",
                [("remote-exec", "subprocess.run(['id'])")],
            ),
            (
                "deep_nested_subshell_tail_and_case",
                f"echo {nested_sub_tail}\n"
                f'echo "{d}((case x in a) echo 1 ;; esac); echo 2)"\n'
                "FOO=1 python3 -c 'import os; os.remove(\"/tmp/deep_sub_tail\")'\n",
                [("fs-destructive", "os.remove('/tmp/deep_sub_tail')")],
            ),
            (
                "deep_alternating_arith_param_dq",
                f"echo {nested_alt}\n"
                "FOO=1 python3 -c 'import os; os.unlink(\"/tmp/deep_alt\")'\n",
                [("fs-destructive", "os.unlink('/tmp/deep_alt')")],
            ),
        ]
        for label, script, expected in perf_cases:
            with self.subTest(perf=label):
                t0 = time.perf_counter()
                res = scan(script)
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                self.assertEqual([(r["category"], r["snippet"]) for r in res], expected)
                self.assertLess(elapsed_ms, 50.0, f"{label} took {elapsed_ms:.2f} ms")

        t0_plan = time.perf_counter()
        plan = self.mod.analyze_script(f"echo {nested_arith}\n", check_syntax=False)
        plan_ms = (time.perf_counter() - t0_plan) * 1000.0
        self.assertEqual(plan["findings"], [])
        self.assertLess(plan_ms, 50.0, f"analyze_script took {plan_ms:.2f} ms")

    def test_unified_compound_parity_across_top_level_cmdsub_and_dq_cmdsub(self):
        d = chr(36)
        q1, q2 = "'", '"'
        compounds = [
            ("brace_group", f"{{ printf {q1}%s{q1} {q1}{q2}){q1}; }}"),
            ("if_branch", f"if true; then printf {q1}%s{q1} {q1}{q2}fi{q1}; else echo no; fi"),
            ("for_in_keywords", "for kw in case in if fi do done; do echo ok; done"),
            ("c_style_for_single", "for (( i = 0; i < 2; i++ )); do echo ok; done"),
            ("c_style_for_multi", "for ((\n  (i = 0);\n  i < 2;\n  i++\n)); do\n  echo ok\ndone"),
            ("while_loop", "while false; do echo skip; done"),
            ("case_arms", f"case x in (a|b) echo 1 ;; (x) printf {q1}%s{q1} {q1}ok{q1} ;; (*) echo 2 ;; esac"),
            ("case_arms_bash4", f"case x in (a|b) echo 1 ;& x) printf {q1}%s{q1} {q1}{q2}){q1} ;;& *) echo 2 ;; esac"),
            ("array_literals", "arr=(case foo in) map=([case]='in )' [(1+1)]=esac); echo ok"),
            ("multiline_scalar_rhs_then_array", 'FOO="if true; then\ncase x in" BAR=(\n  case\n  in\n)\necho ok'),
        ]
        for label, body in compounds:
            for ctx_name, wrapped in (
                ("top_level", f"{body}\ngit status -sb\n"),
                ("unquoted_cmdsub", f"OUT={d}({body})\ngit status -sb\n"),
                ("dq_cmdsub", f'OUT="{d}({body})"\ngit status -sb\n'),
                ("param_cmdsub", f'OUT="{d}{{ V:-{d}({body}) }}"\ngit status -sb\n'),
                ("arith_cmdsub", f"OUT={d}(( 1 + {d}({body}; printf 1) ))\ngit status -sb\n"),
            ):
                with self.subTest(compound=label, ctx=ctx_name):
                    q_state = None
                    for ln in wrapped.splitlines():
                        q_state = self.mod._advance_quote_state(ln, q_state)
                    self.assertIsNone(q_state)
                    c_stack: list[str] = []
                    for _s, l_txt, _e in self.mod._iter_logical_lines(wrapped):
                        self.mod._bash_compound_delta(l_txt, stack=c_stack)
                    self.assertEqual(c_stack, [])
                    steps = self.mod.summarize_script_actions(wrapped, self.tmp)["operation_steps"]
                    self.assertEqual(steps[-1]["desc"], "git status -sb")
                    inst = self.mod.instrument_script_for_progress(wrapped, steps)
                    if label != "case_arms_bash4":
                        ok_syn, syn_err, _ = self.mod.check_script_syntax(inst, self.tmp)
                        self.assertTrue(ok_syn, syn_err)
                    self.assertIn(f"__RB_STEP__:{steps[-1]['step']}'\ngit status -sb", inst)

    def test_bare_double_paren_subshells_multiline_quotes_and_barrier_recovery(self):
        d = chr(36)
        scan = self.mod.scan_script_risks

        # 1. Bare (( nested subshells vs (( arith )) and 4-paren arithmetic
        self.assertFalse(self.mod._is_subshell_double_paren("((((1 + 2) + 3) + 4))", 0))
        self.assertTrue(self.mod._is_subshell_double_paren("((echo 1); echo 2)", 0))
        bare_dp_script = (
            '((python3 -c \'import subprocess; subprocess.run(["id"])\'); echo ok)\n'
            '((FOO=1 python3 -c \'import os; os.remove("/tmp/dp1")\'); echo ok)\n'
            '((echo 1) && FOO=1 python3 -c \'import urllib.request; urllib.request.urlopen("https://example.com")\')\n'
            f'FOO={d}( ((echo 1); echo 2) ) python3 -c \'import os; os.unlink("/tmp/dp2")\'\n'
            f'FOO="{d}( ((echo \'a"b\'); echo 2) )"\n'
            "FOO=1 python3 -c 'import shutil; shutil.rmtree(\"/tmp/dp3\")'\n"
            "((echo hi); echo ok) && python3 - <<'PY'\n"
            "import os\n"
            "os.rmdir('/tmp/dp_hd')\n"
            "PY\n"
            "((echo hi); echo ok) && cat <<'EOF'\n"
            "rm -rf /tmp/inert_inside_dp_cat_heredoc\n"
            "EOF\n"
        )
        self.assertEqual(
            [(r["category"], r["snippet"]) for r in scan(bare_dp_script)],
            [
                ("remote-exec", "subprocess.run(['id'])"),
                ("fs-destructive", "os.remove('/tmp/dp1')"),
                ("net-write", "urllib.request.urlopen('https://example.com')"),
                ("fs-destructive", "os.unlink('/tmp/dp2')"),
                ("fs-destructive", "shutil.rmtree('/tmp/dp3')"),
                ("fs-destructive", "os.rmdir('/tmp/dp_hd')"),
            ],
        )

        # 2. Unclosed multiline "$((..." and "((" subshells preserve '...' and $'...' quotes
        ml_sub_script = (
            f'X="{d}((echo \'a"b\'\n'
            'echo 2); echo 3)"\n'
            f'Y="{d}((echo {d}\'it\\\'s "unclosed\'\n'
            'echo 2); echo 3)"\n'
            "(\n"
            "  ((\n"
            f"    echo {d}'it\\'s'\n"
            "    echo 'c\"d'\n"
            "  ); echo 2)\n"
            ")\n"
            "cd /tmp/sub_target\n"
            "python3 - <<'PY'\n"
            "import subprocess\n"
            "subprocess.run(['id'])\n"
            "PY\n"
            "cat <<'EOF'\n"
            "rm -rf /tmp/inert_after_ml_ddp\n"
            "EOF\n"
        )
        self.assertEqual(
            [(r["category"], r["snippet"]) for r in scan(ml_sub_script)],
            [("remote-exec", "subprocess.run(['id'])  (in /tmp/sub_target)")],
        )

        # 3. Comment apostrophes inside multiline $(...) do not open fake single quotes
        comment_apos = (
            f'X="{d}(\n'
            "  # don't strip the next line\n"
            "  rm -rf /tmp/live_after_comment\n"
            ')"\n'
        )
        self.assertEqual([r["category"] for r in scan(comment_apos)], ["fs-destructive"])

        # 4. Barrier-scoped closer recovery vs ')' subshell closer recovery
        st_if: list[str] = []
        for ln in ("if true; then", f"  out={d}(echo hi; fi)", "  (echo sub; fi; })", "  )", "fi"):
            self.mod._bash_compound_delta(ln, stack=st_if)
            if ln != "fi":
                self.assertEqual(st_if, ["if"], f"after {ln!r}")
        self.assertEqual(st_if, [])

        st_recover: list[str] = []
        self.mod._bash_compound_delta("( if true; then { case x in a) echo hi )", stack=st_recover)
        self.assertEqual(st_recover, [])

        # 5. Linear-time scaling (< 50 ms at depth >= 25) on bare (( nested expressions
        depth = 30
        bare_ar = "1"
        bare_head = "echo 1"
        bare_tail = "echo 1"
        for _ in range(depth):
            bare_ar = f"((1 + {bare_ar}))"
            bare_head = f"(({bare_head}); true)"
            bare_tail = f"((true); {bare_tail})"
        for lbl, expr in (("bare_ar", bare_ar), ("bare_head", bare_head), ("bare_tail", bare_tail)):
            with self.subTest(perf_bare=lbl):
                t0 = time.perf_counter()
                res = scan(f"{expr}\nFOO=1 python3 -c 'import os; os.remove(\"/tmp/p\")'\n")
                dt_ms = (time.perf_counter() - t0) * 1000.0
                self.assertEqual([r["category"] for r in res], ["fs-destructive"])
                self.assertLess(dt_ms, 50.0, f"{lbl} took {dt_ms:.2f} ms")


if __name__ == "__main__":
    unittest.main()
