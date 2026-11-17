# AI Life Companion · Milestone 1C

React/TypeScript/Vite/Tailwind frontend, FastAPI service, PostgreSQL with pgvector,
SQLAlchemy models, and explicit Alembic migrations. Milestone 1A was completed,
verified, and pushed at `4227657`.

Milestones 1A and 1B are verified and pushed; the 1B baseline is `1d80cdf`.
Milestone 1C adds authenticated, persistent AI chat with OpenAI and local Ollama,
progressive streaming, saved conversation history, safe retries, and a responsive
companion interface. Existing authentication and workspace tools remain available.
See [chat setup, API, privacy, and limits](docs/chat.md), and the actual acceptance
results in the [engineering report](docs/engineering-report.md). Voice, long-term
memory, agents, and autonomous actions remain outside this milestone.

## Quick start with Docker

Prerequisites: Docker Engine/Desktop with Compose v2 or later, and Make.

The npm and Python lockfiles are present and images consume them. Normal Docker
use does not require dependency resolution on the host.

```sh
make env
make up
make smoke
```

Open **http://localhost:5173**. API documentation: **http://localhost:8000/docs**.
`make up` starts PostgreSQL, waits for its health check, runs the migration as a
separate one-shot service, then starts the API and frontend. It builds a production
frontend served by nginx; it does not require host Node or Python dependencies.

```sh
make ps       # includes the completed migration service
make logs
make down     # preserves the named PostgreSQL data volume
```

`docker compose down -v` deletes local database data. Use it only when you intend to
reset that data. The test database instead uses temporary storage.

## Local development with hot reload

Prerequisites: Python 3.12+ (3.13 used in Docker/CI), Node 22.12+ (Node 22 LTS
recommended; see `.nvmrc`), npm, Make, uv for lock generation, and PostgreSQL 17
with pgvector or Docker.

```sh
make install            # consumes resolved locks; frontend always uses npm ci
make db
make migrate
```

Run each development process in its own terminal:

```sh
make dev-backend
```

```sh
make dev-frontend
```

Vite proxies `/api` to `http://127.0.0.1:8000`. Set `API_PROXY_TARGET` before starting
Vite when using another API address. All browser API calls use relative URLs, so no
frontend build needs a database URL or credentials.

Use `make lock-backend` and `make lock-frontend` only for intentional dependency
updates or bootstrapping missing locks. `make lock-backend` resolves universal
runtime and development lockfiles with uv,
replacing the existing runtime snapshot only after both resolutions succeed.
`make lock-frontend` generates `frontend/package-lock.json`. Installers and CI
require the resulting locks; they do not fall back to an unlocked npm installation.
Verify installation, tests, and builds before committing generated lockfiles.
Keep resolved lockfiles with the milestone after its required verification passes.

Stop the Compose frontend/backend before starting development servers on the same
ports. `make db` starts only the development database.

## Configuration

`make env` copies `.env.example` only if `.env` does not exist. The backend loads the
root `.env` regardless of the working directory; process environment variables win.
Compose reads the root `.env` and changes the database hostname to `db` internally.

