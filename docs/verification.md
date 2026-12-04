# Milestone 1C verification

Baseline: `1d80cdf` (verified/pushed Milestone 1B). Milestone 1C retains every
foundation/authentication gate and adds persistent-chat acceptance. See
[chat setup and API](chat.md) for provider configuration and exact retry semantics.

Baseline `0850d63` status: **VERIFIED** by a complete `make verify` execution
on 2026-11-17. All required gates passed, with no failed or skipped required checks.
The run passed 231 unique test cases: 85 backend unit/security, 78 PostgreSQL,
13 frontend API, 39 React/stream-client, 14 tooling, and 2 desktop/mobile browser
cases. Docker repeated 163 backend and 52 frontend cases successfully. Earlier
frontend title assertions, mobile layout, and Unicode edge failures were corrected
before the successful final run. Git delivery follows the staged security review;
its exact commit is reported separately.

For the subsequent portfolio review and its local validation results, see
[the repository review](portfolio-review.md). Historical counts below describe
their dated milestone, not later working-tree changes.

Install dependencies with `make install`, then install the real-browser runtime
once with `make install-chat-browser`. Run `make verify`; it executes sequentially:

```sh
make check
make db
make migrate
make test-integration
make test-docker
make up
make smoke
make smoke-auth
make test-vite-proxy
make test-recovery
make test-chat
```

The fourth migration must preserve existing accounts/sessions while adding chat.
Required chat evidence includes authenticated CRUD and history, all cross-user
verbs, CSRF, provider wire mocks for OpenAI and Ollama, sanitized failures/timeouts,
output/context/storage/rate/concurrency limits, atomic completed-message pairs,
completed retry replay, stale lease fencing, simultaneous claim serialization,
and real HTTP disconnect cancellation. Existing PostgreSQL migration comparison,
upgrade/downgrade, pgvector, authentication, and failure/recovery checks remain.

`make test-chat` uses the isolated Compose test DB, a unique temporary schema,
backend port 8002, Vite port 5175, and a deterministic opt-in local provider.
Chromium desktop (1440×1000) and mobile (390×844) must verify registration,
progressive output before completion, stop/retry without duplicate saved pairs,
reload/session restoration, open previous history, rename/delete, new chat, and
logout. Both cases check viewport overflow and JavaScript errors. Screenshots are
visually reviewed. The harness removes only its schema/processes in cleanup.
No paid API access or development test accounts are needed.

If a prerequisite is unavailable, record the exact failure and run these same
commands in a regular Mac terminal. Skipped, blocked, and unexecuted checks never
count as passed. Live external-provider inference is optional and is not claimed
by mocked acceptance. Do not delete database volumes to repair verification.

---

# Historical Milestone 1B verification

Milestone 1A was verified and pushed at `4227657`. These gates apply to the current
authentication/isolation milestone while retaining all foundation checks.

Status: **VERIFIED** by the user's successful regular-Mac-terminal `make verify`
run, reported on 2026-11-12. All required automated and runtime gates passed.
Git commit/push status is tracked separately in `docs/engineering-report.md`;
verification alone does not establish GitHub delivery.

## Recorded successful host results

The user reported the following results from the complete host acceptance run.
These results were not rerun inside the restricted Codex environment.

| Suite/check | Result |
| --- | --- |
| Backend unit/security | 58 passed |
| PostgreSQL integration | 42 passed |
| Frontend API | 13 passed |
| React component/authentication | 20 passed |
| Engineering workflow | 14 passed |
| **Unique standard + integration cases** | **147 passed** |
| Docker backend | 100 passed (unit + PostgreSQL suites repeated in Docker) |
| Docker frontend | 33 passed (API + React suites repeated in Docker) |
| Lint, formatting, TypeScript, production build | Passed through `make verify` |
| Database startup and migrations | Passed |
| Authentication HTTP smoke | Passed |
| API, frontend/nginx, and Vite proxy | Passed |
| Database failure/recovery | Passed |

Docker results repeat the corresponding standard suites and are not counted again
in the 147 unique tests. This host evidence supersedes the earlier Docker socket
restriction in Codex. Retain every acceptance gate below for future changes;
skipped, blocked, or unexecuted required checks are never passing results.

## Initial bootstrap in a permitted terminal

```sh
cd ~/Desktop/ai-life-companion
make env
make install
```

The checked-in locks are consumed by installation. For intentional dependency
updates or missing locks, run `make lock-backend` and `make lock-frontend`; these
targets need registry access. Python resolution uses uv and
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
make smoke-auth
make test-vite-proxy
make test-recovery
```

`make check` requires Python/frontend lint, Python formatting, TypeScript checking,
backend unit tests, the frontend API tests, React component tests, GitHub setup safety
tests, and the production frontend build. The other targets require the following:

| Gate | Evidence |
| --- | --- |
| Database and migrations | PostgreSQL starts; Alembic applies all four revisions and enables pgvector |
| PostgreSQL integration | Every integration case passes against the separate test DB; none skipped |
| pgvector | Extension version exists and vector distance calculation returns the expected value |
| Docker tests | Backend and frontend tests pass in the specified container runtimes |
| Stack startup | Database, API, and frontend become healthy; one-shot migration exits successfully |
| Production HTTP smoke | Frontend document, API liveness/readiness, and nginx proxy all pass |
| Vite proxy | A temporary Vite server on port 5174 reaches the real FastAPI health/readiness routes |
| Failure/recovery | Stop DB; liveness remains 200, readiness becomes 503; restore DB, readiness recovers without an API restart |
| Authentication integration | Registration/login, Argon2id storage/rehash, cookie flags, expiry/revocation, and app restart persistence pass against PostgreSQL |
| CSRF and rate limits | Missing/foreign tokens and origins fail; persistent IP/account limits and reset behavior pass |
| Ownership | Users cannot read, list, update, delete, or assign ownership of another user's items |
| Auth HTTP smoke | Real cookie/CSRF round trips and protected-route rejection work through API, nginx, and Vite |
| Session UI | Register/login/logout, restore/retry, expiry, rate errors, and account view reset pass |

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

Read `docs/authentication.md` for deployment assumptions and test behavior. The
authentication HTTP smoke creates no accounts, but creates short-lived anonymous
sessions and failed-login rate counters. A normal verify run adds three failed
login attempts to development IP limits; wait for `Retry-After` after repeated runs.
Do not reset rate tables merely to obtain passing acceptance results.
