from pathlib import Path
from time import perf_counter
import logging
import uuid
from typing import Annotated
import httpx
from fastapi import FastAPI, Depends, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.auth import router as auth_router, CurrentUser, admin_only, write_access
from app.cache import DashboardCache, get_cache
from app.config import settings
from app.db import get_db
from app.models import Service, Check, Incident, Alert, now
from app.schemas import ServiceCreate, ServiceRead, CheckRead, IncidentRead, AlertRead, EnabledInput, AckInput, DemoInput
from app.monitor import dashboard, run_check, add_alert
from app.probe import get_probe
from app.metrics import registry, requests, duration, generate_latest, CONTENT_TYPE_LATEST
from app.logconfig import configure_logging

configure_logging()
log = logging.getLogger(__name__)
app = FastAPI(title="ServiceWatch | Monitoring & Incident Management", version="1.0.0")
app.include_router(auth_router)
DB = Annotated[Session, Depends(get_db)]
Cache = Annotated[DashboardCache, Depends(get_cache)]
Writer = Annotated[object, Depends(write_access)]
Admin = Annotated[object, Depends(admin_only)]
frontend = Path(__file__).resolve().parents[1] / "frontend"
app.mount("/static", StaticFiles(directory=frontend), name="static")

@app.middleware("http")
async def observe(request: Request, call_next):
    start = perf_counter()
    request_id = uuid.uuid4().hex
    try:
        response = await call_next(request)
    except Exception:
        log.exception("unhandled_request_failure",extra={"request_id":request_id})
        response = JSONResponse({"detail":"Internal server error", "request_id":request_id},status_code=500)
    elapsed = perf_counter()-start
    route = getattr(request.scope.get("route"), "path", "unmatched")
    if request.url.path.startswith("/api/"):
        requests.labels(request.method,route,str(response.status_code)).inc()
        duration.labels(request.method,route).observe(elapsed)
        log.info("http_request",extra={"request_id":request_id,"method":request.method,"path":route,
                                     "status":response.status_code,"latency_ms":round(elapsed*1000,2)})
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; connect-src 'self'; base-uri 'none'; form-action 'self'" if request.url.path not in ("/docs","/redoc") else "frame-ancestors 'none'"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response

@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse("/app/")

@app.get("/app/", include_in_schema=False)
def ui():
    return FileResponse(frontend/"index.html",headers={"Cache-Control":"no-cache"})

@app.get("/health", tags=["Operations"])
def health():
    return {"status":"ok"}

@app.get("/ready", tags=["Operations"])
def ready(db: DB, cache: Cache):
    try:
        db.execute(text("SELECT 1"))
        redis_ok = bool(cache.client.ping())
    except Exception:
        raise HTTPException(503,"Database or Redis not ready")
    return {"status":"ready","database":True,"redis":redis_ok}

@app.get("/metrics", include_in_schema=False)
def metrics():
    # Unauthenticated for the local Prometheus scraper. Do not expose publicly.
    return Response(generate_latest(registry),media_type=CONTENT_TYPE_LATEST)

@app.get("/api/v1/dashboard",tags=["Overview"])
def overview(user: CurrentUser, db: DB, cache: Cache, response: Response):
    data = cache.read()
    if data is not None:
        response.headers["X-Cache"] = "HIT"
        return data
    data = dashboard(db)
    cache.write(data)
    response.headers["X-Cache"] = "MISS"
    return data

@app.get("/api/v1/services",response_model=list[ServiceRead],tags=["Services"])
def services(user: CurrentUser,db: DB):
    return db.scalars(select(Service).order_by(Service.id)).all()

@app.post("/api/v1/services",response_model=ServiceRead,status_code=201,tags=["Services"])
def create_service(payload: ServiceCreate,user: Admin,db: DB,cache: Cache):
    s = Service(**payload.model_dump())
    db.add(s)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409,"Service name already exists")
    cache.invalidate()
    return s

