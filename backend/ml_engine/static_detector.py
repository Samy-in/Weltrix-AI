"""Weltrix AI — static threshold baseline detector.

This is the "what any monitoring project does" baseline: fixed alert lines on
each metric, sustained for a couple of samples to avoid single-tick noise —
the moral equivalent of a Prometheus ``for: 1m`` alert rule. It exists purely
so the 4-model ensemble can be measured against it in the baseline comparison
runs; it is not meant to be smart. Enable with DETECTOR_MODE=static.
"""
import time


class StaticThresholdDetector:
    """Drop-in replacement for AnomalyDetector with the same evaluate() contract."""

    # Generic "something is wrong" lines an ops team might pick without
    # knowing the workload, plus unmistakable-saturation severe lines.
    HIGH = {"cpu": 70.0, "memory": 60.0, "latency": 0.2}
    SEVERE = {"cpu": 90.0, "memory": 85.0, "latency": 0.5}
    # Consecutive breaching samples before an alert fires (~10s at 5s interval).
    SUSTAIN = 2

    def __init__(self):
        self._streaks = {"cpu": 0, "memory": 0, "latency": 0}
        self.total_evaluations = 0
        self.anomaly_count = 0
        self.last_anomaly_time = None

    def evaluate(self, cpu, memory, latency):
        self.total_evaluations += 1
        values = {"cpu": cpu, "memory": memory, "latency": latency}
        reasons = []
        score = 0.0

        for metric, value in values.items():
            if value >= self.HIGH[metric]:
                self._streaks[metric] += 1
                if self._streaks[metric] >= self.SUSTAIN:
                    severe = value >= self.SEVERE[metric]
                    score = max(score, 85.0 if severe else 65.0)
                    reasons.append(
                        f"{metric} {value:.2f} >= {self.HIGH[metric]}"
                        + (" (severe)" if severe else ""))
            else:
                self._streaks[metric] = 0

        risk_level = ("CRITICAL" if score >= 80 else
                      "HIGH" if score >= 60 else
                      "MEDIUM" if score >= 30 else "LOW")
        is_anomaly = score >= 30

        if is_anomaly:
            self.anomaly_count += 1
            self.last_anomaly_time = time.time()

        return {
            "anomaly": is_anomaly,
            "risk_level": risk_level,
            "risk_score": round(score, 1),
            "reasons": reasons,
            "forest_score": 0.0,
            "models": {"static_thresholds": is_anomaly},
        }

    def get_status(self):
        rate = (self.anomaly_count / self.total_evaluations * 100
                if self.total_evaluations else 0)
        return {
            "detector": "static_thresholds",
            "data_points": self.total_evaluations,
            "total_evaluations": self.total_evaluations,
            "is_trained": True,
            "train_count": 0,
            "anomaly_count": self.anomaly_count,
            "anomaly_rate_percent": round(rate, 1),
            "confidence": "Baseline",
            "last_anomaly_time": self.last_anomaly_time,
            "models_active": ["Static Thresholds"],
        }
