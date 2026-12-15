# AnchoRCA

A Lightweight, Multi-Source Telemetry Pipeline for LLM-Assisted Root Cause Analysis in Microservice Systems.

Graduation project, Software Engineering, Ankara University.
Advisor: Dr. Ümit Demirbaga

## Overview

![AnchoRCA architecture](docs/figures/anchorca_architecture.png)

AnchoRCA collects metrics (Prometheus), logs (Fluent Bit + Loki) and traces (OpenTelemetry + Jaeger) from a microservice system and runs a four-stage pipeline:

1. **Detection:** per-deployment anomaly detection with a persistence filter
2. **Propagation:** call-graph based propagation analysis (PAR) to rank candidate root-cause services
3. **Evidence:** a compact evidence pack built from metrics, log templates, traces and deploy changes
4. **Reasoning:** a single structured LLM call that names the root cause and its type

Evaluation targets DeathStarBench (Social Network) and TrainTicket with injected faults.

## Layout

```
deploy/       observability stack (Prometheus, Loki, Fluent Bit, OTel Collector, Jaeger)
load/         load generation scenarios
faults/       fault injection scripts
anchorca/     pipeline package (collect, detect, propagate, evidence, reason)
experiments/  experiment configs and runners
notebooks/    exploration and figures
docs/         design notes and plan
```

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

## Status

Work in progress.
