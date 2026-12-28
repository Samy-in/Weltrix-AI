"""Weltrix AI API.

State lives in the database, not module globals, so more than one replica can
serve traffic. Alert/action fan-out goes through the event bus: the scraper is
the only publisher, and every replica delivers to its own WebSocket clients.
"""
import asyncio
import json
import os
import random
import re
import sys
import time
from contextlib import asynccontextmanager
from typing import List

import psutil
from fastapi import (Depends, FastAPI, Header, HTTPException, Request, Response,
                     WebSocket, WebSocketDisconnect)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from prometheus_client import Counter, Gauge, Histogram, make_asgi_app
from sqlalchemy.ext.asyncio import AsyncSession

# Allow imports from backend root
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from automation.worker_pool import WorkerPool
from core import repository as repo
from core.config import get_settings
from core.db import get_session, init_db, session_scope
from core.events import build_bus
from core.logging import configure_logging

settings = get_settings()
log = configure_logging("api")

# This process's request-gating pool. Legitimately per-replica: it guards this
# replica's own capacity. The autoscaler's view is reported separately.
worker_pool = WorkerPool(
    min_workers=settings.worker_pool_min,
    max_workers=settings.worker_pool_max,
    requests_per_worker=settings.requests_per_worker,
)

bus = build_bus(settings.redis_url)

_host_sample = {"cpu": 0.0, "memory": 0.0}


async def _drain_worker_pool():
    """Drain the request queue on a fixed cadence.

    Without this, queue_depth only ever grows: load shedding latches on at 90%
    capacity and never recovers for the life of the process.
    """
    while True:
        await asyncio.sleep(settings.pool_tick_seconds)
        try:
            worker_pool.tick()
        except Exception:
            log.exception("worker_pool_tick_failed")


async def _sample_host():
    """One sampler per process.

    psutil.cpu_percent() without an interval reports the delta since the
    previous call, so sampling per-request or per-WebSocket-client produced
    meaningless, divergent numbers.
    """
    while True:
        _host_sample["cpu"] = psutil.cpu_percent(interval=None)
        _host_sample["memory"] = psutil.virtual_memory().percent
        CPU_USAGE.set(_host_sample["cpu"])
        MEM_USAGE.set(_host_sample["memory"])
        await asyncio.sleep(2)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    psutil.cpu_percent(interval=None)  # prime the delta
    log.info("api_started", storage=settings.database_url.split("://")[0],
             bus=type(bus).__name__)
    tasks = [asyncio.create_task(_drain_worker_pool()),
             asyncio.create_task(_sample_host())]
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        await bus.close()


