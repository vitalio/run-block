"""Offline unit tests for src/sandbox.py: secret scanning, env scrubbing, and OS sandbox builders."""

import os
import subprocess
import tempfile
import unittest
import unittest.mock
from pathlib import Path

try:
    from tests.helpers import SCRIPT, RunBlockTestCase
except ImportError:
    from helpers import SCRIPT, RunBlockTestCase  # type: ignore[no-redef]


class TestSecretScanning(RunBlockTestCase):
    def test_credential_path_pattern_shared_with_risk_rules(self):
        pat = self.mod.CREDENTIAL_PATH_PATTERN
        cre = self.mod.CREDENTIAL_PATH_RE
        for hit in ("~/.ssh/" + "id_ed25519", "/home/me/.ssh/" + "id_rsa", "~/." + "netrc", "~/.aws/" + "credentials"):
            with self.subTest(hit=hit):
                self.assertIsNotNone(cre.search(hit))
        for safe in ("~/.ssh/id_ed25519.pub", "~/.ssh/id_rsa.pub", "~/.aws/config"):
            with self.subTest(safe=safe):
                self.assertIsNone(cre.search(safe))
        sec_rules = [r for r in self.mod.RISK_RULES if r[0] == "secrets-exposure"]
        self.assertEqual(len(sec_rules), 1)
        self.assertIn(pat, sec_rules[0][2].pattern)

    def test_scan_content_secrets_categories_and_deduplication(self):
        self.assertEqual(self.mod.scan_content_secrets(""), [])
        self.assertEqual(self.mod.scan_content_secrets("   \n\t\n"), [])
        pem = "-----BEGIN " + "OPENSSH PRIVATE KEY-----"
        aws = "AKIA" + "0123456789ABCDEF"
        gh = "ghp_" + ("a" * 24)
        api = "sk-ant-" + ("b" * 24)
        url = "https://alice" + ":s3cr3tpass@example.com/private.git"
        cred = "cat ~/.ssh/" + "id_ed25519"
        pub = "cat ~/.ssh/id_ed25519.pub"
        sample = "\n".join([pub, pem, aws, gh, api, url, cred, aws, gh])
        findings = self.mod.scan_content_secrets(sample)
        self.assertEqual(
            findings,
            [
                {"line": 2, "category": "private-key", "label": "private-key"},
                {"line": 3, "category": "aws-key", "label": "aws-key"},
                {"line": 4, "category": "github-token", "label": "github-token"},
                {"line": 5, "category": "api-token", "label": "api-token"},
                {"line": 6, "category": "url-credentials", "label": "url-credentials"},
                {"line": 7, "category": "credential-file", "label": "credential-file"},
            ],
        )
        for alt_tok, expected_cat in (
            ("ASIA" + "FEDCBA9876543210", "aws-key"),
            ("github_pat_" + ("x" * 24), "github-token"),
            ("sk-proj-" + ("c" * 24), "api-token"),
            ("glpat-" + ("d" * 22), "api-token"),
            ("xoxb-" + ("1" * 14), "api-token"),
            ("AIza" + ("Z" * 35), "api-token"),
            ("cat ~/." + "netrc", "credential-file"),
            ("cat ~/.aws/" + "credentials", "credential-file"),
        ):
            with self.subTest(category=expected_cat, sample=alt_tok[:8]):
                res = self.mod.scan_content_secrets(alt_tok)
                self.assertEqual([f["category"] for f in res], [expected_cat])

    def test_scan_content_secrets_env_assignments_and_placeholders(self):
        dollar = chr(36)
        lines = [
            "NORMAL_VAR=perfectly_fine_value",
            "SHORT_TOKEN=12345",
            'SPACED_SECRET="has spaces inside"',
            f"REF_API_KEY={dollar}OTHER_VAR",
            "BRACED_API_KEY=" + dollar + "{OTHER_VAR}",
            "CMD_TOKEN=(subshell_val)",
            " PLACEHOLDER_SECRET = changeme ",
            "EXAMPLE_API_KEY='your_api_key_here'",
            "MASKED_TOKEN=********",
            "ANGLE_PASSWORD=<paste-secret>",
            "SERVICE_API_KEY='real_value_98765'",
            'export DB_PASSWORD="another_real_secret"',
            "SERVICE_API_KEY='duplicate_var_ignored'",
        ]
        findings = self.mod.scan_content_secrets("\n".join(lines))
        self.assertEqual(
            findings,
            [
                {"line": 11, "category": "secret-env", "label": "SERVICE_API_KEY"},
                {"line": 12, "category": "secret-env", "label": "DB_PASSWORD"},
            ],
        )


