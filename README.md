# ServiceWatch

A full-stack application monitoring and incident management system designed as a software engineering portfolio project. It schedules HTTP health checks, tracks availability and response times, detects failures, records incidents, and visualizes metrics. Plain HTML, CSS and JavaScript; no React or Node build step.

## Features

- Versioned FastAPI REST endpoints, Pydantic validation, OpenAPI documentation.
- PostgreSQL persistence and Alembic migrations for monitors, probe history, users, sessions, incidents and alerts.
- Scheduled checks in an independent Python worker; manual checks; configurable interval, timeout, latency threshold and consecutive failure threshold.
- Incident lifecycle: OPEN → ACKNOWLEDGED → RESOLVED. Each transition generates an in-app alert. Healthy probes resolve active incidents. Paused monitors retain incidents until a healthy check after resuming.
- Session-based bearer authentication with scrypt password hashes, hashed expiring tokens, logout and ADMIN / OPERATOR / VIEWER authorization.
- Redis cache-aside dashboard with a 10-second default TTL, invalidated after writes; PostgreSQL fallback if Redis fails. Cache freshness is bounded by TTL under concurrent updates.
- Prometheus HTTP request counters, latency histograms and database-backed probe gauges; provisioned Grafana operations dashboard; Prometheus alert rules.
- JSON structured application/worker logs, request IDs and centralized unexpected-error responses.
- Docker Compose, pytest tests and GitHub Actions workflow.

## Architecture

```text
Browser (HTML/CSS/JS) --> FastAPI API --> PostgreSQL
                          |      |          ^
                          |      +--> Redis | (cache)
                          |                 |
                          +-- /metrics      Python polling worker
                                ^             |
                                |             +--> Allowed HTTP targets
                            Prometheus                 (demo service)
                                ^
                                |
                             Grafana
```

The API owns requests and auth. The independent worker polls due targets and saves a probe plus incident changes in a single transaction. PostgreSQL row locks coordinate scheduled and manual checks for each target. Redis never owns monitoring state.

## Run locally (Windows / VS Code)

1. Install/start Docker Desktop (WSL 2 backend). Wait until Engine running.
2. Extract the project ZIP, then open the inner **servicewatch** folder in VS Code with File > Open Folder. Open Terminal > New Terminal (PowerShell).
3. Confirm `compose.yaml`, `Dockerfile` and `.env.example` are present:

```powershell
Get-ChildItem -Force
docker --version
docker compose version
```

   If Docker isn't recognized with your per-user install, add the installed binaries to the current VS Code terminal PATH:

```powershell
$env:Path += ";$env:LOCALAPPDATA\Programs\DockerDesktop\resources\bin"
docker --version
```

