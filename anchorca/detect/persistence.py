"""Persistence filter and incident lifecycle.

A service opens an incident only after its anomaly flag stays on for
`open_after` consecutive cycles. Shorter spikes are dropped. An open
incident closes after `close_after` consecutive normal cycles. While an
incident is open the service does not open a new one, so later stages run
once per incident.
"""

from dataclasses import dataclass, field


@dataclass
class Incident:
    incident_id: str
    service: str
    start: int
    confirmed: int
    end: int = None
    peak_score: float = 0.0
    features: dict = field(default_factory=dict)


def track(service, scores, open_after=3, close_after=3, prefix="inc"):
    """Run the filter over one service's score table (from detector.score_service)."""
    incidents = []
    current = None
    on_run = 0
    off_run = 0
    run_start = None

    for ts, row in scores.iterrows():
        if row["anomaly"]:
            off_run = 0
            on_run += 1
            if on_run == 1:
                run_start = ts
            if current is None and on_run >= open_after:
                current = Incident(
                    incident_id=f"{prefix}-{service}-{run_start}",
                    service=service,
                    start=int(run_start),
                    confirmed=int(ts),
                )
            if current is not None:
                current.peak_score = max(current.peak_score, float(row["score"]))
                feature = row["top_feature"]
                current.features[feature] = current.features.get(feature, 0) + 1
        else:
            on_run = 0
            if current is not None:
                off_run += 1
                if off_run >= close_after:
                    current.end = int(ts)
                    incidents.append(current)
                    current = None
                    off_run = 0

    if current is not None:
        incidents.append(current)
    return incidents
