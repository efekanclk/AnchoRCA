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


def span_features(spans, step=STEP):
    """Per service and step: median and p95 span duration (ms) and span count."""
    df = spans.copy()
    df["timestamp"] = (df["start_us"] // 1_000_000 // step) * step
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


def build_features(metrics, spans=None, step=STEP):
    """Join metric and span features into one table per service.

    Returns a dict {service: DataFrame indexed by timestamp}. Steps with no
    spans keep NaN latency (carried forward) and a span count of 0.
    """
    table = metric_features(metrics)
    if spans is not None and len(spans):
        spans = spans.assign(service=spans["service"].map(service_alias))
        sf = span_features(spans, step)
        table = table.join(sf, how="left")
    per_service = {}
    for service, frame in table.groupby(level="service"):
        frame = frame.droplevel("service").sort_index()
        if "span_count" in frame:
            if frame["span_count"].notna().sum() == 0:
                frame = frame.drop(columns=[c for c in sf.columns if c in frame])
            else:
                frame["span_count"] = frame["span_count"].fillna(0)
                frame["span_errors"] = frame["span_errors"].fillna(0)
                frame[["span_p50_ms", "span_p95_ms"]] = frame[["span_p50_ms", "span_p95_ms"]].ffill().bfill()
        per_service[service] = frame.ffill().bfill()
    return per_service
