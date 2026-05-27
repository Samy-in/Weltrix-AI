import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

class AnomalyDetector:
    def __init__(self, rolling_window_size=5):
        self.rolling_window_size = rolling_window_size
        self.history = []
        # The Isolation Forest model assumes a ~5% anomaly rate in normal training scenarios
        self.model = IsolationForest(contamination=0.05, random_state=42)
        self.is_trained = False

    def add_data_point(self, cpu, memory, latency):
        """Add a new metric reading to history."""
        self.history.append({"cpu": cpu, "memory": memory, "latency": latency})
        
        # Keep history bounded for simple rolling mean calculations (e.g. 100 points)
        if len(self.history) > 100:
            self.history.pop(0)

    def detect_rolling_mean_anomaly(self) -> bool:
        """Simple statistical anomaly detection based on a rolling mean."""
        if len(self.history) < self.rolling_window_size:
            return False

        recent = self.history[-self.rolling_window_size:]
        avg_cpu = sum(d["cpu"] for d in recent) / self.rolling_window_size
        avg_latency = sum(d["latency"] for d in recent) / self.rolling_window_size

        # Simple static thresholds for Phase 2
        if avg_cpu > 90.0 or avg_latency > 2.0:
            return True
            
        return False

    def train_isolation_forest(self):
        """Train the model once enough data is gathered (e.g., > 20 points)."""
        if len(self.history) < 20:
            return False

        df = pd.DataFrame(self.history)
        # Train on CPU and Latency metrics
        self.model.fit(df[["cpu", "latency"]])
        self.is_trained = True
        return True

    def detect_isolation_forest_anomaly(self, cpu, latency) -> bool:
        """Predict if the CURRENT data point is an anomaly based on historical patterns."""
        if not self.is_trained:
            # Attempt to train if we haven't yet
            trained = self.train_isolation_forest()
            if not trained:
                return False

        # Predict returns 1 for normal, -1 for anomaly
        prediction = self.model.predict([[cpu, latency]])
        return prediction[0] == -1

    def evaluate(self, cpu, memory, latency):
        """Evaluate a new data point against both rules and ML."""
        self.add_data_point(cpu, memory, latency)
        
        is_rolling_anomaly = self.detect_rolling_mean_anomaly()
        is_forest_anomaly = self.detect_isolation_forest_anomaly(cpu, latency)

        risk_level = "LOW"
        reasons = []

        if is_rolling_anomaly:
            risk_level = "HIGH"
            reasons.append("Sustained high CPU or Latency detected (Rolling Mean)")
            
        if is_forest_anomaly:
            risk_level = "CRITICAL"
            reasons.append("Unusual system behavior pattern detected (Isolation Forest)")

        return {
            "anomaly": is_rolling_anomaly or is_forest_anomaly,
            "risk_level": risk_level,
            "reasons": reasons
        }
