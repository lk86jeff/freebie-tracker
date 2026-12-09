#!/bin/sh
set -eu
cd /opt/freebie-tracker
schedule_state=${FREEBIE_SCHEDULE_STATE:-/var/lib/freebie-tracker/collector-state.json}
if [ -n "${FREEBIE_SCHEDULE_CONTROL:-}" ]; then
    if ! python3 collector_schedule.py check --control "$FREEBIE_SCHEDULE_CONTROL" --state "$schedule_state"; then
        exit 0
    fi
    python3 collector_schedule.py mark-attempt --state "$schedule_state"
fi
python3 tracker.py --sources sources.deployment.json --state-dir /var/lib/freebie-tracker/state
stamp=$(date -u +%Y%m%dT%H%M%SZ)
tmp="/var/lib/freebie-tracker/history/$stamp.json.tmp"
cp /var/lib/freebie-tracker/state/last-diff.json "$tmp"
if [ "${FREEBIE_DIFF_GROUP_READABLE:-0}" = 1 ]; then
    chmod 0640 "$tmp"
fi
mv "$tmp" "/var/lib/freebie-tracker/history/$stamp.json"
# Optional count-only handoff to the dashboard; never block the collector.
if [ -n "${FREEBIE_STATUS_OUTPUT:-}" ]; then
    set --
    if [ "${FREEBIE_STATUS_GROUP_READABLE:-0}" = 1 ]; then
        set -- --group-readable
    fi
    python3 export_status.py --diff "/var/lib/freebie-tracker/history/$stamp.json" \
        --output "$FREEBIE_STATUS_OUTPUT" "$@" ||
        printf '%s\n' 'Freebie status export failed; continuing the collector pipeline.' >&2
fi
find /var/lib/freebie-tracker/history -type f -name '*.json' -mtime +30 -delete
if [ -n "${FREEBIE_SCHEDULE_CONTROL:-}" ]; then
    if python3 collector_schedule.py collection-ok --last-run /var/lib/freebie-tracker/state/last-run.json; then
        python3 collector_schedule.py mark-success --state "$schedule_state"
    else
        printf '%s
' 'Freebie collection had no successful sources; keeping the retry schedule.' >&2
    fi
fi
