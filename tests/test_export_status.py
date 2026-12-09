import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from export_status import export


class ExportTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.src = Path(directory.name) / "diff.json"
        self.dest = Path(directory.name) / "status.json"
        self.data = {k: [] for k in ("new", "changed", "removed", "errors")}
        self.dest.write_text("old snapshot")

    def test_whitelist(self):
        self.data["new"] = [{"title": "private", "url": "sensitive"}]
        self.data["extraneous"] = "ignored"
        for errors, status in [([], "ok"), ([{"error": "private"}], "partial")]:
            self.data["errors"] = errors
            self.src.write_text(json.dumps(self.data))
            export(self.src, self.dest)
            result = json.loads(self.dest.read_text())
            self.assertRegex(result.pop("generated_at"), r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
            self.assertEqual(result, {"status": status, "counts": {"new": 1, "changed": 0, "removed": 0, "errors": len(errors)}})

    def test_file_permissions(self):
        self.src.write_text(json.dumps(self.data))
        for group_readable, mode in [(False, 0o600), (True, 0o640), (False, 0o600)]:
            with self.subTest(group_readable=group_readable):
                export(self.src, self.dest, group_readable=group_readable)
                self.assertEqual(self.dest.stat().st_mode & 0o777, mode)

    def test_failure_preserves_previous(self):
        self.src.write_text("{}")
        with self.assertRaises(ValueError):
            export(self.src, self.dest)
        self.assertEqual(self.dest.read_text(), "old snapshot")
        self.src.write_text(json.dumps(self.data))
        with patch("export_status.os.replace", side_effect=OSError), self.assertRaises(OSError):
            export(self.src, self.dest)
        self.assertEqual(self.dest.read_text(), "old snapshot")
        self.assertEqual(set(self.dest.parent.iterdir()), {self.src, self.dest})

    def test_refuses_destroying_input(self):
        self.src.write_text(json.dumps(self.data))
        with self.assertRaises(ValueError):
            export(self.src, self.src)
