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

PROMETHEUS_URL = "http://localhost:9090/api/v1/query"
WEBSOCKET_URL = "ws://localhost:8000/ws/internal/alerts"

detector = AnomalyDetector()

def fetch_metric(query):
    """Query Prometheus for the latest value of a metric."""
    try:
        response = requests.get(PROMETHEUS_URL, params={"query": query})
        data = response.json()
        if data["status"] == "success" and data["data"]["result"]:
            # Value is [timestamp, "metric_string_value"]
            return float(data["data"]["result"][0]["value"][1])
        return 0.0
    except Exception as e:
        print(f"Error fetching {query}: {e}")
        return 0.0

async def analyze_and_alert():
    """Main loop: Scrape Prometheus, run ML Model, send WebSocket alert if needed."""
    
    while True:
        try:
            # 1. Scrape current metrics
            cpu = fetch_metric("app_cpu_usage_percent")
            memory = fetch_metric("app_memory_usage_percent")
            
            # For latency we grab the average over the last 1 minute using rate/histogram
            latency_query = 'rate(app_request_latency_seconds_sum[1m]) / rate(app_request_latency_seconds_count[1m])'
            latency = fetch_metric(latency_query)
            if str(latency) == 'nan':
                latency = 0.0

            print(f"Scraped | CPU: {cpu:.2f}% | Mem: {memory:.2f}% | Latency: {latency:.4f}s")

            # 2. Run ML Anomaly Detection
            result = detector.evaluate(cpu, memory, latency)

            # 3. Publish to WebSocket if Anomaly is detected
            if result["anomaly"]:
                payload = {
                    "time": time.strftime("%H:%M:%S"),
                    "risk_level": result["risk_level"],
                    "metrics": {"cpu": cpu, "memory": memory, "latency": latency},
                    "message": " | ".join(result["reasons"])
                }
                print(f"ANOMALY DETECTED! Sending Alert: {payload}")
                
                try:
                    async with websockets.connect(WEBSOCKET_URL) as ws:
                        await ws.send(json.dumps(payload))
                except Exception as e:
                    print(f"Could not connect to WebSocket Alerts API: {e}")

        except Exception as e:
            print(f"Ingestion error: {e}")

        # Wait 5 seconds before next scrape
        await asyncio.sleep(5)

if __name__ == "__main__":
    print("Starting AstraOps Metrics Ingestion & ML Service...")
    time.sleep(2) # Give Prometheus time to wake up if starting simultaneously
    asyncio.run(analyze_and_alert())
