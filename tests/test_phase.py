#!/usr/bin/env python3
"""Tests for the phase channel (src/phase.py)."""

from __future__ import annotations

import json
import os
import unittest

from helpers import RunBlockTestCase


class PhaseChannelTests(RunBlockTestCase):
    def test_events_are_ndjson_transitions_with_card_only_for_waiting(self):
        r, w = self._phase_pipe()
        self.mod.phase_init()
        self.assertNotIn("RUN_BLOCK_PHASE_FD", os.environ)
        self.assertFalse(os.get_inheritable(w))
        self.mod.phase_bind("s1/2")
        for emit in (lambda: self.mod.phase_waiting("start"), lambda: self.mod.phase_waiting("start"),
                     self.mod.phase_running, lambda: self.mod.phase_waiting("end")):
            emit()
        self.mod.phase_done()
        os.close(w)
        self._phase_fds.discard(w)
        with os.fdopen(r, "rb") as fh:
            lines = fh.read().decode("utf-8").splitlines()
        self._phase_fds.discard(r)
        self.assertEqual([json.loads(line) for line in lines], [
            {"schema": 1, "event": "phase", "phase": "waiting", "card": "start", "ref": "s1/2"},
            {"schema": 1, "event": "phase", "phase": "running", "ref": "s1/2"},
            {"schema": 1, "event": "phase", "phase": "waiting", "card": "end", "ref": "s1/2"},
            {"schema": 1, "event": "phase", "phase": "done", "ref": "s1/2"},
        ])

    def test_nothing_is_emitted_before_a_ref_is_bound(self):
        finish = self._phase_open()
        self.mod.phase_waiting("end")
        self.mod.phase_running()
        self.assertEqual(finish(), [])

    def test_unusable_descriptor_values_disable_the_channel(self):
        r, w = os.pipe()
        os.close(r)
        os.close(w)
        for raw in ("", "abc", "-1", "0", "2", str(w)):
            with self.subTest(raw=raw):
                os.environ["RUN_BLOCK_PHASE_FD"] = raw
                self.mod.phase_init()
                self.assertNotIn("RUN_BLOCK_PHASE_FD", os.environ)
                self.assertIsNone(self.mod._PHASE_STATE["fd"])
                self.mod.phase_bind("s1/1")
                self.mod.phase_running()
                self.mod.phase_done()

    def test_broken_reader_disables_the_channel_silently(self):
        r, _w = self._phase_pipe()
        self.mod.phase_init()
        os.close(r)
        self._phase_fds.discard(r)
        self.mod.phase_bind("s1/1")
        self.mod.phase_running()
        self.assertIsNone(self.mod._PHASE_STATE["fd"])
        self.mod.phase_waiting("end")
        self.mod.phase_done()

    def test_unknown_card_is_rejected(self):
        with self.assertRaises(ValueError):
            self.mod.phase_waiting("modal")


if __name__ == "__main__":
    unittest.main()
