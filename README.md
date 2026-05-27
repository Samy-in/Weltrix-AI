# AstraOps AI

**AI-driven DevOps intelligence layer for self-healing infrastructure.**

Real-time anomaly detection, predictive scaling, and automated remediation — powered by ML models running on live Prometheus metrics.

## Architecture

```
┌──────────────────┐     scrape 2s      ┌─────────────────┐
│   FastAPI API    │◄────────────────────│   Prometheus    │
│   (port 8000)   │                     │   (port 9090)   │
└────────┬─────────┘                     └────────┬────────┘
         │                                        │
         │ WebSocket                     query 5s │
         │ (alerts + actions)                     │
         ▼                                        ▼
┌──────────────────┐                     ┌─────────────────┐
│  React Dashboard │                     │  ML Scraper     │
│   (port 5173)    │                     │  + Predictor    │
└──────────────────┘                     │  + AutoScaler   │
                                         └─────────────────┘
```

## Features

- **3-Model Anomaly Detection**: Adaptive Z-Score, Isolation Forest, Rate-of-Change Spike Detection
- **Composite Risk Scoring**: 0-100 weighted score from all models (LOW → MEDIUM → HIGH → CRITICAL)
- **Predictive Scaling**: Exponential smoothing forecasts 5 steps ahead with confidence bands
- **Simulated Auto-Scaling**: Automated pod scaling decisions with cooldown logic
- **Real-Time Dashboard**: Live charts, risk gauge, alerts feed, automation log
- **Full Observability**: Prometheus metrics, Grafana dashboards, WebSocket streaming

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Backend API | FastAPI, Python 3.10, Prometheus Client |
| ML Engine | scikit-learn (Isolation Forest), NumPy, Pandas |
| Metrics | Prometheus, psutil |
| Frontend | React 19, Recharts, Lucide Icons, Vite |
| Infra | Docker Compose, Grafana |

## Quick Start

```bash
# 1. Start backend services (API + Prometheus + Grafana + ML Scraper)
cd infra/docker
docker-compose up --build

# 2. Start frontend (in a separate terminal)
cd frontend
npm install
npm run dev

# 3. Open dashboard
# → http://localhost:5173

# 4. Trigger anomalies (in another terminal)
curl http://localhost:8000/simulate-load
curl http://localhost:8000/simulate-error
```

## API Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/` | GET | Health check |
| `/metrics` | GET | Prometheus metrics export |
| `/simulate-load` | GET | Simulate CPU/latency spike |
| `/simulate-error` | GET | Simulate error rate |
| `/api/predictions` | GET | Get ML predictions |
| `/api/model/status` | GET | ML model health info |
| `/api/scaler/status` | GET | Auto-scaler state |
| `/ws/internal/alerts` | WS | Alert + action stream |
| `/ws/metrics/stream` | WS | Live metrics stream |

## ML Models

1. **Adaptive Z-Score** — Flags metrics exceeding `mean + 2σ` of rolling window (self-adjusting thresholds)
2. **Isolation Forest** — Unsupervised ML detecting unusual patterns across CPU, memory, and latency
3. **Spike Detection** — Rate-of-change analysis catching sudden jumps that sustained-average models miss

## License

MIT — Samyak Dandge, 2026