| Variable | Default | Meaning |
| --- | --- | --- |
| `ALC_ENVIRONMENT` | `development` | `development`, `test`, or `production` |
| `DATABASE_URL` | local PostgreSQL URL | Host-process SQLAlchemy URL; `postgresql+psycopg` required |
| `POSTGRES_USER` | `alc` | Compose database user |
| `POSTGRES_PASSWORD` | `alc_local_dev` | Local-only database password |
| `POSTGRES_DB` | `alc` | Compose database name |
| `POSTGRES_PORT` | `5434` | Loopback-only development database host port |
| `TEST_POSTGRES_PORT` | `5435` | Loopback-only isolated test database host port |
| `API_PORT` | `8000` | Loopback-only host API port |
| `FRONTEND_PORT` | `5173` | Loopback-only host UI port |
| `CORS_ORIGINS` | localhost origins | JSON array of exact HTTP(S) origins |
| `TEST_DATABASE_URL` | unset | Direct pytest connection override; Make derives its isolated URL from Compose |
| `SESSION_TTL_SECONDS` | `43200` | Absolute authenticated session lifetime, 60–604800 seconds |
| `AUTH_LOGIN_LIMIT` | `30` | Login attempts per client address per five minutes |
| `AUTH_ACCOUNT_LOGIN_LIMIT` | `10` | Login attempts per normalized email per five minutes |
| `AUTH_REGISTER_LIMIT` | `5` | Registrations per client address and email per hour |
| `AUTH_BOOTSTRAP_LIMIT` | `60` | Anonymous session creations per address per five minutes |
| `AUTH_TRUSTED_PROXIES` | `[]` | Explicit proxy IPs/CIDRs allowed to supply forwarded client addresses |

If changing Compose database credentials or host ports, update the host
`DATABASE_URL` accordingly. Use URI-safe development credentials in Compose; percent
encode reserved characters in connection URLs. PostgreSQL initialization variables
only take effect on a new data volume. Changing `.env` does not change an existing
database user's password.

Development PostgreSQL uses `127.0.0.1:5434`; integration tests use a separate
database on `127.0.0.1:5435`. Both containers still listen internally on `5432`.
The backend and migration containers connect to `db:5432`, so the host-port change
does not change Docker networking. Host-run FastAPI and Alembic read the root
`DATABASE_URL`, which must use port `5434` with the default configuration.

If upgrading an existing checkout, update both `POSTGRES_PORT` and the port in
`DATABASE_URL` in your private `.env`; `make env` does not overwrite that file.
If 5434 is occupied, choose another free development port and update those two
values together. Configure the isolated test host port independently with
`TEST_POSTGRES_PORT` in the root `.env` or process environment. `make test-integration`
reads the resolved Compose test service's publication and connection settings, so
its URL follows the port automatically and uses no development credentials.
For a one-run override, use `TEST_POSTGRES_PORT=55435 make test-integration`.
Check occupancy with `lsof -nP -iTCP:5433 -iTCP:5434 -iTCP:5435 -sTCP:LISTEN`.
Do not stop another PostgreSQL service to free its port. `make db` can recreate
the ALC database container with the new mapping while retaining its named volume;
do not remove that volume to resolve a port conflict.

This milestone is intended for local use. Compose publishes services on loopback,
the API/frontend containers run as non-root, and credentials stay out of the frontend.
No public deployment is configured.

## Authentication and private workspace

Open the frontend to register or sign in. Passwords use 15–128 characters and are
hashed with Argon2id. Email addresses are validated and normalized before a unique
database constraint is applied. Session tokens are generated by the backend and
sent only in HttpOnly, SameSite cookies; the database stores their SHA-256 digests.
Browser localStorage/sessionStorage are not used for authentication.

The app restores its session on refresh and revalidates after window focus or a
browser history restoration. Private views are cleared on logout, session expiry,
or account change. The example workspace items support owner-scoped list/create/
read/update/delete. They remain labels only; the separate chat view stores completed conversations.

All state changes require an allowed `Origin` and a session-bound CSRF token.
The frontend obtains that token from `/api/v1/auth/csrf` before each mutation.
Use the existing same-origin Vite/nginx proxy; direct cross-origin cookie API use
is not enabled. See [authentication architecture](docs/authentication.md) for
cookie flags, deployment requirements, rate-limit behavior, and assumptions.

For production, set `ALC_ENVIRONMENT=production`, explicit HTTPS `CORS_ORIGINS`,
and non-example database credentials. Cookies then use the `__Host-alc_session`
name and mandatory Secure flag. TLS termination and appropriate database access
controls remain deployment responsibilities. Default Compose settings are local
development settings.

## Chat configuration

