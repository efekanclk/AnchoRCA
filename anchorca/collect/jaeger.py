"""Pull traces from the Jaeger query API and flatten them into spans."""

import os

import requests

JAEGER_URL = os.getenv("JAEGER_URL", "http://localhost:16686")


def fetch_traces(start, end, service="nginx-web-server", chunk=30, limit=1500):
    """Return raw Jaeger traces between start and end (unix seconds).

    The window is split into chunks so that no single request hits the
    query limit. A chunk that returns exactly `limit` traces is reported,
    since some traces in it may have been cut.
    """
    traces = {}
    t = start
    while t < end:
        t_end = min(t + chunk, end)
        resp = requests.get(
            f"{JAEGER_URL}/api/traces",
            params={
                "service": service,
                "start": int(t * 1e6),
                "end": int(t_end * 1e6),
                "limit": limit,
            },
            timeout=60,
        )
        resp.raise_for_status()
        data = resp.json().get("data") or []
        if len(data) >= limit:
            print(f"warning: {len(data)} traces in {t}-{t_end}, limit reached")
        for trace in data:
            traces[trace["traceID"]] = trace
        t = t_end
    return list(traces.values())


def flatten_spans(traces):
    """Return one row per span: ids, parent, service, operation, timing, error."""
    rows = []
    for trace in traces:
        processes = trace.get("processes", {})
        for span in trace.get("spans", []):
            parent = ""
            for ref in span.get("references", []):
                if ref.get("refType") == "CHILD_OF":
                    parent = ref.get("spanID", "")
                    break
            tags = {tag.get("key"): tag.get("value") for tag in span.get("tags", [])}
            rows.append((
                span["traceID"],
                span["spanID"],
                parent,
                processes.get(span.get("processID"), {}).get("serviceName", ""),
                span.get("operationName", ""),
                span.get("startTime", 0),
                span.get("duration", 0),
                int(bool(tags.get("error", False))),
            ))
    return rows
