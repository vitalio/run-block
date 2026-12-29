#!/usr/bin/env python3
"""Tests for operator truncation of step output handed to the model (src/step_truncate.py)."""

from __future__ import annotations

import json
import unittest

from helpers import RunBlockTestCase


def _lines(count: int) -> bytes:
    return "".join(f"line {i:04d} café 日本語\n" for i in range(count)).encode("utf-8")


class StepTruncateTests(RunBlockTestCase):
    def _step(self, data: bytes, outcome: str = "ok", exit_code: int = 0):
        step_dir = self.tmp / "s1" / "1"
        step_dir.mkdir(parents=True)
        out = step_dir / "out"
        out.write_bytes(data)
        self.mod.write_step_meta(step_dir, duration_ms=5, exit_code=exit_code, outcome=outcome)
        return step_dir, out

    def test_split_head_tail_fits_or_rejects_bad_budget(self):
        data = _lines(3)
        self.assertIsNone(self.mod.split_head_tail(data, len(data)))
        self.assertIsNone(self.mod.split_head_tail(b"", 1))
        for bad in (0, -1):
            with self.subTest(budget=bad), self.assertRaises(ValueError):
                self.mod.split_head_tail(data, bad)

    def test_split_head_tail_cuts_on_line_boundaries_within_half_budgets(self):
        data = _lines(200)
        for budget in (1, 7, 64, 333, 1000, len(data) - 1):
            with self.subTest(budget=budget):
                head, tail = self.mod.split_head_tail(data, budget)
                self.assertLessEqual(len(head), budget // 2)
                self.assertLessEqual(len(tail), budget - budget // 2)
                self.assertTrue(data.startswith(head))
                self.assertTrue(data.endswith(tail))
                self.assertTrue(head == b"" or head.endswith(b"\n"))
                tail_at = len(data) - len(tail)
                self.assertTrue(tail_at == len(data) or data[tail_at - 1:tail_at] == b"\n")
                head.decode("utf-8")
                tail.decode("utf-8")

    def test_split_head_tail_drops_lines_longer_than_half_budget(self):
        self.assertEqual(self.mod.split_head_tail("日本語".encode("utf-8") * 50, 40), (b"", b""))
        data = b"short\n" + b"x" * 100 + b"\nend"
        self.assertEqual(self.mod.split_head_tail(data, 16), (b"short\n", b"end"))

    def test_marker_states_intentional_truncation_and_sizes(self):
        marker = self.mod.truncation_marker(5000, 1200).decode("utf-8")
        self.assertEqual(marker.count("\n"), 1)
        self.assertTrue(marker.endswith("\n"))
        self.assertIn("TRUNCATED ON PURPOSE BY THE OPERATOR", marker)
        self.assertIn("kept 1200 of 5000 bytes", marker)
        self.assertIn("omitted 3800 bytes", marker)
        self.assertIn("not a command failure", marker)

    def test_trailer_follows_tail_on_its_own_line(self):
        trailer = self.mod.truncation_trailer(900, 300)
        self.assertEqual(trailer.decode("utf-8").count("\n"), 1)
        self.assertIn(b"OUTPUT ABOVE WAS TRUNCATED ON PURPOSE BY THE OPERATOR", trailer)
        self.assertIn(b"kept 300 of 900 bytes", trailer)
        for tail in (b"[s1/1] END (exit 0)\n", b"last line without newline", b""):
            with self.subTest(tail=tail):
                payload = self.mod.compose_truncated_output(b"first\n", tail, 900)
                kept = 6 + len(tail)
                self.assertTrue(payload.endswith(b"\n" + self.mod.truncation_trailer(900, kept)))
                self.assertEqual(payload.count(self.mod.truncation_marker(900, kept)), 1)

    def test_truncate_step_output_writes_sent_artifact_and_meta(self):
        data = _lines(300)
        for outcome, rc in (("ok", 0), ("failed", 1), ("interrupted", 130)):
            with self.subTest(outcome=outcome):
                step_dir, out = self._step(data, outcome=outcome, exit_code=rc)
                info = self.mod.truncate_step_output(out, out, 600)
                head, tail = self.mod.split_head_tail(data, 600)
                kept = len(head) + len(tail)
                self.assertEqual(out.read_bytes(), data)
                sent = step_dir / self.mod.STEP_SENT_FILE
                self.assertEqual(
                    sent.read_bytes(),
                    head + self.mod.truncation_marker(len(data), kept) + tail
                    + self.mod.truncation_trailer(len(data), kept),
                )
                self.assertEqual(sent.stat().st_mode & 0o777, 0o600)
                meta = json.loads((step_dir / "meta.json").read_text(encoding="utf-8"))
                self.assertIs(meta["truncated"], True)
                self.assertEqual(meta["truncation"], info)
                self.assertEqual(
                    (info["original_bytes"], info["kept_bytes"], info["omitted_bytes"], info["budget_bytes"]),
                    (len(data), kept, len(data) - kept, 600),
                )
                self.assertEqual((meta["outcome"], meta["exit_code"]), (outcome, rc))
                self.assertEqual(self.mod.valid_step_truncation(out, out), info)
                self.assertEqual(self.mod.resolve_clipboard_target(out, data.decode("utf-8")), sent)
                self.assertEqual(self.mod.step_truncation_info(out), info)
                self.mod.clear_step_truncation(step_dir)
                self.assertFalse(sent.exists())
                self.assertNotIn("truncated", self.mod.read_step_meta(step_dir))
                (self.tmp / "s1").rename(self.tmp / f"done_{outcome}")

    def test_budget_covering_output_clears_truncation_and_sends_whole(self):
        data = _lines(50)
        step_dir, out = self._step(data)
        self.assertIsNotNone(self.mod.truncate_step_output(out, out, 100))
        self.assertIsNone(self.mod.truncate_step_output(out, out, len(data)))
        self.assertFalse((step_dir / self.mod.STEP_SENT_FILE).exists())
        meta = self.mod.read_step_meta(step_dir)
        self.assertNotIn("truncated", meta)
        self.assertNotIn("truncation", meta)
        self.assertEqual(self.mod.step_payload(out), data)

    def test_edited_or_rerun_output_ignores_stale_sent_artifact(self):
        data = _lines(80)
        step_dir, out = self._step(data)
        self.mod.truncate_step_output(out, out, 200)
        out.write_bytes(data + b"edited\n")
        self.assertIsNone(self.mod.valid_step_truncation(out, out))
        self.assertEqual(self.mod.resolve_clipboard_target(out, ""), out)
        out.write_bytes(data)
        self.mod.write_step_meta(step_dir, duration_ms=5, exit_code=0)
        self.assertIsNone(self.mod.step_truncation_info(out))
        self.assertEqual(self.mod.step_payload(out), data)

    def test_truncate_requires_step_meta(self):
        out = self.tmp / "s1" / "1" / "out"
        out.parent.mkdir(parents=True)
        out.write_bytes(_lines(40))
        with self.assertRaises(ValueError):
            self.mod.truncate_step_output(out, out, 10)
        self.assertFalse((out.parent / self.mod.STEP_SENT_FILE).exists())
        self.assertFalse(self.mod.patch_step_meta(out.parent, {"truncated": True}))


if __name__ == "__main__":
    unittest.main()