The default provider is Ollama. Start a local Ollama server and pull an allowed
model, or configure a backend-only OpenAI key. For a no-cost deterministic demo,
set `CHAT_ENABLE_MOCK=true` and `CHAT_DEFAULT_PROVIDER=mock` in the private `.env`,
then run `make up`. Production rejects mock mode. Model selection applies when
starting a new conversation. Read the [provider configuration guide](docs/chat.md)
for host versus Docker URLs, cost/privacy details, context limits, and the complete
chat API contract. No automated verification makes paid API calls.

## API contract

| Endpoint | Result |
| --- | --- |
| `GET /api/v1/health` | 200 process liveness; does not access PostgreSQL |
| `GET /api/v1/ready` | 200 when database and schema are ready, otherwise 503 |
| `GET /health`, `GET /ready` | Equivalent infrastructure aliases |
| `GET /docs`, `GET /openapi.json` | Interactive docs and machine-readable schema |
| `GET /api/v1/auth/csrf` | Issue/restore a CSRF-bound anonymous or authenticated session |
| `POST /api/v1/auth/register` | Validate credentials, create user, rotate into an authenticated session |
| `POST /api/v1/auth/login` | Verify credentials and rotate session; invalid credentials use a generic 401 |
| `POST /api/v1/auth/logout` | Revoke the current server session and expire its cookie |
| `GET /api/v1/auth/me` | Current user ID/email; 401 without an active session |
| `/api/v1/items`, `/api/v1/items/{id}` | Authenticated, owner-scoped example resources |

Liveness:

```json
{"status":"ok","service":"ai-life-companion","version":"0.1.0"}
```

Readiness:

```json
{"status":"ready","database":"connected","schema":"current"}
```

A failed connection returns `not_ready / unavailable / unknown`. A reachable database
with missing migrations, a stale revision, missing pgvector, a missing metadata table, or a missing
application seed returns `not_ready / connected / outdated`. No driver error or
connection URL appears in responses. Readiness responses disable caching. Every API
response includes `X-Request-ID`; callers may supply a valid UUID for correlation.
HTTP errors use `{"error":{"code":"http_404","message":"Not Found"}}`; unexpected
errors return a sanitized `internal_error` response.

## Migrations and storage

The initial revision, `0001_system_metadata`, creates `system_metadata` with a
primary key, value, and timezone-aware creation timestamp, and inserts the application
identifier. It is deployment metadata, with no user-domain data. Runtime code never
calls `create_all` or applies migrations automatically.

The separate revision `0002_enable_pgvector` enables the database-wide `vector`
extension in `public`, including on existing database volumes. The Compose and CI
database image is `pgvector/pgvector:0.8.7-pg17-bookworm`. This adds no embeddings,
memory tables, or memory behavior. An existing plain PostgreSQL installation needs
the pgvector server extension installed before applying this revision.

Rolling back revision 0002 retains the shared extension to avoid affecting other
schemas. Removing pgvector is a separate explicit administrative operation.

Revision `0003_auth_and_user_isolation` adds users, server sessions, shared rate
counters, and owned workspace items. Its downgrade removes those four tables,
including their data; use backups and explicit review before any live rollback.
It leaves the 1A metadata and pgvector capability intact.

Revision `0004_persistent_chat` adds owned conversations, fenced idempotent turn
records, and completed user/assistant messages. Conversation deletion cascades to
turns and messages. The migration preserves users, sessions, and existing data;
its downgrade removes only chat tables. See [chat architecture](docs/chat.md).

Run `make auth-prune` periodically to remove expired sessions, sessions revoked
over a day ago, and expired rate buckets. It preserves users and workspace items.

```sh
make migrate
make migration message="describe the schema change"
# Review a generated migration before applying it.
make downgrade   # one revision; the first revision removes system_metadata
```

Compose runs migrations in its dedicated service. To apply a new revision to an
already running Compose stack:

