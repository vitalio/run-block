#!/usr/bin/env python3
"""Offline unit tests for src/ui_ribbon.py: session cards, panel hotkeys, content-fitted rows, and step cards."""

import types
import unittest
import unittest.mock

from helpers import RunBlockTestCase


class TestUiRibbon(RunBlockTestCase):
    def _session(self):
        sdir = self.tmp / "s1"
        (sdir / "1").mkdir(parents=True)
        (sdir / "2").mkdir()
        (sdir / "0").write_text("Session: s1\n", encoding="utf-8")
        (sdir / "1" / "block.sh").write_text("echo hi\n", encoding="utf-8")
        (sdir / "1" / "out").write_text("[s1/1] START\nhi\n[s1/1] END (1ms)\n", encoding="utf-8")
        (sdir / "2" / "block.sh").write_text("echo two\n", encoding="utf-8")
        return sdir

    def test_ribbon_cards_order_steps_and_head(self):
        sdir = self._session()
        cards = self.mod.ribbon_cards
        base = [("s1/0", "bundle"), ("s1/1", "input"), ("s1/1", "output"), ("s1/2", "input")]
        self.assertEqual(cards(sdir, "s1/2", head_output=False), base)
        self.assertEqual(cards(sdir, "s1/2", head_output=True), [*base, ("s1/2", "output")])
        self.assertEqual(cards(sdir, "s1/3", head_output=False), [*base, ("s1/3", "input")])
        self.assertEqual(cards(sdir, "s1/0", head_output=False), base)
        self.assertEqual(cards(None, "s9/1", head_output=True), [("s9/1", "input"), ("s9/1", "output")])

    def test_panel_labels_hotkeys_and_focus_mapping(self):
        self.assertEqual([self.mod.ribbon_panel_label(n) for n in ("Result", "Log", "Bundle")],
                         ["r(esult)", "l(og)", "b(undle)"])
        key = self.mod.ribbon_panel_key
        self.assertEqual((key("input", "r"), key("output", "r"), key("bundle", "b")), ("Reasoning", "Result", "Bundle"))
        self.assertIsNone(key("input", "p"))
        focus = self.mod.ribbon_focus_panel
        self.assertEqual(focus("input", "Script", 0), "Script")
        self.assertEqual(focus("output", "Script", 1), "Result")
        self.assertEqual(focus("output", "Script", 0), "")
        self.assertEqual(focus("input", "Input Log", 0), "Log")
        self.assertEqual(focus("output", "Output Log", 0), "Log")
        self.assertEqual(focus("input", "Prompt", 0), "")

    def test_panel_rows_fit_content_and_collapse_empty(self):
        rows = self.mod.ribbon_panel_rows
        none = frozenset()
        wants = {"Reasoning": 3, "Script": 2, "Log": 10}
        self.assertEqual(rows("input", wants, none, 19), {"Reasoning": 5, "Script": 2, "Log": 12})
        self.assertEqual(rows("input", wants, frozenset({"Reasoning"}), 19),
                         {"Reasoning": 0, "Script": 2, "Log": 17})
        prose = frozenset({"Script", "Log"})
        self.assertEqual(rows("input", {"Reasoning": 3}, prose, 8), {"Reasoning": 8, "Script": 0, "Log": 0})
        thinking = rows("input", {"Reasoning": 3, "Log": 4}, frozenset({"Script"}), 10)
        self.assertEqual((thinking["Script"], thinking["Log"] >= 4), (0, True))
        self.assertEqual(rows("output", {"Result": 1, "Log": 1, "Prompt": 2}, frozenset({"Result", "Log"}), 9),
                         {"Result": 0, "Log": 0, "Prompt": 9})
        self.assertEqual(rows("output", {"Result": 1, "Log": 1, "Prompt": 2}, frozenset({"Result"}), 9)["Result"], 1)
        with self.assertRaises(TypeError):
            rows("input", wants, none, 20, zoom="Script")

    def test_render_step_card_titles_geometry_and_empty_flags(self):
        sdir = self._session()
        out = sdir / "1" / "out"
        with unittest.mock.patch.object(self.mod, "_use_color", return_value=False), \
             unittest.mock.patch.object(self.mod, "_supports_utf8", return_value=True):
            sections = self.mod.build_step_sections(
                kind="END STEP", label="s1/1", cols=46, sdir=sdir, out_path=out, script_path=None,
                rc=0, duration_s=None, op_timings=None, failed_step=None, summary=None, findings=None,
                note="", sandbox_mode=None, extra_lines=None, edited=None,
            )
            by_name = {str(p["name"]): p for p in self.mod.step_panels(sections)}
            state = self.mod.PanelState()
            columns, sel = self.mod.step_table_columns(by_name, state, 46, active_col=None)
            empty = self.mod.step_card_empty("output", by_name, not_run=False)
            hits = self.mod.HitMap()
            card = self.mod.render_step_card("output", "[3] Step 1: Output", by_name, state, columns, sel,
                                             50, 16, active=True, empty=empty, hits=hits, origin=(2, 0))
            result_hit = hits.at(3, 4)
            log_row = next(i for i, ln in enumerate(card) if ln.startswith("├─ l(og)"))
            log_hit = hits.at(2 + log_row, 0)
            no_run = self.mod.step_card_empty("output", by_name, not_run=True)
            in_empty = self.mod.step_card_empty("input", by_name, not_run=False)
        self.assertEqual(empty, frozenset({"Prompt"}))
        self.assertEqual(no_run, frozenset({"Result", "Log", "Prompt"}))
        self.assertEqual(in_empty, frozenset({"Reasoning"}))
        self.assertEqual(len(card), 16)
        self.assertEqual(result_hit[0][:2], ("panel", "Result"))
        self.assertEqual(result_hit[1:], (0, 4))
        self.assertEqual(len(result_hit[0][2]), log_row - 2)
        self.assertEqual(log_hit[0], ("panel", "Log", ()))
        self.assertEqual({self.mod.display_width(ln) for ln in card}, {50})
        self.assertIn("[3] Step 1: Output", card[0])
        self.assertTrue(card[1].startswith("╭─ r(esult) ("))
        joined = "\n".join(card)
        for title in ("├─ l(og) · [Term] Part Raw", "├─ p(rompt)"):
            with self.subTest(title=title):
                self.assertEqual(joined.count(title), 1)
        self.assertNotIn("a(ctions)", joined)
        self.assertTrue(card[-1].startswith("╰") and card[-1].endswith("╯"))
        collapsed = self.mod._card_section(state, "Reasoning", "r(easoning)", ["a", "b"], 0, active=False)
        self.assertEqual((collapsed["info"], collapsed["rows"]), ("", []))

    def test_ribbon_mouse_keys_dispatch_wheel_clicks_and_tabs(self):
        ev = self.mod.MouseEvent
        cards = [("s1/0", "bundle"), ("s1/1", "input"), ("s1/1", "output")]
        rib = self.mod.RibbonState()
        rib.anchor = cards[1]
        state = self.mod.PanelState()
        state.focus, state.subs[self.mod.PARTS_PANEL], state.parts = self.mod.PARTS_PANEL, 0, 3
        hits = self.mod.HitMap()
        hits.add(0, 0, 1, 10, ("tab", 2))
        hits.add(2, 0, 4, 40, ("panel", "Script", (None, 1, 2)))
        hits.add(6, 0, 3, 40, ("panel", "Log", ()))
        clicks = self.mod.ClickTracker()

        def keys(event, now=0.0):
            return self.mod.ribbon_mouse_keys(rib, cards, state, "input", hits, event, clicks, now)

        self.assertEqual(keys(ev("wheel_down", 3, 1, 65)), ["down"])
        self.assertEqual(keys(ev("wheel_up", 7, 1, 64)), [])
        self.assertEqual(state.scroll.get(self.mod.INPUT_LOG), 0)
        self.assertEqual(keys(ev("wheel_down", 7, 1, 65)), [])
        self.assertEqual(state.scroll[self.mod.INPUT_LOG], self.mod.RIBBON_WHEEL_LINES)
        self.assertEqual(keys(ev("press", 4, 2, 0), 1.0), [])
        self.assertEqual(state.cursor, 1)
        self.assertEqual(keys(ev("press", 5, 2, 0), 1.2), [])
        self.assertEqual(state.cursor, 2)
        self.assertEqual(keys(ev("press", 5, 2, 0), 1.3), ["enter"])
        self.assertEqual(keys(ev("press", 7, 2, 0), 2.0), [])
        self.assertEqual(state.focus, self.mod.INPUT_LOG)
        self.assertEqual(keys(ev("wheel_down", 7, 1, 65)), ["down"] * self.mod.RIBBON_WHEEL_LINES)
        self.assertEqual(keys(ev("press", 7, 2, 2), 3.0), [])
        self.assertEqual(keys(ev("press", 20, 2, 0), 4.0), [])
        state.fullscreen = state.focus
        self.assertEqual(keys(ev("press", 0, 3, 0), 5.0), [])
        self.assertEqual((rib.anchor, state.fullscreen), (cards[2], None))
        full = self.mod.HitMap()
        full.add(1, 0, 5, 40, ("full",))
        self.assertEqual(self.mod.ribbon_mouse_keys(rib, cards, state, "input", full, ev("wheel_up", 2, 0, 64), clicks),
                         ["up"] * self.mod.RIBBON_WHEEL_LINES)
        self.assertEqual(self.mod.ribbon_mouse_keys(rib, cards, state, "input", full, ev("press", 2, 0, 0), clicks), [])

    def test_bundle_card_head_panels_and_render(self):
        sdir = self._session()
        view = types.SimpleNamespace(kind="START SESSION", out_path=sdir / "0")
        self.assertEqual(self.mod.ribbon_head_role(view), "bundle")
        with unittest.mock.patch.object(self.mod, "_use_color", return_value=False), \
             unittest.mock.patch.object(self.mod, "_supports_utf8", return_value=True):
            state = self.mod.PanelState()
            by_name = self.mod.bundle_card_panels(sdir, "s1/0", state, 46)
            log = by_name["Bundle Log"]["subs"][0]
            empty = self.mod.step_card_empty("bundle", by_name, not_run=False)
            columns, sel = self.mod.step_table_columns(by_name, state, 46, active_col=None)
            card = self.mod.render_step_card("bundle", "[1] Step 0", by_name, state, columns, sel, 50, 14,
                                             active=True, empty=empty)
            state.log_view["Bundle Log"] = "part_bundle"
            part_log = self.mod.bundle_card_panels(sdir, "s1/0", state, 46)["Bundle Log"]["subs"][0]
        self.assertEqual(sorted(by_name), ["Bundle Log", "Prompt", "Script"])
        self.assertEqual(log["lines"], ["  Session: s1"])
        self.assertTrue(log["title"].startswith("Bundle Log · [Bundle] Part"))
        self.assertIn("Bundle [Part]", part_log["title"])
        self.assertTrue(part_log["title"].endswith(" · #1"))
        self.assertEqual(empty, frozenset({"Prompt"}))
        self.assertEqual(len(card), 14)
        joined = "\n".join(card)
        for title in ("╭─ b(undle)", "├─ l(og) · [Bundle] Part", "├─ p(rompt)"):
            with self.subTest(title=title):
                self.assertEqual(joined.count(title), 1)
        self.assertNotIn("a(ctions)", joined)

    def test_conflicting_candidate_shows_the_existing_output_from_history(self):
        sdir = self._session()
        view = types.SimpleNamespace(kind="START STEP", label="s1/1", resolved_sdir=sdir, sandbox_mode=None)
        rib = self.mod.RibbonState()
        head = {"head": True}
        panels = self.mod.ribbon_card_panels
        self.assertIs(panels(view, rib, "s1/1", "input", 46, head), head)
        hist = panels(view, rib, "s1/1", "output", 46, head)
        self.assertIsNot(hist, head)
        self.assertIn("Script", hist)
        view.kind = "END STEP"
        self.assertIs(panels(view, rib, "s1/1", "output", 46, head), head)

    def test_bundle_prompt_lines_take_the_trailing_root_prompt(self):
        sdir = self._session()
        parts = [{"name": "Rules", "chain": []}, {"name": "Prompt", "chain": []}, {"name": "Prompt", "chain": ["Bundle"]}]
        extract = unittest.mock.Mock(side_effect=lambda plan, text, idx: ({}, f"part {idx}\nask"))
        with unittest.mock.patch.object(self.mod, "load_session_bundle_plan", return_value={"parts": parts}), \
             unittest.mock.patch.object(self.mod, "_collect_hierarchy_rows", return_value=[]), \
             unittest.mock.patch.object(self.mod, "extract_bundle_part", extract):
            self.assertEqual(self.mod.bundle_prompt_lines(sdir, sdir / "0"), ["part 2", "ask"])
            self.assertEqual(self.mod.bundle_prompt_lines(sdir, None), [])
            parts[1]["chain"] = ["Bundle"]
            self.assertEqual(self.mod.bundle_prompt_lines(sdir, sdir / "0"), [])


    def test_session_panel_colons_and_pills(self):
        sdir = self._session()
        self.mod.write_session_meta(sdir, [("Role", "work"), ("Task", "F126"), ("Title", "Ribbon TUI")])
        view = types.SimpleNamespace(
            kind="START STEP", label="s1/2", resolved_sdir=sdir, sandbox_mode="strict",
            out_path=None,
        )
        with unittest.mock.patch.object(self.mod, "_use_color", return_value=False), \
             unittest.mock.patch.object(self.mod, "_supports_utf8", return_value=True):
            ident, tele = self.mod.session_panel_fields(view, edited=True, context="context: ~1k")
            self.assertIn("[Role: work]", ident)
            self.assertIn("[Task: F126]", ident)
            self.assertIn("[Title: Ribbon TUI]", ident)
            self.assertEqual(tele, ["[edited]", "[sandbox:strict]", "[context: ~1k]"])

    def test_card_chain_navigation_goto_targets_and_tabs(self):
        cards = [("s1/0", "bundle"), ("s1/1", "input"), ("s1/1", "output"), ("s1/2", "input"), ("s1/2_1", "input"),
                 ("s1/2_1", "output")]
        goto = self.mod.ribbon_goto_index
        for target, idx in (("0", 0), ("0:bundle", 0), ("1", 1), ("1o", 2), ("1:out", 2), (" 2 ", 3), ("2_1", 4),
                            ("2_1o", 5), ("2_1:in", 4), ("1I", 1)):
            with self.subTest(target=target):
                self.assertEqual(goto(cards, target), idx)
        for bogus in ("", "2o", "0o", "1:bundle", "9", "x", "1oo", "-1", "1_"):
            with self.subTest(bogus=bogus):
                self.assertIsNone(goto(cards, bogus))
        self.assertEqual([text for text, _ in self.mod.ribbon_tabs(cards)],
                         ["0:bundle", "1:in", "1:out", "2:in", "2_1:in", "2_1:out"])
        self.assertEqual([group for _, group in self.mod.ribbon_tabs(cards)], ["0", "1", "1", "2", "2_1", "2_1"])

        rib = self.mod.RibbonState()
        self.assertFalse(hasattr(rib, "window") or hasattr(rib, "slot") or hasattr(rib, "zoom"))
        self.mod.ribbon_focus_card(rib, cards, ("s1/1", "output"))
        nav = self.mod.ribbon_nav
        seen = []
        for key in ("hist_prev", "hist_prev", "hist_prev", "end", "hist_next", "home", "hist_last", "hist_first"):
            self.assertTrue(nav(rib, cards, key))
            seen.append(self.mod.ribbon_sync(rib, cards))
        self.assertEqual(seen, [1, 0, 0, 5, 5, 0, 5, 0])
        self.assertFalse(nav(rib, cards, "tab"))
        self.assertFalse(nav(rib, [], "end"))
        # a vanished anchor falls back to the first card of its step, else to the last card
        rib.anchor = ("s1/2_1", "output")
        self.assertEqual(self.mod.ribbon_sync(rib, cards[:5]), 4)
        rib.anchor = ("s1/9", "input")
        self.assertEqual(self.mod.ribbon_sync(rib, cards), 5)
        self.assertEqual(self.mod.ribbon_sync(rib, []), 0)
        self.assertIsNone(rib.anchor)
        self.mod.ribbon_focus_card(rib, cards, ("s1/7", "input"))
        self.assertEqual(rib.anchor, cards[-1])
        # entering a card focuses its most informative panel
        for label, role, panel in (("s1/0", "bundle", "Bundle"), ("s1/1", "input", "Script"), ("s1/1", "output", "Result")):
            with self.subTest(role=role):
                st = self.mod.ribbon_state_for(self.mod.RibbonState(), label, role)
                self.assertEqual(self.mod.ribbon_focus_panel(role, st.focus, st.subs["Script"]), panel)

    def test_tab_cycles_card_panels(self):
        cycle = self.mod.ribbon_cycle_panel
        for role, forward in (("input", ["Log", "Reasoning", "Script"]), ("output", ["Log", "Prompt", "Result"]),
                              ("bundle", ["Log", "Prompt", "Bundle"])):
            with self.subTest(role=role):
                st = self.mod.PanelState()
                st.subs["Script"] = self.mod.RIBBON_PARTS_COL[role]
                got = []
                for _ in forward:
                    cycle(st, role, 1)
                    got.append(self.mod.ribbon_focus_panel(role, st.focus, st.subs.get("Script", 0)))
                self.assertEqual(got, forward)
                cycle(st, role, -1)
                self.assertEqual(self.mod.ribbon_focus_panel(role, st.focus, st.subs.get("Script", 0)), forward[-2])
        st = self.mod.PanelState()
        st.focus = "Headers"
        cycle(st, "input", -1)
        self.assertEqual(st.focus, "Input Log")

    def test_per_card_focus_isolation(self):
        rib = self.mod.RibbonState()
        in_st = self.mod.ribbon_state_for(rib, "s1/1", "input")
        out_st = self.mod.ribbon_state_for(rib, "s1/1", "output")
        self.assertIsNot(in_st, out_st)
        self.assertIs(in_st.log_view, out_st.log_view)
        in_st.focus = "Reasoning"
        out_st.focus = "Script"
        self.assertEqual((in_st.focus, out_st.focus), ("Reasoning", "Script"))
        self.mod._sync_step_part_logs(rib, "s1/1", "output", part_mode=True)
        self.assertEqual((in_st.log_view["Input Log"], out_st.log_view["Output Log"]), ("part_in", "part_out"))
        self.mod._sync_step_part_logs(rib, "s1/1", "output", part_mode=False)
        self.assertEqual((in_st.log_view["Input Log"], out_st.log_view["Output Log"]), ("input", "output"))

    def test_bundle_panels_cache_key_and_footer_order_hint(self):
        sdir = self.tmp / "s_rib_ord"
        sdir.mkdir(parents=True)
        b0 = sdir / "0"
        nonce = "rib106"
        stdin_text = (
            f"Bundle-Boundary: {nonce}\nRole: work\n\n"
            f'<!-- bundle:{nonce}:part {{"kind":"rule","id":"pkg:r1","chain":["pkg","sub"],"scope":"system"}} -->\n'
            "Rule one\n"
            f"<!-- bundle:{nonce}:end -->\n"
            f'<!-- bundle:{nonce}:part {{"kind":"rule","id":"pkg:r2","chain":["pkg","sub"],"scope":"system"}} -->\n'
            "Rule two\n"
            f"<!-- bundle:{nonce}:end -->\n"
            f'<!-- bundle:{nonce}:part {{"kind":"prompt","name":"Prompt","scope":"user"}} -->\n'
            "===== Prompt =====\nHello\n"
            f"<!-- bundle:{nonce}:end -->\n"
        )
        res = self.mod.format_start_bundle("s_rib_ord", stdin_body=stdin_text, work_dir=self.tmp, sandbox_mode="off")
        b0.write_text(str(res["full"]), encoding="utf-8")
        self.mod.write_session_meta(sdir, list(res["stdin_headers"]), bundle_plan=res["bundle_plan"])

        rib = self.mod.RibbonState()
        st = self.mod.ribbon_state_for(rib, "s_rib_ord/0", "bundle")
        self.assertEqual(st.bundle_mode, "tree")
        view = types.SimpleNamespace(kind="START SESSION", label="s_rib_ord/0", resolved_sdir=sdir)

        tree_panels = self.mod.ribbon_bundle_panels(view, rib, "s_rib_ord/0", 90)
        tree_txt = "\n".join(self.mod.ANSI_RE.sub("", ln) for ln in tree_panels["Script"]["subs"][0]["lines"])
        self.assertEqual(tree_txt.count("[bundle]  pkg (2) · 2 sys / 0 usr"), 1)
        self.assertEqual(tree_txt.count("[system]"), 0)

        st.bundle_mode = "order"
        ord_panels = self.mod.ribbon_bundle_panels(view, rib, "s_rib_ord/0", 90)
        self.assertIsNot(ord_panels, tree_panels)
        ord_txt = "\n".join(self.mod.ANSI_RE.sub("", ln) for ln in ord_panels["Script"]["subs"][0]["lines"])
        self.assertRegex(ord_txt, r"\[system\]\s+system \| 3 parts \| \S+\n")
        self.assertRegex(ord_txt, r"\[session\]\s+Session \| 1 part \| \S+\n")
        self.assertRegex(ord_txt, r"\[user\]\s+user \| 1 part \| \S+(\n|$)")
        self.assertLess(ord_txt.index("system |"), ord_txt.index("Session |"))
        self.assertLess(ord_txt.index("Session |"), ord_txt.index("user |"))
        self.assertNotIn("[bundle]", ord_txt)

        st.log_view[self.mod.BUNDLE_LOG] = [
            m for m in self.mod.LOG_PANELS[self.mod.BUNDLE_LOG] if m in self.mod.PART_LOG_MODES
        ][0]
        st.cursor = 1
        part_panels = self.mod.ribbon_bundle_panels(view, rib, "s_rib_ord/0", 90)
        log_txt = [self.mod.ANSI_RE.sub("", ln) for ln in part_panels[self.mod.BUNDLE_LOG]["subs"][0]["lines"]]
        self.assertRegex(log_txt[0], r"^  scope: system · chain: .+ · lines: \d+\.\.\d+$")
        self.assertEqual(log_txt[1].strip(), "")

        tail_b = self.mod.ribbon_footer_tail(view, st, [], True, role="bundle")
        tail_i = self.mod.ribbon_footer_tail(view, st, [], True, role="input")
        self.assertIn("o(rder): model/tree", tail_b)
        self.assertNotIn("o(rder): model/tree", tail_i)


if __name__ == "__main__":
    unittest.main()
