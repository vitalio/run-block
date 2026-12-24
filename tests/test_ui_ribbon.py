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
        self.assertEqual([self.mod.ribbon_panel_label(n) for n in ("Result", "Log", "Actions", "Bundle")],
                         ["r(esult)", "l(og)", "a(ctions)", "b(undle)"])
        key = self.mod.ribbon_panel_key
        self.assertEqual((key("input", "r"), key("output", "r"), key("bundle", "b")), ("Reasoning", "Result", "Bundle"))
        self.assertIsNone(key("input", "p"))
        focus = self.mod.ribbon_focus_panel
        self.assertEqual(focus("input", "Script", 0), "Script")
        self.assertEqual(focus("output", "Script", 1), "Result")
        self.assertEqual(focus("output", "Script", 0), "Actions")
        self.assertEqual(focus("input", "Input Log", 0), "Log")
        self.assertEqual(focus("output", "Output Log", 0), "Log")
        self.assertEqual(focus("input", "Prompt", 0), "Actions")

    def test_panel_rows_fit_content_collapse_empty_and_zoom(self):
        rows = self.mod.ribbon_panel_rows
        none = frozenset()
        wants = {"Reasoning": 3, "Script": 2, "Log": 10}
        self.assertEqual(rows("input", wants, none, 1, 20), {"Reasoning": 5, "Script": 2, "Log": 12, "Actions": 1})
        self.assertEqual(rows("input", wants, frozenset({"Reasoning"}), 1, 20),
                         {"Reasoning": 0, "Script": 2, "Log": 17, "Actions": 1})
        prose = frozenset({"Script", "Log"})
        self.assertEqual(rows("input", {"Reasoning": 3}, prose, 2, 10), {"Reasoning": 8, "Script": 0, "Log": 0, "Actions": 2})
        thinking = rows("input", {"Reasoning": 3, "Log": 4}, frozenset({"Script"}), 2, 12)
        self.assertEqual((thinking["Script"], thinking["Log"] >= 4), (0, True))
        self.assertEqual(rows("output", {"Result": 1, "Log": 1, "Prompt": 2}, frozenset({"Result", "Log"}), 3, 12),
                         {"Result": 0, "Log": 0, "Prompt": 9, "Actions": 3})
        self.assertEqual(rows("output", {"Result": 1, "Log": 1, "Prompt": 2}, frozenset({"Result"}), 3, 12)["Result"], 1)
        paired = rows("input", wants, none, 1, 21, zoom="Script")
        self.assertEqual(paired, {"Reasoning": 0, "Script": 10, "Log": 10, "Actions": 1})
        self.assertEqual(rows("input", wants, none, 1, 21, zoom="Log"), paired)
        self.assertEqual(rows("input", wants, none, 1, 21, zoom="Reasoning"),
                         {"Reasoning": 20, "Script": 0, "Log": 0, "Actions": 1})
        self.assertEqual(rows("output", {}, none, 2, 12, zoom="Prompt"), {"Result": 0, "Log": 0, "Prompt": 10, "Actions": 2})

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
            pills = self.mod.action_pill_rows([("copy", "Copy to clipboard")], "copy", 46)
            empty = self.mod.step_card_empty("output", by_name, not_run=False, live=False)
            card = self.mod.render_step_card("output", "[3] Step 1: Output", by_name, state, columns, sel,
                                             pills, [], 50, 16, active=True, empty=empty)
            no_run = self.mod.step_card_empty("output", by_name, not_run=True, live=False)
            live = self.mod.step_card_empty("output", by_name, not_run=True, live=True)
            in_empty = self.mod.step_card_empty("input", by_name, not_run=False, live=False)
        self.assertEqual(empty, frozenset({"Prompt"}))
        self.assertEqual(no_run, frozenset({"Result", "Log", "Prompt"}))
        self.assertEqual(live, frozenset())
        self.assertEqual(in_empty, frozenset({"Reasoning"}))
        self.assertEqual(len(card), 16)
        self.assertEqual({self.mod.display_width(ln) for ln in card}, {50})
        self.assertIn("[3] Step 1: Output", card[0])
        self.assertTrue(card[1].startswith("╭─ r(esult) ("))
        joined = "\n".join(card)
        for title in ("├─ l(og) · [Term] Part Raw", "├─ p(rompt)", "├─ a(ctions)", "› Copy to clipboard"):
            with self.subTest(title=title):
                self.assertEqual(joined.count(title), 1)
        self.assertTrue(card[-1].startswith("╰") and card[-1].endswith("╯"))
        collapsed = self.mod._card_section(state, "Reasoning", "r(easoning)", ["a", "b"], 0, active=False)
        self.assertEqual((collapsed["info"], collapsed["rows"]), ("", []))

    def test_bundle_card_head_panels_and_render(self):
        sdir = self._session()
        view = types.SimpleNamespace(kind="START SESSION", live=None, dialogue="session", out_path=sdir / "0")
        self.assertEqual(self.mod.ribbon_head_role(view), "bundle")
        with unittest.mock.patch.object(self.mod, "_use_color", return_value=False), \
             unittest.mock.patch.object(self.mod, "_supports_utf8", return_value=True):
            state = self.mod.PanelState()
            by_name = self.mod.bundle_card_panels(sdir, "s1/0", state, 46)
            log = by_name["Bundle Log"]["subs"][0]
            empty = self.mod.step_card_empty("bundle", by_name, not_run=False, live=False)
            columns, sel = self.mod.step_table_columns(by_name, state, 46, active_col=None)
            pills = self.mod.action_pill_rows([self.mod._copy_choice(), self.mod.PASTE_CHOICE], "copy", 46)
            card = self.mod.render_step_card("bundle", "[1] Step 0", by_name, state, columns, sel, pills, [], 50, 14,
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
        for title in ("╭─ b(undle)", "├─ l(og) · [Bundle] Part", "├─ p(rompt)", "├─ a(ctions)",
                      "› Copy to clipboard", "Paste from clipboard"):
            with self.subTest(title=title):
                self.assertEqual(joined.count(title), 1)

    def test_conflicting_candidate_shows_the_existing_output_from_history(self):
        sdir = self._session()
        view = types.SimpleNamespace(label="s1/1", conflict={"reason": "exists"}, resolved_sdir=sdir, sandbox_mode=None)
        rib = self.mod.RibbonState()
        head = {"head": True}
        panels = self.mod.ribbon_card_panels
        self.assertIs(panels(view, rib, "s1/1", "input", 46, head), head)
        hist = panels(view, rib, "s1/1", "output", 46, head)
        self.assertIsNot(hist, head)
        self.assertIn("Script", hist)
        view.conflict = None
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


    def test_session_panel_colons_pills_and_workflow_status_badge(self):
        sdir = self._session()
        self.mod.write_session_meta(sdir, [("Role", "work"), ("Task", "F126"), ("Title", "Ribbon TUI")])
        view = types.SimpleNamespace(
            kind="START STEP", label="s1/2", resolved_sdir=sdir, sandbox_mode="strict",
            live=None, dialogue="start", out_path=None, choice="yes",
        )
        with unittest.mock.patch.object(self.mod, "_use_color", return_value=False), \
             unittest.mock.patch.object(self.mod, "_supports_utf8", return_value=True):
            ident, tele = self.mod.session_panel_fields(view, edited=True, context="context: ~1k")
            self.assertIn("[Role: work]", ident)
            self.assertIn("[Task: F126]", ident)
            self.assertIn("[Title: Ribbon TUI]", ident)
            self.assertEqual(tele, ["[edited]", "[sandbox:strict]", "[context: ~1k]"])
            self.assertEqual(self.mod.ribbon_workflow_status(view), ("● AWAITING EXECUTION", "warn"))
            view.dialogue = "end"
            view.choice = "copy"
            self.assertEqual(self.mod.ribbon_workflow_status(view), ("● AWAITING SEND TO MODEL", "info"))
            view.choice = "paste"
            self.assertEqual(self.mod.ribbon_workflow_status(view), ("● AWAITING MODEL REPLY", "info"))
            self.mod.set_session_completed(sdir)
            self.assertEqual(self.mod.ribbon_workflow_status(view), ("✓ DONE", "ok"))

    def test_per_card_focus_isolation_and_noop_zoom_on_actions(self):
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
        view = types.SimpleNamespace(kind="START SESSION", label="s_rib_ord/0", resolved_sdir=sdir, live=None)

        tree_panels = self.mod.ribbon_bundle_panels(view, rib, "s_rib_ord/0", 90)
        tree_txt = "\n".join(self.mod.ANSI_RE.sub("", ln) for ln in tree_panels["Script"]["subs"][0]["lines"])
        self.assertIn("[bundle]  pkg (2)", tree_txt)
        self.assertNotIn("[system]", tree_txt)

        st.bundle_mode = "order"
        ord_panels = self.mod.ribbon_bundle_panels(view, rib, "s_rib_ord/0", 90)
        self.assertIsNot(ord_panels, tree_panels)
        ord_txt = "\n".join(self.mod.ANSI_RE.sub("", ln) for ln in ord_panels["Script"]["subs"][0]["lines"])
        self.assertIn("[system]  3 parts", ord_txt)
        self.assertIn("[user]    2 parts", ord_txt)
        self.assertNotIn("[bundle]", ord_txt)

        tail_b = self.mod.ribbon_footer_tail(view, st, [], [], True, role="bundle")
        tail_i = self.mod.ribbon_footer_tail(view, st, [], [], True, role="input")
        self.assertIn("o(rder): model/tree", tail_b)
        self.assertNotIn("o(rder): model/tree", tail_i)


if __name__ == "__main__":
    unittest.main()
