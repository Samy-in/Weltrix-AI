"""Weltrix AI — metrics ingestion and self-healing engine.

The single writer of engine state. Scrapes (or simulates) metrics, runs the ML
models, decides scaling, persists everything, and publishes alerts/actions to
the API for fan-out.

All I/O here is async: the previous version used blocking `requests` calls
inside the event loop, stalling it for up to 18s per 5s cycle.
"""
import asyncio
import math
import os
import random
import sys
import time

import httpx

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from automation.incident_manager import IncidentManager
from automation.scaler import AutoScaler
from automation.worker_pool import WorkerPool
from core import repository as repo
from core.config import get_settings
from core.db import init_db, session_scope
from core.logging import configure_logging
from ml_engine.anomaly_detector import AnomalyDetector
from ml_engine.predictor import MetricsPredictor

settings = get_settings()
log = configure_logging("scraper")

worker_pool = WorkerPool(min_workers=settings.worker_pool_min,
                         max_workers=settings.worker_pool_max)
incident_manager = IncidentManager()
if settings.detector_mode == "static":
    # Baseline comparison mode: fixed thresholds instead of the ensemble
    # (DETECTOR_MODE=static). Same evaluate()/get_status() contract.
    from ml_engine.static_detector import StaticThresholdDetector

    detector = StaticThresholdDetector()
else:
    detector = AnomalyDetector()
predictor = MetricsPredictor()

# Phase 3B, Path A: with K8S_DEPLOYMENT_NAME set, the AutoScaler's execution
# target is a real Deployment in a cluster; otherwise the in-process pool.
# The WorkerPool is constructed either way — it still owns load shedding and
# pool_status reporting.
if settings.k8s_deployment_name:
    from automation.k8s_actuator import K8sActuator

    _k8s_actuator = K8sActuator(
        settings.k8s_deployment_name,
        namespace=settings.k8s_deployment_namespace,
        kubeconfig=settings.k8s_kubeconfig,
    )
    scaler = AutoScaler(worker_pool=_k8s_actuator)
else:
    scaler = AutoScaler(worker_pool=worker_pool)

_headers = ({"X-Weltrix-Token": settings.internal_token}
            if settings.internal_token else {})


class MetricsSimulator:
    """Realistic simulated metrics for when Prometheus is unavailable.

    Baseline activity with a daily sinusoid and occasional traffic surges.
    """

    def __init__(self):
        self._cpu_base = 30.0
        self._mem_base = 45.0
        self._latency_base = 0.04
        self._tick = 0
        self._spike_active = False
        self._spike_remaining = 0

    def generate(self):
        self._tick += 1

        if not self._spike_active and random.random() < 0.025:
            self._spike_active = True
            self._spike_remaining = random.randint(5, 12)

        if self._spike_active:
            self._spike_remaining -= 1
            if self._spike_remaining <= 0:
                self._spike_active = False

        cpu_noise = random.gauss(0, 2.5)
        mem_noise = random.gauss(0, 1.5)
        lat_noise = random.gauss(0, 0.005)
        daily_factor = 1 + 0.15 * math.sin(self._tick * 0.03)

        if self._spike_active:
            spike_intensity = random.uniform(1.8, 3.5)
            cpu = min(98, self._cpu_base * spike_intensity + cpu_noise)
            memory = min(95, self._mem_base * 1.5 + mem_noise)
            latency = self._latency_base * spike_intensity * 2 + abs(lat_noise)
        else:
            cpu = max(5, self._cpu_base * daily_factor + cpu_noise)
            memory = max(20, self._mem_base * daily_factor + mem_noise)
            latency = max(0.005, self._latency_base * daily_factor + lat_noise)

        return round(cpu, 2), round(memory, 2), round(latency, 4)


simulator = MetricsSimulator()


async def fetch_metric(client: httpx.AsyncClient, query: str) -> float:
    try:
        response = await client.get(settings.prometheus_url,
                                    params={"query": query}, timeout=5)
        data = response.json()
        if data["status"] == "success" and data["data"]["result"]:
            return float(data["data"]["result"][0]["value"][1])
        return 0.0
    except Exception as exc:
        log.debug("prometheus_query_failed", query=query, error=str(exc))
        return 0.0


async def fetch_metrics_or_simulate(client: httpx.AsyncClient):
    """Try Prometheus first; fall back to the simulator if unreachable."""
    # sum() because the histogram is labelled by endpoint: without it the query
    # returns one series per endpoint and fetch_metric reads result[0], i.e. an
    # arbitrary endpoint's latency. Summed, this is the service's
    # request-weighted mean and always a single series.
    latency_query = ('sum(rate(app_request_latency_seconds_sum[1m])) / '
                     'sum(rate(app_request_latency_seconds_count[1m]))')
    cpu, memory, latency = await asyncio.gather(
        fetch_metric(client, "app_cpu_usage_percent"),
        fetch_metric(client, "app_memory_usage_percent"),
        fetch_metric(client, latency_query),
    )

    if cpu == 0.0 and memory == 0.0 and latency == 0.0:
        if settings.simulation_mode:
            cpu, memory, latency = simulator.generate()
            return cpu, memory, latency, True
        return 0.0, 0.0, 0.01, False

    if str(latency) == "nan" or latency == 0.0:
        latency = 0.01

    return cpu, memory, latency, False


