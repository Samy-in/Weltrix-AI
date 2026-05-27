import time
import json
import random


class AutoScaler:
    """Simulated auto-scaling decision engine.
    Generates scaling actions based on anomaly detection results.
    No actual K8s integration — just produces action events for the dashboard.
    """

    def __init__(self):
        self.current_replicas = 2
        self.max_replicas = 8
        self.min_replicas = 2
        self.cooldown_until = 0  # Timestamp when cooldown expires
        self.cooldown_seconds = 30
        self.action_history = []

    def evaluate(self, anomaly_result):
        """Given an anomaly evaluation, decide on an action."""
        now = time.time()

        # If in cooldown, don't act
        if now < self.cooldown_until:
            remaining = int(self.cooldown_until - now)
            return {
                "action": "cooldown",
                "message": f"Cooldown active ({remaining}s remaining)",
                "replicas": self.current_replicas,
                "timestamp": time.strftime("%H:%M:%S")
            }

        risk_score = anomaly_result.get("risk_score", 0)
        risk_level = anomaly_result.get("risk_level", "LOW")

        action = None

        if risk_level == "CRITICAL" and self.current_replicas < self.max_replicas:
            # Scale up aggressively
            new_replicas = min(self.current_replicas + 2, self.max_replicas)
            action = {
                "action": "scale_up",
                "from_replicas": self.current_replicas,
                "to_replicas": new_replicas,
                "message": f"CRITICAL risk — scaling pods {self.current_replicas}→{new_replicas}",
                "reason": " | ".join(anomaly_result.get("reasons", [])),
                "timestamp": time.strftime("%H:%M:%S")
            }
            self.current_replicas = new_replicas
            self.cooldown_until = now + self.cooldown_seconds

        elif risk_level == "HIGH" and self.current_replicas < self.max_replicas:
            # Scale up moderately
            new_replicas = min(self.current_replicas + 1, self.max_replicas)
            action = {
                "action": "scale_up",
                "from_replicas": self.current_replicas,
                "to_replicas": new_replicas,
                "message": f"HIGH risk — scaling pods {self.current_replicas}→{new_replicas}",
                "reason": " | ".join(anomaly_result.get("reasons", [])),
                "timestamp": time.strftime("%H:%M:%S")
            }
            self.current_replicas = new_replicas
            self.cooldown_until = now + self.cooldown_seconds

        elif risk_level == "LOW" and self.current_replicas > self.min_replicas:
            # Scale down if stable for a while
            new_replicas = max(self.current_replicas - 1, self.min_replicas)
            action = {
                "action": "scale_down",
                "from_replicas": self.current_replicas,
                "to_replicas": new_replicas,
                "message": f"System stable — scaling down {self.current_replicas}→{new_replicas}",
                "reason": "Risk score below threshold for sustained period",
                "timestamp": time.strftime("%H:%M:%S")
            }
            self.current_replicas = new_replicas
            self.cooldown_until = now + self.cooldown_seconds

        elif risk_level == "MEDIUM":
            # Issue a health check instead of scaling
            action = {
                "action": "health_check",
                "message": "MEDIUM risk — triggering health check on all pods",
                "replicas": self.current_replicas,
                "timestamp": time.strftime("%H:%M:%S")
            }
            self.cooldown_until = now + 10  # Short cooldown for health checks

        if action:
            self.action_history.append(action)
            # Keep last 20 actions
            if len(self.action_history) > 20:
                self.action_history.pop(0)

        return action

    def get_status(self):
        return {
            "current_replicas": self.current_replicas,
            "max_replicas": self.max_replicas,
            "min_replicas": self.min_replicas,
            "cooldown_active": time.time() < self.cooldown_until,
            "recent_actions": self.action_history[-5:]
        }
