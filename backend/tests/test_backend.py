"""AstraOps AI — Backend Test Suite"""
import sys, os, random, time, warnings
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

# A sustained fault must not be absorbed into the detector's own reference.
# Latency values are the ones measured under Docker for a 45s 400ms fault; the
# rise is gradual because Prometheus averages over a 1m window.
QUIET_LAT = [0.0100, 0.0100, 0.0043, 0.0046, 0.0045, 0.0045, 0.0045, 0.0044, 0.0051, 0.0053]
FAULT_LAT = [0.0393, 0.1060, 0.1380, 0.1677, 0.1810, 0.2043, 0.2522, 0.2874,
             0.3314, 0.3294, 0.3306, 0.3112, 0.2617, 0.2265, 0.2142]
d4 = AnomalyDetector()
for lat in QUIET_LAT + QUIET_LAT:
    d4.evaluate(20, 50, lat)
sustained = [d4.evaluate(20, 50, lat)["anomaly"] for lat in FAULT_LAT]
# sustained[0] is the first fault sample, still under the +100ms gross margin.
t("Sustained fault stays flagged", all(sustained[1:]), f"{sustained}")
# ...and recovery still clears, or incidents would never resolve.
for lat in QUIET_LAT:
    r4 = d4.evaluate(20, 50, lat)
t("Recovery clears", r4["anomaly"] == False, f"{r4['risk_score']} {r4['reasons']}")

# A metric that merely drifts must NOT hold the reference: an ungated freeze
# latched this exact cpu swing (measured under Docker) into a 169s incident.
QUIET_CPU = [13.9, 13.0, 12.0, 9.9, 11.0, 11.0, 10.0, 10.0, 12.0, 13.0]
DRIFT_CPU = [15.0, 16.0, 17.0, 15.9, 17.9, 17.9, 20.0, 20.8, 20.9, 19.9,
             19.0, 19.0, 15.9, 18.9, 20.9]
d8 = AnomalyDetector()
for cpu in QUIET_CPU + QUIET_CPU:
    d8.evaluate(cpu, 50, 0.01)
drift = [d8.evaluate(cpu, 50, 0.01)["anomaly"] for cpu in DRIFT_CPU]
t("Slow drift does not latch", sum(drift) == 0, f"{drift}")

# The breach must clear the sigma threshold by an absolute margin too: on this
# cpu swing a 2-sigma excursion is routine, and a marginal breach alone used to
# open an incident (measured: 4 per 720s on a null run, all 0.36-1.12 points
# over). A real cpu fault arrives tens of points high and must still be caught.
d9 = AnomalyDetector()
for cpu in QUIET_CPU * 2:
    d9.evaluate(cpu, 50, 0.01)
t("Marginal cpu breach rejected", not d9.evaluate(14.5, 50, 0.01)["models"]["zscore"])
t("Gross cpu breach still caught", d9.evaluate(70, 50, 0.01)["models"]["zscore"])

# ...and the freeze is bounded, or a stale reference pins an incident open.
# cpu/memory held flat so only the latency breach can swing the verdict.
rnd = random.Random(5)
d7 = AnomalyDetector(freeze_limit=8)
for i in range(12):
    d7.evaluate(30, 50, 0.05 + rnd.uniform(-0.02, 0.02))
latched = [d7.evaluate(30, 50, 0.4)["anomaly"] for _ in range(30)]
t("Freeze bounded by freeze_limit",
  latched[:9] == [True] * 9 and not any(latched[-10:]), f"{latched}")

# Retrain gate must survive a saturated history window.
d5 = AnomalyDetector(max_history=60)
for i in range(60):
    d5.evaluate(30, 50, 0.1)
first = d5.train_count
for i in range(60):
    d5.evaluate(30, 50, 0.1)
t("Retrains on saturated history", d5.train_count > first, f"{first} -> {d5.train_count}")

# The scaler must be fitted and applied, not just constructed.
d6 = AnomalyDetector()
for i in range(40):
    d6.evaluate(random.uniform(10, 90), 50 + random.uniform(-1, 1), random.uniform(0.04, 0.06))
