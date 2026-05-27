from fastapi import FastAPI, Response, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import make_asgi_app, Counter, Gauge, Histogram
from typing import List
import psutil
import time
import random
import json
import asyncio

app = FastAPI(title="AstraOps AI API")

# CORS for frontend dev server
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ConnectionManager:
    def __init__(self):
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

    async def broadcast(self, message: str):
        disconnected = []
        for connection in self.active_connections:
            try:
                await connection.send_text(message)
            except Exception:
                disconnected.append(connection)
        for conn in disconnected:
            self.disconnect(conn)


alert_manager = ConnectionManager()
metrics_manager = ConnectionManager()

# Prometheus Metrics
REQUEST_COUNT = Counter("app_requests_total", "Total app requests by method and endpoint", ["method", "endpoint"])
REQUEST_LATENCY = Histogram("app_request_latency_seconds", "Request latency", ["endpoint"])
CPU_USAGE = Gauge("app_cpu_usage_percent", "Current CPU usage percentage")
MEM_USAGE = Gauge("app_memory_usage_percent", "Current memory usage percentage")

# Add prometheus asgi middleware to route /metrics
metrics_app = make_asgi_app()
app.mount("/metrics", metrics_app)

# Shared state for model status and predictions (updated by scraper via internal API)
model_status = {}
current_predictions = {}
scaler_status = {}


@app.middleware("http")
async def monitor_requests(request, call_next):
    start_time = time.time()

    # Update system level metrics
    CPU_USAGE.set(psutil.cpu_percent())
    MEM_USAGE.set(psutil.virtual_memory().percent)

    response = await call_next(request)

    process_time = time.time() - start_time
    REQUEST_COUNT.labels(method=request.method, endpoint=request.url.path).inc()
    REQUEST_LATENCY.labels(endpoint=request.url.path).observe(process_time)

    return response


# ─── WebSocket: Alert Stream (from ML engine to frontends) ─────────────────

@app.websocket("/ws/internal/alerts")
async def websocket_alerts(websocket: WebSocket):
    await alert_manager.connect(websocket)
    try:
        while True:
            data = await websocket.receive_text()
            # Broadcast alert to all frontend connections
            await alert_manager.broadcast(data)
    except WebSocketDisconnect:
        alert_manager.disconnect(websocket)
    except Exception:
        alert_manager.disconnect(websocket)


# ─── WebSocket: Metrics Stream (live data to frontend charts) ──────────────

# Shared latest metrics (updated by scraper via /api/internal/update-status)
latest_metrics = {"cpu": 0, "memory": 0, "latency": 0}


@app.websocket("/ws/metrics/stream")
async def websocket_metrics(websocket: WebSocket):
    await metrics_manager.connect(websocket)
    try:
        while True:
            cpu = psutil.cpu_percent()
            memory = psutil.virtual_memory().percent
            # Use real latency from scraper if available, else measure from psutil
            latency = latest_metrics.get("latency", 0.0)
            payload = {
                "type": "metrics",
                "timestamp": time.time(),
                "cpu": cpu,
                "memory": memory,
                "latency": latency,
                "risk_score": model_status.get("risk_score", 0)
            }
            await websocket.send_text(json.dumps(payload))
            await asyncio.sleep(2)
    except WebSocketDisconnect:
        metrics_manager.disconnect(websocket)
    except Exception:
        metrics_manager.disconnect(websocket)


# ─── REST Endpoints ────────────────────────────────────────────────────────

@app.get("/")
def read_root():
    return {"status": "ok", "message": "AstraOps AI Engine is running."}


@app.get("/api/predictions")
def get_predictions():
    return current_predictions if current_predictions else {
        "predictions": [],
        "risk_forecast": "INSUFFICIENT_DATA",
        "steps_ahead": 0
    }


@app.get("/api/model/status")
def get_model_status():
    return model_status if model_status else {
        "data_points": 0,
        "is_trained": False,
        "confidence": "Low",
        "models_active": []
    }


@app.get("/api/scaler/status")
def get_scaler_status():
    return scaler_status if scaler_status else {
        "current_replicas": 2,
        "cooldown_active": False,
        "recent_actions": []
    }


@app.post("/api/internal/update-status")
async def update_internal_status(data: dict):
    """Internal endpoint for scraper to push model state updates."""
    global model_status, current_predictions, scaler_status, latest_metrics
    if "model_status" in data:
        model_status = data["model_status"]
    if "predictions" in data:
        current_predictions = data["predictions"]
    if "scaler_status" in data:
        scaler_status = data["scaler_status"]
    if "risk_score" in data:
        model_status["risk_score"] = data["risk_score"]
    if "latest_metrics" in data:
        latest_metrics = data["latest_metrics"]
    return {"status": "ok"}


@app.get("/simulate-load")
def simulate_load():
    """Endpoint that occasionally takes longer to mimic load spikes."""
    delay = random.uniform(0.1, 0.5)
    if random.random() > 0.8:
        delay += random.uniform(1.0, 2.0)

    time.sleep(delay)
    return {"status": "success", "simulated_delay_seconds": round(delay, 3)}


@app.get("/simulate-error")
def simulate_error():
    """Endpoint to trigger errors to test error rate variations."""
    if random.random() > 0.5:
        return Response(status_code=500, content="Simulated Internal Server Error")
    return {"status": "ok"}
