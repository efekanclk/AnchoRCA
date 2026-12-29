#!/usr/bin/env bash
# Repeat the fault experiments until each one has enough finished runs.
#
# Each round runs every fault once, unless that fault already has the target
# number of finished runs. A run counts as finished when its directory holds
# injection.csv and the exported telemetry, so a run cut short (Ctrl+C, the
# Mac going to sleep) is simply run again next time.
#
# Usage (from the repo root):
#   experiments/run_batch.sh [rounds] [target]
#   experiments/run_batch.sh 1 5     # one round now, aiming for 5 runs per fault

set -euo pipefail

ROUNDS="${1:-1}"
TARGET="${2:-5}"
SERVICE="text-service"
USERS=50
PAUSE=60

# Keep the Mac awake for the whole batch.
if [ -z "${CAFFEINATED:-}" ] && command -v caffeinate > /dev/null; then
  CAFFEINATED=1 exec caffeinate -i "$0" "$@"
fi

# fault type and its parameter, one per line
FAULTS="cpu 0.05
mem 500
stop -"

finished() {
  # Number of finished runs of one fault with one parameter.
  local fault="$1" param="$2" count=0 run
  for run in data/experiments/${fault}_${SERVICE}_*; do
    [ -f "$run/injection.csv" ] && [ -f "$run/telemetry/metrics.csv" ] || continue
    grep -q ",${SERVICE},\(cpus=\|mb=\)\?${param}," "$run/injection.csv" && count=$((count + 1))
  done
  echo "$count"
}

for round in $(seq 1 "$ROUNDS"); do
  echo "=== Round ${round}/${ROUNDS}"
  echo "$FAULTS" | while read -r fault param; do
    done_runs=$(finished "$fault" "$param")
    if [ "$done_runs" -ge "$TARGET" ]; then
      echo "--- ${fault}: ${done_runs}/${TARGET} finished, skipped"
      continue
    fi
    echo "--- ${fault}: ${done_runs}/${TARGET} finished, starting run $((done_runs + 1))"
    experiments/run_fault.sh "$fault" "$SERVICE" "$param" "$USERS" < /dev/null
    echo "--- pause ${PAUSE}s"
    sleep "$PAUSE"
  done
done

echo "=== Status"
echo "$FAULTS" | while read -r fault param; do
  echo "${fault}: $(finished "$fault" "$param")/${TARGET}"
done
