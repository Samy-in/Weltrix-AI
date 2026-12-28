"""Persistent schema. Everything that used to live in module globals lands here."""
from datetime import datetime, timezone

from sqlalchemy import (JSON, Boolean, DateTime, Float, ForeignKey, Integer,
                        String, Text)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class MetricSample(Base):
    """One scrape tick. The dashboard's chart history now survives a restart."""
    __tablename__ = "metric_samples"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  default=utcnow, index=True)
    cpu: Mapped[float] = mapped_column(Float)
    memory: Mapped[float] = mapped_column(Float)
    latency: Mapped[float] = mapped_column(Float)
    risk_score: Mapped[float] = mapped_column(Float, default=0.0)
    risk_level: Mapped[str] = mapped_column(String(16), default="LOW")
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=False)


class Incident(Base):
    """A full anomaly event: DETECTED -> SCALING -> [SHEDDING] -> RECOVERED."""
    __tablename__ = "incidents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE", index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 default=utcnow, index=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True),
                                                      nullable=True)
    duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    trigger: Mapped[str] = mapped_column(Text, default="")
    peak_risk_level: Mapped[str] = mapped_column(String(16), default="LOW")
    peak_risk_score: Mapped[float] = mapped_column(Float, default=0.0)

    phases: Mapped[list["IncidentPhase"]] = relationship(
        back_populates="incident", cascade="all, delete-orphan",
        order_by="IncidentPhase.occurred_at",
    )

    def as_dict(self) -> dict:
        return {
            "id": self.id,
            "status": self.status,
            "start_time": self.started_at.timestamp() if self.started_at else None,
            "start_time_str": self.started_at.strftime("%H:%M:%S") if self.started_at else None,
            "end_time": self.ended_at.timestamp() if self.ended_at else None,
            "duration_seconds": self.duration_seconds,
            "trigger": self.trigger,
            "peak_risk_level": self.peak_risk_level,
            "peak_risk_score": self.peak_risk_score,
            "phases": [p.as_dict() for p in self.phases],
        }


class IncidentPhase(Base):
    __tablename__ = "incident_phases"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    incident_id: Mapped[int] = mapped_column(ForeignKey("incidents.id"), index=True)
    phase: Mapped[str] = mapped_column(String(32))
    detail: Mapped[str] = mapped_column(Text, default="")
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  default=utcnow)

    incident: Mapped[Incident] = relationship(back_populates="phases")

    def as_dict(self) -> dict:
        return {
            "phase": self.phase,
            "detail": self.detail,
            "time": self.occurred_at.strftime("%H:%M:%S"),
            "timestamp": self.occurred_at.timestamp(),
        }


class ScalingAction(Base):
    """Audit trail of every decision the autoscaler took, and why."""
    __tablename__ = "scaling_actions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  default=utcnow, index=True)
    action: Mapped[str] = mapped_column(String(32), index=True)
    message: Mapped[str] = mapped_column(Text, default="")
    reason: Mapped[str] = mapped_column(Text, default="")
    from_replicas: Mapped[int | None] = mapped_column(Integer, nullable=True)
    to_replicas: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Which shield invariant blocked the intent ("cooldown", "at_max_replicas",
    # ...) — set on denied rows, NULL on rows that actually executed.
    denied_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)

    def as_dict(self) -> dict:
        return {
            "action": self.action,
            "message": self.message,
            "reason": self.reason,
            "from_replicas": self.from_replicas,
            "to_replicas": self.to_replicas,
            "denied_by": self.denied_by,
            "time": self.occurred_at.strftime("%H:%M:%S"),
            "timestamp": self.occurred_at.timestamp(),
        }


class ForecastPoint(Base):
    """One predicted value, resolved against the sample that actually landed.

    Written by the scraper each tick (5 rows per metric per forecast), then
    resolved once the target sample arrives so forecast quality (MAPE) can
    be measured instead of just displayed.
    """
    __tablename__ = "forecast_points"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                default=utcnow, index=True)
    target_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                default=utcnow, index=True)
    metric: Mapped[str] = mapped_column(String(16))
    step: Mapped[int] = mapped_column(Integer)
    predicted: Mapped[float] = mapped_column(Float)
    actual: Mapped[float | None] = mapped_column(Float, nullable=True)
    abs_pct_error: Mapped[float | None] = mapped_column(Float, nullable=True)


class EngineState(Base):
    """Small key/value slots replacing the API's module globals.

    model_status, predictions, scaler_status, latest_metrics, pool_status.
    """
    __tablename__ = "engine_state"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 default=utcnow, onupdate=utcnow)
