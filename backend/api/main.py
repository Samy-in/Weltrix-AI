from fastapi import FastAPI, Response, WebSocket, WebSocketDisconnect
from prometheus_client import make_asgi_app, Counter, Gauge, Histogram
from typing import List
import psutil
import time
import random

app = FastAPI(title="AstraOps API Phase 2")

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
        for connection in self.active_connections:
            await connection.send_text(message)

manager = ConnectionManager()

# Prometheus Metrics
REQUEST_COUNT = Counter("app_requests_total", "Total app requests by method and endpoint", ["method", "endpoint"])
REQUEST_LATENCY = Histogram("app_request_latency_seconds", "Request latency", ["endpoint"])
CPU_USAGE = Gauge("app_cpu_usage_percent", "Current CPU usage percentage")
MEM_USAGE = Gauge("app_memory_usage_percent", "Current memory usage percentage")

# Add prometheus asgi middleware to route /metrics
metrics_app = make_asgi_app()
app.mount("/metrics", metrics_app)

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

@app.websocket("/ws/internal/alerts")
async def websocket_alerts(websocket: WebSocket):
    await manager.connect(websocket)
    try:
        while True:
            # We expect the ingestion scraper to send JSON string alerts
            data = await websocket.receive_text()
            print(f"Alert received from ML Engine: {data}")
            # Broadcast the alert to the Frontend Dashboard
            await manager.broadcast(data)
    except WebSocketDisconnect:
        manager.disconnect(websocket)
    except Exception as e:
        print(f"WebSocket Error: {e}")
        manager.disconnect(websocket)


@app.get("/")
def read_root():
    return {"status": "ok", "message": "AstraOps Observability API is running."}

@app.get("/simulate-load")
def simulate_load():
    """Endpoint that occasionally takes longer and generates random logic to mimic load"""
    delay = random.uniform(0.1, 0.5)
    if random.random() > 0.8:
        delay += random.uniform(1.0, 2.0)  # Simulated anomoly/spike
        
    time.sleep(delay)
    
    return {"status": "success", "simulated_delay_seconds": delay}

@app.get("/simulate-error")
def simulate_error():
    """Endpoint to trigger errors to test error rate variations"""
    if random.random() > 0.5:
        return Response(status_code=500, content="Simulated Internal Server Error")
    return {"status": "ok"}
