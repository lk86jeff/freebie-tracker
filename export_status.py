"""Publish a count-only collector snapshot; standard library, no network."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile


def export(source: Path, output: Path, *, group_readable=False):
    if source.resolve() == output.resolve() or (output.exists() and source.samefile(output)):
        raise ValueError("use a separate output file")
    with source.open(encoding="utf-8") as f:
        diff = json.load(f)
    fields = ("new", "changed", "removed", "errors")
    if not isinstance(diff, dict) or any(not isinstance(diff.get(k), list) for k in fields):
        raise ValueError("invalid tracker diff")
    counts = {k: len(diff[k]) for k in fields}
    payload = {"generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
               "status": "partial" if counts["errors"] else "ok", "counts": counts}
    tmp = None
    try:
        with NamedTemporaryFile("w", encoding="utf-8", dir=output.parent, delete=False) as f:
            tmp = f.name
            if group_readable:
                os.fchmod(f.fileno(), 0o640)
            json.dump(payload, f)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, output)
    finally:
        if tmp is not None and os.path.exists(tmp):
            os.unlink(tmp)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--diff", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--group-readable", action="store_true", help="allow the output file’s dedicated group to read")
    args = p.parse_args()
    try:
        export(args.diff, args.output, group_readable=args.group_readable)
    except (OSError, ValueError):
        p.exit(1, "Export failed; check input schema and file permissions.\n")