def get_service(db,id,lock=False):
    stmt = select(Service).where(Service.id==id)
    s = db.scalar(stmt.with_for_update() if lock else stmt)
    if not s:
        raise HTTPException(404,"Service not found")
    return s

@app.patch("/api/v1/services/{service_id}",response_model=ServiceRead,tags=["Services"])
def set_enabled(service_id:int,payload:EnabledInput,user:Admin,db:DB,cache:Cache):
    s=get_service(db,service_id,True)
    if s.enabled != payload.enabled:
        s.enabled=payload.enabled
        if s.enabled:
            s.status="UNKNOWN"
            s.consecutive_failures=0
            s.next_check_at=now()
        # Existing incidents stay open until a successful check after resume.
        db.commit()
        cache.invalidate()
    return s

@app.post("/api/v1/services/{service_id}/check",response_model=CheckRead,status_code=201,tags=["Checks"])
def check_now(service_id:int,user:Writer,db:DB,cache:Cache,probe_fn=Depends(get_probe)):
    # Do not start a transaction before acquiring the service lock.
    check=run_check(db,service_id,probe_fn,cache)
    if check is None:
        get_service(db,service_id)
        raise HTTPException(409,"Monitor paused or a check is already running")
    return check

@app.get("/api/v1/services/{service_id}/checks",response_model=list[CheckRead],tags=["Checks"])
def checks(service_id:int,user:CurrentUser,db:DB,limit:int=Query(50,ge=1,le=200)):
    get_service(db,service_id)
    return db.scalars(select(Check).where(Check.service_id==service_id).order_by(Check.checked_at.desc(),Check.id.desc()).limit(limit)).all()

@app.get("/api/v1/incidents",response_model=list[IncidentRead],tags=["Incidents"])
def incidents(user:CurrentUser,db:DB,limit:int=Query(100,ge=1,le=200)):
    return db.scalars(select(Incident).order_by(Incident.opened_at.desc()).limit(limit)).all()

@app.post("/api/v1/incidents/{incident_id}/acknowledge",response_model=IncidentRead,tags=["Incidents"])
def acknowledge(incident_id:int,payload:AckInput,user:Writer,db:DB,cache:Cache):
    initial=db.get(Incident,incident_id)
    if not initial:
        raise HTTPException(404,"Incident not found")
    # Same lock order as check worker. Refresh incident state after locking.
    get_service(db,initial.service_id,True)
    db.refresh(initial)
    if initial.status!="OPEN":
        raise HTTPException(409,"Only open incidents can be acknowledged")
    initial.status="ACKNOWLEDGED"
    initial.acknowledged_at=now()
    initial.acknowledged_by=user.id
    initial.note=payload.note
    add_alert(db,initial,"ACKNOWLEDGED",f"Incident {initial.id} acknowledged")
    db.commit()
    cache.invalidate()
    return initial

@app.get("/api/v1/alerts",response_model=list[AlertRead],tags=["Alerts"])
def alerts(user:CurrentUser,db:DB,limit:int=Query(100,ge=1,le=200)):
    return db.scalars(select(Alert).order_by(Alert.created_at.desc(),Alert.id.desc()).limit(limit)).all()

@app.get("/api/v1/demo/mode",tags=["Demo"])
def demo_mode(user:Admin):
    try:
        r=httpx.get(settings().demo_origin+"/mode",timeout=2,trust_env=False)
        r.raise_for_status()
        return r.json()
    except (httpx.HTTPError,ValueError):
        raise HTTPException(503,"Demo target unavailable")

@app.post("/api/v1/demo/mode",tags=["Demo"])
def demo_set(payload:DemoInput,user:Admin):
    try:
        r=httpx.post(settings().demo_origin+"/mode/"+payload.mode,timeout=2,trust_env=False)
        r.raise_for_status()
        return r.json()
    except (httpx.HTTPError,ValueError):
        raise HTTPException(503,"Demo target unavailable")
