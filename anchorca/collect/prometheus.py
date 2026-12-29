"""Pull per-service container metrics from Prometheus for a time window."""

import os

import requests

PROMETHEUS_URL = os.getenv("PROMETHEUS_URL", "http://localhost:9090")

# cAdvisor metrics, aggregated per compose service. The `service` and
# `project` labels come from the relabel rules in deploy/observability/prometheus.yml.
QUERIES = {
    "cpu_usage_cores": 'sum by (service) (rate(container_cpu_usage_seconds_total{{project="{project}"}}[30s]))',
    "cpu_throttled_seconds": 'sum by (service) (rate(container_cpu_cfs_throttled_seconds_total{{project="{project}"}}[30s]))',
    "memory_working_set_bytes": 'sum by (service) (container_memory_working_set_bytes{{project="{project}"}})',
    "network_rx_bytes": 'sum by (service) (rate(container_network_receive_bytes_total{{project="{project}"}}[30s]))',
    "network_tx_bytes": 'sum by (service) (rate(container_network_transmit_bytes_total{{project="{project}"}}[30s]))',
}


def query_range(promql, start, end, step=5):
    resp = requests.get(
        f"{PROMETHEUS_URL}/api/v1/query_range",
        params={"query": promql, "start": start, "end": end, "step": step},
        timeout=30,
    )
    resp.raise_for_status()
    body = resp.json()
    if body.get("status") != "success":
        raise RuntimeError(f"Prometheus query failed: {body}")
    return body["data"]["result"]


def fetch_metrics(start, end, project="socialnetwork", step=5):
    """Return rows of (timestamp, service, metric, value) for every query."""
    rows = []
    for metric, template in QUERIES.items():
        for series in query_range(template.format(project=project), start, end, step):
            service = series["metric"].get("service", "")
            if not service:
                continue
            for ts, value in series["values"]:
                rows.append((int(float(ts)), service, metric, float(value)))
    return rows
