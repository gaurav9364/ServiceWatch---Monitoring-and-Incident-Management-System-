"""Atomic state transitions, one active incident per service via PostgreSQL row locking."""
from datetime import timedelta
import logging
from sqlalchemy import select, func, case
from sqlalchemy.orm import Session
from app.models import Service, Check, Incident, Alert, now

log = logging.getLogger(__name__)
ACTIVE = ("OPEN", "ACKNOWLEDGED")

def add_alert(db, incident, kind, message):
    db.flush()
    db.add(Alert(incident_id=incident.id, kind=kind, message=message))

def record_check(db: Session, service: Service, result):
    timestamp = now()
    check = Check(service_id=service.id, checked_at=timestamp, status=result.status,
                  latency_ms=result.latency_ms, http_status=result.http_status, error=result.error)
    db.add(check)
    service.status = result.status
    service.last_checked_at = timestamp
    service.last_latency_ms = result.latency_ms
    service.last_http_status = result.http_status
    service.next_check_at = timestamp + timedelta(seconds=service.interval_seconds)
    service.consecutive_failures = 0 if result.status == "UP" else service.consecutive_failures + 1
    active = db.scalar(select(Incident).where(Incident.service_id == service.id, Incident.status.in_(ACTIVE)))
    if result.status == "UP" and active:
        active.status = "RESOLVED"
        active.resolved_at = timestamp
        add_alert(db, active, "RESOLVED", f"{service.name} recovered")
    elif service.consecutive_failures >= service.failure_threshold and active is None:
        incident = Incident(service_id=service.id, status="OPEN",
                            title=f"{service.name}: {result.error or result.status}", opened_at=timestamp)
        db.add(incident)
        add_alert(db, incident, "OPENED", f"{service.name} triggered an incident")
    db.flush()
    return check

def run_check(db, service_id, probe_fn, cache, *, due_only=False):
    # Hold the row lock through the bounded HTTP probe and DB commit. Manual
    # checks and worker checks cannot race for the same service on PostgreSQL.
    stmt = select(Service).where(Service.id == service_id, Service.enabled.is_(True))
    if due_only:
        stmt = stmt.where(Service.next_check_at <= now())
    service = db.scalar(stmt.with_for_update(skip_locked=True))
    if service is None:
        db.rollback()
        return None
    result = probe_fn(service.url, service.timeout_seconds, service.latency_threshold_ms)
    check = record_check(db, service, result)
    db.commit()
    cache.invalidate()
    log.info("service_check", extra={"service_id":service_id,"status":result.status,"latency_ms":result.latency_ms})
    return check

def dashboard(db):
    cutoff = now() - timedelta(hours=24)
    services = db.scalars(select(Service).order_by(Service.id)).all()
    enabled = [s for s in services if s.enabled]
    total, available, latency = db.execute(select(
        func.count(Check.id),
        func.coalesce(func.sum(case((Check.status.in_(("UP","SLOW")), 1), else_=0)),0),
        func.avg(Check.latency_ms)
    ).join(Service, Service.id == Check.service_id).where(Check.checked_at >= cutoff, Service.enabled.is_(True))).one()
    active = db.scalar(select(func.count(Incident.id)).where(Incident.status.in_(ACTIVE))) or 0
    return {"enabled":len(enabled), "up":sum(s.status=="UP" for s in enabled),
            "slow":sum(s.status=="SLOW" for s in enabled),"down":sum(s.status=="DOWN" for s in enabled),
            "unknown":sum(s.status=="UNKNOWN" for s in enabled),"active_incidents":active,
            "checks_24h":total,"availability_24h":round(100*available/total,2) if total else None,
            "avg_latency_ms":round(float(latency)) if latency is not None else None}