hit, score = d6.detect_isolation_forest_anomaly(50, 50, 0.5)
t("Forest pipeline scales at predict time",
  hasattr(d6.model[0], "mean_") and 0.0 <= score <= 1.0, f"{score}")

# Slow memory leak: ~+1.0 point/sample (1MB/s against the victim's 512MB
# budget at a 5s scrape) stays inside every point model's deadband and peaked
# at risk 27.9 on the measured leak run — the trend model exists for this.
rnd10 = random.Random(10)
d10 = AnomalyDetector()
for i in range(15):
    d10.evaluate(30, 50 + rnd10.uniform(-0.5, 0.5), 0.1)
leak = [d10.evaluate(30, 50 + i * 1.0, 0.1) for i in range(1, 14)]
t("Leak trend flagged", leak[-1]["models"]["trend"] and leak[-1]["anomaly"],
  f"{leak[-1]['risk_score']} {leak[-1]['reasons']}")

# The null run's warmup ramp (~+0.3/sample, request cache filling) must NOT
# trip the trend gate, or every cold start becomes an incident.
rnd11 = random.Random(11)
d11 = AnomalyDetector()
for i in range(15):
    d11.evaluate(30, 50 + rnd11.uniform(-0.5, 0.5), 0.1)
warm = [d11.evaluate(30, 50 + i * 0.3 + rnd11.uniform(-0.2, 0.2), 0.1) for i in range(1, 14)]
t("Warmup ramp not flagged", not any(r["models"]["trend"] for r in warm))

# A step is not a trend: one big jump has a single positive delta — that is
# the spike model's job, and riding the trend line would double-count it.
d12 = AnomalyDetector()
for i in range(15):
    d12.evaluate(30, 50, 0.1)
t("Step is not a trend", not d12.evaluate(30, 88, 0.1)["models"]["trend"])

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

# ═══ AutoScaler seams: decide / shield / execute ═══
print("\n=== AutoScaler seams ===")
from automation.scaler import Intent

# decide() is pure: same answer twice, no state touched, no pool needed.
s6 = AutoScaler()
s6.current_replicas = 4
crit = {"risk_level": "CRITICAL", "risk_score": 90, "reasons": ["cpu", "lat"]}
i1 = s6.decide(crit)
i2 = s6.decide(crit)
t("decide is repeatable", i1 == i2)
t("decide leaves replicas alone", s6.current_replicas == 4)
t("decide leaves streak alone", s6._low_streak == 0)
t("decide clamps to max", s6.decide({"risk_level": "CRITICAL", "reasons": []}).target_replicas == 6)
s6.current_replicas = 7
t("decide clamps at ceiling", s6.decide(crit).target_replicas == 8)

# decide() on LOW reports the next streak without storing it.
s7 = AutoScaler()
s7.current_replicas = 5
t("decide reports next streak", s7.decide(low_eval).low_streak == 1 and s7._low_streak == 0)

# shield() denies the three invariants that exist today.
s8 = AutoScaler()
t("shield allows a sane intent",
  s8.shield(Intent("scale_up", 2, 3)).allowed)
t("shield denies above max",
  s8.shield(Intent("scale_up", 2, 9)).reason == "above_max_replicas")
t("shield denies at max",
  s8.shield(Intent("scale_up", 8, 8)).reason == "at_max_replicas")
t("shield denies below min",
  s8.shield(Intent("scale_down", 3, 1)).reason == "below_min_replicas")
t("shield denies at min",
  s8.shield(Intent("scale_down", 2, 2)).reason == "at_min_replicas")
s8.cooldown_until = time.time() + 30
t("shield denies during cooldown",
  s8.shield(Intent("scale_up", 2, 3)).reason == "cooldown")
t("shield is pure", s8.current_replicas == 2 and not s8.action_history)

# execute() is the only seam that moves anything.
class _RecordingPool:
    def __init__(self): self.calls = []
    def scale_up(self, n): self.calls.append(("up", n))
    def scale_down(self, n): self.calls.append(("down", n))

