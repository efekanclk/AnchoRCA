#!/usr/bin/env bash
# Memory fault for a DeathStarBench Social Network service.
#
# Starts a process inside the target container that holds a fixed amount of
# memory for a fixed duration, then releases it. The injection is appended
# to data/faults/injections.csv as ground truth.
#
# Usage (from the repo root):
#   faults/mem.sh [service] [megabytes] [duration_seconds]
#   faults/mem.sh text-service 500 120

set -euo pipefail

SERVICE="${1:-text-service}"
MB="${2:-500}"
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
  docker exec "$CID" sh -c 'kill "$(cat /tmp/memhog.pid)" 2>/dev/null; rm -f /tmp/memhog.pid' || true
  echo "Restored ${SERVICE}: memory hog stopped"
}
trap restore EXIT

mkdir -p "$(dirname "$LOG")"
[ -f "$LOG" ] || echo "fault_type,service,param,start_utc,end_utc,start_epoch,end_epoch" > "$LOG"

START_UTC=$(date -u +%Y-%m-%dT%H:%M:%SZ)
START_EPOCH=$(date +%s)
echo "[$START_UTC] Memory fault on ${SERVICE}: ${MB} MB, ${DURATION}s"

# head writes MB megabytes of zero bytes with no newline in them. tail keeps
# the last lines of its input in memory until the input ends, and with no
# newline the whole stream is one line, so tail holds all of it. The sleep
# keeps the input open, so the memory stays held until the fault ends.
docker exec -d "$CID" sh -c \
  "(head -c ${MB}m /dev/zero; sleep $((DURATION + 5))) | tail > /dev/null & echo \$! > /tmp/memhog.pid; wait"

sleep "$DURATION"

END_UTC=$(date -u +%Y-%m-%dT%H:%M:%SZ)
END_EPOCH=$(date +%s)
echo "mem,${SERVICE},mb=${MB},${START_UTC},${END_UTC},${START_EPOCH},${END_EPOCH}" >> "$LOG"
echo "[$END_UTC] Memory fault ended"
