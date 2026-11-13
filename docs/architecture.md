# ALC architecture — Milestone 1B

Milestone 1A is the verified foundation at `4227657`. Milestone 1B builds on it
with PostgreSQL-backed sessions and user isolation; its acceptance results are
recorded separately in the engineering report.

```mermaid
flowchart LR
    Browser -->|localhost:5173| UI[React / nginx or Vite]
    UI -->|/api/v1/*| API[FastAPI]
    API -->|SQLAlchemy / psycopg| DB[(PostgreSQL 17)]
    Migration[Alembic one-shot service] --> DB
    DB --> Volume[Named development volume]
```

The frontend is a TypeScript React application with a single workspace overview.
Tailwind CSS is integrated through its Vite plugin and CSS import, alongside the
existing component styling. The integration follows the
[official Tailwind Vite guide](https://tailwindcss.com/docs/installation/using-vite).
Its health cards derive from real HTTP checks, with separate API and database
states. Requests have a five-second timeout, are cancelled on unmount, and retry
only when the user refreshes. The UI remains usable when the API is unavailable.
The frontend contains no secrets and uses a same-origin proxy in development and
Docker.

FastAPI uses a factory for injectable configuration and database engines. Engine
creation does not connect to PostgreSQL. The lifespan disposes owned pools; injected
engines remain the caller's responsibility. Synchronous database operations run in
FastAPI's thread pool rather than blocking the asynchronous event loop. Pool size,
connection timeout, pool wait, and statement timeout are bounded.

The liveness endpoint only confirms the process is responding. Readiness checks
connectivity, compares Alembic's database heads against source migration heads,
then verifies the deployment metadata table and application seed. These checks
also require the database-wide `vector` extension. PostgreSQL and pgvector are
provided together by the versioned image listed in the
[pgvector installation documentation](https://github.com/pgvector/pgvector#docker).
The second migration enables this capability on existing volumes; rollback retains
it because extensions can be shared by other schemas. No memory schema is introduced.

The migration and deployment metadata checks
detect a stamped but missing foundation table as well as unapplied revisions.
Readiness is a bounded foundation check, not a full schema audit. Alembic's schema
comparison runs in integration tests.

Migrations are an explicit deployment step. Compose waits for a healthy database,
then successful migration completion, then healthy API, then starts the frontend.
This follows Compose's documented dependency conditions; merely starting a database
container would not establish readiness. See [Docker startup order documentation](https://docs.docker.com/compose/how-tos/startup-order/).

SQLAlchemy uses the psycopg 3 dialect explicitly, as documented in
[SQLAlchemy's PostgreSQL dialect reference](https://docs.sqlalchemy.org/en/20/dialects/postgresql.html#module-sqlalchemy.dialects.postgresql.psycopg).
The API uses a project-owned image built from an official Python base, following
[FastAPI's container guidance](https://fastapi.tiangolo.com/deployment/docker/).
Vite provides the frontend development server and production bundling; see
[Vite's guide](https://vite.dev/guide/).

Development data persists in a named volume. Tests use another database and a unique
schema per test, with cleanup in `finally`. Neither API startup nor tests create
application tables outside Alembic migrations.

The development database publishes host port `5434`, and the isolated test database
publishes `5435`, controlled by `TEST_POSTGRES_PORT`. PostgreSQL's internal port remains `5432`: containerized API and
migration processes use `db:5432`, and containerized tests use `test-db:5432`.
Host processes use the development URL in the root `.env`, including port `5434`.
The host integration runner derives its test URL from resolved Compose configuration,
including publication overrides and the isolated service's credentials. It passes
the URL to pytest through its environment, with no credential-bearing command line.

The foundation's `system_metadata` table remains deployment metadata. Milestone 1B
adds users, hashed server sessions, shared authentication rate counters, and a small
owned workspace item table. It adds no chat, AI memory, model API integration,
voice, background agents, or journals.

Runtime acceptance includes both the nginx production proxy and a separate Vite
development proxy check. A database outage test stops/restarts the development
database and verifies the existing API process and connection pool recover.
Dependency lock generation and installation are separate operations, and CI consumes
the lockfiles. GitHub delivery is gated on full verification and staged security
review, following `AGENTS.md` and `docs/git-workflow.md`.

## Authentication boundary

The browser receives a host-only HttpOnly cookie containing an opaque random
session token. PostgreSQL stores only its digest. Every protected endpoint checks
expiry, revocation, and user activity; login/register rotate sessions and logout
revokes the stored row. Passwords use Argon2id. Production forces Secure cookies,
the `__Host-` prefix, HTTPS origins, and explicit database configuration.

CSRF protection binds a derived HMAC token to the active cookie, requires a trusted
Origin on state changes, and checks Fetch Metadata. Frontend authentication uses
same-origin proxy requests and transient React state. Revalidation clears cached
private views before restoring an account after focus/history restoration.

Owner-scoped queries combine the verified user's ID with resource IDs before
read/update/delete. Input models forbid caller-provided ownership. Foreign IDs
produce the same 404 as absent IDs. Tests cover every CRUD verb across two users.

PostgreSQL atomic upserts persist login/registration rate limits across processes.
Untrusted forwarded IP headers are ignored. Authentication metadata has expiration
indexes and an explicit pruning operation. No migration is run by API startup.
See [authentication architecture and assumptions](authentication.md) for details.
