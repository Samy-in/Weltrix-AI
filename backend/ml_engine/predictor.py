import numpy as np
import time


class MetricsPredictor:
    """Exponential smoothing + trend-based predictor for demo purposes.
    Produces 5 future predicted data points with widening confidence bands.
    """

    def __init__(self, alpha=0.8, beta=0.05):
        # Tuned 2026-12-30 by replaying 500 real samples through Holt
        # variants: alpha 0.4->0.8 tracks the level fast (cpu is mean-
        # reverting noise), beta 0.3->0.05 stops spurious trends from being
        # extrapolated 5 steps ahead. Replay MAPE: cpu 26.9%->21.0%,
        # memory 1.31%->1.17%, latency 8.7%->8.3%. Damped trend (phi) was
        # tested and rejected: it flattens ramps far enough that the
        # RISING/SPIKE_EXPECTED classification stops firing on real ramps.
        self.alpha = alpha  # Smoothing factor for level
        self.beta = beta    # Smoothing factor for trend
        self.history = []
        self.max_history = 60

    def update(self, cpu, memory, latency):
        self.history.append({"cpu": cpu, "memory": memory, "latency": latency, "t": time.time()})
        if len(self.history) > self.max_history:
            self.history.pop(0)

    def _predict_metric(self, metric_name, steps=5):
        """Double exponential smoothing (Holt's method) for one metric."""
        values = [d[metric_name] for d in self.history]
        if len(values) < 3:
            last = values[-1] if values else 0
            return [{"value": last, "upper": last + 5, "lower": max(0, last - 5)} for _ in range(steps)]

        # Initialize
        level = values[0]
        trend = values[1] - values[0]

        # Smooth through history
        for val in values[1:]:
            prev_level = level
            level = self.alpha * val + (1 - self.alpha) * (level + trend)
            trend = self.beta * (level - prev_level) + (1 - self.beta) * trend

        # Forecast ahead
        predictions = []
        # Base confidence margin from recent volatility
        recent = values[-10:] if len(values) >= 10 else values
        volatility = np.std(recent) if len(recent) > 1 else 1.0

        for step in range(1, steps + 1):
            forecast = level + trend * step
            # Confidence band widens with each step
            margin = volatility * (1 + 0.5 * step)
            predictions.append({
                "value": round(max(0, forecast), 2),
                "upper": round(max(0, forecast + margin), 2),
                "lower": round(max(0, forecast - margin), 2)
            })

        return predictions

    def predict(self):
        """Generate predictions for all metrics."""
        if len(self.history) < 3:
            return {
                "predictions": [],
                "risk_forecast": "INSUFFICIENT_DATA",
                "steps_ahead": 0
            }

        cpu_pred = self._predict_metric("cpu")
        memory_pred = self._predict_metric("memory")
        latency_pred = self._predict_metric("latency")

        # Determine risk forecast from CPU and latency trends
        avg_predicted_cpu = np.mean([p["value"] for p in cpu_pred])
        avg_predicted_latency = np.mean([p["value"] for p in latency_pred])
        current_cpu = self.history[-1]["cpu"]
        current_latency = self.history[-1]["latency"]

        # Classify trend (use additive check for small values to avoid div-by-zero)
        cpu_rising = avg_predicted_cpu > current_cpu + max(current_cpu * 0.1, 3.0)
        latency_rising = avg_predicted_latency > current_latency + max(current_latency * 0.2, 0.05)

        if cpu_rising and latency_rising:
            risk_forecast = "SPIKE_EXPECTED"
        elif cpu_rising or latency_rising:
            risk_forecast = "RISING"
        else:
            risk_forecast = "STABLE"

        predictions = []
        for i in range(5):
            predictions.append({
                "step": i + 1,
                "cpu": cpu_pred[i],
                "memory": memory_pred[i],
                "latency": latency_pred[i]
            })

        return {
            "predictions": predictions,
            "risk_forecast": risk_forecast,
            "steps_ahead": 5,
            "interval_seconds": 5
        }
