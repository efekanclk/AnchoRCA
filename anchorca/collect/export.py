"""Export metrics, traces and logs for a time window to CSV files.

Usage (from the repo root):
    python -m anchorca.collect.export --start <unix> --end <unix> --out <dir>
"""

import argparse
import csv
import json
from pathlib import Path

from anchorca.collect import jaeger, loki, prometheus


def write_csv(path, header, rows):
    with open(path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(rows)
    print(f"{path}: {len(rows)} rows")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--start", type=int, required=True, help="window start, unix seconds")
    parser.add_argument("--end", type=int, required=True, help="window end, unix seconds")
    parser.add_argument("--out", type=Path, required=True, help="output directory")
    parser.add_argument("--project", default="socialnetwork", help="compose project name")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    write_csv(
        args.out / "metrics.csv",
        ["timestamp", "service", "metric", "value"],
        prometheus.fetch_metrics(args.start, args.end, args.project),
    )

    traces = jaeger.fetch_traces(args.start, args.end)
    with open(args.out / "traces.json", "w") as f:
        json.dump(traces, f)
    print(f"{args.out / 'traces.json'}: {len(traces)} traces")
    write_csv(
        args.out / "spans.csv",
        ["trace_id", "span_id", "parent_span_id", "service", "operation",
         "start_us", "duration_us", "error"],
        jaeger.flatten_spans(traces),
    )

    write_csv(
        args.out / "logs.csv",
        ["timestamp_ns", "service", "source", "line"],
        loki.fetch_logs(args.start, args.end, args.project),
    )


if __name__ == "__main__":
    main()
