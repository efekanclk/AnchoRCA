"""Run Stage 1 on every finished experiment and summarise the results.

Usage (from the repo root):
    python3 experiments/summarize.py [--open-after 3]

A run counts as finished when its directory holds injection.csv and the
exported telemetry. Writes data/experiments/summary_runs.csv (one row per
run) and summary.csv (one row per fault), and prints both.
"""

import argparse
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from anchorca.detect.run import analyze  # noqa: E402

ROOT = Path("data/experiments")


def finished_runs():
    for run in sorted(ROOT.iterdir()):
        if (run / "injection.csv").exists() and (run / "telemetry" / "metrics.csv").exists():
            yield run


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--open-after", type=int, default=3)
    args = parser.parse_args()

    rows = []
    for run in finished_runs():
        fault, result = analyze(run, open_after=args.open_after, write=False)
        labels = result["label"] if not result.empty else pd.Series(dtype=str)
        hits = result[labels == "true_positive"] if not result.empty else result
        rows.append({
            "run": run.name,
            "fault": f"{fault['type']} ({fault['param']})",
            "detected": int(len(hits) > 0),
            "delay_s": hits["confirmed_rel_s"].min() if len(hits) else None,
            "symptoms": int((labels == "symptom").sum()),
            "false_alarms": int((labels == "false_alarm").sum()),
        })
    runs = pd.DataFrame(rows)
    runs.to_csv(ROOT / "summary_runs.csv", index=False)

    summary = runs.groupby("fault").agg(
        runs=("run", "count"),
        detection_rate=("detected", "mean"),
        delay_mean_s=("delay_s", "mean"),
        delay_std_s=("delay_s", "std"),
        symptoms_mean=("symptoms", "mean"),
        false_alarms_mean=("false_alarms", "mean"),
    ).round(2)
    summary.to_csv(ROOT / "summary.csv")

    print(runs.to_string(index=False))
    print()
    print(summary.to_string())


if __name__ == "__main__":
    main()
