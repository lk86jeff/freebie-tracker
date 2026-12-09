#!/bin/sh
set -eu
cd /opt/freebie-tracker
python3 tracker.py --sources sources.deployment.json --state-dir /var/lib/freebie-tracker/state
stamp=$(date -u +%Y%m%dT%H%M%SZ)
cp /var/lib/freebie-tracker/state/last-diff.json "/var/lib/freebie-tracker/history/$stamp.json"
# Optional count-only handoff to the dashboard; never block the original pipeline.
if [ -n "${FREEBIE_STATUS_OUTPUT:-}" ]; then
    set --
    if [ "${FREEBIE_STATUS_GROUP_READABLE:-0}" = 1 ]; then
        set -- --group-readable
    fi
    python3 export_status.py --diff "/var/lib/freebie-tracker/history/$stamp.json" \
        --output "$FREEBIE_STATUS_OUTPUT" "$@" ||
        printf '%s\n' 'Freebie status export failed; continuing the original pipeline.' >&2
fi
find /var/lib/freebie-tracker/history -type f -name '*.json' -mtime +30 -delete
PYTHONDONTWRITEBYTECODE=1 python3 ai_filter.py "/var/lib/freebie-tracker/history/$stamp.json" || true
# The 10 highest scoring kept items from the run above go to the private Telegram chat; nothing is sent when there are none.
PYTHONDONTWRITEBYTECODE=1 python3 notify.py "/var/lib/freebie-tracker/history/$stamp.json" || true
# Same diff, same prompt, 1min.AI side; results go to /var/lib/freebie-tracker/ai-1min for comparison.
AI_FILTER_PROVIDER=1min PYTHONDONTWRITEBYTECODE=1 python3 ai_filter.py "/var/lib/freebie-tracker/history/$stamp.json" || true
