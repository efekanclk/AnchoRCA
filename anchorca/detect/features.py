"""Build per-service feature tables from exported telemetry.

Each service gets one row per scrape step (5 s) with its container metrics
and, when the service appears in traces, the latency and volume of its spans
in that step.
"""

import pandas as pd

STEP = 5


def metric_features(metrics):
    """Wide table indexed by (service, timestamp), one column per metric."""
    wide = metrics.pivot_table(
        index=["service", "timestamp"], columns="metric", values="value", aggfunc="mean"
    )
    wide.columns.name = None
    # A container reports CPU throttling only while it has a CPU limit.
    if "cpu_throttled_seconds" in wide:
        wide["cpu_throttled_seconds"] = wide["cpu_throttled_seconds"].fillna(0.0)
    return wide


def span_features(spans, step=STEP, offset=0):
    """Per service and step: median and p95 span duration (ms) and span count.

    Spans are put into the same 5 s steps as the metrics. Prometheus steps
    start at the export window start, so they sit at `offset` seconds past
    a multiple of the step, and the span steps are shifted to match.
    """
    df = spans.copy()
    seconds = df["start_us"] // 1_000_000
    df["timestamp"] = ((seconds - offset) // step) * step + offset
    df["duration_ms"] = df["duration_us"] / 1000.0
    grouped = df.groupby(["service", "timestamp"])["duration_ms"]
    out = pd.DataFrame({
        "span_p50_ms": grouped.median(),
        "span_p95_ms": grouped.quantile(0.95),
        "span_count": grouped.size(),
    })
    out["span_errors"] = df.groupby(["service", "timestamp"])["error"].sum()
    return out


def service_alias(name):
    """Jaeger names nginx-thrift as nginx-web-server, every other service matches."""
    return {"nginx-web-server": "nginx-thrift"}.get(name, name)


def build_features(metrics, spans=None, step=STEP, min_span_rate=5):
    """Join metric and span features into one table per service.

    Returns a dict {service: DataFrame indexed by timestamp}. Every service
    is placed on the same time grid, so a step where a container reported
    nothing (because it was stopped) is still a row.

    `silent` marks those steps: 1 when the container sent no metrics, or when
    a service that normally handles traffic (median span count of at least
    `min_span_rate` per step) had no spans at all. Filling the gaps with the
    last known values would otherwise make a stopped service look normal.
    """
    grid = pd.Index(sorted(metrics["timestamp"].unique()), name="timestamp")
    table = metric_features(metrics)
    sf = None
    if spans is not None and len(spans):
        spans = spans.assign(service=spans["service"].map(service_alias))
        offset = int(metrics["timestamp"].min()) % step
        sf = span_features(spans, step, offset)
        table = table.join(sf, how="left")
    per_service = {}
    for service, frame in table.groupby(level="service"):
        frame = frame.droplevel("service").sort_index().reindex(grid)
        silent = frame["cpu_usage_cores"].isna()
        if sf is not None:
            if frame["span_count"].notna().sum() == 0:
                frame = frame.drop(columns=[c for c in sf.columns if c in frame])
            else:
                frame["span_count"] = frame["span_count"].fillna(0)
                frame["span_errors"] = frame["span_errors"].fillna(0)
                frame[["span_p50_ms", "span_p95_ms"]] = frame[["span_p50_ms", "span_p95_ms"]].ffill().bfill()
                if frame["span_count"].median() >= min_span_rate:
                    silent |= frame["span_count"] == 0
        frame = frame.ffill().bfill()
        frame["silent"] = silent.astype(float)
        per_service[service] = frame
    return per_service
