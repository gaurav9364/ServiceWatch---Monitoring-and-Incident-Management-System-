"""Idempotent demo monitor registration. No default users/passwords."""
from sqlalchemy import select
from app.config import settings
from app.db import SessionLocal
from app.models import Service
from app.schemas import ServiceCreate
from app.cache import get_cache

def main():
    with SessionLocal() as db:
        for name,path in [("Customer API","/stable"),("Order Processing API","/health")]:
            if db.scalar(select(Service.id).where(Service.name==name)) is None:
                data=ServiceCreate(name=name,url=settings().demo_origin+path, interval_seconds=15,
                    timeout_seconds=3,latency_threshold_ms=800,failure_threshold=2)
                db.add(Service(**data.model_dump()))
        db.commit()
    get_cache().invalidate()
    print("Demo monitors ready. Use the Demo controls to simulate outages and recovery.")
if __name__=="__main__":
    main()
