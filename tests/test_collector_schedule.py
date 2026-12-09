import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from collector_schedule import collection_ok, due, mark_attempt, mark_success, next_run_time


class CollectorScheduleTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.control = root / "collector-control.json"
        self.state = root / "collector-state.json"
        self.control.write_text(json.dumps({"version": 1, "interval": 720}))

    def test_missing_or_invalid_control_is_not_due(self):
        self.control.unlink()
        self.assertFalse(due(self.control, self.state, now=1000))
        self.control.write_text(json.dumps({"version": 1, "interval": 5}))
        self.assertFalse(due(self.control, self.state, now=1000))

    def test_first_run_is_due_and_failure_retries_within_an_hour(self):
        self.assertTrue(due(self.control, self.state, now=1000))
        mark_attempt(self.state, now=1000)
        self.assertFalse(due(self.control, self.state, now=1001))
        self.assertFalse(due(self.control, self.state, now=4599))
        self.assertTrue(due(self.control, self.state, now=4600))

    def test_success_waits_one_interval_and_clears_failure_retry(self):
        mark_attempt(self.state, now=1000)
        mark_success(self.state, now=5000)
        self.assertFalse(due(self.control, self.state, now=5001))
        self.assertFalse(due(self.control, self.state, now=48199))
        self.assertTrue(due(self.control, self.state, now=48200))
        self.assertNotIn("attempt", json.loads(self.state.read_text()))



    def test_total_source_failure_does_not_count_as_collection_success(self):
        last_run = self.state.parent / "last-run.json"
        last_run.write_text(json.dumps({"sources_ok": 0, "sources_failed": ["a", "b"]}))
        self.assertFalse(collection_ok(last_run))
        last_run.write_text(json.dumps({"sources_ok": 1, "sources_failed": ["a", "b"]}))
        self.assertTrue(collection_ok(last_run))
        last_run.write_text(json.dumps({"sources_ok": 0, "sources_failed": []}))
        self.assertTrue(collection_ok(last_run))

    def test_state_file_is_group_readable(self):
        mark_success(self.state, now=5000)
        self.assertEqual(self.state.stat().st_mode & 0o777, 0o640)

    def test_next_run_uses_same_digest_rules(self):
        entry = {"success": 10_000}
        self.assertEqual(next_run_time(entry, 720), 53_200)
        entry = {"success": 0, "attempt": 20_000}
        self.assertEqual(next_run_time(entry, 720), 23_600)

    def test_interval_increase_does_not_postpone_pending_retry(self):
        mark_attempt(self.state, now=20_000)
        self.control.write_text(json.dumps({"version": 1, "interval": 10_080}))
        self.assertTrue(due(self.control, self.state, now=23_600))
        self.assertFalse(due(self.control, self.state, now=23_599))
