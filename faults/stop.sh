#!/usr/bin/env bash
# Service stop fault for a DeathStarBench Social Network service.
#
# Stops the target container for a fixed duration, then starts it again.
# Requests that need the service fail while it is down. The injection is
# appended to data/faults/injections.csv as ground truth.
#
# Usage (from the repo root):
#   faults/stop.sh [service] [unused] [duration_seconds]
#   faults/stop.sh text-service - 120
#
# The second argument is unused. It keeps the same argument order as the
# other fault scripts, so the experiment runner can call them all the same way.

set -euo pipefail

SERVICE="${1:-text-service}"
DURATION="${3:-120}"
PROJECT="${DSB_PROJECT:-socialnetwork}"
LOG="data/faults/injections.csv"

CID=$(docker ps -q \
  --filter "label=com.docker.compose.project=${PROJECT}" \
  --filter "label=com.docker.compose.service=${SERVICE}")
if [ -z "$CID" ]; then
  echo "No running container for service '${SERVICE}' in project '${PROJECT}'" >&2
  exit 1
fi

restore() {
  docker start "$CID" > /dev/null
  echo "Restored ${SERVICE}: $(docker inspect -f '{{.State.Status}}' "$CID")"
}
trap restore EXIT

mkdir -p "$(dirname "$LOG")"
[ -f "$LOG" ] || echo "fault_type,service,param,start_utc,end_utc,start_epoch,end_epoch" > "$LOG"

START_UTC=$(date -u +%Y-%m-%dT%H:%M:%SZ)
START_EPOCH=$(date +%s)
echo "[$START_UTC] Stop fault on ${SERVICE}: ${DURATION}s"

docker stop -t 0 "$CID" > /dev/null

sleep "$DURATION"

END_UTC=$(date -u +%Y-%m-%dT%H:%M:%SZ)
END_EPOCH=$(date +%s)
echo "stop,${SERVICE},-,${START_UTC},${END_UTC},${START_EPOCH},${END_EPOCH}" >> "$LOG"
echo "[$END_UTC] Stop fault ended"