class TestChildEnvScrubbingAndCli(RunBlockTestCase):
    def test_sandbox_header_cli_and_env_scrubbing(self):
        proj = self.tmp / "sb_proj"
        proj.mkdir()
        env = {
            **os.environ,
            "RUN_BLOCK_DIR": str(self.tmp / "sb_sessions"),
            "RUN_BLOCK_CWD": str(proj),
            "OPENAI_API_KEY": "sk-secret-test-key",
            "GITHUB_TOKEN": "ghp-secret-token",
        }
        r_start = self._run(
            [str(SCRIPT), "--start", "--session", "s1", "--sandbox", "strict"],
            input="Context body\n",
            capture_output=True,
            text=True,
            cwd=str(proj),
            env=env,
            check=False,
        )
        self.assertEqual(r_start.returncode, 0, r_start.stderr)
        b_txt = (self.tmp / "sb_sessions/s1/0").read_text(encoding="utf-8")
        self.assertIn("Sandbox: strict (rw: Workdir, /tmp; secrets: hidden; net: on)", b_txt)

        # Toggle sandbox via CLI (with non-TTY stdin as in CI)
        r_sb_nonet = self._run(
            [str(SCRIPT), "--sandbox", "nonet", "s1"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            cwd=str(proj),
            env=env,
            check=False,
        )
        self.assertEqual(r_sb_nonet.returncode, 0, r_sb_nonet.stderr)
        b_txt2 = (self.tmp / "sb_sessions/s1/0").read_text(encoding="utf-8")
        self.assertIn("Sandbox: nonet", b_txt2)

        # Query sandbox status for a named session with non-TTY stdin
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
        self.assertIn("Session: s1", r_sb_status.stdout)
        self.assertIn("Sandbox: nonet", r_sb_status.stdout)

        # Calling --sandbox from inside a running block must be rejected
        env_inside = {**env, "IN_RUN_BLOCK": "1"}
        r_inside = self._run(
            [str(SCRIPT), "--sandbox", "off", "s1"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            cwd=str(proj),
            env=env_inside,
            check=False,
        )
        self.assertEqual(r_inside.returncode, 2)
        self.assertIn("cannot modify session sandbox settings from inside a running block", r_inside.stderr)

        # Verify secret env scrubbing
        scrubbed = self.mod.scrub_child_env(
            {"PATH": "/usr/bin", "OPENAI_API_KEY": "secret", "GITHUB_TOKEN": "tok", "SSH_AUTH_SOCK": "/tmp/sock"},
            "nonet",
        )
        self.assertEqual(scrubbed, {"PATH": "/usr/bin"})

    def test_scrub_child_env_modes_and_provider_keys(self):
        raw_env = {
            "PATH": "/usr/bin",
            "HOME": "/tmp/home",
            "OPENAI_API_KEY": "prov-openai",
            "ANTHROPIC_API_KEY": "prov-anthropic",
            "CUSTOM_LLM_KEY": "prov-custom",
            "GITHUB_TOKEN": "gh-tok",
            "AWS_SECRET_ACCESS_KEY": "aws-sec",
            "my_app_secret": "app-sec",
            "DB_PASSWD": "db-pw",
            "SSH_AUTH_SOCK": "/tmp/agent.sock",
            "SSH_AGENT_PID": "4242",
        }
        snap = dict(raw_env)
        fake_providers = frozenset({"OPENAI_API_KEY", "ANTHROPIC_API_KEY", "CUSTOM_LLM_KEY"})
        with unittest.mock.patch.object(self.mod, "provider_secret_env_names", return_value=fake_providers):
            off_env = self.mod.scrub_child_env(raw_env, "off")
            strict_env = self.mod.scrub_child_env(raw_env, "strict")
            nonet_env = self.mod.scrub_child_env(raw_env, "nonet")
        self.assertEqual(raw_env, snap)
        for k in fake_providers:
            self.assertNotIn(k, off_env)
        self.assertEqual(off_env["GITHUB_TOKEN"], "gh-tok")
        self.assertEqual(off_env["SSH_AUTH_SOCK"], "/tmp/agent.sock")
        self.assertEqual(
            strict_env,
            {
                "PATH": "/usr/bin",
                "HOME": "/tmp/home",
                "SSH_AUTH_SOCK": "/tmp/agent.sock",
                "SSH_AGENT_PID": "4242",
            },
        )
        self.assertEqual(nonet_env, {"PATH": "/usr/bin", "HOME": "/tmp/home"})


class TestSandboxBackendAndExec(RunBlockTestCase):
    def test_detect_sandbox_backend_platforms(self):
        orig_is_file = self.mod.Path.is_file

        def darwin_has_sb(flag):
            return lambda p: flag if str(p) == "/usr/bin/sandbox-exec" else orig_is_file(p)

        with unittest.mock.patch.object(self.mod.sys, "platform", "linux"), \
                unittest.mock.patch.object(self.mod.shutil, "which", return_value="/usr/bin/bwrap"):
            self.assertEqual(self.mod.detect_sandbox_backend(), "bwrap")
        with unittest.mock.patch.object(self.mod.sys, "platform", "linux"), \
                unittest.mock.patch.object(self.mod.shutil, "which", return_value=None):
            self.assertEqual(self.mod.detect_sandbox_backend(), "env-only")
        with unittest.mock.patch.object(self.mod.sys, "platform", "darwin"), \
                unittest.mock.patch.object(self.mod.Path, "is_file", autospec=True, side_effect=darwin_has_sb(True)):
            self.assertEqual(self.mod.detect_sandbox_backend(), "sandbox-exec")
        with unittest.mock.patch.object(self.mod.sys, "platform", "darwin"), \
                unittest.mock.patch.object(self.mod.Path, "is_file", autospec=True, side_effect=darwin_has_sb(False)):
            self.assertEqual(self.mod.detect_sandbox_backend(), "env-only")
        with unittest.mock.patch.object(self.mod.sys, "platform", "freebsd14"):
            self.assertEqual(self.mod.detect_sandbox_backend(), "env-only")

    def test_build_sandbox_exec_modes_and_fallbacks(self):
        base_cmd = ["bash", "step.sh"]
        wdir = self.tmp / "work"
        bdir = self.tmp / "base"
        wdir.mkdir()
        bdir.mkdir()
        self.assertEqual(self.mod.build_sandbox_exec(base_cmd, wdir, bdir, "off"), base_cmd)
        self.assertEqual(self.mod.build_sandbox_exec(base_cmd, wdir, bdir, "none"), base_cmd)
        self.assertEqual(
            self.mod.build_sandbox_exec(base_cmd, wdir, bdir, "firejail --quiet"),
            ["firejail", "--quiet", "bash", "step.sh"],
        )
        with unittest.mock.patch.object(self.mod.sys, "platform", "linux"), \
                unittest.mock.patch.object(self.mod.shutil, "which", return_value=None):
            self.assertEqual(self.mod.build_sandbox_exec(base_cmd, wdir, bdir, "strict"), base_cmd)


class TestSandboxMounts(RunBlockTestCase):
    @staticmethod
    def _seq_index(cmd, seq):
        seq = list(seq)
        for i in range(len(cmd) - len(seq) + 1):
            if cmd[i:i + len(seq)] == seq:
                return i
        return -1

    def _layout(self, root):
        home = root / "home"
        wdir = home / "proj"
        tickets = home / "tickets"
        repo = home / "other"
        for d in (home / ".ssh", wdir, tickets, repo / ".git" / "hooks"):
            d.mkdir(parents=True)
        (tickets / "TODO.md").write_text("x\n", encoding="utf-8")
        (repo / ".context.bundle").write_text("x\n", encoding="utf-8")
        bdir = root / "state"
        bdir.mkdir()
        return {"home": home, "wdir": wdir, "todo": tickets / "TODO.md", "repo": repo, "bdir": bdir}

    def test_bwrap_binds_file_and_directory_mounts_before_masks(self):
        with tempfile.TemporaryDirectory() as td:
            lay = self._layout(Path(td).resolve())
            repo, todo = lay["repo"], lay["todo"]
            with unittest.mock.patch.object(self.mod.sys, "platform", "linux"), \
                    unittest.mock.patch.object(self.mod.shutil, "which", return_value="/usr/bin/bwrap"), \
                    unittest.mock.patch.object(self.mod.Path, "home", return_value=lay["home"]):
                cmd = self.mod.build_sandbox_exec(
                    ["bash", "1.sh"], lay["wdir"], lay["bdir"], "strict", mounts=[todo, repo]
                )
        idx = self._seq_index
        self.assertGreaterEqual(idx(cmd, ["--bind", str(todo), str(todo)]), 0)
        self.assertEqual(idx(cmd, ["--bind", str(todo.parent), str(todo.parent)]), -1)
        repo_bind = idx(cmd, ["--bind", str(repo), str(repo)])
        hooks = str(repo / ".git" / "hooks")
        ctx = str(repo / ".context.bundle")
        self.assertGreater(idx(cmd, ["--ro-bind", hooks, hooks]), repo_bind)
        self.assertGreater(idx(cmd, ["--ro-bind", ctx, ctx]), repo_bind)
        bdir_ro = idx(cmd, ["--ro-bind", str(lay["bdir"]), str(lay["bdir"])])
        self.assertGreater(bdir_ro, repo_bind)
        self.assertGreater(idx(cmd, ["--tmpfs", str(lay["home"] / ".ssh")]), bdir_ro)
        self.assertEqual(cmd[-3:], ["--", "bash", "1.sh"])

    def test_seatbelt_allows_literal_files_and_subpath_directories(self):
        orig_is_file = self.mod.Path.is_file

        def fake_is_file(p):
            return True if str(p) == "/usr/bin/sandbox-exec" else orig_is_file(p)

        with tempfile.TemporaryDirectory() as td:
            lay = self._layout(Path(td).resolve())
            repo, todo = lay["repo"], lay["todo"]
            with unittest.mock.patch.object(self.mod.sys, "platform", "darwin"), \
                    unittest.mock.patch.object(self.mod.Path, "is_file", autospec=True, side_effect=fake_is_file), \
                    unittest.mock.patch.object(self.mod.Path, "home", return_value=lay["home"]):
                cmd = self.mod.build_sandbox_exec(
                    ["bash", "1.sh"], lay["wdir"], lay["bdir"], "nonet", mounts=[todo, repo]
                )
        profile = cmd[2]
        self.assertEqual(profile.count(f'(allow file-write* (literal "{todo}"))'), 1)
        self.assertEqual(profile.count(f'(allow file-write* (subpath "{todo.parent}"))'), 0)
        allow_repo = profile.index(f'(allow file-write* (subpath "{repo}"))')
        for prot in (repo / ".git" / "hooks", repo / ".context.bundle", lay["bdir"]):
            self.assertGreater(profile.index(f'(deny file-write* (subpath "{prot}"))'), allow_repo)
        self.assertGreater(profile.index(f'(deny file-read* (subpath "{lay["home"] / ".ssh"}"))'), allow_repo)
        self.assertIn("(deny network* (remote ip))", profile)

    def test_workdir_hooks_network_flags_and_seatbelt_escaping(self):
        orig_is_file = self.mod.Path.is_file

        def fake_is_file(p):
            return True if str(p) == "/usr/bin/sandbox-exec" else orig_is_file(p)

        with tempfile.TemporaryDirectory() as td:
            lay = self._layout(Path(td).resolve())
            wdir_hooks = lay["wdir"] / ".git" / "hooks"
            wdir_hooks.mkdir(parents=True)
            quoted_wdir = Path(td).resolve() / 'proj "quoted" dir'
            quoted_wdir.mkdir()
            with unittest.mock.patch.object(self.mod.sys, "platform", "linux"), \
                    unittest.mock.patch.object(self.mod.shutil, "which", return_value="/usr/bin/bwrap"), \
                    unittest.mock.patch.object(self.mod.Path, "home", return_value=lay["home"]):
                strict_cmd = self.mod.build_sandbox_exec(["bash", "1.sh"], lay["wdir"], lay["bdir"], "strict")
                nonet_cmd = self.mod.build_sandbox_exec(["bash", "1.sh"], lay["wdir"], lay["bdir"], "nonet")
            self.assertNotIn("--unshare-net", strict_cmd)
            self.assertIn("--unshare-net", nonet_cmd)
            w_bind = self._seq_index(strict_cmd, ["--bind", str(lay["wdir"]), str(lay["wdir"])])
            h_ro = self._seq_index(strict_cmd, ["--ro-bind", str(wdir_hooks), str(wdir_hooks)])
            self.assertGreater(h_ro, w_bind)

            with unittest.mock.patch.object(self.mod.sys, "platform", "darwin"), \
                    unittest.mock.patch.object(self.mod.Path, "is_file", autospec=True, side_effect=fake_is_file), \
                    unittest.mock.patch.object(self.mod.Path, "home", return_value=lay["home"]):
                sb_strict = self.mod.build_sandbox_exec(["bash", "1.sh"], quoted_wdir, lay["bdir"], "strict")
                sb_hooks = self.mod.build_sandbox_exec(["bash", "1.sh"], lay["wdir"], lay["bdir"], "strict")
            self.assertNotIn("(deny network* (remote ip))", sb_strict[2])
            self.assertIn('proj \\"quoted\\" dir', sb_strict[2])
            wdir = lay["wdir"]
            self.assertGreater(
                sb_hooks[2].index(f'(deny file-write* (subpath "{wdir_hooks}"))'),
                sb_hooks[2].index(f'(allow file-write* (subpath "{wdir}"))'),
            )


if __name__ == "__main__":
    unittest.main()
