# AnchoRCA

A Lightweight, Multi-Source Telemetry Pipeline for LLM-Assisted Root Cause Analysis in Microservice Systems.

Graduation project, Software Engineering, Ankara University.
Advisor: Dr. Ümit Demirbaga

## Overview

![AnchoRCA architecture](docs/figures/anchorca_architecture.png)

AnchoRCA collects metrics, logs and traces from a microservice system and runs a four-stage pipeline:

1. **Detection:** per-deployment anomaly detection with a persistence filter
2. **Propagation:** call-graph based propagation analysis (PAR) to rank candidate root-cause services
3. **Evidence:** a compact evidence pack built from metrics, log templates, traces and deploy changes
4. **Reasoning:** a single structured LLM call that names the root cause and its type

Evaluation targets DeathStarBench (Social Network) and TrainTicket with injected faults.

## Telemetry

| Signal  | Collection                                   | Storage    |
|---------|----------------------------------------------|------------|
| Metrics | cAdvisor (container CPU, memory, network)    | Prometheus |
| Logs    | Docker fluentd log driver → Fluent Bit       | Loki       |
| Traces  | DeathStarBench's built-in Jaeger client      | Jaeger     |

DeathStarBench services are instrumented with the Jaeger client and send spans over UDP to the Jaeger agent, so no OpenTelemetry Collector is used for this system. Jaeger ships with the DeathStarBench deployment and is pinned to `1.57` in `deploy/dsb-overrides.yml`, since newer all-in-one images no longer include the UDP agent.

## Layout

```
deploy/       observability stack (Prometheus, cAdvisor, Loki, Fluent Bit) and DeathStarBench overrides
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

### Running DeathStarBench with the observability stack

DeathStarBench is cloned next to this repository (not inside it) and used unmodified at commit `6ecb097`. All changes to it live in `deploy/dsb-overrides.yml`.

```bash
# 1. Observability stack
cd AnchoRCA/deploy/observability
docker compose up -d

# 2. DeathStarBench Social Network with overrides
cd ../../../DeathStarBench/socialNetwork
export COMPOSE_FILE=docker-compose.yml:../../AnchoRCA/deploy/dsb-overrides.yml
docker compose up -d
python3 scripts/init_social_graph.py --graph=socfb-Reed98
```

| Service    | URL                    |
|------------|------------------------|
| Social Network | http://localhost:8080  |
| Jaeger     | http://localhost:16686 |
| Prometheus | http://localhost:9090  |
| cAdvisor   | http://localhost:8082  |
| Loki       | http://localhost:3100  |

`media-frontend` is disabled in the overrides because its image (OpenResty 1.13.6.1, LuaJIT without GC64) crashes under Apple Silicon/Rosetta. No other service depends on it and it is not part of the traced request paths.

## Status

Work in progress.

- [x] DeathStarBench Social Network running with traces in Jaeger
- [x] Metrics (Prometheus + cAdvisor) and logs (Fluent Bit + Loki)
- [ ] Grafana dashboards
- [ ] Load generation (Locust)
- [ ] Fault injection
- [ ] Stage 1: anomaly detection with persistence filter
- [ ] Stages 2–4: propagation ranking, evidence pack, LLM reasoning
- [ ] TrainTicket