4. Create local config (only if it does not already exist):

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
docker compose config --quiet
docker compose up --build -d
docker compose ps
```

   Keep the supplied local database user/database names for the commands below. You can change the local credentials before first startup; if changing the PostgreSQL password, use URL-safe characters because the DSN is constructed in Compose. Do not publish your .env file. First startup downloads images and may take several minutes. Wait for api healthy and worker running.

5. Create a ServiceWatch admin. There is intentionally no default application account.

```powershell
docker compose exec api python -m scripts.create_admin
```

   Enter your name, email and a password of at least 12 characters, then confirm it. Password characters may not appear while you type.

6. Create two safe local demo monitors (repeatable without duplicates).

```powershell
docker compose exec api python -m scripts.seed_demo
```

7. Open http://localhost:8082/app/ and sign in. Wait 15 seconds for scheduled checks. Open Monitors, select **Down**, then either let two scheduled checks run or click **Check now** twice for Order Processing API. Open Incidents, acknowledge the incident and enter a troubleshooting note. Return to Monitors, select **Healthy**, then run another check. Incident changes to RESOLVED automatically. Alert history records all transitions. Try Slow too (1.5 seconds in the demo versus 800 ms threshold). Customer API stays healthy.

### Local endpoints

| URL | Purpose |
|---|---|
| http://localhost:8082/app/ | ServiceWatch dashboard |
| http://localhost:8082/docs | Swagger / API exploration |
| http://localhost:8082/ready | DB + Redis readiness |
| http://localhost:8082/metrics | Prometheus exposition |
| http://localhost:9091/targets | Prometheus target; API should be UP |
| http://localhost:9091/alerts | Prometheus rule states |
| http://localhost:3001 | Grafana |

Grafana has a separate login: `GRAFANA_ADMIN_USER` and `GRAFANA_ADMIN_PASSWORD` in .env (default admin / servicewatch_grafana_dev for local use). Open **Dashboards > ServiceWatch > ServiceWatch Operations**. Set time range Last 15 minutes. Wait for a few scrapes and generate some checks. No manual data source setup needed. The app's external-tool links use the default ports; if you change host ports, visit the new addresses directly. Prometheus rules show pending/firing status; there is no email/SMS delivery or Alertmanager. The app itself creates persistent in-app alerts immediately when incident thresholds are met.

## Use Swagger

Sign in using POST /api/v1/auth/login with your admin credentials. Copy the **access_token** value. Click Authorize and paste the token only (Swagger adds Bearer automatically). Try GET /api/v1/services; POST /api/v1/services/{service_id}/check; GET /api/v1/incidents; GET /api/v1/alerts. Use POST /api/v1/auth/logout to invalidate the active token. The UI and Swagger use independent sessions when separately signed in.

Example monitor payload:
```json
{
  "name": "Example Health API",
  "url": "http://demo:8083/stable",
  "interval_seconds": 15,
  "timeout_seconds": 3,
  "latency_threshold_ms": 800,
  "failure_threshold": 2
}
```

Only explicitly allowlisted origins are accepted. The demo internal host name works inside Docker, not necessarily from Windows. Use the built-in demo initially. For a trusted new target, update MONITOR_ALLOWED_ORIGINS in .env with a comma-separated list of exact scheme/host/port origins, then recreate api and worker. Never allow arbitrary, untrusted or sensitive internal targets. Probe requests do not follow redirects or use proxies, and response bodies are not downloaded. The allowlist assumes trusted DNS/hosts; this is not a general-purpose SSRF-resistant public service.

## Automated tests

Fast test suite, using isolated SQLite and fake Redis:
```powershell
docker compose exec api python -m pytest -q
```

Real PostgreSQL and Redis test suite (default development credentials):
```powershell
docker compose exec db createdb -U servicewatch servicewatch_test
docker compose exec -e TEST_DATABASE_URL=postgresql+psycopg://servicewatch:servicewatch_dev@db:5432/servicewatch_test -e TEST_REDIS_URL=redis://redis:6379/1 api python -m pytest -q
```
If the test database already exists, skip the createdb command. Tests accept only a PostgreSQL database named servicewatch_test and clear **test** tables; never use production data. Test Redis keys are unique and cleaned, using logical DB 1 in the command. If you changed credentials, update the test URL. GitHub Actions uses separate service containers.

## Troubleshooting and maintenance

```powershell
docker compose ps
docker compose logs --tail 100 api
docker compose logs --tail 100 worker
docker compose logs --tail 100 prometheus grafana
docker compose exec api alembic current
docker compose exec api alembic check
docker compose exec db psql -U servicewatch -d servicewatch -c "SELECT id,name,status,last_checked_at FROM services;"
docker compose exec redis redis-cli GET servicewatch:dashboard:v1
```

- No .env.example? You are probably in the outer ZIP folder. Find compose.yaml and cd into the directory containing it.
- Port binding error: DB and Redis have no host ports; use API_PORT, GRAFANA_PORT or PROMETHEUS_PORT in .env to resolve a host port collision. Run docker compose up -d again and use new addresses.
- Docker command not found: PATH fix above or fully restart VS Code after installation.
- Dashboard empty: create demo monitors, inspect worker logs, check api readiness.
- HTTP 401 means sign in again; 403 means your role lacks permission; 409 means duplicate name, already acknowledged incident, paused or concurrently checked monitor. HTTP 422 means request data is invalid.
- If Grafana data is empty, check Prometheus /targets and wait for scrapes. The API p95 and rate charts need at least two scrape samples; generate API requests.
- Stop while preserving data: `docker compose down`. Start again: `docker compose up -d`. Do not use down -v unless you deliberately want to erase all local DB and metrics data.
- Rebuild after code changes: `docker compose up --build -d`.

## Folder structure

```text
app/          models, API/auth, caching, metrics, worker, incident lifecycle
frontend/     HTML, CSS, JavaScript (served by FastAPI)
alembic/      database migrations
scripts/      interactive admin creation, demo registration
tests/        unit and integration scenarios
monitoring/   Prometheus scrape/rules and Grafana provisioning + dashboard
.github/      GitHub Actions test workflow
compose.yaml  local multi-container architecture
```

## Security and limitations

A local development portfolio system, not production-ready. HTTP ports bind to 127.0.0.1; DB, Redis and demo target stay in the Compose network. Metrics and Prometheus are unauthenticated for local scraping; do not expose them publicly. Browser tokens are scoped to sessionStorage and expire after eight hours; production needs HTTPS, stronger session protections, brute-force prevention, account recovery, secrets rotation and audit retention. Demo mode is ephemeral and synthetic; no real customer services are monitored. In-app alerts only, no email/SMS. Availability is sample-based (HTTP 2xx, including slow probes); it is not a contractual uptime SLA. The worker is sequential with bounded per-check timeout, so very many/slow targets can delay schedules; production needs concurrency limits, hard overall deadlines, retention, and queueing. Probe history is retained indefinitely in PostgreSQL. No arbitrary public monitor registration. Grafana panel and Prometheus rules are preconfigured for the default local deployment; see validation report for actual test scope.

## GitHub

Open the inner project folder in VS Code and edit the README with your actual repository name if desired. Initialize Git if needed, inspect `git status` to ensure .env is ignored, stage and commit, then connect to your own empty GitHub repository. Do not store credentials. The included CI workflow runs on pushes/pull requests.
