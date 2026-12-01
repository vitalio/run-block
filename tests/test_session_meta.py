#!/usr/bin/env python3
"""Session and step meta.json persistence: creation and execution timestamps."""

import json
import unittest

try:
    from tests.helpers import RunBlockTestCase
except ImportError:
    from helpers import RunBlockTestCase  # type: ignore[no-redef]

ISO_UTC = r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$"


class TestSessionMetaTimestamps(RunBlockTestCase):
    def test_session_created_at_is_set_once_and_preserved(self):
        sdir = self.tmp / "s1"
        sdir.mkdir()
        self.mod.write_session_meta(sdir, [("Session", "s1")])
        self.assertRegex(str(self.mod.read_session_meta(sdir).get("created_at")), ISO_UTC)
        meta_file = sdir / "meta.json"
        data = json.loads(meta_file.read_text(encoding="utf-8"))
        data["created_at"] = "2026-01-02T03:04:05Z"
        meta_file.write_text(json.dumps(data), encoding="utf-8")
        self.mod.write_session_meta(sdir, [("Session", "s1"), ("Next-Block", "s1/1")])
        self.assertEqual(self.mod.read_session_meta(sdir).get("created_at"), "2026-01-02T03:04:05Z")

    def test_legacy_session_meta_is_not_backfilled(self):
        sdir = self.tmp / "s2"
        sdir.mkdir()
        (sdir / "meta.json").write_text(json.dumps({"headers": [["Session", "s2"]]}), encoding="utf-8")
        self.mod.write_session_meta(sdir, [("Session", "s2")])
        self.assertNotIn("created_at", self.mod.read_session_meta(sdir))

    def test_step_meta_records_started_and_completed_at(self):
        step_dir = self.tmp / "s3" / "1"
        step_dir.mkdir(parents=True)
        self.mod.write_step_meta(step_dir, duration_ms=5000, exit_code=0)
        meta = self.mod.read_step_meta(step_dir)
        self.assertRegex(str(meta.get("started_at")), ISO_UTC)
        self.assertRegex(str(meta.get("completed_at")), ISO_UTC)
        self.assertLess(meta["started_at"], meta["completed_at"])


if __name__ == "__main__":
    unittest.main()
