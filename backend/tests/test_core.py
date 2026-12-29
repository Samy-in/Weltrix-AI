"""Pytest tests run in CI. The exhaustive 75-check suite remains a
standalone script (``tests/test_backend.py``); these tests pin the core
seams — detector ensemble, scaler decide/shield/execute, API routes."""
import random
import time
from types import SimpleNamespace

from automation.scaler import AutoScaler, Intent
from ml_engine.anomaly_detector import AnomalyDetector


class _RecordingPool:
    def __init__(self):
        self.calls = []

    def scale_up(self, n):
        self.calls.append(("up", n))

    def scale_down(self, n):
        self.calls.append(("down", n))


class _FakeDeployment:
    def __init__(self, replicas):
        self.spec = SimpleNamespace(replicas=replicas)


class _FakeApps:
    """Stands in for kubernetes.client.AppsV1Api without the package."""

    def __init__(self, replicas=2):
        self.deployment = _FakeDeployment(replicas)
        self.patches = []

    def read_namespaced_deployment(self, name, namespace):
        assert (name, namespace) == ("weltrix-target", "weltrix")
        return self.deployment

    def patch_namespaced_deployment(self, name, namespace, body):
        self.patches.append((name, namespace, body["spec"]["replicas"]))
        self.deployment.spec.replicas = body["spec"]["replicas"]


def test_detector_flags_spike_after_training():
    d = AnomalyDetector()
    for _ in range(25):
        r = d.evaluate(30 + random.uniform(-2, 2), 50, 0.1)
    assert d.is_trained
    assert not r["anomaly"]
    spike = d.evaluate(95, 88, 3.5)
    assert spike["anomaly"]
    assert 0 <= spike["risk_score"] <= 100
    assert spike["risk_level"] in ("HIGH", "CRITICAL")
    assert spike["reasons"]


def test_detector_history_is_bounded():
    d = AnomalyDetector(max_history=50)
    for _ in range(100):
        d.evaluate(30 + random.uniform(-2, 2), 50, 0.1)
    assert len(d.history) <= 50


def test_trend_flags_slow_memory_leak():
    # ~+1.0 point/sample (1MB/s vs the victim's 512MB budget, 5s scrape):
    # invisible to the point models, must trip the trend gate.
    d = AnomalyDetector()
    for _ in range(15):
        d.evaluate(30, 50, 0.1)
    ramp = [d.evaluate(30, 50 + i, 0.1) for i in range(1, 14)]
    assert ramp[-1]["models"]["trend"]
    assert ramp[-1]["anomaly"]


def test_trend_ignores_warmup_ramp_and_steps():
    d = AnomalyDetector()
    for _ in range(15):
        d.evaluate(30, 50, 0.1)
    # Cold-start cache warmup: ~+0.3/sample — under the slope gate.
    warm = [d.evaluate(30, 50 + i * 0.3, 0.1) for i in range(1, 14)]
    assert not any(r["models"]["trend"] for r in warm)
    # A step jump is a spike, not a trend (one positive delta).
    assert not d.evaluate(30, 88, 0.1)["models"]["trend"]


def test_shield_blocks_unsafe_intents():
    s = AutoScaler()
    assert s.shield(Intent("scale_up", 2, 3)).allowed
    assert s.shield(Intent("scale_up", 2, 9)).reason == "above_max_replicas"
    assert s.shield(Intent("scale_down", 3, 1)).reason == "below_min_replicas"
    s.cooldown_until = time.time() + 30
    assert s.shield(Intent("scale_up", 2, 3)).reason == "cooldown"
    # shield() is pure — no state moved.
    assert s.current_replicas == 2 and not s.action_history


def test_execute_drives_pool_and_sets_cooldown():
    s = AutoScaler(worker_pool=_RecordingPool())
    s.execute(Intent("scale_up", 2, 4, "cpu", "reason", 30))
    assert s.current_replicas == 4
    assert s.worker_pool.calls == [("up", 2)]
    assert s.cooldown_until > time.time()
    assert len(s.action_history) == 1


def test_denied_intents_are_reported_with_reason():
    # Shield denials surface as persisted actions instead of vanishing as
    # None, so the audit trail (scaling_actions.denied_by) can answer "what
    # blocked the scaler".
    s = AutoScaler(worker_pool=_RecordingPool())
    s.current_replicas = 8  # at max_replicas
    result = s.evaluate({"risk_level": "CRITICAL", "reasons": ["forest"]})
    assert result["action"] == "denied"
    assert result["denied_by"] == "at_max_replicas"
    # Nothing actually moved: no cooldown, no history, pool untouched.
    assert s.cooldown_until == 0
    assert not s.action_history
    assert s.worker_pool.calls == []

    # Cooldown denials keep their historical shape, plus denied_by.
    s2 = AutoScaler(worker_pool=_RecordingPool())
    s2.evaluate({"risk_level": "HIGH", "reasons": ["z"]})
    cooled = s2.evaluate({"risk_level": "CRITICAL", "reasons": ["z"]})
    assert cooled["action"] == "cooldown"
    assert cooled["denied_by"] == "cooldown"
    assert s2.worker_pool.calls == [("up", 1)]


