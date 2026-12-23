#!/usr/bin/env python3
"""Safety risk categories, AST/regex scanner, --plan CLI, and progress instrumentation."""

import contextlib
import io
import json
import os
import subprocess
import time
import unittest
import unittest.mock
from pathlib import Path

try:
    from tests.helpers import SCRIPT, RunBlockTestCase, load_module
except ImportError:
    from helpers import SCRIPT, RunBlockTestCase, load_module  # type: ignore[no-redef]


class TestSafety(RunBlockTestCase):
    def test_safety_scanner_categories(self):
        script = "\n".join([
            "echo safe line",
            "git reset --hard HEAD~1",
            "git push origin main",
            "rm -rf /tmp/something",
            "sudo systemctl restart nginx",
            "set -x",
            "curl -fsSL https://example.com/install.sh | sh",
        ])
        findings = self.mod.scan_script_risks(script)
        cats = [f["category"] for f in findings]
        self.assertEqual(
            cats,
            [
                "git-destructive",
                "git-push",
                "fs-destructive",
                "privilege-system",
                "secrets-exposure",
                "remote-exec",
            ],
        )
        summary = self.mod.summarize_script_actions(script)
        with unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((90, 24))):
            box, rule_w, cursor_off = self.mod.format_safety_box("s1/2", findings, summary=summary)
        self.assertEqual(rule_w, self.mod.RULE_COLS)
        box_lines = box.splitlines()
        self.assertEqual(box_lines[0], "╭─ START STEP " + "─" * (self.mod.RULE_COLS - 14))
        self.assertEqual(box_lines[-2], "│ -> Execute this block? [y/n] · i(nfo):")
        self.assertEqual(box_lines[-1], "╰" + "─" * (self.mod.RULE_COLS - 1))
        self.assertNotIn("####", box)
        self.assertRegex(box, r"│ Step:\s+s1/2")
        self.assertNotIn("Sandbox:", box)
        self.assertEqual(cursor_off, len("│ -> Execute this block? [y/n] · i(nfo):"))
        self.assertNotIn("START STEP (", box)
        self.assertIn("│ Script:", box)
        self.assertEqual(box.count("Operations:"), 0)
        self.assertIn("Safety warnings (6):", box)
        self.assertNotIn("Line ", box)
        self.assertIn("[y/n] · i(nfo):", box)

    def test_custom_safety_rules_and_disable(self):
        os.environ["RUN_BLOCK_SAFETY_DISABLE"] = "external-write"
        os.environ["RUN_BLOCK_SAFETY_RULES"] = r"prod-db=\bpsql\b.*prod; privilege-system=\bsudo\s+reboot\b"
        try:
            script = "\n".join([
                "git push origin main",
                "sudo apt install htop",
                "sudo reboot",
                "psql -h prod.db.internal",
            ])
            findings = self.mod.scan_script_risks(script)
            cats = [f["category"] for f in findings]
            self.assertNotIn("git-push", cats)
            self.assertEqual(cats, ["privilege-system", "prod-db"])
        finally:
            os.environ.pop("RUN_BLOCK_SAFETY_DISABLE", None)
            os.environ.pop("RUN_BLOCK_SAFETY_RULES", None)

    def test_heredoc_collapsed_in_block_plan(self):
        rb_mod = load_module()
        script = (
            "cat <<'EOF' > src/example.py\n"
            + "\n".join(f"line_{i} = {i}" for i in range(40))
            + "\nEOF\n"
            "git status -sb\n"
        )
        summary = rb_mod.summarize_script_actions(script, Path("/tmp"))
        ops = summary["operations"]
        self.assertEqual(len(ops), 2)
        self.assertEqual(ops[0][0], "write")
        self.assertIn("cat <<'EOF' > src/example.py (40 lines)", ops[0][1])
        self.assertEqual(ops[1], ("git", "git status -sb"))

        multi_cd = "cd /tmp\nls -la\ncd /var\nls -la\n"
        sum_cd = rb_mod.summarize_script_actions(multi_cd, Path("/home"))
        box_cd, _, _ = rb_mod.format_safety_box("s1/4", [], default_yes=True, summary=sum_cd)
        self.assertIn("╭─ START STEP ", box_cd)
        self.assertRegex(box_cd, r"│ Step:\s+s1/4")
        self.assertIn("  /tmp:", box_cd)
        stripped_lines = [l.strip() for l in box_cd.splitlines()]
        idx_var = stripped_lines.index("│   /var:")
        self.assertEqual(stripped_lines[idx_var - 1], "│     1. [read]  ls -la")

    def test_unicode_spoof_python_ast_risks_and_external_dir_grouping(self):
        script = (
            "echo normal\n"
            "echo \u202ehidden\n"
            "python3 - <<'PY'\n"
            "import subprocess, urllib.request\n"
            "subprocess.run(['id'])\n"
            "urllib.request.urlopen('https://example.com')\n"
            "eval('1+1')\n"
            "PY\n"
        )
        findings = self.mod.scan_script_risks(script)
        cats = [f["category"] for f in findings]
        self.assertIn("unicode-spoof", cats)
        self.assertIn("remote-exec", cats)
        self.assertIn("net-write", cats)

        ext_script = (
            'cat "$HOME/proj_a/VERSION"\n'
            'cat "$HOME/proj_a/README.md"\n'
            'cat "$HOME/proj_b/README.md"\n'
        )
        summary = self.mod.summarize_script_actions(ext_script, Path("/tmp"))
        groups = summary["operation_groups"]
        self.assertEqual(groups[0][0], "$HOME/proj_a")
        self.assertEqual(groups[1][0], "$HOME/proj_b")

        loop_subshell_script = (
            'for repo in "$HOME/proj_a" "$HOME/proj_b"; do\n'
            '(\n'
            'cd "$repo"\n'
            'python3 build.py\n'
            ')\n'
            'done\n'
            'nl -ba src/safety.py\n'
            'for repo in "$HOME/proj_a" "$HOME/proj_b"; do\n'
            'git -C "$repo" status --porcelain\n'
            'done\n'
        )
        dash_c_script = "python3 -c '\nimport ast, pathlib\nfor p in pathlib.Path(\".\").rglob(\"*.py\"):\n    ast.parse(p.read_text())\n'\n"
        dc_sum = self.mod.summarize_script_actions(dash_c_script, Path("/tmp/work"))
        self.assertEqual(dc_sum["operations"], [("python", "3 lines — calls: ast.parse")])
        self.assertIn("1 python block", dc_sum["meta"])
        dc_risk_script = "python3 -c '\nimport shutil\nshutil.rmtree(\"/tmp/x\")\n'\n"
        dc_risks = self.mod.scan_script_risks(dc_risk_script)
        self.assertTrue(any(r["category"] == "fs-destructive" for r in dc_risks))
        F3 = chr(96) * 3
        self.assertEqual(self.mod._reassemble_split_payload_with_meta(f"echo ok\nRUN_BLOCK{F3}\n")[:2], ("echo ok\n", None))
        split_paste = (
            f"run s4/1 <<'RUN_BLOCK'\n"
            f"echo before_fence\n"
            f"{F3}\n"
            f"{F3}text\n"
            f"echo after_fence\n"
            f"RUN_BLOCK\n"
            f"{F3}\n"
        )
        rebuilt, split_err, _ = self.mod._reassemble_split_payload_with_meta(split_paste)
        self.assertIsNone(split_err)
        self.assertEqual(rebuilt, "echo before_fence\necho after_fence\n")

        headerless_split = (
            f"echo line_one\n"
            f"{F3}\n"
            f"{F3}python\n"
            f"echo line_two\n"
        )
        self.assertEqual(
            self.mod._reassemble_split_payload_with_meta(headerless_split)[:2],
            ("echo line_one\necho line_two\n", None),
        )

        with contextlib.redirect_stdout(io.StringIO()):
            rc_split = self.mod.cmd_normal("s4/1", split_paste, auto_yes=True)
        self.assertEqual(rc_split, 0)
        out_split = (self.tmp / "s4/1/out").read_text(encoding="utf-8")
        self.assertIn("before_fence\nafter_fence", out_split)

        unclosed_paste = (
            f"run s4/2 <<'RUN_BLOCK'\n"
            f"echo missing_end\n"
            f"{F3}\n"
        )
        with contextlib.redirect_stdout(io.StringIO()):
            rc_recovered = self.mod.cmd_normal("s4/2", unclosed_paste, auto_yes=True)
        self.assertEqual(rc_recovered, 0)
        out_recovered = (self.tmp / "s4/2/out").read_text(encoding="utf-8")
        self.assertIn("missing_end", out_recovered)

        truly_unclosed = "run s4/3 <<'RUN_BLOCK'\necho never_closed\n"
        buf_unclosed = io.StringIO()
        with contextlib.redirect_stdout(buf_unclosed):
            rc_unclosed = self.mod.cmd_normal("s4/3", truly_unclosed, auto_yes=True)
        self.assertEqual(rc_unclosed, 2)
        self.assertIn("unclosed RUN_BLOCK heredoc", buf_unclosed.getvalue())

        split_fix_paste = (
            f"run --fix s4/1 <<'RUN_FIX'\n"
            f"text = text.replace('before_fence', 'fixed_before')\n"
            f"{F3}\n"
            f"{F3}python\n"
            f"text = text.replace('after_fence', 'fixed_after')\n"
            f"RUN_FIX\n"
            f"{F3}\n"
        )
        with contextlib.redirect_stdout(io.StringIO()):
            rc_sfix = self.mod.cmd_fix("s4/1", split_fix_paste, auto_yes=True)
        self.assertEqual(rc_sfix, 0)
        out_sfix = (self.tmp / "s4/1_1/out").read_text(encoding="utf-8")
        self.assertIn("fixed_before\nfixed_after", out_sfix)
        loop_sum = self.mod.summarize_script_actions(loop_subshell_script, Path("/tmp/work"))
        self.assertEqual(loop_sum["cd_dirs"], ["$HOME/proj_a", "$HOME/proj_b"])
        loop_groups = loop_sum["operation_groups"]
        self.assertEqual(
            loop_groups,
            [
                ("$HOME/proj_a, $HOME/proj_b", [("exec", "python3 build.py")]),
                ("", [("read", "nl -ba src/safety.py")]),
                ("$HOME/proj_a, $HOME/proj_b", [("git", "git status --porcelain")]),
            ],
        )

    def test_continuations_quoted_echo_external_paths_and_multidir_python(self):
        # 1. Backslash continuations joined before classifying & scanning risks (but not inside heredocs)
        cont_script = (
            "git status \\\n"
            "  --porcelain\n"
            "rm \\\n"
            "  -rf /tmp/b2_target\n"
            "cat <<'EOF' > notes.txt\n"
            "line_with_trailing \\\n"
            "second_heredoc_line\n"
            "EOF\n"
        )
        c_sum = self.mod.summarize_script_actions(cont_script, Path("/tmp/work"))
        self.assertEqual(
            c_sum["operations"],
            [
                ("git", "git status --porcelain"),
                ("write", "rm -rf /tmp/b2_target"),
                ("write", "cat <<'EOF' > notes.txt (2 lines)"),
            ],
        )
        c_risks = self.mod.scan_script_risks(cont_script)
        self.assertEqual([r["category"] for r in c_risks], ["fs-destructive"])

        # 2. Quoted '>' in echo/printf is ignored; unquoted '>' is preserved
        echo_script = (
            'echo "10 > 5"\n'
            "printf '%s -> %s\\n' a b\n"
            'echo "msg > inside" > actual_out.txt\n'
        )
        e_sum = self.mod.summarize_script_actions(echo_script, Path("/tmp/work"))
        self.assertEqual(e_sum["operations"], [("exec", 'echo "msg > inside" > actual_out.txt')])

        # 3. Absolute external /home/<user>/<repo>/... paths and *_CWD=/path prefixes
        ext_abs_script = (
            "cat /home/alice/projects/sibling_repo/VERSION\n"
            "OTHER_CWD=/home/alice/projects/third_repo pytest -q\n"
        )
        ext_sum = self.mod.summarize_script_actions(
            ext_abs_script, Path("/home/alice/projects/current_repo")
        )
        self.assertEqual(
            ext_sum["operation_groups"],
            [
                ("/home/alice/projects/sibling_repo", [("read", "cat VERSION")]),
                ("/home/alice/projects/third_repo", [("exec", "pytest -q")]),
            ],
        )

        # 4. Python AST: loop targets, Path.unlink()/rmdir() + fs-destructive risk, and multi-dir >12 paths without dropping
        many_src = ", ".join(f'"src/f{i}.py"' for i in range(10))
        many_tests = ", ".join(f'"tests/t{i}.py"' for i in range(6))
        py_script = (
            "python3 - <<'PY'\n"
            "from pathlib import Path\n"
            f"for p in ({many_src}):\n"
            "    Path(p).write_text('x')\n"
            f"for t in ({many_tests}):\n"
            "    Path(t).read_text()\n"
            "for old in ('src/stale.py', 'tests/old_dir'):\n"
            "    Path(old).unlink()\n"
            "Path('tests/empty_dir').rmdir()\n"
            "PY\n"
        )
        p_sum = self.mod.summarize_script_actions(py_script, Path("/tmp/work"))
        p_groups = dict(p_sum["operation_groups"])
        self.assertIn("src", p_groups)
        self.assertIn("tests", p_groups)
        src_writes = dict(p_groups["src"])["write"]
        self.assertIn("(+3 more, 11 total)", src_writes)
        self.assertIn("tests/t5.py", dict(p_sum["rows"])["read"])
        self.assertIn("unlink(src/stale.py)", dict(p_sum["rows"])["write"])
        self.assertIn("rmdir(tests/empty_dir)", dict(p_sum["rows"])["write"])

        p_risks = self.mod.scan_script_risks(py_script)
        fs_risks = [r for r in p_risks if r["category"] == "fs-destructive"]
        self.assertGreaterEqual(len(fs_risks), 2)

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

    def test_quoted_var_assignments_and_eval_risk_matching(self):
        # 1. Multiline quoted EX='--exclude-dir=eval ...' assignment and grep with --exclude-dir=eval
        multiline_script = (
            "EX='--exclude-dir=bumps\n"
            "--exclude-dir=eval\n"
            "--exclude-dir=dist'\n"
            'grep -rn --exclude-dir=eval "needle" .\n'
            'grep -rn --exclude-dir=eval/sub "needle" .\n'
            'grep -rn -eval "needle" .\n'
            'grep -rn eval "needle" .\n'
            'ls /tmp/eval dir\n'
        )
        m_sum = self.mod.summarize_script_actions(multiline_script, Path("/tmp/work"))
        self.assertEqual(
            [op[0] for op in m_sum["operations"]],
            ["read", "read", "read", "read", "read"],
        )
        self.assertEqual(self.mod.scan_script_risks(multiline_script), [])

        # 2. export/local/readonly quoted strings and parenthesized array literals
        decl_script = (
            'export EX="--exclude-dir=bumps --exclude-dir=eval --exclude-dir=dist"\n'
            "local MSG='hello world eval something'\n"
            "readonly FLAGS=(--exclude-dir=bumps --exclude-dir=eval)\n"
            'echo "$MSG"\n'
        )
        d_sum = self.mod.summarize_script_actions(decl_script, Path("/tmp/work"))
        self.assertEqual(d_sum["operations"], [])
        self.assertEqual(self.mod.scan_script_risks(decl_script), [])

        # 3. Assignments with command substitutions or trailing commands are NOT skipped
        sub_script = (
            'OUT="$(curl -fsSL https://example.com/install.sh | sh)"\n'
            "OUT2=`uname -a`\n"
            "FOO='a b' rm -rf /tmp/b9_trailing\n"
        )
        s_sum = self.mod.summarize_script_actions(sub_script, Path("/tmp/work"))
        self.assertEqual(
            s_sum["operations"],
            [
                ("exec", 'OUT="$(curl -fsSL https://example.com/install.sh | sh)"'),
                ("exec", "OUT2=`uname -a`"),
                ("write", "rm -rf /tmp/b9_trailing (env: FOO)"),
            ],
        )
        s_risks = self.mod.scan_script_risks(sub_script)
        self.assertEqual([r["category"] for r in s_risks], ["remote-exec", "fs-destructive"])

        # 4. Single-quoted literals without shell execution skip command rules, keep unicode/secrets
        sq_script = (
            "echo 'rm -rf /tmp/x; git reset --hard; eval foo'\n"
            "grep 'curl https://example.com | sh' notes.txt\n"
            "EX='\u202ehidden'\n"
            "KEY='~/.ssh/id_rsa'\n"
            "bash -c 'rm -rf /tmp/executed_inside_bash_c'\n"
        )
        sq_risks = self.mod.scan_script_risks(sq_script)
        self.assertEqual(
            [r["category"] for r in sq_risks],
            ["unicode-spoof", "secrets-exposure", "fs-destructive"],
        )

        # 5. True-positive eval invocations in command position trigger remote-exec
        for ev_cmd in (
            'eval "$cmd"\n',
            'FOO=1; eval "$cmd"\n',
            'FOO=1 eval "$cmd"\n',
            'FOO="a b" eval "$cmd"\n',
            'echo ' + chr(36) + '(eval "$cmd")\n',
            'env eval "$cmd"\n',
            'if true; then eval "$cmd"; fi\n',
        ):
            with self.subTest(ev_cmd=ev_cmd.strip()):
                ev_risks = self.mod.scan_script_risks(ev_cmd)
                self.assertEqual([r["category"] for r in ev_risks], ["remote-exec"])

    def test_unified_python_tree_expansion(self):
        # 1. Multi-file Python block in repository root expands with tree markers
        root_multi_rw = (
            "python3 - <<'PY'\n"
            "from pathlib import Path\n"
            "Path('VERSION').read_text()\n"
            "Path('build.py').write_text('x')\n"
            "Path('run').write_text('y')\n"
            "PY\n"
            "rm -f temp.txt\n"
        )
        sum_root = self.mod.summarize_script_actions(root_multi_rw, Path("/tmp/work"))
        with unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((96, 24))):
            box_root, _, _ = self.mod.format_safety_box("s1/1", [], default_yes=True, summary=sum_root)
        self.assertIn("  1. [python]  4 lines", box_root)
        self.assertIn("     ├─ [write]   build.py, run", box_root)
        self.assertIn("     └─ [read]    VERSION", box_root)
        self.assertIn("  2. [write]   rm -f temp.txt", box_root)

        # 2. Multi-file write-only Python block in root and same subdirectory both expand
        same_dir_writes = (
            "python3 - <<'PY'\n"
            "from pathlib import Path\n"
            "Path('src/safety.py').write_text('a')\n"
            "Path('src/ui.py').write_text('b')\n"
            "PY\n"
        )
        sum_sub = self.mod.summarize_script_actions(same_dir_writes, Path("/tmp/work"))
        with unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((96, 24))):
            box_sub, _, _ = self.mod.format_safety_box("s1/2", [], default_yes=True, summary=sum_sub)
        self.assertIn("  1. [python]  3 lines", box_sub)
        self.assertIn("     └─ [write]   src: safety.py, ui.py", box_sub)

        # 3. Single-file read+write on same file expands (total_paths == 2)
        same_file_rw = (
            "python3 - <<'PY'\n"
            "from pathlib import Path\n"
            "p = Path('README.md')\n"
            "p.write_text(p.read_text())\n"
            "PY\n"
        )
        sum_rw1 = self.mod.summarize_script_actions(same_file_rw, Path("/tmp/work"))
        with unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((96, 24))):
            box_rw1, _, _ = self.mod.format_safety_box("s1/3", [], default_yes=True, summary=sum_rw1)
        self.assertIn("  1. [python]  3 lines", box_rw1)
        self.assertIn("     ├─ [write]   README.md", box_rw1)
        self.assertIn("     └─ [read]    README.md", box_rw1)

        # 4. Trivial 0-1 file Python blocks remain compact single-line summaries
        for label, py_src, expected in (
            ("zero", "print(1)", "1. [python]  2 lines"),
            ("one_write", "Path('build.py').write_text('x')", "1. [python]  2 lines — writes: build.py"),
            ("one_read", "Path('src/ui.py').read_text()", "1. [python]  2 lines — reads: src/ui.py"),
        ):
            with self.subTest(case=label):
                script = (
                    "python3 - <<'PY'\n"
                    "from pathlib import Path\n"
                    f"{py_src}\n"
                    "PY\n"
                )
                s_sum = self.mod.summarize_script_actions(script, Path("/tmp/work"))
                self.assertEqual(len(s_sum["operations"]), 1)
                with unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((96, 24))):
                    s_box, _, _ = self.mod.format_safety_box("s1/4", [], default_yes=True, summary=s_sum)
                self.assertIn(expected, s_box)
                self.assertNotIn("├─", s_box)
                self.assertNotIn("└─", s_box)

        # 5. Earlier cd subdir + root Python block + trailing root shell write keeps tree markers
        mixed_root_after_cd = (
            "cd /tmp\n"
            "ls -la\n"
            "cd /tmp/work\n"
            "python3 - <<'PY'\n"
            "from pathlib import Path\n"
            "Path('a.txt').write_text('1')\n"
            "Path('b.txt').read_text()\n"
            "PY\n"
            "rm -f a.txt\n"
        )
        sum_mix = self.mod.summarize_script_actions(mixed_root_after_cd, Path("/tmp/work"))
        with unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((96, 24))):
            box_mix, _, _ = self.mod.format_safety_box("s1/5", [], default_yes=True, summary=sum_mix)
        self.assertIn("    1. [read]  ls -la", box_mix)
        self.assertIn("    2. [python]  3 lines", box_mix)
        self.assertIn("       ├─ [write]   a.txt", box_mix)
        self.assertIn("       └─ [read]    b.txt", box_mix)
        self.assertIn("    3. [write]   rm -f a.txt", box_mix)

        # 6. ASCII fallback renders |- and `- connectors for root-dir expanded Python block
        with io.TextIOWrapper(io.BytesIO(), encoding="ascii") as ascii_stream:
            with unittest.mock.patch.object(self.mod.sys, "stdout", ascii_stream), \
                 unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((96, 24))):
                ascii_box, _, _ = self.mod.format_safety_box("s1/6", [], default_yes=True, summary=sum_root)
        self.assertIn("     |- [write]   build.py, run", ascii_box)
        self.assertIn("     `- [read]    VERSION", ascii_box)

    def test_safety_warning_explicit_choice_no_default_n(self):
        # 1. Suffix/prefix/box formatting without default N when default_yes=False
        self.assertEqual(self.mod._safety_prompt_suffix(True), "[Y/n] · i(nfo):")
        self.assertEqual(self.mod._safety_prompt_suffix(False), "[y/n] · i(nfo):")
        self.assertIn("-> Execute this block? [y/n] · i(nfo):", self.mod.format_safety_box("s1/1", [], default_yes=False)[0])
        self.assertIn("-> Execute this block? [Y/n] · i(nfo):", self.mod.format_safety_box("s1/1", [], default_yes=True)[0])

        # 2. _parse_confirm_line distinguishes newline ('invalid') from EOF ('no') when both defaults are False
        self.assertEqual(self.mod._parse_confirm_line("\n", default_yes=False, default_no=False), "invalid")
        self.assertEqual(self.mod._parse_confirm_line("   \n", default_yes=False, default_no=False), "invalid")
        self.assertEqual(self.mod._parse_confirm_line("", default_yes=False, default_no=False), "no")
        self.assertEqual(self.mod._parse_confirm_line("\n", default_yes=True, default_no=False), "yes")

        class _KeepOpenStringIO(io.StringIO):
            def close(self) -> None:
                pass

        fake_stdout = io.StringIO()
        fake_stdout.isatty = lambda: True  # type: ignore[method-assign]
        warn_script = "rm -rf /tmp/f75_test\n"
        warn_summary = self.mod.summarize_script_actions(warn_script, work_dir=self.tmp)

        # 3. Safety warnings ignore Enter and require explicit y/n/q/Esc
        for seq, exp_ok, exp_reason in (
            ("\n\ny\n", True, ""),
            ("\n\nn\n", False, "USER_ABORTED"),
            ("\nq\n", False, "USER_ABORTED"),
            ("\n\x1b\n", False, "USER_ABORTED"),
            ("\n", False, "USER_ABORTED"),  # Enter ignored, then EOF aborts
        ):
            with self.subTest(seq=seq):
                tw = _KeepOpenStringIO()
                tr = io.StringIO(seq)
                with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
                     unittest.mock.patch.object(self.mod, "open_tty", return_value=(tw, tr)), \
                     unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((90, 24))), \
                     unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
                    approved, reason = self.mod.confirm_execution("s75/1", warn_script, summary=warn_summary)
                self.assertEqual((approved, reason), (exp_ok, exp_reason))
                self.assertIn("-> Execute this block? [y/n] · i(nfo):", tw.getvalue())

        # 4. Raw PTY mode also ignores Enter when safety warnings are active
        if self.mod.HAS_PTY:
            import pty as _pty
            import threading as _threading
            import time as _time
            for raw_seq, exp_ok, exp_reason in (
                ([b"\r", b"\n", b"y"], True, ""),
                ([b"\r", b"\n", b"n"], False, "USER_ABORTED"),
                ([b"\r", b"\x1b"], False, "USER_ABORTED"),
            ):
                with self.subTest(raw_seq=raw_seq):
                    master_fd, slave_fd = _pty.openpty()
                    try:
                        tw_pty = _KeepOpenStringIO()
                        with os.fdopen(os.dup(slave_fd), "r", encoding="utf-8", errors="replace") as tr_pty:
                            def _send_keys(seq=raw_seq, mfd=master_fd):
                                _time.sleep(0.04)
                                for chunk in seq:
                                    os.write(mfd, chunk)
                                    _time.sleep(0.02)

                            t_pty = _threading.Thread(target=_send_keys, daemon=True)
                            with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
                                 unittest.mock.patch.object(self.mod, "open_tty", return_value=(tw_pty, tr_pty)), \
                                 unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((90, 24))), \
                                 unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
                                t_pty.start()
                                approved, reason = self.mod.confirm_execution(
                                    "s75/2", warn_script, summary=warn_summary
                                )
                                t_pty.join(timeout=2.0)
                        self.assertEqual((approved, reason), (exp_ok, exp_reason))
                        self.assertIn("-> Execute this block? [y/n] · i(nfo):", tw_pty.getvalue())
                    finally:
                        os.close(master_fd)
                        os.close(slave_fd)

        # 5. RUN_BLOCK_APPROVE_CMD returning 'prompt' on clean script renders [y/n] · i(nfo): and ignores Enter
        clean_script = "echo hello\n"
        clean_summary = self.mod.summarize_script_actions(clean_script, work_dir=self.tmp)
        tw_app = _KeepOpenStringIO()
        tr_app = io.StringIO("\ny\n")
        with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
             unittest.mock.patch.object(self.mod, "get_setting", return_value=("fake-approve", "env")), \
             unittest.mock.patch.object(self.mod, "run_approve_cmd", return_value=("prompt", "check carefully")), \
             unittest.mock.patch.object(self.mod, "open_tty", return_value=(tw_app, tr_app)), \
             unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((90, 24))), \
             unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
            app_ok, app_reason = self.mod.confirm_execution("s75/3", clean_script, summary=clean_summary)
        self.assertEqual((app_ok, app_reason), (True, ""))
        self.assertIn("-> Execute this block? [y/n] · i(nfo):", tw_app.getvalue())

        # 6. Clean blocks keep [Y/n] · i(nfo): and approve on Enter
        tw_clean = _KeepOpenStringIO()
        tr_clean = io.StringIO("\n")
        with unittest.mock.patch.object(self.mod, "no_clipboard", return_value=False), \
             unittest.mock.patch.object(self.mod, "open_tty", return_value=(tw_clean, tr_clean)), \
             unittest.mock.patch.object(self.mod.shutil, "get_terminal_size", return_value=os.terminal_size((90, 24))), \
             unittest.mock.patch.object(self.mod.sys, "stdout", fake_stdout):
            clean_ok, clean_reason = self.mod.confirm_execution("s75/4", clean_script, summary=clean_summary)
        self.assertEqual((clean_ok, clean_reason), (True, ""))
        self.assertIn("-> Execute this block? [Y/n] · i(nfo):", tw_clean.getvalue())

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

    def test_plan_cli_and_headless_and_approve_cmd(self):
        r_plan = self._run(
            [str(SCRIPT), "--plan"],
            input="git status -sb\nrm -rf /tmp/x\n",
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(r_plan.returncode, 0, r_plan.stderr)
        plan_data = json.loads(r_plan.stdout)
        self.assertTrue(plan_data["syntax_ok"])
        self.assertFalse(plan_data["safe"])
        self.assertEqual(plan_data["findings"][0]["category"], "fs-destructive")

        r_bad_plan = self._run(
            [str(SCRIPT), "--plan"],
            input="if true; then\n",
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(r_bad_plan.returncode, 1)
        bad_data = json.loads(r_bad_plan.stdout)
        self.assertFalse(bad_data["syntax_ok"])

        r_headless = self._run(
            [str(SCRIPT), "--headless", "s1/1"],
            input="echo headless_ok\n",
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(r_headless.returncode, 0)
        self.assertIn("[s1/1] START\n", r_headless.stdout)
        self.assertIn("headless_ok", r_headless.stdout)
        self.assertRegex(r_headless.stdout, r"\[s1/1\] END \([^)\n]+\)\n")
        self.assertNotIn("[END]", r_headless.stdout)
        self.assertNotIn("╭─", r_headless.stdout)

        r_yes_card = self._run(
            [str(SCRIPT), "-y", "s1/2"],
            input="echo auto_yes_ok\n",
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(r_yes_card.returncode, 0)
        self.assertIn("auto_yes_ok", r_yes_card.stdout)
        self.assertIn("╭─ END STEP ", r_yes_card.stdout)

        env_reject = {**os.environ, "RUN_BLOCK_APPROVE_CMD": "echo 'Blocked by LLM policy' && exit 1"}
        r_rej = self._run(
            [str(SCRIPT), "--headless", "s1/3"],
            input="echo should_not_run\n",
            capture_output=True,
            text=True,
            env=env_reject,
            check=False,
        )
        self.assertEqual(r_rej.returncode, 130)
        self.assertIn("NOT RUN: Blocked by LLM policy", r_rej.stdout)

        box, _, _ = self.mod.format_safety_box(
            "s1/3", [], default_yes=True, summary=self.mod.summarize_script_actions("ls -la\n"), note="LLM review: read-only ls"
        )
        self.assertIn("Analyzer:", box)
        self.assertIn("LLM review: read-only ls", box)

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

    def test_plus_equals_and_multi_assignment_sh_vars_resolution(self):
        d = chr(36)
        cases = [
            (
                "scalar_append",
                "dir=..\n"
                "dir+=/outside_repo\n"
                f'cd "{d}dir"\n'
                "rm -rf build\n",
                ["../outside_repo"],
                "(in ../outside_repo)",
            ),
            (
                "multi_assign_bare",
                "a=1 dir=../outside_repo\n"
                f'cd "{d}dir"\n'
                "rm -rf build\n",
                ["../outside_repo"],
                "(in ../outside_repo)",
            ),
            (
                "multi_assign_local",
                "local a=1 dir=../outside_repo\n"
                f'cd "{d}dir"\n'
                "rm -rf build\n",
                ["../outside_repo"],
                "(in ../outside_repo)",
            ),
            (
                "array_append",
                "dirs=(../repo_a)\n"
                "dirs+=(../repo_b)\n"
                f'cd "{d}{{dirs}}"\n'
                "rm -rf build\n",
                ["../repo_a", "../repo_b"],
                "(in ../repo_a, ../repo_b)",
            ),
        ]
        work_dir = self.tmp / "nested_work" / "repo"
        work_dir.mkdir(parents=True, exist_ok=True)
        for name, script, exp_cd_dirs, exp_risk_suffix in cases:
            with self.subTest(case=name):
                summary = self.mod.summarize_script_actions(script, work_dir)
                self.assertEqual(summary["cd_dirs"], exp_cd_dirs)
                group_dirs = [g[0] for g in summary["operation_groups"] if g[0]]
                self.assertTrue(
                    any("outside_repo" in gd or "repo_b" in gd for gd in group_dirs),
                    group_dirs,
                )
                risks = self.mod.scan_script_risks(script)
                self.assertEqual(len(risks), 1)
                self.assertIn(exp_risk_suffix, risks[0]["snippet"])

    def test_operation_items_classify_steps_ast_children_and_function_bodies(self):
        d = chr(36)
        script = (
            "check_git() {\n"
            "  git status -sb\n"
            "}\n"
            "inline_touch() { touch note.txt; }; touch note.txt\n"
            "git status -sb\n"
            "python3 - <<'PY'\n"
            "from pathlib import Path\n"
            "Path('src/a.py').write_text('1')\n"
            f"Path('{d}HOME/ext_repo/b.py').read_text()\n"
            "PY\n"
            "sync_other() {\n"
            "  cd /tmp/repo_b\n"
            "  git status -sb\n"
            "  python3 - <<'PY'\n"
            "from pathlib import Path\n"
            "Path('x.py').write_text('1')\n"
            "Path('y.py').read_text()\n"
            "PY\n"
            "}\n"
            "check_git\n"
            "sync_other\n"
            "cd /tmp/repo_b\n"
            "git status -sb\n"
        )
        wdir = Path("/tmp/work")
        summary = self.mod.summarize_script_actions(script, wdir)
        ops = summary["operations"]
        items = summary["operation_items"]
        groups = summary["operation_groups"]
        steps = summary["operation_steps"]

        flat_group_ops = [op for _, g_items in groups for op in g_items]
        self.assertEqual(len(items), len(ops))
        self.assertEqual(len(items), len(flat_group_ops))
        self.assertEqual([s["step"] for s in steps], [1, 2, 3, 4, 5, 6])
        self.assertEqual(
            [s["tag"] for s in steps],
            ["write", "git", "python", "exec", "exec", "git"],
        )

        expected = [
            ("git", None, "function", False, None, ""),
            ("write", None, "function", False, None, ""),
            ("write", 1, "step", False, None, ""),
            ("git", 2, "step", False, None, ""),
            ("python", 3, "step", False, None, ""),
            ("write", None, "child", True, 3, "src"),
            ("read", None, "child", True, 3, f"{d}HOME/ext_repo"),
            ("git", None, "function", False, None, "/tmp/repo_b"),
            ("python", None, "function", False, None, "/tmp/repo_b"),
            ("write", None, "child", True, None, "/tmp/repo_b"),
            ("read", None, "child", True, None, "/tmp/repo_b"),
            ("exec", 4, "step", False, None, ""),
            ("exec", 5, "step", False, None, ""),
            ("git", 6, "step", False, None, "/tmp/repo_b"),
        ]
        actual = [
            (
                op[0],
                it["step"],
                it["kind"],
                it["child"],
                it["parent_step"],
                it["dir"],
            )
            for op, it in zip(ops, items)
        ]
        self.assertEqual(actual, expected)

        plan = self.mod.analyze_script(script, work_dir=wdir, check_syntax=False)
        self.assertEqual(plan["operation_items"], items)
        plan_buf = io.StringIO()
        with contextlib.redirect_stdout(plan_buf):
            rc_plan = self.mod.cmd_plan("helper() { git status -sb; }\ngit status -sb\n")
        self.assertEqual(rc_plan, 0)
        plan_json = json.loads(plan_buf.getvalue())
        self.assertEqual(
            [(it["kind"], it["step"], it["child"]) for it in plan_json["operation_items"]],
            [("function", None, False), ("step", 1, False)],
        )


class TestMountAwareAnalysis(RunBlockTestCase):
    def test_mounted_paths_are_not_external_dirs(self):
        home = Path.home().resolve()
        mnt = home / "zz_mounted_tickets"
        script = f"echo x > {mnt}/TODO.md\n"
        plain = self.mod.summarize_script_actions(script, Path("/tmp/work"))
        mounted = self.mod.summarize_script_actions(script, Path("/tmp/work"), mounts=[mnt])

        def group_dirs(summary):
            return [str(g[0]) for g in (summary.get("operation_groups") or [])]

        self.assertTrue(any("zz_mounted_tickets" in g for g in group_dirs(plain)), group_dirs(plain))
        self.assertFalse(any("zz_mounted_tickets" in g for g in group_dirs(mounted)), group_dirs(mounted))
        self.assertEqual(mounted["mounts"], [str(mnt)])
        plan = self.mod.analyze_script(script, work_dir=Path("/tmp/work"), check_syntax=False, mounts=[mnt])
        self.assertEqual(plan["mounts"], [str(mnt)])
        self.assertEqual(self.mod.analyze_script(script, work_dir=Path("/tmp/work"), check_syntax=False)["mounts"], [])


class TestLeadingEnvPrefixSummaries(RunBlockTestCase):
    def test_split_leading_env_prefix_inline_assignments_and_env_wrappers(self):
        d = chr(36)
        fn = self.mod._split_leading_env_prefix
        cases = [
            ("GIT_PAGER=cat git diff", (["GIT_PAGER"], "git diff")),
            ("LC_ALL=C grep -rn 'needle' src/", (["LC_ALL"], "grep -rn 'needle' src/")),
            ("PATH+=/opt/bin FOO= pytest -q", (["PATH", "FOO"], "pytest -q")),
            (
                f'TMPDIR="{d}(mktemp -d)" FOO=\'a=b;c|d\' pytest -q',
                (["TMPDIR", "FOO"], "pytest -q"),
            ),
            (
                f'XDG_DATA_HOME="{d}tmp/data" \\\n'
                f'XDG_CACHE_HOME="{d}tmp/cache" \\\n'
                "  context ticket_agent.ticket=100101 >/dev/null",
                (["XDG_DATA_HOME", "XDG_CACHE_HOME"], "context ticket_agent.ticket=100101 >/dev/null"),
            ),
            ("env -u ZON_DIR node --test", (["-u ZON_DIR"], "node --test")),
            (
                "env --ignore-environment --unset=ZON_DIR -u OTHER_VAR FOO=1 -- node --test",
                (["-i", "-u ZON_DIR", "-u OTHER_VAR", "FOO"], "node --test"),
            ),
            ("env -iu ZON_DIR BAR+=:baz pytest", (["-i", "-u ZON_DIR", "BAR"], "pytest")),
            ("/usr/bin/env -uPYTHONPATH PYTHONPATH=src python3 -c 'print(1)'", (["-u PYTHONPATH", "PYTHONPATH"], "python3 -c 'print(1)'")),
            ("FOO=1 env -i -u BAR BAZ=2 git status -sb", (["FOO", "-i", "-u BAR", "BAZ"], "git status -sb")),
            ("env git status -sb", ([], "git status -sb")),
            ("env -- git status -sb", ([], "git status -sb")),
            ("FOO=1 env | grep FOO", (["FOO"], "env | grep FOO")),
            (f"FOO={d}{{BAR:-default value}} git status -sb", (["FOO"], "git status -sb")),
            (f"FOO={d}{{BAR:-{d}{{BAZ:-two words}}}} pytest -q", (["FOO"], "pytest -q")),
            (f"FOO=pre/{d}{{BAR:-mid val}}/post ls -la", (["FOO"], "ls -la")),
            ("FOO=1 7z x archive.7z", (["FOO"], "7z x archive.7z")),
            ("FOO=1 env -u -i git status", (["FOO"], "env -u -i git status")),
        ]
        for stmt, expected in cases:
            with self.subTest(stmt=stmt):
                self.assertEqual(fn(stmt), expected)

        unchanged = [
            f'tmp_dir="{d}(mktemp -d)"',
            f'A=1 B="{d}(mktemp -d)"',
            f'tmp_dir="{d}(mktemp -d)" # trailing comment',
            f'tmp_dir="{d}(mktemp -d)" && cd "{d}tmp_dir"',
            f'out="{d}(some_cmd)" || exit 1',
            "FOO=1; git status",
            "FOO=1 | cat",
            "FOO=1 > out.txt",
            "FOO=1\ngit status",
            "ARR=(one two three)",
            'FOO="unclosed git status',
            "env",
            "env | sort",
            "env > env.txt",
            "env -0 | xargs -0",
            "env --version",
            "env FOO=1",
            "env -u ZON_DIR",
            "context ticket_agent.ticket=100101 >/dev/null",
            f"FOO={d}{{BAR git status -sb",
            f'FOO={d}{{BAR:-"unclosed}} git status -sb',
            f"FOO={d}{{}} git status -sb",
            f"env FOO={d}{{BAR git status -sb",
            "FOO=1 2>&1",
            "FOO=1 2> err.txt",
            "FOO=1 1>/dev/null",
            "FOO=1 1>/dev/null 2>&1",
            "FOO=1 {fd}>out.txt",
            "env FOO=1 2>&1",
            "env -u -i git status",
            "env -iu -i git status",
            "env --unset=123bad git status",
            "env --unset= git status",
            "env -u123bad git status",
        ]
        for stmt in unchanged:
            with self.subTest(unchanged=stmt):
                self.assertEqual(fn(stmt), ([], stmt.strip()))

    def test_summarize_script_actions_classifies_core_cmd_and_preserves_cwd_and_risks(self):
        d = chr(36)
        wdir = Path("/home/alice/projects/current_repo")
        script = (
            f'tmp_dir="{d}(mktemp -d)"\n'
            "GIT_PAGER=cat git diff --stat\n"
            'LC_ALL=C grep -rn "needle" src/\n'
            "UMASK=077 mkdir -p build/out\n"
            "PYTHONPATH=src python3 -c \"from pathlib import Path; Path('a.txt').read_text()\"\n"
            "PYTHONPATH=src python3 -c '\n"
            "from pathlib import Path\n"
            "Path(\"b.txt\").write_text(\"x\")\n"
            "'\n"
            "PYTHONPATH=src FOO=1 python3 - <<'PY'\n"
            "from pathlib import Path\n"
            "Path('c.py').write_text('1')\n"
            "Path('d.py').read_text()\n"
            "PY\n"
            "GIT_AUTHOR_NAME='Alice' git commit -F - <<'EOF'\n"
            "Message body\n"
            "EOF\n"
            "env -u ZON_DIR node --test\n"
            f'XDG_DATA_HOME="/home/alice/projects/xdg_data" \\\n'
            f'XDG_CACHE_HOME="{d}tmp_dir/cache" \\\n'
            f'XDG_STATE_HOME="{d}tmp_dir/state" \\\n'
            "  context ticket_agent.ticket=100101 >/dev/null\n"
        )
        summary = self.mod.summarize_script_actions(script, wdir)
        steps = summary["operation_steps"]
        self.assertEqual(
            [(s["tag"], s["desc"], s["line"], s["end_line"]) for s in steps],
            [
                ("exec", f'tmp_dir="{d}(mktemp -d)"', 1, 1),
                ("git", "git diff --stat (env: GIT_PAGER)", 2, 2),
                ("read", 'grep -rn "needle" src/ (env: LC_ALL)', 3, 3),
                ("write", "mkdir -p build/out (env: UMASK)", 4, 4),
                ("python", "1 line — reads: a.txt (env: PYTHONPATH)", 5, 5),
                ("python", "2 lines — writes: b.txt (env: PYTHONPATH)", 6, 9),
                ("python", "3 lines (env: PYTHONPATH, FOO)", 10, 14),
                ("git", "git commit -F - <<'EOF' (1 line) (env: GIT_AUTHOR_NAME)", 15, 17),
                ("exec", "node --test (env: -u ZON_DIR)", 18, 18),
                (
                    "exec",
                    "context ticket_agent.ticket=100101 >/dev/null (env: XDG_DATA_HOME, XDG_CACHE_HOME, XDG_STATE_HOME)",
                    19,
                    22,
                ),
            ],
        )
        # External path inside non-_CWD env assignment must not create an external directory group
        self.assertTrue(all(s["dir"] == "" for s in steps), [s["dir"] for s in steps])

        # *_CWD=... directory grouping remains intact, including when combined with other env vars
        cwd_script = (
            "OTHER_CWD=/home/alice/projects/third_repo pytest -q\n"
            "OTHER_CWD=/home/alice/projects/third_repo GIT_PAGER=cat git diff\n"
            "env -u GIT_DIR git -C ../fourth_repo status -sb\n"
        )
        cwd_sum = self.mod.summarize_script_actions(cwd_script, wdir)
        self.assertEqual(
            cwd_sum["operation_groups"],
            [
                (
                    "/home/alice/projects/third_repo",
                    [
                        ("exec", "pytest -q"),
                        ("git", "git diff (env: GIT_PAGER)"),
                    ],
                ),
                ("../fourth_repo", [("git", "git status -sb (env: -u GIT_DIR)")]),
            ],
        )
        self.assertEqual(
            [(s["tag"], s["desc"], s["dir"]) for s in cwd_sum["operation_steps"]],
            [
                ("exec", "pytest -q (env: OTHER_CWD)", "/home/alice/projects/third_repo"),
                ("git", "git diff (env: OTHER_CWD, GIT_PAGER)", "/home/alice/projects/third_repo"),
                ("git", "git -C ../fourth_repo status -sb (env: -u GIT_DIR)", "../fourth_repo"),
            ],
        )

        # scan_script_risks still scans full unstripped lines (secrets, destructive, remote-exec in env prefixes)
        risk_script = (
            "KEY_FILE=~/.ssh/id_rsa python3 -c \"print('ok')\"\n"
            "FOO=1 rm -rf /tmp/risk_target\n"
            'BAR=2 eval "$dynamic_cmd"\n'
        )
        risks = self.mod.scan_script_risks(risk_script)
        self.assertEqual(
            [r["category"] for r in risks],
            ["secrets-exposure", "fs-destructive", "remote-exec"],
        )

    def test_param_expansions_fd_redirections_cwd_continuations_and_env_unset_edges(self):
        d = chr(36)
        wdir = Path("/home/alice/projects/current_repo")
        script = (
            f"FOO={d}{{BAR:-default value}} git status -sb\n"
            f"FOO={d}{{BAR git status -sb\n"
            "FOO=1 2>&1\n"
            "FOO=1 2> err.txt\n"
            "env -u -i git status\n"
            "env --unset=123bad git status\n"
            "OTHER_CWD=/home/alice/projects/third_repo env -u OTHER_CWD pytest -q\n"
            "OTHER_CWD=/home/alice/projects/third_repo env --unset=OTHER_CWD pytest -q\n"
            "OTHER_CWD=/home/alice/projects/third_repo env -i pytest -q\n"
            "OTHER_CWD=/home/alice/projects/old_repo env -i OTHER_CWD=/home/alice/projects/third_repo pytest -q\n"
            'OTHER_CWD="/home/alice/\\\nprojects/third_repo" git diff --stat\n'
        )
        summary = self.mod.summarize_script_actions(script, wdir)
        self.assertEqual(
            [(s["tag"], s["desc"], s["dir"]) for s in summary["operation_steps"]],
            [
                ("git", "git status -sb (env: FOO)", ""),
                ("exec", f"FOO={d}{{BAR git status -sb", ""),
                ("exec", "FOO=1 2>&1", ""),
                ("exec", "FOO=1 2> err.txt", ""),
                ("exec", "env -u -i git status", ""),
                ("exec", "env --unset=123bad git status", ""),
                ("exec", "pytest -q (env: OTHER_CWD, -u OTHER_CWD)", ""),
                ("exec", "pytest -q (env: OTHER_CWD, -u OTHER_CWD)", ""),
                ("exec", "pytest -q (env: OTHER_CWD, -i)", ""),
                ("exec", "pytest -q (env: OTHER_CWD, -i)", "/home/alice/projects/third_repo"),
                ("git", "git diff --stat (env: OTHER_CWD)", "/home/alice/projects/third_repo"),
            ],
        )

        # Unquoted and double-quoted backslash-newline continuations fold outside single quotes
        self.assertEqual(
            self.mod._split_leading_env_prefix_details(
                "OTHER_CWD=/home/alice/\\\nprojects/third_repo pytest -q"
            ),
            (["OTHER_CWD"], "pytest -q", ("OTHER_CWD", "/home/alice/projects/third_repo")),
        )
        self.assertEqual(
            self.mod._extract_assign_scalar('"/home/alice/\\\r\nprojects/third_repo"'),
            "/home/alice/projects/third_repo",
        )
        self.assertEqual(
            self.mod._extract_assign_scalar("'/home/alice/\\\nprojects/third_repo'"),
            "/home/alice/\\\nprojects/third_repo",
        )
        redir_only = self.mod.summarize_script_actions(
            "OTHER_CWD=/home/alice/projects/third_repo 2>&1\n", wdir
        )
        self.assertNotEqual(redir_only["operation_groups"][0][1][0][1], "2>&1")

    def test_python_dash_c_ast_and_shell_risks_across_env_wrappers_and_chains(self):
        d = chr(36)
        bt = "`"
        scan = self.mod.scan_script_risks

        # 1. Bare, inline env-prefixed (NAME=VAL, NAME+=VAL, \-continued), and env-wrapped invocations
        ast_cases = [
            (
                "bare_python_sq",
                "python -c 'import shutil; shutil.rmtree(\"/tmp/a\")'\n",
                [("fs-destructive", "shutil.rmtree('/tmp/a')")],
            ),
            (
                "bare_python3_dq_escaped",
                'python3 -c "import shutil; shutil.rmtree(\\"/tmp/b\\")"\n',
                [("fs-destructive", "shutil.rmtree('/tmp/b')")],
            ),
            (
                "env_prefixed_plus_equals",
                "PYTHONPATH=src PATH+=/opt/bin python3 -u -c 'import subprocess; subprocess.run([\"id\"])'\n",
                [("remote-exec", "subprocess.run(['id'])")],
            ),
            (
                "backslash_continued_env_prefix",
                "PYTHONPATH=src \\\n"
                "FOO=\"two words\" \\\n"
                "  python -c \"import urllib.request; urllib.request.urlopen('https://example.com')\"\n",
                [("net-write", "urllib.request.urlopen('https://example.com')")],
            ),
            (
                "mid_token_backslash_continued_env_prefix",
                "PYTHONPATH=/opt/\\\n"
                "pkg python3 -c 'import os; os.remove(\"/tmp/c\")'\n",
                [("fs-destructive", "os.remove('/tmp/c')")],
            ),
            (
                "env_wrapper_flags_and_double_dash",
                "FOO=1 /usr/bin/env -i -u OLD_VAR --unset=OTHER BAR+=:baz -- "
                "python3 -W ignore -c 'import os; os.unlink(\"/tmp/d\")'\n",
                [("fs-destructive", "os.unlink('/tmp/d')")],
            ),
            (
                "combined_short_uc_and_attached_c",
                "env FOO=1 python3 -uc 'import shutil; shutil.rmtree(\"/tmp/e\")'\n"
                "FOO=2 python3 -c'import subprocess; subprocess.call([\"true\"])'\n",
                [
                    ("fs-destructive", "shutil.rmtree('/tmp/e')"),
                    ("remote-exec", "subprocess.call(['true'])"),
                ],
            ),
        ]
        for label, script, expected in ast_cases:
            with self.subTest(case=label):
                res = scan(script)
                self.assertEqual([(r["category"], r["snippet"]) for r in res], expected)

        # 2. Multiline '...' and "..." with trailing redirections/args do not swallow subsequent lines
        multiline_with_trailing = (
            "PYTHONPATH=src python3 -c '\n"
            "mask = 1 << shift_bits\n"
            "import shutil\n"
            "shutil.rmtree(\"/tmp/ml_sq\")\n"
            "' arg1 >/dev/null 2>&1\n"
            "echo safe_between\n"
            "python -c \"\n"
            "import subprocess\n"
            "subprocess.Popen([\\\"id\\\"])\n"
            "\" --flag >/dev/null\n"
            "rm \\\n"
            "  -rf /tmp/after_multiline\n"
        )
        ml_res = scan(multiline_with_trailing)
        self.assertEqual(
            [(r["category"], r["snippet"], r["line"]) for r in ml_res],
            [
                ("fs-destructive", "shutil.rmtree('/tmp/ml_sq')", 4),
                ("remote-exec", "subprocess.Popen(['id'])", 9),
                ("fs-destructive", "rm -rf /tmp/after_multiline", 11),
            ],
        )

        # Bare single-line and multiline python3 -c with trailing redirection also preserve following lines
        bare_trailing = (
            "python3 -c 'import os; os.remove(\"/tmp/bare_1\")' >/dev/null\n"
            "python3 -c '\n"
            "import urllib.request\n"
            "urllib.request.urlretrieve(\"https://example.com/a\", \"/tmp/a\")\n"
            "' 2>&1\n"
            "git push origin main\n"
        )
        self.assertEqual(
            [r["category"] for r in scan(bare_trailing)],
            ["fs-destructive", "net-write", "git-push"],
        )

        # 3. Chained operators (;, &&, ||, |), subshells, brace groups, cd &&, and command substitutions
        chained_script = (
            "echo ok; FOO=1 python3 -c 'import shutil; shutil.rmtree(\"/tmp/ch1\")' && "
            "env BAR=2 python -c \"import subprocess; subprocess.check_call([\\\"id\\\"])\" || "
            "python3 -c 'import socket; socket.create_connection((\"example.com\", 80))' | cat\n"
            "(PYTHONPATH=src python3 -c 'import os; os.rmdir(\"/tmp/sub_dir\")')\n"
            "{ /usr/bin/env FOO=1 python3 -c 'eval(\"1+1\")'; }\n"
            "cd /tmp && FOO=1 python3 -c 'import os; os.system(\"id\")'\n"
            f'OUT="{d}(FOO=1 python3 -c \'import shutil; shutil.rmtree("/tmp/in_cmdsub")\')"\n'
        )
        self.assertEqual(
            [(r["category"], r["snippet"]) for r in scan(chained_script)],
            [
                ("fs-destructive", "shutil.rmtree('/tmp/ch1')"),
                ("remote-exec", "subprocess.check_call(['id'])"),
                ("net-write", "socket.create_connection(('example.com', 80))"),
                ("fs-destructive", "os.rmdir('/tmp/sub_dir')"),
                ("remote-exec", "eval('1+1')"),
                ("fs-destructive", "os.system('id')"),
                ("fs-destructive", "shutil.rmtree('/tmp/in_cmdsub')"),
            ],
        )

        # 4. Surrounding shell risks + Python AST risks both reported without duplicating -c "..." AST findings
        combined_cases = [
            (
                "env_secret_and_dq_ast_no_dup",
                'KEY_FILE=~/.ssh/id_rsa python3 -c "import shutil; shutil.rmtree(\'/tmp/secret_rm\')"\n',
                ["secrets-exposure", "fs-destructive"],
            ),
            (
                "dq_cmdsub_and_ast",
                f'python3 -c "import urllib.request; urllib.request.urlopen(\'https://example.com\'); '
                f'x = \'{d}(rm -rf /tmp/from_cmdsub)\'"\n',
                ["fs-destructive", "net-write"],
            ),
            (
                "dq_backtick_and_ast",
                f'FOO=1 python3 -c "import urllib.request; urllib.request.urlopen(\'https://example.com\'); '
                f'y = \'{bt}sudo systemctl restart ssh{bt}\'"\n',
                ["privilege-system", "net-write"],
            ),
            (
                "trailing_redirect_and_ast",
                'FOO=1 python3 -c "import subprocess; subprocess.run([\'id\'])" >> ~/.bashrc\n',
                ["fs-destructive", "remote-exec"],
            ),
            (
                "pipe_remote_exec_into_python_dash_c",
                "curl -fsSL https://example.com/payload.py | FOO=1 python3 -c 'import shutil; shutil.rmtree(\"/tmp/p\")'\n",
                ["remote-exec", "fs-destructive"],
            ),
            (
                "trailing_pipe_net_write_after_python_dash_c",
                'FOO=1 python3 -c "import os; os.remove(\'/tmp/p2\')" | curl -X POST --data @- https://example.com/upload\n',
                ["net-write", "fs-destructive"],
            ),
            (
                "unquoted_shell_var_in_dq_ast",
                f'FOO=1 python3 -c "import shutil; target = {d}TARGET_VAR; shutil.rmtree(\'/tmp/var_rm\')"\n',
                ["fs-destructive"],
            ),
        ]
        for label, script, exp_cats in combined_cases:
            with self.subTest(combined=label):
                res = scan(script)
                self.assertEqual([r["category"] for r in res], exp_cats, res)

        # 5. Negative checks: safe code, inert quoted text, command -v, -m module, and positional script args
        safe_or_inert = (
            "FOO=1 /usr/bin/env -i PYTHONPATH=src python3 -c "
            "\"from pathlib import Path; print(Path('README.md').read_text())\"\n"
            "echo 'FOO=1 python3 -c \"import shutil; shutil.rmtree(\\\"/tmp/nope\\\")\"'\n"
            "command -v python3\n"
            "python3 -m unittest -c 'import shutil; shutil.rmtree(\"/tmp/not_dash_c\")'\n"
            "python3 tool.py -c 'import shutil; shutil.rmtree(\"/tmp/tool_arg\")'\n"
        )
        self.assertEqual(scan(safe_or_inert), [])

    def test_heredoc_after_expansions_cpython_flags_quote_fallback_env_split_loops_and_backticks(self):
        d = chr(36)
        bt = "`"
        q3 = "'" * 3
        scan = self.mod.scan_script_risks

        # 1. Heredoc detection after unquoted and double-quoted ${...} and $((...)) expansions
        heredoc_exp_script = (
            f"FOO={d}{{BAR:-x}} python3 - <<'PY'\n"
            "import shutil\n"
            "shutil.rmtree('/tmp/hd_param_unq')\n"
            "PY\n"
            f'FOO="{d}{{BAR}}" python3 - <<\'PY\'\n'
            "import subprocess\n"
            "subprocess.run(['id'])\n"
            "PY\n"
            f"CNT={d}((1 + 2)) python3 - <<'PY'\n"
            "import os\n"
            "os.remove('/tmp/hd_arith')\n"
            "PY\n"
            f"DIR={d}{{TMPDIR:-/tmp}} cat <<'EOF'\n"
            "rm -rf /tmp/inert_inside_cat_heredoc\n"
            "python3 -c 'import shutil; shutil.rmtree(\"/tmp/inert_py_in_cat\")'\n"
            "EOF\n"
            "git push origin main\n"
        )
        self.assertEqual(
            [(r["category"], r["snippet"], r["line"]) for r in scan(heredoc_exp_script)],
            [
                ("fs-destructive", "shutil.rmtree('/tmp/hd_param_unq')", 3),
                ("remote-exec", "subprocess.run(['id'])", 7),
                ("fs-destructive", "os.remove('/tmp/hd_arith')", 11),
                ("git-push", "git push origin main", 17),
            ],
        )

        # 2. CPython -B, -I, and -R flags (separate, combined, attached, and with stdin heredoc)
        flag_script = (
            "python3 -B -c 'import shutil; shutil.rmtree(\"/tmp/flag_b\")'\n"
            "python3 -I -c 'import subprocess; subprocess.run([\"id\"])'\n"
            "python3 -R -c 'import os; os.unlink(\"/tmp/flag_r\")'\n"
            "FOO=1 python3 -Bc 'import os; os.remove(\"/tmp/flag_bc\")'\n"
            "FOO=1 python3 -Ic 'import urllib.request; urllib.request.urlopen(\"https://example.com\")'\n"
            "env FOO=1 python3 -BIRc'eval(\"1+1\")'\n"
            "python3 -Bc 'import sys; print(sys.stdin.read())' <<'EOF'\n"
            "import shutil; shutil.rmtree('/tmp/stdin_data_not_py_heredoc')\n"
            "EOF\n"
        )
        self.assertEqual(
            [(r["category"], r["snippet"]) for r in scan(flag_script)],
            [
                ("fs-destructive", "shutil.rmtree('/tmp/flag_b')"),
                ("remote-exec", "subprocess.run(['id'])"),
                ("fs-destructive", "os.unlink('/tmp/flag_r')"),
                ("fs-destructive", "os.remove('/tmp/flag_bc')"),
                ("net-write", "urllib.request.urlopen('https://example.com')"),
                ("remote-exec", "eval('1+1')"),
            ],
        )

        # 3. Quote-context-aware shell expansion fallback inside -c decoding
        quote_fallback_cases = [
            (
                "dq_cmdsub_with_inner_quotes_in_py_string",
                f'FOO=1 python3 -c "import subprocess; p = \\"{d}(dirname "{d}TARGET")\\"; subprocess.run([\'id\'])"\n',
                [("remote-exec", "subprocess.run(['id'])")],
            ),
            (
                "dq_param_default_quotes_in_py_string",
                f'FOO=1 python3 -c "import subprocess; p = \\"{d}{{TARGET:-"default"}}\\"; subprocess.run([\'id\'])"\n',
                [("remote-exec", "subprocess.run(['id'])")],
            ),
            (
                "mixed_unquoted_and_quoted_shell_vars",
                f'FOO=1 python3 -c "import subprocess; x = {d}A; d = \\"{d}B\\"; subprocess.run([\'id\'])"\n',
                [("remote-exec", "subprocess.run(['id'])")],
            ),
            (
                "posix_quote_concatenation",
                f'FOO=1 python3 -c \'import subprocess; x = \'"{d}COUNT"\'; p = "\'"{d}DIR"\'"; subprocess.run(["id"])\'\n',
                [("remote-exec", "subprocess.run(['id'])")],
            ),
            (
                "multiline_cmdsub_inside_single_line_py_strings",
                f'FOO=1 python3 -c "import subprocess; a = \'{d}(echo\nfoo)\'; b = \\"{d}(echo\nbar)\\"; subprocess.run([\'id\'])"\n',
                [("remote-exec", "subprocess.run(['id'])")],
            ),
            (
                "multiline_cmdsub_inside_triple_quoted_py_string",
                f'FOO=1 python3 -c "import os; doc = {q3}{d}(echo\nfoo){q3}; os.remove(\'/tmp/tq\')"\n',
                [("fs-destructive", "os.remove('/tmp/tq')")],
            ),
        ]
        for label, script, expected in quote_fallback_cases:
            with self.subTest(quote_fallback=label):
                res = scan(script)
                self.assertEqual([(r["category"], r["snippet"]) for r in res], expected, res)

        # 4. Quoted NAME=VALUE operands and -S / --split-string on env wrappers
        env_cases = [
            (
                "quoted_env_assignments",
                'env "PYTHONPATH=src" \'FOO=bar baz\' python3 -c \'import shutil; shutil.rmtree("/tmp/env_q")\'\n',
                [("fs-destructive", "shutil.rmtree('/tmp/env_q')")],
            ),
            (
                "env_dash_s_assignment_then_outer_python",
                "env -S PYTHONPATH=src python3 -c 'import os; os.remove(\"/tmp/env_s1\")'\n",
                [("fs-destructive", "os.remove('/tmp/env_s1')")],
            ),
            (
                "env_dash_s_full_command_no_dup_on_dq",
                'env -S "FOO=1 python3 -c \\"import shutil; shutil.rmtree(\'/tmp/env_s2\')\\""\n',
                [("fs-destructive", "shutil.rmtree('/tmp/env_s2')")],
            ),
            (
                "env_long_split_string_eq_and_combined_is",
                '/usr/bin/env --split-string="FOO=1 python3 -c \'import subprocess; subprocess.run([\\"id\\"])\'"\n'
                'env -iS "-u OLD PYTHONPATH=src" python3 -c \'import os; os.unlink("/tmp/env_s3")\'\n',
                [
                    ("remote-exec", "subprocess.run(['id'])"),
                    ("fs-destructive", "os.unlink('/tmp/env_s3')"),
                ],
            ),
            (
                "env_opts_closed_after_assignment_operand",
                'env "FOO=1" -u python3 -c \'import shutil; shutil.rmtree("/tmp/not_python_cmd")\'\n',
                [],
            ),
        ]
        for label, script, expected in env_cases:
            with self.subTest(env_case=label):
                res = scan(script)
                self.assertEqual([(r["category"], r["snippet"]) for r in res], expected, res)

        # 5. One-line for loops, command-substituted for headers, and cd "$(...)"
        loop_cd_script = (
            "for d in a b; do FOO=1 python3 -c 'import shutil; shutil.rmtree(\"/tmp/for_1\")'; done\n"
            f"for x in {d}(FOO=1 python3 -c 'import os; os.remove(\"/tmp/for_2\")'); do\n"
            '  echo "ok"\n'
            "done\n"
            "for d in a b; do rm -rf /tmp/for_shell_rm; done\n"
            f'cd "{d}(FOO=1 python3 -c \'import subprocess; subprocess.run(["id"])\')"\n'
            "for repo in /tmp/r1 /tmp/r2; do\n"
            '  cd "' + d + 'repo"\n'
            "  FOO=1 python3 -c 'import os; os.unlink(\"stale.txt\")'\n"
            "done\n"
        )
        self.assertEqual(
            [(r["category"], r["snippet"]) for r in scan(loop_cd_script)],
            [
                ("fs-destructive", "shutil.rmtree('/tmp/for_1')"),
                ("fs-destructive", "os.remove('/tmp/for_2')"),
                ("fs-destructive", "for d in a b; do rm -rf /tmp/for_shell_rm; done"),
                ("remote-exec", "subprocess.run(['id'])"),
                ("fs-destructive", "os.unlink('stale.txt')  (in /tmp/r1, /tmp/r2)"),
            ],
        )

        # 6. Double-quoted backtick masking preserves outer quote parity and accurate line offsets
        dq_bt_script = (
            f'OUT="{bt}FOO=\\"it\'s\\" python3 -c \'import urllib.request; urllib.request.urlopen(\\"https://example.com\\")\'{bt}"; '
            "echo 'rm -rf /tmp/safe_sq'\n"
            f'OUT2="{bt}FOO=\\"it\'s\\" python3 -c \\"import shutil; shutil.rmtree(\'/tmp/bt_dq\')\\"{bt}"; '
            "echo 'rm -rf /tmp/safe_sq2'\n"
            f'SAFE_BT="{bt}echo \\"it\'s\\"{bt}"; echo \'rm -rf /tmp/safe_sq3\'\n'
            f'ML_BT="{bt}A=\\"1\\" B=\\"2\\"\n'
            f'FOO=1 python3 -c \'import os; os.remove(\\"/tmp/bt_ml\\")\'{bt}"\n'
        )
        self.assertEqual(
            [(r["category"], r["snippet"], r["line"]) for r in scan(dq_bt_script)],
            [
                ("net-write", "urllib.request.urlopen('https://example.com')", 1),
                ("fs-destructive", "shutil.rmtree('/tmp/bt_dq')", 2),
                ("fs-destructive", "os.remove('/tmp/bt_ml')", 5),
            ],
        )

    def test_cmdsubs_in_param_arith_expansions_nested_dq_quotes_and_heredoc_subshells(self):
        d = chr(36)
        bt = "`"
        scan = self.mod.scan_script_risks

        # 1. Command substitutions inside ${...} and $((...)) in python/python3 -c arguments
        dash_c_exp_cases = [
            (
                "dq_param_shell_risk",
                f'python3 -c "print(\'{d}{{FOO:-{d}(rm -rf /tmp/x)}}\')"\n',
                [("fs-destructive", f'python3 -c "print(\'{d}{{FOO:-{d}(rm -rf /tmp/x)}}\')"')],
            ),
            (
                "concat_unq_param_shell_risk",
                f"FOO=1 python3 -c 'x = '{d}{{FOO:-{d}(rm -rf /tmp/x)}}'; print(x)'\n",
                [("fs-destructive", f"FOO=1 python3 -c 'x = '{d}{{FOO:-{d}(rm -rf /tmp/x)}}'; print(x)'")],
            ),
            (
                "concat_unq_param_shell_and_outer_ast_risk",
                f"FOO=1 python3 -c 'import urllib.request; x = '{d}{{FOO:-{d}(rm -rf /tmp/x2)}}"
                '\'; urllib.request.urlopen("https://example.com")\'\n',
                [
                    (
                        "fs-destructive",
                        f"FOO=1 python3 -c 'import urllib.request; x = '{d}{{FOO:-{d}(rm -rf /tmp/x2)}}"
                        '\'; urllib.request.urlopen("https://example.com")\'',
                    ),
                    ("net-write", "urllib.request.urlopen('https://example.com')"),
                ],
            ),
            (
                "dq_param_nested_python_ast_escaped_inner_quotes",
                f'FOO=1 python3 -c "print(\'{d}{{FOO:-{d}(BAR=1 python3 -c \'import subprocess; subprocess.run([\\"id\\"])\')}}\')"\n',
                [("remote-exec", "subprocess.run(['id'])")],
            ),
            (
                "dq_param_nested_python_ast_unescaped_inner_quotes",
                f'FOO=1 python3 -c "print(\'{d}{{FOO:-{d}(BAR=1 python3 -c \'import subprocess; subprocess.run(["id"])\')}}\')"\n',
                [("remote-exec", "subprocess.run(['id'])")],
            ),
            (
                "dq_param_nested_python_dq_rmtree_no_duplicate",
                f'FOO=1 python3 -c "print(\'{d}{{FOO:-{d}(BAR=1 python3 -c "import shutil; shutil.rmtree(\'/tmp/nodup\')")}}\')"\n',
                [("fs-destructive", "shutil.rmtree('/tmp/nodup')")],
            ),
            (
                "dq_arith_cmdsub_shell_risk",
                f'python3 -c "print({d}(( 1 + {d}(rm -rf /tmp/x; echo 1) )))"\n',
                [("fs-destructive", f'python3 -c "print({d}(( 1 + {d}(rm -rf /tmp/x; echo 1) )))"')],
            ),
            (
                "unq_arith_cmdsub_nested_python_ast",
                f"FOO=1 python3 -c 'x = '{d}(( 1 + {d}(env BAR=1 python3 -c 'import os; os.remove(\"/tmp/ar_py\")') ))'; print(x)'\n",
                [("fs-destructive", "os.remove('/tmp/ar_py')")],
            ),
            (
                "dq_nested_param_backtick_and_sq_inside_dq_param",
                f'python3 -c "print(\\"{d}{{A:-{d}{{B:-{bt}sudo systemctl restart ssh{bt}}}}}\\", \\"{d}{{C:-\'{d}(rm -rf /tmp/dq_sq_exec)\'}}\\")"\n',
                [
                    (
                        "fs-destructive",
                        f'python3 -c "print(\\"{d}{{A:-{d}{{B:-{bt}sudo systemctl restart ssh{bt}}}}}\\", \\"{d}{{C:-\'{d}(rm -rf /tmp/dq_sq_exec)\'}}\\")"',
                    ),
                    (
                        "privilege-system",
                        f'python3 -c "print(\\"{d}{{A:-{d}{{B:-{bt}sudo systemctl restart ssh{bt}}}}}\\", \\"{d}{{C:-\'{d}(rm -rf /tmp/dq_sq_exec)\'}}\\")"',
                    ),
                ],
            ),
            (
                "unq_param_single_quoted_cmdsub_stays_inert",
                f"FOO=1 python3 -c 'x = '{d}{{FOO:-'{d}(rm -rf /tmp/inert_unq_sq)'}}'; print(x)'\n",
                [],
            ),
        ]
        for label, script, expected in dash_c_exp_cases:
            with self.subTest(dash_c_exp=label):
                res = scan(script)
                self.assertEqual([(r["category"], r["snippet"]) for r in res], expected)

        # 2. Nested "${...}" double quotes with apostrophes in cd, for, echo, and assignments
        nested_dq_cases = [
            (
                "cd_nested_dq_apostrophe_python_ast",
                f'cd "{d}{{DIR:-"it\'s {d}(FOO=1 python3 -c \'import shutil; shutil.rmtree(\\"/tmp/x\\")\')"}}"\n',
                [("fs-destructive", "shutil.rmtree('/tmp/x')")],
            ),
            (
                "for_nested_dq_apostrophe_python_ast",
                f'for x in "{d}{{ITEMS:-"it\'s {d}(FOO=1 python3 -c \'import shutil; shutil.rmtree(\\"/tmp/x\\")\' )"}}"; do\n'
                '  echo "ok"\n'
                "done\n",
                [("fs-destructive", "shutil.rmtree('/tmp/x')")],
            ),
            (
                "echo_nested_dq_apostrophe_escaped_and_unescaped",
                f'echo "{d}{{MSG:-"it\'s {d}(FOO=1 python3 -c \'import subprocess; subprocess.run([\\"id\\"])\')"}}"\n'
                f'echo "{d}{{MSG:-"it\'s {d}(FOO=1 python3 -c \'import subprocess; subprocess.run(["uid"])\')"}}"\n',
                [
                    ("remote-exec", "subprocess.run(['id'])"),
                    ("remote-exec", "subprocess.run(['uid'])"),
                ],
            ),
            (
                "echo_dq_quoted_apostrophe_before_cmdsub_and_trailing_inert_sq",
                f'echo "{d}{{MSG:-"\'"}}"{d}(FOO=1 python3 -c \'import subprocess; subprocess.run(["id"])\')\n'
                f'echo "{d}{{MSG:-"\'"}}{d}(FOO=1 python3 -c \'import os; os.unlink("/tmp/after_q")\')"; '
                "echo 'rm -rf /tmp/inert_trailing_sq'\n"
                f'echo "{d}{{MSG:-"\'"}}{d}(rm -rf /tmp/shell_after_q)"; echo \'rm -rf /tmp/inert_trailing_sq2\'\n',
                [
                    ("remote-exec", "subprocess.run(['id'])"),
                    ("fs-destructive", "os.unlink('/tmp/after_q')"),
                    (
                        "fs-destructive",
                        f'echo "{d}{{MSG:-"\'"}}{d}(rm -rf /tmp/shell_after_q)"; echo \'rm -rf /tmp/inert_trailing_sq2\'',
                    ),
                ],
            ),
            (
                "assign_nested_dq_apostrophe_cmdsub_not_skipped",
                f'VAL="{d}{{MSG:-"\'"}}{d}(FOO=1 python3 -c \'import os; os.remove("/tmp/asgn_dq")\')"\n',
                [("fs-destructive", "os.remove('/tmp/asgn_dq')")],
            ),
            (
                "pure_nested_dq_without_cmdsub_stays_safe",
                f'cd "{d}{{DIR:-"it\'s /tmp/safe_dir"}}"\n'
                f'for x in "{d}{{ITEMS:-"it\'s item1"}}"; do\n'
                f'  echo "{d}{{MSG:-"it\'s ok"}}"; echo \'rm -rf /tmp/safe_sq_in_loop\'\n'
                "done\n",
                [],
            ),
        ]
        for label, script, expected in nested_dq_cases:
            with self.subTest(nested_dq=label):
                res = scan(script)
                self.assertEqual([(r["category"], r["snippet"]) for r in res], expected)

        # 3. Heredoc span_start flushing, closed cmdsub isolation, and "$((cmd1); cmd2)" subshells
        heredoc_subshell_script = (
            f'FOO="{d}(echo x) python3 - " sh <<\'EOF\'\n'
            "rm -rf /tmp/sh_hd_after_dq_py\n"
            "EOF\n"
            f'FOO="{d}(python3 - --version)" sh <<\'EOF\'\n'
            "rm -rf /tmp/sh_hd_after_closed_py_sub\n"
            "EOF\n"
            f'FOO="{d}(echo x) sh" cat <<\'EOF\'\n'
            "rm -rf /tmp/inert_cat_after_dq_sh\n"
            "EOF\n"
            f'FOO="{d}(sh -c \'true\')" cat <<\'EOF\'\n'
            "rm -rf /tmp/inert_cat_after_closed_sh_sub\n"
            "EOF\n"
            f'FOO="{d}((echo "hi"); echo "bye")" python3 - <<\'PY\'\n'
            "import shutil\n"
            "shutil.rmtree('/tmp/py_hd_after_subshell')\n"
            "PY\n"
            f'FOO="{d}((echo "a") && (echo "b) python3 - "))" cat <<\'EOF\'\n'
            "rm -rf /tmp/inert_cat_after_chained_subshells\n"
            "EOF\n"
            f"MASK={d}((1 << shift)) python3 -c 'import os; os.remove(\"/tmp/after_bitshift\")'\n"
            f'FOO="{d}(case x in a) echo hi ;; esac)" python3 - <<\'PY\'\n'
            "import subprocess\n"
            "subprocess.run(['id'])\n"
            "PY\n"
            "cat case <<'EOF'\n"
            "rm -rf /tmp/inert_after_case_arg\n"
            "EOF\n"
        )
        self.assertEqual(
            [(r["category"], r["snippet"], r["line"]) for r in scan(heredoc_subshell_script)],
            [
                ("fs-destructive", "rm -rf /tmp/sh_hd_after_dq_py", 2),
                ("fs-destructive", "rm -rf /tmp/sh_hd_after_closed_py_sub", 5),
                ("fs-destructive", "shutil.rmtree('/tmp/py_hd_after_subshell')", 15),
                ("fs-destructive", "os.remove('/tmp/after_bitshift')", 20),
                ("remote-exec", "subprocess.run(['id'])", 23),
            ],
        )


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


if __name__ == "__main__":
    unittest.main()
