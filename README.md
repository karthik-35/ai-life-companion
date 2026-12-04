# AI Life Companion

Authenticated AI chat with persistent conversation history, progressive responses,
and explicit recovery from interrupted requests. Built with React, FastAPI, and
PostgreSQL; supports OpenAI and a configured Ollama server.

The engineering focus is **consistent conversation state through provider failures,
duplicate sends, and interrupted streams**.

## Engineering highlights

- **Replay without another provider call:** a conversation-scoped request UUID and
  input digest let completed retries return the saved message pair. Reusing the UUID
  with different text returns a conflict.
- **Fenced attempts:** PostgreSQL row locks serialize claims and per-user active
  quotas; expiring leases and attempt UUIDs reject stale completions after takeover.
- **Atomic history:** a user message and its completed reply commit together. Partial
  responses stay out of saved history; database connections are released during generation.
- **Session and ownership boundaries:** Argon2id passwords, revocable cookie sessions
  stored as digests, CSRF checks, and owner-scoped queries on every conversation route.
- **Failure-oriented verification:** real PostgreSQL migrations, concurrent claims,
  stale workers, HTTP disconnects, database stop/restart, and Chromium chat workflows.

Start with [chat transactions](backend/app/chat.py), [database integration tests](backend/tests/test_chat_postgres.py),
and the [architecture decisions](docs/architecture.md) for deeper inspection.

## Architecture and stack

```mermaid
flowchart LR
    Browser[React / TypeScript] -->|same-origin cookie + CSRF| Proxy[Vite / nginx]
    Proxy -->|REST + POST NDJSON stream| API[FastAPI]
    API -->|short SQLAlchemy transactions| DB[(PostgreSQL 17)]
    API -->|bounded async HTTPX stream| Provider[OpenAI / Ollama]
    Migrations[Alembic migrations] --> DB
```

Frontend: React 19, TypeScript, Vite, Tailwind CSS. Backend: Python 3.12+,
FastAPI, SQLAlchemy, psycopg, HTTPX, Alembic. Infrastructure: Docker Compose,
PostgreSQL 17 with the pgvector extension installed. Tests: pytest, Vitest,
Testing Library, Node's test runner, and Playwright Chromium.
**There are no embeddings or vector-search features today.**

## Try a deterministic demo

Prerequisites: Docker Engine/Desktop with Compose v2, Make, and free local ports
5434, 8000, and 5173. No AI credentials or downloaded model are needed for this demo.

```sh
git clone https://github.com/karthik-35/ai-life-companion.git
cd ai-life-companion
make env
# Edit the ignored .env to set:
# CHAT_ENABLE_MOCK=true
# CHAT_DEFAULT_PROVIDER=mock
make up
make smoke
```

1. Open **http://localhost:5173**, register with a test email and a password of
   15–128 characters, and select **mock · deterministic** for a new chat.
2. Send a message. Text appears progressively; the mock provider produces a
   labeled, deterministic echo rather than model inference.
3. Reload and reopen the conversation to retrieve the completed pair from PostgreSQL.
4. Send a longer message, choose **Stop reply**, then **Retry message**. The browser
   reuses the request UUID; an already committed turn replays without another generation.
5. Rename or delete the conversation. Sign out to clear the private view.

