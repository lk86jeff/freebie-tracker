"""Offline checks of the fork's deployment profile and shell entry point."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class DeploymentTests(unittest.TestCase):
    def test_source_profile(self):
        sources = json.loads((ROOT / "sources.deployment.json").read_text())["sources"]
        ids = {row["id"] for row in sources}
        self.assertEqual(len(ids), len(sources))
        self.assertFalse(ids & {"slickdeals", "ozbargain", "giveawayoftheday"})
        self.assertEqual(sum(row["type"] == "feed" for row in sources), 15)

    def test_wrapper_selects_custom_profile_and_exports_without_blocking(self):
        with tempfile.TemporaryDirectory() as temporary:
            sandbox = Path(temporary)
            app, data = sandbox / "app", sandbox / "data"
            app.mkdir()
            (data / "state").mkdir(parents=True)
            (data / "history").mkdir()
            (data / "state" / "last-diff.json").write_text("{}")
            bindir = sandbox / "bin"
            bindir.mkdir()
            stub = bindir / "python3"
            stub.write_text(
                '#!/bin/sh\nprintf "%s\\n" "$*" >> "$CALLS"\n'
                'if [ "$1" = "export_status.py" ]; then exit "${EXPORT_RC:-0}"; fi\n'
            )
            stub.chmod(0o700)
            calls = sandbox / "calls"
            wrapper = sandbox / "wrapper.sh"
            wrapper.write_text((ROOT / "run-tracker.sh").read_text()
                               .replace("/opt/freebie-tracker", str(app))
                               .replace("/var/lib/freebie-tracker", str(data)))
            shell = shutil.which("sh")
            for enabled, fail in [(False, False), (True, False), (True, True)]:
                with self.subTest(enabled=enabled, export_fails=fail):
                    calls.write_text("")
                    env = {"PATH": f"{bindir}{os.pathsep}{os.defpath}", "CALLS": str(calls)}
                    if enabled:
                        env.update(FREEBIE_STATUS_OUTPUT=str(sandbox / "report.json"),
                                   FREEBIE_STATUS_GROUP_READABLE="1", EXPORT_RC=str(int(fail)))
                    result = subprocess.run([shell, str(wrapper)], env=env, check=True,
                                            capture_output=True, text=True, timeout=10)
                    logged = calls.read_text().splitlines()
                    self.assertEqual([row.split()[0] for row in logged],
                                     ["tracker.py"] + (["export_status.py"] if enabled else []))
                    self.assertIn("--sources sources.deployment.json", logged[0])
                    if enabled:
                        self.assertIn("--group-readable", logged[1])
                    self.assertEqual("status export failed" in result.stderr, fail)

    def test_wrapper_obeys_central_schedule_gate(self):
        with tempfile.TemporaryDirectory() as temporary:
            sandbox = Path(temporary)
            app, data = sandbox / "app", sandbox / "data"
            app.mkdir()
            (data / "state").mkdir(parents=True)
            (data / "history").mkdir()
            (data / "state" / "last-diff.json").write_text("{}")
            bindir = sandbox / "bin"
            bindir.mkdir()
            stub = bindir / "python3"
            stub.write_text(
                '#!/bin/sh\nprintf "%s\n" "$*" >> "$CALLS"\n'
                'if [ "$1" = "collector_schedule.py" ] && [ "$2" = "check" ]; then exit "${SCHEDULE_RC:-0}"; fi\n'
                'if [ "$1" = "collector_schedule.py" ] && [ "$2" = "collection-ok" ]; then exit "${COLLECTION_RC:-0}"; fi\n'
            )
            stub.chmod(0o700)
            calls = sandbox / "calls"
            wrapper = sandbox / "wrapper.sh"
            wrapper.write_text((ROOT / "run-tracker.sh").read_text()
                               .replace("/opt/freebie-tracker", str(app))
                               .replace("/var/lib/freebie-tracker", str(data)))
            shell = shutil.which("sh")
            base_env = {"PATH": f"{bindir}{os.pathsep}{os.defpath}", "CALLS": str(calls),
                        "FREEBIE_SCHEDULE_CONTROL": str(sandbox / "control.json"),
                        "FREEBIE_SCHEDULE_STATE": str(sandbox / "state.json")}
            cases = [
                ({"SCHEDULE_RC": "1"}, ["collector_schedule.py"], False),
                ({"SCHEDULE_RC": "0", "COLLECTION_RC": "0"},
                 ["collector_schedule.py"] * 2 + ["tracker.py"] + ["collector_schedule.py"] * 2, False),
                ({"SCHEDULE_RC": "0", "COLLECTION_RC": "1"},
                 ["collector_schedule.py"] * 2 + ["tracker.py", "collector_schedule.py"], True),
            ]
            for extra_env, expected, warning in cases:
                with self.subTest(extra_env=extra_env):
                    calls.write_text("")
                    result = subprocess.run([shell, str(wrapper)], env={**base_env, **extra_env},
                                            capture_output=True, text=True, timeout=10)
                    self.assertEqual(result.returncode, 0)
                    self.assertEqual([row.split()[0] for row in calls.read_text().splitlines()], expected)
                    self.assertEqual("no successful sources" in result.stderr, warning)
