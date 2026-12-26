"""Weltrix-AI eval harness — layer 1, the victim service.

A deliberately hurtable FastAPI app that runs as its own process. Weltrix never
imports it; it only sees it through Prometheus. The harness switches faults on
and off over HTTP, so the harness owns the exact start/end timestamps that
become the ground-truth labels.

Metric names match backend/api/main.py on purpose, so the PromQL already in
backend/metrics_ingestion/scraper.py works unchanged when Prometheus is pointed
at this target instead of the product API.

Run:    .venv/bin/python -m uvicorn harness.victim.victim:app --port 8100
Scrape: GET /metrics      Drive load: GET /work      Control: POST /fault
"""
import asyncio
import math
import os
import random
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager

import psutil
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from prometheus_client import Counter, Gauge, Histogram, make_asgi_app

BASE_DUTY = float(os.getenv("VICTIM_BASE_DUTY", "0.15"))
# RSS is reported as a percentage of this budget, not of host RAM: a 200 MB leak
# is invisible as a fraction of a 32 GB laptop. Phase 2 should set this to the
# container's mem_limit so the percentage means the same thing in Docker.
MEM_BUDGET_MB = float(os.getenv("VICTIM_MEM_BUDGET_MB", "512"))
CHUNK = 1024 * 1024

# shortcut: cpu_duty and request load both hold the GIL, so they share one core.
# A scenario that varies rps AND cpu_duty together produces numbers that are not
# comparable across runs. Within one scenario vary at most one of them: the
# traffic-spike shape varies rps at cpu_duty=0, a CPU-saturation shape would
# vary cpu_duty at constant rps. Upgrade to a
# subprocess burner only when a scenario needs both to vary, or needs genuine
# multi-core saturation — note that doing so also breaks the CPU gauge below,
# which reads this process only and would have to sum psutil children.
FAULT = {"cpu_duty": 0.0, "leak_mb_per_s": 0.0, "latency_ms": 0.0, "error_rate": 0.0}

# Module level on purpose: a local allocation is freed on return and leaks
# nothing. Note for whoever reads the recovery numbers later — releasing these
# chunks does not guarantee RSS falls back, because the allocator may keep the
# arena mapped. Measured here (macOS, CPython 3.15, 1 MB chunks) RSS did return,
# 149 MB -> 84 MB; under a different allocator or chunk size it may not. Do not
# score flat RSS after a leak ends as a failed recovery without checking which
# behaviour the run actually had.
_LEAK: list[bytearray] = []
_HOT = deque(maxlen=512)  # bounded per-request cache: traffic itself costs memory
_PROC = psutil.Process()
_POOL = ThreadPoolExecutor(max_workers=4)

REQUEST_COUNT = Counter("app_requests_total", "Total app requests",
                        ["method", "endpoint", "status"])
REQUEST_LATENCY = Histogram("app_request_latency_seconds", "Request latency", ["endpoint"])
CPU_USAGE = Gauge("app_cpu_usage_percent", "Current CPU usage percentage")
MEM_USAGE = Gauge("app_memory_usage_percent", "RSS as percent of the victim's memory budget")
MEM_RSS = Gauge("app_memory_rss_bytes", "Resident set size in bytes")


def _spin(seconds: float) -> None:
    end = time.perf_counter() + seconds
    while time.perf_counter() < end:
        pass


def _baseline_duty() -> float:
    """Background work. Deliberately not flat: a constant baseline collapses the
    z-score denominator toward its floor and fakes a superhuman detector."""
    return BASE_DUTY * (1 + 0.35 * math.sin(time.time() / 20)) + random.gauss(0, 0.02)


def _burn_loop() -> None:
    """CPU burn runs here, never inline on the event loop: if the loop blocks,
    /fault stops answering and the rig cannot be turned off mid-scenario, which
    is worse than the slight unrealism of burning on a worker thread.
    Tradeoff: the GIL caps this process near one core, so cpu_duty is the duty
    cycle of a single core rather than true multi-core saturation."""
    while True:
        duty = max(0.02, min(1.0, _baseline_duty() + FAULT["cpu_duty"]))
        _spin(0.1 * duty)
        time.sleep(0.1 * (1.0 - duty))


async def _sample() -> None:
    _PROC.cpu_percent()  # first call primes the interval and always returns 0.0
    while True:
        await asyncio.sleep(1.0)
        for _ in range(int(FAULT["leak_mb_per_s"])):
            buf = bytearray(CHUNK)
            buf[::4096] = bytes(CHUNK // 4096)  # touch each page or RSS stays lazy
            _LEAK.append(buf)
        rss = _PROC.memory_info().rss
        CPU_USAGE.set(min(100.0, _PROC.cpu_percent()))
        MEM_RSS.set(rss)
        MEM_USAGE.set(100.0 * rss / (MEM_BUDGET_MB * CHUNK))


@asynccontextmanager
async def lifespan(app: FastAPI):
    threading.Thread(target=_burn_loop, daemon=True).start()
    task = asyncio.create_task(_sample())
    yield
    task.cancel()


app = FastAPI(title="Weltrix harness victim", lifespan=lifespan)
app.mount("/metrics", make_asgi_app())


@app.middleware("http")
async def monitor_requests(request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    path = request.url.path
    # Scrapes and health checks are not offered traffic. Counting them would
    # dilute the average-latency query the detector reads and shrink the very
    # fault signal this rig exists to measure.
    if path not in ("/healthz",) and not path.startswith("/metrics"):
        REQUEST_COUNT.labels(request.method, path, response.status_code).inc()
        REQUEST_LATENCY.labels(path).observe(time.perf_counter() - start)
    return response


@app.get("/work")
async def work():
    """The endpoint the load generator hits."""
    if random.random() < FAULT["error_rate"]:
        return JSONResponse({"error": "injected"}, status_code=500)
    if FAULT["latency_ms"]:
        # Sleeping, not spinning: dependency slowdown must raise latency while
        # CPU stays flat, which is the whole point of that scenario.
        await asyncio.sleep(FAULT["latency_ms"] / 1000.0)
    await asyncio.get_running_loop().run_in_executor(_POOL, _spin, 0.003)
    _HOT.append(bytearray(64 * 1024))
    return {"ok": True}


@app.get("/healthz")
async def healthz():
    return {"status": "ok"}


@app.get("/fault")
async def get_fault():
    return {"fault": FAULT, "leak_mb": len(_LEAK), "ts": time.time()}


@app.post("/fault")
async def set_fault(patch: dict):
    """Partial update. The returned ts is the victim's clock — the harness should
    label fault start/end with it rather than its own, so the two agree."""
    unknown = set(patch) - set(FAULT)
    if unknown:
        raise HTTPException(400, f"unknown fault keys: {sorted(unknown)}")
    FAULT.update({k: float(v) for k, v in patch.items()})
    return {"fault": FAULT, "ts": time.time()}


@app.post("/fault/clear")
async def clear_fault():
    released = len(_LEAK)
    FAULT.update({k: 0.0 for k in FAULT})
    _LEAK.clear()
    _HOT.clear()  # cold cache: every scenario starts from the same memory state
    return {"fault": FAULT, "released_mb": released, "ts": time.time()}
