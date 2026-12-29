<div align="center">

<img src="https://capsule-render.vercel.app/api?type=waving&color=0:0d1117,50:1a1b4b,100:4c1d95&height=200&section=header&text=Weltrix%20AI&fontSize=70&fontColor=ffffff&animation=fadeIn&fontAlignY=35&desc=Self-Healing%20Infrastructure%20Intelligence&descSize=18&descAlignY=52&descColor=a78bfa" width="100%"/>

<br/>

<img src="https://readme-typing-svg.demolab.com?font=JetBrains+Mono&weight=600&size=20&duration=3000&pause=1000&color=A78BFA&center=true&vCenter=true&multiline=false&repeat=true&width=600&height=35&lines=Real-time+Anomaly+Detection+%F0%9F%94%8D;Predictive+Auto-Scaling+%F0%9F%93%88;Automated+Remediation+%E2%9A%A1;ML-Powered+DevOps+Intelligence+%F0%9F%A7%A0" alt="Typing SVG" />

<br/><br/>

[![Python](https://img.shields.io/badge/Python-3.10+-3776AB?style=flat-square&logo=python&logoColor=white)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.110+-009688?style=flat-square&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![React](https://img.shields.io/badge/React-19-61DAFB?style=flat-square&logo=react&logoColor=black)](https://react.dev)
[![scikit-learn](https://img.shields.io/badge/scikit--learn-ML-F7931E?style=flat-square&logo=scikit-learn&logoColor=white)](https://scikit-learn.org)
[![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?style=flat-square&logo=docker&logoColor=white)](https://docker.com)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow?style=flat-square)](LICENSE)

<br/>

<img src="https://user-images.githubusercontent.com/73097560/115834477-dbab4500-a447-11eb-908a-139a6edaec5c.gif" width="100%">

</div>

<br/>

## <img src="https://media.giphy.com/media/iY8CRBdQXODJSCERIr/giphy.gif" width="30"> What is Weltrix AI?

Weltrix AI is an **intelligent operations platform** that monitors infrastructure health in real-time, detects anomalies before they become outages, predicts future resource demands, and automatically scales services — all without human intervention.

> <img src="https://media.giphy.com/media/VgCDAzcKvsR6OM0uWg/giphy.gif" width="18"> Think of it as an **AI SRE (Site Reliability Engineer)** watching your systems 24/7.

<br/>

## <img src="https://media.giphy.com/media/j2pOGeGYKe2xCCKwfi/giphy.gif" width="30"> Key Features

<table>
<tr>
<td width="50%">

### 🧠 ML-Powered Detection
- **4-Model Ensemble**: Adaptive Z-Score + Isolation Forest + Spike Detection + Memory Trend (slow-leak drift)
- **Composite Risk Scoring**: 0–100 weighted score across all models
- **Self-Training**: Models improve as they see more data
- **Per-Metric Sensitivity**: Custom thresholds for CPU, memory, latency

</td>
<td width="50%">

### 📈 Predictive Intelligence
- **5-Step Forecasting**: Holt's exponential smoothing with confidence bands
- **Trend Classification**: STABLE → RISING → SPIKE_EXPECTED
- **Early Warning**: Detects degradation before thresholds are breached
- **Adaptive Intervals**: Adjusts to data velocity

</td>
</tr>
<tr>
<td width="50%">

### ⚡ Automated Remediation
- **Smart Scaling**: Auto scale-up on HIGH/CRITICAL, scale-down on LOW
- **Cooldown Logic**: Prevents thrashing with configurable quiet periods
- **Health Checks**: Triggered on MEDIUM risk for proactive validation
- **Decision Audit Trail**: Every action logged with reasoning
- **Kubernetes-native**: scaler can drive a kind/k8s Deployment instead of the local worker pool (see [Kubernetes Actuator](#-kubernetes-actuator-phase-3b))

</td>
<td width="50%">

### 🖥️ Four Dashboard Surfaces
- **Live**: WebSocket metrics streaming, risk gauge, alert feed, automation log
- **Incidents**: Active/resolved incidents with full phase timelines (detected → scaling → recovered)
- **Model Trust**: Detector status + forecast MAPE per metric & horizon step
- **Policies**: Scaling rules, live scaler state, and the denied-action audit trail (`denied_by`)
- **Report Permalinks**: Every harness run record browsable at `#/report/<run_id>`

</td>
</tr>
</table>

<br/>

## <img src="https://media.giphy.com/media/RbDKaczqWovIugyJmW/giphy.gif" width="30"> Architecture

```mermaid
graph TB
    subgraph Frontend["🖥️ React Dashboard (port 5173)"]
        Charts[Live Charts]
        Gauge[Risk Gauge]
        Alerts[Alert Feed]
    end

    subgraph Backend["⚙️ FastAPI Server (port 8000)"]
        API[REST API]
        WS[WebSocket Hub]
        Prom[Prometheus Metrics]
    end

    subgraph ML["🧠 ML Pipeline"]
        Scraper[Metrics Scraper]
        Detector[Anomaly Detector]
        Predictor[Forecaster]
        Scaler[Auto-Scaler]
    end

    subgraph Infra["📊 Observability"]
        PromServer[Prometheus]
        Grafana[Grafana]
    end

    PromServer -->|query 5s| Scraper
    Scraper --> Detector
    Scraper --> Predictor
    Detector --> Scaler
    Scraper -->|WebSocket| WS
    WS -->|alerts + actions| Frontend
    WS -->|live metrics| Frontend
    API -->|REST| Frontend
    Backend -->|scrape 2s| PromServer
    PromServer --> Grafana
```

<br/>

## <img src="https://media.giphy.com/media/WUlplcMpOCEmTGBtBW/giphy.gif" width="30"> Tech Stack

| Layer | Technologies |
|:------|:------------|
| **Backend API** | FastAPI · Uvicorn · Prometheus Client · WebSockets |
| **ML Engine** | scikit-learn (Isolation Forest) · NumPy · Pandas |
| **Prediction** | Holt's Double Exponential Smoothing (custom impl) |
| **Metrics** | Prometheus · psutil (system metrics) |
| **Frontend** | React 19 · Vite 7 · Recharts · Lucide Icons |
| **Infrastructure** | Docker Compose · Grafana · Multi-service orchestration |

<br/>

## <img src="https://media.giphy.com/media/UVG0BN8TOMKkPOJS6e/giphy.gif" width="30"> Quick Start

### Option 1: Docker (Full Stack)

```bash
# Clone and launch everything
git clone https://github.com/Samy-in/Weltrix-AI.git
cd Weltrix-AI

# Start all services (API + Scraper + Prometheus + Grafana)
# (schema migrations run automatically via the one-shot migrate service)
cd infra/docker
docker-compose up --build -d

# Start frontend
cd ../../frontend
npm install && npm run dev
```

### Option 2: Local Development (No Docker)

```bash
# Terminal 1 — Backend API
cd backend/api
pip install -r requirements.txt
uvicorn main:app --reload --port 8000

# Terminal 2 — Frontend
cd frontend
npm install && npm run dev
```

### 🌐 Access Points

| Service | URL |
|---------|-----|
| **Dashboard** | http://localhost:5173 |
| **API Docs** | http://localhost:8000/docs |
| **API Health** | http://localhost:8000 |
| **Prometheus** | http://localhost:9090 |
| **Grafana** | http://localhost:3000 |

<br/>

## <img src="https://media.giphy.com/media/gutZ5Pm6Xl62eIf5RZ/giphy.gif" width="30"> API Reference

<details>
<summary><b>📡 REST Endpoints</b></summary>

| Endpoint | Method | Description |
|:---------|:------:|:------------|
| `/` | `GET` | Health check + uptime |
| `/metrics` | `GET` | Prometheus metrics export |
| `/api/predictions` | `GET` | ML forecast with confidence bands |
| `/api/model/status` | `GET` | Detector state + confidence + data points |
| `/api/scaler/status` | `GET` | Auto-scaler replicas + cooldown info |
| `/api/forecasts/accuracy` | `GET` | Forecast MAPE per metric & horizon step |
| `/api/reports` | `GET` | List scenario run records (harness permalinks) |
| `/api/reports/{run_id}` | `GET` | One run record + its saved score, if any |
| `/simulate-load` | `GET` | 🧪 Trigger CPU/latency spike |
| `/simulate-error` | `GET` | 🧪 Trigger error rate anomaly |

</details>

<details>
<summary><b>🔄 WebSocket Channels</b></summary>

| Channel | Purpose | Data |
|:--------|:--------|:-----|
| `ws://localhost:8000/ws/internal/alerts` | Alerts & Actions | `{type, risk_level, risk_score, reasons, action}` |
| `ws://localhost:8000/ws/metrics/stream` | Live Metrics | `{cpu, memory, latency, timestamp}` |

**Example — Connect to alerts:**
```javascript
const ws = new WebSocket('ws://localhost:8000/ws/internal/alerts');
ws.onmessage = (event) => {
  const data = JSON.parse(event.data);
  console.log(`[${data.risk_level}] Score: ${data.risk_score}`);
};
```

</details>

<details>
<summary><b>🧪 Simulate Anomalies</b></summary>

```bash
# Spike CPU and latency to trigger HIGH/CRITICAL alerts
curl http://localhost:8000/simulate-load

# Simulate error rate — triggers anomaly detection
curl http://localhost:8000/simulate-error

# Check ML model state
curl http://localhost:8000/api/model/status | python -m json.tool

# Get predictions with confidence bands
curl http://localhost:8000/api/predictions | python -m json.tool

# Forecast accuracy — MAPE of persisted forecasts vs observed samples,
# per metric and horizon step (filled by the scraper every 5s cycle)
curl http://localhost:8000/api/forecasts/accuracy | python -m json.tool
```

</details>

<br/>

## <img src="https://media.giphy.com/media/3oKIPnAiaMCws8nOsE/giphy.gif" width="30"> ML Models Deep Dive

### Model 1: Adaptive Z-Score

```
Score = |value - μ| / σ     →  anomaly if score > 2.0
```
- Rolling window over recent history
- **Per-metric minimum σ thresholds** prevent false positives on low-variance metrics
- CPU/Memory: `min_std = 0.5` | Latency: `min_std = 0.01`

### Model 2: Isolation Forest

- Unsupervised ML trained on 3 features: `[cpu, memory, latency]`
- `n_estimators=150`, `contamination=0.05`
- Auto-retrains every 25 new data points
- Outputs normalized anomaly score (0.0 = normal → 1.0 = anomalous)

### Model 3: Spike Detection

```
rate_of_change = |current - previous| / previous
anomaly if rate > 0.3 (30% sudden change)
```
- Catches **sudden jumps** that averaging-based models miss
- Works even before Isolation Forest has enough training data

### Model 4: Memory Trend (slow-leak drift)

```
slope, R² = least-squares fit over the last 12 memory samples
anomaly if slope ≥ 0.5 pts/sample AND R² ≥ 0.8 AND monotonic rise
```
- The point models above are blind to a slow leak: every sample sits only
  ~1 point over the trailing mean, inside the z-score deadband (measured:
  a 1MB/s leak peaked at risk 27.9, just under the 30-point incident line)
- Gates separate a real leak (~+1.0 pt/sample, linear) from cold-start
  cache warmup (~+0.3 pt/sample) and from step jumps (spike model's job)

### Composite Risk Score

```
risk_score = 35×zscore_flag + 25×spike_flag + 40×forest_score + 30×trend_flag

Levels:  0-30 → LOW  |  30-60 → MEDIUM  |  60-80 → HIGH  |  80-100 → CRITICAL
```

<br/>

## <img src="https://media.giphy.com/media/SS8CV2LO0Wkqaim7E5/giphy.gif" width="30"> Project Structure

```
Weltrix-AI/
├── backend/
│   ├── api/
│   │   ├── main.py              # FastAPI server + WebSocket hub
│   │   ├── requirements.txt
│   │   └── Dockerfile
│   ├── ml_engine/
│   │   ├── anomaly_detector.py  # 4-model ensemble detector
│   │   └── predictor.py         # Exponential smoothing forecaster
│   ├── automation/
│   │   └── scaler.py            # Auto-scaling decision engine
│   └── metrics_ingestion/
│       └── scraper.py           # Prometheus poller + ML orchestrator
├── frontend/
│   ├── src/
│   │   ├── App.jsx              # Main dashboard layout
│   │   ├── components/
│   │   │   ├── MetricsChart.jsx # Live area charts + predictions
│   │   │   ├── RiskGauge.jsx    # SVG semicircle gauge
│   │   │   ├── ModelStatus.jsx  # ML model health panel
│   │   │   └── AutomationLog.jsx# Action feed
│   │   └── index.css            # Dark-mode styling
│   └── package.json
├── infra/
│   └── docker/
│       ├── docker-compose.yml   # 4-service orchestration
│       └── prometheus/
│           └── prometheus.yml   # Scrape config
├── start.bat                    # Windows launcher
├── stop.bat                     # Graceful shutdown
└── README.md
```

<br/>

## <img src="https://media.giphy.com/media/LMt9638dO8dftAjtco/giphy.gif" width="30"> Testing

Run the backend test suite (91 checks covering all ML models, the static baseline detector, scaler seams incl. denied-intent reporting, scraper, API routes, and the k8s actuator):

```bash
cd backend
python -X utf8 tests/test_backend.py
```

CI (`.github/workflows/ci.yml`) also runs ruff and a pytest set over the core seams on every push:

```bash
pip install -r requirements-dev.txt
ruff check .
pytest tests -v
```

```
=== AnomalyDetector ===     ✓ 22 tests
=== MetricsPredictor ===    ✓ 6 tests
=== AutoScaler ===          ✓ 6 tests
=== AutoScaler seams ===    ✓ 31 tests
=== Scraper ===             ✓ 2 tests
=== API Routes ===          ✓ 16 tests
=== Forecast accuracy ===   ✓ 2 tests
=== K8s actuator ===        ✓ 3 tests
────────────────────────────────────────
RESULTS: 91 passed, 0 failed
```

<br/>

## <img src="https://media.giphy.com/media/KAq5w47Yt6U7xL7ZfE/giphy.gif" width="30"> Kubernetes Actuator (Phase 3B)

The scaler's execution target is pluggable. By default it scales the in-process
`WorkerPool`; set `K8S_DEPLOYMENT_NAME` and it patches `spec.replicas` of a real
Kubernetes **Deployment** instead (read-then-patch via the `kubernetes` client,
`scale_down` never parks the Deployment below 1 replica).

```text
signal path (unchanged):  victim → scraper → detector → AutoScaler
execution path (Path A):  AutoScaler → K8sActuator → kind Deployment replicas
```

Wiring (kind cluster named `weltrix`, target Deployment `weltrix-target`):

```bash
kubectl apply -f infra/k8s/target-deployment.yaml        # namespace weltrix, 2 replicas
kind load docker-image docker-victim:latest --name weltrix
docker compose -f infra/docker/docker-compose.yml \
                -f infra/docker/docker-compose.k8s.yml up -d --build scraper
```

The override compose attaches the scraper to the kind network and mounts a
kubeconfig (gitignored, regenerate it if the cluster is recreated). Verified
live: traffic-spike fault → replicas 2→3 in ~5s of detection, back to 2 after
settle; scraper logs `k8s_deployment_patched`; 0 false positives.

<br/>

## <img src="https://media.giphy.com/media/KAq5w47Yt6U7xL7ZfE/giphy.gif" width="30"> Database Migrations (Alembic)

Schema changes go through [Alembic](https://alembic.sqlalchemy.org/) — no more
`create_all` drift. The compose stack runs a **one-shot `migrate` service**
(api image, `alembic upgrade head`) before `api` and `scraper` start, so a
plain `docker compose up` always lands on the latest schema.

```bash
# Apply migrations (or just start the stack — the migrate gate runs first)
docker compose -f infra/docker/docker-compose.yml up -d --build migrate

# Create a new revision after editing backend/core/models.py (from backend/)
alembic revision --autogenerate -m "describe the change"
alembic upgrade head          # local dev (reads DATABASE_URL / core Settings)
```

Current revisions: `0001` initial schema (6 tables), `0002` adds
`scaling_actions.denied_by` — the shield invariant that blocked a scale intent
(`cooldown`, `at_max_replicas`, `at_min_replicas`, …) is now persisted on every
denied row, so the audit trail explains *why* nothing happened, not just what did.
Verify live:

```bash
docker exec docker-postgres-1 psql -U weltrix -d weltrix \
  -c "SELECT action, denied_by, from_replicas, to_replicas, occurred_at
      FROM scaling_actions ORDER BY id DESC LIMIT 8;"
```

<br/>

## <img src="https://media.giphy.com/media/KAq5w47Yt6U7xL7ZfE/giphy.gif" width="30"> Frontend Surfaces

The React dashboard ships four surfaces plus permalinks, switched by a lightweight
hash router (no router dependency):

| Route | Surface | Data source |
|:------|:--------|:------------|
| `#/live` | Live metrics, risk gauge, alerts, automation log | WebSockets + `/api/predictions` |
| `#/incidents` | Incident history with phase timelines | `/api/incidents` (+`/active`) |
| `#/trust` | Detector status + forecast MAPE by metric × step | `/api/model/status`, `/api/forecasts/accuracy` |
| `#/policies` | Scaling rules, live scaler state, denied-action audit | `/api/scaler/status`, `/api/pool/status` |
| `#/report/<run_id>` | Scenario run record + score permalink | `/api/reports/{run_id}` |

```bash
cd frontend
npm install && npm run dev   # http://localhost:5173
```

- The API base defaults to `http://localhost:8000`; override with
  `window.WELTRIX_API = "https://..."` before the app loads. All pages —
  including the Live WebSockets — derive their URLs from this base, so the
  dashboard works from LAN/remote hosts, not just localhost.
- The compose stack mounts `harness/runs` read-only into the api container
  (`/reports`), so `/api/reports` serves whatever run records exist on the host.
- Score a run with `--save` to attach its numbers to the permalink:
  `python -m harness.scorer.scorer <record>.json --api http://127.0.0.1:8000 --save`
  (writes `<record>.score.json` next to the record).
- `npm run test` (vitest, 11 UI tests) and `npm run lint` (eslint) run in CI
  alongside the backend checks.


<br/>

## <img src="https://media.giphy.com/media/kH6CqYiquZawmU1HI6/giphy.gif" width="30"> Roadmap

- [x] Multi-model anomaly detection ensemble
- [x] Real-time WebSocket streaming
- [x] Predictive forecasting with confidence bands
- [x] Automated scaling decisions
- [x] Kubernetes actuator (scaler drives Deployment replicas; kind-verified)
- [x] Forecast accuracy tracking (persisted MAPE per metric + horizon)
- [x] React dashboard with live visualization
- [x] Alembic schema migrations (one-shot migrate container, live DB at 0002)
- [x] Frontend surfaces — Incidents / Model Trust / Policies + report permalinks
- [ ] Slack/PagerDuty alert integrations
- [ ] Historical anomaly replay & analysis
- [ ] Multi-tenant support
- [ ] Terraform IaC provisioning

<br/>

## <img src="https://media.giphy.com/media/Lqo3UBlXeHwZDoebKX/giphy.gif" width="30"> Contributing

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/amazing-feature`)
3. Commit your changes (`git commit -m 'Add amazing feature'`)
4. Push to the branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request

<br/>

<img src="https://user-images.githubusercontent.com/73097560/115834477-dbab4500-a447-11eb-908a-139a6edaec5c.gif" width="100%">

## 📄 License

MIT License © 2026 [Samyak Dandge](https://github.com/Samy-in)

---

<div align="center">

<img src="https://capsule-render.vercel.app/api?type=waving&color=0:0d1117,50:1a1b4b,100:4c1d95&height=120&section=footer" width="100%"/>

**Built with 🧠 intelligence and ⚡ speed by [Samyak Dandge](https://github.com/Samy-in)**

[Report Bug](https://github.com/Samy-in/Weltrix-AI/issues) · [Request Feature](https://github.com/Samy-in/Weltrix-AI/issues) · [Discussions](https://github.com/Samy-in/Weltrix-AI/discussions)

</div>