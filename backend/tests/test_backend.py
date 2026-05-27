"""AstraOps AI — Backend Test Suite"""
import sys, os, random, warnings
warnings.filterwarnings('ignore')
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

PASS = 0
FAIL = 0

def t(name, cond, detail=''):
    global PASS, FAIL
    if cond:
        print(f"  + {name}")
        PASS += 1
    else:
        print(f"  X {name} -- {detail}")
        FAIL += 1

# ═══ AnomalyDetector ═══
print("=== AnomalyDetector ===")
from ml_engine.anomaly_detector import AnomalyDetector

d = AnomalyDetector()
t("Init state", d.is_trained == False and d.total_evaluations == 0)

for i in range(25):
    r = d.evaluate(30 + random.uniform(-2, 2), 50, 0.1)
t("Trains after 25pts", d.is_trained)
t("Normal = no anomaly", r["anomaly"] == False)

r = d.evaluate(95, 88, 3.5)
t("Spike = anomaly", r["anomaly"])
t("Score > 0", r["risk_score"] > 0)
t("Has reasons", len(r["reasons"]) > 0)
t("Score 0-100", 0 <= r["risk_score"] <= 100)
t("Level is HIGH or CRITICAL", r["risk_level"] in ["HIGH", "CRITICAL"])

# Latency z-score
d2 = AnomalyDetector()
for i in range(15):
    d2.evaluate(30, 50, 0.05)
r2 = d2.evaluate(30, 50, 2.5)
t("Latency spike caught", r2["models"]["zscore"] or r2["models"]["spike"])

# Status
st = d.get_status()
t("Status keys", all(k in st for k in ["data_points", "is_trained", "confidence", "models_active"]))

# Bounded history
d3 = AnomalyDetector(max_history=50)
for i in range(100):
    d3.evaluate(random.uniform(20, 40), 50, 0.1)
t("History bounded", len(d3.history) <= 50)

# ═══ Predictor ═══
print("\n=== MetricsPredictor ===")
from ml_engine.predictor import MetricsPredictor

p = MetricsPredictor()
t("Insufficient data", p.predict()["risk_forecast"] == "INSUFFICIENT_DATA")

for i in range(20):
    p.update(30 + i * 0.5, 50, 0.1 + i * 0.005)
r = p.predict()
t("5 predictions", len(r["predictions"]) == 5)
t("Structure ok", all(k in r["predictions"][0] for k in ["cpu", "memory", "latency"]))
c = r["predictions"][0]["cpu"]
t("Band ordered", c["lower"] <= c["value"] <= c["upper"])

p2 = MetricsPredictor()
for i in range(20):
    p2.update(30 + i * 3, 50, 0.1 + i * 0.1)
r2 = p2.predict()
t("Rising trend", r2["risk_forecast"] in ["RISING", "SPIKE_EXPECTED"])

p3 = MetricsPredictor()
for i in range(20):
    p3.update(30, 50, 0.1)
t("Stable trend", p3.predict()["risk_forecast"] == "STABLE")

# ═══ AutoScaler ═══
print("\n=== AutoScaler ===")
from automation.scaler import AutoScaler

s = AutoScaler()
t("LOW at min = None", s.evaluate({"risk_level": "LOW", "risk_score": 10, "reasons": []}) is None)

s2 = AutoScaler()
a = s2.evaluate({"risk_level": "HIGH", "risk_score": 65, "reasons": ["x"]})
t("HIGH = +1", a["action"] == "scale_up" and a["to_replicas"] == 3)
t("Cooldown blocks", s2.evaluate({"risk_level": "CRITICAL", "risk_score": 90, "reasons": []})["action"] == "cooldown")

s3 = AutoScaler()
a3 = s3.evaluate({"risk_level": "CRITICAL", "risk_score": 90, "reasons": []})
t("CRITICAL = +2", a3["to_replicas"] == 4)

s4 = AutoScaler()
t("MEDIUM = health_check", s4.evaluate({"risk_level": "MEDIUM", "risk_score": 45, "reasons": []})["action"] == "health_check")

s5 = AutoScaler()
s5.current_replicas = 5
s5.cooldown_until = 0
low_eval = {"risk_level": "LOW", "risk_score": 5, "reasons": []}
s5.evaluate(low_eval)  # streak=1
s5.evaluate(low_eval)  # streak=2
a5 = s5.evaluate(low_eval)  # streak=3 → scale_down
t("Scale down on LOW (3 cycles)", a5["action"] == "scale_down" and a5["to_replicas"] == 4)

# ═══ Scraper ═══
print("\n=== Scraper ===")
from metrics_ingestion.scraper import detector, predictor, scaler, fetch_metric
t("Imports ok", True)
t("Prom fallback = 0.0", fetch_metric("nonexistent") == 0.0)

# ═══ API ═══
print("\n=== API Routes ===")
from api.main import app
routes = [r.path for r in app.routes]
t("/api/predictions", "/api/predictions" in routes)
t("/api/model/status", "/api/model/status" in routes)
t("/api/scaler/status", "/api/scaler/status" in routes)
t("/ws/internal/alerts", "/ws/internal/alerts" in routes)
t("/ws/metrics/stream", "/ws/metrics/stream" in routes)
t("/simulate-load", "/simulate-load" in routes)
t("/simulate-error", "/simulate-error" in routes)
t("/api/internal/update-status", "/api/internal/update-status" in routes)

# ═══ Results ═══
print(f"\n{'=' * 40}")
print(f"  RESULTS: {PASS} passed, {FAIL} failed")
print(f"{'=' * 40}")
sys.exit(1 if FAIL > 0 else 0)
