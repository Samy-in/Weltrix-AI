import time
from dataclasses import dataclass

import structlog

log = structlog.get_logger().bind(component="autoscaler")

MODES = ("observe", "dry_run", "enforce")


@dataclass(frozen=True)
class Intent:
    """What the scaler wants to do. Pure data produced by decide(); it never acts."""

    action: str  # scale_up | scale_down | health_check | none
    current_replicas: int
    target_replicas: int
    reason: str = ""
    message: str = ""
    cooldown_seconds: int = 0
    low_streak: int = 0  # consecutive LOW cycles after seeing this result


@dataclass(frozen=True)
class Verdict:
    """shield()'s answer: allowed, or denied with a machine-readable reason."""

    allowed: bool
    reason: str = ""
    message: str = ""


class AutoScaler:
    """Auto-scaling decision engine with real worker pool integration.

    Split into three seams so the Kubernetes executor can reuse the first two:
    decide() wants, shield() permits, execute() acts. evaluate() composes them
    and stays the public entry point.
    """

    def __init__(self, worker_pool=None, mode="enforce"):
        if mode not in MODES:
            raise ValueError(f"mode must be one of {MODES}, got {mode!r}")
        self.current_replicas = 2
        self.max_replicas = 8
        self.min_replicas = 2
        self.cooldown_until = 0  # Timestamp when cooldown expires
        self.cooldown_seconds = 30
        self.action_history = []
        self.worker_pool = worker_pool
        self.mode = mode
        self._low_streak = 0  # Consecutive LOW cycles before scale-down

    # ── decide ────────────────────────────────────────────────────────────
    def decide(self, anomaly_result):
        """Pure: what does the scaler want, given this risk level?

        Reads state, mutates none of it, touches no pool and no clock.
        The target is clamped to the replica bounds here; shield() is what
        decides whether there is any room to move at all.
        """
        level = anomaly_result.get("risk_level", "LOW")
        cur = self.current_replicas
        reason = " | ".join(anomaly_result.get("reasons", []))
        streak = self._low_streak

        if level == "CRITICAL":
            target = min(cur + 2, self.max_replicas)
            return Intent("scale_up", cur, target, reason,
                          f"CRITICAL risk — scaling pods {cur}→{target}",
                          self.cooldown_seconds, streak)

        if level == "HIGH":
            target = min(cur + 1, self.max_replicas)
            return Intent("scale_up", cur, target, reason,
                          f"HIGH risk — scaling pods {cur}→{target}",
                          self.cooldown_seconds, streak)

        if level == "MEDIUM":
            # A health check instead of scaling, on a short cooldown.
            return Intent("health_check", cur, cur, "",
                          "MEDIUM risk — triggering health check on all pods",
                          10, streak)

        if level == "LOW":
            streak += 1
            # Only scale down after 3 consecutive LOW cycles (stability check)
            if streak >= 3:
                target = max(cur - 1, self.min_replicas)
                return Intent("scale_down", cur, target,
                              "Risk score below threshold for sustained period",
                              f"System stable — scaling down {cur}→{target}",
                              self.cooldown_seconds, streak)
            return Intent("none", cur, cur, low_streak=streak)

        return Intent("none", cur, cur, low_streak=streak)

    # ── shield ────────────────────────────────────────────────────────────
    def shield(self, intent, now=None):
        """Pure: is the scaler permitted to do what it wants?

        Today this holds exactly the invariants evaluate() already enforced:
        the cooldown window and the min/max replica bounds. Rate limiting,
        anti-flap and metric-freshness checks belong here too, but they land
        with the Kubernetes executor where they can be measured.
        """
        now = time.time() if now is None else now

        if now < self.cooldown_until:
            remaining = int(self.cooldown_until - now)
            return Verdict(False, "cooldown", f"Cooldown active ({remaining}s remaining)")

        if intent.action == "scale_up":
            if intent.current_replicas >= self.max_replicas:
                return Verdict(False, "at_max_replicas",
                               f"already at max_replicas ({self.max_replicas})")
            if intent.target_replicas > self.max_replicas:
                return Verdict(False, "above_max_replicas",
                               f"target {intent.target_replicas} > max_replicas "
                               f"({self.max_replicas})")

        if intent.action == "scale_down":
            if intent.current_replicas <= self.min_replicas:
                return Verdict(False, "at_min_replicas",
                               f"already at min_replicas ({self.min_replicas})")
            if intent.target_replicas < self.min_replicas:
                return Verdict(False, "below_min_replicas",
                               f"target {intent.target_replicas} < min_replicas "
                               f"({self.min_replicas})")

        return Verdict(True)

    # ── execute ───────────────────────────────────────────────────────────
    def execute(self, intent):
        """The only place with side effects: replicas, cooldown, pool, history.

        shortcut: the worker pool is the only execution target, so dry_run
        differs from enforce only in skipping the pool call; upgrade when the
        Kubernetes executor lands and dry_run must diff a real Deployment.
        """
        if intent.action == "none":
            return None

        if intent.action == "health_check":
            action = {
                "action": "health_check",
                "message": intent.message,
                "replicas": intent.current_replicas,
                "timestamp": time.strftime("%H:%M:%S"),
            }
        else:
            action = {
                "action": intent.action,
                "from_replicas": intent.current_replicas,
                "to_replicas": intent.target_replicas,
                "message": intent.message,
                "reason": intent.reason,
                "timestamp": time.strftime("%H:%M:%S"),
            }

        if self.mode == "observe":
            log.info("scaling_intent_observed", action=intent.action,
                     from_replicas=intent.current_replicas,
                     to_replicas=intent.target_replicas)
            return action

        self.current_replicas = intent.target_replicas
        self.cooldown_until = time.time() + intent.cooldown_seconds
        self._low_streak = 0

        delta = intent.target_replicas - intent.current_replicas
        if self.mode == "enforce" and self.worker_pool:
            if delta > 0:
                self.worker_pool.scale_up(delta)
            elif delta < 0:
                self.worker_pool.scale_down(-delta)

        self.action_history.append(action)
        # Keep last 20 actions
        if len(self.action_history) > 20:
            self.action_history.pop(0)

        return action

    # ── composition ───────────────────────────────────────────────────────
    def evaluate(self, anomaly_result):
        """Given an anomaly evaluation, decide on an action."""
        intent = self.decide(anomaly_result)
        verdict = self.shield(intent)

        if not verdict.allowed:
            log.info("scaling_intent_denied", action=intent.action,
                     from_replicas=intent.current_replicas,
                     to_replicas=intent.target_replicas,
                     denied_by=verdict.reason, detail=verdict.message)
            if verdict.reason == "cooldown":
                # Cooldown short-circuits before any bookkeeping, as it always
                # has. The action is still reported (and persisted by the
                # scraper) — now with the denying invariant attached.
                return {
                    "action": "cooldown",
                    "denied_by": "cooldown",
                    "message": verdict.message,
                    "replicas": self.current_replicas,
                    "timestamp": time.strftime("%H:%M:%S"),
                }

        # The LOW stability streak advances whenever the scaler got to look at a
        # result, even when the shield denied the intent. Only execute() resets it.
        self._low_streak = intent.low_streak

        if not verdict.allowed:
            # Non-cooldown denials (replica bounds) used to fall through as
            # None, so the audit trail never learned the scaler wanted to move
            # but was blocked. Report the denial instead; execute() still never
            # runs, so replicas/cooldown/history are untouched.
            return {
                "action": "denied",
                "denied_by": verdict.reason,
                "message": verdict.message,
                "from_replicas": intent.current_replicas,
                "to_replicas": intent.target_replicas,
                "replicas": self.current_replicas,
                "timestamp": time.strftime("%H:%M:%S"),
            }

        return self.execute(intent)

    def get_status(self):
        return {
            "current_replicas": self.current_replicas,
            "max_replicas": self.max_replicas,
            "min_replicas": self.min_replicas,
            "cooldown_active": time.time() < self.cooldown_until,
            "recent_actions": self.action_history[-5:]
        }
