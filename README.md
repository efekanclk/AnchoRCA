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
load/         Locust load generator (DeathStarBench mixed workload)
faults/       fault injection scripts (cpu, mem, stop)
anchorca/     pipeline package (collect, detect, propagate, evidence, reason)
experiments/  experiment runners and result summaries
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

## Running experiments

All commands run from the repository root with both stacks up. Results go to `data/experiments/<run id>/`, which is not tracked by git.

**Load.** `load/locustfile.py` mirrors the DeathStarBench mixed workload: 60% home timeline reads, 30% user timeline reads, 10% new posts. Each Locust user sends one request per second, so the user count is the request rate. 50 users is the baseline load used in the experiments.

```bash
locust -f load/locustfile.py --host http://localhost:8080 --headless -u 50 -r 10 -t 2m
```

**One fault experiment.** 3 minutes of normal load, 2 minutes of fault, 2 minutes of recovery. The injected fault is logged to `data/faults/injections.csv` as ground truth, and the metrics, traces and logs of the run are exported at the end.

```bash
experiments/run_fault.sh cpu  text-service 0.05   # limit the service to 0.05 CPU and keep it busy
experiments/run_fault.sh mem  text-service 500    # hold 500 MB of memory inside the service
experiments/run_fault.sh stop text-service -      # stop the service
```

**Repeated experiments.** Runs each fault until it has the target number of finished runs. An interrupted run is not counted and runs again next time.

```bash
experiments/run_batch.sh 1 5    # one round now, aiming for 5 runs per fault
```

**Stage 1 on one run, and on all runs.** `run.py` prints the incidents of one run and saves a plot under `<run>/detect/`. `summarize.py` compares the detection scenarios over every finished run (detection rate, delay, symptoms, false alarms, analysis time).

```bash
python3 -m anchorca.detect.run data/experiments/<run id> --scenario iforest_pelt
python3 experiments/summarize.py --scenario all
```

Scenarios: `ae` (autoencoder), `iforest_pelt` (default), `lof_pelt`, `gated` (PELT trigger, confirmed by Isolation Forest or LOF).

## Status

Work in progress.

- [x] DeathStarBench Social Network running with traces in Jaeger
- [x] Metrics (Prometheus + cAdvisor) and logs (Fluent Bit + Loki)
- [ ] Grafana dashboards
- [x] Load generation (Locust)
- [x] Fault injection: CPU, memory, service stop
- [x] Telemetry export per experiment
- [x] Stage 1: anomaly detection with persistence filter, four scenarios compared
- [ ] Stage 1: pod-level deviation check (needs load balancing across replicas, planned for the Kubernetes setup)
- [ ] Stages 2–4: propagation ranking, evidence pack, LLM reasoning
- [ ] TrainTicket
