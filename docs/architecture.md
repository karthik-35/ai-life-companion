# Milestone 1A architecture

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

The foundation has no authentication, chat, memory, model API integration, background
jobs, or user-facing data operations. No future domain schema is guessed. The
`system_metadata` table is limited to application deployment metadata.

Runtime acceptance includes both the nginx production proxy and a separate Vite
development proxy check. A database outage test stops/restarts the development
database and verifies the existing API process and connection pool recover.
Dependency lock generation and installation are separate operations, and CI consumes
the lockfiles. GitHub delivery is gated on full verification and staged security
review, following `AGENTS.md` and `docs/git-workflow.md`.