async def push_status(client: httpx.AsyncClient, payload: dict) -> None:
    try:
        await client.post(f"{settings.api_url}/api/internal/update-status",
                          json=payload, headers=_headers, timeout=3)
    except Exception as exc:
        log.warning("status_push_failed", error=str(exc))


async def publish_event(client: httpx.AsyncClient, event: dict) -> None:
    """Publish an alert or action through the API's event bus."""
    try:
        await client.post(f"{settings.api_url}/api/internal/events",
                          json=event, headers=_headers, timeout=3)
    except Exception as exc:
        log.warning("event_publish_failed", kind=event.get("type"), error=str(exc))


async def analyze_and_alert():
    cycle_count = 0
    consecutive_low = 0

    async with httpx.AsyncClient() as client:
        while True:
            try:
                cpu, memory, latency, is_simulated = await fetch_metrics_or_simulate(client)

                result = detector.evaluate(cpu, memory, latency)
                predictor.update(cpu, memory, latency)
                predictions = predictor.predict()
                action = scaler.evaluate(result)
                worker_pool.tick()

                risk_level = result.get("risk_level", "LOW")
                risk_score = result.get("risk_score", 0)

                log.info("tick", cycle=cycle_count, cpu=round(cpu, 2),
                         memory=round(memory, 2), latency=round(latency, 4),
                         risk=risk_score, level=risk_level, simulated=is_simulated)

                # ── Persist sample + incident lifecycle ────────────────────
                async with session_scope() as session:
                    await repo.add_metric_sample(
                        session, cpu=cpu, memory=memory, latency=latency,
                        risk_score=risk_score, risk_level=risk_level,
                        is_simulated=is_simulated,
                    )

                    active = await repo.active_incident(session)

                    if result["anomaly"] and active is None:
                        trigger = " | ".join(result["reasons"])
                        await repo.open_incident(session, trigger=trigger,
                                                 risk_level=risk_level,
                                                 risk_score=risk_score)
                        log.warning("incident_opened", level=risk_level,
                                    score=risk_score, trigger=trigger)
                        consecutive_low = 0
                    elif active is not None:
                        await repo.update_peak(session, active, risk_level, risk_score)

                        if action and action["action"] == "scale_up":
                            await repo.add_phase(session, active, "SCALING",
                                                 action["message"])
                        elif worker_pool.load_shedding_active:
                            await repo.add_phase(
                                session, active, "SHEDDING",
                                f"Load shedding active — pool at "
                                f"{worker_pool.utilization * 100:.0f}%")

                        if risk_level == "LOW":
                            consecutive_low += 1
                            if consecutive_low >= 2:
                                resolved = await repo.close_incident(session, active)
                                log.info("incident_resolved", id=resolved.id,
                                         duration=resolved.duration_seconds)
                                consecutive_low = 0
                        else:
                            consecutive_low = 0
                    else:
                        consecutive_low = 0

                    if action:
                        await repo.record_action(session, action)

                    # Persist forecast points + resolve matured ones each
                    # cycle so accuracy (MAPE) can be computed later.
                    await repo.record_forecasts(session, predictions)
                    await repo.resolve_forecasts(session)

                    if cycle_count % 50 == 0:
                        await repo.prune_samples(session,
                                                 settings.metric_retention_rows)
                        await repo.prune_forecasts(session)

                # ── Report state ───────────────────────────────────────────
                await push_status(client, {
                    "model_status": detector.get_status(),
                    "predictions": predictions,
                    "scaler_status": scaler.get_status(),
                    "risk_score": risk_score,
                    "latest_metrics": {"cpu": cpu, "memory": memory,
                                       "latency": latency},
                    "pool_status": worker_pool.get_status(),
                })

                # ── Publish alert / action ─────────────────────────────────
                if result["anomaly"]:
                    await publish_event(client, {
                        "type": "alert",
                        "time": time.strftime("%H:%M:%S"),
                        "risk_level": result["risk_level"],
                        "risk_score": result["risk_score"],
                        "metrics": {"cpu": cpu, "memory": memory, "latency": latency},
                        "message": " | ".join(result["reasons"]),
                        "models": result["models"],
                        "load_shedding": worker_pool.load_shedding_active,
                        "simulated": is_simulated,
                    })

                if action and action["action"] != "cooldown":
                    await publish_event(client, {
                        "type": "action",
                        "time": time.strftime("%H:%M:%S"),
                        "pool_workers": worker_pool.current_workers,
                        "pool_utilization": f"{worker_pool.utilization * 100:.0f}%",
                        **action,
                    })

                cycle_count += 1

            except Exception:
                log.exception("ingestion_cycle_failed", cycle=cycle_count)

            await asyncio.sleep(settings.scraper_interval)


async def main():
    await init_db()
    log.info("scraper_started", prometheus=settings.prometheus_url,
             api=settings.api_url, simulation=settings.simulation_mode,
             interval=settings.scraper_interval)
    await asyncio.sleep(3)  # let the API come up
    await analyze_and_alert()


if __name__ == "__main__":
    asyncio.run(main())