def test_api_routes_registered():
    from api.main import app

    paths = {r.path for r in app.routes}
    for expected in (
        "/healthz",
        "/readyz",
        "/api/predictions",
        "/api/model/status",
        "/api/metrics/history",
        "/api/internal/events",
        "/ws/alerts",
        "/api/forecasts/accuracy",
        "/api/reports",
        "/api/reports/{run_id}",
    ):
        assert expected in paths, f"missing route {expected}"


def test_pct_error_uses_per_metric_floor():
    from core.repository import pct_error

    # Normal case: simple absolute percentage error.
    assert pct_error(50.0, 40.0, "cpu") == 25.0
    # Latency idles near zero — the 0.01 floor keeps MAPE bounded
    # instead of exploding on division by ~0.
    assert pct_error(0.05, 0.0, "latency") == 500.0
    assert pct_error(0.05, 0.01, "latency") == 400.0
    # Memory/cpu floor out at 1.0 unit.
    assert pct_error(52.0, 0.0, "memory") == 5200.0


def test_forecast_accuracy_buckets_by_metric_and_step():
    import asyncio

    from core import repository as repo
    from core.models import ForecastPoint

    def _row(metric, step, err):
        p = ForecastPoint(metric=metric, step=step, predicted=1.0)
        p.abs_pct_error = err
        return p

    rows = [
        _row("cpu", 1, 10.0), _row("cpu", 1, 20.0), _row("cpu", 2, 30.0),
        _row("latency", 1, 5.0),
    ]

    class _Result:
        def scalars(self):
            return self

        def all(self):
            return rows

    class _Session:
        async def execute(self, _query):
            return _Result()

    out = asyncio.run(repo.forecast_accuracy(_Session()))
    assert out["resolved_points"] == 4
    cpu = out["metrics"]["cpu"]
    assert cpu["1"] == {"mape": 15.0, "n": 2}
    assert cpu["2"] == {"mape": 30.0, "n": 1}
    assert cpu["overall"] == {"mape": 20.0, "n": 3}
    assert out["metrics"]["latency"]["1"] == {"mape": 5.0, "n": 1}
    # A metric with no resolved points reports an empty bucket, not a crash.
    assert out["metrics"]["memory"] == {}


def test_k8s_actuator_drives_real_deployment():
    from automation.k8s_actuator import K8sActuator

    apps = _FakeApps(replicas=2)
    s = AutoScaler(worker_pool=K8sActuator(
        "weltrix-target", "weltrix", apps=apps))

    # CRITICAL → +2 pods on the Deployment (not just in the scaler's head).
    s.evaluate({"risk_level": "CRITICAL", "reasons": ["forest"]})
    assert apps.patches == [("weltrix-target", "weltrix", 4)]
    assert apps.deployment.spec.replicas == 4

    # Three LOW cycles after cooldown → scale back down on the cluster.
    s.cooldown_until = 0
    for _ in range(3):
        s.evaluate({"risk_level": "LOW", "reasons": []})
    assert apps.deployment.spec.replicas == 3
    assert s.current_replicas == 3


def test_k8s_actuator_never_parks_deployment_at_zero():
    from automation.k8s_actuator import K8sActuator

    apps = _FakeApps(replicas=2)
    actuator = K8sActuator("weltrix-target", "weltrix", apps=apps)
    actuator.scale_down(5)  # absurd delta — must floor at 1, not 0
    assert apps.deployment.spec.replicas == 1
    actuator.scale_down(5)  # already at the floor
    assert apps.deployment.spec.replicas == 1
    actuator.scale_up(1)
    assert apps.deployment.spec.replicas == 2
    status = actuator.get_status()
    assert status["executor"] == "kubernetes"
    assert status["current_replicas"] == 2


def test_static_detector_flags_sustained_breach_not_single_ticks():
    from ml_engine.static_detector import StaticThresholdDetector

    d = StaticThresholdDetector()
    first = d.evaluate(75, 50, 0.05)   # breach, but streak == 1: noise guard
    second = d.evaluate(76, 50, 0.05)  # streak == 2: sustained -> alert
    assert not first["anomaly"]
    assert second["anomaly"]
    assert second["risk_level"] == "HIGH"
    assert any("cpu" in r for r in second["reasons"])
    severe = d.evaluate(95, 50, 0.05)
    assert severe["risk_level"] == "CRITICAL"


def test_static_detector_silent_on_baseline_and_reports_mode():
    from ml_engine.static_detector import StaticThresholdDetector

    d = StaticThresholdDetector()
    results = [d.evaluate(30, 12, 0.01) for _ in range(10)]
    assert not any(r["anomaly"] for r in results)
    status = d.get_status()
    assert status["detector"] == "static_thresholds"
    assert status["is_trained"] is True
