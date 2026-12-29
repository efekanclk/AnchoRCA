#!/usr/bin/env bash
# One CPU fault experiment under the baseline load.
#
# Timeline: 3 min normal load, 2 min CPU fault, 2 min recovery (7 min total).
# Locust stats (with per-second history) and the metrics, traces and logs of
# the run go to data/experiments/<run id>/.
#
# Usage (from the repo root):
#   experiments/run_cpu_fault.sh [service] [cpus] [users]
#   experiments/run_cpu_fault.sh text-service 0.2 50

set -euo pipefail

SERVICE="${1:-text-service}"
CPUS="${2:-0.2}"
USERS="${3:-50}"
WARMUP=180
FAULT=120
RECOVERY=120
TOTAL=$((WARMUP + FAULT + RECOVERY))

RUN_ID="cpu_${SERVICE}_$(date +%Y%m%d_%H%M%S)"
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
faults/cpu.sh "$SERVICE" "$CPUS" "$FAULT" | tee "${OUT}/fault.log"

wait "$LOCUST_PID"
tail -n 1 data/faults/injections.csv > "${OUT}/injection.csv"

# Wait for the last scrape and span flush, then save the telemetry of the run.
sleep 15
python3 -m anchorca.collect.export --start "$START_EPOCH" --end "$(date +%s)" --out "${OUT}/telemetry"
echo "Done. Results in ${OUT}"
