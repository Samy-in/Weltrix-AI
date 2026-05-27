import time
import requests
import json
import asyncio
import websockets
import sys
import os
import random
import math

# Append parent dir so we can import the ML engine
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ml_engine.anomaly_detector import AnomalyDetector
from ml_engine.predictor import MetricsPredictor
from automation.scaler import AutoScaler
from automation.worker_pool import WorkerPool
from automation.incident_manager import IncidentManager

PROMETHEUS_URL = os.environ.get("PROMETHEUS_URL", "http://localhost:9090/api/v1/query")
WEBSOCKET_URL = os.environ.get("WEBSOCKET_URL", "ws://localhost:8000/ws/internal/alerts")
API_URL = os.environ.get("API_URL", "http://localhost:8000")
SIMULATION_MODE = os.environ.get("SIMULATION_MODE", "true").lower() == "true"
SCRAPER_INTERVAL = int(os.environ.get("SCRAPER_INTERVAL", "5"))

# Shared instances
worker_pool = WorkerPool(min_workers=2, max_workers=8)
incident_manager = IncidentManager()
detector = AnomalyDetector()
predictor = MetricsPredictor()
scaler = AutoScaler(worker_pool=worker_pool)


# ─── Fallback Data Simulator ──────────────────────────────────────────────

class MetricsSimulator:
    """Generates realistic simulated metrics when Prometheus is unavailable.
    Simulates a live system with baseline activity and occasional spikes
    (mimics traffic patterns like Flipkart Big Billion Days).
    """

    def __init__(self):
        self._cpu_base = 30.0
        self._mem_base = 45.0
        self._latency_base = 0.04
        self._tick = 0
        self._spike_active = False
        self._spike_remaining = 0

    def generate(self):
        """Produce one tick of simulated metrics."""
        self._tick += 1

        # Occasionally trigger a spike (every ~40 ticks on average)
        if not self._spike_active and random.random() < 0.025:
            self._spike_active = True
            self._spike_remaining = random.randint(5, 12)

        if self._spike_active:
            self._spike_remaining -= 1
            if self._spike_remaining <= 0:
                self._spike_active = False

        # Baseline with noise
        cpu_noise = random.gauss(0, 2.5)
        mem_noise = random.gauss(0, 1.5)
        lat_noise = random.gauss(0, 0.005)

        # Sinusoidal daily pattern (compressed to ~200 ticks per "day")
        daily_factor = 1 + 0.15 * math.sin(self._tick * 0.03)

        if self._spike_active:
            # Traffic spike — simulate Big Billion Day style surge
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


def fetch_metric(query):
    """Query Prometheus for the latest value of a metric."""
    try:
        response = requests.get(PROMETHEUS_URL, params={"query": query}, timeout=5)
        data = response.json()
        if data["status"] == "success" and data["data"]["result"]:
            return float(data["data"]["result"][0]["value"][1])
        return 0.0
    except Exception as e:
        print(f"Error fetching {query}: {e}")
        return 0.0


def fetch_metrics_or_simulate():
    """Try Prometheus first; fall back to simulator if unavailable."""
    cpu = fetch_metric("app_cpu_usage_percent")
    memory = fetch_metric("app_memory_usage_percent")

    latency_query = 'rate(app_request_latency_seconds_sum[1m]) / rate(app_request_latency_seconds_count[1m])'
    latency = fetch_metric(latency_query)

    # If all metrics are zero, Prometheus is likely unreachable
    if cpu == 0.0 and memory == 0.0 and latency == 0.0:
        if SIMULATION_MODE:
            cpu, memory, latency = simulator.generate()
            return cpu, memory, latency, True  # simulated=True
        # Not in sim mode — return zeros
        return 0.0, 0.0, 0.01, False

    if str(latency) == 'nan' or latency == 0.0:
        latency = 0.01

    return cpu, memory, latency, False


def push_status_update(model_status, predictions, scaler_status, risk_score, metrics,
                       pool_status, incident_active):
    """Push internal state to the API for REST endpoint serving."""
    try:
        requests.post(f"{API_URL}/api/internal/update-status", json={
            "model_status": model_status,
            "predictions": predictions,
            "scaler_status": scaler_status,
            "risk_score": risk_score,
            "latest_metrics": metrics,
            "pool_status": pool_status,
            "incident_active": incident_active
        }, timeout=3)
    except Exception as e:
        print(f"Could not push status update: {e}")


