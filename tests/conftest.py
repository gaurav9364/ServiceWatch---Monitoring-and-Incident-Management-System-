import os
import uuid
from pathlib import Path
from types import SimpleNamespace
import fakeredis
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from redis import Redis
from sqlalchemy import delete
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker
from app.auth import get_auth_db, hash_password
from app.cache import DashboardCache,get_cache
from app.db import make_engine,get_db
from app.main import app
from app.models import Alert, Incident, Check, Service, AuthSession, User
from app.probe import get_probe,ProbeResult

@pytest.fixture(scope="session")
def engine(tmp_path_factory):
    url=os.getenv("TEST_DATABASE_URL")
    if url:
        x=make_url(url)
        if x.get_backend_name()!="postgresql" or x.database!="servicewatch_test":
            raise RuntimeError("Use a dedicated PostgreSQL database named servicewatch_test")
    else:
        url="sqlite:///"+str(tmp_path_factory.mktemp("sw")/"tests.sqlite")
    eng=make_engine(url)
    cfg=Config(str(Path(__file__).resolve().parents[1]/"alembic.ini"))
    with eng.begin() as conn:
        cfg.attributes["connection"]=conn
        command.upgrade(cfg,"head")
    yield eng
    eng.dispose()

@pytest.fixture
def env(engine):
    factory=sessionmaker(bind=engine,expire_on_commit=False)
    def clear():
        with engine.begin() as db:
            for m in (Alert,Incident,Check,Service,AuthSession,User):
                db.execute(delete(m))
    clear()
    with factory() as db:
        for role in ("ADMIN","OPERATOR","VIEWER"):
            db.add(User(email=role.lower()+"@example.com",name=role,password_hash=hash_password("local-test-password"),role=role,active=True))
        db.commit()
    redis_url=os.getenv("TEST_REDIS_URL")
    cache=DashboardCache(Redis.from_url(redis_url) if redis_url else fakeredis.FakeRedis(),key="servicewatch:test:"+uuid.uuid4().hex)
    result=SimpleNamespace(value=ProbeResult("UP",42,200))
    def probe(*args):
        return result.value
    def session():
        with factory() as db:
            yield db
    app.dependency_overrides.update({get_db:session,get_auth_db:session,get_cache:lambda:cache,get_probe:lambda:probe})
    with TestClient(app) as c:
        login=c.post("/api/v1/auth/login",json={"email":"admin@example.com","password":"local-test-password"})
        assert login.status_code==200,login.text
        c.headers["Authorization"]="Bearer "+login.json()["access_token"]
        yield SimpleNamespace(client=c,result=result,cache=cache,factory=factory)
    app.dependency_overrides.clear()
    cache.invalidate()
    cache.client.close()
    clear()

@pytest.fixture
def client(env):return env.client

@pytest.fixture
def service(client):
    r=client.post("/api/v1/services",json={"name":"Test API","url":"http://demo:8083/health","failure_threshold":2})
    assert r.status_code==201,r.text
    return r.json()
