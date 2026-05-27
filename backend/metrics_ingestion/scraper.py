import time
import requests
import json
import asyncio
import websockets
import sys
import os

# Append parent dir so we can import the ML engine
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ml_engine.anomaly_detector import AnomalyDetector
from ml_engine.predictor import MetricsPredictor
from automation.scaler import AutoScaler

PROMETHEUS_URL = os.environ.get("PROMETHEUS_URL", "http://localhost:9090/api/v1/query")
WEBSOCKET_URL = os.environ.get("WEBSOCKET_URL", "ws://localhost:8000/ws/internal/alerts")
API_URL = os.environ.get("API_URL", "http://localhost:8000")

detector = AnomalyDetector()
predictor = MetricsPredictor()
scaler = AutoScaler()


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


def push_status_update(model_status, predictions, scaler_status, risk_score, metrics):
    """Push internal state to the API for REST endpoint serving."""
    try:
        requests.post(f"{API_URL}/api/internal/update-status", json={
            "model_status": model_status,
            "predictions": predictions,
            "scaler_status": scaler_status,
            "risk_score": risk_score,
            "latest_metrics": metrics
        }, timeout=3)
    except Exception as e:
        print(f"Could not push status update: {e}")


async def analyze_and_alert():
    """Main loop: Scrape Prometheus, run ML models, send alerts and actions."""
    cycle_count = 0

    while True:
        try:
            # 1. Scrape current metrics
            cpu = fetch_metric("app_cpu_usage_percent")
            memory = fetch_metric("app_memory_usage_percent")

            latency_query = 'rate(app_request_latency_seconds_sum[1m]) / rate(app_request_latency_seconds_count[1m])'
            latency = fetch_metric(latency_query)
            if str(latency) == 'nan' or latency == 0.0:
                latency = 0.01  # Small default to avoid div-by-zero issues

            print(f"[{cycle_count}] CPU: {cpu:.2f}% | Mem: {memory:.2f}% | Latency: {latency:.4f}s")

            # 2. Run ML Anomaly Detection (upgraded 3-model system)
            result = detector.evaluate(cpu, memory, latency)

            # 3. Update predictor
            predictor.update(cpu, memory, latency)
            predictions = predictor.predict()

            # 4. Run automation scaler
            action = scaler.evaluate(result)

            # 5. Push status to API for REST endpoints
            push_status_update(
                model_status=detector.get_status(),
                predictions=predictions,
                scaler_status=scaler.get_status(),
                risk_score=result.get("risk_score", 0),
                metrics={"cpu": cpu, "memory": memory, "latency": latency}
            )

            # 6. Send WebSocket alert if anomaly detected
            if result["anomaly"]:
                payload = {
                    "type": "alert",
                    "time": time.strftime("%H:%M:%S"),
                    "risk_level": result["risk_level"],
                    "risk_score": result["risk_score"],
                    "metrics": {"cpu": cpu, "memory": memory, "latency": latency},
                    "message": " | ".join(result["reasons"]),
                    "models": result["models"]
                }
                print(f"  ANOMALY [{result['risk_level']}] Score: {result['risk_score']} — {payload['message']}")

                try:
                    async with websockets.connect(WEBSOCKET_URL) as ws:
                        await ws.send(json.dumps(payload))
                except Exception as e:
                    print(f"  WebSocket alert send failed: {e}")

            # 7. Send automation action if triggered
            if action and action["action"] != "cooldown":
                action_payload = {
                    "type": "action",
                    "time": time.strftime("%H:%M:%S"),
                    **action
                }
                print(f"  ACTION: {action['message']}")

                try:
                    async with websockets.connect(WEBSOCKET_URL) as ws:
                        await ws.send(json.dumps(action_payload))
                except Exception as e:
                    print(f"  WebSocket action send failed: {e}")

            cycle_count += 1

        except Exception as e:
            print(f"Ingestion error: {e}")

        await asyncio.sleep(5)


if __name__ == "__main__":
    print("Starting AstraOps AI — Metrics Ingestion & ML Service...")
    print(f"  Prometheus: {PROMETHEUS_URL}")
    print(f"  WebSocket:  {WEBSOCKET_URL}")
    print(f"  API:        {API_URL}")
    time.sleep(3)  # Give other services time to start
    asyncio.run(analyze_and_alert())
