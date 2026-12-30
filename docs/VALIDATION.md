# Validation report

Validated with Python 3.12, real PostgreSQL 16 and Redis, and Chromium.

- 24 pytest cases passed on SQLite/fake Redis.
- 24 pytest cases passed against a dedicated real PostgreSQL database and real Redis. One third-party Starlette/AnyIO deprecation warning, zero test failures.
- Alembic applied the initial migration on both SQLite and PostgreSQL; alembic check reported no pending changes.
- Live services: separate FastAPI API, demo target and polling worker processes, connected to PostgreSQL and Redis. Admin creation and idempotent demo seed worked. Worker independently detected healthy target services; manually triggered failure and recovery created/resolved an incident.
- Metrics endpoint returned valid Prometheus exposition parsed with prometheus_client.
- Chromium: interactive admin login, outage simulation, manual checks, incident acknowledgement, recovery, probe history, user creation, viewer restrictions, session reload and 390px mobile no horizontal overflow. No JavaScript runtime errors.
- Compose, monitoring configuration and workflow YAML parsed successfully; provisioned Grafana dashboard JSON parsed.
- Docker Engine, Prometheus server and Grafana server were not installed in this execution environment. Their actual container startup, scrape/rule evaluation and dashboard provisioning need to be checked on the user's Docker Desktop. GitHub Actions will execute after the repository is pushed, not yet tested on GitHub.
- Test/demo accounts and databases used for validation are not bundled. No credentials for the application are preinstalled.