s9 = AutoScaler(worker_pool=_RecordingPool())
s9.execute(Intent("scale_up", 2, 4, "r", "m", 30))
t("execute moves replicas", s9.current_replicas == 4)
t("execute sets cooldown", s9.cooldown_until > time.time())
t("execute drives the pool", s9.worker_pool.calls == [("up", 2)])
t("execute records history", len(s9.action_history) == 1)

t("default mode is enforce", AutoScaler().mode == "enforce")
s10 = AutoScaler(worker_pool=_RecordingPool(), mode="observe")
obs = s10.execute(Intent("scale_up", 2, 4, "r", "m", 30))
t("observe changes nothing",
  obs["to_replicas"] == 4 and s10.current_replicas == 2
  and not s10.worker_pool.calls and not s10.action_history)
s11 = AutoScaler(worker_pool=_RecordingPool(), mode="dry_run")
s11.execute(Intent("scale_up", 2, 4, "r", "m", 30))
t("dry_run skips the pool only",
  s11.current_replicas == 4 and not s11.worker_pool.calls)

# ═══ AutoScaler trajectory (behaviour frozen before the seam split) ═══
# Golden values were recorded by running the pre-refactor scaler; the split
# must reproduce them exactly. Cooldown is cleared between steps so the
# sequence (not the clock) is what is under test.
pool = _RecordingPool()
s12 = AutoScaler(worker_pool=pool)
traj = []
for lv in ["LOW", "HIGH", "CRITICAL", "LOW", "LOW", "LOW"]:
    s12.cooldown_until = 0
    a = s12.evaluate({"risk_level": lv, "risk_score": 50, "reasons": ["r1", "r2"]})
    traj.append(((a or {}).get("action"), s12.current_replicas, s12._low_streak))
t("Trajectory LOW/HIGH/CRITICAL/LOW×3", traj == [
    (None, 2, 1), ("scale_up", 3, 0), ("scale_up", 5, 0),
    (None, 5, 1), (None, 5, 2), ("scale_down", 4, 0)])
t("Trajectory pool calls", pool.calls == [("up", 1), ("up", 2), ("down", 1)])
t("Trajectory history", [h["action"] for h in s12.action_history]
  == ["scale_up", "scale_up", "scale_down"])

# Cooldown really blocks, and does not advance the stability streak.
s13 = AutoScaler()
s13.evaluate({"risk_level": "HIGH", "risk_score": 65, "reasons": []})
cd = s13.evaluate(low_eval)
t("Cooldown returns cooldown action", cd["action"] == "cooldown" and cd["replicas"] == 3)
t("Cooldown action carries denied_by", cd.get("denied_by") == "cooldown")
t("Cooldown does not advance streak", s13._low_streak == 0)

# At max, CRITICAL is denied and now REPORTED (used to fall through as None).
s14 = AutoScaler()
s14.current_replicas = 8
den = s14.evaluate(crit)
t("CRITICAL at max = denied action",
  den["action"] == "denied" and den["denied_by"] == "at_max_replicas")
t("CRITICAL at max sets no cooldown", s14.cooldown_until == 0 and not s14.action_history)
t("Denied reports target unchanged", den["replicas"] == 8)

# At min, LOW keeps counting forever and never scales down.
s15 = AutoScaler()
for _ in range(5):
    s15.evaluate(low_eval)
t("LOW at min never scales", s15.current_replicas == 2 and not s15.action_history)
t("LOW at min keeps counting", s15._low_streak == 5)

# ═══ Scraper ═══
print("\n=== Scraper ===")
import asyncio
import httpx
from metrics_ingestion.scraper import detector, predictor, scaler, fetch_metric
t("Imports ok", True)

async def _prom_fallback():
    # fetch_metric is async now and takes an httpx client; an unreachable
    # Prometheus must degrade to 0.0 rather than raise.
    async with httpx.AsyncClient() as client:
        return await fetch_metric(client, "nonexistent")

t("Prom fallback = 0.0", asyncio.run(_prom_fallback()) == 0.0)