```sh
docker compose run --rm migrate
```

## Verification

```sh
make check              # backend/frontend lint, TS, unit tests, production UI build
make test-frontend-api  # API client contract tests; no npm dependencies needed
make test-integration   # starts separate PostgreSQL on localhost:5435, runs DB tests
make test-docker        # all backend tests + frontend tests inside containers
make test-docker-down   # stop/remove the disposable test DB
make smoke              # five HTTP checks against an already running stack
make smoke-auth         # real cookie/CSRF/protected-route HTTP checks, no user creation
make test-vite-proxy    # Vite on localhost:5174 proxies the running API
make test-recovery      # temporarily stop/restart the local development database
make install-chat-browser # install Chromium for desktop/mobile chat acceptance
make test-chat          # isolated PostgreSQL + deterministic provider + real Chromium
make verify             # all required milestone gates, sequentially, fail fast
```

`make test` runs unit tests; it does not silently claim PostgreSQL integration.
Direct pytest runs without `TEST_DATABASE_URL` explicitly skip integration tests.
`make test-integration` supplies it from the isolated Compose service, including any
`TEST_POSTGRES_PORT` override; it does not use a caller's development connection.
When the URL is supplied, connection failures fail the tests. The test environment
example documents direct pytest use; `.env.test` is not automatically loaded by
pytest. Integration tests create a unique schema
per test and drop only that schema. They test migration upgrade, repeatability,
downgrade/re-upgrade, schema/model agreement, persistence, and real readiness.
They use PostgreSQL, with no SQLite substitute.

The real failure/recovery check stops only the Compose `db` service, expects API
liveness to stay 200 and direct/proxied readiness to become 503, restores the DB
in `finally`, and requires readiness to recover without restarting the API. Run it
against the local development stack when you can tolerate a short database outage.

For a PostgreSQL server you manage separately:

```sh
cd backend
TEST_DATABASE_URL='postgresql+psycopg://user:password@localhost/alc_test' ../.venv/bin/python -m pytest -v
```

Frontend component tests cover loading, ready, failure, retry, cancellation, and
migration-required states in jsdom. API contract tests run directly against the
TypeScript client with Node's test runner; `cd frontend && npm run test:api` needs no
installed npm dependencies. The HTTP smoke
check verifies the actual frontend proxy and API; it does not simulate a browser.
GitHub Actions runs both test suites, PostgreSQL integration, and a Compose smoke job.

## GitHub milestone workflow

The permanent policy is in [AGENTS.md](AGENTS.md), with commands in
[Git workflow](docs/git-workflow.md). Authenticate with GitHub CLI as `karthik-35`,
then run `make github-setup` in a terminal permitted to write Git metadata and
access GitHub. It checks identity, reuses or creates the private repository, and
sets `origin`; it never commits or pushes.

Successfully verified major milestones must be committed and pushed, with the
remote commit verified afterwards. Milestone 1C remains ineligible until all gates
in [verification](docs/verification.md) pass and the staged security review is complete.

If using different host ports, set `FRONTEND_URL` and `BACKEND_URL` when running
`make smoke`.

See [architecture](docs/architecture.md) and [engineering report](docs/engineering-report.md)
for decisions, boundaries, and recorded execution results.

## Layout

```text
backend/app/           Configuration, database, models, API
backend/migrations/    Alembic environment and versioned revisions
backend/tests/         Unit and PostgreSQL integration tests
frontend/src/          React chat/workspace, API clients, and component tests
frontend/e2e/          Real Chromium desktop/mobile chat acceptance
frontend/nginx.conf    Production static hosting and API proxy
scripts/smoke.py       Dependency-free running-stack checks
compose.yaml          Development stack and isolated test profile
Makefile              Setup, run, migration, and verification commands
.github/workflows/    CI checks and Compose acceptance smoke
docs/                 Architecture and actual engineering results
```
