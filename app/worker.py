"""Independent polling process. Multiple workers skip locked service rows."""
import logging
import time
from sqlalchemy import select
from app.config import settings
from app.db import SessionLocal
from app.models import Service, now
from app.monitor import run_check
from app.probe import probe
from app.cache import get_cache
from app.logconfig import configure_logging

log = logging.getLogger(__name__)

def poll_once():
    with SessionLocal() as db:
        ids = db.scalars(select(Service.id).where(Service.enabled.is_(True),Service.next_check_at<=now()).order_by(Service.next_check_at).limit(100)).all()
    for service_id in ids:
        try:
            with SessionLocal() as db:
                run_check(db, service_id, probe, get_cache(), due_only=True)
        except Exception:
            log.exception("check_failed", extra={"service_id":service_id})

def main():
    configure_logging()
    log.info("worker_started")
    while True:
        try:
            poll_once()
        except Exception:
            log.exception("poll_failed")
        time.sleep(settings().poll_seconds)

if __name__ == "__main__":
    main()