# ═══ API ═══
print("\n=== API Routes ===")
from api.main import app
routes = [r.path for r in app.routes]
t("/api/predictions", "/api/predictions" in routes)
t("/api/model/status", "/api/model/status" in routes)
t("/api/scaler/status", "/api/scaler/status" in routes)
t("/healthz", "/healthz" in routes)
t("/readyz", "/readyz" in routes)
t("/api/metrics/history", "/api/metrics/history" in routes)
t("/api/internal/events", "/api/internal/events" in routes)
t("/ws/alerts", "/ws/alerts" in routes)
t("/ws/internal/alerts", "/ws/internal/alerts" in routes)
t("/ws/metrics/stream", "/ws/metrics/stream" in routes)
t("/simulate-load", "/simulate-load" in routes)
t("/simulate-error", "/simulate-error" in routes)
t("/api/internal/update-status", "/api/internal/update-status" in routes)
t("/api/forecasts/accuracy", "/api/forecasts/accuracy" in routes)
t("/api/reports", "/api/reports" in routes)
t("/api/reports/<run_id>", "/api/reports/{run_id}" in routes)

# ═══ Forecast accuracy helpers ═══
print("\n=== Forecast accuracy ===")
from core.repository import pct_error
t("pct_error basic", pct_error(50.0, 40.0, "cpu") == 25.0)
t("pct_error latency floor",
  pct_error(0.05, 0.01, "latency") == round(0.04 / 0.01 * 100.0, 3))

# ═══ K8s actuator (Phase 3B) ═══
print("\n=== K8s actuator ===")
from types import SimpleNamespace as _NS
from automation.k8s_actuator import K8sActuator
from automation.scaler import AutoScaler as _AS


class _FakeDep:
    def __init__(self, replicas):
        self.spec = _NS(replicas=replicas)


class _FakeApps:
    def __init__(self, replicas=2):
        self.deployment = _FakeDep(replicas)
        self.patches = []

    def read_namespaced_deployment(self, name, namespace):
        return self.deployment

    def patch_namespaced_deployment(self, name, namespace, body):
        self.patches.append(body["spec"]["replicas"])
        self.deployment.spec.replicas = body["spec"]["replicas"]


_fake_apps = _FakeApps(replicas=2)
_k8s_scaler = _AS(worker_pool=K8sActuator("weltrix-target", "weltrix",
                                          apps=_fake_apps))
_k8s_scaler.evaluate({"risk_level": "CRITICAL", "reasons": ["forest"]})
t("CRITICAL patches Deployment +2",
  _fake_apps.patches == [4] and _fake_apps.deployment.spec.replicas == 4)
_k8s_scaler.cooldown_until = 0
for _ in range(3):
    _k8s_scaler.evaluate({"risk_level": "LOW", "reasons": []})
t("LOW x3 patches Deployment -1", _fake_apps.deployment.spec.replicas == 3)
_zero_apps = _FakeApps(replicas=2)
_zero_actuator = K8sActuator("weltrix-target", "weltrix", apps=_zero_apps)
_zero_actuator.scale_down(5)
_zero_actuator.scale_down(5)
t("scale_down floors at 1, never 0",
  _zero_apps.deployment.spec.replicas == 1)

# ═══ Static baseline detector (comparison mode) ═══
print("\n=== Static baseline detector ===")
from ml_engine.static_detector import StaticThresholdDetector

_sd = StaticThresholdDetector()
for _ in range(3):
    _sr = _sd.evaluate(75, 50, 0.05)
t("Sustained cpu breach flagged",
  _sr["anomaly"] and _sr["risk_level"] == "HIGH"
  and "cpu" in _sr["reasons"][0], f"got {_sr}")
_sd2 = StaticThresholdDetector()
_quiet = True
for _ in range(10):
    _qr = _sd2.evaluate(30, 12, 0.01)
    _quiet = _quiet and not _qr["anomaly"]
t("Baseline values stay silent", _quiet and _qr["risk_level"] == "LOW")
t("Status reports static mode",
  _sd2.get_status()["detector"] == "static_thresholds")

# ═══ Results ═══
print(f"\n{'=' * 40}")
print(f"  RESULTS: {PASS} passed, {FAIL} failed")
print(f"{'=' * 40}")
sys.exit(1 if FAIL > 0 else 0)
