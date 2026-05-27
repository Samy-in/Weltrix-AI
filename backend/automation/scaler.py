import time


class AutoScaler:
    """Auto-scaling decision engine with real worker pool integration.
    Generates scaling actions and applies them to the worker pool,
    enabling actual load shedding and capacity management.
    """

    def __init__(self, worker_pool=None):
        self.current_replicas = 2
        self.max_replicas = 8
        self.min_replicas = 2
        self.cooldown_until = 0  # Timestamp when cooldown expires
        self.cooldown_seconds = 30
        self.action_history = []
        self.worker_pool = worker_pool
        self._low_streak = 0  # Consecutive LOW cycles before scale-down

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
            scale_count = 2
            new_replicas = min(self.current_replicas + scale_count, self.max_replicas)
            actual_added = new_replicas - self.current_replicas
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
            self._low_streak = 0
            # Apply to worker pool
            if self.worker_pool:
                self.worker_pool.scale_up(actual_added)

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
            self._low_streak = 0
            # Apply to worker pool
            if self.worker_pool:
                self.worker_pool.scale_up(1)

        elif risk_level == "LOW" and self.current_replicas > self.min_replicas:
            self._low_streak += 1
            # Only scale down after 3 consecutive LOW cycles (stability check)
            if self._low_streak >= 3:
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
                self._low_streak = 0
                # Apply to worker pool
                if self.worker_pool:
                    self.worker_pool.scale_down(1)

        elif risk_level == "MEDIUM":
            # Issue a health check instead of scaling
            action = {
                "action": "health_check",
                "message": "MEDIUM risk — triggering health check on all pods",
                "replicas": self.current_replicas,
                "timestamp": time.strftime("%H:%M:%S")
            }
            self.cooldown_until = now + 10  # Short cooldown for health checks
            self._low_streak = 0

        else:
            # LOW but already at min — just track stability
            if risk_level == "LOW":
                self._low_streak += 1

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
