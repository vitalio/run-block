#!/usr/bin/env python3
"""Tests for the fullscreen TUI layout primitives (src/ui_layout.py)."""

from __future__ import annotations

import os
import unittest
import unittest.mock

from helpers import RunBlockTestCase


class TestUiLayout(RunBlockTestCase):
    def _env(self, *, color: bool, utf8: bool = True, env: dict[str, str] | None = None):
        stack = unittest.mock.patch.multiple(self.mod, _use_color=lambda *a, **k: color, _supports_utf8=lambda *a, **k: utf8)
        stack.start()
        self.addCleanup(stack.stop)
        if env is not None:
            patcher = unittest.mock.patch.dict(os.environ, env)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _widths(self, lines):
        return {self.mod.display_width(self.mod.ANSI_RE.sub("", ln)) for ln in lines}

    def test_allocate_section_rows_fills_content_then_grows_and_protects_fixed(self):
        alloc = self.mod.allocate_section_rows
        specs = [("Reasoning", 4, 2), ("Script", 6, 3), ("Log", None, 2)]
        self.assertEqual(alloc(30, specs), {"Reasoning": 4, "Script": 6, "Log": 20})
        self.assertEqual(alloc(9, specs), {"Reasoning": 3, "Script": 4, "Log": 2})
        self.assertEqual(alloc(5, specs), {"Reasoning": 1, "Script": 2, "Log": 2})
        self.assertEqual(alloc(3, [("A", 2, 1), ("B", 2, 1)]), {"A": 2, "B": 1})
        grow = [("Table", 2, 1), ("Log", 3, 2, True), ("Prompt", 1, 1, True), ("Actions", 2, 2)]
        self.assertEqual(alloc(12, grow), {"Table": 2, "Log": 5, "Prompt": 3, "Actions": 2})
        fixed = [("Log", 10, 2, True), ("Actions", 3, 3)]
        self.assertEqual(alloc(4, fixed), {"Log": 1, "Actions": 3})
        self.assertEqual(alloc(2, fixed), {"Log": 1, "Actions": 1})

    def test_render_card_has_exact_geometry_and_ascii_fallback(self):
        self._env(color=False)
        sections = [
            {"title": "Reasoning", "rows": ["think", "x" * 200], "height": 2, "active": True},
            {"title": "Prompt", "rows": [], "height": 1, "bar": True},
        ]
        lines = self.mod.render_card("From Model", sections, 30, 8, active=True)
        self.assertEqual(len(lines), 8)
        self.assertEqual(self._widths(lines), {30})
        self.assertIn("From Model", lines[0])
        self.assertTrue(lines[1].startswith("╭─ Reasoning ─"))
        self.assertTrue(lines[1].endswith("╮"))
        self.assertTrue(lines[2].startswith("│ think "))
        self.assertTrue(lines[3].rstrip(" │").endswith("…"))
        self.assertTrue(lines[5].startswith("│ ┃ "))
        self.assertTrue(lines[-1].startswith("╰") and lines[-1].endswith("╯"))
        self.assertEqual(len(self.mod.render_card("T", sections, 30, 3, active=False)), 3)
        info = self.mod.render_card("T", [{"title": "Log", "info": "41-50/50", "rows": [], "height": 0}], 30, 3, active=False)
        self._env(color=True, env={"COLORTERM": "", "TERM": "xterm"})
        focused = self.mod.render_card("T", [{"title": "A", "rows": [], "height": 0},
                                             {"title": "Log", "rows": [], "height": 0, "active": True}], 30, 4, active=False)
        muted, accent = self.mod.theme_sgr("muted"), self.mod.theme_sgr("accent")
        self.assertTrue(focused[2].startswith(muted))
        self.assertEqual(focused[2].count(accent), 0)
        self.assertEqual(self.mod.ANSI_RE.sub("", focused[2]), "├─ Log " + "─" * 22 + "┤")
        self._env(color=False)
        self.assertEqual(info[1], "╭─ Log " + "─" * 11 + " 41-50/50 ─╮")
        self._env(color=False, utf8=False)
        self.assertTrue(self.mod.render_card("T", [], 10, 3, active=False)[1].startswith("+--------+"))

    def test_box_rows_wrap_windowed_rows_in_one_card(self):
        self._env(color=False)
        rows = self.mod.box_rows("To Model · Initial Bundle", ["Session: s1", "y" * 99], 40)
        self.assertEqual(len(rows), 4)
        self.assertEqual(self._widths(rows), {40})
        self.assertTrue(rows[0].startswith("╭─ To Model · Initial Bundle ─"))
        self.assertTrue(rows[1].startswith("│ Session: s1 "))
        self.assertTrue(rows[2].rstrip(" │").endswith("…"))
        self.assertTrue(rows[3].startswith("╰") and rows[3].endswith("╯"))

    def test_top_bar_fits_width_and_drops_trailing_pills(self):
        self._env(color=False)
        badge = self.mod.phase_badge("END STEP", rc=0, duration_s=0.6, running_s=None)
        self.assertEqual(badge, ("● END STEP · ok 600ms", "ok"))
        self.assertEqual(self.mod.phase_badge("END STEP", rc=3, duration_s=None, running_s=None), ("● END STEP · exit 3", "err"))
        self.assertEqual(self.mod.phase_badge("START STEP", rc=None, duration_s=None, running_s=1.2)[0], "● RUNNING 1.2s")
        self.assertEqual(self.mod.phase_badge("START STEP", rc=None, duration_s=None, running_s=None), ("● START STEP", "warn"))
        pills = [("s1", "accent"), ("2", "pill"), ("Title: " + "t" * 80, "pill")]
        lines = self.mod.top_bar_lines(pills, badge, "Context ~1k", 60)
        self.assertEqual(len(lines), 2)
        self.assertEqual(self._widths(lines), {60})
        self.assertTrue(lines[0].startswith("[s1] [2] "))
        self.assertTrue(lines[0].rstrip().endswith("[● END STEP · ok 600ms]"))
        self.assertEqual(lines[0].count("Title"), 0)
        self.assertTrue(lines[1].startswith("Context ~1k"))

    def test_context_meter_text(self):
        self._env(color=False)
        text = self.mod.context_meter_text(used=36_000, limit=120_000, step="2", tok_in=1200, tok_out=4500, steps=2, total_s=3.5)
        self.assertEqual(
            text,
            "Context ▰▰▰▱▱▱▱▱▱▱ ~36.0k / 120.0k (30%)   Step 2: ↓~1.2k tok (in)  ↑~4.5k tok (out)   Steps: 2 · Total: 3.5s",
        )
        self.assertEqual(
            self.mod.context_meter_text(used=900, limit=0, step=None, tok_in=0, tok_out=0, steps=0, total_s=0.0),
            "Context ~900   Steps: 0 · Total: 0ms",
        )

    def test_theme_color_depth_and_sgr_fallbacks(self):
        self._env(color=True, env={"COLORTERM": "truecolor", "TERM": "xterm"})
        self.assertEqual(self.mod.theme_sgr("accent"), "\x1b[38;2;0;215;95m")
        self._env(color=True, env={"COLORTERM": "", "TERM": "xterm-256color"})
        self.assertEqual(self.mod.theme_sgr("accent", bg=True), "\x1b[48;5;42m")
        self.assertEqual(self.mod.theme_row_highlight(), "\x1b[48;5;59m")
        self._env(color=True, env={"COLORTERM": "", "TERM": "xterm"})
        self.assertEqual((self.mod.theme_sgr("err"), self.mod.theme_sgr("err", bg=True)), ("\x1b[31m", "\x1b[41m"))
        self.assertEqual(self.mod.theme_row_highlight(), "\x1b[7m")
        self._env(color=False)
        self.assertEqual((self.mod.theme_sgr("accent"), self.mod.theme_row_highlight()), ("", ""))
        self.assertEqual(self.mod.pill_text("s1"), "[s1]")

    def test_action_pills_wrap_and_footer(self):
        self._env(color=False)
        choices = [("yes", "Execute block"), ("prompt", "Write prompt"), ("prompt_only", "Copy prompt only")]
        self.assertEqual(
            self.mod.action_pill_rows(choices, "yes", 40),
            ["[› Execute block ] [  Write prompt ]", "[  Copy prompt only ]"],
        )
        self.assertEqual(self.mod.action_pill_rows([], None, 40), [])
        self.assertEqual(self.mod.footer_line(["Enter: choose", "", "q: quit"], 30), " Enter: choose · q: quit".ljust(30))

    def test_footer_line_renders_toast_and_modal_channels(self):
        self._env(color=False)
        t_row = self.mod.footer_line(["q: quit"], 60, toast=("✓ Copied", "ok"))
        self.assertIn("q: quit", t_row)
        self.assertIn("✓ Copied", t_row)
        m_row = self.mod.footer_line(["q: quit"], 60, modal=("Leave fullscreen TUI?", "warn"))
        self.assertIn("Leave fullscreen TUI?", m_row)
        self.assertIn("[ Yes (y/Enter) ]", m_row)
        self.assertNotIn("q: quit", m_row)

    def test_running_phase_badge_names_step_and_operation(self):
        text, tone = self.mod.phase_badge(
            "START STEP", rc=None, duration_s=None, running_s=2.0,
            running_detail="[1/3] [exec] say hi", running_label="s1/2",
        )
        self.assertEqual(tone, "info")
        self.assertEqual(text.count("RUNNING s1/2 · "), 1)
        self.assertTrue(text.endswith(" · [1/3] [exec] say hi"))
        bare, _ = self.mod.phase_badge("START STEP", rc=None, duration_s=None, running_s=2.0)
        self.assertEqual(bare.count(" · "), 0)

    def test_render_card_paints_outer_frame_and_accents_active_divider(self):
        self._env(color=True, env={"COLORTERM": "", "TERM": "xterm"})
        muted, accent = self.mod.theme_sgr("muted"), self.mod.theme_sgr("accent")
        accent_bg = self.mod.theme_sgr("accent", bg=True)
        sections = [
            {"title": "Result", "rows": ["x"], "height": 1},
            {"title": "Log", "rows": [], "height": 0, "active": True},
            {"title": "Actions", "rows": [], "height": 0, "active": False},
        ]
        card = self.mod.render_card("T", sections, 30, 6, active=True)
        top, active_div, inactive_div, bottom = card[1], card[3], card[4], card[-1]
        self.assertTrue(top.startswith(accent))
        self.assertIn(muted + "Result", top)
        self.assertIn(accent_bg, active_div)
        self.assertNotIn(muted, active_div)
        self.assertTrue(inactive_div.startswith(accent + "├"))
        self.assertIn(muted + "─ ", inactive_div)
        self.assertTrue(self.mod.ANSI_RE.sub("", active_div).endswith("┤"))
        self.assertTrue(card[2].startswith(accent))
        self.assertTrue(bottom.startswith(accent))
        self.assertEqual(self._widths(card), {30})

    def test_allocate_section_rows_collapses_empty_panels_to_headers(self):
        alloc = self.mod.allocate_section_rows
        specs = [("Script", 0, 0), ("Log", 0, 0), ("Reasoning", None, 1), ("Actions", 2, 2)]
        self.assertEqual(alloc(10, specs), {"Script": 0, "Log": 0, "Reasoning": 8, "Actions": 2})
        self._env(color=False)
        card = self.mod.render_card("T", [{"title": "Script", "rows": ["hidden"], "height": 0},
                                          {"title": "Reasoning", "rows": ["r"], "height": 1}], 30, 5, active=True)
        self.assertTrue(card[1].startswith("╭─ Script ─"))
        self.assertTrue(card[2].startswith("├─ Reasoning ─"))

    def test_ribbon_geometry_counts_widths_and_window(self):
        count, widths = self.mod.ribbon_visible_count, self.mod.ribbon_card_widths
        self.assertEqual([count(c, 80) for c in (10, 80, 160, 161, 243)], [1, 1, 1, 2, 3])
        self.assertEqual(count(100, 40), 2)
        self.assertEqual(widths(161, 2), [80, 80])
        self.assertEqual(widths(100, 3), [33, 33, 32])
        self.assertEqual(widths(2, 3), [1, 1, 1])
        clamp = self.mod.ribbon_clamp
        self.assertEqual(clamp(6, 3, 3, 2), (3, 2))
        self.assertEqual(clamp(6, 1, 3, 2), (5, 0))
        self.assertEqual(clamp(6, 3, 5, 0), (3, 2))
        self.assertEqual(clamp(2, 3, 0, 1), (0, 1))
        self.assertEqual(clamp(0, 3, 4, 2), (0, 0))
        shift = self.mod.ribbon_shift
        self.assertEqual(shift(6, 3, 2, 1, 1), (3, 1))
        self.assertEqual(shift(6, 3, 3, 1, 1), (3, 1))
        self.assertEqual(shift(6, 3, 0, 0, -1), (0, 0))
        self.assertEqual(shift(6, 3, 1, 2, 6), (3, 2))
        self.assertEqual(shift(6, 3, 3, 2, -6), (0, 2))
        self.assertEqual(self.mod.join_card_row([["a", "b"], ["c", "d"], ["e", "f"]]), ["a c e", "b d f"])
        self.assertEqual(self.mod.ribbon_card_title(1, "0"), "[1] Step 0")
        self.assertEqual(
            self.mod.ribbon_card_title(3, "2", "Output", "1.2 KB · ~300 tok", "LATEST"),
            "[3] Step 2: Output [LATEST] · 1.2 KB · ~300 tok",
        )

    def test_session_panel_fits_one_row_or_wraps_to_two(self):
        self._env(color=False)
        usage = self.mod.context_usage_text
        self.assertEqual(usage(36_000, 120_000), "context: ~36.0k / 120.0k (30%)")
        self.assertEqual(usage(900, 0), "context: ~900")
        ident = ["s1", "/w", "Role: work"]
        tele = ["✓ DONE", "sandbox:off", usage(36_000, 120_000)]
        wide = self.mod.session_panel_lines(ident, tele, 120)
        self.assertEqual(len(wide), 1)
        self.assertEqual(self._widths(wide), {120})
        self.assertTrue(wide[0].startswith("s1   /w   Role: work "))
        self.assertTrue(wide[0].endswith("(30%)"))
        narrow = self.mod.session_panel_lines(ident, tele, 60)
        self.assertEqual(len(narrow), 2)
        self.assertEqual(self._widths(narrow), {60})
        self.assertTrue(narrow[0].startswith("s1   /w"))
        self.assertTrue(narrow[1].endswith("(30%)"))
        self.assertEqual(len(self.mod.session_panel_lines(ident, [], 10)), 1)
        self.assertEqual("".join(wide + narrow).count("▰"), 0)


if __name__ == "__main__":
    unittest.main()
