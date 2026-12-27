#!/usr/bin/env python3
"""Offline unit tests for src/ui_markdown.py: terminal Markdown rendering of model reasoning."""

import unittest
import unittest.mock

from helpers import RunBlockTestCase


class TestUiMarkdown(RunBlockTestCase):
    def render(self, text, width=60, **kw):
        kw.setdefault("color", False)
        kw.setdefault("utf8", True)
        return self.mod.render_markdown_lines(text, width, **kw)

    def test_inline_spans_plain_fallback(self):
        inline = self.mod.render_markdown_inline
        self.assertEqual(
            inline("Run `git status` and **check** *it* _now_ via [docs](https://x.y/z)", color=False),
            "Run `git status` and check it now via docs (https://x.y/z)",
        )
        self.assertEqual(inline("__bold__ here", color=False), "bold here")

    def test_inline_spans_ansi_styles(self):
        m = self.mod
        out = m.render_markdown_inline("a `x` **b** *c* [d](u)", color=True)
        for kind, word in (("code", "x"), ("bold", "b"), ("italic", "c"), ("link", "d")):
            with self.subTest(word=word):
                self.assertEqual(out.count(f"{m._md_sgr(kind)}{word}{m._ANSI_RESET}"), 1)
        self.assertEqual(m.ANSI_RE.sub("", out), "a x b c d (u)")
        nested = m.render_markdown_inline("**bold `code` tail**", color=True)
        self.assertEqual(nested.count(f"{m._ANSI_RESET}{m._md_sgr('bold')} tail"), 1)

    def test_identifiers_and_arithmetic_stay_literal(self):
        for text in ("use snake_case_name here", "call _private_helper now", "x = a * b * c",
                     "path/to_file_name.py", "2*3*4"):
            with self.subTest(text=text):
                self.assertEqual(self.mod.render_markdown_inline(text, color=True), text)

    def test_block_elements_with_nested_hanging_indents(self):
        text = (
            "# Plan\n\n- first item\n"
            "  - nested item with a fairly long description that wraps\n"
            "1. step one\n> quoted words here\n---\nDone."
        )
        self.assertEqual(self.render(text, width=30), [
            "  Plan", "", "  • first item",
            "    • nested item with a", "      fairly long description", "      that wraps",
            "  1. step one", "  │ quoted words here", "  " + "─" * 28, "  Done.",
        ])

    def test_ordered_and_blockquote_wrapping_keep_prefixes(self):
        self.assertEqual(self.render("10. ten items wrap here", width=16), ["  10. ten items", "      wrap here"])
        self.assertEqual(self.render("> alpha beta gamma delta epsilon", width=20),
                         ["  │ alpha beta gamma", "  │ delta epsilon"])
        self.assertEqual(self.render("> alpha beta gamma delta epsilon\n- x\n***", width=20, utf8=False),
                         ["  | alpha beta gamma", "  | delta epsilon", "  - x", "  " + "-" * 18])

    def test_fenced_code_strips_fences_and_indents(self):
        fence = chr(96) * 3
        lines = self.render(f"Before\n{fence}bash\n  echo hi\n{fence}\nAfter")
        self.assertEqual(lines, ["  Before", "      echo hi", "  After"])

    def test_color_styles_headings_and_markers(self):
        m = self.mod
        self.assertEqual(self.render("# Title", color=True), [f"  {m._md_sgr('heading')}Title{m._ANSI_RESET}"])
        self.assertEqual(self.render("- item", color=True), [f"  {m._md_sgr('marker')}•{m._ANSI_RESET} item"])

    def test_styles_resolve_to_theme_roles(self):
        m = self.mod
        with unittest.mock.patch.dict(m.os.environ, {"COLORTERM": "truecolor", "TERM": "xterm"}), \
                unittest.mock.patch.object(m, "_use_color", return_value=True):
            self.assertEqual(m._md_sgr("heading"), "\x1b[1m\x1b[38;2;136;192;208m")
            self.assertEqual(m._md_sgr("code"), m.theme_sgr("sys"))
        with unittest.mock.patch.object(m, "_use_color", return_value=False):
            self.assertEqual((m._md_sgr("err"), m._md_sgr("bold")), ("\x1b[31m", "\x1b[1m"))

    def test_no_color_env_renders_plain_text(self):
        lines = self.mod.render_markdown_lines("## **Plan**: run `make`", 60, utf8=True)
        self.assertEqual(lines, ["  Plan: run `make`"])


class TestRawLineHighlight(RunBlockTestCase):
    def _check(self, lines, styles, *, script):
        out = self.mod.highlight_raw_lines(lines, script=script)
        self.assertEqual([self.mod.ANSI_RE.sub("", ln) for ln in out], lines)
        expected = [self.mod._md_style(ln, st) if st else ln for ln, st in zip(lines, styles)]
        self.assertEqual(out, expected)

    def test_markdown_fences_headings_and_status_words(self):
        m = self.mod
        self._check(
            ["# Plan", "Fix ✗ failing test", "~~~bash", "echo ✓ inside", "~~~", "WARNING: careful", "all OK", "plain"],
            ["heading", "err", "key", "code", "key", "warn", "ok", ""],
            script=False,
        )

    def test_script_comments_and_diff_hunks(self):
        m = self.mod
        self._check(["#!/bin/bash", "# note", "echo done ✓", "~~~"], ["", "key", "ok", ""], script=True)
        self._check(
            ["diff --git a/x b/x", "--- a/x", "@@ -1 +1 @@", "-old", "+new", "- bullet"],
            ["", "", "hunk", "err", "ok", "err"],
            script=False,
        )
        self.assertEqual(self.mod.highlight_raw_lines(["- bullet"], script=False), ["- bullet"])


if __name__ == "__main__":
    unittest.main()