app = FastAPI(title="Weltrix AI API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ConnectionManager:
    """Tracks this replica's WebSocket clients."""

    def __init__(self):
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

    async def broadcast(self, message: str):
        conns = list(self.active_connections)
        results = await asyncio.gather(
            *(c.send_text(message) for c in conns), return_exceptions=True
        )
        for conn, result in zip(conns, results):
            if isinstance(result, Exception):
                self.disconnect(conn)


alert_manager = ConnectionManager()
metrics_manager = ConnectionManager()

REQUEST_COUNT = Counter("app_requests_total", "Total app requests by method and endpoint", ["method", "endpoint"])
REQUEST_LATENCY = Histogram("app_request_latency_seconds", "Request latency", ["endpoint"])
CPU_USAGE = Gauge("app_cpu_usage_percent", "Current CPU usage percentage")
MEM_USAGE = Gauge("app_memory_usage_percent", "Current memory usage percentage")

app.mount("/metrics", make_asgi_app())


def require_internal_token(x_weltrix_token: str = Header(default="")):
    """Guards /api/internal/*. Unset token disables the check for local dev."""
    if settings.internal_token and x_weltrix_token != settings.internal_token:
        raise HTTPException(status_code=401, detail="invalid internal token")


@app.middleware("http")
async def monitor_requests(request: Request, call_next):
    start_time = time.time()

    # Load shedding check — skip for internal/health endpoints.
    # NOTE: these are prefixes, so "/" must NOT appear here; every path starts
    # with "/" and the whole branch below would be unreachable.
    skip_prefixes = ("/metrics", "/docs", "/openapi.json", "/api/internal/",
                     "/api/pool/status", "/api/incidents", "/healthz", "/readyz")
    path = request.url.path
    if not (path == "/" or path.startswith(skip_prefixes)):
        if not worker_pool.submit_request():
            return JSONResponse(
                status_code=503,
                content={
                    "status": "load_shedding",
                    "message": "Service at capacity. Load shedding active — request rejected.",
                    "pool_utilization": worker_pool.utilization,
                    "retry_after_seconds": 5,
                },
            )

    response = await call_next(request)

    REQUEST_COUNT.labels(method=request.method, endpoint=path).inc()
    REQUEST_LATENCY.labels(endpoint=path).observe(time.time() - start_time)
    return response


# ─── WebSockets ────────────────────────────────────────────────────────────

async def _fan_out(manager: ConnectionManager, websocket: WebSocket):
    """Deliver bus events to one client until it disconnects.

    A send-only socket must still drain its receive channel: if nothing calls
    receive(), Starlette never observes the client's disconnect and the next
    send raises WebSocketDisconnect. The reader exists purely to pump that
    channel — inbound frames are read and discarded, which is what keeps this
    endpoint read-only. Publishing goes through POST /api/internal/events.
    """
    await manager.connect(websocket)
    stop = asyncio.Event()

    async def reader():
        try:
            while True:
                message = await websocket.receive()
                if message.get("type") == "websocket.disconnect":
                    break
                # Inbound data is deliberately ignored.
        except Exception:
            pass
        finally:
            stop.set()

    async def writer():
        try:
            async for event in bus.subscribe():
                if stop.is_set():
                    break
                await websocket.send_text(json.dumps(event))
        except WebSocketDisconnect:
            pass
        except Exception:
            log.exception("ws_fan_out_failed")
        finally:
            stop.set()

    tasks = [asyncio.create_task(reader()), asyncio.create_task(writer())]
    try:
        await stop.wait()
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        manager.disconnect(websocket)


@app.websocket("/ws/alerts")
async def websocket_alerts(websocket: WebSocket):
    """Read-only alert/action stream."""
    await _fan_out(alert_manager, websocket)


@app.websocket("/ws/internal/alerts")
async def websocket_alerts_legacy(websocket: WebSocket):
    """Legacy path kept so existing frontends keep working.

    Previously this accepted writes and echoed them to every client, which let
    any browser inject fabricated alerts. It is now receive-only; publishing
    goes through POST /api/internal/events.
    """
    await _fan_out(alert_manager, websocket)


@app.websocket("/ws/metrics/stream")
async def websocket_metrics(websocket: WebSocket):
    await metrics_manager.connect(websocket)
    try:
        while True:
            async with session_scope() as session:
                latest = await repo.get_state(session, "latest_metrics", {})
                model = await repo.get_state(session, "model_status", {})
            payload = {
                "type": "metrics",
                "timestamp": time.time(),
                # Prefer the engine's own sample so the chart and the alerts
                # describe the same system; fall back to this host.
                "cpu": latest.get("cpu", _host_sample["cpu"]),
                "memory": latest.get("memory", _host_sample["memory"]),
                "latency": latest.get("latency", 0.0),
                "risk_score": model.get("risk_score", 0),
            }
            await websocket.send_text(json.dumps(payload))
            await asyncio.sleep(2)
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        metrics_manager.disconnect(websocket)


# ─── Health ────────────────────────────────────────────────────────────────

@app.get("/")
async def read_root(session: AsyncSession = Depends(get_session)):
    active = await repo.active_incident(session)
    return {
        "status": "ok",
        "service": "Weltrix AI Engine",
        "load_shedding": worker_pool.load_shedding_active,
        "pool_workers": worker_pool.current_workers,
        "active_incident": active is not None,
    }


@app.get("/healthz")
async def healthz():
    """Liveness: the process is up. No dependencies checked."""
    return {"status": "alive"}


@app.get("/readyz")
async def readyz(session: AsyncSession = Depends(get_session)):
    """Readiness: dependencies reachable, safe to route traffic here."""
    try:
        await repo.get_state(session, "model_status", {})
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"database unreachable: {exc}")
    return {"status": "ready"}


# ─── REST ──────────────────────────────────────────────────────────────────

@app.get("/api/predictions")
async def get_predictions(session: AsyncSession = Depends(get_session)):
    return await repo.get_state(session, "predictions", {
        "predictions": [], "risk_forecast": "INSUFFICIENT_DATA", "steps_ahead": 0,
    })


@app.get("/api/model/status")
async def get_model_status(session: AsyncSession = Depends(get_session)):
    return await repo.get_state(session, "model_status", {
        "data_points": 0, "is_trained": False, "confidence": "Low", "models_active": [],
    })


@app.get("/api/scaler/status")
async def get_scaler_status(session: AsyncSession = Depends(get_session)):
    state = await repo.get_state(session, "scaler_status", {})
    actions = await repo.recent_actions(session, limit=5)
    state.setdefault("current_replicas", 2)
    state.setdefault("cooldown_active", False)
    state["recent_actions"] = [a.as_dict() for a in actions]
    return state


@app.get("/api/forecasts/accuracy")
async def get_forecast_accuracy(session: AsyncSession = Depends(get_session)):
    """MAPE of persisted forecast points vs observed samples, by metric+step."""
    return await repo.forecast_accuracy(session)


