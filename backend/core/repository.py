"""Data access. Keeps SQLAlchemy out of the API handlers and the scraper loop."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import delete, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from core.models import (EngineState, Incident, IncidentPhase, MetricSample,
                         ScalingAction)


# ── Engine state (replaces the API's module globals) ──────────────────────

async def set_state(session: AsyncSession, key: str, value: dict) -> None:
    existing = await session.get(EngineState, key)
    if existing is None:
        session.add(EngineState(key=key, value=value))
    else:
        existing.value = value
        existing.updated_at = datetime.now(timezone.utc)


async def get_state(session: AsyncSession, key: str, default: dict | None = None) -> dict:
    row = await session.get(EngineState, key)
    return row.value if row else (default if default is not None else {})


# ── Metric samples ────────────────────────────────────────────────────────

async def add_metric_sample(session: AsyncSession, *, cpu: float, memory: float,
                            latency: float, risk_score: float = 0.0,
                            risk_level: str = "LOW",
                            is_simulated: bool = False) -> MetricSample:
    sample = MetricSample(cpu=cpu, memory=memory, latency=latency,
                          risk_score=risk_score, risk_level=risk_level,
                          is_simulated=is_simulated)
    session.add(sample)
    return sample


async def recent_samples(session: AsyncSession, limit: int = 60) -> list[MetricSample]:
    result = await session.execute(
        select(MetricSample).order_by(desc(MetricSample.recorded_at)).limit(limit)
    )
    return list(reversed(result.scalars().all()))


async def prune_samples(session: AsyncSession, keep: int) -> int:
    """Bound the table so an unattended run cannot fill the disk."""
    total = await session.scalar(select(func.count(MetricSample.id))) or 0
    if total <= keep:
        return 0
    cutoff = await session.scalar(
        select(MetricSample.id).order_by(desc(MetricSample.id)).offset(keep).limit(1)
    )
    if cutoff is None:
        return 0
    await session.execute(delete(MetricSample).where(MetricSample.id <= cutoff))
    return total - keep


# ── Incidents ─────────────────────────────────────────────────────────────

async def active_incident(session: AsyncSession) -> Incident | None:
    result = await session.execute(
        select(Incident).where(Incident.status == "ACTIVE")
        .options(selectinload(Incident.phases))
        .order_by(desc(Incident.started_at)).limit(1)
    )
    return result.scalars().first()


async def open_incident(session: AsyncSession, *, trigger: str, risk_level: str,
                        risk_score: float) -> Incident:
    incident = Incident(trigger=trigger, peak_risk_level=risk_level,
                        peak_risk_score=risk_score, status="ACTIVE")
    incident.phases.append(
        IncidentPhase(phase="DETECTED", detail=f"Anomaly detected: {trigger}")
    )
    session.add(incident)
    await session.flush()
    return incident


async def add_phase(session: AsyncSession, incident: Incident, phase: str,
                    detail: str = "") -> None:
    session.add(IncidentPhase(incident_id=incident.id, phase=phase, detail=detail))


async def update_peak(session: AsyncSession, incident: Incident,
                      risk_level: str, risk_score: float) -> None:
    if risk_score > incident.peak_risk_score:
        incident.peak_risk_score = risk_score
        incident.peak_risk_level = risk_level


async def close_incident(session: AsyncSession, incident: Incident) -> Incident:
    now = datetime.now(timezone.utc)
    started = incident.started_at
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    incident.status = "RESOLVED"
    incident.ended_at = now
    incident.duration_seconds = round((now - started).total_seconds(), 1)
    session.add(IncidentPhase(
        incident_id=incident.id, phase="RECOVERED",
        detail="System returned to normal. Incident resolved autonomously.",
    ))
    return incident


async def incident_history(session: AsyncSession, limit: int = 10) -> list[Incident]:
    result = await session.execute(
        select(Incident).options(selectinload(Incident.phases))
        .order_by(desc(Incident.started_at)).limit(limit)
    )
    return list(result.scalars().all())


async def incident_summary(session: AsyncSession) -> dict:
    total = await session.scalar(select(func.count(Incident.id))) or 0
    resolved = await session.scalar(
        select(func.count(Incident.id)).where(Incident.status == "RESOLVED")
    ) or 0
    avg = await session.scalar(
        select(func.avg(Incident.duration_seconds)).where(Incident.status == "RESOLVED")
    )
    active = await active_incident(session)
    return {
        "total_incidents": total,
        "resolved_count": resolved,
        "active_incident": active is not None,
        "avg_resolution_seconds": round(float(avg), 1) if avg else 0,
    }


# ── Scaling actions ───────────────────────────────────────────────────────

async def record_action(session: AsyncSession, action: dict) -> None:
    session.add(ScalingAction(
        action=action.get("action", "unknown"),
        message=action.get("message", ""),
        reason=action.get("reason", ""),
        from_replicas=action.get("from_replicas"),
        to_replicas=action.get("to_replicas"),
        payload=action,
    ))


async def recent_actions(session: AsyncSession, limit: int = 10) -> list[ScalingAction]:
    result = await session.execute(
        select(ScalingAction).order_by(desc(ScalingAction.occurred_at)).limit(limit)
    )
    return list(result.scalars().all())
