"""Pull service logs from Loki for a time window."""

import json
import os

import requests

LOKI_URL = os.getenv("LOKI_URL", "http://localhost:3100")


def _message(line):
    """Fluent Bit ships the whole Docker record as JSON. Keep only the log text."""
    try:
        record = json.loads(line)
    except ValueError:
        return line
    if isinstance(record, dict) and "log" in record:
        return str(record["log"]).rstrip("\n")
    return line


def fetch_logs(start, end, project="socialnetwork", limit=5000):
    """Return rows of (timestamp_ns, service, source, line), oldest first."""
    query = f'{{job="docker", project="{project}"}}'
    rows = []
    cursor = int(start * 1e9)
    end_ns = int(end * 1e9)
    while cursor < end_ns:
        resp = requests.get(
            f"{LOKI_URL}/loki/api/v1/query_range",
            params={
                "query": query,
                "start": cursor,
                "end": end_ns,
                "limit": limit,
                "direction": "forward",
            },
            timeout=60,
        )
        resp.raise_for_status()
        batch = []
        for stream in resp.json()["data"]["result"]:
            labels = stream["stream"]
            for ts, line in stream["values"]:
                batch.append((int(ts), labels.get("service", ""), labels.get("source", ""), _message(line)))
        if not batch:
            break
        batch.sort()
        rows.extend(batch)
        if len(batch) < limit:
            break
        cursor = batch[-1][0] + 1
    return rows