`make down` stops the stack and preserves the database volume. Avoid `down -v`
unless you intend to delete local data. To use actual inference, configure a
backend-only OpenAI key or a reachable Ollama server with an installed model using
[the provider guide](docs/chat.md#configure-a-provider). The default configuration
selects Ollama; Compose does not install or start it. Docker-to-host networking
may need configuration, especially on Linux.

## Testing and reliability evidence

[GitHub Actions](.github/workflows/ci.yml) runs three jobs without paid AI credentials:

| Layer | Evidence |
| --- | --- |
| Backend + PostgreSQL | pytest against real PostgreSQL/pgvector; migrations, model/schema agreement, sessions, isolation, replay, concurrency, fencing, quotas, and failures |
| Frontend | ESLint, TypeScript, API contract tests, Vitest/jsdom components and stream parsing, coverage output, production build |
| Running system | Compose startup, nginx/Vite proxies, cookie/CSRF checks, real database outage/recovery, desktop/mobile Chromium chat with a deterministic provider |

The [baseline CI run](https://github.com/karthik-35/ai-life-companion/actions/runs/44158818178)
passed all three jobs at `0850d63` on November 17, 2026. This is evidence for that
commit, not a CI result for uncommitted changes. See the [repository review](docs/portfolio-review.md)
for the latest local results and the [engineering report](docs/engineering-report.md)
for historical milestone results. Latest local acceptance on December 4, 2026:
**232 unique cases passed, none failed or skipped**; Docker additionally repeated
164 backend and 52 frontend cases. These are test counts, not performance benchmarks.

```sh
make install PYTHON=python3.13  # Python 3.13 + Node 22.12+; uses committed locks
make install-chat-browser      # install Chromium once; Linux also needs browser OS libraries
make verify                    # lint, types, unit, PostgreSQL, Docker, HTTP, recovery, browser
```

`make verify` briefly stops/restarts the development database for its recovery check.
It preserves the development volume. PostgreSQL/browser tests create and remove
isolated schemas in a separate disposable test database. Direct pytest without
`TEST_DATABASE_URL` skips integration tests; that is not full verification.
Provider HTTP contract tests mock upstream responses; browser tests use the mock
provider. **These tests do not prove live OpenAI or Ollama inference.**

## Current scope and limitations

- Implemented: registration/login/logout, session restoration, conversation CRUD,
  paginated completed history, bounded recent context, progressive NDJSON streaming,
  explicit retry/cancellation, and configurable OpenAI/Ollama adapters.
- Not implemented: long-term/semantic memory, voice, agents, tools, autonomous actions,
  journals, or model training. Stored chat history is not long-term AI memory.
- Local development application; no public deployment, load benchmark, or availability
  claim. Shared PostgreSQL coordination is tested across connections/app instances;
  there is no demonstrated distributed deployment or production-scale workload.
- A failed or interrupted attempt can call the provider again on explicit retry.
  Fencing protects local saves; it cannot guarantee exactly-once provider execution
  or stop remote computation/billing after cancellation.
- Fixed-window per-account limits bound requests, active generations, and storage;
  they are not billing budgets or deployment-wide abuse prevention. Context uses
  message/character limits rather than exact tokenizer accounting.
- Completed chat and account emails persist in PostgreSQL. Messages/backups are
  plaintext under database access controls; deletion cannot erase provider records
  or older backups. Failed drafts are lost on reload. No email verification, password
  recovery, or MFA is implemented. See [privacy and limits](docs/chat.md).

## Project layout

```text
backend/
  app/
    main.py               App factory, middleware, sanitized errors
    auth.py, security.py  Cookie sessions, CSRF, password hashing, auth rate limits
    chat.py               Conversation API, turn claims, fencing, atomic saves
    providers.py          OpenAI/Ollama streaming adapters and explicit mock
    chat_limits.py        Chat mutation body-size cap
    models.py, db.py      SQLAlchemy schema, bounded connection pool
    config.py, health.py  Validated settings, liveness/readiness
    items.py              Owner-scoped example workspace CRUD
    maintenance.py        Expired session/rate-counter cleanup
  migrations/versions/    Four Alembic revisions
  tests/                  Unit/security/provider and PostgreSQL tests
  requirements*.lock      Runtime and development dependency locks
frontend/
  src/                    React auth/chat/workspace, API clients, Vitest tests
  tests/api.test.mjs      Node API contract tests
  e2e/chat.spec.ts        Real Chromium desktop/mobile chat workflow
  playwright.config.ts   Browser projects and failure traces
  nginx.conf              Static hosting and unbuffered API proxy
  package-lock.json       Reproducible npm installation
scripts/                  HTTP, proxy, recovery, browser, integration/setup tooling
  tests/                  Tooling safety tests
.github/workflows/ci.yml   PostgreSQL, frontend, and Compose/browser jobs
compose.yaml              Local stack and disposable test profile
Makefile                  Setup, migrations, quality and runtime gates
docs/                     Architecture, contracts, setup, and validation records
```

## Reference

- [Development, configuration, API endpoints, migrations, and commands](docs/development.md)
- [Chat API, provider contracts, retry semantics, privacy, and limits](docs/chat.md)
- [Authentication and authorization](docs/authentication.md)
- [Architecture and persistence decisions](docs/architecture.md)
- [Verification procedure](docs/verification.md) and [historical results](docs/engineering-report.md)
- [Host-style review and current validation](docs/portfolio-review.md)
- [Contributor delivery policy](AGENTS.md) and [Git workflow](docs/git-workflow.md)
