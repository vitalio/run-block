#!/usr/bin/env python3
"""Offline unit tests for src/ui_markdown.py: terminal Markdown rendering of model reasoning."""

from __future__ import annotations

import unittest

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
        for sgr, word in ((m._MD_CODE_STYLE, "x"), (m._MD_BOLD_STYLE, "b"),
                          (m._MD_ITALIC_STYLE, "c"), (m._MD_LINK_STYLE, "d")):
            with self.subTest(word=word):
                self.assertEqual(out.count(f"{sgr}{word}{m._ANSI_RESET}"), 1)
        self.assertEqual(m.ANSI_RE.sub("", out), "a x b c d (u)")
        nested = m.render_markdown_inline("**bold `code` tail**", color=True)
        self.assertEqual(nested.count(f"{m._ANSI_RESET}{m._MD_BOLD_STYLE} tail"), 1)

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
        self.assertEqual(self.render("# Title", color=True), [f"  {m._MD_HEADING_STYLE}Title{m._ANSI_RESET}"])
        self.assertEqual(self.render("- item", color=True), [f"  {m._HIGHLIGHT_COLOR}•{m._ANSI_RESET} item"])

    def test_no_color_env_renders_plain_text(self):
        lines = self.mod.render_markdown_lines("## **Plan**: run `make`", 60, utf8=True)
        self.assertEqual(lines, ["  Plan: run `make`"])


if __name__ == "__main__":
    unittest.main()
