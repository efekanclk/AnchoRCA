#!/usr/bin/env bash
# CPU fault injection for a DeathStarBench Social Network service.
#
# Limits the target container's CPU and runs a busy loop inside it for a
# fixed duration, then restores the container. Each injection is appended
# to data/faults/injections.csv as ground truth for the experiments.
#
# Usage (from the repo root):
#   faults/cpu.sh [service] [cpus] [duration_seconds]
#   faults/cpu.sh text-service 0.2 120

set -euo pipefail

SERVICE="${1:-text-service}"
CPUS="${2:-0.2}"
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

ORIG_NANO=$(docker inspect -f '{{.HostConfig.NanoCpus}}' "$CID")
# Docker ignores "--cpus 0", so an unlimited container is restored by
# allowing it every CPU the Docker VM has, which is effectively no limit.
if [ "$ORIG_NANO" = "0" ]; then
  ORIG_CPUS=$(docker info --format '{{.NCPU}}')
else
  ORIG_CPUS=$(awk -v n="$ORIG_NANO" 'BEGIN { printf "%.3f", n / 1e9 }')
fi

restore() {
  docker exec "$CID" sh -c 'kill "$(cat /tmp/cpuhog.pid)" 2>/dev/null; rm -f /tmp/cpuhog.pid' || true
  docker update --cpus "$ORIG_CPUS" "$CID" > /dev/null
  echo "Restored ${SERVICE}: cpus=$(docker inspect -f '{{.HostConfig.NanoCpus}}' "$CID" | awk '{ printf "%.3f", $1 / 1e9 }') (expected ${ORIG_CPUS})"
}
trap restore EXIT

mkdir -p "$(dirname "$LOG")"
[ -f "$LOG" ] || echo "fault_type,service,param,start_utc,end_utc,start_epoch,end_epoch" > "$LOG"

START_UTC=$(date -u +%Y-%m-%dT%H:%M:%SZ)
START_EPOCH=$(date +%s)
echo "[$START_UTC] CPU fault on ${SERVICE}: cpus=${CPUS}, ${DURATION}s"

docker update --cpus "$CPUS" "$CID" > /dev/null
docker exec -d "$CID" sh -c 'echo $$ > /tmp/cpuhog.pid; while :; do :; done'

sleep "$DURATION"

END_UTC=$(date -u +%Y-%m-%dT%H:%M:%SZ)
END_EPOCH=$(date +%s)
echo "cpu,${SERVICE},cpus=${CPUS},${START_UTC},${END_UTC},${START_EPOCH},${END_EPOCH}" >> "$LOG"
echo "[$END_UTC] CPU fault ended"
