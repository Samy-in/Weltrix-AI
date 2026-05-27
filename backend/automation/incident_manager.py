import time


class IncidentManager:
    """Tracks self-healing incident lifecycles.
    
    An incident represents a full anomaly event:
    DETECTED → SCALING → [SHEDDING] → RECOVERED
    
    Each phase is timestamped, creating an audit trail showing
    the system detected and resolved the issue autonomously.
    """

    def __init__(self, max_history=20):
        self.incidents = []
        self.max_history = max_history
        self._next_id = 1
        self._active_incident = None

    def open_incident(self, trigger_reason, risk_level, risk_score):
        """Start tracking a new incident. Returns the incident dict."""
        if self._active_incident:
            # Already handling an incident — don't open duplicate
            return self._active_incident

        incident = {
            "id": self._next_id,
            "status": "ACTIVE",
            "start_time": time.time(),
            "start_time_str": time.strftime("%H:%M:%S"),
            "end_time": None,
            "duration_seconds": None,
            "trigger": trigger_reason,
            "peak_risk_level": risk_level,
            "peak_risk_score": risk_score,
            "phases": [
                {
                    "phase": "DETECTED",
                    "time": time.strftime("%H:%M:%S"),
                    "timestamp": time.time(),
                    "detail": f"Anomaly detected: {trigger_reason}"
                }
            ]
        }
        self._next_id += 1
        self._active_incident = incident
        self.incidents.append(incident)

        # Trim history
        if len(self.incidents) > self.max_history:
            self.incidents = self.incidents[-self.max_history:]

        return incident

    def add_phase(self, phase_name, detail=""):
        """Add a phase to the active incident."""
        if not self._active_incident:
            return None

        phase = {
            "phase": phase_name,
            "time": time.strftime("%H:%M:%S"),
            "timestamp": time.time(),
            "detail": detail
        }
        self._active_incident["phases"].append(phase)

        # Update peak risk if applicable
        return phase

    def update_peak(self, risk_level, risk_score):
        """Update the peak risk seen during this incident."""
        if not self._active_incident:
            return
        if risk_score > self._active_incident["peak_risk_score"]:
            self._active_incident["peak_risk_score"] = risk_score
            self._active_incident["peak_risk_level"] = risk_level

    def close_incident(self):
        """Mark the active incident as resolved."""
        if not self._active_incident:
            return None

        now = time.time()
        self._active_incident["status"] = "RESOLVED"
        self._active_incident["end_time"] = now
        self._active_incident["duration_seconds"] = round(
            now - self._active_incident["start_time"], 1
        )
        self._active_incident["phases"].append({
            "phase": "RECOVERED",
            "time": time.strftime("%H:%M:%S"),
            "timestamp": now,
            "detail": "System returned to normal. Incident resolved autonomously."
        })

        resolved = self._active_incident
        self._active_incident = None
        return resolved

    def get_active(self):
        """Get the currently active incident, or None."""
        return self._active_incident

    def get_history(self, limit=10):
        """Get recent incidents (most recent first)."""
        return list(reversed(self.incidents[-limit:]))

    def get_summary(self):
        """Get overall incident statistics."""
        resolved = [i for i in self.incidents if i["status"] == "RESOLVED"]
        avg_duration = 0
        if resolved:
            avg_duration = round(
                sum(i["duration_seconds"] for i in resolved) / len(resolved), 1
            )

        return {
            "total_incidents": len(self.incidents),
            "active_incident": self._active_incident is not None,
            "resolved_count": len(resolved),
            "avg_resolution_seconds": avg_duration,
            "last_incident": self.incidents[-1] if self.incidents else None
        }