@app.get("/api/metrics/history")
async def get_metrics_history(limit: int = 60,
                              session: AsyncSession = Depends(get_session)):
    """Chart history that survives a reload — previously browser-memory only."""
    samples = await repo.recent_samples(session, limit=min(limit, 500))
    return {
        "samples": [
            {
                "timestamp": s.recorded_at.timestamp(),
                "cpu": s.cpu, "memory": s.memory, "latency": s.latency,
                "risk_score": s.risk_score, "risk_level": s.risk_level,
            }
            for s in samples
        ]
    }


@app.get("/api/pool/status")
async def get_pool_status(session: AsyncSession = Depends(get_session)):
    status = worker_pool.get_status()
    status["scope"] = "api"
    status["engine"] = await repo.get_state(session, "pool_status", {}) or None
    return status


@app.get("/api/incidents")
async def get_incidents(session: AsyncSession = Depends(get_session)):
    summary = await repo.incident_summary(session)
    history = await repo.incident_history(session, limit=10)
    return {"summary": summary, "incidents": [i.as_dict() for i in history]}


@app.get("/api/incidents/active")
async def get_active_incident(session: AsyncSession = Depends(get_session)):
    active = await repo.active_incident(session)
    return {"active_incident": active.as_dict() if active else None}


# ─── Scenario report permalinks (harness run records) ──────────────────────

# Harness run records, volume-mounted read-only (see docker-compose.yml).
# Empty/missing dir simply yields an empty report list.
_REPORTS_DIR = os.getenv("WELTRIX_REPORTS_DIR", "/reports")
_REPORT_ID = re.compile(r"^[A-Za-z0-9_.-]+$")


@app.get("/api/reports")
async def list_reports():
    """Run records available as permalink reports, newest first."""
    if not os.path.isdir(_REPORTS_DIR):
        return {"reports": []}
    items = []
    for name in os.listdir(_REPORTS_DIR):
        if not name.endswith(".json") or name.endswith(".score.json"):
            continue
        path = os.path.join(_REPORTS_DIR, name)
        try:
            mtime = os.path.getmtime(path)
        except OSError:
            continue
        items.append({"id": name[:-5], "mtime": mtime})
    items.sort(key=lambda r: r["mtime"], reverse=True)
    return {"reports": items[:50]}


@app.get("/api/reports/{run_id}")
async def get_report(run_id: str):
    """One run record + its saved score, for the /#/report/<id> permalink."""
    if not _REPORT_ID.match(run_id):
        raise HTTPException(status_code=400, detail="invalid report id")
    record_path = os.path.join(_REPORTS_DIR, f"{run_id}.json")
    if not os.path.isfile(record_path):
        raise HTTPException(status_code=404, detail="report not found")
    with open(record_path, encoding="utf-8") as fh:
        record = json.load(fh)
    score = None
    score_path = os.path.join(_REPORTS_DIR, f"{run_id}.score.json")
    if os.path.isfile(score_path):
        with open(score_path, encoding="utf-8") as fh:
            score = json.load(fh)
    return {"record": record, "score": score}


# ─── Internal (scraper -> API) ─────────────────────────────────────────────

@app.post("/api/internal/update-status", dependencies=[Depends(require_internal_token)])
async def update_internal_status(data: dict,
                                 session: AsyncSession = Depends(get_session)):
    """Engine state snapshot. Persisted, so a restart does not lose it."""
    for key in ("model_status", "predictions", "scaler_status",
                "latest_metrics", "pool_status"):
        if key in data and data[key] is not None:
            await repo.set_state(session, key, data[key])

    if "risk_score" in data:
        model = await repo.get_state(session, "model_status", {})
        model["risk_score"] = data["risk_score"]
        await repo.set_state(session, "model_status", model)

    await session.commit()
    return {"status": "ok"}


@app.post("/api/internal/events", dependencies=[Depends(require_internal_token)])
async def publish_event(event: dict):
    """The one way an alert or action enters the system."""
    await bus.publish(event)
    return {"status": "published"}


# ─── Demo endpoints ────────────────────────────────────────────────────────

@app.get("/simulate-load")
def simulate_load():
    if not settings.enable_demo_endpoints:
        raise HTTPException(status_code=404, detail="demo endpoints disabled")
    delay = random.uniform(0.1, 0.5)
    if random.random() > 0.8:
        delay += random.uniform(1.0, 2.0)
    surge_size = random.randint(60, 120)
    worker_pool.add_load(surge_size)
    time.sleep(delay)
    return {
        "status": "success",
        "simulated_delay_seconds": round(delay, 3),
        "traffic_surge": surge_size,
        "pool_utilization": f"{worker_pool.utilization * 100:.1f}%",
        "load_shedding_active": worker_pool.load_shedding_active,
    }


@app.get("/simulate-error")
def simulate_error():
    if not settings.enable_demo_endpoints:
        raise HTTPException(status_code=404, detail="demo endpoints disabled")
    if random.random() > 0.5:
        return Response(status_code=500, content="Simulated Internal Server Error")
    return {"status": "ok"}
