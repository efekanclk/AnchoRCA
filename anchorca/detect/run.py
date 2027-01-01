"""Run Stage 1 on a recorded experiment and compare it with the injected fault.

Usage (from the repo root):
    python -m anchorca.detect.run data/experiments/<run id>

Reads <run>/telemetry/metrics.csv, spans.csv and <run>/injection.csv.
Writes <run>/detect/scores.csv, incidents.csv and scores.png.
"""

import argparse
import csv
from pathlib import Path

import pandas as pd

from anchorca.detect import detector, persistence
from anchorca.detect.features import build_features


def load_injection(path):
    with open(path) as f:
        row = next(csv.reader(f))
    return {"type": row[0], "service": row[1], "param": row[2],
            "start": int(row[5]), "end": int(row[6])}


def evaluate(incidents, fault, grace=60):
    """Label each incident against the injected fault.

    true_positive: the faulty service, confirmed during the fault (or within
    `grace` seconds after it). symptom: another service during the same
    window, which later stages should trace back to the root cause.
    false_alarm: any incident outside that window.
    """
    rows = []
    for inc in incidents:
        in_window = fault["start"] <= inc.confirmed <= fault["end"] + grace
        if not in_window:
            label = "false_alarm"
        elif inc.service == fault["service"]:
            label = "true_positive"
        else:
            label = "symptom"
        rows.append({
            "incident_id": inc.incident_id,
            "service": inc.service,
            "start": inc.start,
            "confirmed": inc.confirmed,
            "end": inc.end,
            "start_rel_s": inc.start - fault["start"],
            "confirmed_rel_s": inc.confirmed - fault["start"],
            "peak_score": round(inc.peak_score, 3),
            "top_features": ";".join(sorted(inc.features, key=inc.features.get, reverse=True)[:3]),
            "label": label,
        })
    return pd.DataFrame(rows)


def plot(scores, incidents, fault, out, focus, z_regime=5.0):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(9, 3.6))
    ax.axvspan(0, fault["end"] - fault["start"], color="tab:red", alpha=0.08, label="injected fault")
    for service in focus:
        s = scores[service]
        x = s.index - fault["start"]
        ax.plot(x, s["max_z"], label=service, linewidth=1.8 if service == fault["service"] else 1.0)
    for inc in incidents:
        if inc.service in focus:
            end = (inc.end or max(scores[inc.service].index)) - fault["start"]
            is_target = inc.service == fault["service"]
            ax.hlines(60 if is_target else 35, inc.start - fault["start"], end, linewidth=4,
                      color="tab:blue" if is_target else "tab:orange")
    ax.axhline(z_regime, color="black", linestyle="--", linewidth=0.8, label=f"regime threshold (|z| = {z_regime:g})")
    ax.set_yscale("log")
    ax.set_ylim(0.1, 100)
    ax.set_xlabel("seconds from fault start")
    ax.set_ylabel("largest feature deviation |z|")
    ax.set_title("Bars: incidents opened by the persistence filter", fontsize=9, loc="right")
    ax.legend(fontsize=7, loc="upper left", ncol=2)
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(out, dpi=150)


def analyze(run, skip=30, train=150, open_after=3, close_after=3, write=True,
            scenario="iforest_pelt"):
    """Run Stage 1 on one experiment. Returns (fault, incidents table).

    With write=True the scores, incidents and plot are saved under <run>/detect.
    """
    tel = run / "telemetry"
    metrics = pd.read_csv(tel / "metrics.csv")
    spans = pd.read_csv(tel / "spans.csv") if (tel / "spans.csv").exists() else None
    fault = load_injection(run / "injection.csv")

    features = build_features(metrics, spans)
    t0 = metrics["timestamp"].min() + skip
    train_end = t0 + train
    # Score only while load is running: the export window ends a little after
    # Locust stops, and the drop to zero traffic is not part of the experiment.
    # The last 10 s are left out too, since the final step only holds the
    # few requests sent while Locust was shutting down.
    if spans is not None and len(spans):
        load_end = int(spans["start_us"].max() // 1_000_000) - 10
        features = {s: f[f.index <= load_end] for s, f in features.items()}
    scores = detector.score_all(features, t0, train_end, scenario=scenario)

    incidents = []
    for service, s in scores.items():
        found = persistence.track(service, s, open_after, close_after)
        # The baseline window is normal by definition, incidents there are not reported.
        incidents += [i for i in found if i.confirmed >= train_end]
    result = evaluate(incidents, fault)

    if write:
        out = run / "detect"
        out.mkdir(exist_ok=True)
        pd.concat(scores, names=["service", "timestamp"]).to_csv(out / "scores.csv")
        result.to_csv(out / "incidents.csv", index=False)
        flagged = sorted(scores, key=lambda s: scores[s]["anomaly"].sum(), reverse=True)
        focus = [fault["service"]] + [s for s in flagged if s != fault["service"]][:3]
        plot(scores, incidents, fault, out / "scores.png", focus)
    return fault, result


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run", type=Path, help="experiment directory")
    parser.add_argument("--skip", type=int, default=30, help="seconds skipped at run start (warm-up)")
    parser.add_argument("--train", type=int, default=150, help="seconds used as the normal baseline")
    parser.add_argument("--open-after", type=int, default=3, help="consecutive anomalous cycles to open an incident")
    parser.add_argument("--close-after", type=int, default=3, help="consecutive normal cycles to close it")
    parser.add_argument("--scenario", default="iforest_pelt", choices=detector.SCENARIOS)
    args = parser.parse_args()

    fault, result = analyze(args.run, args.skip, args.train, args.open_after, args.close_after,
                            scenario=args.scenario)

    print(f"Fault: {fault['type']} on {fault['service']} ({fault['param']}), "
          f"{fault['end'] - fault['start']} s")
    if result.empty:
        print("No incidents.")
    else:
        cols = ["service", "start_rel_s", "confirmed_rel_s", "peak_score", "top_features", "label"]
        print(result[cols].to_string(index=False))
    counts = result["label"].value_counts() if not result.empty else {}
    hits = result[result["label"] == "true_positive"] if not result.empty else result
    print(f"Detected: {'yes' if len(hits) else 'no'}"
          + (f", delay {hits['confirmed_rel_s'].min()} s" if len(hits) else "")
          + f", symptoms: {counts.get('symptom', 0)}"
          + f", false alarms: {counts.get('false_alarm', 0)}")


if __name__ == "__main__":
    main()
