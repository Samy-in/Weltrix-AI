<div align="center">

<h3 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/weltrix-wordmark.svg">
    <img src="assets/weltrix-wordmark-light.svg" alt="Weltrix" width="420">
  </picture><br>
  <b>Self-healing infrastructure — it senses, decides, heals, and proves it with numbers.</b>
</h3>

[![CI](https://github.com/Samy-in/Weltrix-AI/actions/workflows/ci.yml/badge.svg)](https://github.com/Samy-in/Weltrix-AI/actions/workflows/ci.yml)
[![checks](https://img.shields.io/badge/suite-91%20checks%20passing-brightgreen?logo=pytest&logoColor=white)](backend/tests/test_backend.py)
[![vitest](https://img.shields.io/badge/vitest-11%20UI%20tests-brightgreen?logo=vitest&logoColor=white)](frontend)
[![License: MIT](https://img.shields.io/badge/license-MIT-yellow.svg)](LICENSE)

<p>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/pulse-strip.svg">
    <img src="assets/pulse-strip-light.svg" alt="Measured incident timeline: steady baseline, anomaly spike, detection at +5.3 s, auto-healing to 3 replicas, recovery to steady state" width="720">
  </picture>
</p>

</div>

---

## Why Weltrix exists

Monitoring is a solved problem. Prometheus will happily tell you your service
died — after it died, on a dashboard somebody has to be staring at.

Weltrix is not another dashboard. It is the **closed loop** that comes after
the dashboard: notice → decide → act → remember. And unlike most self-healing
demos, it refuses to *claim* quality — it **measures** it. Every detection
runs against ground-truth fault windows, so the system can tell you things
like *"I detect a 1 MB/s memory leak in 5.7 seconds at 0 false positives per
hour"* — with receipts.

| It is | It is not |
|:------|:----------|
| A self-healing control loop with a falsifiable eval harness | A hosted product or a Datadog replacement |
| A measured, auditable scaling brain (worker pools *or* k8s Deployments) | Novel ML — the models are textbook; the contribution is the loop and the measurement |
| A chaos-tested prototype: 91 backend checks, live kind-cluster actuation | Production-hardened — single node, synthetic victim, work-in-progress |

## But cloud providers already scale — why Weltrix?

Fair question. AWS gives you target-tracking on CloudWatch metrics, predictive
scaling from historical load, and anomaly-detection alarms. Production teams
should use those. Weltrix does not replace them — Phase 4 runs *on top of*
AWS. What it does differently:

1. **Signal fusion, not per-metric thresholds.** An ASG policy watches one
   metric; a CloudWatch alarm watches one metric. Weltrix fuses four models
   across cpu + memory + latency into a single risk score. Case in point: the
   harness's slow memory leak ramps to ~50% of budget — under any sane static
   memory alarm, invisible to a CPU target-tracking policy — and the trend
   model catches it in 5.7 s.
2. **Falsifiable evaluation.** AWS shows you scaling-activity logs; it cannot
   answer *"what is your detection latency and false-positive rate against
   this known fault?"* Weltrix's harness injects ground-truth faults and
   grades the engine on them. Nobody ships a benchmark with their scaler;
   the measurement methodology is the contribution.
3. **Executor-agnostic actuation with a full decision audit.** The same
   decide → shield → execute core drives an in-process worker pool or a
   Kubernetes Deployment (both verified live). Every decision is logged —
   including the ones *not taken*, with the reason (`denied_by: cooldown`,
   `at_max_replicas`, ...). Even scaling history doesn't usually explain
   non-actions.
4. **Forecast honesty.** Cloud predictive scaling never shows you its error.
   Weltrix persists every forecast, resolves it against reality, and
   publishes the MAPE — including the ugly number: cpu error grows from
   12.5% to 41.5% across a 25-second horizon.

Think of it this way: AWS Auto Scaling is an automatic transmission — sealed,
reliable, per-car. Weltrix is an open engine on a dyno: you can benchmark it,
prove claims with numbers, and swap detectors or actuators without asking
anyone's permission.

---

## Proof, not promises

Faults are injected into a real victim service with **ground-truth windows**
(the runner records exactly when each fault starts and ends, on the victim's
own clock). The scorer then matches incidents against those windows. These
are numbers from actual runs, not aspirations:

| Injected fault | Detected in | Coverage | False positives | Missed |
|:---------------|:-----------:|:--------:|:---------------:|:------:|
| Traffic spike — load 10 → 40 rps | **5.3–6.1 s** | 4/12 – 11/12 | **0** | 0/1 |
| Memory leak — +1 MB/s for 300 s | **5.7 s** | 19/22 | **0** | 0/1 |
| Dependency slowdown — +400 ms latency | **5.6 s** | 17/18 | **0** | 0/1 |
| *Null run — 12 min, no faults* | — | — | **0** *(95% UB ≈ 15/h)* | — |

**The scaling loop, verified on a real Kubernetes cluster (kind):**

```text
traffic_spike fault window opens          replicas 2 → 3   (t+125 s, ~5 s after detection)
fault clears, risk settles                replicas 3 → 2   (back at baseline after settle)
```

with every decision — including the ones *denied* — persisted to Postgres
(`k8s_deployment_patched`, `scale_up`, `scale_down`, `denied by cooldown /
at_min_replicas` all visible in the audit trail).

### Static thresholds vs the ensemble — measured

"Any project can do monitoring" — so we ran the same harness against a
baseline detector: fixed alert lines (cpu 70%, memory 60%, latency 200 ms,
2-sample sustain — a fair stand-in for classic threshold alerting).

| Fault | Static thresholds | 4-model ensemble |
|:------|:-----------------:|:----------------:|
| Traffic spike (10 → 40 rps) | **missed ×3** — cpu never crosses the 70% line | detected 5.3–6.1 s |
| Memory leak (+1 MB/s ramp) | **missed** — ramp peaks ~50% of budget, under the 60% line | detected 5.7 s |
| Dependency slowdown (+400 ms) | not yet measured | detected 5.6 s |
| Null run (12 min clean) | 0 FP ×3 | 0 FP *(95% UB ≈ 15/h)* |

Static runs: spike n=3, leak n=1, null n=3. Ensemble rows are from the
measured runs above (same detector code; the spike row is n=2). The static
latency cell is pending — the comparison suite keeps getting interrupted by
machine sleep; the harness is resumable and will fill it in.

The obvious retort is "lower the thresholds." Exactly: static lines must be
re-tuned per workload, per metric, per noise level — and lower lines trade
directly against false positives. The ensemble adapts its baseline to the
workload it actually observes and scored **0 false positives** while catching
every fault type it was shown.

### The miss that became a model

The most honest row in the table above is the memory leak. The original
3-model point-ensemble **missed it entirely**: a slow ramp keeps every sample
inside the z-score deadband, and risk peaked at 27.9 — one point under the
incident line. That measurement became Model 4 (trend detection), and the
re-run caught the same leak in 5.7 s. Detect → measure → fix → re-measure:
that loop *is* the project.

---

## How it thinks

An immune system, mapped one-to-one onto the architecture:

| Immune system | Weltrix | Code |
|:--------------|:--------|:-----|
| **Senses** — constantly sample the environment | Prometheus scrapes the victim; the scraper polls every 5 s | `metrics_ingestion/scraper.py` |
| **Recognizes** — distinguish self from non-self | 4-model ensemble → composite risk 0–100 | `ml_engine/anomaly_detector.py` |
| **Anticipates** — react before the symptom peaks | Holt forecast, 5 steps × 3 metrics, MAPE-scored | `ml_engine/predictor.py` |
| **Responds** — act, but never flail | decide → shield → execute, cooldown 30 s, bounds 2–8 | `automation/scaler.py`, `automation/k8s_actuator.py` |
| **Remembers** — full history, denials included | Postgres: incidents, phases, actions, `denied_by` | `core/`, Alembic migrations |

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/immune-loop.svg">
    <img src="assets/immune-loop-light.svg" alt="The Weltrix loop: the evaluation harness feeds ground truth into the pipeline; SENSE (Prometheus, 5 s) &rarr; DETECT (4-model ensemble) &rarr; FORECAST (Holt, 5 steps) &rarr; ACT (decide, shield, execute &mdash; worker pool or k8s Deployment) &rarr; REMEMBER (Postgres audit trail), closing back into the next cycle" width="880">
  </picture>
</p>

---

## The four senses

Each model covers a blind spot of the others. The composite score is
`35×z + 25×spike + 40×forest + 30×trend`, levelled at
**30 / 60 / 80** (MEDIUM / HIGH / CRITICAL — 30+ is an incident).

### 1 — Adaptive Z-score (deviation)
`|value − μ| / σ > 2.0` over a rolling window, with per-metric σ floors
(cpu/mem `0.5`, latency `0.01`) so quiet metrics don't cry wolf.

### 2 — Spike detection (sudden change)
Rate-of-change > 30% between consecutive samples. Catches jumps before the
forest has trained; latency's deadband is 0 by design (steps, not ramps).

### 3 — Isolation Forest (shape)
Unsupervised, 3 features `[cpu, memory, latency]`, 150 trees, retrained every
25 points. Recognizes *combinations* that never appear in healthy traffic.

### 4 — Memory trend (slow drift)
Least-squares slope over the last 12 samples: flagged only when
`slope ≥ 0.5 pts/sample` **and** `R² ≥ 0.8` **and** the rise is monotonic.
This is the model the eval harness forced into existence — see
[the miss that became a model](#the-miss-that-became-a-model). A step jump
(1 positive delta) or cold-start warmup (~+0.3 pts/sample) does not qualify.

> A static-threshold baseline detector ships in the repo
> (`ml_engine/static_detector.py`, `DETECTOR_MODE=static`) — the point is
> comparison, not strawmen: fixed lines miss anything that doesn't cross them.

---

## Actuation: pools and Deployments

The decision core is executor-agnostic: `decide()` wants, `shield()` permits,
`execute()` acts. Swap the execution target without touching the brain.

| Risk | Intent | Shield |
|:-----|:-------|:-------|
| CRITICAL (≥ 80) | scale **+2** | cooldown 30 s · bounds 2–8 · never parks a Deployment below 1 |
| HIGH (60–80) | scale **+1** | same |
| MEDIUM (30–60) | health check (10 s) | same |
| LOW × 3 streak | scale **−1** | same |

Default target: the in-process `WorkerPool` (which also does 503 load
shedding). Set `K8S_DEPLOYMENT_NAME` and the same decisions patch
`spec.replicas` of a real Kubernetes Deployment instead — verified live on a
kind cluster (see [Proof](#proof-not-promises)).

Every **denied** intent is persisted with its reason — `cooldown`,
`at_max_replicas`, `at_min_replicas` — so the audit trail explains *why
nothing happened*, not just what did:

```bash
docker exec docker-postgres-1 psql -U weltrix -d weltrix \
  -c "SELECT action, denied_by, from_replicas, to_replicas, occurred_at
      FROM scaling_actions ORDER BY id DESC LIMIT 8;"
```

---

## The evaluation harness

The part most "AI monitoring" projects don't have. `harness/` contains a
victim service with programmable faults, a load generator, scenario
definitions, and a scorer that grades the engine against ground truth:

```bash
# 1. run a scenario (faults + load, recorded on the victim's clock)
python -X utf8 -m harness.runner.runner harness/scenarios/memory_leak.json --mode observe

# 2. grade it against ground-truth fault windows
python -X utf8 -m harness.scorer.scorer harness/runs/<record>.json \
       --api http://127.0.0.1:8000 --save
```

Scorer output — detection **latency**, **coverage** (fault samples above
risk 30), **false positives per hour with a 95 % upper bound**, and **miss
rate** — is saved next to the record and becomes a permalink on the dashboard
(`#/report/<run_id>`). Scenarios: `null` (purity), `traffic_spike`,
`memory_leak`, `dependency_slowdown`.

---

## Forecast honesty

Forecasts are persisted at issue time and scored when their horizon arrives —
so the MAPE below is *measured*, not backtested:

| Metric | Step 1 | Step 5 | Overall |
|:-------|-------:|-------:|--------:|
| memory | ~0.03 % | — | **0.44 %** |
| latency | ~0.01 % | — | **1.50 %** |
| cpu | ~12.5 % | ~41.5 % | 25.8 % |

**Known weakness, stated plainly:** Holt on noisy cpu degrades steeply with
horizon. Trust short horizons; trust memory and latency. (Damped trend /
per-metric smoothing is on the roadmap.)

Live numbers: `curl http://localhost:8000/api/forecasts/accuracy`
(refreshed every 5 s cycle by the scraper, floored error denominators:
cpu/mem 1 %, latency 0.01 %).

---

## Dashboard surfaces

React 19 + Vite, hash-routed (zero router dependency), every state handled —
loading, error, empty:

| Route | Surface | Reads from |
|:------|:--------|:------------|
| `#/live` | Live metrics, risk gauge, alert feed, automation log | WebSockets + `/api/predictions` |
| `#/incidents` | Incident history with phase timelines | `/api/incidents` |
| `#/trust` | Detector status + forecast MAPE by metric × step | `/api/model/status`, `/api/forecasts/accuracy` |
| `#/policies` | Scaling rules, live scaler state, **denied-action audit** | `/api/scaler/status`, `/api/pool/status` |
| `#/report/<run_id>` | Scenario run record + score permalink | `/api/reports/{run_id}` |

```bash
cd frontend && npm install && npm run dev   # http://localhost:5173
```

API base is derived once (`window.WELTRIX_API` override) — WebSockets
included — so the dashboard works from LAN, not just localhost.

---

## Vital signs (quick start)

**Full stack (Docker):**

```bash
git clone https://github.com/Samy-in/Weltrix-AI.git
cd Weltrix-AI/infra/docker
docker compose up --build -d        # migrations run automatically (one-shot migrate service)
cd ../../frontend && npm install && npm run dev
```

**Kubernetes actuation (kind):**

```bash
kubectl apply -f infra/k8s/target-deployment.yaml        # namespace weltrix · 2 replicas
kind load docker-image docker-victim:latest --name weltrix
docker compose -f infra/docker/docker-compose.yml \
                -f infra/docker/docker-compose.k8s.yml up -d --build scraper
```

| Service | URL |
|:--------|:----|
| Dashboard | http://localhost:5173 |
| API docs (OpenAPI) | http://localhost:8000/docs |
| Prometheus | http://localhost:9090 |

---

## API reference

<details>
<summary><b>REST</b></summary>

| Endpoint | Method | Description |
|:---------|:------:|:------------|
| `/` · `/healthz` · `/readyz` | `GET` | Health / readiness |
| `/metrics` | `GET` | Prometheus export |
| `/api/predictions` | `GET` | 5-step forecast with confidence bands |
| `/api/model/status` | `GET` | Detector state, confidence, data points |
| `/api/scaler/status` | `GET` | Replicas, cooldown, recent actions (incl. denials) |
| `/api/forecasts/accuracy` | `GET` | **Measured** MAPE per metric × horizon step |
| `/api/metrics/history` | `GET` | Persisted samples (default 60) |
| `/api/incidents` · `/api/incidents/active` | `GET` | Incident history with phases |
| `/api/reports` · `/api/reports/{run_id}` | `GET` | Harness run records + saved scores |
| `/simulate-load` · `/simulate-error` | `GET` | Manual fault injection |

</details>

<details>
<summary><b>WebSockets</b></summary>

| Channel | Payload |
|:--------|:--------|
| `/ws/internal/alerts` | `{type, risk_level, risk_score, reasons}` |
| `/ws/metrics/stream` | `{cpu, memory, latency, timestamp}` |

```javascript
const ws = new WebSocket('ws://localhost:8000/ws/internal/alerts');
ws.onmessage = (e) => {
  const d = JSON.parse(e.data);
  console.log(`[${d.risk_level}] score ${d.risk_score}`);
};
```

</details>

---

## Schema migrations

Alembic, gated into compose as a one-shot `migrate` service — `api` and
`scraper` start only after `upgrade head` succeeds:

```bash
docker compose -f infra/docker/docker-compose.yml up -d --build migrate
# new revision, after editing backend/core/models.py (from backend/):
alembic revision --autogenerate -m "describe the change"
```

Revisions: `0001` initial schema (6 tables) · `0002` `scaling_actions.denied_by`.

---

## Testing

```bash
cd backend && python -X utf8 tests/test_backend.py   # 91 checks, ~30 s
pip install -r requirements-dev.txt && ruff check . && pytest tests -v
cd ../frontend && npm run test && npm run lint        # vitest 11 · eslint
```

```text
=== AnomalyDetector ===      22      === Scraper ===               2
=== MetricsPredictor ===      6      === API Routes ===           16
=== AutoScaler ===            6      === Forecast accuracy ===     2
=== AutoScaler seams ===     31      === K8s actuator ===          3
RESULTS: 91 passed · pytest 14 · vitest 11 · ruff clean
```

CI (GitHub Actions) runs the full matrix — ruff, pytest, the 91-check suite,
eslint, vitest, production build — on every push.

---

## Project structure

```text
Weltrix-AI/
├── backend/
│   ├── api/                  FastAPI server · WebSocket hub · report permalinks
│   ├── core/                 models · repository · db · config · events (Redis bus)
│   ├── ml_engine/            anomaly_detector (4 models) · predictor · static_detector
│   ├── automation/           scaler (decide/shield/execute) · k8s_actuator
│   ├── metrics_ingestion/    scraper — the loop that ties it all together
│   ├── alembic/              migrations 0001–0002
│   └── tests/                91-check suite + pytest core seams
├── frontend/                 React 19 · 4 surfaces + report permalinks · vitest
├── harness/                  runner · scenarios · scorer · victim (the receipts)
├── infra/
│   ├── docker/               compose · prometheus · k8s override
│   └── k8s/                  target Deployment manifest
└── .github/workflows/        ci.yml — backend + frontend matrix
```

---

## Roadmap

- [x] 4-model ensemble + composite risk scoring
- [x] Ground-truth eval harness (latency · coverage · FP · miss)
- [x] Predictive scaling with measured forecast MAPE
- [x] Kubernetes actuator, kind-verified closed loop
- [x] Alembic migrations + denied-intent audit (`denied_by`)
- [x] Four dashboard surfaces + report permalinks
- [x] Static-threshold baseline detector for honest comparison
- [ ] Damped-trend / per-metric forecast smoothing (fix cpu MAPE)
- [ ] Enforce-mode scenario matrix (multi-run, error bars)
- [ ] River / streaming drift detection beyond linear ramps
- [ ] AWS deployment (Floci → real cloud)
- [ ] Multi-node signal sources

---

<div align="center">

**Welt·trix** — *the world that watches itself.*

Made with measurement, not vibes · [Samyak Dandge](https://github.com/Samy-in)

[Report Bug](https://github.com/Samy-in/Weltrix-AI/issues) · [Request Feature](https://github.com/Samy-in/Weltrix-AI/issues) · MIT License

</div>
