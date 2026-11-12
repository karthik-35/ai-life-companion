# Milestone 1A verification

Status: **NOT VERIFIED** until every required gate below passes. Tests skipped due
to missing PostgreSQL, missing frontend tools, or blocked runtime access are unmet
gates. No commit or push is permitted as a completed milestone while these remain.

## Initial bootstrap in a permitted terminal

```sh
cd ~/Desktop/ai-life-companion
make env
make lock-backend
make lock-frontend
make install
```

The first two lock targets need registry access. Python resolution uses uv and
retains the existing lockfiles if either resolution fails. After successful
resolution, `backend/requirements.lock`, `backend/requirements-dev.lock`, and
`frontend/package-lock.json` must be reviewed and committed with the milestone.
Normal installation reads those files; the frontend uses `npm ci` exclusively.

## Required acceptance gates

Run `make verify`. It executes these real targets in order and stops on any failure:

```sh
make check
make db
make migrate
make test-integration
make test-docker
make up
make smoke
make test-vite-proxy
make test-recovery
```

`make check` requires Python/frontend lint, Python formatting, TypeScript checking,
backend unit tests, the frontend API tests, React component tests, GitHub setup safety
tests, and the production frontend build. The other targets require the following:

| Gate | Evidence |
| --- | --- |
| Database and migrations | PostgreSQL starts; Alembic applies both revisions and enables pgvector |
| PostgreSQL integration | Every integration case passes against the separate test DB; none skipped |
| pgvector | Extension version exists and vector distance calculation returns the expected value |
| Docker tests | Backend and frontend tests pass in the specified container runtimes |
| Stack startup | Database, API, and frontend become healthy; one-shot migration exits successfully |
| Production HTTP smoke | Frontend document, API liveness/readiness, and nginx proxy all pass |
| Vite proxy | A temporary Vite server on port 5174 reaches the real FastAPI health/readiness routes |
| Failure/recovery | Stop DB; liveness remains 200, readiness becomes 503; restore DB, readiness recovers without an API restart |

`make test-recovery` intentionally interrupts the local development database. It
does not delete data, and restores the database even if an outage assertion fails.
Do not run it against a shared or production stack. The supplementary integration
test that injects a failed connection is not a substitute for this real outage test.

`make test-vite-proxy` writes its startup log to `.local/validation/vite-proxy.log`
and always terminates its own server process. It does not stop existing servers.
Override `VITE_TEST_PORT` if 5174 is in use. For custom host ports, set `BACKEND_URL`
and `FRONTEND_URL` for the HTTP/proxy/recovery targets; use `API_PROXY_TARGET` when
starting a development server manually. Development PostgreSQL uses host port 5434
and the isolated test database uses 5435; both container ports remain 5432. When
moving the development host port, update `POSTGRES_PORT` and the port in the root
`DATABASE_URL` together. Set `TEST_POSTGRES_PORT` independently in the root `.env`
or process environment. The Make integration runner derives its URL from the
resolved Compose test service, so a port override requires no Makefile edit or
credential duplication. For direct pytest use, set `TEST_DATABASE_URL` explicitly;
`.env.test` is not automatically loaded. The CI PostgreSQL service and container
network connections retain their own internal port 5432.

After a gate fails, resolve the actual defect or prerequisite and rerun that gate
and any affected checks. Never relabel blocked commands as passing. A successful
offline `alembic --sql` check validates SQL generation only, not a migrated database.

## Completion and delivery

Inspect the UI at desktop/mobile widths and review loading, outage, retry, and
recovery behavior. Record actual commands and pass/fail/skip counts in the
engineering report. Follow the staged security and remote-history checks in
`docs/git-workflow.md`, commit the verified milestone, push, and verify the remote
commit equals the local commit. Report VERIFIED only after required checks pass.
