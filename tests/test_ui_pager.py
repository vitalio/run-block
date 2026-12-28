#!/usr/bin/env python3
"""Offline unit tests for src/ui_pager.py: pager key parsing, scrolling, and frame composition."""

import io
import os
import pty
import signal
import tty
import unittest
import unittest.mock

from helpers import RunBlockTestCase


class TestUiPager(RunBlockTestCase):
    def test_parse_pager_line_maps_words_and_keys(self):
        cases = (
            ("", "back"),
            ("\n", "enter"),
            ("\t\n", "tab"),
            ("tab\n", "tab"),
            ("p\n", "prompt"),
            ("prompt\n", "prompt"),
            ("m\n", "meta"),
            ("meta\n", "meta"),
            ("e\n", "edit"),
            ("E\n", "edit"),
            ("o\n", "output"),
            ("n\n", "next_part"),
            ("N\n", "prev_part"),
            ("/\n", "search"),
            ("search\n", "search"),
            ("left\n", "left"),
            ("right\n", "right"),
            ("\x1b[Z\n", "shift_tab"),
            ("<\n", "back"),
            ("bogus\n", "back"),
        )
        for raw, key in cases:
            with self.subTest(raw=raw):
                self.assertEqual(self.mod._parse_pager_line(raw), key)

    def test_read_pager_key_quit_key_applies_only_to_raw_q_and_ctrl_c(self):
        cases = ((b"q", "quit", "quit"), (b"\x03", "quit", "quit"), (b"i", "quit", "info"), (b"q", "back", "back"))
        for data, quit_key, expected in cases:
            with self.subTest(data=data, quit_key=quit_key):
                master, slave = pty.openpty()
                try:
                    tty.setraw(slave)
                    os.write(master, data)
                    with os.fdopen(os.dup(slave), "r", encoding="utf-8", errors="replace") as tty_r:
                        self.assertEqual(self.mod._read_pager_key(tty_r, quit_key=quit_key), expected)
                finally:
                    os.close(master)
                    os.close(slave)
        self.assertEqual(self.mod._read_pager_key(io.StringIO("q\n"), quit_key="quit"), "back")

    def _pty_reads(self, data: bytes, reads: int, **kw):
        master, slave = pty.openpty()
        try:
            tty.setraw(slave)
            os.write(master, data)
            with os.fdopen(os.dup(slave), "r", encoding="utf-8", errors="replace") as tty_r:
                return [self.mod._read_pager_key(tty_r, **kw) for _ in range(reads)]
        finally:
            os.close(master)
            os.close(slave)

    def test_read_pager_key_decodes_sgr_mouse_reports(self):
        ev = self.mod.MouseEvent
        cases = (
            (b"\x1b[<64;5;3M", True, [ev("wheel_up", 2, 4, 64)]),
            (b"\x1b[<65;1;1M\x1b[<0;9;2M\x1b[<0;9;2mk", True, [ev("wheel_down", 0, 0, 65), ev("press", 1, 8, 0), "up"]),
            (b"\x1b[<65;1;1M\x1b[<64;1;1M\x1b[<0;9;2Mj", False, ["down", "up", "down"]),
            (b"\x1b[<4;2;2M", True, [ev("press", 1, 1, 0)]),
        )
        for data, mouse, expected in cases:
            with self.subTest(data=data, mouse=mouse):
                self.assertEqual(self._pty_reads(data, len(expected), mouse=mouse), expected)

    def test_read_pager_key_drops_partial_and_malformed_mouse_sequences(self):
        cases = (
            (b"\x1b[<0;1Mk", {}, ["up"]),
            (b"\x1b[<" + b"9" * 40 + b"Mk", {}, ["up"]),
            (b"\x1b[<32;3;3Mk", {"mouse": True}, ["up"]),
            (b"\x1b[<66;3;3Mk", {"mouse": True}, ["up"]),
            (b"[<0;3;4Mk", {"mouse": True}, ["up"]),
            (b"[j", {}, ["hist_prev", "down"]),
            (b"\x1b[<0;1", {"timeout": 0.2}, ["tick"]),
        )
        for data, kw, expected in cases:
            with self.subTest(data=data):
                self.assertEqual(self._pty_reads(data, len(expected), **kw), expected)

    def test_read_text_key_never_leaks_mouse_reports_into_text(self):
        data = b"\x1b[<64;1;1M" * 5 + b"[<0;2;2Ma"
        master, slave = pty.openpty()
        try:
            tty.setraw(slave)
            os.write(master, data)
            keys = [self.mod._read_text_key(slave) for _ in range(7)]
        finally:
            os.close(master)
            os.close(slave)
        self.assertEqual(keys, [""] * 6 + ["a"])
        buf = ""
        for key in keys:
            buf = self.mod._apply_query_key(buf, key)[0]
        self.assertEqual(buf, "a")

    def test_parse_sgr_mouse_and_click_tracker(self):
        parse = self.mod.parse_sgr_mouse
        self.assertEqual(parse(b"[<16;4;7m"), self.mod.MouseEvent("release", 6, 3, 0))
        for bad in (b"[<0;0;5M", b"[<35;1;1M", b"[<3;1;1M", b"[<65;1;1m", b"[<0;1M", b"[A", b""):
            with self.subTest(bad=bad):
                self.assertIsNone(parse(bad))
        clicks = self.mod.ClickTracker()
        press = self.mod.MouseEvent("press", 1, 1, 0)
        other = self.mod.MouseEvent("press", 1, 2, 0)
        self.assertEqual(
            [clicks.count(press, 0.0), clicks.count(press, 0.1), clicks.count(press, 0.2),
             clicks.count(press, 1.0), clicks.count(other, 1.1)],
            [1, 2, 1, 1, 1],
        )

    def test_tty_input_pending_checks_queued_bytes(self):
        self.assertFalse(self.mod.tty_input_pending(io.StringIO("x")))
        master, slave = pty.openpty()
        try:
            tty.setraw(slave)
            with os.fdopen(os.dup(slave), "r", encoding="utf-8", errors="replace") as tty_r:
                self.assertFalse(self.mod.tty_input_pending(tty_r))
                os.write(master, b"j")
                self.assertTrue(self.mod.tty_input_pending(tty_r))
                self.assertEqual(self.mod._read_pager_key(tty_r), "down")
        finally:
            os.close(master)
            os.close(slave)

    def test_alt_screen_pointer_mode_and_suspend_restore(self):
        sig = signal.SIGTSTP
        orig = signal.getsignal(sig)
        for mode, on, off in (("on", "\033[?1000h\033[?1006h", "\033[?1006l\033[?1000l"), ("off", "\033[?1007h", "\033[?1007l")):
            with self.subTest(mouse=mode), unittest.mock.patch.dict(os.environ, {"RUN_BLOCK_MOUSE": mode}):
                buf = io.StringIO()
                self.mod.alt_screen_enter(buf)
                handler = signal.getsignal(sig)
                self.assertTrue(callable(handler) and handler is not orig)
                with unittest.mock.patch.object(self.mod.os, "kill") as kill:
                    handler(sig, None)
                kill.assert_called_once_with(os.getpid(), sig)
                self.assertIs(signal.getsignal(sig), handler)
                self.mod.alt_screen_release(buf)
                self.assertEqual(signal.getsignal(sig), orig)
                enter, leave = "\033[?1049h\033[?25l" + on, off + "\033[?25h\033[?1049l"
                self.assertEqual(buf.getvalue(), enter + leave + enter + leave)

    def test_nested_alt_screen_restores_original_suspend_handler(self):
        sig = signal.SIGTSTP
        orig = signal.getsignal(sig)
        buf = io.StringIO()
        self.mod.alt_screen_enter(buf)
        outer = signal.getsignal(sig)
        self.mod.alt_screen_enter(buf)
        inner = signal.getsignal(sig)
        self.assertTrue(callable(inner) and inner is not orig)
        self.assertEqual(self.mod._SCREEN_STATE["prev_tstp"], (sig, orig))
        self.mod.alt_screen_release(buf)
        self.assertIsNot(signal.getsignal(sig), orig)
        self.assertTrue(callable(outer) and outer is not orig)
        self.mod.alt_screen_release(buf)
        self.assertEqual(signal.getsignal(sig), orig)
        self.assertIsNone(self.mod._SCREEN_STATE["prev_tstp"])
        self.assertEqual(self.mod._SCREEN_STATE["depth"], 0)

    def test_unmatched_alt_screen_release_keeps_depth_at_zero(self):
        sig = signal.SIGTSTP
        orig = signal.getsignal(sig)
        self.mod.alt_screen_release(io.StringIO())
        self.assertEqual(self.mod._SCREEN_STATE["depth"], 0)
        self.assertEqual(signal.getsignal(sig), orig)

    def test_read_pager_key_falls_back_to_line_parsing(self):
        self.assertEqual(self.mod._read_pager_key(io.StringIO("j\n")), "down")
        self.assertEqual(self.mod._read_pager_key(io.StringIO("")), "back")

    def test_apply_pager_scroll_bounds(self):
        cases = (
            ("down", 3, 10, 4),
            ("up", 0, 10, 0),
            ("pgdn", 0, 10, 9),
            ("pgdn", 0, 1, 1),
            ("pgup", 5, 10, 0),
            ("half_down", 0, 10, 5),
            ("half_up", 3, 10, 0),
            ("top", 7, 10, 0),
            ("bottom", 0, 10, 10**9),
        )
        for key, top, vp, want in cases:
            with self.subTest(key=key, top=top, vp=vp):
                self.assertEqual(self.mod._apply_pager_scroll(key, top, vp), want)
        self.assertIsNone(self.mod._apply_pager_scroll("edit", 0, 10))

    def test_compose_pager_frame_footer_hint_only_on_overflow(self):
        tail = ["m(eta)", "Esc: back"]
        fit, _, _ = self.mod._compose_pager_frame(["T"], ["a", "b"], 80, 10, 0, tail)
        plain_fit = self.mod.ANSI_RE.sub("", fit)
        self.assertNotIn("Lines ", plain_fit)
        self.assertNotIn("scroll", plain_fit)
        self.assertIn("m(eta) · Esc: back", plain_fit)
        long_items = [f"row{i}" for i in range(40)]
        over, _, _ = self.mod._compose_pager_frame(["T"], long_items, 80, 10, 0, tail)
        plain_over = self.mod.ANSI_RE.sub("", over)
        self.assertIn("Lines 1-8/40", plain_over)
        self.assertIn("PgUp/PgDn: scroll", plain_over)

    def test_compose_pager_frame_clamps_scroll_and_uses_position_label(self):
        items = [f"row{i}" for i in range(40)]
        frame, top, vp = self.mod._compose_pager_frame(
            ["T"], items, 80, 10, 100, ["Esc: back"], position_label="Part 1/3"
        )
        self.assertEqual((top, vp), (32, 8))
        plain = self.mod.ANSI_RE.sub("", frame)
        self.assertEqual(plain.count("Part 1/3"), 1)
        self.assertEqual(plain.count("Lines "), 0)
        self.assertEqual(plain.count("row39"), 1)
        self.assertEqual(plain.count("row31"), 0)

    def test_search_matches_smart_case_and_literal_queries(self):
        items = ["Foo foo", "\x1b[1mfoo\x1b[0m", "bar", "a.b axb"]
        self.assertEqual(self.mod._search_matches(items, "foo"), [(0, 0, 3), (0, 4, 7), (1, 0, 3)])
        self.assertEqual(self.mod._search_matches(items, "Foo"), [(0, 0, 3)])
        self.assertEqual(self.mod._search_matches(items, "a.b"), [(3, 0, 3)])
        self.assertEqual(self.mod._search_matches(items, ""), [])

    def test_resolve_search_jump_cycles_and_scrolls(self):
        matches = [(2, 0, 1), (10, 0, 1), (10, 3, 4), (30, 0, 1)]
        jump = self.mod._resolve_search_jump
        self.assertEqual(jump(matches, None, 1, 5, 8), (1, 5))
        self.assertEqual(jump(matches, 1, 1, 5, 8), (2, 5))
        self.assertEqual(jump(matches, 2, 1, 5, 8), (3, 28))
        self.assertEqual(jump(matches, 3, 1, 28, 8), (0, 0))
        self.assertEqual(jump(matches, 0, -1, 0, 8), (3, 28))
        self.assertEqual(jump(matches, None, -1, 0, 8), (0, 0))
        self.assertEqual(jump(matches, None, 0, 4, 8), (None, 4))
        self.assertEqual(jump([], None, 1, 5, 8), (None, 5))

    def test_highlight_line_spans_restores_active_sgr(self):
        hl = self.mod._highlight_line_spans
        self.assertEqual(
            hl("\x1b[2mfoo NEEDLE bar\x1b[0m", [(4, 10, "\x1b[7m")]),
            "\x1b[2mfoo \x1b[7mNEEDLE\x1b[0m\x1b[2m bar\x1b[0m",
        )
        self.assertEqual(hl("abc", []), "abc")
        self.assertEqual(hl("abc", [(1, 3, "\x1b[7m")]), "a\x1b[7mbc\x1b[0m")

    def test_compose_pager_frame_search_jump_label_and_highlight(self):
        items = [f"row{i}" for i in range(40)]
        items[30] = "a needle here"
        search = self.mod.PagerSearch()
        search.query, search.pending = "needle", 1
        with unittest.mock.patch.object(self.mod, "_use_color", return_value=True):
            frame, top, _ = self.mod._compose_pager_frame(["T"], items, 80, 10, 0, ["Esc: back"], search=search)
            current = self.mod._search_current_style()
        self.assertEqual((search.index, search.pending, top), (0, 0, 28))
        self.assertEqual(frame.count(current + "needle"), 1)
        self.assertEqual(self.mod.ANSI_RE.sub("", frame).count("/needle 1/1 · n/N: match"), 1)

        search.query, search.index, search.pending = "zzz", None, 1
        miss, _, _ = self.mod._compose_pager_frame(["T"], items, 80, 10, 0, ["Esc: back"], search=search)
        self.assertEqual(self.mod.ANSI_RE.sub("", miss).count("/zzz: no matches"), 1)

        idle = self.mod.PagerSearch()
        hint, _, _ = self.mod._compose_pager_frame(["T"], items, 80, 10, 0, ["Esc: back"], search=idle)
        self.assertEqual(self.mod.ANSI_RE.sub("", hint).count("/: search"), 1)
        fit, _, _ = self.mod._compose_pager_frame(["T"], ["a"], 80, 10, 0, ["Esc: back"], search=idle)
        self.assertEqual(self.mod.ANSI_RE.sub("", fit).count("/: search"), 0)

    def test_apply_query_key_edits_buffer(self):
        cases = (
            ("ab", "x", ("abx", None)),
            ("", "é", ("é", None)),
            ("ab", "backspace", ("a", None)),
            ("ab", "kill", ("", None)),
            ("ab", "enter", ("ab", "accept")),
            ("ab", "esc", ("ab", "cancel")),
            ("ab", "\x01", ("ab", None)),
            ("ab", "", ("ab", None)),
        )
        for buf, key, want in cases:
            with self.subTest(key=key):
                self.assertEqual(self.mod._apply_query_key(buf, key), want)

    def test_read_text_key_decodes_utf8_and_controls(self):
        r_fd, w_fd = os.pipe()
        self.addCleanup(os.close, r_fd)
        self.addCleanup(os.close, w_fd)
        cases = (
            (b"\xc3\xa9", "é"),
            (b"\r", "enter"),
            (b"\x7f", "backspace"),
            (b"\x15", "kill"),
            (b"\x1b", "esc"),
            (b"\x1b[A", ""),
            (b"\x01", ""),
            (b"z", "z"),
        )
        for data, want in cases:
            with self.subTest(data=data):
                os.write(w_fd, data)
                self.assertEqual(self.mod._read_text_key(r_fd), want)

    def test_alt_screen_enter_and_release_hold_nothing(self):
        out = io.StringIO()
        self.mod.alt_screen_enter(out)
        self.assertEqual(out.getvalue().count("\033[?1049h"), 1)
        self.mod.tty_write(out, "INLINE\n")
        self.assertTrue(out.getvalue().endswith("INLINE\n"))
        self.mod.alt_screen_release(out)
        self.assertTrue(out.getvalue().endswith("\033[?1049l"))
        self.assertEqual(out.getvalue().count("\033[?1049l"), 1)
        self.assertFalse(hasattr(self.mod, "alt_screen_held"))
        self.assertFalse(hasattr(self.mod, "main_screen_write"))

    def test_prompt_footer_input_line_mode(self):
        with unittest.mock.patch.object(self.mod, "_term_size", return_value=(80, 24)):
            out = io.StringIO()
            self.assertEqual(self.mod._prompt_footer_input(io.StringIO("needle\n"), out), "needle")
            self.assertEqual(out.getvalue().count("\x1b[24;1H\x1b[2K/"), 1)
            self.assertEqual(self.mod._prompt_footer_input(io.StringIO("\n"), io.StringIO(), "old"), "old")
            self.assertIsNone(self.mod._prompt_footer_input(io.StringIO(""), io.StringIO()))

    def test_handle_search_key_consumes_only_search_keys(self):
        search = self.mod.PagerSearch()
        tty = io.StringIO()
        handle = self.mod._handle_search_key
        with unittest.mock.patch.object(self.mod, "_prompt_footer_input", side_effect=["q1", None, ""]):
            self.assertFalse(handle(search, "next_part", tty, tty))
            self.assertFalse(handle(search, "esc", tty, tty))
            self.assertTrue(handle(search, "search", tty, tty))
            self.assertEqual((search.query, search.index, search.pending), ("q1", None, 1))
            search.index, search.pending = 2, 0
            self.assertTrue(handle(search, "search", tty, tty))
            self.assertTrue(handle(search, "search", tty, tty))
            self.assertEqual((search.query, search.index, search.pending), ("q1", 2, 0))
        self.assertTrue(handle(search, "prev_part", tty, tty))
        self.assertEqual(search.pending, -1)
        self.assertTrue(handle(search, "next_part", tty, tty))
        self.assertEqual(search.pending, 1)
        self.assertFalse(handle(search, "down", tty, tty))
        self.assertTrue(handle(search, "esc", tty, tty))
        self.assertEqual((search.query, search.index, search.pending), ("", None, 0))
        self.assertFalse(handle(None, "search", tty, tty))

    def test_escape_sequences_read_one_key_at_a_time(self):
        r_fd, w_fd = os.pipe()
        try:
            os.write(w_fd, b"[A\x1b[BOH[4~x")
            self.assertEqual(self.mod._read_escape_seq(r_fd), b"[A")
            self.assertEqual(os.read(r_fd, 1), b"\x1b")
            self.assertEqual(self.mod._read_escape_seq(r_fd), b"[B")
            self.assertEqual(self.mod._read_escape_seq(r_fd), b"OH")
            self.assertEqual(self.mod._read_escape_seq(r_fd), b"[4~")
            self.assertEqual(self.mod._read_escape_seq(r_fd), b"x")
        finally:
            os.close(r_fd)
            os.close(w_fd)
        keys = self.mod._PAGER_ESC_KEYS
        got = [keys.get(s) for s in (b"[A", b"OB", b"[H", b"[4~", b"[D", b"[C", b"[Z")]
        self.assertEqual(got, ["up", "down", "home", "end", "left", "right", "shift_tab"])
        self.assertFalse(hasattr(self.mod, "_parse_sgr_mouse"))

    def test_line_mode_home_end_goto_and_expand_keys(self):
        parse = self.mod._parse_pager_line
        got = [parse(k) for k in ("home\n", "end\n", "top\n", "left\n", "[\n", "g\n", "f\n", "F\n", "3\n")]
        self.assertEqual(got, ["home", "end", "top", "left", "hist_prev", "goto", "expand", "expand", "back"])
        scroll = self.mod._apply_pager_scroll
        self.assertEqual([scroll(k, 7, 10) for k in ("home", "goto", "top")], [0, 0, 0])
        self.assertEqual(scroll("end", 0, 10), scroll("bottom", 0, 10))


if __name__ == "__main__":
    unittest.main()