async def analyze_and_alert():
    """Main loop: Scrape/simulate metrics, run ML models, manage self-healing."""
    cycle_count = 0
    consecutive_low = 0

    while True:
        try:
            # 1. Get metrics (Prometheus or simulated)
            cpu, memory, latency, is_simulated = fetch_metrics_or_simulate()

            mode_tag = " [SIM]" if is_simulated else ""
            print(f"[{cycle_count}]{mode_tag} CPU: {cpu:.2f}% | Mem: {memory:.2f}% | Lat: {latency:.4f}s")

            # 2. Run ML Anomaly Detection
            result = detector.evaluate(cpu, memory, latency)

            # 3. Update predictor
            predictor.update(cpu, memory, latency)
            predictions = predictor.predict()

            # 4. Run automation scaler (now wired to worker pool)
            action = scaler.evaluate(result)

            # 5. Worker pool maintenance — drain queue each tick
            worker_pool.tick()

            # 6. Incident management
            risk_level = result.get("risk_level", "LOW")
            risk_score = result.get("risk_score", 0)

            if result["anomaly"] and not incident_manager.get_active():
                # Open new incident
                incident_manager.open_incident(
                    trigger_reason=" | ".join(result["reasons"]),
                    risk_level=risk_level,
                    risk_score=risk_score
                )
                print(f"  >>> INCIDENT OPENED — {risk_level} ({risk_score})")

            elif incident_manager.get_active():
                # Update active incident
                incident_manager.update_peak(risk_level, risk_score)

                if action and action["action"] == "scale_up":
                    incident_manager.add_phase("SCALING", action["message"])
                elif worker_pool.load_shedding_active:
                    incident_manager.add_phase("SHEDDING",
                        f"Load shedding active — pool at {worker_pool.utilization*100:.0f}%")

                # Check for recovery (2 consecutive LOW cycles)
                if risk_level == "LOW":
                    consecutive_low += 1
                    if consecutive_low >= 2:
                        resolved = incident_manager.close_incident()
                        if resolved:
                            print(f"  <<< INCIDENT RESOLVED in {resolved['duration_seconds']}s")
                        consecutive_low = 0
                else:
                    consecutive_low = 0
            else:
                consecutive_low = 0

            # 7. Push all state to API
            push_status_update(
                model_status=detector.get_status(),
                predictions=predictions,
                scaler_status=scaler.get_status(),
                risk_score=risk_score,
                metrics={"cpu": cpu, "memory": memory, "latency": latency},
                pool_status=worker_pool.get_status(),
                incident_active=incident_manager.get_active()
            )

            # 8. Send WebSocket alert if anomaly detected
            if result["anomaly"]:
                payload = {
                    "type": "alert",
                    "time": time.strftime("%H:%M:%S"),
                    "risk_level": result["risk_level"],
                    "risk_score": result["risk_score"],
                    "metrics": {"cpu": cpu, "memory": memory, "latency": latency},
                    "message": " | ".join(result["reasons"]),
                    "models": result["models"],
                    "load_shedding": worker_pool.load_shedding_active,
                    "simulated": is_simulated
                }
                print(f"  ANOMALY [{result['risk_level']}] Score: {result['risk_score']} — {payload['message']}")

                try:
                    async with websockets.connect(WEBSOCKET_URL) as ws:
                        await ws.send(json.dumps(payload))
                except Exception as e:
                    print(f"  WebSocket alert send failed: {e}")

            # 9. Send automation action if triggered
            if action and action["action"] not in ("cooldown",):
                action_payload = {
                    "type": "action",
                    "time": time.strftime("%H:%M:%S"),
                    "pool_workers": worker_pool.current_workers,
                    "pool_utilization": f"{worker_pool.utilization*100:.0f}%",
                    **action
                }
                print(f"  ACTION: {action['message']} | Pool: {worker_pool.current_workers} workers")

                try:
                    async with websockets.connect(WEBSOCKET_URL) as ws:
                        await ws.send(json.dumps(action_payload))
                except Exception as e:
                    print(f"  WebSocket action send failed: {e}")

            cycle_count += 1

        except Exception as e:
            print(f"Ingestion error: {e}")

        await asyncio.sleep(SCRAPER_INTERVAL)


if __name__ == "__main__":
    print("Starting Weltrix AI — Metrics Ingestion & Self-Healing Engine...")
    print(f"  Prometheus: {PROMETHEUS_URL}")
    print(f"  WebSocket:  {WEBSOCKET_URL}")
    print(f"  API:        {API_URL}")
    print(f"  Simulation: {'ON' if SIMULATION_MODE else 'OFF'}")
    print(f"  Interval:   {SCRAPER_INTERVAL}s")
    time.sleep(3)  # Give other services time to start
    asyncio.run(analyze_and_alert())
