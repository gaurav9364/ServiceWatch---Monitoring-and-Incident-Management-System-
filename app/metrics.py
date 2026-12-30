"""Prometheus scrape metrics. Persisted monitor readings come from PostgreSQL."""
from prometheus_client import CollectorRegistry, Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST
from prometheus_client.core import GaugeMetricFamily
from sqlalchemy import select, func
from app.db import SessionLocal
from app.models import Service, Incident, Check
from app.monitor import ACTIVE

registry = CollectorRegistry()
requests = Counter("servicewatch_http_requests_total","API requests",["method","route","status"],registry=registry)
duration = Histogram("servicewatch_http_request_duration_seconds","API response time",["method","route"],registry=registry)

class MonitorCollector:
    def collect(self):
        up = GaugeMetricFamily("servicewatch_service_up","1 if last check returned 2xx, 0 otherwise",labels=["service"])
        healthy = GaugeMetricFamily("servicewatch_service_healthy","1 if last check UP, 0 otherwise",labels=["service"])
        latency = GaugeMetricFamily("servicewatch_service_latency_seconds","Last measured probe duration",labels=["service"])
        failures = GaugeMetricFamily("servicewatch_service_consecutive_failures","Consecutive down or slow probes",labels=["service"])
        age = GaugeMetricFamily("servicewatch_service_last_check_timestamp_seconds","Unix time of last check",labels=["service"])
        incidents = GaugeMetricFamily("servicewatch_active_incidents","Number of open/acknowledged incidents")
        with SessionLocal() as db:
            for s in db.scalars(select(Service).where(Service.enabled.is_(True), Service.last_checked_at.is_not(None))):
                label=[s.name]
                up.add_metric(label, int(s.status in ("UP","SLOW")))
                healthy.add_metric(label,int(s.status=="UP"))
                latency.add_metric(label,(s.last_latency_ms or 0)/1000)
                failures.add_metric(label,s.consecutive_failures)
                age.add_metric(label,s.last_checked_at.timestamp())
            incidents.add_metric([],db.scalar(select(func.count(Incident.id)).where(Incident.status.in_(ACTIVE))) or 0)
        yield from (up,healthy,latency,failures,age,incidents)

registry.register(MonitorCollector())
