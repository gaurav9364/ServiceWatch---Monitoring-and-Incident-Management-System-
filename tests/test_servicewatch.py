import httpx
import pytest
from sqlalchemy import select
from app.auth import hash_password,verify_password
from app.models import AuthSession
from app.probe import ProbeResult,probe,validate_target

def check(client,service):
    return client.post(f"/api/v1/services/{service['id']}/check")

def login_as(client,role):
    r=client.post("/api/v1/auth/login",json={"email":role+"@example.com","password":"local-test-password"})
    assert r.status_code==200
    client.headers["Authorization"]="Bearer "+r.json()["access_token"]

def test_password_hash():
    h=hash_password("test-password")
    assert h!="test-password" and verify_password("test-password",h)
    assert not verify_password("bad",h)

@pytest.mark.parametrize("url",["http://169.254.169.254/","file:///etc/passwd","http://demo:8083@evil.test/","http://demo:8083\\@evil.test","http://demo:8083/#secret","http://demo:8084/"])
def test_forbidden_target(url):
    with pytest.raises(ValueError):validate_target(url)

def test_probe_success():
    assert probe("http://demo:8083/health",2,2000,httpx.MockTransport(lambda r:httpx.Response(200))).status=="UP"

def test_probe_http_error():
    r=probe("http://demo:8083/health",2,1000,httpx.MockTransport(lambda r:httpx.Response(503)))
    assert r.status=="DOWN" and r.http_status==503

def test_redirect_not_followed():
    paths=[]
    def handler(r):
        paths.append(str(r.url))
        return httpx.Response(302,headers={"Location":"http://evil.test/"})
    assert probe("http://demo:8083/health",2,1000,httpx.MockTransport(handler)).status=="DOWN"
    assert len(paths)==1

def test_timeout():
    def handler(r):raise httpx.ReadTimeout("timeout")
    assert probe("http://demo:8083/health",2,500,httpx.MockTransport(handler)).error=="Request timed out"

def test_unknown_then_up(client,service):
    assert service["status"]=="UNKNOWN"
    r=check(client,service)
    assert r.status_code==201 and r.json()["status"]=="UP"
    assert client.get("/api/v1/services").json()[0]["status"]=="UP"

def test_duplicate_name(client,service):
    r=client.post("/api/v1/services",json={"name":"Test API","url":"http://demo:8083/stable"})
    assert r.status_code==409

def test_invalid_interval(client):
    assert client.post("/api/v1/services",json={"name":"Example","url":"http://demo:8083/health","interval_seconds":0}).status_code==422

def test_untrusted_url(client):
    assert client.post("/api/v1/services",json={"name":"Example","url":"https://example.com"}).status_code==422

def test_incident_lifecycle(env,service):
    c=env.client
    check(c,service)
    env.result.value=ProbeResult("DOWN",15,503,"HTTP 503")
    assert check(c,service).status_code==201
    assert c.get("/api/v1/incidents").json()==[]
    check(c,service);check(c,service)
    incidents=c.get("/api/v1/incidents").json()
    assert len(incidents)==1 and incidents[0]["status"]=="OPEN"
    iid=incidents[0]["id"]
    ack=c.post(f"/api/v1/incidents/{iid}/acknowledge",json={"note":"Checked demo target"})
    assert ack.status_code==200 and ack.json()["status"]=="ACKNOWLEDGED"
    assert c.post(f"/api/v1/incidents/{iid}/acknowledge",json={}).status_code==409
    env.result.value=ProbeResult("UP",30,200)
    check(c,service)
    assert c.get("/api/v1/incidents").json()[0]["status"]=="RESOLVED"
    assert [a["kind"] for a in c.get("/api/v1/alerts").json()]==["RESOLVED","ACKNOWLEDGED","OPENED"]
    assert len(c.get(f"/api/v1/services/{service['id']}/checks").json())==5

def test_slow_incident(env,service):
    env.result.value=ProbeResult("SLOW",1500,200,"Latency threshold exceeded")
    check(env.client,service);check(env.client,service)
    assert env.client.get("/api/v1/incidents").json()[0]["status"]=="OPEN"
    assert env.client.get("/api/v1/dashboard").json()["availability_24h"]==100

def test_cache_invalidation(client,service):
    a=client.get("/api/v1/dashboard"); b=client.get("/api/v1/dashboard")
    assert a.headers["x-cache"]=="MISS" and b.headers["x-cache"]=="HIT"
    check(client,service)
    r=client.get("/api/v1/dashboard")
    assert r.headers["x-cache"]=="MISS" and r.json()["up"]==1

def test_pause_resume(client,service):
    path=f"/api/v1/services/{service['id']}"
    assert client.patch(path,json={"enabled":False}).json()["enabled"] is False
    assert check(client,service).status_code==409
    assert client.patch(path,json={"enabled":True}).json()["status"]=="UNKNOWN"
    assert check(client,service).status_code==201

def test_viewer(client,service):
    login_as(client,"viewer")
    assert client.get("/api/v1/services").status_code==200
    assert check(client,service).status_code==403
    assert client.get("/api/v1/users").status_code==403
    assert client.post("/api/v1/demo/mode",json={"mode":"down"}).status_code==403

def test_operator(client,service):
    login_as(client,"operator")
    assert check(client,service).status_code==201
    assert client.patch(f"/api/v1/services/{service['id']}",json={"enabled":False}).status_code==403

def test_login_logout(client):
    assert client.post("/api/v1/auth/login",json={"email":"admin@example.com","password":"wrong"}).status_code==401
    assert client.post("/api/v1/auth/logout").status_code==204
    assert client.get("/api/v1/dashboard").status_code==401

def test_expired_auth(env):
    from datetime import datetime,timezone,timedelta
    with env.factory() as db:
        for s in db.scalars(select(AuthSession)):
            s.expires_at=datetime.now(timezone.utc)-timedelta(seconds=1)
        db.commit()
    assert env.client.get("/api/v1/services").status_code==401

def test_frontend(client):
    r=client.get("/app/")
    assert r.status_code==200 and "ServiceWatch" in r.text
    assert client.get("/static/app.js").status_code==200
    assert client.get("/openapi.json").status_code==200
