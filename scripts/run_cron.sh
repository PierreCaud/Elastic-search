#!/usr/bin/env bash
# Minimal wrapper to run the simple realtime poller from cron.
# Put NAVITIA_TOKEN, ELASTIC_ENDPOINT and ELASTIC_API_KEY in a .env in the repo root or export them in the cron job.

# load .env if present
if [ -f .env ]; then
  # export variables defined in .env (skip comments)
  export $(grep -v '^\s*#' .env | xargs)
fi

# configurable defaults (override via env in cron or .env)
POLL_LIMIT=${POLL_LIMIT:-10}
PUSH_TO_ES=${PUSH_TO_ES:-1}
STATIONS_FILE=${STATIONS_FILE:-data/all_stations.txt}

cd "$(dirname "$0")/.." || exit 1

echo "[$(date -Iseconds)] running realtime poll (limit=${POLL_LIMIT}, push=${PUSH_TO_ES})" >> logs/realtime_cron.log 2>&1

if [ "${PUSH_TO_ES}" = "1" ] || [ "${PUSH_TO_ES}" = "true" ]; then
  python3 scripts/simple_realtime_poll.py --limit "${POLL_LIMIT}" --push >> logs/realtime_cron.log 2>&1
else
  python3 scripts/simple_realtime_poll.py --limit "${POLL_LIMIT}" >> logs/realtime_cron.log 2>&1
fi

echo "[$(date -Iseconds)] done" >> logs/realtime_cron.log 2>&1
