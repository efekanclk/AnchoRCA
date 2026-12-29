#!/usr/bin/env bash
# One fault experiment under the baseline load.
#
# Timeline: 3 min normal load, 2 min fault, 2 min recovery (7 min total).
# Locust stats (with per-second history) and the metrics, traces and logs of
# the run go to data/experiments/<run id>/.
#
# Usage (from the repo root):
#   experiments/run_fault.sh <fault> [service] [param] [users]
#   experiments/run_fault.sh cpu  text-service 0.05 50
#   experiments/run_fault.sh mem  text-service 500  50
#   experiments/run_fault.sh stop text-service -    50
#
# <fault> is the name of a script in faults/ (cpu, mem, stop).

set -euo pipefail

FAULT="${1:?fault type required: cpu, mem or stop}"
SERVICE="${2:-text-service}"
PARAM="${3:--}"
USERS="${4:-50}"
WARMUP=180
DURATION=120
RECOVERY=120
TOTAL=$((WARMUP + DURATION + RECOVERY))

SCRIPT="faults/${FAULT}.sh"
if [ ! -x "$SCRIPT" ]; then
  echo "No fault script ${SCRIPT}" >&2
  exit 1
fi

RUN_ID="${FAULT}_${SERVICE}_$(date +%Y%m%d_%H%M%S)"
OUT="data/experiments/${RUN_ID}"
mkdir -p "$OUT"

START_EPOCH=$(date +%s)
echo "Run ${RUN_ID}: ${USERS} users, ${TOTAL}s total"
locust -f load/locustfile.py --host http://localhost:8080 \
  --headless -u "$USERS" -r 10 -t "${TOTAL}s" \
  --csv "${OUT}/locust" --csv-full-history --only-summary \
  > "${OUT}/locust_summary.txt" 2>&1 &
LOCUST_PID=$!

sleep "$WARMUP"
"$SCRIPT" "$SERVICE" "$PARAM" "$DURATION" | tee "${OUT}/fault.log"

# Locust exits with 1 when any request failed, which a stop fault always
# causes. The run is still valid, so its exit code is not treated as an error.
wait "$LOCUST_PID" || true
tail -n 1 data/faults/injections.csv > "${OUT}/injection.csv"

# Wait for the last scrape and span flush, then save the telemetry of the run.
sleep 15
python3 -m anchorca.collect.export --start "$START_EPOCH" --end "$(date +%s)" --out "${OUT}/telemetry"
echo "Done. Results in ${OUT}"
