"""Centrally controlled schedule gate for the collector.

The tg-group-digest panel writes the control JSON; this collector owns the
state JSON. Keeping the two files separate avoids concurrent writers.
"""
import argparse
import json
import os
import tempfile
import time
from pathlib import Path

MIN_INTERVAL = 30
MAX_INTERVAL = 10080
DEFAULT_STATE = "/var/lib/freebie-tracker/collector-state.json"


def next_run_time(entry, interval):
    base = entry.get("scheduled_from", entry.get("success"))
    due = None if base is None else base + interval * 60
    attempt = entry.get("attempt")
    retry = entry.get("quota_retry_at")
    if retry is None and attempt is not None:
        retry = attempt + min(interval, 60) * 60
    if retry is not None:
        return retry
    return due


def read_json(path):
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def write_json(path, data):
    path = Path(path)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, 0o640)
        os.replace(tmp, path)
        directory = os.open(path.parent, os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        Path(tmp).unlink(missing_ok=True)


def collection_ok(last_run_path):
    summary = read_json(last_run_path)
    sources_ok = summary.get("sources_ok")
    sources_failed = summary.get("sources_failed")
    if type(sources_ok) is not int:
        return False
    return sources_ok > 0 or not sources_failed


def valid_interval(value):
    return type(value) is int and MIN_INTERVAL <= value <= MAX_INTERVAL


def due(control_path, state_path, now=None):
    control = read_json(control_path)
    interval = control.get("interval")
    if control.get("version") != 1 or not valid_interval(interval):
        return False
    next_run = next_run_time(read_json(state_path), interval)
    return next_run is None or next_run <= (time.time() if now is None else now)


def mark_attempt(state_path, now=None):
    state = read_json(state_path)
    state["attempt"] = time.time() if now is None else now
    write_json(state_path, state)


def mark_success(state_path, now=None):
    write_json(state_path, {"success": time.time() if now is None else now})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("check", "mark-attempt", "mark-success", "collection-ok"))
    parser.add_argument("--control", default="/var/lib/freebie-tracker/collector-control.json")
    parser.add_argument("--state", default=DEFAULT_STATE)
    parser.add_argument("--last-run", default="/var/lib/freebie-tracker/state/last-run.json")
    args = parser.parse_args()
    if args.command == "check":
        raise SystemExit(0 if due(args.control, args.state) else 1)
    if args.command == "collection-ok":
        raise SystemExit(0 if collection_ok(args.last_run) else 1)
    if args.command == "mark-attempt":
        mark_attempt(args.state)
    else:
        mark_success(args.state)


if __name__ == "__main__":
    main()
