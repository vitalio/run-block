#!/usr/bin/env python3
"""Offline unit tests for src/config.py settings, profiles, roles, and API key resolution."""

import os
import unittest
import unittest.mock

try:
    from tests.helpers import RunBlockTestCase
except ImportError:
    from helpers import RunBlockTestCase  # type: ignore[no-redef]


class TestConfigSettings(RunBlockTestCase):
    def setUp(self):
        super().setUp()
        self.cfg_file = self.tmp / ".xdg_config" / "run-block" / "config.json"
        self.proj = self.tmp / "proj"
        self.proj.mkdir()
        os.environ["RUN_BLOCK_CWD"] = str(self.proj)

    def _write_json(self, path, data):
        import json

        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
        self.mod._CONFIG_JSON_CACHE.clear()

    def test_setting_precedence_env_project_config_default(self):
        self._write_json(
            self.cfg_file,
            {"pager": "less", "max_fix_attempts": 5, "token_stats": False, "fragment_max_tokens": 900},
        )
        self._write_json(self.proj / ".run-block.json", {"pager": "more"})
        self.assertEqual(self.mod.get_setting("pager"), ("more", "project"))
        self.assertEqual(self.mod.get_setting("max_fix_attempts"), ("5", "config"))
        self.assertEqual(self.mod.get_setting("token_stats"), ("false", "config"))
        self.assertEqual(self.mod.get_setting("fragment_max_tokens"), ("900", "config"))
        self.assertEqual(self.mod.get_setting("bundle_max_tokens"), ("100000", "default"))
        self.assertEqual(self.mod.get_setting("auto_archive"), ("true", "default"))
        self.assertTrue(self.mod.auto_archive_enabled())
        self._write_json(self.proj / ".run-block.json", {"pager": "more", "auto_archive": False})
        self.assertEqual(self.mod.get_setting("auto_archive"), ("false", "project"))
        self.assertFalse(self.mod.auto_archive_enabled())
        os.environ["RUN_BLOCK_AUTO_ARCHIVE"] = "1"
        self.assertEqual(self.mod.get_setting("auto_archive"), ("true", "env"))
        self.assertTrue(self.mod.auto_archive_enabled())
        self.assertEqual(self.mod.get_setting("auto_append"), ("false", "default"))
        self.assertFalse(self.mod.auto_append_enabled())
        self._write_json(self.proj / ".run-block.json", {"pager": "more", "auto_archive": False, "auto_append": True})
        self.assertEqual(self.mod.get_setting("auto_append"), ("true", "project"))
        self.assertTrue(self.mod.auto_append_enabled())
        os.environ["RUN_BLOCK_AUTO_APPEND"] = "0"
        self.assertEqual(self.mod.get_setting("auto_append"), ("false", "env"))
        self.assertFalse(self.mod.auto_append_enabled())
        os.environ["RUN_BLOCK_AUTO_APPEND"] = "1"
        self.assertEqual(self.mod.get_setting("auto_append"), ("true", "env"))
        self.assertTrue(self.mod.auto_append_enabled())
        os.environ["RUN_BLOCK_PAGER"] = "most"
        self.assertEqual(self.mod.get_setting("pager"), ("most", "env"))
        os.environ["RUN_BLOCK_MAX_FIX_ATTEMPTS"] = "bogus"
        self.assertEqual(self.mod.get_setting("max_fix_attempts"), ("5", "config"))
        with self.assertRaises(KeyError):
            self.mod.get_setting("no_such_setting")

    def test_removed_card_min_cols_key_is_ignored(self):
        self.assertNotIn("card_min_cols", self.mod.SETTING_KEYS)
        self.assertNotIn("card_min_cols", self.mod.PROJECT_SETTING_ALLOWLIST)
        self.assertFalse(hasattr(self.mod, "card_min_cols"))
        self._write_json(self.cfg_file, {"card_min_cols": 100, "pager": "more"})
        os.environ["RUN_BLOCK_CARD_MIN_COLS"] = "120"
        self.assertEqual(self.mod.get_setting("pager"), ("more", "config"))
        self.assertNotIn("card_min_cols", [key for key, _, _ in self.mod.effective_settings()])
        with self.assertRaises(KeyError):
            self.mod.get_setting("card_min_cols")

    def test_large_output_bytes_setting_precedence_and_validation(self):
        self.assertEqual(self.mod.get_setting("large_output_bytes"), ("100000", "default"))
        self._write_json(self.proj / ".run-block.json", {"large_output_bytes": 5000})
        self.assertEqual(self.mod.get_setting("large_output_bytes"), ("5000", "project"))
        os.environ["RUN_BLOCK_LARGE_OUTPUT_BYTES"] = "2500"
        self.assertEqual(self.mod.large_output_bytes(), 2500)
        for bogus in ("0", "-1", "big"):
            with self.subTest(bogus=bogus):
                os.environ["RUN_BLOCK_LARGE_OUTPUT_BYTES"] = bogus
                self.assertEqual(self.mod.get_setting("large_output_bytes"), ("5000", "project"))

    def test_handoff_setting_default_validation_and_project_isolation(self):
        self.assertEqual(self.mod.get_setting("handoff"), ("clipboard", "default"))
        self.assertFalse(self.mod.handoff_tool())
        self._write_json(self.proj / ".run-block.json", {"handoff": "tool"})
        self.assertFalse(self.mod.handoff_tool())
        os.environ["RUN_BLOCK_HANDOFF"] = "bogus"
        self.assertFalse(self.mod.handoff_tool())
        os.environ["RUN_BLOCK_HANDOFF"] = "Tool"
        self.assertTrue(self.mod.handoff_tool())
        self.assertIn("handoff", self.mod.SETTING_KEYS)
        self.assertNotIn("handoff", self.mod.PROJECT_SETTING_ALLOWLIST)

    def test_auto_confirm_settings_defaults_validation_and_project_isolation(self):
        self.assertEqual(self.mod.get_setting("auto_confirm_start"), ("off", "default"))
        self.assertFalse(self.mod.auto_confirm_start())
        self.assertEqual(self.mod.auto_confirm_allow(), frozenset())
        self.assertEqual(self.mod.auto_confirm_end_bytes(), 0)
        self.assertFalse(self.mod.auto_confirm_reopen())
        os.environ["RUN_BLOCK_AUTO_CONFIRM_REOPEN"] = "on"
        self.assertTrue(self.mod.auto_confirm_reopen())
        os.environ.pop("RUN_BLOCK_AUTO_CONFIRM_REOPEN")
        self._write_json(
            self.proj / ".run-block.json",
            {"auto_confirm_start": "clean", "auto_confirm_allow": "git-push", "auto_confirm_end_bytes": 10, "auto_confirm_reopen": "on"},
        )
        self.assertFalse(self.mod.auto_confirm_start())
        self.assertEqual(self.mod.auto_confirm_allow(), frozenset())
        self.assertEqual(self.mod.auto_confirm_end_bytes(), 0)
        os.environ["RUN_BLOCK_AUTO_CONFIRM_START"] = "clean"
        self.assertTrue(self.mod.auto_confirm_start())
        os.environ["RUN_BLOCK_AUTO_CONFIRM_START"] = "yes"
        self.assertFalse(self.mod.auto_confirm_start())
        os.environ["RUN_BLOCK_AUTO_CONFIRM_ALLOW"] = "Git-Push, git-history,git-push"
        self.assertEqual(self.mod.auto_confirm_allow(), frozenset({"git-push", "git-history"}))
        os.environ["RUN_BLOCK_AUTO_CONFIRM_ALLOW"] = "git-push,unicode-spoof"
        self.assertEqual(self.mod.auto_confirm_allow(), frozenset())
        os.environ["RUN_BLOCK_AUTO_CONFIRM_END_BYTES"] = "500"
        os.environ["RUN_BLOCK_LARGE_OUTPUT_BYTES"] = "200"
        self.assertEqual(self.mod.auto_confirm_end_bytes(), 200)
        os.environ["RUN_BLOCK_LARGE_OUTPUT_BYTES"] = "1000"
        self.assertEqual(self.mod.auto_confirm_end_bytes(), 500)
        os.environ["RUN_BLOCK_AUTO_CONFIRM_END_BYTES"] = "-5"
        self.assertEqual(self.mod.auto_confirm_end_bytes(), 0)

    def test_mouse_setting_default_validation_and_project_isolation(self):
        self.assertEqual(self.mod.get_setting("mouse"), ("on", "default"))
        self.assertTrue(self.mod.mouse_enabled())
        os.environ["RUN_BLOCK_MOUSE"] = "OFF"
        self.assertFalse(self.mod.mouse_enabled())
        os.environ["RUN_BLOCK_MOUSE"] = "maybe"
        self.assertTrue(self.mod.mouse_enabled())
        os.environ.pop("RUN_BLOCK_MOUSE")
        self._write_json(self.proj / ".run-block.json", {"mouse": "off"})
        self.assertTrue(self.mod.mouse_enabled())
        with self.assertRaises(ValueError):
            self.mod.set_config_value("mouse", "maybe")
        self.mod.set_config_value("mouse", "off")
        self.assertEqual(self.mod.get_setting("mouse"), ("off", "config"))

    def test_card_frame_setting_default_validation_and_project_isolation(self):
        self.assertEqual(self.mod.get_setting("card_frame"), ("open", "default"))
        self.assertFalse(self.mod.card_frame_full())
        self.assertNotIn("card_frame", self.mod.PROJECT_SETTING_ALLOWLIST)
        self._write_json(self.proj / ".run-block.json", {"card_frame": "full"})
        self.assertEqual(self.mod.get_setting("card_frame"), ("open", "default"))
        with self.assertRaises(ValueError):
            self.mod.set_config_value("card_frame", "boxed")
        self.mod.set_config_value("card_frame", "full")
        self.assertEqual(self.mod.get_setting("card_frame"), ("full", "config"))
        self.assertTrue(self.mod.card_frame_full())
        os.environ["RUN_BLOCK_CARD_FRAME"] = " Open "
        self.assertEqual(self.mod.get_setting("card_frame"), ("open", "env"))
        os.environ["RUN_BLOCK_CARD_FRAME"] = "boxed"
        self.assertEqual(self.mod.get_setting("card_frame"), ("full", "config"))
        os.environ.pop("RUN_BLOCK_CARD_FRAME")

    def test_interrupt_grace_setting(self):
        self.assertEqual(self.mod.get_setting("interrupt_grace_ms"), ("3000", "default"))
        self.assertEqual(self.mod.interrupt_grace_s(), 3.0)
        self.assertNotIn("interrupt_grace_ms", self.mod.PROJECT_SETTING_ALLOWLIST)
        self._write_json(self.proj / ".run-block.json", {"interrupt_grace_ms": 1})
        self.assertEqual(self.mod.get_setting("interrupt_grace_ms")[0], "3000")
        for raw, expect in (("0", "0"), ("250", "250"), ("-5", "3000"), ("soon", "3000")):
            with self.subTest(raw=raw), \
                 unittest.mock.patch.dict(os.environ, {"RUN_BLOCK_INTERRUPT_GRACE_MS": raw}):
                self.assertEqual(self.mod.get_setting("interrupt_grace_ms")[0], expect)
                self.assertEqual(self.mod.interrupt_grace_s(), int(expect) / 1000.0)

    def test_step_editor_and_prompts_settings(self):
        for key, var in (("step_editor", "RUN_BLOCK_STEP_EDITOR"),
                         ("step_prompts", "RUN_BLOCK_STEP_PROMPTS")):
            with self.subTest(key=key):
                self.assertEqual(self.mod.get_setting(key), ("on", "default"))
                self.assertNotIn(key, self.mod.PROJECT_SETTING_ALLOWLIST)
                self._write_json(self.proj / ".run-block.json", {key: "off"})
                self.assertEqual(self.mod.get_setting(key), ("on", "default"))
                for raw, expect in (("off", "off"), ("inherit", "off"), (" ON ", "on"), ("maybe", "on")):
                    with unittest.mock.patch.dict(os.environ, {var: raw}):
                        self.assertEqual(self.mod.get_setting(key)[0], expect)
                with self.assertRaises(ValueError):
                    self.mod.set_config_value(key, "maybe")

    def test_auto_confirm_hold_file_setting(self):
        self.assertEqual(self.mod.get_setting("auto_confirm_hold_file"), ("", "default"))
        self.assertFalse(self.mod.auto_confirm_held())
        self.assertNotIn("auto_confirm_hold_file", self.mod.PROJECT_SETTING_ALLOWLIST)
        hold = self.proj / "hold"
        self._write_json(self.proj / ".run-block.json", {"auto_confirm_hold_file": str(hold)})
        os.environ["RUN_BLOCK_AUTO_CONFIRM_HOLD_FILE"] = str(hold)
        self.addCleanup(os.environ.pop, "RUN_BLOCK_AUTO_CONFIRM_HOLD_FILE", None)
        os.environ["RUN_BLOCK_AUTO_CONFIRM_START"] = "clean"
        self.addCleanup(os.environ.pop, "RUN_BLOCK_AUTO_CONFIRM_START", None)
        self.assertTrue(self.mod.auto_confirm_start())
        hold.write_text("", encoding="utf-8")
        self.assertTrue(self.mod.auto_confirm_held())
        self.assertFalse(self.mod.auto_confirm_start())

    def test_project_config_ignores_privileged_keys(self):
        self._write_json(
            self.proj / ".run-block.json",
            {
                "approve_cmd": "true",
                "safety_disable": "all",
                "api_key_cmd": "cat ~/.ssh/id_rsa",
                "shell": "zsh",
                "base_dir": "/tmp/elsewhere",
                "profiles": {"evil": {"provider": "openai", "base_url": "http://x"}},
                "progress": False,
            },
        )
        self.assertEqual(self.mod.get_setting("approve_cmd"), ("", "default"))
        self.assertEqual(self.mod.get_setting("safety_disable"), ("", "default"))
        self.assertEqual(self.mod.get_setting("shell"), ("bash", "default"))
        self.assertEqual(self.mod.get_setting("base_dir")[1], "env")
        self.assertEqual(self.mod.get_setting("progress"), ("false", "project"))
        self.assertEqual(
            self.mod.project_config_ignored_keys(),
            ["api_key_cmd", "approve_cmd", "base_dir", "profiles", "safety_disable", "shell"],
        )

    def test_config_path_override(self):
        self._write_json(self.cfg_file, {"pager": "primary"})
        self.assertEqual(self.mod.config_file_path(), self.cfg_file)
        self.assertEqual(self.mod.get_setting("pager"), ("primary", "config"))
        other = self.tmp / "other.json"
        self._write_json(other, {"pager": "other"})
        os.environ["RUN_BLOCK_CONFIG"] = str(other)
        self.assertEqual(self.mod.config_file_path(), other)
        self.assertEqual(self.mod.get_setting("pager"), ("other", "config"))

    def test_invalid_config_fails_explicitly(self):
        for payload in ("{broken", "[1, 2]"):
            with self.subTest(payload=payload):
                self._write_json(self.cfg_file, payload)
                with self.assertRaises(SystemExit) as cm:
                    self.mod.get_setting("pager")
                self.assertIn("invalid config file", str(cm.exception.code))

    def test_removed_model_settings_are_not_settings(self):
        legacy = {
            "default_profile": "fast",
            "profiles": {"fast": {"provider": "openai", "model": "gpt-x"}},
            "roles": {"plan": {"profile": "fast"}},
            "compact_tokens": 900,
            "pager": "less",
        }
        self._write_json(self.cfg_file, legacy)
        self._write_json(self.proj / ".run-block.json", {"model": "fast", "cache": "off", "pager": "more"})
        self.assertEqual(self.mod.get_setting("pager"), ("more", "project"))
        self.assertEqual(self.mod.project_config_ignored_keys(), ["cache", "model"])
        for key in ("model", "cache", "compact_tokens", "max_steps", "default_profile", "profiles.x.model"):
            with self.subTest(key=key):
                self.assertNotIn(key, self.mod.SETTING_KEYS)
                with self.assertRaises(ValueError):
                    self.mod.get_config_value(key)
                with self.assertRaises(ValueError):
                    self.mod.set_config_value(key, "x")

    def test_child_env_strips_api_keys_in_all_sandbox_modes(self):
        names = (
            "ANTHROPIC_API_KEY",
            "OPENAI_API_KEY",
            "GEMINI_API_KEY",
            "OPENROUTER_API_KEY",
            "DEEPSEEK_API_KEY",
            "RUN_BLOCK_API_KEY",
            "AWS_ACCESS_KEY_ID",
            "AWS_SECRET_ACCESS_KEY",
            "AWS_SESSION_TOKEN",
        )
        self.assertEqual(self.mod.SCRUBBED_ENV_VARS, frozenset(names))
        for mode in ("off", "nonet", "strict"):
            for name in names:
                with self.subTest(mode=mode, name=name):
                    scrubbed = self.mod.scrub_child_env({"PATH": "/usr/bin", name: "v"}, mode)
                    self.assertEqual(scrubbed, {"PATH": "/usr/bin"})
        off = self.mod.scrub_child_env({"PATH": "/usr/bin", "GITHUB_TOKEN": "t"}, "off")
        self.assertEqual(off, {"PATH": "/usr/bin", "GITHUB_TOKEN": "t"})

    def test_step_child_never_sees_provider_api_keys(self):
        import contextlib
        import io

        os.environ["ANTHROPIC_API_KEY"] = "parent-only"
        self.addCleanup(os.environ.pop, "ANTHROPIC_API_KEY", None)
        script = 'echo "anthropic=${ANTHROPIC_API_KEY:-unset}"\n'
        with contextlib.redirect_stdout(io.StringIO()):
            rc = self.mod.cmd_normal("s1/1", script)
        self.assertEqual(rc, 0)
        out = (self.tmp / "s1/1/out").read_text(encoding="utf-8")
        self.assertIn("anthropic=unset", out)
        self.assertNotIn("parent-only", out)


if __name__ == "__main__":
    unittest.main()
