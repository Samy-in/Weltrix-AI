import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
import time


class AnomalyDetector:
    def __init__(self, rolling_window_size=10, max_history=200):
        self.rolling_window_size = rolling_window_size
        self.max_history = max_history
        self.history = []
        self.model = IsolationForest(contamination=0.05, n_estimators=150, random_state=42)
        self.is_trained = False
        self.train_count = 0
        self.last_anomaly_time = None
        self.anomaly_count = 0
        self.total_evaluations = 0

    def add_data_point(self, cpu, memory, latency):
        self.history.append({
            "cpu": cpu,
            "memory": memory,
            "latency": latency,
            "timestamp": time.time()
        })
        if len(self.history) > self.max_history:
            self.history.pop(0)

    # ─── Model 1: Adaptive Z-Score Detection ───────────────────────────────

    def detect_zscore_anomaly(self):
        """Flag metrics that exceed rolling_mean + 2*std (adaptive thresholds)."""
        if len(self.history) < self.rolling_window_size:
            return False, []

        window = self.history[-self.rolling_window_size:]
        reasons = []

        # Minimum std thresholds per metric to avoid false positives on stable systems
        min_std_thresholds = {"cpu": 0.5, "memory": 0.5, "latency": 0.01}

        for metric in ["cpu", "memory", "latency"]:
            values = [d[metric] for d in window]
            mean = np.mean(values)
            std = np.std(values)
            current = values[-1]

            # Avoid false positives when std is near zero (stable system)
            threshold = mean + 2 * max(std, 0.01)

            if current > threshold and std > min_std_thresholds[metric]:
                reasons.append(f"{metric.upper()} z-score breach ({current:.2f} > {threshold:.2f})")

        return len(reasons) > 0, reasons

    # ─── Model 2: Multi-Feature Isolation Forest ───────────────────────────

    def train_isolation_forest(self):
        if len(self.history) < 20:
            return False

        df = pd.DataFrame(self.history)[["cpu", "memory", "latency"]]
        self.model.fit(df)
        self.is_trained = True
        self.train_count = len(self.history)
        return True

    def detect_isolation_forest_anomaly(self, cpu, memory, latency):
        """Returns (is_anomaly, anomaly_score 0.0-1.0)."""
        if not self.is_trained:
            if not self.train_isolation_forest():
                return False, 0.0

        # Retrain periodically (every 50 new points)
        if len(self.history) - self.train_count >= 50:
            self.train_isolation_forest()

        sample = pd.DataFrame([[cpu, memory, latency]], columns=["cpu", "memory", "latency"])
        prediction = self.model.predict(sample)[0]
        # decision_function: lower = more anomalous, normalize to 0-1
        raw_score = self.model.decision_function(sample)[0]
        # Typical range is roughly -0.5 to 0.5; map to 0-1 (1 = most anomalous)
        anomaly_score = max(0.0, min(1.0, 0.5 - raw_score))

        return prediction == -1, anomaly_score

    # ─── Model 3: Rate-of-Change Spike Detection ──────────────────────────

    def detect_spike(self):
        """Detect sudden jumps by comparing consecutive deltas."""
        if len(self.history) < 3:
            return False, []

        reasons = []
        prev = self.history[-2]
        curr = self.history[-1]

        for metric in ["cpu", "memory", "latency"]:
            delta = abs(curr[metric] - prev[metric])
            # Compute average delta over recent history
            if len(self.history) >= 5:
                deltas = [abs(self.history[i][metric] - self.history[i-1][metric])
                          for i in range(-4, 0)]
                avg_delta = np.mean(deltas) if deltas else 0
            else:
                avg_delta = delta

            # Spike if delta > 3x normal rate AND delta is meaningful
            spike_threshold = max(avg_delta * 3, 5.0 if metric != "latency" else 0.3)
            if delta > spike_threshold:
                reasons.append(f"{metric.upper()} spike detected (Δ{delta:.2f}, normal Δ{avg_delta:.2f})")

        return len(reasons) > 0, reasons

    # ─── Composite Risk Scoring ────────────────────────────────────────────

    def compute_risk_score(self, zscore_hit, spike_hit, forest_hit, forest_score):
        """Weighted composite score 0-100."""
        score = 0.0

        # Z-score contributes up to 35 points
        if zscore_hit:
            score += 35

        # Spike detection contributes up to 25 points
        if spike_hit:
            score += 25

        # Isolation Forest contributes up to 40 points (scaled by anomaly_score)
        if forest_hit:
            score += 40 * forest_score
        else:
            score += 10 * forest_score  # Even non-anomaly adds a little if score is high

        return min(100.0, max(0.0, score))

    @staticmethod
    def score_to_level(score):
        if score >= 80:
            return "CRITICAL"
        elif score >= 60:
            return "HIGH"
        elif score >= 30:
            return "MEDIUM"
        return "LOW"

    # ─── Main Evaluation ──────────────────────────────────────────────────

    def evaluate(self, cpu, memory, latency):
        self.add_data_point(cpu, memory, latency)
        self.total_evaluations += 1

        # Run all 3 detection models
        zscore_hit, zscore_reasons = self.detect_zscore_anomaly()
        spike_hit, spike_reasons = self.detect_spike()
        forest_hit, forest_score = self.detect_isolation_forest_anomaly(cpu, memory, latency)

        # Composite scoring
        risk_score = self.compute_risk_score(zscore_hit, spike_hit, forest_hit, forest_score)
        risk_level = self.score_to_level(risk_score)

        reasons = []
        if zscore_reasons:
            reasons.extend(zscore_reasons)
        if spike_reasons:
            reasons.extend(spike_reasons)
        if forest_hit:
            reasons.append(f"Isolation Forest anomaly (score: {forest_score:.2f})")

        is_anomaly = risk_score >= 30  # Anything MEDIUM or above

        if is_anomaly:
            self.anomaly_count += 1
            self.last_anomaly_time = time.time()

        return {
            "anomaly": is_anomaly,
            "risk_level": risk_level,
            "risk_score": round(risk_score, 1),
            "reasons": reasons,
            "forest_score": round(forest_score, 3),
            "models": {
                "zscore": zscore_hit,
                "spike": spike_hit,
                "isolation_forest": forest_hit
            }
        }

    # ─── Model Status Report ──────────────────────────────────────────────

    def get_status(self):
        anomaly_rate = (self.anomaly_count / self.total_evaluations * 100) if self.total_evaluations > 0 else 0
        confidence = "High" if self.train_count >= 100 else "Medium" if self.train_count >= 40 else "Low"

        return {
            "data_points": len(self.history),
            "total_evaluations": self.total_evaluations,
            "is_trained": self.is_trained,
            "train_count": self.train_count,
            "anomaly_count": self.anomaly_count,
            "anomaly_rate_percent": round(anomaly_rate, 1),
            "confidence": confidence,
            "last_anomaly_time": self.last_anomaly_time,
            "models_active": ["Z-Score Adaptive", "Spike Detection", "Isolation Forest"] if self.is_trained else ["Z-Score Adaptive", "Spike Detection"]
        }
