"""Pytest tests run in CI. The exhaustive 75-check suite remains a
standalone script (``tests/test_backend.py``); these tests pin the core
seams — detector ensemble, scaler decide/shield/execute, API routes."""
import random
import time

from automation.scaler import AutoScaler, Intent
from ml_engine.anomaly_detector import AnomalyDetector


class _RecordingPool:
    def __init__(self):
        self.calls = []

    def scale_up(self, n):
        self.calls.append(("up", n))

    def scale_down(self, n):
        self.calls.append(("down", n))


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
    ):
        assert expected in paths, f"missing route {expected}"
